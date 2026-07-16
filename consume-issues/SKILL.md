---
name: consume-issues
description: Unattended treadmill through all ready-for-agent issues in a repo. For each issue, either finish it or flag needs-info and advance. Zero questions back.
disable-model-invocation: true
---

# consume-issues

Unattended **treadmill** through all `ready-for-agent` issues in a repo: for each, either finish it or flag it **needs-info** and advance. Zero questions back.

## Steps

Process issues one at a time, in listing order. Serial processing catches implicit dependency edges that parallel dispatch would miss.

### 1. Identify the queue

Query the repo's issue tracker for open `ready-for-agent` issues. If none, exit.

### 2. For each issue, run the issue loop

Read the full body and comments. Comments often carry the actual spec — the body is authoritative when they conflict.

- **Unclear?** Remove `ready-for-agent`, add `needs-info`, comment stating what's missing. Do not ask the user. Stash any partial work, advance.
- **Blocked?** Skip if the issue depends on another open issue.
- **Ready?** Proceed.

### 3. Implement via subagent

Dispatch to a `general` subagent. Include:

- Issue body + all comments verbatim
- Relevant file tree and coding standards
- "DO NOT ask me any questions. Make reasonable assumptions from existing code patterns. Implement completely."
- The project's verification command

Use the `implement` skill for the prompting structure.

### 4. Verify

Run the full check command on the entire diff — changes in one issue can break unrelated tests.

Run the `code-review` skill against changes made by this subagent.

If verification fails:
- Prefer fixing the errors and committing them using `git commit --fixup <commit-hash>`.
- Alternatively, if the current work is too broken or hard to rescue, you may stash the subagent's work (to discard it) and re-dispatch with the error output added to the prompt.

### 5. Commit

Stage all changes and commit. Use conventional commit format with `Closes #N`. Scope matches the issue's feature area.

### 6. Go to step 2

### 7. Final pass

After all issues are done, run the full suite once more. Run the `code-review` skill against the initial state (commit before the first issue) to catch cross-cutting errors the per-issue verification missed.

If the final `code-review` discovers any issues:
1. Fix the issues.
2. Commit the fixes using `git commit --fixup <commit-hash>` (targeting the commit where the issue was introduced).
3. Run `code-review` again.
4. Repeat this loop until no more issues are found.
5. Once clean, run `git rebase -i --autosquash <base-commit>` (using the commit before the first issue as base) to clean up and organize the commit history.

## Pitfalls

- **Agent context bleed**. A subagent that edits file A for its issue leaves a stale mental model for the next issue touching file A. Mitigation: commit after every issue so each subagent starts fresh.
- **Spec drift**. Triage tools may append AI-generated summaries that approximate the spec but add requirements the author never accepted. The issue body is the spec; comments are advisory.
- **Silent dependencies**. When an issue cites a dependency that failed verification, downstream issues compile but the feature is half-wired. Mitigation: note failed issues as a comment, keep them open; skip downstream issues that name them.
- **Cross-cutting blindspots**. Per-issue verification misses errors that span multiple commits. The final code review reads the full diff holistically — the only place such errors surface. Do not skip it.
