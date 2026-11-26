#!/usr/bin/env node
// 现场浏览器调试中转服务：本机 HTTP 控制面 + WebSocket 数据面。
//
// 页面侧连接片段见 snippet.mjs，用户在目标标签页控制台粘贴一次即可。
// 之后 Agent 通过 HTTP（仅 127.0.0.1，token 鉴权）把 JS 转发给该页面执行。
//
// 控制面：
//   GET  /status    当前页面信息
//   GET  /snippet   可粘贴的连接片段
//   POST /wait      {timeoutMs} 阻塞等待页面连接
//   POST /cmd       {js, timeoutMs} 在页面执行 JS
//   POST /shutdown  关闭服务
import http from "node:http";
import crypto from "node:crypto";
import os from "node:os";
import path from "node:path";
import { writeFileSync, rmSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { OPCODE, closeFrame, createFrameReader, encodeFrame } from "./ws-frame.mjs";
import { buildSnippet } from "./snippet.mjs";

export const DEFAULT_PORT = 8765;
export const HOST = "127.0.0.1";
export const DEFAULT_SESSION_FILE = path.join(os.tmpdir(), "live-debug-relay.json");

const WAIT_DEFAULT_MS = 120_000;
const WAIT_MAX_MS = 600_000;
const CMD_DEFAULT_MS = 15_000;
const CMD_MAX_MS = 120_000;
// 手动模式下每条命令都要等用户按键，默认给足人工反应时间。
const CMD_MANUAL_DEFAULT_MS = 120_000;
const CMD_MANUAL_MAX_MS = 600_000;
const BODY_LIMIT = 64 * 1024;
const WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11";

function clampTimeout(value, fallback, max) {
    if (typeof value !== "number" || !Number.isFinite(value) || value <= 0) return fallback;
    return Math.min(value, max);
}

function sameToken(given, expected) {
    const a = Buffer.from(String(given ?? ""));
    const b = Buffer.from(expected);
    return a.length === b.length && crypto.timingSafeEqual(a, b);
}

const parseUrl = (req) => new URL(req.url, "http://relay");

function readJson(req) {
    return new Promise((resolve, reject) => {
        const chunks = [];
        let size = 0;
        req.on("data", (chunk) => {
            size += chunk.length;
            if (size > BODY_LIMIT) {
                reject(new Error("payload too large"));
                req.destroy();
                return;
            }
            chunks.push(chunk);
        });
        req.on("end", () => {
            if (chunks.length === 0) return resolve({});
            try {
                resolve(JSON.parse(Buffer.concat(chunks).toString("utf8")));
            } catch {
                reject(new Error("invalid JSON body"));
            }
        });
        req.on("error", reject);
    });
}

export async function startRelay(options = {}) {
    const {
        port = DEFAULT_PORT,
        token = crypto.randomBytes(16).toString("hex"),
        sessionFile = DEFAULT_SESSION_FILE,
        log = console.log,
    } = options;

    const state = {
        client: null, // { socket, info }
        pending: new Map(), // id -> finalize(status, body)
        waiters: new Set(), // { resolve }
        sockets: new Set(),
        closed: false,
    };
    let snippet = "";

    const clientInfo = () => (state.client ? { ...state.client.info } : null);

    // 等待中的命令必须收尾，否则 Agent 会干等到超时。
    const clearPending = (status, error) => {
        for (const [id, finalize] of state.pending) {
            state.pending.delete(id);
            finalize(status, { ok: false, error });
        }
    };

    const dropClient = (client) => {
        if (state.client !== client) return;
        state.client = null;
        clearPending(502, "page disconnected");
        log("[relay] page disconnected");
    };

    const writeMessage = (client, message) => {
        try {
            client.socket.write(encodeFrame(OPCODE.text, Buffer.from(JSON.stringify(message))));
            return true;
        } catch {
            return false;
        }
    };

    const sendToClient = (message) => (state.client ? writeMessage(state.client, message) : false);

    const registerClient = (client) => {
        const previous = state.client;
        if (previous) {
            // 页面刷新/重复粘贴时新连接取代旧连接，旧连接只收到通知后关闭。
            writeMessage(previous, { type: "replaced" });
            try {
                previous.socket.write(closeFrame(1001));
                previous.socket.end();
            } catch {}
            state.client = null;
            clearPending(502, "page replaced");
            log("[relay] previous page connection replaced");
        }
        state.client = client;
        log(`[relay] page connected: ${client.info.title || "(no title)"} — ${client.info.href || "(no href)"}`);
        if (client.info.mode === "manual") {
            log("[relay] manual mode: page CSP blocks eval; each command runs when the user presses Up+Enter (__relayRun)");
        }
        for (const waiter of state.waiters) waiter.resolve(clientInfo());
        state.waiters.clear();
    };

    const onPageMessage = (client, text) => {
        let message;
        try {
            message = JSON.parse(text);
        } catch {
            return;
        }
        if (message?.type === "hello") {
            client.info = {
                href: String(message.href ?? ""),
                title: String(message.title ?? ""),
                mode: message.mode === "manual" ? "manual" : "auto",
                probe: message.probe && typeof message.probe === "object"
                    ? { eval: String(message.probe.eval ?? "unknown") }
                    : null,
                connectedAt: new Date().toISOString(),
            };
            registerClient(client);
            return;
        }
        if (message?.type === "result" && typeof message.id === "string") {
            const finalize = state.pending.get(message.id);
            if (!finalize) return;
            if (message.ok) {
                finalize(200, message.undefined ? { ok: true, undefined: true } : { ok: true, data: message.data });
            } else {
                finalize(200, { ok: false, error: String(message.error ?? "unknown error") });
            }
        }
    };

    const attachSocket = (socket) => {
        const client = { socket, info: null };
        const readFrames = createFrameReader(({ opcode, payload }) => {
            if (opcode === OPCODE.close) {
                const code = payload.length >= 2 ? payload.readUInt16BE(0) : 1000;
                try {
                    socket.write(closeFrame(code));
                } catch {}
                socket.end();
                return;
            }
            if (opcode === OPCODE.ping) {
                socket.write(encodeFrame(OPCODE.pong, payload));
                return;
            }
            if (opcode === OPCODE.pong) return;
            if (opcode === OPCODE.text) onPageMessage(client, payload.toString("utf8"));
        });
        socket.on("data", readFrames);
        socket.on("error", () => {});
        socket.on("close", () => dropClient(client));
    };

    const json = (res, status, body) => {
        res.writeHead(status, { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" });
        res.end(JSON.stringify(body));
    };

    const server = http.createServer(async (req, res) => {
        const url = parseUrl(req);
        if (!sameToken(req.headers["x-relay-token"], token)) {
            json(res, 401, { ok: false, error: "unauthorized" });
            return;
        }
        try {
            if (url.pathname === "/status" && req.method === "GET") {
                json(res, 200, { ok: true, client: clientInfo() });
                return;
            }
            if (url.pathname === "/snippet" && req.method === "GET") {
                res.writeHead(200, { "content-type": "text/plain; charset=utf-8", "cache-control": "no-store" });
                res.end(snippet);
                return;
            }
            if (url.pathname === "/wait" && req.method === "POST") {
                const body = await readJson(req);
                const timeoutMs = clampTimeout(body.timeoutMs, WAIT_DEFAULT_MS, WAIT_MAX_MS);
                if (state.client) {
                    json(res, 200, { ok: true, client: clientInfo() });
                    return;
                }
                if (state.closed) {
                    json(res, 503, { ok: false, error: "server shutting down" });
                    return;
                }
                const info = await new Promise((resolve) => {
                    const waiter = { resolve: null };
                    const timer = setTimeout(() => {
                        state.waiters.delete(waiter);
                        resolve(null);
                    }, timeoutMs);
                    waiter.resolve = (client) => {
                        clearTimeout(timer);
                        resolve(client);
                    };
                    state.waiters.add(waiter);
                });
                if (info) json(res, 200, { ok: true, client: info });
                else json(res, 408, { ok: false, error: "timeout" });
                return;
            }
            if (url.pathname === "/cmd" && req.method === "POST") {
                const body = await readJson(req);
                if (typeof body.js !== "string" || body.js.length === 0) {
                    json(res, 400, { ok: false, error: "js must be a non-empty string" });
                    return;
                }
                if (!state.client) {
                    json(res, 503, { ok: false, error: "no page connected" });
                    return;
                }
                const manual = state.client.info.mode === "manual";
                // 手动模式页面只有一个待消费槽位，后到的命令会覆盖先到的并让它白等到超时。
                if (manual && state.pending.size > 0) {
                    json(res, 409, { ok: false, error: "a command is already waiting for a keypress" });
                    return;
                }
                const timeoutMs = clampTimeout(
                    body.timeoutMs,
                    manual ? CMD_MANUAL_DEFAULT_MS : CMD_DEFAULT_MS,
                    manual ? CMD_MANUAL_MAX_MS : CMD_MAX_MS,
                );
                const id = crypto.randomUUID();
                const result = await new Promise((resolve) => {
                    const timer = setTimeout(() => {
                        state.pending.delete(id);
                        // 超时后清掉页面里的队列，避免用户晚按键执行一条已判超时的命令。
                        sendToClient({ type: "cancel", id });
                        resolve({ status: 504, body: { ok: false, error: "timeout" } });
                    }, timeoutMs);
                    state.pending.set(id, (status, payload) => {
                        clearTimeout(timer);
                        state.pending.delete(id);
                        resolve({ status, body: payload });
                    });
                    if (!sendToClient({ type: "cmd", id, js: body.js })) {
                        clearTimeout(timer);
                        state.pending.delete(id);
                        resolve({ status: 502, body: { ok: false, error: "page disconnected" } });
                    }
                });
                json(res, result.status, result.body);
                return;
            }
            if (url.pathname === "/shutdown" && req.method === "POST") {
                json(res, 200, { ok: true });
                setTimeout(() => {
                    close().catch(() => {});
                }, 0).unref?.();
                return;
            }
            json(res, 404, { ok: false, error: "not found" });
        } catch (error) {
            json(res, 400, { ok: false, error: String(error?.message ?? error) });
        }
    });

    server.on("connection", (socket) => {
        state.sockets.add(socket);
        socket.on("close", () => state.sockets.delete(socket));
    });
    server.on("upgrade", (req, socket) => {
        const url = parseUrl(req);
        if (url.pathname !== "/ws" || !sameToken(url.searchParams.get("token"), token)) {
            socket.write("HTTP/1.1 401 Unauthorized\r\nconnection: close\r\n\r\n");
            socket.destroy();
            return;
        }
        const key = req.headers["sec-websocket-key"];
        if (!key) {
            socket.destroy();
            return;
        }
        const accept = crypto.createHash("sha1").update(key + WS_GUID).digest("base64");
        socket.write(
            "HTTP/1.1 101 Switching Protocols\r\nupgrade: websocket\r\nconnection: Upgrade\r\n" +
            `sec-websocket-accept: ${accept}\r\n\r\n`,
        );
        attachSocket(socket);
    });

    const close = async () => {
        if (state.closed) return;
        state.closed = true;
        for (const waiter of state.waiters) waiter.resolve(null);
        state.waiters.clear();
        clearPending(503, "server shutting down");
        if (state.client) {
            try {
                state.client.socket.end();
            } catch {}
            state.client = null;
        }
        await new Promise((resolve) => {
            server.close(() => resolve());
            for (const socket of state.sockets) socket.destroy();
            state.sockets.clear();
        });
        try {
            rmSync(sessionFile, { force: true });
        } catch {}
        log("[relay] stopped");
    };

    await new Promise((resolve, reject) => {
        const onError = (error) => {
            if (error?.code === "EADDRINUSE") {
                reject(new Error(`port ${port} is already in use; set RELAY_PORT to a free port`));
                return;
            }
            reject(error);
        };
        server.once("error", onError);
        server.listen(port, HOST, () => {
            server.off("error", onError);
            resolve();
        });
    });

    const actualPort = server.address().port;
    snippet = buildSnippet(`ws://${HOST}:${actualPort}/ws?token=${token}`);
    writeFileSync(sessionFile, `${JSON.stringify({ port: actualPort, token }, null, 2)}\n`);

    log(`[relay] listening on http://${HOST}:${actualPort}`);
    log(`[relay] session file: ${sessionFile}`);
    log("[relay] paste this line into the target tab's console to connect:");
    log(snippet);

    return {
        port: actualPort,
        token,
        baseUrl: `http://${HOST}:${actualPort}`,
        snippet,
        sessionFile,
        close,
    };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
    const port = Number(process.env.RELAY_PORT) || DEFAULT_PORT;
    let relay;
    try {
        relay = await startRelay({ port });
    } catch (error) {
        console.error(`[relay] ${error?.message ?? error}`);
        process.exit(1);
    }
    const stop = () => {
        relay.close().finally(() => process.exit(0));
    };
    process.on("SIGINT", stop);
    process.on("SIGTERM", stop);
}
