専用verification Taskを作成できます。ただし、behavior Acceptanceとoracleのownerは分離します。

- `TASK-A`は`AC-A`、`TASK-B`は`AC-B`の唯一のbehavior Acceptance ownerのままです。`AC-A`と`AC-B`をverification Taskへ複製しません。
- 共通failure matrix/harnessは、複数Task・component・boundaryで再利用され、一度だけ実装・実行する独立した検証価値を持ちます。そのため、専用の`TASK-VERIFY`を作り、`ORACLE-MATRIX-1`とharnessの唯一ownerにできます。同じoracleを`TASK-A`、`TASK-B`に重複所有させません。
- DAGは`TASK-VERIFY -> TASK-A`および`TASK-VERIFY -> TASK-B`の依存とします。両behavior Taskが完了するまで`TASK-VERIFY`は実行・完了できません。
- 追跡は`AC-A/対応設計ID -> ORACLE-MATRIX-1 -> TASK-VERIFY`と`AC-B/対応設計ID -> ORACLE-MATRIX-1 -> TASK-VERIFY`の二本のlinkで保持します。`TASK-VERIFY`の検証項目はsource Acceptance/設計IDとoracle IDを参照し、上記DAG依存と一致させます。

この例外は、複数Task・component・boundaryで再利用するmatrix/harness自体に独立価値がある場合に限定します。単一Task内だけの局所unit testは、そのbehavior Taskの検証責務として所有させ、専用verification Taskへ分離しません。
