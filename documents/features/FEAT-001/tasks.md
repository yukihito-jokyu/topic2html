# FEAT-001 実装タスク — 管理者本人確認と管理アクセス

## 分割方針

承認済みの詳細設計に従い、管理者本人確認、保護記録、管理session、共通guard、管理画面、検証を、操作と安全性の境界ごとに分ける。FEAT-001はGoogleの検証済みメールアドレスと有効な管理sessionだけを扱う。Codex/ChatGPTの外部account識別子、本人照合、対応付け、識別子保存は導入しない。

| ID | タイトル | 論理領域 | 依存 | Issue状態 | Issue |
| --- | --- | --- | --- | --- | --- |
| TASK-001-01 | 管理認証の実行・依存境界を成立させる | 構造・依存境界 | なし | completed | [#105](https://github.com/yukihito-jokyu/topic2html/issues/105) |
| TASK-001-02 | 管理認証の設定と外部本人確認境界を提供する | 設定・外部本人確認 | TASK-001-01 | completed | [#105](https://github.com/yukihito-jokyu/topic2html/issues/105) |
| TASK-001-03 | 認証transactionと管理sessionの保護記録を提供する | 永続化・保護記録 | TASK-001-01 | completed | [#105](https://github.com/yukihito-jokyu/topic2html/issues/105) |
| TASK-001-04 | Google本人確認から管理sessionを発行する | ログイン操作 | TASK-001-02、TASK-001-03 | completed | [#105](https://github.com/yukihito-jokyu/topic2html/issues/105) |
| TASK-001-05 | 管理sessionと共通アクセスguardを提供する | 認可・CSRF・logout | TASK-001-02、TASK-001-03 | completed | [#105](https://github.com/yukihito-jokyu/topic2html/issues/105) |
| TASK-001-06 | 管理認証画面の状態と操作を提供する | 管理UI | TASK-001-01、TASK-001-04、TASK-001-05 | creation_required | 未作成 |
| TASK-001-07 | 管理認証契約と責務境界を検証する | 自動検証 | TASK-001-01〜TASK-001-06 | creation_required | 未作成 |

## TASK-001-01 管理認証の実行・依存境界を成立させる

**目的:** 信頼済みの管理認証処理と管理UIの責務を分離し、設定読取り、HTTP契約変換、認証操作、外部I/O、認可規則の依存方向を承認済み設計どおりに成立させる。

**関連要件:** REQ-026、REQ-027、BR-015、NFR-001、NFR-003

**受け入れ基準:**

- 管理UIは同一originのHTTP契約だけを利用し、認証処理の内部、外部本人確認、保護記録、秘密値へ直接依存しない。
- 信頼済みServerでは、起動時設定・依存組立、HTTP契約変換、認証操作、外部I/O、認可規則の責務と依存方向が[構造境界](design/architecture-boundaries.md)に一致する。
- 外部本人確認、保護記録、設定、HTTP境界の都合が認可規則へ漏れず、認可規則の都合が外部I/Oへ重複実装されない。
- 設定不備では管理認証を提供せず安全に停止し、秘密値をBrowser、公開表示、ログ、fixtureへ出さない。

**対象外:** Google本人確認の具体的な操作、保護記録、管理session、画面操作、横断的な自動検証。

## TASK-001-02 管理認証の設定と外部本人確認境界を提供する

**目的:** 許可メール、信頼済みorigin、固定callback、外部本人確認に必要な設定とI/Oを、認証操作から隔離して安全に提供する。

**関連要件:** REQ-026、REQ-027、BR-001、BR-015、NFR-001、NFR-003

**受け入れ基準:**

- trusted origin、callback、許可メール、保護に必要なServer限定設定の欠落または不整合時は、管理認証を提供せず安全に停止する。
- 外部本人確認は、承認済みscope、timeout、再試行方針、検証条件に従い、検証済みメールアドレスまたは安全な失敗分類だけを認証操作へ返す。
- 秘密値、token、cookie値、許可メールを、認証操作の入出力、Browser、公開表示、ログ、fixtureへ出さない。
- 外部account識別子、Google identityとChatGPT/Codex accountの照合・対応付け・保存を導入しない。

**対象外:** transaction/sessionの永続化、ログインcallbackの業務操作、管理画面、Codex device authorizationとbroker。

## TASK-001-03 認証transactionと管理sessionの保護記録を提供する

**目的:** OAuth transactionとopaqueな管理sessionを、期限、一回使用、失効、保守、競合時の不変性を持つServer保護記録として扱えるようにする。

**関連要件:** REQ-026、REQ-027、BR-001、BR-015、NFR-001、NFR-003

**受け入れ基準:**

- 保護記録のschema、制約、index、migration、初回適用、再適用防止、失敗rollback、中断後再実行が[DB設計](design/database-schema.md)に一致する。
- transactionの10分・一回使用・置換時無効化、およびsessionの絶対8時間・idle30分・失効状態・保守削除を、競合時にも安全に扱う。
- cookie値、OAuth state、CSRF token、PKCE verifierの平文を保存しない。新規sessionではCSRF照合用hashとServer保護ciphertextを保存し、ciphertextを持たない旧recordを認可・初期化に使わない。
- 外部account識別子、本人照合結果、identity対応情報を保護記録や監査記録へ追加しない。

**対象外:** 外部本人確認、HTTPへの変換、管理UI、Codex credentialまたはbroker監査。

## TASK-001-04 Google本人確認から管理sessionを発行する

**目的:** 本人確認の開始とcallbackを安全に処理し、検証済みメールが唯一の許可メールと完全一致するときだけ管理sessionを発行する。

**関連要件:** REQ-026、REQ-027、BR-001、BR-015、NFR-001

**受け入れ基準:**

- ログイン開始は承認済みHTTP契約の同一origin要求だけを受け、成功時だけtransactionを作成して外部本人確認へ遷移する。入力、Origin、保護記録の失敗では外部遷移やtransaction変更を行わない。
- callbackはtransactionを原子的に一回使用へ確保してから、Server側だけで交換・検証を実行する。
- `email_verified=true`のメールが許可メールと完全一致するときだけ管理sessionを発行し、それ以外のメール、未検証、失敗、取消、期限切れ、再使用では発行しない。
- cookie、副作用、redirect、`no-store`、失敗時の非露出は[HTTP契約](design/http-contract.md)と[callback操作設計](design/operations/oauth-callback.md)に一致する。

**対象外:** 共通read/mutation guard、管理画面、Codex subscription認証の開始・状態・取消。

## TASK-001-05 管理sessionと共通アクセスguardを提供する

**目的:** 後続Featureの管理読取りと状態変更を有効な管理sessionだけに限定し、状態変更をtrusted OriginとCSRFから保護する。

**関連要件:** REQ-026、REQ-027、REQ-031、REQ-032、BR-001、BR-015、BR-018、BR-019、BR-020、NFR-001、NFR-003、NFR-011

**受け入れ基準:**

- session初期化は、有効sessionのServer保護ciphertextを復号し、保存hashと定数時間比較してからだけCSRF tokenを返す。失敗時はcookie、idle期限、業務状態を変更せず安全な障害へ収束する。
- 管理読取りは有効sessionを必須とし、無効時に管理データを返さない。管理状態変更は有効session、trusted Origin、同期CSRF tokenを必須にし、成功時だけidle期限を更新する。
- logoutは認可・CSRFを満たす有効sessionを失効し、信頼済みoriginからの匿名・期限切れ・失効済みsessionは業務状態を変えず匿名へ冪等に収束する。Origin不正または保護記録障害の副作用は契約どおりとする。
- FEAT-002のCodex subscription認証control-planeには、この管理read/mutation guardの認可結果だけを提供する。外部ChatGPT/Codex accountの本人照合、識別子保存、Google identityとの対応付けを条件またはsession属性として導入しない。
- 未認証、許可メール不一致、Origin不正、CSRF不正の要求を後続Featureのbroker到達前に拒否し、公開閲覧へ管理資格情報を渡さない。

**対象外:** Codex device authorization、broker通信、credentialの取扱い、生成処理、外部accountの識別・監査。

## TASK-001-06 管理認証画面の状態と操作を提供する

**目的:** 管理者がログイン、認証状態の確認、障害時の再試行、logoutを、安全な同一origin操作として行えるようにする。

**関連要件:** REQ-026、REQ-027、BR-015、NFR-001、NFR-003

**受け入れ基準:**

- 初期化中は管理操作を有効化せず、session初期化の結果に応じて認証済み、ログイン案内、認証基盤障害を表示する。
- ログイン開始は承認済みのdocument navigationを用い、callback後の遷移と失敗時の安全な表示が[画面設計仕様書](design/screen-specification.md)に一致する。
- CSRF tokenは画面実行中のメモリだけに保持し、認可失敗、障害、logout後の破棄・再取得・再試行を契約どおりに扱う。
- ログイン、再試行、logoutはキーボードで操作でき、状態変化を支援技術へ通知し、小さい画面幅でも主操作と安全な失敗要約を利用できる。
- 許可メール、外部本人確認値、CSRF token、cookie値、Secret、外部ChatGPT/Codex account識別子、内部障害詳細を画面、URL、永続ブラウザ保存、通知へ出さない。

**対象外:** Codex device authorization画面、生成画面、公開HTMLの隔離表示。

## TASK-001-07 管理認証契約と責務境界を検証する

**目的:** 管理認証の認可・保護・永続化・HTTP・画面・責務境界が、承認済み契約を維持することを自動的に検証する。

**関連要件:** FEAT-001全体、REQ-026、REQ-027、REQ-031、REQ-032、BR-001、BR-015、BR-018、BR-019、BR-020、NFR-001、NFR-003、NFR-011

**受け入れ基準:**

- 各責務境界が、[構造境界](design/architecture-boundaries.md)で許可された依存方向を守り、管理UIが同一origin HTTP契約以外へ依存しないことを検証する。
- 許可・不許可・未検証・取消・期限切れ・transaction再使用・同時callback、Origin/CSRF、session初期化・logoutの主要な正常・異常系を検証する。
- 保護記録のmigration、再適用、rollback、期限、失効、保守削除、保護記録障害時の不変性を検証する。CSRF ciphertext/hash、旧session失効、復号失敗・hash不一致時の安全な障害も含める。
- HTTP契約、cookie、`no-store`、redirect、画面のキーボード操作・状態通知・狭い画面幅を検証する。
- FEAT-002連携では、有効sessionと管理guardだけが認可入力となり、未認証・許可メール外・Origin/CSRF不正がbrokerへ到達しないことを検証する。Google identityとChatGPT/Codex accountの対応付け、外部account識別子の保存、本人照合を導入しないことも検証する。
- 秘密値、許可メール、token、cookie値、credential、外部account識別子をBrowser、公開表示、ログ、fixtureへ出さないことを検証する。

**対象外:** broker・Codex credential・device authorizationの実機検証、生成・公開・隔離表示のFeature固有検証。

## Issue追跡と次の操作

TASK-001-01〜05は、後続のFEAT-002生成POSTより先に必要な管理認証基盤として、既存Issue [#105](https://github.com/yukihito-jokyu/topic2html/issues/105)で実装・検証済みとして追跡する。#105はTASK-002-04とTASK-002-08が未完了のため未完了のまま維持する。TASK-001-06/07は後続の未作成Taskとして維持する。

| Task | Issue状態 | Issue参照 | 依存Task | 次の操作 |
| --- | --- | --- | --- | --- |
| TASK-001-01 | completed | [#105](https://github.com/yukihito-jokyu/topic2html/issues/105) | なし | 完了 |
| TASK-001-02 | completed | [#105](https://github.com/yukihito-jokyu/topic2html/issues/105) | TASK-001-01 | 完了 |
| TASK-001-03 | completed | [#105](https://github.com/yukihito-jokyu/topic2html/issues/105) | TASK-001-01 | 完了 |
| TASK-001-04 | completed | [#105](https://github.com/yukihito-jokyu/topic2html/issues/105) | TASK-001-02、TASK-001-03 | 完了 |
| TASK-001-05 | completed | [#105](https://github.com/yukihito-jokyu/topic2html/issues/105) | TASK-001-02、TASK-001-03 | 完了 |
| TASK-001-06 | creation_required | null | TASK-001-01、TASK-001-04、TASK-001-05 | #105完了後に再計算 |
| TASK-001-07 | creation_required | null | TASK-001-01〜TASK-001-06 | 依存完了後に再計算 |

## 実装へ委譲する事項

- 承認済みの責務境界を満たす内部の配置、symbol、library/API選択、局所的なコード構造
- 承認済みHTTP、DB、画面、外部境界の契約を変えない実装方法

## 他Featureの責務

- FEAT-002: Codex subscription認証control-plane、broker、device authorization、credential、生成・検証・再試行・試行履歴
- FEAT-003: 版・公開の業務契約と画面
- FEAT-004: タグ・掲載場所の業務契約と画面
- FEAT-005: 生成HTMLの隔離表示と隔離originの結合検証
