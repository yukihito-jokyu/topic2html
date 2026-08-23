# DEC-ARCH-006 — Backend/broker内部channel、限定egress、相互認証、readinessとlogout

状態: **承認済み（L3、2026-08-22および2026-08-23改定）**

## 背景

`DEC-ARCH-004`および`DEC-ARCH-005`は、Backendとbrokerを別containerとし、内部channelを外部非公開・Backend限定・認証済みにする境界を承認済みとした。しかしtransportと相互認証をFeature Designまたは実装で選ぶ余地が残っている。これではdeploymentごとに許可clientの意味とsecretの所有境界が変わり、実装者がsecurity契約を決めてしまう。

また、`ready`が単なるprocess起動か、生成可能性を意味するのか、logoutをどの検証済み手順で提供するのかが一意でなければ、availabilityとfail-closedを安全に実装・検証できない。

## 採用候補

1. **Docker内部TCP + mTLS（推奨）**: Backendとbrokerを別container・専用内部networkに置き、相互TLSで両者を認証する。
2. Docker内部network隔離または送信元IP制限のみ: transportの盗聴・なりすまし、および誤接続を防げないため採用しない。
3. 共有bearer tokenのみ: tokenを双方で共有するため最小権限とrotationの境界を保てず、漏えい時にclientとserverの識別もできないため採用しない。
4. Docker socket共有を根拠にした許可client制限: Backendへcontainer操作権限を与え、broker隔離を無効化するため採用しない。

## 承認された判断（L3）

Docker内部network上のTCPをtransportとし、brokerをserver、Backendをclientとする相互TLS（mTLS）を必須にする。鍵・証明書・信頼CAは用途ごとに分離する。

- brokerはbroker専用のserver鍵・証明書と、**Backend client証明書だけを検証する信頼CA**だけをreadできる。
- BackendはBackend専用のclient鍵・証明書と、**broker server証明書だけを検証する信頼CA**だけをreadできる。
- Backendとbrokerは鍵、証明書、信頼CA、secret mountを共有しない。信頼CAは用途ごとに別に発行・管理し、client用CAをserver検証へ、server用CAをclient検証へ転用しない。
- Codex homeとsubscription credentialを置くbroker専用credential volumeは、TLS鍵・証明書・CAを置くdeployment secretと分離する。credential volumeはbroker以外にmountせず、TLS secretも各containerへ必要な読み取り対象だけをmountする。

broker portはDocker内部networkだけへ公開し、host publish、ingress、Frontend networkからの接続を禁止する。network隔離、送信元IP、共有token、Docker socket共有は補助統制になり得ても、許可clientを識別・認証する根拠にはしない。

device authorizationに必要な外部送信はbrokerの直接egressでなく、broker専用のCONNECT proxyを通す。brokerはBackend-broker内部networkに加え、brokerとproxyだけが参加する第二の`internal: true` networkへ参加する。proxyだけがこの第二networkと外部到達可能networkの両方へ参加する。Backend、Frontend、Browser、PostgreSQLは第二network・外部到達可能networkに参加せず、brokerは外部到達可能networkに参加しない。proxyは宛先を完全一致の`auth.openai.com`かつTCP 443に限定したCONNECTだけを許可し、IP literal、他port、他host、ワイルドカード・suffix一致、非CONNECT requestを拒否する。宛先DNS解決と外部接続はproxyだけが行い、proxy自身が解決した結果でもloopback、link-local、private、内部networkまたはその他の予約済み・非グローバル到達先への接続を拒否する。DNS再解決をallowlist迂回に使わせない。brokerは固定proxy endpointだけを使い、直接接続・fallback・利用者入力または環境設定によるproxy/宛先例外を設けない。proxy portをhost publishせず、Backend、Frontend、Browser、PostgreSQLによるproxy利用を拒否する。proxyは外部通信payloadを記録せず、拒否・接続失敗のログにもcredential、URL query、device user code、tokenを含めない。

