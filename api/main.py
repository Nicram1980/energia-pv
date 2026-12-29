"""API z prognozą dziennej produkcji i zużycia energii.

Uruchomienie z folderu projektu:  python -m uvicorn api.main:app
Dokumentacja i formularz do prób:  http://127.0.0.1:8000/docs
"""
from contextlib import asynccontextmanager
from datetime import date

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

from src.prognoza import BrakDanych, DataPozaZakresem, Prognoza


class Zapytanie(BaseModel):
    model_config = ConfigDict(extra='forbid', json_schema_extra={'examples': [{}, {'zmiana_temp_w_domu_c': -1}, {'zmiana_temp_bufora_c': -5}]})

    data: date | None = Field(None, description='Dzień prognozy (rrrr-mm-dd). Bez podania: jutro.')
    zmiana_temp_w_domu_c: float = Field(0, ge=-3, le=3, description='Zmiana temperatury w domu względem obecnej [°C].')
    zmiana_temp_bufora_c: float = Field(0, ge=-8, le=8, description='Zmiana temperatury bufora podczas grzania względem obecnej [°C].')


class Produkcja(BaseModel):
    sma_kwh: float
    afore_kwh: float | None = Field(description='Szacunek z proporcji do SMA.')
    razem_kwh: float
    sredni_blad_sma_kwh: float = Field(description='Średni błąd bezwzględny w ostatnim roku.')


class Zuzycie(BaseModel):
    kwh: float
    sredni_blad_kwh: float = Field(description='Średni błąd bezwzględny w ostatnim roku.')
    model: str
    pomiary_do: date | None = Field(description='Ostatni dzień ze znanym zużyciem.')


class Wplyw(BaseModel):
    zmiana_temp_w_domu_c: float
    zmiana_kwh: float
    od_kwh: float = Field(description='Dolna granica przedziału 95%.')
    do_kwh: float = Field(description='Górna granica przedziału 95%.')


class WplywBufora(BaseModel):
    zmiana_temp_bufora_c: float
    zmiana_kwh: float
    od_kwh: float = Field(description='Dolna granica przedziału 95%.')
    do_kwh: float = Field(description='Górna granica przedziału 95%.')


class Oddanie(BaseModel):
    kwh: float
    sredni_blad_kwh: float | None = Field(description='Średni błąd bezwzględny w ostatnim roku.')


class Pogoda(BaseModel):
    temperatura_c: float
    slonce_kwh_m2: float
    zachmurzenie_proc: float


class Odpowiedz(BaseModel):
    data: date
    produkcja: Produkcja
    zuzycie: Zuzycie
    bilans_kwh: float = Field(description='Produkcja razem minus zużycie. Wartość ujemna: przewaga poboru z sieci.')
    oddanie_do_sieci: Oddanie | None = Field(description='Energia oddana do sieci w ciągu dnia.')
    wplyw_temperatury: Wplyw | None
    wplyw_bufora: WplywBufora | None
    pogoda: Pogoda
    uwagi: list[str]


@asynccontextmanager
async def start(app):
    app.state.prognoza = Prognoza()
    yield


app = FastAPI(title='Prognoza energii w domu', version='1.0.0', lifespan=start,
              description='Dzienna produkcja fotowoltaiki i zużycie domu z pompą ciepła.')


@app.get('/', include_in_schema=False)
def strona_glowna():
    return RedirectResponse('/docs')


@app.get('/health', summary='Stan usługi')
def health(request: Request):
    return {'status': 'ok', 'modele': sorted(request.app.state.prognoza.modele)}


@app.get('/model/info', summary='Opis modeli')
def model_info(request: Request):
    return request.app.state.prognoza.opis


@app.post('/predict', summary='Prognoza na wybrany dzień', response_model=Odpowiedz)
def predict(zapytanie: Zapytanie, request: Request):
    try:
        return request.app.state.prognoza.policz(zapytanie.data, zapytanie.zmiana_temp_w_domu_c, zapytanie.zmiana_temp_bufora_c)
    except DataPozaZakresem as e:
        raise HTTPException(422, str(e)) from e
    except BrakDanych as e:
        raise HTTPException(503, str(e)) from e
