---
name: draft-pr
description: >
  Open a draft PR with a new branch. Use when the user says "draft PR",
  "open a PR", "create a branch for", or references a GitHub issue number.
---

# draft-pr

Create a fresh branch and open a **draft** PR — one trip, two outcomes: the
branch exists locally, and the draft PR exists on GitHub as a parking spot.

## Steps

### 1. Determine the branch name

Collect the pieces:

- **Issue number** — if the user mentioned an issue (`#123`, `issue 123`), or
  you're already working on one, capture it.
- **Description** — a short phrase describing the work. If the user gave one,
  use it. Otherwise derive it from the issue title (fetch via `gh issue view
  <number> --json title --jq .title`) or from the feature name.

**Resolve the branch name** using this order:

1. **Existing pattern** — list existing branches (`git branch -a`). If they
   follow a consistent naming scheme, mimic it.
2. **Fallback** — `<type>/<kebab-description>`, where `type` is a conventional
   commit type (`feat`, `fix`, `refactor`, `chore`, etc.) matching the work.
   Keep the full name under 50 chars; truncate description if needed.

The branch name is **final** — once you create it, you don't rename it.

### 2. Create the branch

```bash
git checkout -b <branch-name>
```

If the branch already exists locally or on remote, fail with an error — don't
reuse or force. The user can explicitly ask for an existing branch.

**Completion criterion:** `git branch --show-current` prints `<branch-name>`.

### 3. Open the draft PR

```bash
gh pr create --draft --title "<title>" --body "<body>"
```

**Title:** a conventional commit subject line matching the branch type and
scope (e.g. `feat(cart): add checkout button`). If an issue number was given,
do not put the issue number in the title — it belongs in the body.

**Body:** a short description of what this PR does. If an issue number was
captured, append:

```
Closes #<number>
```

on its own line at the end of the body. This tells GitHub to auto-close the
issue on merge.

**Completion criterion:** `gh` prints the PR URL. Report it back as the final
output.

## Branch already exists

If `git checkout -b` fails because the branch already exists:

1. Report the existing branch name and PR number (if any).
2. Offer to switch to it: `git checkout <branch-name>`.
3. Do not force-create or delete anything without confirmation.

   Why: force-creating overwrites an existing branch or PR that may carry comments, reviews, or CI state; deleting removes unmerged work. Both are destructive and irreversible — the user must choose.

   - ✅ Report the existing branch/PR and offer to switch to it.
   - ❌ Use `git branch -f` or force-push to silently take over an existing PR.
