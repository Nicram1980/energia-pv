"""Pogoda godzinowa (Open-Meteo) i jej wartości dzienne, liczone tak samo jak w notatniku 01b_pogoda."""
import pandas as pd

PANELE_WSCHOD, PANELE_ZACHOD = 9, 12        # liczba paneli SMA na każdej połaci dachu
CHWILOWE = ['temperatura_c', 'zachmurzenie_proc', 'pokrywa_sniegu_m']      # wartości z końca godziny


def wczytaj_pogode(*pliki):
    """Łączy pliki z pogodą (historia, prognoza). Dla powtórzonej godziny zostaje wartość z pierwszego pliku."""
    df = pd.concat([pd.read_csv(p, sep=';') for p in pliki], ignore_index=True)
    df.index = pd.DatetimeIndex(pd.to_datetime(df.pop('czas'), utc=True), name='czas_utc')
    df = df[~df.index.duplicated()].sort_index()
    df = df.reindex(pd.date_range(df.index.min(), df.index.max(), freq='h', name='czas_utc')).interpolate()
    df[CHWILOWE] = (df[CHWILOWE].shift(1) + df[CHWILOWE]) / 2
    df['slonce_wm2'] = (PANELE_WSCHOD * df['promieniowanie_wschod_wm2'] + PANELE_ZACHOD * df['promieniowanie_zachod_wm2']
                        ) / (PANELE_WSCHOD + PANELE_ZACHOD)
    return df


def pogoda_dzienna(godzinowa, strefa):
    """Wartości dzienne według czasu lokalnego, tylko dla dni z kompletem godzin."""
    lokalnie = godzinowa.tz_convert(strefa)
    dzien = lokalnie.index.normalize().tz_localize(None)
    dni = lokalnie.groupby(dzien).agg(
        temperatura_c=('temperatura_c', 'mean'),
        slonce_kwh_m2=('slonce_wm2', 'sum'),
        slonce_max_wm2=('slonce_wm2', 'max'),
        godziny_slonca=('slonce_wm2', lambda s: (s > 50).sum()),
        zachmurzenie_proc=('zachmurzenie_proc', 'mean'),
        opady_mm=('opady_mm', 'sum'),
        pokrywa_sniegu_m=('pokrywa_sniegu_m', 'max'),
        godzin=('slonce_wm2', 'size'))
    dni['slonce_kwh_m2'] /= 1000
    polnoc = dni.index.tz_localize(strefa)
    nastepna = (dni.index + pd.Timedelta(days=1)).tz_localize(strefa)
    pelne = dni['godzin'].to_numpy() == (nastepna - polnoc) / pd.Timedelta(hours=1)     # 23, 24 lub 25 godzin
    return dni.loc[pelne].drop(columns='godzin')
