# TD-FEAT-002-002 — Codex app-server接続・実行契約

## Question

Go BackendがCodex app-serverのversionとprotocol schemaを固定し、Browser・生成HTMLへ認証情報を渡さずに、生成turnの開始、進行監視、完了結果の取得、中断、process障害からの回復を実装できるか。

## 対象条件

- Probe対象: local `codex-cli 0.145.0`のapp-server。
- Backend runtime: Go 1.26系。
- 信頼境界: app-server process、OpenAI認証情報、network接続はServer環境だけに置く。
- 通常CI: 実OpenAI account、API key、ChatGPT login、外部networkを使用しない。
- 製品制約: 初期リリースの生成基盤はCodex app-serverに固定する。

## Acceptance

1. version固定されたschemaから、初期化、生成開始、進行通知、正常完了、失敗、中断に必要なmethodと型を特定できる。
2. stdout上のprotocol messageとstderr上の運用出力を分離できる。
3. Go Backendが定義するportへ、Codex固有のmethod/typeを漏らさず写像できる。
4. app-serverの認証情報、account情報、内部thread/turn情報をBrowser、生成HTML、公開API、通常ログへ出さない。
5. process切断、timeout、再起動、遅延通知を生成状態へ安全に写像できる根拠がある。
6. 実accountを使わないschema/handshake testと、専用環境だけで行う認証済みsmoke testを分離できる。
7. 採用versionとtransportがproduction workloadで公式にsupportされるかを確認できる。

## Rejection criteria

- protocol schemaまたはCLI versionを固定できない。
- 生成の完了・失敗・中断を区別できない。
- BrowserへCodex認証情報またはapp-server control endpointを公開する必要がある。
- 通常CIで実account・実資格情報・外部networkが必須になる。
- process障害時に、同一turnの結果採用を一意に決められない。
- OpenAIがapp-server commandまたは採用transportをproduction workloadではunsupportedとしている。
