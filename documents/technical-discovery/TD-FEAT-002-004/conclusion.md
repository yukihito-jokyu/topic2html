# TD-FEAT-002-004 結論

Outcome: **no_production_recoverable_async_contract_in_candidate**

## Fact

- 現行のLiteLLM採用案はPython SDKの組込みではなくself-hosted Proxyであり、Go Backendとの境界はHTTPである。TD-FEAT-002-003のGo probeは`POST /v1/chat/completions`をProxyへ送り、Proxyがfake Z.AIの`/chat/completions`へ到達することを観測した。
- LiteLLM公式資料もProxyをOpenAI互換HTTP gatewayとして説明し、Z.AI Proxy例は`POST /v1/chat/completions`を使用する。
- LiteLLM 1.94.1には`POST /v1/responses`の`background: true`とRedis pollingが存在する。ProxyがUUIDを生成してRedisへ初期状態を保存し、process内の`asyncio.create_task`で生成を開始してからpolling IDをclientへ返す。
- LiteLLM 1.94.1のruntime introspectionでは、Z.AIのnative Responses provider configは`None`であり、Responses経路はChat Completions変換に依存する。
- 対象data-plane Python sourceから、client指定のidempotency keyで同じ生成を再識別するhandlerは見つからなかった。一方、clientが`x-litellm-call-id`を指定できるが、確認した処理は相関・logging用IDとしてrequest dataへ設定するもので、同じIDの再送を拒否したり既存結果を返したりする処理ではない。
- `/queue/chat/completions`は`experimental` endpointとして存在するが、`schedule_acompletion`をawaitしてcompletion responseを返す。durable job IDを先に返して後から結果照会するcontractではない。
- polling IDのcancel処理はRedis上のstatusを`cancelled`へ更新するだけで、確認したsourceではbackground task handleまたは上流requestを停止しない。実行中taskが後からterminal stateを更新する競合を排除するcontractは確認できない。
- open upstream issue #36275は、`background: true`と`polling_via_cache`でclient切断により上流がcancelされ、`completed`なのに`output`と`usage`が空になると報告している。報告上の影響範囲はv1.91.0以降で候補の1.94.1を含み、1.94.1 sourceも報告された原因と同じくbackground taskへ元requestを渡し、first chunk前のclient切断で上流をcancelする経路を持つ。runtime再現は実施していない。

## Interpretation

「Go BackendからLiteLLMへのHTTP要求」という認識は、採用済みProxy構成とprobeの範囲では正しい。ただし、GoがProxyへ要求を書き始めたことと、ProxyがZ.AIへprovider要求を送信したことは同じ事実ではない。Goが応答を永続化する前に停止した場合、どこまで進んだかを区別できないことが問題である。

background Responses pollingは、Go停止後にpolling IDから結果を回収できる可能性を持つが、1.94.1ではproduction代替にならない。IDはProxy側生成なのでclient受領・永続化前の曖昧区間が残り、生成taskはProxy process内にありrestart回復がsource上確認できず、cancelも実task停止を確認できない。さらに、対象versionを含むopen defect reportと原因に一致するsourceがある。`x-litellm-call-id`は曖昧区間の相関には利用できる可能性があるが、重複抑止・結果回収を保証しない。

したがって、現候補で検証済みなのは同期Chat CompletionsのHTTP境界までであり、「LiteLLMがdurable非同期実行と結果回収を提供する」とは主張できない。

## Limitation

- Redisを使うbackground pollingのruntime probeとProxy restart試験は実行していない。対象versionを含むopen defect report、原因に一致するversion固定source、durable再開contractの不足を根拠にproduction候補を棄却しており、修正版を採用する場合は再実験が必要である。
- 実Z.AI API keyを使った要求、課金、provider側idempotency・結果照会は未検証である。
- source検索でidempotency handlerが見つからないことは、将来versionやenterprise extensionを含む普遍的不存在の証明ではない。

## Decision impact

- DEC-FEAT-011では「LiteLLMへ送った＝Z.AIへ送信済み」と表現せず、GoがProxy呼出しを開始した後にprovider到達有無を判定できない曖昧区間として扱う。
- 1.94.1のbackground Responses pollingを回復方式として採用しない。将来候補にする場合は、open defectの解消、client idempotency、ID永続化、Proxy restart、cancel、Z.AI変換、terminal status・usageをTechnical Discoveryで実証する。
- 現行同期HTTP境界を維持する限り、曖昧区間を業務試行と費用上どう扱うかはL3 Decisionとして残る。
