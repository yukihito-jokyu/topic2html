# Docker配備とCodex認証の設計境界

## 状態

**broker専用の隔離境界と管理UIからの認証開始経路は確定している。** [DEC-ARCH-005](../../../design/decisions/DEC-ARCH-005.md)および[DEC-FEAT-006](../decisions/DEC-FEAT-006.md)により、device authorizationで確立したCodex利用資格のあるChatGPT account/subscriptionのcurrent credentialをbroker専用に配備し、Backendとbrokerを別containerにする。許可メールにより認可されたすべての管理者が、管理UIからdevice authorizationを開始できる。隔離実機で認証方式の実現可能性を確認済みであり、生成・失効・内部channelなどbroker実装を必要とする検証は実装受入で行う。

brokerが実行するCodex CLIのimage供給方式は、credential配備とは別のL3判断として[DEC-FEAT-007](../decisions/DEC-FEAT-007.md)で承認済みである。固定versionの公式artifactを完全性検証して導入し、OS/CPU互換性と更新受入を確認する。正確なrelease、`linux/arm64` artifact/SHA-256、base image digest、Apple Silicon Macでのnative build検証は[DEC-FEAT-009](../decisions/DEC-FEAT-009.md)でL3承認済みである。latest取得や起動時downloadは導入しない。

## 確認済みの境界

- topic2htmlのGoogle管理ログインは、アプリ内の管理認可だけを扱う。Codex identity・subscription・API credentialを表さない。
- Browser、Frontend、Go Server、PostgreSQL、ログ、fixture、生成promptにCodex credentialを置かない。
- brokerだけがapp-serverを実行し、Backendは生成入力と安全な結果だけを渡す。任意のcredential path、argv、環境値はBackendから指定できない。
- Dockerを使う場合、containerはOS service accountとは異なる隔離単位である。既存のUNIX socket/ownershipだけをcontainer間隔離の根拠にしない。
- brokerが扱うのはdevice authorizationで確立したCodex利用資格のあるChatGPT account/subscriptionのcurrent credential一組だけである。許可メールにより認可されたすべての管理者が認証開始・状態確認・取消・再認証を行える。状態確認は有効な管理sessionだけを要求し、認証開始・取消・再認証は同sessionに加えてOrigin、CSRFを要求する。Google identityとCodex identityを対応付けず、管理者ごとのcredential選択も設けない。
- Backendとbrokerは別containerとし、brokerだけがread/writeできる専用永続volumeにCodex homeとsubscription credentialを保持する。Backendからbrokerへは、公開portを持たないdeployment内部の認証済みchannelだけで到達させる。
- device authorizationの外部通信は、brokerとproxyだけが参加する第二のDocker内部network上の専用HTTPS CONNECT proxyに固定する。proxyだけが外部到達可能networkへ参加し、brokerは直接egressを持たない。proxyはhostへpublishせず、Backend、Frontend、Browser、PostgreSQLからの接続を拒否する。CONNECT先は`auth.openai.com:443`の完全一致だけであり、IP literal、別host、別port、非CONNECT、非global DNS解決を拒否する。allowlist変更は別L3 Decisionを要する。

## 採用した配備・認証フロー

```mermaid
sequenceDiagram
  participant O as 許可済み管理者
  participant W as 管理Webアプリ
  participant B as Backend
  participant R as execution broker
  participant P as 専用CONNECT proxy
  participant C as Codex identity provider
  participant V as broker専用永続volume

  Note over O,V: 許可済み管理者が開始し、Codex利用資格のあるChatGPT account/subscriptionで完了する
  O->>W: 認証開始を選択
  W->>B: 管理session、Origin、CSRFを通過した開始要求
  B->>R: 短命な試行IDでdevice authorization開始
  R->>P: HTTPS CONNECT auth.openai.com:443
  P->>C: TLS接続
  R-->>B: URL、device user code、期限、状態
  B-->>W: 同じ短命値だけを返す
  O->>C: Browserでsubscription loginを完了
  R->>V: credentialとCodex homeをbrokerだけに保存
  R->>R: CLI login再検証とapp-server内部readiness probe
  W->>B: 認可済みの生成要求
  B->>R: 内部限定の生成入力
  R-->>B: HTMLまたは安全な失敗分類
  B-->>W: 候補metadataまたは安全な失敗
```

