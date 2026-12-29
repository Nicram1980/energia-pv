"""Uczenie modeli na nowych danych, osobno od modeli z pracy.

Ostatnie 30 dni służą do porównania i nie widział ich żaden z modeli: ani obecny, ani nowy. Nowy model zastępuje obecny
tylko wtedy, gdy ma na nich mniejszy średni błąd, i dopiero wtedy jest uczony na wszystkich danych.
Każda wersja trafia do osobnego podfolderu `modele_biezace`. Folder `models` i dane do pracy nie są zmieniane.
"""
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import joblib
import pandas as pd

from src.data_loader import CZUJNIKI_POMPY
from src.features import dodaj_cechy
from src.historia import historia
from src.okres import POGODA
from src.pogoda import pogoda_dzienna, wczytaj_pogode
from src.ucz import MIN_DNI, zadania

DNI_TESTU, MIN_NOWYCH = 30, 30          # dni do porównania oraz dodatkowe dni do nauki
MIN_GODZIN_POMPY = 12
FOLDER = 'modele_biezace'


def aktywna_wersja(projekt):
    """Folder używanej wersji modeli albo None, gdy używane są modele z pracy."""
    plik = Path(projekt) / FOLDER / 'aktywna.json'
    if not plik.exists():
        return None
    wersja = json.loads(plik.read_text(encoding='utf-8'))['wersja']
    return plik.parent / wersja if wersja and (plik.parent / wersja / 'metadata.json').exists() else None


def ustaw_wersje(projekt, wersja):
    folder = Path(projekt) / FOLDER
    folder.mkdir(exist_ok=True)
    (folder / 'aktywna.json').write_text(json.dumps({'wersja': wersja}), encoding='utf-8')


def cofnij(projekt):
    """Powrót do wersji używanej przed ostatnią zmianą. Pliki obecnej wersji pozostają na dysku."""
    obecna = aktywna_wersja(projekt)
    if obecna is not None:
        ustaw_wersje(projekt, json.loads((obecna / 'metadata.json').read_text(encoding='utf-8'))['poprzednia_wersja'])


