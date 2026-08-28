# TD-FEAT-002-004 実験計画

## 候補

| 候補 | 期待 | 主な反証 |
| --- | --- | --- |
| A. 同期`/v1/chat/completions`（現状） | 既存probe済みの最小境界 | 応答永続化前の切断を再識別できない |
| B. `/v1/responses` + `background: true` + Redis polling | 先にIDを返し後から結果照会 | ID受領前の切断、Proxy restart、空結果bug |
| C. `/queue/chat/completions` | Proxy内の優先度queueを利用 | completionをawaitし、durable job ID・結果照会を返さない |
| D. provider-native非同期・batch | provider側のdurable IDを利用 | Z.AI/LiteLLM候補でcontractがない |

## Probe

1. LiteLLM 1.94.1のZ.AI Responses provider configをruntime introspectionする。
2. ProxyのResponses endpoint、polling state、background task sourceをversion固定installationから確認する。
3. client指定idempotency keyと`x-litellm-call-id`を扱うdata-plane sourceを確認し、重複抑止と相関を区別する。
4. experimental queueがdurable job IDを返すかsourceを確認する。
5. LiteLLM公式Proxy/Z.AI資料とupstream issueを照合する。
6. TD-FEAT-002-003のGo probeが実際に使用したendpointとupstream到達を再確認する。

## 判定

- sourceとruntime introspectionで明示された機能だけをFactとする。
- sourceから導くrestart挙動はInterpretationとして区別する。
- 実Z.AI、Redisを含むruntime動作を実行していない事項はLimitationに残す。
- Acceptanceを満たさない経路を、存在するという理由だけでproduction候補へ昇格しない。
