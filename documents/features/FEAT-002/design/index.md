# FEAT-002 補助設計資料索引

| 資料 | 内容 |
| --- | --- |
| [状態・永続化契約](state-and-persistence.md) | job/attempt/candidate状態、schema、lease、fencing、transaction、migration。 |
| [操作契約](operations.md) | 初回・修正受付、照会、中断、worker回復、生成、検証、版登録。 |
| [結果分類matrix](outcome-matrix.md) | 全外部・検証・登録・中断結果とattempt消費、job状態、candidate処分、安定code。 |
| [HTTP契約](http-contract.md) | 管理操作のmethod、URI、入力、成功・失敗JSON、冪等性。 |
| [API・Clean Architectureシーケンス・処理フロー設計](api-flows.md) | 画面と公開HTTP APIの対応、層間移動、内部Port、永続化・外部I/O境界。 |
| [外部adapter契約](external-contracts.md) | 外部LiteLLM service client、外部送信data、Nu validator UDS/sidecar、FEAT-003版登録port。 |
| [runtime設定](runtime-configuration.md) | worker、timeout、backoff、Secret、起動時検証、production gate。 |
| [画面設計仕様](screen-specification.md) | 新規生成、修正生成、処理詳細・履歴、状態復元、中断、失敗表示。 |
| [検証責務](test-strategy.md) | unit、PostgreSQL integration、HTTP、adapter、E2E、境界・構造検査。 |
| [結合テスト仕様](integration-test-specification.md) | Taskごとの画面E2Eシナリオ、単一結果ID、Browser開始点、画面操作、表示oracle、完了判定。 |
| [追跡表](traceability.md) | 正規化要件、Acceptance、操作、状態、外部境界、検証責務の対応。 |
