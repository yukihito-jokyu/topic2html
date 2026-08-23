# Backend–broker mTLS channel

## 状態と適用範囲

[DEC-ARCH-006](../../../design/decisions/DEC-ARCH-006.md)を具体化する。BackendをmTLS client、execution brokerをmTLS serverとし、Docker専用内部network上のTCPで、data-plane、許可済み管理者向けauthentication control-plane、read-only availability queryを提供する。三者は同じ相互認証境界を使うが、operation許可と入出力契約は混在させない。

これはbroker実装前のFeature Designである。2026-08-22のdevice authorization、broker専用volumeでのlogin再利用、`app-server --stdio`起動継続の確認は**認証経路の実現可能性**だけであり、このchannel、最小実生成、失効時fail-closedを確認済みにしない。

## network、identity、secretの境界

- broker listenerはDocker専用内部networkだけでlistenする。hostへのpublish、ingress登録、Frontendが接続できるnetworkへの参加、Browserからのroute・websocket・proxy公開を禁止する。
- Backendだけがbroker endpointを解決・接続する。BrokerはBackend client identityを検証し、Frontend、他container、host、匿名client、client証明書なし、別CAまたは期限切れ・名前不一致の証明書を接続・request処理前に拒否する。
- Backendはbroker server identityを検証する。server名不一致、信頼CA不一致、期限切れ、鍵不一致、TLS version/cipher policy不一致、handshakeまたはprotocol失敗では、certificate検証を省略して接続継続してはならない。
- client identityは`topic2html-backend`、server identityは`topic2html-broker`とする。証明書は対応するidentityをSANに持ち、接続設定はserver identityとの一致を必須にする。これらはHTTP host headerや利用者入力から導出しない。
- Backendはclient証明書・private keyとbroker server用信頼CAだけをreadできる。brokerはserver証明書・private keyとBackend client用信頼CAだけをreadできる。client/server用CAは別に発行し、鍵、証明書、CA bundle、secret mountを共有・転用しない。
- Codex home/subscription credentialのbroker専用RW volumeとTLS secretは別のdeployment secretである。Backendはcredential volumeをmount/readせず、brokerはBackendのclient keyをreadしない。credential、private key、証明書本文、CA本文、secret providerの応答をHTTP、DB、ログ、監査、fixture、promptへ出さない。

### device authorization専用egress

[DEC-FEAT-010](../decisions/DEC-FEAT-010.md)により、device authorizationの外部通信はこのmTLS channelとは別の専用HTTPS CONNECT proxyだけを通る。brokerはBackend–broker内部networkに加え、brokerとproxyだけが参加する第二の`internal: true` networkへ参加する。proxyだけが第二内部networkと外部到達可能networkへ参加し、broker、Backend、Frontend、Browser、PostgreSQLは外部到達可能networkへ参加しない。proxy portはhostへpublishせず、他componentはproxyへ接続できない。

brokerは固定されたproxy endpointだけを使い、直接egress、proxy endpoint・宛先・credentialを利用者入力または環境の例外で切り替える経路、直接接続へのfallbackを持たない。proxyはCONNECTだけを受理し、宛先を`auth.openai.com`かつTCP 443の完全一致に限定する。IP literal、別host、suffix/wildcard一致、別port、非CONNECT request、global DNSで解決できない名前を拒否し、宛先DNS解決はproxyだけが行う。TLS接続先はproxyのallowlistを変更せず、redirectによる宛先拡張も許可しない。proxy logにはpayload、credential、URL query、device user code、tokenを含めない。allowlistの追加・変更は別L3 Decisionを要する。

### 論理設定識別子

実装は次の論理設定を満たす。値の配置方式（environment参照、orchestrator secret参照、read-only mount等）と実ファイルpathはdeployment実装に委ねるが、利用者入力、HTTP request、Frontend build-time値から設定してはならない。

