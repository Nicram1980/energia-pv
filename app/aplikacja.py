"""Aplikacja z prognozą produkcji i zużycia energii.

Uruchomienie z folderu projektu:  python -m streamlit run app/aplikacja.py --server.address 127.0.0.1
"""
import json
import sys
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st
import yaml

PROJEKT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJEKT))

from src.aktualizacja import aktualizuj, skrypt_aktualizacji       # noqa: E402
from src.biezace import obecne_temperatury                          # noqa: E402
from src.doucz import DNI_TESTU, aktywna_wersja, cofnij, doucz, stan, tabela_biezaca      # noqa: E402
from src.historia import historia, miesiecznie, ostatnie_dane      # noqa: E402
from src.okres import MIN_TESTOW, koniec_okresu, prognoza_okresu     # noqa: E402
from src.prognoza import BrakDanych, DataPozaZakresem, Prognoza     # noqa: E402
from src.rozliczenie import koszty, podsumuj, prognoza_rozliczenia     # noqa: E402
from src.ucz import ucz                                             # noqa: E402

DEMO, WLASNE = PROJEKT / 'demo', PROJEKT / 'moj_dom'
KOLORY = {'zużycie': '#2E6C9E', 'produkcja': '#E08A1E'}
KOLORY_HISTORII = {'SMA': '#E08A1E', 'Afore': '#F2C14E', 'produkcja': '#E08A1E'}


def liczba(x, miejsca=1):
    return f'{x:.{miejsca}f}'.replace('.', ',').replace('-', '−')


def zakres(w):
    return f"od {liczba(w['od_kwh'])} do {liczba(w['do_kwh'])} kWh"


def zrodla():
    """Dostępne zestawy danych. Próbka demo działa zawsze."""
    wynik = {}
    if (PROJEKT / 'models' / 'produkcja.joblib').exists() and (PROJEKT / 'data' / 'processed' / 'cechy_dzienne.csv').exists():
        wynik['Dane z projektu'] = PROJEKT
    if (WLASNE / 'models' / 'produkcja.joblib').exists():
        wynik['Własne dane (moj_dom)'] = WLASNE
    wynik['Próbka demo'] = DEMO
    return wynik


@st.cache_resource(show_spinner='Przygotowuję modele. Przy pierwszym uruchomieniu trwa to do minuty.')
def wczytaj(folder):
    folder = Path(folder)
    if folder == DEMO and not (DEMO / 'models' / 'zuzycie_pogoda.joblib').exists():
        ucz(DEMO)
    if folder == PROJEKT:
        return Prognoza(PROJEKT, modele=aktywna_wersja(PROJEKT))
    dzien = yaml.safe_load((folder / 'config' / 'config.yaml').read_text(encoding='utf-8')).get('dzien')
    return Prognoza(folder, raw=folder / 'raw', dzis=dzien)


def tabela_wykresu(prognoza, dni, zmiany):
    """Pomiary z ostatnich 21 dni i prognozy na wszystkie dni objęte prognozą pogody."""
    dzisiaj = prognoza.dzisiaj()
    pomiary = historia(prognoza)
    wiersze = []
    for d in pd.date_range(dzisiaj - pd.Timedelta(days=21), dzisiaj - pd.Timedelta(days=1)):
        for nazwa, wartosc in {'produkcja': pomiary['produkcja'].get(d), 'zużycie': pomiary['zuzycie'].get(d)}.items():
            if pd.notna(wartosc):
                wiersze.append({'dzień': d, 'kWh': round(wartosc, 1), 'seria': nazwa, 'rodzaj': 'pomiar'})
    for d in pd.date_range(dzisiaj, dni.index.max()):
        w = prognoza.policz(d, **zmiany)
        wiersze.append({'dzień': d, 'kWh': w['produkcja']['razem_kwh'], 'seria': 'produkcja', 'rodzaj': 'prognoza'})
        wiersze.append({'dzień': d, 'kWh': w['zuzycie']['kwh'], 'seria': 'zużycie', 'rodzaj': 'prognoza'})
    return pd.DataFrame(wiersze)


