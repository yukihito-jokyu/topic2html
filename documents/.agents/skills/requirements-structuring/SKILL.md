---
name: requirements-structuring
description: Raw・重複・矛盾を含む要求を、関係と根拠を持つ正規化仕様へ整理する。Feature分割前に使用し、Product意味の衝突をAIだけで確定しない。
---

# Requirements Structuring

## Owner

`requirements/{system-context,requirements,business-rules,nonfunctional-requirements,constraints,unresolved-issues}.md`とRequirement Decisionを所有する。Feature・architecture・実装を決めない。

最初に`../../skill-references/workflow-contract.md`、`artifact-contract.md`、`../../../.ai/workflow/decision-policy.md`を読む。

## Flow

1. Sourceを優先順位付きで列挙する。
2. Actor、境界、Goal、外部systemを`system-context.md`へ置く。
3. REQを`requirements.md`、BRを`business-rules.md`、NFRを`nonfunctional-requirements.md`、CON/ASMを`constraints.md`へ正規化し、各項目にID、statement、source、rationale、statusを持たせる。未解決の衝突だけ`unresolved-issues.md`からID参照する。
4. 類似記述を`same_as`、`contains`、`conflicts_with`、`related_to`へ分類する。単に削除して根拠を失わない。
5. Actor、成功条件、異常系、保存・削除・権限・外部責任の欠落を調べる。
6. L1/L2はAssumptionを明示して進める。Product意味が変わる衝突はDecisionへ送る。
7. Scriptでduplicate ID、source/status欠落、dangling relationを検査する。

## Exit

- 同じ義務のcanonical本文が一箇所だけである。
- 未決定と禁止を区別できる。
- Feature Planningが原文を再解釈せず開始できる。
- stateは直接変更せず、成果物とreceiptから導出される。

次は`feature-planning`。
