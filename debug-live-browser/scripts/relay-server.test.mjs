import { test } from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";
import os from "node:os";
import path from "node:path";
import { mkdtempSync, existsSync, readFileSync } from "node:fs";
import { startRelay } from "./relay-server.mjs";

const TOKEN = "test-token";

async function boot(options = {}) {
    const dir = mkdtempSync(path.join(os.tmpdir(), "relay-test-"));
    const sessionFile = path.join(dir, "session.json");
    const relay = await startRelay({ port: 0, token: TOKEN, sessionFile, log: () => {}, ...options });
    return { relay, sessionFile, dir };
}

// 用真实连接片段构造页面侧客户端。vm 沙箱提供 location/document/WebSocket，
// 片段里的 eval 走 Node 自身的全局 eval，语义与浏览器页面脚本一致。
function connectPage(relay, { href = "http://127.0.0.1:3000/app/", title = "failure scene", sandboxExtra = {} } = {}) {
    const sandbox = { WebSocket, location: { href }, document: { title }, console, setTimeout, clearTimeout, ...sandboxExtra };
    vm.createContext(sandbox);
    vm.runInContext(relay.snippet, sandbox);
    return sandbox;
}

// 页面 CSP 禁止 eval 时，片段探测用的 new Function 会抛错，从而进入手动模式。
// vm 无法区分调用者来源，所以这里只让探测失败：控制台触发 __relayRun() 时的 eval
// 仍然可执行，与真实浏览器里“页面回调被拒、控制台求值豁免”的分工一致。
function connectManualPage(relay, options = {}) {
    return connectPage(relay, {
        ...options,
        sandboxExtra: {
            Function: function blockedFunction() {
                throw new Error("EvalError: Refused to evaluate a string as JavaScript because 'unsafe-eval' is not an allowed source of script");
            },
        },
    });
}

// 模拟用户按 ↑Enter：控制台调用 __relayRun()，直到队列里真有命令。
async function pressEnter(page, timeoutMs = 2000) {
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
        const summary = await page.__relayRun();
        if (summary !== "no pending command") return summary;
        await sleep(10);
    }
    throw new Error("no command was queued for the console");
}

function request(relay, route, { method = "GET", body, token = TOKEN } = {}) {
    const headers = {};
    if (token) headers["x-relay-token"] = token;
    if (body !== undefined) headers["content-type"] = "application/json";
    return fetch(relay.baseUrl + route, {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
    });
}

async function callJson(relay, route, options) {
    const res = await request(relay, route, options);
    return { status: res.status, body: await res.json() };
}

const post = (relay, route, body) => callJson(relay, route, { method: "POST", body });
const waitForClient = (relay, timeoutMs = 2000) => post(relay, "/wait", { timeoutMs });
const runCmd = (relay, js, timeoutMs) => post(relay, "/cmd", timeoutMs === undefined ? { js } : { js, timeoutMs });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function until(predicate, timeoutMs = 2000) {
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
        if (predicate()) return;
        await sleep(10);
    }
    throw new Error("condition not met in time");
}

async function rawPage(relay, { answer = true } = {}) {
    const ws = new WebSocket(`${relay.baseUrl.replace(/^http/, "ws")}/ws?token=${relay.token}`);
    ws.onmessage = (ev) => {
        const msg = JSON.parse(ev.data);
        if (answer && msg.type === "cmd") {
            ws.send(JSON.stringify({ type: "result", id: msg.id, ok: true, data: "answered" }));
        }
    };
    await new Promise((resolve, reject) => {
        ws.onopen = resolve;
        ws.onerror = reject;
    });
    ws.send(JSON.stringify({ type: "hello", href: "http://raw/", title: "raw page", probe: { eval: "ok" } }));
    await waitForClient(relay);
    return ws;
}

test("snippet is one paste-ready line carrying the token", async (t) => {
    const { relay } = await boot();
    t.after(() => relay.close());

    assert.equal(relay.snippet.includes("\n"), false);
    assert.ok(relay.snippet.includes(`ws://127.0.0.1:${relay.port}/ws?token=${TOKEN}`));
    assert.ok(relay.snippet.startsWith("(()=>"));
});

test("control endpoints reject missing or wrong token", async (t) => {
    const { relay } = await boot();
    t.after(() => relay.close());

    assert.equal((await callJson(relay, "/status", { token: null })).status, 401);
    assert.equal((await callJson(relay, "/status", { token: "wrong" })).status, 401);
    assert.equal((await request(relay, "/snippet", { token: null })).status, 401);

    const ok = await callJson(relay, "/status");
    assert.equal(ok.status, 200);
    assert.deepEqual(ok.body, { ok: true, client: null });
});

