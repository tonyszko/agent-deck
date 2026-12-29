# Google AI in Agent Deck

Use 0.8.3 or later for Antigravity CLI. Version 0.8.2 could revert a completed turn to Working when a status line update arrived after Stop.

Use the Google account that owns your plan. Agent Deck keeps Antigravity and Gemini Web readings separate, including when you use the same account on both. An empty meter means that no supported current reading is available.

## Antigravity CLI

1. Install [Antigravity CLI](https://antigravity.google/docs/getting-started/?tab=cli) on each computer where you use it. Open a new terminal, run `agy login` and sign in with Google. No API key is required.
2. Start Agent Deck. From the extracted Windows folder run `.\agentdeck\agentdeck.exe install-hooks antigravity`. On Omarchy use `~/.local/bin/agentdeck install-hooks antigravity`. The Omarchy installer registers hooks automatically if it finds `agy` on PATH. If you installed the CLI later, run the command yourself.
3. Restart the CLI, review the hook commands and start a task. The first matching event registers the session. A short press tries to focus the local terminal. In a tabbed terminal it may focus the window only. Remote tiles show details.
4. To refresh plan usage without sending a prompt, run `.\agentdeck\agentdeck.exe refresh-antigravity` on Windows or `~/.local/bin/agentdeck refresh-antigravity` on Linux. Compare against `agy usage --json` or `/usage` in the CLI.

Agent Deck observes PreInvocation and Stop in the shared [hooks file](https://antigravity.google/docs/hooks/) at `~/.gemini/config/hooks.json`. The adapter checks CLI ancestry or the CLI transcript path. The [status line](https://antigravity.google/docs/cli/statusline/) in `~/.gemini/antigravity-cli/settings.json` reports state, tool confirmation, context and available limits. The adapter does not grant permissions. Review indicates a completed turn. An interrupted or unobserved turn can leave a stale key.

Existing custom status lines are preserved. Forward a copy of their JSON input to `agentdeck agentdeck-antigravity-usage` to report readings. Use `agentdeck uninstall-hooks antigravity` to remove Agent Deck entries. Keep configuration backups private.

## Gemini Web

Install or reload the [browser extension](../browser-extension/README.md) on Chrome or Edge. Grant access to gemini.google.com, connect the local token in extension options and reload existing chats. Use a saved conversation to test Working, Review and opening the conversation.

Quota detection is experimental. In a saved chat open **Settings → Usage limits**. The extension requires a supported English or Polish dialog with an explicit period, percentage, direction and reset. Ambiguous values are skipped. It does not read chat text or estimate context usage from messages. A change to the page layout can interrupt detection.

## Stream Deck and Tailscale

In [Usage Monitor](http://127.0.0.1:8765/#usage) choose **Stream Deck shortcuts** to assign the left and right meters. AGY means Antigravity CLI. Gemini means Gemini Web. Hold Settings for 650 ms to open usage from a multi-page deck. Press Switch to cycle providers.

Install 0.8.2 or newer on both peers. Set matching aliases per provider on both machines before the next reading. Agent Deck shares status, task labels, session digests and supported usage data. Local conversation URLs and sign-in data stay on the originating computer. Each provider supports one active quota account per device. Avoid mixing different Google accounts in the same extension profile.