def wykres(tabela):
    """Linie podpisane bezpośrednio na wykresie. Tło oddziela prognozę od pomiarów."""
    podstawa = alt.Chart(tabela).encode(
        x=alt.X('dzień:T', title=None, axis=alt.Axis(format='%d.%m', labelAngle=0, labelOverlap=True)),
        y=alt.Y('kWh:Q', title='kWh na dzień'),
        color=alt.Color('seria:N', legend=None, scale=alt.Scale(domain=list(KOLORY), range=list(KOLORY.values()))),
        tooltip=[alt.Tooltip('dzień:T', format='%d.%m.%Y'), 'seria', 'rodzaj', alt.Tooltip('kWh:Q', format='.1f')])
    linie = podstawa.mark_line(strokeWidth=2.5).encode(
        strokeDash=alt.StrokeDash('rodzaj:N', legend=None, scale=alt.Scale(domain=['pomiar', 'prognoza'], range=[[1, 0], [6, 4]])))
    prognozy = tabela[tabela['rodzaj'] == 'prognoza']
    granica = pd.DataFrame({'od': [prognozy['dzień'].min() - pd.Timedelta(hours=12)], 'do': [prognozy['dzień'].max() + pd.Timedelta(hours=12)], 'opis': ['prognoza']})
    tlo = alt.Chart(granica).mark_rect(color='#EEF1F4').encode(x='od:T', x2='do:T')
    opis_tla = alt.Chart(granica).mark_text(align='left', dx=6, y=12, fontSize=13, color='#5A6672').encode(x='od:T', text='opis:N')
    ostatnie = tabela.loc[tabela.groupby('seria')['dzień'].idxmax()]
    podpisy = alt.Chart(ostatnie).mark_text(align='left', dx=16, fontSize=14, fontWeight='bold').encode(
        x='dzień:T', y='kWh:Q', text='seria:N', color=alt.Color('seria:N', legend=None))
    return (tlo + linie + podstawa.mark_point(size=35, filled=True, opacity=1) + opis_tla + podpisy).properties(height=340, padding={'right': 80})


def panel_aktualizacji():
    skrypt, powod = skrypt_aktualizacji(PROJEKT)
    st.subheader('Aktualizacja danych')
    if skrypt is None:
        st.caption(powod)
        return
    if st.button('Aktualizuj dane', width='stretch'):
        with st.spinner('Pobieram dane z portali. Może to potrwać kilka minut.'):
            st.session_state['aktualizacja'] = aktualizuj(skrypt)
        wczytaj.clear()
    for nazwa, udane, opis in st.session_state.get('aktualizacja', []):
        (st.success if udane else st.error)(f'{nazwa}: {opis}')


def temperatury_startowe(prognoza, folder):
    """Obecne temperatury z pompy, a w próbce demo wartości przykładowe z config.yaml."""
    if folder == DEMO:
        cfg = yaml.safe_load((DEMO / 'config' / 'config.yaml').read_text(encoding='utf-8'))
        return {'dom': cfg['temperatura_domu'], 'bufor': cfg['temperatura_bufora']}, 'przykład'
    obecne = obecne_temperatury(prognoza.raw, prognoza.strefa)
    if obecne is None:
        return None, ''
    dni = (prognoza.dzisiaj() - obecne['dzien']).days
    return obecne, 'pomiar z dziś' if dni == 0 else f"pomiar z {obecne['dzien']:%d.%m.%Y}"


def suwak_temperatury(nazwa, obecna, opis, zakres_c, krok):
    """Suwak zmiany temperatury. Pod nim temperatura obecna i po zmianie."""
    zmiana = st.slider(f'{nazwa}: zmiana [°C]', -zakres_c, zakres_c, 0.0, krok, format='%+.1f')
    if obecna is None:
        st.caption('Brak pomiaru obecnej temperatury.')
    else:
        st.markdown(f'Teraz **{liczba(obecna)} °C** ({opis}), po zmianie **{liczba(obecna + zmiana)} °C**')
    return zmiana


