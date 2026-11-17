#!/usr/bin/env python3
import argparse
import json
import os
import re
import subprocess
import sys
import time

# zstandard 用于解压会话记录文件，是可选但受支持的依赖（缺失时显式报错）
try:
    import zstandard
except ImportError:
    zstandard = None

#region Rate Limit Handling

REQUEST_DELAY_SECONDS = 1.0
MAX_RETRIES = 3
BACKOFF_BASE_SECONDS = 5.0
RATE_LIMIT_HINTS = (
    "rate limit exceeded",
    "rate_limited",
    "secondary rate limit",
    "http 429",
    "too many requests",
)

def _throttle():
    """Pause briefly before each API call to avoid tripping GitHub rate limits."""
    time.sleep(REQUEST_DELAY_SECONDS)

def _is_rate_limit_error(message):
    """Detect GitHub rate-limit errors from an exception message."""
    lowered = message.lower()
    return any(hint in lowered for hint in RATE_LIMIT_HINTS)

def _with_rate_limit_retry(fn):
    """Run fn, retrying with exponential backoff on rate-limit errors only.

    Non-rate-limit failures are re-raised immediately (fail fast), and rate-limited
    requests are safe to retry because GitHub rejected them without applying them.
    """
    attempt = 0
    while True:
        attempt += 1
        try:
            return fn()
        except Exception as e:
            if attempt > MAX_RETRIES or not _is_rate_limit_error(str(e)):
                raise
            delay = BACKOFF_BASE_SECONDS * (2 ** (attempt - 1))
            sys.stderr.write(
                f"Rate limit exceeded on GitHub API request (attempt {attempt}/{MAX_RETRIES}). "
                f"Waiting {delay:.0f}s before retrying.\n"
            )
            time.sleep(delay)

#endregion

#region Helper Functions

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

def get_repo_owner_and_name(args=None):
    """Retrieve owner and repo name from the specified --repo argument or local git directory."""
    if hasattr(args, "repo") and args.repo:
        if "/" in args.repo:
            parts = args.repo.split("/", 1)
            return parts[0], parts[1]
        else:
            sys.stderr.write("Error: Repo argument must be in format 'owner/repo'.\n")
            sys.exit(1)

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
    _throttle()
    payload = {"query": query}
    if variables:
        payload["variables"] = variables

    def _execute():
        output = run_cmd(["gh", "api", "graphql", "--input", "-"], input_str=json.dumps(payload))
        data = json.loads(output)

        # GraphQL returns errors array if query failed
        if "errors" in data and data["errors"]:
            error_msg = json.dumps(data["errors"], indent=2)
            raise RuntimeError(f"GraphQL returned errors:\n{error_msg}")

        return data

    return _with_rate_limit_retry(_execute)

#endregion

#region Shared Thread Helpers

def _filter_threads(threads, args):
    """Filter and process raw GraphQL thread nodes into unified thread dicts."""
    filtered = []
    for t in threads:
        if not args.all and t.get("isResolved", False):
            continue

        if args.path:
            thread_path = t.get("path") or ""
            if args.path.lower() not in thread_path.lower():
                continue

        subject_type = t.get("subjectType")
        is_outdated = t.get("isOutdated", False)

        line = t.get("line")
        start_line = t.get("startLine")
        if is_outdated:
            if line is None:
                line = t.get("originalLine")
            if start_line is None:
                start_line = t.get("originalStartLine")
        if subject_type == "FILE":
            line = None
            start_line = None

        comments_conn = t.get("comments") or {}
        comments_nodes = comments_conn.get("nodes") or []
        has_prev_comments = (comments_conn.get("pageInfo") or {}).get("hasPreviousPage", False)
        comments = []
        for c in comments_nodes:
            body = c.get("body", "") or ""
            author = c.get("author", {}).get("login") if c.get("author") else "ghost"
            if body.startswith("🤖"):
                author = "Assistant"
                body = body[len("🤖"):]
                if body.startswith(" "):
                    body = body[1:]
            comments.append({
                "id": c.get("id"),
                "author": author,
                "body": body,
                "createdAt": c.get("createdAt")
            })

        if args.author:
            author_match = any(c["author"].lower() == args.author.lower() for c in comments)
            if not author_match:
                continue

        filtered.append({
            "id": t.get("id"),
            "isResolved": t.get("isResolved", False),
            "path": t.get("path"),
            "startLine": start_line,
            "line": line,
            "isOutdated": is_outdated,
            "comments": comments,
            "hasPreviousComments": has_prev_comments
        })
    return filtered

