# 横断的関心事

- Google本人確認は信頼済みアプリ境界でのみ扱い、管理操作を許可メールで認可する。
- HTML形式検証が版作成を許可し、生成結果のHTML不合格と取得失敗は同じ再試行フローへ入る。Checker unavailable・timeout・crash・不正応答は検証不能として区別し、LLM生成試行回数を消費させない。
- 生成の業務上の再試行はGo Backendだけが所有し、同一業務試行を再送しない。外部LiteLLM service内部のprovider-level再送は外部責務であり、topic2htmlの状態・Task・運用設定に取り込まない。
- 外部LiteLLMの生error、prompt、生成HTMLを管理画面または通常ログへ出さず、Go Backendで安定した内部codeと安全な要約へ変換する。
- エラーには安全な要約だけを出し、資格情報・秘密値・内部ログを出さない。
- 公開版選択と非公開化は、単一公開版と閲覧者からの到達不可を一貫して保つ。
- 生成HTMLの外部通信にアプリの権限を付与しない。
- 認可、ライフサイクル、隔離境界を結合テストで検証する。
- HTTP境界は`handler`に限定し、`usecase`のportを実装する外部I/Oは`repository`に閉じ込める。依存方向と禁止依存は構造検査または同等の静的検査で継続して検証する。
- Nu HTML Checkerはself-hostし、生成HTML以外の管理情報・秘密値を渡さず、外向きnetwork接続を許可しない。Nu合格は生成HTMLを信頼済みへ昇格させない。詳細はDEC-ARCH-004に従う。
- 外部LiteLLM serviceはTLSとservice発行client credentialで認証し、Browser、生成HTML、Checkerから到達させない。topic2htmlはZ.AI credentialを保持しない。詳細はDEC-ARCH-005に従う。
