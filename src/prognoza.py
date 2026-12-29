"""Prognoza dziennej produkcji i zużycia energii na podstawie zapisanych modeli.

Uruchomienie z folderu projektu (prognoza na jutro):  python -m src.prognoza
"""
import json
import os
from pathlib import Path

import joblib
import pandas as pd
import yaml

from src.biezace import zuzycie_biezace
from src.features import dodaj_cechy
from src.oddanie import oddanie
from src.pogoda import pogoda_dzienna, wczytaj_pogode

PROJEKT = Path(__file__).resolve().parents[1]
MAX_DNI_BEZ_ZUZYCIA = 14        # przy starszych danych używany jest model oparty tylko na pogodzie
MIN_STOPNIE_OGRZEWANIA = 3      # wpływ temperatury w domu oszacowano dla dni chłodniejszych niż 12 °C


class BrakDanych(Exception):
    """Pliki z danymi są nieaktualne lub ich brakuje."""


class DataPozaZakresem(ValueError):
    """Prognoza na wskazany dzień jest niemożliwa."""


def jednowatkowo(model):
    """Wyłącza obliczenia równoległe: przy prognozie pojedynczego dnia tylko wydłużają czas."""
    for m in getattr(model, 'estimators_', []):
        if hasattr(m, 'n_jobs'):
            m.n_jobs = 1
    return model


def prognozuj_zuzycie(dni, model, cechy, koniec):
    """Prognoza zużycia dzień po dniu, od pierwszego dnia bez pomiaru do dnia `koniec`.

    `dni` zawiera pogodę, `zuzycie_kwh`, `temp_wew` i `temp_cwu`. Prognoza dla danego dnia zastępuje
    nieznane zużycie przy obliczaniu cech dnia następnego. Temperatury z pompy są średnią z ostatnich 7 dni pomiarów.
    """
    ostatni = dni['zuzycie_kwh'].last_valid_index()
    dni = dni.loc[ostatni - pd.Timedelta(days=60):koniec].copy()
    pompa = ['temp_wew', 'temp_cwu']
    znane = dni.loc[:ostatni, pompa]
    dni.loc[ostatni + pd.Timedelta(days=1):, pompa] = znane.rolling(7, min_periods=1).mean().ffill().iloc[-1].to_numpy()
    dni.loc[:ostatni, 'zuzycie_kwh'] = dni.loc[:ostatni, 'zuzycie_kwh'].interpolate()
    for dzien in pd.date_range(ostatni + pd.Timedelta(days=1), koniec):
        x = dodaj_cechy(dni.loc[dzien - pd.Timedelta(days=8):dzien])[cechy].tail(1)
        dni.loc[dzien, 'zuzycie_kwh'] = max(float(model.predict(x)[0]), 0)
    return dni.loc[ostatni + pd.Timedelta(days=1):, 'zuzycie_kwh']


