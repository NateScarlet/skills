---
name: dispatch-issues
description: Captain a queue of ready-for-agent issues — dispatch a fresh implementer subagent per issue, then the review subagents `code-review` requires, claim by self-assignment. Zero questions back.
disable-model-invocation: true
---

# dispatch-issues

You are the **captain**. You do not implement and you do not review — you dispatch subagents for both and keep the queue draining. Take every open `ready-for-agent` issue that is unassigned or assigned to you, and for each one either land it implemented-reviewed-committed, or flag it `needs-info`. Zero questions back.

**Why subagents:** each subagent gets a fresh, isolated context built exactly for its task and never inherits your session history. Implementers stay focused; your own context stays free for coordination. Reviewers are always _different_ subagents than the implementer, dispatched by you, so review never inherits the implementer's blind spots — and the implementer reviewing itself, or spawning its own reviewers, never satisfies the gate.

**Dispatch from the outermost layer.** Use the subagent (or background-task) tool exposed at the top of the session. In an ACP session, that is the host-provided tool over MCP rather than the harness's native one; a session that is itself a subagent asks the main session to dispatch for it and relay the result, instead of going one level deeper. Inner subagents can be invisible to the user, so their work and reports may never reach the person watching the run.

**Core principle:** fresh implementer per issue + a separate review per issue (as many subagents as `code-review` requires) + one batch-wide final review.

**Tracker:** Use the issue tracker configured by the project, and perform every read and write below through the operations its configuration defines. This skill names only the operations the captain needs — list, read, claim by assignment, comment, relabel, close — not how to reach the tracker.

**Queue definition:** open issues labelled `ready-for-agent` that are either unassigned or assigned to the current account. Issues assigned to anyone else are not yours — skip them.

**Claim marker:** claiming an issue = assigning it to the current account. Claim **before** starting the work, never after finishing it. The `ready-for-agent` label stays on, so a claimed issue remains in the queue — that is what lets an interrupted run resume. A claim tells _other_ captains the issue is taken.

## Steps

### 1. Assemble the queue

Fetch **all** open issues that are labelled `ready-for-agent` and either unassigned or assigned to you — not one.

If the list is empty, exit.

**Done when:** you hold the full queue, or confirmed it is empty and exited.

### 2. Order the queue

Order the issues yourself, best-drain-first:

- **Dependencies first.** If an issue names another as its dependency, the dependency goes first.
- **Blocked issues are skipped**, not ordered — note the blocker and move on.
- Then small and self-contained first, so early commits land cleanly.

**Done when:** every queued issue is either in the ordered sequence or skipped with a reason.

### 3. Per issue — read and classify

Read the full body and comments. The body is the spec; comments are advisory.

Before dispatching, check the current unpushed state (`git log --oneline @{u}..HEAD`, or `git log` if there is no upstream): if a commit for this issue already exists there, the work is done — move on. The commit message closes the issue through the project's tracker convention, so the log tells you whether this issue was already handled.

- **Unclear?** Remove `ready-for-agent`, add `needs-info`, comment (with the disclaimer below) stating what's missing, advance. Removing the label here is a state change — the issue is no longer ready — not the dequeue signal (that is the assignment). Do not ask the user — asking stalls the whole queue on one issue.
- **Blocked?** Skip, leave unassigned, advance. (It re-enters the queue on a later run once its blocker is done.)
- **Ready?** Claim it (step 4), then proceed.

**Done when:** the issue is classified and, if not ready, handled and left behind.

### 4. Claim the issue

Claim the issue by assigning it to the current account through the tracker's assignment operation from the project's tracker configuration. That assignment is the claim, and it happens **before** any work starts. Leave the `ready-for-agent` label in place. (The issue stays in _your_ queue by design; your ordered sequence from step 2 is what stops you re-processing it this run.)

Do not defer the claim until the work is done: an unassigned issue looks free, so a captain that assigns only at the end leaves the entire implement-and-review window open for someone else to work on the same issue in parallel.

**Done when:** the issue is assigned to the current account.

### 5. Dispatch the implementer

Build the subagent's prompt fresh — it must not inherit your history. Give it:

- the issue body + all comments verbatim
- the relevant file tree and coding standards
- the project's verification command
- the report contract

The implementer implements exactly what the issue specifies, writes tests, runs the verification command, checks its work against the issue's acceptance criteria, commits with a conventional message that closes the issue through the project's tracker convention, and reports back: what it did, tests + results, files changed, commits, concerns.

**Subagents go through you, never through the implementer.** The implementer neither dispatches its own subagents (no helpers, no reviewer) nor reviews its own diff. If the implementer thinks a review or a helper is warranted, it says so in its report and _you_ dispatch it. A self-conducted review or a worker-spawned review is a defect to flag, not rigor: "the implementer reviewed it" is not a review gate, and the diff stays unreviewed until _your_ separate reviewers see it.

**One implementer at a time.** Never run two implementers in parallel — they conflict.

**Done when:** the implementer has reported back.

### 6. Dispatch the review

Load the repo's `code-review` skill yourself. It owns the review axes and how many sub-agents run them; dispatch exactly what it requires, in parallel (today: one subagent per axis). This skill deliberately pins no count of review subagents, so a change in `code-review` cannot drift away from here.

Every review subagent must be **different** from the implementer and from you. The implementer's own review of its own diff does not count as this step and must be redone by your reviewers. Give each subagent what `code-review`'s brief for its axis requires: the diff command and commit range, the issue body (the spec), and for the Standards axis the standards sources plus the smell baseline pasted in full.

**Done when:** you hold every axis report and have kept the axes separate (no merging, no reranking across them).

### 7. Fix loop

