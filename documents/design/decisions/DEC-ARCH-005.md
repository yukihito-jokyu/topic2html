# DEC-ARCH-005 — 許可済み管理者のsubscription認証control-planeとbroker永続境界

状態: **承認済み（L4、2026-08-22）**

> 外部accountをtopic2htmlが本人照合・対応付けしない境界は、承認済みのDEC-ARCH-008を正本とする。

## 課題

Docker配備では、broker専用volumeへ永続化するChatGPT subscriptionのCodex identityを使用するが、初回認証・失効後の再認証は無人である必要がない。既存の許可メールにより認可された管理者が管理UIから認証を開始できなければ、brokerを隔離したままsubscription loginを継続できない。一方、Google管理loginをCodex account/subscriptionの代替と扱ったり、管理WebやBrowserをcredentialの保有・中継経路にしたりすると、identityの混同とtokenの露出を招く。

## 判断

Backendとexecution brokerは別containerとする。brokerだけがread/writeできる専用永続volumeにCodex homeとsubscription credentialを保存し、Codex app-serverの子processを所有する。Codex生成は、device authorizationを完了したChatGPT subscriptionのCodex identityだけを使い、API keyへのfallbackを設けない。

許可メールにより認可された管理者は、管理UIを通じてbrokerの対話的subscription認証を開始、状態確認、取消、再認証できる。固定のGoogle OIDC `sub` allowlistは設けない。Google本人確認credential/sessionはtopic2html内の管理者認可だけに使い、Codex credentialへ転用しない。Google管理者認可はCodex accountまたはChatGPT subscriptionを付与・代替しない。外部device authorizationは、開始した管理者本人が利用するCodex利用可能なChatGPT/Codex accountで完了する。topic2htmlは外部accountを本人照合・対応付けしない。

管理UI→Backend→brokerはcredentialの受け渡しではなくcontrol-planeである。実機smoke testで公式にサポートされた方式を確認した後に限り、Backendは許可メールに基づく管理者認可を検査し、brokerへ認証操作と短命な試行IDだけを送る。brokerはdevice authorizationを開始し、UIへ返せるのは検証URL、device user code、有効期限、試行状態だけとする。OAuth authorization code、access token、refresh token、credential file、credential pathはBrowser、Backend、PostgreSQL、ログ、fixtureへ返さず、保存・中継もしない。

URLとdevice user codeは短命に認証完了を可能にする値である。表示中の画面メモリだけで扱い、reload後に値を復元・再表示しない。topic2htmlのBrowser storage・origin URL/query string、DB、application/broker log、analyticsには保存しない。運用者が遷移する外部認証providerのURLとBrowser一般の履歴はtopic2htmlの保存・制御対象外である。認証操作の監査は、不透明な認証試行ID、値を含まない操作種別、安全分類、時刻だけを記録する。実行主体、Google `sub`・許可メール、管理session、外部account識別子、本人照合結果は記録しない。

brokerは認証試行をsingle-flightとし、開始済みの間は新規開始を拒否する。期限切れ、取消、logout、subscription失効、broker再作成または認証状態の検証不能時は、credentialを露出せず`reauth_required`相当の状態へ遷移し、生成をfail-closedで停止する。

`ready`は、実装前smokeを通過した構成でのみ評価できる。その上で「同一broker・同一credential volumeについて、broker内で公式CLIのlogin状態を検証済みであり、同じ認証状態を引き継いだapp-serverが起動済みかつbrokerの内部readiness probeに成功している」場合だけに成立する。最小実生成の成功を意味せず、それは別の実装受入条件とする。probeの失敗、broker再起動、credentialの状態を再検証できない場合は、直ちに`ready`を取り消して`reauth_required`（broker自体が安全に応答できない場合は`unavailable`）とし、生成を受け付けない。

logoutは、broker内だけで実行する公式CLIのlogout操作、または公式に互換と確認できるbroker専用credential破棄手順を実装受入前に実証できた場合だけ提供する。成功条件は、app-server停止後に当該credentialを破棄し、broker内のlogin状態再検証が「未認証」と確認でき、`reauth_required`へ遷移して生成を停止することである。この手順を実証できない間はlogout endpoint・UIを有効化せず、`ready`からの再認証も開始しない。credential形式を推測して削除する代替は許可しない。

## DEC-ARCH-004との関係

DEC-ARCH-004のcontainer分離、brokerだけがcredentialを扱う原則を継承する。同Decisionの「管理Web、Frontend、BrowserはCodex認証を開始・中継しない」という記述だけを、このDecisionの許可済み管理者向けcontrol-planeへ置き換える。control-planeはcredentialの中継ではないため、資格情報非露出の原則は後退しない。

## 段階的な検証ゲート

検証は、broker実装なしに確認できる外部CLIの実現可能性と、broker実装を介して確認すべき運用上の安全性を分ける。後者を実装前smokeへ循環的に要求して安全条件を弱めない。いずれの検証もproduction credential、CI、fixture、通常ログから分離した環境で行い、credential形式・CLI出力・transport・Browser callbackを推測して代用しない。

### 実装前: subscription device-auth実現可能性smoke

次が確認できなければ、FEAT-002のbroker実装を開始しない。

1. broker相当の隔離container内で公式CLIがdevice authorizationを開始でき、URL、device user code、有効期限または同等の完了条件を安全に取得できること。
2. 許可済み管理者が開始した認証試行を、Codex利用可能なChatGPT/Codex accountのBrowserで完了した後、認証状態がbroker専用volumeにだけ永続化され、同じvolumeを使う`codex app-server`がlogin状態を再利用して起動できること。

このsmokeは外部CLIとcredential永続境界の実現可能性だけを示す。最小生成、管理UI、監査、失効時の停止、Backend/broker channelの認可を示すものではない。

### 実装後: 受入れ・conformanceゲート

FEAT-002のbroker実装と結合した隔離E2Eで次を確認できるまで、実装完了・production有効化にしない。

1. 許可済み管理者向けcontrol-planeが開始・状態確認・取消・再認証を提供し、短命値を画面表示中のメモリだけで扱うこと。許可メール外の利用者を拒否し、固定Google `sub` allowlistを要求しないこと。credential、OAuth authorization code、access token、refresh token、credential file/path、短命値、外部account識別子が禁止先または監査ログへ残らないこと。
2. subscription loginを再利用したbrokerが、許可された生成要求に対して最小の実生成を実行できること。
3. 同時開始、期限切れ、取消、logout、subscription失効、broker再作成、認証状態の検証不能を再現し、値を含まない監査、状態照合、`reauth_required`相当への遷移、生成のfail-closedが成立すること。
4. 承認済みの内部channel方式で、channelが外部公開されず、許可されたBackendだけがbrokerのdata-plane・control-planeへ到達・相互認証できること。

## 影響

- FEAT-001は許可メールに基づく管理者認可を、control-planeにも一貫して適用する詳細を定める。
- FEAT-002はbrokerのdata-planeとcontrol-plane、認証状態、監査、生成停止を詳細化する。
- 具体的なHTTP route、画面構成、broker protocol、volume driver、CLI出力のparse方式はFeature Designで決める。内部channelのtransport・相互認証・credential配備方式はFeature Designや実装へ委譲せず、`DEC-ARCH-006`のL3承認を実装開始条件とする。実装後の受入れ・conformance検証で安全条件を確認する。
