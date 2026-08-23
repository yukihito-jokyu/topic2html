# 管理者Codex subscription認証

## 目的と適用条件

[DEC-ARCH-005](../../../design/decisions/DEC-ARCH-005.md)と[DEC-FEAT-006](../decisions/DEC-FEAT-006.md)で承認された、許可済み管理者が使うChatGPT subscriptionの対話認証control-planeを定義する。brokerはdevice authorizationで確立したcredential一組だけを共有実行状態として扱う。Google管理者認可はアプリ内の認可だけであり、ChatGPT subscriptionまたはCodex利用資格を付与・代替・対応付けない。隔離実機で認証方式の実現可能性は確認済みであり、本資料のrouteは実装Taskへ進める。通常の生成POST/GET、候補、試行、T4の契約は変更しない。

## 状態と責務

| 論理責務 | 責務 | 保持してよいもの |
| --- | --- | --- |
| 管理UI | 許可済み管理者へ状態表示、開始・取消操作、短命なURL/codeの一時表示 | response中のverification URL、device user code、試行ID、有効期限、状態。URL/codeはBrowser memoryのみ。試行IDはreload後の取消と安全な状態表示にだけ使う。 |
| Backend | GET/HEADの状態読取りはGoogle許可メールに基づく有効管理sessionだけを検査し、状態変更はそれに加えてOrigin、CSRFを検査してbroker control-planeを呼ぶ。operator roleまたはGoogle `sub` allowlistは検査しない。安全な監査イベントを一回だけ記録する | 監査には`authentication_attempt_id`、`event_code`、`safe_classification`、`occurred_at`だけを永続化する。認証状態はHTTP応答・brokerの一時状態としてだけ扱い、監査列・監査JSON・`safe_classification`へ保存しない。個人・管理session・外部identityを監査へ保存しない。 |
| broker | `codex login --device-auth`の起動・出力の安全な抽出、single-flight、完了検出、credential/Codex homeの永続化、app-server再利用確認 | verification URL、device user code、期限までの試行状態、credential、Codex home。credentialはbroker専用volumeのみ。 |
| Codex identity provider | Browser上でsubscription loginを完了する | provider側の認証状態。 |

access token、refresh token、OAuth authorization code、credential file、Codex home pathは、UI、Backend、DB、監査ログ、application/broker log、fixtureへ出してはならない。device user codeはtokenではないが短命な認証手段なので、画面メモリ以外へ保存しない。

`GET /admin/generation-availability`は別契約のread-only前段確認であり、認証操作の代替ではない。許可済み管理者は、本control-planeの状態・開始・取消・再認証に加え、可否を確認できる。Backendがbrokerへ送る可否queryも、credential、URL/code、詳細状態を返さず、CLI/app-server/providerや生成attemptを起動しない。

```mermaid
sequenceDiagram
  participant O as 許可済み管理者Browser
  participant U as 管理UI
  participant B as Backend
  participant R as execution broker
  participant P as Codex login provider
  participant V as broker専用永続volume

  O->>U: 認証開始を選択
  U->>B: POST device-authentication
  B->>B: 許可メールsessionとOrigin/CSRFを検査
  B->>R: device authorization開始
  R->>R: codex login --device-authを開始
  R-->>B: 試行ID、URL、device user code、期限
  B-->>U: 同じ短命値だけを返す
  U->>O: URLとcodeを画面メモリで表示
  O->>P: subscription loginを完了
  R->>R: CLI完了を検出
  R->>V: credentialとCodex homeを保存
  R->>R: CLI login再検証とapp-server内部readiness probe
  U->>B: GET authentication attempt状態
  B->>R: 状態照会
  R-->>B: readyまたはreauth required
  B-->>U: 安全な状態だけを返す
```

## 状態遷移

```mermaid
stateDiagram-v2
  [*] --> reauth_required
  reauth_required --> authenticating: 許可済み管理者が開始
  authenticating --> ready: CLI login再検証とapp-server内部readiness probeが成功
  authenticating --> expired: codeのTTL満了
  authenticating --> cancelled: 許可済み管理者が取消
  authenticating --> reauth_required: broker再作成またはCLI失敗
  expired --> reauth_required
  cancelled --> reauth_required
  ready --> reauth_required: subscription失効、logout、検証失敗
```

