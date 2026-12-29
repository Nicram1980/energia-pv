# Raport z wynikami: prognoza produkcji i zużycia energii w domu

Autor: Marcin Bętkowski
Dane do: 27.12.2026

## 1. Podsumowanie

| Pytanie | Wynik | Punkt odniesienia |
|---|---|---|
| Dzienna produkcja SMA | MAE 1,90 kWh | prognoza naiwna: 5,33 kWh |
| Dzienne zużycie domu | MAE 4,15 kWh | prognoza naiwna: 5,33 kWh |
| Zużycie w latach 2021–2024 | błąd sumy 2% | odczyty z faktur |
| Temperatura w domu wyższa o 1 °C | zużycie większe o ok. 2,1 kWh na dzień | przedział ufności 95%: 1,0–2,9 kWh |
| Temperatura bufora wyższa o 1 °C | zużycie większe o ok. 0,2 kWh na dzień | przedział ufności 95%: −0,1 do 0,5 kWh |

Błąd prognozy produkcji jest o 64% mniejszy niż w prognozie naiwnej, a prognozy zużycia o 22%. Prognoza naiwna przyjmuje wartość z poprzedniego dnia.

## 2. Dane i sposób oceny

Dane obejmują produkcję instalacji SMA (06.2020–12.2026), godzinowy pobór i oddanie energii (11.2024–12.2026), pomiary pompy ciepła (10.2020–12.2026, z przerwami), dane pogodowe (04.2020–12.2026) oraz 36 okresów rozliczeniowych z faktur (03.2021–11.2026). Do uczenia modelu produkcji użyto 2318 dni, a modelu zużycia 716 dni.

Model uczy się wyłącznie na dniach wcześniejszych niż prognozowane. Prognozuje 30 dni, które są następnie dołączane do zbioru uczącego, a procedura jest powtarzana przez cały rok. Miarami jakości są średni błąd bezwzględny (MAE) i pierwiastek błędu średniokwadratowego (RMSE), oba w kWh na dzień.

## 3. Prognoza produkcji

Model wybrano na podstawie okresu 28.12.2024–27.12.2025. Ocena dotyczy okresu 28.12.2025–27.12.2026, który nie był użyty przy wyborze.

| Model | MAE, rok wyboru | MAE, rok oceny | RMSE, rok oceny | Czas [s] |
|---|---|---|---|---|
| Prognoza naiwna | 5,91 | 5,33 | 8,01 | 0 |
| Regresja (Ridge) | 2,37 | 2,15 | 3,09 | 0,1 |
| SVR | 2,48 | 1,87 | 2,81 | 2,0 |
| Las losowy | 2,23 | 1,92 | 2,89 | 6,4 |
| **Boosting (wybrany)** | **2,09** | **1,90** | **2,87** | **3,2** |
| Sieć neuronowa | 2,14 | 1,97 | 2,91 | 8,5 |
| Średnia z trzech modeli | 2,15 | 1,76 | 2,74 | 11,9 |

Średnia z trzech modeli (SVR, las losowy i boosting) miała mniejszy błąd w roku oceny, ale nie w roku wyboru. Wybór na podstawie roku oceny zawyżyłby ocenę jakości, dlatego pozostawiono boosting. Jego błąd sumy miesięcznej wynosi 3,2%, a współczynnik R² 0,96.

Strojenie 12 zestawów hiperparametrów nie poprawiło wyniku (MAE 2,18 wobec 2,09 kWh w roku wyboru).

![Ważność cech oraz pomiar i prognoza produkcji](figures/03_modeling_01.png)

### Analiza błędów

| Dni | Liczba dni | MAE [kWh] | Średnia produkcja [kWh] | Błąd względny |
|---|---|---|---|---|
| Pogodne | 65 | 1,3 | 27,7 | 4,8% |
| Zmienne | 145 | 2,3 | 23,0 | 10,0% |
| Pochmurne | 155 | 1,8 | 10,8 | 16,3% |

O prognozie decyduje dzienna suma nasłonecznienia. Największe błędy, do 13 kWh, to głównie zawyżone prognozy w dni o zmiennym lub dużym zachmurzeniu. Nasłonecznienie pochodzi z danych pogodowych dla okolicy, a nie z pomiaru na dachu.

## 4. Prognoza zużycia

Ocena dotyczy okresu 23.11.2025–30.11.2026.

