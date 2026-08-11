#!/usr/bin/env python3
import json
import sys
import os
import tempfile
import unittest
from unittest.mock import patch, MagicMock

# Add current directory to path to import review.py
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import review

class TestThreadHelper(unittest.TestCase):

    #region Test cases for Git metadata detection

    @patch('review.run_cmd')
    def test_get_repo_owner_and_name_success(self, mock_run_cmd):
        # Mock successful gh repo view execution
        mock_run_cmd.return_value = '{"name":"skills","owner":{"id":"123","login":"NateScarlet"}}'
        
        owner, name = review.get_repo_owner_and_name()
        
        self.assertEqual(owner, "NateScarlet")
        self.assertEqual(name, "skills")
        mock_run_cmd.assert_called_once_with(["gh", "repo", "view", "--json", "owner,name"])

    @patch('review.run_cmd')
    def test_get_pr_number_success(self, mock_run_cmd):
        # Mock successful gh pr view execution
        mock_run_cmd.return_value = '{"number": 42}'
        
        pr_number = review.get_pr_number()
        
        self.assertEqual(pr_number, 42)
        mock_run_cmd.assert_called_once_with(["gh", "pr", "view", "--json", "number"])

    #endregion

    #region Test cases for Action: List

    @patch('review.run_graphql')
    @patch('review.get_repo_owner_and_name')
    def test_action_list_unresolved(self, mock_get_repo, mock_run_graphql):
        mock_get_repo.return_value = ("NateScarlet", "skills")
        
        # Mock GraphQL response with two threads (one resolved, one unresolved)
        mock_run_graphql.return_value = {
            "data": {
                "repository": {
                    "pullRequest": {
                        "reviewThreads": {
                            "nodes": [
                                {
                                    "id": "thread-1",
                                    "isResolved": False,
                                    "path": "file1.py",
                                    "startLine": 5,
                                    "line": 10,
                                    "comments": {
                                        "nodes": [
                                            {
                                                "id": "comment-1",
                                                "body": "🤖 Fix this bug please",
                                                "author": {"login": "reviewer1"},
                                                "createdAt": "2026-07-17T12:00:00Z"
                                            }
                                        ]
                                    }
                                },
                                {
                                    "id": "thread-2",
                                    "isResolved": True,
                                    "path": "file2.py",
                                    "startLine": 20,
                                    "line": 20,
                                    "comments": {
                                        "nodes": [
                                            {
                                                "id": "comment-2",
                                                "body": "This looks good now",
                                                "author": {"login": "reviewer2"},
                                                "createdAt": "2026-07-17T12:30:00Z"
                                            }
                                        ]
                                    }
                                }
                            ]
                        }
                    }
                }
            }
        }

        # Mock argparse arguments
        args = MagicMock()
        args.pr = 42
        args.all = False
        args.path = None
        args.author = None
        args.repo = None

        with patch('sys.stdout') as mock_stdout:
            review.action_list(args)
            
            # Should print only the unresolved thread (args.all=False, resolved thread-2 filtered out)
            printed_calls = [call[0][0] for call in mock_stdout.write.call_args_list]
            printed_str = "".join(printed_calls)
            
            self.assertIn("thread-1", printed_str)
            self.assertNotIn("thread-2", printed_str)
            self.assertIn("File: file1.py:L5-L10", printed_str)
            self.assertIn("[Assistant]: Fix this bug please", printed_str)

    @patch('review.run_graphql')
    @patch('review.get_repo_owner_and_name')
    def test_action_list_text_output(self, mock_get_repo, mock_run_graphql):
        mock_get_repo.return_value = ("NateScarlet", "skills")
        mock_run_graphql.return_value = {
            "data": {
                "repository": {
                    "pullRequest": {
                        "reviewThreads": {
                            "nodes": [
                                {
                                    "id": "thread-1",
                                    "isResolved": False,
                                    "path": "file1.py",
                                    "startLine": 5,
                                    "line": 10,
                                    "comments": {
                                        "nodes": [
                                            {"id": "comment-1", "body": "Fix this bug", "author": {"login": "reviewer1"}, "createdAt": "2026-07-17T12:00:00Z"}
                                        ]
                                    }
                                },
                                {
                                    "id": "thread-2",
                                    "isResolved": False,
                                    "path": "file2.py",
                                    "startLine": None,
                                    "line": 20,
                                    "comments": {
                                        "nodes": [
                                            {"id": "comment-2", "body": "Nice change", "author": {"login": "reviewer2"}, "createdAt": "2026-07-17T12:30:00Z"}
                                        ]
                                    }
                                },
                                {
                                    "id": "thread-3",
                                    "isResolved": False,
                                    "path": "file3.py",
                                    "subjectType": "FILE",
                                    "startLine": None,
                                    "line": 1,
                                    "comments": {
                                        "nodes": [
                                            {"id": "comment-3", "body": "File comment", "author": {"login": "reviewer3"}, "createdAt": "2026-07-17T12:40:00Z"}
                                        ]
                                    }
                                },
                                {
                                    "id": "thread-4",
                                    "isResolved": False,
                                    "path": "file4.py",
                                    "subjectType": "LINE",
                                    "isOutdated": True,
                                    "startLine": None,
                                    "line": None,
                                    "originalLine": 39,
                                    "comments": {
                                        "nodes": [
                                            {"id": "comment-4", "body": "Outdated line comment", "author": {"login": "reviewer4"}, "createdAt": "2026-07-17T12:45:00Z"}
                                        ]
                                    }
                                },
                                {
                                    "id": "thread-5",
                                    "isResolved": False,
                                    "path": "file5.py",
                                    "subjectType": "LINE",
                                    "isOutdated": True,
                                    "startLine": None,
                                    "line": None,
                                    "originalStartLine": 176,
                                    "originalLine": 185,
                                    "comments": {
                                        "nodes": [
                                            {"id": "comment-5", "body": "Outdated range comment", "author": {"login": "reviewer5"}, "createdAt": "2026-07-17T12:50:00Z"}
                                        ]
                                    }
                                }
                            ]
                        }
                    }
                }
            }
        }

        # Mock argparse arguments
        args = MagicMock()
        args.pr = 42
        args.all = False
        args.path = None
        args.author = None
        args.repo = None

        with patch('sys.stdout') as mock_stdout:
            review.action_list(args)
            
            # Extract all printed strings
            printed_calls = [call[0][0] for call in mock_stdout.write.call_args_list]
            printed_str = "".join(printed_calls)
            
            # Check range printing
            self.assertIn("File: file1.py:L5-L10", printed_str)
            # Check single line printing
            self.assertIn("File: file2.py:20", printed_str)
            # Check file-level comment printing (should ignore default line 1 and output filename only)
            self.assertIn("File: file3.py", printed_str)
            self.assertNotIn("file3.py:1", printed_str)
            # Check outdated line comment
            self.assertIn("File: file4.py:39 (line outdated)", printed_str)
            # Check outdated range comment
            self.assertIn("File: file5.py:L176-L185 (range outdated)", printed_str)

    #endregion

    #region Test cases for Action: Resolve
    @patch('review.get_pr_number')
    @patch('review.get_repo_owner_and_name')
    @patch('review.run_graphql')
    def test_action_resolve_without_message(self, mock_run_graphql, mock_get_repo, mock_get_pr):
        mock_get_repo.return_value = ("NateScarlet", "skills")
        mock_get_pr.return_value = 42

        # First call: resolveReviewThread mutation
        # Second call: query for unresolved threads count with latest comment createdAt
        mock_run_graphql.side_effect = [
            {"data": {"resolveReviewThread": {"thread": {"id": "thread-1", "isResolved": True}}}},
            {"data": {"repository": {"pullRequest": {"reviewThreads": {"nodes": [
                {"id": "thread-2", "isResolved": False, "comments": {"nodes": [{"createdAt": "2026-07-17T12:00:00Z"}]}},
                {"id": "thread-3", "isResolved": False, "comments": {"nodes": [{"createdAt": "2026-07-17T14:00:00Z"}]}}
            ]}}}}}
        ]

        args = MagicMock()
        args.thread_id = "thread-1"
        args.message = None
        args.pr = None
        args.repo = None

        review.action_resolve(args)

        # Should call resolveReviewThread and then query unresolved threads
        self.assertEqual(mock_run_graphql.call_count, 2)
        called_query = mock_run_graphql.call_args_list[0][0][0]
        self.assertIn("resolveReviewThread", called_query)
        self.assertEqual(mock_run_graphql.call_args_list[0][0][1], {"threadId": "thread-1"})

    @patch('review.get_pr_number')
    @patch('review.get_repo_owner_and_name')
    @patch('review.run_graphql')
    def test_action_resolve_with_message(self, mock_run_graphql, mock_get_repo, mock_get_pr):
        mock_get_repo.return_value = ("NateScarlet", "skills")
        mock_get_pr.return_value = 42

        # Three calls: reply, resolve, query unresolved
        mock_run_graphql.side_effect = [
            {"data": {"addPullRequestReviewThreadReply": {"comment": {"id": "comment-1"}}}},
            {"data": {"resolveReviewThread": {"thread": {"id": "thread-1", "isResolved": True}}}},
            {"data": {"repository": {"pullRequest": {"reviewThreads": {"nodes": []}}}}}
        ]

        args = MagicMock()
        args.thread_id = "thread-1"
        args.message = "Addressed in code"
        args.pr = None
        args.repo = None

        review.action_resolve(args)

        # Should call addPullRequestReviewThreadReply, then resolveReviewThread, then query unresolved
        self.assertEqual(mock_run_graphql.call_count, 3)

        # First call is reply
        first_call_args = mock_run_graphql.call_args_list[0]
        self.assertIn("addPullRequestReviewThreadReply", first_call_args[0][0])
        self.assertEqual(first_call_args[0][1], {"threadId": "thread-1", "body": "🤖 Addressed in code"})

        # Second call is resolve
        second_call_args = mock_run_graphql.call_args_list[1]
        self.assertIn("resolveReviewThread", second_call_args[0][0])
        self.assertEqual(second_call_args[0][1], {"threadId": "thread-1"})
    #endregion

    #region Test cases for Action: Overview

    @patch('review.run_graphql')
    @patch('review.get_repo_owner_and_name')
    def test_action_overview(self, mock_get_repo, mock_run_graphql):
        mock_get_repo.return_value = ("NateScarlet", "skills")

        mock_run_graphql.return_value = {
            "data": {
                "repository": {
                    "pullRequest": {
                        "body": "This is a PR description",
                        "comments": {
                            "nodes": [
                                {
                                    "id": "global-1",
                                    "body": "Please also update the docs",
                                    "author": {"login": "reviewer1"},
                                    "createdAt": "2026-07-17T10:00:00Z"
                                }
                            ]
                        },
                        "reviewThreads": {
                            "nodes": [
                                {
                                    "id": "thread-1",
                                    "isResolved": False,
                                    "path": "file1.py",
                                    "startLine": 5,
                                    "line": 10,
                                    "comments": {
                                        "nodes": [
                                            {"id": "comment-1", "body": "Fix this bug", "author": {"login": "reviewer1"}, "createdAt": "2026-07-17T12:00:00Z"}
                                        ]
                                    }
                                }
                            ]
                        }
                    }
                }
            }
        }

        args = MagicMock()
        args.pr = 42
        args.all = False
        args.path = None
        args.author = None
        args.repo = None

        with patch('sys.stdout') as mock_stdout:
            review.action_overview(args)

            printed_calls = [call[0][0] for call in mock_stdout.write.call_args_list]
            printed_str = "".join(printed_calls)

            # Check PR description is present
            self.assertIn("=== PR Description ===", printed_str)
            self.assertIn("This is a PR description", printed_str)

            # Check global comments section
            self.assertIn("=== PR Global Comments ===", printed_str)
            self.assertIn("Please also update the docs", printed_str)

            # Check inline review threads section
            self.assertIn("=== Inline Review Threads ===", printed_str)
            self.assertIn("File: file1.py:L5-L10", printed_str)

    #endregion

    #region Test cases for Todo File Parsing

    def _write_todo(self, content):
        fd, path = tempfile.mkstemp(suffix=".md", text=True)
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(content)
        self.addCleanup(os.remove, path)
        return path

    def test_parse_todo_file_basic(self):
        todo = (
            "resolve PRRT_abc123\n"
            "Addressed in commit 8a1b2c3.\n"
            "\n"
            "Refactored the loop.\n"
            "---\n"
            "unresolve PRRT_def456\n"
            "---\n"
            "resolve PRRT_ghi789\n"
        )
        path = self._write_todo(todo)
        plan = review.parse_todo_file(path)

        self.assertEqual(len(plan), 3)
        self.assertEqual(plan[0]["action"], "resolve")
        self.assertEqual(plan[0]["thread_id"], "PRRT_abc123")
        self.assertEqual(plan[0]["message"], "Addressed in commit 8a1b2c3.\n\nRefactored the loop.")
        self.assertEqual(plan[1]["action"], "unresolve")
        self.assertEqual(plan[1]["thread_id"], "PRRT_def456")
        self.assertIsNone(plan[1]["message"])
        self.assertEqual(plan[2]["action"], "resolve")
        self.assertEqual(plan[2]["thread_id"], "PRRT_ghi789")
        self.assertIsNone(plan[2]["message"])

    def test_parse_todo_file_escaped_separator(self):
        todo = "resolve PRRT_1\nline1\n\\---\nline2\n"
        path = self._write_todo(todo)
        plan = review.parse_todo_file(path)

        self.assertEqual(len(plan), 1)
        self.assertEqual(plan[0]["message"], "line1\n---\nline2")

    def test_parse_todo_file_comment(self):
        todo = (
            "comment PRRT_abc123\n"
            "Thanks for the feedback, will fix.\n"
            "---\n"
            "resolve PRRT_def456\n"
        )
        path = self._write_todo(todo)
        plan = review.parse_todo_file(path)

        self.assertEqual(len(plan), 2)
        self.assertEqual(plan[0]["action"], "comment")
        self.assertEqual(plan[0]["thread_id"], "PRRT_abc123")
        self.assertEqual(plan[0]["message"], "Thanks for the feedback, will fix.")
        self.assertEqual(plan[1]["action"], "resolve")

    def test_parse_todo_file_comment_without_message_exits(self):
        todo = "comment PRRT_1\n"
        path = self._write_todo(todo)
        with self.assertRaises(SystemExit):
            review.parse_todo_file(path)

    def test_parse_todo_file_missing_file(self):
        with self.assertRaises(SystemExit):
            review.parse_todo_file(os.path.join(tempfile.gettempdir(), "does_not_exist_xyz.md"))

    def test_parse_todo_file_unknown_action(self):
        todo = "invalid PRRT_1\n"
        path = self._write_todo(todo)
        with self.assertRaises(SystemExit):
            review.parse_todo_file(path)

    #endregion

    #region Test cases for Action: Apply

    @patch('review.get_pr_number')
    @patch('review.get_repo_owner_and_name')
    @patch('review.run_graphql')
    @patch('review.parse_todo_file')
    def test_action_apply_batches_mutation(self, mock_parse, mock_run_graphql, mock_get_repo, mock_get_pr):
        mock_get_repo.return_value = ("NateScarlet", "skills")
        mock_get_pr.return_value = 42
        mock_parse.return_value = [
            {"action": "resolve", "thread_id": "thread-1", "message": "Fixed"},
            {"action": "unresolve", "thread_id": "thread-2", "message": None},
            {"action": "comment", "thread_id": "thread-3", "message": "Noted"},
            {"action": "resolve", "thread_id": "thread-4", "message": None},
        ]
        # First call: batched mutation; second call: remaining summary query
        mock_run_graphql.side_effect = [
            {"data": {
                "reply_0": {"comment": {"id": "c1"}},
                "resolve_0": {"thread": {"id": "thread-1", "isResolved": True}},
                "unresolve_1": {"thread": {"id": "thread-2", "isResolved": False}},
                "comment_2": {"comment": {"id": "c2"}},
                "resolve_3": {"thread": {"id": "thread-4", "isResolved": True}},
            }},
            {"data": {"repository": {"pullRequest": {"reviewThreads": {"nodes": []}}}}},
        ]

        args = MagicMock()
        args.todo_file = "todo.md"
        args.pr = None
        args.repo = None

        review.action_apply(args)

        # Batched mutation is a single GraphQL call containing all aliases
        self.assertEqual(mock_run_graphql.call_count, 2)
        mutation, variables = mock_run_graphql.call_args_list[0][0]
        self.assertIn("reply_0", mutation)
        self.assertIn("resolve_0", mutation)
        self.assertIn("unresolve_1", mutation)
        self.assertIn("comment_2", mutation)
        self.assertNotIn("resolve_2", mutation)
        self.assertIn("resolve_3", mutation)
        self.assertIn("addPullRequestReviewThreadReply", mutation)
        self.assertIn("resolveReviewThread", mutation)
        self.assertIn("unresolveReviewThread", mutation)
        self.assertEqual(variables["body0"], "🤖 Fixed")
        self.assertEqual(variables["body2"], "🤖 Noted")
        self.assertEqual(variables["tid3"], "thread-4")

    @patch('review.get_pr_number')
    @patch('review.get_repo_owner_and_name')
    @patch('review.run_graphql')
    @patch('review.parse_todo_file')
    def test_action_apply_empty_plan_exits(self, mock_parse, mock_run_graphql, mock_get_repo, mock_get_pr):
        mock_get_repo.return_value = ("NateScarlet", "skills")
        mock_parse.return_value = []
        args = MagicMock()
        args.todo_file = "todo.md"
        args.pr = None
        args.repo = None

        with self.assertRaises(SystemExit):
            review.action_apply(args)
        mock_run_graphql.assert_not_called()

    @patch('review.get_pr_number')
    @patch('review.get_repo_owner_and_name')
    @patch('review.run_graphql')
    @patch('review.parse_todo_file')
    def test_action_apply_prints_plan_on_error(self, mock_parse, mock_run_graphql, mock_get_repo, mock_get_pr):
        mock_get_repo.return_value = ("NateScarlet", "skills")
        mock_get_pr.return_value = 42
        mock_parse.return_value = [
            {"action": "resolve", "thread_id": "PRRT_abc", "message": "Fixed it"},
            {"action": "comment", "thread_id": "PRRT_def", "message": "Will look into this"},
        ]
        mock_run_graphql.side_effect = RuntimeError("GraphQL returned errors:\nboom")

        args = MagicMock()
        args.todo_file = "todo.md"
        args.pr = None
        args.repo = None

        with patch('sys.stderr') as mock_stderr:
            with self.assertRaises(SystemExit):
                review.action_apply(args)
            written = "".join(call[0][0] for call in mock_stderr.write.call_args_list)

        # Should list each planned operation so the caller can verify what may have been applied
        self.assertIn("PRRT_abc", written)
        self.assertIn("PRRT_def", written)
        self.assertIn("resolve PRRT_abc", written)
        self.assertIn("comment PRRT_def", written)
        # Should warn against blindly re-running apply to avoid duplicate replies
        self.assertIn("do not re-run", written.lower())

    #endregion

    #region Test cases for rate limit handling

    @patch('review.time.sleep')
    @patch('review.run_cmd')
    def test_run_graphql_throttles_before_request(self, mock_run_cmd, mock_sleep):
        mock_run_cmd.return_value = '{"data": {}}'

        review.run_graphql("query { viewer { login } }")

        mock_sleep.assert_called()
        mock_run_cmd.assert_called_once()

    @patch('review.time.sleep')
    @patch('review.run_cmd')
    def test_run_graphql_retries_on_cli_rate_limit_error(self, mock_run_cmd, mock_sleep):
        mock_run_cmd.side_effect = [
            RuntimeError("gh: HTTP 403: rate limit exceeded\nTry again in a minute."),
            '{"data": {}}',
        ]

        result = review.run_graphql("query { viewer { login } }")

        self.assertEqual(result, {"data": {}})
        self.assertEqual(mock_run_cmd.call_count, 2)
        self.assertEqual(mock_sleep.call_count, 2)

    @patch('review.time.sleep')
    @patch('review.run_cmd')
    def test_run_graphql_retries_on_graphql_rate_limited_error(self, mock_run_cmd, mock_sleep):
        mock_run_cmd.side_effect = [
            json.dumps({"errors": [{"type": "RATE_LIMITED", "message": "API rate limit exceeded"}]}),
            '{"data": {}}',
        ]

        result = review.run_graphql("query { viewer { login } }")

        self.assertEqual(result, {"data": {}})
        self.assertEqual(mock_run_cmd.call_count, 2)

    @patch('review.time.sleep')
    @patch('review.run_cmd')
    def test_run_graphql_no_retry_on_non_rate_limit_error(self, mock_run_cmd, mock_sleep):
        mock_run_cmd.side_effect = RuntimeError("gh: Not Found (HTTP 404)")

        with self.assertRaises(RuntimeError):
            review.run_graphql("query { viewer { login } }")

        mock_run_cmd.assert_called_once()
        mock_sleep.assert_called_once()

    @patch('review.time.sleep')
    @patch('review.run_cmd')
    def test_run_graphql_gives_up_after_max_retries(self, mock_run_cmd, mock_sleep):
        mock_run_cmd.side_effect = RuntimeError("gh: HTTP 429: too many requests")

        with patch.object(review, 'MAX_RETRIES', 3):
            with self.assertRaises(RuntimeError):
                review.run_graphql("query { viewer { login } }")

        self.assertEqual(mock_run_cmd.call_count, 4)

    #endregion

if __name__ == "__main__":
    unittest.main()
