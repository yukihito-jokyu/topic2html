# 初期アーキテクチャ

信頼済みアプリケーション境界が認証、認可、コンテンツ状態、生成data-planeの統制、および許可済み管理者向けsubscription認証control-planeを所有する。Codex app-serverの実行、対話的なsubscription認証、Codex homeとcredentialは、信頼済みアプリとは別containerのexecution brokerだけが所有する。生成HTMLは別の非信頼表示境界で実行し、アプリの権限を共有しない。詳細なAPI、画面、スキーマはFeature Designへ委譲する。

リポジトリは`backend/`と`frontend/`をトップレベルで分離する。`backend/`にはGo/Ginによる信頼済みWebアプリ、`frontend/`にはNode.js/TypeScriptによる管理画面だけを置く。生成HTMLの隔離originは、この分割とは独立した配置境界であり、管理画面の配信元やファイル配置によって信頼済みアプリoriginと混同しない。

Backendは、次の4層を明示したClean Architectureを採用する。`cmd/`（composition）は依存を組み立ててServerを起動するだけの外側であり、4層の業務責務を持たない。

```text
backend/
  cmd/          composition root（依存の組み立て・起動）
  handler/      HTTP入力・出力のadapter
  usecase/      アプリケーションユースケースと外部port
  repository/   PostgreSQL・Google・execution broker・設定などの外部I/O adapter
  domain/       業務概念、不変条件、業務規則
```

- `handler`はGinのrouting、middleware、HTTP request/response変換、認証済み主体の受け渡しを担う。通常管理操作とsubscription認証control-plane操作のHTTP境界を分け、ユースケースだけを呼ぶ。SQL、外部SDK、環境変数、秘密値へ直接触れない。
- `usecase`はアプリケーション操作を表し、`domain`の規則を適用する。生成data-planeとsubscription認証control-planeを別操作として扱う。外部I/Oは自身が定義するport経由で要求し、Gin、PostgreSQL、Google、execution broker、環境変数には依存しない。
- `repository`は`usecase`のportを実装し、PostgreSQL、Google、execution brokerなどの外部詳細を閉じ込める。設定値は`cmd/`が読み取り・検証してconstructorから注入し、repository自身は環境変数を読まない。HTTP request/responseや業務フローの制御を持たない。Codex credentialとapp-serverのプロセス・認証はrepositoryにも置かず、brokerだけが扱う。
- `domain`は業務概念、不変条件、業務規則だけを持つ。ほかの3層、フレームワーク、HTTP、DB、外部provider、環境変数に依存しない。
- `cmd/`は設定を読み、repository実装、usecase、handlerを内側から外側へ接続する。業務規則、HTTP変換、外部通信の実装を置かない。

許可される依存は`handler → usecase → domain`、`repository → usecase/domain`、`cmd → handler/usecase/repository/domain`だけとする。`handler → repository`、`usecase → repository`、`domain → handler/usecase/repository/cmd`、およびrepositoryからhandlerへの依存は禁止する。HTTP request/response、SQL行、OAuth provider型、設定値を`domain`または`usecase`の公開モデルとして扱わない。

FrontendはBackendの内部パッケージやDBへ直接依存せず、同一originで公開されたHTTP契約だけを利用する。BackendはFrontendのビルド・画面実装へ依存しない。共通の業務規則を両者に複製しない。

Docker配備ではBackendとexecution brokerを別containerにする。brokerはCodex app-serverの子processと、brokerだけがread/writeできる専用永続volume上のCodex home・subscription credentialを所有する。Backendをclient、brokerをserverとするchannelは、Docker内部network上のTCPとmTLSを必須とする。brokerはBackend client証明書だけを検証する信頼CAと自身のserver鍵・証明書だけをreadし、Backendはbroker server証明書だけを検証する信頼CAと自身のclient鍵・証明書だけをreadする。client用とserver用の鍵・証明書・信頼CA・secret mountは共有せず、credential volumeとも分離する。broker portはhost・ingress・Frontend networkへ公開しない。mTLS、証明書期限、rotation、接続、protocolのいずれかが失敗した場合は、生成を停止しavailabilityを`unavailable`としてfail-closedにする。Backend、管理Web、Frontend、Browser、PostgreSQL、ログ、fixtureはcredential値・path・OAuth authorization code・access token・refresh tokenを受け取らない。Google管理login credential/sessionをCodex credentialへ転用しない。

