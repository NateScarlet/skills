---
name: create-and-triage-issue
description: Create an issue and triage it in the same pass, for repositories you own — skip verifying the reported problem, never parked in needs-info, every open question goes straight to the user.
disable-model-invocation: true
---

# create-and-triage-issue

Use when the issue is filed against a repository you own or maintain yourself, so the reporter and the maintainer are the same person. The waiting states built for outside reporters do not apply.

**Core principle:** there is no information gap to wait on — anything unclear is settled with the user in this session.

## Implementation boundary

This skill ends when the issue is created and triaged; it does not implement the issue. Implementation starts only after the user explicitly authorizes it (for example, "实施" or "开始实现"), within the boundary that instruction declares.

Why: implementing while the user is still reviewing the issue builds code from requirements the user has not seen or may still change, which forces a full redo; unrequested edits can also collide with other sessions working in the same workspace.

- User feedback on the issue — title or body edits, label changes, answers to triage questions, approval of an agent brief — authorizes only that issue edit or triage step. Apply it to the issue and wait for an explicit implementation instruction.
- `ready-for-agent` and a posted agent brief mark the issue ready for separate dispatch; they do not authorize this session to implement.

✅ Apply the requested issue edit, report it, and wait for the user's implementation instruction.
❌ Read "把正文里的 X 改成 Y" or the `ready-for-agent` label as permission to start coding.

## Create the issue

- Draft the title and body first, then write the body to a file and pass it by file rather than escaping multi-line text on the command line.
- Run the `spec-review` skill against the drafted issue title and body and act on its report before publishing.
- Publish the issue to the issue tracker, following the tracker config for how an issue is created.
- Every issue and comment published during this skill starts with the AI disclosure the `triage` skill requires.

## Triage it

Read `~/.agents/skills/triage/SKILL.md` (直接访问文件系统，/triage不支持模型通过skill工具调用) and follow its process on the newly created issue, with these overrides:

- Skip only the verification of the reported problem — whether the problem the user claims is real and already familiar. Because the reporter is the maintainer, there is no outside claim to validate. This does **not** skip the verification needed to solve the problem: checking whether the fix approach is feasible, and any other verification required to actually resolve the issue, still applies.
- Never apply `needs-info` — it is not a valid state for your own issues.
- Wherever the `triage` flow would ask the reporter for more information, ask the user directly in this session instead, then continue from the answer. The grilling step still applies, and its questions go to the user.
- Run the `spec-review` skill against the drafted agent brief and act on its report before posting it.
- When posting an agent brief, keep the template's fixed parts in the template's original language (English), and write all content you fill in in the same language as the issue body.

Finish with the issue in exactly one of `ready-for-agent`, `ready-for-human`, or `wontfix`, and `needs-triage` removed. This is where the skill ends; the labels mark readiness only — see Implementation boundary.
