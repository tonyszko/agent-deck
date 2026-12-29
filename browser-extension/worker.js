importScripts("state.js");

const ready = chrome.storage.local.setAccessLevel({ accessLevel: "TRUSTED_CONTEXTS" });

async function post(event, windows) {
  let endpoint = "events", body = event;
  if (windows !== undefined) {
    if (event.agent !== "gemini-web" || !Array.isArray(windows) || !windows.length || windows.length > 2) return false;
    const seen = new Set(), at = Date.now() / 1000;
    const clean = [];
    for (const { minutes, used, reset } of windows) {
      if (![300, 10080].includes(minutes) || seen.has(minutes) ||
          !Number.isFinite(used) || used < 0 || used > 100 ||
          !Number.isSafeInteger(reset) || reset <= at || reset > at + minutes * 60) return false;
      seen.add(minutes);
      clean.push({ minutes, used, reset });
    }
    const input = new TextEncoder().encode(event.agent + ":" + event.id);
    const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", input));
    const ref = Array.from(hash, byte => byte.toString(16).padStart(2, "0")).join("");
    endpoint = "usage";
    body = { agent: event.agent, ref, at, windows: clean };
  }
  await ready;
  const { token } = await chrome.storage.local.get("token");
  if (!token) return false;
  const response = await fetch("http://127.0.0.1:8765/api/" + endpoint, {
    method: "POST",
    credentials: "omit",
    redirect: "error",
    signal: AbortSignal.timeout(2500),
    headers: { "Content-Type": "application/json", Authorization: "Bearer " + token },
    body: JSON.stringify(body)
  });
  return response.ok;
}

chrome.runtime.onMessage.addListener((message, sender, respond) => {
  const event = eventFor(message, sender);
  if (!event) return false;
  post(event, message.windows).then(respond, () => respond(false));
  return true;
});
