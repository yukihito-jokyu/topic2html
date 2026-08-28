# TD-FEAT-002-003 結論

Outcome: **historical_superseded_by_external_service_boundary**

## Current applicability

本資料のFactとprobe evidenceは保持するが、self-hosted LiteLLM runtime、container、model、provider endpoint、credential、retry、production gateの採用結論はDEC-ARCH-005の外部service化により失効した。現行設計で再利用できるのは、OpenAI互換HTTP、stream/cancel、client認証分離、error本文を信頼しないというclient側の観測だけである。

## Fact

- LiteLLM Proxy 1.94.1は`zai/` providerと`ZAI_API_KEY`を使用し、OpenAI互換のChat Completions境界を提供する。
- Z.AIの一般APIはCoding Plan用endpointと分離されている。topic2htmlは一般APIだけを使用する。
- LiteLLM 1.94.1のmodel metadataでは`zai/glm-5`を解決できる。`zai/glm-5.1`はproviderへroutingできるがmodel metadataを解決できなかったため採用候補から外す。
- localhostの疑似Z.AIを使ったprobeで、model aliasから`glm-5`への変換、LiteLLM client keyとZ.AI keyの分離、通常応答、streaming、中断時の上流HTTP cancel、429写像を確認した。
- wrong client keyは上流へ到達しなかった。probeの通常設定では、合成key、prompt marker、生成HTML markerはLiteLLM stdout/stderrに現れなかった。
- LiteLLMが対応parameterとして示す`thinking`をmodel設定へ固定すると、下位Z.AI SDKが未対応keywordとして拒否した。採用baselineでは`thinking`を明示送信しない。
- Routerとdeploymentで再試行を0指定しても、429時には下位Z.AI clientが合計3回上流へ送信した。Go側でさらに自動再試行すると呼出回数が乗算される。
- Providerの429本文はLiteLLM応答へ伝播した。Go BackendはLiteLLMの生errorを管理画面・通常ログへ出さず、安全な内部codeと要約へ変換する必要がある。
- GHCRの`v1.94.1`にはlinux/amd64とlinux/arm64の固定manifestが存在する。
- 利用者はGLM API keyを保有しているが、probe processには`ZAI_API_KEY`が注入されていなかった。実Z.AIへの認証済みsmoke、課金、品質、実rate limitは未実行である。

## Interpretation

方向として採用可能なのは、**Go BackendからprivateなLiteLLM ProxyへOpenAI互換HTTPで接続し、ProxyだけがZ.AI一般APIのGLMへ接続する構成**である。LiteLLM 1.94.1と`zai/glm-5`はfake providerでadapter挙動を確認した暫定候補であり、実modelのproduction採用を証明したものではない。Browser、生成HTML、Nu HTML CheckerはLiteLLM、Proxy key、`ZAI_API_KEY`へ到達させない。

生成処理の試行回数はGo Backendが業務上の正本として所有する。一方、単一試行内のprovider-level 429再送はLiteLLM/Z.AI clientに残り、最大4業務試行では最大12 provider送信になり得る。Goは同じ試行を自動再送しない。下位再送を1回へ制限できる構成を実証するか、最大送信数と費用riskを利用者が承認するまで、この暫定候補をproduction採用しない。

LiteLLMは状態・版・試行・公開データを所有しないstateless adapterとして運用し、管理UI、virtual key DB、budget DBを初期リリースでは使用しない。model aliasはGoへ`topic2html-glm`だけを公開し、実provider modelの変更を構成境界へ閉じ込める。

## 暫定候補の制約

- 暫定候補はLiteLLM Proxy 1.94.1および`zai/glm-5`とし、production採用時は配備architecture別manifest digestを固定する。rolling tagを使わない。
- `glm-5.1`や`latest`へ自動追随しない。
- `thinking`、structured output、tool callingはFEAT-002 baselineで使用しない。完全HTML文書は通常のtext outputとして取得する。
- LiteLLMはprivate networkだけでlistenし、`sk-` prefixを持つ専用master keyでGo Backendを認証する。
- `ZAI_API_KEY`はLiteLLM processだけへ注入する。Go、Browser、生成HTML、Checker、通常CI、fixture、ログには渡さない。
- `DEBUG`を環境allowlistから除外し、verbose/request-body loggingを有効化しない。
- LiteLLMの生error本文を外部契約へ出さない。Goでtimeout、rate limit、provider unavailable、invalid response、cancelled等の安定codeへ写像する。
- Goのrequest context cancelをLiteLLMへ伝播させる。ただし製品上の中断成立は永続状態で保証し、遅延結果を採用しない。
- 通常CIは疑似Z.AIを使う。実Z.AI smokeは専用環境でのみ行い、入力を固定・最小化し、秘密値や生成内容を保存しない。

## Limitation / production gate

- 実`ZAI_API_KEY`を使う非stream/streamの最小smoke、実usage、実429/timeout、生成HTML品質は未検証である。API keyが専用smoke環境へ注入された後、費用発生を明示して実行する。これらがcurrentになるまでexact runtime/modelをproduction採用しない。
- `glm-5`のmodel metadata上の価格は運用見積りの参考であり、請求の正本ではない。Z.AI契約・価格変更時に一次資料で再確認する。
- probeはlocalhost fakeであり、production network policy、TLS、container read-only filesystem、resource上限、health/readinessを証明しない。
- LiteLLM 1.94.1更新時は、model metadata、thinking非使用、認証分離、stream/cancel、429再送数、error秘匿、manifest digestを再検証する。

## Decision impact

- 現行Decisionへの影響は、外部LiteLLM clientのOpenAI互換Chat Completions、stream/cancel、認証・error境界の参考証拠に限る。
- exact runtime/model、Z.AI credential、provider retry、container、provider契約のTask化・production gateには使わない。
