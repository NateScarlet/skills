---
name: batch-triage
description: >
  Sweep all open issues through triage and grilling in one pass.
disable-model-invocation: true
---

Sweep all open issues through triage and grilling in one pass — no domain-selection prompt.

Depends on: `/triage`, `/grill-with-docs` skills. This skill only defines the orchestration; the per-issue mechanics are in those skills.

## When to use

The maintainer asks for batch triage: "triage all issues", "sweep the backlog", "process every open issue".

## How

### 1. Map

Query the tracker for all open items. Group by context (from `CONTEXT-MAP.md` or equivalent). Auto-select the target context:
- Single context → sweep all issues
- Multiple contexts → sweep the context with the most issues
No confirmation step.

### 2. Run

For each issue in the selected context, oldest first:

You MUST load and read the `/triage` skill (and `/grill-with-docs` skill if grilling is needed) and follow their instructions exactly to process the issue. Do not skip reading these skills or rely on inline summaries.

### 3. Finish

Report a summary: each issue's final state. Highlight any that reached `ready-for-agent`.
