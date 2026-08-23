# FEAT-002 DB schema

## 所有とmigration

FEAT-002は生成要求、試行履歴、検証済みHTML候補、および許可済み管理者によるsubscription認証操作の安全な監査記録を所有する。既存migration runnerの正本順は`001_admin_auth_schema`、`002_admin_session_csrf_ciphertext`、`003_generation_request_schema`である。認証監査は固定version **`004_codex_authentication_audit_schema`** として追加し、`003`の後に昇順で一度だけ適用する。監査tableは個人・管理session・外部identityを示す主体列を持たず、不透明な認証試行と値を含まないeventだけを記録する。[CR-003](../design-change-requests/CR-003.md)は解消済みであり、`003_generation_request_schema`はすでに適用済みのdatabaseを含め、変更・再適用しない。

### `004_codex_authentication_audit_schema` の適用・復旧契約

既存migration runnerは`001`、`002`、`003`、`004_codex_authentication_audit_schema`の順に、各versionを独立した明示transactionで適用する。`004`の前提は`003`までが同じrunnerで適用済み、または未適用ならこの順で先に適用されることである。`004`は既存tableを変更せず、`codex_authentication_audit_events`、その時系列index、試行付きeventのpartial unique indexを**同一transaction**で作成してから、同じtransaction内で`schema_migrations`へ`004_codex_authentication_audit_schema`を記録する。主体列、外部account識別子、本人照合結果、管理session IDは追加しない。

DDL、index作成、またはmigration記録のいずれかが失敗・中断した場合、そのtransactionはrollbackし、監査table、二つのindex、`schema_migrations`の`004`記録を残さない。復旧時はDDLを手修正せずmigration runnerを再実行し、未記録の`004`を最初から適用する。commit成否を呼出し側が確定できない障害後も、runnerは`schema_migrations`を照会して、記録済みならDDLを再実行せず成功扱い、未記録なら`004`を再試行する。従って`001`〜`003`だけが適用済みの既存databaseは前方互換に`004`を追加でき、既存の生成・管理sessionのtable、行、制約、migration versionを変更しない。down migrationおよび監査行の削除operationは提供しない。復旧はこの前方migrationとtransaction rollbackだけを用い、保持・削除方針の変更は別途承認されたmigrationで扱う。

実装はmigration runnerの承認済み一覧へこの固定versionを追加し、実PostgreSQL integrationで、(a) `001`〜`004`の順序、(b) `003`適用済みdatabaseへの`004`追加、(c) `004`のDDLまたはmigration記録失敗時にtable・両index・migration記録が残らないこと、(d) 成功後の再実行で`004`のDDLを再実行しないこと、を検証する。Task Breakdownはこのmigration追加、runner順序、rollback/retry integrationを同じ永続化Taskの受入れ条件へ写す。これらはHTTP、画面、認可方針を変更しない。

候補を合格済み版へ採用するtable、コンテンツtable、公開状態は作成しない。`source_version_id`はFEAT-003所有の安定UUIDを論理参照するため、現時点では外部FKを作成しない。修正生成の開始時に`VersionSource`が参照可能な合格済み版かを検証する。

## Table

| table | rowの意味 | 主な制約 |
| --- | --- | --- |
| `generation_requests` | 一つの初回または修正生成の最終記録 | `state`は`running`、`completed_succeeded`、`completed_failed`。`kind`に応じて初回のtopicまたは修正元versionを必須にする。 |
| `generation_attempts` | 一回の外部取得と形式検証の結果 | `(generation_request_id, attempt_number)`は一意。番号は1〜4。成功・失敗の内容整合をCHECKする。 |
| `generated_html_candidates` | 最初に形式合格した不変HTML | 生成要求と1対0..1。空HTMLを禁止し、生成後に更新・削除するFEAT-002 operationを持たない。 |
| `codex_authentication_audit_events` | 許可済み管理者が開始したsubscription認証control-planeの安全な事象記録 | credential、URL、device user code、token、provider/CLI詳細、個人・session・外部identityを示す列を持たない。event codeは許可集合だけ。 |

### `generation_requests`

| column | type | null | 規則 |
| --- | --- | --- | --- |
| `id` | UUID | no | applicationが生成する主キー。 |
| `kind` | TEXT | no | `initial`または`revision`。 |
| `topic` | TEXT | conditional | `initial`ではtrim後に空でない。`revision`ではNULL。 |
| `instructions` | TEXT | yes | 任意の追加指示。`revision`ではtrim後に空でない。 |
| `source_version_id` | UUID | conditional | `revision`では必須、`initial`ではNULL。FEAT-003のversion IDを論理参照する。 |
| `state` | TEXT | no | 上記の3状態のみ。 |
| `final_failure_code` | TEXT | conditional | `completed_failed`時だけ`generation_unavailable`または`invalid_html`。 |
| `final_failure_summary` | TEXT | conditional | `completed_failed`時だけ安全な要約。 |
| `created_at` | TIMESTAMPTZ | no | Server clockで記録。 |
| `completed_at` | TIMESTAMPTZ | yes | 完了状態時だけ記録。 |

