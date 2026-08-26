---
name: task-breakdown
description: 人間承認済みの1 Feature設計を、論理責務・Acceptance・依存を持つimplementation-ready Taskへ変換する。未承認の技術詳細やfile pathを発明しない。
---

# Task Breakdown

## Preconditions

provenance/implementability assuranceと人間承認receiptがcurrentであること。state文字列だけを信じない。

## Owner

人間可読の正本は`features/{feature_id}/tasks.md`、制御用の正本は`tasks.manifest.json`。後者はAIが`.ai/workflow/task-manifest.schema.json`どおりに作り、利用者には編集させない。`implementation-handoff.json`はScript生成view。既存handoff YAMLはlegacy snapshotであり更新しない。

## Flow

1. operation/state/migration/test boundaryから論理Task候補を作る。各operation Acceptanceの最終ownerは一つとするが、独立検証可能・再利用可能な支援Taskは分離できる。
2. 各TaskにID、目的、含む責務、Out of Scope、Acceptance、検証責務、dependencyを持たせる。
3. Acceptanceのownerを一つにし、同じ受入条件を複数Taskへ複製しない。一方で、形式的な`1 operation = 1 Task`で強く結合した受入れを分断しない。
4. 未承認のfile path、symbol、framework API、library手順、将来event IDをTaskへ置かない。
5. Task ID、local dependency、`{feature_id, gate: implementation-completion}`形式のcross-feature dependency、Acceptance owner IDを`tasks.manifest.json`へ一度だけ記録する。対応するTask本文には`<!-- acceptance-owner: AC-... -->` markerだけをAIが挿入する。本文構造や表現をScriptで推測しない。
6. missing dependency、cycle、cross-feature target、Acceptance orphan/重複ownerをScriptで検査する。
7. handoff viewへTask DAG、上流参照、digestを生成する。review/approval receiptをmanifestへ混在させない。

## Exit

実装者がProduct/architecture contractを再設計せず開始でき、implementation eventがTask IDへ後から安全に結び付けられる。

次は`implementation-orchestrator`。
