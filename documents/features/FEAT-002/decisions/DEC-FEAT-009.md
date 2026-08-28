# DEC-FEAT-009 — 生成LLMをLiteLLM経由のGLMへ変更する

状態: **外部LiteLLM service利用へ更新済み（2026-08-27、L3/L4）**

## 課題

旧生成基盤はproduction条件を満たさないと判断され、利用者はLiteLLMを生成境界に採用してGLMを使うよう明示した。旧方式の棄却根拠は、retained historyの[DEC-FEAT-008](../../../archive/features/FEAT-002/decisions/DEC-FEAT-008.md)と[TD-FEAT-002-002](../../../archive/technical-discovery/TD-FEAT-002-002/conclusion.md)に退避する。現行要件・基盤設計・FEAT-002設計のprovider前提を一貫して変更する必要がある。

## 技術検証

以下はself-hosted候補を検討した当時の履歴であり、外部LiteLLM serviceのruntime・route・retryをtopic2htmlが所有する根拠には使わない。

[TD-FEAT-002-003](../../../technical-discovery/TD-FEAT-002-003/conclusion.md)によりLiteLLM Proxy 1.94.1と`zai/glm-5`の基礎挙動を確認し、[TD-FEAT-002-007](../../../technical-discovery/TD-FEAT-002-007/conclusion.md)によりLiteLLM 1.97.0、FastAPI 0.136.3で、localhost fake providerに対する通常応答、stream、中断時の上流cancel、認証分離、`max_tokens: 64000`保持、429写像が成立した。[TD-FEAT-002-008](../../../technical-discovery/TD-FEAT-002-008/conclusion.md)によりCoding Planは別途書面合意のない独自applicationへ採用できないと判明した。

一方、`zai/glm-5.1`はLiteLLM 1.97.0でもmodel metadata未対応、429はGo以外の下位層で合計3回送信、`DEFAULT_MAX_RETRIES=0`とrequest-level `max_retries: 0`も送信数を減らさず、provider生errorはProxy応答へ伝播することも確認した。LiteLLM 1.97.0をdependency無固定で導入するとFastAPI 0.141.1でProxyが起動せず、0.136.3固定が必要だった。実Z.AI API keyは実行環境へ注入されておらず、実API smokeは未実行である。

## 決定

初期リリースの生成LLMを、**外部LiteLLM service**へ変更する。Go Backendは安定aliasとservice発行client credentialだけを使用し、Z.AI API keyを保持しない。LiteLLM runtime、model route、provider credential、内部retryは外部service責務とし、秘密・error境界はDEC-ARCH-005に従う。

Goと製品契約は安定aliasだけを参照する。実GLM model・provider endpoint・routing、service runtime、provider契約は外部serviceが所有し、topic2htmlのTask化blockやproduction container gateにしない。

## 維持する製品判断

- 生成は画面接続と独立した永続的な非同期処理とする。
- 同一操作は冪等化し、同一コンテンツでは1処理だけを実行する。
- 中断は永続状態で成立させ、外部停止はbest effort、遅延結果は採用しない。
- 初回を含む最大4試行、HTML適合性検証、合格後の版登録、metadata中心の試行記録を維持する。
- 生成HTMLを完全なHTML文書として取得し、Nu HTML Checkerへ渡す前後とも非信頼として扱う。

## 変更する技術判断

- LiteLLMのOpenAI互換Chat Completions HTTP、SSE stream、service発行client credential、安定aliasを外部adapter契約へ追加する。Z.AI API keyはtopic2htmlの契約・設定に含めない。
- Goはprovider内再送を重ねない。業務上の再生成だけを新しい永続試行として開始する。
- `thinking`、tool calling、structured outputは使わず、通常text responseだけをHTML候補として扱う。
- 各業務試行へ`max_tokens: 64000`を指定し、Go Backendは1 MiBを超える応答を`html_too_large`として中断する。数値と超過時の扱いはDEC-FEAT-014に従う。
- HTML形式不合格後の自動再生成ではDEC-FEAT-016の安全な失敗分類だけを追加し、不合格HTMLやNuの生messageをLiteLLM/Z.AIへ再送しない。
- LiteLLM/Z.AIの生errorを安定した内部codeと安全な管理者向け要約へ変換する。

## error mapping contract

| 原因 | 安定code | 同一試行を自動再送 | 業務試行を消費 | 公開する情報 |
| --- | --- | --- | --- | --- |
| 外部serviceの401/403 | `llm_client_auth_failed` | しない | しない | 接続設定の安全な要約 |
| 外部serviceの400/404/422 | `llm_request_rejected` | しない | しない | 要求を受理できない安全な要約 |
| rate limit | `llm_rate_limited` | しない | する | 待機が必要な要約。生本文は破棄 |
| 外部serviceの500–503 / 接続・TLS不能 | `llm_service_unavailable` | しない | する | 一時的障害の要約 |
| timeout / stream途中切断 | `llm_timeout` / `llm_stream_incomplete` | しない | する | 完了しなかった要約 |
| malformed / 空応答 | `llm_invalid_response` | しない | する | 応答を利用できない要約 |
| 管理者中断 | `generation_cancelled` | しない | しない | 中断済み |
| 未知error | `llm_unknown_failure` | しない | する | 一般的な失敗要約。fail closed |

`Retry-After`は次の永続試行を開始できる最短時刻の参考にするが、同一試行の自動再送には使わない。LiteLLMの生error、response本文、headerの秘密値は破棄する。

## production gate

外部LiteLLM serviceのTLS、client認証、alias、stream、完全HTML、usage、timeout、error秘匿を確認する。service内部のruntime、route、provider credential、provider retry、費用制御はtopic2htmlのgateにしない。client credential、prompt、応答本文は証拠や通常ログへ保存しない。

## 見直し条件

- 外部LiteLLMサービスが安定aliasでFEAT-002の完全HTML生成を満たさない場合。
- 外部LiteLLMサービスのclient認証、parameter、stream、cancel、usage、error wireが変わった場合。
- 利用者が別のGLM modelまたは別providerを明示指定した場合。
