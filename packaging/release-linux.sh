#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
dest=dist/linux
test -x "$dest/agentdeck/agentdeck"
mkdir -p "$dest/packaging"
cp -r docs browser-extension README.md README.pl.md LICENSE ROADMAP.md packaging/install-omarchy.sh "$dest/"
cp -r packaging/autostart "$dest/packaging/"
tar -czf dist/AgentDeck-Linux-x64.tar.gz -C "$dest" .
checksum=$(sha256sum dist/AgentDeck-Linux-x64.tar.gz | cut -d' ' -f1)
sed -e "s/__SHA__/$checksum/" -e '/^__AGENT_DECK_ARCHIVE__$/q' packaging/omarchy-run.sh > dist/AgentDeck-Omarchy-x64.run
cat dist/AgentDeck-Linux-x64.tar.gz >> dist/AgentDeck-Omarchy-x64.run
chmod +x dist/AgentDeck-Omarchy-x64.run