| owner | 識別子 | 用途 | 禁止 |
| --- | --- | --- | --- |
| Backend | `BROKER_ENDPOINT` | 内部network上のbroker TCP endpoint | host/外部URL、Browser指定、平文fallback |
| Backend | `BROKER_SERVER_IDENTITY` | 期待するbroker server identity | HTTP host header由来の上書き |
| Backend | `BACKEND_CLIENT_CERTIFICATE_REF` / `BACKEND_CLIENT_PRIVATE_KEY_REF` / `BROKER_SERVER_TRUST_CA_REF` | Backendが読むmTLS素材へのdeployment参照 | 値・pathのHTTP/ログ出力、broker credential参照 |
| broker | `BROKER_SERVER_CERTIFICATE_REF` / `BROKER_SERVER_PRIVATE_KEY_REF` / `BACKEND_CLIENT_TRUST_CA_REF` | brokerが読むmTLS素材へのdeployment参照 | 値・pathのHTTP/ログ出力、Backend client key参照 |

各`*_REF`は同一container内の必要な読み取り対象を解決するだけであり、secret本文を環境値、Broker API、DBへ複製する契約ではない。設定欠落、参照失敗、identity不一致、非内部endpointは起動失敗とし、未認証または平文の代替設定を探索しない。

## operationごとの認可と契約

全operationはmTLS成功後にのみ受理する。brokerのservice-level authorizationは、検証済み`topic2html-backend` client identityだけを許すこと、下記allowlist外のmethod/messageを拒否することにある。Google管理session、CSRF token、operator role、Browser request headerをbrokerへ転送して認可根拠にしてはならない。

BackendはBrowser境界で、GET/HEADのcontrol-plane状態読取りには許可メールに基づく有効な管理sessionだけを、開始・取消などの状態変更には同session、Origin、CSRFを検証してからbrokerへ接続する。未認証request・許可メール外の読取り、ならびに状態変更時のCSRF/Origin不正はbrokerに到達させない。brokerはBrowser利用者を識別する責務を持たず、相互認証済みBackendからの許可operationだけを扱う。

| plane | Backendがbrokerへ送れる入力 | brokerが返せる出力 | 明示的な禁止 |
| --- | --- | --- | --- |
| data-plane | 一attemptの完成済みpromptと必要最小のrequest相関値 | HTML本文、`generation_unavailable`、`shutdown_rejected` | 任意command/argv/cwd/env、credential/path、app-server JSON-RPC ID、provider/CLI error、HTML以外の内部event |
| control-plane | `start`、`get_status`、`get_attempt`、`cancel`、監査reconcile/acknowledgeに必要なopaque attempt ID。`get_status`/`get_attempt`は有効管理session、`start`/`cancel`は有効管理session・Origin・CSRFで認可済みのoperation | [管理者Codex認証](admin-codex-authentication.md)で定義した安全な状態、開始時だけのURL/code/期限、終端監査event | `logout`を含む任意CLI操作、credential/path、CLI引数・出力、OAuth code/token、任意outbox読出し、Backendからbrokerへのcallback指定 |
| availability | read-only queryだけ。利用者input、attempt ID、credential、認証操作を含めない | `available`または`unavailable`だけ | 状態reason、認証試行、URL/code、credential、CLI/app-server/provider起動、DB監査・generation request/attempt・process/registry entry作成 |

data-planeのpromptは[Codex app-server adapter](codex-app-server-adapter.md)の固定wireへだけ渡す。control-planeで短命値を返せるのは、許可メールによる管理者認可、Origin、CSRFを通過した開始をBackendが受理した最初のHTTP 201へ写像する場合だけである。availabilityは`ready`の詳細を公開・再検証せず、同一request中にdata/control operationへ昇格しない。

## 起動、rotation、failureの規則

