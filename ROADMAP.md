# Agent Deck 0.8.1

Wydanie 0.8.1 automatyzuje publikację pakietów Windows i Omarchy z tagów Git. Pakiet linuksowy korzysta z systemowej biblioteki libgcc, aby uniknąć konfliktu z wersją glibc na starszych systemach.

Usage Monitor pokazuje pozostałe limity i okno kontekstowe. [Instrukcja i zasady synchronizacji](docs/usage.md).

- [x] Potwierdzono wymianę limitów Claude Code i kontekstu przez Tailscale na Windows i Omarchy oraz wybór nowszego odczytu po ustawieniu wspólnego aliasu.

Wersja 0.7.0 dodaje dwukierunkową wymianę sesji i potwierdzeń Reviewed przez Tailscale oraz instalator Omarchy x86_64.

Wersja 0.6.0 dodaje automatyczne wykrywanie i śledzenie lokalnych rozmów Codex Desktop po starcie i w trakcie pracy.

Działa lokalny serwer, SQLite, CLI, USB 0FD9:006D, symulator, panel, adaptery zdarzeń, obsługa okien oraz pakiety Windows i Linux x86_64.

## Wyniki z 27 grudnia 2026

### Działające urządzenia

- [x] windows-pc wykrył Stream Deck. Identyfikatory wszystkich 12 lokalnych rozmów Codex zgadzały się z indeksem. W czasie kontroli pierwszemu klawiszowi odpowiadała bieżąca sesja Working, drugiemu sesja Claude Code z linux-pc w stanie Review. Stan odczytano z API urządzenia, bez oglądania wyświetlacza.
- [x] Tailscale i Agent Deck potwierdziły wymianę w obu kierunkach. linux-pc przyjął 12 wpisów z Windows i zwrócił jeden wpis Claude. Identyfikator zdalnej sesji zgadzał się z wpisem na windows-pc. Panel pozostał na 127.0.0.1:8765, synchronizacja na adresie Tailscale na porcie 8766.
- [x] Sprawdzono rejestrację hooks obu narzędzi na Windows. W historii Agent Deck występowały Working i Review, brakowało rzeczywistego Approval.
- [x] Wcześniejszy test użytkownika potwierdził powrót do właściwej rozmowy Codex po krótkim kliknięciu na Windows.

### Testy automatyczne i symulacje

- [x] Windows — 36 testów pytest zaliczonych, Ruff bez uwag. Ubuntu w WSL — 35 zaliczonych, pominięto test powłoki Windows. Na obu platformach Starlette ostrzega o przyszłym wycofaniu obsługi httpx w TestClient.
- [x] W tymczasowym profilu WSL uruchomiono polecenia zainstalowanych hooks z symulowanymi zdarzeniami dla dwóch sesji Codex i jednej Claude. Jednocześnie uzyskano Working, Approval i Review. Po PostToolUse sesja wróciła z Approval do Working. Po Stop i restarcie pakietu wszystkie trzy zachowały Review.
- [x] Pakiet Linux wykrył istniejącą i nową sesję z testowych dzienników oraz rozpoznał zakończenie i przerwanie. Instalator Omarchy przeszedł próbę z zastępczymi poleceniami Tailscale i systemctl, bez instalowania reguły USB.
- [x] Symulacje objęły ponowne połączenie USB, krótkie i długie naciśnięcie, Reviewed po restarcie oraz wywołanie hyprctl dla właściwego okna. Trzy testy rozszerzenia ChatGPT przeszły na symulowanej stronie.

## Testy pozostałe przed wydaniem 1.0

- [ ] Po ponownym uruchomieniu klientów i weryfikacji zaufania do hooks porównaj ekrany dwóch równoczesnych rozmów Codex oraz jednej Claude Code z klawiszami. Potwierdź rzeczywiste Approval → Working → Review.
- [ ] Przytrzymaj fizyczny klawisz Review przez co najmniej 650 ms. Sprawdź zniknięcie z urządzenia i Reviewed w obu panelach. Nowa tura powinna przywrócić klawisz.
- [ ] Przepnij fizyczny Stream Deck z windows-pc (Windows) do linux-pc (Omarchy) i z powrotem.
  1. Pozostaw Agent Deck i Tailscale uruchomione na obu komputerach. Przygotuj na każdym po jednym zadaniu widocznym na klawiszach.
  2. Przepnij kabel USB do linux-pc. Sprawdź, czy urządzenie automatycznie wyświetla zadania z obu komputerów z właściwymi nazwami źródeł i statusami.
  3. Zmień status zadania na windows-pc i sprawdź, czy klawisz na urządzeniu podłączonym do linux-pc się aktualizuje.
  4. Przepnij urządzenie z powrotem do windows-pc i powtórz sprawdzenie, zmieniając status na linux-pc.

  Test jest zaliczony, gdy po obu przepięciach klawisze pokazują aktualne zadania z obu komputerów bez restartu aplikacji ani ponownego parowania.
- [ ] Sprawdź przełączanie okien pod Hyprlandem na linux-pc. Środowisko testowe WSL nie ma hyprctl, a protokół Multi-Device nie steruje zdalnym pulpitem.
- [ ] W Chrome i Edge z rozszerzeniem potwierdź Working podczas generowania i Review po odpowiedzi w aktualnym interfejsie ChatGPT. W tej próbie brakowało dostępu do kart obu przeglądarek.
- [ ] Zweryfikuj sygnały pojedynczej rozmowy ChatGPT Desktop. Na windows-pc proces ChatGPT.exe pochodzi z pakietu OpenAI.Codex. Sama nazwa procesu nie pozwala ustalić stanu rozmowy. W bieżącej sesji Codex wykryto lokalne zdarzenia token_count z użyciem limitów 5 h i 7 dni oraz czasami resetu.

## Prace rozwojowe

- Rozszerz obsługę terminali o konkretne karty i tmux. Dodaj powiadomienia, konfigurowalne kolory oraz adaptery Gemini CLI i OpenCode.
