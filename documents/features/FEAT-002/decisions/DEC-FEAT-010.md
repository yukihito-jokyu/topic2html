# DEC-FEAT-010 — device authorization時のbroker限定egress

状態: **承認済み（L3、2026-08-23、選択肢A）**

## 課題と確認済み事実

`DEC-ARCH-006`は、BackendとbrokerをDocker内部network上のTCP+mTLSで接続し、broker portのhost publish、ingress、Frontend networkからの接続を禁止している。現行のconformance配備ではbrokerが`internal: true`のbroker networkだけに属し、当該networkのGatewayは空である。

その状態でbroker内の`codex login --device-auth`を実行すると、`https://auth.openai.com/api/accounts/deviceauth/usercode`への要求送信に失敗する。Backendの認証開始HTTP operationはこの失敗を安全な`codex_authentication_unavailable`（503）へ写像するため、管理UIからdevice authorizationを開始できない。

これはCLI、credential、mTLSの失敗を推測したものではない。brokerの外部送信経路がないことを直接の阻害要因として確認した結果である。

## 維持する不変条件

- Backendとbrokerのdata/control/availability planeは、既存のDocker内部TCP+mTLSだけを使う。
- broker、Backend、Frontend、Browserはhost publishされたproxy portを持たず、brokerは一般の外部networkへ直接参加しない。
- Codex credential、device user code、OAuth authorization code、access token、refresh token、Codex homeの内容をproxy設定、proxy log、Browser、Backend、fixtureへ出さない。
- device authorizationとapp-serverが必要とする外部通信以外を、brokerの新しい経路で許可しない。生成data-planeの任意の送信先拡大をこのDecisionで承認しない。

## 選択肢

### A. broker専用のCONNECT egress proxyを介して`auth.openai.com:443`だけを許可する（推奨）

- brokerは既存のBackend-broker内部networkに加え、brokerとproxyだけが参加する第二の`internal: true` networkへ参加する。Backend、Frontend、Browser、PostgreSQLはこの第二networkに参加しない。
- proxyは第二内部networkと、proxyだけが参加する外部到達可能networkへ参加する。brokerは外部到達可能networkに参加しない。
- proxyはCONNECTの宛先を完全一致の`auth.openai.com`かつTCP 443に限定し、IP literal、他port、他host、ワイルドカード・suffix一致、非CONNECT requestを拒否する。宛先DNS解決はproxyだけが行う。
- brokerは固定されたproxy endpointだけを使う。proxy設定の例外、直接接続のfallback、利用者入力によるproxy・宛先・credential指定を設けない。
- proxyは外部通信のpayloadを記録せず、拒否・接続失敗の運用ログもcredential、URL query、device user code、tokenを含めない。

### B. brokerを外部到達可能networkへ直接参加させる

device authorizationは回復し得るが、brokerが任意の外部宛先へ接続可能になり、`DEC-ARCH-006`の内部network隔離を弱める。採用しない。

### C. hostまたはDocker実装依存のfirewallでbrokerの直接egressを制限する

環境ごとのiptables、Docker Desktop/Colima VM、DNS解決・IP変更の運用を新たな信頼境界にする。現在の配備契約では一貫して検証・移植できないため、採用しない。

## 推奨と承認対象

選択肢Aを推奨する。device authorizationに必要な最小の外部経路をproxy一つへ閉じ、既存のBackend-broker mTLSおよびbrokerの外部非公開を保持できるためである。

これはnetwork topology、外部送信先、運用監査を変更するsecurity/operations契約である。利用者は2026-08-23に**選択肢AをL3承認**した。承認対象は以下に限定する。

1. broker専用の第二内部networkと、proxyだけの外部到達可能networkを追加すること。
2. proxyが`auth.openai.com:443`へのCONNECTだけを許可し、brokerの直接egressと他componentのproxy利用を拒否すること。
3. Brokerのdevice authorization開始を、proxy経由の成功まで許可すること。
4. 下記の隔離・allowlist・秘密非露出の実装受入を必須にすること。

## 承認後の影響と検証

Initial Design ownerは`DEC-ARCH-006`と配備境界を更新済みであり、Feature Design ownerはruntime、broker channel、authentication、test strategyをこのDecisionへ再整合する。その後に独立design review、implementation-readiness review、Task/Handoff再整合を行う。Task/HandoffはこのDecisionと再整合した設計の独立reviewがpassするまで実装可能として扱わない。

実装受入では、少なくとも次を実測する。

- brokerからのdevice authorization開始がproxy経由で成功し、Browserへは既存契約どおり開始時だけの短命なURL/codeだけが返る。
- brokerの直接外部接続、Backend/Frontend/Browser/PostgreSQLからproxyへの接続、proxyのhost publish、proxyを使う任意host・IP literal・任意port・非CONNECT requestが拒否される。
- proxy経由で`auth.openai.com:443`以外を要求しても拒否され、DNS再解決・redirect・環境変数の例外によってallowlistを迂回できない。
- brokerのmTLS channel、credential volumeのbroker限定mount、credential・短命値・tokenの非露出、既存のfail-closedを回帰させない。
- proxy停止、allowlist不一致、DNS/TLS/connect失敗時には認証開始が安全な503へ収束し、credentialを返さず、brokerの直接egressへfallbackしない。

## 実装前確認と変更管理

- 採用するproxy実装が、CLIの固定proxy設定でHTTPS CONNECTを利用でき、宛先完全一致allowlistと秘密非露出ログを満たすことは、実装前smokeで確認する。満たさない場合は実装を開始せず、別のL3 Decisionへ戻す。
- `auth.openai.com`以外の外部hostがCodex CLIのdevice authorizationに必須である証拠は未取得である。実測で必要になった場合、allowlistを黙って拡張せず別途L3承認を要する。
