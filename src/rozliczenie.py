"""Rozliczenie prosumenta w systemie opustów: ile oddanej energii można odebrać i ile trzeba dokupić.

Zasady odczytane z faktur:
- pobór i oddanie bilansuje się w każdej godzinie,
- z nadwyżki oddanej do sieci można odebrać 80% (instalacja do 10 kW) lub 70% (powyżej 10 kW),
- najpierw zużywana jest najstarsza energia z magazynu w sieci, a niewykorzystana przepada po 12 miesiącach.

Uruchomienie z folderu projektu (dobór parametrów i porównanie z pomiarami):  python -m src.rozliczenie
"""
import json
import sys
from pathlib import Path

import pandas as pd
import yaml

from src.data_loader import wczytaj_energa
from src.oddanie import dopasuj, tabela_dzienna
from src.okres import MIN_LAT, POGODA, warianty

WAZNOSC_MIESIECY = 12
VAT, AKCYZA = 1.23, 0.005      # akcyza netto [zł/kWh]


def wspolczynnik_opustu(moc_kw):
    """Ile kWh można odebrać za 1 kWh oddaną do sieci. Liczy się łączna moc wszystkich instalacji."""
    return 0.8 if moc_kw <= 10 else 0.7


def bilans_godzinowy(godziny, strefa):
    """Dzienne sumy godzinowych sald: `pobor` (saldo dodatnie) i `nadwyzka` (saldo ujemne)."""
    saldo = godziny['pobor_kwh'] - godziny['oddanie_kwh']
    lokalnie = pd.DataFrame({'pobor': saldo.clip(lower=0), 'nadwyzka': (-saldo).clip(lower=0)}).tz_convert(strefa)
    dni = lokalnie.resample('D').sum(min_count=23)
    return dni.set_axis(dni.index.tz_localize(None))


def rozlicz(dni, wspolczynnik, okres_miesiecy=2, magazyn=()):
    """Kolejne okresy rozliczeniowe. `dni`: pobór i nadwyżka, `magazyn`: lista (data wprowadzenia, kWh)."""
    magazyn = [[pd.Timestamp(d), float(k)] for d, k in magazyn if k > 0]
    wiersze, poczatek = [], dni.index[0]
    while poczatek <= dni.index[-1]:
        koniec = poczatek + pd.DateOffset(months=okres_miesiecy) - pd.Timedelta(days=1)
        pobor, nadwyzka = dni.loc[poczatek:koniec, ['pobor', 'nadwyzka']].sum()
        przepada = sum(k for d, k in magazyn if d + pd.DateOffset(months=WAZNOSC_MIESIECY) < koniec)
        magazyn = [[d, k] for d, k in magazyn if d + pd.DateOffset(months=WAZNOSC_MIESIECY) >= koniec]
        magazyn.append([koniec, nadwyzka * wspolczynnik])
        brakuje = pobor
        for partia in magazyn:                                  # od najstarszej
            uzyte = min(partia[1], brakuje)
            partia[1] -= uzyte
            brakuje -= uzyte
        magazyn = [p for p in magazyn if p[1] > 0]
        wiersze.append({'od': poczatek, 'do': min(koniec, dni.index[-1]), 'pobor': pobor, 'nadwyzka': nadwyzka, 'do_odbioru': nadwyzka * wspolczynnik,
                        'odebrane': pobor - brakuje, 'do_zakupu': brakuje, 'przepada': przepada, 'magazyn': sum(k for _, k in magazyn)})
        poczatek = koniec + pd.Timedelta(days=1)
    return pd.DataFrame(wiersze)


def koszt(okres, sprzedaz, dystrybucja):
    """Kwota brutto jednej faktury [zł]. Stawki netto dystrybucji to średnia stawek obowiązujących w miesiącach okresu.

    Od energii kupionej: cena energii, opłata sieciowa zmienna i jakościowa. Od całego poboru: opłata OZE i kogeneracyjna.
    Od energii odebranej z magazynu: akcyza. Opłaty miesięczne nie zależą od zużycia.
    """
    miesiace = pd.date_range(okres['od'], okres['do'], freq='MS')
    stawki = pd.DataFrame([dystrybucja[max(d for d in dystrybucja if pd.Timestamp(d) <= m)] for m in miesiace]).mean()
    stale = len(miesiace) * (sprzedaz['miesiecznie'] + stawki['stala'] + stawki['mocowa'])
    kupiona = okres['do_zakupu'] * (sprzedaz['energia'] + stawki['zmienna'] + stawki['jakosciowa'])
    pobrana = okres['pobor'] * (stawki['oze'] + stawki['kogeneracyjna']) + (okres['pobor'] - okres['do_zakupu']) * AKCYZA
    return {'stale': VAT * stale, 'razem': VAT * (stale + kupiona + pobrana)}


def koszty(p, wspolczynnik, sprzedaz, dystrybucja):
    """Kwoty faktur (średnia dla pogody z poprzednich lat) oraz sumy do wiosny i w pełnym roku z zakresem."""
    tabele = []
    for rok, dni in p['warianty'].items():
        t = rozlicz(dni, wspolczynnik, p['okres_miesiecy'], p['magazyn'])
        tabele.append(t.join(pd.DataFrame([koszt(o, sprzedaz, dystrybucja) for _, o in t.iterrows()])).assign(rok_pogody=rok))
    razem = pd.concat(tabele)

    def suma(t):
        s = t.groupby('rok_pogody')['razem'].sum()
        return {'zl': s.mean(), 'od': s.min(), 'do': s.max(), 'stale': t.groupby('rok_pogody')['stale'].sum().mean()}

    return {'faktury': razem.groupby('od')['razem'].mean(), 'zima': suma(razem[razem['od'] < p['wiosna']]), 'rok': suma(razem[razem['od'] >= p['wiosna']])}


