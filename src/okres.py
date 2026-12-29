"""Prognoza na miesiąc, kwartał lub rok przy pogodzie z poprzednich lat.

Pogody na tak długi okres nie da się przewidzieć. Dla każdego roku z historii modele liczą więc osobny wariant:
ten sam okres z pogodą z tamtego roku. Wynikiem jest średnia wariantów i ich zakres poszerzony o 5% wartości prognozy.

Uruchomienie z folderu projektu (ocena na minionych okresach):  python -m src.okres
"""
import json
import sys
from pathlib import Path

import pandas as pd

from src.features import dodaj_cechy
from src.oddanie import dopasuj, oddanie, tabela_dzienna

POGODA = ['temperatura_c', 'slonce_kwh_m2', 'slonce_max_wm2', 'godziny_slonca', 'zachmurzenie_proc', 'opady_mm', 'pokrywa_sniegu_m']
MARGINES = 0.05
MIN_LAT = 3
DLUGOSCI = (1, 3, 12)                          # miesiąc, kwartał, rok
MIN_TESTOW = 4                                 # przy mniejszej liczbie okresów błędu nie można uogólniać
WIELKOSCI = {'produkcja': 'produkcja_kwh', 'zuzycie': 'zuzycie_kwh', 'oddanie': 'oddanie_kwh'}


def dni_z_roku(dni, rok):
    """Odpowiedniki dni w innym roku. Dla 29 lutego jest to 28 lutego."""
    przesuniecie = rok - dni[-1].year          # okres może obejmować dwa lata, np. 12.2026–02.2027
    return pd.DatetimeIndex([d + pd.DateOffset(years=przesuniecie) for d in dni])


def warianty(historia, dni, modele, oddanie_par=None, stosunek=0.0, znana=None):
    """Prognozy dzienne dla każdego roku pogody. `znana` to pogoda z prognozy i ma pierwszeństwo przed historią."""
    z_dniem_przed = pd.date_range(dni[0] - pd.Timedelta(days=1), dni[-1])
    pogoda = historia[POGODA].dropna()
    wynik = {}
    for rok in range(pogoda.index.min().year, dni[-1].year):
        zrodlowe = dni_z_roku(z_dniem_przed, rok)
        if not zrodlowe.isin(pogoda.index).all():
            continue
        w = pogoda.loc[zrodlowe].set_axis(z_dniem_przed)
        if znana is not None:
            w = znana[POGODA].reindex(z_dniem_przed).combine_first(w)
        x = dodaj_cechy(w).iloc[1:]
        p, z = modele['produkcja'], modele['zuzycie_pogoda']
        t = pd.DataFrame({'produkcja': p['model'].predict(x[p['cechy']]).clip(0) * (1 + stosunek),
                          'zuzycie': z['model'].predict(x[z['cechy']]).clip(0)}, index=dni)
        if oddanie_par:
            t['oddanie'] = oddanie(t['produkcja'], t['zuzycie'], x['godziny_slonca'], oddanie_par['a'], oddanie_par['b'])
        wynik[rok] = t
    return wynik


def podsumuj(sumy):
    """Średnia wariantów i zakres. `sumy`: wiersz to rok pogody, kolumna to wielkość."""
    wynik = {}
    for k in sumy:
        srednia, margines = sumy[k].mean(), MARGINES * sumy[k].mean()
        wynik[k] = {'kwh': float(srednia), 'od_kwh': float(max(sumy[k].min() - margines, 0)), 'do_kwh': float(sumy[k].max() + margines)}
    return wynik


def koniec_okresu(poczatek, miesiecy):
    return pd.Timestamp(poczatek) + pd.DateOffset(months=miesiecy) - pd.Timedelta(days=1)


def prognoza_okresu(prognoza, poczatek, miesiecy, pomiary):
    """Prognoza od pierwszego dnia miesiąca `poczatek` przez podaną liczbę miesięcy.

    Minione dni okresu są brane z `pomiary` (src.historia), a najbliższe dni z prognozy pogody.
    """
    poczatek = pd.Timestamp(poczatek).replace(day=1)
    dni = pd.date_range(poczatek, koniec_okresu(poczatek, miesiecy))
    if dni[-1] < prognoza.dzisiaj():
        raise ValueError('Ten okres już się skończył.')
    znana = prognoza.wczytaj_dni()
    historia = pd.read_csv(prognoza.dane / 'cechy_dzienne.csv', index_col=0, parse_dates=True)[POGODA]
    historia = historia.combine_first(znana.loc[:prognoza.dzisiaj() - pd.Timedelta(days=1), POGODA])
    w = warianty(historia, dni, prognoza.modele, prognoza.oddanie_par, prognoza.afore_do_sma() or 0, znana)
    if len(w) < MIN_LAT:
        raise ValueError(f'Potrzebna jest pogoda z co najmniej {MIN_LAT} poprzednich lat, a jest z {len(w)}.')
    zmierzone = pomiary.reindex(dni)
    pelne = {rok: pd.DataFrame({k: zmierzone[k].combine_first(t[k]) if k in zmierzone else t[k] for k in t}) for rok, t in w.items()}
    for t in pelne.values():
        if 'oddanie' in t:
            t['od_razu'] = (t['produkcja'] - t['oddanie']).clip(lower=0)
    miesiace = sum(t.resample('MS').sum() for t in pelne.values()) / len(pelne)
    return {'lata': sorted(w), 'dni_z_pomiarem': int(zmierzone[['produkcja', 'zuzycie']].notna().all(axis=1).sum()),
            'dni': len(dni), 'miesiace': miesiace, **podsumuj(pd.DataFrame({r: t.sum() for r, t in pelne.items()}).T)}