この図はCLI出力のparse方式、credential保存形式、app-server再利用を表さない。proxyはdevice authorization時だけの外部送信境界であり、Backend–brokerの内部channel transport、mTLS identity、secret分離、plane別契約を置換しない。詳細は[Backend–broker mTLS channel](backend-broker-mtls-channel.md)と[実行時設定](runtime-configuration.md)を正本とする。credentialの値、認可code、refresh tokenはWebアプリとBackendを経由させないという不変条件と、broker専用volumeだけがcredentialを保存する責任境界を示す。

## 管理Webアプリから開始するCodex認証

採用する。ただしWebアプリはcredentialの中継点ではない。管理UI→Backend→brokerは、状態確認には許可メールに基づく有効管理sessionだけを、device authorizationの開始には同sessionとOrigin/CSRFを確認するcontrol-planeであり、brokerだけがCLI、完了検出、Codex home、credentialを所有する。固定Google `sub` allowlist、operator role、Google主体とCodex identityの対応付けは設けない。Browserへ返すのは短命なverification URLとdevice user codeだけであり、OAuth authorization code、access token、refresh token、credential fileは返さない。詳細なHTTP/UI/状態/監査は[管理者Codex認証](admin-codex-authentication.md)を参照する。

## 検証の目的と次のゲート

実施済みの認証確認の目的は、Codex利用資格のあるChatGPT account/subscriptionで得た認証状態を、BackendやBrowserへ渡さずbroker専用volumeに閉じ込め、別のbroker containerのCodex CLI/app-server起動へ再利用できるかを確認することである。これは、採用した認証経路がDocker隔離環境で成立するかを判定するための実現可能性smokeであり、生成機能そのものの受入ではない。

| 区分 | 確認済みの事実 | この確認では証明しないこと | 次の必須ゲート |
| --- | --- | --- | --- |
| 実装前の実現可能性 | 隔離brokerでdevice authorizationを開始し、Codex利用資格のあるChatGPT account/subscriptionで完了できる。login状態はbroker専用volumeだけを介して別broker containerへ再利用され、`codex login status`と`codex app-server --stdio`の起動継続を確認した。 | 最小実生成、UIの短命値非露出、TTL/single-flight/取消、logout/失効/再作成時のfail-closed、Backend限定channel。 | 既に完了。確認済み事実を再認証で繰り返さない。 |
| 実装受入・conformance | なし。broker/control-plane/proxyの実装後に確認する。 | 実装前smokeだけで安全性または生成成功を推定しない。 | 隔離E2Eで、CLI login再検証と同一認証状態を継承するapp-server内部readiness probeの両方によるready判定、最小実生成、201限定の短命値と禁止先非露出、single-flight/TTL/取消、公式CLI logout・credential破棄・未認証再検証、失効/再作成/状態検証不能のfail-closed、mTLSで認証されたBackendだけのinternal channel到達、proxy host publishなし・broker直接egressなし・他componentのproxy接続拒否・`auth.openai.com:443`完全一致CONNECT以外の拒否、proxy停止/DNS/TLS/CONNECT失敗時の安全な503とfallbackなしをすべて合格させる。logout UI/API/control-planeはこのconformance passまで提供しない。 |

## 参照資料

- [実行時設定](runtime-configuration.md): containerごとの設定・secret所有・受入検証。
- [Codex app-server adapter](codex-app-server-adapter.md): brokerのdata-plane、control-plane、credential非露出、app-server起動契約。
- [テスト戦略](test-strategy.md): credentialsを使わないCIと、専用環境での実装受入smoke test。
- [管理者Codex認証](admin-codex-authentication.md): UI control-plane、single-flight、TTL、監査、実装受入の実機検証。
- `DEC-FEAT-003`: Docker配備で置換された旧same-host設計として明記する。
