# topic2html Agent Guide

日本語で簡潔かつ丁寧に回答してください。

## 進行の入口

- 要件整理、Feature分割、設計、Task分割、Planningの再開は `planning-orchestrator` を使い、[`documents/AGENTS.md`](documents/AGENTS.md) に従う。
- 実装の開始・再開・完了判定は `implementation-orchestrator` を使う。手書きstateではなく、approved Task/handoff、外部event、append-only receipt、repository観測から導出したpreflight gateがcurrentの場合だけ開始する。
- 実装では必要に応じて `impl-go-server-postgres`、`impl-react-admin-ui`、`impl-project-verification` を使う。承認済みでない製品・業務・アーキテクチャ・security判断を実装で決めない。

## 役割境界

- Planning成果物のOwnerとDecision Policyは `documents/.agents/skill-references/`と`documents/.ai/workflow/decision-policy.md`を正本とする。registryとhandoff JSONは生成view、state/handoff YAMLはlegacy snapshotであり、いずれもcurrent gateを手編集で作らない。
- 実装Skillの不備、配置漏れ、誤発火は `skill-maintainer` で修正する。
- Go Server、管理UI、生成HTML隔離origin、PostgreSQLの責務境界は承認済みDecisionを守る。秘密値・認可情報をBrowser、生成HTML、ログ、fixtureへ出さない。

## 決定論的Workflow

- 利用者へYAML、digest、state enumの手書きを要求しない。
- LLMは意味判断・設計・反証・実装、ScriptはID・DAG・依存閉包・digest・receipt・derived stateを担当する。
- receiptは`event_id`単位でappend-onlyとし、final receiptを再bind/resealしない。retryは新event ID、sequence、supersedesを使う。
- Planning Taskへfile path、symbol、framework API、将来のimplementation event IDを逆流させない。Implementation eventがTask ID、base/head、changed paths、identityを所有する。
- review統合後もprovenance/implementability、preflight/conformanceは別実行・別identity・別receiptを維持する。

## ユーザー指摘の継続的改善

ユーザーから成果物、説明、質問、レビュー、進行、判断方法への指摘を受けたら、個別修正だけで足りるか、Skill・workflow規約の再発可能な不足かを判定する。後者は`skill-maintainer`で最小修正とregression scenarioを追加し、前者はSkillを不必要に一般化しない。

## コードスタイル

- Goの複合リテラルで`key: value`を記述する場合は、テストを含め、各フィールドを必ず別行にする。

## 検証

- 親READMEと、より近い`AGENTS.md`にあるTask・lint・test・build手順を使う。
- 変更前後で関連成果物とdiffを確認し、実行できなかった検証は理由を報告する。
