# FEAT-002 runtime・設定契約

## 起動時に検証する設定

| 設定 | 初期値・制約 |
| --- | --- |
| worker concurrency | 2。0以下または2超を初期リリースで拒否。 |
| lease / heartbeat | 30秒 / 10秒。heartbeatはleaseの1/3以下。 |
| LLM total / idle timeout | 30分 / 2分。idleはstream chunk間。 |
| generation retry delays | 5秒、30秒、120秒。Retry-Afterは0–1時間で優先。 |
| revision source read retry | 5秒、15秒、45秒、135秒。初回を含む5回目の一時障害で非消費failed。 |
| version registration retry | 5秒、15秒、60秒、300秒、以後300秒上限。回数上限なし。5回連続または最初の失敗から30分でalert。 |
| Nu UDS / client / child | `/run/topic2html/nu.sock` / 5.5秒 / 5秒、`-Xmx256m`。 |
| validator sidecar | concurrency 2、CPU上限2、memory 768 MiB、PID 128、process tmpfs 64 MiB。read-only/non-root/capability 0。 |
| validator identity | 専用sidecar UID/GIDと、許可するBackend peer UID/GIDを明示設定する。root、wildcard、world-writable socketを拒否。 |
| Nu retry delays | 5秒、15秒、45秒、135秒。初回を含め5回。 |
| input | DEC-FEAT-017。body 64 KiB。 |
| output | `max_tokens: 64000`、1 MiB。 |
| prompt versions | system templateとretry templateの不変version ID。未登録versionで起動しない。 |

worker数2はTD-FEAT-002-005の2 process並行観測に合わせる。DB connection poolはHTTPとworkerで枯渇しない上限を設定し、workerが外部I/O中にconnection/transactionを保持しない。

## Secret・接続

- Go process: PostgreSQL接続、外部LiteLLM serviceのclient credential、base URL、安定aliasを`cmd`だけが読み、検証済み値をadapterへ注入する。
- 外部LiteLLM service: runtime、GLM route、provider credential、内部retryを所有する。topic2htmlのprocess、container、Taskfile、開発topologyへ組み込まない。
- Nu validator sidecar: Secretを一切注入せず、network none、read-only root、全capability削除、non-root、専用UDS volumeだけを与える。Backendへcontainer runtime socketを渡さない。
- Browser: 上記を一切受け取らない。FEAT-001のsession/CSRFだけを管理HTTPへ使う。

LiteLLM URLはTLS付きendpointだけを許可し、userinfo、query、fragmentを拒否する。Browser、生成HTML、Nu validatorから到達させない。

外部serviceが安定aliasを契約上利用可能なGLM routeへ解決する。実model・provider endpoint・routing・内部retryはservice側責務であり、Go requestへretry制御値を送らない。起動時はbase URL、TLS、client credential、aliasの形式だけを検証し、service内部configやruntime digestを要求しない。

## Health・shutdown

- HTTP readinessはPostgreSQL接続、schema version、prompt version、Nu UDS healthを確認する。外部LiteLLMサービスは、契約に認証済みhealth APIがある場合だけworker readinessへ反映し、ない場合は通常の生成要求の安定失敗分類と運用alertで扱う。外部生成とNu HTML検証を通常readinessで実行しない。
- worker readinessは新規claim可否を表し、既存HTTP readを不要に停止させない。
- graceful shutdownは新規claimを止め、local contextをcancelし、leaseを不正に延長せず終了する。未確定外部callはDEC-FEAT-011で回復する。
- logs/metricsはjob/attemptの不透明ID、status、duration、安定code、queue depth、lease回収数だけを扱う。topic、指示、HTML、Secret、生errorをlabel/bodyにしない。
- source read回復はfailure count、最終安定分類、待機時間を、版登録回復は`registration_failures`、最初の失敗からのduration、次回時刻、alert状態を低cardinality metric/logとして扱う。source ID、topic、HTML、SQL、生errorを含めない。
- 版登録COMMIT結果不明は専用counterと照合durationを記録し、通常の`registration_failures`へ加算しない。不整合組の検出では永続`integrity_state=quarantined`を確定し、生成workerの新規claim readinessを落としてalertする。隔離jobはclaim・中断・自動更新から除外し、operator recovery commandが許可された整合条件を同一transactionで再証明するまで維持する。隔離件数、最古隔離時間、recovery outcomeを低cardinality metricと監査logへ記録し、HTML・SQL・Secretを含めない。

## 開発topology

FEAT-002有効後の`task dev`はBackendを開発用containerとして起動し、validator sidecarと専用named volumeの`/run/topic2html/nu.sock`を共有する。Backend containerはPostgreSQL 18と外部LiteLLM test doubleへ接続し、HTTPだけをloopbackへ公開する。Frontend Viteはhostで動作し、`/admin/api`、`/admin/auth`、`/auth`をそのBackendへproxyする。

validator sidecarはproductionと同じnetwork none、read-only、capability 0、non-root、Secretなしを維持する。外部LiteLLM client credentialはBackendだけへ渡し、Z.AI credentialを設定しない。Backend/validatorのどちらにもDocker/containerd socketをmountしない。

通常のGo unit/HTTP testはNu port doubleを使い、Linux sidecar integrationだけが実UDS/JRE/JARを使う。Taskfile、開発compose相当、親READMEは実装と同時にこの入口へ更新し、macOS hostからColima named-volume内socketへ直接接続する構成を採らない。

## Operator recovery実行境界

OP-GEN-009は通常Server/workerと別のoperator起動profileを使う。専用DB roleとappend-only監査log出力先が両方利用可能な場合だけ起動し、通常のHTTP listen、worker loop、外部LiteLLM client、Nu clientは組み立てない。対象job IDと確認用job IDを引数で受け、対話promptや任意SQL、成功/retry/failの手動選択を提供しない。監査logがopenできない、identityを証明できない、DB接続がread-write operator roleでない場合はtransaction開始前に失敗する。

## Production gate

implementation preflight / production運用前に、外部LiteLLM serviceのclient契約とNu validatorの実行境界について次をcurrent evidenceにする。

1. TLS、client認証、安定alias、`max_tokens: 64000`を含むstream request、完全HTML、Nu合格、usage有無の処理。
2. timeout/cancel/error秘匿。service内部のprovider retry、GLM route、provider credential、費用制御は検査対象外。
3. Linux targetでvalidator sidecar/JRE/JARの固定manifest/digest、non-root、read-only filesystem、validator network none、UDS volume、capability削除、resource limit、readiness/restart。
4. validator UDSのpeer/size/malformed/busy/client disconnectと、Nu 1 MiB、2並行、timeout/process停止、OOM分類。
