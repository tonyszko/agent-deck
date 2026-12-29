// Only inspect controls and explicitly labelled usage dialogs. Never inspect a thread.
function geminiControls(root) {
  const visible = selector => [...root.querySelectorAll(selector)].some(node =>
    node.getClientRects().length && !node.closest('[aria-hidden="true"]'));
  const generating = visible([
    'button.stop-button', 'button[data-test-id="stop-button"]',
    'button[aria-label="Stop response" i]', 'button[aria-label="Stop generating" i]',
    'button[aria-label="Zatrzymaj odpowiedź" i]', 'button[aria-label="Zatrzymaj generowanie" i]',
    'button.send-button mat-icon[fonticon="stop"]'
  ].join(","));
  const composer = visible('rich-textarea [contenteditable="true"], .ql-editor[contenteditable="true"][role="textbox"]');
  return { generating, composer };
}

function geminiWindow(text, timestamp, now) {
  const label = text.split(/\b(?:reset|odnowienie)/i, 1)[0];
  const short = /\b5[\s-]*(?:hrs?\b|h\b|hours?\b|godz)/i.test(label);
  const week = /\b(?:7[\s-]*(?:days?\b|dni\b|d\b)|weekly\b|tygodni)/i.test(label);
  if (short === week || (text.match(/%/g) || []).length !== 1) return null;
  const percent = /(?:^|\s)(\d{1,3}(?:[.,]\d+)?)\s*%/.exec(text);
  if (!percent) return null;
  const amount = Number(percent[1].replace(",", "."));
  const left = /\b(left|remaining|pozosta[łl]|dostępn)/i.test(text);
  const used = /\b(used|consumed|wykorzyst|zuży)/i.test(text);
  if (amount > 100 || left === used) return null;
  let reset;
  if (timestamp && /^\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d:\d\d)$/.test(timestamp)) {
    reset = Math.floor(Date.parse(timestamp) / 1000);
  } else {
    // Relative times are approximate. A bare clock time lacks a reliable date.
    const delta = /(?:resets? in|reset za|odnowienie za)\s*(?:(\d+)\s*(?:days?|dni|d),?\s*)?(?:(\d+)\s*(?:hours?|hrs?|godz\.?|h),?\s*)?(?:(\d+)\s*(?:minutes?|mins?\.?|m)\s*)?$/i.exec(text.trim());
    if (!delta) return null;
    reset = now + (+delta[1] || 0) * 86400 + (+delta[2] || 0) * 3600 + (+delta[3] || 0) * 60;
  }
  const minutes = short ? 300 : 10080;
  if (!Number.isFinite(reset) || reset <= now || reset > now + minutes * 60) return null;
  return { minutes, used: left ? 100 - amount : amount, reset };
}

function geminiUsage(root) {
  const now = Math.floor(Date.now() / 1000);
  const rows = new Map();
  for (const dialog of root.querySelectorAll('[role="dialog"], mat-dialog-container, usage-limits-dialog')) {
    if (!dialog.getClientRects().length || dialog.closest('[aria-hidden="true"]')) continue;
    const label = dialog.querySelector('h1,h2,h3,[role="heading"]')?.innerText || dialog.getAttribute("aria-label");
    if (!/^(usage limits|limity użycia|limity wykorzystania|limity korzystania)$/i.test(label?.trim())) continue;
    if (dialog.querySelector('message-content, user-query, model-response, [contenteditable="true"]')) continue;
    for (const node of dialog.querySelectorAll('li,tr,[role="group"],[role="listitem"],div,section')) {
      if (!node.getClientRects().length) continue;
      const text = node.innerText?.trim().replace(/\s+/g, " ");
      if (!text || text.length > 240) continue;
      const reading = geminiWindow(text, node.querySelector("time[datetime]")?.dateTime, now);
      if (!reading) continue;
      const previous = rows.get(reading.minutes);
      if (previous && (previous.used !== reading.used || previous.reset !== reading.reset)) return [];
      rows.set(reading.minutes, reading);
    }
  }
  return [...rows.values()];
}
