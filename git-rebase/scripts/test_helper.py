#!/usr/bin/env python3
# -*- coding=UTF-8 -*-

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helper


class TestSequenceEditor(unittest.TestCase):
    def _run_sequence_editor(
        self,
        todo_lines: list[str],
        actions: dict[str, str],
    ) -> tuple[int | None, str, str, str]:
        base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".scratch", "2026-12-30-git-rebase-issue-9")
        os.makedirs(base, exist_ok=True)
        fd, todo_path = tempfile.mkstemp(prefix="todo-", suffix=".txt", dir=base)
        os.close(fd)
        original = "".join(todo_lines)
        with open(todo_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(original)

        stdout = io.StringIO()
        stderr = io.StringIO()
        with patch.dict(os.environ, {"REBASE_HELPER_ACTIONS": json.dumps(actions)}, clear=False):
            with redirect_stdout(stdout), redirect_stderr(stderr):
                try:
                    helper.cmd_sequence_editor(todo_path)
                    code = 0
                except SystemExit as e:
                    code = e.code if isinstance(e.code, int) else 1

        with open(todo_path, "r", encoding="utf-8") as f:
            after = f.read()
        return code, stdout.getvalue(), stderr.getvalue(), after

    def test_unmatched_action_fails_and_keeps_todo_unchanged(self) -> None:
        original_lines = [
            "pick abc1234 first commit\n",
            "pick def5678 second commit\n",
        ]
        actions = {
            "abc1234": "pick",
            "def5678": "pick",
            "deadbee": "squash",
        }

        code, _out, err, after = self._run_sequence_editor(original_lines, actions)

        self.assertNotEqual(code, 0)
        self.assertEqual(after, "".join(original_lines))
        self.assertIn("deadbee", err)
        self.assertIn("abc1234", err)
        self.assertIn("def5678", err)
        self.assertIn("pick abc1234 first commit", err)
        self.assertIn("pick def5678 second commit", err)
        self.assertRegex(err.lower(), r"unmatched|extra|not found|no match")

    def test_missing_action_fails_and_keeps_todo_unchanged(self) -> None:
        original_lines = [
            "pick abc1234 first commit\n",
            "pick def5678 second commit\n",
            "pick 9999999 third commit\n",
        ]
        actions = {
            "abc1234": "pick",
            "def5678": "squash",
        }

        code, _out, err, after = self._run_sequence_editor(original_lines, actions)

        self.assertNotEqual(code, 0)
        self.assertEqual(after, "".join(original_lines))
        self.assertIn("9999999", err)
        self.assertIn("pick 9999999 third commit", err)
        self.assertIn("abc1234", err)
        self.assertIn("def5678", err)
        self.assertRegex(err.lower(), r"uncovered|missing|not covered")

    def test_fully_matched_actions_apply_and_exit_success(self) -> None:
        original_lines = [
            "pick abc1234 first commit\n",
            "pick def5678 second commit\n",
            "pick 9999999 third commit\n",
        ]
        actions = {
            "abc1234": "pick",
            "def5678": "squash",
            "9999999": "fixup",
        }

        code, _out, err, after = self._run_sequence_editor(original_lines, actions)

        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertEqual(
            after,
            "".join(
                [
                    "pick abc1234 first commit\n",
                    "squash def5678 second commit\n",
                    "fixup 9999999 third commit\n",
                ]
            ),
        )

    def test_non_commit_todo_lines_are_preserved_without_actions(self) -> None:
        original_lines = [
            "pick abc1234 first commit\n",
            "pick def5678 second commit\n",
            "# comment line\n",
            "\n",
        ]
        actions = {
            "abc1234": "pick",
            "def5678": "squash",
        }

        code, _out, err, after = self._run_sequence_editor(original_lines, actions)

        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertEqual(
            after,
            "".join(
                [
                    "pick abc1234 first commit\n",
                    "squash def5678 second commit\n",
                    "# comment line\n",
                    "\n",
                ]
            ),
        )

    def test_exec_and_break_lines_do_not_require_actions(self) -> None:
        original_lines = [
            "pick abc1234 first commit\n",
            "exec echo hello\n",
            "pick def5678 second commit\n",
            "break\n",
        ]
        actions = {
            "abc1234": "pick",
            "def5678": "squash",
        }

        code, _out, err, after = self._run_sequence_editor(original_lines, actions)

        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertEqual(
            after,
            "".join(
                [
                    "pick abc1234 first commit\n",
                    "squash def5678 second commit\n",
                    "exec echo hello\n",
                    "break\n",
                ]
            ),
        )

    def test_ambiguous_action_match_fails_and_keeps_todo_unchanged(self) -> None:
        original_lines = [
            "pick abc1234 first commit\n",
            "pick abc9999 second commit\n",
        ]
        actions = {
            "abc": "pick",
        }

        code, _out, err, after = self._run_sequence_editor(original_lines, actions)

        self.assertNotEqual(code, 0)
        self.assertEqual(after, "".join(original_lines))
        self.assertIn("abc", err)
        self.assertIn("pick abc1234 first commit", err)
        self.assertIn("pick abc9999 second commit", err)
        self.assertRegex(err.lower(), r"ambiguous|multiple|exactly one|match")


if __name__ == "__main__":
    unittest.main()
