# FEAT-002 状態・永続化契約

## 正本となる状態機械

### leaseとfencing token

`lease`は、あるworkerが一つの生成jobを処理してよいことをDB上で示す**期限付きの所有権**である。workerはclaim時に`lease_owner`、`lease_expires_at`、単調増加する`fencing_token`を条件更新で取得し、処理中はheartbeatで期限だけを延長する。process停止や通信断でheartbeatが止まれば期限切れとなり、別workerが新しいtokenで回収できる。

lease期限切れは、古いworkerや外部要求が停止した証明ではない。すべてのattempt、candidate、job、版登録更新は取得時のtoken一致を条件とし、回収後に到着した古いworkerのLLM、Checker、版登録結果を拒否する。LiteLLM呼出し開始済みで結果が不明な場合は、旧要求deadlineまで再送せず`awaiting_external_deadline`として扱う。

| 状況 | 有効な処理主体 | 許可する処理 |
| --- | --- | --- |
| lease有効・token一致 | 現owner worker | heartbeat、現在stageの条件更新 |
| lease期限切れ | なし | 新workerによる新tokenでの回収 |
| 回収後の旧token | 旧worker | DB更新・candidate採用・版登録結果採用をすべて拒否 |
| 管理中断後 | なし | 外部停止を試みても遅延結果は不採用 |

### job status

| status | 意味 | 次に進める状態 |
| --- | --- | --- |
| `queued` | 受付済み。まだ業務試行を開始していない。 | `generating`、`cancelled` |
| `generating` | 現在の業務試行でrevision source再読取り中、LiteLLM呼出し前、または呼出し中。一時的なsource読取り回復待ちでは同じattemptを維持する。 | `validating`、`generation_retry_wait`、`awaiting_external_deadline`、`failed`、`cancelled` |
| `awaiting_external_deadline` | 呼出し開始済みだが所有workerを失い、結果が不明。再送せずdeadlineを待つ。 | `generation_retry_wait`、`failed`、`cancelled` |
| `validating` | 前段検査合格payloadをNuで検証中。 | `registering_version`、`validation_retry_wait`、`generation_retry_wait`、`failed`、`cancelled` |
| `validation_retry_wait` | 同じpayload・同じ業務試行でNu再検証を待つ。 | `validating`、`failed`、`cancelled` |
| `generation_retry_wait` | 消費済み試行の後、新しい業務試行を待つ。 | `generating`、`cancelled` |
| `registering_version` | Nu合格payloadをFEAT-003へ原子的登録中。 | `succeeded`、`failed`、`cancelled` |
| `succeeded` | コンテンツ・版登録とjob/attempt成功が確定済み。terminal。 | なし |
| `failed` | 自動処理または基盤回復が終了し、安全な最終理由が確定済み。terminal。 | なし |
| `cancelled` | 管理者中断が永続確定済み。terminal。 | なし |

`succeeded`、`failed`、`cancelled`のうち最初に条件付き更新で確定した一つだけを有効とする。terminal後の更新、試行作成、版登録、候補採用を拒否する。

### attempt status

`running`、`succeeded`、`failed`、`outcome_unknown`、`cancelled`を持つ。試行番号はjobごとに1から4で単調増加し、再利用しない。`outcome_unknown`は外部service処理済みを断定せず、その可能性を除外できない消費済み試行を表す。

## Migration

FEAT-002はFEAT-001の`001_admin_auth_schema`、`002_admin_session_csrf_ciphertext`後に`003_generation_schema`を所有し、migration runnerの明示順を`001`→`002`→`003_generation_schema`とする。

`003_generation_schema`はFEAT-001と同じ`schema_migrations`契約を使い、三表、制約、index、適用記録を一つのtransactionで作る。失敗時は全DDLと適用記録をrollbackする。既存生成データはないためbackfillを作らない。

`content_id`、`source_version_id`、`result_content_id`、`result_version_id`はFEAT-003所有entityへの**論理参照UUID**であり、FEAT-002 migrationから未設計のFEAT-003 tableへ物理外部キーを張らない。所属・存在・登録結果はFEAT-003 typed portとOP-GEN-002/005/007の同一transactionで検証する。これによりgeneration schemaは単独で適用可能だが、FEAT-003 portがcurrentになるまでrevision受付と生成成功確定は有効化しない。将来、FEAT-003が物理FKを提供する場合は、双方のOwnerが削除規則とmigration順を承認した別migrationで追加し、本migrationを遡及変更しない。

## `generation_jobs`

