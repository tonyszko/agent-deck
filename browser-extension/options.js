const field = document.querySelector("input");
const feedback = document.querySelector("output");
const storage = chrome.storage.local;

async function configure(token) {
  field.value = "";
  try {
    await storage.setAccessLevel({ accessLevel: "TRUSTED_CONTEXTS" });
    if (token) {
      if (!/^[\w-]{32,}$/.test(token)) {
        feedback.textContent = "Paste the complete token from your Agent Deck token file.";
        return;
      }
      await storage.set({ token });
      feedback.textContent = "Saved. Reload your ChatGPT and Gemini conversation tabs.";
    } else {
      await storage.remove("token");
      feedback.textContent = "Disconnected. Token removed.";
    }
  } catch {
    feedback.textContent = "Unable to update extension storage.";
  }
}

document.querySelector("form").addEventListener("submit", event => {
  event.preventDefault();
  if (field.value.trim()) configure(field.value.trim());
});
document.querySelector("#remove").addEventListener("click", () => configure(null));
