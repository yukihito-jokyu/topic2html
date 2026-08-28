# FEAT-002 操作契約

## OP-GEN-001 初回生成を受け付ける

| 項目 | 契約 |
| --- | --- |
| Trigger | 認可済み管理者の初回生成POST。 |
| Precondition | FEAT-001 mutation guard成功、正しいOrigin/CSRF、未使用または同一requestの冪等性key。 |
| Input | `topic`、任意`presentation_instruction`、UUID idempotency key。 |
| Validation | DEC-FEAT-017の正規化・field/body上限。 |
| Main flow | 正規化→digest→`new_content/queued` job INSERT→`202`でjobを返す。コンテンツ・attemptはまだ作らない。 |
| Alternate | 同じkey・同じdigestは既存jobを返す。 |
| Error | key内容不一致`idempotency_key_reused`、入力不正`invalid_request`、DB不可`generation_unavailable`。 |
| Transaction | FEAT-001共通mutation executorから渡されたtransaction-scoped portで、idle更新、job INSERT、key競合照合を一transaction。後続port内の業務拒否・業務SQL障害ではidle更新もrollbackし、型付きFeature errorを維持する。executorのbegin、session/idle更新、commit失敗はFEAT-001の`authentication_unavailable`を優先する。 |
| Test oracle | 二重POSTでjobが1件、異なるbodyで同じkeyは新規行なし、invalid入力で行なし。 |

## OP-GEN-002 修正生成を受け付ける

| 項目 | 契約 |
| --- | --- |
| Trigger | 認可済み管理者が特定content/versionへ修正指示をPOST。 |
| Precondition | 対象は合格済み版でcontentに所属し、同contentにnon-terminal jobがない。 |
| Input | pathの`content_id`/`source_version_id`、`correction_instruction`、UUID idempotency key。topicはFEAT-003のcontentから取得する。 |
| Validation | correctionはDEC-FEAT-017上限内で非空。versionの所属と利用可能性をServerで確認する。 |
| Main flow | topic・対象ID・修正指示を固定した`revision/queued` jobを保存する。 |
| Alternate | 同一key再送は既存job。同contentの別key処理中は既存job IDを返す競合。 |
| Error | 対象なし`not_found`、実行中`generation_already_running`、入力不正、基盤不可。 |
| Transaction | FEAT-001共通mutation executorから渡されたtransaction-scoped portで、idle更新、対象確認、partial unique制約、job INSERTを一transaction。別transactionを開始しない。後続port内の失敗はFeature error、executorのbegin/guard/commit失敗は`authentication_unavailable`とする。 |
| Test oracle | 同content競合は1件、別contentは並行受理、source差替えなし。 |

## OP-GEN-003 修正元と生成履歴を照会する

| 項目 | 契約 |
| --- | --- |
| Trigger | 管理者の修正画面、job detail、またはcursor list GET。 |
| Precondition | FEAT-001 read guard成功。 |
| Input | content/source version ID、job ID、または`limit`/cursor。任意のcontent filter。 |
| Main flow | 修正画面には所属確認済みのcontent/version IDとtopicだけを返す。detailにはjob、入力スナップショット、attemptの安全なmetadata、listには固定された一覧用metadataだけを返す。 |
| Error | 対象なし`404`、DB不可`503`。 |
| Side effect | なし。session idle期限も更新しない。 |
| Test oracle | 未認可でdata 0、直URLから修正元を復元可能、failed初回jobも一覧可能、listに指示を含めず、全照会でHTML・生error・Secretを返さない。 |

## OP-GEN-004 生成を中断する

| 項目 | 契約 |
| --- | --- |
| Trigger | 管理者のcancel POST。 |
| Precondition | FEAT-001 mutation guard成功。 |
| Main flow | FEAT-001共通mutation executorの同一transactionで`integrity_state=normal`かつnon-terminal jobを`cancelled`へ条件更新し、fencing tokenを増加、candidate削除、current attempt終了を行う。commit後、local workerがあればcontext cancel/切断を試み、その時刻だけを安全な監査fieldへ追記する。 |
| Alternate | 既にterminalなら現在状態をそのまま返す。成功が先にcommit済みなら版を取消さない。 |
| Error | `integrity_state=quarantined`はcandidate、登録済みversion、job/attemptを変更せず`409 generation_recovery_required`。後続cancel SQLがcommit前に失敗した場合は状態を推測せず`503 generation_unavailable`。共通executorのbegin、session/idle更新、commit失敗は`503 authentication_unavailable`。 |
| Test oracle | 多重cancelが同じ結果、idle/cancel同時commit・rollback、外部停止試行の記録、cancel後のLLM/Nu/版登録遅延結果のstage別破棄記録と版登録0件、成功/cancel競合はterminal一つ。隔離中のcancelは409で全業務行・candidate・versionが不変。 |

## OP-GEN-005 jobをclaimしLLM試行を実行する