def _print_threads(filtered_threads, args, show_created_at=False):
    """Print filtered threads to stdout. overview 传入 show_created_at 以显示评论时间。"""
    if not filtered_threads:
        print("No matching review comments found.")
        print("The PR may have no unresolved comments, or the filters may be too restrictive. Try `--all` to see all comments.")
        return

    for t in filtered_threads:
        print(f"ID:   {t['id']}")
        status_str = f" ({'Resolved' if t['isResolved'] else 'Unresolved'})" if args.all else ""

        line_suffix = ""
        if t.get("line") is not None:
            if t.get("startLine") and t["startLine"] != t["line"]:
                line_suffix = f":L{t['startLine']}-L{t['line']}"
                if t.get("isOutdated"):
                    line_suffix += " (range outdated)"
            else:
                line_suffix = f":{t['line']}"
                if t.get("isOutdated"):
                    line_suffix += " (line outdated)"

        print(f"File: {t['path']}{line_suffix}{status_str}")
        print("Comments:")
        if t.get("hasPreviousComments"):
            print("  - ... [omitted older comments] ...")
        for c in t['comments']:
            if show_created_at:
                print(f"  - [{c['author']}] ({c['createdAt']}): {c['body']}")
            else:
                print(f"  - [{c['author']}]: {c['body']}")
        print("---")

#endregion

#region Todo File Parsing

def parse_todo_file(todo_file_path):
    """
    Parses a markdown todo file divided by --- blocks.
    Format of a block:
      comment <thread_id>
      reply message (required)

    Only action: comment — replies to the thread without resolving it.
    Threads stay open until the reviewer confirms and resolves them.
    """
    if not os.path.exists(todo_file_path):
        sys.stderr.write(f"Error: Todo file '{todo_file_path}' does not exist.\n")
        sys.exit(1)

    try:
        with open(todo_file_path, 'r', encoding='utf-8') as f:
            content = f.read()
    except Exception as e:
        sys.stderr.write(f"Error reading todo file '{todo_file_path}': {e}\n")
        sys.exit(1)

    blocks = re.split(r'\n\s*(?<!\\)---\s*\n', content)

    valid_actions = {'comment'}

    plan = []
    for block in blocks:
        block = block.strip()
        if not block:
            continue

        raw_lines = block.split('\n')
        lines = [line.strip() for line in raw_lines if line.strip()]
        if not lines:
            continue

        tokens = lines[0].split()
        if len(tokens) < 2:
            sys.stderr.write(f"Error: Invalid todo block, expected '<action> <thread_id>':\n{block}\n")
            sys.exit(1)

        action = tokens[0].lower()
        thread_id = tokens[1]
        if action not in valid_actions:
            sys.stderr.write(f"Error: Unknown action '{action}' in todo file. Valid actions: {', '.join(sorted(valid_actions))}\n")
            sys.exit(1)

        # comment 块必须携带回复正文：取首行之后的所有行作为回复消息
        first_line_idx = -1
        for idx, r_line in enumerate(raw_lines):
            if r_line.strip() == lines[0]:
                first_line_idx = idx
                break
        message = None
        if first_line_idx != -1:
            msg = "\n".join(raw_lines[first_line_idx + 1:]).strip()
            if msg:
                message = re.sub(r'(?m)^\\---$', '---', msg)

        if not message:
            sys.stderr.write(f"Error: 'comment' action requires a reply message:\n{block}\n")
            sys.exit(1)

        plan.append({"action": action, "thread_id": thread_id, "message": message})

    return plan

#endregion

#region Session History

# DSH 将当前会话的事件流（含工具输出）记录在 DSH_SESSION_JSONL 指向的 zstd 压缩 JSONL 里。
# review.py 通过这些历史识别本会话已经显示给 Agent 的线程，从而在重复调用时省略它们，节省 token。
SESSION_JSONL_ENV = "DSH_SESSION_JSONL"
THREAD_ID_PATTERN = re.compile(r"^ID:\s+(\S+)\s*$", re.MULTILINE)

def read_session_jsonl(session_jsonl_path):
    """解压 DSH 会话记录文件，返回逐事件的 JSON 对象列表。

    DSH_SESSION_JSONL 是 zstd 压缩的 JSONL，每行一个事件。解压后按行解析为对象。
    """
    if zstandard is None:
        sys.stderr.write(
            f"Error: `zstandard` is required to read the session history file (`{SESSION_JSONL_ENV}`), "
            "which is used to omit threads already shown this session. "
            "Install it with: pip install zstandard\n"
        )
        sys.exit(1)
    try:
        dctx = zstandard.ZstdDecompressor()
        # 会话文件可能没有 content-size 头，需用流式读取逐块解压
        with open(session_jsonl_path, "rb") as f, dctx.stream_reader(f) as reader:
            data = reader.read()
        text = data.decode("utf-8", errors="replace")
    except Exception as e:
        sys.stderr.write(f"Error: Failed to read session history file '{session_jsonl_path}': {e}\n")
        sys.exit(1)

    events = []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events