def pokaz_prognoze(prognoza, folder):
    dni = prognoza.wczytaj_dni()
    dzisiaj, koniec = prognoza.dzisiaj(), dni.index.max()
    if koniec <= dzisiaj:
        raise BrakDanych(f'Prognoza pogody kończy się {koniec:%d.%m.%Y}. Zaktualizuj dane.')

    lewa, prawa = st.columns([1, 2], gap='large')
    with lewa:
        st.subheader('Ustawienia')
        dzien = st.date_input('Dzień prognozy', (dzisiaj + pd.Timedelta(days=1)).date(), dzisiaj.date(), koniec.date(), format='DD.MM.YYYY')
        zmiany = {}
        if (prognoza.dane / 'wplyw_nastaw.csv').exists():
            obecne, opis = temperatury_startowe(prognoza, folder)
            zmiany['zmiana_temp_w_domu_c'] = suwak_temperatury('Temperatura w domu', obecne and obecne['dom'], opis, 3.0, 0.5)
            zmiany['zmiana_temp_bufora_c'] = suwak_temperatury('Temperatura bufora podczas grzania', obecne and obecne['bufor'], opis, 8.0, 1.0)
        else:
            st.caption('Wpływ nastaw pompy oszacowano tylko dla domu z projektu, dlatego dla własnych danych suwaki są wyłączone.')
    bazowa, w = prognoza.policz(dzien), prognoza.policz(dzien, **zmiany)
    with prawa:
        st.subheader(f'Prognoza na {dzien:%d.%m.%Y}')
        kolumny = st.columns(5)
        prod, oddane = w['produkcja'], w['oddanie_do_sieci']
        kolumny[0].metric('Produkcja', liczba(prod['razem_kwh']))
        roznica = w['zuzycie']['kwh'] - bazowa['zuzycie']['kwh']
        kolumny[3].metric('Zużycie domu', liczba(w['zuzycie']['kwh']), f'{roznica:.1f}'.replace('.', ',') if abs(roznica) > 0.04 else None, delta_color='inverse')
        od_razu = None if oddane is None else max(prod['razem_kwh'] - oddane['kwh'], 0)
        kolumny[1].metric('Zużyte od razu', 'brak' if od_razu is None else liczba(od_razu), help='Część produkcji zużyta w domu w chwili wytworzenia.')
        kolumny[2].metric('Oddane do sieci', 'brak' if od_razu is None else liczba(oddane['kwh']))
        kolumny[4].metric('Pobór z sieci', 'brak' if od_razu is None else liczba(max(w['zuzycie']['kwh'] - od_razu, 0)))
        st.caption('Wartości w kWh. Produkcja = zużyte od razu + oddane do sieci. Zużycie domu = zużyte od razu + pobór z sieci.')
        if prod['afore_kwh'] is not None:
            st.caption(f"Produkcja: SMA {liczba(prod['sma_kwh'])} kWh, Afore {liczba(prod['afore_kwh'])} kWh (szacunek z proporcji do SMA).")
        p = w['pogoda']
        st.caption(f"Średni błąd: produkcja pierwszej instalacji {liczba(prod['sredni_blad_sma_kwh'])} kWh, zużycie {liczba(w['zuzycie']['sredni_blad_kwh'])} kWh"
                   + (f", oddanie {liczba(oddane['sredni_blad_kwh'])} kWh" if oddane and oddane['sredni_blad_kwh'] else '') + '. '
                   + f"Pogoda: {liczba(p['temperatura_c'])} °C, zachmurzenie {p['zachmurzenie_proc']}%.")
        for opis, wplyw in {'temperatury w domu': w['wplyw_temperatury'], 'temperatury bufora': w['wplyw_bufora']}.items():
            if wplyw:
                niepewny = ' Przedział obejmuje zero, więc wynik jest niepewny.' if wplyw['od_kwh'] < 0 < wplyw['do_kwh'] else ''
                st.info(f"Wpływ {opis}: {liczba(wplyw['zmiana_kwh'])} kWh na dzień (przedział 95%: {zakres(wplyw)}).{niepewny}")

    st.subheader('Pomiary i prognoza')
    st.altair_chart(wykres(tabela_wykresu(prognoza, dni, zmiany)), width='stretch')
    st.caption('Pełna linia to pomiary. Szare tło i przerywana linia to prognoza. Produkcja obejmuje wszystkie działające instalacje.')


def wykres_historii(tabela, serie, co_miesiac):
    """Słupki produkcji według instalacji i linia zużycia. Brak danych jest przerwą, a nie zerem."""
    os_x = alt.X('dzień:T', title=None, axis=alt.Axis(format='%m.%Y' if co_miesiac else '%d.%m', labelAngle=0, labelOverlap=True))
    dlugie = tabela.reset_index().melt('dzień', list(serie), 'instalacja', 'kWh').replace({'instalacja': serie})
    podpis_dni = '%m.%Y' if co_miesiac else '%d.%m.%Y'
    slupki = alt.Chart(dlugie.dropna()).mark_bar(width={'band': 0.8}).encode(
        x=alt.X('dzień:T', timeUnit='yearmonth' if co_miesiac else 'yearmonthdate', title=None, axis=os_x.to_dict()['axis']),
        y=alt.Y('kWh:Q', title='kWh na miesiąc' if co_miesiac else 'kWh na dzień', stack='zero', axis=alt.Axis(format='d')),
        color=alt.Color('instalacja:N', title='Produkcja', scale=alt.Scale(domain=list(serie.values()), range=[KOLORY_HISTORII[s] for s in serie.values()])),
        tooltip=[alt.Tooltip('dzień:T', format=podpis_dni), 'instalacja', alt.Tooltip('kWh:Q', format='.1f')])
    if tabela['zuzycie'].notna().sum() == 0:
        return slupki.properties(height=360)
    linia = alt.Chart(tabela.reset_index().assign(seria='zużycie')).mark_line(point=True, strokeWidth=2, invalid='break-paths-show-domains').encode(
        x=alt.X('dzień:T', timeUnit='yearmonth' if co_miesiac else 'yearmonthdate', bandPosition=0.5), y='zuzycie:Q',
        stroke=alt.Stroke('seria:N', title='Zużycie', scale=alt.Scale(domain=['zużycie'], range=[KOLORY['zużycie']])),
        color=alt.value(KOLORY['zużycie']),
        tooltip=[alt.Tooltip('dzień:T', format=podpis_dni), alt.Tooltip('zuzycie:Q', format='.1f', title='zużycie kWh')])
    return (slupki + linia).resolve_scale(color='independent').properties(height=360)


