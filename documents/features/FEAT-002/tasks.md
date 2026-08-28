# FEAT-002 実装タスク — 解説HTMLの生成と失敗復旧

## 分割方針

画面を持つ価値は画面単位で分け、その画面が直接利用する公開HTTP API、usecase、DTO、error mapping、UI state、検証を同じTaskへ含める。画面から独立し複数画面が共有する永続基盤と非同期生成pipelineだけを非画面Taskとする。実装順は、全体基盤の後、他画面の遷移先となる詳細、詳細へ接続する履歴・新規、FEAT-003依存を持つ修正の順とする。

[API・sequence・flow設計](design/api-flows.md)のMermaid図と[画面間の動線](design/screen-specification.md#画面間の動線)をTask境界・動線依存の根拠とする。結合テストはBrowser画面から操作するE2Eだけとし、各Taskには[結合テスト仕様](design/integration-test-specification.md)から、そのTaskが成立させる画面動線のcase IDだけを割り当てる。

## Task一覧

| ID | 価値単位 | 含む画面／API | 依存 |
| --- | --- | --- | --- |
| TASK-002-01 | 生成状態の永続基盤 | 画面なし。DB、migration、状態機械、lease | FEAT-001 |
| TASK-002-02 | 生成処理詳細 | 詳細画面、detail API、cancel API | TASK-002-01、FEAT-001 |
| TASK-002-03 | 生成履歴 | 履歴画面、list API | TASK-002-02、FEAT-001 |
| TASK-002-04 | 新規生成 | 新規生成画面、create API | TASK-002-01、TASK-002-02、TASK-002-03、FEAT-001 |
| TASK-002-05 | 修正生成 | 修正生成画面、source metadata API、revision create API | TASK-002-01、TASK-002-02、FEAT-001、FEAT-003 |
| TASK-002-06 | 非同期生成pipeline | 画面なし。worker、外部LiteLLM client、Nu UDS、FEAT-003登録・回復 | TASK-002-01、TASK-002-03、TASK-002-04、TASK-002-05、FEAT-003 |

## TASK-002-01 生成状態の永続基盤を実装する

<!-- acceptance-owner: AC-TASK-002-01 -->

**目的:** 画面・HTTP接続と独立した生成job、attempt、candidateを、migration、状態機械、lease、fencing、終端競合の不変条件とともに永続化する。

**含む責務:** `003_generation_schema`、三entityの列・制約・index、FEAT-003への論理参照UUID、入力snapshot、最大4試行、retry/deadline、lease取得・heartbeat・期限切れ回収、token条件更新、transaction-scoped port。

**Out of Scope:** 公開HTTP、画面、外部LiteLLM通信、Nu実行、版登録の業務処理。

**受け入れ基準:**

- [状態・永続化契約](design/state-and-persistence.md)の三表、状態、制約、index、migration順、rollback、再適用を実PostgreSQLで再現し、FEAT-003 schemaなしでも単独適用できる。
- leaseを期限付き所有権として取得・更新・回収し、新token取得後の旧worker更新をすべて拒否する。
- 最大4のattempt番号、terminal一意性、active content排他、candidate寿命、入力不変性をDBとdomainの両方で強制する。
- migration、制約、競合、lease、token、transaction failureの検証をこのTask内で完了する。

**結合テスト:** なし。画面を所有しない永続基盤Taskであるため、PostgreSQL実環境検証をこのTaskで完了し、画面から永続化までを通すE2Eは画面・pipeline Taskが所有する。

## TASK-002-02 生成処理詳細画面とdetail・cancel APIを実装する

<!-- acceptance-owner: AC-TASK-002-02 -->

**目的:** 他の生成画面が合流するjob詳細を最初に成立させ、管理者が現在状態・試行履歴・安全な失敗を確認し、通常jobを中断できるようにする。

**含む責務:** 生成処理詳細画面、`GET /admin/api/generations/{id}`、`POST /admin/api/generations/{id}/cancel`、safe detail DTO、phase mapping、poll、cancel dialog、terminal競合、隔離表示、結果・再実行への条件付き導線。

**Out of Scope:** job作成画面、履歴一覧、生成HTML本文、operator recovery command、FEAT-005引渡し後の画面。

**受け入れ基準:**

- detail APIと画面がactive、retry、validating、saving、attention、terminal、not found、通信失敗を契約どおり区別する。
- normal non-terminalだけを中断でき、成功競合は成功を維持し、隔離jobは全業務行不変の409となる。
- poll失敗から業務状態を推測せず、前回表示、focus、live region、wide/medium/narrowの操作順を維持する。
- HTTP契約、usecase、PostgreSQL実環境、画面unit、detail/cancel E2EをこのTask内で完了する。

**検証項目（[結合テスト仕様](design/integration-test-specification.md)から）:**

| 結果ID | 検証項目 |
| --- | --- |
| `E2E-GEN-010-R01` | URLが示す生成処理の詳細画面が表示される。 |
| `E2E-GEN-010-R02` | 再読込み後も同じ生成処理詳細URLが表示される。 |
| `E2E-GEN-010-R03` | 現在状態に対応するphase名が表示される。 |
| `E2E-GEN-010-R04` | poll通信失敗後も直前の業務状態が表示される。 |
| `E2E-GEN-010-R05` | poll通信失敗時に再試行操作が表示される。 |
| `E2E-GEN-010-R06` | 通常の非終端状態で中断操作が表示される。 |
| `E2E-GEN-010-R07` | 中断操作後に確認dialogが表示される。 |
| `E2E-GEN-010-R08` | 中断成功後に中断済み状態が表示される。 |
| `E2E-GEN-010-R09` | 成功との競合後に先に確定した終端状態が表示される。 |
| `E2E-GEN-010-R10` | 隔離中に管理者対応が必要な説明が表示される。 |
| `E2E-GEN-010-R11` | 隔離中に`生成を中断`操作が表示されない。 |
| `E2E-GEN-010-R12` | 隔離中に`結果を確認`操作が表示されない。 |
| `E2E-GEN-010-R13` | 隔離中に再実行操作が表示されない。 |
| `E2E-GEN-010-R14` | 状態変化がlive regionから通知される。 |
| `E2E-GEN-010-R15` | narrow表示で横方向scrollが発生しない。 |

## TASK-002-03 生成履歴画面とlist APIを実装する

<!-- acceptance-owner: AC-TASK-002-03 -->

**目的:** 管理者が成功・失敗・中断を含む生成jobを安全に一覧し、詳細画面へ移動できるようにする。

**含む責務:** 生成履歴画面、`GET /admin/api/generations`、snapshot固定cursor、content filter、固定list DTO、empty・pagination・invalid cursor回復、詳細画面への動線。

**Out of Scope:** detail-onlyの指示・attempt、HTML本文、job状態変更、任意UUID入力によるfilter。

**受け入れ基準:**

- `created_at DESC, id DESC`とsnapshot境界を維持し、新着混入、cursor改変、filter不一致を契約どおり処理する。
- listは安全な固定metadataだけを返し、指示、attempt詳細、HTML、生error、Secretを返さない。
- wide/mediumはtable、narrowはcardとして同じ情報と詳細動線を提供する。
- list API、cursor、PostgreSQL、画面unit、empty/filter/pagination/detail遷移E2EをこのTask内で完了する。

**検証項目（[結合テスト仕様](design/integration-test-specification.md)から）:**

| 結果ID | 検証項目 |
| --- | --- |
| `E2E-GEN-020-R01` | 未認証時に管理ログイン画面が表示される。 |
| `E2E-GEN-020-R02` | ログイン失敗時に管理機能が表示されない。 |
| `E2E-GEN-020-R03` | ログイン失敗時に再試行操作が表示される。 |
| `E2E-GEN-020-R04` | 本人確認成功後に`/admin`が表示される。 |
| `E2E-GEN-020-R05` | 生成管理を開くと生成履歴画面が表示される。 |
| `E2E-GEN-020-R06` | 本人確認成功後に元の生成画面URLへ自動遷移しない。 |
| `E2E-GEN-021-R01` | 0件時に生成履歴のempty表示が表示される。 |
| `E2E-GEN-021-R02` | 0件時に`新しく生成`操作が表示される。 |
| `E2E-GEN-021-R03` | jobが新しい順に表示される。 |
| `E2E-GEN-021-R04` | 次page失敗後も取得済みjobが表示される。 |
| `E2E-GEN-021-R05` | 次page失敗時に再試行操作が表示される。 |
| `E2E-GEN-021-R06` | 改変cursor検出後に先頭更新の通知が表示される。 |
| `E2E-GEN-021-R07` | wide表示では履歴がtableとして表示される。 |
| `E2E-GEN-021-R08` | narrow表示では履歴がcardとして表示される。 |
| `E2E-GEN-021-R09` | 行の`詳細を表示`で対象jobの詳細画面へ遷移する。 |

## TASK-002-04 新規生成画面とcreate APIを実装する

<!-- acceptance-owner: AC-TASK-002-04 -->

**目的:** 管理者がtopicと任意指示から冪等な新規生成jobを作成し、共通詳細画面へ移動できるようにする。

**含む責務:** 新規生成画面、`POST /admin/api/generations`、入力正規化・上限、UUID idempotency key、FEAT-001 mutation guard、job受付transaction、field/global error、`ui_path`遷移、terminal jobからのprefill再実行。

**Out of Scope:** job実行、content/版の先行作成、生成HTML表示、既存jobの再開。

**受け入れ基準:**

- 同じkey・同じ正規化入力は既存job、同じkey・別入力は新規行なしの拒否へ収束する。
- 受付時はjobだけを保存し、初回成功前に空contentや版を作らない。
- API `Location`ではなくresponseの`ui_path`で詳細画面へ遷移し、失敗時は入力とidempotency規則を維持する。
- API/usecase/transaction、画面validation・focus、新規受付から詳細遷移までのE2EをこのTask内で完了する。

**検証項目（[結合テスト仕様](design/integration-test-specification.md)から）:**

| 結果ID | 検証項目 |
| --- | --- |
| `E2E-GEN-030-R01` | 必須topic未入力時にfield errorが表示される。 |
| `E2E-GEN-030-R02` | field error表示後に対象fieldへfocusが移る。 |
| `E2E-GEN-030-R03` | global errorがform全体のerror領域へ表示される。 |
| `E2E-GEN-030-R04` | 通信失敗後も入力内容が表示される。 |
| `E2E-GEN-030-R05` | 送信中は生成開始操作が無効になる。 |
| `E2E-GEN-030-R06` | 正常受付後に生成処理詳細画面へ遷移する。 |
| `E2E-GEN-030-R07` | 正常受付後のURLが管理画面URLになる。 |

## TASK-002-05 修正生成画面とsource・create APIを実装する

<!-- acceptance-owner: AC-TASK-002-05 -->

**目的:** 管理者が固定した既存版と修正指示から冪等なrevision jobを作成し、共通詳細画面へ移動できるようにする。

**含む責務:** 修正生成画面、`GET /admin/api/contents/{content_id}/versions/{version_id}/generation-source`、`POST /admin/api/contents/{content_id}/versions/{version_id}/generations`、所属・利用可能性確認、active content競合、修正指示validation、直URL復元、詳細遷移。

**Out of Scope:** source HTMLのBrowser返却、別sourceへの差替え、worker実行、版管理画面。

**受け入れ基準:**

- source metadata APIは所属確認済みIDとtopicだけを返し、HTML、公開状態、他versionを返さない。
- revision受付はcontent/source/topic/指示を不変snapshotへ固定し、同一key再送と同content active競合を契約どおり処理する。
- source不在・所属不一致を区別して漏らさず、画面は直URL、loading、not found、競合から詳細へ安全に遷移する。
- source/create API、FEAT-003 port double・実adapter境界、画面unit、修正受付から詳細遷移までのE2EをこのTask内で完了する。

**検証項目（[結合テスト仕様](design/integration-test-specification.md)から）:**

| 結果ID | 検証項目 |
| --- | --- |
| `E2E-GEN-040-R01` | source読込み中にloading表示が表示される。 |
| `E2E-GEN-040-R02` | 利用可能なsourceでは固定topicが表示される。 |
| `E2E-GEN-040-R03` | source HTMLが画面に表示されない。 |
| `E2E-GEN-040-R04` | source不在時に安全なnot found表示が表示される。 |
| `E2E-GEN-040-R05` | not found表示に履歴へ戻る操作が表示される。 |
| `E2E-GEN-040-R06` | 修正指示の入力違反がfield errorとして表示される。 |
| `E2E-GEN-040-R07` | 正常受付後に新しいjobの詳細画面へ遷移する。 |
| `E2E-GEN-040-R08` | active競合時に既存jobの詳細画面へ遷移する。 |

## TASK-002-06 非同期生成pipelineを実装する

<!-- acceptance-owner: AC-TASK-002-06 -->

**目的:** 永続jobをlease付きworkerが処理し、外部LiteLLM serviceから得た完全HTMLを検証してFEAT-003へ一度だけ登録し、停止・失敗・結果不明から回復できるようにする。

**含む責務:** OP-GEN-005〜008、修正元payload再読取り、call-start境界、外部LiteLLM client、1 MiB stream、Go前段検査、Nu UDS v1、Checker再開、業務再試行、`outcome_unknown`、版登録・照合・隔離・operator recovery。

**Out of Scope:** LiteLLM serviceの配備、runtime、model/provider routing、provider credential、内部retry、管理UIの新規実装、独立した横断検証Task。

**受け入れ基準:**

- 一業務試行につき外部LiteLLMへ一要求だけを開始し、service内部のroute/retryを状態・設定・Taskとして所有しない。
- source一時障害、取得失敗、HTML不合格、Checker障害、worker停止を区別し、最大4業務試行と非消費回復を契約どおり維持する。
- Nu UDSのframe・peer・size・timeout・child lifecycleを実装し、warningは合格、errorは不合格、生診断は非保存とする。
- Nu合格結果をjob IDでFEAT-003へ原子登録し、known rollback、COMMIT結果不明、照会不能、不整合隔離、3分岐operator recoveryで重複版を作らない。
- domain/usecase unit、external service double、Nu UDS/Linux実境界、PostgreSQL failure injection、worker kill、初回・修正・失敗回復E2EをこのTask内で完了する。

**検証項目（[結合テスト仕様](design/integration-test-specification.md)から）:**

| 結果ID | 検証項目 |
| --- | --- |
| `E2E-GEN-050-R01` | 新規生成受付後に生成処理詳細画面が表示される。 |
| `E2E-GEN-050-R02` | 詳細URL再訪後に同じjobの状態が表示される。 |
| `E2E-GEN-050-R03` | 生成成功後に成功状態が表示される。 |
| `E2E-GEN-050-R04` | 生成成功後に`結果を確認`操作が表示される。 |
| `E2E-GEN-050-R05` | `結果を確認`を選ばない限り後続画面へ遷移しない。 |
| `E2E-GEN-050-R06` | `同じ内容からもう一度生成`後に新規生成画面が表示される。 |
| `E2E-GEN-050-R07` | 再実行先の新規生成画面に元の入力が表示される。 |
| `E2E-GEN-050-R08` | 再実行受付後に別jobの詳細画面が表示される。 |
| `E2E-GEN-051-R01` | 修正生成成功後に成功状態が表示される。 |
| `E2E-GEN-051-R02` | 修正生成成功後に`結果を確認`操作が表示される。 |
| `E2E-GEN-051-R03` | `同じ内容からもう一度生成`後に修正生成画面が表示される。 |
| `E2E-GEN-051-R04` | 再実行先の修正生成画面に同じ固定sourceが表示される。 |
| `E2E-GEN-051-R05` | 再実行受付後に別jobの詳細画面が表示される。 |
| `E2E-GEN-052-R01` | 自動再試行待ちの状態が表示される。 |
| `E2E-GEN-052-R02` | 4業務試行後に失敗状態が表示される。 |
| `E2E-GEN-052-R03` | 失敗状態に安全な要約が表示される。 |
| `E2E-GEN-052-R04` | 中断成功後に中断済み状態が表示される。 |
| `E2E-GEN-052-R05` | 失敗jobが生成履歴に表示される。 |
| `E2E-GEN-052-R06` | 中断jobが生成履歴に表示される。 |
| `E2E-GEN-053-R01` | client認証拒否後に失敗状態が表示される。 |
| `E2E-GEN-053-R02` | client認証拒否後に再試行待ち状態が表示されない。 |
| `E2E-GEN-053-R03` | request拒否後に失敗状態が表示される。 |
| `E2E-GEN-053-R04` | request拒否後に再試行待ち状態が表示されない。 |
| `E2E-GEN-053-R05` | rate limit後に再試行待ち状態が表示される。 |
| `E2E-GEN-053-R06` | timeout後に再試行待ち状態が表示される。 |
| `E2E-GEN-053-R07` | service failure後に再試行待ち状態が表示される。 |
| `E2E-GEN-053-R08` | stream未完了後に再試行待ち状態が表示される。 |
| `E2E-GEN-053-R09` | 不正response後に再試行待ち状態が表示される。 |
| `E2E-GEN-053-R10` | 過大HTML受信後に再試行待ち状態が表示される。 |
| `E2E-GEN-053-R11` | provider由来messageが画面に表示されない。 |
| `E2E-GEN-054-R01` | worker再起動後に同じjobの処理状態が表示される。 |
| `E2E-GEN-054-R02` | Nu一時障害後に検証再試行待ち状態が表示される。 |
| `E2E-GEN-054-R03` | Nu回復後に同じjobの処理進行が表示される。 |
| `E2E-GEN-054-R04` | 版登録一時障害中に登録処理中の状態が表示される。 |
| `E2E-GEN-054-R05` | 版登録alert後もterminal failureが表示されない。 |
| `E2E-GEN-054-R06` | COMMIT済み照合後に成功状態が表示される。 |
| `E2E-GEN-054-R07` | 不整合検出後に隔離説明が表示される。 |
| `E2E-GEN-054-R08` | 隔離中に手動再読込み操作が表示される。 |
| `E2E-GEN-054-R09` | operator recovery成功後に成功状態が表示される。 |
| `E2E-GEN-054-R10` | operator recoveryで登録再開後に登録処理中の状態が表示される。 |
| `E2E-GEN-054-R11` | operator recoveryで安全な失敗確定後に失敗状態が表示される。 |

## 実装へ委譲する事項

- 承認済み責務境界を満たす内部file path、package・symbol、画面component構成
- 承認済みHTTP・DB・UDS・typed port契約を変えない局所的なlibrary APIと実装手順

## 他Feature・外部serviceの責務

- FEAT-001: 管理session、read/mutation guard、Origin、CSRF、共通管理shell
- FEAT-003: content/version schema、source read、原子登録、版・公開ライフサイクル
- FEAT-005: result ID引渡し後の隔離preview・公開表示
- 外部LiteLLM service: runtime、GLM route、provider endpoint・credential、内部retry、service運用

## 2026-08-28 差し戻し確認

- DB設計は三表、列、制約、index、migration、transaction、lease/fencingまで確定した。FEAT-003の未設計tableへ物理外部キーを張らず、typed portで論理参照を検証する。
- 公開HTTP、外部LiteLLM HTTP、Nu UDS、FEAT-003 typed portのAPI設計とsequence diagram・flowchartを追加した。
- LiteLLMを外部serviceへ変更し、service runtime、routing、provider credential、内部retryを製品責務から外した。
- 旧8 Taskを削除し、DB基盤、画面ごとの画面＋利用API 4件、共有非同期pipelineの6 Taskへ置換した。
- 独立した横断検証Taskを廃止し、検証責務を各Taskへ移した。
- 結合テストをAPI直接呼出しではなく画面操作のBrowser E2E 10シナリオ・86結果項目として定義し、各結果IDを関連する一つのTaskへ割り当てた。

### 承認質問

上記の設計変更、結合テスト仕様とTask別検証項目、画面単位でAPI・検証を含む6 Taskへの破壊的な再分割を承認しますか。

回答: 承認

回答日・回答元: 2026-08-28、利用者の会話回答

確定理由: 利用者が最新の設計・結合テスト仕様・6 Taskへの分割を確認し、実装前のcommit checkpoint追加後に明示承認したため。
