---
name: git-rebase
description: Use when the user wants to rebase the current branch onto a target branch, resolve git rebase conflicts, or complete an in-progress rebase. Supports automatic autosquash, custom todo list actions, and non-interactive rewording via Markdown todo files.
---

## Core Commands

The Python helper script (`helper.py`) wraps the complete lifecycle:
- `python scripts/helper.py rebase <target> [--todo-file <path>]`: Start rebase (with optional todo instruction file).
- `python scripts/helper.py resolve`: Inspect active conflicts.
- `python scripts/helper.py continue`: Stage files and continue rebase.
- `python scripts/helper.py abort` (or `stop`): Cancel/Abort.

---

### Step 1: Start Rebase

Run the `rebase` command to perform safety checks and automatically launch:
```bash
python scripts/helper.py rebase <target-branch>
```

#### Automatic Enhancements:
- **Autosquash**: If the commits to be rebased contain messages starting with `fixup!` or `squash!`, the script **automatically** starts rebase with `-i --autosquash` enabled and completes it non-interactively.

- **Non-interactive Todo Customization via Markdown File (Highly Recommended)**:
  To avoid shell escaping problems (such as PowerShell's backtick `` ` `` or quote stripping), write your rebase instructions directly to a temporary Markdown file (e.g. `.scratch/rebase-todo.md`) and pass it to the script:
  ```bash
  python scripts/helper.py rebase <target-branch> --todo-file .scratch/rebase-todo.md
  ```
  The todo file should use `---` to separate commit blocks. Each block aligns with Git's native rebase list format (`<action> <commit_hash>`). If the action is `reword` (or `r`), all subsequent lines in the block serve as the new message:
  ```markdown
  reword a1b2c3d
  Super Reworded Commit Message
  With `backticks`, commas, and multiple lines!
  ---
  fixup e5f6g7h
  ---
  r 3b4e5f6
  Another single-line message!
  ---
  ```
  **Boundary Handling (Escaping)**: If a commit message itself needs to contain a standalone line of `---`, escape it as `\---` in the markdown file. The helper script will automatically restore it back to `---` upon injecting the message.

- **CLI Commands (Fallback)**:
  For simple actions without multiline text or quotes:
  ```bash
  python scripts/helper.py rebase <target-branch> --commands "a1b2c3d:fixup,e5f6g7h:edit"
  ```

---

### Step 2: Handle Conflicts (If paused)

If the rebase pauses due to merge conflicts:

1. **Locate Conflicts**: Run the script to find exactly where the conflicts are:
   ```bash
   python scripts/helper.py resolve
   ```
2. **Edit Files**: Open the conflicted files. Resolve conflict blocks (`<<<<<<<`, `=======`, `>>>>>>>`) and save.
3. **Continue Rebase**: Resumes rebase by staging the files automatically and executing `--continue`:
   ```bash
   python scripts/helper.py continue
   ```
   If there are further conflicts, repeat steps 1-3.

---

### Step 3: Abort/Cancel (If needed)

To cancel the rebase at any point and revert back to your original branch state:
```bash
python scripts/helper.py abort
```

## Completion Criterion
The rebase is successful when the helper script or `git status` confirms that rebase is finished, the workspace is clean, and the commits are reapplied correctly onto the target branch.
