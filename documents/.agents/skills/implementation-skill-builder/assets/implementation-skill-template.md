---
name: impl-<scope>
description: <Front-load exactly what implementation work this skill owns, when it should trigger, and the closest adjacent work it should not own.>
---

# <Implementation Skill Name>

## Directory Layout

```text
impl-<scope>/
├── SKILL.md
├── capability.json   # registry生成のcanonical metadata
├── references/       # 必要な技術・配置・判定表だけ
├── scripts/          # このSkill固有の決定論処理だけ
└── tests/            # Skill-local scriptのunit/fixture test
```

不要なdirectoryは作らない。共通invariantはroot`scripts/`、Taskfile、CIへ置く。positive/negative/edge evalはproject共通の`documents/.ai/skill-tests/impl-<scope>/`に一だけ置く。

## Goal

<What repeatable implementation capability this skill provides.>

## Use When

- <trigger>

## Do Not Use When

- <adjacent scope owned elsewhere>
- <feature-specific one-off work that does not justify a skill>

## Required Inputs

- `features/{feature_id}/implementation-handoff.json`（生成manifest。移行期間はYAML互換viewも参照可）
- <relevant approved design>
- `AGENTS.md`
- <relevant existing code/conventions>

## Project Evidence

Rules in this skill are grounded in:

1. <AGENTS.md or explicit project rule>
2. <approved design/decision>
3. <dominant repository pattern>

Do not turn a single incidental example into a repository-wide rule.

`capability.json`にSkill名、capability、evidence path、statusを記録する。evidence pathの消失、capability重複、registry差分はpromotionを失敗させる。

## Owned Implementation Scope

- <logical responsibility>

## File Placement Rules

<Technology-specific paths and placement conventions may be defined here because this is the Implementation domain.>

## Autonomous Decisions

- <local/reversible implementation choices>

## Escalate When

- implementation requires a new Business Rule
- implementation requires changing Initial Design or a cross-feature contract
- implementation requires adopting a new library/framework not already approved
- implementation would violate an approved constraint

## Procedure

1. Read the implementation handoff and identify tasks owned by this skill.
2. Inspect the closest project conventions and existing analogous code.
3. Implement the smallest coherent change satisfying the task acceptance criteria.
4. Add or update tests at the appropriate boundary.
5. Run the validation commands below.
6. Report any design mismatch instead of silently changing planning artifacts.

## Validation

- `<build command>`
- `<test command>`
- `<lint command>`
- `<Skill-local script tests when scripts/ exists>`
- `<positive / negative / edge eval>`

## Completion Criteria

- Task acceptance criteria are satisfied.
- Project conventions are respected.
- Validation passes.
- No unapproved architecture/business decision was introduced.
