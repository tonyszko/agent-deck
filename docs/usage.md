# Usage Monitor · 0.8

[Panel Usage](http://127.0.0.1:8765/#usage) pokazuje pozostały limit konta oraz zajętość kontekstu każdej rozmowy. To różne miary. Wartości są ostatnimi odczytami dostawcy. Nie pozwalają wyliczyć stałej liczby pozostałych wiadomości.

## Google AI Pro od wersji 0.8.2

[Antigravity CLI i Gemini Web](google.md) mają osobne odczyty, nawet przy identycznym aliasie. Oba urządzenia muszą obsługiwać 0.8.2, aby przekazywać pomiary Google. Z wersją 0.8.1 nadal działają sesje i liczniki Claude oraz Codex. Brak danych oznacza brak wiarygodnego pomiaru. W Gemini Web nie wyliczamy zajętości kontekstu.

## Stream Deck

- Jeśli zadania mieszczą się na jednej stronie, skrajne klawisze dolnego rzędu otwierają wybrane liczniki (domyślnie Codex i Claude Code). Wybór zmienisz w Usage Monitor → Stream Deck shortcuts. Switch przełącza między czterema dostawcami. Skrót pokazuje najmniejszy dostępny procent z okien 5 h i 7 dni oraz godzinę lub datę resetu. W widoku wielostronicowym zostają strzałki. Przytrzymanie Settings przez 650 ms otwiera monitor.
- Góra pokazuje pozostałe procenty i odliczanie dla obu okresów, czasy resetu w lokalnej strefie i przycisk zmiany konta. Brak danych lub miniony reset daje kreskę do kolejnego odczytu. Progi ostrzeżeń to 25% (żółty), 10% (pomarańczowy) i 5% (pulsujący czerwony).
- Środkowy rząd pokazuje procent zajętego kontekstu sesji wybranego dostawcy od najnowszego pomiaru. Kolor ostrzega o pozostałym miejscu. Pełne etykiety, źródła i daty odczytu są w panelu. Na dole są powrót, następne konteksty, zmiana dostawcy, panel i ponowny odczyt lokalnych dzienników Codexa lub ustawienia dla innych dostawców. Odświeżenie nie wysyła zapytania do modelu.
- Wykres i lista pokazują historię lokalną. Zapisywane jest do 250 odczytów na okres i alias. Panel pobiera do 1000 ostatnich próbek łącznie. Historia nie jest rozsyłana.

## Źródła

Codex korzysta z lokalnych zdarzeń token_count. Wykorzystanie kontekstu to szacunek na podstawie last_token_usage.total_tokens i model_context_window. Po kompakcji może się zmniejszyć. Liczniki dotyczą puli codex. Nie doliczamy osobnego limitu dla ChatGPT.

Claude Code przekazuje dane przez [statusLine](https://code.claude.com/docs/en/statusline). Po aktualizacji uruchom ponownie Claude Code. Limit zależy od planu i może pojawić się dopiero po odpowiedzi. Pole context_window.used_percentage może być dostępne także bez limitów. Instalacja przez agentdeck install-hooks claude zachowuje istniejący niestandardowy statusLine. W takim przypadku można przekazać kopię JSON wejściowego do polecenia agentdeck agentdeck-claude-usage we własnym skrypcie i zignorować jego standardowe wyjście.

## Tailscale

Oba komputery wymagają wersji 0.8. Na linux-pc uruchom jako użytkownik pulpitu `bash AgentDeck-Omarchy-x64.run windows-pc`. Po aktualizacji sprawdź komunikat Usage sync connected w panelu Usage. Wersja 0.7 nadal wymienia sesje. Wymiana nie zawiera treści rozmów ani danych logowania. Liczniki, znaczniki czasu, rozmiar i procent kontekstu, skrót ID sesji oraz opcjonalny alias są dostępne sparowanemu urządzeniu.

Domyślnie limity są osobne dla każdego komputera. Dla tego samego konta wpisz w Usage → Account aliases identyczny pseudonim (np. personal) na obu komputerach. Dla różnych kont użyj różnych nazw. Nazwa dotyczy jednego aktywnego konta dostawcy na komputerze. Po zmianie konta zmień alias, zanim zaczniesz pracę. Następny pomiar zasili wskazany profil. Wspólny widok wybiera nowszy pomiar dla każdego okresu, bez sumowania. Nie używaj adresu e-mail ani klucza API jako aliasu.
