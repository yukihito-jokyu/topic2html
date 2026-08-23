# FEAT-002 詳細設計レビュー

レビュー日: 2026-08-22
レビュー担当: fresh independent Design Review Owner（Feature Design Owner・実装担当とは独立）

## 対象と方法

利用者が明示した「単一向け」と「macで検証する際の考慮」を起点に、承認済みの[DEC-FEAT-009](decisions/DEC-FEAT-009.md)を、上流の要件・Initial DesignのDecision・FEAT-002詳細設計から反証した。検証hostの事実はApple Silicon（`uname -m=arm64`）かつDocker contextがColimaである。Task、handoff、workflow state、コードは対象外であり変更していない。

確認対象は[要件](requirements.md)、[詳細設計](design.md)、[Docker配備とCodex認証](design/deployment-and-authentication.md)、[実行時設定](design/runtime-configuration.md)、[Backend–broker mTLS channel](design/backend-broker-mtls-channel.md)、[テスト戦略](design/test-strategy.md)、および[DEC-ARCH-005](../../design/decisions/DEC-ARCH-005.md)、[DEC-ARCH-006](../../design/decisions/DEC-ARCH-006.md)、[DEC-ARCH-008](../../design/decisions/DEC-ARCH-008.md)、[DEC-FEAT-007](decisions/DEC-FEAT-007.md)、[DEC-FEAT-008](decisions/DEC-FEAT-008.md)、[DEC-FEAT-009](decisions/DEC-FEAT-009.md)である。

## 反証結果

| 確認観点 | 反証結果 | 根拠 |
| --- | --- | --- |
| 単一targetの優先関係 | 適合。DEC-FEAT-009はDEC-FEAT-008の対象architecture、artifact/base digest、CI・conformance対象を置換すると明示する。よってDEC-FEAT-008に残るamd64値は履歴であり、現契約ではない。 | DEC-FEAT-009「DEC-FEAT-008との関係」、[設計索引](design/index.md) |
| 配布・CI・隔離conformance | 適合。対象は`linux/arm64`だけで、`linux/amd64`、Intel Mac、QEMU/emulation、Buildx multi-platform manifestは対象外である。 | DEC-FEAT-009「決定」、[テスト戦略](design/test-strategy.md) |
| Apple Silicon Macでのnative検証 | 適合。macOS hostだけを根拠にせず、host CPU、Docker Server architecture、短命な`linux/arm64` Linux containerのarchitectureがarm64/aarch64で一致することを開始条件にする。ColimaはmacOS binaryの混入先ではなく、native Linux VM runtimeである。 | DEC-FEAT-009「Apple Silicon Macでの検証契約」、[詳細設計](design.md) |
| 固定供給とfail-closed | 適合。arm64 musl artifact、SHA-256、Go/Alpine base digest、`--platform=linux/arm64`、取得・照合・version失敗時の停止が一つの契約になっている。amd64 fallbackはない。 | DEC-FEAT-007、DEC-FEAT-009、[実行時設定](design/runtime-configuration.md) |
| 上流設計との整合 | 適合。DEC-ARCH-005/006はbroker専用volume、別container、内部TCP+mTLS、外部非公開を定め、DEC-ARCH-008はGoogle管理者と外部Codex accountの本人照合・対応付けを禁止する。FEAT要件と詳細設計はこの境界を弱めず、Google管理認可をsubscription資格の代替にしていない。 | [要件](requirements.md)、DEC-ARCH-005/006/008、[詳細設計](design.md) |
| secret隔離 | 適合。credentialはbroker専用Docker volumeだけに置き、Mac host bind mount、build context、image layer、build logへ渡さない。mTLS素材はcredential volumeと別secretであり、Browser、Backend、DB、ログ、fixture、promptへのcredential・token・証明書本文・pathの露出を禁止する。 | DEC-FEAT-009、[Docker配備とCodex認証](design/deployment-and-authentication.md)、[実行時設定](design/runtime-configuration.md)、[Backend–broker mTLS channel](design/backend-broker-mtls-channel.md) |

## 判定

**判定: pass**

単一の`linux/arm64`配布と、Apple Silicon Mac上のColima Linux VMで行うnative検証は、承認済みDecision・要件・Initial Design・Feature設計で一貫している。`linux/amd64`、Intel Mac、emulation、multi-platform manifestを受入証跡に戻す経路は残っていない。

秘密情報についても、broker専用volume、用途別mTLS secret、host bind mount/build context/image layer/logへの非露出、Google管理者認可と外部identityの非対応付けが資料間で追跡できる。単一architectureへの変更によってcredential隔離またはmTLS境界が弱まる矛盾は確認されなかった。

## 次のゲート

設計レビューとしての差し戻しはない。実装準備性および実装後conformanceでは、DEC-FEAT-009のnative確認を実際の検証手順・受入証跡へ漏れなく反映できていることを別途確認する。

---

## DEC-FEAT-010 選択肢Aの再整合レビュー

レビュー日: 2026-08-23
レビュー担当: fresh independent Design Review Owner（Feature Design Owner・実装担当とは独立）

### 対象と正規ソース

