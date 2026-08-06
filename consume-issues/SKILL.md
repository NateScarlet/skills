---
name: consume-issues
description: Unattended treadmill through all ready-for-agent issues in a repo. For each issue, either finish it or flag needs-info and advance. Zero questions back.
disable-model-invocation: true
---

# consume-issues

Unattended **treadmill** through all `ready-for-agent` issues in a repo: for each, either finish it or flag it **needs-info** and advance. Zero questions back.

Every comment posted to the issue while consuming **must** open with a `>` disclaimer stating the problem belongs to the AI implementer, not the account owner — the reply goes out under the account, so it must be clear that the account owner did not run into it. Write the disclaimer in the language of the issue body. English template:

```
> *AI-generated comment — not from account owner.*
```

Follow it with the actual content in plain text.

## Steps

### 1. Identify the queue

Query the repo's issue tracker for open `ready-for-agent` issues (limit: 1). If none, exit.

### 2. Pick one issue

Take the first `ready-for-agent` issue in listing order. **One issue only** — serial processing catches implicit dependency edges that parallel dispatch would miss.

### 3. Read and classify

Read the full body and comments. Comments often carry the actual spec — the body is authoritative when they conflict.

- **Unclear?** Remove `ready-for-agent`, add `needs-info`, comment stating what's missing. Do not ask the user. Stash any partial work, jump to step 7.

  Why: this is an unattended treadmill — zero questions back. Asking the user stalls the whole queue on one issue; flagging `needs-info` keeps it moving and gives the owner something actionable to answer on their own time.

  - ✅ Add `needs-info`, comment what's missing, stash partial work, advance to step 7.
  - ❌ Stop and ask the user for clarification before proceeding.
- **Blocked?** Skip if the issue depends on another open issue. Jump to step 7.
- **Ready?** Proceed.

### 4. Implement via subagent

Dispatch to a single `general` subagent for this one issue. Include:

- Issue body + all comments verbatim
- Relevant file tree and coding standards
- The project's verification command

Use the `implement` skill for the prompting structure.

**Do not dispatch subagents for multiple issues in parallel.** One subagent, one issue, then verify and commit before touching the next issue.

### 5. Verify

Run the full check command on the entire diff — changes in one issue can break unrelated tests.

**`code-review` runs before every commit — it is not deferred until the end.** Run the `code-review` skill against the changes made by this subagent. **Must get the `code-review` report and act on it before continuing.**

Why: the `code-review` skill is the single source of truth for how this repo's changes get reviewed — its own skill doc defines the procedure. Substituting your own quick judgement skips that procedure entirely.

- ✅ Run `code-review`, read the report, act on every finding before continuing.
- ❌ Skim the diff yourself, judge it "fine", and move on without the skill's report.
- ❌ Defer all reviews to the final pass in step 8.

If verification fails:

- Prefer fixing the errors and committing them using `git commit --fixup <commit-hash>`.
- Alternatively, if the current work is too broken or hard to rescue, you may stash the subagent's work (to discard it) and re-dispatch with the error output added to the prompt.

### 6. Commit

Stage all changes and commit. Use conventional commit format with `Closes #N`. Scope matches the issue's feature area.

### 7. Remove label and loop

Remove `ready-for-agent` from this issue (unless already closed by commit). This prevents the next `limit: 1` query from re-picking the same issue. Go to step 2.

### 8. Final cross-cutting sweep

This is an **additional** sweep, not the place where code-review happens. Each issue was already reviewed in step 5 before its commit landed. After all issues are done, run the full suite once more, then run the `code-review` skill against the whole batch (from the initial state before the first issue) to catch cross-cutting errors that no single per-commit review surfaced.

If this final `code-review` discovers any issues:

1. Fix the issues.
2. Commit the fixes using `git commit --fixup <commit-hash>` (targeting the commit where the issue was introduced).
3. Run `code-review` again.
4. Repeat this loop until no more issues are found.

Leave history untouched, do not rebase without user directive.

## Pitfalls

- **Agent context bleed**. A subagent that edits file A for its issue leaves a stale mental model for the next issue touching file A. Mitigation: commit after every issue so each subagent starts fresh.
- **Spec drift**. Triage tools may append AI-generated summaries that approximate the spec but add requirements the author never accepted. The issue body is the spec; comments are advisory.
- **Silent dependencies**. When an issue cites a dependency that failed verification, downstream issues compile but the feature is half-wired. Mitigation: note failed issues as a comment, keep them open; skip downstream issues that name them.
- **Cross-cutting blindspots**. Per-issue `code-review` (step 5, before each commit) catches per-commit errors; errors spanning multiple commits surface only in the step 8 sweep. Do not skip either — the step 8 sweep is complementary, not a replacement, so never substitute it for reviewing each commit.
