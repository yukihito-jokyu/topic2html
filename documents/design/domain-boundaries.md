# ドメイン境界

| 境界 | 所有するもの |
| --- | --- |
| 本人確認・認可 | Google本人確認、許可メールに基づく管理者認可、許可済み管理者向けcontrol-planeの入口統制。Google管理login credential/sessionをCodex credentialへ転用しない。 |
| 生成オーケストレーション | プロンプト、生成、再試行、検証、失敗要約 |
| Codex実行broker | 開始管理者本人が利用するChatGPT/Codex accountの対話認証、Codex home・credential、app-server認証状態、実行process、内部channelの認証。URL/device user codeを短命な認証試行中だけ保持する。外部accountの本人識別子をtopic2htmlへ渡さない。 |
| コンテンツライフサイクル | コンテンツ、合格済み版、公開版、非公開状態 |
| 整理 | タグ、掲載場所、コンテンツとの関連 |
| 公開閲覧 | 現在公開中の版だけの解決 |
| 非信頼表示 | アプリ権限を持たない生成HTMLの表示 |
