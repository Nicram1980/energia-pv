# Prognoza produkcji i zużycia energii w domu z fotowoltaiką i pompą ciepła

## Opis
Projekt prognozuje dzienną produkcję energii z paneli fotowoltaicznych i dzienne zużycie energii w domu ogrzewanym pompą ciepła. Wykorzystuje ponad sześć lat danych z rzeczywistej instalacji, dane pogodowe i odczyty z faktur. Wynikiem jest lokalne API oraz aplikacja, która pokazuje historię i prognozę na najbliższe dni.

### Demo online
**[Otwórz demo aplikacji](https://energia-pv-demo.streamlit.app)** w przeglądarce, bez instalacji i logowania. Po dłuższej przerwie demo usypia. Trzeba wtedy kliknąć przycisk wybudzenia i poczekać około minuty.

### Prezentacja
**[Otwórz prezentację](https://nicram1980.github.io/energia-pv/prezentacja.html)** (16 slajdów) w przeglądarce, bez pobierania i logowania. Slajdy zmienia się strzałkami na klawiaturze, kliknięciem lub przesunięciem palcem, a klawisz F włącza pełny ekran. Dostępna jest też [wersja PDF](https://nicram1980.github.io/energia-pv/prezentacja.pdf).

[<img src="docs/prezentacja.jpg" alt="Pierwszy slajd prezentacji" width="480">](https://nicram1980.github.io/energia-pv/prezentacja.html)

### Filmy z działania aplikacji
Kliknięcie obrazka otwiera film w przeglądarce, bez pobierania.

| Na komputerze (81 s) | Na telefonie, wersja online (65 s) |
|---|---|
| [![Film: aplikacja na komputerze](docs/komputer.jpg)](https://nicram1980.github.io/energia-pv/#komputer) | [![Film: aplikacja na telefonie](docs/telefon.jpg)](https://nicram1980.github.io/energia-pv/#telefon) |

Zużycie energii w filmach jest sztuczne, a produkcja i pogoda są rzeczywiste.

## Problem
Instalacja nie ma magazynu energii, dlatego nadwyżka produkcji trafia do sieci, a niedobór jest z niej pobierany. W 2025 r. dom zużył bezpośrednio 31% własnej produkcji, co pokryło 19% zapotrzebowania. Prognoza pozwala zaplanować pracę urządzeń na dni z większą produkcją.

**Pytania badawcze:**
1. Ile energii instalacja wyprodukuje następnego dnia?
2. Ile energii zużyje dom następnego dnia?
3. Jak na zużycie wpływają pogoda i temperatura utrzymywana w domu?

**Kryterium sukcesu:** błąd wyraźnie mniejszy niż w prognozie naiwnej (wartość z poprzedniego dnia). Orientacyjnie podano też błąd sumy miesięcznej z progiem 5%, przyjętym po poznaniu wyników.

## Dane
| Źródło | Zawartość | Krok | Zakres |
|---|---|---|---|
| Energa | pobór z sieci i oddanie do sieci [kWh] | 1 godzina | 11.2024–12.2026 |
| SMA | produkcja pierwszej instalacji, ok. 8 kWp | 1 dzień, od 05.2024 także 5 minut | 06.2020–12.2026 |
| Afore | produkcja drugiej instalacji, 7 kWp | ok. 5 minut | 11.2026–12.2026 |
| eCoNET (pompa ciepła) | temperatura na zewnątrz, w domu, ciepłej wody i bufora | kilka minut | 10.2020–12.2026, z przerwami |
| Open-Meteo | temperatura, zachmurzenie, opady, śnieg, nasłonecznienie paneli | 1 godzina | 04.2020–12.2026 |
| Faktury Energi | odczyty liczników [kWh] | okres rozliczeniowy | 03.2021–11.2026 |

Praca obejmuje zamknięty okres danych, do 28.12.2026. Model produkcji uczono na danych z okresu 30.06.2020–27.12.2026, a model zużycia z okresu 25.11.2024–30.11.2026.

Dane surowe nie są częścią repozytorium, a z notatników usunięto wyniki pokazujące dzienne i godzinowe zużycie energii w domu. Foldery wskazuje się w `config/config.yaml`: `raw_dir` to zamknięty zbiór dla notatników, a `raw_dir_biezace` to dane bieżące dla API (można je też podać w zmiennej środowiskowej `ENERGIA_RAW_DIR`).

## Wyniki
Modele oceniono na ostatnim roku danych. Uczono je tylko na dniach wcześniejszych niż prognozowane, a zbiór uczący był powiększany co 30 dni.

**Dzienna produkcja SMA** (28.12.2025–27.12.2026)

| Model | MAE [kWh] | RMSE [kWh] | Czas obliczeń [s] |
|---|---|---|---|
| Prognoza naiwna | 5,33 | 8,01 | 0 |
| Regresja (Ridge) | 2,15 | 3,09 | 0,1 |
| SVR | 1,87 | 2,81 | 2,0 |
| Las losowy | 1,92 | 2,89 | 6,4 |
| **Boosting (wybrany)** | **1,90** | **2,87** | **3,2** |
| Sieć neuronowa | 1,97 | 2,91 | 8,5 |
| Średnia z trzech modeli | 1,76 | 2,74 | 11,9 |

Boosting wybrano na podstawie wcześniejszego roku, w którym miał najmniejszy błąd. Błąd sumy miesięcznej wynosi 3,2%, a współczynnik R² 0,96.

![Ważność cech oraz pomiar i prognoza produkcji](reports/figures/03_modeling_01.png)

**Dzienne zużycie domu** (23.11.2025–30.11.2026)

| Model | MAE [kWh] | RMSE [kWh] | Czas obliczeń [s] |
|---|---|---|---|
| Prognoza naiwna | 5,33 | 6,82 | 0 |
| Regresja (Ridge) | 4,32 | 5,47 | 0,1 |
| SVR | 4,36 | 5,71 | 0,2 |
| Las losowy | 4,23 | 5,48 | 4,5 |
| Boosting | 4,38 | 5,66 | 2,6 |
| Sieć neuronowa | 4,21 | 5,34 | 2,8 |
| **Średnia z trzech modeli (wybrana)** | **4,15** | **5,34** | **7,1** |

Błąd sumy miesięcznej wynosi 4,3%. W API, gdzie zużycie z bieżącego dnia nie jest jeszcze znane, MAE prognozy na jutro wynosi 4,3 kWh.

**Weryfikacja na fakturach:** regresja oparta na pogodzie odtwarza łączne zużycie z lat 2021–2024 z błędem 2%, a średni błąd pojedynczego okresu wynosi około 12%.

**Energia oddana do sieci:** średni błąd prognozy dziennej wynosi 2,2 kWh, a prognozy naiwnej 5,0 kWh. Obliczono go dla rzeczywistej pogody.

**Prognoza na miesiąc, kwartał i rok:** pogody na tak długi okres nie da się przewidzieć, dlatego prognoza jest średnią obliczeń dla pogody z poprzednich lat.

| Okres | Wielkość | Błąd prognozy | Błąd przy przyjęciu wartości sprzed roku | Pomiary w podanym zakresie |
|---|---|---|---|---|
| Miesiąc | produkcja | 6,3% | 5,2% | 11 z 12 |
| Miesiąc | zużycie | 8,9% | 6,9% | 10 z 12 |
| Miesiąc | oddanie do sieci | 11,7% | 6,6% | 9 z 12 |
| Kwartał | produkcja | 4,3% | 1,8% | 10 z 10 |
| Kwartał | zużycie | 5,3% | 5,5% | 9 z 10 |
| Kwartał | oddanie do sieci | 7,5% | 3,1% | 8 z 10 |

Kwartały w teście częściowo się pokrywają. Dla całego roku możliwy był tylko jeden test, dlatego błędu prognozy rocznej nie podano.

W teście (12.2025–11.2026) prognoza na ogół nie była dokładniejsza niż wartość sprzed roku. Uwzględnia jednak nową instalację i podaje zakres.

**Rozliczenie z siecią (system opustów):** Zasady odczytano z faktur: pobór i oddanie bilansuje się w każdej godzinie, a z nadwyżki można odebrać 80% (instalacja do 10 kW) lub 70% (powyżej 10 kW). Obie instalacje mają razem 15 kW, dlatego w prognozie przyjęto 70%. Energia nieodebrana w ciągu 12 miesięcy przepada. Obliczenia odtworzyły zakup energii z ośmiu faktur z okresu 04.2025–11.2026 z różnicą do 2 kWh.

| Prognoza na 04.2027–03.2028 | Wynik |
|---|---|
| Energia do odebrania | 6812 kWh |
| Pobór z sieci | 7236 kWh |
| Energia do kupienia | 424 kWh (54–952) |

W nawiasach podano zakres dla pogody z pięciu poprzednich lat. Wynik zależy od produkcji Afore wiosną i latem, którą oszacowano z proporcji do SMA.

**Nastawy pompy ciepła:** zmiana zużycia w sezonie grzewczym przy temperaturze wyższej o 1 °C i tej samej pogodzie.

| Temperatura | Zmiana zużycia [kWh na dzień] | Przedział ufności 95% |
|---|---|---|
| W domu | 2,1 | 1,0 do 2,9 |
| Bufora | 0,2 | −0,1 do 0,5 |

Wynik opisuje związek w danych, a nie potwierdzoną przyczynę. Przedział dla bufora obejmuje zero, dlatego jego wpływ jest niepewny. Z tej analizy wyłączono awarię pompy z 11–24.01.2025, gdy dom zużywał 60–92 kWh na dobę. Z tymi dniami wynik dla temperatury w domu wynosi 3,3 kWh (1,4 do 5,6).

## Ograniczenia
- Dane pochodzą z jednego domu.
- Błędy obliczono dla rzeczywistej pogody. Przy użyciu prognozy pogody będą większe.
- Panele SMA są zabrudzone. W 2026 r. instalacja dawała o 16% mniej energii z tej samej ilości promieniowania niż w 2021 r., ale udział zabrudzenia w tym spadku nie jest znany.
- Produkcję Afore oszacowano z proporcji do SMA, ponieważ instalacja działa dopiero od listopada 2026 r.

## Dalszy rozwój
Obecna wersja szacuje wpływ temperatury w domu i temperatury bufora. Sterownik pompy zapisuje pomiary, ale nie zapisuje zmian nastaw, dlatego wpływ bufora wymaga potwierdzenia w planowanym teście.

Planowane kroki:
1. Test temperatury bufora: na przemian dwa tygodnie na dotychczasowej i dwa na zmienionej nastawie, dwukrotnie, z zapisaniem dat zmian i bez zmiany innych nastaw.
2. Porównanie zużycia w obu ustawieniach z uwzględnieniem pogody.
3. Aktualizacja współczynników używanych w API i aplikacji.

## Green IT
- Dla każdego modelu porównano dokładność z czasem obliczeń.
- Do prognozy produkcji użyto jednego modelu boosting zamiast średniej z trzech, która wymaga prawie czterokrotnie dłuższych obliczeń.
- Sieci neuronowe uczono z wczesnym zatrzymaniem (early stopping).
- Obraz Dockera oparto na `python:3.11-slim`, a do środka trafiają tylko pliki potrzebne API.

## Uruchomienie
**Notatniki:**
```bash
pip install -r requirements.txt
jupyter lab
```
Kolejność: `01_eda`, `01b_pogoda`, `02_feature_engineering`, `03_modeling`. Tabelę z faktur tworzy polecenie `python -m src.faktury`, które należy uruchomić po zapisaniu `dzienne.csv` w notatniku `01_eda`.

**API:**
```bash
python -m uvicorn api.main:app
```
Zapisane modele nie są częścią repozytorium. Tworzy je notatnik `03_modeling`, który należy uruchomić przed API. Parametry i błędy dodatkowych prognoz zapisują polecenia `python -m src.oddanie`, `python -m src.okres` i `python -m src.rozliczenie`.

Formularz do prób: `http://127.0.0.1:8000/docs`. W systemie Windows można też uruchomić plik `START-API.bat`.

| Punkt | Opis |
|---|---|
| `POST /predict` | prognoza na jutro lub inny dzień objęty prognozą pogody, opcjonalnie ze zmianą temperatury w domu lub bufora |
| `GET /health` | stan usługi |
| `GET /model/info` | algorytmy, cechy, zakres danych i błędy modeli |

Przykład zapytania:
```bash
curl -X POST http://127.0.0.1:8000/predict -H "Content-Type: application/json" -d "{\"zmiana_temp_w_domu_c\": -1}"
```

**Aplikacja:**
```bash
python -m streamlit run app/aplikacja.py --server.address 127.0.0.1
```
W systemie Windows można uruchomić plik `START-APLIKACJA.bat`. Aplikacja pokazuje produkcję z podziałem na instalacje, zużycie i energię oddaną do sieci w wybranym okresie, prognozę na najbliższe dni, miesiąc, kwartał i rok, rozliczenie z siecią z kwotami kolejnych faktur oraz szacowany wpływ zmiany temperatury w domu i bufora. Po zebraniu 60 nowych dni pozwala nauczyć modele na nowszych danych. Nowy model zastępuje obecny tylko wtedy, gdy ma mniejszy błąd na ostatnich 30 dniach, a modele z projektu pozostają bez zmian. Działa także bez danych źródłowych, na próbce z folderu `demo`, w której zużycie energii jest sztuczne. Użycie z własnymi danymi opisano w pliku [INSTRUKCJA.md](INSTRUKCJA.md).

**Docker:**
```bash
docker build -t energia-pv .
docker run -p 127.0.0.1:8000:8000 -v "C:/folder/z/danymi:/dane:ro" energia-pv
```

**Testy:**
```bash
python -m pytest
```

**Sprawdzenie projektu bez danych źródłowych:** wyniki i wykresy są zapisane w notatnikach oraz w `reports/raport_wynikow.md`. Polecenie `python -m pytest` uruchamia testy API, obliczeń i aplikacji bez danych źródłowych. Aplikację można sprawdzić na próbce demo. Odtworzenie wyników z notatników i uruchomienie API wymagają danych źródłowych.

## Struktura projektu
```
energia-pv/
├── api/main.py              # FastAPI: /predict, /health, /model/info
├── app/aplikacja.py         # aplikacja Streamlit
├── config/config.yaml       # ścieżki i parametry
├── data/processed/          # tabele utworzone przez notatniki
├── demo/                    # próbka danych ze sztucznym zużyciem
├── models/                  # zapisane modele i metadata.json
├── notebooks/               # 01_eda, 01b_pogoda, 02_feature_engineering, 03_modeling
├── przyklad_dom/            # wzór plików dla własnych danych
├── reports/figures/         # wykresy
├── src/
│   ├── data_loader.py       # wczytywanie i czyszczenie danych
│   ├── pogoda.py            # pogoda godzinowa i dzienna
│   ├── features.py          # cechy modeli
│   ├── faktury.py           # tabela okresów rozliczeniowych
│   ├── prognoza.py          # prognoza używana przez API i aplikację
│   ├── biezace.py           # zużycie z najnowszych danych
│   ├── historia.py          # historia produkcji i zużycia
│   ├── oddanie.py           # energia oddana do sieci
│   ├── okres.py             # prognoza na miesiąc, kwartał i rok
│   ├── rozliczenie.py       # rozliczenie w systemie opustów
│   ├── aktualizacja.py      # uruchamianie skryptu pobierającego dane
│   ├── ucz.py               # uczenie modeli poza notatnikiem
│   ├── doucz.py             # uczenie na nowych danych i porównanie modeli
│   ├── wlasne_dane.py       # przygotowanie własnych danych
│   ├── przygotuj_demo.py    # utworzenie próbki demo
│   └── ocena_horyzontu.py   # błąd zależny od liczby dni od pomiaru
├── tests/                   # testy API, obliczeń i aplikacji
├── INSTRUKCJA.md            # użycie z własnymi danymi
└── Dockerfile
```

## Autor
Marcin Bętkowski
