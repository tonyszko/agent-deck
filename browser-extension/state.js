// Shared by the isolated content script and service worker. Never inspect chat text.
function conversation(path, gemini = false) {
  if (typeof path !== "string") return null;
  if (gemini) {
    const match = /^\/(?:u\/(\d{1,3})\/)?app\/([a-f0-9]{16})\/?$/i.exec(path);
    return match && (match[1] ? match[1] + "-" : "") + match[2];
  }
  const match = /^\/(?:g\/[a-zA-Z0-9_-]+\/)?c\/([a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12})\/?$/i.exec(path);
  return match && match[1];
}

function nextStatus(previous, generating, composer) {
  if (generating) return "working";
  if (!composer) return "unknown";
  return previous === "working" || previous === "review" ? "review" : "idle";
}

function eventFor(message, sender) {
  if (sender.frameId !== 0 || !sender.tab) return null;
  const gemini = sender.url?.startsWith("https://gemini.google.com/");
  if (!gemini && !sender.url?.startsWith("https://chatgpt.com/")) return null;
  const id = conversation(message?.path, gemini);
  if (!id || !["idle", "working", "review", "unknown"].includes(message.status)) return null;
  if (gemini) {
    if (new URL(sender.url).pathname !== message.path) return null;
    return {
      agent: "gemini-web", id, status: message.status,
      title: "Gemini · " + id.slice(-8),
      url: "https://gemini.google.com" + message.path
    };
  }
  return {
    agent: "chatgpt", id, status: message.status,
    title: "ChatGPT · " + id.slice(0, 8),
    url: "https://chatgpt.com" + message.path
  };
}
