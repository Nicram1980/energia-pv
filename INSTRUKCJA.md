# Instrukcja: aplikacja z prognozą energii

Aplikacja działa lokalnie, na własnym komputerze. Pokazuje historię produkcji i zużycia energii oraz prognozę na najbliższe dni oraz na miesiąc, kwartał i rok.

## 1. Instalacja
Wymagany jest Python 3.11 lub nowszy (sprawdzono na 3.14).

```bash
pip install -r requirements.txt
python -m streamlit run app/aplikacja.py --server.address 127.0.0.1
```

W systemie Windows można uruchomić plik `START-APLIKACJA.bat`. Bez danych źródłowych dostępna jest próbka demo. Zużycie energii w tej próbce jest sztuczne.

## 2. Modele
| Prognoza | Model | Dane wejściowe |
|---|---|---|
| Produkcja | boosting (`HistGradientBoostingRegressor`) | nasłonecznienie, zachmurzenie, temperatura, opady, śnieg, pora roku |
| Zużycie | średnia z SVR, lasu losowego i boostingu | pogoda, kalendarz, zużycie z poprzednich dni |
| Zużycie w miesiącu, kwartale i roku | regresja liniowa (Ridge) | pogoda i kalendarz |
| Oddanie do sieci | wzór z dwoma dobranymi parametrami (`src/oddanie.py`) | prognoza produkcji i zużycia, godziny ze słońcem |

Prognoza na miesiąc, kwartał lub rok to średnia z obliczeń dla pogody z co najmniej trzech poprzednich lat.

Pliki modeli nie są częścią repozytorium. Aplikacja uczy je na próbce demo przy pierwszym uruchomieniu, a dla własnych danych tworzy je polecenie z punktu 3.

Modele z pracy uczono na danych **jednego domu**. Ich wyników nie można przenieść na inny dom, dlatego trzeba je nauczyć na własnych pomiarach.

## 3. Własne dane
1. Skopiuj folder `przyklad_dom` pod nazwą `moj_dom`. Folder `moj_dom` jest pomijany przez Git.
2. W pliku `moj_dom/dom.yaml` wpisz współrzędne, nachylenie paneli oraz azymut i liczbę paneli na każdej połaci.
3. W pliku `moj_dom/pomiary.csv` zastąp przykład własnymi pomiarami.
4. Uruchom:

```bash
python -m src.wlasne_dane moj_dom
```

Polecenie pobiera pogodę z Open-Meteo (wysyła tylko współrzędne i ustawienie paneli), oblicza cechy, uczy modele i wypisuje ich średni błąd. Po ponownym uruchomieniu aplikacji pojawia się zestaw „Własne dane (moj_dom)”. Aby nauczyć modele na nowszych pomiarach, należy uzupełnić pliki i uruchomić polecenie jeszcze raz.

### Format pliku `pomiary.csv`
| Kolumna | Znaczenie | Wymagana |
|---|---|---|
| `data` | dzień, `RRRR-MM-DD` | tak |
| `produkcja_kwh` | produkcja całej instalacji w ciągu dnia | tak |
| `zuzycie_kwh` | zużycie domu w ciągu dnia | tak |
| `oddanie_kwh` | energia oddana do sieci w ciągu dnia, potrzebna do prognozy oddania | nie |
| `temp_wew` | średnia temperatura w domu [°C] | nie |
| `temp_cwu` | średnia temperatura ciepłej wody [°C] | nie |

- Zużycie domu to pobór z sieci + produkcja − energia oddana do sieci.
- Potrzeba co najmniej 200 pełnych dni, a najlepiej ponad roku, aby model poznał wszystkie pory roku.
- Prognoza na miesiąc, kwartał lub rok wymaga pomiarów z ponad trzech lat, ponieważ pogoda jest pobierana dla okresu pomiarów.
- Brak pomiaru należy zostawić jako puste pole. Zero oznacza, że produkcji lub zużycia nie było.

## 4. Aktualizacja danych
Dla własnego domu dopisz nowe dni do `pomiary.csv` i ponownie uruchom polecenie z punktu 3.

Przycisk „Aktualizuj dane” uruchamia skrypt wskazany w `config/config.yaml` (`skrypt_aktualizacji`). Skrypt pobierający dane z portali zależy od dostawcy energii i falownika, dlatego nie jest częścią repozytorium. Hasła należy przechowywać poza folderem projektu.

## 5. Ograniczenia
- Dokładność prognozy zależy od jakości i długości własnych pomiarów oraz od prognozy pogody.
- Suwaki temperatury w domu i bufora działają tylko dla domu z pracy i próbki demo. Dla innego domu wpływ nastaw trzeba oszacować osobno.
- Dane pogodowe pochodzą z Open-Meteo.com (CC BY 4.0). Bezpłatny dostęp dotyczy użytku niekomercyjnego.
