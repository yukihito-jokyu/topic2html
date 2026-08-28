# Workflow evidence mode 実物モック

## 目的

host event ledgerの有無をPlanning開始時に判定し、存在しない入力を後工程で突然必須にしない。host ledgerがある場合の厳格なreceipt検証は維持し、ない場合は同一orchestrator session内の独立reviewと明示承認だけを一時的な進行根拠にする。

## Routing

| 観測 | mode | 許可する進行 | 禁止 |
| --- | --- | --- | --- |
| workspace外のhost ledgerが注入済み | `host_ledger` | current receiptに基づくTask分割、preflight、実装gate | 古いreceipt、identity衝突、digest不一致の利用 |
| host ledgerなし、同一sessionでprovenanceとimplementabilityが別identityでpassし、その後に利用者が明示承認 | `session_evidence` | 同じsession内のTask分割と後続preflight | durable receiptの生成、別sessionでの承認再利用、review前の承認採用 |
| host ledgerなし、reviewまたは承認を現在sessionで観測できない | `session_evidence` | 必要なreviewまたは承認へroute | Task分割、実装開始、過去会話からの推測承認 |

## Skillが利用者へ見せる説明

### host ledgerあり

`レビューと承認の永続証跡がcurrentです。Task分割へ進みます。`

### host ledgerなし・現在sessionの証拠あり

`この環境にはhost ledgerがないため、現在sessionで確認した独立レビュー2件と明示承認を使ってTask分割へ進みます。この根拠はsessionをまたいで再利用しません。`

### host ledgerなし・現在sessionの証拠なし

`永続証跡は利用できず、現在sessionにも必要なレビューまたは承認がありません。欠けている工程だけを再実行します。`

## 不変条件

- repository内または一時directoryへ、host提供を装ったledgerやreceiptを作らない。
- `session_evidence`を`host_ledger`、`current_receipt`、署名済み証拠と表示しない。
- sessionをまたぐ再開ではcanonical digestを再観測し、独立reviewと人間承認を再取得する。
- Task、handoff、実装結果の構造検査とdigestによる陳腐化検知はevidence modeに関係なく実行する。