def _temperatury_pompy(raw, strefa, od):
    """Średnia dobowa ze średnich godzinowych, dla dni z co najmniej 12 godzinami pomiarów."""
    czujniki = {k: v for k, v in CZUJNIKI_POMPY.items() if v in ('temp_wew', 'temp_cwu')}
    sumy = {nazwa: defaultdict(lambda: [0.0, 0]) for nazwa in czujniki.values()}
    folder = raw / 'econet_surowe_2'
    for p in folder.glob('*.json') if folder.is_dir() else []:
        if p.stem < od:
            continue
        dane = json.loads(p.read_text(encoding='utf-8'))
        for czujnik, nazwa in czujniki.items():
            for ts, wartosc in dane.get(czujnik) or []:
                if wartosc is not None:
                    pozycja = sumy[nazwa][ts // 3_600_000]
                    pozycja[0] += float(wartosc)
                    pozycja[1] += 1
    wynik = pd.DataFrame(columns=list(sumy), dtype=float)
    for nazwa, godziny in sumy.items():
        if godziny:
            s = pd.Series({pd.Timestamp(h * 3600, unit='s', tz='UTC'): a / n for h, (a, n) in godziny.items()}).sort_index().tz_convert(strefa)
            dni = s.resample('D').mean().where(s.resample('D').count() >= MIN_GODZIN_POMPY)
            wynik = wynik.reindex(wynik.index.union(dni.index.tz_localize(None)))
            wynik[nazwa] = dni.set_axis(dni.index.tz_localize(None))
    return wynik


def tabela_biezaca(prognoza):
    """Tabela z pracy uzupełniona o nowsze pełne dni z pobranych danych."""
    cechy = pd.read_csv(prognoza.dane / 'cechy_dzienne.csv', index_col=0, parse_dates=True)
    od, wczoraj = cechy.index.max() + pd.Timedelta(days=1), prognoza.dzisiaj() - pd.Timedelta(days=1)
    pogoda = wczytaj_pogode(prognoza.raw / 'pogoda_godzinowa.csv')
    nowe = pogoda_dzienna(pogoda.loc[pogoda.index >= od.tz_localize(prognoza.strefa)], prognoza.strefa).loc[od:wczoraj, POGODA]
    if nowe.empty:
        return cechy
    h = historia(prognoza)
    nowe['sma_kwh'], nowe['zuzycie_kwh'] = h['sma'].reindex(nowe.index), h['zuzycie'].reindex(nowe.index).where(h['sma'].reindex(nowe.index).notna())
    nowe = nowe.join(_temperatury_pompy(prognoza.raw, prognoza.strefa, str(od.date())))
    wspolne = pd.concat([cechy.loc[od - pd.Timedelta(days=10):, nowe.columns.intersection(cechy.columns)], nowe])
    return pd.concat([cechy, dodaj_cechy(wspolne).loc[od:]])


def nowe_dni(tabela, zapis, cel):
    """Pełne dni, których obecny model nie widział."""
    pelne = tabela.dropna(subset=[*zapis['cechy'], cel])
    return pelne[pelne.index > pd.Timestamp(zapis['dane_do'])]


def stan(tabela, modele):
    """Liczba nowych dni i liczba dni brakujących do porównania, osobno dla każdego modelu."""
    wynik = {}
    for nazwa, (_, _, _, cel) in zadania().items():
        ile = len(nowe_dni(tabela, modele[nazwa], cel))
        wynik[nazwa] = {'nowe_dni': ile, 'brakuje': max(DNI_TESTU + MIN_NOWYCH - ile, 0)}
    return wynik


def porownaj(tabela, modele):
    """Błąd obecnego i nowego modelu na tych samych ostatnich 30 dniach. Zwraca wyniki i modele do zamiany."""
    wyniki, lepsze = {}, {}
    for nazwa, (algorytm, zrob, _, cel) in zadania().items():
        obecny = modele[nazwa]
        nowe, cechy = nowe_dni(tabela, obecny, cel), obecny['cechy']
        if len(nowe) < DNI_TESTU + MIN_NOWYCH:
            continue
        test, pelne = nowe.iloc[-DNI_TESTU:], tabela.dropna(subset=[*cechy, cel])
        nauka = pelne[pelne.index < test.index[0]]
        if len(nauka) < MIN_DNI:
            continue
        blad = {'obecny': (obecny['model'].predict(test[cechy]) - test[cel]).abs().mean(),
                'nowy': (zrob().fit(nauka[cechy], nauka[cel]).predict(test[cechy]) - test[cel]).abs().mean()}
        zamiana = bool(blad['nowy'] < blad['obecny'])
        wyniki[nazwa] = {'blad_obecny': round(float(blad['obecny']), 2), 'blad_nowy': round(float(blad['nowy']), 2), 'zamiana': zamiana,
                         'test_od': str(test.index[0].date()), 'test_do': str(test.index[-1].date())}
        if zamiana:
            lepsze[nazwa] = ({'model': zrob().fit(pelne[cechy], pelne[cel]), 'cechy': cechy, 'algorytm': algorytm, 'dane_do': str(pelne.index.max().date())},
                             {'algorytm': algorytm, 'cel': cel, 'cechy': cechy, 'dni_nauki': len(pelne), 'dane_od': str(pelne.index.min().date()),
                              'dane_do': str(pelne.index.max().date()), 'MAE_ostatni_rok': None, 'MAE_test_30_dni': wyniki[nazwa]['blad_nowy']})
    return wyniki, lepsze


def doucz(prognoza):
    """Porównuje modele i zapisuje nową wersję, jeśli co najmniej jeden nowy model jest lepszy."""
    wyniki, lepsze = porownaj(tabela_biezaca(prognoza), prognoza.modele)
    if lepsze:
        obecna, wersja = aktywna_wersja(prognoza.projekt), datetime.now().strftime('%Y-%m-%d_%H%M%S')
        folder = prognoza.projekt / FOLDER / wersja
        folder.mkdir(parents=True)
        opis = {k: v for k, v in prognoza.opis.items() if k in prognoza.modele}
        for nazwa, zapis in prognoza.modele.items():
            if nazwa in lepsze:
                zapis, nowy_opis = lepsze[nazwa]
                opis[nazwa] = {**nowy_opis, 'MAE_ostatni_rok': prognoza.opis[nazwa]['MAE_ostatni_rok']}
            joblib.dump(zapis, folder / f'{nazwa}.joblib', compress=3)
        opis['poprzednia_wersja'] = None if obecna is None else obecna.name
        (folder / 'metadata.json').write_text(json.dumps(opis, ensure_ascii=False, indent=2), encoding='utf-8')
        ustaw_wersje(prognoza.projekt, wersja)
    return wyniki
