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

if __name__ == "__main__":
    unittest.main()
