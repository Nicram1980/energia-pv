"""Tabela okresów rozliczeniowych z faktur Energi (PDF).

Uruchomienie z folderu projektu:  python -m src.faktury
Wymaga biblioteki pypdf i pliku data/processed/dzienne.csv (z notatnika 01_eda).
"""
import re
from pathlib import Path

import pandas as pd
import yaml

ODCZYT = re.compile(r'^\s*G\d+K?\s+(\d{8})\s+(\S+)\s+(\d\d\.\d\d\.\d{4})\s+(\d\d\.\d\d\.\d{4})\s+([\d ,]+?)\s+[A-Z]\s+1\s*$')


def liczba(czesci):
    return float(''.join(czesci).replace(',', '.'))


def podziel(tekst):
    """'5 402,229 6 772,044 1 369,815' -> możliwe trójki (stan początkowy, stan końcowy, różnica)."""
    t, wynik = tekst.split(), set()
    for i in range(1, len(t) - 1):
        for j in range(i + 1, len(t)):
            try:
                a, b, c = liczba(t[:i]), liczba(t[i:j]), liczba(t[j:])
            except ValueError:
                continue
            if abs(b - a - c) < 0.01:
                wynik.add((a, b, c))
    return sorted(wynik)


def czytaj_odczyty(folder):
    """Wszystkie odczyty liczników z faktur rozliczeniowych (FES), bez powtórzonych plików."""
    from pypdf import PdfReader
    wiersze, znane = [], set()
    for plik in sorted(Path(folder).glob('*_FES_*.pdf')):
        numer = re.search(r'FES_(\d+)', plik.name)[1]
        if numer in znane:
            continue
        znane.add(numer)
        kierunek = None
        for linia in '\n'.join(s.extract_text() or '' for s in PdfReader(plik).pages).splitlines():
            if linia.startswith('Pobranie energii'):
                kierunek = 'pobrane_kwh'
            elif linia.startswith('Wprowadzenie energii do sieci'):
                kierunek = 'oddane_kwh'
            m = ODCZYT.match(linia)
            if m and kierunek:
                od, do = (pd.to_datetime(x, format='%d.%m.%Y') for x in (m[3], m[4]))
                wiersze.append((int(numer), kierunek, m[1], m[2], od, do, podziel(m[5])))
    df = pd.DataFrame(wiersze, columns=['faktura', 'kierunek', 'licznik', 'strefa', 'od', 'do', 'trojki'])
    return df.drop_duplicates(subset=['faktura', 'kierunek', 'licznik', 'strefa', 'od', 'do'])


def okresy(odczyty):
    """Jeden wiersz na okres i licznik. Brakującą fakturę zastępuje różnica stanów licznika."""
    wynik = []
    for (kierunek, licznik), g in odczyty.groupby(['kierunek', 'licznik']):
        poprzedni = None
        for (od, do, strefa), w in g.sort_values('od').groupby(['od', 'do', 'strefa']):
            trojki = w['trojki'].iloc[0]
            if poprzedni and len(trojki) > 1:       # niejednoznaczny zapis: wybór zgodny z poprzednim stanem
                trojki = sorted(trojki, key=lambda x: abs(x[0] - poprzedni[1]))
            a, b, c = trojki[0]
            if poprzedni and (od - poprzedni[0]).days > 1:
                wynik.append((kierunek, licznik, poprzedni[0], od, a - poprzedni[1], 'z licznika'))
            wynik.append((kierunek, licznik, od, do, c, f"FES {w['faktura'].iloc[0]}"))
            poprzedni = (do, b)
    df = pd.DataFrame(wynik, columns=['kierunek', 'licznik', 'od', 'do', 'kwh', 'faktura'])
    tab = df.pivot_table(index=['od', 'do', 'licznik', 'faktura'], columns='kierunek', values='kwh', aggfunc='sum').reset_index()
    tab.columns.name = None
    # odczyt z dnia "od" zamyka poprzedni okres, chyba że tego dnia założono licznik lub zmieniono taryfę
    tab = tab.sort_values('od').reset_index(drop=True)
    koniec = tab['do'].shift(1)
    tab['od'] = tab['od'].where(tab['od'] == koniec + pd.Timedelta(days=1), tab['od'] + pd.Timedelta(days=1))
    return tab


def dodaj_zuzycie(tab, produkcja, temperatura):
    """Zużycie domu = pobrane + produkcja - oddane, oraz średnia temperatura i stopniodni."""
    stopnie = (15 - temperatura).clip(lower=0)
    tab = tab.copy()
    tab['dni'] = (tab['do'] - tab['od']).dt.days + 1
    zakresy = [slice(a, b) for a, b in zip(tab['od'], tab['do'])]
    tab['produkcja_kwh'] = [produkcja[z].sum() for z in zakresy]
    tab['brak_dni_produkcji'] = tab['dni'] - [produkcja[z].notna().sum() for z in zakresy]
    tab['zuzycie_kwh'] = tab['pobrane_kwh'] + tab['produkcja_kwh'] - tab['oddane_kwh']
    tab['zuzycie_na_dobe'] = tab['zuzycie_kwh'] / tab['dni']
    tab['temp_sr'] = [temperatura[z].mean() for z in zakresy]
    tab['stopniodni_15'] = [stopnie[z].sum() for z in zakresy]
    return tab[['od', 'do', 'dni', 'faktura', 'pobrane_kwh', 'oddane_kwh', 'produkcja_kwh', 'brak_dni_produkcji',
                'zuzycie_kwh', 'zuzycie_na_dobe', 'temp_sr', 'stopniodni_15']].round(1)


def main():
    projekt = Path(__file__).resolve().parents[1]
    cfg = yaml.safe_load((projekt / 'config' / 'config.yaml').read_text(encoding='utf-8'))
    raw, out = Path(cfg['raw_dir']), projekt / 'data' / 'processed'
    produkcja = pd.read_csv(out / 'dzienne.csv', index_col=0, parse_dates=True)['sma_kwh']
    afore = pd.read_csv(raw / 'solarman_dzienne.csv', sep=';', index_col=0, parse_dates=True)['produkcja_kwh']
    produkcja = produkcja.add(afore.reindex(produkcja.index).fillna(0))
    pogoda = pd.read_csv(raw / 'pogoda_godzinowa.csv', sep=';')
    temperatura = pogoda['temperatura_c'].groupby(pd.to_datetime(pogoda['czas'].str[:10])).mean()
    tab = dodaj_zuzycie(okresy(czytaj_odczyty(raw / 'faktury')), produkcja, temperatura)
    tab.to_csv(out / 'faktury_okresy.csv', index=False)
    print(f"Zapisano {len(tab)} okresów: {tab['od'].min().date()} - {tab['do'].max().date()}")


if __name__ == '__main__':
    main()
