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
    <meta name="color-scheme" content="dark" />
    <title>Spec Review 报告 - {{target}}</title>
    <script src="https://cdn.tailwindcss.com"></script>
    <style type="text/tailwindcss">
      @theme {
        --font-sans: "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans CJK SC", sans-serif;
        --font-mono: ui-monospace, "Cascadia Mono", "Consolas", monospace;
      }
    </style>
  </head>
  <body class="bg-slate-950 text-slate-100 font-sans antialiased selection:bg-sky-500/30 selection:text-sky-100">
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

- Dark editorial, not dashboard-noise. Dark slate canvas (`bg-slate-950`), elevated cards (`bg-slate-900/60`), quiet borders (`border-slate-800`), primary text (`text-slate-100`), secondary text (`text-slate-400`).
- Color sparingly: one accent for focus (`sky-400`, e.g. quote block and section labels), amber (`amber-400`) for confirmation, red (`red-400`) only when needed.
- Use `text-xs uppercase tracking-wider` for small section labels.
- Keep the page static and printable.
- Prefer bullets and short fields over paragraphs. If a sentence can be a bullet, make it a bullet.
