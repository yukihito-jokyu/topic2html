# 技術制約

| 領域 | 状態 |
| --- | --- |
| 生成基盤 | 採用済み: Codex app-server |
| 本人確認 | 採用済み: Googleと許可メールアドレス |
| Backend Webランタイム・フレームワーク | 採用済み: Go 1.26.5、Gin v1.12.0 |
| Frontend | 採用済み: Node.js 24.18.0/npm 11、TypeScript、React、Vite |
| リポジトリ構造 | 採用済み: `backend/`と`frontend/`の分割、Backendの`handler`・`usecase`・`repository`・`domain`によるClean Architecture |
| 永続化ストア | 採用済み: PostgreSQL 18系、pgx/v5・pgxpool |
| 生成HTML隔離機構 | 方針採用済み: 別origin（具体方式は未決定） |
| 配備トポロジー | 採用済み: Docker配備ではBackendとexecution brokerを別containerとし、brokerだけがread/writeできる専用永続volumeにCodex homeと、開始管理者本人が利用するChatGPT/Codex accountのsubscription credentialを保存する。 |
| Codex credentialの供給・更新 | 採用済み: API key fallbackを持たず、許可済み管理者が管理UI経由でbrokerの対話的subscription認証を開始・状態確認・取消・再認証する。Google管理login credential/sessionを転用せず、topic2htmlは外部accountを本人照合・対応付けしない。実装前必須は公式CLIのdevice authorization、broker専用volumeへの認証状態保存、`app-server`のlogin再利用という実現可能性smoke。認証状態を再検証できない場合はfail-closedで生成を停止する。 |
| Backend/broker内部channel | **L3承認済み:** Docker内部network上のTCPとmTLSによる相互認証を必須とする。Backendはclient、brokerはserverとし、client用とserver用の鍵・証明書・信頼CA・secret mountを分離する。broker credential volumeとも分離し、broker portをhost・ingress・Frontend networkへ公開しない。mTLS、証明書期限・rotation、接続またはprotocolの失敗時は生成をfail-closedで停止する。 |
| brokerのdevice authorization egress | **L3承認済み（2026-08-23）:** broker専用の第二`internal: true` networkと、proxyだけが参加する外部到達可能networkを置く。brokerは外部networkへ直接参加せず、固定専用CONNECT proxyを通じた`auth.openai.com:443`の完全一致CONNECTだけを許可する。proxyは自身が解決した宛先でもloopback、link-local、private、内部networkその他の予約済み・非グローバル到達先を拒否する。proxyのhost publish、他componentのproxy利用、IP literal・他host・他port・非CONNECT request、直接egress・fallbackを禁止する。allowlistの追加・変更には別L3承認を要する。 |
| 実装基盤・運用検証 | 採用済み: DEC-ARCH-003（2026-08-15改定） |

## DEC-ARCH-003で採用した基盤

詳細は
[`DEC-ARCH-003`](decisions/DEC-ARCH-003.md) を正本とする。

- 信頼済みWebアプリは Go 1.26.5 と Gin v1.12.0、管理画面は Node.js/TypeScript のビルド成果物とする。
- ソース配置は`backend/`と`frontend/`へ分ける。Backendは`handler`・`usecase`・`repository`・`domain`を明示分割し、`cmd/`をcomposition rootに限定する。
- 関係データの正本は PostgreSQL とし、Goからは `pgx/v5` と `pgxpool` を使用する。
- Google本人確認は、サーバー側のOAuth 2.0 Authorization Code Flow と OpenID Connect の検証済みID Tokenに限る。
- Node依存はnpmと`package-lock.json`、Go依存（Ginを含む）はGo Modulesと`go.sum`で固定し、統一Taskから整形・静的検査・テストを実行する。