1. deploymentはnetwork隔離と各containerの最小secret mountを先に確立する。
2. brokerはserver TLS素材とBackend client trust CAを読み、listener開始前に自身のidentity・期限・鍵一致を検証する。Backendはclient TLS素材とbroker server trust CAを読み、broker接続前に期待server identityを検証する。
3. 両者の検証が成功し、broker内の公式CLIによるlogin再検証と、将来のgeneration childと同一のCodex home・固定argv・実行権限を継承するapp-server内部readiness probeが**両方**成功したときだけbrokerは`ready`となる。probeはstdio protocolの初期化と認証状態を引き継いだ安全なreadiness確認を完了する。TLS handshakeまたは`app-server --stdio`の起動成功だけを`ready`または生成可能とみなさない。
4. 証明書・鍵・CAのrotationでは、新旧の**検証用信頼関係だけ**を期限前に重ねて配備し、Backendとbrokerを順に再起動して新しいpeer identityを相互に検証してから旧信頼関係を撤去する。private keyを共有・複製してrotationしてはならない。
5. 起動・rotation・再接続でsecret読込、identity検証、TLS handshake、protocol検証、broker readinessのいずれかが失敗した場合、平文・旧証明書のみ・server検証なし・client検証なしへ降格せず、brokerを`unavailable`または`reauth_required`として生成を停止する。

Backendはdata-plane failureを既存の安全分類へ写像し、未確認の実生成または接続retryを勝手に開始しない。control-planeは安全な503または既存の安全な状態だけを返し、TLS/証明書/provider詳細を返さない。availabilityはBackendが安全な応答を構成できる限り、到達不能、handshake失敗、応答不正、状態不明を200 `unavailable`へ写像する。session store障害またはBackend自身が安全な応答を構成できない場合だけ503とする。

## 実装受入とconformance

通常CIは決定的broker test doubleを使い、実certificate・subscription credentialをfixture/CIログへ置かない。実装後の隔離環境でのみ次を確認し、実装前実現可能性smokeと区別する。

- host、ingress、Frontend network、Browser、他containerがbroker portへ到達できず、`topic2html-backend`以外のclient証明書、証明書なし、期限切れ、別CA、server identity不一致がdata/control/availabilityの全てで拒否される。
- 正しいBackend/broker identityだけが各planeを呼べる。control-planeの未認証・許可メール外の読取り、ならびに状態変更時のCSRF/Origin不正はbrokerへ届かず、allowlist外operationと禁止入力/出力は拒否・非露出となる。
- credential volumeはbrokerだけがread/writeし、TLS secretも各containerが必要な素材だけをreadする。volume/secret本文・pathがBrowser、Backend、DB、ログ、監査、fixture、promptに現れない。
- 起動、期限切れ、片側だけのrotation、CA切替不整合、broker再作成、接続不能、protocol不正で生成がfail-closedし、availabilityが安全に`unavailable`へ写像される。復旧後は相互認証とbroker readinessを再確認してからだけ再開する。
- proxy停止、allowlist拒否、DNS、TLS、CONNECTの失敗時は、device authorization開始だけがcredential・詳細を返さない`codex_authentication_unavailable`（503）へ収束する。brokerは直接egressへfallbackせず、既存のdata/control/availability mTLS channelをproxyへ置換しない。
- 認証済み隔離brokerでapp-server経由の最小実生成を完了する。公式CLI logout、broker専用volume内credentialの破棄、未認証状態の再検証、subscription失効、broker再作成後は`reauth_required`と生成拒否を確認する。logout UI/API/control-planeはこのimplementation conformance passまで未提供であることも確認する。これはdevice authorization/login状態再利用/app-server起動継続の実装前smokeでは代替できない。

Task分割では、deployment/mTLS、broker protocol、Backend adapter/availability、許可済み管理者向けauthentication control-plane、隔離integration/E2Eを依存関係つきで分ける。各Taskの完了条件に、上記の該当する拒否・fail-closed検証と、秘密値を含まないログ/fixture確認を含める。implementation conformanceは、port非公開だけでなく、相互認証とplane別allowlistまでを実測して初めてpassとする。
