# TD-FEAT-002-007 — current LiteLLMとZ.AI GLMのproduction smoke候補

## Question

2026-08-26時点の安定版LiteLLM 1.97.0で、`zai/glm-5`または`zai/glm-5.1`をtopic2htmlの固定aliasへ割り当てたとき、1.94.1暫定候補よりもproduction gateへ適した、認証分離・通常/stream応答・cancel・64,000 output指定・provider再送上限・error/log秘匿を持つ候補を選べるか。

## 背景

- 既存TD-FEAT-002-003はLiteLLM 1.94.1 + `zai/glm-5`をfake Z.AIで確認した暫定候補である。
- PyPIの2026-08-26時点の最新安定releaseは1.97.0であり、Z.AI公式にはGLM-5.1も掲載されている。
- 実APIは費用が発生するため、まずfake providerで候補を絞り、利用者の明示許可後に最小の実API smokeを行う。

## Acceptance

1. 専用Proxy keyとZ.AI keyが分離され、誤Proxy keyはupstreamへ到達しない。
2. non-stream/streamの完全text、usage、client cancel時のupstream cancelが成立する。
3. `max_tokens: 64000`がprovider requestへ保持され、`thinking`、tools、structured outputを暗黙追加しない。
4. Router/deployment retry 0で、429時のprovider送信数を観測する。1送信にできなければ最大数と費用riskを残す。
5. prompt、HTML、両keyが通常logへ出ない。provider生errorの伝播有無を記録する。
6. model metadata、context/output上限、価格情報の対象model一致を確認する。

## 棄却条件

- Chat Completionsの通常/stream/cancelまたは認証分離が成立しない。
- model metadataがなく、64,000 outputと費用上限を固定できない。
- 1.94.1より新しい重大regressionがあり、構成で閉じられない。
