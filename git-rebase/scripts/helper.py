#!/usr/bin/env python3
# -*- coding=UTF-8 -*-
# pyright: strict

from __future__ import annotations

import os
import sys
import subprocess
import argparse
import re
import json
from typing import TypedDict

# #region Git Command Runners


def disable_commit_signing(env: dict[str, str]) -> None:
    """为单次 git 调用注入临时的 commit.gpgsign=false。

    全局 commit.gpgsign=true 时，rebase 重写提交会要求用户提供 GPG 私钥/口令，
    而 Agent 自动化流程无法提供，rebase 因此失败。通过 GIT_CONFIG_COUNT 系列
    环境变量临时覆盖，仅作用于该次命令调用，不写回全局或仓库配置。
    """
    next_index = int(env.get("GIT_CONFIG_COUNT", "0"))
    env["GIT_CONFIG_KEY_%d" % next_index] = "commit.gpgsign"
    env["GIT_CONFIG_VALUE_%d" % next_index] = "false"
    env["GIT_CONFIG_COUNT"] = str(next_index + 1)


class ConflictBlock(TypedDict):
    start: int
    lines: list[str]
    end: int


def run_git(args: list[str], env: dict[str, str] | None = None, check: bool = True) -> tuple[int, str, str]:
    """Utility to run git commands with optional environment overrides."""
    try:
        result = subprocess.run(
            ["git"] + args, capture_output=True, text=True, encoding="utf-8", env=env, check=check
        )
        return result.returncode, result.stdout, result.stderr
    except subprocess.CalledProcessError as e:
        return e.returncode, e.stdout, e.stderr
    except Exception as e:
        print(f"Error running git {' '.join(args)}: {e}", file=sys.stderr)
        sys.exit(1)


def git_errors(stderr: str) -> list[str]:
    """Extract git error lines from stderr.

    Git can exit 0 while reporting fatal problems on stderr (for example when the
    sandbox denies creating the rebase state directory), so the exit code alone
    is not sufficient to tell success from failure.
    """
    if not stderr:
        return []
    return [
        line
        for line in stderr.splitlines()
        if line.strip().startswith(("error:", "fatal:"))
    ]


def is_git_repo():
    """Verify if the current directory is within a Git repository."""
    code, _, _ = run_git(["rev-parse", "--is-inside-work-tree"], check=False)
    return code == 0


def is_rebasing():
    """Determine if a rebase is currently in progress."""
    _, git_dir, _ = run_git(["rev-parse", "--git-dir"])
    git_dir = git_dir.strip()
    return os.path.exists(os.path.join(git_dir, "rebase-merge")) or os.path.exists(
        os.path.join(git_dir, "rebase-apply")
    )


def get_conflict_files():
    """Retrieve list of unmerged files with conflicts."""
    _, stdout, _ = run_git(["diff", "--name-only", "--diff-filter=U"])
    return [f.strip() for f in stdout.strip().split("\n") if f.strip()]


# #endregion

# #region Parser Helpers


def parse_commands(commands_str: str) -> tuple[dict[str, str], dict[str, str]]:
    """
    Parses commands formatted as hash:action=value,hash:action.
    Tolerates commas in value for reword (e.g. hash:reword=Hello, World,hash2:fixup).
    """
    if not commands_str:
        return {}, {}

    actions: dict[str, str] = {}
    rewords: dict[str, str] = {}

    # Locate all matching start points of "hash:action"
    matches = list(
        re.finditer(r"(?:^|,)\s*([a-fA-F0-9]+):([a-zA-Z]+)(?:=|$)", commands_str)
    )

    for i in range(len(matches)):
        start_idx = matches[i].start()
        end_idx = matches[i + 1].start() if i + 1 < len(matches) else len(commands_str)

        item = commands_str[start_idx:end_idx].lstrip(",")
        commit_hash = matches[i].group(1).strip()
        action = matches[i].group(2).strip()

        actions[commit_hash] = action

        if action == "reword" and "=" in item:
            _, val = item.split("=", 1)
            rewords[commit_hash] = val.strip()

    return actions, rewords


