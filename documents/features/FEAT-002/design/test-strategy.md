# FEAT-002 テスト戦略

## 方針

Codex app-serverを実テストのoracleにしない。決定的なadapter test doubleで外部結果を制御し、domainからE2Eまで同じ受入れ条件を層ごとに検証する。実app-serverは資格情報を隔離した環境の最小smoke testだけで扱う。実装前に完了したdevice-auth/volume/login再利用/app-server起動の確認は、認証経路の実現可能性だけの証跡であり、下記の実装受入ケースを省略する根拠にはしない。

## テスト層

| 層 | 対象 | 代表ケース |
| --- | --- | --- |
| domain / usecase unit | kind別入力、最大試行、失敗分類、候補不変条件 | 1回目成功、2回目成功、4回失敗、4回目後に呼ばない、revision元なし、shutdown先行の`shutdown_rejected`をattemptなしのrequest-only T4へ一回だけ写像し、admit済みshutdown中断をattempt付きT4へ写像し、いずれもretryしない。 |
| HTML validator unit | 完全HTMLの最小条件 | UTF-8空文字、doctype欠落、html/head/body欠落、parser不合格、合格文書。 |
| repository integration | PostgreSQL schema・transaction・constraint | `001`〜`004_codex_authentication_audit_schema`のmigration順、`003`適用済みDBへの`004`追加、`004`のtable・両index・migration記録のatomicity/rollback/retry、attempt番号一意、状態整合CHECK、成功3 recordのatomicity、attempt付きT4とrequest-only T4の最終失敗atomicity。request-only T4は既存attempt履歴を変えず追加attemptなし。 |
| adapter contract | broker内部channel・app-server v2 message・process境界 | deployment内部channelの許可client・入力/出力制限、admit済みattemptごとの起動、`initialize`/`initialized`/`thread/start`/`turn/start`の固定順序・params、開始response前後のnotification保留・ID/順序照合、telemetry/errorの破棄/失敗化、単一agentMessageのHTML抽出、tool・複数/空出力・ID不一致・途中終了の`generation_unavailable`化、admission gateを直列化点とするclose先行（process/registry entryなしの`shutdown_rejected`）とadmit先行（一回の中断結果）、close/wait/terminate/kill/reap、内部ID非露出。DB attempt、T4、retry、HTTP status、DB書込み失敗は対象外。 |
| HTTP integration | request/responseとFEAT-001 guard | 201、400、409、422、404、401、403、503、`no-store`、候補本文不在、`running`の0〜3 attempt、完了済みresourceの0〜4 attempt、shutdown先行とadmit済みshutdown中断がともにretryなしの422へ収束すること。shutdown先行の422は空の`attempts`、admit済みshutdown中断は最後のfailed attemptを含むこと。 |
| UI component | 画面状態とA11y | required、busy、201/422からの結果route遷移、GET完了後だけの結果表示、inline/form error、live region、focus、候補本文非表示。 |
| E2E | 管理者操作 | 初回成功、422後の結果route表示と新規生成、修正生成、結果route reload、未認証。 |
| 生成可否確認 | 許可メールによる認可を通過した有効管理session向けのread-only公開契約と情報境界 | 許可済み管理者はOrigin/CSRFなしで200の`available`または`unavailable`だけを取得し、sessionのidle期限を延長しない。broker到達不能・状態不明・応答形式不正も200 `unavailable`へ畳み込み、session障害またはBackendが安全な応答を構成不能な場合だけ503とする。未認証・許可メール外401はいずれもbroker未呼出し、`no-store`、認証詳細/attempt ID/URL/code/credential/path/reason/内部errorの不在、authentication control-planeを呼ばないことを確認する。broker doubleでCLI/app-server/provider/子process/registryを起動せず、生成request・attempt・candidate・監査event・DB書込みが0件であることを確認する。 |
| 管理者認証control-plane | 認可、短命値、broker状態、監査、隔離 | 許可メールにより認可された管理者の状態確認は有効管理sessionだけで許可し、開始・取消・再認証は有効管理session、Origin、CSRFを要求する。GET/HEADでOrigin/CSRFを要求せずidle期限を延長しないこと、未認証・許可メール外の読取り401、状態変更時の許可メール外・Origin/CSRF不正403ではbroker未呼出しとする。Backend発行試行IDのbroker再送冪等性と衝突拒否、開始前の監査書込み失敗時はbroker未呼出し、開始時のsingle-flight 409、201にだけURL/codeが出ること、reload後の試行IDによる取消、TTL/取消、broker再作成、subscription失効、生成fail-closed、broker outboxを用いる終端監査の一回性と再試行、token・credential非露出、logout UI/API/control-planeがconformance passまで未提供（HTTPは404、broker未到達）であることを確認する。proxyはhost publishせず、broker direct egress、他componentのproxy接続、`auth.openai.com:443`完全一致以外のCONNECT、IP literal、別host、別port、非CONNECT、非global DNS解決を拒否し、proxy停止、allowlist拒否、DNS/TLS/CONNECT失敗を`codex_authentication_unavailable`（503）へ写像してfallbackしないことを確認する。監査が試行ID・event code・安全分類・時刻だけを保持し、Google `sub`、許可メール、管理session ID、外部account ID、本人照合結果、秘密値を持たないことを確認する。実CLIは隔離smoke testのみ。 |