def ocen(dni, miesiecy, okres_testu=12):
    """Minione okresy prognozowane bez znajomości ich pogody, z modelami uczonymi tylko na wcześniejszych dniach.

    Okresy zaczynają się w kolejnych miesiącach, więc kwartały częściowo się pokrywają.
    """
    from src.features import CECHY_PRODUKCJA, CECHY_ZUZYCIE
    from src.ucz import boosting, ridge
    bez_pompy = [c for c in CECHY_ZUZYCIE if not c.startswith('temp_')]
    dni = dni.assign(produkcja_kwh=dni['produkcja_kwh'].fillna(dni['sma_kwh']))
    ostatni = dni[list(WIELKOSCI.values())].dropna().index.max()
    koniec = (ostatni + pd.Timedelta(days=1)).replace(day=1)
    wiersze = []
    for start in pd.date_range(koniec - pd.DateOffset(months=okres_testu), koniec - pd.DateOffset(months=miesiecy), freq='MS'):
        nauka, zakres = dni[dni.index < start], pd.date_range(start, koniec_okresu(start, miesiecy))
        prod, zuz = nauka.dropna(subset=['sma_kwh', *CECHY_PRODUKCJA]), nauka.dropna(subset=['zuzycie_kwh', *bez_pompy])
        modele = {'produkcja': {'model': boosting().fit(prod[CECHY_PRODUKCJA], prod['sma_kwh']), 'cechy': CECHY_PRODUKCJA},
                  'zuzycie_pogoda': {'model': ridge().fit(zuz[bez_pompy], zuz['zuzycie_kwh']), 'cechy': bez_pompy}}
        test = dni.loc[zakres]
        z_afore = test['produkcja_kwh'] > test['sma_kwh'] + 0.01             # dni pracy drugiej instalacji
        udzial = test.loc[z_afore, 'produkcja_kwh'].sum() / test.loc[z_afore, 'sma_kwh'].sum() - 1 if z_afore.any() else 0
        w = warianty(nauka, zakres, modele, dopasuj(nauka), z_afore * udzial)
        wynik = podsumuj(pd.DataFrame({r: t.sum() for r, t in w.items()}).T)
        for k, kolumna in WIELKOSCI.items():
            rok_temu = dni[kolumna].reindex(dni_z_roku(zakres, zakres[-1].year - 1)).sum(min_count=len(zakres))
            wiersze.append({'start': start.date(), 'wielkosc': k, 'pomiar': test[kolumna].sum(min_count=len(zakres)), **wynik[k], 'rok_temu': rok_temu})
    return pd.DataFrame(wiersze).dropna(subset=['pomiar'])


def bledy(tabela):
    opis = {}
    for k, t in tabela.groupby('wielkosc'):
        wspolne = t.dropna(subset=['rok_temu'])
        opis[k] = {'testow': len(t), 'blad_wzgledny_proc': round(float((t['kwh'] - t['pomiar']).abs().sum() / t['pomiar'].sum() * 100), 1),
                   'rok_temu_proc': round(float((wspolne['rok_temu'] - wspolne['pomiar']).abs().sum() / wspolne['pomiar'].sum() * 100), 1) if len(wspolne) else None,
                   'w_zakresie': int(t['pomiar'].between(t['od_kwh'], t['do_kwh']).sum())}
    return opis


if __name__ == '__main__':
    projekt = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
    dni_projektu, opis = tabela_dzienna(projekt), {}
    for n in DLUGOSCI:
        tabela = ocen(dni_projektu, n)
        print(tabela.round(0).to_string(index=False))
        opis[str(n)] = bledy(tabela)
    (projekt / 'data' / 'processed' / 'blad_okresu.json').write_text(json.dumps(opis, indent=2), encoding='utf-8')
    print(json.dumps(opis, indent=1))
