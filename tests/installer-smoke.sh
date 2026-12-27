#!/usr/bin/env bash
# Test the real Linux binary with fake Tailscale inventory and no system services.
set -euo pipefail
export HOME=$(mktemp -d)
trap 'rm -rf -- "$HOME"' EXIT
mkdir "$HOME/bin"
export PATH="$HOME/bin:/usr/bin:/bin"
unset XDG_CONFIG_HOME AGENTDECK_HOME CODEX_HOME CLAUDE_CONFIG_DIR
cat > "$HOME/bin/tailscale" <<'EOF'
#!/bin/bash
echo '{"BackendState":"Running","Self":{"ID":"local","HostName":"linux-pc","TailscaleIPs":["100.70.0.1"],"UserID":1},"Peer":{"pc":{"ID":"win","HostName":"windows-pc","TailscaleIPs":["100.70.0.2"],"UserID":1}}}'
EOF
cat > "$HOME/bin/systemctl" <<'EOF'
#!/bin/bash
echo "$*" >> "$HOME/mock-service.log"
EOF
chmod +x "$HOME/bin/"*
bash dist/AgentDeck-Omarchy-x64.run windows-pc </dev/null
"$HOME/.local/bin/agentdeck" devices | grep -Fx 'windows-pc paired'
grep -F 'restart agentdeck.service' "$HOME/mock-service.log"
grep -F '/agentdeck" serve' "$HOME/.config/systemd/user/agentdeck.service"
