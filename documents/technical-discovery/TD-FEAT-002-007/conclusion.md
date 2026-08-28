# TD-FEAT-002-007 結論

状態: **historical — 外部service境界への変更によりself-hosted採用結論は失効**

## Current applicability

本資料のFactとprobe evidenceは保持するが、LiteLLM/FastAPI runtime、container、model route、Z.AI credential、provider retryの採用判断はDEC-ARCH-005の外部service化により失効した。現行設計で再利用できるのはOpenAI互換HTTP、SSE stream、cancel、`max_tokens`保持、client認証、error秘匿に関するclient側の観測だけである。

## Fact

- LiteLLM 1.97.0のPyPI wheelをPython 3.14.2の隔離venvへ導入した。wheel SHA-256は`2983b40ed5d8b1bcbbfbc0d66fefa21b04db91b87c05dd680ae77cba74e561ef`である。
- `litellm[proxy]`の宣言範囲だけで2026-08-26時点のdependencyを解決するとFastAPI 0.141.1が入り、`get_flat_dependant` import errorでProxyは起動しなかった。LiteLLMが許容する最小FastAPI 0.136.3へ固定すると`pip check`が成功し、Proxyが起動した。検証時のStarletteは1.6.0である。
- LiteLLM 1.97.0 + `zai/glm-5`と`zai/glm-5.1`は、localhost fake Z.AIに対して専用Proxy keyとprovider keyを分離し、誤Proxy keyをupstreamへ送らなかった。non-stream、stream、client cancelからのupstream cancelはいずれも成立した。
- 両modelともprovider requestは`max_tokens: 64000`を保持し、`thinking`、tools、response formatを暗黙追加しなかった。
- Router/deployment retryを0にしても、429時は両modelともproviderへ3回送信した。追加した`DEFAULT_MAX_RETRIES=0`とrequest-level `max_retries: 0`も送信数を減らさなかった。request-level制御値はprovider bodyへ漏れなかった。provider生error markerはProxy応答へ伝播したため、Go adapterで生本文を破棄する既存contractが必要である。架空key、prompt marker、HTML markerは通常Proxy logに現れなかった。
- LiteLLM 1.97.0のlocal metadataは`zai/glm-5`をchat modelとして解決し、最大200,000 input token、最大128,000 output token、入力$0.000001/token、出力$0.0000032/tokenを示した。`zai/glm-5.1`は未登録だった。
- Z.AI公式価格もGLM-5を入力$1/MTok、出力$3.2/MTokとする。API Services DPAはAPI customer contentを保存せずreal-time処理すると説明し、処理地域としてSingaporeを記載する。Additional Termsは明示opt-inがないAPI contentをservice改善に使わないとする。適用契約、例外、metadata等の別dataは切り分けて評価する必要がある。

## Interpretation

- 候補BのLiteLLM 1.97.0 + `zai/glm-5`は、1.94.1暫定候補の確認済み境界を維持し、64,000 output指定もfake providerまで保持したため、実Z.AI smokeへ進める候補である。
- LiteLLM 1.97.0単独のversion pinでは再現可能なruntimeにならない。FastAPI 0.136.3を含む全dependency lock、または同等構成を持つ固定container digestが必要である。
- 候補Cの`zai/glm-5.1`は通信変換だけなら動くが、metadata、context/output上限、価格をLiteLLMの同一runtime contractとして固定できないため棄却する。
- 429時の3送信は1.94.1から改善しておらず、確認した2つのretry無効化設定でも抑止できない。最大4業務試行では最大12 provider送信になり得るため、現行候補を採用するには費用riskの利用者承認が必要である。

## Limitation

- fake providerはZ.AI実認証、model品質、usage正確性、64,000指定の実受理、完全HTML品質、Nu合格、provider timeout/error本文を証明しない。
- macOS wheel probeであり、production Linux containerのmanifest digest、SBOM、署名、non-root、read-only、resource limit、egress allowlist、restartは未検証である。
- FastAPI 0.141.1の失敗は2026-08-26の無固定dependency解決結果であり、将来releaseの修正を否定しない。更新時はProxy import/startupから再検証する。
- data handlingの記述は公式公開契約の技術設計上の読解であり、個別契約・法務判断を代替しない。

## Decision impact

- 現行Decisionへの影響は、外部LiteLLM clientのstream/cancel、`max_tokens`、認証、error wireをtest doubleとservice smokeで検証する根拠に限る。
- LiteLLM/FastAPI version、container、実model、Z.AI接続・credentialをtopic2htmlのTaskまたはproduction gateへ戻さない。

## 再現

```sh
go run technical-discovery/TD-FEAT-002-007/probe/compare_proxy.go
LITELLM_LOCAL_MODEL_COST_MAP=True /private/tmp/topic2html-litellm-1.97.0/bin/python technical-discovery/TD-FEAT-002-007/probe/model_metadata.py
```

比較probeはTD-FEAT-002-003のprobeを一時領域へ複製し、candidate、runtime path、`max_tokens`観測だけを追加する。過去のprobeとevidenceは変更しない。
