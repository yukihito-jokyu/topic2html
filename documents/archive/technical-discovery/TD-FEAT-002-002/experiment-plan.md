# TD-FEAT-002-002 実験計画

## 仮説

- H1: `codex app-server generate-json-schema`から、安定methodだけを使うversion固定contractを生成できる。
- H2: stdio transportならcontrol endpointをnetwork公開せず、Go Backendがchild processとしてapp-serverを所有できる。
- H3: schemaと未認証handshakeだけではmodel turnのend-to-end、課金・認証失敗、cancel実効性、process再起動後のresumeを確定できず、専用環境の認証済みsmokeが別途必要である。
- H4: daemon/Unix socketはprocess再利用に有利だが、初期リリースではownership、multi-job routing、credential sharingの追加検証が必要である。
- H5: app-server commandとstdio stable schemaがproduction workloadで公式にsupportされる。

## 候補

| 候補 | 期待 | 棄却条件 |
| --- | --- | --- |
| A. Backend所有child process + stdio | endpoint非公開、要求ごとの障害隔離 | 起動cost、cancel、結果取得、process終了が成立しない |
| B. Backend限定daemon + Unix socket | process再利用、複数job処理 | thread routing、障害回復、認証共有が複雑または未検証 |
| C. loopback WebSocket | transport監視が容易 | 不要なnetwork listenerと認証設定を増やす |
| D. OpenAI API直接利用 | 一般API資料が豊富 | Codex app-server固定要件を満たさない |

## Probe

1. `codex-cli`、Go、OS/architecture、repository revision、dirty/untrackedを記録する。
2. stable schemaと`--experimental` schemaを一時領域へ生成し、file一覧とchecksumを取得する。
3. stable schemaからrequest method、notification、thread/turn、interrupt、error、output itemの型を抽出する。
4. stdio app-serverを起動し、schemaに従う初期化handshakeと未知methodのerror応答を確認する。model turnは開始しない。
5. app-serverを終了し、stdout/stderr、exit、再実行結果を記録する。
6. 実accountを使う最小turn、cancel、timeout、再起動/resumeは、新しい権限とnetworkが許可された専用smokeとして分離する。
7. OpenAI公式資料でapp-server command、stdio transport、代替SDKのproduction supportを確認する。

## 判定

- schemaとoffline handshakeで確定できる事項は`fact`とする。
- 実model callなしでは確認できない事項を`limitation`とし、Feature Designで成功contractへ昇格させない。
- stable schemaに必要methodがない場合、experimental methodを無断採用せず`decision_required`とする。

## 証拠

- raw command、runtime、revision、input/output checksum、exit、時刻、実行identityを`evidence/runs/`へexclusive-createする。
- 生成schemaはcacheとして一時領域へ置き、採用するmethod/typeとschema digestだけをcanonical結論へ残す。