def pokaz_historie(prognoza):
    dni = historia(prognoza)
    if 'oddanie' in dni:
        dni['od_razu'] = (dni['produkcja'] - dni['oddanie']).clip(lower=0)
    ostatni = dni.index.max()
    okresy = {'Ostatnie 7 dni': 7, 'Ostatnie 30 dni': 30, 'Ostatnie 12 miesięcy': 365, 'Cała historia': len(dni), 'Własny zakres': None}
    a, b = st.columns([2, 1])
    wybor = a.segmented_control('Okres', list(okresy), default='Ostatnie 30 dni', required=True)
    od, do = (ostatni - pd.Timedelta(days=(okresy[wybor] or 30) - 1)), ostatni
    if okresy[wybor] is None:
        daty = b.date_input('Zakres dat', (od.date(), do.date()), dni.index.min().date(), ostatni.date(), format='DD.MM.YYYY')
        if len(daty) < 2:
            st.info('Wybierz datę początkową i końcową.')
            return
        od, do = map(pd.Timestamp, daty)
    zakres_dni = dni.loc[od:do]
    serie = {'sma': 'SMA', 'afore': 'Afore'} if 'afore' in dni else {'sma': 'produkcja'}

    nazwy = {'produkcja': 'Produkcja łącznie', **({'sma': 'SMA', 'afore': 'Afore'} if 'afore' in dni else {}), 'zuzycie': 'Zużycie',
             **({'od_razu': 'Zużyte od razu', 'oddanie': 'Oddanie do sieci'} if 'oddanie' in dni else {})}
    for kolumna, (klucz, podpis) in zip(st.columns(len(nazwy)), nazwy.items()):
        w = zakres_dni[klucz]
        kolumna.metric(podpis, 'brak danych' if w.notna().sum() == 0 else f'{liczba(w.sum(min_count=1), 0)} kWh')
        pierwszy = dni[klucz].first_valid_index()
        oczekiwane = 0 if pierwszy is None else len(zakres_dni.loc[pierwszy:])
        brakuje = 0 if pierwszy is None else int(zakres_dni.loc[pierwszy:, klucz].isna().sum())
        kolumna.caption(f'{oczekiwane - brakuje} dni z pomiarem' + (f', brak danych: {brakuje}' if brakuje else ''))

    co_miesiac = len(zakres_dni) > 92
    tabela = miesiecznie(zakres_dni) if co_miesiac else zakres_dni
    st.altair_chart(wykres_historii(tabela, serie, co_miesiac), width='stretch')
    st.caption('Puste miejsce oznacza brak danych. Sumy obejmują tylko dni z pomiarem, dlatego przy brakach są zaniżone.')
    with st.expander('Tabela'):
        opisy = {**{k: f'{v} [kWh]' for k, v in nazwy.items()}, **{f'dni_{k}': f'{v}: dni z pomiarem' for k, v in nazwy.items()}}
        widok = tabela.sort_index(ascending=False).rename(columns=opisy)
        widok.index = widok.index.strftime('%m.%Y' if co_miesiac else '%d.%m.%Y')
        st.dataframe(widok.round(1), width='stretch')


