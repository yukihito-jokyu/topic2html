# DEC-FEAT-008 — Codex app-serverの認証・state境界

状態: **検証終了・production採用候補なし（2026-08-26、L3）**

後続決定: [DEC-FEAT-009](../../../../features/FEAT-002/decisions/DEC-FEAT-009.md)でapp-server固定制約を外し、LiteLLM ProxyとZ.AI GLMを採用した。本Decisionはapp-server不採用の根拠として保持する。

## 課題

[TD-FEAT-002-002](../../../technical-discovery/TD-FEAT-002-002/conclusion.md)で、Codex app-serverの生成開始、完了、中断と、個人accountを共有しない隔離実行が成立するかを動作検証した。認証方式だけでなく、production supportを含めて採用可能な境界を確定する。

## 検証対象

### A. Server専用API credentialと隔離state

資格情報を除外したfresh stateでoffline handshake、fake providerによる生成完了と中断に成功した。実証したのは資格情報なしprotocol prototypeであり、実OpenAI API credentialの読込み、認証、課金、失効は未検証である。

ただしOpenAI公式資料がapp-serverコマンドをproduction workloadではunsupportedとしているため、専用credentialを用意してもproduction候補にはできない。

### B. operatorの個人ChatGPT loginと既存Codex state

既存stateの起動でremote-control接続試行が観測され、個人account・端末設定・識別metadataがServer runtimeへ混入する。追加の認証済みprobeも安全レビューで停止された。production、prototypeとも採用しない。

### C. Browserで管理者にChatGPT loginさせる

現行要件にない利用者account連携、token保管、複数管理者、失効、callback、CSRFを追加する。app-serverのproduction非サポートも解消しないため採用しない。

## 決定

**A/B/Cのいずれもproduction採用しない。** BとCは技術的不可能ではなくsecurity・scope policyにより候補外とする。Aは資格情報なしprotocol prototypeとして動作したが、認証境界自体は未実証であり、app-serverも公式にproduction非サポートである。実API課金probeはこの非サポート条件を覆さないため、採否決定の目的では実行しない。

productionのFEAT-002は、Codex app-server固定制約を外してproduction-supported候補を比較調査することを推奨する。Codex SDKもGo Backendとの接続、中断、再開、認証境界が未検証であり、現時点では採用決定しない。要求・Initial Designの正式なL3変更が承認されるまで、特定runtime前提の詳細contractを確定しない。

## 確定した安全条件

- app-serverをprobeで使う場合もServer専用のtemporary/isolated stateを使い、operatorのCodex stateを共有しない。
- probe processの環境変数はallowlist方式とし、API key、access token、auth socket、MCP、plugin、skill、agent、analyticsを渡さない。
- `remoteControl/status/changed`のopt-outはmetadata流出抑止として使い、通信停止controlとはみなさない。`code_mode_host`等の不要機能を停止し、strict config、egress allowlist、未知notificationのfail-closedを別に強制する。
- app-server stdout、account ID、thread/turn ID、端末名、installation IDをBrowser、生成HTML、公開API、通常ログ、fixtureへ出さない。
- 通常CIは固定schemaとfake providerで完結させ、実account・実資格情報・外部networkを使わない。

## 次のDecision

1. app-server固定制約を外し、production-supported候補の比較調査を承認する（推奨）。
2. app-serverがproduction supportedになるまでFEAT-002を保留する。
3. unsupported riskを受容してapp-serverをproduction採用する（非推奨）。

3を選ぶ場合、次を追加のproduction gateとする。

- 専用credentialによる認証、失効、rate limit、timeout、retry、usage。
- process kill後resume、遅延・二重終端、並列job、長時間実行時のCPU・memory・process上限。
- pinned binary/schemaの更新互換性、security update、rollback手順。
- 非許可egressの遮断と、端末・account metadataが公開境界へ出ないことのproduction oracle。
- 未知method/notificationを受けたBackend adapterがfail closedになることの検証。

## 見直し条件

- OpenAIがapp-serverをproduction supportedへ変更した場合。
- Codex SDKがFEAT-002に必要な生成・stream・中断・状態回復を満たさないことが別probeで判明した場合。
