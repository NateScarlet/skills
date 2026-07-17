#!/usr/bin/env python3
import argparse
import json
import os
import subprocess
import sys

# // #region Helper Functions

def run_cmd(args, input_str=None):
    """Run a system command and return stdout. Raises Exception on error."""
    kwargs = {
        "input": input_str,
        "text": True,
        "encoding": "utf-8",
        "capture_output": True
    }
    if os.name == "nt":
        kwargs["creationflags"] = 0x08000000  # subprocess.CREATE_NO_WINDOW

    result = subprocess.run(
        args,
        **kwargs
    )
    if result.returncode != 0:
        raise RuntimeError(f"Command {' '.join(args)} failed with exit code {result.returncode}:\n{result.stderr.strip()}")
    return result.stdout.strip()

def check_gh_installed():
    """Verify that gh CLI is installed and available."""
    try:
        run_cmd(["gh", "--version"])
    except Exception as e:
        sys.stderr.write("Error: GitHub CLI ('gh') is not installed or not in PATH.\n")
        sys.exit(1)

def get_repo_owner_and_name():
    """Retrieve owner and repo name from the local git directory using gh repo view."""
    try:
        output = run_cmd(["gh", "repo", "view", "--json", "owner,name"])
        data = json.loads(output)
        return data["owner"]["login"], data["name"]
    except Exception as e:
        sys.stderr.write(f"Error: Failed to get repository owner and name: {e}\n")
        sys.exit(1)

def get_pr_number():
    """Detect current branch's PR number. Exits if not found."""
    try:
        output = run_cmd(["gh", "pr", "view", "--json", "number"])
        data = json.loads(output)
        return int(data["number"])
    except Exception as e:
        sys.stderr.write(f"Error: No pull request found for the current branch. Please specify PR number manually via '--pr'.\nDetail: {e}\n")
        sys.exit(1)

def run_graphql(query, variables=None):
    """Execute a GraphQL query/mutation using 'gh api graphql --input -'."""
    payload = {"query": query}
    if variables:
        payload["variables"] = variables
    
    output = run_cmd(["gh", "api", "graphql", "--input", "-"], input_str=json.dumps(payload))
    data = json.loads(output)
    
    # GraphQL returns errors array if query failed
    if "errors" in data and data["errors"]:
        error_msg = json.dumps(data["errors"], indent=2)
        raise RuntimeError(f"GraphQL returned errors:\n{error_msg}")
        
    return data

# // #endregion

# // #region Action: List

def action_list(args):
    owner, repo = get_repo_owner_and_name()
    pr_number = args.pr if args.pr is not None else get_pr_number()
    
    query = """
    query($owner: String!, $repo: String!, $prNumber: Int!) {
      repository(owner: $owner, name: $repo) {
        pullRequest(number: $prNumber) {
          reviewThreads(first: 100) {
            nodes {
              id
              isResolved
              path
              startLine
              line
              comments(first: 50) {
                nodes {
                  id
                  body
                  author {
                    login
                  }
                  createdAt
                }
              }
            }
          }
        }
      }
    }
    """
    
    result = run_graphql(query, {"owner": owner, "repo": repo, "prNumber": pr_number})
    
    pull_request = result.get("data", {}).get("repository", {}).get("pullRequest")
    if not pull_request:
        sys.stderr.write(f"Error: Pull Request #{pr_number} not found in repository {owner}/{repo}.\n")
        sys.exit(1)
        
    threads = pull_request.get("reviewThreads", {}).get("nodes", [])
    
    # Filter threads
    filtered_threads = []
    for t in threads:
        if args.all or not t.get("isResolved", False):
            # Parse comments
            comments = []
            for c in t.get("comments", {}).get("nodes", []):
                body = c.get("body", "") or ""
                author = c.get("author", {}).get("login") if c.get("author") else "ghost"
                if body.startswith("🤖"):
                    author = "Assistant"
                comments.append({
                    "id": c.get("id"),
                    "author": author,
                    "body": body,
                    "createdAt": c.get("createdAt")
                })
            filtered_threads.append({
                "id": t.get("id"),
                "isResolved": t.get("isResolved", False),
                "path": t.get("path"),
                "startLine": t.get("startLine"),
                "line": t.get("line"),
                "comments": comments
            })
            
    if args.json:
        print(json.dumps(filtered_threads, indent=2))
    else:
        if not filtered_threads:
            print("No unresolved review comments found.")
            return
            
        for t in filtered_threads:
            print(f"ID:   {t['id']}")
            status_str = f" ({'Resolved' if t['isResolved'] else 'Unresolved'})" if args.all else ""
            if t.get("line") is not None:
                line_suffix = f":L{t['startLine']}-L{t['line']}" if t.get("startLine") and t["startLine"] != t["line"] else f":{t['line']}"
            else:
                line_suffix = ""
            print(f"File: {t['path']}{line_suffix}{status_str}")
            print("Comments:")
            for c in t['comments']:
                print(f"  - [{c['author']}]: {c['body']}")
            print("---")

