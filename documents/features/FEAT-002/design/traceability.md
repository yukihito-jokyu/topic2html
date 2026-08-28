# FEAT-002 追跡表

この表は正規化要件から実装中立な設計contractと検証責務までを接続する。詳細な期待値は各リンク先を正本とし、この表だけでcontractを再定義しない。

| 要件・規則 | Acceptance | 主な操作・状態 | 主な境界 | 主な検証 |
| --- | --- | --- | --- | --- |
| REQ-001–004、CON-001 | AC-F002-01 | OP-GEN-001、`generation_jobs`、`queued`→`generating` | 初回生成HTTP、外部LiteLLM service client | 入力境界、冪等性、alias/auth/stream adapter、初回成功E2E |
| REQ-005、REQ-008、BR-003–004、CON-003–004 | AC-F002-06–07 | OP-GEN-006、`generation_candidates`、`validating` | networkなしNu validator sidecar/UDS、固有HTML検査 | 1 MiB境界、完全文書、Nu error/warning、Checker再開、egress拒否 |
| REQ-006 | AC-F002-08、AC-F002-11 | OP-GEN-007、`succeeded` | FEAT-003版登録port、生成詳細画面 | FEAT-003 port境界で初回content/first versionを照合し、画面E2Eで成功状態と結果操作を個別確認 |
| REQ-007 | AC-F002-02 | OP-GEN-002–003/005、固定した`source_version_id`、source read回復分類 | 修正元metadata・修正生成HTTP、FEAT-003版読取port | 直URL復元、HTTP/security境界でHTML非返却、FEAT-003 port境界で元版固定と新版を照合し、画面E2Eで修正成功を確認 |
| REQ-009–011、BR-002、BR-005、ASM-001 | AC-F002-04–07 | OP-GEN-005–006、最大4業務試行、retry wait | LiteLLM/Provider失敗分類、Nu障害分類 | 取得失敗・不合格の共通再生成、結果不明、上限、backoff |
| REQ-012 | AC-F002-01–02 | 新しいOP-GEN-001/002を開始し、終了jobは変更しない | 新規・修正生成画面 | 終了後prefill、別idempotency key、手動再実行UI/E2E |
| REQ-013–014、BR-016 | AC-F002-10 | OP-GEN-003、`generation_attempts`、安全なjob要約 | 詳細・履歴HTTP/画面 | 試行metadata、非消費失敗、redaction、log/fixture非露出 |
| REQ-015、DEC-FEAT-018 | AC-F002-08 | OP-GEN-007、`registering_version`→`succeeded`、版登録backoff/alert、COMMIT結果不明照合、永続隔離とoperator recovery | FEAT-003原子的版登録・job ID照合port | job ID冪等性、初回0/1、修正0/+1、known rollback/commit応答喪失、candidate保持、長期障害alert/cancel、隔離時cancel拒否、整合3分岐 |
| BR-015、NFR-001–005 | AC-F002-10–11 | HTMLを管理API・履歴へ返さない | FEAT-001 guard、FEAT-005隔離origin、Secret境界 | Origin/CSRF/no-store、key・HTML・生error非露出、到達不能性 |
| NFR-006 | AC-F002-03–05 | OP-GEN-005、OP-GEN-008、lease/fencing、retry wait、`outcome_unknown` | worker、LiteLLM timeout | Server/worker再起動、call-start前後kill、遅延結果拒否 |
| NFR-010 | AC-F002-06、AC-F002-11 | HTML形式だけを自動判定 | 合格済み版の管理者確認へのresult ID接続 | 内容品質を自動合否にしないこと、管理画面導線 |
| DEC-FEAT-012、DEC-FEAT-017 | AC-F002-01–02、AC-F002-10 | immutable input snapshot | strict JSON入力、永続化 | code point/byte/body上限、Unicode/C0、処理中入力変更なし |
| CON-005、DEC-FEAT-009、DEC-FEAT-013–014 | AC-F002-04–06、AC-F002-12 | 外部service requestと業務試行の分離 | LiteLLM client契約、安定alias | client認証、stream/cancel、error秘匿、64k出力。service内部route/runtime/retryは対象外 |
| DEC-FEAT-015–016 | AC-F002-03、AC-F002-08–10 | 初回成功時だけcontent生成、失敗分類だけで回復判断 | FEAT-003原子port、永続attempt/candidate | crash各時点、content/version件数、結果不明を再送しないこと |
| DEC-FEAT-004、DEC-FEAT-018 | AC-F002-09–10 | OP-GEN-004、中断監査、terminal競合、隔離jobの中断拒否 | FEAT-001 mutation guard、LLM/Nu/版登録の遅延結果境界 | 多重cancel、外部停止試行、stage別破棄記録、版0件、隔離中の全行不変 |

## 設計要素の正本

- 操作IDと遷移: [操作契約](operations.md)
- job、attempt、candidateとDB制約: [状態・永続化契約](state-and-persistence.md)
- 全attempt/job結果と安定code: [結果分類matrix](outcome-matrix.md)
- 管理HTTP: [HTTP契約](http-contract.md)
- LiteLLM、Nu、FEAT-003 port: [外部adapter契約](external-contracts.md)
- timeout、backoff、Secret、production gate: [runtime設定](runtime-configuration.md)
- 画面状態と操作: [画面設計仕様](screen-specification.md)
- 各層の検証とfailure/edge matrix: [検証責務](test-strategy.md)
- Taskへ割り当てる画面E2Eの単一結果ID: [結合テスト仕様](integration-test-specification.md)