利用者が2026-08-23に承認した[DEC-FEAT-010](decisions/DEC-FEAT-010.md)の選択肢Aについて、[CR-004](design-change-requests/CR-004.md)、更新済み[architecture](../../design/architecture.md)、[cross-cutting concerns](../../design/cross-cutting-concerns.md)、[technology constraints](../../design/technology-constraints.md)、[DEC-ARCH-006](../../design/decisions/DEC-ARCH-006.md)、およびFEAT-002の[詳細設計](design.md)と索引から到達する配備・実行時設定・mTLS channel・管理者認証・HTTP・adapter・DB・画面・テスト資料を反証的に照合した。Task、handoff、workflow state、実装は変更していない。

DEC-FEAT-010のL3承認は、broker専用第二内部network、proxyだけの外部到達可能network、broker direct egress禁止、`auth.openai.com:443`完全一致CONNECT、非公開・非露出に限定される。allowlistの追加・規則緩和は、承認済みではない。

### 契約トレーサビリティ

| 境界・契約 | 正規根拠 | 詳細設計での表現 | 判定 |
| --- | --- | --- | --- |
| topology | DEC-FEAT-010 選択肢A、DEC-ARCH-006 | brokerはBackend–broker内部networkとbroker/proxy専用の第二`internal: true` networkだけ、proxyだけが第二networkと外部到達可能networkへ参加する。Backend、Frontend、Browser、PostgreSQLとbrokerは外部到達可能networkへ参加しない。 | explicit |
| allowlist | DEC-FEAT-010、DEC-ARCH-006 | proxyは`auth.openai.com`かつTCP 443の完全一致CONNECTだけを受理する。 | explicit |
| 拒否規則 | DEC-FEAT-010、DEC-ARCH-006 | IP literal、別host、別port、suffix/wildcard、非CONNECT、非global DNS解決を拒否し、DNS解決・外部接続はproxyだけが行う。解決先が非globalなら拒否し、DNS再解決・redirectでの迂回を許可しない。 | explicit |
| direct/fallback禁止 | DEC-FEAT-010、DEC-ARCH-006 | brokerは固定proxy endpointだけを使い、利用者入力・環境例外・直接接続・proxy迂回fallbackを持たない。 | explicit |
| host・他component拒否 | DEC-FEAT-010、DEC-ARCH-006 | proxy/broker portはhost publishせず、他componentのproxy接続とbrokerへの到達を拒否する。Backend–brokerは従来どおりmTLSだけである。 | explicit |
| mTLS・credential隔離 | DEC-ARCH-006、cross-cutting concerns | proxyは内部mTLS channelを置換せず、用途別TLS secretとbroker専用credential volumeを分離し、Backendはcredentialをread/mountしない。 | explicit |
| 非露出 | DEC-FEAT-010、cross-cutting concerns、管理者認証 | proxy log、HTTP、DB、監査、fixture、Browserへpayload、credential、URL query、device user code、tokenを出さない。URL/codeは開始201応答と画面メモリだけに限定する。 | explicit |
| failure mapping | DEC-ARCH-006、管理者認証 | proxy停止、allowlist拒否、DNS/TLS/CONNECT失敗は、短命値・credential・詳細を返さない`codex_authentication_unavailable`（503）へ収束し、fallbackしない。 | explicit |
| allowlist変更管理 | DEC-FEAT-010、technology constraints | `auth.openai.com:443`以外の追加・変更、規則緩和は別L3承認を要する。 | explicit |
| 検証可能性 | DEC-FEAT-010、DEC-ARCH-006、テスト戦略 | 隔離conformanceでproxy経由の開始成功、direct egress・host publish・他component・許可外CONNECT・DNS/redirect/環境例外の拒否、停止・DNS/TLS/CONNECT失敗時の503とfallbackなしを実測する。 | explicit |

### 資料間整合と反証結果

- Initial Design、Feature Design、配備図、実行時設定、mTLS channel、control-plane、テスト戦略のいずれにも、brokerを外部到達可能networkへ直接参加させる記述、任意host/port、proxy以外の外部経路、host publish、proxy利用のfallbackは残っていない。
- DNSの検証をbrokerへ委ねず、proxyだけが解決・接続し、非global解決結果、再解決、redirectを拒否するため、名前allowlistだけを検査して別到達先へ接続する経路は設計上許可されていない。
- proxy追加はBackend–brokerのmTLS identity、plane別allowlist、credential volume/TLS secretの分離を緩めず、control-planeの503は安全な既存error codeへ限定される。短命値・credential・詳細な接続失敗をHTTP/ログ/監査へ複製する矛盾は確認されなかった。
- 実装前smokeは既存のdevice-auth実現可能性だけであり、proxyの強制・拒否規則を証明済みと扱っていない。実装後の隔離conformanceに正・負の観測項目が揃っているため、実装者へsecurity判断を委ねずに検証できる。

### 判定

**判定: pass**

DEC-FEAT-010選択肢AのL3承認範囲は、Initial DesignとFEAT-002詳細設計へ矛盾なく具体化されている。公開・運用契約に未承認の仮定は残らず、allowlistの拡張、proxy規則の緩和、broker direct egressを実装判断へ委ねていない。実装開始前の次ゲートはimplementation-readiness-reviewであり、proxy実装の実測conformanceは実装受入の必須条件である。
