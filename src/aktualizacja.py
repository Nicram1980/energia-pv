"""Uruchamianie zewnętrznego skryptu, który pobiera nowe dane z portali.

Skrypt i plik z hasłami leżą poza repozytorium. Jego ścieżkę podaje `skrypt_aktualizacji` w config.yaml.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml

ZRODLA = ['Energa', 'SMA', 'Solarman', 'eCoNET', 'Pogoda']
LIMIT_S = 1800


def skrypt_aktualizacji(projekt):
    """Ścieżka skryptu albo None i powód, dla którego aktualizacja jest niedostępna."""
    cfg = yaml.safe_load((Path(projekt) / 'config' / 'config.yaml').read_text(encoding='utf-8'))
    skrypt = cfg.get('skrypt_aktualizacji')
    if not skrypt or not Path(skrypt).is_file():
        return None, 'Aktualizacja jest wyłączona: nie znaleziono skryptu podanego w config.yaml (skrypt_aktualizacji).'
    zamkniete, biezace = Path(cfg['raw_dir']).resolve(), Path(cfg.get('raw_dir_biezace') or cfg['raw_dir']).resolve()
    if biezace == zamkniete or zamkniete in biezace.parents:
        return None, 'Aktualizacja jest wyłączona: raw_dir_biezace wskazuje zamknięty zbiór danych.'
    return Path(skrypt), ''


def odczytaj_wynik(tekst):
    """Lista (źródło, czy się udało, opis) z podsumowania wypisanego przez skrypt."""
    podsumowanie = tekst.rpartition('=== PODSUMOWANIE ===')[2]
    wynik = []
    for nazwa in ZRODLA:
        m = re.search(rf'^{nazwa}\s+(OK|BŁĄD)[,:]?\s*(.*)$', podsumowanie, re.MULTILINE)
        if m is None:
            wynik.append((nazwa, False, 'brak wyniku'))
        else:
            opis = re.sub(r'https?://\S+', '[adres]', m[2])[:200]
            wynik.append((nazwa, m[1] == 'OK', opis))
    return wynik


def aktualizuj(skrypt):
    srodowisko = {**os.environ, 'PYTHONIOENCODING': 'utf-8', 'PYTHONUTF8': '1'}
    try:
        r = subprocess.run([sys.executable, str(skrypt)], cwd=skrypt.parent, env=srodowisko, timeout=LIMIT_S,
                           stdin=subprocess.DEVNULL, capture_output=True, encoding='utf-8', errors='replace')
    except subprocess.TimeoutExpired:
        return [('Skrypt', False, 'przekroczono limit 30 minut')]
    if '=== PODSUMOWANIE ===' not in r.stdout:
        ostatnia = (r.stderr.strip().splitlines() or ['nieznany błąd'])[-1]
        return [('Skrypt', False, re.sub(r'https?://\S+', '[adres]', ostatnia)[:200])]
    return odczytaj_wynik(r.stdout)
