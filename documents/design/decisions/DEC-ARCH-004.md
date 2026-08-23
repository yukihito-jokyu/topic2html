# DEC-ARCH-004 — Docker配備におけるexecution brokerとCodex credentialの境界

状態: **一部置換済み（L4、2026-08-22）**

> Dockerのcontainer分離とBackendがcredentialを扱わない境界は維持する。旧「運用者所有identity」と、認証情報を外部からread-onlyで注入する前提は、開始管理者本人が外部device authorizationを完了するという利用者要件により置換した。外部accountをtopic2htmlが本人照合・対応付けしない境界は[`DEC-ARCH-008`](DEC-ARCH-008.md)を正本とする。

## 判断

Docker配備では、信頼済みWebアプリを構成するBackendとexecution brokerを別containerにする。生成用Codex identity、利用権限、課金およびcredential更新・失効対応は、認証を開始した許可済み管理者本人が利用するChatGPT/Codex accountを前提に運用する。topic2htmlは外部accountを本人照合・対応付けしない。brokerだけが専用永続volumeに保存したsubscription credential、Codex app-serverの認証状態と子processを所有する。

Backendは生成要求を統制するが、Codex credentialを読まず、credential値・path・認可code・refresh tokenを受け取らない。Backend/broker間はdeployment内部に限定し、外部公開しない認証済みchannelとする。network、filesystem、secret mountを最小権限にして、Backendがbroker credentialを読めず、brokerがBackendのDB、Google OAuth、CSRF、管理sessionの秘密を読めない状態を要求する。

Googleによる管理Webの本人確認credential/sessionをCodex credentialへ転用しない。管理Web、Frontend、Browser、PostgreSQL、ログ、fixtureはCodex credential、認可code、tokenを保持・中継しない。許可メールにより認可された管理者はcredentialを扱わないcontrol-planeを開始でき、外部device authorizationは本人が利用するChatGPT/Codex accountで完了する。control-planeの詳細はDEC-ARCH-005とDEC-ARCH-008が定める。

## CR-001への回答

CR-001で未決だったcontainer分離、credentialの所有境界、内部通信の保護方針はこのDecisionで解消した。旧DEC-FEAT-003のsame-host・別OS service account・private IPCという配置前提は、Docker container・broker専用永続volume・内部認証済みchannelへ置換する。許可済み管理者向けsubscription認証の詳細はDEC-ARCH-005へ委譲する。

## 実装前検証ゲート

以下が確認されるまで実装を開始しない。

1. brokerだけが、許可済み管理者本人が利用する外部ChatGPT/Codex accountの対話認証・更新を扱い、Codex app-serverが認証状態を再利用できる公式にサポートされた認証方式。
2. broker専用credential volumeがbrokerだけからread/writeで扱え、Backendや他containerから読めない配置。
3. broker再作成、credential rotation・失効、認証不能時にcredentialを露出せず、生成をfail closedで停止できる手順。
4. Backend/broker channelが外部公開されず、許可されたBackendだけが到達・認証できる具体transport。

これらの現在の検証条件はDEC-ARCH-005を正本とする。credential形式・保存場所、CLI出力、channel transport、Browser callbackを推測して実装しない。満たせない場合は設計へ戻す。
