---
name: batch-triage
description: >
  Sweep all open issues through triage and grilling in one pass.
disable-model-invocation: true
---

Sweep all open issues through triage and grilling in one pass — no domain-selection prompt.

Depends on: `/triage`, `/grill-with-docs` skills. This skill only defines the orchestration; the per-issue mechanics are in those skills.

## How

### 1. Map

Query the tracker for all open items, excluding any issues that already have `ready-for-agent` or `ready-for-human` labels. Do this directly in the search query (e.g. using `-label:ready-for-agent -label:ready-for-human` with `gh`). Do not load or read the details of these excluded issues.

Why: these issues are already being handled — another role owns them. Reading their details wastes context and risks accidentally acting on work that isn't yours.

- ✅ Exclude them in the query so they never enter your context at all.
- ❌ Fetch each excluded issue individually to "double-check" before starting.

Group the remaining items by context (from `CONTEXT-MAP.md` or equivalent). Auto-select the target context:
- Single context → sweep all issues
- Multiple contexts → sweep the context with the most issues
No confirmation step.

### 2. Run

For each issue in the selected context, oldest first:

You MUST load and read the `/triage` skill (and `/grill-with-docs` skill if grilling is needed) and follow their instructions exactly to process the issue. Do not skip reading these skills or rely on inline summaries.

Why: this skill only defines the orchestration — the per-issue mechanics live in `/triage` and are updated there. An inline summary drifts from the current state machine and silently drops required steps.

- ✅ Load and read `/triage`, follow its instructions exactly for each issue.
- ❌ Process an issue from a remembered summary of what triage "usually" does.

### 3. Finish

Report a summary: each issue's final state. Highlight any that reached `ready-for-agent`.