def porownanie_z_rokiem(prognoza, w, bledy, rok_temu, nazwy):
    """Tabela: prognoza i pomiar sprzed roku oraz błędy obu metod z testu na minionych okresach."""
    stosunek = prognoza.afore_do_sma()
    bez_afore = bool(stosunek) and 'afore' in rok_temu and rok_temu['afore'].isna().any()
    wiersze = []
    for klucz, nazwa in nazwy.items():
        if klucz not in w or klucz not in rok_temu or rok_temu[klucz].notna().mean() < 0.95:
            continue
        suma, b = rok_temu[klucz].sum(), bledy.get(klucz)
        opis = f'{liczba(suma, 0)} kWh'
        if bez_afore and klucz == 'produkcja':
            z_afore = suma + rok_temu['sma'].where(rok_temu['afore'].isna(), 0).sum() * stosunek
            opis = f'{liczba(suma, 0)} kWh, z Afore przez cały okres ok. {liczba(z_afore, 0)} kWh'
        elif bez_afore and klucz == 'oddanie':
            opis += ' (bez pełnej produkcji Afore)'
        if rok_temu[klucz].isna().any():
            opis += f' (pomiar z {rok_temu[klucz].notna().sum()} z {len(rok_temu)} dni)'
        wiersze.append({'Wielkość': nazwa, 'Prognoza': f"{liczba(w[klucz]['kwh'], 0)} kWh", 'Pomiar rok wcześniej': opis,
                        **({'Błąd prognozy': f"{liczba(b['blad_wzgledny_proc'], 0)}%", 'Błąd wartości sprzed roku': f"{liczba(b['rok_temu_proc'], 0)}%"} if b else {})})
    if not wiersze:
        return
    st.subheader('Porównanie z poprzednim rokiem')
    st.table(pd.DataFrame(wiersze).set_index('Wielkość'))
    if bledy:
        testy = min(b['testow'] for b in bledy.values())
        if testy < MIN_TESTOW:
            st.warning('Danych o zużyciu wystarczyło na jeden test tak długiego okresu, dlatego nie da się podać wiarygodnego błędu. Liczby w tabeli są orientacyjne.')
        else:
            st.caption(f'Błędy pochodzą z testu na {testy} minionych okresach (12.2025–11.2026) domu z projektu.')
    if bez_afore:
        st.caption('Rok wcześniej Afore nie działało przez cały okres. Produkcję z Afore obliczono z proporcji do SMA. Test obejmował głównie miesiące bez Afore, '
                   'dlatego jego błędów dla produkcji i oddania nie można wprost przenieść na nowe okresy.')


def wykres_miesiecy(miesiace, nazwy):
    dlugie = miesiace.rename(columns=nazwy).rename_axis('miesiąc').reset_index().melt('miesiąc', var_name='wielkość', value_name='kWh')
    dlugie['miesiąc'] = dlugie['miesiąc'].dt.strftime('%m.%Y')
    kolejnosc = [n for n in nazwy.values() if n in set(dlugie['wielkość'])]
    kolory = dict(zip(nazwy.values(), ['#2E6C9E', '#E08A1E', '#7FA650']))
    return alt.Chart(dlugie).mark_bar().encode(
        x=alt.X('miesiąc:N', title=None, sort=None, axis=alt.Axis(labelAngle=0)), xOffset=alt.XOffset('wielkość:N', sort=kolejnosc),
        y=alt.Y('kWh:Q', title='kWh na miesiąc', axis=alt.Axis(format='d')),
        color=alt.Color('wielkość:N', title=None, sort=kolejnosc, scale=alt.Scale(domain=kolejnosc, range=[kolory[k] for k in kolejnosc]), legend=alt.Legend(orient='top')),
        tooltip=['miesiąc', 'wielkość', alt.Tooltip('kWh:Q', format='.0f')]).properties(height=320)


def wybor_okresu(dzisiaj):
    """Początek i długość okresu w miesiącach."""
    a, b = st.columns([1, 1])
    rodzaj = a.segmented_control('Długość', ['Miesiąc', 'Kwartał', 'Rok'], default='Miesiąc', required=True, key='dlugosc')
    miesiac = dzisiaj.replace(day=1)
    if rodzaj == 'Miesiąc':
        opcje, ile = list(pd.date_range(miesiac, periods=13, freq='MS')), 1
        podpis = '{:%m.%Y}'.format
    elif rodzaj == 'Kwartał':
        opcje, ile = list(pd.date_range(dzisiaj.to_period('Q').start_time, periods=5, freq='QS')), 3
        podpis = lambda p: f'{["I", "II", "III", "IV"][p.quarter - 1]} kwartał {p.year}'          # noqa: E731
    else:
        nastepny = miesiac + pd.DateOffset(months=1)
        styczen = pd.Timestamp(dzisiaj.year + 1, 1, 1)
        opcje, ile = sorted({pd.Timestamp(dzisiaj.year, 1, 1), nastepny, styczen}), 12
        podpis = lambda p: f'rok {p.year}' if p.month == 1 else f'12 miesięcy od {p:%m.%Y}'         # noqa: E731
    return b.selectbox('Okres', opcje, index=1, format_func=podpis, key=f'okres_{ile}'), ile


