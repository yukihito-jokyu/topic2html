# DEC-FEAT-014 — 生成HTMLのtoken・byte上限

状態: **承認済み（2026-08-26、L3）**

## 背景

[DEC-FEAT-005](DEC-FEAT-005.md)は生成HTMLのsize上限を後続形式contractへ留保し、[DEC-FEAT-006](DEC-FEAT-006.md)は上限確認後のHTMLだけをNuへ渡す。[TD-FEAT-002-005](../../../technical-discovery/TD-FEAT-002-005/conclusion.md)では、固定Nu Checkerを要求単位processとして実行し、4 KiB、256 KiB、1 MiBのvalid HTMLと1 MiBのinvalid HTMLをすべて414 ms以内、1 MiB 2件の並行実行を最大540 msで処理できた。

TD-FEAT-002-007の`zai/glm-5`とTD-FEAT-002-008の`zai/glm-4.7`について、LiteLLM 1.97.0 metadataはいずれも最大200,000 input token、最大128,000 output tokenと`max_tokens`対応を示す。修正生成では既存HTMLを次の入力へ含めるため、初回生成でmodel上限まで出力させると、修正指示やsystem instructionを含む入力余裕が小さくなる。token数とUTF-8 byte数は一致しないため、model出力上限とServer受信byte上限を別々に固定する必要がある。

## 未確定点

初期リリースで、一つの生成HTMLに許可するmodel output token上限とServer受信byte上限をどこに置くか。

## Decision driver

- 合格済み版を修正生成の入力へ再利用できる余裕を残す。
- stream受信中に過大応答を打ち切り、memory、DB、Checkerを保護する。
- 視覚的な解説HTMLに必要な表現力を過度に制限しない。
- 上限超過を安定した失敗として自動再試行・履歴へ接続できる。
- 外部LiteLLMサービス内部のmodel能力をtopic2htmlの所有contractと誤認しない。

## 選択肢

### A. 64,000 output token要求と1 MiB byte上限を採用する（推奨）

LiteLLMへの各業務試行に`max_tokens: 64000`を指定し、Go Backendはstreamを最大1 MiBまで読み取る。1 MiBを超えた時点で受信を中断し、`html_too_large`として当該業務試行を不合格にする。切り詰めたHTMLはNuへ渡さず、一時payloadや生成履歴へ保存しない。

64,000 tokenは修正入力の余裕を確保するためのclient要求上限であり、1 MiBはTD-FEAT-002-005で実測済みのServer・Checker保護上限である。外部LiteLLMサービスがこの指定を受理し、実用的な完全HTMLを返すことはclient contractのpreflightで確認する。

### B. 32,000 output token要求と512 KiB byte上限を採用する

費用、応答時間、保存量をさらに抑え、修正入力の余裕を増やせる。一方、図解、CSS、JavaScriptを含む複雑な解説が途中で打ち切られ、完全HTML検証に失敗する可能性がAより高い。512 KiBはTD-FEAT-002-005で成立した1 MiB以下の範囲に含まれる。

### C. 外部LiteLLM client smokeまで数値を確定せず、Feature Designを保留する

外部serviceの出力分布を見てから上限を決められるが、形式contract、受信buffer、修正入力、失敗codeを確定できず、詳細設計とTask化をpreflightまで停止する。

## 推奨

**選択肢Aを推奨する。** 64,000 tokenで修正入力の余裕を残し、1 MiBはNu processで検証済みのbyte範囲である。内容の表現力を大きく落とさず、Server資源と異常応答を別のhard limitで保護できる。外部LiteLLMサービスがこの指定を受理しない、または完全HTML品質が不足する場合はclient contractのpreflightで数値を見直す。

## 決定

**選択肢Aを採用する。** 各業務試行はLiteLLMへ`max_tokens: 64000`を指定し、Go Backendは生成HTMLを最大1 MiBまで受信する。1 MiBを超えた時点で受信を中断し、`html_too_large`として当該業務試行を不合格にする。切り詰めたHTMLはNuへ渡さず、一時payload、版、生成履歴へ保存しない。

この数値は実model名に依存しない初期リリースのclient contractとする。外部LiteLLMサービスが指定を受理しない、代表promptが完全HTMLへ収まらない、修正入力がserviceのcontext上限を超える場合はDEC-FEAT-009のpreflightから本Decisionを再審議する。

## 回答による影響

- Aの場合、`max_tokens: 64000`、1 MiB受信上限、`html_too_large`を生成・検証・再試行contractへ固定する。
- Bの場合、`max_tokens: 32000`、512 KiB受信上限を固定し、より短い出力を前提にAcceptanceを検証する。
- Cの場合、外部LiteLLM client smokeで複数の代表promptを評価するまで、形式・永続化・HTTP contractの最終化を停止する。
- AまたはBでも、外部LiteLLM client契約と実HTML品質はDEC-FEAT-009のimplementation preflightで検証する。service内部route・provider retryは対象外とする。

## Decision属性

- Decision Level: L3
- 可逆性: 中。生成可能な内容量、費用、修正可能性、受信buffer、失敗条件へ影響する。
- 反証条件: 外部LiteLLMサービスが指定上限を受理しない、代表promptが完全HTMLへ収まらない、修正入力がserviceのcontext上限を超える、またはproduction LinuxでNuのresource上限を満たさない場合。

## 利用者回答

2026-08-26、利用者が会話で**選択肢A**を明示回答した。修正生成の入力余裕とHTMLの表現力を両立し、技術検証済みの1 MiB範囲でServer、DB、Checkerを保護する上限として確定した。