def prognoza_rozliczenia(prognoza):
    """Dzienny pobór i nadwyżka dla każdego roku pogody: od ostatniej faktury do końca marca po następnej zimie."""
    calosc = yaml.safe_load((prognoza.projekt / 'config' / 'config.yaml').read_text(encoding='utf-8'))
    cfg, instalacje = calosc.get('rozliczenie'), calosc.get('instalacje')
    plik = prognoza.dane / 'rozliczenie.json'
    if not cfg or not instalacje or not plik.exists():
        return None
    par = json.loads(plik.read_text(encoding='utf-8'))
    poczatek, dzisiaj = pd.Timestamp(cfg['stan_na']) + pd.Timedelta(days=1), prognoza.dzisiaj()
    wiosna = pd.Timestamp(dzisiaj.year + (dzisiaj.month > 3), 4, 1)              # początek najbliższego pełnego roku rozliczeń
    dni = pd.date_range(poczatek, wiosna + pd.DateOffset(years=1) - pd.Timedelta(days=1))
    znana = prognoza.wczytaj_dni()
    historia = pd.read_csv(prognoza.dane / 'cechy_dzienne.csv', index_col=0, parse_dates=True)[POGODA]
    historia = historia.combine_first(znana.loc[:dzisiaj - pd.Timedelta(days=1), POGODA])
    w = warianty(historia, dni, prognoza.modele, par, prognoza.afore_do_sma() or 0, znana)
    if len(w) < MIN_LAT:
        return None
    pomiary, energa = pd.DataFrame(columns=['pobor', 'nadwyzka'], dtype=float), prognoza.raw / 'energa_godzinowe.csv'
    if energa.exists():
        pomiary = bilans_godzinowy(wczytaj_energa(energa), prognoza.strefa).loc[poczatek:dzisiaj - pd.Timedelta(days=1)]
    wynik = {}
    for rok, t in w.items():
        model = pd.DataFrame({'pobor': (t['zuzycie'] - t['produkcja'] + t['oddanie']).clip(lower=0), 'nadwyzka': t['oddanie']})
        wynik[rok] = pomiary.reindex(dni).combine_first(model)
    moc = sum(i['kwp'] for i in instalacje.values())
    return {'moc': moc, 'wspolczynnik': wspolczynnik_opustu(moc), 'warianty': wynik, 'wiosna': wiosna, 'okres_miesiecy': cfg['okres_miesiecy'], 'magazyn': [(cfg['stan_na'], cfg['magazyn_kwh'])], 'ceny': cfg.get('ceny')}


def podsumuj(p, wspolczynnik):
    """Zakup energii do wiosny i w następnym pełnym roku oraz średni przebieg okresów rozliczeniowych."""
    tabele = {rok: rozlicz(dni, wspolczynnik, p['okres_miesiecy'], p['magazyn']) for rok, dni in p['warianty'].items()}
    razem = pd.concat(tabele, names=['rok_pogody', 'nr'])
    zima, rok = razem[razem['od'] < p['wiosna']], razem[razem['od'] >= p['wiosna']]

    def opis(t, kolumna):
        s = t.groupby('rok_pogody')[kolumna].sum()
        return {'kwh': s.mean(), 'od': s.min(), 'do': s.max()}

    zapas = {r: t['magazyn'].iloc[-1] for r, t in tabele.items()}
    return {'zima': opis(zima, 'do_zakupu'), **{k: opis(rok, k) for k in ('do_zakupu', 'pobor', 'nadwyzka', 'do_odbioru', 'odebrane', 'przepada')},
            'zapas': sum(zapas.values()) / len(zapas), 'lata_bez_zakupu': int((rok.groupby('rok_pogody')['do_zakupu'].sum() < 1).sum()), 'lat': len(tabele),
            'okresy': razem.groupby('nr').agg({'od': 'first', 'do': 'first', **{k: 'mean' for k in ('pobor', 'nadwyzka', 'do_odbioru', 'odebrane', 'do_zakupu', 'magazyn')}})}


if __name__ == '__main__':
    projekt = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
    cfg = yaml.safe_load((projekt / 'config' / 'config.yaml').read_text(encoding='utf-8'))
    godziny = pd.read_csv(projekt / 'data' / 'processed' / 'godzinowe.csv', index_col=0, parse_dates=True)[['pobor_kwh', 'oddanie_kwh']]
    bilans = bilans_godzinowy(godziny, cfg['strefa'])
    tabela = tabela_dzienna(projekt).drop(columns='oddanie_kwh').join(bilans['nadwyzka'].rename('oddanie_kwh'))
    (projekt / 'data' / 'processed' / 'rozliczenie.json').write_text(json.dumps(dopasuj(tabela)), encoding='utf-8')
    print(rozlicz(bilans.loc['2025-04-01':'2026-11-30'], 0.8).to_string(float_format='{:.0f}'.format))
