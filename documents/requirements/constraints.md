# 制約と仮定

| ID | 制約 |
| --- | --- |
| CON-001 | 初期リリースの生成にはCodex app-serverを用いる。 |
| CON-002 | 本人確認はGoogleと事前登録済みメールアドレス1件に基づく。 |
| CON-003 | 出力の共通機械的合格条件はHTML形式だけである。 |
| CON-004 | 生成HTMLは常に信頼しない。 |
| CON-005 | Codex生成にはdevice authorizationで確立したCodex利用資格のあるChatGPT/Codex accountの現在の資格情報を用い、API keyへのfallbackを設けない。Google管理者認可は当該accountの利用資格を付与・代替しない。 |
| CON-006 | Docker配備では、Codex credentialを生成実行境界だけが扱う。管理Webアプリ、Backend、PostgreSQL、Frontend、Browserはcredential値・path・認可code・refresh tokenを受け取らない。 |
| CON-007 | 実装前の隔離smokeでは、公式にサポートされた方式で、許可済み管理者が開始した対話認証を生成実行境界内で開始でき、Codex利用資格のあるChatGPT/Codex accountで完了した認証済み状態をbroker専用永続領域にだけ保存し、Codex app-serverが再利用して起動できることを確認する。実装後の受入れ・conformanceでは、最小の実生成、認証異常時のfail-closed、credential・認可code・短命値を含む秘密情報の禁止先への非露出、control-planeおよびdata-planeの認可を確認する。いずれの段階でも、未確認のcredential形式、secret provider、transport、Browser callbackを推測して代用しない。 |

| ID | 仮定 | 検証方法 |
| --- | --- | --- |
| ASM-001 | 「最大3回再生成」は初回に加えて最大3回の再試行を指す。 | 詳細設計で明記する。 |
| ASM-002 | 解説コンテンツは版・整理・公開状態を束ねる管理単位である。 | 版管理Featureの詳細設計で確認する。 |