| column | 型・NULL | 制約・用途 |
| --- | --- | --- |
| `id` | UUID NOT NULL | primary key。公開する不透明ID。 |
| `idempotency_key` | UUID NOT NULL | 操作単位識別子。UNIQUE。 |
| `kind` | TEXT NOT NULL | `new_content` / `revision`。 |
| `content_id` | UUID NULL | revision対象。new_content受付時はNULL。 |
| `source_version_id` | UUID NULL | revisionの不変修正元。 |
| `topic` | TEXT NOT NULL | 1–500 code point、2 KiB以下、改行なし。 |
| `presentation_instruction` | TEXT NULL | 4,000 code point、16 KiB以下。 |
| `correction_instruction` | TEXT NULL | revisionではNOT NULL、4,000 code point、16 KiB以下。 |
| `input_digest` | BYTEA NOT NULL | 正規化field境界を含むSHA-256。32 byte。 |
| `prompt_template_version` | TEXT NOT NULL | 全自動試行で固定。 |
| `status` | TEXT NOT NULL | 上記job statusのCHECK。 |
| `integrity_state` | TEXT NOT NULL | `normal` / `quarantined`。通常は`normal`。COMMIT再照合で原子的な組を証明できない場合だけ`quarantined`。 |
| `quarantine_reason` / `quarantined_at` | TEXT / TIMESTAMPTZ NULL | `integrity_state=quarantined`のときだけ、安定code `version_registration_inconsistent`と検出時刻を必須にする。生SQLやHTMLは保存しない。 |
| `attempts_started` | SMALLINT NOT NULL | 0–4。試行記録の通番。試行INSERTと同一transactionで増やす。 |
| `attempts_consumed` | SMALLINT NOT NULL | 0–4。成功または消費対象の失敗として確定した業務試行数。attempt終了と同一transactionで増やす。 |
| `next_action_at` | TIMESTAMPTZ NULL | retry/deadline/claim可能時刻。 |
| `lease_owner` | TEXT NULL | worker instanceの不透明ID。 |
| `lease_expires_at` | TIMESTAMPTZ NULL | PostgreSQL時刻を正とする。 |
| `fencing_token` | BIGINT NOT NULL | claim・中断で単調増加。0以上。 |
| `terminal_code` / `terminal_summary` | TEXT NULL | failed/cancelledの安定codeと安全な要約。 |
| `result_content_id` / `result_version_id` | UUID NULL | succeededで両方必須。 |
| `cancel_requested_at` | TIMESTAMPTZ NULL | 中断要求の確定時刻。 |
| `created_at` / `updated_at` / `completed_at` | TIMESTAMPTZ | 受付、最終更新、terminal時刻。 |

`new_content`は受付中の`content_id/source_version_id`がNULL、`revision`は両方NOT NULLとする。revisionでは同じ`content_id`のnon-terminal jobを一つに制限するpartial unique indexを置く。`idempotency_key`再利用時は`input_digest`、kind、対象IDが一致する場合だけ既存jobを返し、不一致は`idempotency_key_reused`とする。claim用に`status, next_action_at, lease_expires_at` index、履歴用に`created_at DESC, id DESC` indexを置く。

## `generation_attempts`

| column | 型・NULL | 制約・用途 |
| --- | --- | --- |
| `id` | UUID NOT NULL | primary key。 |
| `job_id` | UUID NOT NULL | generation_jobs参照、ON DELETE RESTRICT。 |
| `attempt_no` | SMALLINT NOT NULL | 1–4、`UNIQUE(job_id, attempt_no)`。 |
| `status` | TEXT NOT NULL | attempt statusのCHECK。 |
| `consumes_business_attempt` | BOOLEAN NOT NULL | 成功、rate limit、service failure、HTML不合格、結果不明、版登録不変条件違反ではtrue。source read失敗、client auth/request拒否、Checker基盤障害、cancelではfalse。 |
| `retry_hint_code` / `retry_template_version` | TEXT NULL | DEC-FEAT-016の安全な修正指示。 |
| `external_call_id` | UUID NULL | 外部LiteLLM呼出しの相関用。冪等性・結果照会には使わない。 |
| `external_call_started_at` / `external_deadline_at` | TIMESTAMPTZ NULL | 結果不明区間の境界。 |
| `result_code` / `safe_summary` | TEXT NULL | 安定分類と管理者向け要約。 |
| `source_read_failures` | SMALLINT NOT NULL | 0–5。revision source payloadの一時読取り失敗。5回目で非消費のterminal failureにする。new contentでは0。 |
| `output_digest` | BYTEA NULL | 取得できた原文のSHA-256。本文復元不可。 |
| `output_bytes` | INTEGER NULL | 完全に取得できた場合だけ0–1,048,576。上限超過で中断した場合はNULL。 |
| `input_tokens` / `output_tokens` / `total_tokens` | BIGINT NULL | providerが安全に返したusage。請求の正本ではない。 |
| `external_stop_attempted_at` | TIMESTAMPTZ NULL | 管理中断後に当該外部callのcontext cancel/切断を試みた時刻。停止完了を意味しない。 |
| `late_result_discarded_at` / `late_result_stage` | TIMESTAMPTZ / TEXT NULL | 中断後に返った結果を不採用にした時刻と`llm`/`checker`/`version_registration`。本文は保存しない。 |
| `started_at` / `completed_at` | TIMESTAMPTZ | 試行時刻。 |