def parse_todo_file(todo_file_path: str) -> tuple[dict[str, str], dict[str, str]]:
    """
    Parses a markdown todo file divided by --- blocks.
    Format of a block:
      <action> <commit_hash>
      [reword message if action is reword]
    """
    if not os.path.exists(todo_file_path):
        print(f"Error: Todo file '{todo_file_path}' does not exist.", file=sys.stderr)
        sys.exit(1)

    try:
        with open(todo_file_path, "r", encoding="utf-8") as f:
            content = f.read()
    except Exception as e:
        print(f"Error reading todo file '{todo_file_path}': {e}", file=sys.stderr)
        sys.exit(1)

    actions: dict[str, str] = {}
    rewords: dict[str, str] = {}

    # Split blocks by --- (allowing surrounding whitespace/newlines)
    blocks = re.split(r"\n\s*---\s*\n", content)
    # Also handle standard ---\n at start/end if any
    if len(blocks) == 1:
        blocks = content.split("---")

    valid_actions = {
        "pick",
        "p",
        "reword",
        "r",
        "edit",
        "e",
        "squash",
        "s",
        "fixup",
        "f",
        "drop",
        "d",
        "exec",
        "x",
        "break",
        "b",
    }

    for block in blocks:
        block = block.strip()
        if not block:
            continue

        lines = [line.strip() for line in block.split("\n") if line.strip()]
        if not lines:
            continue

        first_line = lines[0]
        tokens = first_line.split()
        if len(tokens) >= 2:
            action = tokens[0].lower()
            commit_hash = tokens[1]

            if action in valid_actions:
                actions[commit_hash] = action

                if len(lines) > 1:
                    # 只有 reword 支持消息，其它指令带消息直接报错
                    if action not in ("reword", "r"):
                        print(
                            f"Error: Action '{action}' for commit '{commit_hash}' does not support a message.",
                            file=sys.stderr,
                        )
                        sys.exit(1)
                    # Find raw block lines to extract the multiline message
                    raw_lines = block.split("\n")
                    first_line_idx = -1
                    for idx, r_line in enumerate(raw_lines):
                        if r_line.strip() == first_line:
                            first_line_idx = idx
                            break
                    if first_line_idx != -1:
                        reword_msg = "\n".join(raw_lines[first_line_idx + 1 :]).strip()
                        # Unescape standalone \--- lines back to ---
                        reword_msg = re.sub(r"(?m)^\\---$", "---", reword_msg)
                        rewords[commit_hash] = reword_msg

    return actions, rewords


# #endregion

# #region Commands