## 受入れ条件トレーサビリティ

| 受入れ条件 | 主な証拠 |
| --- | --- |
| 自然言語topic・任意指示で初回生成 | HTTP/UI/E2Eでinitial requestとprompt port入力を確認。 |
| 修正元は合格済み版のみで、元版を変えない | usecaseのVersionSource fake、HTTP 409、integrationの書込みscope確認。 |
| HTML形式合格だけ候補化 | validator unitと成功transaction integration。 |
| 初回＋最大3再生成 | call-count unit、4 attempt integration、E2Eの最終失敗表示。 |
| 全試行履歴と安全な要約 | repository/HTTPで`attempts`が0〜4件、0件以外の番号が1から連番、分類・本文非露出を確認。shutdown先行は完了済みresourceでも空の`attempts`であり、外部interaction・attempt行を作らない。admit済みshutdown中断は最後のfailed attemptを一件含むことも確認。 |
| 直後の新規要求 | UI/E2Eで422後に新しいrequest IDを作ることを確認。 |
| POST/GET結果導線 | UI/E2Eで201/422の双方がrequest IDだけで結果routeへ遷移し、mount/reloadともGETが成功・最終失敗・`running`を表示する唯一の読込みであることを確認。400/409/500は結果routeへ遷移しない。 |
| 安全な生成可否 | HTTP/UI/E2Eで許可メールによる認可を通過した有効管理sessionがOrigin/CSRFなしで`available`/`unavailable`だけを確認でき、broker到達不能・状態不明・応答形式不正は200 `unavailable`、session障害またはBackendが安全な応答を構成不能な場合だけ503となることを確認する。未認証・許可メール外はbrokerへ到達しない。可否確認は認証詳細・認証操作を公開せず、生成/認証/永続化/外部interactionを起こさないことを確認。 |
| 認可・秘密隔離 | HTTP guard試験、adapter/HTTP/UIのresponse・log captureで秘密・HTML非露出を確認。 |
| 候補の隔離表示 | FEAT-005との結合E2E。FEAT-002単独の完了判定には含めない。 |
| subscription認証 | 実装前の隔離実機でCodex利用資格のあるChatGPT account/subscriptionによるCLI device-auth、broker専用volume、app-server起動継続を確認済み。実装受入ではbroker内CLI login再検証と同一認証状態を継承するapp-server内部readiness probeの両方によるready判定、unit/HTTP/UI/E2Eで有効管理sessionだけによるGET/HEAD状態読取りと、許可メール・管理session・Origin/CSRFを通過した全管理者の状態変更control-plane利用、未認証・許可メール外の読取りおよび状態変更時のOrigin/CSRF不正のbroker未到達、201限定の短命値・非露出・TTL・single-flight・reload後取消・logout route/UI/control-planeの未提供・開始監査失敗時のbroker未呼出し・outbox終端監査の一回性/再試行（DB commit後ack失敗と再起動を含む）・URLを開くwindowの`noopener,noreferrer`を確認する。隔離実機では、固定proxy経由の開始成功、proxy host publishなし、broker direct egressなし、他componentのproxy接続拒否、`auth.openai.com:443`完全一致CONNECT以外の拒否、proxy停止/allowlist拒否/DNS/TLS/CONNECT失敗時の安全な503とfallbackなし、最小生成、公式CLI logout・credential破棄・未認証再検証、失効・再作成fail-closed、内部channelの許可client限定を確認する。 |
| broker image platform | [DEC-FEAT-009](../decisions/DEC-FEAT-009.md)の`linux/arm64`だけをbuild対象とする。Apple Silicon MacのDocker contextがnative `linux/arm64` containerを実行することをhost CPU・Docker Server architecture・短命Linux containerで事前確認し、固定artifact/checksum/base digest、`codex --version`、credentialなしapp-server probeを確認する。`amd64`、Intel Mac、QEMU/emulation、multi-platform manifestは対象外であり代替証跡にしない。 |

