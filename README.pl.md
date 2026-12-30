<p align="center">
  <a href="README.md"><img src="https://img.shields.io/badge/English-6e7781?style=for-the-badge" alt="English"></a>
  <a href="README.es.md"><img src="https://img.shields.io/badge/Espa%C3%B1ol-6e7781?style=for-the-badge" alt="Español"></a>
  <a href="README.eu.md"><img src="https://img.shields.io/badge/Euskara-6e7781?style=for-the-badge" alt="Euskara"></a>
  <a href="README.ca.md"><img src="https://img.shields.io/badge/Catal%C3%A0-6e7781?style=for-the-badge" alt="Català"></a>
  <a href="README.gl.md"><img src="https://img.shields.io/badge/Galego-6e7781?style=for-the-badge" alt="Galego"></a>
  <a href="README.pt.md"><img src="https://img.shields.io/badge/Portugu%C3%AAs-6e7781?style=for-the-badge" alt="Português"></a>
  <a href="README.fr.md"><img src="https://img.shields.io/badge/Fran%C3%A7ais-6e7781?style=for-the-badge" alt="Français"></a>
  <a href="README.de.md"><img src="https://img.shields.io/badge/Deutsch-6e7781?style=for-the-badge" alt="Deutsch"></a>
  <a href="README.ru.md"><img src="https://img.shields.io/badge/%D0%A0%D1%83%D1%81%D1%81%D0%BA%D0%B8%D0%B9-6e7781?style=for-the-badge" alt="Русский"></a>
  <a href="README.zh.md"><img src="https://img.shields.io/badge/%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-6e7781?style=for-the-badge" alt="简体中文"></a>
  <a href="README.it.md"><img src="https://img.shields.io/badge/Italiano-6e7781?style=for-the-badge" alt="Italiano"></a>
  <a href="README.pl.md"><img src="https://img.shields.io/badge/Polski-0969da?style=for-the-badge" alt="Polski"></a>
</p>

# MantPro

<p align="center">
  <img src="recursos/logo.png" alt="Logo MantPro" width="200"/>
</p>

<p align="center">
  <strong>Darmowy system CMMS o otwartym kodzie źródłowym do zarządzania konserwacją prewencyjną i naprawami w zakładzie, warsztacie lub flocie – z komputera, telefonu z Androidem lub przeglądarki.</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10+-blue.svg" alt="Python">
  <img src="https://img.shields.io/badge/Flutter-3.47+-02569B.svg" alt="Flutter">
  <img src="https://img.shields.io/badge/License-AGPL%20v3-blue.svg" alt="License">
  <img src="https://img.shields.io/badge/Platform-Windows%20%7C%20Linux%20%7C%20Android%20%7C%20Web-lightgrey.svg" alt="Platform">
  <img src="https://img.shields.io/badge/Offline--first-✔-success.svg" alt="Offline-first">
  <img src="https://img.shields.io/badge/Self--hosted-za%20darmo%20na%20zawsze-orange.svg" alt="Na własnym serwerze: za darmo na zawsze">
</p>

<p align="center">
  <a href="https://sourceforge.net/projects/mantpro/"><picture><source media="(prefers-color-scheme: dark)" srcset="Capturas/premios/sourceforge-rising-star-black.svg"><img src="Capturas/premios/sourceforge-rising-star-white.svg" alt="Nagroda Rising Star od SourceForge" title="Nagroda Rising Star od SourceForge" width="110"></picture></a>
  <a href="https://sourceforge.net/projects/mantpro/"><picture><source media="(prefers-color-scheme: dark)" srcset="Capturas/premios/sourceforge-users-love-us-black.svg"><img src="Capturas/premios/sourceforge-users-love-us-white.svg" alt="Nagroda Users Love Us od SourceForge" title="Nagroda Users Love Us od SourceForge" width="110"></picture></a>
</p>

<p align="center">
  <strong>Strona: <a href="https://mantpro-cloud.com/pl/">mantpro-cloud.com</a></strong> · <a href="https://github.com/AnabasaSoft/MantPro/releases/latest">Pobierz</a> · <a href="https://mantpro-cloud.com/pl/#cloud">MantPro Cloud (opcjonalnie)</a>
</p>

---

## 📋 Spis treści