class Prognoza:
    """Modele wczytane raz oraz dane czytane z plików przy każdej prognozie."""

    def __init__(self, projekt=PROJEKT, raw=None, dzis=None, modele=None):
        self.projekt = Path(projekt)
        self._pamiec = {}
        self.dzis = None if dzis is None else pd.Timestamp(dzis)      # stała data dla próbki demo
        cfg = yaml.safe_load((self.projekt / 'config' / 'config.yaml').read_text(encoding='utf-8'))
        self.strefa = cfg['strefa']
        self.raw = Path(raw or os.environ.get('ENERGIA_RAW_DIR') or cfg.get('raw_dir_biezace') or cfg['raw_dir'])
        self.dane = self.projekt / 'data' / 'processed'
        folder = Path(modele or self.projekt / 'models')
        self.modele = {n: joblib.load(folder / f'{n}.joblib') for n in ('produkcja', 'zuzycie_jutro', 'zuzycie_pogoda')}
        jednowatkowo(self.modele['zuzycie_jutro']['model'])
        self.opis = json.loads((folder / 'metadata.json').read_text(encoding='utf-8'))
        bledy = pd.read_csv(self.dane / 'blad_horyzont.csv', index_col='dni_od_pomiaru')
        self.blad_zuzycia = bledy['MAE'].to_dict()
        plik = self.dane / 'oddanie.json'
        self.oddanie_par = json.loads(plik.read_text(encoding='utf-8')) if plik.exists() else None

    def dzisiaj(self):
        return self.dzis if self.dzis is not None else pd.Timestamp.now(self.strefa).normalize().tz_localize(None)

    def z_pamieci(self, nazwa, oblicz):
        """Wynik `oblicz()` zapamiętany do czasu zmiany plików z danymi albo daty."""
        pliki = tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) for f in (self.raw, self.dane) for p in sorted(f.glob('*.csv')))
        klucz = (self.dzisiaj(), pliki)
        if self._pamiec.get(nazwa, (None,))[0] != klucz:
            self._pamiec[nazwa] = (klucz, oblicz())
        return self._pamiec[nazwa][1]

    def wczytaj_dni(self):
        """Tabela dzienna: pogoda (historia i prognoza) oraz ostatnie znane zużycie i temperatury z pompy."""
        return self.z_pamieci('dni', self._wczytaj_dni).copy()

    def _wczytaj_dni(self):
        try:
            pogoda = wczytaj_pogode(self.raw / 'pogoda_godzinowa.csv', self.raw / 'pogoda_prognoza.csv')
            cechy = pd.read_csv(self.dane / 'cechy_dzienne.csv', index_col=0, parse_dates=True)
        except FileNotFoundError as e:
            raise BrakDanych(f'Brak pliku {Path(e.filename).name}.') from e
        ostatnie = pogoda.loc[pogoda.index >= pogoda.index.max() - pd.Timedelta(days=400)]
        dni = pogoda_dzienna(ostatnie, self.strefa).join(cechy[['zuzycie_kwh', 'temp_wew', 'temp_cwu']])
        ostatni = cechy['zuzycie_kwh'].last_valid_index()
        if ostatni is not None:         # nowsze dni z pobranych danych, bez zmiany zamkniętego zbioru
            nowe = zuzycie_biezace(self.raw, self.strefa, ostatni + pd.Timedelta(days=1), self.dzisiaj())
            dni['zuzycie_kwh'] = dni['zuzycie_kwh'].combine_first(nowe.reindex(dni.index))
        return dni

    def afore_do_sma(self):
        """Stosunek produkcji Afore do SMA we wspólnych dniach pomiarów."""
        return self.z_pamieci('afore', self._afore_do_sma)

    def _afore_do_sma(self):
        try:
            afore = pd.read_csv(self.raw / 'solarman_dzienne.csv', sep=';', index_col=0, parse_dates=True)['produkcja_kwh']
            sma = pd.read_csv(self.dane / 'cechy_dzienne.csv', index_col=0, parse_dates=True)['sma_kwh']
        except FileNotFoundError:
            return None
        start = pd.Timestamp('2026-11-17')      # pierwszy pełny dzień pracy instalacji
        wspolne = pd.DataFrame({'afore': afore, 'sma': sma}).loc[start:].dropna()
        return wspolne['afore'].sum() / wspolne['sma'].sum() if len(wspolne) >= 14 and wspolne['sma'].sum() > 0 else None

    def wplyw_temperatury(self, zmiana_c, stopnie, gdzie='w domu'):
        """Zmiana zużycia [kWh/dzień] po zmianie temperatury w domu lub w buforze, z przedziałem 95%."""
        if stopnie <= MIN_STOPNIE_OGRZEWANIA:
            return {'zmiana_kwh': 0.0, 'od_kwh': 0.0, 'do_kwh': 0.0}
        w = pd.read_csv(self.dane / 'wplyw_nastaw.csv')
        w = w[(w['okres'] == 'oba sezony') & w['zmiana'].str.startswith(gdzie)]
        if w.empty:
            raise BrakDanych('Brak wyników dla temperatury bufora. Uruchom notatnik 03_modeling.')
        w = w.iloc[0]
        dol, gora = sorted([w['od'] * zmiana_c, w['do'] * zmiana_c])
        return {'zmiana_kwh': round(w['kWh na dzień'] * zmiana_c, 1), 'od_kwh': round(dol, 1), 'do_kwh': round(gora, 1)}

    def policz(self, dzien=None, zmiana_temp_w_domu_c=0.0, zmiana_temp_bufora_c=0.0):
        """Prognoza na wskazany dzień (domyślnie na jutro)."""
        dzisiaj = self.dzisiaj()
        dzien = dzisiaj + pd.Timedelta(days=1) if dzien is None else pd.Timestamp(dzien)
        if dzien < dzisiaj:
            raise DataPozaZakresem('Prognoza dotyczy dnia dzisiejszego lub przyszłego.')
        dni = self.wczytaj_dni()
        if dni.index.max() <= dzisiaj:
            raise BrakDanych(f'Prognoza pogody kończy się {dni.index.max().date()}. Uruchom aktualizuj_wszystko.py.')
        if dzien > dni.index.max():
            raise DataPozaZakresem(f'Prognoza pogody sięga do {dni.index.max().date()}.')

        x = dodaj_cechy(dni.loc[dzien - pd.Timedelta(days=8):dzien]).tail(1)
        produkcja = self.modele['produkcja']
        sma = max(float(produkcja['model'].predict(x[produkcja['cechy']])[0]), 0)
        stosunek = self.afore_do_sma()
        afore = None if stosunek is None else sma * stosunek
        razem = sma + (afore or 0)

        uwagi = []
        znane_do = dni['zuzycie_kwh'].last_valid_index()
        odstep = None if znane_do is None else (dzien - znane_do).days
        if odstep is not None and 1 <= odstep <= MAX_DNI_BEZ_ZUZYCIA:
            m, nazwa = self.modele['zuzycie_jutro'], 'zuzycie_jutro'
            zuzycie = float(prognozuj_zuzycie(dni, m['model'], m['cechy'], dzien).iloc[-1])
            blad = self.blad_zuzycia[min(k for k in self.blad_zuzycia if k >= odstep)]
        else:
            m, nazwa = self.modele['zuzycie_pogoda'], 'zuzycie_pogoda'
            zuzycie = max(float(m['model'].predict(x[m['cechy']])[0]), 0)
            blad = self.opis['zuzycie_pogoda']['MAE_ostatni_rok']
            uwagi.append('Brak zużycia z ostatnich dni, dlatego użyto modelu opartego tylko na pogodzie. Zaktualizuj dane.')
        if afore is None:
            uwagi.append('Brak danych drugiej instalacji, prognoza produkcji obejmuje tylko pierwszą.')
        else:
            uwagi.append('Produkcję Afore oszacowano z proporcji do SMA, ponieważ instalacja pracuje dopiero od listopada 2026 r.')

        stopnie = float(x['stopnie_ponizej_15'].iloc[0])
        wplyw, wplyw_bufora = None, None
        if zmiana_temp_w_domu_c:
            wplyw = {'zmiana_temp_w_domu_c': zmiana_temp_w_domu_c,
                     **self.wplyw_temperatury(zmiana_temp_w_domu_c, stopnie)}
            zuzycie = max(zuzycie + wplyw['zmiana_kwh'], 0)
            uwagi.append('Wpływ temperatury w domu oszacowano z danych historycznych, bez kontrolowanej zmiany nastaw pompy.')
        if zmiana_temp_bufora_c:
            wplyw_bufora = {'zmiana_temp_bufora_c': zmiana_temp_bufora_c,
                            **self.wplyw_temperatury(zmiana_temp_bufora_c, stopnie, 'w buforze')}
            zuzycie = max(zuzycie + wplyw_bufora['zmiana_kwh'], 0)
            uwaga = 'Wpływ temperatury bufora oszacowano z danych historycznych.'
            if wplyw_bufora['od_kwh'] < 0 < wplyw_bufora['do_kwh']:
                uwaga += ' Przedział obejmuje zero, dlatego wynik jest niepewny.'
            uwagi.append(uwaga)
        oddane = None
        if self.oddanie_par:
            kwh = oddanie(razem, zuzycie, x['godziny_slonca'].iloc[0], self.oddanie_par['a'], self.oddanie_par['b'])
            oddane = {'kwh': round(float(kwh), 1), 'sredni_blad_kwh': self.oddanie_par.get('MAE_ostatni_rok')}
        return {
            'data': dzien.date(),
            'produkcja': {'sma_kwh': round(sma, 1), 'afore_kwh': None if afore is None else round(afore, 1),
                          'razem_kwh': round(razem, 1), 'sredni_blad_sma_kwh': self.opis['produkcja']['MAE_ostatni_rok']},
            'zuzycie': {'kwh': round(zuzycie, 1), 'sredni_blad_kwh': round(float(blad), 1), 'model': nazwa,
                        'pomiary_do': None if znane_do is None else znane_do.date()},
            'bilans_kwh': round(razem - zuzycie, 1),
            'oddanie_do_sieci': oddane,
            'wplyw_temperatury': wplyw,
            'wplyw_bufora': wplyw_bufora,
            'pogoda': {'temperatura_c': round(float(x['temperatura_c'].iloc[0]), 1),
                       'slonce_kwh_m2': round(float(x['slonce_kwh_m2'].iloc[0]), 2),
                       'zachmurzenie_proc': round(float(x['zachmurzenie_proc'].iloc[0]))},
            'uwagi': uwagi}


if __name__ == '__main__':
    print(json.dumps(Prognoza().policz(), ensure_ascii=False, indent=2, default=str))
