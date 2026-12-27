(() => {
  let path, lastSignal, delivered, pending, timer;
  let retryAfter = 0;

  function inspect() {
    timer = null;
    if (path !== location.pathname) {
      path = location.pathname;
      lastSignal = delivered = undefined;
      retryAfter = 0;
    }
    if (!conversation(path) || !chrome.runtime?.id) return;
    const generating = !!document.querySelector('button[data-testid="stop-button"]');
    const composer = !!document.querySelector("#prompt-textarea");
    const status = nextStatus(lastSignal, generating, composer);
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
    childList: true, subtree: true, attributes: true, attributeFilter: ["data-testid", "id"]
  });
  window.addEventListener("popstate", schedule);
  window.addEventListener("pageshow", schedule);
  window.addEventListener("focus", () => {
    retryAfter = 0;
    schedule();
  });
  schedule();
})();