- [Jaki problem rozwiązuje?](#-jaki-problem-rozwiązuje)
- [Dla kogo jest?](#-dla-kogo-jest)
- [Dlaczego MantPro?](#-dlaczego-mantpro-a-nie-komercyjny-system-cmms)
- [Film demonstracyjny](#-film-demonstracyjny)
- [Zrzuty ekranu](#-zrzuty-ekranu)
- [Do pobrania](#-do-pobrania)
- [Funkcje](#-funkcje)
- [Wymagania](#-wymagania)
- [Instalacja](#-instalacja)
- [Użytkowanie](#-użytkowanie)
- [Użytkownicy i dostęp](#-użytkownicy-i-dostęp)
- [Maszyny](#-maszyny)
- [Stan magazynowy](#-magazyn)
- [Zakłady i magazyny](#-zakłady-i-magazyny)
- [Synchronizacja komputer–telefon](#-synchronizacja-komputertelefon)
- [MantPro Cloud](#-mantpro-cloud)
- [Kopie zapasowe](#-kopie-zapasowe)
- [Współtworzenie](#-współtworzenie)
- [Licencja](#-licencja)
- [Kontakt](#-kontakt)
- [Podziękowania](#-podziękowania)

---

## 🧩 Jaki problem rozwiązuje?

W wielu małych i średnich warsztatach oraz zakładach utrzymanie ruchu
prowadzi się na kartkach, we wspólnym arkuszu Excel i w wiadomościach na
WhatsAppie. To działa, dopóki ktoś nie musi ustalić, **co dokładnie zrobiono
przy konkretnej maszynie**, kto to zrobił, kiedy i z jakich materiałów – a te
informacje są rozrzucone po trzech różnych miejscach (albo nie ma ich nigdzie).

**MantPro zbiera to w jednym miejscu**: każdy technik rejestruje swoją pracę
z telefonu, od razu na miejscu, w razie potrzeby ze zdjęciami przed i po,
a na komputerze wszystko jest uporządkowane według maszyny, daty i osoby,
gotowe do sprawdzenia lub wygenerowania raportu PDF.

Nie chcesz niczego instalować na komputerach w biurze? Z **[MantPro Web](https://app.mantpro-cloud.com)** (w ramach MantPro Cloud) z MantPro korzysta się **bezpośrednio w przeglądarce**, bez aplikacji na komputer: te same dane, użytkownicy i uprawnienia, a to, co zrobisz w wersji webowej, trafia na telefony i na każdy komputer – i odwrotnie. Można ją [wypróbować bez rejestracji](https://app.mantpro-cloud.com/demo).

## 🎯 Dla kogo jest?

Dla osób, które na co dzień zajmują się utrzymaniem ruchu, a nie dla działów
IT: techników utrzymania ruchu, kierowników zakładów, warsztatów, małych
i średnich firm przemysłowych oraz magazynierów, którzy potrzebują rzeczywistej
kontroli nad maszynami, pracami i stanem magazynowym bez polegania na
rozproszonych arkuszach.

## 🆚 Dlaczego MantPro, a nie komercyjny system CMMS?

- **Otwarty kod i za darmo**: kod źródłowy na licencji AGPL-3.0, bez limitu
  techników, maszyn ani wpisów
- **Na własnym serwerze: za darmo na zawsze**: po instalacji na własnym komputerze lub serwerze nie płacisz za użytkownika ani za miesiąc korzystania
- **Twoje dane w twojej infrastrukturze**: baza danych znajduje się na twoim
  komputerze; nie zależysz od tego, czy jakaś usługa w chmurze innej firmy
  będzie istniała za rok
- **Prawdziwy tryb offline**: telefon działa przez całą zmianę bez internetu
  i bez połączenia z komputerem, a synchronizuje się, gdy tylko sieć wróci
- **Powstał w samym utrzymaniu ruchu**: funkcje wynikały z prawdziwych potrzeb
  warsztatu (zdjęcia przed i po, powiązanie z maszyną, stan części zamiennych,
  cykliczne przypomnienia...), a nie z ogólnej listy wymagań dla systemów CMMS

| | MantPro | Typowy komercyjny CMMS |
|---|---|---|
| **Cena** | Za darmo (na własnym serwerze) | Miesięczna opłata za użytkownika |
| **Użytkownicy, maszyny i wpisy** | Bez limitu | Zależnie od wykupionego planu |
| **Gdzie są twoje dane** | Na twoim komputerze lub serwerze | W chmurze dostawcy |
| **Aplikacja mobilna offline** | Przez całą zmianę | Często ograniczona lub tylko do odczytu |
| **Magazyn części zamiennych** | W zestawie | Często jako osobny moduł |
| **Kod źródłowy** | Otwarty (AGPL-3.0) | Zamknięty |
| **Jeśli dostawca zniknie** | Korzystasz dalej | Zostajesz bez usługi |

*Porównanie z typowym modelem komercyjnych systemów CMMS w chmurze; każdy produkt jest inny.*

## 🎬 Film demonstracyjny

https://github.com/user-attachments/assets/11572710-e0ba-4f8b-b914-0a959006d4fb

## 📸 Zrzuty ekranu

### Aplikacja na komputer

<p align="center">
  <img src="Capturas/Dashboard.png" alt="Pulpit" width="30%"/>
  <img src="Capturas/Maquinas.png" alt="Maszyny i części zamienne" width="30%"/>
  <img src="Capturas/Almacen.png" alt="Zarządzanie magazynem" width="30%"/>
</p>

### Aplikacja mobilna

<p align="center">
  <img src="Capturas/Dashboard-movil.jpg" alt="Pulpit w telefonie" width="30%"/>
  <img src="Capturas/Almacen-movil.jpg" alt="Magazyn w telefonie" width="30%"/>
  <img src="Capturas/Historial-movil.jpg" alt="Historia w telefonie" width="30%"/>
</p>

---

## 📦 Do pobrania

Gotowe wersje można pobrać z [GitHub Releases](https://github.com/AnabasaSoft/MantPro/releases):

- **Windows**: instalator (`MantPro_Setup_v….exe`) lub samodzielny plik `.exe`
- **Linux**: 
  - Plik wykonywalny dla Linuksa
  - Przenośny AppImage
  - Pakiety `.deb` (Debian, Ubuntu…) i `.rpm` (Fedora, openSUSE…), podpisane GPG
  - Dostępny także w **AUR** (Arch User Repository)
  - Dostępny także w [**OBS**](https://build.opensuse.org/package/show/home:danitxu79/MantPro) (openSUSE Build Service) dla openSUSE Tumbleweed i Slowroll oraz dla Fedory 43
- **Android**: pliki `.apk` do bezpośredniej instalacji
  - `MantPro.apk`: aplikacja do prac konserwacyjnych
  - `MantProStock.apk`: aplikacja do stanów magazynowych
  - `MantProOperarios.apk`: tablet do zgłoszeń dla operatorów
- **Przeglądarka**: bez pobierania czegokolwiek, z [MantPro Web](https://app.mantpro-cloud.com) (w ramach MantPro Cloud). [Wypróbuj bez rejestracji](https://app.mantpro-cloud.com/demo).

Wersje oznaczone jako *pre-release* (`v3.10.2-dev`, `-rc.1`…) są testowe:
jako aktualizacja są proponowane tylko tym, którzy mają już zainstalowaną
wersję testową. Kto używa wersji stabilnej, dostaje powiadomienia tylko
o wersjach stabilnych. Zmiany w każdej wersji opisuje
[CHANGELOG.md](CHANGELOG.md).

---

## ✨ Funkcje

### 💻 Aplikacja na komputer (PC)

- **👥 Zarządzanie użytkownikami**: logowanie nazwą użytkownika i hasłem, cztery role (administrator, technik, magazynier i operator), dodawanie i usuwanie użytkowników oraz resetowanie haseł. Import i eksport (Excel, CSV, PDF, kopie, eksport wszystkiego) są tylko dla administratorów; technik może wydrukować listę kontrolną swoich prac i wygenerować etykiety QR swoich maszyn
- **✍️ Autorstwo prac**: każda praca zapisuje, kto ją wykonał; widać to w historii i w raportach
- **🔒 Uprawnienia do wpisów**: technik może edytować i usuwać tylko własne prace; administrator może zarządzać wszystkimi, w tym zmienić autora jednego lub wielu wpisów naraz
- **📋 Dziennik zmian**: kto co zmienił, kiedy i skąd (z komputera lub telefonu) – w pracach, zadaniach, przypomnieniach, listach kontrolnych, maszynach, magazynie, użytkownikach, zabezpieczeniach i konfiguracji, z każdym polem przed → po; filtry, wyszukiwarka i eksport do Excela/CSV (tylko administratorzy)
- **🔐 Sesje urządzeń**: lista telefonów powiązanych z każdym użytkownikiem, z rzeczywistym modelem, oraz możliwość unieważnienia jednej lub wielu konkretnych sesji bez dezaktywowania całego użytkownika (tylko administratorzy). Po ponownym zalogowaniu z tego samego urządzenia poprzednia sesja jest automatycznie zastępowana, zamiast się kumulować
- **🛡️ Bezpieczeństwo**: synchronizacja z telefonami szyfrowana przez HTTPS (certyfikat komputera jest przypięty przez kod QR), opcjonalne **szyfrowane bazy danych** (SQLCipher, z kluczem w systemowym magazynie kluczy), którymi szyfrowane są też **zdjęcia, podpisy i dokumenty maszyn**, **kopie zapasowe szyfrowane hasłem**, limit prób logowania chroniący przed atakami siłowymi, sprawdzanie zdjęć odbieranych z telefonów oraz spójne kopie z kontrolą integralności
- Przy trzecim uruchomieniu MantPro proponuje krótką, anonimową i dobrowolną ankietę (5 pytań); wysyłane są tylko odpowiedzi, język, wersja i system operacyjny.
- Wcześniejsza rejestracja telefonów jednorazowym kodem QR dla każdego technika, opcja wpuszczania tylko zarejestrowanych telefonów oraz ostrzeżenie w aplikacjach, gdy zmieni się certyfikat komputera.
- **📊 Pulpit ze wskaźnikami KPI i wykresami**: karty z oczekującymi przypomnieniami, zadaniami do zrobienia, wpisami z miesiąca i średnimi MTBF/MTTR całego zakładu, do tego wykresy maszyn z największą liczbą awarii i awarii według miesięcy, rysowane bez zewnętrznych bibliotek, a także koszt utrzymania ruchu w miesiącu i w roku, najdroższe maszyny i koszt według miesięcy
- **🎨 Motywy wizualne**: tryb ciemny (domyślny), jasny lub retro w stylu Windows 98, do wyboru w menu „Wygląd”. Ikony w oknach wyboru plików i folderów są rysowane pod każdy motyw, więc są czytelne nawet wtedy, gdy systemowy motyw ikon jest ciemny lub nie ma żadnego (Windows)
- **📅 Interaktywny kalendarz**: przeglądanie i planowanie prac konserwacyjnych z oznaczeniami kolorami (święta, urlopy, dni z zadaniami)
- **🔁 Cykliczne przypomnienia od codziennych do co 10 lat**: codziennie, co tydzień, co miesiąc, co kwartał, co pół roku, co rok oraz co 2, 3, 4, 5 lub 10 lat, na potrzeby przeglądów wymaganych przepisami (np. instalacje niskiego napięcia co 5 lub 10 lat, wysokiego napięcia co 3); następny termin liczony jest od dnia, w którym pracę naprawdę wykonano
- **📝 Pełna historia**: rejestr wszystkich wykonanych prac ze zdjęciami przed i po oraz dodatkową **kolekcją zdjęć** dla każdej pracy; można usunąć wiele wpisów naraz
- **📄 Raporty PDF**: automatyczne generowanie profesjonalnych raportów z własnym logo (tylko administratorzy)
- **📸 Zarządzanie zdjęciami**: przechowywanie i przeglądanie zdjęć z prac
- **📱 Synchronizacja z telefonem**: wbudowany serwer (uruchamia się automatycznie) do synchronizacji z aplikacją mobilną przez kod QR
- **🔍 Wyszukiwanie**: zaawansowane wyszukiwanie po datach, tagach i treści
- **👤 Filtr według technika**: filtrowanie historii i eksportów (PDF, CSV i Excel) według osoby, która wykonała pracę (w eksportach korzysta z niego tylko administrator)
- **📦 Kopia zapasowa i przywracanie**: ręczna pełna kopia (baza danych + zdjęcia) w wybranym miejscu, automatyczna kopia przyrostowa przy zamykaniu, co pewien czas i po odebraniu danych z telefonu, z folderem zewnętrznym i testem przywracania (zob. [Kopie zapasowe](#-kopie-zapasowe)), oraz przywracanie z paskiem postępu, z podmenu `Plik > Przywróć`, aby wybrać dowolną ręczną kopię albo przejść od razu do automatycznych. Kopie można **szyfrować hasłem** (`Plik > 🔒 Hasło kopii zapasowych…`)
- **📦 Eksport i import wszystkiego**: pełny eksport firmy do pliku `.mantpro` zaszyfrowanego hasłem, aby przenieść ją na inny komputer; import zastępuje wszystkie dane, po wcześniejszym wykonaniu pełnej kopii zapasowej (tylko administratorzy)
- **🏷️ System tagów**: kategoryzacja za pomocą tagów (Pilne, Elektryczne, Mechaniczne, Prewencyjne)
- **🔨 Zadania do zrobienia**: zarządzanie pracami do wykonania (tworzenie, kończenie, edytowanie, usuwanie) i **przypisywanie ich konkretnemu technikowi**
- **🚦 Priorytety zadań**: każde zadanie ma priorytet (Niski, Średni, Wysoki lub Krytyczny), który pomaga zdecydować, od czego zacząć, z własnym kolorem na liście; można też dodawać zdjęcia do jego kolekcji
- **🔧 Maszyna w zadaniach**: przy tworzeniu lub edycji na komputerze, w MantPro Web lub w aplikacji MantPro można przypisać (lub usunąć) maszynę; zadanie przejmuje zakład maszyny, a po jego zakończeniu praca zostaje zapisana z tą maszyną
- **↩️ Cofanie do zadań**: jeśli pracę zakończono omyłkowo, jednym kliknięciem w historii można ją przenieść z powrotem do zakładki „Do zrobienia” (z ostrzeżeniem, jeśli miała powiązaną maszynę, bo ta informacja przepadnie); operacja trafia do dziennika zmian
- **🖥️ Okno zgłoszeń (tryb kiosku)**: `Narzędzia > 🖥️ Okno zgłoszeń (tryb kiosku)`, tylko dla administratorów: pełnoekranowe okno do ustawienia obok czytnika rejestracji czasu pracy, w którym każdy wybiera swojego użytkownika i zgłasza zadanie, potwierdzając hasłem; zdjęcia dodaje się kodem QR z telefonu, bez aplikacji. Czyści się samo po 2 minutach bezczynności. Dostępne także w MantPro Web
- **📱 MantPro Operarios (tablet do zgłoszeń)**: to samo okno zgłoszeń w aplikacji na Androida dla stałego tabletu w warsztacie, bez komputera i przeglądarki. Administrator wiąże go kodem QR z komputera; zdjęcia robi się lub wybiera na tablecie; wymaga połączenia z komputerem lub z MantPro Cloud: każdy operator wchodzi swoim 4-cyfrowym PIN-em, który sprawdza komputer lub chmura (tablet nie przechowuje haseł), i synchronizuje się tak samo jak pozostałe aplikacje. Zamyka się hasłem administratora lub, bez połączenia z komputerem i z MantPro Cloud, własnym kodem zamknięcia tabletu, wybieranym przy wiązaniu
- **🔁 Terminy cykliczne**: przypomnienia o konserwacji powtarzają się automatycznie. Po przekroczeniu terminu nie są pomijane: pozostają jako **DO ZROBIENIA** (pomarańczowy), dopóki trwa zapas czasu, a potem jako **ZALEGŁE** (czerwony), aż do wykonania, a następny termin liczony jest od faktycznego dnia wykonania pracy
- **📟 Konserwacja prewencyjna według licznika**: przypomnienia według **godzin pracy, cykli lub km** maszyny („wymiana oleju co 500 h, przypomnij 50 h wcześniej”), samodzielnie lub razem z częstotliwością czasową (**co nastąpi wcześniej**: „co 500 h lub co rok”). Odczyty zapisuje się na komputerze, na karcie maszyny w telefonie (także offline) oraz przy kończeniu prac prewencyjnych; od tego odczytu liczy się następny termin, a na podstawie średniego użycia szacowane jest, kiedy nastąpi
- **🔗 Przypomnienia prewencyjne powiązane z maszyną**: przy tworzeniu można wybrać wiele maszyn (po jednym przypomnieniu na każdą); przypomnienia licznikowe przejmują maszynę licznika. Maszyna jest widoczna pod tytułem przypomnienia i przed pracą w historii, a karta każdej maszyny (komputer, aplikacja MantPro, także offline, i MantPro Web) pokazuje jej przypomnienia; z aplikacji można je otworzyć i zakończyć
- **☑️ Listy kontrolne**: szablony wielokrotnego użytku („Miesięczny przegląd sprężarki”) z punktami oznaczanymi jako w normie / niezgodne / nie dotyczy i odczytami z jednostką i prawidłowym zakresem (poza zakresem automatycznie „niezgodne”); przypisuje się je do przypomnień i zadań, a wypełnia przy ich kończeniu, na komputerze lub w telefonie (także offline). Zapisują się razem z pracą, są widoczne w historii i trafiają do eksportów PDF, Excel i CSV; punkty typu **silnik trójfazowy** przechowują trzy odczyty (L1, L2, L3), każdy z tym samym zakresem, i obliczają asymetrię między fazami, aby sprawdzić, czy któraś pobiera więcej (po przekroczeniu maksymalnej asymetrii punktu automatycznie „niezgodne”). Długą listę można przerwać i dokończyć innego dnia: to, co wpisano, zostaje zapisane (📝 przy przypomnieniu lub zadaniu). Z pracy w historii wypełnioną listę można wydrukować lub wyeksportować do PDF i Excela (eksport tylko dla administratorów). Separatory grupują punkty według stref lub maszyn
- **📈 Trend odczytów**: w zakładce „Maszyny” przycisk „📈 Odczyty” pokazuje, jak zmieniają się pomiary z list kontrolnych (rezystancja uziemienia, izolacji, czas zadziałania…) maszyny i jej podzespołów, przegląd po przeglądzie: wykres z pasmem prawidłowego zakresu i wartościami poza zakresem na czerwono oraz tabela z datą, maszyną, technikiem i notatką (dwukrotne kliknięcie otwiera pracę). Eksport do PDF (z logo) i Excela (z wykresem), tylko dla administratorów; dla silników trójfazowych po jednej linii na fazę (L1, L2, L3) i asymetria z każdego przeglądu. Także w telefonie, offline: „📈 Trend odczytów” na karcie maszyny (po zeskanowaniu jej kodu QR), z wykresem i listą ostatnich odczytów każdego pomiaru.
- **📦 Kontrola stanu magazynowego**: konfigurowalna struktura regałów, półek i sekcji, karta artykułu ze zdjęciem, przyjęcia i wydania z historią oraz alerty o stanie poniżej minimum
- **📄 Eksport stanu**: przycisk „📄 Eksportuj” w zakładce stanu magazynu eksportuje cały magazyn, strefę lub regał do PDF, CSV lub Excela, w kolejności lokalizacji; zakładka stanu poniżej minimum ma własny przycisk eksportu samych artykułów z alertem (tylko administratorzy)
- **🏭 Dostawcy i stały dostawca**: lista dostawców (nazwa, osoba kontaktowa, telefon, e-mail i notatki) pod przyciskiem „🏭 Dostawcy” w zakładce stanu magazynu oraz pole „Stały dostawca” w każdym artykule. Historia cen u poszczególnych dostawców dla administratorów („💶 Ceny u dostawców…” na karcie oraz dostawca i cena przy przyjęciach). Stan docelowy i wielokrotność zamówienia dla każdego artykułu wraz z sugerowaną ilością do zamówienia. Sugerowane zamówienie (co zamówić teraz, po odjęciu tego, co już zamówiono i jeszcze nie dotarło) i zapisane zamówienia z datą, wysyłane e-mailem, przez WhatsApp, telefonicznie lub na wydruku; każde przyjęcie na stan odejmuje oczekującą ilość. Tylko administratorzy
- **🏢 Wiele zakładów**: własne zakłady lub firmy klientów, których maszyny konserwujesz, każdy ze swoim NIP-em, adresem, kontaktem i świętami. Gdy zakładów jest więcej niż jeden, u góry pojawia się wybór „Zakład”, który filtruje maszyny, prace, zadania, przypomnienia, pulpit, statystyki, koszty i raporty (PDF i Excel zawierają dane zakładu, aby można je było przekazać klientowi). Każdy technik może widzieć tylko swoje zakłady (zob. [Zakłady i magazyny](#-zakłady-i-magazyny))
- **🏬 Wiele magazynów**: magazyn główny i tyle, ile potrzeba, na zakład (np. samochód serwisowy) lub wspólne dla wszystkich, każdy z własnym stanem, minimami, lokalizacjami i adresem dostawy, oraz przesunięcia stanów między magazynami
- **🛒 Zamówienia według magazynów**: sugerowane zamówienie jest liczone magazyn po magazynie, a każde zamówienie zawiera adres dostawy swojego magazynu; można je też połączyć w jedno zamówienie na dostawcę, z pozycjami podzielonymi według magazynów. Jeśli zaimportowano cennik dostawcy, sugerowane zamówienie korzysta z jego danych: zaokrągla do wielokrotności z cennika (jeśli artykuł nie ma własnej), pokazuje termin dostawy każdego artykułu (liczy się on także przy opóźnieniach) i oznacza znakiem ⚠️ ceny z nieważnego cennika
- **📥 Odbiór zamówień**: przy przyjęciu z dostawcą i ceną rzeczywista cena zapisuje się w zamówieniu, a MantPro ostrzega, jeśli dostawca policzył inaczej niż w zamówieniu; okno zamówień pokazuje cenę szacowaną i rzeczywistą każdej pozycji oraz różnicę. Każdy dostawca może mieć swój typowy termin dostawy, a przycisk „🛒 Zamówienia” informuje o zamówieniach niewysłanych i opóźnionych. Tylko administratorzy
- **💶 Cenniki dostawców (Excel/CSV)**: w oknie „🏭 Dostawcy” przycisk „📥 Importuj cennik…” wczytuje cennik dostawcy. MantPro znajduje wiersz nagłówka, nawet gdy nad nim są tytuły, sam dopasowuje kolumny i zapamiętuje je na następny cennik tego dostawcy; rozumie „12,50 €”, „1.234,56” i „35 %” oraz oblicza cenę netto z rabatem z cennika lub ogólnym rabatem dostawcy. Każda pozycja jest łączona z artykułem przez numer katalogowy dostawcy (który każdy artykuł przechowuje, po jednym na dostawcę) lub przez kod; to, co nie pasuje, łączy się ręcznie (i zostaje zapamiętane) albo tworzy jako nowy artykuł. Przed zastosowaniem widać cenę obecną, nową i zmianę; wszystko trafia do historii cen, a cena artykułu zmienia się tylko w zaznaczonych (domyślnie w tych, dla których jest to stały dostawca). Tylko administratorzy
- **📦 Kontrola magazynu dla każdego magazynu**: każdy magazyn ma własny cykl kontroli (codziennie, co tydzień lub co miesiąc) i liczbę artykułów na kontrolę, a kontrolę włącza się lub wyłącza dla zakładu
- **♻️ Kosz**: usunięte elementy (prace, zadania i przypomnienia) są przechowywane przez kilka dni i można je przywrócić z `Narzędzia → 🗑️ Kosz…`, a tuż po usunięciu pojawia się przycisk „↩ Cofnij”. Aplikacja MantPro też ma kosz i działa offline: to, co usunięto w telefonie, pojawia się tam od razu i można to przywrócić w samej aplikacji; po usunięciu zadania także pojawia się „↩ Cofnij”; zdjęcia usunięte lub zastąpione przy edycji pracy albo zadania (również oryginał po użyciu „✏️ Rysuj”) też można odzyskać z kosza. Administrator ustala, przez ile dni przechowywane są usunięte elementy (od 1 do 365; domyślnie 30), i może usuwać je trwale lub opróżniać kosz; technik widzi tylko to, co sam usunął
- **🗑️ Maksymalny czas przechowywania**: w menu `Narzędzia` można usunąć z historii prace starsze niż podana liczba lat, miesięcy lub dni, razem z ich zdjęciami i po wcześniejszym wykonaniu kopii zapasowej (tylko administratorzy)
- **📥 Import z Excela/CSV**: `Plik > Importuj z Excela/CSV…` (tylko administratorzy) wczytuje maszyny, artykuły magazynowe, cykliczne przypomnienia, użytkowników, zadania i historię dawnych prac z szablonu do pobrania lub z twojego własnego arkusza (jeden arkusz albo cały skoroszyt naraz), sam dopasowując kolumny, z podglądem wiersz po wierszu i wcześniejszą kopią zapasową. Brakujące lokalizacje (strefy, regały, półki) i maszyny nadrzędne tworzą się same, a użytkownicy dostają hasło tymczasowe, które muszą zmienić po zalogowaniu
- **🏭 Ewidencja maszyn**: drzewo maszyn i podzespołów z załączonym zdjęciem, licznikiem prac według roku i miesiąca oraz bezpośrednim powiązaniem z każdej zarejestrowanej lub edytowanej pracy (zob. [Maszyny](#-maszyny))
- **📊 Eksport**: do PDF, CSV i Excela, z opcjonalnym filtrem według technika i wskazaniem maszyny lub podzespołu każdej pracy, jeśli go ma (tylko administratorzy)
- **📖 Wbudowana pomoc**: `Pomoc > 📖 Instrukcja` otwiera pełny podręcznik podzielony na rozdziały (pierwsze kroki, użytkownicy, każda zakładka, menu, aplikacje mobilne i częste problemy), ze spisem treści i wyszukiwarką, w 12 językach. Klawisz **F1** otwiera od razu rozdział o bieżącej zakładce. Można ją zapisać w całości jako PDF z okładką, spisem treści i zrzutami ekranu, na komputerze, w MantPro Web lub ze strony publicznej
- **👥 Statystyki techników**: przycisk na Pulpicie pokazujący prace każdego technika według roku i miesiąca, awarie, prace prewencyjne, godziny przestoju i aktualnie przypisane zadania, z wykresem słupkowym; można filtrować według rodzaju (wszystkie, prace i awarie lub konserwacja prewencyjna) i eksportować do PDF (z logo) i Excela (tylko administratorzy)
- **🔩 Części zamienne maszyn**: jakie artykuły z magazynu i w jakiej liczbie ma każda maszyna, z ich stanem i lokalizacją, oraz w których maszynach stosowany jest każdy artykuł (zob. [Maszyny](#-maszyny))
- **💶 Zużyte części i ich koszt**: przy rejestrowaniu, kończeniu lub edycji pracy zapisuje się zużyte części (najpierw proponowane są te z maszyny); są zdejmowane ze stanu i zapisywane razem z pracą i ówczesną ceną, więc koszt nie zmienia się, nawet gdy cena później się zmieni. Po ich poprawieniu stan jest korygowany. Każdy artykuł może mieć cenę jednostkową (waluta do ustawienia). `Maszyny > 💶 Koszt części zamiennych` pokazuje koszt dla każdej maszyny wraz z podzespołami, według lat, z eksportem do Excela; historia, PDF, Excel i CSV też go zawierają. Koszty widzą tylko administratorzy.
- **⏱️ Czas pracy**: ile trwała każda praca i ile osób przy niej było, **wpisywane po fakcie** (bez stopera: przy awarii najpierw się naprawia), na komputerze lub w telefonie, także przy kończeniu przypomnień i zadań, z możliwością poprawienia w historii. Przy wewnętrznym koszcie godziny (tylko administratorzy; każda praca zapisuje stawkę z danego momentu) `Maszyny > 💶 Koszty` pokazuje godziny, robociznę, części i sumę dla każdej maszyny, a statystyki techników zawierają ich godziny
- **🎯 Budżet utrzymania ruchu**: roczny budżet każdego zakładu lub maszyny w porównaniu z rzeczywistym kosztem, miesiąc po miesiącu, z ostrzeżeniem na pomarańczowo przy 80% i na czerwono po przekroczeniu, także na Dashboardzie. W „💶 Koszty → 🎯 Budżety” na komputerze i w MantPro Web, tylko administratorzy, z eksportem do Excela
- **📋 Raporty konfigurowalne**: własne raporty o pracach, maszynach, artykułach magazynowych lub ich ruchach z wybranymi kolumnami, okresem (także „poprzedni miesiąc” lub „ten rok”), filtrami, grupowaniem i kolejnością; zapisują się do ponownego użycia i eksportują do PDF i Excela. Z Dashboardu na komputerze i w MantPro Web, tylko administratorzy
- **🔠 Klasyfikacja ABC maszyn**: oznacz każdą maszynę jako krytyczną (A), ważną (B) lub drugorzędną (C), z sugestią na podstawie awarii, przestojów i kosztu z ostatnich 12 miesięcy; podzespoły ją dziedziczą. Filtruje drzewo, grupuje raporty i proponuje wysoki priorytet dla nowych zadań maszyn krytycznych, także w aplikacji bez połączenia
- **🔧 Firmy zewnętrzne**: firmy zewnętrzne mają własne okno w *Narzędzia → 🔧 Firmy zewnętrzne…*, oddzielne od dostawców artykułów (którzy też mają swoją pozycję w *Narzędzia → 🏭 Dostawcy…*), ze specjalnością, kontaktem i dokumentami (ubezpieczenia, certyfikaty…) z terminem ważności; Pulpit ostrzega o tym, co wkrótce wygaśnie lub już wygasło, ale nigdy nie blokuje ich przypisania. Przy rejestrowaniu, kończeniu lub edycji pracy wybiera się firmę zewnętrzną, która ją wykonała; administratorzy dodatkowo wpisują kwotę, numer faktury i załączniki (faktura, dokument dostawy), które wliczają się do kosztów maszyn i trafiają do eksportów. Technicy widzą, która firma wykonała każdą pracę, ale nie widzą kwot. Dokumentacja i kwoty są tylko dla administratorów. Przypomnienia prewencyjne również można zakończyć jako wykonane przez firmę zewnętrzną, a każde przypomnienie może mieć stałą firmę zewnętrzną („Wykonawca”)
- **🏷️ Etykiety QR maszyn**: PDF z etykietami do naklejenia na maszynach; po zeskanowaniu ich aplikacją MantPro otwiera się karta maszyny
- **🔍 Ostrzeganie o duplikatach**: przy tworzeniu lub zmianie nazwy maszyny albo przy tworzeniu lub edycji artykułu pojawia się ostrzeżenie, jeśli istnieje już inny z tym samym kodem albo identyczną lub bardzo podobną nazwą (np. „Wentylator wyciągowy” / „Wentylacja wyciągowa”), bez ostrzegania, gdy różni je tylko numer („Lora 1” / „Lora 2”)
- **📲 Instalacja aplikacji kodem QR**: `Narzędzia > 📱 Zainstaluj MantPro na telefonie`, `📦 Zainstaluj MantPro Stock na telefonie` i `📲 Zainstaluj MantPro Operarios na tablecie` wyświetlają kod QR, który po zeskanowaniu aparatem telefonu pobiera najnowszą stabilną wersję aplikacji
- **🔔 Powiadomienia o aktualizacjach**: `Pomoc > 🔄 Sprawdź aktualizacje` informuje o nowych wersjach; wersja zainstalowana z OBS wskazuje, że aktualizuje się ją przez `zypper` (openSUSE) lub `dnf` (Fedora)

### 📱 Aplikacja mobilna (Android)

- **🔐 Logowanie użytkownika**: każdy technik loguje się raz, a sesja zostaje zapisana na urządzeniu (token jest przechowywany w Android Keystore, nie jawnym tekstem)
- **🧑‍🏭 Tryb operatora**: użytkownik z rolą **Operator** widzi tylko „Zgłoszone przez ciebie zadania” i przycisk **Zgłoś** (bez zakładek, QR ani zarządzania), także offline
- **📝 Szybka rejestracja**: zapisywanie prac w terenie, automatycznie podpisywanych jego użytkownikiem
- **📷 Wbudowany aparat**: robienie zdjęć i edycja z adnotacjami
- **🖼️ Kolekcja zdjęć**: oprócz zdjęć przed i po dodasz do pracy lub zadania dowolną liczbę zdjęć (z aparatu lub galerii); po dotknięciu zdjęcia widać je na pełnym ekranie, można przechodzić między zdjęciami i powiększać dwoma palcami. Kolekcja przyjmuje też **🎬 filmy** (do 30 s i 90 MB; nagrane na miejscu lub wybrane z galerii), odtwarzane w aplikacji, offline, a na komputerze w jego odtwarzaczu; zdjęcia przed i po to zawsze zdjęcia
- **✏️ Edytor zdjęć**: rysowanie na zdjęciach, aby zaznaczyć ważne miejsca
- **🔄 Automatyczna synchronizacja**: automatyczne wysyłanie danych na komputer przy użyciu kodu QR
- **💾 Pamięć lokalna**: wpisy są zapisywane offline do czasu synchronizacji
- **📋 Zadania do zrobienia**: przeglądanie i obsługa zadań przydzielonych z komputera, z filtrem **„Tylko moje”**
- **🔄 Aktualne dane po otwarciu**: przy uruchomieniu aplikacja synchronizuje w tle dane wszystkich zakładek
- **🔁 Ręczna ponowna synchronizacja**: zakładki „Do zrobienia”, „Historia” i „Przypomnienia” mają własny przycisk do natychmiastowego wysłania tego, co telefon ma, a komputer jeszcze nie
- **↩️ Cofanie do zadań**: przytrzymując wpis w historii, można przenieść go z powrotem do zakładki „Do zrobienia”, jeśli zakończono go omyłkowo
- **🏷️ Szybkie tagi**: szybkie tagowanie za pomocą pól wyboru
- **☑️ Listy kontrolne**: przypomnienia i zadania z listą wymagają jej wypełnienia przy kończeniu (w normie / niezgodne / nie dotyczy i odczyty), także offline; historia pokazuje wypełnioną listę; dla silników trójfazowych po jednym odczycie na fazę (L1, L2, L3). Długą listę można przerwać i dokończyć innego dnia: to, co wpisano, zostaje zapisane (📝 przy przypomnieniu lub zadaniu)
- **🔌 Tryb offline**: praca bez połączenia i synchronizacja, gdy tylko będzie dostępna
- **⏰ Codzienne przypomnienia**: automatyczne powiadomienie o 8:00 (czasu lokalnego), jeśli są niezakończone zadania
- **🔔 Powiadomienia w tle**: gdy aplikacja jest zamknięta, co ok. 15 min i tylko przy dostępie do sieci sprawdza komputer (lub chmurę) i powiadamia, gdy zostanie ci przypisane zadanie („Przypisano ci: …”, z maszyną i priorytetem) lub pojawi się pilne, które możesz zobaczyć („Pilne zadanie: …”, z maszyną). Jeśli jest ich więcej niż 3 naraz, przychodzi jedno powiadomienie „Nowe zadania: N”. Nie powiadamia o tym, co już widziano, ani za pierwszym razem po instalacji i nie oznacza telefonu jako będącego online
- **🧰 Zużyte materiały**: dodaj do pracy materiały z magazynu, których użyto, wyszukując je po nazwie lub kodzie; po zapisaniu same zostaną zdjęte ze stanu (zob. [Materiały zużyte w pracy](#-magazyn)). Przy kończeniu przypomnienia też można wpisać części, przy czym najpierw pojawiają się te z maszyny, a po poprawieniu pracy w historii stan jest korygowany
- **🏭 Powiązanie z maszyną**: wybór z listy maszyny lub podzespołu, przy którym wykonano pracę, zarówno przy tworzeniu nowego wpisu, jak i przy edycji już zsynchronizowanego z historii
- **📝 Szkice**: zostaw pracę niedokończoną (ze zdjęciami, materiałami i czasem) i dokończ ją później z dowolnego telefonu, komputera lub wersji webowej, także offline
- **✍️ Podpis klienta**: opcjonalny dla zakładu (domyślnie wyłączony): przy kończeniu zadania, rejestrowaniu pracy lub kończeniu przypomnienia klient lub osoba odpowiedzialna podpisuje się palcem, rysikiem lub myszą i wpisuje swoje nazwisko; jeśli nikogo nie ma, można zakończyć bez podpisu, podając powód. Działa offline i jest widoczny w historii i w plikach PDF
- **🏢 Wybór zakładu**: przy kilku zakładach lista wyboru u góry filtruje pulpit, zadania, przypomnienia, historię i maszyny, także offline; to, co tworzysz, trafia do wybranego zakładu. Każdy technik widzi tylko swoje zakłady
- **🔄 Połączenie w tle**: dopóki aplikacja jest otwarta, nawet w tle, synchronizuje się z komputerem i wyświetla powiadomienie („Połączono z PC” / „Brak połączenia z PC”) z przyciskiem „Zamknij”. Po całkowitym zamknięciu przestaje zużywać baterię
- **📶 Pierwsza synchronizacja z postępem**: pasek postępu przy pobieraniu danych i zdjęć, z pobieraniem równoległym dla większej szybkości
- **🏷️ Skanowanie maszyny**: przycisk skanowania odczytuje etykietę QR maszyny i otwiera jej kartę, offline: gdzie stoi, jej ostatnie prace, jej **części zamienne** ze stanem w magazynie oraz przycisk rejestrowania pracy od razu z nią powiązanej
- **📡 Tagi NFC**: naklejka NFC zawiera to samo co kod QR i używa się jej tak samo (przycisk skanowania przyjmuje QR lub NFC); zbliżenie telefonu otwiera kartę maszyny, także przy zamkniętej aplikacji i offline. Administrator zapisuje je z karty maszyny w aplikacji i może dodatkowo zablokować tag przed zapisem (nieodwracalnie)
- **🔧 Wykonane przez firmę zewnętrzną**: przy kończeniu, rejestrowaniu lub edycji pracy można wybrać firmę zewnętrzną, która ją wykonała, także offline (zapisuje się w szkicu zadania), a historia pokazuje „Firma zewnętrzna: X”. Telefon nigdy nie otrzymuje kwot ani faktur. Przypomnienia prewencyjne również można zakończyć jako wykonane przez firmę zewnętrzną, a każde przypomnienie może mieć stałą firmę zewnętrzną („Odpowiedzialny”)
- **📟 Liczniki maszyny**: na karcie maszyny zapisuje się offline odczyty jej liczników (godziny, cykle, km) i widać jej przypomnienia licznikowe wraz z tym, ile pozostało; przy kończeniu któregoś odczyt wpisuje się w tym samym kroku
- **⬆️ Aktualizacja z aplikacji**: gdy jest nowa wersja, komunikat ma przyciski „Później” i „Zaktualizuj”; „Zaktualizuj” pobiera plik APK z paskiem postępu i otwiera instalator Androida, bez przechodzenia przez GitHub

### 📦 Aplikacja magazynowa (Android)

Osobna aplikacja (`mantpro_stock_app`), przeznaczona do sprawdzania i zmieniania
stanów magazynowych z telefonu, bez potrzeby korzystania z aplikacji do prac.

- **🔐 Logowanie użytkownika**: ten sam system użytkowników i sesji co w aplikacji do prac (token jest przechowywany w Android Keystore, nie jawnym tekstem)
- **🗂️ Nawigacja po magazynie**: drzewo regały > półki > sekcje, tak jak na komputerze
- **🔎 Wyszukiwanie artykułów**: po nazwie, kodzie, opisie lub lokalizacji
- **➕➖ Przyjęcia i wydania**: rejestrowanie ruchów magazynowych z telefonu, z opcjonalnym powodem
- **🔀 Przesunięcia**: przesunięcie artykułu do innej sekcji zostaje odnotowane w jego historii ruchów
- **🎨 Kolorowe oznaczenie stanu**: ilość na czerwono poniżej minimum, na zielono powyżej i w kolorze domyślnym, gdy jest dokładnie równa
- **⚠️ Stan poniżej minimum**: osobna zakładka z artykułami z alertem
- **🔄 Automatyczne odświeżanie**: ekran sam się odświeża po wykryciu zmian, niezależnie od tego, czy zrobiono je w telefonie, czy na komputerze
- **🔌 Tryb offline**: bez połączenia z komputerem aplikacja nie czeka bezczynnie: korzysta z zapisanych danych i pozwala od razu dodawać, edytować, przyjmować i wydawać, a zmiany same wysyłają się na komputer, gdy tylko znów będzie dostępny
- **🔔 Codzienne przypomnienie o kontroli stanu**: automatyczne powiadomienie o 8:00 (czasu lokalnego) zachęcające do sprawdzenia rzeczywistej ilości 5 artykułów z magazynu, wybieranych losowo i każdego dnia innych; po jego dotknięciu otwiera się ekran do poprawienia ilości każdego z nich bez ręcznego szukania. Jeśli nie ma żadnych artykułów, powiadomienie się nie pojawia. Jeśli zamkniesz ekran w połowie lub odrzucisz powiadomienie, przycisk 📋 „Kontrola magazynu” na górnym pasku otworzy go ponownie o dowolnej porze dnia, z tymi samymi artykułami i tym, co już sprawdzono (plakietka pokazuje, ile zostało)
- **🏬 Wiele magazynów**: lista wyboru u góry, z magazynami pogrupowanymi według zakładów, pozwala wybrać magazyn, w którym pracujesz (tylko z zakładów użytkownika). Kontrola odbywa się w cyklu tego magazynu (codziennie, co tydzień lub co miesiąc) i obejmuje ustaloną dla niego liczbę artykułów, a nie jest wymagana, jeśli jego zakład ma ją wyłączoną
- **🔄 Połączenie w tle**: tak jak MantPro synchronizuje się w tle, z własnym powiadomieniem; ikona użytkownika jest **zielona**, gdy jest połączenie z komputerem, i **czerwona**, gdy go nie ma
- **🔩 Stosowany w**: każdy artykuł pokazuje, w których maszynach jest częścią zamienną i ile sztuk ma każda z nich, także offline
- **🔍 Ostrzeganie o duplikatach**: przy tworzeniu lub edycji artykułu ostrzega, jeśli istnieje już inny z tym samym kodem lub bardzo podobną nazwą, porównując z artykułami zapisanymi w telefonie (działa offline)
- **⬆️ Aktualizacja z aplikacji**: tak jak MantPro pobiera i instaluje nową wersję prosto z komunikatu

### 🌐 MantPro Web (przeglądarka, z MantPro Cloud)

MantPro w przeglądarce, bez instalowania czegokolwiek, pod adresem [app.mantpro-cloud.com](https://app.mantpro-cloud.com). To po prostu kolejny klient danych twojej firmy w MantPro Cloud: to, co zrobisz w wersji webowej, trafia na komputery i telefony – i odwrotnie.

**Bez aplikacji na komputer:** wystarczy przeglądarka (Chrome, Firefox, Edge, Safari…) na komputerze w biurze, laptopie lub tablecie; niczego nie trzeba instalować ani aktualizować. Można pracować tylko w wersji webowej, tylko w aplikacji na komputer albo w obu naraz na tych samych danych. Telefony i tablety wiąże się kodem QR z `Narzędzia > 📲 Synchronizuj aplikację (QR)`, w MantPro Web lub na komputerze z MantPro. Za pierwszym razem, bez żadnego komputera, logujesz się adresem e-mail i hasłem konta MantPro Cloud i tworzysz użytkownika administratora.

- **🧪 Demo bez rejestracji**: na [app.mantpro-cloud.com/demo](https://app.mantpro-cloud.com/demo) jednym kliknięciem wchodzisz do przykładowej firmy (użytkownicy `demo`, `ana`, `jon`, `marta` i `operario`, hasło `demo`). Każdy odwiedzający dostaje własną prywatną kopię: twórz, edytuj i usuwaj, co chcesz; nic nie jest zapisywane, a kopia sama znika po 2 godzinach
- **🔐 Ci sami użytkownicy co na komputerze**: logujesz się nazwą firmy oraz użytkownikiem i hasłem z MantPro, z tymi samymi rolami, uprawnieniami i zakładami
- **🧑‍🏭 Operatorzy**: użytkownik z rolą **Operator** widzi tylko formularz zgłaszania awarii i zadań do wykonania oraz te, które sam zgłosił; nic więcej
- **🖥️ Tak jak na komputerze**: te same zakładki (Pulpit, Kalendarz, Przypomnienia, Rejestruj, Historia, Wyszukiwarka, Do zrobienia, Maszyny, Stan magazynu i Stan poniżej minimum), te same menu i to samo menu pod prawym przyciskiem myszy
- **📸 Zdjęcia i filmy**: przesyła się je z przeglądarki i od razu widać je na komputerach i telefonach
- **📄 Eksporty**: PDF, Excel i CSV z tymi samymi oknami co na komputerze (tylko administratorzy, tak jak na komputerze)
- **📦 Eksport i import wszystkiego**: z menu `Plik`, tak jak na komputerze (tylko administratorzy; pliki do 1 GB)
- **🛠️ Administracja**: użytkownicy, sesje urządzeń, dziennik zmian, zakłady, magazyny, listy kontrolne, dostawcy, zamówienia i import z Excela/CSV (tylko administratorzy)
- **🔄 Odświeża się sama**, gdy ktoś coś zmieni z innego komputera, telefonu lub przeglądarki
- **📱 Działa na tablecie**: zaprojektowana także pod ekrany dotykowe (długie przytrzymanie zamiast prawego przycisku myszy)
- **🌍 12 języków** oraz motyw ciemny lub jasny
- **🛡️ Bezpieczna**: tylko przez HTTPS, sesje „🌐 Web” wygasają po 8 godzinach bezczynności i najpóźniej po 7 dniach od otwarcia, można je też zamknąć w oknie „Sesje urządzeń”; po wygaśnięciu licencji można przeglądać i eksportować, ale nie modyfikować
- **📲 Synchronizuj aplikację (QR)** także w MantPro Web: powiąż aplikacje z MantPro Cloud bez komputera.
- **🔧 Firmy zewnętrzne**: tak jak na komputerze: firmy zewnętrzne i ich dokumentacja z terminami ważności, „Wykonane przez firmę zewnętrzną” przy rejestrowaniu, kończeniu i edycji, karta na Pulpicie, koszty maszyn i eksporty. Przypomnienia prewencyjne również można zakończyć jako wykonane przez firmę zewnętrzną, a każde przypomnienie może mieć stałą firmę zewnętrzną.

---

## 🔧 Wymagania

### Aplikacja na komputer

- **Python**: 3.10 lub nowszy
- **System operacyjny**: Windows lub Linux
- **Zależności Pythona**:
  - PyQt6
  - Flask
  - ReportLab
  - qrcode
  - requests
  - xlsxwriter
  - openpyxl
  - Pillow
  - cryptography
  - keyring i sqlcipher3-wheels (opcjonalne: szyfrowanie baz danych)
  - sqlite3 (dołączony do Pythona)

### Aplikacja mobilna

Dotyczy `mantenimiento_app`, `mantpro_stock_app` i `mantpro_operarios_app`:

- **Flutter**: 3.47 lub nowszy
- **Dart SDK**: 3.13 lub nowszy
- **Android**: API Level 24+ (Android 7.0+)
- **JDK**: 17 (tylko do kompilowania plików APK)

---

## 📥 Instalacja

### Aplikacja komputerowa

#### Opcja 1: gotowy pakiet do pobrania (zalecane)

Pobierz z [GitHub Releases](https://github.com/AnabasaSoft/MantPro/releases) wersję odpowiednią dla swojego systemu:

- **Windows**: pobierz i uruchom plik `.exe`

  > **ℹ️ Ostrzeżenie Windows SmartScreen.** MantPro nie jest jeszcze podpisany certyfikatem podpisywania kodu (*code signing*) uznawanym przez Microsoft, więc dopóki instalator nie zdobędzie reputacji w SmartScreen, przy pierwszym uruchomieniu Windows może wyświetlić komunikat „System Windows ochronił ten komputer”. To normalne w przypadku nowego oprogramowania, które nie ma jeszcze takiego certyfikatu, i nie oznacza żadnego problemu z plikiem: kod jest otwarty, a każda wersja jest kompilowana automatycznie w GitHub Actions z publicznego kodu. Zawsze pobieraj program z GitHub Releases, a jeśli pojawi się ostrzeżenie, kliknij **Więcej informacji** → **Uruchom mimo to**.
  >
  > <img src="Capturas/windows-smartscreen-pl.svg" alt="Ostrzeżenie Windows SmartScreen: Więcej informacji i Uruchom mimo to" width="720"/>

- **Linux**: 
  - Pobierz plik wykonywalny i nadaj mu prawa do uruchamiania: `chmod +x mantpro`
  - Możesz też użyć **AppImage** (bez instalacji): `chmod +x MantPro.AppImage && ./MantPro.AppImage`
  - Pakiety **`.deb`** i **`.rpm`** są podpisane cyfrowo kluczem GPG (zobacz [Weryfikacja podpisu pakietów](#-weryfikacja-podpisu-pakietów-linux))
  - **Arch Linux**: dostępny w AUR: `yay -S mantpro-bin` lub `paru -S mantpro-bin`
  - **openSUSE Tumbleweed / Slowroll**: dostępny w [OBS](https://build.opensuse.org/package/show/home:danitxu79/MantPro), skompilowany z Pythonem i PyQt6 z samej dystrybucji i aktualizowany przez `zypper`:
    ```bash
    sudo zypper ar -f https://download.opensuse.org/repositories/home:/danitxu79/openSUSE_Tumbleweed/home:danitxu79.repo
    sudo zypper in mantpro
    ```
    (w Slowroll zamień w adresie URL `openSUSE_Tumbleweed` na `openSUSE_Slowroll`)
  - **Fedora 43** (od wersji 3.10.12): również z [OBS](https://build.opensuse.org/package/show/home:danitxu79/MantPro), aktualizowany przez `dnf`:
    ```bash
    sudo dnf config-manager addrepo --from-repofile=https://download.opensuse.org/repositories/home:danitxu79/Fedora_43/home:danitxu79.repo
    sudo dnf install mantpro
    ```

#### 🔏 Weryfikacja podpisu pakietów (Linux)

Pakiety `.deb` i `.rpm` publikowane w każdym wydaniu są podpisane oficjalnym kluczem GPG AnabasaSoft. Aby zweryfikować je przed instalacją:

**Odcisk klucza** (sprawdź go także na [anabasasoft.github.io](https://anabasasoft.github.io/about.html#firma)): `11C7 C6C8 127D FE48 33DE  30EF 9D7A AEC8 1842 C199` (RSA 4096, ważny do 06.10.2028). Jeśli odcisk pokazywany przez `gpg` nie jest dokładnie taki sam, nie instaluj pakietu.

1. Pobierz klucz publiczny z repozytorium ([`firma/anabasasoft_public.asc`](firma/anabasasoft_public.asc)) do pliku (**nie używaj `curl | rpm --import -`**, niektóre wersje `rpm` nie potrafią odczytać klucza ze standardowego wejścia i kończą się błędem `falló la lectura para importar`, „odczyt do importu nie powiódł się”):
   ```bash
   curl -sL https://raw.githubusercontent.com/AnabasaSoft/MantPro/main/firma/anabasasoft_public.asc -o /tmp/anabasasoft_public.asc
   ```

2. Zaimportuj klucz (wystarczy raz na każdym komputerze):
   ```bash
   # Fedora, openSUSE, RHEL... (pakiet .rpm)
   sudo rpm --import /tmp/anabasasoft_public.asc

   # Debian, Ubuntu... (pakiet .deb, wymaga dpkg-sig)
   gpg --import /tmp/anabasasoft_public.asc
   ```

3. Sprawdź, czy klucz został poprawnie zaimportowany:
   ```bash
   # RPM
   rpm -qa 'gpg-pubkey*' --qf '%{name}-%{version}-%{release} --> %{summary}\n' | grep -i anabasasoft

   # DEB (lub dowolna dystrybucja z gpg): pokazuje też odcisk
   gpg --fingerprint AnabasaSoft
   ```

4. Zweryfikuj podpis pobranego pakietu:
   ```bash
   # RPM
   rpm --checksig mantpro-*.rpm

   # DEB
   dpkg-sig --verify mantpro_*.deb
   ```
   Prawidłowy podpis pokazuje `OK` w wierszu podpisu (zamiast `NOKEY` lub `MISSING KEYS`).

Ważny podpis potwierdza, że pakiet pochodzi od AnabasaSoft i nie został zmodyfikowany.

#### Opcja 2: instalacja z kodu źródłowego

1. **Sklonuj repozytorium**:
   ```bash
   git clone https://github.com/AnabasaSoft/MantPro.git
   cd MantPro
   ```

2. **Utwórz środowisko wirtualne** (zalecane):
   ```bash
   python -m venv venv
   source venv/bin/activate  # W systemie Windows: venv\Scripts\activate
   ```

3. **Zainstaluj zależności**:
   ```bash
   pip install -r requirements.txt
   ```

4. **Uruchom aplikację**:
   ```bash
   python main.py
   ```

### Aplikacja mobilna

#### Opcja 1: bezpośrednie pobranie (zalecane)

Pobierz odpowiedni plik `.apk` z [GitHub Releases](https://github.com/AnabasaSoft/MantPro/releases) i zainstaluj go na urządzeniu z Androidem: `MantPro.apk` do prac, `MantProStock.apk` do stanów magazynowych. To niezależne aplikacje: możesz zainstalować jedną, drugą albo obie.

**Uwaga**: może być konieczne włączenie opcji „Nieznane źródła” w ustawieniach zabezpieczeń urządzenia.

**Z komputera, za pomocą kodu QR**: po wybraniu `Narzędzia > 📱 Zainstaluj MantPro na telefonie`
(albo `📦 Zainstaluj MantPro Stock na telefonie` lub `📲 Zainstaluj MantPro Operarios na tablecie`) pojawia się kod QR. Zeskanuj go aparatem
telefonu, otwórz link, a pobierze się najnowsza stabilna wersja aplikacji.
Po zainstalowaniu aplikacje powiadamiają o nowych wersjach i aktualizują się
prosto z powiadomienia przyciskiem „Zaktualizuj”.

#### Opcja 2: kompilacja z kodu źródłowego

1. **Przejdź do katalogu aplikacji mobilnej** (`mantenimiento_app` dla prac, `mantpro_stock_app` dla stanów magazynowych):
   ```bash
   cd mantenimiento_app
   ```

2. **Zainstaluj zależności**:
   ```bash
   flutter pub get
   ```

3. **Uruchom na urządzeniu lub emulatorze**:
   ```bash
   flutter run
   ```

4. **Skompiluj APK (Android)**:
   ```bash
   flutter build apk --release
   ```

---

## 🚀 Użytkowanie

### Pierwsza konfiguracja

Przy pierwszym uruchomieniu MantPro (komputer, MantPro Web i aplikacje) pyta o język, z góry zaznaczając język systemu lub przeglądarki; można go później zmienić w menu `🌐 Język`.

#### Aplikacja komputerowa

1. **Uruchom aplikację**: wykonaj `python main.py` (serwer synchronizacji startuje sam, nie trzeba go uruchamiać ręcznie)
2. **Pierwsze logowanie**: przy pierwszym uruchomieniu powstaje użytkownik `admin` z hasłem `admin`. Aplikacja **wymusza jego zmianę** przy logowaniu
3. **Utwórz użytkowników**: menu `Narzędzia` > `👥 Zarządzanie użytkownikami` > dodaj każdego technika
4. **Ustaw logo** (opcjonalnie): menu `Plik` > `📤 Eksportuj` > `📄 Opcje PDF` > `🖼️ Dodaj / zmień logo`
5. **Zarejestruj pracę**: zakładka „📝 Rejestruj” > wypełnij streszczenie i szczegóły > „💾 ZAPISZ WPIS”
6. **Utwórz zadanie**: zakładka „🔨 Do zrobienia” > grupa „Nowa praca” (tytuł + szczegóły + „Przypisz do”) > „Dodaj”

#### Aplikacja mobilna

1. **Zainstaluj aplikację** na urządzeniu mobilnym
2. **Połącz z komputerem**:
   - Upewnij się, że komputer i telefon są w tej samej sieci Wi-Fi
   - Na komputerze: menu `Narzędzia` > `📲 Synchronizuj aplikację (QR)`
   - W telefonie: dotknij „Powiąż PC” i zeskanuj kod
3. **Zaloguj się**: wpisz użytkownika i hasło utworzone przez administratora. Sesja zostaje zapisana: wystarczy to zrobić raz
4. **Gotowe**: możesz już rejestrować prace z telefonu

### Typowy przebieg pracy

#### Na komputerze

1. **Utwórz i przydziel zadanie**:
   - Zakładka „🔨 Do zrobienia” > grupa „Nowa praca” > wypełnij tytuł i szczegóły, wybierz technika w polu „Przypisz do” > „Dodaj”
   - Zarządzaj nim przyciskami „✅ Zakończ”, „✏️ Edytuj”, „❌ Usuń” lub „👤 Przypisz ponownie”
   - Lista rozwijana „Pokaż przypisane do” filtruje listę według technika (zawiera też „Nieprzypisane”)

2. **Przejrzyj wykonane prace**:
   - Prace zsynchronizowane z telefonu pojawiają się automatycznie
   - Zdjęcia (przed i po) oraz szczegóły znajdziesz w zakładce „📋 Historia” lub w „📅 Kalendarz”
   - Kolumna „WYKONAWCA” pokazuje, kto wykonał każdą pracę, a lista rozwijana na górze pozwala wyświetlić prace tylko jednej osoby

3. **Generuj raporty**:
   - Menu `Plik` > `📤 Eksportuj` > `📄 Opcje PDF` > `📄 Generuj PDF teraz` (eksport jest dostępny tylko dla administratorów)
   - W oknie dialogowym możesz wybrać technika, a jego nazwisko pojawi się w tytule raportu
   - Możesz też eksportować do `📄 CSV` / `📊 Excel` przez `Plik` > `📤 Eksportuj`

#### W telefonie

1. **Powiąż telefon z komputerem i zaloguj się** (tylko za pierwszym razem lub po zmianie sieci):
   - Dotknij „Powiąż PC” i zeskanuj kod QR wyświetlany na komputerze
   - Wpisz użytkownika i hasło
   - Telefon zapamiętuje adres komputera i twoją sesję, aby odtąd synchronizować się automatycznie

2. **Zarejestruj pracę**:
   - Dotknij „Nowy” albo wybierz zadanie już zsynchronizowane z komputera
   - Po włączeniu filtra „Tylko moje” widać tylko prace przydzielone tobie
   - Uzupełnij tytuł i szczegóły
   - Zrób aparatem zdjęcie „przed” i opcjonalnie zdjęcie „po”
   - W razie potrzeby rysuj i dodawaj notatki na zdjęciu
   - Wybierz odpowiednie tagi
   - Zapisz

3. **Zsynchronizuj**:
   - Po otwarciu aplikacji wszystko synchronizuje się w tle (na górnym pasku widać wskaźnik)
   - Synchronizację można też wymusić, przeciągając listę w dół lub dotykając ikony synchronizacji
   - Wpisy są wysyłane do komputera i usuwane z telefonu po potwierdzeniu wysyłki
   - Wszystko działa bez połączenia: niewysłane dane są zapisywane i wysyłane, gdy wróci zasięg

---

## 👥 Użytkownicy i dostęp

### Role

Jeden użytkownik może mieć **jedną lub kilka ról jednocześnie** (na przykład
technik i magazynier). Dostępne role:

| Rola | Co może robić |
|-----|-------------|
| **Administrator** | Wszystko to, co technik i magazynier, a ponadto dodawać i dezaktywować użytkowników, zmieniać role, resetować hasła, edytować i usuwać **dowolne** wpisy w historii, zmieniać autora jednego lub wielu wpisów naraz i przeglądać dziennik zmian |
| **Technik** | Rejestrować prace, kończyć zadania i przypomnienia, edytować i usuwać **tylko własne** wpisy w historii oraz zmieniać własne hasło. Widzi tylko swoje prace, nieprzypisane bez specjalności i nieprzypisane ze swojej specjalności; nie może edytować ani kończyć cudzych. Przegląda maszyny i stany magazynowe bez możliwości ich zmiany (z wyjątkiem karty maszyny) i zdejmuje części ze stanu przy wypełnianiu swoich raportów z prac |
| **Magazynier** | Tylko dodawać, edytować, przeglądać i wycofywać artykuły magazynowe (MantPro Stock, MantPro Web lub komputer); nic więcej |
| **Operator** | Tylko **zgłaszać awarie i zadania do wykonania** (tytuł, szczegóły, priorytet, specjalność i zdjęcia) z komputera, MantPro Web, aplikacji MantPro lub wspólnego tabletu **MantPro Operarios** oraz widzieć własne zgłoszenia, dopóki nie zostaną wykonane. Loguje się własnym 4-cyfrowym PIN-em. Nie widzi nic więcej (żadnych innych kart, historii, maszyn ani stanów) i nie przydziela technika. Ta rola działa tylko samodzielnie: w połączeniu z inną liczy się ta druga |

Użytkownik z rolą **wyłącznie magazyniera** nie może tworzyć zadań: korzysta tylko z magazynu.

Zawsze musi pozostać **co najmniej jeden aktywny administrator**: aplikacja nie
pozwala odebrać roli ani dezaktywować ostatniego, który został.

> Zarówno na komputerze, jak i w telefonie stanami magazynowymi (dodawanie,
> edycja i ruchy) zarządzają administratorzy i rola **Magazynier**.

### Zarządzanie z komputera

- **Dodawanie**: `Narzędzia` > `👥 Zarządzanie użytkownikami` > wpisz login, nazwę,
  hasło i rolę > „➕ Dodaj”. Jeśli zostawisz zaznaczoną opcję „Wymuś zmianę przy logowaniu”,
  dana osoba będzie musiała ustawić własne hasło przy pierwszym logowaniu.
- **Usuwanie**: odbywa się **logicznie** (użytkownik staje się nieaktywny). Nigdy nie
  jest kasowany, aby nie zgubić autorstwa wykonanych przez niego prac.
- **Resetowanie hasła**: przydaje się, gdy ktoś je zapomni. Po zmianie
  automatycznie zamykane są wszystkie otwarte sesje tej osoby w telefonach.
- **Zmiana własnego hasła**: `Narzędzia` > `🔑 Zmień moje hasło`.
- **Zakłady**: przy kilku zakładach przycisk **🏢 Zakłady** pozwala zaznaczyć te, które widzi dana osoba
  (zobacz [Zakłady i magazyny](#-zakłady-i-magazyny)).

### Sesje urządzeń

`Narzędzia` > `🔐 Sesje urządzeń` (tylko administratorzy) pokazuje
wszystkie otwarte sesje mobilne wszystkich użytkowników, z modelem
urządzenia, datą rozpoczęcia i wygaśnięcia oraz informacją, czy sesja jest
nadal aktywna, czy już wygasła. Można zaznaczyć jeden lub kilka wierszy naraz i unieważnić je, co
zamyka sesję w danym telefonie bez dezaktywowania całego użytkownika
(to zamknęłoby *wszystkie* jego urządzenia jednocześnie). **Telefon przydzielony technikowi**: po użyciu `📲 Przydziel telefon technikowi…` na telefonie może zalogować się tylko jego technik (administratorzy zawsze), a aplikacja sama wpisuje użytkownika; działa to jednocześnie dla MantPro i MantPro Stock, więc ten sam technik może używać obu aplikacji na jednym telefonie.

Jeśli użytkownik zaloguje się ponownie z urządzenia, na którym miał już
otwartą sesję (ten sam producent i model), poprzednia sesja tego
urządzenia jest automatycznie usuwana przy tworzeniu nowej, zamiast
zalegać na liście jako kolejna porzucona sesja.

Sesje wygasają z powodu nieaktywności: za każdym razem, gdy telefon łączy się z komputerem, jego
sesja jest odnawiana, więc osoby korzystające z aplikacji nie muszą logować się
ponownie, a sesje zamykają się same po **60 dniach bez połączenia** (zgubiony telefon lub
ktoś, kto już nie pracuje). Administrator zmienia ten okres (od 30 do 365 dni)
w tym samym oknie. Niewysłane dane z telefonu nie przepadają: zostaną wysłane
po ponownym zalogowaniu.

Kolumna **Połączenie** pokazuje, czy każdy telefon jest teraz **online**
i kiedy ostatnio się łączył. Otwarte aplikacje (także w tle) co kilka sekund
dają znać komputerowi, a po całkowitym zamknięciu informują
o rozłączeniu, więc stan aktualizuje się na bieżąco.

### Autorstwo prac

Każdy wpis przechowuje technika, który wykonał pracę, niezależnie od tego, czy powstał na komputerze, czy
przyszedł z telefonu. Wpisy sprzed wprowadzenia systemu
użytkowników są oznaczone jako **`Histórico`**.

W telefonie o autorstwie **zawsze decyduje serwer** na podstawie tokenu
sesji, nigdy dane przesłane przez aplikację. Urządzenie nie może podpisać
prac w imieniu innej osoby.

Na komputerze technik może edytować i usuwać tylko własne wpisy w
historii; administrator może to zrobić z każdym. Klikając prawym przyciskiem
jeden lub kilka wierszy historii (zaznaczanie wielu z Ctrl/Shift),
administrator może ponadto **zmienić autora** zbiorczo, a każda
zmiana zostaje odnotowana w dzienniku zmian.

### Dziennik zmian (audyt)

W `Narzędzia` > `📋 Dziennik zmian` administratorzy widzą, **kto
co zmienił, kiedy i skąd** (z komputera lub z którego telefonu): prace, zadania,
przypomnienia, listy kontrolne, maszyny i części zamienne, artykuły i strukturę
magazynu, użytkowników i specjalności, bezpieczeństwo (unieważnione sesje, blokady po
nieudanych próbach, szyfrowanie, nieszyfrowane połączenie), przywrócone kopie,
importy i konfigurację. Każda zmiana pokazuje zmienione pola
**przed → po**. Można filtrować według kategorii, operacji, użytkownika i okresu,
wyszukiwać po tekście i eksportować do Excela lub CSV.

### Historia kontroli magazynu

Każdego dnia MantPro Stock proponuje sprawdzenie 5 losowo wybranych artykułów z magazynu. Aplikacja zapisuje, **kto to zrobił, kiedy i czy sprawdził wszystkie 5**, wraz z policzoną ilością w porównaniu z tą, którą podawał system (także offline: dane zostaną wysłane po ponownym połączeniu telefonu). Administratorzy widzą to w `Narzędzia` > `📦 Historia kontroli magazynu`: ✅ kompletna, ⚠️ niekompletna lub ❌ niewykonana, z filtrami według użytkownika, okresu i stanu oraz eksportem do Excela lub CSV. Jeśli w ciągu ostatnich 7 dni roboczych był dzień bez żadnej kontroli, MantPro ostrzega o tym administratorów przy uruchomieniu (i oznacza go na czerwono w historii), a historia pokazuje, **z których telefonów wykonywano kontrole** i kiedy każdy z nich zrobił to ostatnio.

Przy kilku magazynach każda kontrola jest zapisywana wraz z magazynem, a okno ma listy wyboru zakładu i magazynu oraz pokazuje magazyn i zakład każdego sprawdzonego artykułu. Każdy magazyn jest kontrolowany we własnym cyklu (dziennym, tygodniowym lub miesięcznym) i z własną liczbą artykułów, ustawianymi na jego karcie, a ostrzeżenie o zaległościach jest obliczane osobno dla każdego magazynu. Pole „Kontrola magazynu włączona w tym zakładzie” włącza lub wyłącza kontrolę dla wszystkich magazynów danego zakładu.

### Sesja w telefonie

Technik loguje się raz, a token zostaje zapisany w urządzeniu. Sesja
zamyka się sama, jeśli administrator dezaktywuje użytkownika lub zresetuje mu
hasło; aplikacja wraca wtedy do ekranu logowania, **nie tracąc
wpisów, które czekają jeszcze na wysłanie**.

Jeśli na tym samym telefonie zaloguje się inna osoba, niewysłane zmiany poprzedniej są
najpierw wysyłane w jej imieniu; jeśli jej sesja nie jest już ważna, zostają zapisane jako „Poprzedni użytkownik
telefonu”, aby administrator mógł je przypisać ponownie.

Token sesji jest przechowywany w **Android Keystore** (bezpiecznym magazynie), a nie jawnym tekstem. Po **5 kolejnych nieudanych próbach** logowania dany użytkownik zostaje zablokowany na 15 minut (a telefon po 20 nieudanych próbach); aplikacja pokazuje, ile trzeba poczekać. W oknie na komputerze 5 błędów blokuje logowanie na minutę.

---

## 🏭 Maszyny

> Zarządzanie dostępne w aplikacji komputerowej; powiązanie z maszyną
> można też wybrać w telefonie przy rejestrowaniu lub edycji
> pracy.

Zakładka „🏭 Maszyny” na komputerze służy do śledzenia awarii i
prac każdego urządzenia w czasie.

- **🌳 Drzewo maszyn**: maszyny mogą mieć podzespoły (na
  przykład linia z kilkoma urządzeniami), tworząc hierarchię tak głęboką,
  jak potrzeba
- **📅 Prace uporządkowane według lat i miesięcy**: po rozwinięciu maszyny widać
  lata, w których były prace, a po rozwinięciu roku – miesiące; każdy poziom ma
  licznik prac, a dane są wczytywane na żądanie, żeby nie spowalniać
  drzewa
- **🖱️ Bezpośredni dostęp do pracy**: dwukrotne kliknięcie pracy w
  drzewie otwiera od razu jej okno edycji
- **📸 Zdjęcie maszyny**: każda maszyna i każdy podzespół może mieć załączone
  zdjęcie, widoczne w ramce obok drzewa po jej zaznaczeniu
- **📋 Dane techniczne**: dane techniczne każdej maszyny jako dowolne wiersze „pole: wartość” (producent, nr seryjny, rok, maks. Ø…), z podpowiedziami i kopiowaniem z innej maszyny; widoczne pod zdjęciem obok ostatnich wskazań liczników, w MantPro Web i w aplikacji (offline), z możliwością importu z Excela.
- **📎 Załączniki**: oferty, faktury i zdjęcia zapisane przy każdej pracy, zadaniu lub zamówieniu (PDF i obrazy, do 100 MB), na komputerze i w MantPro Web; po zakończeniu przechodzą z zadania do pracy, trafiają z nią do kosza i są uwzględniane w kopiach zapasowych. Tylko dla administratorów.
- **🔗 Powiązanie z każdej pracy**: przy rejestrowaniu nowej pracy (komputer lub telefon)
  albo edycji istniejącej można wybrać, której maszyny lub którego podzespołu dotyczy
- **📊 W eksportach**: powiązana maszyna lub podzespół pojawia się jako
  dodatkowa kolumna w eksportach do PDF, CSV i Excela
- **🗺️ Dziedziczona strefa**: nowo tworzony podzespół przejmuje domyślnie strefę
  maszyny nadrzędnej
- **🔩 Części zamienne każdej maszyny**: pod drzewem widać artykuły
  magazynowe należące do zaznaczonej maszyny, ich liczbę na maszynie, stan magazynowy (na czerwono,
  jeśli poniżej minimum), lokalizację i notatkę (na przykład „od strony silnika”). Dodaje się je
  przyciskiem „➕ Dodaj część”, eksportuje do PDF lub Excela (tylko administratorzy), a dwukrotne kliknięcie
  przenosi do artykułu w magazynie
- **📄 Dokumentacja techniczna każdej maszyny**: instrukcje, rysunki i schematy elektryczne (PDF lub obraz) dołączone do każdej maszyny; dodaje się je na komputerze, a w telefonie otwierają się bez połączenia
- **🏷️ Etykiety QR**: przycisk „🏷️ Etykiety QR” generuje PDF z arkuszami A4
  po 24 etykiety 70 × 37 mm (dla zaznaczonej maszyny, z jej
  podzespołami lub dla wszystkich). Zeskanowanie ich aplikacją MantPro otwiera kartę
  maszyny
- **📟 Liczniki**: przycisk „📟 Liczniki” zarządza godzinami pracy, cyklami
  lub kilometrami zaznaczonej maszyny (tworzy je administrator), z ostatnim
  odczytem, średnim dziennym użyciem i historią odczytów. Prace prewencyjne
  według licznika pobierają odczyty właśnie stąd. Administrator może poprawić
  datę i wartość zapisanego już odczytu (dwukrotne kliknięcie lub „✏️ Edytuj
  odczyt”), a zmiana trafia do dziennika zmian
- **🔍 Podobne nazwy**: przy tworzeniu lub zmianie nazwy maszyny program ostrzega, jeśli na tym samym
  poziomie jest już inna o takiej samej lub bardzo podobnej nazwie

---

## 📦 Magazyn

> Pełne zarządzanie w aplikacji komputerowej, a podgląd i
> ruchy magazynowe także z telefonu (`mantpro_stock_app`). Magazyn ma
> własną bazę danych (`almacen.db`), niezależną od bazy
> prac utrzymania ruchu.

### Struktura magazynu

Magazyn jest zorganizowany na trzech poziomach, wzorowanych na
typowych zasadach kodowania lokalizacji magazynowych:

```
Regał → Półka → Sekcja
```

- Przy tworzeniu regału określa się **liczbę półek**, **liczbę
  sekcji na półce** (0 = brak z góry zdefiniowanych sekcji, można je dodać
  później) i to, czy ma **miejsce na podłodze** pod najniższą półką, które
  jest obsługiwane jak specjalna półka („Podłoga”)
- Półki numeruje się od dołu do góry, zaczynając od 1, dzięki czemu można dodawać
  nowe półki bez zmiany numerów istniejących
- Nie można usunąć regału, półki ani sekcji, dopóki znajdują się w nich
  materiały

Strukturą zarządza się przyciskiem **„⚙️ Konfiguruj magazyn”** na
karcie „📦 Stan magazynu”, widocznym **tylko dla administratorów**.

### Materiały

- Dodawanie i edycja z kodem (opcjonalnym), nazwą, opisem, jednostką, stanem
  minimalnym, lokalizacją (regał / półka / sekcja) i **załączonym zdjęciem**
- Wyszukiwanie według **nazwy, kodu, opisu lub lokalizacji**
- Stan jest wyróżniony na **czerwono** poniżej minimum, na **zielono**
  powyżej, a w kolorze domyślnym, gdy jest dokładnie równy minimum,
  zarówno na komputerze, jak i w telefonie
- Po zaznaczeniu kilku materiałów naraz (Ctrl/Shift + prawy przycisk myszy) na
  komputerze można zbiorczo **zmienić ich lokalizację** lub je **usunąć**
- Każdy materiał pokazuje, **w których maszynach jest używany** jako część zamienna, a przy tworzeniu
  lub edycji można od razu przypisać mu maszyny wraz z liczbą sztuk
  w każdej z nich
- Przy tworzeniu lub edycji materiału program ostrzega, jeśli istnieje już inny o **tym samym kodzie
  lub bardzo podobnej nazwie**, żeby nie dodać go dwa razy

### Przyjęcia, wydania i przesunięcia

- Przyjęcia i wydania rejestrują **administratorzy** oraz
  **magazynierzy**; technik może tylko przeglądać stany (i zdejmować z nich części przy
  wypełnianiu swoich raportów z prac). Konfiguracja struktury magazynu jest
  zarezerwowana dla administratorów
- Każdy ruch jest zapisywany z datą, ilością, użytkownikiem i opcjonalnym
  powodem, widocznym w historii przy każdym materiale
- Wydania rejestrowane ręcznie (komputer lub `mantpro_stock_app`) nie mogą
  doprowadzić do ujemnego stanu
- Zmiana lokalizacji materiału również zapisuje się w jego
  historii jako ruch typu **przesunięcie** (z której sekcji do której)
- Przycisk **„📜 Historia”** pokazuje wszystkie ruchy magazynowe
  razem (przyjęcia, wydania i przesunięcia), z nazwą każdego artykułu oraz
  filtrami według tekstu i typu

### Materiał zużyty przy pracy (MantPro)

Kończąc pracę w aplikacji **MantPro** (w telefonie), można dodać
zużyty materiał, wyszukując go po nazwie lub kodzie i podając
ilość. Po zapisaniu pracy materiał jest automatycznie zdejmowany
ze stanu magazynu z powodem „Użyto przy pracy: ...”, aby zachować
identyfikowalność.

W przeciwieństwie do ręcznych wydań **to zdjęcie ze stanu może dać
wynik ujemny**: materiał został już fizycznie zużyty do wykonania
pracy, nawet jeśli w systemie nie było go wystarczająco, więc blokowanie
ruchu nie miałoby sensu. Ujemny stan będzie widoczny zarówno na komputerze,
jak i w `mantpro_stock_app`, i jest sygnałem, że trzeba jak najszybciej sprawdzić
i uzupełnić ten materiał.

### Alerty o stanie poniżej minimum

Zakładka **„⚠️ Stan poniżej minimum”** pokazuje w osobnym widoku
materiały, których brakuje lub jest mniej niż ustalone minimum. Sam tytuł
karty informuje, ile materiałów wymaga uwagi, a stamtąd można
przejść prosto do materiału w „Stan magazynu” lub zarejestrować przyjęcie
bez zmiany zakładki, albo wyeksportować listę przyciskiem „📄 Eksportuj” (tylko administratorzy).

### Eksport stanów magazynowych

W zakładce **„📦 Stan magazynu”** na komputerze przycisk **„📄 Eksportuj”** (tylko administratorzy) otwiera
okno, w którym wybiera się **format** (PDF, CSV lub Excel) i **zakres eksportu**:
cały magazyn, jedną strefę lub pojedynczy regał. Lista jest posortowana według
lokalizacji, żeby można było obejść z nią magazyn; PDF i
Excel zawierają dodatkowo datę, liczbę materiałów i liczbę pozycji poniżej
minimum (na czerwono). Sama tabela stanów też jest domyślnie posortowana
według lokalizacji (Regał 1, 2… 10).

---

## 🏢 Zakłady i magazyny

> Dla tych, którzy utrzymują kilka własnych zakładów lub pracują dla firm klientów. Przy
> jednym zakładzie nic się nie zmienia: lista wyboru się nie pojawia.

### Zakłady

- **Dodawanie**: `Narzędzia` > `🏢 Zakłady…` (administratorzy): nazwa, typ (własny lub
  klienta), NIP, adres, osoba kontaktowa, telefon, e-mail i notatki. Pierwszy zakład
  powstaje sam pod nazwą firmy i zostają mu przypisane wszystkie dotychczasowe dane.
- **Wybór**: przy więcej niż jednym aktywnym zakładzie górny pasek pokazuje „Zakład: X /
  Wszystkie zakłady”. Filtruje wszystkie zakładki, pulpit (z jego wskaźnikami według zakładów),
  statystyki, koszty i raporty; PDF i Excel zawierają dane zakładu.
- **Święta według zakładu**: każdy zakład może mieć własny region świąt;
  kalendarz korzysta ze świąt wybranego zakładu.
- **Każdy wpis ze swoim zakładem**: prace, zadania i przypomnienia przejmują zakład od swojej
  maszyny lub z listy wyboru i można go zmienić przy edycji. Strefy maszyn
  też należą do poszczególnych zakładów.

### Które zakłady widzi każdy użytkownik

W `Narzędzia` > `👥 Zarządzanie użytkownikami` przycisk **🏢 Zakłady** pozwala zaznaczyć zakłady
każdej osoby (technicy i magazynierzy). Jeśli żaden nie jest zaznaczony, widzi wszystkie, a administrator
widzi zawsze wszystkie. Obowiązuje to na komputerze, w API i w obu aplikacjach: telefon otrzymuje
tylko dane swoich zakładów i nie może zapisywać w innych.

### Magazyny

- **Dodawanie**: `Narzędzia` > `🏬 Magazyny…` (administratorzy). Każdy magazyn należy do
  jednego zakładu lub jest **wspólny** (widoczny ze wszystkich). Dotychczasowy magazyn jest głównym i należy do
  głównego zakładu.
- **Stan według magazynu**: każdy artykuł ma w każdym magazynie własny stan, minimum i
  lokalizację. Zakładka stanów ma listę wyboru magazynu, a **Przesuń** przenosi
  stan z jednego do drugiego. Części zamienne do maszyn i prac pochodzą
  z magazynów ich zakładu.
- **Adres dostawy**: ten z karty magazynu, a jeśli jest pusty – adres jego zakładu.
- **Zamówienia**: sugerowane zamówienie jest obliczane osobno dla każdego magazynu i można je filtrować
  według magazynu. Każde zamówienie trafia do swojego magazynu i zawiera jego adres dostawy w treści, w
  e-mailu, w WhatsAppie i w PDF. Po zaznaczeniu **Połącz magazyny w jedno zamówienie na dostawcę** powstaje jedno zamówienie na dostawcę, z
  pozycjami podzielonymi według magazynów i miejsc dostawy.
- **Kontrola magazynu**: na karcie każdego magazynu wybiera się cykl (dzienny,
  tygodniowy z dniem tygodnia lub miesięczny z dniem miesiąca) i liczbę artykułów
  liczonych za każdym razem. MantPro Stock stosuje cykl wybranego magazynu, także
  offline. W historii kontroli pole „Kontrola magazynu włączona w
  tym zakładzie” włącza lub wyłącza kontrolę dla wszystkich magazynów danego zakładu.

---

## 🔄 Synchronizacja komputer–telefon

### Jak to działa

MantPro korzysta z systemu synchronizacji opartego na:

1. **Serwerze Flask** wbudowanym w aplikację komputerową
2. **Kodach QR** do szybkiego i bezpiecznego łączenia
3. **API REST z uwierzytelnianiem tokenem**: wszystkie punkty końcowe z danymi wymagają
   ważnej sesji; gdy token traci ważność, serwer odpowiada `401`, a
   telefon wraca do logowania
4. **Lokalnej sieci Wi-Fi** – bez potrzeby korzystania z internetu
5. **Pełnej synchronizacji przy otwarciu aplikacji**, w tle i bez blokowania
   interfejsu
6. Dopóki aplikacje mobilne są otwarte, choćby w tle,
   synchronizują się dalej, a komputer widzi je jako **online** w `Narzędzia > 🔐
   Sesje urządzeń`
7. Pierwsza synchronizacja pokazuje **pasek postępu** i pobiera
   dane równolegle, a zdjęcia po 4 naraz

> 🔒 Synchronizacja jest **szyfrowana (HTTPS)**. Komputer tworzy własny certyfikat,
> a jego odcisk jest przekazywany w kodzie QR: telefon łączy się tylko z *tym* komputerem, więc nikt
> w sieci Wi-Fi nie może odczytać ruchu ani się pod niego podszyć. Telefony już
> powiązane same przechodzą na HTTPS po aktualizacji aplikacji.

Firma bez komputera z MantPro wiąże telefony i tablety z poziomu MantPro Web, przez `Narzędzia > 📲 Synchronizuj aplikację (QR)`: kod QR zawiera tylko adres MantPro Cloud, a aplikacje zawsze synchronizują się przez internet.

### 📲 MantPro Operarios (tablet do zgłoszeń)

Służy do ustawienia tabletu na stałe w warsztacie zamiast komputera lub przeglądarki z oknem zgłoszeń. To to samo okno co w MantPro Web: każda osoba wybiera swoje nazwisko w polu „Kim jesteś?”, wypełnia zgłoszenie (tytuł, szczegóły, specjalność, priorytet oraz zdjęcia zrobione lub wybrane na samym tablecie) i potwierdza je **swoim** 4-cyfrowym PIN-em. Zgłoszenie zostaje zapisane na jej nazwisko i bez przypisanego technika.

1. **Instalacja**: na komputerze `Narzędzia > 📲 Zainstaluj MantPro Operarios na tablecie` wyświetla kod QR, który pobiera najnowszą wersję.
2. **Powiązanie** (tylko raz, robi to administrator): na tablecie „Zeskanuj kod QR z PC” z kodem z `Narzędzia > 📲 Synchronizuj aplikację (QR)`, następnie zaloguj się jako **administrator** i wybierz **kod zamknięcia** tabletu (co najmniej 6 cyfr, nie wszystkie takie same i nie ciąg typu 123456 lub 654321; to nie jest hasło administratora, a tablet przechowuje tylko jego skrót). Jeśli komputer ma sesję MantPro Cloud, przy adresie w kodzie QR widać **☁** i tablet będzie mógł korzystać także z chmury. Bez komputera użyj kodu z `Narzędzia > 📲 Synchronizuj aplikację (QR)` w MantPro Web.
3. **Wymagane połączenie**: tablet musi mieć połączenie z komputerem przez Wi-Fi lub, gdy komputer jest wyłączony, z MantPro Cloud przez internet. PIN każdego operatora i hasło administratora sprawdza komputer lub chmura; tablet nie przechowuje żadnych haseł. Bez połączenia informuje o tym i nie pozwala się zalogować. Zamknięcie aplikacji na tablecie nie wymaga połączenia (zobacz punkt 4). Nagłówek cały czas pokazuje, czy tablet jest połączony z komputerem, z MantPro Cloud, czy działa offline, oraz ile zgłoszeń czeka na wysłanie.
4. **Zamykanie**: ekran jest przypięty; wyjść można tylko przez „🔒 Zamknij” z hasłem administratora albo, gdy nie ma połączenia ani z komputerem, ani z MantPro Cloud, z kodem zamknięcia tabletu. Przy tym kodzie 5 nieudanych prób blokuje go na 15 minut (także po ponownym uruchomieniu aplikacji), co nie przeszkadza zamknąć aplikacji hasłem administratora, gdy wróci połączenie. Tablety powiązane wcześniej proszą o ustawienie kodu przy pierwszym zamknięciu z połączeniem, a administrator może go zmienić w panelu administracji („Zmień kod zamknięcia”). Stamtąd można też ręcznie zsynchronizować dane, wybrać zakład tabletu, język i motyw, sprawdzić aktualizacje lub odłączyć tablet.

Jeśli przy wyłączonym komputerze tablet pokazuje brak połączenia, choć internet działa, powiąż go ponownie kodem QR zawierającym **☁**.

### Konfiguracja sieci

Aby synchronizacja działała:

- ✅ Komputer i telefon muszą być w **tej samej sieci Wi-Fi**
- ✅ **Zapora** musi zezwalać na połączenia na porcie 5000 (lub skonfigurowanym)
- ✅ Musi też przepuszczać **następny port** (domyślnie 5001), używany przez połączenie szyfrowane (HTTPS)
- ✅ W systemie Windows może być konieczne utworzenie wyjątku w zaporze

### Rozwiązywanie problemów

**Telefon nie łączy się z komputerem:**
- Sprawdź, czy oba urządzenia są w tej samej sieci
- Upewnij się, że serwer na komputerze działa (zielona ikona)
- Spróbuj tymczasowo wyłączyć zaporę na komputerze
- Wygeneruj ponownie kod QR i zeskanuj go jeszcze raz

**Nie mogę się zalogować w telefonie:**
- Sprawdź, czy MantPro jest otwarty na komputerze: logowanie jest weryfikowane właśnie tam
- Sprawdź użytkownika i hasło u administratora; może zresetować hasło
- Jeśli komputer zmienił adres IP, zeskanuj ponownie kod QR z poziomu ekranu logowania („Powiąż inny PC”)

**Aplikacja wróciła do ekranu logowania:**
- To normalne, jeśli administrator zresetował twoje hasło lub dezaktywował twojego użytkownika
- Niewysłane wpisy **nie przepadają**: zaloguj się ponownie, a zostaną zsynchronizowane

**Nie pamiętam hasła administratora:**
- Inny administrator może je zresetować w `Narzędzia` > `👥 Zarządzanie użytkownikami`
- Jeśli nie ma żadnego innego administratora, trzeba je zresetować bezpośrednio w
  tabeli `usuarios` bazy danych

**Zdjęcia się nie synchronizują:**
- Sprawdź, czy na dysku komputera jest wystarczająco dużo miejsca
- Sprawdź uprawnienia do folderu `fotos_recibidas`
- Upewnij się, że zdjęcie zostało poprawnie zapisane w telefonie

**Nie przychodzi codzienne powiadomienie o czekających przypomnieniach (Android):**
- Sprawdź, czy przyznano uprawnienie do powiadomień: `Ustawienia → Aplikacje → MantPro → Powiadomienia`
- U producentów takich jak **OPPO/Realme (ColorOS), Xiaomi (MIUI) czy Huawei** system może usuwać zaplanowany alarm mimo przyznanego uprawnienia. Trzeba dodatkowo:
  - `Ustawienia → Bateria → Zużycie baterii przez aplikacje → MantPro` → ustawić **„Bez ograniczeń”**
  - `Ustawienia → Bateria → Autostart` → **włączyć** MantPro
- Powiadomienie jest przeliczane przy każdym otwarciu pulpitu, więc jeśli praca została właśnie oznaczona jako wykonana, otwórz go ponownie, aby powiadomienie zostało poprawnie anulowane lub zaplanowane od nowa.

**Nie przychodzi codzienne powiadomienie o kontroli stanów (MantPro Stock):**
- Należy sprawdzić to samo co w MantPro (uprawnienie do powiadomień i wyłączenie z optymalizacji baterii, zobacz wyżej)
- Jeśli w magazynie nie ma żadnego materiału, powiadomienie nie jest wyświetlane: to oczekiwane zachowanie
- Jest przeliczane przy każdej synchronizacji aplikacji z komputerem (przy otwarciu i co 25 sekund, gdy jest otwarta)

**MantPro przy uruchomieniu prosi o klucz odzyskiwania:**
- Bazy danych są zaszyfrowane, a systemowy magazyn kluczy nie ma już ich klucza (ponowna instalacja systemu, inne konto użytkownika…)
- Wpisz klucz odzyskiwania wyświetlony przy włączaniu szyfrowania; MantPro ponownie zapisze go w magazynie kluczy
- Jeśli go nie masz, baz danych nie da się otworzyć: usuń `mantenimiento.db` i `almacen.db` z folderu danych, otwórz MantPro i przywróć kopię zapasową

**„Zbyt wiele nieudanych prób” przy logowaniu:**
- Po kilku kolejnych błędnych hasłach logowanie zostaje na pewien czas zablokowane (15 minut w telefonie, minuta na komputerze); odczekaj tyle, ile wskazuje komunikat, lub poproś administratora o zresetowanie hasła

### 🔒 Uwaga o bezpieczeństwie

Synchronizacja jest szyfrowana przez HTTPS, a certyfikat komputera jest przypięty
za pomocą odcisku z kodu QR. W okresie przejściowym komputer nadal obsługuje też
HTTP na skonfigurowanym porcie dla starszych wersji aplikacji; HTTPS używa
**następnego portu** (na przykład 5000 i 5001), więc jeśli jest
zapora, trzeba otworzyć oba. Jeśli kiedykolwiek udostępnisz serwer poza
siecią lokalną, rób to przez VPN.

Gdy wszystkie telefony będą miały zaktualizowaną aplikację, wyłącz nieszyfrowane
połączenie w `Narzędzia > 🔐 Sesje urządzeń`: kolumna „Szyfrowanie”
pokazuje, które telefony jeszcze łączą się bez niego. Od tego momentu komputer
obsługuje tylko HTTPS.

Bazy danych można też przechowywać **zaszyfrowane** (`Narzędzia >
Szyfrowanie baz danych…`, SQLCipher): klucz trafia do systemowego magazynu
kluczy, a program pokazuje klucz odzyskiwania do zapisania. Domyślnie funkcja
jest wyłączona. Szyfruje również (AES-256-GCM) zdjęcia, podpisy i dokumenty maszyn, z tym samym kluczem odzyskiwania; istniejące pliki szyfrują się same w tle, łącznie z kopiami automatycznymi. Bez tego szyfrowania zdjęcia nie są szyfrowane (może je czytać tylko użytkownik systemu).

---

## 🌐 MantPro Cloud

> **Już dostępne:** [30 dni bezpłatnego okresu próbnego](https://mantpro-cloud.com/pl/registro/) · [Moje konto](https://mantpro-cloud.com/pl/cuenta/)

MantPro jest i pozostanie **bezpłatny i otwartoźródłowy**: wszystko, co opisano w tym README, działa na twoim komputerze, bez kont i połączenia z internetem, bez limitu techników ani maszyn.

**MantPro Cloud** to **opcjonalna, płatna** usługa dla tych, którym sieć lokalna nie wystarcza:

- **🇪🇺 Serwer w Europie i wszystko zaszyfrowane: w Hiszpanii (UE, RODO), z połączeniem przez HTTPS oraz zaszyfrowanymi bazami danych, zdjęciami, dokumentami i kopiami zapasowymi.**
- **Kilka komputerów z tymi samymi danymi**: każdy komputer zachowuje własną bazę danych i działa bez połączenia; gdy ma sieć, wysyła i pobiera zmiany.
- **Telefony synchronizują się z dowolnego miejsca** (4G lub dowolne Wi-Fi), nie tylko w sieci biurowej. Jeśli chmura jest niedostępna, nadal synchronizują się z komputerem jak zawsze.
- **Zdjęcia i filmy w chmurze**, współdzielone między komputerami i telefonami.
- **Automatyczne kopie zapasowe poza zakładem**, oprócz tych, które robi twój komputer.
- **Kopie sprawdzane co noc**: kopia zapasowa w chmurze jest co noc testowo przywracana i sprawdzana, a datę ostatniego sprawdzenia widać na komputerze i w MantPro Web.
- **Szyfrowanie w transmisji i w spoczynku**: bazy danych twojej firmy są przechowywane na serwerze w postaci zaszyfrowanej (SQLCipher, AES-256), tak samo zdjęcia i dokumenty (AES-256-GCM, z osobnym kluczem dla każdej firmy), a kopie zapasowe są szyfrowane (codzienne na serwerze i dodatkowo druga, zaszyfrowana kopia poza nim). Całe połączenie odbywa się przez HTTPS.
- **Ogłoszenia o usłudze**: komunikaty MantPro Cloud (na przykład o planowanej przerwie) wyświetlają się na komputerze, w MantPro Web i w aplikacjach, dopóki każdy użytkownik nie naciśnie „Rozumiem”.
- **30 dni bezpłatnego okresu próbnego.**
- **Licencja i miejsce zawsze pod kontrolą**: w `Narzędzia` > `☁️ MantPro Cloud…` widać wykorzystane miejsce w twoim planie i są przyciski do opłacenia licencji i dokupienia miejsca; MantPro ostrzega administratorów, gdy licencja wygasa lub zaczyna brakować miejsca.
- **Gdy licencja wygaśnie:** przez 60 dni można przeglądać i eksportować wszystkie swoje dane. Potem konto zostaje **zawieszone** i do czasu odnowienia nie można się zalogować (ani w MantPro Web, ani z komputera, ani z telefonów przez chmurę): przy próbie logowania następuje przejście do płatności. Zawieszenie dotyczy tylko MantPro Cloud: komputer i telefony przez Wi-Fi nadal działają.
- **MantPro Web, bez instalowania czegokolwiek:** wejdź z przeglądarki komputera w biurze lub tabletu na [app.mantpro-cloud.com](https://app.mantpro-cloud.com), podając nazwę firmy oraz użytkownika i hasło MantPro (te same co na komputerze), z tymi samymi uprawnieniami i zakładami. Ma te same zakładki, menu i przyciski co program na komputerze, a to, co w nim zrobisz, trafia na komputery i telefony i odwrotnie; ekran odświeża się sam, gdy ktoś coś zmieni.
- **Wypróbuj bez rejestracji:** na [app.mantpro-cloud.com/demo](https://app.mantpro-cloud.com/demo) dostajesz prywatną kopię przykładowej firmy (użytkownicy demo, ana, jon, marta i operario, hasło `demo`). Twórz, edytuj i usuwaj, co chcesz: nic nie jest zapisywane, a kopia sama znika po 2 godzinach.

Twoje dane pozostają twoje: jeśli przestaniesz płacić, komputer nadal działa ze wszystkim, co ma lokalnie; przestaje się tylko synchronizować.

> 🎁 **Specjalna cena dla pierwszych klientów:** z kodem **PRIMEROS30** otrzymujesz **30% rabatu przez pierwsze 6 miesięcy**.

---

## 💾 Kopie zapasowe

MantPro tworzy **kopie automatyczne** (bazy danych oraz zdjęcia w przyrostowych
archiwach ZIP dla każdego miesiąca) przy zamykaniu, co 2 godziny podczas pracy, jeśli są
zmiany, krótko po odebraniu danych z telefonu oraz przy uruchomieniu, jeśli zostały
nieskopiowane zmiany. W `Plik > 🛡️ Kopie automatyczne…` wybiera się, jak często, ile kopii
przechowywać oraz **folder zewnętrzny** (NAS, dysk USB, Nextcloud/Dropbox…), do którego
trafia też każda kopia. Po każdej kopii program **sprawdza, czy da się ją
przywrócić**, a pasek stanu ostrzega, gdy coś się nie powiedzie. Można też ręcznie zrobić **pełną kopię**
przez `Plik > 💾 Kopia zapasowa` i przywrócić ją przez `Plik > ♻️ Przywróć`.
Menu `Narzędzia` pozwala ponadto usunąć zdjęcia, których nie używa już żaden wpis, oraz
skasować prace starsze niż podany okres, zawsze po wcześniejszym wykonaniu kopii.

🔒 Po użyciu `Plik > Hasło kopii zapasowych…` kopie są zapisywane w postaci **zaszyfrowanej**
(AES-256 z kluczem wyprowadzonym z hasła): kopii, która opuszcza komputer
(USB, NAS, chmura), nie da się bez niego otworzyć. Jeśli zapomnisz hasła,
zaszyfrowanych kopii nie da się odzyskać.

Pełny opis: [docs/backups.md](docs/backups.md) (po angielsku) i
[docs/copias-de-seguridad.md](docs/copias-de-seguridad.md) (po hiszpańsku).

---

## 🤝 Współtworzenie

Wkład w projekt jest mile widziany! Przed otwarciem *pull requesta* przeczytaj
[CONTRIBUTING.md](CONTRIBUTING.md): opisuje, jak przygotować zmiany (języki,
testy, nagłówki plików) oraz **umowę dotyczącą wkładu
([CLA](CLA.md))**, którą trzeba zaakceptować.

Strukturę kodu i bazy danych opisują
[docs/development.md](docs/development.md) (po angielsku) i
[docs/desarrollo.md](docs/desarrollo.md) (po hiszpańsku). W sprawie luk bezpieczeństwa zajrzyj do
[SECURITY.md](SECURITY.md).

Zmiany w każdej wersji są opisane w [CHANGELOG.md](CHANGELOG.md). Czegoś ci
brakuje? Otwórz [*issue*](https://github.com/AnabasaSoft/MantPro/issues).

**Pytania i pomysły:** [Discussions](https://github.com/AnabasaSoft/MantPro/discussions) · **Błędy:** [Issues](https://github.com/AnabasaSoft/MantPro/issues)

---

## 📄 Licencja

Ten projekt jest udostępniany na licencji **GNU Affero General Public License v3.0 (AGPL-3.0)**.
Pełny tekst znajduje się w pliku `LICENSE`.

Copyright (C) 2026 Daniel Serrano Armenta (AnabasaSoft)

### Co to oznacza w praktyce

- ✅ Możesz swobodnie **używać** MantPro, także w swojej firmie i w celach komercyjnych
- ✅ Możesz **analizować, modyfikować i rozpowszechniać** kod
- ⚠️ Jeśli rozpowszechniasz zmodyfikowaną wersję, musisz opublikować ją **również na licencji AGPL-3.0**
- ⚠️ Jeśli udostępniasz MantPro (lub program pochodny) **jako usługę przez sieć**, musisz
  udostępnić kod źródłowy jego użytkownikom, nawet jeśli nie rozpowszechniasz
  żadnego pliku wykonywalnego. To zasadnicza różnica w porównaniu z GPL v3
- ⚠️ Musisz zachować informacje o prawach autorskich i licencji

### Nota licencyjna

```
MantPro - System konserwacji prewencyjnej
Copyright (C) 2026 Daniel Serrano Armenta (AnabasaSoft)

Ten program jest wolnym oprogramowaniem: możesz go rozpowszechniać i/lub
modyfikować na warunkach Powszechnej Licencji Publicznej GNU Affero
opublikowanej przez Free Software Foundation, w wersji 3 tej Licencji lub
(według twojego wyboru) w dowolnej wersji późniejszej.

Ten program jest rozpowszechniany w nadziei, że będzie użyteczny, ale BEZ
ŻADNEJ GWARANCJI; nawet bez domniemanej gwarancji PRZYDATNOŚCI HANDLOWEJ
ani PRZYDATNOŚCI DO OKREŚLONEGO CELU. Więcej szczegółów zawiera Powszechna
Licencja Publiczna GNU Affero.

Wraz z tym programem powinna zostać dostarczona kopia Powszechnej Licencji
Publicznej GNU Affero. Jeśli tak nie jest, zobacz
<https://www.gnu.org/licenses/>.
```

> **Uwaga o licencjach komercyjnych**: AnabasaSoft jest wyłącznym właścicielem
> praw autorskich do MantPro i może w związku z tym oferować ten sam kod na
> warunkach innych niż AGPL. Jeśli chcesz włączyć MantPro do produktu
> o zamkniętym kodzie, skontaktuj się z nami.

---

## 📧 Kontakt

**AnabasaSoft**

- 📧 Email: [anabasasoft@gmail.com](mailto:anabasasoft@gmail.com)
- 🌐 GitHub: [github.com/AnabasaSoft](https://github.com/AnabasaSoft)
- 💼 Projekt: [github.com/AnabasaSoft/MantPro](https://github.com/AnabasaSoft/MantPro)

---

## 🙏 Podziękowania

- [PyQt6](https://www.riverbankcomputing.com/software/pyqt/): wieloplatformowy framework GUI dla aplikacji komputerowej
- [Flutter](https://flutter.dev/): SDK dla aplikacji mobilnych
- [ReportLab](https://www.reportlab.com/): generowanie raportów PDF
- [SQLite](https://www.sqlite.org/): wbudowana baza danych
- [Flask](https://flask.palletsprojects.com/): webowy mikroframework serwera synchronizacji
- Społeczność open source za wsparcie i wkład

---

<div align="center">

<img src="https://raw.githubusercontent.com/AnabasaSoft/MantPro/main/recursos/AnabasaSoft.png" alt="Anabasa Software" width="120"/>

**Stworzone z ❤️ przez [Anabasa Software](https://anabasasoft.github.io)**

📧 Email: [anabasasoft@gmail.com](mailto:anabasasoft@gmail.com) • 🌐 Portfolio: [anabasasoft.github.io](https://anabasasoft.github.io)

⭐ Jeśli podoba ci się ten projekt, daj mu gwiazdkę na GitHubie

</div>

<div align="center">
  <br/>
  <p><code>>_ sudo buy-me-a-coffee --theme=dark --force</code></p>
  <a href="https://www.buymeacoffee.com/danitxu" target="_blank">
    <img src="https://cdn.buymeacoffee.com/buttons/v2/default-black.png" alt="Buy Me A Coffee" style="height: 50px !important;width: 180px !important; box-shadow: 0px 3px 2px 0px rgba(190, 190, 190, 0.5) !important;-webkit-box-shadow: 0px 3px 2px 0px rgba(190, 190, 190, 0.5) !important;">
  </a>
  <br/>
</div>
