import json

import numpy as np
import pandas as pd
import pytest
import yaml

from src import aktualizacja
from src.biezace import obecne_temperatury, zuzycie_biezace
from src.historia import historia, miesiecznie, ostatnie_dane
from src.okres import prognoza_okresu
from src.oddanie import dopasuj, oddanie
from src.prognoza import PROJEKT, Prognoza
from src.rozliczenie import bilans_godzinowy, rozlicz
from src.ucz import ucz
from src.wlasne_dane import przygotuj, wczytaj_pomiary

STREFA = 'Europe/Warsaw'


def test_zuzycie_biezace(tmp_path):
    godziny = pd.date_range('2026-12-01', '2026-12-03', freq='h', tz=STREFA, inclusive='left')
    pd.DataFrame({'czas': [c.isoformat() for c in godziny], 'pobor_kwh': 1.0, 'oddanie_kwh': 0.25}).to_csv(
        tmp_path / 'energa_godzinowe.csv', sep=';', index=False)
    kroki = pd.date_range('2026-12-01', '2026-12-03', freq='5min', tz=STREFA, inclusive='left')
    pd.DataFrame({'czas': [c.isoformat() for c in kroki], 'produkcja_wh': 10}).to_csv(tmp_path / 'sma_5min.csv', sep=';', index=False)
    pd.DataFrame({'data': ['2026-12-01', '2026-12-02'], 'produkcja_kwh': [5.0, 6.0]}).to_csv(
        tmp_path / 'solarman_dzienne.csv', sep=';', index=False)
    wynik = zuzycie_biezace(tmp_path, STREFA, pd.Timestamp('2026-12-01'), pd.Timestamp('2026-12-03'))
    # 24 h * (1 - 0,25) + 288 kroków * 10 Wh + produkcja drugiej instalacji
    assert wynik.round(2).to_dict() == {pd.Timestamp('2026-12-01'): 25.88, pd.Timestamp('2026-12-02'): 26.88}


def test_historia_brak_to_nie_zero(prognoza, tmp_path):
    raw = tmp_path / 'raw'
    raw.mkdir()
    pd.DataFrame({'data': ['2026-12-05', '2026-12-06', '2026-12-08'], 'produkcja_kwh': [2.0, 0.0, 3.0]}).to_csv(
        raw / 'solarman_dzienne.csv', sep=';', index=False)
    prognoza.raw = raw
    dni = historia(prognoza)
    assert dni.index.max() == pd.Timestamp('2026-12-09')
    assert dni.loc['2026-12-06', 'afore'] == 0
    assert np.isnan(dni.loc['2026-12-07', 'afore']) and np.isnan(dni.loc['2026-12-07', 'produkcja'])
    assert dni.loc['2026-12-04', 'produkcja'] == dni.loc['2026-12-04', 'sma']        # druga instalacja jeszcze nie działała
    assert dni.loc['2026-12-08', 'produkcja'] == pytest.approx(dni.loc['2026-12-08', 'sma'] + 3)
    m = miesiecznie(dni)
    assert (m.loc['2026-12-01', 'afore'], m.loc['2026-12-01', 'dni_afore']) == (5.0, 3)
    assert np.isnan(m.loc['2026-10-01', 'afore'])


def test_oddanie_miedzy_zerem_a_produkcja():
    p = np.array([0.0, 2.0, 10.0, 40.0, 80.0])
    o = oddanie(p, 30, 10, 0.08, 0.028)
    assert o[0] == 0 and (np.diff(o) > 0).all() and (o <= p).all()
    assert oddanie(40, 60, 10, 0.08, 0.028) < oddanie(40, 20, 10, 0.08, 0.028)       # większe zużycie, mniej oddanej energii


