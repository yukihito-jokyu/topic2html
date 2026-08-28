# 解説HTML生成 — API・Clean Architectureシーケンス・処理フロー設計

## 目的と正本

管理画面、信頼済みBackend、外部HTML生成サービス、HTML仕様検証サービス、コンテンツ・版管理を混同せず、処理がClean Architectureの各層をどう通るかを示す。本資料は境界間のsequence diagramと主要分岐のflowchartをMermaidで所有する。

| 契約 | 正本 |
| --- | --- |
| 初回生成受付、修正生成受付、照会、中断、worker処理、検証、版登録、回復 | [操作契約](operations.md) |
| 生成処理、業務試行、検証中HTML、期限付き処理所有権、transaction | [状態・永続化契約](state-and-persistence.md) |
| 公開HTTP request / response | [HTTP契約](http-contract.md) |
| 外部HTML生成、HTML仕様検証、コンテンツ・版管理とのPort | [外部・内部境界契約](external-contracts.md) |
| 画面状態と画面間動線 | [画面設計仕様](screen-specification.md) |
| 外部失敗、形式不合格、回復結果の分類 | [結果分類matrix](outcome-matrix.md) |

## 図で使う層

| 表示する境界 | 責務 | 許可する移動・依存 |
| --- | --- | --- |
| 外部利用者・Frontend | 管理者操作と画面状態。Backend内部やDBを知らない。 | 同一originの公開HTTPだけを呼ぶ。 |
| `cmd` composition root | 設定済み依存の組立て、workerの起動・停止。 | worker usecaseを起動するが、業務判断を行わない。 |
| `handler`層 | HTTP入力・出力、routing、認証済み主体の受渡し。 | `usecase`だけを呼ぶ。 |
| `usecase`層 | アプリケーション操作の順序、transaction境界、外部Port。 | `domain`の規則を使い、自身が所有するPort経由で外部I/Oを要求する。 |
| `domain`層 | 生成状態、最大試行数、入力、競合、失敗分類などの業務規則。 | 他層、HTTP、SQL、外部サービス固有型に依存しない。 |
| `repository`層 | usecase所有Portの実装、SQL、外部HTTP、Unix domain socket。 | `usecase` / `domain`側の抽象へ依存し、外部I/Oの詳細を閉じ込める。 |
| 外部I/O | PostgreSQL、外部HTML生成サービス、HTML仕様検証sidecar。 | repository adapterからだけ到達する。 |

図の実線は実行時のrequest・response移動を示す。実行時には`usecase`からPort経由で`repository`実装が呼ばれるが、ソース依存は逆向きであり、`repository`実装が`usecase`所有Portへ適合する。`handler`から`repository`へ直接移動しない。

## 画面と公開HTTP API

| 画面 | 画面が所有する操作 | 利用する公開HTTP API | 追跡先 |
| --- | --- | --- | --- |
| 生成処理詳細画面 | 状態確認、中断、結果引渡し、再実行への遷移 | `GET /admin/api/generations/{id}`、`POST /admin/api/generations/{id}/cancel` | 生成履歴・詳細照会（OP-GEN-003）、生成中断（OP-GEN-004） |
| 生成履歴画面 | 一覧、コンテンツ絞込み、次ページ、詳細遷移 | `GET /admin/api/generations` | 生成履歴・詳細照会（OP-GEN-003） |
| 新規生成画面 | トピック・任意指示の入力、生成開始、詳細遷移 | `POST /admin/api/generations` | 初回生成受付（OP-GEN-001） |
| 修正生成画面 | 修正元表示、修正指示入力、生成開始、詳細遷移 | `GET /admin/api/contents/{content_id}/versions/{version_id}/generation-source`、`POST /admin/api/contents/{content_id}/versions/{version_id}/generations` | 修正生成受付（OP-GEN-002）、修正元照会（OP-GEN-003） |