| 項目 | 契約 |
| --- | --- |
| Trigger | worker loopがclaim可能な`queued`、期限到達`generation_retry_wait`、`next_action_at`到達またはlease期限切れ`generating`を検出。 |
| Precondition | non-terminal、`next_action_at <= DB now`、leaseなし/期限切れ。 |
| Main flow | lease/token取得→必要ならattempt作成→revisionだけ固定content/source IDでpayload再読取り→provider request組立て→呼出し開始境界commit→LiteLLM stream受信→1 MiBまでbuffer。source再読取り成功前にLiteLLMを呼ばない。 |
| Input | immutable snapshot、source HTML（revision）、prompt/retry template version、直前の安全な形式失敗分類。 |
| Output | 前段検査へ渡す完全response、または安定したLLM失敗分類。 |
| Error flow | revision sourceの消失・所属不一致・修正利用不可は同じattemptを`source_version_unavailable`で非消費failed、jobをfailed、candidateなしにする。一時read障害は同じattemptの`source_read_failures`を増やし、1–4回目は5/15/45/135秒後へ`next_action_at`を設定してleaseを解放する。5回目も判定不能なら`source_read_unavailable`でattempt/jobを非消費failedにする。外部serviceの401/403または400/404/422は試行記録をfailedにするが`consumes_business_attempt=false`でjobをfailedにする。rate limit/5xx/timeout/不正/過大responseはtrueで業務枠を消費する。送信後の所有権喪失はdeadlineまで再送しない。 |
| Transaction | attempt開始とcall-start記録を外部I/O前に別commit。外部I/O中はDB transactionを保持しない。 |
| Test oracle | source永続失敗と一時失敗5回でLLM request 0・attempt非消費・candidate 0、一時失敗4回以内の回復は同じattempt/sourceでLLM request 1。通常は1業務試行につきGoから1 request、1 MiB+1でcancel、token喪失後の書込み拒否、最大4 attempt。 |

## OP-GEN-006 HTMLを検証する

| 項目 | 契約 |
| --- | --- |
| Trigger | LiteLLM streamの正常完了、またはcandidateを持つvalidation retry。 |
| Precondition | current token、job non-terminal、attempt running。 |
| Main flow | 初回応答ではUTF-8、NUL不在、byte、doctype/envelope/title/body/文書外textをGoで検査する。NULはPostgreSQL `TEXT`へ渡す前に`html_forbidden_character`として不合格にする。合格後にcandidate保存し、UDSでnetworkなしvalidator sidecarへ渡す。sidecarだけがNu childへstdin入力する。 |
| Success | Nu error 0件ならcandidateを`nu_passed`、jobを`registering_version`へ進める。attemptは版登録transactionまで`running`を維持する。 |
| HTML failure | candidate削除、attempt failed。残り枠なら安全なretry hintを記録しgeneration retry、なければjob failed。 |
| Checker failure | candidateの`checker_failures`を増やして保持しvalidation retry。5回目も不能ならcandidate削除、attemptを非消費の`failed`、jobを`checker_unavailable`で`failed`にする。worker停止だけでは回数を増やさない。 |
| Transaction | candidate保存、各判定、削除、job/attempt状態をtoken条件付き短時間transactionで更新。Nu実行中はtransactionを保持しない。 |
| Test oracle | warningのみ合格、errorは不合格、timeoutは試行非消費、検証不能回数を再起動後も維持、Nu生message非保存、candidateから再開。 |

## OP-GEN-007 合格結果を版登録する

| 項目 | 契約 |
| --- | --- |
| Trigger | `nu_passed` candidateと`registering_version` job。 |
| Precondition | current token、job non-terminal、candidate digest/bytes一致。 |
| Main flow | `new_content`はtopicを初期topicとしてcontentと最初の版を作る。`revision`は固定content/sourceの新版を作る。どちらも非公開・未承認。成功時はattemptを消費済み`attempts_consumed + 1`として確定する。 |
| Idempotency | job IDをregistration keyとし、既存登録は同じcontent/version IDを返す。COMMIT応答を失った場合は再送前にjob ID登録結果を照会する。 |
| Transaction | content/version作成、attempt/job success、結果ID、candidate削除を同じPostgreSQL transaction。 |
| Error | BEGIN/statement失敗または既知rollbackは通常の一時DB障害として、attemptを`running`、candidateを保持し、`registration_failures`を増やして5/15/60/300秒（以後300秒上限）のbackoff後に同じjob IDで登録だけを再開する。leaseは待機中に解放し、jobは`registering_version`、`next_action_at`を保持する。COMMIT送信後の接続断・timeoutは結果不明としてfailure countや別状態を推測更新せず、lease期限後にjob、candidate、job ID登録結果を同じsnapshotで照合する。commit済み組なら既存successを採用し、rollback組ならその時点で通常backoffへ移る。照会不能は再照合し、組合せ不整合は永続`integrity_state=quarantined`として隔離・alertし、claim・中断・自動登録を止める。通常回復は回数上限を設けず、5回連続または最初の登録失敗から30分でalertし、成功、管理中断、永続的不変条件違反まで継続する。source所属不一致など不変条件違反はattemptを消費済み`failed`、candidateを削除し、jobを`version_registration_invalid`で`failed`としてLLM再生成しない。 |
| Test oracle | BEGIN/statement失敗・既知rollbackで版/job成功0、COMMIT適用後の応答喪失で照合から既存success/同じresult IDs、rollback後の応答喪失で登録0・candidate保持からbackoff、照会不能でcounter不変・再送0、不整合組で永続隔離・alert・追加版0・通常操作0を確認する。operator recoveryは登録済み一致→success、未登録かつcandidate整合→登録再開、未登録かつcandidateなし→failedだけを許し、それ以外は全行不変で隔離継続。通常回復ではbackoff前claim 0、待機中leaseなし、5回・30分alert、長期回復後も版1件、normal jobのcancelでcandidate削除、公開版不変、初回失敗では空content 0。 |