def cmd_rebase(target_branch: str, commands: str | None = None, todo_file: str | None = None) -> None:
    """Initiates a Git Rebase with automatic configuration for non-interactive execution."""
    if not is_git_repo():
        print("Error: Current directory is not a Git repository.", file=sys.stderr)
        sys.exit(1)

    # Check workspace clean status
    _, stdout, _ = run_git(["status", "--porcelain"])
    clean = len(stdout.strip()) == 0
    if not clean:
        print(
            "Error: You have uncommitted changes! Please stash or commit them before rebasing.",
            file=sys.stderr,
        )
        sys.exit(1)

    # Check if target branch exists
    code, _, _ = run_git(["rev-parse", "--verify", target_branch], check=False)
    if code != 0:
        print(
            f"Error: Target branch '{target_branch}' does not exist.", file=sys.stderr
        )
        sys.exit(1)

    # Get current branch
    _, current_branch, _ = run_git(["symbolic-ref", "--short", "HEAD"])
    current_branch = current_branch.strip()

    # Scan for fixup!/squash! commits and check commits list
    _, merge_base, _ = run_git(["merge-base", target_branch, current_branch])
    merge_base = merge_base.strip()

    _, log_stdout, _ = run_git(
        ["log", f"{merge_base}..{current_branch}", "--format=%s"]
    )
    commits = log_stdout.strip().split("\n") if log_stdout.strip() else []

    if not commits:
        print(f"No commits to rebase between '{target_branch}' and '{current_branch}'.")
        print(
            "The current branch has no new commits since the target branch. Push new commits or verify the branch name."
        )
        sys.exit(0)

    has_autosquash = False
    for commit in commits:
        if commit.startswith("fixup!") or commit.startswith("squash!"):
            has_autosquash = True
            break

    # Parse overrides
    if todo_file:
        actions, rewords = parse_todo_file(todo_file)
    elif commands:
        actions, rewords = parse_commands(commands)
    else:
        actions, rewords = {}, {}

    # Prepare environment for rebase
    env = os.environ.copy()
    # Agent 发起的 rebase 会重写提交；临时禁用签名，避免全局 commit.gpgsign=true
    # 时要求用户提供无法提供的 GPG 私钥/口令。仅作用于本次命令，不写持久配置。
    disable_commit_signing(env)
    git_args = ["rebase"]
    helper_path = os.path.abspath(sys.argv[0])

    # Determine editor strategies
    if actions:
        git_args.append("-i")
        env["REBASE_HELPER_ACTIONS"] = json.dumps(actions)
        env["GIT_SEQUENCE_EDITOR"] = (
            f'"{sys.executable}" "{helper_path}" sequence-editor'
        )

        if rewords:
            env["REBASE_HELPER_REWORDS"] = json.dumps(rewords)
            env["GIT_EDITOR"] = f'"{sys.executable}" "{helper_path}" editor'
        else:
            env["GIT_EDITOR"] = "true"
    elif has_autosquash:
        git_args.extend(["-i", "--autosquash"])
        env["GIT_SEQUENCE_EDITOR"] = "true"
        env["GIT_EDITOR"] = "true"
    else:
        env["GIT_EDITOR"] = "true"

    git_args.append(target_branch)

    print(f"Starting rebase onto '{target_branch}'...")
    if has_autosquash:
        print("Note: fixup/squash commits detected. Autosquash enabled automatically.")
    if actions:
        print(
            f"Applying custom todo actions (total {len(actions)} commit overrides)..."
        )
        if rewords:
            print(
                f"Pre-loaded {len(rewords)} custom commit messages for reword actions."
            )

    ret_code, stdout, stderr = run_git(git_args, env=env, check=False)
    errors = git_errors(stderr)

    # git 在致命失败（如沙箱拒绝写 rebase 状态目录）下仍可能退出 0 且只把错误写到 stderr，
    # 因此成功必须同时满足：退出码为 0、stderr 无 error/fatal、且 rebase 未遗留在进行中状态
    if ret_code == 0 and not errors and not is_rebasing():
        print("Rebase completed successfully!")
        if stdout:
            print(stdout)
        return

    if errors:
        print("\nRebase failed: git reported the following errors.", file=sys.stderr)
        for line in errors:
            print(f"  {line}", file=sys.stderr)
        if stdout:
            print(stdout)
        if stderr:
            print(stderr, file=sys.stderr)
        sys.exit(1)

    print(
        f"\nRebase paused (exit code {ret_code}). Conflicts detected or manual intervention needed."
    )
    if stdout:
        print(stdout)
    if stderr:
        print(stderr, file=sys.stderr)
    print("\nNext steps:")
    print("1. Run 'helper.py resolve' to view conflicts.")
    print("2. Fix the conflicts in your editor.")
    print("3. Run 'helper.py continue' to resume.")
    # 退出码 0 但仍有 rebase 状态残留时流程未完成，不能以 0 退出
    sys.exit(ret_code if ret_code != 0 else 1)


