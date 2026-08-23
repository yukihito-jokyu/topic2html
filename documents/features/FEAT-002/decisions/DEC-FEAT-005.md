# DEC-FEAT-005 — Docker配備時のCodex資格情報の責任主体と認証経路

状態: **置換済み（L4、2026-08-22。DEC-FEAT-006により置換）**

> 現行の認可・credential契約は[DEC-ARCH-005](../../../design/decisions/DEC-ARCH-005.md)、BR-017–020、REQ-031–034および[DEC-FEAT-006](DEC-FEAT-006.md)を正本とする。以下の運用者限定・identity所有に関する記述は置換前の履歴であり、現行の認可条件ではない。

## 課題

`DEC-FEAT-003`は同一host上の別OS service accountとprivate local IPCを前提に、Go Serverの秘密とCodex資格情報を分離した。しかしDocker配備では、Backendとbrokerを同一containerに置くか、別containerに置くか、container間のprivate通信をどう限定するかが未決である。また、Codex資格情報がChatGPT subscriptionに紐づく場合、コンテナ起動時にどの主体がその認証を行い、更新・失効・課金を誰が負担するかも未決である。

管理画面のGoogleログインはtopic2htmlの管理者認可であり、Codexの利用資格情報ではない。管理sessionをCodex資格情報として転用してはならない。

公式OpenAI資料で確認できたのは、Codex clientがChatGPT accountによるサインインを行うことと、Codex CLIの認証情報がlocalに保存され得ることまでである。Webアプリケーションがbroker containerへ安全に認証を委譲する公開プロトコル、app-serverがそのプロトコルを受けること、subscription資格情報をコンテナへ注入・更新する正式な方法は、この設計時点で確認できていない。未確認の資格情報形式・保存場所・callbackを実装前提にしない。

## 判断対象

1. 生成に使うCodex identity・課金主体を、サービス運用者が一つ所有するのか、管理者ごとに所有するのか。
2. Docker配備におけるBackendとbrokerの隔離単位、およびbrokerだけが資格情報を受け取る注入・永続化・失効手順。
3. ブラウザを用いる認証を採用する場合、認可応答を管理Webアプリへ渡すか、brokerが直接受けるか。管理session、DB、ログ、Browser storageへCodex credentialを残さない経路。

## 選択肢

### A. 運用者所有のCodex identityをbroker専用に配備する（推奨）

- 運用者が生成用のCodex identityと課金を所有する。管理者はtopic2htmlの管理操作だけを行い、各自のCodex accountを接続しない。
- Backendとbrokerを別containerにし、brokerだけが読み取り可能なsecret storeまたは専用永続credential volumeから、公式にサポートされた形式の資格情報を取得する。Backend、PostgreSQL、Frontend、Browserはその値を受け取らない。
- Backendからbrokerへの通信はdeployment内部に限定した認証済みchannelとし、公開portを持たせない。container分離でOS UIDの代わりとなるnetwork・filesystem・secret mountの最小権限を検証する。
- Webアプリは資格情報値、認可code、refresh tokenを受け取らず、「生成可能か」の安全な状態だけを管理者へ表示できる。

この案はDockerでの無人再起動、資格情報更新、失効時の停止を運用手順として固定できる。一方で、app-serverが利用できる運用者所有credentialの正式なプロビジョニング方式を、実装前に公式資料と隔離環境のsmoke testで確認する必要がある。

### B. 運用者がブラウザでbrokerのCodex認証を開始・完了する

- 管理WebアプリのGoogleログインとは別に、運用者だけが開始できるCodex認証導線を設ける。
- brokerが認可開始、callback、credential保存を自身の責務として所有する。管理Webアプリが使う場合も、認可code・tokenをBackend、DB、ログ、Browser storageへ渡さない一回限りの引渡し方式が必要である。
- broker credentialは専用永続volumeにだけ保存し、secret rotation・失効・broker再作成時の再認証を運用手順へ含める。

この案はsubscription由来の対話ログインを利用できる可能性があるが、公開されたapp-serverの認証・callback契約、containerからのcallback到達性、credential永続化・失効手順を確認できるまで採用できない。管理者向け画面からの通常操作として提供すると、運用者権限と管理者権限を混同するため、別の運用者認可設計が必要になる。