画面間の移動はBackend処理フローではないため、[画面設計仕様のstate diagram](screen-specification.md#画面間の動線)で分離して示す。

## 外部・内部Port

| 意味名 | 種類 | 呼出元 | 契約 |
| --- | --- | --- | --- |
| 外部HTML生成Port | OpenAI互換HTTPを隠すusecase所有Port | HTML生成worker usecase | 外部LiteLLM serviceのstream、期限、出力上限、安定失敗分類。サービス配備・model routing・provider retryは外部責務 |
| HTML仕様検証Port | Unix domain socket通信を隠すusecase所有Port | HTML検証usecase | request/response frame、接続相手、size、status、timeout、child lifecycle |
| コンテンツ・版読取Port | Server内部の型付きPort | 修正受付・HTML生成worker usecase | 修正元の識別情報とHTML本文の分離、所属、永続失敗と一時失敗の分類 |
| コンテンツ・版登録・照合Port | Server内部の型付きPortと共同transaction | 版登録・回復usecase | 生成処理IDによる冪等性、コンテンツ・版の原子登録、transaction結果不明時の照合 |

## 永続化用語

| 図の表示名 | schema上の名前 | 意味 |
| --- | --- | --- |
| 生成処理 | `generation_jobs` | 不変入力、現在状態、次回処理時刻、結果を保持する。 |
| 業務試行 | `generation_attempts` | 最大4回の外部HTML生成結果と消費有無を保持する。 |
| 検証中HTML | `generation_candidates` | 外部応答のうち前段検査を通過し、仕様検証・版登録を待つ一時データ。生成処理ごとに最大1件。 |
| 期限付き処理所有権 | `lease_owner` / `lease_expires_at` | 一定時間だけ一つのworkerへ更新権を与える。 |
| 更新世代番号 | `fencing_token` | 別workerが回収した後、古いworkerの遅延更新を拒否する番号。 |

## 層別シーケンス図

### S1 — 新規生成を受け付けて詳細画面へ移動する

初回生成受付（OP-GEN-001）と生成詳細照会（OP-GEN-003）の接続を示す。

```mermaid
sequenceDiagram
    box 管理者と管理画面（Frontend）
        actor Admin as 管理者
        participant UI as 新規生成画面
    end
    box HTTP入出力変換層（handler）
        participant Handler as 生成受付HTTP Handler
    end
    box 処理手順制御層（usecase）
        participant Usecase as 初回生成受付Usecase
    end
    box 業務規則層（domain）
        participant Domain as 入力・冪等性・生成状態のDomain規則
    end
    box 外部I/O変換層（repository）
        participant Repository as 生成処理Repository Adapter
    end
    box 外部システム・永続化
        participant Database as PostgreSQL
    end

    Admin->>UI: トピックと任意指示を入力して送信
    UI->>Handler: 生成開始HTTP requestと冪等性識別子
    Handler->>Usecase: HTTP型を除いた入力と認証済み管理者
    Usecase->>Domain: 入力の正規化・上限・同一request判定
    Domain-->>Usecase: 正規化済み入力または安全な入力不正
    alt 入力不正
        Usecase-->>Handler: field・全体の安全な入力エラー
        Handler-->>UI: 入力内容が不正のため受付拒否（HTTP 400）
    else 入力有効
        Usecase->>Repository: usecase所有のtransaction Portで生成処理を保存
        Repository->>Database: 生成処理INSERTと冪等性照合
        Database-->>Repository: 新規・同一request・識別子再利用のいずれか
        Repository-->>Usecase: PostgreSQL固有型を除いた保存結果
        Usecase->>Domain: 保存結果を公開可能な業務結果へ分類
        Domain-->>Usecase: 新規受付・同じ処理・識別子競合
        Usecase-->>Handler: 現在の生成処理または安全な競合
        alt 新規受付
            Handler-->>UI: 新しい生成処理を受付（HTTP 202）と詳細画面URL
        else 同じrequestの再送
            Handler-->>UI: 同じ生成処理を返却（HTTP 200）と既存詳細画面URL
        else 同じ識別子で異なる入力
            Handler-->>UI: 冪等性識別子が別入力で使用済み（HTTP 409）
        end
        UI-->>Admin: response内の画面URLで詳細へ移動
    end
```

### S2 — 修正元を復元して修正生成を受け付ける

修正生成受付（OP-GEN-002）と修正元照会（OP-GEN-003）を示す。修正元HTML本文はFrontendへ返さない。

```mermaid
sequenceDiagram
    box 管理者と管理画面（Frontend）
        actor Admin as 管理者
        participant UI as 修正生成画面
    end
    box HTTP入出力変換層（handler）
        participant Handler as 修正生成HTTP Handler
    end
    box 処理手順制御層（usecase）
        participant Usecase as 修正元照会・修正生成受付Usecase
    end
    box 業務規則層（domain）
        participant Domain as 版所属・入力・同時生成のDomain規則
    end
    box 外部I/O変換層（repository）
        participant TransactionRepository as 管理者操作Transaction Repository Adapter
        participant ContentRepository as コンテンツ・版Repository Adapter
        participant GenerationRepository as 生成処理Repository Adapter
    end
    box 外部システム・永続化
        participant Database as PostgreSQL
    end

    Admin->>UI: 修正画面URLを開く
    UI->>Handler: 修正元の識別情報を取得するHTTP request
    Handler->>Usecase: コンテンツIDと修正元版ID
    Usecase->>ContentRepository: usecase所有の読取Portで修正元を照会
    ContentRepository->>Database: コンテンツと版の所属・利用状態を読取る
    Database-->>ContentRepository: 版の識別情報または対象なし
    ContentRepository-->>Usecase: PostgreSQL固有型を除いた版の識別情報
    Usecase->>Domain: 所属と修正利用可否を判定
    Domain-->>Usecase: 利用可能または対象なし
    alt 対象なし・所属不一致
        Usecase-->>Handler: 存在を過剰に漏らさない対象なし
        Handler-->>UI: 修正元が見つからない（HTTP 404）・HTML本文なし
    else 修正利用可能
        Usecase-->>Handler: コンテンツ・版IDとトピックだけ
        Handler-->>UI: 修正元の識別情報を返却（HTTP 200）・HTML本文なし
        Admin->>UI: 修正指示を入力して送信
        UI->>Handler: 修正生成開始HTTP requestと冪等性識別子
        Handler->>Usecase: HTTP型を除いた修正入力
        Usecase->>Domain: 修正指示と固定する修正元を検証
        Domain-->>Usecase: 正規化済み入力または入力不正
        Usecase->>TransactionRepository: usecase所有Portで管理者操作transactionを開始
        TransactionRepository->>Database: transaction開始と管理session期限更新
        Database-->>TransactionRepository: 同一transactionに束縛した接続
        TransactionRepository-->>Usecase: 同じtransactionを使う読取・保存Port
        Usecase->>ContentRepository: 束縛済みPortで修正元を再確認
        ContentRepository->>Database: 同じtransactionで所属・利用状態を確認
        Database-->>ContentRepository: 現在の修正元状態
        ContentRepository-->>Usecase: 型付き確認結果
        Usecase->>GenerationRepository: 束縛済みPortで生成処理と冪等性を保存
        GenerationRepository->>Database: 固定した修正元・同時生成制約・生成処理INSERT
        Database-->>GenerationRepository: 新規・同一request・進行中処理のいずれか
        GenerationRepository-->>Usecase: PostgreSQL固有型を除いた保存結果
        Usecase->>Domain: 保存結果を画面遷移可能な業務結果へ分類
        Domain-->>Usecase: 新規受付・同じ処理・既存進行中処理
        alt 新規受付または同じrequest
            Usecase->>TransactionRepository: 一連の管理者操作を確定
            TransactionRepository->>Database: transactionをcommit
            Database-->>TransactionRepository: 確定または基盤失敗
            TransactionRepository-->>Usecase: 型付きtransaction結果
            Usecase-->>Handler: 現在の生成処理と画面URL
            Handler-->>UI: 新規受付または同じrequestの結果と画面URL
        else 同じコンテンツで別の生成が進行中
            Usecase->>TransactionRepository: 業務更新と管理session期限更新をrollback
            TransactionRepository->>Database: transactionをrollback
            Database-->>TransactionRepository: rollback完了
            TransactionRepository-->>Usecase: 既存生成処理への安全な競合結果
            Usecase-->>Handler: 既存生成処理と画面URL
            Handler-->>UI: 進行中処理を案内（HTTP 409）と画面URL
        end
        UI-->>Admin: 対応する生成処理詳細へ移動
    end
```

### S3 — 詳細を更新し、中断と完了の競合を解決する

生成履歴・詳細照会（OP-GEN-003）と生成中断（OP-GEN-004）を示す。

```mermaid
sequenceDiagram
    box 管理者と管理画面（Frontend）
        actor Admin as 管理者
        participant UI as 生成処理詳細画面
    end
    box HTTP入出力変換層（handler）
        participant Handler as 生成詳細・中断HTTP Handler
    end
    box 処理手順制御層（usecase）
        participant Usecase as 生成詳細照会・中断Usecase
        participant Cancellation as 実行中Usecase停止通知Coordinator
    end
    box 業務規則層（domain）
        participant Domain as 中断可否・終端競合のDomain規則
    end
    box 外部I/O変換層（repository）
        participant Repository as 生成処理Repository Adapter
    end
    box 外部システム・永続化
        participant Database as PostgreSQL
    end

    loop 生成中の状態更新
        UI->>Handler: 生成詳細取得HTTP request
        Handler->>Usecase: 生成処理IDと認証済み管理者
        Usecase->>Repository: usecase所有の読取Portで詳細を取得
        Repository->>Database: 生成処理と業務試行の安全な項目を読取る
        Database-->>Repository: 現在の生成処理と業務試行の状態
        Repository-->>Usecase: PostgreSQL固有型を除いた生成状態
        Usecase->>Domain: 中断可否と公開してよい業務状態を判定
        Domain-->>Usecase: 業務状態と許可操作
        Usecase->>Usecase: 安全な詳細表示modelを組み立てる
        Usecase-->>Handler: 詳細表示model
        Handler-->>UI: 最新の生成詳細を返却（HTTP 200）・cache禁止
    end
    Admin->>UI: 生成を中断
    UI->>Handler: 中断HTTP request
    Handler->>Usecase: 生成処理IDと認証済み管理者
    Usecase->>Repository: transaction内で現在状態をlockして取得
    Repository->>Database: 対象生成処理を条件付き読取り
    Database-->>Repository: 通常生成中・完了済み・要手動復旧のいずれか
    Repository-->>Usecase: PostgreSQL固有型を除いた現在状態
    Usecase->>Domain: 中断可否と状態遷移を判定
    Domain-->>Usecase: 中断・完了維持・変更拒否のいずれか
    alt 中断を確定できる
        Usecase->>Repository: 中断、更新世代番号増加、検証中HTML削除を条件更新
        Repository->>Database: 同一transactionを確定
        Database-->>Repository: 中断済み状態
        Repository-->>Usecase: commit済み中断結果
        Usecase->>Cancellation: transaction確定後、実行中の生成Usecaseへ停止通知
        Cancellation-->>Usecase: 停止通知の試行時刻だけを返す
        Usecase-->>Handler: 中断済みの現在状態
        Handler-->>UI: 中断済み状態を返却（HTTP 200）
    else 完了が先に確定済み
        Usecase-->>Handler: 完了状態を維持
        Handler-->>UI: 先に確定した完了状態を返却（HTTP 200）
    else 整合性確認のため隔離中
        Usecase-->>Handler: 手動復旧が必要で変更なし
        Handler-->>UI: 手動復旧が必要なため変更拒否（HTTP 409）
    end
```

### S4 — workerがHTMLを生成・検証し、コンテンツ版として登録する

worker実行（OP-GEN-005）、HTML検証（OP-GEN-006）、版登録・回復（OP-GEN-007〜009）を示す。

```mermaid
sequenceDiagram
    box worker起動境界（cmd）
        participant WorkerRunner as 設定済みHTML生成worker loop
    end
    box 処理手順制御層（usecase）
        participant Usecase as HTML生成・検証・版登録Usecase
    end
    box 業務規則層（domain）
        participant Domain as 生成状態・試行・検証・回復のDomain規則
    end
    box 外部I/O変換層（repository）
        participant GenerationRepository as 生成処理Repository Adapter
        participant ContentRepository as コンテンツ・版Repository Adapter
        participant GeneratorRepository as 外部HTML生成Repository Adapter
        participant ValidatorRepository as HTML仕様検証Repository Adapter
    end
    box 外部システム・永続化
        participant Database as PostgreSQL
        participant Generator as 外部HTML生成サービス（LiteLLM）
        participant Validator as HTML仕様検証sidecar（Nu Validator）
    end

    WorkerRunner->>Usecase: 次の生成処理を進める
    Usecase->>GenerationRepository: usecase所有Portで期限付き処理所有権を取得
    GenerationRepository->>Database: claim可能な生成処理をlockして更新
    Database-->>GenerationRepository: 入力snapshot・更新世代番号・再開地点
    GenerationRepository-->>Usecase: PostgreSQL固有型を除いた処理所有権取得結果
    Usecase->>Domain: 状態から安全な再開地点を判定
    Domain-->>Usecase: 修正元読取・外部生成・再検証・版登録のいずれか
    opt 既存版を修正する生成
        Usecase->>ContentRepository: 固定したコンテンツ・修正元版をPort経由で再読取り
        ContentRepository->>Database: 所属確認済みトピックとHTMLを取得
        Database-->>ContentRepository: 修正元payloadまたは型付き失敗
        ContentRepository-->>Usecase: 外部型を除いた修正元結果
        Usecase->>Domain: 修正元の利用可否と再試行要否を分類
        Domain-->>Usecase: 続行・待機・安全な終了
    end
    Usecase->>GenerationRepository: 業務試行開始と外部呼出し開始境界を保存
    GenerationRepository->>Database: 短いtransactionを確定
    Database-->>GenerationRepository: 保存済み開始境界
    GenerationRepository-->>Usecase: 外部呼出し開始可能
    Usecase->>GeneratorRepository: 外部HTML生成Portへ一度だけ要求
    GeneratorRepository->>Generator: OpenAI互換stream request
    Generator-->>GeneratorRepository: text stream・任意usage・外部失敗
    GeneratorRepository-->>Usecase: 生errorを除いた完全HTMLまたは安定失敗分類
    Usecase->>Domain: byte上限・文書構造・外部結果を判定
    Domain-->>Usecase: 検証へ進むHTMLまたは安全な失敗遷移
    Usecase->>GenerationRepository: 検証中HTMLを更新世代番号付きで保存
    GenerationRepository->>Database: 検証待ち状態を確定
    Usecase->>ValidatorRepository: HTML仕様検証Portへ検証中HTMLを渡す
    ValidatorRepository->>Validator: Unix domain socketで検証要求
    Validator-->>ValidatorRepository: 合格・形式不合格・検証基盤障害
    ValidatorRepository-->>Usecase: 生診断を除いた検証結果
    Usecase->>Domain: 版登録・再検証・新しい業務試行を判定
    Domain-->>Usecase: 次に許可する状態遷移
    Usecase->>ContentRepository: 合格HTMLを生成処理IDで原子登録
    ContentRepository->>Database: コンテンツ・版・生成成功・一時HTML削除を同一transaction
    Database-->>ContentRepository: 確定結果または結果不明
    ContentRepository-->>Usecase: 結果IDまたは型付き回復結果
    Usecase->>Domain: 登録結果を成功・再照合・隔離へ分類
    alt 版登録を成功として確定できる
        Domain-->>Usecase: 成功した生成処理と結果ID
    else 登録結果の再照合が必要
        Domain-->>Usecase: 同じ永続化時点で再照合する指示
    else 永続状態の不整合を検出
        Domain-->>Usecase: 自動更新を止めて隔離する指示
    end
```

## 層別処理フローチャート

### F1 — 公開HTTPを受け付けて安全なresponseを返す

初回生成受付、修正生成受付、照会、中断の共通的な層移動を示す。

```mermaid
flowchart TD
    subgraph ExternalLayer["管理者と管理画面（Frontend）"]
        Request["管理画面から公開HTTP request"]
        Display["画面へ安全な結果・入力エラー・競合を表示"]
    end
    subgraph HandlerLayer["HTTP入出力変換層（handler）"]
        Guard{"管理者認証・認可・Origin・CSRFは有効?"}
        Parse{"method・media type・size・JSON形式は有効?"}
        Response["業務結果をHTTP status・JSON・headerへ変換"]
    end
    subgraph UsecaseLayer["処理手順・transaction制御層（usecase）"]
        Start["HTTP型を除いた入力で対象Usecaseを開始"]
        Access["usecase所有Portで読取りまたはtransaction更新"]
        AppResult["業務結果を画面用modelへ組み立て"]
        AppError["安全な入力・基盤・競合結果を作る"]
    end
    subgraph DomainLayer["業務規則判定層（domain）"]
        Validate{"入力・状態・冪等性規則に適合?"}
        Decide{"取得・保存結果を業務状態へ分類"}
    end
    subgraph RepositoryLayer["外部I/O変換層（repository）"]
        Adapter["PostgreSQL固有型を閉じ込めて照会・条件更新・原子保存"]
    end
    subgraph IOLayer["外部I/O"]
        Database[("PostgreSQL")]
    end

    Request --> Guard
    Guard -->|"無効"| Response
    Guard -->|"有効"| Parse
    Parse -->|"無効"| Response
    Parse -->|"有効"| Start
    Start --> Validate
    Validate -->|"不適合"| AppError
    Validate -->|"適合"| Access
    Access --> Adapter
    Adapter --> Database
    Database --> Adapter
    Adapter --> Access
    Access --> Decide
    Decide -->|"対象あり・保存成功・同一request"| AppResult
    Decide -->|"対象なし・競合・基盤失敗"| AppError
    AppResult --> Response
    AppError --> Response
    Response --> Display
```

### F2 — workerが業務試行を開始し、外部HTML生成結果を分類する

HTML生成worker実行（OP-GEN-005）と外部失敗分類を示す。

```mermaid
flowchart TD
    subgraph CompositionLayer["依存を組み立ててworkerを起動（cmd）"]
        Tick["設定済みworker loopが次処理を要求"]
    end
    subgraph UsecaseLayer["HTML生成手順制御層（usecase）"]
        Claim["期限付き処理所有権をPort経由で取得"]
        Resume["永続状態から再開操作を選ぶ"]
        ReadSource["固定した修正元をPort経由で再読取り"]
        ClassifySource["修正元の読取結果をDomain規則へ渡す"]
        SaveCallStart["業務試行と外部呼出し開始境界を保存"]
        CallGenerator["外部HTML生成Portへ一度だけ要求"]
        ClassifyGenerator["外部生成結果をDomain規則へ渡す"]
        PersistOutcome["待機・失敗・次試行・検証開始を保存"]
        ToValidation["完全HTMLを仕様検証処理へ渡す"]
        Terminal["安全な理由で生成処理を終了"]
        WaitSource["同じ業務試行のまま待機して修正元を再読取り"]
        WaitDeadline["外部結果を推測せず期限まで待機"]
        RetryGeneration["固定待機後に新しい業務試行を開始"]
    end
    subgraph DomainLayer["生成状態・業務試行規則判定層（domain）"]
        ResumeRule{"外部呼出しの開始記録はある?"}
        RevisionRule{"既存版を修正する生成?"}
        SourceRule{"修正元読取結果は?"}
        SourceRetry{"一時失敗が許容回数内?"}
        GeneratorRule{"外部HTML生成の観測結果は?"}
        RemainingRule{"業務試行が残っている?"}
    end
    subgraph RepositoryLayer["外部I/O変換層（repository）"]
        GenerationAdapter["生成処理・業務試行Repository Adapter"]
        ContentAdapter["コンテンツ・版読取Repository Adapter"]
        GeneratorAdapter["外部HTML生成Repository Adapter"]
    end
    subgraph IOLayer["外部I/O"]
        Database[("PostgreSQL")]
        Generator["外部HTML生成サービス（LiteLLM）"]
    end
    Tick --> Claim
    Claim --> GenerationAdapter
    GenerationAdapter --> Database
    Database --> GenerationAdapter
    GenerationAdapter --> Resume
    Resume --> ResumeRule
    ResumeRule -->|"開始済み"| WaitDeadline
    ResumeRule -->|"未開始"| RevisionRule
    RevisionRule -->|"修正生成"| ReadSource
    ReadSource --> ContentAdapter
    ContentAdapter --> Database
    Database --> ContentAdapter
    ContentAdapter --> ClassifySource
    ClassifySource --> SourceRule
    SourceRule -->|"利用可能"| SaveCallStart
    SourceRule -->|"消失・所属不一致・利用不可"| Terminal
    SourceRule -->|"一時障害"| SourceRetry
    SourceRetry -->|"許容回数内"| WaitSource
    WaitSource --> PersistOutcome
    SourceRetry -->|"上限到達"| Terminal
    RevisionRule -->|"初回生成"| SaveCallStart
    SaveCallStart --> GenerationAdapter
    GenerationAdapter --> Database
    Database --> GenerationAdapter
    GenerationAdapter --> CallGenerator
    CallGenerator --> GeneratorAdapter
    GeneratorAdapter --> Generator
    Generator --> GeneratorAdapter
    GeneratorAdapter --> ClassifyGenerator
    ClassifyGenerator --> GeneratorRule
    GeneratorRule -->|"認証失敗・要求拒否"| Terminal
    GeneratorRule -->|"一時障害・timeout・不完全応答"| RemainingRule
    GeneratorRule -->|"完全HTML"| ToValidation
    WaitDeadline --> RemainingRule
    RemainingRule -->|"残りあり"| RetryGeneration
    RemainingRule -->|"残りなし"| Terminal
    RetryGeneration --> PersistOutcome
    Terminal --> PersistOutcome
    PersistOutcome --> GenerationAdapter
    GenerationAdapter --> Database
```

### F3 — HTMLを検証し、版登録の結果不明から回復する

HTML検証（OP-GEN-006）、版登録（OP-GEN-007）、自動照合・手動復旧（OP-GEN-008〜009）を示す。

```mermaid
flowchart TD
    subgraph OperatorLayer["外部の専用運用担当者"]
        Operator["隔離通知（alert）を調査した専用運用担当者"]
    end
    subgraph CompositionLayer["依存を組み立てて一回実行する起動境界（cmd）"]
        CommandEntry["起動引数を変更せず手動復旧処理へ渡す"]
    end
    subgraph UsecaseLayer["HTML検証・版登録・回復手順制御層（usecase）"]
        Receive["外部生成結果を受け取る"]
        StoreCandidate["検証中HTMLをPort経由で保存"]
        ValidateHTML["HTML仕様検証Portを呼ぶ"]
        ClassifyValidation["検証結果をDomain規則へ渡す"]
        PersistAttemptState["再試行待ち・再検証待ち・安全な終了を保存"]
        RegisterVersion["合格HTMLを生成処理IDで原子登録"]
        ClassifyCommit["版登録結果をDomain規則へ渡す"]
        Reconcile["同じ永続化時点で登録結果を照合"]
        ClassifySnapshot["照合結果をDomain規則へ渡す"]
        PersistRegistrationWait["版登録の再開時刻を保存"]
        PersistQuarantine["整合性確認が必要な隔離状態を保存"]
        ConfirmQuarantine["隔離状態の保存完了を確認"]
        RecoveryUsecase["隔離状態の整合条件を再証明する手動復旧処理（usecase）"]
        BeginRecoveryTransaction["専用transaction Portを開始"]
        ReadRecoveryState["同じtransactionで生成状態・検証中HTML・登録結果を読む"]
        ClassifyRecovery["手動照合結果をDomain規則へ渡す"]
        ApplyRecoveryTransition["業務規則が許可した状態遷移だけを保存"]
        KeepQuarantine["業務行を変更せず隔離を維持"]
        CommitRecoveryTransaction["同じtransactionを確定"]
        RecoveryResult["確定済みの手動復旧結果を反映"]
        RetryGeneration["安全な形式改善情報で新しい業務試行"]
        RetryValidation["同じ検証中HTMLを保持して再検証"]
        RetryRegistration["同じ生成処理IDで版登録だけを再開"]
        RetryReconcile["業務状態を変えず再照合"]
        Success["コンテンツ版1件と生成成功を原子確定"]
        Failed["安全な理由で生成処理を終了"]
        Quarantine["整合性確認のため隔離し、自動更新と通常中断を停止"]
    end
    subgraph DomainLayer["HTML・再試行・整合性規則判定層（domain）"]
        BasicRule{"文字・バイト数・完全文書の前段規則に適合?"}
        ValidationRule{"HTML仕様検証結果は?"}
        CheckerRetry{"検証基盤障害が許容回数内?"}
        GenerationRetry{"業務試行が残っている?"}
        CommitRule{"版登録transactionの結果は?"}
        SnapshotRule{"照合した永続状態の組は?"}
        RecoveryRule{"手動復旧で許可された整合条件を証明できた?"}
    end
    subgraph RepositoryLayer["外部I/O変換層（repository）"]
        CandidateAdapter["検証中HTML保存Repository Adapter"]
        StateAdapter["試行・待機状態更新Repository Adapter"]
        QuarantineAdapter["隔離状態更新Repository Adapter"]
        ValidatorAdapter["HTML仕様検証Repository Adapter"]
        RegistrationAdapter["コンテンツ・版原子登録Repository Adapter"]
        ReconciliationAdapter["版登録結果照合Repository Adapter"]
        RecoveryBeginAdapter["手動復旧transaction開始Repository Adapter"]
        RecoveryCommitAdapter["手動復旧transaction確定Repository Adapter"]
        RecoveryReadAdapter["手動復旧状態読取Repository Adapter"]
        RecoveryWriteAdapter["手動復旧状態更新Repository Adapter"]
    end
    subgraph IOLayer["外部I/O"]
        Database[("PostgreSQL")]
        Validator["隔離実行するHTML仕様検証サービス（Nu Validator）"]
    end
    Receive --> BasicRule
    BasicRule -->|"不適合"| GenerationRetry
    GenerationRetry -->|"残りあり"| RetryGeneration
    GenerationRetry -->|"残りなし"| Failed
    BasicRule -->|"適合"| StoreCandidate
    StoreCandidate --> CandidateAdapter
    CandidateAdapter --> Database
    Database --> CandidateAdapter
    CandidateAdapter --> ValidateHTML
    ValidateHTML --> ValidatorAdapter
    ValidatorAdapter --> Validator
    Validator --> ValidatorAdapter
    ValidatorAdapter --> ClassifyValidation
    ClassifyValidation --> ValidationRule
    ValidationRule -->|"形式不合格"| GenerationRetry
    ValidationRule -->|"検証基盤障害"| CheckerRetry
    CheckerRetry -->|"許容回数内"| RetryValidation
    CheckerRetry -->|"上限到達"| Failed
    RetryValidation --> PersistAttemptState
    RetryGeneration --> PersistAttemptState
    Failed --> PersistAttemptState
    PersistAttemptState --> StateAdapter
    StateAdapter --> Database
    ValidationRule -->|"合格"| RegisterVersion
    RegisterVersion --> RegistrationAdapter
    RegistrationAdapter --> Database
    Database --> RegistrationAdapter
    RegistrationAdapter --> ClassifyCommit
    ClassifyCommit --> CommitRule
    CommitRule -->|"確定成功"| Success
    CommitRule -->|"既知のrollback"| PersistRegistrationWait
    PersistRegistrationWait --> StateAdapter
    PersistRegistrationWait -. "待機期限後" .-> RetryRegistration
    RetryRegistration --> RegisterVersion
    CommitRule -->|"確定応答を確認できない"| Reconcile
    Reconcile --> ReconciliationAdapter
    ReconciliationAdapter --> Database
    Database --> ReconciliationAdapter
    ReconciliationAdapter --> ClassifySnapshot
    ClassifySnapshot --> SnapshotRule
    SnapshotRule -->|"原子確定済みの組"| Success
    SnapshotRule -->|"rollback済みの組"| PersistRegistrationWait
    SnapshotRule -->|"照会不能"| RetryReconcile
    RetryReconcile --> Reconcile
    SnapshotRule -->|"不整合な組"| PersistQuarantine
    PersistQuarantine --> QuarantineAdapter
    QuarantineAdapter --> Database
    Database --> QuarantineAdapter
    QuarantineAdapter --> ConfirmQuarantine
    ConfirmQuarantine --> Quarantine
    Quarantine -. "後続の手動操作" .-> Operator
    Operator --> CommandEntry
    CommandEntry --> RecoveryUsecase
    RecoveryUsecase --> BeginRecoveryTransaction
    BeginRecoveryTransaction --> RecoveryBeginAdapter
    RecoveryBeginAdapter --> Database
    Database --> RecoveryBeginAdapter
    RecoveryBeginAdapter --> ReadRecoveryState
    ReadRecoveryState --> RecoveryReadAdapter
    RecoveryReadAdapter --> Database
    Database --> RecoveryReadAdapter
    RecoveryReadAdapter --> ClassifyRecovery
    ClassifyRecovery --> RecoveryRule
    RecoveryRule -->|"登録済み一致"| ApplyRecoveryTransition
    RecoveryRule -->|"未登録・検証中HTMLあり"| ApplyRecoveryTransition
    RecoveryRule -->|"未登録・検証中HTMLなし"| ApplyRecoveryTransition
    RecoveryRule -->|"照会不能・不一致・その他"| KeepQuarantine
    ApplyRecoveryTransition --> RecoveryWriteAdapter
    RecoveryWriteAdapter --> Database
    Database --> RecoveryWriteAdapter
    RecoveryWriteAdapter --> CommitRecoveryTransaction
    KeepQuarantine --> CommitRecoveryTransaction
    CommitRecoveryTransaction --> RecoveryCommitAdapter
    RecoveryCommitAdapter --> Database
    Database --> RecoveryCommitAdapter
    RecoveryCommitAdapter --> RecoveryResult
    RecoveryResult -->|"登録済み一致を確定"| Success
    RecoveryResult -->|"登録再開を確定"| RetryRegistration
    RecoveryResult -->|"安全な失敗を確定"| Failed
    RecoveryResult -->|"変更なしを確定"| Quarantine
```

sequence diagramとBackend処理flowchartは、図中の層境界と自己説明的labelを正規の設計表現とする。管理番号やoperation IDは追跡用本文に意味名と併記し、図を読む前提知識にはしない。
