# DEC-FEAT-006 — 許可済み管理者が管理UIから開始するChatGPT subscription認証

状態: **承認済み（L4、2026-08-22）**

## 判断

Codex生成は、device authorizationで確立したCodex利用資格のあるChatGPT account/subscriptionの現在のcredentialだけを使う。API keyへのfallbackは設けない。brokerはcredential一組だけを共有実行状態として扱い、無人の初回認証・再認証は要求しない。

許可メールにより認可されたすべての管理者が、通常の管理操作と同じ管理sessionで、管理UIからbrokerの対話的なsubscription認証を開始、状態確認、取消、再認証できる。状態確認のGET/HEADは有効な管理sessionだけを要求し、開始・取消・再認証などの状態変更だけがOrigin/CSRF guardを要求する。この認可はGoogleメールallowlistとsessionで完結し、固定Google OIDC `sub` allowlist、operator role、Google主体とCodex identityの対応付けを設けない。Google管理者認可はChatGPT subscriptionまたはCodex利用資格を付与・代替しないため、外部device authorizationはCodex利用資格のあるChatGPT account/subscriptionで完了する。

## 採用する境界

- Backendとbrokerは別containerのままとする。Codex homeとsubscription credentialはbroker専用の永続volumeだけに保存する。Backend、Frontend、Browser、PostgreSQL、ログ、fixture、生成promptにはaccess token、refresh token、credential file、credential pathを渡さない。
- 管理UIはBackendを介してbrokerの**control-plane**だけを呼ぶ。Backendは状態読取りでは許可済み管理sessionを、状態変更では許可済み管理sessionとOrigin/CSRFを検査し、brokerには認証操作の種類と短命な認証試行IDだけを渡す。BackendはCodex credentialを読まず、保存しない。
- brokerは`codex login --device-auth`によりdevice authorizationを開始し、CLI出力から検証URLと一回限りのdevice user codeを取得する。Browserへ返せるのは、この短命なURL、device user code、有効期限、試行状態だけである。OAuth authorization code、access token、refresh token、credential fileは返さない。
- device user codeはcredentialではないが、認証を完了できる短命な値である。URL、query string、Browser storage、analytics、DB、application log、broker logには保存しない。開始応答を表示中の画面メモリだけで保持し、reload後はコードを再表示せず状態だけを取得する。
- brokerが認証完了を検出し、credentialを自身の永続volumeへ保存した後、broker内の公式CLIによるlogin再検証と、将来のgeneration childと同一のCodex home・固定argv・実行権限を使うapp-server内部readiness probeの**両方**を成功させる。このprobeは単なるprocess起動ではなく、stdio protocolの初期化と認証状態を引き継いだ安全なreadiness確認を完了しなければならない。どちらか一方でも失敗・未実行・分類不能なら`ready`にせず`reauth_required`または`unavailable`とし、生成は`generation_unavailable`へfail-closedする。

## control-plane契約

詳細なHTTP、画面、broker状態、監査の契約は[管理者Codex認証](../design/admin-codex-authentication.md)を正本とする。正常な生成のPOST/GET契約、T4、候補・試行履歴の責務は変更しない。

## 競合・失効・運用規則

- brokerは同時に一つだけdevice authentication試行を許可する。開始済みなら新規開始を`409 codex_authentication_in_progress`として拒否する。
- URLとdevice user codeはbrokerメモリにだけ保持し、CLIまたはproviderが示す期限までに完了しなければ`expired`となる。期限切れ、取消、broker再作成、logout、subscription失効はcredential値を返さず`reauth_required`へ遷移する。
- broker再作成後は、専用volumeに保存済みcredentialをbroker内の公式CLIで再検証し、同一認証状態を継承するapp-server内部readiness probeも成功させる。単に`app-server --stdio`を起動できてもこの検証にはならない。どちらかを検証できなければ`reauth_required`とし、許可済み管理者が再認証を開始するまで生成を止める。
- 認証開始、完了、失敗、期限切れ、取消、logout、再認証要求は、credential・URL・device user code・外部詳細を含まない監査イベントとして記録する。監査には不透明な試行ID、event code、安全な分類、時刻だけを保存し、操作時session、恒久的なアプリ内主体、Google `sub`、許可メール、Google/Codex identity対応付け、外部account ID、本人照合結果を導入しない。

## 実装前の実現可能性確認と実装受入

実装前に確認すべきなのは、承認した認証方式がbroker隔離環境で成立するかである。broker/control-planeがまだ存在しない段階で、その実装自身が担うfail-closed、内部channel認証、single-flight、TTL、取消、短命値非露出までをエンドツーエンドで要求してはならない。後者は安全性を緩めるものではなく、実装Taskの受入条件およびimplementation conformanceで検証する。

### 2026-08-22 隔離実機の実現可能性証跡

隔離した一時broker containerで`codex login --device-auth`を開始し、Codex利用資格のあるChatGPT account/subscriptionで完了した後、同じbroker専用volumeだけを別broker containerへmountした。そこで`codex login status`がChatGPTログイン済みであること、および`codex app-server --stdio`が起動継続することを確認した。credential、token、authorization code、device user code、credential file/path、CLI詳細出力は記録せず、確認後にcontainer、volume、検証imageを削除した。

この証跡で確認できたのは、device authorizationを隔離brokerで開始でき、ログイン状態がbroker専用volumeを介して別broker containerへ再利用可能であることまでである。`app-server --stdio`の起動継続だけでは、subscriptionを使う実生成requestの成功、またはapp-serverが認証状態を必要時に検証することまでは証明しない。

この証跡により、device authorizationの開始・Codex利用資格のあるChatGPT account/subscriptionでの完了・broker専用volumeを介したログイン状態の再利用・app-server起動は、実装前の実現可能性確認として完了した。

次は実装Taskの受入およびimplementation conformanceで、実credentialをCI・fixture・通常ログへ残さない隔離環境において、(a) app-server経由の最小生成requestと安全な結果分類、(b) 公式CLIによる`codex logout`、broker専用volume内credentialの破棄、未認証状態の再検証、subscription失効、broker再作成での`reauth_required`とgeneration fail-closed、(c) Backend以外を拒否する内部channelの許可client限定、(d) 同時開始・TTL満了・取消・短命値非露出を確認する。logoutはこのconformanceがpassするまでBrowser UI、Backend HTTP API、Backend→broker control-plane operationとして提供しない。実装前の確認済み事実を再認証で繰り返すことは、この受入条件に含めない。

認可範囲、Codex credential境界、隔離境界、個人・session・外部identityを保存しない最小監査方式は承認済みである。[CR-003](../design-change-requests/CR-003.md)は解消済みであり、認証監査schema・migrationはこの最小方式に従う。個人単位の追跡、保持期間、削除operationは本Featureに含めない。

## 置換するDecisionと上流変更

DEC-FEAT-005の「管理WebアプリはCodex認証を開始・中継・保存しない」を置換する。一方、Google管理sessionをCodex credentialへ転用しないこと、管理UIがtokenを扱わないこと、broker専用volumeという隔離境界は強化して維持する。

このDecisionは、旧来の認証操作を特定管理者へ限定する前提を置換し、許可メールによる全管理者認可、管理session、読取りと状態変更を分けたOrigin/CSRF guardをBrowser境界に採用する。現行の正本はBR-017–020、REQ-031–034、DEC-ARCH-005であり、本Feature Designはそれらを直接編集しない。置換履歴は[CR-002](../design-change-requests/CR-002.md)に記録する。
