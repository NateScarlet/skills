---
name: address-pr-reviews
description: Use when there are outstanding Pull Request review comments that need to be resolved. This skill helps list unresolved comments, edit files to address them, reply to threads, and resolve them using the GitHub GraphQL API.
disable-model-invocation: false
---

# address-pr-reviews

Use this skill when you need to address feedback from a Pull Request review. It provides a structured workflow to list open comments, make modifications, reply, and resolve the threads.

## Workflow

### Step 1: List Unresolved Comments & PR Feedback

To identify all feedback that needs to be addressed, you must look at both **inline review threads** and **global PR comments**:

#### 1. Inline Review Threads
Run the `thread.py` script (located at `scripts/thread.py`) to find comments tied to specific lines of code:

```bash
python scripts/thread.py list
```

This automatically searches for the PR corresponding to the current branch and lists all unresolved review comments.

*If you want to query a specific PR:*
```bash
python scripts/thread.py list --pr <PR_NUMBER>
```

*If you want to query a specific repository and PR:*
```bash
python scripts/thread.py list --repo <OWNER/REPO> --pr <PR_NUMBER>
```

*To filter comments by file path (substring match):*
```bash
python scripts/thread.py list --path <file_path>
```

*To filter comments by comment author:*
```bash
python scripts/thread.py list --author <username>
```

*To output the data in structured JSON format:*
```bash
python scripts/thread.py list --json
```

#### 2. Global PR Description & Comments
Review feedback may also be posted as general description updates or comments on the PR timeline. Retrieve these by running:

```bash
gh pr view [<PR_NUMBER>] --comments
```

Carefully examine the PR body text and the timeline comments for any instructions or requested changes not linked to specific lines.

### Step 2: Implement Changes

For each active review thread:
1. Locate the file and line number indicated in the output.
2. Read the discussion content to understand the request.
3. **If the feedback is unclear or ambiguous**: Do not guess or make arbitrary modifications. Instead, immediately reply to the thread with your specific questions/clarifications, and **skip** it for now to proceed with other threads.
4. Edit the code to fix the issue.
5. Verify your changes (e.g. run unit tests or project check commands).

### Step 3: Reply and Resolve

Once you have successfully implemented a fix:

#### 1. For Inline Review Threads
- **Resolve the thread** to mark it as resolved on GitHub. You can optionally reply to the thread at the same time using the `-m` (or `--message`) argument (recommended):
  ```bash
  python scripts/thread.py resolve <thread_id> -m "Addressed in commit xxxxx."
  ```
- *Alternatively, reply and resolve separately if needed:*
  ```bash
  python scripts/thread.py reply <thread_id> "Addressed in commit xxxxx."
  python scripts/thread.py resolve <thread_id>
  ```
  *(If you made a mistake, you can unresolve it via: `python scripts/thread.py unresolve <thread_id>`)*

#### 2. For Global PR Comments
If you addressed feedback from a global timeline comment, post a normal comment reply to notify the author:
```bash
gh pr comment [<PR_NUMBER>] --body "Fixed the issue by..."
```
Global comments do not support "resolution" states, so replying is sufficient.

### Step 4: Commit and Push

Stage all your resolved changes and commit them using the project's conventional commit format (e.g., `fix(scope): address review feedback`). Push to your remote branch to trigger CI checks.