## 実行上の注意

PostgreSQL integrationは実migrationを適用した一時databaseで行い、mockだけでconstraint・transactionを代替しない。認証監査については、`001`〜`004_codex_authentication_audit_schema`が順に適用されること、`003`適用済みDBへ`004`だけを前方適用できること、`004`のtable・時系列index・partial unique index・migration記録が同一transactionであり、DDLまたは記録失敗時にすべて残らず、復旧再実行では未記録の`004`だけを適用し、成功済み`004`のDDLを再実行しないことを確認する。特にshutdown先行のrequest-only T4が0〜3件の既存attempt履歴を許容し、新しいattempt行・外部interaction記録を追加せずrequestだけを原子的に終端化すること、admit済みshutdown中断のattempt付きT4がfailed attempt一件とrequestを原子的に終端化すること、各T4書込み失敗時はrequestを`running`のまま残すこと、認証監査が禁止値、個人識別子、管理session、外部identityを保持せず同一試行・eventを重複記録しないことを確認する。認証監査ではDB commit後のbroker ack失敗、Backend/broker再起動、同一outbox event再配信でも既存eventを成功としてackを再試行し、監査行を増やさずoutboxを回収することを結合試験する。adapter contract testは、deployment内部channelの許可clientと入出力制限、data-plane/control-planeの分離、GET/HEAD状態照会が有効管理sessionだけでOrigin/CSRFを要求せずidle期限を延長しないこと、開始・取消などの状態変更がOrigin/CSRFを要求すること、認証操作のsingle-flight、Backend発行試行IDのbroker再送冪等性と衝突拒否、開始前の監査確定、開始応答不能時の状態照会と取消、broker outboxの終端event/reconcile/acknowledge、状態照会でURL/codeを返さず試行IDだけを返すこと、logoutをallowlistに入れないこと、shutdown時にbrokerのadmissionを閉じること、admissionとshutdownが競合したときclose先行ならprocess/registry entryなしの`shutdown_rejected`、admit先行ならprocess groupをreapして中断結果を一回だけ返すことだけを確認する。専用環境smoke testは、brokerだけが公式CLIでCodex利用資格のあるChatGPT account/subscriptionのdevice authorizationを開始し、broker専用volumeだけへcredentialを保存した後、CLI login再検証と同じ認証状態を継承するapp-server内部readiness probeを両方成功させて初めてreadyとし、Backend・Browser・ログへcredential等を露出せず、TTL・取消・公式CLI logout・credential破棄・未認証再検証・失効・broker再作成時にfail-closedとなることを確認する。logout UI/API/control-planeはこのconformance passまで提供しない。E2Eはapp-server/broker test doubleを使い、生成data-planeのPOST/GET/T4導線と、有効管理sessionだけによるcontrol-plane状態読取り、許可メール・有効管理session・Origin/CSRFを通過した全管理者向け状態変更control-plane、未認証・許可メール外の読取りおよび状態変更時のOrigin/CSRF不正のbroker未到達を同時に確認する。外部ネットワーク、実Codexアカウント、秘密値に依存させない。test fixtureには候補HTMLを必要最小限の無害な文書だけで置き、実ユーザー入力や資格情報を含めない。

subscription認証の実機smoke testはCIとは別に実行し、verification URL、device user code、OAuth authorization code、access token、refresh token、credential file、Codex home pathをrecord・標準出力・スクリーンショット・fixtureへ残さない。broker test doubleは、状態と安全な開始値だけを模倣し、CLI出力の具体形式を固定しない。
