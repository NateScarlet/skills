# HTML Report Guide

Generate the user-facing spec-review confirmation report as a single self-contained HTML file in `.scratch/`. Use Tailwind CDN for styling. No other runtime dependencies. No app code, no interactivity.

Only generate this report when there are items that need user confirmation. If there are no confirmation items, do not read this guide and do not generate a report; reply with “无待用户确认项” and state the review scope. If there are only issues the main agent can fix directly, still do not read this guide and do not generate a report.

## Scaffold

```html
<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>Spec Review 报告 - {{target}}</title>
    <script src="https://cdn.tailwindcss.com"></script>
    <style type="text/tailwindcss">
      @theme {
        --font-sans: "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans CJK SC", sans-serif;
        --font-mono: ui-monospace, "Cascadia Mono", "Consolas", monospace;
      }
    </style>
  </head>
  <body class="bg-stone-50 text-slate-900 font-sans antialiased">
    <main class="max-w-5xl mx-auto px-6 py-10 space-y-8">
      <!-- header -->
      <!-- summary -->
      <!-- confirmation items -->
      <!-- basis / scope -->
    </main>
  </body>
</html>
```

## Content Rules

- The report is for **user confirmation only**. Do not include “needs fix” items; those go directly to the main agent as an actionable message.
- No bracket markers like `【新增约束】`. Use plain category labels: `新增约束`, `移除功能`, `添加降级`, `添加容错`.
- Do not include options or recommendations for the user; options are user-defined.
- Every claim must point to evidence: spec location/quote and user basis (or “无”).

## Sections

### Header

- Title: `Spec Review 报告`.
- Subtitle: one sentence describing what was reviewed.
- Meta line: target, review time, reviewer, verdict.
- No introduction paragraph. Go straight to the summary.

### Summary

A compact row/grid of counts:

- Findings total
- Needs user confirmation
- Already checked (no issue)

Keep it factual. No decorative charts.

### Confirmation Items

One card per item. Each card includes:

- ID (`C-001`)
- Category label pill (plain text) placed before the title
- Short title
- Location
- Current spec quote
- Basis (user quote, or “无”)

Do not add a “待确认” badge; the whole report is confirmation-only.
Do not include options and do not explain why confirmation is needed.

Use clear visual hierarchy: card border, small label text, quote block. Keep prose short.

### Basis and Scope

Two or three small blocks/lists:

- User quotes / confirmed decisions (evidence)
- Coverage scope
- Gaps / missing basis

## Style

- Lean editorial, not dashboard-noise. Generous whitespace, clear type scale, quiet borders.
- Color sparingly: slate/stone base, one accent for focus, amber for confirmation, red only when needed.
- Use `text-xs uppercase tracking-wider` for small section labels.
- Keep the page static and printable.
- Prefer bullets and short fields over paragraphs. If a sentence can be a bullet, make it a bullet.