| Model | MAE | RMSE | Czas [s] |
|---|---|---|---|
| Prognoza naiwna | 5,33 | 6,82 | 0 |
| Regresja (Ridge) | 4,32 | 5,47 | 0,1 |
| SVR | 4,36 | 5,71 | 0,2 |
| Las losowy | 4,23 | 5,48 | 4,5 |
| Boosting | 4,38 | 5,66 | 2,6 |
| Sieć neuronowa | 4,21 | 5,34 | 2,8 |
| **Średnia z trzech modeli (wybrana)** | **4,15** | **5,34** | **7,1** |

Danych było za mało, aby wydzielić osobny rok do wyboru modelu. Wybór i ocena opierają się na tym samym okresie, dlatego podany błąd może być nieco zaniżony. Różnic rzędu 0,1–0,2 kWh między modelami nie należy uznawać za istotne.

Błąd sumy miesięcznej wynosi 4,3%. W API zużycie z bieżącego dnia nie jest jeszcze znane i MAE prognozy na jutro wynosi 4,3 kWh.

### Weryfikacja na fakturach

Regresję opartą na pogodzie i kalendarzu porównano z 23 okresami rozliczeniowymi z lat 2021–2024, które nie były użyte do uczenia. Łączne zużycie (35 618 kWh) odtworzyła z błędem 2%, a średni błąd pojedynczego okresu wynosi około 12%. Od grudnia 2023 r. do końca stycznia 2024 r. zużycie było o około 25% wyższe od prognozowanego. Przyczyny nie ustalono.

![Zużycie z faktur i prognoza](figures/03_modeling_02.png)

## 5. Nastawy pompy ciepła

Analiza obejmuje 415 dni, w których średnia temperatura zewnętrzna była niższa niż 12 °C. Uwzględniono wpływ pogody. Tabela podaje zmianę zużycia przy temperaturze wyższej o 1 °C.

| Temperatura | Okres | Zmiana zużycia [kWh na dzień] | Przedział ufności 95% |
|---|---|---|---|
| W domu | oba sezony | 2,1 | 1,0 do 2,9 |
| W domu | zima 2024/25 | 1,4 | −0,7 do 3,2 |
| W domu | zima 2025/26 | 0,9 | −1,0 do 2,7 |
| Ciepłej wody | oba sezony | 0,8 | 0,2 do 1,4 |
| Bufora | oba sezony (396 dni) | 0,2 | −0,1 do 0,5 |
| Bufora | od 10.2025 | 0,4 | 0,0 do 0,8 |

### Dni awarii

Z analizy wyłączono 11–24.01.2025. Temperatura za sprężarką przekraczała wtedy 100 °C, bufor miał około 31 °C, a dom zużywał 60–92 kWh na dobę. Z tymi dniami wynik dla temperatury w domu wynosi 3,3 kWh (1,4 do 5,6), a dla bufora −0,2 kWh (−0,8 do 0,4).

### Interpretacja

Wyniki opisują związek w danych, a nie potwierdzoną przyczynę. W pojedynczych sezonach przedziały dla temperatury w domu obejmują zero. Wpływ bufora jest niepewny i wymaga planowanej zmiany nastaw. Temperatury mieszacza nie analizowano, ponieważ jest stała (około 28 °C).

## 6. Energia oddana do sieci i prognozy długookresowe

### Energia oddana do sieci

Oddanie do sieci to produkcja pomniejszona o część zużytą na miejscu. Autokonsumpcja rośnie z produkcją coraz wolniej, ponieważ dom ma ograniczone zapotrzebowanie w każdej godzinie. Zależność opisano wzorem z dwoma parametrami, dobranymi do 770 dni pomiarów.

W ostatnim roku średni błąd wynosi 2,2 kWh na dzień, a prognozy naiwnej 5,0 kWh. Do obliczeń użyto prognoz produkcji i zużycia oraz rzeczywistej pogody.

### Prognoza na miesiąc, kwartał i rok

Pogody na tak długi okres nie da się przewidzieć. Modele liczą więc ten sam okres dla pogody z każdego poprzedniego roku. Wynikiem jest średnia, a zakres obejmuje różnice między latami, poszerzone o 5%.

