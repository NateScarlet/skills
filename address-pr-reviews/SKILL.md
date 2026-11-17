---
name: address-pr-reviews
description: Use when there are outstanding Pull Request review comments that need to be resolved. This skill helps list unresolved comments, edit files to address them, reply to threads, and re-request review using the GitHub GraphQL API — without marking threads resolved before the reviewer confirms.
disable-model-invocation: false
---

# address-pr-reviews

Use this skill when you need to address feedback from a Pull Request review. It provides a structured workflow to list open comments, make modifications, reply, and hand the PR back to the reviewers for confirmation.

## Workflow

### Step 1: List Unresolved Comments & PR Feedback

To identify all feedback that needs to be addressed, use the unified overview command which surfaces both inline review threads and global PR body/comments in a single pass:

```bash
python [review.py](scripts/review.py) overview
```

This automatically searches for the PR corresponding to the current branch and displays:
- **PR Description** — the body text of the pull request
- **PR Global Comments** — timeline comments not linked to specific lines
- **Inline Review Threads** — review comments tied to specific lines of code

*To save tokens on repeated runs, `overview` defaults to omitting threads whose comments were already shown to you in this session* (detected from the DSH session history via `DSH_SESSION_JSONL`). It prints how many threads were skipped. Add `--all` to force showing every thread again:

```bash
python review.py overview --all
```

If `DSH_SESSION_JSONL` is not set, nothing is omitted and behavior is unchanged. Running without the `zstandard` package raises an error (install it with `pip install zstandard`).

Each inline comment is shown with its timestamp. On repeated runs in the same session, `overview` also surfaces feedback that was added after you began, so reviewer comments arriving mid-work do not go unnoticed. See Step 4 for how to act on that.

*If you want to query a specific PR:*
```bash
python review.py overview --pr <PR_NUMBER>
```

*If you want to query a specific repository and PR:*
```bash
python review.py overview --repo <OWNER/REPO> --pr <PR_NUMBER>
```

*To filter comments by file path (substring match):*
```bash
python review.py overview --path <file_path>
```

*To filter comments by comment author:*
```bash
python review.py overview --author <username>
```

If you only need inline review threads, you can still use:
```bash
python review.py list
```

### Step 2: Implement Changes

**Scope: handle every issue in the branch's code relative to the PR's target (base) branch — including issues that predate this session or were not introduced by you.** Do not limit your fixes to problems introduced during this session. The diff `git diff <base-branch>...HEAD` defines the full surface under review; anything it shows is in scope.

For each active review thread:
1. Locate the file and line number indicated in the output.
2. Read the discussion content to understand the request.
3. **If the feedback is unclear or ambiguous**: Do not guess or make arbitrary modifications. Instead, immediately reply to the thread with your specific questions/clarifications, and **skip** it for now to proceed with other threads.

   Why: a guessed fix addresses a problem the reviewer may not have meant, wasting a full re-review round-trip. Asking first is cheaper than guessing wrong.

   - ✅ Reply with a targeted question and skip the thread for now.
   - ❌ Guess what the comment "probably" means and push a fix on that assumption.
4. Edit the code to fix the issue.
5. Verify your changes (e.g. run unit tests or project check commands).

### Step 3: Reply and Re-request Review

Once you have successfully implemented a fix, reply to the thread and re-request review — do **not** resolve the thread yourself.

Why: resolving a thread claims the issue is settled, but the reviewer has not yet confirmed your fix actually addresses it. Marking it resolved before their confirmation can silently drop follow-up feedback and make the PR look done when it is not.

- ✅ Reply with what you changed, then `re-request` to ask the reviewer to re-review and confirm.
- ❌ Resolve the thread yourself right after pushing a fix — that is the reviewer's call, not yours.

#### 1. For Inline Review Threads
- Reply to the thread (the 🤖 prefix marks it as an assistant comment), then re-request review:
  ```bash
  python review.py reply <thread_id> "Addressed in commit xxxxx."
  python review.py re-request
  ```
- `re-request` automatically collects every comment author on unresolved threads — excluding your own account and the PR author — and re-requests review from them. Add specific people with `--reviewer <login>` (repeatable).
- Threads stay open; the command prints how many unresolved threads remain, reminding you that the reviewer has not confirmed yet.

#### 2. Batch Reply + Re-request via a Todo File

When multiple threads need replies, write a markdown todo file and apply it in a single GraphQL request. Each block is separated by `---` and starts with `<action> <thread_id>`:

```md
comment PRRT_abc123
Addressed in commit 8a1b2c3.

Refactored the loop to avoid the off-by-one error.
---
comment PRRT_def456
Thanks for the suggestion, I'll take a closer look.
```

- `comment <thread_id>` — followed by a reply message. Replies to the thread only, without resolving it. Useful for both confirmations and clarifications while keeping the thread open.
- After batch-replying, `apply` automatically re-requests review from the reviewers of the unresolved threads.

Apply the todo file:

```bash
python review.py apply <todo_file_path>
```

- All blocks are batched into a single GraphQL request.
- If a reply message contains a literal `---` line, escape it as `\---`.

#### 3. For Global PR Comments
If you addressed feedback from a global timeline comment, post a comment reply to notify the author. Prefix the body with 🤖 so it is recognized as an assistant reply:
```bash
gh pr comment [<PR_NUMBER>] --body "🤖 Fixed the issue by..."
```
Why: the 🤖 prefix distinguishes assistant replies from the author's own comments, so a reply is never mistaken for unanswered feedback.

Global comments do not support "resolution" states, so replying is sufficient.

### Step 4: Handle Feedback Added While You Work

Reviewers may add comments after you have started. When a command reports that new feedback appeared during this session, go back to **Step 2** and handle those items, then reply and re-request again (**Step 3**). Repeat until no new feedback is reported.

Why: a late comment left unaddressed can make the PR look done while the reviewer is still waiting. The commands only surface the feedback — you still read it, decide, and make the changes.

- ✅ Continue with the newly reported items and re-check after each round.
- ❌ Stop and commit the moment your original list is done, ignoring the reminder.

### Step 5: Self-Review Locally with the code-review Skill

Run the `code-review` skill against your changes before committing. **You must get the `code-review` report and act on it before committing.**

Why: the `code-review` skill is the single source of truth for how this repo's changes get reviewed — its own skill doc defines the procedure. Substituting your own quick judgement skips that procedure entirely.

- ✅ Run `code-review`, read the report, act on every finding before committing.
- ❌ Glance at the diff, decide it's fine, and commit without the skill's report.

- Pin the fixed point to the PR's target (base) branch, e.g. `origin/<base-branch>` — always use the target branch, never ask the user.

  Why: the target branch is derivable from the PR itself; asking the user adds an unnecessary round-trip to an already automated step.

  - ✅ Read the base branch from the PR and pin to it.
  - ❌ Ask "which branch should I diff against?" when the PR already states it.
- The diff is `git diff <target-branch>...HEAD`; this covers all issues in the branch relative to the base branch — not just the ones introduced in this session. Treat findings on any part of that diff as in scope and fix them, even if they predate your work. The Spec axis should reference the PR's spec or the review feedback you were addressing.
- If the report surfaces findings: fix them, re-run the project's verification, then run `code-review` again.
- Repeat until the `code-review` report finds nothing.

### Step 6: Commit and Push

Stage all your resolved changes and commit them using the project's conventional commit format (e.g., `fix(scope): address review feedback`). Push to your remote branch to trigger CI checks.
