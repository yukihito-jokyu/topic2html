# Operation — `create_generation_request`

## 用語と目的

認証済み管理者の自然言語入力から、初回または修正の解説HTML候補を作る。初回はtopicと任意instructions、修正はFEAT-003の合格済みversionとinstructionsを入力にする。HTMLが形式合格した最初の出力だけを候補にし、初回を含め最大4回の失敗で停止する。

HTTP endpoint、wire schema、共通errorは[HTTP契約](../http-contract.md)、物理永続化は[DB schema](../database-schema.md)を正本とする。

## I/Oと検証

| input | initial | revision | 検証失敗時 |
| --- | --- | --- | --- |
| `kind` | `initial` | `revision` | 400。 |
| `topic` | trim後非空 | 指定不可 | 400。 |
| `instructions` | 任意 | trim後非空 | 400。 |
| `source_version_id` | 指定不可 | UUIDかつ参照可能な合格済み版 | 400または409。 |

初回promptは正規化済みtopicとinstructionsから、修正promptはVersionSourceが返す検証済み元HTMLとinstructionsからServer側で組み立てる。app-serverへ送るpromptは「完全なHTML文書だけを返す」ことを求めるが、モデル出力を信頼せず後段のHTML format validatorで必ず検証する。元HTML、prompt、未検証出力はHTTP応答・DBの試行記録・安全ログに含めない。

成功出力は`201`の候補metadata、全失敗は`422 generation_failed`と要求・試行metadataである。管理画面は201/422のいずれでもresponseからrequest IDだけを抽出して結果routeへ遷移し、結果の読込み・表示は`get_generation_request`に委譲する。資格情報・Origin/CSRF・session障害は生成を開始せず、FEAT-001共通errorを返す。

## 主・代替・失敗フロー

```mermaid
flowchart TD
  A[POSTを受信] --> B{管理mutation guard}
  B -->|失敗| X[401 / 403 / 503を返す]
  B -->|通過| C{入力はkind別に有効か}
  C -->|いいえ| Y[400を返す]
  C -->|はい| D{revisionか}
  D -->|はい| E{VersionSourceで参照可能か}
  E -->|いいえ| Z[409を返す]
  E -->|はい| F[T1: idle期限更新とrequestをrunningで保存]
  D -->|いいえ| F
  F --> G[次attemptのbroker admissionを要求]
  G --> H{admissionされたか}
  H -->|shutdown先行で拒否| I[T4 request-only: requestだけを失敗で保存]
  I --> P[422を返す]
  H -->|admit済み| J[Codex app-serverを呼ぶ]
  J --> K{HTMLを取得できたか}
  K -->|はい| L{HTML形式は合格か}
  K -->|shutdownで中断| M[T4 attempt付き: failed attempt・失敗requestを一括保存]
  M --> P
  K -->|その他の失敗| N{attempt numberは4未満か}
  L -->|いいえ| N
  L -->|はい| O[T3: 成功attempt・candidate・成功requestを一括保存]
  O --> Q[201を返す]
  N -->|はい| R[T2: failed attemptを保存]
  R --> G
  N -->|いいえ| S[T4 attempt付き: failed attempt・失敗requestを一括保存]
  S --> P
```

| 条件 | 規則 |
| --- | --- |
| app-server起動/接続/終了/出力抽出の失敗 | `generation_unavailable`のfailed attempt。 |
| HTML parserまたは完全文書条件の不合格 | `invalid_html`のfailed attempt。本文は捨てる。 |
| 1〜3回目の失敗 | 試行を確定後、次の新しいapp-server interactionを開始する。 |
| 最初の形式合格 | 直ちに停止する。後続attemptを作らない。 |
| 4回目の失敗 | 要求を`completed_failed`にし、再開しない。 |
| shutdownがadmissionより先 | brokerは`shutdown_rejected`を返す。外部interaction、process/registry entry、attempt行を作らず、request-only T4でrequestだけを`completed_failed`にする。後続retryなしで422に収束する。 |
| admit済みattemptがshutdownで中断 | brokerはreap後に一回だけ`generation_unavailable`を返す。外部interactionとattempt行は一件だけ記録し、attempt付きT4でrequestも`completed_failed`にする。後続retryなしで422に収束する。 |
| requestまたはattemptのDB書込み失敗 | 外部再試行を開始・継続せず500を返す。request作成失敗なら外部呼出しなし。既にcommit済みの`running` requestはGETで読めるが再開しない。 |

