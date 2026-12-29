"""Energia oddana do sieci: dzienna produkcja pomniejszona o część zużytą na miejscu.

W każdej godzinie dom zużywa na miejscu najwyżej tyle, ile w tym czasie potrzebuje. Autokonsumpcja rośnie więc
z produkcją coraz wolniej. Dwa parametry (a, b) dobiera się do zmierzonej energii oddanej do sieci:

    pobór domu w godzinie słonecznej  K = a + b · zużycie dzienne
    autokonsumpcja = K · H · (1 − exp(−produkcja / (K · H))),   H: liczba godzin ze słońcem

Uruchomienie z folderu projektu (dobór parametrów i ocena):  python -m src.oddanie
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

DNI_TESTU = 365


def oddanie(produkcja, zuzycie, godziny_slonca, a, b):
    produkcja = np.asarray(produkcja, dtype=float)
    limit = np.maximum(a + b * np.asarray(zuzycie, dtype=float), 0.05) * np.maximum(np.asarray(godziny_slonca, dtype=float), 1)
    return produkcja - limit * (1 - np.exp(-produkcja / limit))


def dopasuj(dni):
    """Parametry o najmniejszym średnim błędzie bezwzględnym (przeszukanie siatki, potem jej zagęszczenie)."""
    dni = dni.dropna(subset=['produkcja_kwh', 'zuzycie_kwh', 'oddanie_kwh', 'godziny_slonca'])

    def blad(a, b):
        return np.abs(oddanie(dni['produkcja_kwh'], dni['zuzycie_kwh'], dni['godziny_slonca'], a, b) - dni['oddanie_kwh']).mean()

    a, b, krok_a, krok_b = 0.5, 0.025, 0.1, 0.005
    for _ in range(4):
        siatka = [(max(a + i * krok_a, 0), max(b + j * krok_b, 0)) for i in range(-5, 6) for j in range(-5, 6)]
        a, b = min(siatka, key=lambda p: blad(*p))
        krok_a, krok_b = krok_a / 4, krok_b / 4
    return {'a': round(a, 4), 'b': round(b, 5)}


def tabela_dzienna(projekt):
    """Zmierzone wartości dzienne: produkcja obu instalacji, zużycie i oddanie."""
    dane = Path(projekt) / 'data' / 'processed'
    cfg = yaml.safe_load((Path(projekt) / 'config' / 'config.yaml').read_text(encoding='utf-8'))
    dni = pd.read_csv(dane / 'cechy_dzienne.csv', index_col=0, parse_dates=True)
    godziny = pd.read_csv(dane / 'godzinowe.csv', index_col=0, parse_dates=True)[['pobor_kwh', 'oddanie_kwh']].tz_convert(cfg['strefa'])
    siec = godziny.resample('D').sum(min_count=23)
    siec.index = siec.index.tz_localize(None)
    dni = dni.join(siec)
    dni['produkcja_kwh'] = dni['zuzycie_kwh'] - dni['pobor_kwh'] + dni['oddanie_kwh']
    return dni


def ocen(dni):
    """Średni błąd na ostatnich 365 dniach: modele i parametry uczone tylko na dniach wcześniejszych, co 30 dni."""
    from src.features import CECHY_PRODUKCJA, CECHY_ZUZYCIE
    from src.ucz import boosting, ridge
    bez_pompy = [c for c in CECHY_ZUZYCIE if not c.startswith('temp_')]
    pelne = dni.dropna(subset=['oddanie_kwh', 'produkcja_kwh', 'zuzycie_kwh', *CECHY_PRODUKCJA, *bez_pompy])
    wynik = []
    for start in range(len(pelne) - DNI_TESTU, len(pelne), 30):
        test = pelne.iloc[start:start + 30]
        nauka = dni[dni.index < test.index[0]]
        prod, zuz = nauka.dropna(subset=['sma_kwh', *CECHY_PRODUKCJA]), nauka.dropna(subset=['zuzycie_kwh', *bez_pompy])
        p = boosting().fit(prod[CECHY_PRODUKCJA], prod['sma_kwh']).predict(test[CECHY_PRODUKCJA]).clip(0)
        p = p * test['produkcja_kwh'].sum() / test['sma_kwh'].sum()           # udział drugiej instalacji
        z = ridge().fit(zuz[bez_pompy], zuz['zuzycie_kwh']).predict(test[bez_pompy]).clip(0)
        wynik.append(pd.DataFrame({'prognoza': oddanie(p, z, test['godziny_slonca'], **dopasuj(nauka)), 'pomiar': test['oddanie_kwh'],
                                   'naiwna': pelne['oddanie_kwh'].shift(1).reindex(test.index)}))
    w = pd.concat(wynik)
    return {n: round(float((w[n] - w['pomiar']).abs().mean()), 2) for n in ('prognoza', 'naiwna')}


if __name__ == '__main__':
    projekt = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
    tabela = tabela_dzienna(projekt)
    bledy = ocen(tabela)
    opis = {**dopasuj(tabela), 'MAE_ostatni_rok': bledy['prognoza'], 'MAE_naiwna': bledy['naiwna'],
            'dni_nauki': int(tabela['oddanie_kwh'].notna().sum())}
    (projekt / 'data' / 'processed' / 'oddanie.json').write_text(json.dumps(opis, indent=2), encoding='utf-8')
    print(opis)