def cmd_resolve():
    """Detect conflicts and display detailed conflict areas to assist resolution."""
    if not is_rebasing():
        print("Error: Not currently in an active git rebase session.", file=sys.stderr)
        sys.exit(1)

    conflicts = get_conflict_files()
    if not conflicts:
        print("No conflicts detected! You can continue the rebase: helper.py continue")
        return

    print(f"Detected {len(conflicts)} conflict file(s):")
    for f in conflicts:
        print(f"  - {f}")

    for f in conflicts:
        print(f"\n--- Conflict Details for: {f} ---")
        if not os.path.exists(f):
            print("File does not exist on disk (deleted/created conflict).")
            continue
        try:
            with open(f, "r", encoding="utf-8", errors="ignore") as file_obj:
                lines = file_obj.readlines()

            conflict_blocks: list[ConflictBlock] = []
            in_conflict = False
            current_block: ConflictBlock | None = None

            for idx, line in enumerate(lines, 1):
                if line.startswith("<<<<<<<"):
                    in_conflict = True
                    current_block = {"start": idx, "lines": [line], "end": 0}
                elif line.startswith("=======") and in_conflict:
                    assert current_block is not None
                    current_block["lines"].append(line)
                elif line.startswith(">>>>>>>") and in_conflict:
                    assert current_block is not None
                    current_block["lines"].append(line)
                    current_block["end"] = idx
                    conflict_blocks.append(current_block)
                    in_conflict = False
                    current_block = None
                elif in_conflict:
                    assert current_block is not None
                    current_block["lines"].append(line)

            if conflict_blocks:
                print(f"Found {len(conflict_blocks)} conflict block(s):")
                for i, block in enumerate(conflict_blocks, 1):
                    print(f"  Block #{i} (Lines {block['start']}-{block['end']}):")
                    for l in block["lines"][:15]:
                        sys.stdout.write("    " + l)
                    if len(block["lines"]) > 15:
                        print("    ... (truncated)")
            else:
                print(
                    "No conflict markers found. Check if the conflict is already resolved but file not added."
                )
        except Exception as e:
            print(f"Could not read file: {e}")


def cmd_continue() -> None:
    """Verify that conflict markers are resolved, stage files, and continue rebase."""
    if not is_rebasing():
        print("Error: Not currently in an active git rebase session.", file=sys.stderr)
        sys.exit(1)

    conflicts = get_conflict_files()
    if conflicts:
        still_conflicting: list[str] = []
        for f in conflicts:
            if not os.path.exists(f):
                continue
            try:
                with open(f, "r", encoding="utf-8", errors="ignore") as file_obj:
                    content = file_obj.read()
                if "<<<<<<<" in content or ">>>>>>>" in content:
                    still_conflicting.append(f)
            except Exception:
                still_conflicting.append(f)

        if still_conflicting:
            print(
                "Error: The following files still contain conflict markers:",
                file=sys.stderr,
            )
            for f in still_conflicting:
                print(f"  - {f}", file=sys.stderr)
            sys.exit(1)

        print("All conflict markers cleared. Staging resolved files:")
        for f in conflicts:
            print(f"  git add {f}")
            run_git(["add", f])

    print("Continuing rebase...")
    # Set non-interactive editor configurations
    env = os.environ.copy()
    # 同初始 rebase：--continue 也会重写提交，临时禁用签名，不写持久配置。
    disable_commit_signing(env)
    env["GIT_EDITOR"] = "true"
    env["GIT_SEQUENCE_EDITOR"] = "true"

    code, stdout, stderr = run_git(["rebase", "--continue"], env=env, check=False)
    errors = git_errors(stderr)

    # 同 cmd_rebase：--continue 也可能退出 0 却把错误只写到 stderr
    if code == 0 and not errors and not is_rebasing():
        print("Rebase completed successfully!")
        if stdout:
            print(stdout)
        return

    if errors:
        print("\nRebase failed: git reported the following errors.", file=sys.stderr)
        for line in errors:
            print(f"  {line}", file=sys.stderr)
        if stdout:
            print(stdout)
        if stderr:
            print(stderr, file=sys.stderr)
        sys.exit(1)

    print(
        f"Rebase paused (exit code {code}). Another conflict may have been encountered or rebase completed."
    )
    if stdout:
        print(stdout)
    if stderr:
        print(stderr, file=sys.stderr)
    # 同 cmd_rebase：未完成时不能以 0 退出
    sys.exit(code if code != 0 else 1)