| Okres | Wielkość | Błąd prognozy | Błąd przy przyjęciu wartości sprzed roku | Pomiary w podanym zakresie |
|---|---|---|---|---|
| Miesiąc | produkcja | 6,3% | 5,2% | 11 z 12 |
| Miesiąc | zużycie | 8,9% | 6,9% | 10 z 12 |
| Miesiąc | oddanie do sieci | 11,7% | 6,6% | 9 z 12 |
| Kwartał | produkcja | 4,3% | 1,8% | 10 z 10 |
| Kwartał | zużycie | 5,3% | 5,5% | 9 z 10 |
| Kwartał | oddanie do sieci | 7,5% | 3,1% | 8 z 10 |

Kwartały w teście częściowo się pokrywają. Dla całego roku możliwy był tylko jeden test, dlatego błędu prognozy rocznej nie podano.

Test obejmuje okres 12.2025–11.2026. Modele uczono tylko na wcześniejszych dniach. Poszerzenie zakresu o 5% wybrano na podstawie tych samych okresów, dlatego liczba trafień może być zawyżona. Prognoza na ogół nie była dokładniejsza niż wartość sprzed roku, ale uwzględnia nową instalację i podaje zakres. Podanych błędów nie należy mylić z błędami sumy miesięcznej 3,2% i 4,3%, które obliczono przy znanej pogodzie.

### Rozliczenie z siecią

Zasady odczytano z faktur: pobór i oddanie bilansuje się w każdej godzinie, a z nadwyżki można odebrać 80% (instalacja do 10 kW) lub 70% (powyżej 10 kW). Obie instalacje mają razem 15 kW, dlatego w prognozie przyjęto 70%. Energia nieodebrana w ciągu 12 miesięcy przepada. Obliczenia odtworzyły zakup energii z ośmiu faktur z okresu 04.2025–11.2026 z różnicą do 2 kWh.

| Prognoza na 04.2027–03.2028 | Wynik |
|---|---|
| Energia do odebrania | 6812 kWh |
| Pobór z sieci | 7236 kWh |
| Energia do kupienia | 424 kWh (54–952) |

W nawiasach podano zakres dla pogody z pięciu poprzednich lat. Wynik zależy od produkcji Afore wiosną i latem, którą oszacowano z proporcji do SMA.

## 7. Efektywność obliczeniowa

Boosting zmniejsza błąd prognozy produkcji o 0,25 kWh względem regresji i wymaga około 3 sekund obliczeń. Średnia z trzech modeli wymaga prawie 12 sekund. Sieci neuronowe uczono z wczesnym zatrzymaniem.

## 8. Ograniczenia

- Dane pochodzą z jednego domu.
- Dni awarii pompy (11–24.01.2025) wyłączono z analizy nastaw, ale pozostały w danych uczących modeli zużycia.
- Błędy obliczono dla rzeczywistej pogody. Przy użyciu prognozy pogody będą większe.
- Panele SMA są zabrudzone. W 2026 r. instalacja dawała o 16% mniej energii z tej samej ilości promieniowania niż w 2021 r., ale udział zabrudzenia w tym spadku nie jest znany.
- Instalacja Afore działa od listopada 2026 r. i nie ma jeszcze własnego modelu. Jej produkcję oszacowano z proporcji do SMA, dlatego prognozy produkcji i oddania dla wiosny i lata są niepewne.

## 9. Dalszy rozwój

Obecna wersja szacuje wpływ temperatury w domu i temperatury bufora. Sterownik pompy zapisuje pomiary, ale nie zapisuje zmian nastaw, dlatego wpływ bufora wymaga potwierdzenia w planowanym teście.

Planowane kroki:
1. Test temperatury bufora: na przemian dwa tygodnie na dotychczasowej i dwa na zmienionej nastawie, dwukrotnie, z zapisaniem dat zmian i bez zmiany innych nastaw.
2. Porównanie zużycia w obu ustawieniach z uwzględnieniem pogody.
3. Aktualizacja współczynników używanych w API i aplikacji.

## 10. Odtworzenie wyników

Wyniki pochodzą z notatnika `notebooks/03_modeling.ipynb`, a wyniki z punktu 6 ze skryptów `src/oddanie.py`, `src/okres.py` i `src/rozliczenie.py`. Wersje bibliotek podano w `requirements.txt`. Przy uruchomieniu na innym komputerze błędy modeli mogą różnić się o około 0,02 kWh.
