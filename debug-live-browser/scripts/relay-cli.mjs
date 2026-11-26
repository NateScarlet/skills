#!/usr/bin/env node
// 中转服务控制端：读会话文件拿 port/token，向本机 relay 发控制请求。
//
// 用法：
//   node relay-cli.mjs status
//   node relay-cli.mjs wait [--timeout 120000]
//   node relay-cli.mjs cmd "document.title"
//   node relay-cli.mjs cmd --file probe.js
//   node relay-cli.mjs snippet
//   node relay-cli.mjs shutdown
import { readFileSync } from "node:fs";
import { DEFAULT_SESSION_FILE } from "./relay-server.mjs";

const args = process.argv.slice(2);
const command = args.shift();

const takeFlag = (name) => {
    const index = args.indexOf(name);
    if (index === -1) return undefined;
    const value = args[index + 1];
    args.splice(index, 2);
    return value;
};

const timeoutFlag = takeFlag("--timeout");
const fileFlag = takeFlag("--file");

function die(message, code = 2) {
    console.error(`[relay-cli] ${message}`);
    process.exit(code);
}

let session;
try {
    session = JSON.parse(readFileSync(DEFAULT_SESSION_FILE, "utf8"));
} catch {
    die(`no relay session at ${DEFAULT_SESSION_FILE}. Start the relay first: node relay-server.mjs`);
}

const base = `http://127.0.0.1:${session.port}`;

async function request(route, init = {}) {
    const headers = { "x-relay-token": session.token };
    if (init.body !== undefined) headers["content-type"] = "application/json";
    let res;
    try {
        res = await fetch(base + route, { ...init, headers });
    } catch (error) {
        die(`cannot reach relay on ${base} (${error?.cause?.code ?? error?.message}). Restart it?`);
    }
    return { status: res.status, text: await res.text() };
}

const parseBody = ({ text }) => {
    try {
        return JSON.parse(text);
    } catch {
        return null;
    }
};

const MANUAL_HINT =
    "manual mode: page CSP blocks eval; each command runs only when the user presses Up+Enter " +
    "in the tab's console (__relayRun)";

function printResult(result) {
    const body = parseBody(result);
    if (body === null) {
        const { text } = result;
        process.stdout.write(text.endsWith("\n") ? text : `${text}\n`);
        return result.status < 400;
    }
    console.log(JSON.stringify(body, null, 2));
    if (body.client?.mode === "manual") console.error(`[relay-cli] ${MANUAL_HINT}`);
    return body.ok === true && result.status < 400;
}

const timeoutMs = timeoutFlag === undefined ? undefined : Number(timeoutFlag);

switch (command) {
    case "status": {
        const result = await request("/status");
        const body = parseBody(result);
        if (body?.ok && body.client === null) {
            // 空结果按规范说明是什么为空、可能原因和下一步。
            console.error(
                "[relay-cli] no page connected. Likely the connect line has not been pasted in the target tab yet. " +
                "Give the user the line (snippet), then run wait.",
            );
        }
        process.exit(printResult(result) ? 0 : 1);
    }
    case "snippet": {
        const { status, text } = await request("/snippet");
        if (status !== 200) printResult({ status, text });
        else process.stdout.write(`${text}\n`);
        process.exit(status === 200 ? 0 : 1);
    }
    case "wait": {
        const result = await request("/wait", {
            method: "POST",
            body: JSON.stringify(timeoutMs === undefined ? {} : { timeoutMs }),
        });
        if (parseBody(result)?.error === "timeout") {
            console.error(
                "[relay-cli] no page connected before the timeout. Confirm the user pasted the connect line " +
                "in the tab that shows the failure, then run wait again.",
            );
        }
        process.exit(printResult(result) ? 0 : 1);
    }
    case "cmd": {
        let js;
        if (fileFlag) {
            try {
                js = readFileSync(fileFlag, "utf8");
            } catch (error) {
                die(`cannot read ${fileFlag}: ${error?.message ?? error}`);
            }
        } else {
            js = args.join(" ");
        }
        if (!js?.trim()) {
            die(
                fileFlag
                    ? `${fileFlag} is empty. Write the probe code into it, or pass the code as one quoted argument.`
                    : "no JS code to run: the argument is empty or whitespace. Pass the code as one quoted argument, or use --file <path>.",
                2,
            );
        }
        const mode = parseBody(await request("/status"))?.client?.mode;
        if (mode === "manual") console.error(`[relay-cli] ${MANUAL_HINT}; the command waits for that keypress`);
        const result = await request("/cmd", {
            method: "POST",
            body: JSON.stringify(timeoutMs === undefined ? { js } : { js, timeoutMs }),
        });
        if (result.status === 409) {
            console.error(
                "[relay-cli] another command is already waiting for a keypress. Wait for it to return, " +
                "or let it time out, before sending another.",
            );
        } else if (mode === "manual" && parseBody(result)?.error === "timeout") {
            console.error(
                "[relay-cli] the user did not trigger the command in time; it was cancelled. " +
                "Ask them to press Up+Enter before retrying.",
            );
        }
        process.exit(printResult(result) ? 0 : 1);
    }
    case "shutdown": {
        const ok = printResult(await request("/shutdown", { method: "POST", body: "{}" }));
        process.exit(ok ? 0 : 1);
    }
    default:
        die("usage: node relay-cli.mjs <status|wait|cmd|snippet|shutdown> [args]");
}
