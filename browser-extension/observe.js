(() => {
  let path, lastSignal, delivered, pending, timer;
  let retryAfter = 0;
  const gemini = location.hostname === "gemini.google.com";
  let quotaDialogRead = false;

  function inspect() {
    timer = null;
    if (path !== location.pathname) {
      path = location.pathname;
      lastSignal = delivered = undefined;
      quotaDialogRead = false;
      retryAfter = 0;
    }
    if (!conversation(path, gemini) || !chrome.runtime?.id) return;
    const { generating, composer } = gemini ? geminiControls(document) : {
      generating: !!document.querySelector('button[data-testid="stop-button"]'),
      composer: !!document.querySelector("#prompt-textarea")
    };
    const status = nextStatus(lastSignal, generating, composer);
    if (gemini && quotaDialogRead && !document.querySelector('[role="dialog"], mat-dialog-container, usage-limits-dialog')) {
      quotaDialogRead = false;
    }
    if (gemini && !quotaDialogRead) {
      const windows = geminiUsage(document);
      if (windows.length) {
        // A static countdown must not move its reset time on unrelated DOM changes.
        quotaDialogRead = true;
        chrome.runtime.sendMessage({ path, status, windows }).catch(() => false);
      }
    }
    // Let transient re-renders settle without losing the previous generation signal.
    if (status !== "unknown") lastSignal = status;
    if (pending || status === delivered || Date.now() < retryAfter) return;
    pending = true;
    const message = { path, status };
    chrome.runtime.sendMessage(message).catch(() => false).then(ok => {
      pending = false;
      if (message.path === path) {
        if (ok) delivered = status;
        else retryAfter = Date.now() + 15000;
      }
      schedule();
    });
  }

  function schedule() {
    if (!timer) timer = setTimeout(inspect, 400);
  }

  new MutationObserver(schedule).observe(document.documentElement, {
    childList: true, subtree: true, attributes: true,
    attributeFilter: ["data-testid", "id", "data-test-id", "aria-label", "contenteditable", "aria-hidden", "fonticon", "class"]
  });
  window.addEventListener("popstate", schedule);
  window.navigation?.addEventListener("navigatesuccess", schedule);
  window.addEventListener("pageshow", schedule);
  window.addEventListener("focus", () => {
    retryAfter = 0;
    schedule();
  });
  schedule();
})();