def pokaz_okres(prognoza):
    poczatek, ile = wybor_okresu(prognoza.dzisiaj())
    dni = historia(prognoza)
    try:
        w = prognoza_okresu(prognoza, poczatek, ile, dni)
    except ValueError as e:
        st.info(str(e))
        return
    nazwy = {'produkcja': 'Produkcja łącznie', 'od_razu': 'Zużyte od razu', 'oddanie': 'Oddanie do sieci', 'zuzycie': 'Zużycie'}
    for kolumna, (klucz, podpis) in zip(st.columns(4), nazwy.items()):
        if klucz not in w:
            kolumna.metric(podpis, 'brak danych')
            continue
        kolumna.metric(podpis, f"{liczba(w[klucz]['kwh'], 0)} kWh")
        kolumna.write(f"Zakres: {liczba(w[klucz]['od_kwh'], 0)}–{liczba(w[klucz]['do_kwh'], 0)} kWh")
        if klucz == 'od_razu' and w['produkcja']['kwh'] > 0:
            kolumna.caption(f"{liczba(w[klucz]['kwh'] / w['produkcja']['kwh'] * 100, 0)}% produkcji")
    if w['dni_z_pomiarem']:
        st.write(f"Prognoza obejmuje {w['dni_z_pomiarem']} dni z pomiarem i {w['dni'] - w['dni_z_pomiarem']} dni prognozowanych.")
    st.caption(f"Pogody na tak długi okres nie da się przewidzieć. Wynik to średnia dla pogody z lat {w['lata'][0]}–{w['lata'][-1]}, "
               'a zakres pokazuje różnice między tymi latami, poszerzone o 5%.')
    if ile > 1:
        st.altair_chart(wykres_miesiecy(w['miesiace'], {k: nazwy[k] for k in ('zuzycie', 'od_razu', 'oddanie')}), width='stretch')
        st.caption('Słupki „Zużyte od razu” i „Oddanie do sieci” razem dają całą produkcję.')
    plik = prognoza.dane / 'blad_okresu.json'
    bledy = json.loads(plik.read_text(encoding='utf-8')).get(str(ile), {}) if plik.exists() else {}
    rok_wczesniej = poczatek - pd.DateOffset(years=1)
    zakres_dni = pd.date_range(rok_wczesniej, koniec_okresu(rok_wczesniej, ile))
    porownanie_z_rokiem(prognoza, w, bledy, dni.reindex(zakres_dni), nazwy)
    if prognoza.afore_do_sma():
        st.caption('Druga instalacja działa od listopada 2026 r., dlatego jej produkcja w pozostałych porach roku jest szacunkiem z proporcji do SMA.')


def opis_zakupu(s):
    """Wynik pełnego roku słowami: czy trzeba dokupić prąd i jak zależy to od pogody."""
    lat, od, do = s['lat'], s['do_zakupu']['od'], s['do_zakupu']['do']
    if round(do) == 0:
        return f'Nie trzeba będzie dokupować prądu, nawet przy najgorszej pogodzie z {lat} poprzednich lat.'
    if round(od) == 0:
        return f'Przy dobrej pogodzie nie trzeba będzie nic dokupować. Przy najgorszej z {lat} poprzednich lat zabraknie {liczba(do, 0)} kWh.'
    return f'Prąd trzeba będzie dokupić: {liczba(od, 0)} kWh przy najlepszej pogodzie z {lat} poprzednich lat, {liczba(do, 0)} kWh przy najgorszej.'