生provider error、Nu message、不合格HTML、完成済みrequestは保存しない。attemptはjob terminal後も入力スナップショットと同じ非公開履歴ライフサイクルで保持する。

## `generation_candidates`

| column | 型・NULL | 制約・用途 |
| --- | --- | --- |
| `job_id` | UUID NOT NULL | primary key、generation_jobs参照。jobごとに一つ。 |
| `attempt_id` | UUID NOT NULL | generation_attempts参照、UNIQUE。 |
| `stage` | TEXT NOT NULL | `awaiting_nu` / `nu_passed`。 |
| `html` | TEXT NOT NULL | UTF-8、`octet_length <= 1048576`。外部到達不能。 |
| `digest` | BYTEA NOT NULL | SHA-256、32 byte。 |
| `byte_count` | INTEGER NOT NULL | 1–1,048,576、`octet_length(html)`と一致。 |
| `checker_failures` | SMALLINT NOT NULL | 0–5。検証不能が確定するたびに増やし、5で回復終了。HTML不合格回数ではない。 |
| `registration_failures` | INTEGER NOT NULL | 0以上。版登録の一時DB障害が確定するたびに増やし、登録成功まで保持する。 |
| `registration_first_failed_at` | TIMESTAMPTZ NULL | 最初の版登録一時障害時刻。`registration_failures > 0`で必須とし、30分alertの基準にする。 |
| `created_at` / `validated_at` | TIMESTAMPTZ | 一時payloadの寿命。 |

候補はNu判定待ちと版登録回復だけに使う。Nu不合格、job中断、Checker回復上限到達、版登録成功、版登録不変条件違反で削除する。版登録の一時障害では削除せず`registration_failures`とjobの`next_action_at`を更新する。terminal jobに候補を残さないCHECKはtable間で表現できないため、同一transactionの不変条件とintegration testで強制し、保守reconcilerがterminal jobの残留候補を削除する。

## 原子的更新

1. **受付:** input正規化、job INSERT、冪等性競合の既存job照合を一transactionで行う。invalid inputでは何も保存しない。
2. **claim:** `FOR UPDATE SKIP LOCKED`相当でclaim可能jobを選び、lease、fencing token、statusを一transactionで更新する。
3. **試行開始とrevision source再読取り:** jobのcurrent tokenとnon-terminalを条件にattempt INSERTと`attempts_started + 1`を同時実行する。revisionは同じattemptで固定sourceを再読取りする。一時障害1–4回目はattemptを`running`・非消費のまま`source_read_failures + 1`、`next_action_at`、lease解放を一transactionで確定する。5回目または永続的不変条件違反はattempt/jobを非消費の`failed`にし、candidateを持たない。
4. **外部呼出し直前:** revision source再読取り成功後に`external_call_id`、`external_call_started_at`、`external_deadline_at`をcommitしてからHTTP送信する。
5. **候補保存:** stream完了・前段検査合格後、attemptとjobのcurrent tokenを条件にcandidateを保存して`validating`へ進める。
6. **試行失敗:** attempt終了、`consumes_business_attempt`、必要な`attempts_consumed + 1`、candidate削除、次状態と`next_action_at`またはjob failedを一transactionで確定する。
7. **版登録:** FEAT-003のcontent/version作成、attempt succeededと`consumes_business_attempt=true`、`attempts_consumed + 1`、job succeeded、結果ID設定、candidate削除を同じPostgreSQL transactionで行う。`job_id`を登録冪等性keyとする。BEGIN/statement失敗・既知rollbackでは成功状態を一切確定せず、別の短いtransactionでcandidateの`registration_failures + 1`、初回だけ`registration_first_failed_at`、jobの`next_action_at`、lease解放をcurrent token条件でcommitする。COMMIT結果不明ではこのfailure更新を行わず、DBに残った原子的な組を再照合する。
8. **中断:** `integrity_state=normal`かつnon-terminalを条件にjobを`cancelled`にし、`cancel_requested_at/completed_at`を設定してtokenを増やし、candidateを削除し、current attemptを`consumes_business_attempt=false/cancelled`にする。成功commitが先なら中断は既存succeededを返す。`quarantined`は通常の中断対象にせず、candidate・FEAT-003登録結果・job/attemptを変更しない。
9. **隔離とoperator回復:** COMMIT再照合の不整合検出はjobをrow lockし、`integrity_state=quarantined`、reason、時刻、lease解放を一transactionで確定する。隔離中はclaim・中断・自動reconcileによる業務更新を拒否する。operator用の非HTTP recovery commandは同じsnapshotとtransactionでjob/candidate/FEAT-003 job ID登録結果を再検証し、(a) 登録あり・登録版のcontent/source/digestがcandidateと一致する場合はそのresult IDsでattempt/jobを`succeeded`、candidate削除、隔離解除、(b) 登録なし・整合candidateありの場合は隔離解除、`registering_version`、`next_action_at=DB now`として登録回復へ戻す、(c) 登録なし・candidateなしで版が作られていないことを証明できる場合だけattempt/jobを`version_registration_invalid`で`failed`、隔離解除する。この3条件以外、照会不能、登録版とcandidateの不一致では何も変更せず隔離を維持する。

