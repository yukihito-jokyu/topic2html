# FEAT-002 検証責務

本資料は検証層とcoverageを定義する。本プロジェクトの結合テストは画面から操作するBrowser E2Eだけを指し、シナリオID、単一結果ID、開始画面、画面操作、表示oracle、Task所有者は[結合テスト仕様](integration-test-specification.md)を正本とする。PostgreSQL、HTTP、adapter、UDS、回復処理を画面なしで確認するものは下位の実環境・契約・境界検証であり、結合テストとは呼ばない。

| 層 | 確認する契約 |
| --- | --- |
| domain/unit | 入力正規化・code point/byte、state遷移、結果分類matrixの全行、最大4業務試行、成功/失敗/非消費の試行計数、retry hint mapping、backoff、terminal競合。 |
| usecase/unit | 初回/修正受付、source metadataとworker payloadの分離、source消失・所属不一致・一時read障害1–5回と同じattemptでの回復、idempotency、active content排他、FEAT-001 guardとFeature failureの型付き分離、中断監査、lease/token喪失、call-start前後回復、candidateからの再開、版登録backoff・alert・無期限retry、登録COMMIT結果不明のcommit/rollback/照会不能/不整合照合、隔離中のclaim/cancel拒否、operator recoveryの3許可分岐と不一致時no-op。port doubleで外部技術を使わない。 |
| PostgreSQL実環境検証 | `001`→`002`→`003_generation_schema`の明示順、migrationのtransaction/reapply、三表の制約・index、FEAT-003未実装でもgeneration schema単独適用、論理参照UUIDに物理FKがないこと、FEAT-001 idle更新との同時commit/rollback、同key競合、partial unique、全非終端状態のclaim、lease/fencing、attempt 1–4、source read失敗0–5、成功時消費、Checker失敗0–5、registration失敗counter、candidate寿命、cancel/success競合、隔離永続化・cancel no-op、operator recovery transaction、版登録原子性。PostgreSQL 18 targetを使い、旧16 fixtureへ依存しない。 |
| LiteLLM client境界検証 | 外部service test doubleでalias、client認証、stream連結、1 MiB+1中断、30分/idle cancel、429/5xx/invalid mapping、生error非露出、同一業務試行再送0を確認する。service runtime、provider route、provider credential、内部retry数はtopic2htmlのtest oracleにしない。 |
| Nu UDS・sidecar境界検証 | UDS v1 magic/version/request ID/length/status、peer権限、malformed/overlimit/busy/disconnect、fixed JRE/JAR/digest、valid/invalid fixture、warning/error、1 MiB、2並行、5秒timeout、process wait、起動/OOM/不正JSON分類、stdinのみ、log非露出。Linux実境界ではnetwork none、read-only、全capability削除、non-root、Secret/port/runtime socketなしをinspectとegress probeで確認する。 |
| HTTP契約検証 | 全method/JSON API URI、管理UI routeとの非衝突、直URL/SPA fallback、修正元metadata、FEAT-001 guard error shapeの非再定義、CSRF/Origin、64 KiB body、Content-Type、strict JSON、request null拒否、FEAT-002 field/global validation shape、status/JSON/Location/ui_path/no-storeを確認する。`GenerationJobListItem` / `GenerationJobDetail` / `GenerationAttempt` / usageの全field・enum・null規則、listでdetail-only fieldが非露出、phase mapping、隔離時`attention_required`・poll null・cancel 409、cursor snapshot/filter binding、idempotent replay current representation、409専用shape、HTML非返却をschema contract testで固定する。 |
| FEAT-003 port境界検証 | 初回成功でcontentとfirst versionが各1件作成されること、成功した新規生成の再実行で別contentになること、修正成功とその再実行で固定sourceから別versionになること、公開版が変わらないことを、FEAT-003実adapterまたは契約doubleと登録結果照合で確認する。これらを画面E2Eのoracleにしない。 |
| Frontend unit/UI | 3画面幅区分、form/detail/historyの領域順、loading/empty/not found/unavailable、field上限、field/global reason mapping、最初の不正fieldへのfocus、idempotency key再利用規則、API LocationとUI pathの分離、直URL復元、phase表示、前回表示を保つpoll、`authentication_unavailable`と`generation_unavailable`のcode分類・token処分、通信失敗非推測、中断dialogとterminal競合、隔離時の固定説明・自動poll停止・中断/結果/再実行非表示、safe summary、全terminalの手動再実行prefillと新job化、cursor invalid時の一度だけの先頭再取得、attempt usage/監査field、keyboard/live regionを確認する。 |
| 結合テスト（画面E2E） | 未認証Browserのログイン画面から操作し、履歴、新規生成、修正生成、生成処理詳細を通して、受付、phase、画面離脱後の再訪、最大4失敗、cancel、安全な失敗表示、履歴表示、再実行先の入力、同content競合、隔離と回復を画面・URLで確認する。wide/narrowで主操作へ横scrollなしに到達でき、修正画面にsource HTMLが表示されないことも確認する。内部のcontent/version件数、公開版、Browser通信payloadは画面oracleにせず、FEAT-003 port、HTTP、securityの下位境界検証で確認する。fake LiteLLMとin-process Nu port doubleを使い、sidecar実境界は別のLinux境界検証とする。 |
| 回復境界検証 | worker killをsource read前/一時失敗commit後/call-start前後、candidate保存前後、Nu pass後、版transaction前/中/COMMIT応答喪失/backoff中で発生させ、lease回収、同じsource/attempt、outcome_unknown、LLM非重複、candidate再開、commit済み/rollback済み照合、版1件、照会不能時の再送0、5回・30分alert、normal jobのcancel停止、隔離jobの通常更新0、operator recovery後の単一確定結果を確認する。 |
| security/boundary | 外部LiteLLM client credentialがBackendだけにありBrowser/Nu/HTMLにない、provider credentialをtopic2htmlが保持しない、管理APIが隔離originから非到達、修正元HTMLがBrowser通信へ含まれない、topic/指示/HTML/生errorが通常log/metric/fixtureにない。 |
| structure | handler→repository禁止、usecaseのGin/SQL/LiteLLM/Nu依存禁止、repository→handler禁止、cmd以外の環境変数読取り禁止。 |

