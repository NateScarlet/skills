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

## How it works

[relay-server.mjs](scripts/relay-server.mjs) serves a control API and a WebSocket endpoint, both on loopback. The connect line opens the WebSocket from the page; every command the page receives is evaluated in that page's own context. The agent drives the server through [relay-cli.mjs](scripts/relay-cli.mjs), which reads port and token from a session file, so its own commands take no connection arguments.

The page-side snippet in [snippet.mjs](scripts/snippet.mjs) probes `eval` once it connects and reports a `mode`. Normally the page runs each command as it arrives (`auto`). If the page's CSP forbids `eval`, the snippet switches to `manual`: an incoming command waits on the page and runs only when the user triggers `__relayRun()` from that tab's console.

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

## Limits

- **Reload or navigation drops the connection.** The WebSocket belongs to the old document. Ask the user to paste again after a reload.
- **One tab at a time.** A second paste replaces the first, and commands in flight fail with `page replaced`.
- **CSP turns execution into one keypress per command.** On a page whose `script-src` lacks `unsafe-eval`, the relay's commands would run as page script and be refused, while console-initiated evaluation is exempt. The snippet detects this on connect, reports `mode: "manual"`, and holds each command until the user runs `__relayRun()` in the console. Relaying cannot remove the keypress, because only console-initiated evaluation carries the exemption.
  - ✅ Tell the user the page is in manual mode and to press Up+Enter for each command.
  - ❌ Re-paste the whole connect line per command; it reopens the socket and discards the waiting command, losing the console's Up+Enter history.
- **CSP can block the connection.** If the page's `connect-src` forbids `ws://127.0.0.1`, the paste fails in the console instead of connecting. Ask the user what the console reported, then stop.
- **No console history.** Output printed before the paste is not reachable from page JS. For network timing, `performance.getEntriesByType("resource")` still works; for logs, only new output after the connection is visible.
- **The user can disconnect without stopping the relay** by running `__relaySocket.close()` in the tab; the next `cmd` reports 503.

## Security boundary

The relay executes arbitrary JS in the connected tab, with the same reach as that tab's own DevTools console.

- The server listens on loopback only, requires a random 128-bit token on every request, and sends no CORS headers.
- Command bodies are not written to the relay log; only outcomes are, so the log stays free of page data.
- The connect line contains the token, so anyone who can read that tab's console can reuse the connection while the relay lives.

## Troubleshooting

| Symptom | Cause and action |
| --- | --- |
| `no relay session at ...` | The server is not running or its session file is gone; start it and have the user paste a fresh line. |
| `cmd` → 503 `no page connected` | The line was never pasted, the tab reloaded, or the console line errored. Ask the user to paste again. |
| `wait` → 408 `timeout` | The user has not pasted yet, or pasted in another tab. Run `wait` again; the printed line stays valid for the life of the relay. |
| `wait` still shows the old page after a reload | The close event has not arrived yet; run `status` or `wait` again. |
| `client.mode` is `manual` | Page CSP forbids `eval`; each command needs the user to press Up+Enter. See Limits. |
| `cmd` → 409 `already waiting for a keypress` | A previous `cmd` on a `manual` page is still waiting. Wait for it to return or time out before sending another. |
| `cmd` → 504 after a `manual` prompt | The user did not press Up+Enter in time; the waiting command was cancelled. Ask again before retrying. |
| Console shows a CSP error for `connect-src` | The page forbids `ws://127.0.0.1`; see Limits. |