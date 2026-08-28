# TD-FEAT-002-008 実験計画

## 候補

| 候補 | 条件 | 判定 |
| --- | --- | --- |
| A. Coding Plan + LiteLLM + `zai/glm-4.7` | 独自application利用が契約上許容され、model metadataを固定可能 | 書面合意なしでは棄却 |
| B. 一般API + LiteLLM + `zai/glm-5` | TD007のadapter証拠とmetadataを保持できる | LiteLLM configがcompatible routeを選ぶための技術候補 |
| C. Z.AIとの別途書面合意 + Coding Plan | 独自application利用条件と対象endpoint/modelが合意される | 合意が存在する場合だけ再検討 |

## 文書・metadata確認

1. Z.AI公式のSubscription Terms、Coding Plan overview、OpenAI Chat Completions endpoint、対象modelを確認する。
2. LiteLLM 1.97.0 local model cost mapでCoding Plan現行modelとTD007候補のmetadataを比較する。

## 実API確認

このDiscoveryでは実API requestを行わない。外部契約で棄却されたendpointへrequestを送らず、一般APIまたは別途書面合意された境界が確定した場合だけ、DEC-FEAT-009のproduction gateで実接続を扱う。