`authenticating`中は生成をfail-closedする。`ready`は、broker内の公式CLIによるlogin再検証と、同じCodex home・固定argv・実行権限を継承するapp-server内部readiness probeが両方成功した状態だけを指す。probeは単なる`app-server --stdio`の起動ではなく、stdio protocolの初期化と認証状態を引き継いだ安全なreadiness確認まで完了しなければならない。Backendがcredentialを検査したことを意味しない。いずれかの失敗・未実行・状態不明では`ready`に遷移せず、生成をfail-closedする。`ready`からの再認証は、credentialが失効・破棄されて`reauth_required`となった後にだけ開始できる。既存credentialを保持したまま置換する原子的な再認証は提供しない。

## Backend–broker control-plane契約

data-planeとは別に、brokerは[Backend–broker mTLS channel](backend-broker-mtls-channel.md)で定めるDocker内部TCP+mTLS上で、認証操作を`start`、`get_status`、`get_attempt`、`cancel`だけ受け付ける。`start`が実行するCLIの外部通信は、[DEC-FEAT-010](../decisions/DEC-FEAT-010.md)で承認された固定HTTPS CONNECT proxyだけを使う。brokerは直接egressやproxy迂回fallbackを持たず、proxyは`auth.openai.com:443`完全一致以外（IP literal、別host、別port、非CONNECT、非global DNS解決）を拒否する。proxy停止、DNS/TLS/CONNECT失敗、allowlist拒否はcredential・短命値・詳細を返さない`codex_authentication_unavailable`（503）へ写像する。`logout`は公式CLIでのlogout、broker専用volume内credentialの破棄、未認証状態の再検証をimplementation conformanceで合格するまで、Browser UI、HTTP route、Backend→broker operationのいずれにも提供しない。conformance用のlogoutはbroker隔離環境だけの非公開手順であり、BackendやBrowserから到達できない。合格後に公開operationを導入するには、別の設計更新と承認を要する。加えて、Backendだけが呼べる内部の監査reconcile操作で、未確認の終端試行ID・終端状態・終端時刻を取得し、監査確定後にacknowledgeする。試行IDはBackendがUUIDとして発行し、`start`入力へ渡す。brokerは衝突する未完了IDを拒否し、同一IDの再送は同じ試行として扱う（開始値を再発行しない）。BackendはBrowser境界で、`get_status`と`get_attempt`には許可メールによる有効な管理sessionだけを、`start`と`cancel`にはそれに加えてOrigin、CSRFを検査してから、不透明な試行IDと許可operationだけを渡す。credential、credential path、URL、device user code、CLI引数、CLI出力、Google管理session、CSRF tokenをbroker入力に含めない。brokerは開始時だけ受領した試行ID、verification URL、device user code、期限、poll間隔を返せる。以後の状態照会・取消は安全な状態と時刻だけを返す。

brokerは短命なURL/device user codeを試行中のメモリだけに置き、専用volumeへ書かない。broker再作成、取消、TTL満了、subscription失効、公式CLIのlogin再検証またはapp-server内部readiness probeの失敗、保存済みcredentialを検証できない場合は値を消去し、`reauth_required`へ遷移する。logoutは非公開conformance手順としてのみ同じ遷移を起こせる。Backendはbrokerから受け取った開始応答をHTTP 201の応答中だけでUIへ返し、以降のHTTP応答・監査・ログ・DBへ複製しない。opaqueな試行IDだけは、開始操作と終端状態を安全に相関し、reload後の取消と監査の一回性を実現するために保存できる。開始者を恒久的なアプリ内subjectまたは操作時sessionとして保存せず、Google `sub`、許可メール、外部account ID、本人照合結果も保存しない。