`kind = initial`は`topic IS NOT NULL AND btrim(topic) <> '' AND source_version_id IS NULL`、`kind = revision`は`topic IS NULL AND source_version_id IS NOT NULL AND instructions IS NOT NULL AND btrim(instructions) <> ''`を満たす。完了成功はfailure fieldがNULL、完了失敗は両failure fieldが非NULL、`running`は`completed_at`とfailure fieldがNULLでなければならない。

### `generation_attempts`

| column | type | null | 規則 |
| --- | --- | --- | --- |
| `id` | UUID | no | applicationが生成する主キー。 |
| `generation_request_id` | UUID | no | `generation_requests(id)`へのFK。 |
| `attempt_number` | SMALLINT | no | 1〜4の連番。 |
| `outcome` | TEXT | no | `succeeded`または`failed`。 |
| `failure_code` | TEXT | conditional | failed時だけ`generation_unavailable`または`invalid_html`。 |
| `failure_summary` | TEXT | conditional | failed時だけ安全な要約。 |
| `started_at` | TIMESTAMPTZ | no | 外部呼出し前に記録。 |
| `completed_at` | TIMESTAMPTZ | no | 試行結果確定時に記録。 |

成功試行はfailure fieldを持たず、失敗試行は両failure fieldを持つ。`completed_at >= started_at`をCHECKする。request FKは`ON DELETE RESTRICT`であり、本Featureに削除operationはない。

### `generated_html_candidates`

| column | type | null | 規則 |
| --- | --- | --- | --- |
| `id` | UUID | no | FEAT-003/005へ渡す不透明で安定した候補ID。 |
| `generation_request_id` | UUID | no | `generation_requests(id)`への一意なFK。 |
| `html` | TEXT | no | 形式検証に合格した空でない完全HTMLだけ。 |
| `validated_at` | TIMESTAMPTZ | no | HTML validatorの合格時刻。 |
| `created_at` | TIMESTAMPTZ | no | 候補確定時刻。 |

候補はappend-onlyである。repositoryは候補HTMLに対するUPDATE/DELETEを発行せず、migrationでUPDATE/DELETEを拒否するtriggerも作成する。候補を返す管理HTTPはHTML本文を含めない。将来の保持・削除方針を変更する場合は、FEAT-003の採用後ライフサイクル設計と明示的に整合させ、triggerを変更するmigrationを追加する。

### `codex_authentication_audit_events`

| column | type | null | 規則 |
| --- | --- | --- | --- |
| `id` | UUID | no | applicationが生成する主キー。 |
| `authentication_attempt_id` | UUID | yes | Backend発行でbrokerへ渡す不透明な相関ID。URL/code/credentialではない。開始前の`reauth_required`など試行に紐付かないeventではNULL。 |
| `event_code` | TEXT | no | `started`、`completed`、`expired`、`cancelled`、`failed`、`interrupted`、`logout`、`reauth_required`だけ。 |
| `safe_classification` | TEXT | yes | provider/CLI本文を含まない短い安全分類だけ。 |
| `occurred_at` | TIMESTAMPTZ | no | Server clockで記録。 |

URL、device user code、credential、OAuth authorization code、access token、refresh token、credential file/path、CLI出力、Google `sub`、許可メール、管理session ID、外部account ID、本人照合結果を列・JSON・監査ログに保存してはならない。個人単位の追跡、保持期間、削除jobは本Featureに導入しない。将来、監査保持を変更する場合は別途承認されたDecisionとmigrationで扱う。

Backendのreconcileは`(authentication_attempt_id, event_code)`を冪等keyとする。同じoutbox eventを再取得しても、commit済みの同一keyは監査記録済みとして成功扱いにし、brokerへのacknowledgeだけを再試行する。したがってDB commit後のack失敗、Backend再起動、brokerの再配信は監査行を増やさずoutboxを回収できる。

## DDL相当