全結果のattempt status、消費数、job遷移、candidate処分、安定codeは[結果分類matrix](outcome-matrix.md)を正本とする。

## OP-GEN-008 保守・reconcile

| 項目 | 契約 |
| --- | --- |
| Trigger | 定期workerおよびServer起動後の通常worker loop。 |
| Main flow | lease期限切れ、retry期限、外部deadline、terminal jobの残留candidateをDB状態から回復する。COMMIT不整合は永続隔離し、operator用の非HTTP recovery commandだけが整合条件を再証明して成功確定・登録再開・安全な失敗確定のいずれかへ移す。 |
| Constraint | 起動イベントだけで全runningを変更せず、sealed履歴や入力を削除しない。隔離jobをclaim・中断・自動修復しない。 |
| Test oracle | 多worker同時reconcileで一つだけclaim、terminal candidate回収、active candidate非削除、隔離の再起動後保持、operator recoveryの3許可分岐とその他不変。 |

## OP-GEN-009 隔離jobをoperator recoveryする

| 項目 | 契約 |
| --- | --- |
| Trigger | 隔離alertを調査したoperatorが、Backendの非HTTP管理commandを手動実行する。定期worker、管理画面、公開HTTPからは呼べない。 |
| Clean Architecture境界 | 専用operatorは外部actorである。`cmd`の一回実行entrypointは設定済みrepository adapterとoperator recovery usecaseを組み立て、process引数の`job_id` / `confirm_job_id`文字列をそのままusecaseへ渡すだけとする。UUID、同値、隔離状態、許可分岐の検証はusecaseがdomain規則を適用して行い、PostgreSQL型・SQL・専用DB roleはrepository adapterへ閉じ込める。`cmd`は結果を選ばず、業務行を直接更新しない。 |
| 実行者制限 | production DBへ接続できる専用operator identityだけを許可する。通常Server/workerのruntime identity、Browser、生成HTML、通常CIからは起動できない。OS/process起動権限とDB roleの両方で分離する。 |
| Input | `job_id` UUIDと、誤対象防止のため同じUUIDを再入力する`confirm_job_id`。不一致、非UUID、非quarantined jobはDB更新前に拒否する。operatorがsuccess/retry/failの結果を指定する入力は持たない。 |
| Main flow | job rowをlockし、同じrepeatable-read snapshotと一transactionでjob、current attempt、candidate、FEAT-003 job ID登録結果を再読取りする。状態から(a)登録済み一致、(b)未登録＋candidate整合、(c)未登録＋candidateなしを自動導出し、[状態・永続化契約](state-and-persistence.md)の許可遷移だけを実行する。 |
| Output | stdoutへ一行JSONで`job_id`、`previous_integrity_state`、`outcome`（`succeeded` / `registration_resumed` / `failed` / `no_change`）、安全な`code`、`occurred_at`だけを返す。HTML、topic、指示、SQL、生error、version digest、Secretを返さない。成功更新はexit 0、検証済みno-opはexit 2、基盤障害はexit 1。 |
| No-op / failure | 照会不能、登録版とcandidateの不一致、確認ID不一致、対象なし、非隔離、許可以外の組合せでは業務行を一切変更しない。transaction/COMMIT結果が不明なら成功を表示せずexit 1とし、再実行時に同じ証明をやり直す。 |
| Audit | 実行identity、job ID、開始・終了時刻、導出outcome、安全なcode、変更行数をappend-only監査logへ記録する。入力・HTML・生errorは記録しない。監査記録失敗時は業務transactionを開始しない。 |
| Test oracle | runtime identityからの拒否、確認ID不一致、対象なし、非隔離、3許可分岐、照会不能・不一致no-op、同時実行一方だけ更新、COMMIT応答喪失後の再実行、safe JSON/監査秘匿を確認する。 |
