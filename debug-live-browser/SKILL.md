---
name: debug-live-browser
description: Use when the user needs debugging inside their own already-open browser tab (a failure scene) that must not be reloaded or restarted — lets the agent run JS in that tab through a loopback relay after the user pastes a one-line connect command into DevTools. Works in Edge, Chrome and Firefox, with no extension and no browser restart.
disable-model-invocation: false
---

# debug-live-browser

Run JS in the user's live tab without restarting the browser and without installing anything. The user pastes one line into the tab's console; the agent then executes JS in that page's context through a loopback relay.

## When to use

- The failure only exists in a tab that is already open, and a reload would destroy the scene.
- No debugger can be attached: Firefox's remote agent only starts when the browser is launched with `--remote-debugging-port`, and Chromium remote debugging is often off.
- The user wants the agent to inspect live state rather than reproduce the bug from scratch.

连接后页面通常在 `auto` 模式下逐条执行命令；页面 CSP 禁止 `eval` 时切换为 `manual`，每条命令需用户在该标签页控制台运行 `__relayRun()`。连接机制、限制与故障排查见 [relay-notes.md](reference/relay-notes.md)。

## Workflow

Run commands from this skill's `scripts/` directory. The server must stay up, so start it as a background job or in its own terminal.

### 1. Start the relay

```
node relay-server.mjs
```

It binds `127.0.0.1:8765`, prints the connect line, and writes `{port, token}` to the OS temp session file. If the port is taken the server exits instead of picking another one — rerun with `RELAY_PORT=<free port>`.

### 2. Hand the connect line to the user

`node relay-cli.mjs snippet` prints the line again. Give it to the user verbatim and ask them to paste it into the console of the tab that shows the failure, then report back.

Why the user pastes and not you: the tab must be the one they saw the failure in, and a line they did not paste themselves has no visible origin in that tab.

- ✅ Give the exact line, wait for the user to confirm it connected.
- ❌ Drive the paste through automation against whatever tab happens to be focused.

If the console refuses the paste and asks the user to type something, they should type `allow pasting` and paste again. Edge, Chrome and Firefox all gate console paste this way once per DevTools session, and it is the browser's anti-self-XSS guard, not a relay error.

### 3. Confirm the target tab

```
node relay-cli.mjs wait
```

Compare `client.href` and `client.title` with the page the user described before changing anything. A wrong tab means asking the user to paste in the right one; the newest connection replaces the old one.

Check `client.mode` while here: `auto` means commands run as soon as they arrive, `manual` means the page's CSP blocks `eval` and each command needs one keypress from the user (step 4). `client.probe.eval` holds the probe result (`ok` or the CSP error) if the user asks why.

### 4. Run commands

```
node relay-cli.mjs cmd "document.title"
node relay-cli.mjs cmd --file probe.js
```

Start with small read-only probes — state, DOM, storage, resource timing — and only then mutate: a mutation can destroy the failure scene you cannot reload.

On a `manual` page, ask the user to type `__relayRun()` in that tab's console once after pasting; afterwards Up+Enter re-runs it. Because `cmd` blocks until that keypress, start it as a background job, tell the user which command is waiting and to press Up+Enter, then read the job output. The page holds one waiting command: send the next only after the previous one returns, since a second `cmd` while one waits is refused with 409. The waiting command is cancelled if it times out, so an extra keypress later does nothing.

### 5. Stop

```
node relay-cli.mjs shutdown
```

Then tell the user the connection is gone and the printed line no longer works.

## Command semantics

- Commands run as indirect `eval` in page global scope, and the value of the last expression is returned.
- Results are JSON round-tripped. DOM nodes, functions and circular objects come back as `String(value)`; object properties whose value is `undefined` are dropped by `JSON.stringify`.
- `undefined` results are reported as `{ok:true, undefined:true}` instead of `null`.
- Top-level `await` is a syntax error in `eval`; write an async IIFE when promises are involved: `(async () => { ... })()`.
- Page errors return `{ok:false, error}` with the page's stack and leave the relay usable.
- The page has 15s to answer by default (`--timeout` or `timeoutMs`, capped at 120s); in `manual` mode the default is 2 minutes and the cap 10 minutes, because the wait includes a human keypress.
- A timeout only ends the agent's wait: the queue entry is cancelled, but a command already running on the page may still finish, and its side effects can land afterwards.

## Security boundary

The relay executes arbitrary JS in the connected tab, with the same reach as that tab's own DevTools console.

- The server listens on loopback only, requires a random 128-bit token on every request, and sends no CORS headers.
- Command bodies are not written to the relay log; only outcomes are, so the log stays free of page data.
- The connect line contains the token, so anyone who can read that tab's console can reuse the connection while the relay lives.