def test_dopasuj_odtwarza_parametry():
    los = np.random.default_rng(0)
    dni = pd.DataFrame({'produkcja_kwh': los.uniform(1, 45, 300), 'zuzycie_kwh': los.uniform(15, 60, 300), 'godziny_slonca': los.integers(5, 15, 300)})
    dni['oddanie_kwh'] = oddanie(dni['produkcja_kwh'], dni['zuzycie_kwh'], dni['godziny_slonca'], 0.1, 0.03)
    wynik = dopasuj(dni)
    odtworzone = oddanie(dni['produkcja_kwh'], dni['zuzycie_kwh'], dni['godziny_slonca'], **wynik)
    assert np.abs(odtworzone - dni['oddanie_kwh']).mean() < 0.1


def test_miesiac_uwzglednia_pomiary():
    folder = PROJEKT / 'demo'
    if not (folder / 'models' / 'zuzycie_pogoda.joblib').exists():
        ucz(folder)
    demo = Prognoza(folder, raw=folder / 'raw', dzis='2026-12-28')
    dni = historia(demo)
    w = prognoza_okresu(demo, '2026-12-01', 1, dni)
    zmierzone = dni.loc['2026-12-01':'2026-12-27', 'produkcja'].sum()
    assert w['dni_z_pomiarem'] == 27 and w['dni'] == 31
    assert zmierzone < w['produkcja']['od_kwh'] / 0.95 + 0.01
    luty = prognoza_okresu(demo, '2028-02-01', 1, dni)                  # 29 lutego nie ma odpowiednika w większości lat
    assert luty['dni'] == 29
    for k in ('produkcja', 'zuzycie', 'oddanie'):
        assert luty[k]['od_kwh'] < luty[k]['kwh'] < luty[k]['do_kwh']
    with pytest.raises(ValueError):
        prognoza_okresu(demo, '2026-11-01', 1, dni)


def test_kwartal_i_rok_to_suma_miesiecy():
    demo = Prognoza(PROJEKT / 'demo', raw=PROJEKT / 'demo' / 'raw', dzis='2026-12-28')
    dni = historia(demo)
    kwartal, rok = prognoza_okresu(demo, '2027-01-01', 3, dni), prognoza_okresu(demo, '2027-01-01', 12, dni)
    assert (kwartal['dni'], rok['dni']) == (90, 365)
    assert len(rok['miesiace']) == 12
    assert rok['zuzycie']['kwh'] == pytest.approx(rok['miesiace']['zuzycie'].sum())
    assert prognoza_okresu(demo, '2026-12-01', 3, dni)['dni'] == 90           # okres na przełomie roku


def test_obecne_temperatury(tmp_path):
    folder = tmp_path / 'econet_surowe_2'
    folder.mkdir()
    start = pd.Timestamp('2026-12-26', tz='Europe/Warsaw').value // 10**6
    pelny = {'Temp': [[start + h * 3600_000, 22.0] for h in range(24)], 'BHThc': [[start + h * 3600_000, 30.0 + h] for h in range(24)]}
    krotki = {'Temp': [[start + 48 * 3600_000, 25.0]], 'BHThc': [[start + 48 * 3600_000, 50.0]]}
    for dzien, dane in {'2026-12-26': pelny, '2026-12-27': {}, '2026-12-28': krotki}.items():
        (folder / f'{dzien}.json').write_text(json.dumps(dane), encoding='utf-8')
    wynik = obecne_temperatury(tmp_path, 'Europe/Warsaw')
    assert wynik['dzien'] == pd.Timestamp('2026-12-26') and wynik['dom'] == 22.0
    assert 50 < wynik['bufor'] < 53
    assert obecne_temperatury(tmp_path / 'brak', 'Europe/Warsaw') is None


def test_rozliczenie_opustu():
    dni = pd.DataFrame({'pobor': 0.0, 'nadwyzka': 0.0}, index=pd.date_range('2026-04-01', '2027-09-30'))
    dni.loc['2026-05-10', 'nadwyzka'] = 1000
    dni.loc['2026-12-10', 'pobor'] = 300
    t = rozlicz(dni, 0.7)
    assert t['magazyn'].iloc[0] == pytest.approx(700)
    zima = t.set_index('od').loc['2026-12-01']
    assert zima['odebrane'] == 300 and zima['do_zakupu'] == 0 and zima['magazyn'] == pytest.approx(400)
    assert t['przepada'].sum() == pytest.approx(400)                         # po 12 miesiącach
    assert t['magazyn'].iloc[-1] == 0
    dni.loc['2027-02-10', 'pobor'] = 500
    assert rozlicz(dni, 0.7)['do_zakupu'].sum() == pytest.approx(100)
    assert rozlicz(dni, 0.7, magazyn=[('2026-03-31', 50)])['do_zakupu'].sum() == pytest.approx(50)