def cmd_abort() -> None:
    """Abort the current active rebase session."""
    if not is_rebasing():
        print("Error: Not currently in an active git rebase session.", file=sys.stderr)
        sys.exit(1)
    print("Aborting rebase...")
    code, _, stderr = run_git(["rebase", "--abort"], check=False)
    if code == 0:
        print("Rebase aborted successfully. Workspace restored.")
    else:
        print("Failed to abort rebase:", file=sys.stderr)
        if stderr:
            print(stderr, file=sys.stderr)
        sys.exit(code)


def cmd_sequence_editor(todo_file: str) -> None:
    """Internal command triggered by Git to rewrite git-rebase-todo file, supporting commit reordering."""
    actions_str = os.environ.get("REBASE_HELPER_ACTIONS", "")
    if not actions_str:
        sys.exit(0)

    try:
        actions: dict[str, str] = json.loads(actions_str)
    except Exception as e:
        print(f"Error parsing actions env: {e}", file=sys.stderr)
        sys.exit(1)

    if not actions:
        sys.exit(0)

    with open(todo_file, "r", encoding="utf-8") as f:
        lines = f.readlines()

    # Map commit hashes to their original lines
    line_map: dict[str, str] = {}
    unmatched_lines: list[str] = []
    original_commit_lines: list[str] = []
    covered_keys: set[str] = set()
    uncovered_commit_lines: list[str] = []
    matched_lines_by_key: dict[str, list[str]] = {}
    commit_actions = {
        "pick",
        "p",
        "reword",
        "r",
        "edit",
        "e",
        "squash",
        "s",
        "fixup",
        "f",
        "drop",
        "d",
    }

    for line in lines:
        if line.startswith("#") or not line.strip():
            unmatched_lines.append(line)
            continue

        parts = line.split()
        if len(parts) >= 2 and parts[0] in commit_actions:
            original_commit_lines.append(line)
            commit_hash = parts[1]
            matched_key = None
            for h in actions.keys():
                if commit_hash.startswith(h) or h.startswith(commit_hash):
                    matched_key = h
                    break
            if matched_key:
                matched_lines_by_key.setdefault(matched_key, []).append(line)
                covered_keys.add(matched_key)
                if len(matched_lines_by_key[matched_key]) == 1:
                    line_map[matched_key] = line
            else:
                uncovered_commit_lines.append(line)
        else:
            unmatched_lines.append(line)

    unmatched_action_keys = [h for h in actions.keys() if h not in covered_keys]
    ambiguous_action_keys = [
        h for h, matched in matched_lines_by_key.items() if len(matched) != 1
    ]
    if unmatched_action_keys or uncovered_commit_lines or ambiguous_action_keys:
        print(
            "Error: explicit todo actions must fully match the original rebase todo commits.",
            file=sys.stderr,
        )
        if unmatched_action_keys:
            print("Unmatched requested actions (no matching commit in original todo):", file=sys.stderr)
            for h in unmatched_action_keys:
                print(f"  - {h}:{actions[h]}", file=sys.stderr)
        if ambiguous_action_keys:
            print("Ambiguous requested actions (matched multiple original todo commits):", file=sys.stderr)
            for h in ambiguous_action_keys:
                print(f"  - {h}:{actions[h]}", file=sys.stderr)
                for line in matched_lines_by_key[h]:
                    print(f"    matches: {line.rstrip()}", file=sys.stderr)
        if uncovered_commit_lines:
            print("Uncovered original todo commits (no requested action):", file=sys.stderr)
            for line in uncovered_commit_lines:
                print(f"  - {line.rstrip()}", file=sys.stderr)
        if original_commit_lines:
            print("Original rebase todo commits:", file=sys.stderr)
            for line in original_commit_lines:
                print(f"  - {line.rstrip()}", file=sys.stderr)
        sys.exit(1)

    # Build new todo lines in the order specified by the user's actions
    new_lines: list[str] = []
    for h, act in actions.items():
        if h in line_map:
            line = line_map[h]
            parts = line.split()
            parts[0] = act
            new_lines.append(" ".join(parts) + "\n")

    # Append any unmatched lines (e.g. comments)
    new_lines.extend(unmatched_lines)

    with open(todo_file, "w", encoding="utf-8") as f:
        f.writelines(new_lines)

    sys.exit(0)


