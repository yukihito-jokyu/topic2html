# TD-FEAT-002-008 結論

状態: **historical — 外部service境界への変更により製品判断への適用なし**

## Current applicability

本資料のFactは調査履歴として保持するが、Coding Plan、provider endpoint、model routing、provider契約は外部LiteLLMサービスの責務となった。利用可否をtopic2htmlの質問、Task、production gateへ戻さず、現行設計判断には使用しない。

## Fact

- 利用者はGLM Coding Planを契約済みである。
- Z.AIのSubscription Termsは、GLM Coding Plan quotaを公式対応tool内に限定し、別途書面合意がない限り、独自application、bot、website、SaaS等からmodel APIを直接利用するscenarioへ使わないよう定めている。
- Coding PlanのOpenAI Chat Completions endpointは`https://api.z.ai/api/coding/paas/v4`で、一般API endpointとは別である。endpointを誤るとsubscription quotaを利用できない。
- Coding Planの現行対象modelはGLM-5.3、GLM-5-Turbo、GLM-4.7で、GLM-5.2/5.1要求はGLM-5.3へ自動routingされる。
- LiteLLM 1.97.0 local metadataでは、現行対象のうち`zai/glm-4.7`だけが200,000 input、128,000 output、Chat Completions parameterを解決できた。`zai/glm-5.3`と`zai/glm-5-turbo`は未登録である。TD007候補`zai/glm-5`はmetadataを解決できるが、公式の現行Coding Plan対象一覧にない。
- Z.AI一般APIのbase URLは`https://api.z.ai/api/paas/v4`で、`glm-5`はChat Completionsの利用可能modelに含まれ、最大131,072 output tokenを持つ。

## Interpretation

- topic2htmlは独自applicationからLiteLLMを介してmodel APIを呼ぶ構成に当たり、別途書面合意が観測されていない現状ではCoding Plan quotaをproduction backendへ採用できない。これは利用者が本人だけであることとは別のscenario制限である。
- `zai/glm-4.7`のmetadata観測はmodel能力の技術証拠として保持できるが、Coding Plan採用の根拠にはならない。TD007のLiteLLM 1.97.0 runtime/adapter証拠は一般API候補の検討へ保持できる。
- 一般API `https://api.z.ai/api/paas/v4`＋`zai/glm-5`は、公式availability、LiteLLM metadata、TD007のadapter probeが揃うcompatible routeの一例である。実model・endpoint・routingの選定はLiteLLM deployment configが所有し、製品Decisionにはしない。

## Limitation

- Z.AIとの別途書面合意は観測していない。将来合意が得られた場合は、その範囲を新しいDecisionとDiscoveryで評価する必要がある。
- Coding endpointへの実requestは行っていない。

## Decision impact

- 現行Decisionへの影響はない。Coding Plan、実model、provider endpoint、routing、provider契約をtopic2htmlの責務へ含めない。
- Coding Plan利用可否を利用者へ再提示しない。
