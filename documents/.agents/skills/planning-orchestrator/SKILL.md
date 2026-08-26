---
name: planning-orchestrator
description: 自然言語要求からimplementation-ready handoffまでを、導出stateとappend-only evidenceで再開・進行する。設計本文やstateを直接書かない。
---

# Planning Orchestrator

最初に共通workflow/artifact contract、Decision Policy、AGENTS.mdを読む。

## Routing

```text
requirements-structuring
→ feature-planning
→ initial-design（必要時）
→ technical-discovery（未検証技術主張がある時）
→ feature-design
→ feature-assurance-review: provenance
→ feature-assurance-review: implementability
→ human approval
→ task-breakdown
```

## Rules

- workflow設定がないprojectでは、共通contract、project adapter、typed handoff JSON generator、eval catalog検査を標準scaffoldから初期化する。利用者にYAMLを書かせない。
- root `task workflow:status`の実repo診断と、host event ledgerがある場合のproject adapter reducerから最上流の未完了Ownerを選ぶ。`state.yaml`を編集しない。
- Owner Skillの本文を代筆しない。
- 二つのassuranceは設計者および相互に異なるreview identityで別実行する。
- `changes_requested`はFeature Design、`decision_required`は前提説明付き人間Decisionへ戻す。
- 人間承認は両assurance current後に自然言語で求める。沈黙やreview passを承認扱いしない。
- 現在eventだけをprepare/bind/sealし、下流receiptを先取りしない。
- malformed canonicalはOwnerへ、repairable cacheはdoctorへ送る。

## Exit

次Ownerへrouting済み、またはTask/handoffとcurrent approval evidenceが揃いimplementation-readyである。