# // #endregion

# // #region Action: Reply

def action_reply(args):
    body = args.body
    if not body.startswith("🤖"):
        body = f"🤖 {body}"

    mutation = """
    mutation($threadId: ID!, $body: String!) {
      addPullRequestReviewThreadReply(input: { pullRequestReviewThreadId: $threadId, body: $body }) {
        comment {
          id
          body
        }
      }
    }
    """
    try:
        run_graphql(mutation, {"threadId": args.thread_id, "body": body})
        print(f"Successfully replied to thread {args.thread_id}.")
    except Exception as e:
        sys.stderr.write(f"Error: Failed to reply to thread: {e}\n")
        sys.exit(1)

# // #endregion

# // #region Action: Resolve & Unresolve

def action_resolve(args):
    if args.message:
        body = args.message
        if not body.startswith("🤖"):
            body = f"🤖 {body}"

        reply_mutation = """
        mutation($threadId: ID!, $body: String!) {
          addPullRequestReviewThreadReply(input: { pullRequestReviewThreadId: $threadId, body: $body }) {
            comment {
              id
            }
          }
        }
        """
        try:
            run_graphql(reply_mutation, {"threadId": args.thread_id, "body": body})
            print(f"Successfully replied to thread {args.thread_id}.")
        except Exception as e:
            sys.stderr.write(f"Error: Failed to reply to thread: {e}\n")
            sys.exit(1)

    mutation = """
    mutation($threadId: ID!) {
      resolveReviewThread(input: { threadId: $threadId }) {
        thread {
          id
          isResolved
        }
      }
    }
    """
    try:
        run_graphql(mutation, {"threadId": args.thread_id})
        print(f"Successfully resolved thread {args.thread_id}.")
    except Exception as e:
        sys.stderr.write(f"Error: Failed to resolve thread: {e}\n")
        sys.exit(1)

def action_unresolve(args):
    mutation = """
    mutation($threadId: ID!) {
      unresolveReviewThread(input: { threadId: $threadId }) {
        thread {
          id
          isResolved
        }
      }
    }
    """
    try:
        run_graphql(mutation, {"threadId": args.thread_id})
        print(f"Successfully unresolved thread {args.thread_id}.")
    except Exception as e:
        sys.stderr.write(f"Error: Failed to unresolve thread: {e}\n")
        sys.exit(1)

# // #endregion

# // #region CLI Entrypoint

def main():
    # Force UTF-8 encoding for standard output and error to avoid encoding crashes on Windows
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    if hasattr(sys.stderr, 'reconfigure'):
        sys.stderr.reconfigure(encoding='utf-8')

    check_gh_installed()
    
    parser = argparse.ArgumentParser(description="Manage GitHub PR review comments using GraphQL API.")
    subparsers = parser.add_subparsers(dest="command", required=True, help="Sub-commands")
    
    # Subcommand: list
    list_parser = subparsers.add_parser("list", help="List review comments for a Pull Request.")
    list_parser.add_argument("--pr", type=int, default=None, help="The Pull Request number. If omitted, will be auto-detected.")
    list_parser.add_argument("--all", action="store_true", help="List all review comments, including resolved ones.")
    list_parser.add_argument("--json", action="store_true", help="Output in structured JSON format.")
    
    # Subcommand: reply
    reply_parser = subparsers.add_parser("reply", help="Reply to a specific review comment thread.")
    reply_parser.add_argument("thread_id", type=str, help="The ID of the thread to reply to.")
    reply_parser.add_argument("body", type=str, help="The text of the reply comment.")
    
    # Subcommand: resolve
    resolve_parser = subparsers.add_parser("resolve", help="Mark a review thread as resolved.")
    resolve_parser.add_argument("thread_id", type=str, help="The ID of the thread to resolve.")
    resolve_parser.add_argument("-m", "--message", type=str, default=None, help="Optional message to reply with before resolving.")
    
    # Subcommand: unresolve
    unresolve_parser = subparsers.add_parser("unresolve", help="Mark a review thread as unresolved.")
    unresolve_parser.add_argument("thread_id", type=str, help="The ID of the thread to unresolve.")
    
    args = parser.parse_args()
    
    if args.command == "list":
        action_list(args)
    elif args.command == "reply":
        action_reply(args)
    elif args.command == "resolve":
        action_resolve(args)
    elif args.command == "unresolve":
        action_unresolve(args)

if __name__ == "__main__":
    main()

# // #endregion
