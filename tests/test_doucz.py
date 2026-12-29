"""Uczenie na nowych danych: kiedy model jest zamieniany i co pozostaje bez zmian."""
import json
from types import SimpleNamespace

import joblib
import numpy as np
import pandas as pd
import pytest

from src import doucz
from src.ucz import ridge

CECHY = ['x1', 'x2']


class Zly:
    def predict(self, x):
        return np.full(len(x), 1000.0)


class Idealny:
    def predict(self, x):
        return 3 * x['x1'].to_numpy() + x['x2'].to_numpy()


def dane(dni=400):
    los = np.random.default_rng(0)
    t = pd.DataFrame(los.normal(size=(dni, 2)), columns=CECHY, index=pd.date_range('2025-01-01', periods=dni))
    return t.assign(y=3 * t['x1'] + t['x2'] + los.normal(0, 0.1, dni))


def zapis(model, tabela, nowych):
    return {'model': model, 'cechy': CECHY, 'dane_do': str(tabela.index[-nowych - 1].date())}


@pytest.fixture
def projekt(tmp_path, monkeypatch):
    monkeypatch.setattr(doucz, 'zadania', lambda: {'produkcja': ('Ridge', ridge, CECHY, 'y')})
    monkeypatch.setattr(doucz, 'tabela_biezaca', lambda p: dane())
    (tmp_path / 'models').mkdir()
    (tmp_path / 'models' / 'produkcja.joblib').write_bytes(b'model z pracy')

    def zrob(model, nowych=80):
        return SimpleNamespace(projekt=tmp_path, modele={'produkcja': zapis(model, dane(), nowych)}, opis={'produkcja': {'MAE_ostatni_rok': 2.0}})
    return zrob


def test_lepszy_model_zastepuje_obecny_i_mozna_go_cofnac(projekt):
    p = projekt(Zly())
    assert doucz.doucz(p)['produkcja']['zamiana']
    wersja = doucz.aktywna_wersja(p.projekt)
    assert joblib.load(wersja / 'produkcja.joblib')['dane_do'] == str(dane().index[-1].date())
    assert (p.projekt / 'models' / 'produkcja.joblib').read_bytes() == b'model z pracy'
    doucz.cofnij(p.projekt)
    assert doucz.aktywna_wersja(p.projekt) is None and (wersja / 'produkcja.joblib').exists()


def test_cofniecie_wraca_do_wersji_wczesniejszej(projekt):
    p = projekt(Zly())
    folder = p.projekt / doucz.FOLDER
    for nazwa, poprzednia in {'a': None, 'b': 'a'}.items():
        (folder / nazwa).mkdir(parents=True)
        (folder / nazwa / 'metadata.json').write_text(json.dumps({'poprzednia_wersja': poprzednia}), encoding='utf-8')
    doucz.ustaw_wersje(p.projekt, 'b')
    doucz.cofnij(p.projekt)
    assert doucz.aktywna_wersja(p.projekt).name == 'a'


def test_gorszy_model_nie_zastepuje_obecnego(projekt):
    p = projekt(Idealny())
    assert not doucz.doucz(p)['produkcja']['zamiana']
    assert not (p.projekt / doucz.FOLDER).exists()


def test_za_malo_nowych_dni(projekt):
    p = projekt(Zly(), nowych=59)
    assert doucz.doucz(p) == {}
    assert doucz.stan(dane(), p.modele)['produkcja'] == {'nowe_dni': 59, 'brakuje': 1}


def test_nowy_model_nie_widzi_dni_testowych(projekt, monkeypatch):
    widziane = []

    class Zapisujacy(Zly):
        def fit(self, x, y):
            widziane.append(x.index.max())
            return self
    monkeypatch.setattr(doucz, 'zadania', lambda: {'produkcja': ('Zły', Zapisujacy, CECHY, 'y')})
    w = doucz.doucz(projekt(Zly()))['produkcja']
    assert widziane == [pd.Timestamp(w['test_od']) - pd.Timedelta(days=1)]


def test_temperatury_z_pompy_tylko_z_pelniejszych_dni(tmp_path):
    folder = tmp_path / 'econet_surowe_2'
    folder.mkdir()
    for dzien, godzin in {'2027-01-10': 24, '2027-01-11': 5}.items():
        start = int(pd.Timestamp(dzien, tz='Europe/Warsaw').timestamp() * 1000)
        pomiary = [[start + h * 3_600_000 + m * 60_000, 20 + m / 10] for h in range(godzin) for m in (0, 10, 20)] + [[start, None]]
        (folder / f'{dzien}.json').write_text(json.dumps({'Temp': pomiary}), encoding='utf-8')
    (folder / '2027-01-12.json').write_text('{}', encoding='utf-8')
    w = doucz._temperatury_pompy(tmp_path, 'Europe/Warsaw', '2027-01-01')
    assert w['temp_wew'].dropna().round(6).to_dict() == {pd.Timestamp('2027-01-10'): 21.0}
    assert w['temp_cwu'].isna().all()


def test_bledny_odczyt_sma_jest_pomijany(tmp_path):
    from src.biezace import sma_5min
    (tmp_path / 'sma.csv').write_text('czas;produkcja_wh\n2027-01-10T12:00:00+01:00;400\n2027-01-10T12:05:00+01:00;9000\n', encoding='utf-8')
    assert sma_5min(tmp_path / 'sma.csv', pd.Timestamp('2027-01-01', tz='UTC')).sum() == 400
