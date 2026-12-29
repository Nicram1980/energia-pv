import pandas as pd
import pytest


def test_health(klient):
    r = klient.get('/health')
    assert r.status_code == 200
    assert r.json() == {'status': 'ok', 'modele': ['produkcja', 'zuzycie_jutro', 'zuzycie_pogoda']}


def test_model_info(klient):
    r = klient.get('/model/info')
    assert r.status_code == 200
    assert r.json()['produkcja']['MAE_ostatni_rok'] == 1.9


def test_predict_domyslnie_na_jutro(klient):
    r = klient.post('/predict', json={})
    assert r.status_code == 200
    wynik = r.json()
    assert wynik['data'] == '2026-12-11'
    assert wynik['zuzycie']['model'] == 'zuzycie_jutro'
    assert wynik['zuzycie']['pomiary_do'] == '2026-12-09'
    assert wynik['zuzycie']['sredni_blad_kwh'] == 4.3       # dwa dni od ostatniego pomiaru
    # zależności użyte w danych testowych
    assert wynik['produkcja']['sma_kwh'] == pytest.approx(5 * wynik['pogoda']['slonce_kwh_m2'], abs=0.2)
    assert wynik['produkcja']['afore_kwh'] == pytest.approx(2 * wynik['produkcja']['sma_kwh'], abs=0.2)
    assert wynik['zuzycie']['kwh'] == pytest.approx(15 + 2 * (15 - wynik['pogoda']['temperatura_c']), abs=0.3)
    assert wynik['bilans_kwh'] == pytest.approx(wynik['produkcja']['razem_kwh'] - wynik['zuzycie']['kwh'], abs=0.11)
    assert wynik['wplyw_temperatury'] is None


def test_zmiana_temperatury_w_domu(klient):
    bez = klient.post('/predict', json={}).json()
    chlodniej = klient.post('/predict', json={'zmiana_temp_w_domu_c': -2}).json()
    w = chlodniej['wplyw_temperatury']
    assert (w['zmiana_kwh'], w['od_kwh'], w['do_kwh']) == (-6.0, -10.0, -2.0)
    assert chlodniej['zuzycie']['kwh'] == pytest.approx(bez['zuzycie']['kwh'] - 6, abs=0.11)


def test_zmiana_temperatury_bufora(klient):
    bez = klient.post('/predict', json={}).json()
    r = klient.post('/predict', json={'zmiana_temp_bufora_c': -4, 'zmiana_temp_w_domu_c': -1}).json()
    w = r['wplyw_bufora']
    assert (w['zmiana_kwh'], w['od_kwh'], w['do_kwh']) == (-2.0, -4.0, 2.0)
    assert r['zuzycie']['kwh'] == pytest.approx(bez['zuzycie']['kwh'] - 3 - 2, abs=0.11)
    assert any('Przedział obejmuje zero' in u for u in r['uwagi'])
    assert bez['wplyw_bufora'] is None


@pytest.mark.parametrize('zapytanie', [
    {'data': '2026-12-01'},                 # dzień miniony
    {'data': '2027-03-01'},                 # poza prognozą pogody
    {'data': 'jutro'},
    {'zmiana_temp_w_domu_c': 10},
    {'zmiana_temp_bufora_c': 20},
    {'temperatura': 5},                     # nieznane pole
])
def test_bledne_zapytanie(klient, zapytanie):
    assert klient.post('/predict', json=zapytanie).status_code == 422


def test_nieaktualna_pogoda(klient, prognoza, monkeypatch):
    monkeypatch.setattr(prognoza, 'dzisiaj', lambda: pd.Timestamp('2027-01-20'))
    r = klient.post('/predict', json={})
    assert r.status_code == 503
    assert 'aktualizuj_wszystko.py' in r.json()['detail']


def test_brak_plikow(klient, prognoza, monkeypatch, tmp_path):
    monkeypatch.setattr(prognoza, 'raw', tmp_path)
    r = klient.post('/predict', json={})
    assert r.status_code == 503
    assert r.json()['detail'] == 'Brak pliku pogoda_godzinowa.csv.'
