# Skills

English | [简体中文](README.zh.md)

A collection of agent skills: reusable instruction sets that teach coding agents how to handle specific tasks. Each skill lives in its own folder with a `SKILL.md`.

## Install

Install the skills from GitHub with the Skills CLI:

```bash
pnpx skills add NateScarlet/skills
```

## Skills

| Skill | What it does |
| --- | --- |
| `address-pr-reviews` | Works through outstanding PR review comments: lists unresolved threads, edits the code, replies, and re-requests review without resolving threads before the reviewer confirms. |
| `ask-better-question` | Manually triggered when the model asks a weak question; rewrites it as a multiple-choice question with a recommendation and asks again. |
| `autohotkey` | Writes, reviews, debugs, and runs AutoHotkey v2 scripts on Windows, focusing on unattended automation that reports failures through stderr, logs, and exit codes instead of modal dialogs. |
| `create-and-triage-issue` | Creates an issue and triages it in the same pass for repositories you own, sending every open question straight to the user instead of parking the issue in `needs-info`. |
| `debug-live-browser` | Debugs inside an already-open browser tab without reloading it by running JavaScript through a loopback relay after pasting a one-line connect command into DevTools. |
| `debug-obsidian-plugin` | Debugs an Obsidian plugin (inspecting UI, reloading on changes, stepping through logic over CDP) in an isolated Obsidian instance that leaves the main session untouched. |
| `dispatch-issues` | Runs a queue of `ready-for-agent` issues by dispatching one implementer subagent per issue plus the review subagents `code-review` requires, claiming each issue by self-assignment. |
| `edit-outside-workspace` | Edits files outside the current workspace safely by cloning them into `.scratch`, then deploying changes with backups kept in `.trash`. |
| `errors-to-issues` | Reviews recent application errors and files `ready-for-agent` issues with agent briefs for problems whose root cause is clear or whose observability is missing. |
| `git-rebase` | Rebases the current branch onto a target, resolves conflicts, or completes an in-progress rebase, with autosquash and todo-list support. |
| `slim-docs` | Slims bloated README/AGENTS/docs into reader-first entrypoints with progressive disclosure, moves edge cases to linked files, and updates AGENTS placement conventions to prevent re-bloat. |
| `spec-review` | Reviews a spec for constraints or fault tolerance the user never asked for, and for reasoning presented as the user's decisions; summarizes every item needing a decision with explicit type markers. |
| `sqlite-migration` | Adds, modifies, or versions a SQLite schema with migration scripts. |

## DSH skills

Skills for DeepSeek Harness (DSH) are documented in [dsh/README.md](dsh/README.md).
