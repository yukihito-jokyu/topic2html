# FEAT-001 詳細設計レビュー

## 対象と独立性

`features/FEAT-001/{requirements.md,design.md,design/**,decisions/**}`を対象に、既存のレビュー結論を根拠にせず、要件、承認済みDecision、Initial Designから独立に照合した。対象は、Googleメールによる管理者認可と、後続FEAT-002のCodex subscription認証control-planeに適用する共通session / read guard / mutation guardである。

## 正規ソース・Decision台帳

| 優先度 | ソース | 状態 | 適用範囲・確定内容 |
| --- | --- | --- | --- |
| 1 | `requirements/requirements.md` REQ-026、REQ-027、REQ-031、REQ-032 | confirmed | 許可メールの管理者だけが管理操作とcontrol-plane操作を行える。外部device authorizationは開始した管理者本人が自身の利用資格のあるChatGPT/Codex accountで完了し、topic2htmlは外部accountを本人照合・対応付けしない。 |
| 1 | `requirements/business-rules.md` BR-001、BR-018〜BR-020、`constraints.md` CON-005〜CON-007、`nonfunctional-requirements.md` NFR-011、NFR-013 | confirmed | control-planeのアプリ内認可は既存の許可メールだけで行う。Google credential/sessionの転用、credential・認可code等の露出、外部account識別子の収集・保存・照合を禁じる。 |
| 2 | `design/decisions/DEC-ARCH-003.md` | 承認済み L3 | Ginをhandlerに限定し、FrontendとBackend、Clean Architecture、Google OIDC検証、秘密値非露出を確定する。 |
| 2 | `design/decisions/DEC-ARCH-005.md` | 承認済み L4 | 許可済み管理者がcontrol-planeを操作できる。brokerだけがcredentialを保持し、固定Google `sub` allowlist・運用者role・Google/Codex identity対応付けを設けない。 |
| 2 | `design/decisions/DEC-ARCH-006.md` | 承認済み L3 | Backend/broker間はDocker内部TCP+mTLSとし、失敗時はfail-closedとする。FEAT-001はこのtransportを設計しない。 |
| 2 | `design/decisions/DEC-ARCH-008.md` | 承認済み L3 | 外部ChatGPT/Codex account識別子を取得・保存・照合・対応付けしない。開始管理者本人によるdevice authorization完了は運用前提であり、topic2htmlの技術的本人照合ではない。 |
| 2 | `design/decisions/DEC-ARCH-007.md` | 撤回 | `authorized_session_id`、`identity_link_verification`、90日保持を導入する旧問題定義は実装根拠にできない。 |
| 3 | `design/{architecture.md,domain-boundaries.md,data-ownership.md}` | Initial Design | FEAT-001は管理者認可の入口統制、FEAT-002はbroker/control-planeとcredential境界を所有する。 |

## 契約根拠の追跡

