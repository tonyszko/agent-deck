# Agent Deck Multi-Device

Od wersji 0.8 oba urządzenia mogą również wymieniać bieżące limity, aliasy kont i procent zajęcia kontekstu. Zobacz [Usage Monitor](usage.md). Połączenie z wersją 0.7 zachowuje wymianę sesji bez liczników.

Na każdym komputerze działają Agent Deck i Tailscale. Podłącz Stream Deck do wybranego urządzenia. Odłączenie USB nie zatrzymuje synchronizacji. Aby widzieć bieżące zadania drugiej maszyny, pozostaw na niej uruchomiony serwer i sesję użytkownika. Nie uruchamiaj go z opcją `--virtual`, jeśli planujesz później podłączyć sprzęt.

## Windows i Omarchy

Na linux-pc najprościej uruchomić pojedynczy instalator `bash AgentDeck-Omarchy-x64.run windows-pc` ze zwykłego konta w terminalu pulpitu. Pakiet zawiera aplikację i sam wykonuje krok 3 dla windows-pc. Zastąp przykładowe nazwy windows-pc i linux-pc nazwami swoich urządzeń w Tailscale. Jeśli terminal zapyta o regułę USB, odpowiedź `y` pozwoli zainstalować ją przez sudo.

1. Obie maszyny muszą należeć do tego samego użytkownika Tailscale. Sprawdź listę za pomocą `agentdeck devices`. Nazwa hosta służy wyłącznie do wyboru. Program zapisuje trwały identyfikator w ~/.agentdeck/peers.json.
2. W katalogu programu na Windows wykonaj `.\agentdeck.exe pair linux-pc`, a jeśli program nie działa, uruchom `.\agentdeck.exe serve`.
3. Na Omarchy x86_64 rozpakuj pakiet i uruchom jako użytkownik pulpitu `bash install-omarchy.sh windows-pc`. Skrypt instaluje aplikację w ~/.local/share/agentdeck, paruje ją z Windows, włącza usługę użytkownika systemd i rejestruje obserwatory zainstalowanych CLI Codex i Claude. Reguła USB wymaga zgody użytkownika i sudo. Po instalacji reguły podłącz ponownie urządzenie. W Codex sprawdź zaufanie w /hooks.
4. Odśwież panel pod adresem http://127.0.0.1:8765 na każdym komputerze. Connected potwierdza rzeczywistą wymianę danych. Waiting oznacza brak odpowiedzi. Sprawdź działanie usługi przez `systemctl --user status agentdeck` i `journalctl --user -u agentdeck -n 30`. W przypadku problemów zweryfikuj reguły tailnetu i lokalnej zapory dla TCP 8766 między parą urządzeń. Wystarczy nawiązanie połączenia w jednym kierunku. Nie udostępniaj portów publicznie.
5. Przy instalacji ręcznej uruchom `agentdeck pair windows-pc` na Linuxie, następnie `agentdeck serve`. Aby wyłączyć parowanie, wykonaj `agentdeck unpair NAZWA` po obu stronach. Dodatkowe komputery należy parować bezpośrednio z każdym odbiorcą. Urządzenia nie przekazują dalej cudzych sesji.

## Zakres synchronizacji

- Port 8765 obsługuje wyłącznie lokalny panel i integracje. Oddzielny port 8766 nasłuchuje na IPv4 Tailscale po skonfigurowaniu pary. Aplikacja używa [Tailscale CLI](https://tailscale.com/docs/reference/tailscale-cli) do sprawdzania właściciela, adresu i tożsamości węzła przez status i whois. Granicą zaufania jest sparowany komputer. Nie używaj na współdzielonych maszynach z niezaufanymi użytkownikami.
- Aplikacja wysyła nazwę agenta, etykietę zadania, stan, czas i skrót identyfikatora oraz potwierdzenia przeglądu. Etykieta może zawierać nazwę projektu. Treści rozmów, PID, lokalne tokeny, linki i historia nie są przekazywane. Wyłączony agent nie wysyła sesji. Tryb demonstracyjny nie jest publikowany.
- Synchronizacja odbywa się co kilka sekund. Po około 15 sekundach bez odpowiedzi zadania znikają z klawiszy i mają status Offline w panelu. Kopie zdalne są przechowywane w pamięci. Przegląd jest trwały po odebraniu potwierdzenia na komputerze źródłowym.
- Krótki klik lokalnej sesji zachowuje dotychczasowe działanie. Klik zdalnej otwiera jej szczegóły w lokalnym panelu. Protokół nie uruchamia zdalnych poleceń ani pulpitu. Przytrzymanie Review oznacza przejrzenie konkretnej wersji zadania na obu komputerach. Dismiss ukrywa zdalną sesję lokalnie do kolejnego zdarzenia lub restartu.
- Własne integracje i rozszerzenie ChatGPT instaluj na komputerze, na którym powstają zadania. Ustawienia, jasność i układ klawiszy pozostają lokalne.