test("wait resolves with the page identity once it connects", async (t) => {
    const { relay } = await boot();
    t.after(() => relay.close());

    const pending = waitForClient(relay);
    const page = connectPage(relay);
    const { status, body } = await pending;

    assert.equal(status, 200);
    assert.equal(body.ok, true);
    assert.equal(body.client.href, "http://127.0.0.1:3000/app/");
    assert.equal(body.client.title, "failure scene");
    assert.equal(body.client.probe.eval, "ok");
    page.__relaySocket.close();
});

test("wait times out when no page connects", async (t) => {
    const { relay } = await boot();
    t.after(() => relay.close());

    const { status, body } = await waitForClient(relay, 100);
    assert.equal(status, 408);
    assert.deepEqual(body, { ok: false, error: "timeout" });
});

test("cmd evaluates in the page context", async (t) => {
    const { relay } = await boot();
    t.after(() => relay.close());

    const page = connectPage(relay);
    await waitForClient(relay);

    assert.deepEqual((await runCmd(relay, "1+1")).body, { ok: true, data: 2 });
    assert.deepEqual((await runCmd(relay, "location.href")).body, { ok: true, data: "http://127.0.0.1:3000/app/" });
    assert.deepEqual(
        (await runCmd(relay, "({title: document.title, list: [1,2,3]})")).body,
        { ok: true, data: { title: "failure scene", list: [1, 2, 3] } },
    );
    assert.deepEqual((await runCmd(relay, "document.title = 'mutated'; document.title")).body, { ok: true, data: "mutated" });

    page.__relaySocket.close();
});

test("cmd returns page-side errors without failing the relay", async (t) => {
    const { relay } = await boot();
    t.after(() => relay.close());

    connectPage(relay);
    await waitForClient(relay);

    const { status, body } = await runCmd(relay, "throw new Error('boom')");
    assert.equal(status, 200);
    assert.equal(body.ok, false);
    assert.match(body.error, /boom/);

    assert.deepEqual((await runCmd(relay, "2*3")).body, { ok: true, data: 6 });
});

test("cmd awaits promises returned by the page", async (t) => {
    const { relay } = await boot();
    t.after(() => relay.close());

    connectPage(relay);
    await waitForClient(relay);

    const js = "(async () => { await new Promise(r => setTimeout(r, 10)); return 'later'; })()";
    assert.deepEqual((await runCmd(relay, js)).body, { ok: true, data: "later" });
});

test("cmd distinguishes undefined from null and stringifies non-JSON values", async (t) => {
    const { relay } = await boot();
    t.after(() => relay.close());

    connectPage(relay);
    await waitForClient(relay);

    assert.deepEqual((await runCmd(relay, "undefined")).body, { ok: true, undefined: true });
    assert.deepEqual((await runCmd(relay, "null")).body, { ok: true, data: null });

    const circular = await runCmd(relay, "(() => { const o = {}; o.self = o; return o; })()");
    assert.equal(circular.body.ok, true);
    assert.equal(typeof circular.body.data, "string");
});

test("cmd reports 503 when no page is connected", async (t) => {
    const { relay } = await boot();
    t.after(() => relay.close());

    const { status, body } = await runCmd(relay, "1");
    assert.equal(status, 503);
    assert.deepEqual(body, { ok: false, error: "no page connected" });
});

test("cmd reports 504 when the page never answers", async (t) => {
    const { relay } = await boot();
    t.after(() => relay.close());

    const ws = await rawPage(relay, { answer: false });
    const { status, body } = await runCmd(relay, "1", 100);
    assert.equal(status, 504);
    assert.deepEqual(body, { ok: false, error: "timeout" });
    ws.close();
});

test("a new page connection replaces the previous one", async (t) => {
    const { relay } = await boot();
    t.after(() => relay.close());

    const first = connectPage(relay, { title: "first" });
    await waitForClient(relay);
    const second = connectPage(relay, { title: "second" });
    await until(() => second.__relaySocket.readyState === 1);

    const { body } = await waitForClient(relay);
    assert.equal(body.client.title, "second");
    await until(() => first.__relaySocket.readyState === 3);

    assert.deepEqual((await runCmd(relay, "document.title")).body, { ok: true, data: "second" });
    second.__relaySocket.close();
});