Backendは開始前に生成した試行IDと`started`監査をtransactionで確定し、書込みに失敗した場合はbrokerを呼ばず503にする。確定後にbrokerへ開始を要求し、応答不能時は同じ試行IDでbroker状態を照会して、開始済みなら取消を要求し、いずれの場合もBrowserへURL/codeを返さず503にする。brokerは試行終端時に、URL/codeを含まない終端eventを専用volumeの監査outboxへ保持する。BackendはUIのpollとは独立した内部reconcileでoutboxを定期照会し、終端eventをDBへtransactionで記録し、成功したものだけbrokerへacknowledgeする。`(authentication_attempt_id, event_code)`が既に存在する場合は同じ終端eventがcommit済みである成功として扱い、insertを繰り返さずacknowledgeだけを再試行する。DB書込み・acknowledgeに失敗したeventはoutboxに残して再試行する。broker再作成で未完了試行が中断された場合もoutboxへ`interrupted`を追加し、生成を`reauth_required`で停止する。監査書込みの一意制約によりBrowserのpoll、reload、複数の許可済み管理者による照会、reconcile再試行で重複記録しない。監査には個人・管理session・外部identity・本人照合結果を記録しない。brokerからBackendへのcallbackやcredentialを含む非同期通知は用いない。

隔離実機で、CLIがdevice authorization用のverification URLとdevice user codeを提示し、subscription完了後のlogin状態がbroker専用volumeを介して別containerへ再利用され、同volumeの`app-server --stdio`が起動継続することを確認した。これは、UI control-planeが開始時に返す短命値の取得と、brokerだけに認証状態を保持する方式の**実現可能性**である。CLI出力の固定文言、credentialのfile/path/形式、provider callbackは契約にせず、brokerは公式CLIの当該実行で得たURL/codeだけを開始201応答へ写像する。control-plane/data-plane channelは[Backend–broker mTLS channel](backend-broker-mtls-channel.md)のDocker内部TCP+mTLSを使い、実装受入で許可client限定を実証する。最小実生成、logout・失効・再作成時のfail-closedは未確認であり、開始済みの実現可能性smokeを再実行して代替してはならない。

## HTTP契約

全operationは同一originの`/admin/codex-authentication`配下、JSON、`Cache-Control: no-store`とする。GET/HEADの状態読取りはFEAT-001のread guardを適用し、有効な管理sessionだけを要求する。Origin/CSRFを要求せず、sessionのidle期限を延長しない。POST/DELETEの状態変更はmutation guardを適用し、有効な管理session、trusted Origin、CSRFを要求する。GET/HEADの未認証・許可メール外は401、POST/DELETEの許可メール外・Origin/CSRF不正は403とし、いずれもbrokerへ到達させない。operator roleまたは固定Google `sub` allowlistによる追加guardを設けない。旧`/admin/operator/codex-authentication`は未実装contractであるため互換routeを提供しない。

| operation | 用途 | 成功 | 主な失敗 |
| --- | --- | --- | --- |
| `GET /admin/codex-authentication` | 安全なready状態の確認 | 200 | 401、503 |
| `POST /admin/codex-authentication/device-authentications` | device authorization開始 | 201 | 401、403、409、503 |
| `GET /admin/codex-authentication/device-authentications/{id}` | 開始済み試行の状態照会 | 200 | 401、404、503 |
| `DELETE /admin/codex-authentication/device-authentications/{id}` | 未完了試行の取消 | 204 | 401、403、404、409、503 |

`GET /admin/generation-availability`はこのcontrol-plane route配下に置かない。認証済み管理者向けに`available`/`unavailable`だけを返す別のread-only data-plane前段確認であり、これを通じても認証状態・試行・短命値・詳細errorを取得できない。

### GET status response

```json
{
  "state": "ready",
  "changed_at": "2026-08-22T05:00:00Z",
  "can_start": false,
  "attempt_id": null
}
```

`state`は`ready`、`reauth_required`、`authenticating`、`unavailable`のいずれかである。`attempt_id`は`authenticating`のときだけ不透明なUUID、その他は`null`である。これはURL/codeやcredentialではなく、reload後に未完了試行を取消す安全な相関値である。`authenticating`であってもこのoperationはURL/codeを返さない。`unavailable`はbroker到達不能または安全に分類できない状態であり、詳細を返さない。

### POST start response

```json
{
  "id": "b923c4bd-e6c2-4edc-b547-57df4934e70f",
  "state": "authenticating",
  "verification_url": "https://example.invalid/device",
  "device_user_code": "ABCD-EFGH",
  "expires_at": "2026-08-22T05:10:00Z",
  "poll_after_seconds": 5
}
```

