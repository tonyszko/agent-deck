# ChatGPT Web for Agent Deck

1. Start Agent Deck. In Chrome open `chrome://extensions`, or in Edge open `edge://extensions`. Enable Developer mode, select **Load unpacked** and choose this `browser-extension` folder.
2. Open **Details → Extension options**. Paste the contents of `~/.agentdeck/token` into **Local token** and save. If using a custom `AGENTDECK_HOME`, open the token file there. Treat it as a password. It grants access to the local Agent Deck API.
3. Reload ChatGPT tabs and open a saved conversation. Send a message and watch the corresponding tile. Use **Disconnect** in options to remove the token.

The script watches navigation on `https://chatgpt.com` so it can notice a new conversation after the first message. It reports only `/c/<uuid>` and `/g/<slug>/c/<uuid>`. It sends the ID, a short label based on that ID, the conversation URL without query or fragment, and estimated status to the local Agent Deck. URLs can contain GPT or project slugs. It never reads conversation titles, messages or typed text.

**Working** means the stop button was present. **Review** means that signal ended and the composer returned. **Idle** means the composer is present with no generation observed. **Unknown** means neither control was detected. These estimates depend on page markup. A closed tab leaves its last status on the deck. Dismiss stale entries manually.

The [extension storage API](https://developer.chrome.com/docs/extensions/reference/api/storage) holds the token locally with access limited to trusted extension contexts. The [background worker](https://developer.chrome.com/docs/extensions/develop/concepts/network-requests) posts only to `http://127.0.0.1:8765/api/events`. If status is missing, verify the token, confirm Agent Deck is running and reload the tab.

Run the offline checks from this folder with `node --test extension.test.cjs`.
