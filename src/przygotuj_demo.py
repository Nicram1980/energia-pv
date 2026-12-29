"""Przygotowanie folderu `demo`: rzeczywista produkcja i pogoda, sztuczne zużycie energii.

Skrypt wymaga danych źródłowych. Uruchomienie z folderu projektu:  python -m src.przygotuj_demo
"""
import os
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from src.features import dodaj_cechy
from src.pogoda import pogoda_dzienna, wczytaj_pogode

PROJEKT = Path(__file__).resolve().parents[1]
DZIEN_DEMO = pd.Timestamp('2026-12-28')
OD_ZUZYCIA = '2024-11-18'
DNI_POGODY_GODZINOWEJ = 75


def sztuczne_zuzycie(dni, los):
    """Zużycie wymyślonego domu: stała część, ogrzewanie zależne od pogody, dni wolne i losowe odchylenia."""
    odchylenia = np.zeros(len(dni))
    for i, szum in enumerate(los.normal(0, 2.5, len(dni))):
        odchylenia[i] = szum + (0.4 * odchylenia[i - 1] if i else 0)
    zuzycie = 12 + 1.5 * dni['stopnie_ponizej_15'] - 0.3 * dni['slonce_kwh_m2'] + 1.5 * dni['wolne'] + odchylenia
    return zuzycie.clip(lower=5).round(1)


def przygotuj(raw, folder):
    cfg = yaml.safe_load((PROJEKT / 'config' / 'config.yaml').read_text(encoding='utf-8'))
    los = np.random.default_rng(cfg['random_state'])
    raw, folder = Path(raw), Path(folder)
    for podfolder in ('config', 'raw', 'data/processed', 'models'):
        (folder / podfolder).mkdir(parents=True, exist_ok=True)

    godzinowa = pd.concat([pd.read_csv(raw / p, sep=';') for p in ('pogoda_godzinowa.csv', 'pogoda_prognoza.csv')])
    kolumny = ['czas', 'temperatura_c', 'zachmurzenie_proc', 'opady_mm', 'pokrywa_sniegu_m',
               'promieniowanie_wschod_wm2', 'promieniowanie_zachod_wm2']
    data = pd.to_datetime(godzinowa['czas'].str[:10])
    ostatnie = godzinowa.loc[data >= DZIEN_DEMO - pd.Timedelta(days=DNI_POGODY_GODZINOWEJ), kolumny]
    data = pd.to_datetime(ostatnie['czas'].str[:10])
    ostatnie[data < DZIEN_DEMO].to_csv(folder / 'raw' / 'pogoda_godzinowa.csv', sep=';', index=False)
    ostatnie[data >= DZIEN_DEMO].to_csv(folder / 'raw' / 'pogoda_prognoza.csv', sep=';', index=False)
    pd.read_csv(raw / 'solarman_dzienne.csv', sep=';').to_csv(folder / 'raw' / 'solarman_dzienne.csv', sep=';', index=False)

    produkcja = pd.read_csv(PROJEKT / 'data' / 'processed' / 'cechy_dzienne.csv', index_col=0, parse_dates=True)['sma_kwh']
    dni = pogoda_dzienna(wczytaj_pogode(raw / 'pogoda_godzinowa.csv'), cfg['strefa']).loc[produkcja.index.min():produkcja.index.max()]
    dni = dodaj_cechy(dni.join(produkcja))
    dni['zuzycie_kwh'] = sztuczne_zuzycie(dni, los)
    dni.loc[:pd.Timestamp(OD_ZUZYCIA) - pd.Timedelta(days=1), 'zuzycie_kwh'] = np.nan
    dni['temp_wew'] = np.nan
    dni['temp_cwu'] = np.nan
    dni = dodaj_cechy(dni)
    dni.round(4).to_csv(folder / 'data' / 'processed' / 'cechy_dzienne.csv', index_label='data')

    wplyw = pd.read_csv(PROJEKT / 'data' / 'processed' / 'wplyw_nastaw.csv')
    wplyw[wplyw['okres'] == 'oba sezony'].round(2).to_csv(folder / 'data' / 'processed' / 'wplyw_nastaw.csv', index=False)
    for plik in ('oddanie.json', 'blad_okresu.json', 'rozliczenie.json'):
        shutil.copyfile(PROJEKT / 'data' / 'processed' / plik, folder / 'data' / 'processed' / plik)
    (folder / 'config' / 'config.yaml').write_text(
        f"raw_dir: raw\nstrefa: {cfg['strefa']}\ndzien: {DZIEN_DEMO.date()}\n"
        '# przykładowe wartości, nie pochodzą z pomiarów\ntemperatura_domu: 22.0\ntemperatura_bufora: 40.0\n'
        'rozliczenie:\n  stan_na: "2026-11-30"\n  magazyn_kwh: 0\n  okres_miesiecy: 2\n', encoding='utf-8')


if __name__ == '__main__':
    cfg = yaml.safe_load((PROJEKT / 'config' / 'config.yaml').read_text(encoding='utf-8'))
    przygotuj(os.environ.get('ENERGIA_RAW_DIR') or cfg['raw_dir'], PROJEKT / 'demo')
