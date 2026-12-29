#!/usr/bin/env bash
# Run as the desktop user from a locally unpacked Agent Deck release.
set -euo pipefail
cd "$(dirname "$(realpath "$0")")"
[[ -d agentdeck ]] || cd ..
peer=${1:?Usage: bash install-omarchy.sh TAILSCALE_PEER}
[[ $EUID -ne 0 ]] || { echo 'Run as the desktop user, without sudo.' >&2; exit 1; }
[[ $(uname -m) == x86_64 ]] || { echo 'Requires Linux x86_64.' >&2; exit 1; }
command -v tailscale >/dev/null || { echo 'Install Tailscale and sign in first.' >&2; exit 1; }
command -v systemctl >/dev/null
systemctl --user show-environment >/dev/null
base="$HOME/.local/share/agentdeck"
mkdir -p "$base" "$HOME/.local/bin"
release=$(mktemp -d "$base/release-XXXXXX")
cp -a agentdeck/. "$release/"
exe="$release/agentdeck"
chmod +x "$exe"
"$exe" pair "$peer"
link="$HOME/.local/bin/agentdeck"
if [[ -e "$link" && ! -L "$link" ]]; then
    echo "Keeping existing binary at $link. Installed CLI at $exe."
else
    ln -sfnT "$exe" "$link"
fi
bash packaging/autostart/omarchy.sh "$exe"
if command -v codex >/dev/null; then "$exe" install-hooks codex; fi
if command -v claude >/dev/null; then "$exe" install-hooks claude; fi
if command -v agy >/dev/null; then "$exe" install-hooks antigravity; fi
rule=70-agentdeck-streamdeck.rules
if ! cmp -s "packaging/autostart/$rule" "/etc/udev/rules.d/$rule"; then
    if [[ -t 0 ]] && read -r -p 'Install the USB permission rule for Elgato 0FD9:006D using sudo? [y/N] ' choice && [[ $choice == [yY] ]]; then
        sudo install -m 0644 "packaging/autostart/$rule" "/etc/udev/rules.d/$rule"
        sudo udevadm control --reload-rules
        echo 'Reconnect the Stream Deck.'
    else
        echo 'USB rule skipped. See packaging/autostart/README.md if the deck cannot connect.'
    fi
fi
echo 'Open http://127.0.0.1:8765 and check the Tailscale indicator.'
