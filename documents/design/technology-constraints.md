# 技術制約

| 領域 | 状態 |
| --- | --- |
| 生成基盤 | 採用済み: 外部LiteLLMサービス。topic2htmlはOpenAI互換HTTP、安定alias、service発行client credentialだけを利用する。LiteLLM runtime、GLM model・provider endpoint・routing、provider credential、内部retryは外部サービスの責務とする。 |
| 本人確認 | 採用済み: Googleと許可メールアドレス |
| Backend Webランタイム・フレームワーク | 採用済み: Go 1.26.5、Gin v1.12.0 |
| Frontend | 採用済み: Node.js 24.18.0/npm 11、TypeScript、React、Vite |
| リポジトリ構造 | 採用済み: `backend/`と`frontend/`の分割、Backendの`handler`・`usecase`・`repository`・`domain`によるClean Architecture |
| 永続化ストア | 採用済み: PostgreSQL 18系、pgx/v5・pgxpool |
| HTML適合性検証 | 採用済み: self-hosted Nu HTML Checker（DEC-ARCH-004） |
| 生成HTML隔離機構 | 方針採用済み: 別origin（具体方式は未決定） |
| 配備トポロジー | 未決定 |
| 実装基盤・運用検証 | 採用済み: DEC-ARCH-003（2026-08-15改定） |

## DEC-ARCH-005で採用したLLM生成基盤

詳細は[`DEC-ARCH-005`](decisions/DEC-ARCH-005.md)を正本とする。

- Goと製品契約は外部LiteLLMサービスの安定aliasだけを使う。実model・endpoint・routing・runtime version・configは外部サービスが所有し、topic2htmlの配備artifactやTaskへ含めない。
- topic2htmlはZ.AI endpointやZ.AI API keyを直接扱わず、外部LiteLLMサービスが公開する契約だけを使用する。
- client requestでは`thinking`、structured output、tool callingを使用せず、通常textとして完全HTML文書を取得する。
- topic2htmlは同一業務試行を自動再送しない。外部LiteLLM内部のprovider retry数・route・費用制御をtopic2htmlのTaskやproduction gateにしない。
- 外部LiteLLMのtest doubleで通常応答、stream、cancel、認証、`max_tokens: 64000`、usage、error秘匿を検証する。実service smokeは外部契約の疎通と完全HTML取得だけを対象にする。

## DEC-ARCH-003で採用した基盤

詳細は
[`DEC-ARCH-003`](decisions/DEC-ARCH-003.md) を正本とする。

- 信頼済みWebアプリは Go 1.26.5 と Gin v1.12.0、管理画面は Node.js/TypeScript のビルド成果物とする。
- ソース配置は`backend/`と`frontend/`へ分ける。Backendは`handler`・`usecase`・`repository`・`domain`を明示分割し、`cmd/`をcomposition rootに限定する。
- 関係データの正本は PostgreSQL とし、Goからは `pgx/v5` と `pgxpool` を使用する。
- Google本人確認は、サーバー側のOAuth 2.0 Authorization Code Flow と OpenID Connect の検証済みID Tokenに限る。
- Node依存はnpmと`package-lock.json`、Go依存（Ginを含む）はGo Modulesと`go.sum`で固定し、統一Taskから整形・静的検査・テストを実行する。

## DEC-ARCH-004で採用したHTML適合性検証

詳細は[`DEC-ARCH-004`](decisions/DEC-ARCH-004.md)を正本とする。

- Nu HTML Checkerを信頼済みBackend限定のself-hosted依存として使用し、共有remote checkerへ生成HTMLを送らない。
- 基準artifactは`26.8.23`、commit `9b5b796`、固定した`vnu.jar` digestとする。Java runtimeとvalidator sidecar imageもarchitecture別manifest digestで固定する。
- 初期リリースはnetworkなしvalidator sidecarへUnix domain socketで接続し、sidecar内で要求単位local childをstdin/JSON、`-Xmx256m`、5秒hard timeoutで実行する。TCP/HTTP listenerと一時HTML fileを使わず、生成HTMLはGo側で1 MiB以下へ制限してから渡す。
- Checkerへ秘密値や管理情報を渡さず、外向きnetwork接続を許可しない。sidecarはread-only、全capability削除、non-rootとし、Backendへcontainer runtime socketを渡さない。
- Checker更新時は固定version・digestを変更し、HTML fixtureと対象OSの検証を再実行する。