`verification_url`と`device_user_code`は、この201応答だけで返す。UIはURLをquery/pathへ入れず、`localStorage`、`sessionStorage`、cookie、analytics、clipboard自動コピーへ保存しない。外部認証ページを開く場合は新しいtop-level windowとし、管理sessionをproviderへ送らない。brokerが既に`authenticating`なら`409 codex_authentication_in_progress`、readyなら`409 codex_authentication_already_ready`、broker異常なら`503 codex_authentication_unavailable`を返す。

### GET attempt response

```json
{
  "id": "b923c4bd-e6c2-4edc-b547-57df4934e70f",
  "state": "completed",
  "changed_at": "2026-08-22T05:02:00Z"
}
```

`state`は`authenticating`、`completed`、`expired`、`cancelled`、`failed`、`interrupted`のいずれかである。URL/code、CLI出力、provider errorは返さない。UIは`completed`後にstatusを再取得し、`ready`であることを確認してから生成可能と表示する。

DELETEは`authenticating`だけを取消できる。brokerはCLIを停止し、短命値をメモリから消去し、`cancelled`へ遷移する。完了済み・期限切れ試行には`409 codex_authentication_not_cancellable`を返す。

`logout`の公開routeは存在しない。実装後conformanceが公式CLIによるlogout、broker専用volume内credentialの破棄、未認証状態の再検証、生成fail-closedをすべて確認するまでは、UI、HTTP API、Backend→broker control-planeに提供しない。この段階で外部から`POST /admin/codex-authentication/logout`へ到達してもrouteを登録しないため通常の404となり、brokerへ到達しない。conformance用の破棄は隔離broker内の非公開手順だけが実行し、credential、file/path、CLI出力をBackendへ返さない。合格後の公開routeのHTTP成功・失敗契約は、その時点の設計更新と承認で初めて定義する。

## 画面設計

許可メールによる認可を通過した管理者に、通常の生成画面とは別の「Codex subscription認証」画面を表示する。許可メール外または有効な管理sessionを持たない利用者にはナビゲーション、route、開始ボタンを出さず、HTTP guardが401または403を返してbrokerへ到達させない。

| 状態 | 表示と操作 |
| --- | --- |
| `ready` | 「生成可能」と最終状態時刻。logout・再認証の操作は表示しない。credentialの失効・破棄後に`reauth_required`となったときだけ開始操作を表示する。 |
| `reauth_required` / `unavailable` | 生成が停止中である安全な要約と開始ボタン。詳細CLI出力は表示しない。 |
| `authenticating` | verification URL、device user code、有効期限、取消、状態更新。reload後はURL/codeを再表示しないが、GET statusで得た試行IDにより取消と安全な状態更新を継続できる。 |
| `completed` / `failed` / `expired` / `cancelled` | URL/codeを消去し、安全な完了/失敗要約、状態再取得、新規開始。 |

開始・取消・状態変更は`aria-live`で通知し、開始後のfocusは認証案内へ移す。URL/codeは画面上でコピー可能にせず、表示中に限りDOMで可視化する。Browser storage・履歴・URL/query・analytics・APM・crash/error reporting・自動DOM記録へ渡さず、取消・完了・期限切れ・reload後のDOMから消去する。URLを開く操作は`noopener,noreferrer`を付けた新しいtop-level windowとし、providerへのreferrerを送らない。UI/E2Eは実値をfixtureや出力へ記録せず、開始応答以外とreload後のDOMに値が存在しないこと、観測用requestへ値を送らないことを検証する。smoke testではスクリーンショットを保存しない。

## 監査とデータ

監査には、不透明な認証試行ID、発生時刻、`started`/`completed`/`expired`/`cancelled`/`failed`/`interrupted`/`logout`/`reauth_required`のevent code、短い安全な分類だけを保存する。実行主体、Google `sub`、許可メール、管理session ID、外部ChatGPT/Codex account ID、本人照合結果、identity linkは保存しない。URL、device user code、credential、token、provider詳細、CLI出力は列・JSON・ログへ入れない。

