#!/usr/bin/env bash
set -euo pipefail
[[ $EUID -ne 0 ]] || { echo "Run without sudo."; exit 1; }
umask 077
mkdir -p "$HOME/.cache"
stage=$(mktemp -d "$HOME/.cache/agentdeck-setup.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
start=$(awk '/^__AGENT_DECK_ARCHIVE__$/{print NR+1; exit}' "$0")
tail -n +"$start" "$0" > "$stage/setup.tar.gz"
echo "__SHA__  $stage/setup.tar.gz" | sha256sum --check -
tar -xzf "$stage/setup.tar.gz" -C "$stage" --no-same-owner
bash "$stage/install-omarchy.sh" "$@"
exit 0
__AGENT_DECK_ARCHIVE__
