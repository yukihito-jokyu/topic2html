# DEC-ARCH-005 — 外部LiteLLM serviceのclient・秘密境界

状態: **外部LiteLLM service境界へ更新済み（2026-08-27、L3）**

## 課題

[DEC-FEAT-009](../../features/FEAT-002/decisions/DEC-FEAT-009.md)により、生成のLLM境界をLiteLLMへ変更し、そのproviderとしてGLMを使用する方針が承認された。この変更に伴い、runtime、model、秘密、再試行、error、検証の所有境界を確定する。

## 判断基準

1. Goの業務規則をprovider SDKとmodel名から分離する。
2. 外部LiteLLMのclient credentialをBrowser、生成HTML、Checker、通常CIへ出さず、provider credentialをtopic2htmlの境界へ持ち込まない。
3. 完了、stream、中断、provider errorを安定した内部契約へ写像できる。
4. 外部serviceのclient契約変更を検出し、更新を再検証できる。
5. provider内再送と業務上の再試行を重ねて、呼出回数・課金を意図せず増やさない。
6. LLMの生出力・生errorを公開境界や通常ログへ漏らさない。

## 選択肢

### A. 外部LiteLLM service + service側GLM route

Go Backendは外部LiteLLM serviceへOpenAI互換HTTPで接続し、安定aliasだけを指定する。LiteLLM runtime、実GLM model・provider endpoint・routing、Z.AI credential、provider retryは外部serviceが所有する。topic2htmlはservice発行client credentialだけを保持する。

[TD-FEAT-002-007](../../technical-discovery/TD-FEAT-002-007/conclusion.md)で観測したOpenAI互換HTTP、stream、cancel、認証分離、`max_tokens`保持はclient実装の参考証拠に限る。self-hosted runtime、model、configの採用結論は本Decisionで失効している。

### B. LiteLLM Proxy 1.97.0 + GLM Coding Plan + `zai/glm-4.7`

[TD-FEAT-002-008](../../technical-discovery/TD-FEAT-002-008/conclusion.md)により`zai/glm-4.7`のmetadataは解決できるが、Z.AIのSubscription Termsは別途書面合意のない独自applicationからCoding Plan quotaを使うことを認めない。topic2htmlには書面合意が観測されていないため採用しない。

### C. Go BackendからZ.AI APIへ直接接続する

構成要素は減るが、利用者が明示したLiteLLM採用を満たさず、provider差分をGo adapterへ持ち込むため採用しない。

### D. LiteLLM Python SDKをGoの子processとして要求ごとに起動する

HTTP serviceを減らせるが、process寿命、stream framing、cancel、秘密注入、Python更新を要求ごとに管理する必要がある。長時間の非同期生成を扱う初期リリースでは常駐Proxyより不利なため採用しない。

## 決定

**外部LiteLLM serviceを利用する方向を採用する。** LiteLLMはtopic2html repository・deploymentの実装対象ではない。Go Backendが生成job、業務試行、終了状態、版登録を所有し、外部serviceへ一業務試行につき一要求を送る。

serviceは必要なcontext/output、Chat Completions、stream、cancel、error秘匿をclient契約として提供する。実model、provider endpoint、routing、retry、provider契約・data handlingはservice側責務であり、topic2htmlのDecision、Task、production container検証へ取り込まない。

## 実行・秘密contract

- 外部service接続はTLSを必須とし、Browser、生成HTML隔離origin、Checkerから到達させない。
- Goはservice発行client credentialをServer設定として保持し、Z.AI API keyやprovider credentialを保持しない。
- 安定aliasを使い、実model名とprovider型をdomain/usecase/公開HTTP契約へ出さない。
- service管理UI、runtime、container、config、route、provider retry、egressはtopic2html repositoryとTaskの責務外とする。
- `thinking`、structured output、tool callingはbaselineでは送らない。LiteLLM 1.97.0のfake provider probeでも、要求へ暗黙追加されないことを確認済みである。
- topic2htmlのclient adapterはrequest/response bodyとcredentialを通常ログへ出さない。
- 外部serviceの管理機能をtopic2htmlから操作せず、業務永続化の正本をPostgreSQL以外へ増やさない。

## 再試行・中断・error contract

- Goは業務上の1試行につきLiteLLMへ1回だけ要求し、同一試行をtransport/provider errorで自動再送しない。
- 外部service内部のprovider retryをtopic2htmlから設定・検査・Task化しない。Goは同じ業務試行を再送しない。
- Goのcontext cancelをLiteLLMへ伝播させる。製品上の中断成立はDEC-FEAT-004の永続状態で保証し、停止できなかった遅延結果を採用しない。
- LiteLLMのHTTP statusとwire構造はrepository adapterでclient auth、request rejected、rate limit、service unavailable、timeout、invalid response、cancelled等の安定codeへ変換する。生error本文をBrowser、生成HTML、公開API、通常ログ、fixtureへ出さない。
- 通常CIは外部LiteLLM serviceのtest doubleを使う。実service smokeはclient契約だけを確認し、credential、入力、応答を保存・表示しない。

## 外部送信contract

- 外部LiteLLMサービスへ送るのは、対象topic、管理者の表現・修正指示、修正時に必要な既存HTML、および完全HTML文書を求めるsystem instructionに限定する。
- 管理者の氏名・メール、session、CSRF token、内部ID、DB/Network情報、秘密値、内部診断、生errorを送らない。
- provider契約・data handlingは外部LiteLLMサービスの責務であり、topic2htmlのTaskやproduction gateへ含めない。

## 影響

- implementation preflightでは外部serviceのTLS、client認証、alias、stream、cancel、完全HTML、usage、timeout、error秘匿だけを確認する。
- LiteLLM runtime/container、route、Z.AI credential、provider retry、egressの検証は外部service側責務とする。

## 見直し条件

- 外部LiteLLMサービスのclient認証、HTTP/SSE wire、cancel、usage、error写像が変わった場合。
- 外部serviceが安定aliasで完全HTMLを返せず、必要なcontext/output能力を満たさない場合。
- 外部LiteLLM serviceが必要なclient contractを提供できない場合。
