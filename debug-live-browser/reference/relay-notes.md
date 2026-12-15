## How it works

[relay-server.mjs](../scripts/relay-server.mjs) serves a control API and a WebSocket endpoint, both on loopback. The connect line opens the WebSocket from the page; every command the page receives is evaluated in that page's own context. The agent drives the server through [relay-cli.mjs](../scripts/relay-cli.mjs), which reads port and token from a session file, so its own commands take no connection arguments.

The page-side snippet in [snippet.mjs](../scripts/snippet.mjs) probes `eval` once it connects and reports a `mode`. Normally the page runs each command as it arrives (`auto`). If the page's CSP forbids `eval`, the snippet switches to `manual`: an incoming command waits on the page and runs only when the user triggers `__relayRun()` from that tab's console.


## Limits

- **Reload or navigation drops the connection.** The WebSocket belongs to the old document. Ask the user to paste again after a reload.
- **One tab at a time.** A second paste replaces the first, and commands in flight fail with `page replaced`.
- **CSP turns execution into one keypress per command.** On a page whose `script-src` lacks `unsafe-eval`, the relay's commands would run as page script and be refused, while console-initiated evaluation is exempt. The snippet detects this on connect, reports `mode: "manual"`, and holds each command until the user runs `__relayRun()` in the console. Relaying cannot remove the keypress, because only console-initiated evaluation carries the exemption.
  - ✅ Tell the user the page is in manual mode and to press Up+Enter for each command.
  - ❌ Re-paste the whole connect line per command; it reopens the socket and discards the waiting command, losing the console's Up+Enter history.
- **CSP can block the connection.** If the page's `connect-src` forbids `ws://127.0.0.1`, the paste fails in the console instead of connecting. Ask the user what the console reported, then stop.
- **No console history.** Output printed before the paste is not reachable from page JS. For network timing, `performance.getEntriesByType("resource")` still works; for logs, only new output after the connection is visible.
- **The user can disconnect without stopping the relay** by running `__relaySocket.close()` in the tab; the next `cmd` reports 503.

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
