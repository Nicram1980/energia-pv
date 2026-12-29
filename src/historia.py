"""Dzienna produkcja obu instalacji i zużycie energii oraz daty ostatnich danych z każdego źródła."""
import json

import pandas as pd
import yaml

from src.biezace import sma_5min, zuzycie_biezace
from src.data_loader import wczytaj_energa

MIN_POMIAROW_SMA = 270      # doba ma 288 pomiarów pięciominutowych, a przy zmianie czasu 276 lub 300


def _sma_biezace(raw, strefa, od, do):
    plik = raw / 'sma_5min.csv'
    if od >= do or not plik.exists():
        return pd.Series(dtype=float)
    pomiary = sma_5min(plik, od.tz_localize(strefa)).tz_convert(strefa) / 1000
    dni = pomiary.resample('D').agg(['sum', 'count'])
    dni.index = dni.index.tz_localize(None)
    return dni.loc[dni['count'] >= MIN_POMIAROW_SMA, 'sum'].loc[:do - pd.Timedelta(days=1)]


def _oddanie(raw, strefa, cechy):
    if 'oddanie_kwh' in cechy:
        return cechy['oddanie_kwh']
    if not (raw / 'energa_godzinowe.csv').exists():
        return None
    dni = wczytaj_energa(raw / 'energa_godzinowe.csv')['oddanie_kwh'].tz_convert(strefa).resample('D').sum(min_count=23)
    return dni.set_axis(dni.index.tz_localize(None))


def historia(prognoza):
    """Pełne dni do wczoraj. Brak pomiaru to NaN, nigdy zero. `produkcja` jest sumą działających instalacji."""
    return prognoza.z_pamieci('historia', lambda: _historia(prognoza)).copy()


def _historia(prognoza):
    dzisiaj, wczoraj = prognoza.dzisiaj(), prognoza.dzisiaj() - pd.Timedelta(days=1)
    cechy = pd.read_csv(prognoza.dane / 'cechy_dzienne.csv', index_col=0, parse_dates=True)
    kolejny = {k: cechy[k].last_valid_index() + pd.Timedelta(days=1) for k in ('sma_kwh', 'zuzycie_kwh')}
    dni = pd.DataFrame(index=pd.date_range(cechy.index.min(), wczoraj, name='dzień'))
    dni['sma'] = cechy['sma_kwh'].reindex(dni.index).combine_first(
        _sma_biezace(prognoza.raw, prognoza.strefa, kolejny['sma_kwh'], dzisiaj).reindex(dni.index))
    dni['zuzycie'] = cechy['zuzycie_kwh'].reindex(dni.index).combine_first(
        zuzycie_biezace(prognoza.raw, prognoza.strefa, kolejny['zuzycie_kwh'], dzisiaj).reindex(dni.index))

    oddane = _oddanie(prognoza.raw, prognoza.strefa, cechy)
    if oddane is not None:
        dni['oddanie'] = oddane.reindex(dni.index)
    plik = prognoza.raw / 'solarman_dzienne.csv'
    if not plik.exists():
        dni['produkcja'] = dni['sma']
        return dni
    afore = pd.read_csv(plik, sep=';', index_col=0, parse_dates=True)['produkcja_kwh']
    cfg = yaml.safe_load((prognoza.projekt / 'config' / 'config.yaml').read_text(encoding='utf-8'))
    start = pd.Timestamp(cfg['instalacje']['afore']['start']) if 'instalacje' in cfg else afore.index.min()
    dni['afore'] = afore.reindex(dni.index).where(dni.index >= start)
    dni['produkcja'] = dni['sma'] + dni['afore'].where(dni.index >= start, 0)
    return dni


def miesiecznie(dni):
    """Sumy miesięczne oraz liczba dni z pomiarem. Miesiąc bez pomiarów pozostaje pusty."""
    kolumny = list(dni)
    sumy = dni.resample('MS').sum(min_count=1)
    return sumy.join(dni.notna().resample('MS').sum().add_prefix('dni_'))[kolumny + [f'dni_{k}' for k in kolumny]]


def _ostatni_czas(plik, kolumna):
    dane = pd.read_csv(plik, sep=';', dtype=str).dropna(subset=[kolumna])
    return None if dane.empty else pd.Timestamp(dane.iloc[-1, 0]).tz_localize(None)


def _ostatni_dzien_pompy(folder, ile=120):
    for p in sorted(folder.glob('*.json'), reverse=True)[:ile]:
        if any(json.loads(p.read_text(encoding='utf-8')).values()):
            return pd.Timestamp(p.stem)
    return None


def ostatnie_dane(raw):
    """Data ostatnich danych z każdego dostępnego źródła."""
    pliki = {'Energa (pobór i oddanie)': ('energa_godzinowe.csv', 'pobor_kwh'), 'SMA': ('sma_5min.csv', 'produkcja_wh'),
             'Afore': ('solarman_dzienne.csv', 'produkcja_kwh'), 'Pogoda (pomiary)': ('pogoda_godzinowa.csv', 'temperatura_c'),
             'Pogoda (prognoza)': ('pogoda_prognoza.csv', 'temperatura_c')}
    wynik = {n: _ostatni_czas(raw / p, k) for n, (p, k) in pliki.items() if (raw / p).exists()}
    if (raw / 'econet_surowe_2').is_dir():
        wynik['Pompa ciepła'] = _ostatni_dzien_pompy(raw / 'econet_surowe_2')
    return wynik
