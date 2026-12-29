"""Wczytywanie i czyszczenie danych źródłowych.

Każda funkcja zwraca dane z indeksem czasu: w UTC dla pomiarów godzinowych i pięciominutowych,
bez strefy dla wartości dziennych.
"""
import json

import numpy as np
import pandas as pd

MIESIACE = {'sty': '01', 'lut': '02', 'mar': '03', 'kwi': '04', 'maj': '05', 'cze': '06',
            'lip': '07', 'sie': '08', 'wrz': '09', 'paź': '10', 'lis': '11', 'gru': '12'}
WZOR_NIEPEWNY = r'^\d\d\.(sty|lut|mar|kwi|maj|cze|lip|sie|wrz)$'
CZUJNIKI_POMPY = {'dzTemp': 'temp_zew', 'Temp': 'temp_wew', 'CWUTc': 'temp_cwu'}


def napraw_excel(tekst):
    """Przywraca liczby zamienione przez arkusz na daty: '01.cze' -> 1.06, 'kwi.25' -> 4.25."""
    if pd.isna(tekst):
        return np.nan
    przed, _, po = str(tekst).partition('.')
    if przed in MIESIACE:
        return float(f'{int(MIESIACE[przed])}.{po}')
    if po in MIESIACE:
        return float(f'{int(przed)}.{MIESIACE[po]}')
    return float(tekst)


def wczytaj_energa(plik):
    """Godzinowy pobór i oddanie energii [kWh] na pełnej osi czasu."""
    surowe = pd.read_csv(plik, sep=';', dtype=str)
    kolumny = ['pobor_kwh', 'oddanie_kwh']
    df = surowe[kolumny].map(napraw_excel)
    df['excel_niepewne'] = surowe[kolumny].apply(lambda s: s.str.match(WZOR_NIEPEWNY, na=False)).any(axis=1)
    df.index = pd.DatetimeIndex(pd.to_datetime(surowe['czas'], utc=True), name='czas_utc')
    df = df[~df.index.duplicated()].sort_index()
    return df.reindex(pd.date_range(df.index.min(), df.index.max(), freq='h', name='czas_utc'))


def wczytaj_sma_5min(plik, start):
    """Produkcja SMA [Wh] w krokach pięciominutowych od podanej daty."""
    df = pd.read_csv(plik, sep=';')
    df['czas_utc'] = pd.to_datetime(df['czas'], utc=True)
    return df.loc[df['czas_utc'] >= start].set_index('czas_utc')['produkcja_wh']


def wczytaj_sma_portal(folder):
    """Dzienna produkcja SMA [kWh] z plików miesięcznych Sunny Portal."""
    czesci = [pd.read_csv(p, sep=';', skiprows=1, header=None, names=['data', 'kwh'], decimal=',', encoding='utf-8-sig')
              for p in sorted(folder.glob('Energia_i_moc_*.csv'))]
    df = pd.concat(czesci, ignore_index=True).dropna(subset=['kwh'])
    df['data'] = pd.to_datetime(df['data'], format='mixed', dayfirst=True)
    return df.drop_duplicates(subset='data').set_index('data').sort_index()['kwh']


def wczytaj_licznik_sma(folder):
    """Stan licznika falownika SMA [Wh], jeden odczyt na dzień."""
    df = pd.read_csv(next(folder.glob('SUNNY_TRIPOWER*Daily*.csv')), skiprows=9, header=None, usecols=[0, 1],
                     names=['data', 'licznik_wh'], na_values='NaN')
    df['data'] = pd.to_datetime(df['data'], format='%d.%m.%Y %H:%M:%S')
    return df.set_index('data')['licznik_wh']


def wczytaj_afore(plik, krok_max_h=5 / 60):
    """Energia Afore [kWh] na godzinę, obliczona z mocy chwilowej [W]."""
    df = pd.read_csv(plik, sep=';')
    df['czas_utc'] = pd.to_datetime(df['czas'], utc=True)
    moc = df.sort_values('czas_utc').set_index('czas_utc')['moc_w']
    krok_h = moc.index.to_series().diff().shift(-1).dt.total_seconds() / 3600
    energia_wh = moc * krok_h.clip(upper=krok_max_h)
    return (energia_wh.resample('h').sum(min_count=1) / 1000).rename('afore_kwh')


def wczytaj_pompe(folder_stary, folder_nowy, wymiana):
    """Średnie godzinowe temperatury z pompy ciepła [°C] oraz liczba plików: wszystkich i pustych.

    Do dnia wymiany urządzenia używany jest pierwszy folder, od dnia wymiany drugi.
    """
    pliki = [p for p in sorted(folder_stary.glob('*.json')) if p.stem < wymiana]
    pliki += [p for p in sorted(folder_nowy.glob('*.json')) if p.stem >= wymiana]
    czesci, puste = [], 0
    for p in pliki:
        dane = json.loads(p.read_text(encoding='utf-8'))
        if not any(dane.values()):
            puste += 1
            continue
        for czujnik, nazwa in CZUJNIKI_POMPY.items():
            if dane.get(czujnik):
                czesci.append(pd.DataFrame(dane[czujnik], columns=['ts', 'wartosc']).assign(czujnik=nazwa))
    df = pd.concat(czesci, ignore_index=True)
    df['wartosc'] = pd.to_numeric(df['wartosc'], errors='coerce')
    df['czas_utc'] = pd.to_datetime(df['ts'], unit='ms', utc=True)
    tabela = df.pivot_table(index=pd.Grouper(key='czas_utc', freq='h'), columns='czujnik', values='wartosc', aggfunc='mean')
    tabela.columns.name = None
    return tabela[list(CZUJNIKI_POMPY.values())], len(pliki), puste


def wczytaj_pompe_dzienna(folder, czujniki, od, strefa, do='9999'):
    """Temperatury z pompy podczas pracy [°C]: dla każdego dnia 95. percentyl średnich dziesięciominutowych."""
    czesci = []
    for p in sorted(folder.glob('*.json')):
        if od <= p.stem <= do:
            dane = json.loads(p.read_text(encoding='utf-8'))
            czesci += [pd.DataFrame(dane[c], columns=['ts', 'wartosc']).assign(czujnik=nazwa)
                       for c, nazwa in czujniki.items() if dane.get(c)]
    df = pd.concat(czesci, ignore_index=True)
    df['wartosc'] = pd.to_numeric(df['wartosc'], errors='coerce')
    df['czas'] = pd.to_datetime(df['ts'], unit='ms', utc=True).dt.tz_convert(strefa)
    tabela = df.pivot_table(index=pd.Grouper(key='czas', freq='10min'), columns='czujnik', values='wartosc', aggfunc='mean')
    dziennie = tabela.groupby(tabela.index.date).quantile(0.95)
    dziennie.index = pd.DatetimeIndex(dziennie.index, name='data')
    dziennie.columns.name = None
    return dziennie[list(czujniki.values())]
