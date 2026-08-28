# 制約と仮定

| ID | 制約 |
| --- | --- |
| CON-001 | 初期リリースの生成には外部LiteLLMサービスを用いる。topic2htmlはservice発行のclient credentialと安定aliasだけを使用し、Z.AI credential、model route、provider retry、LiteLLM runtimeを所有しない。 |
| CON-002 | 本人確認はGoogleと事前登録済みメールアドレス1件に基づく。 |
| CON-003 | 出力の共通機械的合格条件はHTML形式だけである。 |
| CON-004 | 生成HTMLは常に信頼しない。 |
| CON-005 | Goと製品契約は外部LiteLLMサービスの`topic2html-glm` aliasだけを参照する。topic2htmlが検証するのはTLS、client認証、要求上限、stream、cancel、完全HTML、usage、安定error wireのclient契約だけとし、実GLM model、provider endpoint・routing・retry・data handlingを検査または所有しない。 |

| ID | 仮定 | 検証方法 |
| --- | --- | --- |
| ASM-001 | 「最大3回再生成」は初回に加えて最大3回の再試行を指す。 | 詳細設計で明記する。 |
| ASM-002 | 解説コンテンツは版・整理・公開状態を束ねる管理単位である。 | 版管理Featureの詳細設計で確認する。 |
