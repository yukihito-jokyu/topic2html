# Skill Tests Changelog

## 2026-08-28

- `implementation-orchestrator`: 利用者が指定した工程別サブエージェント・モデルを、依存ゲートを守って反映する規約と回帰シナリオを追加。
- `implementation-orchestrator`: gate未達を後続工程の固定停止にしていた。Root Causeは未達findingの分類と復旧後の同一gate再検査が手順に欠けていたこと。self-recoverableのadapter/Script所有derived再生成・構造検査、Owner routing（planning再検証・assurance retry・verification・外部ledgerはhost/orchestrator event adapter提供主体、receipt lifecycle/bindingはOrchestrator/workflow tool）、decision-requiredのcanonical記録・人間回答・再承認、external-onlyの真正性確認・最小入力・再開checkpoint、反復停止の`metacognition`/`skill-maintainer` routing、subject外findingのworkflow defect扱いを追加し、対象・通常・Human Decision反対ケースを回帰シナリオ化した。

## 2026-08-15

- `impl-go-server-postgres`: lint対応時に冗長なコメントが再発したため、コメントを一文で簡潔にする規約と回帰シナリオを追加。
- `impl-go-server-postgres`: package宣言直前のコメントを禁止する規約と回帰シナリオを追加。
- `impl-project-verification`: Project実行用scriptを`scripts/`へ置く規約と回帰シナリオを追加。
