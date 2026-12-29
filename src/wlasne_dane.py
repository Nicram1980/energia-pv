"""Przygotowanie własnych danych: pobranie pogody z Open-Meteo, obliczenie cech i uczenie modeli.

Opis formatu plików: INSTRUKCJA.md. Uruchomienie z folderu projektu:  python -m src.wlasne_dane moj_dom
"""
import json
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import requests
import yaml

from src.features import dodaj_cechy
from src.oddanie import dopasuj
from src.pogoda import pogoda_dzienna, wczytaj_pogode
from src.ucz import ucz

ARCHIWUM = 'https://archive-api.open-meteo.com/v1/archive'
PROGNOZA = 'https://api.open-meteo.com/v1/forecast'
ZMIENNE = {'temperature_2m': 'temperatura_c', 'cloud_cover': 'zachmurzenie_proc', 'precipitation': 'opady_mm', 'snow_depth': 'pokrywa_sniegu_m'}


def pobierz(adres, dom, **zakres):
    """Pogoda godzinowa. Promieniowanie to średnia dla połaci dachu ważona liczbą paneli."""
    wspolne = {'latitude': dom['szerokosc'], 'longitude': dom['dlugosc'], 'timezone': 'GMT', 'timeformat': 'unixtime', **zakres}
    tabela, suma = None, 0
    for polac in dom['polacie']:
        r = requests.get(adres, timeout=180, params={**wspolne, 'hourly': ','.join([*ZMIENNE, 'global_tilted_irradiance']),
                                                     'tilt': dom['kat_paneli'], 'azimuth': polac['azymut']})
        if r.status_code != 200:
            raise RuntimeError(f'Open-Meteo odpowiada kodem {r.status_code}: {r.text[:200]}')
        h = pd.DataFrame(r.json()['hourly'])
        suma = suma + h['global_tilted_irradiance'] * polac['panele']
        tabela = h if tabela is None else tabela
    promieniowanie = suma / sum(p['panele'] for p in dom['polacie'])
    czas = pd.to_datetime(tabela['time'] - 3600, unit='s', utc=True)         # początek godziny
    wynik = tabela[list(ZMIENNE)].rename(columns=ZMIENNE)
    wynik.insert(0, 'czas', [c.isoformat() for c in czas])
    return wynik.assign(promieniowanie_wschod_wm2=promieniowanie, promieniowanie_zachod_wm2=promieniowanie).dropna(subset=['temperatura_c'])


def wczytaj_pomiary(plik):
    dane = pd.read_csv(plik, sep=None, engine='python', encoding='utf-8-sig')
    brak = {'data', 'produkcja_kwh', 'zuzycie_kwh'} - set(dane.columns)
    if brak:
        raise ValueError(f"W pliku {Path(plik).name} brakuje kolumn: {', '.join(sorted(brak))}")
    dane.index = pd.DatetimeIndex(pd.to_datetime(dane.pop('data')), name='data')
    if dane.index.has_duplicates:
        raise ValueError('Daty w pliku powtarzają się.')
    return dane.apply(pd.to_numeric, errors='raise').sort_index().rename(columns={'produkcja_kwh': 'sma_kwh'})


def przygotuj(folder, pobieranie=pobierz, dzis=None):
    folder, dzis = Path(folder), dzis or date.today()
    dom = yaml.safe_load((folder / 'dom.yaml').read_text(encoding='utf-8'))
    pomiary = wczytaj_pomiary(folder / 'pomiary.csv')
    for podfolder in ('config', 'raw', 'data/processed', 'models'):
        (folder / podfolder).mkdir(parents=True, exist_ok=True)

    archiwum = pobieranie(ARCHIWUM, dom, start_date=str(pomiary.index.min().date() - timedelta(days=1)), end_date=str(dzis - timedelta(days=6)))
    nowsze = pobieranie(PROGNOZA, dom, past_days=14, forecast_days=7)
    pogoda = pd.concat([archiwum, nowsze]).drop_duplicates('czas')
    pogoda.to_csv(folder / 'raw' / 'pogoda_godzinowa.csv', sep=';', index=False)
    nowsze.to_csv(folder / 'raw' / 'pogoda_prognoza.csv', sep=';', index=False)

    dni = pogoda_dzienna(wczytaj_pogode(folder / 'raw' / 'pogoda_godzinowa.csv'), dom['strefa'])
    dni = dni.loc[pomiary.index.min():pd.Timestamp(dzis) - pd.Timedelta(days=1)].join(pomiary)
    for kolumna in ('temp_wew', 'temp_cwu'):
        if kolumna not in dni:
            dni[kolumna] = np.nan
    dodaj_cechy(dni).to_csv(folder / 'data' / 'processed' / 'cechy_dzienne.csv', index_label='data')
    (folder / 'config' / 'config.yaml').write_text(f"raw_dir: raw\nstrefa: {dom['strefa']}\n", encoding='utf-8')
    if 'oddanie_kwh' in pomiary:
        opis = dopasuj(dni.rename(columns={'sma_kwh': 'produkcja_kwh'}))
        (folder / 'data' / 'processed' / 'oddanie.json').write_text(json.dumps(opis), encoding='utf-8')
    return ucz(folder)


if __name__ == '__main__':
    for nazwa, o in przygotuj(sys.argv[1] if len(sys.argv) > 1 else 'moj_dom').items():
        print(f"{nazwa}: {o['dni_nauki']} dni, średni błąd {o['MAE_ostatni_rok']} kWh")