| 境界 | 詳細設計上の契約 | 正規根拠 | 判定 | レビュー結果 |
| --- | --- | --- | --- | --- |
| 管理者認可 | Googleで検証済みのメールとServer限定許可メールの完全一致、および有効sessionだけで管理操作を許可する。 | REQ-026〜027、BR-001、DEC-ARCH-003 | explicit | `design.md`、session契約、read/mutation guard、HTTP契約で同じ条件を定義している。 |
| control-plane入口 | 後続FEAT-002の状態確認はread guard、開始・取消・再認証はmutation guardを通す。未認証、許可メール不一致、Origin/CSRF不正ではbrokerに到達させない。 | REQ-031〜032、BR-018〜019、DEC-ARCH-005 | explicit / derived | FEAT-001は共通認可結果だけを所有し、broker operation・protocolをFEAT-002へ残している。guard失敗時に後続業務処理を開始しないためbroker非到達は一意に導ける。 |
| 外部identity境界 | Google `sub`、Google token、ChatGPT/Codex account識別子、Codex credentialを認可入力、session属性、許可設定へ追加しない。 | BR-019〜020、CON-005、DEC-ARCH-005、DEC-ARCH-008 | explicit | `design.md`、runtime configuration、test strategyが固定`sub` allowlist、本人照合結果、対応付け情報を明示的に禁止している。 |
| 撤回Decisionの排除 | `authorized_session_id`、`identity_link_verification`、外部identityの保存・照合・保持期間を導入しない。 | DEC-ARCH-007（撤回）、DEC-ARCH-008 | explicit | FEAT-001の現行設計、DB schema、HTTP契約、session契約、設定契約に当該field・状態・保持契約はない。 |
| credential・短命値境界 | Google credential/sessionをCodexへ転用せず、Codex credential、認可code、refresh token、device-auth短命値をFEAT-001のBrowser、session、DB、ログ、fixtureへ導入しない。 | BR-020、CON-006〜007、NFR-011、DEC-ARCH-005 | explicit | FEAT-001はGoogle認可の既存境界だけを保持し、Codex credential・device-authの具体契約をFEAT-002へ分離している。 |
| Backend/brokerの責務分離 | FEAT-001はBrowser→Backendの認可、FEAT-002はbroker operation・credential・短命値・監査、DEC-ARCH-006はmTLSを所有する。 | Initial Design、DEC-ARCH-005〜006 | explicit | 依存方向・対象外・テスト境界にbroker protocol、credential、transportを再定義していない。 |
| 画面とHTTPの整合 | 管理認証画面はbootstrap、Google開始/callback、read/mutation guard、logoutの状態とHTTP契約を追跡し、秘密値を表示しない。 | REQ-026〜027、DEC-FEAT-001、DEC-ARCH-003 | explicit | screen specification、HTTP契約、use caseがmethod、状態、401/403/503、cookie/CSRFの受渡しを対応付けている。 |

## 資料間整合監査

- 要件→FEAT-001設計→session/read/mutation guard→HTTP契約→画面仕様を照合した。許可メール、session、Origin、CSRFの責務と、read/mutationの差および失敗時の非到達が一貫している。
- REQ-031/BR-018の「開始した管理者本人」は外部account識別子による技術的照合を意味しない。設計はこの運用前提を明記しつつ、認可条件を許可メールと管理sessionへ限定しており、DEC-ARCH-008と整合する。
- 外部identityを保持するDB column、HTTP field、設定、監査主体、Browser表示のいずれも現行詳細設計にない。旧`DEC-FEAT-005`の本文には固定`sub` allowlist等が残るが、文書先頭でSupersededかつ実装根拠に用いないと明記されており、現行規範とは衝突しない。
- FEAT-001の画面仕様は認証基盤共通の状態・操作だけを定義し、FEAT-002が所有するdevice authorization画面、短命値、broker状態を先取りしていない。画面→API対応、loading/error、アクセシビリティ、responsive、秘密情報非露出を追跡できる。
- PostgreSQL schema/migrationは管理OAuth transactionとsessionだけを扱い、撤回済みDEC-ARCH-007由来のidentity照合・90日保持migrationを含まない。これはFEAT-001の範囲と一致する。

## 人間Decision境界

control-planeを許可済み管理者へ開くこと、brokerだけがcredentialを保持すること、外部identityを本人照合・対応付けしないこと、mTLS transportは、それぞれ承認済みDEC-ARCH-005、DEC-ARCH-008、DEC-ARCH-006が根拠である。今回の詳細設計はこれらを再決定しておらず、新たなL3/L4判断はない。

## 差し戻し事項

なし。

## 総合判定

**pass**

FEAT-001は、アプリ内の認可を許可メールと有効sessionに限定し、外部ChatGPT/Codex accountの識別子・本人照合・対応付けを導入しない。撤回済みDEC-ARCH-007の契約を現行設計から排除しつつ、承認済みDEC-ARCH-008とFEAT-002のbroker責務を正しく分離している。

## 次ゲート

`implementation-readiness-review`。この`pass`はimplementation handoff可を意味しない。更新後の詳細設計に対する利用者の明示承認と、設計者・本レビュー実施者とは異なるfresh subagentによる実装準備レビューの`pass`が必要である。