production gate smoke以外では外部LiteLLM credentialと外部課金を使わない。topic2htmlはZ.AI keyを受け取らない。fixtureは架空topic、指示、HTML、keyだけを用いる。real service smoke evidenceにはcredential、prompt、response本文を保存せず、assertion、digest、byte、usage、statusだけを残す。

## Failure / edge matrix

- whitespace topic、改行topic、code point/byte/body上限境界。
- optional field省略/string/null、必須field欠落・型違い、cancel bodyなし/空object/未知field。
- 同key同body/別body、同content別key、別content並行。
- list/detailの固定shape、nullable field、usage部分値、cursorの期限なし再送、cursor改変・解釈不能・filter不一致。
- attempt record 1/4、business消費4/4、Retry-After、auth記録あり・非消費、outcome_unknown消費。
- 1 MiBちょうど/1 MiB+1、empty、fragment、code fence、NUL、doctype/title/body不足、Nu warning/error。
- Nu timeoutがLLM試行を消費しないこと、5回目不能でterminalになること。
- revision sourceの消失・所属不一致はLLM呼出しなしで非消費terminal、一時read障害1–4回は同じattempt/sourceで回復し、5回目は非消費terminalになること。
- 版登録の一時DB障害はcandidate保持・lease解放・5/15/60/300秒backoff、5回または30分alert、回復まで同じjob IDで継続し、cancelまたは永続不変条件違反で停止すること。
- 版登録COMMIT応答喪失は、commit済みなら同じresult IDsのsuccess、rollback済みならcandidate保持から通常backoff、照会不能ならcounter不変・自動再送なし、不整合なら永続隔離・alert・追加版0・自動pollなしになること。
- cancelが`integrity_state=normal`のqueued/generating/validating/waits/registering各phaseで成立し、隔離中は409かつcandidate/version/job/attempt不変になること。
- operator recoveryは、登録済み一致なら同じresult IDsでsuccess、未登録かつcandidate整合なら登録再開、未登録かつcandidateなしなら安全なfailedとなり、照会不能・登録不一致は隔離継続かつ全業務行不変になること。
- terminal後の遅延stream/Nu/version結果が採用されないこと。
- initial failureでcontent/version 0、successで各1、revisionでcontent増加0/version増加1。