全workerの業務状態更新は`job_id + current status + fencing_token`を条件にし、0 row更新を所有権喪失として扱う。時刻はPostgreSQL `CURRENT_TIMESTAMP`を正とする。例外として、中断済みjobの同一attemptへ`external_stop_attempted_at`または未設定の`late_result_discarded_at/stage`だけを追記できる。この監査追記はjob/attempt status、結果、消費数、candidate、版を変更できず、重複追記を冪等にする。

## claim対象と再開点

| 永続状態 | claim可能条件 | 再開する操作 |
| --- | --- | --- |
| `queued` | leaseなし | OP-GEN-005。新しいattemptを作る。 |
| `generating` | `next_action_at`到達またはlease期限切れ | call-start前は同じattemptでrevision source再読取りまたはrequest組立てを再開し、開始済みは`awaiting_external_deadline`へ移す。 |
| `awaiting_external_deadline` | `next_action_at`到達 | current attemptを`outcome_unknown`として消費し、残り枠に応じretryまたはfailed。 |
| `generation_retry_wait` | `next_action_at`到達 | OP-GEN-005。次のattemptを作る。 |
| `validating` | candidateあり、lease期限切れ | OP-GEN-006。同じcandidateを検証する。 |
| `validation_retry_wait` | candidateあり、`next_action_at`到達 | OP-GEN-006。同じcandidateを再検証する。 |
| `registering_version` | `integrity_state=normal`、`nu_passed` candidateあり、lease期限切れまたは`next_action_at`到達 | OP-GEN-007。同じjob IDで版登録を再開する。 |

`succeeded`、`failed`、`cancelled`および`integrity_state=quarantined`はclaimしない。候補と状態の組合せが表に一致しない場合は、新規外部呼出しで補正せず不変条件違反として隔離・通知する。

## 回復

- lease期限内は他workerが更新しない。heartbeatは10秒、leaseは30秒。
- `external_call_started_at IS NULL`なら新しいtokenで同じattemptを回復できる。
- revision sourceの一時読取り失敗は同じattempt、同じcontent/source IDで回復し、LLM送信・業務試行消費を行わない。5回目も所属判定を完了できなければ非消費でjobを終了する。
- 呼出し開始済みなら再送せず`awaiting_external_deadline`へ進め、deadline後にattemptを`outcome_unknown`として消費する。
- `generation_candidates`があればLLMを呼ばず、stageに応じてNuまたは版登録から再開する。
- 版登録の一時DB障害ではcandidateを保持し、設定済みbackoff後に同じjob IDで登録だけを再実行する。自動回復回数には上限を設けず、成功、管理中断、永続的不変条件違反のいずれかで停止する。
- 版登録COMMIT結果不明では、lease期限後に同じsnapshotでjob status/result IDs、candidate有無、FEAT-003のjob ID登録結果を読む。`succeeded + 同じresult IDs + candidateなし + 登録あり`はcommit済み、`registering_version + result IDsなし + candidateあり + 登録なし`はrollback済みとして扱う。照会不能は送信せず再照合し、他の組合せは`integrity_state=quarantined`としてalertする。隔離中は中断を含む通常操作と自動更新を止め、上記operator回復transactionだけを許す。結果不明中は`registration_failures`と`registration_first_failed_at`を推測更新しない。
- `generation_retry_wait` / `validation_retry_wait`は`next_action_at`以後にclaimする。
- process起動イベントだけを理由にjob状態を一律変更しない。
