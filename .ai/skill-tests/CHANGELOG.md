# Skill Tests Changelog

## 2026-08-22

- `impl-react-admin-ui`: 既存featureにない層を単一の関数だけを根拠に導入しないよう、既存構成との比較、consumer・依存方向・公開境界による責務分割規約と回帰シナリオを追加。
- `topic2html-orchestrator`: 実装Taskの途中検証を完了扱いにして停止しないよう、受け入れ基準・必須検証・独立conformance reviewを統合した完了ゲートと回帰シナリオを追加。
- `topic2html-orchestrator`: subagentの監査指摘を修正した後、freshな再確認の最終報告を待たずに終了しない規約と回帰シナリオを追加。
- `implementation-preflight-review`: 承認済み依存Taskの実装漏れをPlanningへ誤って差し戻さないため、`return_to_implementation`と回帰シナリオを追加。
- `topic2html-orchestrator`: TaskからGitHub Issue、次に着手するIssueへの追跡契約がなく、次の作業を一意に特定できなかったため、TaskごとのIssue状態・依存・受け入れ基準参照と、順序規則による`next_action`、明示許可時だけのIssue作成規約を追加。回帰シナリオ: `topic2html-orchestrator/task-issue-next-action-traceability.yaml`。
- `skill-maintainer` / `task-breakdown` / `planning-orchestrator` / `topic2html-orchestrator`: workflow規約だけを直し、実行Skill・成果物Owner・検証を更新しない再発を防ぐため、4層の変更対応表、handoff schema、Task OwnerによるIssue追跡、Orchestratorの検証ゲートへ責務を分離した。対応表は、規約Owner=`implementation-handoff-schema`、実行Owner=`planning-orchestrator`、成果物Owner=`task-breakdown`、検証Owner=`skill-maintainer`と回帰scenarioである。回帰シナリオ: `skill-maintainer/execution-owner-coverage.yaml`、`task-breakdown/task-issue-next-action-contract.yaml`、`topic2html-orchestrator/task-issue-next-action-traceability.yaml`。

## 2026-08-15

- `impl-go-server-postgres`: lint対応時に冗長なコメントが再発したため、コメントを一文で簡潔にする規約と回帰シナリオを追加。
- `impl-go-server-postgres`: package宣言直前のコメントを禁止する規約と回帰シナリオを追加。
- `impl-project-verification`: Project実行用scriptを`scripts/`へ置く規約と回帰シナリオを追加。
