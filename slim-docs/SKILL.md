---
name: slim-docs
description: Slim bloated documentation files (README.md, AGENTS.md, and similar) into reader-first entrypoints with progressive disclosure. Use when the user asks to condense, trim, or restructure docs to reduce context bloat, or when docs mix audience concerns, implementation details, and edge cases in one file.
---

# Slim Docs

Use this skill to condense specified documentation files so each file serves its reader with the minimum context needed, and deeper detail is reachable through explicit navigation.

## Core principle

Apply progressive disclosure:

- Keep the entry file short and high-signal.
- Put edge cases, long procedures, and background in separate files.
- Replace moved content with a one-line navigation pointer that says what the reader will find there.
- Do not duplicate the same rule in multiple files; keep one source of truth and link to it.

## Placement rules

Decide placement by audience and change reason before editing.

| Content | Where it goes | Why |
| --- | --- | --- |
| What the project is, who it is for, how to start/use it | `README.md` (or `README.*.md`) | README is user-facing. |
| Repo map for coding assistants: main features and where to look for each, which doc/skill owns which task | `AGENTS.md` | AGENTS is an assistant-facing router for locating features and tasks. |
| Specific repeatable operations (review, release, debug, migration, etc.) | Project skill under the project's skills directory | Operations belong in executable instructions loaded on demand, not in AGENTS. |
| Details both assistants and human developers may need (architecture notes, runbooks, issue workflow, domain docs) | `docs/` | Shared reference stays discoverable without bloating AGENTS. |
| Rules both assistants and human developers must follow | `CODING_STANDARDS.md` or `CONTRIBUTING.md` | Shared constraints need one canonical home independent of assistant routing. |
| Edge cases, rare configurations, troubleshooting, long examples | A focused file under `docs/` (or a clearly named sibling doc) | Keeps the entry file scannable while preserving detail. |

If a project already has an equivalent canonical file (for example `CONTRIBUTING.md` instead of `CODING_STANDARDS.md`), reuse it. Do not create a parallel file with overlapping ownership.

## Workflow

### 1. Confirm scope and readers

- Identify the target files the user named (for example `README.md`, `AGENTS.md`).
- Read each target file and the files it links to.
- Identify the primary reader of each file: end user, coding assistant, or both (human developer + assistant).
- If the target file's role is unclear, inspect nearby docs (`docs/`, `CONTRIBUTING.md`, skills) before moving content.

### 2. Classify every section

For each section, decide one action:

- **Keep**: reader-facing and likely needed on first read.
- **Move**: useful but secondary, edge-case, or audience-mismatched; move to the placement-rule destination.
- **Replace with pointer**: keep a short link where the moved detail used to be.
- **Delete**: true duplicate of another canonical source.

Do not keep a section in place just because it is already written. Placement follows audience and change reason, not edit history.

### 3. Slim README

README must answer what a typical user cares about first:

- What it is.
- When to use it / what problem it solves.
- How to install or start.
- Minimal usage.
- Where to get more docs, support, or contribution info.

Keep implementation details out of README (internal module layout, algorithm notes, refactor plans, exhaustive option matrices) unless the project is explicitly a developer library and that detail is required for normal use. When such detail is needed, link to `docs/` or the developer guide instead of inlining it.

### 4. Slim AGENTS

AGENTS must help an assistant find the right instruction quickly:

- Project-specific constraints and pointers.
- A brief list of the project's main features as navigation pointers: for each feature, give its name, optionally a short description of what it does, and point to the doc, skill, or code area that owns its details. Include this list so a new session recognizes which feature the user means instead of exploring from scratch or mistaking it for another project. Put detailed behavior, flows, and internal modules in the owning target.
- Which doc/skill to read for which task.
- Minimal repo facts needed to route work.

Keep out of AGENTS:

- Feature implementation details.
- Full command runbooks that belong in a skill.
- Long background that both humans and assistants need (move to `docs/`).
- Shared human+assistant rules duplicated from `CODING_STANDARDS.md` / `CONTRIBUTING.md` (link instead).

When an operation is repeated or procedural, extract it into a project skill and leave a short pointer in AGENTS.

### 5. Move shared and edge-case content

- Create or update focused files under `docs/` for moved shared reference.
- Create or update `CODING_STANDARDS.md` / `CONTRIBUTING.md` for shared rules that apply to both humans and assistants.
- Add a navigation pointer at the old location. A pointer should name the audience/value, not just the filename.

Good pointer:

- `For release steps, use the `release` skill.`
- `See [Issue tracker](docs/agents/issue-tracker.md) for label and triage workflow.`

Weak pointer (avoid): `See docs/misc.md.` — it does not tell the reader why to open it.

### 6. Update AGENTS placement convention

After slimming, update `AGENTS.md` so it records where each kind of document belongs. This prevents future edits from re-inflating AGENTS or README.

The convention should cover at least:

- README = user-facing overview/usage, no implementation details.
- AGENTS = assistant routing + project-specific constraints + a brief list of main features as navigation pointers (no detailed implementation).
- Project skills = repeatable procedures/operations.
- `docs/` = shared reference for humans and assistants.
- `CODING_STANDARDS.md` / `CONTRIBUTING.md` = shared rules for humans and assistants.

Keep the convention short (a small table or bullet list) and place it near the top-level doc rules in AGENTS.

### 7. Verify

- Every moved section has a reachable pointer.
- No critical rule is only implied by a filename; pointers state what the target contains.
- README contains no internal-only implementation detail.
- AGENTS lists the main features as brief navigation pointers and contains no detailed implementation or duplicated shared-rule text.
- Shared rules have exactly one canonical home.
- Links resolve (relative paths, correct filenames).

## Guardrails

- Do not delete information just because it is long; move it to the right place. Reason: slimming is about routing and audience fit, not information loss.
- Keep AGENTS to navigation pointers instead of a second README or changelog. Reason: assistants pay context cost for every line loaded from AGENTS. ✅ List each main feature by name and a short pointer to where its details live. ❌ Paste detailed behavior, flows, or long descriptions into AGENTS.
- Do not leave "see here" pointers without describing the target. Reason: unnamed pointers force readers to open files blindly and recreate context bloat.
- Do not invent project facts while rewriting. Reason: a slim wrong doc is worse than a verbose correct one; preserve meaning and mark unknowns for the user.
- Do not split into many tiny files with overlapping names. Reason: fragmentation makes navigation harder than the original bloat.

## Completion checklist

- Target files are shorter and scoped to their primary reader.
- Edge cases/details live in focused files with clear pointers.
- Shared human+assistant reference is in `docs/`.
- Shared human+assistant rules are in `CODING_STANDARDS.md` or `CONTRIBUTING.md`.
- Repeatable operations are extracted to project skills when applicable.
- `AGENTS.md` contains a doc-placement convention that prevents re-bloating.
- `AGENTS.md` lists the project's main features as brief navigation pointers.
