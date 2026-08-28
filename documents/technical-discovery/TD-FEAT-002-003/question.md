# TD-FEAT-002-003 — LiteLLM ProxyとGLMの生成境界

## Question

Go Backendがself-hosted LiteLLM Proxyを内部HTTP境界として利用し、Z.AI GLMでHTMLを生成するとき、GLM API keyをBrowser・生成HTML・Go processへ渡さずに、生成完了、streaming、中断、timeout、error分類をproduction向けに実装できるか。

## 対象条件

- LiteLLM候補: 1.94.1。Python 3.14.2、darwin/arm64でprobeし、productionでは署名済みcontainer imageとdigest固定を前提とする。
- Model候補: Z.AI general APIの`glm-5`。LiteLLM model cost mapとprovider変換が一致する固定modelを優先する。
- Backend runtime: Go 1.26系。
- 外部境界: Go Backend → 内部LiteLLM Proxy → Z.AI general API。
- Secret: `ZAI_API_KEY`はLiteLLM processだけへ注入し、Go Backend、Browser、生成HTML、DB、通常ログ、fixtureへ渡さない。
- 通常CI: fake Z.AI upstreamを使い、実API key、外部network、料金を使用しない。
- 実service smoke: 専用`ZAI_API_KEY`がtest環境へ明示注入された場合だけ実行する。

## Acceptance

1. LiteLLM Proxyが固定aliasを`zai/glm-5`へ変換し、Z.AI互換`/chat/completions`へ送る。
2. Proxy client認証とZ.AI provider認証を分離し、誤ったclient keyではupstreamへ到達しない。
3. 非stream生成とstream生成から同じ最終HTML本文を取得できる。
4. Go側のHTTP context cancelがLiteLLMを通じて進行中upstream requestへ伝播する。
5. timeout、429、5xx、不正応答を、公開境界へprovider生errorを出さない安定codeへ写像できる。
6. prompt、生成HTML、API key、LiteLLM master key、provider response本文を通常ログへ出さない設定を強制できる。
7. GLM model名、context/output上限、thinking、token/cost計測に必要なmodel metadataを固定できる。
8. LiteLLM processのhealth、起動失敗、再起動、version不一致をGo Backendから判定できる。

## Rejection criteria

- GLM API keyをGo BackendまたはBrowserへ渡す必要がある。
- client切断後もupstream生成を停止できず、resource/cost上の許容条件を満たせない。
- LiteLLMがGLM responseを安定したOpenAI互換responseへ変換できない。
- model metadataが欠け、token/cost上限をproductionで強制できない。
- Proxyを外部公開するか、認証なしで到達可能にする必要がある。
- 実GLMがDEC-FEAT-005/006のHTML合格条件へ到達できず、自動再試行でも実用的でない。
