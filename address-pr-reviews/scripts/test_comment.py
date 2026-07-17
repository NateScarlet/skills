#!/usr/bin/env python3
import sys
import os
import unittest
from unittest.mock import patch, MagicMock

# Add current directory to path to import comment.py
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import comment

class TestCommentHelper(unittest.TestCase):

    # // #region Test cases for Git metadata detection

    @patch('comment.run_cmd')
    def test_get_repo_owner_and_name_success(self, mock_run_cmd):
        # Mock successful gh repo view execution
        mock_run_cmd.return_value = '{"name":"skills","owner":{"id":"123","login":"NateScarlet"}}'
        
        owner, name = comment.get_repo_owner_and_name()
        
        self.assertEqual(owner, "NateScarlet")
        self.assertEqual(name, "skills")
        mock_run_cmd.assert_called_once_with(["gh", "repo", "view", "--json", "owner,name"])

    @patch('comment.run_cmd')
    def test_get_pr_number_success(self, mock_run_cmd):
        # Mock successful gh pr view execution
        mock_run_cmd.return_value = '{"number": 42}'
        
        pr_number = comment.get_pr_number()
        
        self.assertEqual(pr_number, 42)
        mock_run_cmd.assert_called_once_with(["gh", "pr", "view", "--json", "number"])

    # // #endregion

    # // #region Test cases for Action: List

    @patch('comment.run_graphql')
    @patch('comment.get_repo_owner_and_name')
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
                                    "line": 10,
                                    "comments": {
                                        "nodes": [
                                            {
                                                "id": "comment-1",
                                                "body": "Fix this bug please",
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
        args.json = True

        with patch('sys.stdout') as mock_stdout:
            comment.action_list(args)
            
            # Since args.json=True, it should print only the unresolved thread (args.all=False)
            output_str = mock_stdout.write.call_args_list[0][0][0]
            import json
            parsed = json.loads(output_str)
            self.assertEqual(len(parsed), 1)
            self.assertEqual(parsed[0]["id"], "thread-1")
            self.assertFalse(parsed[0]["isResolved"])

    # // #endregion

if __name__ == "__main__":
    unittest.main()
