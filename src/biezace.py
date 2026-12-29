"""Najnowsze dane z bieżących plików: dzienne zużycie energii i obecne temperatury z pompy ciepła."""
import json

import pandas as pd

from src.data_loader import wczytaj_energa, wczytaj_pompe_dzienna, wczytaj_sma_5min

MIN_GODZIN_POMPY = 6
LIMIT_SMA_WH = 510          # falownik 6 kW w 5 minut daje najwyżej 500 Wh, wyższe odczyty są błędne (jak w 01_eda)


def sma_5min(plik, od):
    """Produkcja SMA [Wh] co 5 minut bez błędnych odczytów."""
    pomiary = wczytaj_sma_5min(plik, od)
    return pomiary.where(pomiary.between(0, LIMIT_SMA_WH))


def zuzycie_biezace(raw, strefa, od, do):
    """Zużycie [kWh] = pobór + produkcja obu instalacji - oddanie, dla pełnych dni od `od` do dnia przed `do`."""
    pliki = [raw / 'energa_godzinowe.csv', raw / 'sma_5min.csv', raw / 'solarman_dzienne.csv']
    if od >= do or not all(p.exists() for p in pliki):
        return pd.Series(dtype=float, name='zuzycie_kwh')
    start = od.tz_localize(strefa)
    energa = wczytaj_energa(pliki[0]).loc[start:, ['pobor_kwh', 'oddanie_kwh']].tz_convert(strefa)
    sma = sma_5min(pliki[1], start).tz_convert(strefa) / 1000
    afore = pd.read_csv(pliki[2], sep=';', index_col=0, parse_dates=True)['produkcja_kwh']

    def dziennie(dane, minimum):
        wynik = dane.resample('D').sum(min_count=minimum)
        wynik.index = wynik.index.tz_localize(None)
        return wynik

    if energa.empty or sma.empty:
        return pd.Series(dtype=float, name='zuzycie_kwh')
    siec = dziennie(energa, 23)
    zuzycie = siec['pobor_kwh'] - siec['oddanie_kwh'] + dziennie(sma, 1) + afore
    return zuzycie.loc[od:do - pd.Timedelta(days=1)].dropna().rename('zuzycie_kwh')


def obecne_temperatury(raw, strefa):
    """Temperatury z ostatniego dnia z co najmniej 6 godzinami pomiarów albo None.

    `dom`: średnia dobowa, `bufor`: 95. percentyl dobowy, czyli temperatura podczas grzania.
    """
    folder = raw / 'econet_surowe_2'
    if not folder.is_dir():
        return None
    for p in sorted(folder.glob('*.json'), reverse=True)[:120]:
        dane = json.loads(p.read_text(encoding='utf-8'))
        if not dane.get('Temp') or not dane.get('BHThc'):
            continue
        dom = pd.DataFrame(dane['Temp'], columns=['ts', 'wartosc'])
        godziny = pd.to_datetime(dom['ts'], unit='ms').dt.floor('h').nunique()
        srednia = pd.to_numeric(dom['wartosc'], errors='coerce').mean()
        if godziny < MIN_GODZIN_POMPY or pd.isna(srednia):
            continue
        bufor = wczytaj_pompe_dzienna(folder, {'BHThc': 'bufor'}, p.stem, strefa, p.stem)['bufor'].max()
        return {'dzien': pd.Timestamp(p.stem), 'dom': round(float(srednia), 1), 'bufor': round(float(bufor), 1)}
    return None
