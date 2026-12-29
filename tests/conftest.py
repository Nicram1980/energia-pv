"""Mały projekt testowy: sztuczna pogoda i zużycie oraz szybkie modele. Testy nie używają danych z domu."""
import json

import joblib
import numpy as np
import pandas as pd
import pytest
import yaml
from fastapi.testclient import TestClient
from sklearn.linear_model import LinearRegression

from api.main import app
from src.features import CECHY_PRODUKCJA, CECHY_ZUZYCIE, CECHY_ZUZYCIE_JUTRO, dodaj_cechy
from src.pogoda import pogoda_dzienna, wczytaj_pogode
from src.prognoza import Prognoza

STREFA = 'Europe/Warsaw'
DZISIAJ = pd.Timestamp('2026-12-10')


def zapisz_pogode(plik, od, do):
    czas = pd.date_range(od, do, freq='h', tz=STREFA, inclusive='left')
    slonce = 300 * np.clip(np.sin((czas.hour - 7) / 9 * np.pi), 0, None) * ((czas.hour >= 7) & (czas.hour <= 16))
    pd.DataFrame({
        'czas': [c.isoformat() for c in czas], 'temperatura_c': 4 + 3 * np.sin(np.arange(len(czas)) / 40),
        'zachmurzenie_proc': 60, 'opady_mm': 0.0, 'pokrywa_sniegu_m': 0.0,
        'promieniowanie_wschod_wm2': slonce, 'promieniowanie_zachod_wm2': slonce * 0.8}).to_csv(plik, sep=';', index=False)


@pytest.fixture(scope='session')
def projekt(tmp_path_factory):
    p = tmp_path_factory.mktemp('projekt')
    raw, dane, modele = p / 'raw', p / 'data' / 'processed', p / 'models'
    for folder in (raw, dane, modele, p / 'config'):
        folder.mkdir(parents=True)
    (p / 'config' / 'config.yaml').write_text(yaml.safe_dump({'raw_dir': str(raw), 'strefa': STREFA}), encoding='utf-8')
    zapisz_pogode(raw / 'pogoda_godzinowa.csv', '2026-09-01', '2026-12-10 18:00')
    zapisz_pogode(raw / 'pogoda_prognoza.csv', '2026-12-10 18:00', '2026-12-17')

    dni = pogoda_dzienna(wczytaj_pogode(raw / 'pogoda_godzinowa.csv'), STREFA).loc['2026-09-02':'2026-12-09']
    dni['sma_kwh'] = 5 * dni['slonce_kwh_m2']
    dni['zuzycie_kwh'] = 15 + 2 * (15 - dni['temperatura_c'])
    dni['temp_wew'], dni['temp_cwu'] = 22.0, 45.0
    cechy = dodaj_cechy(dni)
    cechy.to_csv(dane / 'cechy_dzienne.csv')
    afore = (2 * dni['sma_kwh']).loc['2026-11-17':].rename('produkcja_kwh')
    afore.to_csv(raw / 'solarman_dzienne.csv', sep=';')
    pd.DataFrame({'dni_od_pomiaru': [1, 2, 14], 'MAE': [4.0, 4.3, 4.8]}).to_csv(dane / 'blad_horyzont.csv', index=False)
    pd.DataFrame({'okres': ['oba sezony'] * 2, 'zmiana': ['w domu +1 °C', 'w buforze +1 °C'],
                  'kWh na dzień': [3.0, 0.5], 'od': [1.0, -0.5], 'do': [5.0, 1.0]}
                 ).to_csv(dane / 'wplyw_nastaw.csv', index=False)

    bez_pompy = [c for c in CECHY_ZUZYCIE if not c.startswith('temp_')]
    nauka = cechy.dropna()
    for nazwa, lista, cel in [('produkcja', CECHY_PRODUKCJA, 'sma_kwh'), ('zuzycie_jutro', CECHY_ZUZYCIE_JUTRO, 'zuzycie_kwh'),
                              ('zuzycie_pogoda', bez_pompy, 'zuzycie_kwh')]:
        joblib.dump({'model': LinearRegression().fit(nauka[lista], nauka[cel]), 'cechy': lista}, modele / f'{nazwa}.joblib')
    opis = {'produkcja': {'MAE_ostatni_rok': 1.9}, 'zuzycie_jutro': {'MAE_ostatni_rok': 4.1}, 'zuzycie_pogoda': {'MAE_ostatni_rok': 4.4}}
    (modele / 'metadata.json').write_text(json.dumps(opis), encoding='utf-8')
    return p


@pytest.fixture
def prognoza(projekt, monkeypatch):
    monkeypatch.delenv('ENERGIA_RAW_DIR', raising=False)
    monkeypatch.setattr(Prognoza, 'dzisiaj', lambda self: DZISIAJ)
    return Prognoza(projekt)


@pytest.fixture
def klient(prognoza, monkeypatch):
    monkeypatch.setattr('api.main.Prognoza', lambda: prognoza)
    with TestClient(app) as k:
        yield k