監査用の物理schemaは[DB schema](database-schema.md)を正本とする。本Featureは監査recordを作成するが、個人単位の追跡、保持期間、削除operation・保持jobを持たない。保持・削除方針を追加する場合は、credentialや短命値を保存しない不変条件を変えず、別途L3の運用Decisionとする。

## テストと実装受入ゲート

- unit/HTTP/UIではbroker test doubleで、GET/HEADの有効管理sessionによる状態読取りとOrigin/CSRF非要求・idle期限非延長、POST/DELETEの許可済み管理者による状態変更とOrigin/CSRF不正の拒否、固定Google `sub` allowlistまたはoperator roleを要求しないこと、single-flight 409、URL/codeが201以外に現れないこと、TTL・取消・reload後非再表示、生成fail-closed、logout route/UI/control-planeが未提供であること、監査、ログ/DB/fixture非露出を確認する。
- container integrationでは、broker volumeをBackendから読めないこと、broker再作成後にcredential再利用をbroker内だけで検証すること、内部channelが外部公開されないことに加え、proxy host publishなし、broker direct egressなし、Backend/Frontend/Browser/PostgreSQLのproxy接続拒否、`auth.openai.com:443`完全一致CONNECT以外（IP literal、別host、別port、非CONNECT、非global DNS解決）の拒否を確認する。
- E2Eでは、許可済み管理者が開始応答だけでURL/codeを確認でき、許可メール外・未認証利用者には認証画面・route・control-plane responseが公開されず、reload後には短命値が再表示されないことを確認する。生成data-planeのPOST/GET/T4導線は同じE2Eで回帰させる。
- 実機smoke testは実装後の受入で、DEC-ARCH-005/DEC-FEAT-006/DEC-FEAT-010の実装検証条件を満たす。固定proxy経由の開始成功と、proxy停止、allowlist拒否、DNS/TLS/CONNECT失敗時の安全な503・直接egress fallbackなしを確認する。CLIの出力形式、credential保存形式、app-server callback、channel transportを推測してtest doubleや実装へ固定しない。

### 2026-08-22 隔離実機の確認結果

一時的なbroker containerで`codex login --device-auth`を開始し、Codex利用資格のあるChatGPT account/subscriptionでdevice authorizationを完了した。別のbroker containerへ同じbroker専用volumeだけをmountして`codex login status`が`Logged in using ChatGPT`となること、および`codex app-server --stdio`が起動を継続することを確認した。credential、credential file/path、token、authorization code、device user code、CLI詳細出力は記録しなかった。確認後、container、認証volume、検証用imageを削除した。

これはdevice authorizationとbroker内の認証状態再利用の実現可能性を示す証跡である。`app-server --stdio`の起動継続は、app-server経由の実生成requestがsubscription loginを再利用することまでは示さない。

| 区分 | 実機確認の状態 | 検証時点と残る確認 |
| --- | --- | --- |
| 実装前の実現可能性 | device authorizationの開始とsubscription完了を確認済み | control-plane実装後に安全なURL/code抽出、TTL、single-flight、非露出をtest doubleと隔離実機で受入確認する。 |
| 実装前の実現可能性 | broker専用volumeでのログイン状態再利用を`codex login status`で確認済み | volume所有権・Backend非読取をcontainer integrationで受入確認する。 |
| 実装受入 | app-serverは起動継続だけを確認 | broker内CLI login再検証と、同一認証状態を継承するapp-server内部readiness probeの両方が成功しない限り`ready`にしないこと、および最小生成requestが認証済み状態で完了し、安全な結果分類へ到達することを隔離実機で確認する。 |
| 実装受入 | logout・失効・broker再作成時のfail-closedは未確認 | 公式CLI logout、credential破棄、未認証再検証、各事象後の`reauth_required`と再認証成功までの生成拒否を確認する。logout UI/API/control-planeはこのconformance passまで未提供と確認する。 |
| 実装受入 | 内部channelの許可client限定は未確認 | Backendだけがdata-plane/control-planeへ到達・認証でき、外部および他containerが拒否されることを確認する。 |
| 実装受入 | 同時開始・TTL・短命値非露出は未確認 | 409、期限切れ、取消、Browser/Backend/DB/log/fixture非露出を確認する。 |

実装受入の未確認項目が全て合格するまで、実装完了・conformance passにはしない。