test("pending commands fail when the page disconnects", async (t) => {
    const { relay } = await boot();
    t.after(() => relay.close());

    const ws = await rawPage(relay, { answer: false });
    const pending = runCmd(relay, "1", 5000);
    await sleep(50);
    ws.close();

    const { status, body } = await pending;
    assert.equal(status, 502);
    assert.deepEqual(body, { ok: false, error: "page disconnected" });
});

test("ws handshake with a wrong token is refused", async (t) => {
    const { relay } = await boot();
    t.after(() => relay.close());

    const ws = new WebSocket(`${relay.baseUrl.replace(/^http/, "ws")}/ws?token=nope`);
    const outcome = await new Promise((resolve) => {
        ws.onopen = () => resolve("open");
        ws.onerror = () => resolve("error");
        ws.onclose = () => resolve("close");
    });
    assert.notEqual(outcome, "open");
    assert.equal((await callJson(relay, "/status")).body.client, null);
});

test("cmd rejects malformed requests", async (t) => {
    const { relay } = await boot();
    t.after(() => relay.close());

    assert.equal((await post(relay, "/cmd", { js: 42 })).status, 400);
    assert.equal((await post(relay, "/cmd", {})).status, 400);
});

test("concurrent commands resolve independently", async (t) => {
    const { relay } = await boot();
    t.after(() => relay.close());

    connectPage(relay);
    await waitForClient(relay);

    const [a, b] = await Promise.all([runCmd(relay, "1"), runCmd(relay, "2")]);
    assert.deepEqual(a.body, { ok: true, data: 1 });
    assert.deepEqual(b.body, { ok: true, data: 2 });
});

test("session file records the live port and is removed on close", async (t) => {
    const { relay, sessionFile } = await boot();

    const session = JSON.parse(readFileSync(sessionFile, "utf8"));
    assert.deepEqual(session, { port: relay.port, token: TOKEN });

    await relay.close();
    assert.equal(existsSync(sessionFile), false);
});

test("shutdown endpoint closes the server", async (t) => {
    const { relay, sessionFile } = await boot();

    assert.deepEqual((await post(relay, "/shutdown", {})).body, { ok: true });
    await until(() => !existsSync(sessionFile));
    await assert.rejects(fetch(relay.baseUrl + "/status", { headers: { "x-relay-token": TOKEN } }));
});

test("manual mode is reported when the page cannot eval", async (t) => {
    const { relay } = await boot();
    t.after(() => relay.close());

    connectManualPage(relay);
    const { body } = await waitForClient(relay);

    assert.equal(body.client.mode, "manual");
    assert.match(body.client.probe.eval, /^blocked:/);
});

test("manual mode runs a command only when the console triggers it", async (t) => {
    const { relay } = await boot();
    t.after(() => relay.close());

    const page = connectManualPage(relay);
    await waitForClient(relay);

    const pending = runCmd(relay, "1+1");
    await sleep(50);
    const summary = await pressEnter(page);
    assert.match(summary, /^ran: ok/);

    const { status, body } = await pending;
    assert.equal(status, 200);
    assert.deepEqual(body, { ok: true, data: 2 });
    assert.equal(await page.__relayRun(), "no pending command");
    page.__relaySocket.close();
});

test("manual mode reports page errors to the caller", async (t) => {
    const { relay } = await boot();
    t.after(() => relay.close());

    const page = connectManualPage(relay);
    await waitForClient(relay);

    const pending = runCmd(relay, "throw new Error('manual boom')");
    await pressEnter(page);

    const { status, body } = await pending;
    assert.equal(status, 200);
    assert.equal(body.ok, false);
    assert.match(body.error, /manual boom/);
    page.__relaySocket.close();
});

test("manual mode refuses a second command while one waits", async (t) => {
    const { relay } = await boot();
    t.after(() => relay.close());

    const page = connectManualPage(relay);
    await waitForClient(relay);

    const first = runCmd(relay, "1+1");
    await sleep(50);
    const second = await runCmd(relay, "2+2");
    assert.equal(second.status, 409);
    assert.match(second.body.error, /already waiting/);

    await pressEnter(page);
    assert.deepEqual((await first).body, { ok: true, data: 2 });
    page.__relaySocket.close();
});

test("manual mode cancels a queued command when the wait times out", async (t) => {
    const { relay } = await boot();
    t.after(() => relay.close());

    const page = connectManualPage(relay);
    await waitForClient(relay);

    const { status, body } = await runCmd(relay, "1+1", 100);
    assert.equal(status, 504);
    assert.deepEqual(body, { ok: false, error: "timeout" });

    await sleep(50);
    assert.equal(await page.__relayRun(), "no pending command");
    page.__relaySocket.close();
});
