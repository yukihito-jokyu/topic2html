# システムコンテキスト

## 情報源

| 優先度 | 情報源 | 役割 |
| --- | --- | --- |
| 1 | 利用者の明示要件（2026-08-22） | Googleでtopic2htmlへログインした管理者本人が、自身のChatGPT/Codex accountで外部device authorizationを完了する。topic2htmlは本人照合・対応付けを行わない。 |
| 2 | GitHub issue #87（2026-08-14取得） | 初期リリースのプロダクト要件 |
| 3 | `features/FEAT-002/decisions/DEC-FEAT-006.md`（2026-08-22承認） | Codex生成基盤の責任主体、Docker配備境界、資格情報の非露出条件 |
| 4 | `design/decisions/DEC-ARCH-005.md`、`DEC-ARCH-008.md`（2026-08-22承認） | 許可済み管理者によるsubscription認証control-planeと、外部accountを本人照合・対応付けしない境界。 |

要件はGitHub issue #87を基礎とし、承認済みDecisionで確定した責任主体・運用制約を併せて正本とする。

## プロダクト目標

管理者が自然言語で技術トピックを入力し、視覚的な解説HTMLを得る。管理者は結果を確認、修正、整理、公開でき、未ログインの閲覧者は現在公開中の版だけを閲覧できる。

## アクター

| アクター | 責務 |
| --- | --- |
| 許可済み管理者 | 生成、確認、修正、整理、版選択、公開承認、非公開化、および管理UIからのCodex subscription認証の開始、状態確認、取消、再認証。事前登録済みGoogleメールアドレスによる認可を通過した者を指す。外部device authorizationはこの管理者本人が利用するChatGPT/Codex accountで完了する。 |
| 閲覧者 | 現在公開中の解説HTMLの閲覧 |
| Codex app-server | 初回および修正時のHTML生成 |
| Google本人確認サービス | 事前登録された管理者メールアドレスの本人確認 |
| サービス運用者 | 生成基盤、broker専用永続領域、および認証・失効時の安全な運用を管理する |

## システム境界

対象は、管理者認証、許可済み管理者によるCodex subscription認証control-plane、生成と再試行、HTML形式検証、版と試行履歴、整理、公開、閲覧、生成HTMLの隔離表示である。Codex app-server、Google本人確認サービス、生成HTMLから接続される外部サイトはアプリケーション境界の外部にある。生成用Codex資格情報は、生成実行境界だけが扱い、管理Webアプリ、Backend、PostgreSQL、Frontend、Browserの管理データ境界には含めない。

## 主要制約

- 初期リリースの生成基盤はCodex app-serverに固定する。
- 管理者は事前登録済みGoogleメールアドレス1件だけとする。
- 管理者プレビューと公開表示の双方で、生成HTMLを信頼しない。
- 共通の機械的合格条件はHTML形式である。内容の正しさと分かりやすさは管理者が判断する。
- 管理者のGoogleログインはtopic2htmlの管理操作を認可するためだけに用い、Codex credentialとして用いない。
- Google管理ログインはCodex accountまたはChatGPT subscriptionを付与・代替しない。device authorizationは、Googleでtopic2htmlへログインした管理者本人が利用するCodex利用資格のあるChatGPT/Codex accountで対話的に完了する。topic2htmlは外部accountを本人照合・対応付けしない。API keyへのfallbackは設けない。
- brokerが扱うのはdevice authorizationで確立した現在の資格情報1組だけであり、管理者ごとの資格情報選択機能は設けない。