def pokaz_rozliczenie(prognoza):
    p = prognoza_rozliczenia(prognoza)
    if p is None:
        st.info('Rozliczenie wymaga pól „rozliczenie” i „instalacje” w config.yaml, parametrów z polecenia python -m src.rozliczenie i pogody z co najmniej trzech lat.')
        return
    k, ceny = p['wspolczynnik'], p['ceny']
    s = podsumuj(p, k)
    koniec = p['wiosna'] + pd.DateOffset(years=1) - pd.Timedelta(days=1)
    moc = liczba(p['moc'], 0 if p['moc'] == round(p['moc']) else 1)
    st.write(f'Instalacje mają razem {moc} kW, dlatego za 1 kWh oddaną do sieci można odebrać {liczba(k)} kWh. '
             + ('Powyżej 10 kW byłoby to 0,7 kWh.' if k == 0.8 else 'Do 10 kW byłoby to 0,8 kWh.') + ' Nieodebrana energia przepada po 12 miesiącach.')
    kwoty = None
    if ceny:
        nazwa = st.segmented_control('Cena energii', list(ceny['sprzedaz']), default=next(iter(ceny['sprzedaz'])), required=True, key='cennik')
        kwoty = koszty(p, k, ceny['sprzedaz'][nazwa], ceny['dystrybucja'])

    def wynik(tytul, zakup, zl):
        st.subheader(tytul)
        a, b = st.columns(2)
        a.metric('Prąd do kupienia', f"{liczba(zakup['kwh'], 0)} kWh")
        a.caption(f"Zależnie od pogody: {liczba(zakup['od'], 0)}–{liczba(zakup['do'], 0)} kWh" if round(zakup['do']) else 'Bez względu na pogodę')
        if zl:
            b.metric('Faktury razem', f"{liczba(zl['zl'], 0)} zł")
            b.caption(f"Zależnie od pogody: {liczba(zl['od'], 0)}–{liczba(zl['do'], 0)} zł. W tym opłaty stałe: {liczba(zl['stale'], 0)} zł.")

    if p['wiosna'] > prognoza.dzisiaj():
        poczatek = pd.Timestamp(p['magazyn'][0][0]) + pd.Timedelta(days=1)
        wynik(f"Do wiosny: {poczatek:%d.%m.%Y}–{p['wiosna'] - pd.Timedelta(days=1):%d.%m.%Y}", s['zima'], kwoty and kwoty['zima'])
        st.caption(f"Zapas w sieci na początku: {liczba(p['magazyn'][0][1], 0)} kWh (z ostatniej faktury).")
    wynik(f"Pełny rok: {p['wiosna']:%d.%m.%Y}–{koniec:%d.%m.%Y}", s['do_zakupu'], kwoty and kwoty['rok'])
    st.write(opis_zakupu(s))
    st.caption(f"Średnio dom pobierze z sieci {liczba(s['pobor']['kwh'], 0)} kWh, a za oddaną energię można odebrać {liczba(s['do_odbioru']['kwh'], 0)} kWh."
               + (f" Na koniec roku zostanie {liczba(s['zapas'], 0)} kWh zapasu." if round(s['zapas']) else ''))

    st.subheader('Kolejne faktury')
    t = s['okresy']
    tabela = pd.DataFrame({'Okres': [f'{a:%m.%Y}–{b:%m.%Y}' for a, b in zip(t['od'], t['do'])],
                           **{nazwa: [liczba(x, 0) for x in t[c]] for c, nazwa in {'pobor': 'Pobór z sieci', 'nadwyzka': 'Oddane', 'do_odbioru': 'Do odebrania',
                                                                                 'odebrane': 'Odebrane', 'do_zakupu': 'Do kupienia', 'magazyn': 'Zapas po rozliczeniu'}.items()}})
    if kwoty:
        tabela['Kwota faktury'] = [f'{liczba(x, 0)} zł' for x in kwoty['faktury']]
    st.table(tabela.set_index('Okres'))
    if ceny:
        st.caption('Kwoty brutto. Stawki dystrybucji: obecne do końca 2026 r. i zatwierdzone na 2027 r. Dla 2028 r. przyjęto stawki z 2027 r., bo nowych jeszcze nie ma.')
    st.caption('Wartości w kWh, średnia dla pogody z poprzednich lat. Pobór i oddanie są tu bilansowane w każdej godzinie, tak jak na fakturze, dlatego są mniejsze niż w innych zakładkach. '
               'Od kupionej energii płaci się cenę energii i zmienne opłaty dystrybucyjne, a opłaty stałe niezależnie od wyniku.')
    if prognoza.afore_do_sma():
        st.caption('Produkcję Afore wiosną i latem oszacowano z proporcji do SMA. To największa niepewność tego wyniku.')


NAZWY_MODELI = {'produkcja': 'Produkcja', 'zuzycie_jutro': 'Zużycie, gdy znane są ostatnie dni', 'zuzycie_pogoda': 'Zużycie tylko z pogody'}


