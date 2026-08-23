# FEAT-002 実行時設定

## 状態

[DEC-FEAT-006](../decisions/DEC-FEAT-006.md)および[DEC-ARCH-006](../../../design/decisions/DEC-ARCH-006.md)により、device authorizationで確立したCodex利用資格のあるChatGPT account/subscriptionのcurrent credential一組をbroker専用に配備し、Backendとbrokerを別containerにする。内部channelはDocker専用内部network上のTCP+mTLSであり、設定識別子、identity、secret所有、rotation、plane別入出力は[Backend–broker mTLS channel](backend-broker-mtls-channel.md)を正本とする。隔離実機ではdevice authorizationの開始とsubscription完了、broker専用volumeを跨ぐ`codex login status`、同volumeの`codex app-server --stdio`の起動継続を確認済みである。これは認証状態をbrokerへ隔離して再利用できるという実現可能性を示し、UI control-planeの安全性または生成成功を示すものではない。brokerを`ready`にするには、実装後にbroker内の公式CLI login再検証と、同じCodex home・固定argv・実行権限を使うapp-server内部readiness probeの両方を成功させる。単なるapp-server起動はreadinessではない。実生成、失効系、内部channelはbroker/control-plane実装後の受入で検証する。credential file/path/形式は契約化せず、推測によるfallbackやBrowserからのendpoint・credential・argv指定は提供しない。

## 決定後も維持する不変条件

- brokerだけがCodex credential、app-server実行可能ファイル、専用workdir、子processを所有する。Backendはcredential値・path・更新操作を読取り・指定しない。
- broker imageへCLIは[DEC-FEAT-007](../decisions/DEC-FEAT-007.md)に従い、固定versionの公式artifactを完全性検証して導入する。正確な固定値と`linux/arm64`単一build契約は[DEC-FEAT-009](../decisions/DEC-FEAT-009.md)でL3承認済みである。Apple Silicon MacではDocker Linux VMのnative `linux/arm64` runtimeを使い、emulationを受入証跡にしない。build時latest取得、起動時download、検証値なしのinstaller実行を採用してはならない。
- Backend、PostgreSQL、Frontend、Browser、ログ、fixture、promptにCodex credential・OAuth authorization code・access token・refresh tokenを出さない。短命なdevice user codeは開始201応答の画面メモリにだけ許容する。
- app-serverには最小filesystem権限、空の専用workdir、固定argv、`read-only` sandbox、approval拒否を適用する。アプリsource、DB data、Google OAuth secret、CSRF秘密値、管理session storeはbroker/app-serverに渡さない。
- brokerとBackendの境界はdeployment内部だけで到達可能にし、利用者指定のconnection、credential path、argv、cwd、環境値を受け取らない。
- device authorizationの外部通信は[DEC-FEAT-010](../decisions/DEC-FEAT-010.md)で承認された専用HTTPS CONNECT proxyだけを通す。brokerは固定proxy endpointだけを設定し、直接egress、proxy設定の例外、proxyを迂回するfallbackを持たない。proxyは`auth.openai.com:443`の完全一致CONNECTだけを許可し、IP literal、別host、別port、非CONNECT、非global DNS解決を拒否する。Backend、Frontend、Browser、PostgreSQLはproxyへ接続できず、proxy portはhostへpublishしない。allowlist拡張は別L3 Decisionを要する。
- credentialが欠落、失効、更新不能、またはbrokerが到達不能なら、生成は安全な失敗へ収束する。secretを再試行要求やBrowserへ戻すfallbackは設けない。

## 設計で固定する設定契約と実装受入

| 論理owner | 確定した責務 | 実装受入で実証する事項 |
| --- | --- | --- |
| Backend | 別containerのbrokerへ、Docker内部TCP+mTLSで生成入力を渡す。credential値・path・更新操作を読まない。 | 正しいBackend/broker identityだけがdata-plane/control-plane/availabilityを相互認証して到達でき、他container・Browserは拒否されること。 |
| execution broker | 専用containerでapp-server実行可能ファイル、専用workdir、子process、device authorization、Codex homeとcredentialを所有する。 | 開始時だけURL/code/期限を抽出し、その後は返さないこと。CLI login再検証と同一認証状態を継承するapp-server内部readiness probeの両方が成功した場合だけ`ready`にすること。同volumeで最小実生成を完了でき、logout・失効・再作成・状態検証不能では`reauth_required`へ遷移して生成をfail-closedすること。logout UI/API/control-planeはconformance passまで提供しない。 |
| device authorization egress proxy | broker専用の第二内部networkからだけHTTPS CONNECTを受け、proxyだけが外部到達可能networkへ参加する。 | host publishなし、他componentからの接続拒否、`auth.openai.com:443`完全一致以外（IP literal、別host、別port、非CONNECT、非global DNS解決）の拒否、payload・短命値・credential・tokenを含まないログ、brokerの直接egress/fallbackなしを確認する。 |
| deployment | brokerだけがread/writeできる専用永続volume、用途別TLS secret、Backend/brokerを別containerとして最小権限で隔離する。 | Backendがvolumeをmount/readできず、TLS素材も必要なcontainerだけがreadすること。broker再作成後にbroker内だけでlogin状態を検証し、失効・logout・再認証中に生成を許可しないこと。 |
| Browser/管理UI | credentialを保持・中継せず、Google管理sessionをCodex identityへ転用しない。許可メールにより認可された管理者がcontrol-planeから短命なdevice authorizationを開始する。 | GET/HEAD状態読取りは有効管理sessionだけで、開始・取消などの状態変更はOrigin/CSRFも通して行う。未認証・許可メール外の読取り、状態変更時のOrigin/CSRF不正のbroker非到達、201だけでのURL/code画面メモリ表示、TTL・single-flight・取消・reload/終端後の消去、禁止先（storage/URL/DB/log/fixture/telemetry）への非露出を確認すること。 |
| 生成可否確認 | 認証済み管理者へ`available`/`unavailable`だけを返す。authentication control-planeの詳細を公開せず、生成・認証を開始しない。 | Backend→brokerのread-only queryがcredential・詳細状態・reasonを返さず、CLI/app-server/identity provider・DB書込み・generation request/attemptを起動しないこと。 |

## 運用確認

通常のunit、repository、HTTP、UIテストは決定的なapp-server/broker test doubleを使い、実アカウント・認証情報をfixtureやCIログへ持ち込まない。専用環境smoke testは、container境界、秘密非露出、専用proxyを経由する公式CLIによるdevice authorization、broker専用volumeへの保存、app-server経由の最小生成、失効・logout・再作成時のfail-closed、内部通信制限、起動・安全な失敗変換を確認する。proxy停止、DNS/TLS/CONNECT失敗、allowlist不一致は、開始操作だけを安全な503へ写像し、直接egressへfallbackしないことを確認する。単に`app-server --stdio`が起動することは、最小生成または認証状態の利用を確認した証跡として扱わない。