```sql
CREATE TABLE generation_requests (
  id UUID PRIMARY KEY,
  kind TEXT NOT NULL CHECK (kind IN ('initial', 'revision')),
  topic TEXT,
  instructions TEXT,
  source_version_id UUID,
  state TEXT NOT NULL CHECK (state IN ('running', 'completed_succeeded', 'completed_failed')),
  final_failure_code TEXT CHECK (final_failure_code IN ('generation_unavailable', 'invalid_html')),
  final_failure_summary TEXT,
  created_at TIMESTAMPTZ NOT NULL,
  completed_at TIMESTAMPTZ,
  CHECK (
    (kind = 'initial' AND topic IS NOT NULL AND btrim(topic) <> '' AND source_version_id IS NULL)
    OR (kind = 'revision' AND topic IS NULL AND source_version_id IS NOT NULL
      AND instructions IS NOT NULL AND btrim(instructions) <> '')
  ),
  CHECK (
    (state = 'running' AND completed_at IS NULL AND final_failure_code IS NULL AND final_failure_summary IS NULL)
    OR (state = 'completed_succeeded' AND completed_at IS NOT NULL
      AND final_failure_code IS NULL AND final_failure_summary IS NULL)
    OR (state = 'completed_failed' AND completed_at IS NOT NULL
      AND final_failure_code IS NOT NULL AND final_failure_summary IS NOT NULL)
  )
);

CREATE TABLE generation_attempts (
  id UUID PRIMARY KEY,
  generation_request_id UUID NOT NULL REFERENCES generation_requests(id) ON DELETE RESTRICT,
  attempt_number SMALLINT NOT NULL CHECK (attempt_number BETWEEN 1 AND 4),
  outcome TEXT NOT NULL CHECK (outcome IN ('succeeded', 'failed')),
  failure_code TEXT CHECK (failure_code IN ('generation_unavailable', 'invalid_html')),
  failure_summary TEXT,
  started_at TIMESTAMPTZ NOT NULL,
  completed_at TIMESTAMPTZ NOT NULL CHECK (completed_at >= started_at),
  UNIQUE (generation_request_id, attempt_number),
  CHECK (
    (outcome = 'succeeded' AND failure_code IS NULL AND failure_summary IS NULL)
    OR (outcome = 'failed' AND failure_code IS NOT NULL AND failure_summary IS NOT NULL)
  )
);

CREATE TABLE generated_html_candidates (
  id UUID PRIMARY KEY,
  generation_request_id UUID NOT NULL UNIQUE REFERENCES generation_requests(id) ON DELETE RESTRICT,
  html TEXT NOT NULL CHECK (html <> ''),
  validated_at TIMESTAMPTZ NOT NULL,
  created_at TIMESTAMPTZ NOT NULL
);

CREATE FUNCTION reject_generated_html_candidate_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'generated HTML candidates are immutable';
END;
$$;

CREATE TRIGGER generated_html_candidates_immutable
BEFORE UPDATE OR DELETE ON generated_html_candidates
FOR EACH ROW EXECUTE FUNCTION reject_generated_html_candidate_mutation();

CREATE INDEX generation_attempts_request_number_idx
  ON generation_attempts (generation_request_id, attempt_number);
CREATE INDEX generation_requests_source_created_idx
  ON generation_requests (source_version_id, created_at DESC);
```

`004_codex_authentication_audit_schema`は以下のDDLを含む。table、二つのindex、migration記録は、上記のとおり分割しない一つのtransactionで適用する。

```sql

CREATE TABLE codex_authentication_audit_events (
  id UUID PRIMARY KEY,
  authentication_attempt_id UUID,
  event_code TEXT NOT NULL CHECK (event_code IN (
    'started', 'completed', 'expired', 'cancelled', 'failed', 'interrupted', 'logout', 'reauth_required'
  )),
  safe_classification TEXT,
  occurred_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX codex_authentication_audit_events_occurred_idx
  ON codex_authentication_audit_events (occurred_at DESC);
CREATE UNIQUE INDEX codex_authentication_audit_events_attempt_event_uq
  ON codex_authentication_audit_events (authentication_attempt_id, event_code)
  WHERE authentication_attempt_id IS NOT NULL;
```

## Access map and transaction boundary

| operation | read | write | transaction |
| --- | --- | --- | --- |
| `create_generation_request` | 修正時だけsource version、mutation guardの管理session | session idle期限、request、admit済みattempt、成功時candidate | T1でidle期限とrequest作成、T2で途中失敗、T3で成功確定を行う。T4はshutdown先行ならrequest-only、admit済みshutdown中断または4回目通常失敗ならattempt付きで最終失敗を確定する。 |
| `get_generation_request` | request、attempt、candidate metadata | なし | 読取り専用。 |
| 管理者Codex認証control-plane | 許可メールに基づく管理session/Origin/CSRF、broker安全状態、未完了試行の安全な相関ID | 監査event | broker呼出しとcredentialはDB transaction外。開始はbroker呼出し前に記録し、broker outboxの終端eventを定期reconcileして一意制約で一回だけ追加する。監査は認証試行と値を含まないeventだけを保存する。 |

外部Codex呼出しの間、DB transactionを開いたままにしない。T1はFEAT-001の管理mutation guardが更新するsession idle期限とrequest作成の単一transactionである。T3の成功確定は「成功attempt、candidate、request state」の単一transactionとする。T4の最終失敗確定には二形態がある。shutdown先行でbrokerが`shutdown_rejected`を返した場合は、外部interaction、broker process/registry event、`generation_attempts`行を作らず、「request stateだけ」のrequest-only T4で終端化する。admit済みattemptがshutdownで中断された場合は、外部interactionに対応するfailed attemptを一件だけINSERTし、「failed attempt、request state」のattempt付きT4で終端化する。4回目の通常失敗も後者と同じattempt付きT4である。二形態ともcommit後にretryを開始せず、POSTは422へ収束する。途中の失敗attemptはT2で次試行前に確定し、障害後も履歴として残る。