Enter the loop on a spec gap, any Critical/Important finding, or a confirmed real gap. A spec gap is the code missing what the issue requires; a finding that wants a requirement the issue does not state is a spec change.

**You have no authority over constraints.** Never add or modify one, however convincing the review is. Stash all work for this issue — including any commits already made for it, not only uncommitted changes — remove `ready-for-agent`, add `needs-info`, and comment (with the disclaimer) naming the proposed constraint and the finding that raised it; then move to the next issue. Why: leaving any of the issue's work on the branch would carry a rejected requirement into later issues, and a constraint adopted mid-loop gets implemented and re-reviewed for rounds, then reworked in full once it turns out nobody ever asked for it.

- **Rounds 1–3:** resume the original implementer with the open findings verbatim — its context is intact.
- **Rounds 4–5:** dispatch a fresh implementer — a loop that survives three resumes means the implementer cannot see its own problem.
- **Every round:** fix, re-run the tests covering the amended code, append to the report, commit the fix (`git commit --fixup <hash>`), then a **scoped re-review** of the fix diff only, dispatched as in step 6.

Five rounds max. At the cap, adjudicate each open finding yourself — you hold the cross-issue context the reviewers lack — record the ruling, and move on. Adjudication rules a finding in or out against the spec as written; it never amends the spec. Never fix findings yourself in the captain session.

Minor findings: record and move on; they never enter the loop.

**Done when:** the review is clean, or every open finding is parked with a recorded ruling at the cap.

### 8. Next issue

Go to step 3 for the next issue in the ordered queue. When none remain, go to step 9.

### 9. Final batch review

Dispatch the final review subagents over the whole batch diff — from the state before the first issue — using the same `code-review`-driven dispatch as step 6, with no count pinned here either. This sweep catches cross-issue errors no single per-issue review could see. Fix its findings with **one** fix subagent (not one per finding) plus **one** scoped re-review; adjudicate residuals with recorded rulings.

**Done when:** the final review is clean, or its residuals are parked with rulings.

### 10. Report

Summarize: issues done (with commits), issues flagged `needs-info`, issues skipped/blocked, and every ruling you made.

## Dispatch discipline

A dispatched subagent runs on its own. Your job is to wait for its report, not to babysit it.

- **Do not poll.** After dispatching, do not keep checking whether it is done, and never open a fresh subagent just because output has not appeared yet. Some tasks legitimately spend a long time reading before they write anything — restarting on every quiet moment parks the work at the reading stage forever, and each restart throws away everything it had already read. It also quietly breaks the one-implementer rule: a replacement dispatched while the first is still running is two implementers in parallel.
- **Ending your turn is the wait.** A subagent completing wakes you — you are event-driven, not a polling loop. When you have no local work, simply end your turn; the wake-up brings you back when there is something to do. There is nothing to schedule, and nothing to sit and watch.
- **On output limit, send `continue`.** A subagent can hit its output ceiling and stop mid-task. When that happens, send it a `continue` message so it resumes from where it stopped. Do not open a replacement subagent, and do not finish the work yourself — both discard the context it built and skip the review gate.
- **Restart only on real failure.** A restart is justified only when the subagent has clearly failed or is genuinely stuck — never when it is merely slow. When you do restart, read what it already produced first, so the new subagent starts from that work instead of from zero.

## Comment disclaimer

Every comment posted while running must open with a disclaimer stating the problem belongs to the AI implementer, not the account owner — the reply goes out under the account, so it must be clear the account owner did not run into it. Write it in the language of the issue body. English template:

```
> *AI-generated comment — not from account owner.*
```

Follow it with the content in plain text.

## Git

Commit per issue, with the message closing the issue through the project's tracker convention. **Do not push. Do not rebase. Do not reset** except to return the branch to its pre-issue state when stashing all work for an issue under step 7, and never touch work belonging to another issue. Leave the history for the user to handle.

## Pitfalls

- **Context bleed.** A subagent that edits file A for its issue leaves a stale model for the next issue touching A. Commit per issue so each implementer starts fresh.
- **Spec drift.** Triage tools may append AI summaries that add requirements the author never accepted. The issue body is the spec; comments are advisory.
- **Silent dependencies.** When an issue cites a dependency that failed verification, downstream issues compile but the feature is half-wired. Note failed issues as a comment, keep them open, skip downstream issues that name them.
- **Cross-cutting blindspots.** Per-issue review catches per-commit errors; errors spanning commits surface only in the step 9 sweep. Never substitute one for the other.

## Rationalizations

| Excuse                                                      | Reality                                                                                                |
| ----------------------------------------------------------- | ------------------------------------------------------------------------------------------------------ |
| "I'll fix it myself, dispatching is overhead"               | Captain fixes pollute your context and skip review. Resume the implementer.                            |
| "I'll review it myself, it's quick"                         | Reviewers must be separate subagents, or review inherits the implementer's blind spots.                |
| "The implementer spawned its own reviewer — free assurance" | A duplicate seat over the same diff. Review is _your_ dispatch; a worker-spawned review is a defect.   |
| "The implementer already reviewed its own diff"             | Self-review is not a review gate. Subagents go through you, so the reviewers must still be dispatched. |
| "One more round will converge"                              | Past the cap, rounds don't converge — the failure is structural. Adjudicate and move on.               |
| "This finding is obviously wrong, I'll drop it"             | You adjudicate only at the cap, and every ruling is recorded. Silent discards are forbidden.           |
| "The review is right, this constraint belongs in the spec"   | Constraints are the author's. Stash every bit of the issue's work, commits included, and flag `needs-info`; a captain-invented requirement gets reworked. |
| "The fix was small, skip the re-review"                     | Unreviewed fixes are how regressions land. Every round ends with a scoped re-review.                   |
