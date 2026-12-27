# Optional autostart

Keep the packaged Agent Deck binary at a stable path so your login entry can find it.

## Windows

From the repository root, run PowerShell as your regular user.

```powershell
.\packaging\autostart\windows.ps1 'C:\Tools\Agent Deck\agentdeck.exe'
```

The shortcut starts `agentdeck.exe serve` minimized at the next sign-in. Remove the shortcut with `.\packaging\autostart\windows.ps1 -Remove`. If Agent Deck is already running, close its console to stop it.

## Omarchy

From the repository root, run the installer as your regular user.

```bash
bash packaging/autostart/omarchy.sh "$HOME/.local/bin/agentdeck"
```

The user service starts immediately and at later logins. Check it with `systemctl --user status agentdeck.service` or read its logs with `journalctl --user -u agentdeck.service`. Run `bash packaging/autostart/omarchy.sh --remove` to stop and remove the user service.

For USB access on Linux, install the rule for the Stream Deck Original V2 (`0fd9:006d`) and reconnect the deck.

```bash
sudo install -m 0644 packaging/autostart/70-agentdeck-streamdeck.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules
```

To undo the USB rule, remove `/etc/udev/rules.d/70-agentdeck-streamdeck.rules`, reload the rules, and reconnect the deck.
