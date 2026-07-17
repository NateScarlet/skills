---
name: address-pr-reviews
description: Use when there are outstanding Pull Request review comments that need to be resolved. This skill helps list unresolved comments, edit files to address them, reply to threads, and resolve them using the GitHub GraphQL API.
disable-model-invocation: false
---

# address-pr-reviews

Use this skill when you need to address feedback from a Pull Request review. It provides a structured workflow to list open comments, make modifications, reply, and resolve the threads.

## Workflow

### Step 1: List Unresolved Comments

To identify what feedback needs to be addressed, run the `comment.py` script (located at `<path_to_skill>/scripts/comment.py`, where `<path_to_skill>` is the absolute path to this skill):

```bash
python <path_to_skill>/scripts/comment.py list
```

This will automatically search for the Pull Request corresponding to the current branch, list all unresolved review comments, and output their file paths, line numbers, and unique thread IDs.

*If the branch has no active PR or you want to query a specific PR, specify the PR number:*
```bash
python <path_to_skill>/scripts/comment.py list --pr <PR_NUMBER>
```

*To output the data in a structured JSON format (recommended for subagents to parse):*
```bash
python <path_to_skill>/scripts/comment.py list --json
```

### Step 2: Implement Changes

For each active review thread:
1. Locate the file and line number indicated in the output.
2. Read the discussion content to understand the request.
3. Edit the code to fix the issue.
4. Verify your changes (e.g. run unit tests or project check commands).

### Step 3: Reply and Resolve (Optionally)

Once you have successfully implemented a fix for a thread:

1. **(Optional) Reply to the thread** to explain your fix:
   ```bash
   python <path_to_skill>/scripts/comment.py reply <thread_id> "Addressed in commit xxxxx."
   ```

2. **Resolve the thread** to mark it as completed on GitHub:
   ```bash
   python <path_to_skill>/scripts/comment.py resolve <thread_id>
   ```

*Note: If you made a mistake, you can unresolve the thread using the `--unresolve` flag:*
```bash
python <path_to_skill>/scripts/comment.py resolve <thread_id> --unresolve
```

### Step 4: Commit and Push

Stage all your resolved changes and commit them using the project's conventional commit format (e.g., `fix(scope): address review feedback`). Push to your remote branch to trigger CI checks.
