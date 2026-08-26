# Workflow Migration

## Current status

FEAT-001の旧review、利用者承認、handoffは履歴として保持するが、新receiptのcurrent gateへ推測で昇格させない。`workflow:status`はFEAT-001を`blocked_missing_current_receipts`として復元する。

FEAT-002の詳細設計以降の成果物とリポジトリ内の実装は、再議論するため削除済みである。Feature候補と要件の関係だけをPlanning成果物に残し、再開時は詳細設計前から進める。

旧migration 003を適用済みの外部PostgreSQLは、このPlanning rollbackでは変更しない。外部DBのtable・data削除は対象環境を特定した別の破壊的操作であり、再設計後にresetまたはdecommission migrationの要否を判断する。

## Legacy mapping

| Legacy artifact | Historical meaning | New profile | Migration action |
| --- | --- | --- | --- |
| `features/*/design-review.md` | 要件・Decisionとの整合review | `feature-assurance-review: provenance` | 参考にはできるが、原典から新eventで再reviewする |
| `features/*/implementation-readiness-review.md` | 実装可能性review | `feature-assurance-review: implementability` | 現行code/toolchainを含め新eventで再reviewする |
| `features/*/implementation-handoff.yaml` | 自己完結型の旧handoff | legacy snapshot | current gateに使わず、AI管理の`tasks.manifest.json`から生成するJSON viewへ置換する |
| `.ai/workflow/state.yaml` | 旧agentの進行メモ | legacy snapshot | current receiptに基づくproject statusで代替し、reader移行後にretireする |

## Revalidation order

1. 現行canonical成果物の矛盾をOwner Skillで解消する。
2. technical discoveryが必要な未検証主張を再確認する。
3. provenanceとimplementabilityを別identity・別eventで実行する。
4. 利用者の明示承認eventを成果物digestに結ぶ。
5. `tasks.md`、typed `tasks.manifest.json`、生成handoff JSONを検査し、その後にだけimplementation preflightへ進む。

利用者にYAML、digest、state enumの編集を求めない。
