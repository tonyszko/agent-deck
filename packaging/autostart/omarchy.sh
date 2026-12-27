#!/usr/bin/env bash
set -euo pipefail

unit=agentdeck.service
unit_dir="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
unit_path="$unit_dir/$unit"

if [[ $# -eq 1 && $1 == --remove ]]; then
    if [[ -f $unit_path ]]; then
        systemctl --user disable --now "$unit"
        rm -- "$unit_path"
        systemctl --user daemon-reload
        echo "Removed $unit_path"
    fi
    exit 0
fi

if [[ $# -ne 1 ]]; then
    echo "Usage: bash $0 /path/to/agentdeck or bash $0 --remove" >&2
    exit 2
fi

executable=$(realpath -e -- "$1")
if [[ ! -f $executable || ! -x $executable || $executable == *$'\n'* || $executable == *$'\r'* ]]; then
    echo "Supply the path to an executable Agent Deck binary." >&2
    exit 2
fi

# Quote the binary path for systemd and keep literal percent signs.
escaped=${executable//\\/\\\\}
escaped=${escaped//\"/\\\"}
escaped=${escaped//%/%%}

mkdir -p -- "$unit_dir"
unit_new=$(mktemp "$unit_dir/.agentdeck.XXXXXX")
trap 'rm -f -- "$unit_new"' EXIT
cat > "$unit_new" <<EOF
[Unit]
Description=Agent Deck local service

[Service]
ExecStart=:"$escaped" serve
Restart=on-failure
RestartSec=2

[Install]
WantedBy=default.target
EOF
chmod 0644 "$unit_new"
mv -f -- "$unit_new" "$unit_path"

systemctl --user daemon-reload
systemctl --user enable "$unit"
systemctl --user restart "$unit"
echo "Started Agent Deck and enabled it at user login. $unit_path"
