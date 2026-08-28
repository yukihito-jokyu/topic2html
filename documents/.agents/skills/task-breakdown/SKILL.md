---
name: task-breakdown
description: 人間承認済みの1 Feature設計を、論理責務・Acceptance・依存を持つimplementation-ready Taskへ変換する。未承認の技術詳細やfile pathを発明しない。
---

# Task Breakdown

## Preconditions

次のいずれかがcurrentであること。state文字列だけを信じない。

- `host_ledger`: provenance/implementability assuranceと人間承認receipt
- `session_evidence`: 同一orchestrator sessionの設計完了、相互に異なるidentityによるprovenance/implementability pass、その後の明示的な人間承認を`project_adapter.py check --session-evidence ... --gate planning-ready`で検査した結果

`session_evidence`は現在sessionだけのpreconditionであり、receiptへ変換せず、別sessionへ持ち越さない。利用者へJSONやdigestの編集を求めない。

最初に`../../skill-references/workflow-contract.md`、`artifact-contract.md`、`../../../.ai/workflow/decision-policy.md`を読む。

## Owner

人間可読の正本は`features/{feature_id}/tasks.md`、制御用の正本は`tasks.manifest.json`。後者はAIが`.ai/workflow/task-manifest.schema.json`どおりに作り、利用者には編集させない。`implementation-handoff.json`はScript生成view。既存handoff YAMLはlegacy snapshotであり更新しない。

## Flow

1. operation/state/migration/test boundaryから論理Task候補を作る。画面を持つFeatureでは、各画面を価値単位とし、その画面が直接利用する公開API、usecase、DTO、error mapping、UI state、同画面の検証を同じTaskへ含める。FrontendとAPIをlayer別Taskへ分離しない。複数画面が共有する永続基盤、worker、外部・内部adapterなど、画面へ属さず独立再利用される責務だけを非画面Taskとして分離できる。
2. 各TaskにID、目的、含む責務、Out of Scope、Acceptance、検証責務、dependencyを持たせる。
3. Acceptanceのownerを一つにし、同じ受入条件を複数Taskへ複製しない。一方で、形式的な`1 operation = 1 Task`で強く結合した受入れを分断しない。
   - 承認済みFeature Designから、公開動作、永続状態、transaction/rollback、error変換・回復、security境界の結果を左右するbehavior constraintと、その成立を判定する明示的なtest oracle・failure injectionを抽出する。各behavior constraintは、安定した設計IDまたはsource linkから一つのbehavior Task内の一つのAcceptanceとそのownerへ直接追跡できるようにし、対応するoracleもそのAcceptanceの検証項目として辿れるようにする。orphanと複数Acceptanceへの意味重複を完了前に確認し、不足があればTask Breakdownを完了しない。oracleは原則としてそのbehavior Taskの検証責務が一意所有する。ただし、複数Task・component・boundaryで再利用するmatrixまたはharness自体に独立価値がある場合だけ、依存する専用verification Taskがoracleを一意所有できる。この例外ではbehavior Acceptanceをverification Taskへ複製せず、`source Acceptance/設計ID → oracle → verification Task`のlinkと、verification Taskのdependencyとして関連behavior Taskを記録するDAG依存を必須とする。局所的な実装手段、説明用の根拠、図の全node、oracleの実行手順自体はAcceptanceへ昇格させない。未解決のL3/L4 DecisionはAcceptanceに変換せずOwnerへ差し戻す。
   - 画面間動線を有向依存として確認し、複数画面の遷移先となる画面、読取り中心で依存が少ない画面、入力画面、追加Feature依存を持つ画面の順に、実際の依存が少ないTaskから開始できるDAGを作る。表示順やcode layer順だけで優先しない。
   - 各Taskが自身のunit/integration/UI/E2E検証責務を持つ。Feature全体の検証だけを集めた最後のTaskをdefaultで作らない。複数Taskで再利用するtest harness自体が独立価値を持つ場合だけ、重複しない支援Taskとして理由を明記する。
   - 承認済み設計に画面E2Eの結合テスト仕様がある場合、各case IDをその画面動線を成立させる一つのTaskへ割り当て、Task本文の検証項目に仕様へのlink、関連case ID、画面から行う操作と表示oracleを記載する。画面を所有せず単独で利用者動線を成立させないTaskへcaseを無理に割り当てず、必要なら画面Task完了後の依存をDAGへ反映する。API直接呼出し、API responseだけのassert、DB・adapter・UDSだけのtestを結合テスト項目として割り当てない。無関係なcaseの一括コピー、複数Taskへのowner重複、仕様にない期待結果の発明も禁止する。
   - 結合テスト仕様がシナリオ内に複数の結果IDを持つ場合、Taskの検証項目も`1結果ID = 1項目 = 1画面oracle`で記載する。結果IDの範囲参照、複数IDの一括項目、表示・遷移・focus等を一文へ束ねた複合oracleで省略しない。「X以外の操作が表示されない」という集合否定や、状態名の修飾語へ別phaseの不在を埋め込んだ項目も複合oracleとして分割する。共通の操作列をTaskへ複製せず、仕様linkから参照する。
   - 承認済み境界で外部serviceへ委譲されたruntime、配備、routing、credential、内部retryをTask化しない。製品側が所有するclient adapterとexternal contract検証だけを、利用operationまたは共有非画面Taskへ含める。
4. 未承認のfile path、symbol、framework API、library手順、将来event IDをTaskへ置かない。
   - DB・API・sequence・flowがTask責務を確定する具体度で設計済みかを確認する。設計が分析を選択したと主張するだけで実物contractや図がない場合、Task内で補完せず`feature-design`へ差し戻す。
5. Task ID、local dependency、`{feature_id, gate: implementation-completion}`形式のcross-feature dependency、Acceptance owner IDを`tasks.manifest.json`へ一度だけ記録する。対応するTask本文には`<!-- acceptance-owner: AC-... -->` markerだけをAIが挿入する。本文構造や表現をScriptで推測しない。
6. missing dependency、cycle、cross-feature target、Acceptance orphan/重複ownerをScriptで検査する。Scriptの構造検査で代用できない設計制約・test oracleのAcceptance coverageは、sourceとTask本文の意味を対応させて確認する。
7. handoff viewへTask DAG、上流参照、digestを生成する。review/approval receiptをmanifestへ混在させない。
8. `session_evidence`の場合もTaskとhandoffの構造・digest検査を実行し、同じsession内で`implementation-orchestrator`のpreflightへ渡す。永続approvalとして表示しない。

## Exit

実装者がProduct/architecture contractを再設計せず開始でき、implementation eventがTask IDへ後から安全に結び付けられる。実装上重要な承認済みbehavior constraintはそれぞれ一つのbehavior Task Acceptanceへ、test oracleは原則そのTask、独立価値を持つ共有matrix/harnessの場合だけ依存する一つのverification Taskへ追跡でき、orphanも意味重複もない。結合テスト仕様がある場合は全画面E2E結果IDが一つのTaskの単一結果項目から参照され、orphan、重複owner、複合oracle、API直接呼出しのcaseがない。

次は`implementation-orchestrator`。
