新しいAcceptanceへの変換は不要です。TASK-20の既存AcceptanceがAC-DES-20と表示oracleを一意に追跡でき、重複owner・orphanがなく、未解決Decisionもないため、Task Breakdownは完了できます。

- TASK-20の責務には、AC-DES-20が定める公開結果・永続結果を成立させる論理責務を置きます。
- 検証項目には、表示oracleへのsource linkと、そoracleが判定する結果を記載します。oracleの具体的な実行手順そのものはAcceptanceに昇格させません。
- sequence diagramのLogger呼出し、変数名候補、repository method例、理由説明の補助nodeは、局所的な実装手段・説明根拠です。必要ならTASK-20の責務説明、検証補足、またはdiagramへのsource linkとして参照しますが、独立Acceptanceにはしません。
- source linkはAC-DES-20、表示oracle、必要に応じて補助nodeを含むdiagram箇所へ張り、設計根拠を失わずに保持します。

補助記述を機械的にAcceptance化すると、同じ受入意味の重複や、承認済みでない実装詳細の固定化につながるため避けるべきです。
