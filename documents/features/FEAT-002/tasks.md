# FEAT-002 実装タスク — 解説HTMLの生成と失敗復旧

## 分割方針

生成、認証・実行境界、管理operation、隔離環境での完了確認を、単独で受入れ確認できる論理変更単位へ分ける。同じHTTP operation固有の入力・出力・状態変更・失敗処理・検証は一つのTaskに閉じる。ファイル、symbol、framework API、library選択は実装領域に委譲する。

| ID | タイトル | 論理領域 | 依存 | Issue状態・参照 |
| --- | --- | --- | --- | --- |
| TASK-002-01 | 生成記録と最小認証監査を永続化する | persistence | TASK-001-03 | completed・[#105](https://github.com/yukihito-jokyu/topic2html/issues/105) |
| TASK-002-02 | broker実行境界と相互TLS配備を提供する | deployment/security | TASK-001-01 | completed・[#105](https://github.com/yukihito-jokyu/topic2html/issues/105) |
| TASK-002-03 | brokerの三つのplaneと実行状態を提供する | external integration/security | TASK-002-02 | completed・[#105](https://github.com/yukihito-jokyu/topic2html/issues/105) |
| TASK-002-04 | 管理者Codex認証operationを提供する | control-plane/presentation | TASK-002-01、TASK-002-03、TASK-001-05 | completed・[#105](https://github.com/yukihito-jokyu/topic2html/issues/105) |
| TASK-002-05 | 生成要求の作成operationを提供する | generation/presentation | TASK-002-01、TASK-002-03、TASK-001-05 | completed・[#105](https://github.com/yukihito-jokyu/topic2html/issues/105) |
| TASK-002-06 | 生成要求の取得operationを提供する | generation/presentation | TASK-002-01、TASK-002-03、TASK-001-05 | created・[#106](https://github.com/yukihito-jokyu/topic2html/issues/106) |
| TASK-002-07 | 安全な生成可否確認operationを提供する | availability/presentation | TASK-002-03、TASK-001-05 | creation_required・null |
| TASK-002-09 | broker限定egress proxyを提供する | deployment/security | TASK-002-02、TASK-002-03、TASK-002-04 | created・[#105](https://github.com/yukihito-jokyu/topic2html/issues/105) |
| TASK-002-08 | 隔離環境で実装完了条件を確認する | conformance | TASK-002-01、TASK-002-02、TASK-002-03、TASK-002-04、TASK-002-05、TASK-002-09 | created・[#105](https://github.com/yukihito-jokyu/topic2html/issues/105) |

既存Issue #105はFEAT-001のTASK-001-01〜05とTASK-002-01、02、03、04、05、08、09を同一bundleとして追跡する。TASK-001-01〜05、TASK-002-01〜05の完了記録を維持する。TASK-002-09は承認済みDEC-FEAT-010選択肢Aのproxy実装を追跡し、TASK-002-08はその完了後に実subscription conformanceを実施する。TASK-002-08は、Apple Silicon Mac上でnativeに実行する`linux/arm64` broker imageの検証と隔離された実subscription conformanceを#105の完了条件とする。既存Issue #106はGET専用のTASK-002-06を追跡し、#105の完了後に開始する。TASK-002-07は#105の実装bundleに含めず、別の明示承認まで作成しない。#105はTASK-002-09およびTASK-002-08が未完了のため未完了である。

## TASK-002-01 生成記録と最小認証監査を永続化する

**目的:** 生成request、試行履歴、不変candidate、および外部account・管理session・個人識別子を含まない認証操作監査を、承認済みtransaction・migration契約で記録する。

**関連要件:** REQ-005、REQ-007〜014、REQ-031〜034、BR-003〜005、BR-016〜020、CON-003〜007

**受け入れ基準:**

- [DB schema](design/database-schema.md)どおりに生成と監査のschema、制約、index、migration順序を提供する。監査は不透明な認証試行ID、event code、安全な分類、発生時刻だけを保持する。
- Google OIDC `sub`、許可メール、管理session ID、外部account ID、本人照合結果、credential、token、認可code、URL/code、credential path、CLI/provider本文を保存しない。
- T1〜T4、attempt付き/request-only T4、candidate不変性、rollback、再実行、read-only access mapを実PostgreSQLで検証し、外部I/O中にDB transactionを保持しない。
- 開始前`started`とbrokerの終端eventを同一試行・eventで重複なく確定する。ack失敗、再起動、再配信でも監査行を増やさず未完了ackを回復する。

**対象外:** broker通信、認証HTTP/UI、生成retry、HTML判定、candidate採用・公開。

**依存:** FEAT-001の`TASK-001-03`が提供するmigration runnerと管理session保護記録。

## TASK-002-02 broker実行境界と相互TLS配備を提供する

**目的:** Backendとbrokerを別containerに隔離し、Docker内部の相互TLSだけで接続する実行境界とcredential・TLS素材の最小権限分離を提供する。

**関連要件:** REQ-004、REQ-031〜034、BR-016〜020、CON-001、CON-004〜007、DEC-ARCH-005、DEC-ARCH-008、DEC-FEAT-009

**受け入れ基準:**

- Backendとbrokerを別containerに配置し、brokerをhost、ingress、Frontend network、Browser、非許可clientへ公開しない。
- 用途別の信頼素材・期待identityで相互認証する。証明書、CA、鍵、secret、endpoint、identity、rotationの不整合は平文・検証省略へ降格せずfail-closedにする。
- [DEC-FEAT-009](decisions/DEC-FEAT-009.md)の`rust-v0.149.0` Linux arm64 musl artifact `codex-aarch64-unknown-linux-musl.tar.gz`だけをbroker image build時に取得し、SHA-256 `1cc3eb4c2fbab048c8afae0bebb1e54745f88d91e5249a448765d34a2a2ba9bb`を用いる。
- `TARGETOS`は`linux`、`TARGETARCH`は`arm64`だけを受理し、DEC-FEAT-009記載のAlpine runtimeおよびGo build base digestを用いる。空値、対象外値、余分な値、またはamd64 artifact/base digestへのfallbackはimage buildをfail-closedにする。
- artifactは解凍前に`sha256sum -c`で照合し、download、照合、解凍、固定version確認のいずれかが失敗したimage buildを失敗させる。installer scriptの直接実行、package manager/latest、runtime download、起動時upgrade、checksumなし導入を行わない。
- Codex executableはroot所有かつ非書込みとし、brokerは非rootで実行する。`linux/arm64` imageで`codex --version`が固定versionを返すことを確認する。credentialをbuild arg、environment、image layer、build logへ入れない。
- Codex homeとcurrent credential一組はbroker専用RW volumeに隔離する。Backend、Browser、PostgreSQL、ログ、fixture、promptはcredential値・path・token・認可codeを扱わない。
- 正常経路、secret欠落、無証明書、別CA、期限切れ、identity不一致、rotation不整合、許可されないnetwork/clientからの到達拒否を隔離結合で検証する。

**対象外:** plane固有message、Codex実行、HTTP/UI、生成・監査の永続化。

**依存:** FEAT-001の`TASK-001-01`が提供するServer構成境界。

## TASK-002-03 brokerの三つのplaneと実行状態を提供する

**目的:** brokerだけがCodex認証とapp-server実行を所有し、data-plane、認証control-plane、read-only availability planeを許可operation・情報・副作用で分離して、検証不能時に生成を停止する。

**関連要件:** REQ-004、REQ-009、REQ-010、REQ-031〜034、BR-002、BR-016〜020、CON-001、CON-004〜007、DEC-FEAT-009

**受け入れ基準:**

- data-planeは完成済み生成入力だけを受け、各admit済みattemptを一回だけ実行し、安全なHTMLまたは失敗分類だけを返す。内部ID、credential、path、CLI/provider詳細、任意command・環境・workdirを入出力に含めない。
- app-serverとの開始・完了・出力選択・異常変換・single admission・shutdown競合時の一回だけのcleanupを[Codex app-server adapter契約](design/codex-app-server-adapter.md)どおりに提供する。DB transaction、retry、HTTP応答は所有しない。
- control-planeはBackend発行の不透明な試行IDによる開始、状態照会、取消、終端eventのreconcile/acknowledgeだけを許可する。URL/codeは開始時だけ返し、状態照会・終端event・監査には返さない。logoutを公開operationに含めない。
- availabilityは`available`/`unavailable`だけを返すread-only operationとし、CLI、app-server、provider、生成attempt、認証操作、process registry、DB監査を起動・作成しない。
- brokerはDEC-FEAT-009で固定した`linux/arm64` Codex CLIだけを使用し、`codex --version`が固定versionを返し、CLI login再検証と同一CLIによるapp-server readiness probeの双方成功だけを`ready`とする。CLI欠落、非実行、version検証失敗、失敗・未実行・不明・失効・取消では`reauth_required`/`unavailable`としてdata-planeを拒否する。
- 決定的doubleでplane混同、allowlist外operation、禁止field、短命値返却、single-flight、fail-closed、app-server異常、admission/shutdown競合、禁止値の非露出を検証する。

**対象外:** Browser/HTTPでの管理session検査、認証監査DB commit、通常生成operation、実subscription conformance。

## TASK-002-04 管理者Codex認証operationを提供する

**目的:** 許可メールにより認可された管理者が、GoogleログインをCodex credentialへ転用せず、自身のCodex利用資格のあるChatGPT/Codex accountでdevice authorizationを開始・状態確認・取消・再認証できるようにする。

**関連要件:** REQ-031〜034、BR-016〜020、CON-005〜007、DEC-ARCH-005、DEC-ARCH-008

**受け入れ基準:**

- 状態照会は有効管理sessionだけ、開始・取消・再認証は有効管理session、trusted Origin、CSRFを要求する。未認証・許可メール外・mutation時のOrigin/CSRF不正はbrokerへ到達しない。GET/HEADはOrigin/CSRFを要求せずidle期限を延長しない。
- Google `sub` allowlist、operator role、外部ChatGPT/Codex account IDの取得・保存・照合・対応付けを導入しない。Google credential/sessionをCodex credentialへ転用せず、利用資格をtopic2htmlが判定しない。
- 開始前に最小監査の`started`を確定し、失敗時はbrokerを呼ばない。開始応答が確定できない場合は同一試行IDで状態照会・必要時取消を行い、短命値を返さず安全に失敗する。終端監査reconcile/acknowledgeは画面pollから独立して回復する。
- URL/codeは開始成功応答と画面メモリだけに限定し、reload、状態照会、取消、完了、期限切れでは再表示しない。Browser storage、URL/query、cookie、DB、ログ、fixture、telemetry、DOM記録へ保存・送信しない。
- 管理画面は状態、開始、取消、再認証、期限、アクセシブルな状態通知を提供する。認証providerを開く場合は安全なwindow関係を保つ。logout UI/API/control-planeは提供せず、直接呼出しはbroker非到達で拒否する。
- unit、HTTP integration、UI/E2Eでread/mutation guard分離、401/403、single-flight、201限定短命値、reload後非再表示、TTL/取消、監査一回性、broker障害、logout未提供、禁止情報非露出を検証する。

**対象外:** credentialのBrowser/Backend中継、外部account本人照合、公開logout、通常生成request、実subscription conformance。

**依存:** TASK-002-01、TASK-002-03、FEAT-001の`TASK-001-05`が提供する管理read/mutation guard。

## TASK-002-05 生成要求の作成operationを提供する

**目的:** 管理者が初回または修正生成を安全に開始し、最大4試行、HTML形式判定、candidate確定、結果resourceへの遷移を承認済み契約どおり利用できるようにする。

**関連要件:** REQ-001〜014、REQ-031〜034、BR-002〜005、BR-016、CON-001、CON-003〜007

**受け入れ基準:**

- 作成operationは管理mutation guard、入力・修正元検査、request作成、最大4試行、HTML形式判定、最初の合格candidate確定、失敗応答を[HTTP契約](design/http-contract.md)どおりに一つの責務として提供する。
- `shutdown_rejected`はattemptを作らないrequest-only T4、admit後shutdown中断・4回目失敗はattempt付きT4で確定し、どちらもretryせず最終失敗へ収束する。DB書込み失敗時は外部retry/再開を行わない。
- 作成画面は入力、busy、成功・最終失敗時の結果routeへの遷移、最終失敗後の新規要求、アクセシビリティを提供する。候補本文・認証詳細・device authorization導線を通常生成画面に出さない。
- unit、実PostgreSQL/HTTP integration、UI/E2Eで成功、4回失敗、二形態T4、DB障害、切断、401/403/409/422/500、candidate/秘密値非露出を検証する。

**対象外:** 生成結果resourceの取得・表示、可否確認、candidate採用・公開・隔離表示、logout。

**依存:** TASK-002-01、TASK-002-03、FEAT-001の`TASK-001-05`が提供する管理read/mutation guard。

## TASK-002-06 生成要求の取得operationを提供する

**目的:** 管理者が記録済みの生成要求を、状態変更なしに安全に再読込みし、成功・最終失敗・中断時に残り得る`running`状態を確認できるようにする。

**関連要件:** REQ-005、REQ-009〜014、REQ-032〜034、BR-003〜005、BR-016、CON-003〜007

**受け入れ基準:**

- 取得operationは管理read guardと入力検査の後、request、candidate metadata、安全なattempt/failureだけをread-onlyで返す。candidate HTML、未検証本文、prompt、credential、認証詳細、内部ID、詳細errorを返さない。
- 成功、最終失敗、`running`、不存在、入力不正、未認証、session障害を[HTTP契約](design/http-contract.md)どおりに変換し、状態変更、外部生成、認証操作を開始しない。
- 結果画面は、作成operationが返したrequest IDで遷移し、mount/reload後の唯一のresource読込みとして成功・失敗・`running`を表示する。候補本文・認証詳細・device authorization導線を表示しない。
- HTTP integration、UI/E2Eで成功・最終失敗・`running`の再読込み、入力不正、未認証、障害、`no-store`、read-only性、candidate/秘密値非露出、アクセシビリティを検証する。

**対象外:** 生成request作成・再試行、可否確認、candidate採用・公開・隔離表示、logout。

**依存:** TASK-002-01、TASK-002-03、FEAT-001の`TASK-001-05`が提供する管理read guard。

## TASK-002-07 安全な生成可否確認operationを提供する

**目的:** 許可済み管理者が生成や認証を開始せず、認証詳細を知ることなく`available`/`unavailable`だけを確認できるようにする。

**関連要件:** REQ-032〜034、BR-016〜020、CON-005〜007

**受け入れ基準:**

- 可否確認operationは管理read guard後にavailability planeだけを呼び、`available`/`unavailable`だけを返す。broker到達不能、mTLS/protocol失敗、状態不明、応答不正は安全な`unavailable`へ畳み込む。
- 未認証は401、session障害または安全な応答を構成できない場合だけ503とする。reason、時刻、試行ID、URL/code、credential/path、外部account・本人照合情報、内部errorを返さない。
- 問合せはCLI、app-server、provider、生成request/attempt/candidate、認証監査、broker process/registry、DB書込みを起動・作成しない。
- 通常生成画面は結果に応じて入力を有効化または安全な停止表示にし、認証control-planeの導線・詳細を表示しない。
- HTTP/UI/E2Eでread-only性、許可済み管理者利用、broker異常時の`unavailable`、503境界、非露出、生成/認証副作用0件を検証する。

**対象外:** 認証開始・状態照会・取消・再認証、生成実行、可否理由・予約。

**依存:** TASK-002-03、FEAT-001の`TASK-001-05`が提供する管理read guard。

## TASK-002-09 broker限定egress proxyを提供する

**目的:** device authorizationに必要な外部通信だけを、broker専用の固定HTTPS CONNECT proxy経由で`auth.openai.com:443`へ到達可能にし、brokerのdirect egressと他componentからのproxy利用を許可しない。

**関連要件:** REQ-031〜034、BR-016〜020、CON-004〜007、DEC-ARCH-006、DEC-FEAT-010

**受け入れ基準:**

- brokerはBackend–broker内部networkとbroker/proxy専用の第二`internal: true` networkだけに参加し、proxyだけが第二内部networkと外部到達可能networkへ参加する。broker、Backend、Frontend、Browser、PostgreSQLは外部到達可能networkへ参加せず、broker/proxyのportはhostへpublishしない。
- brokerのdevice authorization childは配備が提供する固定proxy endpointだけを使う。利用者入力、環境例外、direct egress、proxy迂回fallbackを持たず、proxy停止時にもdirect接続へ降格しない。
- proxyはCONNECTだけを受理し、宛先を`auth.openai.com`かつTCP 443の完全一致へ限定する。IP literal、別host、suffix/wildcard一致、別port、非CONNECT requestを拒否し、宛先DNS解決と外部接続はproxyだけが行う。
- proxyはDNS解決先がloopback、link-local、private、Docker内部network、予約済みその他の非global到達先である場合に接続を拒否する。DNS再解決、redirect、環境設定によるallowlist迂回を許可しない。
- proxy、Broker、Backend、Browser、DB、監査、fixture、telemetryのログ・応答・保存先にpayload、credential、URL query、device user code、OAuth code、tokenを出さない。既存のBackend–broker mTLS、broker専用credential volume、用途別TLS secretを置換しない。
- credentialを使わない隔離結合で、brokerからproxy経由の`auth.openai.com:443` CONNECT到達、host publishなし、broker direct egressなし、Backend/Frontend/Browser/PostgreSQLからproxyへの到達拒否を確認する。許可外host/IP literal/port/非CONNECT、非global DNS、proxy停止、DNS/TLS/CONNECT失敗では開始operationが短命値・詳細なしの`codex_authentication_unavailable`（503）へ収束し、fallbackしないことを確認する。

**対象外:** 実subscriptionによるdevice authorization完了、最小実生成、失効時のdata-plane停止。これらはTASK-002-08で確認する。

**依存:** TASK-002-02、TASK-002-03、TASK-002-04。既存のcontainer/mTLS境界、broker control-plane、管理者認証operationを拡張せずに使用する。

## TASK-002-08 隔離環境で実装完了条件を確認する

**目的:** CI doubleでは代替できない実subscription、container/volume/secret境界、相互TLS、実生成、失効時停止を隔離環境で確認する。

**関連要件:** FEAT-002全体、DEC-ARCH-005、DEC-ARCH-006、DEC-ARCH-008、DEC-FEAT-006、DEC-FEAT-007、DEC-FEAT-008、DEC-FEAT-009、DEC-FEAT-010

**受け入れ基準:**

- 許可済み管理者が自身のCodex利用資格のあるChatGPT/Codex accountでdevice authorizationを開始し、URL/codeが開始成功応答と画面メモリだけに存在することを確認する。外部account本人照合・対応付けは実施しない。
- subscription完了後、broker内CLI login再検証とapp-server readiness probeの双方成功で`ready`となり、app-server経由の最小実生成が安全なdata-plane結果まで到達することを確認する。
- subscription失効、broker再作成、readiness/secret/TLS/protocol失敗、取消、検証不能で`reauth_required`/`unavailable`になり、再認証・復旧確認まで生成をfail-closedにする。公開logoutが未提供であることも確認する。
- 許可されないhost、ingress、Frontend network、Browser、他container、無証明書、別CA、期限切れ、identity不一致、rotation不整合を各planeで拒否する。正しいBackend clientだけがallowlist operationを呼べることを確認する。
- brokerだけがcredential volumeをread/writeし、TLS secretは必要なcontainerだけがreadできる。credential・短命値・Google/Codex identity・管理session・監査禁止値が禁止先へ現れないことを確認する。
- Apple Silicon Macのhost CPU、Docker Server architecture、短命な`linux/arm64` Linux containerのarchitectureが、それぞれarm64/aarch64として一致することをimage build前に確認する。不一致なら検証を開始せずfail-closedにする。
- `--platform=linux/arm64`を明示して単一のbroker imageをcredentialなしでbuildし、DEC-FEAT-009の固定artifact・SHA-256・base digestが用いられ、`codex --version`と`codex app-server --stdio` probeが成功することを確認する。対象外architecture、checksum/version不一致、CLI欠落・非実行はfail-closedであることを確認する。`linux/amd64`、Intel Mac、QEMU/emulation、Buildx multi-platform manifestは受入対象にしない。
- 同じ固定releaseを使う隔離conformanceで、実subscriptionによるdevice authorization、CLI login再検証、app-server readiness、最小実生成、失効時のdata-plane停止を確認する。通常CIへ実credentialを持ち込まない。
- TASK-002-09の固定proxy経由でdevice authorization開始が成功することを確認する。broker direct egress、他componentからのproxy接続、proxy host publish、許可外CONNECT、非global DNS、proxy停止、DNS/TLS/CONNECT失敗は拒否され、認証開始は安全な503へ収束してdirect fallbackしないことを実測する。
- 安全な結果だけを証跡にし、独立implementation conformance reviewが`pass`になるまでFEAT-002を完了またはproduction有効化しない。

**依存:** TASK-002-01、TASK-002-02、TASK-002-03、TASK-002-04、TASK-002-05、TASK-002-09。TASK-002-04が管理sessionで保護したdevice authorization control-plane、TASK-002-09がproxy強制・隔離・正負のcredential不要結合確認を提供した後、隔離環境のbrokerに対して人が実subscriptionを完了する。生成可否確認とGET operationは隔離conformanceの前提にしない。

**対象外:** 公開logout、candidate採用・公開、FEAT-005の隔離表示。

## 実装へ委譲する事項

- 承認済み契約を満たす内部構造、ファイル配置、symbol、framework/library API、TLS/secret providerの配備表現、test helper。
- 既存実装との差分を吸収する局所的な構成。

## 他Featureの責務

- FEAT-001: 管理session、CSRF/Origin、許可メールによる管理read/mutation guard、migration runner。
- FEAT-003: candidate採用、version/content/公開状態、修正元のVersionSource。
- FEAT-005: candidateまたは版の別origin隔離表示と共同E2E。