device authorizationに必要な外部送信は、brokerの直接egressではなく、brokerと専用CONNECT proxyだけが参加する第二のDocker内部networkを経由する。proxyだけがこの内部networkと外部到達可能networkの両方に参加し、broker、Backend、Frontend、Browser、PostgreSQLは外部到達可能networkへ参加しない。proxyは`auth.openai.com`のTCP 443へのCONNECTだけを完全一致で許可し、IP literal、他host、他port、ワイルドカード・suffix一致、非CONNECT requestを拒否する。宛先DNS解決はproxyだけが行い、解決結果がloopback、link-local、private、内部networkまたはその他の予約済み・非グローバル到達先なら接続を拒否する。DNS再解決でこの拒否を迂回させない。brokerは固定proxy endpointのみを使う。proxy portのhost publishおよび他componentによるproxy利用、brokerの直接接続・fallback・利用者入力によるproxy/宛先例外を設けない。proxyはpayloadを記録せず、接続・拒否・失敗のログへcredential、URL query、device user code、tokenを含めない。このallowlistの変更または外部送信先の追加は、別のL3承認を要する。

許可済み管理者向けcontrol-planeでは、Backendが許可メールによる管理者認可を検査し、brokerに開始・状態確認・取消・再認証という認証操作と短命な試行IDだけを渡す。Google管理者認可はCodex accountまたはChatGPT subscriptionを付与・代替しない。外部device authorizationは開始管理者本人が利用するCodex利用可能なChatGPT/Codex accountで完了する。topic2htmlは外部accountを本人照合・対応付けしない。production control-planeを有効化するのは、実機smoke testで公式CLIのdevice authorization、broker専用volumeへの認証状態保存、app-serverによるlogin再利用を確認した後に限る。ただし、隔離したbroker相当container内で公式CLIのdevice authorizationを開始することは、そのsmokeの検証操作として許可する。URLとdevice user codeは認証完了を可能にする短命値であり、表示中の画面メモリだけに置く。reload後に値を再表示せず、topic2htmlのBrowser storage・origin URL/query string、DB、application/broker log、analyticsには保存しない。管理者が開く外部認証providerのURLおよびBrowser一般の履歴はtopic2htmlが保存・制御する対象外である。

CLI出力から安全な短命値を取得する方法、Codex homeの保存形式、app-serverによるlogin再利用は、実装前smokeで実現可能性を確認するまで未確定である。内部channelのtransport・相互認証は`DEC-ARCH-006`で承認済みのDocker内部network TCP/mTLSに固定する。`ready`の成立条件はDEC-ARCH-005を正本とし、実装前smokeの通過を前提とする。logoutは、broker内で完結する公式に検証済みの破棄・未認証再検証・`reauth_required`遷移を実証できるまで提供しない。URL/device user codeの画面メモリ限定、single-flight、TTL、監査、取消・失効・broker再作成時のfail-closed、最小生成、許可clientだけによるchannel到達は、broker実装なしにはE2Eで確認できないため、FEAT-002の受入れ・conformanceゲートで確認する。いずれかを推測したcredential形式・CLI出力・transport・Browser callbackで代用しない。

承認済み: DEC-ARCH-001（単一の信頼済みWebアプリとリレーショナル永続化）、DEC-ARCH-002（生成HTMLを別originで隔離表示）、DEC-ARCH-003（Gin、Frontend/Backend分割、Clean Architecture）、DEC-ARCH-005（Docker配備時のbrokerと許可済み管理者向けsubscription認証control-plane）、DEC-ARCH-006（Backend/broker内部channelのDocker内部TCP+mTLSおよび限定egress proxy）。