## シーケンスと永続化

```mermaid
sequenceDiagram
  participant UI as 管理UI
  participant H as HTTP handler
  participant U as Generation usecase
  participant V as VersionSource
  participant G as Codex adapter
  participant DB as PostgreSQL
  UI->>H: POST initial/revision
  H->>H: session + Origin + CSRF検証
  H->>U: 正規化済みcommand
  opt revision
    U->>V: 合格済みversionを取得
    V-->>U: 検証済みHTML / 利用不可
  end
  U->>DB: T1: idle期限更新 + request(running)をcommit
  loop 最大4回、成功または終端失敗で終了
    U->>G: 次attemptのadmissionとHTML生成を要求
    alt shutdownがadmissionより先
      G-->>U: shutdown_rejected（外部interaction・attemptなし）
      U->>DB: T4 request-only: request失敗だけをcommit
    else admit済み
      G-->>U: HTML / 安全な失敗分類
      alt 形式合格
        U->>DB: T3: succeeded attempt + candidate + request成功をcommit
      else shutdownで中断
        U->>DB: T4 attempt付き: failed attempt + request失敗をcommit
      else 1〜3回目の失敗
        U->>DB: T2: failed attemptをcommit
      else 4回目の失敗
        U->>DB: T4 attempt付き: failed attempt + request失敗をcommit
      end
    end
  end
  U-->>H: 成功結果 / 最終失敗
  H-->>UI: 201 / 422
```

FEAT-001のmutation guardは、全認可・Origin・CSRF検査を通過した後だけT1でsessionのidle期限と最初の業務状態であるrequestを同一transactionで更新する。T1をcommitしてから外部I/Oを行い、DB transactionを外部呼出しにまたがせない。1〜3回目の失敗はT2としてcommitする。最初の成功はT3でのみ可視化する。T4には二形態がある。shutdown先行の`shutdown_rejected`は外部interaction・attemptがないためrequest-only T4でrequest終端状態だけを確定する。admit済みattemptのshutdown中断、または4回目の通常失敗はattempt付きT4でfailed attemptとrequest終端状態を同じtransactionで確定する。二形態とも後続retryを開始せず422へ収束する。どのwrite transactionでもrollback時は500を返し、rollback後に別のattemptや候補保存を行わない。

| 処理ID | transaction内のDB処理 | rollback時の結果 |
| --- | --- | --- |
| T1 | FEAT-001管理sessionのidle期限をUPDATEし、`generation_requests`へ`running`をINSERT | 全rollbackして500。外部呼出しなし。 |
| T2 | 1〜3回目の`generation_attempts`をfailedでINSERT | 500。既存requestは`running`のまま、次attemptなし。 |
| T3 | 成功attemptのINSERT、candidateのINSERT、requestを成功へUPDATE | 全rollbackして500。candidateなし、requestは`running`。 |
| T4 request-only | shutdown先行の`shutdown_rejected`時にrequestを最終失敗へUPDATE。attemptのINSERTなし。 | 全rollbackして500。attempt履歴は不変、requestは`running`。 |
| T4 attempt付き | admit済みattemptのshutdown中断または4回目の通常失敗時にfailed attemptをINSERTし、requestを最終失敗へUPDATE。 | 全rollbackして500。新規attemptなし、requestは`running`。 |

## 不変条件・観測可能性・テスト

- requestごとのattemptは1から連番で最大4。candidateがあるなら成功attemptは一つだけでrequest stateは`completed_succeeded`。
- candidateがなければ成功attemptはなく、終了済みrequestは`completed_failed`で安全なfailureを持つ。
- 修正生成は元versionを読み取るだけで、元version、コンテンツ、公開状態を変更しない。
- 記録・応答で観測できるのはrequest ID、状態、試行番号、分類、安全要約、候補IDだけである。
- test doubleで「取得失敗→形式不合格→成功」「4回失敗」「shutdown先行のrequest-only T4」「admit済みshutdown中断のattempt付きT4」「最初の成功」「source versionなし」「commit失敗」を再現する。