def _collect_texts(node):
    """递归收集 JSON 里所有字符串类型的 'text' 字段值。

    DSH 的工具输出以 {type:'text', text:'...'} 形式嵌套在事件里；json.loads 之后
    text 字段是带真实换行的字符串，适合用正则匹配多行 ID 行。
    """
    if isinstance(node, dict):
        if isinstance(node.get("text"), str):
            yield node["text"]
        for value in node.values():
            yield from _collect_texts(value)
    elif isinstance(node, list):
        for value in node:
            yield from _collect_texts(value)

def get_shown_thread_ids():
    """返回本会话中已经显示给 Agent 的线程 ID 集合。

    遍历 DSH_SESSION_JSONL 里所有工具输出（tool/result）的文本，提取 `ID:   <thread_id>` 行。
    任何之前 overview/list 输出过的线程都会出现在历史里，因此会被识别为已显示。
    环境变量不存在或文件不存在时返回空集（脚本在 DSH 之外运行时行为不变）。
    """
    session_jsonl = os.environ.get(SESSION_JSONL_ENV)
    if not session_jsonl or not os.path.exists(session_jsonl):
        return set()

    events = read_session_jsonl(session_jsonl)
    ids = set()
    for event in events:
        # 只有工具输出是 Agent 实际看到的内容；request/context 等事件体积大且不含线程输出
        if event.get("type") != "tool/result":
            continue
        for text in _collect_texts(event):
            ids.update(THREAD_ID_PATTERN.findall(text))
    return ids

def omit_shown_threads(filtered_threads, shown_thread_ids, args):
    """过滤掉本会话已显示过的线程，并打印省略摘要；--all 时不过滤。

    返回 (可见线程列表, 是否发生了省略)。过滤后若全部被省略，打印提示而不是
    "No matching review comments found"，避免误导。
    """
    if args.all or not shown_thread_ids:
        return filtered_threads, False

    visible = [t for t in filtered_threads if t["id"] not in shown_thread_ids]
    if len(visible) == len(filtered_threads):
        return visible, False

    omitted = len(filtered_threads) - len(visible)
    if visible:
        print(f"[Skipped {omitted} thread(s) already shown this session — use `--all` to see them.]")
    else:
        print(f"[All {omitted} thread(s) already shown this session — use `--all` to see them.]")
    return visible, True

# 反馈基线与新增检测复用同一份会话历史：首次 overview 打印基线标记，之后从历史读取。
BASELINE_NONE_SENTINEL = "NONE"
FEEDBACK_BASELINE_PATTERN = re.compile(r"\[Feedback baseline:\s*([^\]]+)\]")

def session_history_available():
    """会话历史是否可用：设置了 DSH_SESSION_JSONL 且对应文件存在。"""
    session_jsonl = os.environ.get(SESSION_JSONL_ENV)
    return bool(session_jsonl) and os.path.exists(session_jsonl)

def get_feedback_baseline():
    """从会话历史中读取首次 overview 写入的反馈基线。

    历史不可用或尚无基线时返回 None，调用方据此区分「首次运行」与「降级跳过」。
    """
    if not session_history_available():
        return None

    events = read_session_jsonl(os.environ[SESSION_JSONL_ENV])
    for event in events:
        if event.get("type") != "tool/result":
            continue
        for text in _collect_texts(event):
            match = FEEDBACK_BASELINE_PATTERN.search(text)
            if match:
                return match.group(1).strip()
    return None

#endregion

#region New Feedback Detection

def _thread_location(thread):
    """把线程的原始节点格式化为 `path:line` 位置串（含过期行标注）。"""
    path = thread.get("path") or ""
    if thread.get("subjectType") == "FILE":
        return path

    line = thread.get("line")
    start_line = thread.get("startLine")
    is_outdated = thread.get("isOutdated", False)
    if is_outdated:
        if line is None:
            line = thread.get("originalLine")
        if start_line is None:
            start_line = thread.get("originalStartLine")

    if line is not None:
        if start_line and start_line != line:
            suffix = " (range outdated)" if is_outdated else ""
            return f"{path}:L{start_line}-L{line}{suffix}"
        suffix = " (line outdated)" if is_outdated else ""
        return f"{path}:{line}{suffix}"
    return path

