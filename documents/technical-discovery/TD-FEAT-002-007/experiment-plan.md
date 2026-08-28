# TD-FEAT-002-007 実験計画

## 候補

| 候補 | 位置づけ |
| --- | --- |
| A. LiteLLM 1.94.1 + `zai/glm-5` | 既存probe済みの現状維持。429で3 provider送信。 |
| B. LiteLLM 1.97.0 + `zai/glm-5` | modelを維持してruntime更新差だけを評価。 |
| C. LiteLLM 1.97.0 + `zai/glm-5.1` | Z.AI現行上位model。metadata、変換、価格が揃う場合だけ実API候補。 |

## 無課金probe

1. PyPIのexact 1.97.0とhashを固定した隔離venvを作る。
   - Proxy dependencyは無固定解決と検証済み固定の双方で起動確認し、production lockへ反映する。
2. localhost fake Z.AIへ各候補を向け、wrong key、non-stream、stream、cancel、429、log/errorを既存TD-003と同じ観測で比較する。
3. provider request bodyのmodel、`max_tokens: 64000`、`thinking`/tools/response format不在を記録する。
4. 429が3送信なら、`DEFAULT_MAX_RETRIES=0`とrequest-level `max_retries: 0`を比較し、provider送信数とprovider bodyへの制御値流出を確認する。
5. 1.97.0のlocal model metadataを両modelで確認する。
6. raw evidenceには秘密の代わりに架空keyと固定markerだけを使う。

## 実API smoke（別途許可後）

- 選ばれた1候補だけをZ.AI一般APIへ接続する。
- 固定の架空topicでnon-stream 1回、stream 1回を上限とし、`max_tokens: 64000`を指定するがpromptで短いHTMLを要求する。
- GLM-5の公式単価は入力$1/MTok、出力$3.2/MTokで、64,000 outputの理論上限は1要求$0.2048 + input、2要求で$0.4096 + inputである。実際は短い出力を指定する。
- key、prompt、response本文は保存せず、status、model、usage、byte、Nu合否、digestだけを記録する。
- 実行前に利用者へ課金と外部送信を明示し、`ZAI_API_KEY`を会話へ貼らずsessionのsecret環境へ注入してもらう。

## Data handling確認

Z.AI API Services DPA、Additional Terms、pricing、general API endpointを公式資料で確認し、API customer contentの学習利用、保存、処理地域、削除とtopic2htmlの送信data分類を結論へ分離して記録する。
