# FEAT-001 実装準備性レビュー

## 対象と独立性

`features/FEAT-001/{requirements.md,design.md,design/**,decisions/**,design-review.md}`を、設計更新者および詳細設計レビュー担当者と異なる実装者視点で、既存レビューの結論に依存せず監査した。本レビューが更新するのは本ファイルだけであり、詳細設計、Task、handoff、workflow stateは変更しない。

監査根拠は、`requirements/**`、承認済みの`DEC-ARCH-003`、`DEC-ARCH-005`、`DEC-ARCH-006`、`DEC-ARCH-008`、撤回済みの`DEC-ARCH-007`、FEAT-001詳細設計、`documents/.ai/workflow/{artifact-map.yaml,decision-policy.md,state.yaml}`である。

## 実装者が依存する契約

- 管理者認可は、Googleで検証済みのメールとServer限定の許可メールの完全一致、および現在も有効な管理sessionだけで決まる。
- control-planeを含む管理readはread guard、状態変更はmutation guardを必ず通る。mutation guardはsession、許可メール再照合、trusted Origin、CSRFを順に検査し、失敗時は後続業務操作を開始しない。
- FEAT-001はGoogle OAuth/OIDC、OAuth transaction、管理session、CSRF、Browser→Backend HTTPと管理認証画面を所有する。device authorization、短命値、broker credential、broker監査、mTLS channelはFEAT-002および承認済みArchitecture Decisionの所有である。
- 外部ChatGPT/Codex accountの識別子、本人照合結果、Google/Codex対応付け、`authorized_session_id`、`identity_link_verification`、90日保持は導入しない。Google login credential/sessionをCodex credentialへ転用しない。

## 項目別監査

| 項目 | 判定 | 根拠・確認内容 |
| --- | --- | --- |
| DB・migration | pass | `database-schema.md`がOAuth transactionと管理sessionの全table、column、型、NULL、constraint、index、migration順序、再適用防止、transaction rollback、既存session失効、保守削除を定義する。外部account識別子、本人照合、対応付け、90日保持のDDL・migrationはない。 |
| HTTP / wire | pass | `http-contract.md`がOAuth開始・callback・session bootstrap・logoutのmethod、URI、入力、cookie、header、success/error status、JSON、redirect、no-storeを定義する。後続control-planeのread/mutation guardへのcookie・Origin・CSRF適用と401/403/503写像も一意であり、外部identityをwire fieldにしない。 |
| 画面 | pass | `screen-specification.md`が管理初期化、ログイン、認証済み、障害の状態遷移、各operation対応、再試行、tokenの画面メモリ限定、アクセシビリティ、responsive、秘密値非表示を定義する。device authorization画面や外部accountの照合UIはFEAT-002へ残している。 |
| operation・競合・cleanup | pass | `oauth-start.md`、`oauth-callback.md`、`admin-read-guard.md`、`admin-mutation-guard.md`、`admin-logout.md`は、OAuth transactionの置換無効化・条件付き一回消費、DB transaction境界、Google呼出しのtransaction外実行・retryなし、session作成失敗、logout冪等例外、CSRF/Origin失敗、fail-closedを定義する。管理状態変更成功時のidle期限更新を後続業務更新と同一transactionに含める契約もある。 |
| 設定・秘密値 | pass | `runtime-configuration.md`はorigin、callback、Google client、許可メール、DB接続、保護鍵の所有、起動時検証、環境別制約、`cmd`限定の読取りとconstructor注入を定義する。固定Google `sub` allowlist、運用者role、外部account識別子、本人照合・対応付け設定を明示的に禁止する。 |
| 外部境界 | pass | Google境界は固定callback、PKCE、OIDC検証、10秒timeout、retryなし、test double、失敗時の認可拒否まで定義される。FEAT-002 brokerへ至る前にFEAT-001 guardが失敗を終端するため、未認証・許可メール不一致・Origin/CSRF不正でbrokerを呼ばない実装が再設計なしに可能である。broker mTLS・credential・短命値の具体契約をFEAT-001へ混在させていない。 |
| 検証 | pass | `test-strategy.md`がunit、PostgreSQL integration、HTTP、TLS loopback E2E、境界・構造テストの対象を分担する。guard拒否時のbroker非到達、外部identity・本人照合結果・対応付け情報を追加しないこと、秘密値の禁止先非露出を検証対象としている。fixtureは架空値だけを使う。 |
| 承認済みDecisionとの整合 | pass | `DEC-ARCH-005`の許可メールによるcontrol-plane入口、`DEC-ARCH-006`のbroker隔離、`DEC-ARCH-008`の外部identity非収集・非保存・非照合・非対応付けを、FEAT-001は共通管理認可に限定して具体化する。撤回済み`DEC-ARCH-007`の`authorized_session_id`、`identity_link_verification`、90日保持を現行実装根拠から排除している。 |

## 実装への委譲の監査

実装へ残るのはpackage・file・symbol、port doubleなど局所的な構造選択だけである。認可条件、DB schema・migration、operation別wire、画面状態、設定、Google外部呼出し、失敗時のtransaction/cleanup、安全性、検証責務に「実装時に決める」L3/L4事項はない。

現行の旧Task、handoff、workflow stateの世代不整合は、利用者承認後のTask Breakdownで更新するPlanning成果物であり、更新済み詳細設計の実装準備性を差し戻す根拠にはしない。

## 差し戻し事項

なし。

## 総合判定

**pass**

FEAT-001は、許可メールと有効sessionによる管理認可を、外部ChatGPT/Codex accountの本人照合・対応付けを導入せずに実装できる。API、画面、設定、Google外部境界、PostgreSQL、transaction/cleanup、テストの契約が十分に固定され、撤回済みDEC-ARCH-007の契約は実装根拠から除外されている。

## 次ゲート

利用者による更新後詳細設計の承認は`state.yaml`に記録済みである。次は`task-breakdown`で最新詳細設計に対応する`tasks.md`と`implementation-handoff.yaml`を作り、workflow stateを整合させる。その後、handoffを根拠に実装開始可否を確認する。
