# FEAT-002 要件

## 目的

管理者がトピックと任意の表現指示から解説HTMLを生成し、HTML形式を満たす結果だけを後続の版管理・隔離表示へ渡せるようにする。生成取得失敗とHTML検証失敗は同じ再生成フローで扱い、各試行と管理者向けの安全な失敗要約を記録する。

## 対象

- REQ-001–014、REQ-031–034
- BR-002–005、BR-016–020
- NFR-001、NFR-003–006、NFR-011–013（秘密情報の非露出、隔離境界との接続、生成時間を保証しない制約として参照）
- CON-001、CON-003–007、ASM-001
- DEC-ARCH-001、DEC-ARCH-002、DEC-ARCH-003、DEC-ARCH-004、DEC-ARCH-005、DEC-ARCH-008
- FEAT-001の管理read/mutation guard、同一origin HTTP契約、PostgreSQL migrationの契約

## 対象外

- 合格済み結果をコンテンツの版として保存し、公開版・履歴・非公開状態を管理すること（FEAT-003）。
- 生成HTMLを別originから管理者または閲覧者へ実際に表示すること、ならびにその隔離結合検証（FEAT-005）。
- タグ・掲載場所の管理（FEAT-004）。
- 管理者ごとのCodex identityの接続・選択、またはCodex credential・OAuth authorization code・tokenを管理Webアプリ、Backend、Browserへ中継・保存すること。
- Codex credentialの具体形式・保存場所・credential volume・内部channel transportを推測して選定すること。これらは、DEC-FEAT-006の実装前検証を通過した方式だけを採用する。
- 隔離originの具体Hostを選定すること。

## 前提となる判断

[DEC-FEAT-001](decisions/DEC-FEAT-001.md)で選択肢Aが承認された。FEAT-002は検証済みHTML候補を所有し、FEAT-003が候補を合格済み版へ採用し、FEAT-005が候補・版を隔離表示する。この契約により、REQ-006はFEAT-005との共同受入れ条件、REQ-007の修正元はFEAT-003が確立した合格済み版となる。

Codex adapterの安全な実行/認証分離とshutdown契約は、[DEC-ARCH-004](../../design/decisions/DEC-ARCH-004.md)、[DEC-ARCH-005](../../design/decisions/DEC-ARCH-005.md)、[DEC-FEAT-003](decisions/DEC-FEAT-003.md)、[DEC-FEAT-004](decisions/DEC-FEAT-004.md)、[DEC-FEAT-006](decisions/DEC-FEAT-006.md)で定義する。Backendとbrokerは別containerとし、brokerだけがCodex homeと現在のsubscription credential一組を専用永続volumeに保存する。許可メールにより認可されたすべての管理者は、管理UI→Backend→broker control-planeから対話認証を開始・詳細状態確認・取消・再認証できる。開始・取消・再認証の状態変更は有効な管理session、trusted Origin、CSRFを要求し、状態確認は有効な管理sessionだけを要求するread guardとする。固定Google `sub` allowlist、operator role、Google主体とCodex identityの対応付けは設けない。Google管理者認可はChatGPT subscriptionまたはCodex利用資格を付与・代替しないため、外部device authorizationはCodex利用資格のあるChatGPT account/subscriptionで完了する。全管理者はcredentialや認証詳細を含まないread-onlyな生成可否も確認できる。この確認は有効な管理sessionだけを要求し、生成要求・attempt・外部interactionを作らない。Browser、管理Webアプリ、Backend、PostgreSQL、ログ、fixtureはcredential・OAuth authorization code・tokenを扱わない。短命なdevice user codeは開始画面のメモリ表示だけに許容する。CR-002の上流更新と実機smoke testを通過するまで、このcontrol-planeを実装しない。

認証操作の安全な監査は必須だが、外部account・Google主体・管理sessionを個人追跡用の実行主体として保存しない。[DEC-ARCH-007](../../design/decisions/DEC-ARCH-007.md)の撤回理由および[DEC-ARCH-008](../../design/decisions/DEC-ARCH-008.md)に従い、監査は不透明な認証試行ID、値を含まないevent code、安全な分類、発生時刻だけを記録する。固定Google `sub`、Google/Codex identity対応付け、メール値、管理session IDを監査列へ導入しない。