def panel_uczenia(prognoza):
    """Uczenie na nowych danych i powrót do poprzednich modeli. Folder `models` pozostaje bez zmian."""
    st.subheader('Uczenie na nowych danych')
    wersja = aktywna_wersja(PROJEKT)
    st.write('Używane są modele z pracy.' if wersja is None else f'Używana jest wersja modeli z {pd.Timestamp(wersja.name[:10]):%d.%m.%Y}. Modele z pracy są zachowane.')
    dni = prognoza.z_pamieci('uczenie', lambda: stan(tabela_biezaca(prognoza), prognoza.modele))
    st.table(pd.DataFrame([{'Model': NAZWY_MODELI[k], 'Nowe pełne dni': str(v['nowe_dni']), 'Brakuje dni': str(v['brakuje'])} for k, v in dni.items()]).set_index('Model'))
    st.caption(f'Nowy model jest porównywany z obecnym na ostatnich {DNI_TESTU} dniach, których żaden z nich nie widział. Zastępuje obecny tylko wtedy, gdy myli się mniej.')
    a, b = st.columns(2)
    if a.button('Naucz na nowych danych', disabled=all(v['brakuje'] for v in dni.values()), width='stretch'):
        with st.spinner('Uczę i porównuję modele.'):
            st.session_state['uczenie'] = doucz(prognoza)
        wczytaj.clear()
        st.rerun()
    if b.button('Wróć do poprzednich modeli', disabled=wersja is None, width='stretch'):
        cofnij(PROJEKT)
        st.session_state.pop('uczenie', None)
        wczytaj.clear()
        st.rerun()
    for klucz, w in st.session_state.get('uczenie', {}).items():
        (st.success if w['zamiana'] else st.info)(
            f"{NAZWY_MODELI[klucz]}: błąd obecnego modelu {liczba(w['blad_obecny'], 2)} kWh, nowego {liczba(w['blad_nowy'], 2)} kWh. "
            + ('Używany jest nowy model.' if w['zamiana'] else 'Zostaje dotychczasowy model.'))


def pokaz_model(prognoza, folder):
    for klucz, opis in NAZWY_MODELI.items():
        m = prognoza.opis[klucz]
        st.write(f"**{opis}:** {m['algorytm']}, {m['dni_nauki']} dni ({m['dane_od']} – {m['dane_do']}), "
                 + (f"średni błąd w teście na 30 dniach {liczba(m['MAE_test_30_dni'], 2)} kWh." if 'MAE_test_30_dni' in m else f"średni błąd {liczba(m['MAE_ostatni_rok'], 2)} kWh."))
    st.write('Po pobraniu danych aplikacja sama je porządkuje i liczy prognozę od nowa. Modele nie uczą się automatycznie.')
    if folder == PROJEKT:
        panel_uczenia(prognoza)
    st.write('Model nauczono na danych jednego domu. Inny dom wymaga własnych danych i ponownego uczenia, zgodnie z plikiem INSTRUKCJA.md.')


st.set_page_config(page_title='Prognoza energii w domu', layout='wide')
st.title('Prognoza energii w domu')

with st.sidebar:
    dostepne = zrodla()
    folder = dostepne[st.radio('Dane', list(dostepne))]
    if folder == PROJEKT:
        panel_aktualizacji()
    if 'Dane z projektu' not in dostepne:
        st.caption(f'W folderze {PROJEKT.name} nie ma danych projektu, dlatego widać tylko próbkę demo.')

if folder == DEMO:
    st.warning('Próbka demo: zużycie energii jest sztuczne. Produkcja i pogoda są rzeczywiste, a data jest stała (28.12.2026).')

try:
    prognoza = wczytaj(str(folder))
except FileNotFoundError as e:
    st.error(f'Brak pliku {Path(e.filename).name}.')
    st.stop()

with st.sidebar:
    st.subheader('Ostatnie dane')
    for zrodlo, czas in ostatnie_dane(prognoza.raw).items():
        st.caption(f"{zrodlo}: {'brak danych' if czas is None else f'{czas:%d.%m.%Y}'}")

karta_prognoza, karta_okres, karta_rozliczenie, karta_historia, karta_model = st.tabs(['Prognoza dnia', 'Miesiąc, kwartał, rok', 'Rozliczenie z siecią', 'Historia', 'O modelu'])
with karta_prognoza:
    try:
        pokaz_prognoze(prognoza, folder)
    except (BrakDanych, DataPozaZakresem) as e:
        st.error(str(e))
with karta_okres:
    try:
        pokaz_okres(prognoza)
    except BrakDanych as e:
        st.error(str(e))
with karta_rozliczenie:
    try:
        pokaz_rozliczenie(prognoza)
    except BrakDanych as e:
        st.error(str(e))
with karta_historia:
    pokaz_historie(prognoza)
with karta_model:
    pokaz_model(prognoza, folder)
