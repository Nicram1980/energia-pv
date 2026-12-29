import json

import pandas as pd
import pytest

from src.data_loader import napraw_excel, wczytaj_pompe_dzienna
from src.features import swieta
from src.pogoda import pogoda_dzienna


@pytest.mark.parametrize('dzien, godzin', [('2026-03-29', 23), ('2026-10-25', 25), ('2026-06-01', 24)])
def test_dzien_przy_zmianie_czasu(dzien, godzin):
    czas = pd.date_range(dzien, periods=godzin, freq='h', tz='Europe/Warsaw').tz_convert('UTC')
    kolumny = ['temperatura_c', 'slonce_wm2', 'zachmurzenie_proc', 'opady_mm', 'pokrywa_sniegu_m']
    pogoda = pd.DataFrame(1.0, index=czas, columns=kolumny)
    assert pogoda_dzienna(pogoda, 'Europe/Warsaw')['opady_mm'].tolist() == [godzin]
    assert pogoda_dzienna(pogoda.iloc[:-1], 'Europe/Warsaw').empty      # dzień niepełny


def test_stare_zuzycie_wybiera_model_pogodowy(prognoza, monkeypatch):
    dni = prognoza.wczytaj_dni()
    dni.loc['2026-11-01':, 'zuzycie_kwh'] = float('nan')
    monkeypatch.setattr(prognoza, 'wczytaj_dni', lambda: dni)
    wynik = prognoza.policz()
    assert wynik['zuzycie']['model'] == 'zuzycie_pogoda'
    assert any('Brak zużycia z ostatnich dni' in u for u in wynik['uwagi'])


def test_wplyw_tylko_w_sezonie_grzewczym(prognoza):
    assert prognoza.wplyw_temperatury(1, stopnie=0)['zmiana_kwh'] == 0
    assert prognoza.wplyw_temperatury(1, stopnie=10)['zmiana_kwh'] == 3


@pytest.mark.parametrize('tekst, liczba', [('01.cze', 1.06), ('kwi.25', 4.25), ('0.443', 0.443)])
def test_naprawa_liczb_z_arkusza(tekst, liczba):
    assert napraw_excel(tekst) == liczba


def test_wczytaj_pompe_dzienna(tmp_path):
    start = pd.Timestamp('2026-01-10', tz='Europe/Warsaw')
    pomiary = [[int((start + pd.Timedelta(minutes=10 * i)).timestamp() * 1000), 45.0 if i % 2 else 30.0] for i in range(144)]
    (tmp_path / '2026-01-10.json').write_text(json.dumps({'BHThc': pomiary}), encoding='utf-8')
    (tmp_path / '2026-01-11.json').write_text('{}', encoding='utf-8')
    dni = wczytaj_pompe_dzienna(tmp_path, {'BHThc': 'temp_bufora'}, '2026-01-01', 'Europe/Warsaw')
    assert dni['temp_bufora'].to_dict() == {pd.Timestamp('2026-01-10'): 45.0}


def test_swieta():
    assert pd.Timestamp('2026-04-06') in swieta(2026)       # Poniedziałek Wielkanocny
    assert pd.Timestamp('2024-12-24') not in swieta(2024)
    assert pd.Timestamp('2025-12-24') in swieta(2025)
