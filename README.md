# Agent Deck

Turn a 15-key Elgato Stream Deck into a live task monitor for Codex, Claude Code, Gemini Web, Antigravity CLI and other AI agents on Windows and Linux. See which session needs input, jump back to a local conversation, and clear finished work from the keys without losing it in the dashboard.

[Polska instrukcja](README.pl.md) · [Roadmap and test log (Polish)](ROADMAP.md) · [MIT license](LICENSE)

## Download the latest release

| Platform | Download | Get started |
| --- | --- | --- |
| Windows x64 | [Download ZIP](https://github.com/tonyszko/agent-deck/releases/latest/download/AgentDeck-Windows-x64.zip) | Extract the whole ZIP and run `.\agentdeck\agentdeck.exe serve` in PowerShell from the extracted folder. |
| Omarchy x86_64 | [Download installer](https://github.com/tonyszko/agent-deck/releases/latest/download/AgentDeck-Omarchy-x64.run) | Run `bash AgentDeck-Omarchy-x64.run windows-pc` as your desktop user. Replace `windows-pc` with the other computer’s Tailscale name. |

[Latest release and setup instructions](https://github.com/tonyszko/agent-deck/releases/latest) · [SHA-256 checksums](https://github.com/tonyszko/agent-deck/releases/latest/download/AgentDeck-SHA256SUMS.txt)

## Screenshots

| Dashboard and Stream Deck simulator | Usage Monitor |
| --- | --- |
| [![Simulated Stream Deck showing six tasks and their statuses](docs/screenshots/overview.jpg)](docs/screenshots/overview.jpg) | [![Codex and Claude Code limits, reset times and context usage by session](docs/screenshots/usage-monitor.jpg)](docs/screenshots/usage-monitor.jpg) |

Both screenshots use demo data. Click either image to see it at full size.

## What the keys do

| Action | Result |
| --- | --- |
| Tap a session | Return to a supported local conversation or window, or see its details. |
| Hold a Review key for 650 ms | Mark it reviewed. The next turn brings it back. |
| Tap Attention or Review | Filter the first ten keys. Tap the same filter again to show all active tasks. |
| Hold Settings | See account limits, reset times and context usage for each conversation. |

Idle, unknown and offline sessions stay in the dashboard. Keys never approve an agent's requests. The hardware target is the **Stream Deck Original V2** (5 × 3, USB 0FD9:006D). You can also run the dashboard without hardware.

## Run from source

Install Git, [uv](https://docs.astral.sh/uv/) and Node.js 24 with npm. From a terminal, run

~~~sh
git clone https://github.com/tonyszko/agent-deck.git
cd agent-deck
uv sync --frozen --python 3.12
npm --prefix dashboard ci
npm --prefix dashboard run build
uv run --frozen agentdeck serve --virtual
~~~

Open the [local dashboard](http://127.0.0.1:8765). Try Demo mode in Settings, then turn it off to see real sessions. For USB access, stop the virtual server and run `uv run --frozen agentdeck serve`. Close other software using the deck. Linux users may need the [USB rule](packaging/autostart/README.md).

## Connect agents

- **Codex Desktop** discovers existing and new conversations from local indexes and logs. These formats can change. Run `uv run agentdeck install-hooks codex` for additional approval and input signals.
- **Claude Code** uses `uv run agentdeck install-hooks claude` for session events and the status line for usage. An existing custom status line needs [manual integration](docs/usage.md). Restart the client and review the hooks after installation.
- **Antigravity CLI** supports Google sign-in, session events, tool approvals, context usage and Gemini quota windows. Follow the [Google AI setup guide](docs/google.md).
- **Gemini Web and ChatGPT Web** use the [Chrome or Edge extension](browser-extension/README.md). Reload the extension after updating. Gemini Web usage detection is experimental and needs an open Usage limits dialog.
- **Other tools** can publish events from a second terminal. Keep the same session ID across updates.

~~~sh
uv run agentdeck status build working --session web --task "Website"
uv run agentdeck status build review --session web --task "Website"
~~~

Window switching depends on the client and desktop. Codex on Windows supports direct conversation links. Hyprland uses hyprctl. A terminal may only expose the containing window.

## Share a deck across computers

Run Agent Deck on both computers under the same Tailscale user. Check `uv run agentdeck devices`, then run `uv run agentdeck pair linux-pc` on Windows and `uv run agentdeck pair windows-pc` on Linux. Substitute the actual peer names. Leave both servers running and connect USB to either computer. Remote keys show details without controlling the other desktop.

In [Usage Monitor](http://127.0.0.1:8765/#usage), give the same provider account the same alias on both machines. The newest reading wins for each five-hour or weekly limit. Context usage stays separate per conversation. Codex context is an estimate based on token counts. Claude Code reports its own percentage. Readings update as agents report activity.

## Privacy

Agent Deck stores its token, configuration and SQLite database in `~/.agentdeck`. Keep the dashboard on localhost (port 8765) and use a trusted single-user computer. Pairing shares task labels, status, timestamps, hashed session identifiers, account aliases and current usage with trusted peers over Tailscale (TCP 8766). Keep secrets out of task labels and URLs. Usage history stays local.

## Test and package

~~~sh
uv run --frozen pytest -q
node --test browser-extension/extension.test.cjs
uv run --frozen python packaging/build.py
~~~

Build the dashboard first. Stop any running copy in the output directory before packaging. Build separately on each target OS and keep the generated _internal directory beside the executable. Linux builds require binutils. Run `bash packaging/release-linux.sh` after packaging to produce the Linux archive and Omarchy installer. Run the installer as the desktop user with the Tailscale peer name, for example `bash AgentDeck-Omarchy-x64.run windows-pc`.

## Publish a release

Push one stable version tag of the form `vMAJOR.MINOR.PATCH` on the commit you want to ship. For example, after updating the project version and committing the changes, run

~~~sh
git tag -a v0.8.3 -m "Agent Deck v0.8.3"
git push origin v0.8.3
~~~

GitHub Actions tests both packages and publishes a release with generated notes, screenshots and checksums. The highest stable version keeps the latest download links. Existing releases are left intact. Branch builds, pull requests and manual runs only produce test artifacts. Use the **release-bundle** artifact to inspect a build before tagging it.