def cmd_editor(commit_msg_file: str) -> None:
    """Internal command triggered by Git to fill in new commit message on reword."""
    rewords_str = os.environ.get("REBASE_HELPER_REWORDS", "")
    if not rewords_str:
        sys.exit(0)

    try:
        rewords: dict[str, str] = json.loads(rewords_str)
    except Exception as e:
        print(f"Error parsing rewords env: {e}", file=sys.stderr)
        sys.exit(1)

    # Attempt 1: Get original commit hash from .git/rebase-merge/done last line
    orig_hash = None
    ret, git_dir_out, _ = run_git(["rev-parse", "--git-dir"], check=False)
    if ret == 0:
        git_dir = git_dir_out.strip()
        done_file = os.path.join(git_dir, "rebase-merge", "done")
        if os.path.exists(done_file):
            try:
                with open(done_file, "r", encoding="utf-8") as f:
                    lines = [l.strip() for l in f.readlines() if l.strip()]
                if lines:
                    last_line = lines[-1]
                    parts = last_line.split()
                    if len(parts) >= 2:
                        orig_hash = parts[1]
            except Exception as e:
                print(f"Error reading done file: {e}", file=sys.stderr)

    # Attempt 2: Fallback to active HEAD hash
    active_hash = None
    ret, stdout, _ = run_git(["rev-parse", "HEAD"], check=False)
    if ret == 0:
        active_hash = stdout.strip()

    # Match against rewords dict keys
    matched_message = None
    for target_hash in (orig_hash, active_hash):
        if not target_hash:
            continue
        for h, msg in rewords.items():
            if target_hash.startswith(h) or h.startswith(target_hash):
                matched_message = msg
                break
        if matched_message is not None:
            break

    if matched_message is not None:
        try:
            with open(commit_msg_file, "w", encoding="utf-8") as f:
                f.write(matched_message + "\n")
            print(f"Helper Editor: Injected message -> '{matched_message}'")
        except Exception as e:
            print(f"Failed to overwrite commit message: {e}", file=sys.stderr)
            sys.exit(1)

    sys.exit(0)


# #endregion


def main():
    parser = argparse.ArgumentParser(
        description="Stateless helper script for managing and completing Git Rebases."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # rebase
    parser_rebase = subparsers.add_parser(
        "rebase", help="Start rebase onto a target branch"
    )
    parser_rebase.add_argument(
        "target", help="The target branch to rebase onto (e.g. main)"
    )
    parser_rebase.add_argument(
        "--commands", help="Commit overrides formatted as 'hash:action=val,hash:action'"
    )
    parser_rebase.add_argument(
        "--todo-file", help="Path to markdown-based todo instruction file"
    )

    # resolve
    subparsers.add_parser(
        "resolve", help="Scan for conflicts and highlight active conflict segments"
    )

    # continue
    subparsers.add_parser(
        "continue", help="Check conflicts, stage resolved files, and continue rebase"
    )

    # abort / stop
    subparsers.add_parser("abort", help="Abort the current in-progress rebase")
    subparsers.add_parser(
        "stop", help="Abort the current in-progress rebase (alias for abort)"
    )

    # sequence-editor (internal)
    parser_seq = subparsers.add_parser(
        "sequence-editor", help="Internal Git todo rewrite helper"
    )
    parser_seq.add_argument("todo_file", help="Path to git-rebase-todo file")

    # editor (internal)
    parser_edi = subparsers.add_parser(
        "editor", help="Internal Git commit message override helper"
    )
    parser_edi.add_argument("commit_msg_file", help="Path to Git's COMMIT_EDITMSG file")

    args = parser.parse_args()

    if args.command == "rebase":
        cmd_rebase(args.target, commands=args.commands, todo_file=args.todo_file)
    elif args.command == "resolve":
        cmd_resolve()
    elif args.command == "continue":
        cmd_continue()
    elif args.command in ("abort", "stop"):
        cmd_abort()
    elif args.command == "sequence-editor":
        cmd_sequence_editor(args.todo_file)
    elif args.command == "editor":
        cmd_editor(args.commit_msg_file)


if __name__ == "__main__":
    main()