def test_bilans_w_kazdej_godzinie():
    czas = pd.date_range('2026-06-01', periods=24, freq='h', tz='Europe/Warsaw')
    godziny = pd.DataFrame({'pobor_kwh': 0.5, 'oddanie_kwh': 0.0}, index=czas)
    godziny.loc[czas[12], 'oddanie_kwh'] = 2.0
    dzien = bilans_godzinowy(godziny, 'Europe/Warsaw').iloc[0]
    assert (dzien['pobor'], dzien['nadwyzka']) == (11.5, 1.5)


def test_ostatnie_dane(tmp_path):
    (tmp_path / 'energa_godzinowe.csv').write_text('czas;pobor_kwh;oddanie_kwh\n2026-12-27T22:00:00+01:00;1;0\n2026-12-28T10:00:00+01:00;;\n', encoding='utf-8')
    (tmp_path / 'econet_surowe_2').mkdir()
    (tmp_path / 'econet_surowe_2' / '2026-11-30.json').write_text('{"Temp": [[1, 22.0]]}', encoding='utf-8')
    (tmp_path / 'econet_surowe_2' / '2026-12-01.json').write_text('{}', encoding='utf-8')
    wynik = ostatnie_dane(tmp_path)
    assert wynik['Energa (pobór i oddanie)'].date() == pd.Timestamp('2026-12-27').date()
    assert wynik['Pompa ciepła'] == pd.Timestamp('2026-11-30')


def test_odczytaj_wynik():
    tekst = ('Energa: OK, 3 dni\n\n=== PODSUMOWANIE ===\nEnerga    OK, 3 dni (od 2026-12-26)\nSMA       BŁĄD: błąd połączenia https://portal/x?t=1\n'
             'Solarman  OK, od 2026-12-26\neCoNET    OK, 3 dni\n')
    wynik = {n: (u, o) for n, u, o in aktualizacja.odczytaj_wynik(tekst)}
    assert wynik['Energa'] == (True, '3 dni (od 2026-12-26)')
    assert wynik['SMA'] == (False, 'błąd połączenia [adres]')
    assert wynik['Pogoda'] == (False, 'brak wyniku')


def test_aktualizuj_uruchamia_skrypt(tmp_path):
    skrypt = tmp_path / 's.py'
    skrypt.write_text("print('=== PODSUMOWANIE ===')\nprint('Pogoda    OK, 24 godziny – ź')\n", encoding='utf-8')
    assert ('Pogoda', True, '24 godziny – ź') in aktualizacja.aktualizuj(skrypt)
    skrypt.write_text("raise RuntimeError('zły plik')", encoding='utf-8')
    assert aktualizacja.aktualizuj(skrypt) == [('Skrypt', False, 'RuntimeError: zły plik')]


@pytest.mark.parametrize('biezace, dostepna', [('inne', True), ('zamkniete', False), ('zamkniete/w_srodku', False)])
def test_aktualizacja_nie_zmienia_zamknietych_danych(tmp_path, biezace, dostepna):
    (tmp_path / 'config').mkdir()
    (tmp_path / 's.py').write_text('', encoding='utf-8')
    cfg = {'raw_dir': str(tmp_path / 'zamkniete'), 'raw_dir_biezace': str(tmp_path / biezace), 'skrypt_aktualizacji': str(tmp_path / 's.py')}
    (tmp_path / 'config' / 'config.yaml').write_text(yaml.safe_dump(cfg), encoding='utf-8')
    skrypt, powod = aktualizacja.skrypt_aktualizacji(tmp_path)
    assert (skrypt is not None) == dostepna
    assert dostepna or 'zamknięty' in powod


