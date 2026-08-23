# FEAT-001 要件

## 目的

事前登録されたGoogleメールアドレスの利用者だけに、管理操作を許可する。

## 対象

- REQ-026、REQ-027、REQ-031、REQ-032
- BR-001、BR-015、BR-018、BR-019、BR-020
- NFR-001、NFR-003、NFR-011（管理者資格およびCodex credentialを信頼済みアプリ境界に留める制約として参照）
- CON-005、CON-006、CON-007
- DEC-ARCH-003（Ginを`handler`に限定し、`backend/`と`frontend/`を分離した、`handler`/`usecase`/`repository`/`domain`のBackend Clean Architecture）
- DEC-ARCH-005（許可済み管理者によるsubscription認証control-planeとbroker永続境界）
- DEC-ARCH-008（開始した管理者本人が外部device authorizationを完了する運用前提。topic2htmlは外部accountの本人照合・対応付けをしない境界）

## 対象外

- 生成、版管理、公開、タグ、掲載場所
- 閲覧者向け公開HTMLの表示
- Google本人確認プロトコルおよび画面技術の選定
- Codex device authorization、broker、Codex credential、生成可否・認証状態の具体的なcontrol-plane契約（FEAT-002の責務）
- 生成HTMLの別origin隔離、表示ポリシー、隔離の結合検証（FEAT-005の責務）
- FEAT-002以降が所有する生成、版、公開、タグ、掲載場所の`domain`/`usecase`設計
