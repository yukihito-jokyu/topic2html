# TD-FEAT-002-004 — LiteLLMの障害後結果回収contract

## Question

LiteLLM Proxy 1.94.1とZ.AI GLMの組合せに、Go Backendが接続切断またはprocess停止後も、同じ生成を重複送信せずに識別・照会・回収できるproduction向け非同期contractがあるか。

## 対象条件

- 現行候補: self-hosted LiteLLM Proxy 1.94.1、`zai/glm-5`。
- 現行経路: Go Backendからprivate ProxyへのOpenAI互換HTTP。
- 比較対象: 同期Chat Completions、Redis cacheを使うbackground Responses polling、experimental queue、provider-nativeの非同期・batch経路。
- 障害対象: Go worker停止、GoがProxy応答を永続化する前の切断、LiteLLM Proxy停止。
- 秘密境界と実Z.AI production gateはTD-FEAT-002-003を維持する。

## Acceptance

1. clientが再送時に同一生成を識別できるidempotency key、またはprovider送信前に永続化できる安定IDがある。
2. 結果状態を後から照会でき、Go process停止後も回収できる。
3. LiteLLM Proxy停止後も処理を再開するか、未完了を確実に判定できる。
4. Z.AI経路で生成本文、terminal status、usageを欠落なく回収できる。
5. 同じclient keyでの再送が追加provider呼出しを作らないことをversion固定で証明できる。

## Rejection criteria

- clientが知る前にProxy生成IDが作られ、同一要求を再識別するcontractがない。
- background処理がProxy process内taskだけで実行され、restart後に再開されない。
- polling結果が完了を示しながら本文またはusageを失う既知不具合が対象versionにある。
- Z.AIがnative Responses contractを持たず、未検証の変換経路に依存する。
