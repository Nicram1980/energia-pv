"""Uczenie modeli produkcji i zużycia na tabeli `cechy_dzienne.csv` wskazanego folderu.

Algorytmy są takie same jak wybrane w notatniku 03_modeling.

Uruchomienie z folderu projektu:  python -m src.ucz moj_dom
"""
import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor, VotingRegressor
from sklearn.linear_model import RidgeCV
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVR

from src.features import CECHY_PRODUKCJA, CECHY_ZUZYCIE, CECHY_ZUZYCIE_JUTRO
from src.ocena_horyzontu import ocen_blok

LOS = 42
MIN_DNI = 200


def boosting():
    return HistGradientBoostingRegressor(loss='absolute_error', learning_rate=0.05, max_iter=200, max_leaf_nodes=15, random_state=LOS)


def srednia_z_trzech():
    return VotingRegressor([('SVR', make_pipeline(StandardScaler(), SVR(C=30, epsilon=1))),
                            ('Las losowy', RandomForestRegressor(200, min_samples_leaf=3, random_state=LOS, n_jobs=-1)),
                            ('Boosting', boosting())])


def ridge():
    return make_pipeline(StandardScaler(), RidgeCV(np.logspace(-2, 3, 20)))


def zadania():
    """Modele: algorytm, funkcja tworząca model, cechy i przewidywana kolumna."""
    bez_pompy = [c for c in CECHY_ZUZYCIE if c not in ('temp_wew', 'temp_cwu')]
    return {'produkcja': ('Boosting', boosting, CECHY_PRODUKCJA, 'sma_kwh'),
            'zuzycie_jutro': ('Średnia z trzech', srednia_z_trzech, CECHY_ZUZYCIE_JUTRO, 'zuzycie_kwh'),
            'zuzycie_pogoda': ('Regresja (Ridge)', ridge, bez_pompy, 'zuzycie_kwh')}


def ucz(folder):
    """Uczy trzy modele i zapisuje je razem z opisem. Błąd mierzony jest na ostatnich 20% dni."""
    folder = Path(folder)
    dane_folder, modele = folder / 'data' / 'processed', folder / 'models'
    modele.mkdir(parents=True, exist_ok=True)
    cechy = pd.read_csv(dane_folder / 'cechy_dzienne.csv', index_col=0, parse_dates=True)
    dostepne = [c for c in cechy if cechy[c].notna().any()]         # temperatury z pompy są opcjonalne
    opis = {}
    for nazwa, (algorytm, zrob, lista, cel) in zadania().items():
        lista = [c for c in lista if c in dostepne]
        dane = cechy.dropna(subset=[*lista, cel])
        if len(dane) < MIN_DNI:
            raise ValueError(f'Za mało danych: {len(dane)} pełnych dni ({cel}), potrzeba co najmniej {MIN_DNI}.')
        n = int(len(dane) * 0.8)
        test = dane.iloc[n:]
        blad = (zrob().fit(dane[lista].iloc[:n], dane[cel].iloc[:n]).predict(test[lista]) - test[cel]).abs().mean()
        zapis = {'model': zrob().fit(dane[lista], dane[cel]), 'cechy': lista, 'algorytm': algorytm,
                 'dane_do': str(dane.index.max().date())}
        joblib.dump(zapis, modele / f'{nazwa}.joblib', compress=3)
        opis[nazwa] = {'algorytm': algorytm, 'cel': cel, 'cechy': lista, 'dni_nauki': len(dane),
                       'dane_od': str(dane.index.min().date()), 'dane_do': zapis['dane_do'], 'random_state': LOS,
                       'MAE_ostatni_rok': round(float(blad), 2)}
        if nazwa == 'zuzycie_jutro':
            horyzont = ocen_blok(cechy.assign(**{c: cechy.get(c, np.nan) for c in ('temp_wew', 'temp_cwu')}), dane, zapis, len(dane) - 30)
            horyzont.groupby('dni_od_pomiaru')['blad'].agg(MAE='mean', liczba='count').round(2).to_csv(dane_folder / 'blad_horyzont.csv')
    (modele / 'metadata.json').write_text(json.dumps(opis, ensure_ascii=False, indent=2), encoding='utf-8')
    return opis


if __name__ == '__main__':
    for nazwa, o in ucz(sys.argv[1] if len(sys.argv) > 1 else 'demo').items():
        print(f"{nazwa}: {o['algorytm']}, {o['dni_nauki']} dni, średni błąd {o['MAE_ostatni_rok']} kWh")
