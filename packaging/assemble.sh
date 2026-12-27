#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
cp docs/screenshots/{overview,usage-monitor}.jpg release/
cd release
unzip -tq AgentDeck-Windows-x64.zip
test -s AgentDeck-Omarchy-x64.run
sha256sum AgentDeck-Windows-x64.zip AgentDeck-Omarchy-x64.run overview.jpg usage-monitor.jpg > AgentDeck-SHA256SUMS.txt
sha256sum --check AgentDeck-SHA256SUMS.txt
base="https://github.com/${GITHUB_REPOSITORY}/releases/download/${GITHUB_REF_NAME}"
cat > notes.md <<EOF
## Downloads

- [Windows x64 ZIP]($base/AgentDeck-Windows-x64.zip) — extract the whole archive and run \`.\\agentdeck\\agentdeck.exe serve\` in PowerShell.
- [Omarchy x86_64 installer]($base/AgentDeck-Omarchy-x64.run) — run \`bash AgentDeck-Omarchy-x64.run windows-pc\` as your desktop user. Replace windows-pc with the paired Tailscale computer name.
- [SHA-256 checksums]($base/AgentDeck-SHA256SUMS.txt)

[Setup and pairing](https://github.com/${GITHUB_REPOSITORY}/tree/${GITHUB_REF_NAME}#share-a-deck-across-computers) · [Dashboard]($base/overview.jpg) · [Usage Monitor]($base/usage-monitor.jpg)
EOF
