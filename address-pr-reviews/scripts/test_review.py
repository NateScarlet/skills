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

    #region Test cases for Re-request Review

    @patch('review.get_pr_number')
    @patch('review.get_repo_owner_and_name')
    @patch('review.run_graphql')
    def test_action_rerequest_auto_collects_reviewers(self, mock_run_graphql, mock_get_repo, mock_get_pr):
        mock_get_repo.return_value = ("NateScarlet", "skills")
        mock_get_pr.return_value = 42

        # 当前账号（NateScarlet）会被排除；reviewer1 出现在 unresolved 线程里应被收集
        mock_run_graphql.side_effect = [
            # 第一次查询 PR 上下文
            {"data": {"repository": {"pullRequest": {
                "id": "PR_1",
                "author": {"login": "author1"},
                "reviewThreads": {"nodes": [
                    {"id": "t1", "isResolved": False, "comments": {"nodes": [
                        {"author": {"login": "reviewer1"}},
                        {"author": {"login": "NateScarlet"}},
                    ]}},
                    {"id": "t2", "isResolved": True, "comments": {"nodes": [
                        {"author": {"login": "reviewer1"}}
                    ]}},
                ]}
            }}}},
            # 第二次触发 requestReviewsByLogin
            {"data": {"requestReviewsByLogin": {"pullRequest": {"id": "PR_1"}}}},
            # 第三次查询剩余未解决线程摘要
            {"data": {"repository": {"pullRequest": {"reviewThreads": {"nodes": []}}}}},
        ]

        with patch('review.get_current_user_login') as mock_user:
            mock_user.return_value = "NateScarlet"
            args = MagicMock()
            args.pr = None
            args.repo = None
            args.reviewer = None
            review.action_rerequest(args)

        # reviewer1 被收集，NateScarlet（当前账号）与 author1（PR 作者）都被排除
        self.assertEqual(mock_run_graphql.call_count, 3)
        context_query, _ = mock_run_graphql.call_args_list[0][0]
        self.assertIn("reviewThreads", context_query)
        self.assertNotIn("requestReviewsByLogin", context_query)
        # 第二次调用才是 requestReviewsByLogin
        rerequest_mutation, rerequest_variables = mock_run_graphql.call_args_list[1][0]
        self.assertIn("requestReviewsByLogin", rerequest_mutation)
        self.assertEqual(rerequest_variables["pullRequestId"], "PR_1")
        self.assertEqual(rerequest_variables["userLogins"], ["reviewer1"])

    @patch('review.get_pr_number')
    @patch('review.get_repo_owner_and_name')
    @patch('review.run_graphql')
    def test_action_rerequest_explicit_reviewer_appended(self, mock_run_graphql, mock_get_repo, mock_get_pr):
        mock_get_repo.return_value = ("NateScarlet", "skills")
        mock_get_pr.return_value = 42

        mock_run_graphql.side_effect = [
            {"data": {"repository": {"pullRequest": {
                "id": "PR_1",
                "author": {"login": "author1"},
                "reviewThreads": {"nodes": []}
            }}}},
            {"data": {"requestReviewsByLogin": {"pullRequest": {"id": "PR_1"}}}},
            {"data": {"repository": {"pullRequest": {"reviewThreads": {"nodes": []}}}}},
        ]

        with patch('review.get_current_user_login') as mock_user:
            mock_user.return_value = "NateScarlet"
            args = MagicMock()
            args.pr = None
            args.repo = None
            args.reviewer = ["reviewerX", "reviewerX", "reviewerY"]
            review.action_rerequest(args)

        mutation, variables = mock_run_graphql.call_args_list[1][0]
        self.assertEqual(variables["userLogins"], ["reviewerX", "reviewerY"])

    @patch('review.get_pr_number')
    @patch('review.get_repo_owner_and_name')
    @patch('review.run_graphql')
    def test_action_rerequest_no_reviewers_exits(self, mock_run_graphql, mock_get_repo, mock_get_pr):
        mock_get_repo.return_value = ("NateScarlet", "skills")
        mock_get_pr.return_value = 42

        mock_run_graphql.return_value = {"data": {"repository": {"pullRequest": {
            "id": "PR_1",
            "author": {"login": "author1"},
            "reviewThreads": {"nodes": []}
        }}}}

        with patch('review.get_current_user_login') as mock_user:
            mock_user.return_value = "NateScarlet"
            args = MagicMock()
            args.pr = None
            args.repo = None
            args.reviewer = None
            with self.assertRaises(SystemExit):
                review.action_rerequest(args)

        # 无 reviewer 时不应触发 requestReviewsByLogin
        self.assertEqual(mock_run_graphql.call_count, 1)

    #endregion

    #region Test cases for Action: Overview

    @patch('review.get_shown_thread_ids')
    @patch('review.run_graphql')
    @patch('review.get_repo_owner_and_name')
    def test_action_overview(self, mock_get_repo, mock_run_graphql, mock_shown):
        mock_get_repo.return_value = ("NateScarlet", "skills")
        mock_shown.return_value = set()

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

    @patch('review.get_shown_thread_ids')
    @patch('review.run_graphql')
    @patch('review.get_repo_owner_and_name')
    def test_action_overview_omits_shown_threads_by_default(self, mock_get_repo, mock_run_graphql, mock_shown):
        mock_get_repo.return_value = ("NateScarlet", "skills")
        # thread-1 已在本会话显示过，应被默认省略；thread-2 未显示，应保留
        mock_shown.return_value = {"thread-1"}

        def _thread(tid):
            return {
                "id": tid,
                "isResolved": False,
                "path": "file.py",
                "startLine": None,
                "line": 1,
                "comments": {"nodes": [{"id": f"c-{tid}", "body": "review", "author": {"login": "reviewer"}, "createdAt": "2026-07-17T12:00:00Z"}]}
            }

        mock_run_graphql.return_value = {
            "data": {"repository": {"pullRequest": {
                "body": "desc",
                "comments": {"nodes": []},
                "reviewThreads": {"nodes": [_thread("thread-1"), _thread("thread-2")]}
            }}}
        }

        args = MagicMock()
        args.pr = 42
        args.all = False
        args.path = None
        args.author = None
        args.repo = None

        with patch('sys.stdout') as mock_stdout:
            review.action_overview(args)
            printed_str = "".join(c[0][0] for c in mock_stdout.write.call_args_list)

        # 已显示的 thread-1 被省略，未显示的 thread-2 保留
        self.assertNotIn("ID:   thread-1", printed_str)
        self.assertIn("ID:   thread-2", printed_str)
        self.assertIn("already shown this session", printed_str)

    def test_get_shown_thread_ids_empty_without_env(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(review.get_shown_thread_ids(), set())

    @patch('review.os.path.exists', return_value=True)
    @patch('review.read_session_jsonl')
    def test_get_shown_thread_ids_parses_ids(self, mock_read, mock_exists):
        # read_session_jsonl 返回逐事件对象；仅 tool/result 的嵌套 text 被扫描（ID 行来自命令输出）
        mock_read.return_value = [
            {"type": "tool/result", "data": {"message": {"content": [
                {"content": [{"type": "text", "text": "=== Inline Review Threads ===\nID:   PRRT_abc123\nFile: a.py\n"}]},
            ]}}},
            {"type": "tool/result", "data": {"message": {"content": [
                {"content": [{"type": "text", "text": "ID:   PRRT_def456\nFile: b.py\n"}]},
            ]}}},
            {"type": "assistant/message", "data": {"message": {"content": [
                {"type": "text", "text": "ID:   PRRT_IGNORED\nThis is assistant text, not a tool output.\n"}]}},
            },
            {"type": "user/message", "data": {"content": "no thread id here"}},
        ]
        with patch.dict(os.environ, {review.SESSION_JSONL_ENV: "C:/fake/session.jsonl.zstd"}, clear=True):
            self.assertEqual(review.get_shown_thread_ids(), {"PRRT_abc123", "PRRT_def456"})

    def test_omit_shown_threads_filters(self):
        threads = [{"id": "t1"}, {"id": "t2"}, {"id": "t3"}]
        args = MagicMock()
        args.all = False
        visible, omitted = review.omit_shown_threads(threads, {"t1"}, args)
        self.assertEqual([t["id"] for t in visible], ["t2", "t3"])
        self.assertTrue(omitted)

    def test_omit_shown_threads_all_flag_keeps_all(self):
        threads = [{"id": "t1"}, {"id": "t2"}]
        args = MagicMock()
        args.all = True
        visible, omitted = review.omit_shown_threads(threads, {"t1"}, args)
        self.assertEqual([t["id"] for t in visible], ["t1", "t2"])
        self.assertFalse(omitted)

    def test_omit_shown_threads_no_overlap_no_omit(self):
        threads = [{"id": "t1"}]
        args = MagicMock()
        args.all = False
        visible, omitted = review.omit_shown_threads(threads, {"zzz"}, args)
        self.assertEqual([t["id"] for t in visible], ["t1"])
        self.assertFalse(omitted)

    #endregion

    #region Test cases for Session History reading

    @patch('review.zstandard', None)
    def test_read_session_jsonl_missing_dependency_exits(self):
        with patch('sys.stderr') as mock_stderr:
            with self.assertRaises(SystemExit):
                review.read_session_jsonl("C:/fake/session.jsonl.zstd")
            self.assertIn("zstandard", "".join(c[0][0] for c in mock_stderr.write.call_args_list))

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
            "comment PRRT_abc123\n"
            "Addressed in commit 8a1b2c3.\n"
            "\n"
            "Refactored the loop.\n"
            "---\n"
            "comment PRRT_def456\n"
            "Thanks for the suggestion.\n"
            "---\n"
            "comment PRRT_ghi789\n"
            "Will look into this.\n"
        )
        path = self._write_todo(todo)
        plan = review.parse_todo_file(path)

        self.assertEqual(len(plan), 3)
        self.assertEqual(plan[0]["action"], "comment")
        self.assertEqual(plan[0]["thread_id"], "PRRT_abc123")
        self.assertEqual(plan[0]["message"], "Addressed in commit 8a1b2c3.\n\nRefactored the loop.")
        self.assertEqual(plan[1]["action"], "comment")
        self.assertEqual(plan[1]["thread_id"], "PRRT_def456")
        self.assertEqual(plan[1]["message"], "Thanks for the suggestion.")
        self.assertEqual(plan[2]["action"], "comment")
        self.assertEqual(plan[2]["thread_id"], "PRRT_ghi789")
        self.assertEqual(plan[2]["message"], "Will look into this.")

    def test_parse_todo_file_escaped_separator(self):
        todo = "comment PRRT_1\nline1\n\\---\nline2\n"
        path = self._write_todo(todo)
        plan = review.parse_todo_file(path)

        self.assertEqual(len(plan), 1)
        self.assertEqual(plan[0]["message"], "line1\n---\nline2")

    def test_parse_todo_file_comment(self):
        todo = (
            "comment PRRT_abc123\n"
            "Thanks for the feedback, will fix.\n"
            "---\n"
            "comment PRRT_def456\n"
            "Also addressed.\n"
        )
        path = self._write_todo(todo)
        plan = review.parse_todo_file(path)

        self.assertEqual(len(plan), 2)
        self.assertEqual(plan[0]["action"], "comment")
        self.assertEqual(plan[0]["thread_id"], "PRRT_abc123")
        self.assertEqual(plan[0]["message"], "Thanks for the feedback, will fix.")
        self.assertEqual(plan[1]["action"], "comment")
        self.assertEqual(plan[1]["thread_id"], "PRRT_def456")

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

    def test_parse_todo_file_rejects_resolve(self):
        # 不再支持 resolve/unresolve；旧指令应被拒绝而不是默默忽略
        todo = "resolve PRRT_1\nFixed.\n"
        path = self._write_todo(todo)
        with self.assertRaises(SystemExit):
            review.parse_todo_file(path)

    def test_parse_todo_file_rejects_unresolve(self):
        todo = "unresolve PRRT_1\n"
        path = self._write_todo(todo)
        with self.assertRaises(SystemExit):
            review.parse_todo_file(path)

    #endregion

    #region Test cases for Action: Apply

    @patch('review.get_current_user_login')
    @patch('review.get_pr_number')
    @patch('review.get_repo_owner_and_name')
    @patch('review.run_graphql')
    @patch('review.parse_todo_file')
    def test_action_apply_batches_comment_mutations_and_rerequests(self, mock_parse, mock_run_graphql, mock_get_repo, mock_get_pr, mock_get_user):
        mock_get_repo.return_value = ("NateScarlet", "skills")
        mock_get_pr.return_value = 42
        mock_get_user.return_value = "NateScarlet"
        mock_parse.return_value = [
            {"action": "comment", "thread_id": "thread-1", "message": "Fixed"},
            {"action": "comment", "thread_id": "thread-2", "message": "Noted"},
        ]
        # 四次调用：批量回复 mutation → reviewer 上下文查询 → requestReviewsByLogin → 剩余摘要查询
        mock_run_graphql.side_effect = [
            {"data": {
                "reply_0": {"comment": {"id": "c1"}},
                "reply_1": {"comment": {"id": "c2"}},
            }},
            {"data": {"repository": {"pullRequest": {
                "id": "PR_1",
                "author": {"login": "author1"},
                "reviewThreads": {"nodes": [
                    {"id": "t1", "isResolved": False, "comments": {"nodes": [
                        {"author": {"login": "reviewer1"}}
                    ]}},
                ]}
            }}}},
            {"data": {"requestReviewsByLogin": {"pullRequest": {"id": "PR_1"}}}},
            {"data": {"repository": {"pullRequest": {"reviewThreads": {"nodes": []}}}}},
        ]

        args = MagicMock()
        args.todo_file = "todo.md"
        args.pr = None
        args.repo = None

        review.action_apply(args)

        # 批量回复是单个 batched GraphQL call，alias 为 reply_N；不得再出现 resolve/unresolve
        self.assertEqual(mock_run_graphql.call_count, 4)
        mutation, variables = mock_run_graphql.call_args_list[0][0]
        self.assertIn("reply_0", mutation)
        self.assertIn("reply_1", mutation)
        self.assertIn("addPullRequestReviewThreadReply", mutation)
        self.assertNotIn("resolveReviewThread", mutation)
        self.assertNotIn("unresolveReviewThread", mutation)
        self.assertEqual(variables["body0"], "🤖 Fixed")
        self.assertEqual(variables["body1"], "🤖 Noted")
        self.assertEqual(variables["tid1"], "thread-2")

        # 第三条调用是 requestReviewsByLogin，带着自动收集的 reviewer
        rerequest_mutation, rerequest_variables = mock_run_graphql.call_args_list[2][0]
        self.assertIn("requestReviewsByLogin", rerequest_mutation)
        self.assertEqual(rerequest_variables["pullRequestId"], "PR_1")
        self.assertEqual(rerequest_variables["userLogins"], ["reviewer1"])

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
            {"action": "comment", "thread_id": "PRRT_abc", "message": "Fixed it"},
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
        self.assertIn("comment PRRT_abc", written)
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

