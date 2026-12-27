importScripts("state.js");

const ready = chrome.storage.local.setAccessLevel({ accessLevel: "TRUSTED_CONTEXTS" });

async function post(event) {
  await ready;
  const { token } = await chrome.storage.local.get("token");
  if (!token) return false;
  const response = await fetch("http://127.0.0.1:8765/api/events", {
    method: "POST",
    credentials: "omit",
    redirect: "error",
    signal: AbortSignal.timeout(2500),
    headers: { "Content-Type": "application/json", Authorization: "Bearer " + token },
    body: JSON.stringify(event)
  });
  return response.ok;
}

chrome.runtime.onMessage.addListener((message, sender, respond) => {
  const event = eventFor(message, sender);
  if (!event) return false;
  post(event).then(respond, () => respond(false));
  return true;
});
