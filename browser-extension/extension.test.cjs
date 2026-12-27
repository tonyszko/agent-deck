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