def _has_later_robot_reply(comment, sibling_comments):
    """评论之后是否已存在 🤖 前缀的回复（即该评论已被处理）。"""
    created = comment.get("createdAt") or ""
    for other in sibling_comments:
        body = other.get("body") or ""
        other_created = other.get("createdAt") or ""
        if body.startswith("🤖") and other_created > created:
            return True
    return False

def _is_new_feedback(comment, sibling_comments, baseline):
    """评论是否为新增且未处理的反馈：晚于基线、非 🤖 评论，且之后没有 🤖 回复。"""
    body = comment.get("body") or ""
    created = comment.get("createdAt") or ""
    if body.startswith("🤖") or not created or created <= baseline:
        return False
    return not _has_later_robot_reply(comment, sibling_comments)

def _collect_new_feedback(threads, global_comments, baseline):
    """从原始 GraphQL 数据中筛出工作期间新增且未处理的反馈。

    判定规则见 _is_new_feedback。线程的 resolved 状态不参与判定——
    是否解决由 reviewer 确认，脚本只按回复判断。
    """
    new_items = []

    # Inline review threads：逐条评论检查，以覆盖「已有线程上后来追加的评论」
    for thread in threads:
        comments = (thread.get("comments") or {}).get("nodes") or []
        for comment in comments:
            if not _is_new_feedback(comment, comments, baseline):
                continue
            body = comment.get("body") or ""
            created = comment.get("createdAt") or ""
            author = (comment.get("author") or {}).get("login") or "ghost"
            new_items.append({
                "kind": "inline",
                "thread_id": thread.get("id"),
                "id": comment.get("id"),
                "location": _thread_location(thread),
                "author": author,
                "createdAt": created,
                "body": body,
            })

    # Global PR comments
    for comment in global_comments:
        if not _is_new_feedback(comment, global_comments, baseline):
            continue
        body = comment.get("body") or ""
        created = comment.get("createdAt") or ""
        author = (comment.get("author") or {}).get("login") or "ghost"
        new_items.append({
            "kind": "global",
            "thread_id": None,
            "id": comment.get("id"),
            "location": "",
            "author": author,
            "createdAt": created,
            "body": body,
        })

    return new_items

def _compute_baseline(threads, global_comments):
    """取所有评论中最晚的 createdAt 作为基线；没有任何评论时用哨兵值。"""
    times = []
    for thread in threads:
        for comment in (thread.get("comments") or {}).get("nodes") or []:
            if comment.get("createdAt"):
                times.append(comment["createdAt"])
    for comment in global_comments:
        if comment.get("createdAt"):
            times.append(comment["createdAt"])
    return max(times) if times else BASELINE_NONE_SENTINEL

def _fetch_review_snapshot(owner, repo, pr_number):
    """抓取当前全部 inline threads 与 global comments 的原始数据，供新增检测使用。"""
    query = """
    query($owner: String!, $repo: String!, $prNumber: Int!, $cursor: String) {
      repository(owner: $owner, name: $repo) {
        pullRequest(number: $prNumber) {
          comments(first: 100) {
            nodes {
              id
              body
              author { login }
              createdAt
            }
          }
          reviewThreads(first: 100, after: $cursor) {
            pageInfo {
              hasNextPage
              endCursor
            }
            nodes {
              id
              path
              subjectType
              startLine
              line
              originalStartLine
              originalLine
              isOutdated
              comments(last: 50) {
                nodes {
                  id
                  body
                  author { login }
                  createdAt
                }
              }
            }
          }
        }
      }
    }
    """
    threads = []
    global_comments = []
    has_next_page = True
    cursor = None
    while has_next_page:
        variables = {"owner": owner, "repo": repo, "prNumber": pr_number}
        if cursor:
            variables["cursor"] = cursor
        result = run_graphql(query, variables)
        pull_request = result.get("data", {}).get("repository", {}).get("pullRequest")
        if not pull_request:
            sys.stderr.write(f"Error: Pull Request #{pr_number} not found in repository {owner}/{repo}.\n")
            sys.exit(1)
        if not cursor:
            global_comments = (pull_request.get("comments") or {}).get("nodes") or []
        threads_conn = pull_request.get("reviewThreads") or {}
        threads.extend(threads_conn.get("nodes") or [])
        page_info = threads_conn.get("pageInfo") or {}
        has_next_page = page_info.get("hasNextPage", False)
        cursor = page_info.get("endCursor")
    return threads, global_comments

