const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");

const source = name => fs.readFileSync(path.join(__dirname, name), "utf8");
const uuid = "12345678-9abc-4def-b012-3456789abcde";
const route = "/c/" + uuid;
const sender = { tab: {}, frameId: 0, url: "https://chatgpt.com" + route + "?secret" };

test("Only canonical ChatGPT conversation paths and top-level senders", () => {
  const ctx = {};
  vm.runInNewContext(source("state.js"), ctx);
  const event = (path, changes) => ctx.eventFor({ path, status: "idle" }, { ...sender, ...changes });
  assert.equal(event(route).id, uuid);
  assert.equal(event("/g/g-ABC_test" + route).id, uuid);
  for (const bad of ["/", "/share/" + uuid, "/c/private", route + "?q=secret",
    route + "#secret", route + "/extra", "/g/../c/" + uuid, "/g/a%2Fb" + route]) {
    assert.equal(event(bad), null);
  }
  assert.equal(event(route, { frameId: 1 }), null);
  assert.equal(event(route, { url: "https://chatgpt.com.example/" }), null);
  assert.equal(ctx.eventFor({ path: route, status: "approval" }, sender), null);
});

test("Worker builds a fixed, authenticated request and strips extra fields", async () => {
  let handler, request, token = "test-token";
  const ctx = {
    importScripts() {}, AbortSignal,
    chrome: {
      runtime: { onMessage: { addListener(callback) { handler = callback; } } },
      storage: { local: {
        setAccessLevel({ accessLevel }) { assert.equal(accessLevel, "TRUSTED_CONTEXTS"); },
        get() { return { token }; }
      } }
    },
    fetch(url, options) { request = { url, options }; return { ok: true }; }
  };
  vm.runInNewContext(source("state.js") + "\n" + source("worker.js"), ctx);
  const send = () => new Promise(resolve => handler({
    path: route, status: "working", title: "private", prompt: "secret", url: "https://evil.example"
  }, sender, resolve));
  assert.equal(await send(), true);
  assert.equal(request.url, "http://127.0.0.1:8765/api/events");
  assert.equal(request.options.headers.Authorization, "Bearer test-token");
  assert.equal(request.options.method, "POST");
  assert.equal(request.options.redirect, "error");
  assert.deepEqual(JSON.parse(request.options.body), {
    agent: "chatgpt", id: uuid, title: "ChatGPT · 12345678",
    status: "working", url: "https://chatgpt.com" + route
  });
  token = request = null;
  assert.equal(await send(), false);
  assert.equal(request, null);
});

test("Observer follows same-tab navigation and deduplicates unchanged state", async () => {
  const messages = [];
  let observe, timer, generating = false, composer = false;
  const ctx = {
    location: { pathname: "/" },
    chrome: { runtime: { id: "local", async sendMessage(m) { messages.push(m); return true; } } },
    setTimeout(callback) { timer = callback; return 1; },
    window: { addEventListener() {} },
    document: { querySelector(sel) { return sel === "#prompt-textarea" ? composer : generating; } },
    MutationObserver: class { constructor(cb) { observe = cb; } observe() {} }
  };
  vm.runInNewContext(source("state.js") + "\n" + source("observe.js"), ctx);
  async function change() {
    observe();
    timer();
    await new Promise(resolve => setImmediate(resolve));
  }
  await change();
  assert.equal(messages.length, 0);
  ctx.location.pathname = route;
  await change();
  composer = true;
  await change();
  generating = true;
  await change();
  await change();
  generating = false;
  await change();
  ctx.location.pathname = "/g/g-xyz" + route;
  await change();
  assert.deepEqual(messages.map(m => m.status), ["unknown", "idle", "working", "review", "idle"]);
  assert.deepEqual(Object.keys(messages[0]), ["path", "status"]);
});

const geminiPath = "/u/1/app/1234abcd0000abcd";
const geminiSender = { tab: {}, frameId: 0, url: "https://gemini.google.com" + geminiPath + "?secret=1#hidden" };

test("Gemini events only expose canonical saved chat links and fixed labels", () => {
  const ctx = { URL };
  vm.runInNewContext(source("state.js"), ctx);
  const event = (path, changes) => ctx.eventFor({ path, status: "working", title: "sensitive" }, { ...geminiSender, ...changes });
  assert.deepEqual({ ...event(geminiPath) }, {
    id: "1-1234abcd0000abcd", status: "working", agent: "gemini-web",
    title: "Gemini · 0000abcd", url: "https://gemini.google.com" + geminiPath
  });
  const primary = "/app/1234abcd0000abcd";
  assert.equal(event(primary, { url: "https://gemini.google.com" + primary }).id, "1234abcd0000abcd");
  for (const bad of ["/app", "/share/1234abcd0000abcd", route, geminiPath + "/extra", geminiPath + "?secret", "/app/not-a-chat"]) {
    assert.equal(event(bad, { url: "https://gemini.google.com" + bad }), null);
  }
  assert.equal(event(geminiPath, { frameId: 1 }), null);
  assert.equal(event(geminiPath, { url: "https://gemini.google.com.evil.example" + geminiPath }), null);
  assert.equal(event(geminiPath, sender), null);
  assert.equal(event(primary), null);
});

