"""Błąd prognozy zużycia w zależności od liczby dni, które minęły od ostatniego pomiaru.

W przeciwieństwie do notatnika 03 temperatury z pompy i zużycie z poprzednich dni są tu prognozowane,
tak jak w działającym API. Pogoda pochodzi z danych historycznych, a nie z prognozy.

Uruchomienie z folderu projektu:  python -m src.ocena_horyzontu
"""
import joblib
import pandas as pd
from sklearn.base import clone

from src.prognoza import MAX_DNI_BEZ_ZUZYCIA, PROJEKT, jednowatkowo, prognozuj_zuzycie

DNI_TESTU, KROK = 365, 30


def ocen_blok(dni, pelne, zapis, n):
    """Uczenie na pierwszych n dniach i prognozy startujące z kolejnych 30 dni (co drugi dzień)."""
    cechy = zapis['cechy']
    nauka = pelne.iloc[:n]
    model = jednowatkowo(clone(zapis['model']).fit(nauka[cechy], nauka['zuzycie_kwh']))
    wyniki = []
    for ostatni in pelne.index[n - 1:min(n + KROK, len(pelne)) - 1:2]:
        koniec = min(ostatni + pd.Timedelta(days=MAX_DNI_BEZ_ZUZYCIA), pelne.index[-1])
        dane = dni.loc[:koniec].copy()
        dane.loc[ostatni + pd.Timedelta(days=1):, ['zuzycie_kwh', 'temp_wew', 'temp_cwu']] = float('nan')
        prognoza = prognozuj_zuzycie(dane, model, cechy, koniec)
        blad = (prognoza - dni['zuzycie_kwh'].reindex(prognoza.index)).abs()
        wyniki.append(pd.DataFrame({'dni_od_pomiaru': range(1, len(blad) + 1), 'blad': blad.to_numpy()}))
    return pd.concat(wyniki)


def ocen():
    dni = pd.read_csv(PROJEKT / 'data' / 'processed' / 'cechy_dzienne.csv', index_col=0, parse_dates=True)
    zapis = joblib.load(PROJEKT / 'models' / 'zuzycie_jutro.joblib')
    pelne = dni.dropna(subset=zapis['cechy'] + ['zuzycie_kwh'])
    bloki = joblib.Parallel(n_jobs=-1)(joblib.delayed(ocen_blok)(dni, pelne, zapis, n)
                                       for n in range(len(pelne) - DNI_TESTU, len(pelne), KROK))
    return pd.concat(bloki).groupby('dni_od_pomiaru')['blad'].agg(MAE='mean', liczba='count').round(2)


if __name__ == '__main__':
    tabela = ocen()
    tabela.to_csv(PROJEKT / 'data' / 'processed' / 'blad_horyzont.csv')
    print(tabela)
