"""Kwota faktury liczona ze stawek i zużycia."""
import pandas as pd
import pytest

from src.rozliczenie import koszt, wspolczynnik_opustu

SPRZEDAZ = {'energia': 0.6114, 'miesiecznie': 16.18}
STAWKI = {'2026-10-01': {'stala': 11.77, 'mocowa': 24.05, 'zmienna': 0.3485, 'jakosciowa': 0.0332, 'oze': 0.0073, 'kogeneracyjna': 0.003}}


def okres(od='2026-10-01', do='2026-11-30', zakup=289):
    return {'od': pd.Timestamp(od), 'do': pd.Timestamp(do), 'pobor': 1457, 'do_zakupu': zakup}


def test_kwota_zgodna_z_faktura():
    assert koszt(okres(), SPRZEDAZ, STAWKI)['razem'] == pytest.approx(507.08, abs=1)


def test_bez_zakupu_zostaja_glownie_oplaty_stale():
    w = koszt(okres(zakup=0), SPRZEDAZ, STAWKI)
    assert w['stale'] == pytest.approx(1.23 * 2 * 52.0)
    assert 0 < w['razem'] - w['stale'] < 30


def test_zmiana_stawek_w_trakcie_okresu():
    stawki = {**STAWKI, '2027-01-01': {**STAWKI['2026-10-01'], 'mocowa': 34.05}}
    w = koszt(okres('2026-12-01', '2027-01-31'), SPRZEDAZ, stawki)
    assert w['stale'] == pytest.approx(1.23 * 2 * 57.0)


@pytest.mark.parametrize('moc, oczekiwany', [(8, 0.8), (10, 0.8), (10.5, 0.7), (8 + 7, 0.7)])
def test_wspolczynnik_zalezy_od_lacznej_mocy(moc, oczekiwany):
    assert wspolczynnik_opustu(moc) == oczekiwany
