# DEC-ARCH-004 — 生成HTML適合性Checkerの実行・信頼境界

状態: **承認済み（2026-08-26、L3）**

## 課題

FEAT-002は、HTML5 Parserが暗黙補修する構造エラーを含む生成結果を版にしない。`TD-FEAT-002-001`では、現行Go依存の`x/net/html`がParse errorを返さず、Nu HTML Checkerが必要なエラーを検出できることを確認した。一方、remote checkerへ生成HTMLを送ることはtrust boundaryに適合せず、self-hosted checkerはGo/Nodeだけだった実行・配備・更新境界を変更する。

## 判断基準

1. 生成HTMLをproject外の共有serviceへ送らない。
2. Checkerへ管理資格情報、session、秘密値、接続情報、管理データを渡さない。
3. HTMLのParse/conformance errorを決定論的に検出し、生成処理から安定した診断codeで扱える。
4. Checkerの障害と、生成結果のHTML不適合を区別する。
5. version、artifact、更新検証を固定し、開発・CI・配置環境で再現できる。
6. 生成HTMLがCheckerを介して内部networkへ到達する経路を作らない。

## 選択肢

### A. Nu HTML Checkerを制限されたself-hosted依存として追加する（推奨）

信頼済みBackendだけが利用できるlocal processまたは内部serviceとしてNu HTML Checkerを配置する。version、commit、artifact digestを固定し、生成HTML本文だけをsize制限後に渡す。Browser、公開閲覧、生成HTML隔離origin、外部networkから直接到達させない。Checkerからの外向きnetwork接続を許可せず、管理資格情報や秘密値を実行環境へ注入しない。

Goの`usecase`は安定したHTML検証portだけに依存し、Nuの起動、入出力、timeout、結果変換は`repository` adapterへ閉じ込める。Nuの生messageと型をdomain/usecase/HTTP公開modelへ出さない。

### B. `x/net/html`とFeature固有検査だけへ限定する

既存runtimeだけで完結するが、HTML5 Parse errorを観測できず、承認済みの厳格なHTML合格条件を満たさない。

### C. remote Nu serviceを利用する

Checker runtimeを自前配置しなくてよいが、生成HTMLをproject外へ送るためtrust boundaryに適合しない。

## 決定

**選択肢Aを採用する。** Nu HTML Checkerを、信頼済みBackendからだけ利用するself-hosted infrastructure dependencyとして追加する。共有remote checkerは使用しない。

基準artifactはNu HTML Checker `26.8.23`、commit `9b5b796`、`vnu.jar` SHA-256 `5d9cca4d2067a0124f1c8ba73c37c03952f87ebf869fa156aef11840f4647067`とする。JAR実行にはJava 17以上が必要であり、Technical DiscoveryではOpenJDK 25で動作を確認した。実装・CI・配置ではJARとJava runtimeを明示的に固定し、rollingな`latest`参照で起動しない。

## 横断contract

- Checkerは生成HTML適合性を判定するinfrastructure dependencyであり、新しい業務domainまたはデータOwnerではない。
- Checker入力は、Go側でUTF-8とsize上限を確認した生成HTML本文に限定する。prompt、修正指示、管理者情報、session、CSRF token、Secret、DB/LLM接続情報を渡さない。
- Checker process/serviceに外向きnetwork到達性を与えない。入力HTML内のURLを取得・実行させない。
- error-levelのHTML conformance violationはHTML不合格、warning/infoだけなら合格候補、Checker unavailable・timeout・crash・不正応答は検証不能として区別する。
- HTML不合格はREQ-009の自動再生成へ入れる。検証不能はLLM生成試行回数を消費させず、復旧可能なinfrastructure failureとして扱う。
- Checkerの生messageは内部診断に限定し、管理者には安全な要約だけを返す。生成HTML全文と生messageを通常ログへ出さない。
- production baselineは、loopbackだけを持つnetwork-none隔離namespaceの専用validator sidecarへ共有volume上のUnix domain socketだけで要求し、sidecarが要求単位Nu childへstdinで渡す。TCP/HTTP listener、一時HTML file、Backendへのcontainer runtime socketまたは`CAP_SYS_ADMIN`を使わない。
- validator sidecarはread-only root、全Linux capability削除、`no-new-privileges`、non-root、固定PID/CPU/memory、Secret非注入とする。UDS directoryとprocess用tmpfs以外を書込み可能にせず、永続化の正本を持たせない。
- Checker更新は新version・commit・artifact digestを固定し、`TD-FEAT-002-001`のfixture、失敗経路、配備対象OSで再検証してから行う。

## 影響

- FEAT-002はDEC-FEAT-005・006に従い、Nuの全error-level違反とFeature固有envelope違反を不合格にする。
- FEAT-005は合格済みHTMLも引き続き非信頼として別originへ隔離し、Nu合格を安全性保証として扱わない。
- `repository`層へNu adapter、`cmd`へ固定設定と依存組立てを追加できる。`handler`・`usecase`・`domain`へJava/Nuの具体型を持ち込まない。
- 通常CIは固定artifactとfixtureを使用し、remote checkerや実資格情報を利用しない。

## Feature Designで解決済みの事項と残るproduction gate

- Nu childのstdin/JSON、1 MiB、2並行、timeout/kill/wait能力は[TD-FEAT-002-005](../../technical-discovery/TD-FEAT-002-005/conclusion.md)で確認した。
- 同一Backend containerのlocal childがnetworkを継承する問題は[TD-FEAT-002-006](../../technical-discovery/TD-FEAT-002-006/conclusion.md)で反証した。production接続方式はnetworkなしvalidator sidecar + UDSとし、sidecar内で要求単位Nu childを起動する。
- HTML size上限は[DEC-FEAT-014](../../features/FEAT-002/decisions/DEC-FEAT-014.md)により1 MiBへ解決した。Go側で超過を拒否してからNuへ渡す。
- target hostingでnetwork-none相当、UDS共有volume、read-only/non-root/capability削除、固定image manifest、CPU/memory/PID、readiness/restartを再現できることはFEAT-002 Task化前のproduction gateとする。

## 見直し条件

- 安定releaseと十分なconformance evidenceを持つPure Go ParserがParse error APIを提供し、fixtureと配備probeを満たす場合。
- self-hosted Nuをnetwork隔離・resource制限付きで配置できないことが判明した場合。
- HTML合格条件をerror-level conformance全体から変更する製品Decisionが承認された場合。
