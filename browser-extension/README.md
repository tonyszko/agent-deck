# ChatGPT Web and Gemini Web for Agent Deck

## Connect Chrome or Edge

1. Start Agent Deck on the same computer. Go to `chrome://extensions` in Chrome or `edge://extensions` in Edge. Enable Developer mode, select **Load unpacked** and choose this `browser-extension` folder.
2. Open **Details → Extension options**. Paste the contents of `~/.agentdeck/token` into **Local token** and save. For a custom `AGENTDECK_HOME`, open the token file there. Treat it as a password. It grants access to the local Agent Deck API.
3. Reload your conversation tabs. Open a saved chat, send a message and watch the corresponding tile. Tap it to open the saved conversation link. The browser may open another tab. Use **Disconnect** in options to remove the token.
4. Repeat on each computer using that computer's local token. Multi-Device shows remote session status. The conversation link stays on the source computer.

**Upgrading from the ChatGPT extension** — Reload the unpacked extension from the updated folder and grant access to `gemini.google.com` if prompted. If the extension was loaded from another directory, install the new folder, remove the old extension to avoid duplicate events, then connect again.

## What appears on the deck

**Working** means the stop control is present. **Review** means that signal ended and the composer returned. **Idle** means the composer is present with no generation observed. **Unknown** means neither control was detected. These estimates depend on page markup. A generation that finishes before a conversation URL is assigned can be missed. A closed tab leaves its last status on the deck. Dismiss stale entries manually.

The extension supports saved conversations on these paths.

| Website | Supported paths |
| --- | --- |
| ChatGPT | `/c/<uuid>` and `/g/<slug>/c/<uuid>` |
| Gemini | `/app/<16 hex digits>` and `/u/<account number>/app/<16 hex digits>` |

## Gemini Web limits

In a saved chat open [Settings → Usage limits](https://support.google.com/gemini/answer/16275805?hl=en). The extension looks for a visible usage dialog with English or Polish labels. A reading requires an explicit five-hour or weekly period, a percentage marked as used or remaining, and a reset given as a countdown or machine-readable date with time zone. Countdown-based reset times are approximate. Unsupported or ambiguous readings are skipped. Refresh the dialog to update readings. There is no background polling of Google accounts or estimate of browser context usage.

Web limits and Antigravity CLI limits are tracked separately. Use the same Gemini Web alias on two computers only for the same Google account. Use one monitored account per provider on a computer.

## Privacy and troubleshooting

The extension sends the conversation ID, a short label based on that ID, the conversation URL without query or fragment, and estimated status to the local Agent Deck. URLs can contain GPT or project slugs or Google account indexes. Gemini Web quota messages contain a session digest, observation time, provider ID and numeric limit data. The extension does not inspect conversation titles, messages or typed text.

The [extension storage API](https://developer.chrome.com/docs/extensions/reference/api/storage) holds the token locally with access limited to trusted extension contexts. The [background worker](https://developer.chrome.com/docs/extensions/develop/concepts/network-requests) posts only to `/api/events` and `/api/usage` on `http://127.0.0.1:8765`. If status is missing, verify the token, confirm Agent Deck is running and reload the tab.

Run the offline checks from this folder with `node --test extension.test.cjs`. They simulate browser controls and usage labels. Check real account UI changes separately.
