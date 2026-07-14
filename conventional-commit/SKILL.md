---
name: conventional-commit
description: "Format git commit messages as type(scope): description, per-type rules for the subject line"
disable-model-invocation: false
---

# conventional-commit

Every commit must pass **conventional commit** format and its type rules.

## Subject line

`type(scope): description` — English, 80 chars max. Scope optional.

Body after a blank line.

## Type by visibility

| Type | Visibility | Scope |
|------|-----------|-------|
| feat | user-visible | new feature |
| fix | user-visible | bug fix |
| refactor | user-invisible | zero user-facing effect |
| chore | user-invisible | config, CI, build, tooling |
| test | user-invisible | test changes |
| ci | user-invisible | CI configuration |
| build | user-invisible | build system |

## fix subject

"fix" already names the action, so the description must not echo it:

1. **State the problem** — start with "should/not" or equivalent.  
   ✅ `fix: should not crash on empty input`  
   ❌ `fix: prevent crash on empty input` — verbs re-state the action
2. **User-visible behaviour only** — no implementation detail.  
   ✅ `fix: login fails for unicode emails`  
   ❌ `fix: normalize email before lookup`

## feat subject

- **User-visible behaviour only.**  
  ✅ `feat: add login page`  
  ❌ `feat: add LoginButton component`

## refactor / chore / test / ci / build

- User-invisible changes only — when the user sees nothing different.