test("Gemini stop control, composer and labelled usage dialog", async () => {
  const messages = [];
  let stop = false, composer = false, timer, visible = false;
  const control = { getClientRects: () => [1], closest: () => null };
  const dialog = {
    ...control,
    querySelector: s => s.startsWith("h1") ? { innerText: "Usage limits" } : null,
    querySelectorAll: () => [{ ...control, innerText: "5 hours 73% remaining Resets in 1h 30m", querySelector: () => null }]
  };
  const ctx = {
    location: { pathname: geminiPath, hostname: "gemini.google.com" },
    chrome: { runtime: { id: "test", async sendMessage(m) { messages.push(m); return true; } } },
    setTimeout(cb) { timer = cb; return 1; },
    window: { addEventListener() {} },
    document: { querySelector() { return visible ? dialog : null; }, querySelectorAll(selector) {
      if (selector.startsWith('[role="dialog"]')) return visible ? [dialog] : [];
      return (selector.startsWith("button") ? stop : composer) ? [control] : [];
    } },
    MutationObserver: class { observe() {} }
  };
  vm.runInNewContext(["state.js", "gemini.js", "observe.js"].map(source).join("\n"), ctx);
  async function change() { timer(); await new Promise(resolve => setImmediate(resolve)); }
  await change();
  composer = true;
  await change();
  stop = true;
  await change();
  stop = false;
  visible = true;
  await change();
  await change();
  assert.deepEqual(messages.filter(m => !m.windows).map(m => m.status), ["unknown", "idle", "working", "review"]);
  const usage = messages.filter(m => m.windows);
  assert.equal(usage.length, 1);
  assert.equal(usage[0].windows[0].used, 27);
  assert.equal(usage[0].windows[0].minutes, 300);
});

test("Gemini limits require explicit direction, period and a plausible reset", () => {
  const ctx = {};
  vm.runInNewContext(source("gemini.js"), ctx);
  const now = 1800000000;
  const reset = new Date((now + 60) * 1000).toISOString().replace(".000", "");
  assert.equal(ctx.geminiWindow("Weekly 20% used", reset, now).reset, now + 60);
  assert.equal(ctx.geminiWindow("Weekly 20% used Resets in 5 hours", null, now).minutes, 10080);
  assert.equal(ctx.geminiWindow("20% used Resets in 5 hours", null, now), null);
  assert.equal(ctx.geminiWindow("5 godzin Pozostało 64% Reset za 1 godz. 3 min", null, now).used, 36);
  for (const bad of ["5 hours 12% used", "Weekly 10% remaining Resets 9:40", "5h 12% Resets in 15m",
    "Weekly 101% used Resets in 2d", "5 hours 80% used Resets in 10 hours", "Weekly 10% used 90% left Resets in 1h"]) {
    assert.equal(ctx.geminiWindow(bad, null, now), null);
  }
});

test("Gemini usage is isolated from ChatGPT and contains only validated numeric samples plus a session digest", async () => {
  let handler, request;
  const crypto = require("node:crypto");
  const ctx = {
    URL, TextEncoder, AbortSignal, crypto: crypto.webcrypto, importScripts() {},
    chrome: {
      runtime: { onMessage: { addListener(cb) { handler = cb; } } },
      storage: { local: { setAccessLevel() {}, get: () => ({ token: "test" }) } }
    },
    fetch(url, opts) { request = { url, body: JSON.parse(opts.body) }; return { ok: true }; }
  };
  vm.runInNewContext(source("state.js") + "\n" + source("worker.js"), ctx);
  const send = (windows, from = geminiSender, path = geminiPath) => new Promise(resolve => handler({ path, status: "idle", windows }, from, resolve));
  const win = { minutes: 300, used: 12, reset: Math.floor(Date.now()/1000)+600 };
  assert.equal(await send([{ ...win, email: "private" }]), true);
  assert.equal(request.url, "http://127.0.0.1:8765/api/usage");
  assert.deepEqual(request.body, { agent: "gemini-web", at: request.body.at, windows: [win],
    ref: crypto.createHash("sha256").update("gemini-web:1-1234abcd0000abcd").digest("hex") });
  request = null;
  assert.equal(await send([win], sender, route), false);
  assert.equal(await send([win, win]), false);
  assert.equal(await send([{ ...win, used: 102 }]), false);
  assert.equal(request, null);
});