Backendは接続時にbroker server証明書を検証し、brokerはclient証明書の検証に成功したBackendだけを受け入れる。mTLS失敗、証明書期限切れ・rotation不整合、接続不能、protocol不正は、data-planeでは生成拒否、availabilityでは`unavailable`、control-planeでは安全な失敗として扱う。ネットワーク隔離だけ、IP許可だけ、共有tokenだけ、またはDocker socket共有をBackend限定の根拠にしてはならない。

鍵と証明書は有効期限を持たせ、期限前に新旧の信頼関係を重ねて配備し、Backendとbrokerを順に再起動して切替える。新しい鍵・証明書・CAの読み込み、peer検証、broker readinessのいずれかが失敗した起動またはrotationでは、旧来の無検証接続へ降格せず、brokerを`unavailable`または`reauth_required`として生成を停止する。失敗した鍵素材・credential・証明書本文は応答・ログ・監査・fixtureに出さない。

`ready`とlogoutは`DEC-ARCH-005`の定義を採用する。すなわち`ready`はbroker内login再検証とapp-server readiness probeの双方が成功した状態であり、実生成成功とは区別する。logoutはbroker内で完結する公式に検証済みの破棄手順で、停止・破棄・未認証再検証・`reauth_required`遷移までを原子的な成功条件とする。未検証の間はlogoutを提供せず、`ready`からの再認証を許可しない。

## 承認記録

transportとmTLSの採用は、証明書発行・保管・rotation、network policy、障害時の生成停止という運用契約を固定するためL3とする。

2026-08-22、運用責任者は採用候補1の**Docker内部TCP + mTLS**を承認した。承認対象は、本Decisionに記載するBackendをclient、brokerをserverとする相互TLS、用途別CA・鍵・証明書の分離、credential volumeとTLS secretの分離、外部非公開、ならびに失敗時fail-closedの条件である。

2026-08-23、利用者は`DEC-FEAT-010`の選択肢Aを承認した。承認対象は、broker専用第二内部network、proxy専用外部到達可能network、brokerの直接egress禁止、固定proxy経由の`auth.openai.com:443`完全一致CONNECT allowlist、proxy/credentialの非公開・非露出である。`auth.openai.com:443`以外へのallowlist拡張またはallowlist規則の緩和には、別のL3承認を要する。

## 承認後の次ゲート

1. Feature Designは、このDecisionを前提に、data-plane/control-plane/read-only availabilityのbroker protocol、証明書識別子の設定契約、失敗写像、起動・rotation順序、隔離E2Eを詳細化する。credential値・path・証明書本文をHTTP契約、DB、ログ、fixtureに置かない。
2. 実装受入・conformanceでは、外部、host、ingress、Frontend network、無証明書client、誤ったclient/server CA、期限切れ証明書、rotation不整合を拒否し、正しいBackend clientだけを受け入れることを実証する。さらに、credential volumeとTLS secretが相互に混在・共有されず、BackendがCodex credentialを読めないことを確認する。
3. 実装受入・conformanceでは、device authorization開始が固定proxy経由で成功し、brokerの直接外部接続、他componentのproxy接続、proxyのhost publish、allowlist外host・IP literal・他port・非CONNECT request、およびDNS再解決・redirect・環境変数例外によるallowlist迂回を拒否することも実証する。proxy停止、allowlist不一致、DNS/TLS/CONNECT失敗は認証開始をcredential非露出の安全な503へ収束させ、brokerの直接egressへfallbackしないことを確認する。
4. 起動時、証明書rotation時、接続時のそれぞれで、鍵素材の読み込み・peer検証・readinessの失敗がfail-closedで生成停止になることを確認する。`ready`判定、logout成功と失敗、最小実生成、失効・再作成・状態検証不能時のfail-closedも確認する。
5. FEAT-002はこのDecisionを前提として、Feature Designの再整合、独立design review、implementation-readiness review、Task Breakdownを進める。実装開始は、別途定めるimplementation-readyの条件を満たすまで行わない。
