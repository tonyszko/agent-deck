# Agent hooks

For Antigravity CLI see [Google AI setup](google.md).

## Codex and Claude Code

Since 0.8 Claude installation also adds an Agent Deck statusLine if the setting is free. Existing custom commands are preserved. The status line sends numeric usage metadata to the local /api/usage endpoint. See [Usage Monitor](usage.md).

Start Agent Deck once to create its local token. From the installed environment, run the command for each CLI you use.

```powershell
agentdeck install-hooks codex
agentdeck install-hooks claude
```

Restart the CLI. In Codex, open `/hooks` and review and trust the Agent Deck commands before they can run. In Claude Code, use `/hooks` to check registration. Local policy can restrict hooks. See the [Codex hook guide](https://learn.chatgpt.com/docs/hooks) and [Claude Code hook reference](https://code.claude.com/docs/en/hooks).

Install merges entries into `~/.codex/hooks.json` or `~/.claude/settings.json`. It respects `CODEX_HOME` and `CLAUDE_CONFIG_DIR`. Each change to an existing file saves a sibling `*.agentdeck-*.bak` copy. Keep backups private because they contain the original settings. Run install again if you move the executable or virtual environment.

Submit a prompt and check the deck for **working**, then **review** when the turn ends. Permission requests show **approval**. Answer them in the CLI. The hooks never grant or deny permission. Status reflects the last observed event, so an abrupt exit or a missed event may leave it stale.

Only the agent name, session ID, working directory basename, status and available agent PID go to `http://127.0.0.1:8765/api/events`. The receiver reads the bearer token from `~/.agentdeck/token` or `AGENTDECK_HOME/token`. It discards prompts, tool data and replies. If the deck is unavailable it exits silently.

To remove the integration, run the corresponding command and restart the CLI.

```powershell
agentdeck uninstall-hooks codex
agentdeck uninstall-hooks claude
```