def sztuczna_pogoda(adres, dom, **zakres):
    od = zakres.get('start_date', '2026-12-05')
    do = zakres.get('end_date', '2026-12-26')
    czas = pd.date_range(od, do, freq='h', tz='UTC')
    slonce = 400 * np.clip(np.sin((czas.hour - 6) / 12 * np.pi), 0, None) * (1 + 0.5 * np.sin(czas.dayofyear))
    return pd.DataFrame({'czas': [c.isoformat() for c in czas], 'temperatura_c': 8 - 10 * np.cos(czas.dayofyear / 58),
                         'zachmurzenie_proc': 50, 'opady_mm': 0.0, 'pokrywa_sniegu_m': 0.0,
                         'promieniowanie_wschod_wm2': slonce, 'promieniowanie_zachod_wm2': slonce})


def test_wlasne_dane(tmp_path):
    (tmp_path / 'dom.yaml').write_text((PROJEKT / 'przyklad_dom' / 'dom.yaml').read_text(encoding='utf-8'), encoding='utf-8')
    dni = pd.date_range('2026-02-01', '2026-12-18')
    los = np.random.default_rng(1)
    pd.DataFrame({'data': dni.date, 'produkcja_kwh': los.uniform(5, 20, len(dni)), 'zuzycie_kwh': los.uniform(20, 40, len(dni))}).to_csv(
        tmp_path / 'pomiary.csv', sep=';', index=False)
    opis = przygotuj(tmp_path, sztuczna_pogoda, pd.Timestamp('2026-12-19').date())
    assert 'temp_wew' not in opis['zuzycie_jutro']['cechy']
    w = Prognoza(tmp_path, raw=tmp_path / 'raw', dzis='2026-12-19').policz()
    assert w['zuzycie']['model'] == 'zuzycie_jutro'
    assert 20 < w['zuzycie']['kwh'] < 40


def test_pomiary_bez_kolumny(tmp_path):
    (tmp_path / 'p.csv').write_text('data;produkcja_kwh\n2026-01-01;3\n', encoding='utf-8')
    with pytest.raises(ValueError, match='zuzycie_kwh'):
        wczytaj_pomiary(tmp_path / 'p.csv')


def test_aplikacja_na_probce_demo():
    testing = pytest.importorskip('streamlit.testing.v1')
    app = testing.AppTest.from_file(str(PROJEKT / 'app' / 'aplikacja.py'), default_timeout=300).run()
    app.sidebar.radio[0].set_value('Próbka demo').run()
    assert not app.exception and not app.error
    assert 'sztuczne' in app.warning[0].value
    przed = app.metric[3].value
    app.slider[0].set_value(-2.0).run()
    app.slider[1].set_value(-5.0).run()
    assert not app.exception
    assert app.metric[3].value != przed
    teksty = ' '.join(m.value for m in app.markdown)
    assert 'Teraz **22,0 °C** (przykład), po zmianie **20,0 °C**' in teksty and 'po zmianie **35,0 °C**' in teksty
    assert len(app.info) == 2
    porownanie = app.table[0].value
    assert list(porownanie.index) == ['Produkcja łącznie', 'Zużycie']
    assert 'z Afore' in porownanie.iloc[0]['Pomiar rok wcześniej'] and {'Błąd prognozy', 'Błąd wartości sprzed roku'} <= set(porownanie)
    podpisy = [m.label for m in app.metric]
    assert podpisy[:5] == ['Produkcja', 'Zużyte od razu', 'Oddane do sieci', 'Zużycie domu', 'Pobór z sieci']
    assert podpisy[5:9] == ['Produkcja łącznie', 'Zużyte od razu', 'Oddanie do sieci', 'Zużycie']
    assert podpisy[9:-4] == ['Prąd do kupienia', 'Faktury razem'] * 2
    assert any('razem 15 kW' in m.value for m in app.markdown)
    assert podpisy[-4:] == ['Produkcja łącznie', 'SMA', 'Afore', 'Zużycie']
    app.segmented_control(key='dlugosc').set_value('Rok').run()
    assert not app.exception
    assert any('jeden test' in w.value for w in app.warning)
