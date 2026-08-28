# session evidenceプロトタイプ確認

## 対象

- スクリプト: `prototype/session_event_adapter.py`
- 入力: `prototype/fixtures/valid-session.json`
- 未加工生成物:
  - `runs/run-001/status.json`
  - `runs/run-002/status.json`
- 比較基準: `mock/session-evidence-status.json`

## 入出力対応

| 入力・検査 | 出力への反映 |
| --- | --- |
| `repository` | `repository` |
| `feature_id` | `state.features`のkeyとfinding message |
| 同一session・同一digestの設計完了 | session gateの前提 |
| 別identityのprovenance review pass | `provenance_review: current_in_session` |
| 別identityのimplementability review pass | `implementability_review: current_in_session` |
| review後の明示的な人間承認 | `approval_evidence: explicit_human_approval_in_current_session` |
| session evidenceであること | 非永続findingと`requires_reconfirmation_after_session: true` |

## 実行結果

- 正常系2回: ともに終了コード`0`
- 2生成物のbyte比較: 一致
- 生成物と実物モックのbyte比較: 一致
- 3ファイルのSHA-256: `ecc6cc2509486de7ee707d890538476915c053bb36c043c0329bc1ee7c9be050`
- 承認欠落: 終了コード`1`、出力なし
- identity衝突: 終了コード`1`、出力なし
- 既存出力への上書き: 終了コード`2`、既存checksum不変
- 生成後の直接編集: なし

## 承認質問

上記プロトタイプ生成物を、完成版の実装承認内容を組み立てる基準として承認しますか。

回答: 承認（2026-08-27、現在の会話）

## 完成版の実装承認

### 維持するもの

- host event ledgerがある場合の厳格なreceipt検証
- Task・handoffの構造検査とcanonical digestによる陳腐化検知
- designer、provenance reviewer、implementability reviewerのidentity分離

### 追加するもの

- Planning開始時に`host_ledger`と`session_evidence`を明示的に選ぶ経路
- host ledgerがない場合、同一session内の設計完了、独立review 2件、review後の明示承認を一時的なgate根拠として扱う規約
- `session_evidence`を永続receiptと誤認させず、session終了後の再確認を必須にする状態表現
- task breakdownとimplementation preflightが同じevidence modeを解釈するためのadapter・Task・回帰テスト

### 変更対象

- `.agents/skills/planning-orchestrator/SKILL.md`
- `.agents/skills/task-breakdown/SKILL.md`
- `.agents/skill-references/workflow-contract.md`
- `tools/workflowctl/project_adapter.py`
- `tools/workflowctl/tests/test_workflowctl.py`
- 親repositoryの`.agents/skills/implementation-orchestrator/SKILL.md`
- 親repositoryの`Taskfile.yml`

### 追加しないもの

- repository内の偽host ledger・偽receipt
- session evidenceの永続化または別sessionでの再利用
- 利用者によるJSON、digest、state enumの手書き
- LiteLLM、GLM、画面設計、API設計への変更

### 責務と再現性

- AIは現在sessionで観測した設計、review、承認を構造化入力へ渡す。
- Scriptは順序、digest、session、identity分離を決定論的に検証する。
- 利用者は自然言語で承認し、内部形式を編集しない。
- 同一入力2回の生成物と実物モックはbyte単位で一致済みである。
- 完成版ではprototypeの意味規則を既存adapterへ統合し、既存host-ledger経路との回帰テストを追加する。

### 独立レビュー後の安全性補強

- 入力内の`session_id`相互一致だけでは過去session再生を拒否できないため、完成版はhost注入の`CODEX_SESSION_ID`との一致も必須にした。
- host session identityがない場合、別sessionの入力、gate不一致、subject不一致は終了コード`1`か`2`で出力を作らない。
- この補強は承認済みの「現在sessionだけ」「別sessionで再利用しない」を機械的に実現するもので、出力mockと責務境界は変更しない。

### 最終検証

- 初回独立レビュー: `changes_requested`（別session再生、gate失敗時出力、完成版再現性）
- 修正後独立再レビュー: `pass`、残存findingなし
- workflow unit test: 44件成功
- Skill topology / eval catalog / generated view検査: 成功
- Taskfile解析と`workflow:session-check`: 成功
- FEAT-002 Task Breakdown独立レビュー: `pass`、残存findingなし

### 承認質問

上記範囲で本番Skill、workflow contract、adapter、Task、回帰テストを変更してよいですか。

回答: 承認（2026-08-27、現在の会話）
