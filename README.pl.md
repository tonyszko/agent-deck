# Agent Deck

Lokalny monitor sesji na Stream Deck Original V2 (USB 0FD9:006D, 5 × 3). Pakiety zawierają interpreter i panel. Zachowaj katalog _internal obok programu.

## Pobierz najnowsze wydanie

[Windows x64 ZIP](https://github.com/tonyszko/agent-deck/releases/latest/download/AgentDeck-Windows-x64.zip) · [Instalator Omarchy x86_64](https://github.com/tonyszko/agent-deck/releases/latest/download/AgentDeck-Omarchy-x64.run) · [Sumy SHA-256](https://github.com/tonyszko/agent-deck/releases/latest/download/AgentDeck-SHA256SUMS.txt)

## Uruchomienie

Wersja 0.8 dodaje [Usage Monitor](docs/usage.md). Na pojedynczej stronie sesji skrajne klawisze dolnego rzędu otwierają limity Codexa i Claude Code. Przy wielu stronach przytrzymaj Settings przez 650 ms. [Otwórz limity w panelu](http://127.0.0.1:8765/#usage).

Wersja 0.7 obsługuje [Multi-Device przez Tailscale](docs/multi-device.md). Uruchom Agent Deck na każdym komputerze i sparuj je wzajemnie. Na Windows użyj `.\agentdeck.exe pair linux-pc`, na Omarchy `agentdeck pair windows-pc`. Połączenie jest niezależne od miejsca podłączenia USB.

Windows z katalogu projektu

```powershell
.\dist\windows\agentdeck\agentdeck.exe serve
```

Linux x86_64 po rozpakowaniu archiwum

```bash
./agentdeck/agentdeck serve
```

Otwórz [panel](http://127.0.0.1:8765). Uruchamiaj tylko jeden serwer na danym komputerze. Zamknij oficjalne oprogramowanie Elgato, jeśli blokuje urządzenie. Opcja `serve --virtual` wyłącza USB. Aby zakończyć pracę, użyj Ctrl+C w konsoli lub zakończ właściwy proces agentdeck.exe w Menedżerze zadań, jeśli działa w tle. [Autostart i dostęp do USB na Omarchy](packaging/autostart/README.md).

## Automatyczne wykrywanie Codex Desktop

Od wersji 0.6 Agent Deck sam wykrywa lokalne rozmowy przy starcie i sprawdza zmiany co dwie sekundy. W Settings można wyłączyć Codex. Źródłem jest lokalny katalog CODEX_HOME (domyślnie ~/.codex). Agent Deck otwiera indeks state_*.sqlite tylko do odczytu. W razie braku indeksu sprawdza nagłówki plików sessions/rollout-*.jsonl również w podkatalogach. Format jest wewnętrzny i może się zmienić w kolejnych wersjach Codexa.

Lista zawiera niearchiwalne rozmowy Desktop i starsze wpisy vscode bez oznaczenia klienta. Takie starsze wpisy mogą należeć również do edytora. Podagenci są pomijani. Klawisz pokazuje projekt i końcówkę identyfikatora. Nazwy rozmów i wiadomości nie są kopiowane. Bez zdarzeń w dzienniku widoczny jest Unknown. Po godzinie bez zapisu w dzienniku niepotwierdzony stan pracy lub oczekiwania również zmienia się na Unknown. Review oznacza zakończoną turę, także historyczną. Dismiss ukrywa rozmowę do następnego zdarzenia. Nowa aktywna sesja z dalszej strony może zamienić się miejscami ze starszą nieaktywną sesją na pierwszej stronie.

Podstawowe wykrywanie Desktop działa bez instalowania hooks. Dodatkowe zdarzenia z hooks pomagają wykryć oczekiwanie na zgodę lub odpowiedź. Rozmowy dostępne wyłącznie w chmurze nie są odpytywane.

## Google AI Pro

[Instrukcja Google](docs/google.md) obejmuje Antigravity CLI i Gemini Web. Po zalogowaniu przez `agy login` zainstaluj `agentdeck install-hooks antigravity` i uruchom ponownie CLI. Polecenie `agentdeck refresh-antigravity` pobiera aktualne limity. W Chrome lub Edge odśwież rozszerzenie i zezwól na dostęp do Gemini. Eksperymentalny odczyt limitów w przeglądarce wymaga otwarcia okna limitów w zapisanej rozmowie.

W Usage Monitor → Stream Deck shortcuts wybierz dwa liczniki. Wprowadź taki sam alias na obu komputerach, jeśli używasz tego samego konta. Limity Gemini Web i Antigravity pozostają osobne.

## Podłączenie agentów

1. Uruchom polecenia z katalogu programu. Na Windows dodaj prefiks `.\` i rozszerzenie `.exe`, na Linuxie użyj `./agentdeck`.
2. `agentdeck install-hooks codex` i `agentdeck install-hooks claude` dodają lokalne obserwatory. Po przeniesieniu programu ponów instalację. Uruchom ponownie aplikacje i sprawdź wpisy w `/hooks`. W Codex zatwierdź zaufanie do wpisów Agent Deck po ich sprawdzeniu. Szczegóły i usuwanie opisuje [instrukcja integracji](docs/hooks.md).
3. [Rozszerzenie ChatGPT Web i Gemini Web](browser-extension/README.md) wymaga ręcznego włączenia w Chrome lub Edge. Rozpoznaje generowanie na podstawie kontrolek rozmowy. Nie monitoruje aplikacji ChatGPT Desktop.
4. W Settings dodaj ID i nazwę własnego agenta, a następnie wysyłaj zdarzenia. Pierwsze zdarzenie z nowym ID również rejestruje agenta.

```powershell
.\agentdeck.exe status build working --session web --task "Website" --pid $PID
.\agentdeck.exe status build approval --session web --task "Website"
.\agentdeck.exe status build review --session web --task "Website"
```

Zamiast PID można podać adres HTTPS po `--url`. Można też wysłać POST do `http://127.0.0.1:8765/api/events` z nagłówkami Content-Type application/json i Authorization Bearer TOKEN.

```json
{"agent":"build","id":"web","title":"Website","status":"working","detail":"Running tests"}
```

Statusy to working, input, approval, review, error, idle, unknown i offline. Review oznacza zakończenie tury. Agent może w ostatniej wiadomości zadać pytanie, którego nie wykrywa zdarzenie. Aplikacja nie analizuje tekstu rozmów. Po awarii procesu ostatni stan może być nieaktualny.

## Obsługa

- Klawisze 1–10 pokazują wyłącznie zadania w toku (Working), wymagające reakcji (Input, Approval, Error) i zakończone do przejrzenia (Review). Pozostałe sesje (Unknown, Idle, Offline) są dostępne w panelu Sessions. Zmiana statusu automatycznie aktualizuje widok. Przeciągnięcie w panelu zmienia pozycję na bieżącej stronie.
- Krótkie naciśnięcie otwiera HTTPS lub wątek Codex na Windows, ewentualnie aktywuje okno powiązane z PID albo pokazuje szczegóły. Hyprland wymaga polecenia hyprctl. Terminal z wieloma kartami może aktywować tylko okno. Przeglądarka może otworzyć kolejną kartę.
- Przytrzymaj klawisz zadania Review przez co najmniej 650 ms i zwolnij. Zadanie znika z urządzenia i zostaje w Sessions jako Reviewed. Kolejna tura przywraca je na urządzenie. Po przejrzeniu ostatniego zadania filtr Review wyłącza się automatycznie. Przytrzymanie innego zadania otwiera szczegóły. Dismiss usuwa wpis z widoku. Klawisze nigdy nie zatwierdzają operacji.
- Dolny rząd zmienia strony, filtruje sesje wymagające reakcji i zakończone oraz otwiera ustawienia. Ponowne naciśnięcie filtra przywraca wszystkie sesje.
- Demo mode pokazuje przykłady na urządzeniu i w panelu. Wyłącz go, aby wrócić do rzeczywistych sesji.

## Dane lokalne

Katalog `~/.agentdeck` zawiera token, config.yaml i deck.sqlite. Można go zmienić przez AGENTDECK_HOME dla serwera oraz klientów. Chroń token i nie publikuj plików profilu. Panel jest przeznaczony dla zaufanego komputera jednego użytkownika. Lokalny klient może naśladować przeglądarkę przy pobieraniu tokenu. Nie udostępniaj portu 8765 przez proxy lub tunel. Historia zawiera do 100 zmian statusu. Baza zapisuje również metadane sesji i adresy URL, dlatego unikaj sekretów w etykietach i linkach. Przenoś ustawienia przez eksport JSON. Sesje, tokeny i PID pozostają lokalne.

## Development

```sh
uv sync --frozen --python 3.12
npm --prefix dashboard ci
npm --prefix dashboard run build
uv run pytest -q
node --test browser-extension/extension.test.cjs
uv run agentdeck serve --virtual
```

Zatrzymaj aplikację z katalogu docelowego przed ponownym budowaniem. Polecenie `uv run python packaging/build.py` odtwarza katalog pakietu na bieżącym systemie. Linux wymaga binutils. Zbuduj każdy system oddzielnie. Workflow w .github/workflows/build.yml wykonuje oba warianty. Panel korzysta z odpytywania co sekundę. Dla niezależnych klientów dostępny jest również WebSocket /api/live z tokenem w pierwszej wiadomości i lokalnym Origin.