class TestNewFeedbackDetection(unittest.TestCase):
    """工作期间新增反馈检测：通过纯函数接缝验证，不依赖 GraphQL/会话历史实现细节。"""

    #region Fixtures

    def _comment(self, cid, body, created, author="reviewer"):
        return {"id": cid, "body": body, "author": {"login": author}, "createdAt": created}

    def _thread(self, tid, comments, path="file.py", line=10, **extra):
        thread = {"id": tid, "path": path, "line": line, "comments": {"nodes": comments}}
        thread.update(extra)
        return thread

    #endregion

    #region Seam 1: _collect_new_feedback

    def test_collect_no_new_when_all_comments_precede_baseline(self):
        threads = [self._thread("t1", [self._comment("c1", "Fix this", "2026-01-01T10:00:00Z")])]
        items = review._collect_new_feedback(threads, [], "2026-01-01T12:00:00Z")
        self.assertEqual(items, [])

    def test_collect_new_inline_comment_reports_identity_location_author_time_body(self):
        comment = self._comment("c1", "Fix this bug", "2026-01-01T13:00:00Z")
        threads = [self._thread("t1", [comment], path="a.py", line=5)]
        items = review._collect_new_feedback(threads, [], "2026-01-01T12:00:00Z")
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertEqual(item["kind"], "inline")
        self.assertEqual(item["thread_id"], "t1")
        self.assertEqual(item["id"], "c1")
        self.assertEqual(item["location"], "a.py:5")
        self.assertEqual(item["author"], "reviewer")
        self.assertEqual(item["createdAt"], "2026-01-01T13:00:00Z")
        self.assertEqual(item["body"], "Fix this bug")

    def test_collect_comment_appended_to_existing_thread_is_new(self):
        old = self._comment("c0", "Old review note", "2026-01-01T09:00:00Z")
        appended = self._comment("c1", "Additional note", "2026-01-01T13:00:00Z")
        threads = [self._thread("t1", [old, appended])]
        items = review._collect_new_feedback(threads, [], "2026-01-01T12:00:00Z")
        self.assertEqual([i["id"] for i in items], ["c1"])

    def test_collect_inline_thread_with_later_robot_reply_is_processed(self):
        feedback = self._comment("c1", "Please fix", "2026-01-01T13:00:00Z")
        reply = self._comment("c2", "🤖 Fixed in commit abc.", "2026-01-01T14:00:00Z", author="NateScarlet")
        threads = [self._thread("t1", [feedback, reply])]
        items = review._collect_new_feedback(threads, [], "2026-01-01T12:00:00Z")
        self.assertEqual(items, [])

    def test_collect_resolved_status_does_not_suppress_reminder(self):
        feedback = self._comment("c1", "Please fix", "2026-01-01T13:00:00Z")
        threads = [self._thread("t1", [feedback], isResolved=True)]
        items = review._collect_new_feedback(threads, [], "2026-01-01T12:00:00Z")
        self.assertEqual(len(items), 1)

    def test_collect_global_comment_new_and_processed(self):
        # g0 已有 🤖 回复且该回复早于基线；g2 是基线之后新增且无 🤖 回复
        processed = self._comment("g0", "Old request", "2026-01-01T10:00:00Z")
        processed_reply = self._comment("g1", "🤖 Done.", "2026-01-01T11:00:00Z", author="NateScarlet")
        new_global = self._comment("g2", "Docs please", "2026-01-01T13:00:00Z", author="reviewer2")
        items = review._collect_new_feedback([], [processed, processed_reply, new_global], "2026-01-01T12:00:00Z")
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertEqual(item["kind"], "global")
        self.assertEqual(item["id"], "g2")
        self.assertEqual(item["location"], "")
        self.assertEqual(item["author"], "reviewer2")

    def test_collect_author_comment_without_prefix_is_not_processed(self):
        # PR author 自己不带 🤖 的评论不能把早先反馈标记为「已处理」，因此 g1 仍须提醒
        feedback = self._comment("g1", "Fix this", "2026-01-01T13:00:00Z")
        author_comment = self._comment("g2", "I will handle it later", "2026-01-01T14:00:00Z", author="author1")
        items = review._collect_new_feedback([], [feedback, author_comment], "2026-01-01T12:00:00Z")
        self.assertIn("g1", [i["id"] for i in items])

    def test_collect_assistant_own_robot_comment_is_not_feedback(self):
        robot = self._comment("c1", "🤖 FYI", "2026-01-01T13:00:00Z", author="NateScarlet")
        items = review._collect_new_feedback([self._thread("t1", [robot])], [], "2026-01-01T12:00:00Z")
        self.assertEqual(items, [])

    #endregion

    #region Seam 2: _report_new_feedback

    def _reported_output(self, items):
        with patch('sys.stdout') as mock_stdout:
            review._report_new_feedback(items)
        return "".join(c[0][0] for c in mock_stdout.write.call_args_list)

    def test_report_inline_contains_identifier_path_author_time_and_body(self):
        items = [{
            "kind": "inline", "thread_id": "PRRT_t1", "id": "PRRC_c1",
            "location": "src/app.py:L12-L20", "author": "reviewer1",
            "createdAt": "2026-01-01T13:00:00Z", "body": "Please fix the off-by-one error here.",
        }]
        out = self._reported_output(items)
        self.assertIn("PRRT_t1", out)
        self.assertIn("PRRC_c1", out)
        self.assertIn("src/app.py:L12-L20", out)
        self.assertIn("reviewer1", out)
        self.assertIn("2026-01-01T13:00:00Z", out)
        self.assertIn("Please fix the off-by-one error here.", out)

    def test_report_global_contains_identifier_author_time_and_body(self):
        items = [{
            "kind": "global", "thread_id": None, "id": "GC_g1",
            "location": "", "author": "reviewer2",
            "createdAt": "2026-01-01T14:00:00Z", "body": "Update the docs too.",
        }]
        out = self._reported_output(items)
        self.assertIn("GC_g1", out)
        self.assertIn("reviewer2", out)
        self.assertIn("2026-01-01T14:00:00Z", out)
        self.assertIn("Update the docs too.", out)

    def test_report_contains_continue_until_no_new_instruction(self):
        out = self._reported_output([{
            "kind": "inline", "thread_id": "t1", "id": "c1", "location": "a.py:1",
            "author": "reviewer", "createdAt": "2026-01-01T13:00:00Z", "body": "Fix",
        }])
        lowered = out.lower()
        self.assertIn("new feedback", lowered)
        self.assertIn("continue", lowered)
        self.assertIn("until no new", lowered)

    def test_report_empty_items_prints_nothing(self):
        self.assertEqual(self._reported_output([]), "")

    #endregion

    #region Seam 3: session history baseline & degradation

    def test_session_history_unavailable_without_env(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(review.session_history_available())

    @patch('review.os.path.exists', return_value=True)
    def test_session_history_available_with_env_and_existing_file(self, mock_exists):
        with patch.dict(os.environ, {review.SESSION_JSONL_ENV: "C:/fake/session.jsonl.zstd"}, clear=True):
            self.assertTrue(review.session_history_available())

    @patch('review.os.path.exists', return_value=False)
    def test_session_history_unavailable_when_file_missing(self, mock_exists):
        with patch.dict(os.environ, {review.SESSION_JSONL_ENV: "C:/fake/session.jsonl.zstd"}, clear=True):
            self.assertFalse(review.session_history_available())

    def test_get_feedback_baseline_none_without_env(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(review.get_feedback_baseline())

    @patch('review.session_history_available', return_value=True)
    @patch('review.read_session_jsonl')
    def test_get_feedback_baseline_uses_first_marker_in_tool_results(self, mock_read, mock_available):
        mock_read.return_value = [
            {"type": "tool/result", "data": {"text": "[Feedback baseline: 2026-01-01T10:00:00Z]"}},
            {"type": "tool/result", "data": {"text": "[Feedback baseline: 2026-01-02T10:00:00Z]"}},
        ]
        with patch.dict(os.environ, {review.SESSION_JSONL_ENV: "C:/fake/session.jsonl.zstd"}, clear=True):
            self.assertEqual(review.get_feedback_baseline(), "2026-01-01T10:00:00Z")

    @patch('review.session_history_available', return_value=True)
    @patch('review.read_session_jsonl')
    def test_get_feedback_baseline_ignores_non_tool_result_marker(self, mock_read, mock_available):
        mock_read.return_value = [
            {"type": "assistant/message", "data": {"text": "[Feedback baseline: 2026-01-01T10:00:00Z]"}},
        ]
        with patch.dict(os.environ, {review.SESSION_JSONL_ENV: "C:/fake/session.jsonl.zstd"}, clear=True):
            self.assertIsNone(review.get_feedback_baseline())

    @patch('review.session_history_available', return_value=True)
    @patch('review.read_session_jsonl')
    def test_get_feedback_baseline_reads_marker_nested_in_text_nodes(self, mock_read, mock_available):
        mock_read.return_value = [
            {"type": "tool/result", "data": {"message": {"content": [
                {"content": [{"type": "text", "text": "some output\n[Feedback baseline: NONE]\n"}]},
            ]}}},
        ]
        with patch.dict(os.environ, {review.SESSION_JSONL_ENV: "C:/fake/session.jsonl.zstd"}, clear=True):
            self.assertEqual(review.get_feedback_baseline(), review.BASELINE_NONE_SENTINEL)

    #endregion

    #region Seam 4: command-level integration

    def _overview_args(self):
        args = MagicMock()
        args.pr = 42
        args.all = False
        args.path = None
        args.author = None
        args.repo = None
        return args

    def _single_comment_overview_response(self):
        return {"data": {"repository": {"pullRequest": {
            "body": "desc",
            "comments": {"nodes": []},
            "reviewThreads": {"nodes": [{
                "id": "t1", "isResolved": False, "path": "a.py", "line": 5,
                "comments": {"nodes": [{
                    "id": "c1", "body": "Fix this bug", "author": {"login": "reviewer"},
                    "createdAt": "2026-01-01T13:00:00Z",
                }]},
            }]},
        }}}}

    @patch('review.get_feedback_baseline', return_value=None)
    @patch('review.session_history_available', return_value=True)
    @patch('review.get_shown_thread_ids', return_value=set())
    @patch('review.run_graphql')
    @patch('review.get_repo_owner_and_name')
    def test_overview_first_call_writes_baseline_without_reminder(self, mock_repo, mock_gql, mock_shown, mock_avail, mock_baseline):
        mock_repo.return_value = ("o", "r")
        mock_gql.return_value = self._single_comment_overview_response()
        with patch('sys.stdout') as mock_out:
            review.action_overview(self._overview_args())
            out = "".join(c[0][0] for c in mock_out.write.call_args_list)
        self.assertIn("[Feedback baseline: 2026-01-01T13:00:00Z]", out)
        self.assertNotIn("New Feedback Added During This Session", out)

    @patch('review.get_feedback_baseline', return_value="2026-01-01T12:00:00Z")
    @patch('review.session_history_available', return_value=True)
    @patch('review.get_shown_thread_ids', return_value=set())
    @patch('review.run_graphql')
    @patch('review.get_repo_owner_and_name')
    def test_overview_subsequent_call_reminds_on_new_feedback(self, mock_repo, mock_gql, mock_shown, mock_avail, mock_baseline):
        mock_repo.return_value = ("o", "r")
        mock_gql.return_value = self._single_comment_overview_response()
        with patch('sys.stdout') as mock_out:
            review.action_overview(self._overview_args())
            out = "".join(c[0][0] for c in mock_out.write.call_args_list)
        self.assertIn("New Feedback Added During This Session", out)
        self.assertIn("c1", out)
        self.assertIn("a.py:5", out)
        self.assertNotIn("[Feedback baseline:", out)

    @patch('review.get_feedback_baseline', return_value="2026-01-01T12:00:00Z")
    @patch('review.session_history_available', return_value=True)
    @patch('review.get_shown_thread_ids', return_value=set())
    @patch('review.run_graphql')
    @patch('review.get_repo_owner_and_name')
    def test_overview_reminds_on_new_global_comment(self, mock_repo, mock_gql, mock_shown, mock_avail, mock_baseline):
        mock_repo.return_value = ("o", "r")
        mock_gql.return_value = {"data": {"repository": {"pullRequest": {
            "body": "desc",
            "comments": {"nodes": [{
                "id": "g1", "body": "Please update docs",
                "author": {"login": "reviewer2"}, "createdAt": "2026-01-01T13:00:00Z",
            }]},
            "reviewThreads": {"nodes": []},
        }}}}
        with patch('sys.stdout') as mock_out:
            review.action_overview(self._overview_args())
            out = "".join(c[0][0] for c in mock_out.write.call_args_list)
        self.assertIn("New Feedback Added During This Session", out)
        self.assertIn("g1", out)
        self.assertIn("reviewer2", out)

    @patch('review.get_feedback_baseline', return_value="2026-01-01T14:00:00Z")
    @patch('review.session_history_available', return_value=True)
    @patch('review.get_shown_thread_ids', return_value=set())
    @patch('review.run_graphql')
    @patch('review.get_repo_owner_and_name')
    def test_overview_with_baseline_but_no_new_does_not_remind(self, mock_repo, mock_gql, mock_shown, mock_avail, mock_baseline):
        mock_repo.return_value = ("o", "r")
        mock_gql.return_value = self._single_comment_overview_response()
        with patch('sys.stdout') as mock_out:
            review.action_overview(self._overview_args())
            out = "".join(c[0][0] for c in mock_out.write.call_args_list)
        self.assertNotIn("New Feedback Added During This Session", out)

    @patch('review.get_feedback_baseline', return_value="2026-01-01T12:00:00Z")
    @patch('review.session_history_available', return_value=True)
    @patch('review.get_shown_thread_ids', return_value=set())
    @patch('review.run_graphql')
    @patch('review.get_repo_owner_and_name')
    def test_overview_inline_comments_include_created_at(self, mock_repo, mock_gql, mock_shown, mock_avail, mock_baseline):
        mock_repo.return_value = ("o", "r")
        mock_gql.return_value = self._single_comment_overview_response()
        with patch('sys.stdout') as mock_out:
            review.action_overview(self._overview_args())
            out = "".join(c[0][0] for c in mock_out.write.call_args_list)
        self.assertIn("(2026-01-01T13:00:00Z): Fix this bug", out)

    @patch('review.get_feedback_baseline', return_value=None)
    @patch('review.session_history_available', return_value=False)
    @patch('review.get_shown_thread_ids', return_value=set())
    @patch('review.run_graphql')
    @patch('review.get_repo_owner_and_name')
    def test_overview_without_session_history_keeps_output_compatible(self, mock_repo, mock_gql, mock_shown, mock_avail, mock_baseline):
        mock_repo.return_value = ("o", "r")
        mock_gql.return_value = self._single_comment_overview_response()
        with patch('sys.stdout') as mock_out:
            review.action_overview(self._overview_args())
            out = "".join(c[0][0] for c in mock_out.write.call_args_list)
        self.assertIn("=== PR Description ===", out)
        self.assertIn("=== PR Global Comments ===", out)
        self.assertIn("=== Inline Review Threads ===", out)
        self.assertNotIn("[Feedback baseline:", out)
        self.assertNotIn("New Feedback Added During This Session", out)

    def _snapshot_response(self):
        return {"data": {"repository": {"pullRequest": {
            "comments": {"nodes": []},
            "reviewThreads": {"nodes": [{
                "id": "t1", "path": "a.py", "line": 5,
                "comments": {"nodes": [{
                    "id": "c1", "body": "New issue", "author": {"login": "reviewer1"},
                    "createdAt": "2026-01-01T13:00:00Z",
                }]},
            }]},
        }}}}

    @patch('review.get_feedback_baseline', return_value="2026-01-01T12:00:00Z")
    @patch('review.get_current_user_login', return_value="NateScarlet")
    @patch('review.get_pr_number', return_value=42)
    @patch('review.get_repo_owner_and_name', return_value=("o", "r"))
    @patch('review.run_graphql')
    def test_rerequest_reminds_on_new_feedback(self, mock_gql, mock_repo, mock_pr, mock_user, mock_baseline):
        mock_gql.side_effect = [
            {"data": {"repository": {"pullRequest": {
                "id": "PR_1", "author": {"login": "author1"},
                "reviewThreads": {"nodes": [{
                    "id": "t1", "isResolved": False,
                    "comments": {"nodes": [{"author": {"login": "reviewer1"}}]},
                }]},
            }}}},
            {"data": {"requestReviewsByLogin": {"pullRequest": {"id": "PR_1"}}}},
            {"data": {"repository": {"pullRequest": {"reviewThreads": {"nodes": []}}}}},
            self._snapshot_response(),
        ]
        args = MagicMock()
        args.pr = None
        args.repo = None
        args.reviewer = None
        with patch('sys.stdout') as mock_out:
            review.action_rerequest(args)
            out = "".join(c[0][0] for c in mock_out.write.call_args_list)
        self.assertEqual(mock_gql.call_count, 4)
        self.assertIn("New Feedback Added During This Session", out)
        self.assertIn("c1", out)

    @patch('review.get_feedback_baseline', return_value="2026-01-01T12:00:00Z")
    @patch('review.get_current_user_login', return_value="NateScarlet")
    @patch('review.get_pr_number', return_value=42)
    @patch('review.get_repo_owner_and_name', return_value=("o", "r"))
    @patch('review.run_graphql')
    @patch('review.parse_todo_file')
    def test_apply_reminds_on_new_feedback(self, mock_parse, mock_gql, mock_repo, mock_pr, mock_user, mock_baseline):
        mock_parse.return_value = [{"action": "comment", "thread_id": "t1", "message": "Fixed"}]
        mock_gql.side_effect = [
            {"data": {"reply_0": {"comment": {"id": "x"}}}},
            {"data": {"repository": {"pullRequest": {
                "id": "PR_1", "author": {"login": "author1"},
                "reviewThreads": {"nodes": [{
                    "id": "t1", "isResolved": False,
                    "comments": {"nodes": [{"author": {"login": "reviewer1"}}]},
                }]},
            }}}},
            {"data": {"requestReviewsByLogin": {"pullRequest": {"id": "PR_1"}}}},
            {"data": {"repository": {"pullRequest": {"reviewThreads": {"nodes": []}}}}},
            self._snapshot_response(),
        ]
        args = MagicMock()
        args.todo_file = "todo.md"
        args.pr = None
        args.repo = None
        with patch('sys.stdout') as mock_out:
            review.action_apply(args)
            out = "".join(c[0][0] for c in mock_out.write.call_args_list)
        self.assertEqual(mock_gql.call_count, 5)
        self.assertIn("New Feedback Added During This Session", out)
        self.assertIn("c1", out)

    #endregion

if __name__ == "__main__":
    unittest.main()