### C. 管理者ごとのCodex identityをWebアプリ経由で接続する

- 各管理者が自身のCodex subscriptionまたはAPI accountを認可し、生成ごとに対応する資格情報をbrokerが選ぶ。
- 管理者ごとの課金、利用上限、失効、退職・権限剥奪、監査、credential分離をtopic2htmlが扱う。

これは「事前登録済みGoogleメールアドレスの管理者だけ」という既存要件を、外部サービスのidentity・課金委任まで拡張する。誰が費用を負担し、どの管理者がどの生成を実行できるかという製品ルールを追加するため、現行スコープでは採用しない。

## 推奨と判断が必要な理由

**Aを推奨する。** Docker配備でBackendとbrokerを分け、Codex credentialをbrokerだけへ限定すれば、既存の「アプリ秘密とCodex credentialの双方向非露出」という目的を、OS service accountではなくcontainer・secret mount・内部通信の境界で維持できる。管理Webアプリを認証の中継点にしないため、Google管理sessionと外部生成資格情報の混同も避けられる。

ただし、どのCodex identityをサービスに使い、subscription認証を採るかAPI credentialを採るかは、技術的な好みではなく、責任主体・課金・運用権限を定めるL4判断である。Aを選ぶ場合も、正式にサポートされる資格情報の取得・更新方式を確認するまで実装を開始しない。

## 決定

利用者は選択肢A、**運用者所有のCodex identityをbroker専用に配備する**方針を決定した。

- 生成用Codex identity、subscriptionを含む利用権限、課金およびcredentialの更新・失効対応はサービス運用者が所有する。topic2htmlの管理者は、生成を要求できてもCodex identityを接続・選択・更新しない。
- Backendとexecution brokerは別containerとする。brokerだけが、運用者が管理するsecret storeまたは専用永続credential volumeから、公式にサポートされた形式のcredentialをread-onlyで受け取る。Backend、PostgreSQL、Frontend、Browserはcredential値・path・認可code・refresh tokenを受け取らない。
- Backendからbrokerへの通信は公開portを持たないdeployment内部の認証済みchannelに限定する。network、filesystem、secret mountの最小権限で、Backendがbrokerのcredentialを読めず、brokerがBackendのDB、Google OAuth、CSRF、管理sessionの秘密を読めないことを成立させる。
- 管理WebアプリはCodex認証を開始・中継・保存しない。管理者へはcredentialの値を含まない生成可否だけを表示できる。Browserを使う認証導線、Codex login route、callback、credential保存領域は本Decisionの対象外であり追加しない。

このうち「管理WebアプリはCodex認証を開始しない」という制約は、許可メールにより認可された全管理者が対話的なsubscription認証を管理UIから開始する方針へ変更したため、[DEC-FEAT-006](DEC-FEAT-006.md)で置換された。broker専用の共有credential保存、Backend・Browserへのtoken非露出、Backend/broker別containerの境界は引き続き有効である。

## 実装開始前の検証条件

このDecisionは責任主体と隔離境界を固定する。Codex app-serverのcredential形式・保存場所・更新方式、Dockerの具体的なsecret providerは固定しない。一方、内部channelのtransport、mTLS、secret分離、rotation、failure contractは後続の[DEC-ARCH-006](../../../design/decisions/DEC-ARCH-006.md)でDocker内部TCP+mTLSとして承認済みであり、[Backend–broker mTLS channel](../design/backend-broker-mtls-channel.md)を正本とする。実装前に次を確認する。

1. 運用者所有identityをbroker containerへ供給・更新できる、公式にサポートされたCodex/app-serverの認証方式があること。
2. 選択したdeploymentのsecret mountまたはcredential volumeをbrokerだけがread-onlyで読め、Backendと他containerが読めないこと。
3. broker再作成、credential rotation・失効、認証不能時に、資格情報を露出せず生成をfail closedで停止できること。
4. Backend/broker間の内部channelが外部公開されず、許可されたBackendだけから到達・認証できること。

上記を満たさない場合、credentialを推測した環境変数・ファイル形式・Browser callbackで代用せず、実装を停止して設計へ戻す。