def _detect_and_report(baseline, threads, global_comments):
    """基于基线检测并提醒；空基线哨兵等价于「检测所有评论」。"""
    if baseline == BASELINE_NONE_SENTINEL:
        baseline = ""
    _report_new_feedback(_collect_new_feedback(threads, global_comments, baseline))

def _detect_and_report_from_api(owner, repo, pr_number):
    """命令末尾的完整检测流程；无基线（含会话历史不可用）时直接跳过。"""
    baseline = get_feedback_baseline()
    if baseline is None:
        return
    threads, global_comments = _fetch_review_snapshot(owner, repo, pr_number)
    _detect_and_report(baseline, threads, global_comments)

def _report_new_feedback(new_items):
    """向 Agent 输出新增反馈提醒及继续处理的指令；没有新增时不输出任何内容。"""
    if not new_items:
        return

    print("")
    print("=== New Feedback Added During This Session ===")
    print("New feedback appeared while you were working. Continue with the existing")
    print('"Implement Changes -> Reply and Re-request" workflow, then re-check,')
    print("repeating this loop until no new feedback remains.")
    print("")
    for item in new_items:
        if item["kind"] == "inline":
            head = f'inline thread {item["thread_id"]} (comment {item["id"]})'
            location = item.get("location") or ""
            location_part = f" | {location}" if location else ""
        else:
            head = f'global comment {item["id"]}'
            location_part = ""
        preview = " ".join(item["body"].split())
        if len(preview) > 120:
            preview = preview[:117] + "..."
        print(f"  - [{head}]{location_part} | {item['author']} | {item['createdAt']} | {preview}")
    print("")

#endregion

#region Action: List

