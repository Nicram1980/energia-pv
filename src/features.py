"""Cechy (kolumny wejściowe) dla modeli produkcji i zużycia.

Jedno miejsce z liczeniem cech: korzystają z niego notatniki 02 i 03 oraz później API.
Dzięki temu model dostaje w prognozie dokładnie to samo, na czym się uczył.
"""
import numpy as np
import pandas as pd
from dateutil.easter import easter

START_SMA = pd.Timestamp('2020-06-30')  # pierwszy dzień w liczniku falownika
PROG_OGRZEWANIA = 15  # °C, powyżej tej średniej dobowej ogrzewanie nie pracuje

# Produkcja zależy tylko od pogody i pory roku, więc działa dla każdego dnia ze znaną pogodą.
CECHY_PRODUKCJA = [
    'slonce_kwh_m2', 'slonce_max_wm2', 'godziny_slonca', 'zachmurzenie_proc',
    'temperatura_c', 'opady_mm', 'pokrywa_sniegu_m', 'rok_sin', 'rok_cos',
    'lata_pracy', 'slonce_x_lata',
]

# Zużycie „z pogody i nastaw”: do prognoz na dowolny dzień i pytań „co, jeśli zmienię pompę”.
CECHY_ZUZYCIE = [
    'stopnie_ponizej_15', 'stopnie_wczoraj', 'temperatura_c', 'slonce_kwh_m2',
    'wolne', 'rok_sin', 'rok_cos', 'temp_wew', 'temp_cwu',
]

# Zużycie „na jutro”: dodatkowo wie, ile dom zużył ostatnio.
CECHY_ZUZYCIE_JUTRO = CECHY_ZUZYCIE + ['zuzycie_wczoraj', 'zuzycie_tydzien_temu', 'zuzycie_srednia_7']


def swieta(rok):
    """Zbiór świąt ustawowych w Polsce w danym roku."""
    stale = ['01-01', '01-06', '05-01', '05-03', '08-15', '11-01', '11-11', '12-25', '12-26']
    if rok >= 2025:
        stale.append('12-24')  # Wigilia jest dniem wolnym od 2025
    wielkanoc = pd.Timestamp(easter(rok))
    ruchome = [wielkanoc + pd.Timedelta(days=d) for d in (0, 1, 49, 60)]
    return {pd.Timestamp(f'{rok}-{d}') for d in stale} | set(ruchome)


def dodaj_kalendarz(df):
    """Pora roku jako punkt na kole oraz dni wolne (weekend albo święto)."""
    df = df.copy()
    kat = 2 * np.pi * df.index.dayofyear / 365.25
    df['rok_sin'], df['rok_cos'] = np.sin(kat), np.cos(kat)
    wszystkie = set().union(*(swieta(r) for r in df.index.year.unique()))
    df['wolne'] = ((df.index.dayofweek >= 5) | df.index.isin(list(wszystkie))).astype(int)
    return df


def dodaj_cechy(dni):
    """Tabela dzienna z 01b -> ta sama tabela z kompletem cech. Indeks: kolejne dni bez dziur."""
    brak = pd.date_range(dni.index.min(), dni.index.max()).difference(dni.index)
    if len(brak):
        raise ValueError(f'Brakuje dni w tabeli: {len(brak)}, pierwszy {brak[0].date()}')
    df = dodaj_kalendarz(dni)
    df['stopnie_ponizej_15'] = (PROG_OGRZEWANIA - df['temperatura_c']).clip(lower=0)
    # spadek wydajności instalacji w kolejnych latach
    df['lata_pracy'] = (df.index - START_SMA).days / 365.25
    df['slonce_x_lata'] = df['slonce_kwh_m2'] * df['lata_pracy']
    df['stopnie_wczoraj'] = df['stopnie_ponizej_15'].shift(1)
    if 'zuzycie_kwh' in df:
        df['zuzycie_wczoraj'] = df['zuzycie_kwh'].shift(1)
        df['zuzycie_tydzien_temu'] = df['zuzycie_kwh'].shift(7)
        # shift(1) przed średnią: dzisiejsze zużycie nie może trafić do cechy
        df['zuzycie_srednia_7'] = df['zuzycie_kwh'].shift(1).rolling(7, min_periods=5).mean()
    return df