def action_list(args):
    owner, repo = get_repo_owner_and_name(args)
    pr_number = args.pr if args.pr is not None else get_pr_number()
    
    # GraphQL query with cursor pagination for reviewThreads and last 50 comments for each thread
    query = """
    query($owner: String!, $repo: String!, $prNumber: Int!, $cursor: String) {
      repository(owner: $owner, name: $repo) {
        pullRequest(number: $prNumber) {
          reviewThreads(first: 100, after: $cursor) {
            pageInfo {
              hasNextPage
              endCursor
            }
            nodes {
              id
              isResolved
              path
              subjectType
              startLine
              line
              originalStartLine
              originalLine
              isOutdated
              comments(last: 50) {
                pageInfo {
                  hasPreviousPage
                }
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
    
    threads = []
    has_next_page = True
    cursor = None
    
    # Fetch review threads in a loop until all pages are retrieved
    while has_next_page:
        variables = {"owner": owner, "repo": repo, "prNumber": pr_number}
        if cursor:
            variables["cursor"] = cursor
            
        result = run_graphql(query, variables)
        
        pull_request = result.get("data", {}).get("repository", {}).get("pullRequest")
        if not pull_request:
            sys.stderr.write(f"Error: Pull Request #{pr_number} not found in repository {owner}/{repo}.\n")
            sys.exit(1)
            
        threads_conn = pull_request.get("reviewThreads") or {}
        threads.extend(threads_conn.get("nodes") or [])
        
        page_info = threads_conn.get("pageInfo") or {}
        has_next_page = page_info.get("hasNextPage", False)
        cursor = page_info.get("endCursor")
        
    # Process and filter threads on the client-side
    filtered_threads = _filter_threads(threads, args)
    _print_threads(filtered_threads, args)

#endregion

#region Action: Overview

def action_overview(args):
    """List inline review threads and global PR body/comments in a unified view."""
    owner, repo = get_repo_owner_and_name(args)
    pr_number = args.pr if args.pr is not None else get_pr_number()

    # Single GraphQL query to fetch both review threads and PR body/comments
    query = """
    query($owner: String!, $repo: String!, $prNumber: Int!, $cursor: String) {
      repository(owner: $owner, name: $repo) {
        pullRequest(number: $prNumber) {
          body
          comments(first: 100) {
            nodes {
              id
              body
              author {
                login
              }
              createdAt
            }
          }
          reviewThreads(first: 100, after: $cursor) {
            pageInfo {
              hasNextPage
              endCursor
            }
            nodes {
              id
              isResolved
              path
              subjectType
              startLine
              line
              originalStartLine
              originalLine
              isOutdated
              comments(last: 50) {
                pageInfo {
                  hasPreviousPage
                }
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

    # Fetch review threads with pagination
    threads = []
    has_next_page = True
    cursor = None
    pr_body = ""
    global_comments = []
    # 打印用的 global_comments 会把 author 规范成字符串；检测需要保留原始节点形状
    raw_global_comments = []

    while has_next_page:
        variables = {"owner": owner, "repo": repo, "prNumber": pr_number}
        if cursor:
            variables["cursor"] = cursor

        result = run_graphql(query, variables)
        pull_request = result.get("data", {}).get("repository", {}).get("pullRequest")
        if not pull_request:
            sys.stderr.write(f"Error: Pull Request #{pr_number} not found in repository {owner}/{repo}.\n")
            sys.exit(1)

        # Extract PR body and global comments (only on first page)
        if not cursor:
            pr_body = pull_request.get("body") or ""
            comments_nodes = (pull_request.get("comments") or {}).get("nodes") or []
            raw_global_comments = comments_nodes
            for c in comments_nodes:
                body = c.get("body", "") or ""
                author = c.get("author", {}).get("login") if c.get("author") else "ghost"
                global_comments.append({
                    "id": c.get("id"),
                    "author": author,
                    "body": body,
                    "createdAt": c.get("createdAt")
                })

        threads_conn = pull_request.get("reviewThreads") or {}
        threads.extend(threads_conn.get("nodes") or [])

        page_info = threads_conn.get("pageInfo") or {}
        has_next_page = page_info.get("hasNextPage", False)
        cursor = page_info.get("endCursor")

    # --- Print PR Body ---
    print("=== PR Description ===")
    if pr_body:
        print(pr_body)
    else:
        print("(No PR description — the PR author may not have provided one.)")
    print("")

    # --- Print Global Comments ---
    print("=== PR Global Comments ===")
    if global_comments:
        for c in global_comments:
            print(f"  [{c['author']}] ({c['createdAt']}): {c['body']}")
    else:
        print("(No global comments — check the PR page directly for any manual review notes.)")
    print("")

    # --- Print Inline Review Threads ---
    print("=== Inline Review Threads ===")

    # Filter and print threads using shared helpers
    filtered_threads = _filter_threads(threads, args)
    # 默认省略本会话已经显示过的线程（节省重复输出），--all 强制全量
    visible_threads, omitted = omit_shown_threads(filtered_threads, get_shown_thread_ids(), args)
    _print_threads(visible_threads, args, show_created_at=True)

    # 首次 overview 写入基线（不提醒）；后续复用会话历史中的基线检测新增反馈。
    # 会话历史不可用时完全跳过，保持原有输出与退出码。
    baseline = get_feedback_baseline()
    if baseline is None:
        if session_history_available():
            print(f"[Feedback baseline: {_compute_baseline(threads, raw_global_comments)}]")
    else:
        _detect_and_report(baseline, threads, raw_global_comments)

#endregion

#region Action: Reply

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

#endregion

#region Re-request Review

def print_remaining_summary(owner, repo, pr_number):
    """Query and print remaining unresolved threads with latest comment createdAt."""
    # Query remaining unresolved threads with latest comment createdAt
    query = """
    query($owner: String!, $repo: String!, $prNumber: Int!) {
      repository(owner: $owner, name: $repo) {
        pullRequest(number: $prNumber) {
          reviewThreads(first: 100) {
            nodes {
              id
              isResolved
              comments(last: 1) {
                nodes {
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
    threads = (result.get("data", {}).get("repository", {}).get("pullRequest", {}).get("reviewThreads", {}).get("nodes") or [])
    unresolved = [t for t in threads if not t.get("isResolved", False)]
    unresolved_count = len(unresolved)

    if unresolved_count == 0:
        print("All threads resolved.")
    else:
        # Find the latest comment createdAt among unresolved threads
        latest_time = None
        for t in unresolved:
            comments_nodes = (t.get("comments") or {}).get("nodes") or []
            if comments_nodes:
                ct = comments_nodes[0].get("createdAt")
                if ct and (latest_time is None or ct > latest_time):
                    latest_time = ct
        if latest_time:
            print(f"{unresolved_count} unresolved thread(s) remaining. Latest activity: {latest_time}")
        else:
            print(f"{unresolved_count} unresolved thread(s) remaining.")

def get_current_user_login():
    """Return the login of the gh account running this script."""
    try:
        return run_cmd(["gh", "api", "user", "--jq", ".login"])
    except Exception as e:
        sys.stderr.write(f"Error: Failed to get current user login: {e}\n")
        sys.exit(1)

def _fetch_review_context(owner, repo, pr_number):
    """Query pull request id, author and all thread comment authors for reviewer detection."""
    query = """
    query($owner: String!, $repo: String!, $prNumber: Int!) {
      repository(owner: $owner, name: $repo) {
        pullRequest(number: $prNumber) {
          id
          author {
            login
          }
          reviewThreads(first: 100) {
            nodes {
              id
              isResolved
              comments(last: 50) {
                nodes {
                  author {
                    login
                  }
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
    return pull_request

def _determine_reviewer_logins(pull_request, extra_reviewers=None):
    """Collect reviewer logins to re-request, then append explicitly requested ones.

    Auto-detects everyone who commented on any unresolved thread, excluding the
    current user and the PR author (neither of them should be re-requested to
    review). Deduplicates while preserving encounter order.
    """
    excluded = {get_current_user_login()}
    author_login = (pull_request.get("author") or {}).get("login")
    if author_login:
        excluded.add(author_login)

    reviewers = []
    seen = set()
    threads = (pull_request.get("reviewThreads") or {}).get("nodes") or []
    for t in threads:
        if t.get("isResolved", False):
            continue
        comments = (t.get("comments") or {}).get("nodes") or []
        for c in comments:
            login = (c.get("author") or {}).get("login")
            if not login or login in excluded or login in seen:
                continue
            seen.add(login)
            reviewers.append(login)

    for login in (extra_reviewers or []):
        if login and login not in seen:
            seen.add(login)
            reviewers.append(login)

    return reviewers

def _request_reviews_by_login(pull_request_id, user_logins):
    """Re-request review from the given user logins."""
    mutation = """
    mutation($pullRequestId: ID!, $userLogins: [String!]) {
      requestReviewsByLogin(input: { pullRequestId: $pullRequestId, userLogins: $userLogins }) {
        pullRequest {
          id
        }
      }
    }
    """
    run_graphql(mutation, {"pullRequestId": pull_request_id, "userLogins": user_logins})

def action_rerequest(args):
    owner, repo = get_repo_owner_and_name(args)
    pr_number = args.pr if args.pr is not None else get_pr_number()

    pull_request = _fetch_review_context(owner, repo, pr_number)
    reviewers = _determine_reviewer_logins(pull_request, getattr(args, "reviewer", None) or [])

    if not reviewers:
        sys.stderr.write(
            "Error: no reviewers to re-request."
            " No unresolved thread with a reviewer comment was found"
            " (threads may already be resolved, or every commenter is you or the PR author)."
            " Use `--reviewer <login>` to explicitly re-request review, or run `overview` to inspect thread state.\n"
        )
        sys.exit(1)

    _request_reviews_by_login(pull_request.get("id"), reviewers)
    print(f"Successfully re-requested review from: {', '.join(reviewers)}")
    print_remaining_summary(owner, repo, pr_number)

    # 叠加新增反馈提醒（无基线/会话历史不可用时自动跳过）
    _detect_and_report_from_api(owner, repo, pr_number)

#endregion

#region Action: Apply

def _normalize_message(message):
    """Ensure a reply message carries the 🤖 assistant prefix."""
    if not message.startswith("🤖"):
        message = f"🤖 {message}"
    return message

def _print_plan_summary(plan):
    """Write each planned action to stderr so the caller can see what may have been applied."""
    sys.stderr.write("The todo file contained these operations:\n")
    for i, item in enumerate(plan, 1):
        line = f"  {i}. {item['action']} {item['thread_id']}"
        message = item.get("message")
        if message:
            preview = " ".join(message.split())
            if len(preview) > 80:
                preview = preview[:77] + "..."
            line += f" -- {preview}"
        sys.stderr.write(line + "\n")

def action_apply(args):
    """Apply a todo file: batch-reply to review threads, then auto re-request review.

    Threads stay open — the reviewer must confirm and resolve them. After replying
    to all blocks, the PR is re-requested from the reviewers of the unresolved threads.
    """
    owner, repo = get_repo_owner_and_name(args)
    pr_number = args.pr if args.pr is not None else get_pr_number()

    plan = parse_todo_file(args.todo_file)
    if not plan:
        sys.stderr.write(f"Error: Todo file '{args.todo_file}' contains no valid blocks.\n")
        sys.exit(1)

    # Build a single batched mutation with unique aliases per reply
    mutations = []
    variables = {}
    for i, item in enumerate(plan):
        tid_var = f"tid{i}"
        body_var = f"body{i}"
        variables[tid_var] = item["thread_id"]
        variables[body_var] = _normalize_message(item["message"])
        mutations.append(
            "  reply_" + str(i) + ": addPullRequestReviewThreadReply(input: { pullRequestReviewThreadId: $"
            + tid_var + ", body: $" + body_var + " }) {\n"
            + "    comment {\n"
            + "      id\n"
            + "    }\n"
            + "  }\n"
        )

    var_decls = ", ".join(f"${name}: ID!" if name.startswith("tid") else f"${name}: String!" for name in variables)
    mutation = "mutation(" + var_decls + ") {\n" + "".join(mutations) + "}\n"

    try:
        result = run_graphql(mutation, variables)
    except Exception as e:
        sys.stderr.write(f"Error: Failed to apply todo file: {e}\n")
        sys.stderr.write(
            "The batched request may have been partially executed before failing. "
            "Do NOT re-run `apply` with this same todo file, or some threads may get duplicate replies.\n"
        )
        _print_plan_summary(plan)
        sys.stderr.write(
            "Run `overview`/`list` first to check the current state of each thread, then apply only the remaining work.\n"
        )
        sys.exit(1)

    data = (result.get("data") or {})
    for i, item in enumerate(plan):
        ok = data.get(f"reply_{i}") is not None
        print(f"Successfully commented on thread {item['thread_id']}." if ok else f"Failed to comment on thread {item['thread_id']}.")

    # 回复全部成功后自动 re-request review，请 reviewer 复核并确认
    pull_request = _fetch_review_context(owner, repo, pr_number)
    reviewers = _determine_reviewer_logins(pull_request)
    if reviewers:
        _request_reviews_by_login(pull_request.get("id"), reviewers)
        print(f"Re-requested review from: {', '.join(reviewers)}")
    else:
        sys.stderr.write(
            "Warning: no reviewers were re-requested — no unresolved thread with a reviewer comment was found."
            " Use `review.py re-request --reviewer <login>` to explicitly re-request.\n"
        )

    print_remaining_summary(owner, repo, pr_number)

    # 叠加新增反馈提醒（无基线/会话历史不可用时自动跳过）
    _detect_and_report_from_api(owner, repo, pr_number)

#endregion

#region CLI Entrypoint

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
    list_parser.add_argument("--repo", type=str, default=None, help="The GitHub repository in 'owner/repo' format. If omitted, will be auto-detected.")
    list_parser.add_argument("--all", action="store_true", help="List all review comments, including resolved ones.")
    list_parser.add_argument("--path", type=str, default=None, help="Filter comments by file path (substring match).")
    list_parser.add_argument("--author", type=str, default=None, help="Filter comments by author username.")
    
    # Subcommand: reply
    reply_parser = subparsers.add_parser("reply", help="Reply to a specific review comment thread.")
    reply_parser.add_argument("thread_id", type=str, help="The ID of the thread to reply to.")
    reply_parser.add_argument("body", type=str, help="The text of the reply comment.")
    
    # Subcommand: re-request
    rerequest_parser = subparsers.add_parser("re-request", help="Re-request review from the reviewers of unresolved threads.")
    rerequest_parser.add_argument("--pr", type=int, default=None, help="The Pull Request number. If omitted, will be auto-detected.")
    rerequest_parser.add_argument("--repo", type=str, default=None, help="The GitHub repository in 'owner/repo' format. If omitted, will be auto-detected.")
    rerequest_parser.add_argument("--reviewer", type=str, action="append", default=None, help="Explicitly re-request review from this login (repeatable).")

    # Subcommand: apply
    apply_parser = subparsers.add_parser("apply", help="Apply a todo file to batch-reply to review threads, then automatically re-request review.")
    apply_parser.add_argument("todo_file", type=str, help="Path to the markdown todo file.")
    apply_parser.add_argument("--pr", type=int, default=None, help="The Pull Request number. If omitted, will be auto-detected.")
    apply_parser.add_argument("--repo", type=str, default=None, help="The GitHub repository in 'owner/repo' format. If omitted, will be auto-detected.")

    # Subcommand: overview
    overview_parser = subparsers.add_parser("overview", help="Show PR description, global comments, and inline review threads in one view.")
    overview_parser.add_argument("--pr", type=int, default=None, help="The Pull Request number. If omitted, will be auto-detected.")
    overview_parser.add_argument("--repo", type=str, default=None, help="The GitHub repository in 'owner/repo' format. If omitted, will be auto-detected.")
    overview_parser.add_argument("--all", action="store_true", help="List all review comments, including resolved ones.")
    overview_parser.add_argument("--path", type=str, default=None, help="Filter comments by file path (substring match).")
    overview_parser.add_argument("--author", type=str, default=None, help="Filter comments by author username.")
    
    args = parser.parse_args()
    
    if args.command == "list":
        action_list(args)
    elif args.command == "reply":
        action_reply(args)
    elif args.command == "re-request":
        action_rerequest(args)
    elif args.command == "apply":
        action_apply(args)
    elif args.command == "overview":
        action_overview(args)

if __name__ == "__main__":
    main()

#endregion
