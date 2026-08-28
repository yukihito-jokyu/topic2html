# workflowctl

Planning/Implementation Skillの間にある決定論engine。利用者はYAMLやdigestを編集しない。

## Production adapter

`project_adapter.py status/check <repository-root>`は実リポジトリのFeature/Task/current receiptを列挙する。旧state/handoffだけでreadyを返さない。Task本文は自由記述Markdown、制御入力はAI管理の`tasks.manifest.json`に分離し、`generate-handoffs`は後者から重複本文を持たないJSON viewを生成する。

host/orchestratorが提供するevent ledgerに対し、`prepare-receipt`→`bind-receipt`→`seal-receipt`をevent ID単位で実行する。`status/check --event-ledger <external-path>`は、explicit upstream event ID、参照元を含むevent/receipt digest、canonical scope、reviewer identity、handoff freshness、Task dependency、preflight/implementation/verification/conformance attemptを検証し、Planning readiness、実装開始、実装完了を導出する。repository内でAIが作ったledgerを信頼根拠にしない。

`workflowctl.py`の`fixtures/healthy|broken`はengine contractのregession test専用であり、実リポジトリの完了根拠にしない。

- `status`: repository観測から状態を診断する。blockingでも診断自体はexit 0。
- `check --gate`: planning-ready、implementation-start、implementation-completionを検査する。Task/Featureを絞る場合は`--subject-id`を使う。
- `prepare/bind/seal-receipt --event-id`: 現在stageのappend-only receiptを扱う。
- `rebuild-indexes`: contract/task indexとhandoffをcanonical markerから再生成する。
- `doctor`: repairable cacheを再生成してからgateを再検査する。

verification eventは`capture_command.py`がexclusive-createしたraw evidenceのpath/digestを持つ。receipt封印時にargv、exit、root-relative cwd、git revision、evidence digestを再検査し、実装headと一致しない結果をpassにしない。

session evidenceはschema v1をplanning-ready互換入力として維持し、schema v2はOS一時領域の同一envelopeからcurrent-session-onlyのTask/Feature投影を導出する。v2はplanning、checkpoint-verification、checkpoint-conformance、preflight、implementation、verification、conformanceの順序・参照・retryをfail-closedに検査する。checkpoint検証は`approval_event_id`、planning checkpointと一致する`observed_revision`、既存raw evidence、`tool_version`、機械可読binding（profile、subject/feature、checkpoint、canonical、handoff）を束縛し、checkpoint conformanceはcurrent checkpoint検証と承認を束縛する（raw evidenceはcheckpoint-verificationだけが所有）。host ledger経路では両者を通常のverification/conformanceとは別event・別receiptとして扱う。current pairかつTaskのlocal依存DAG順を満たした場合だけ`dependency_attested_tasks_in_current_session`へ投影し、attested Task自身のpair単独start/completion、Feature完了、外部Feature依存の解除には使わない。active `CODEX_SESSION_ID`、canonical/repository、Git ancestry/blob、raw evidenceの所有者・mode・symlink・実行情報もfail-closedに検査する。出力は`*_in_current_session`、`dependency_attested_tasks_in_current_session`、`session_completed_features`だけを導出し、repository内のsession evidence/output、host receipt、ledger、durable gateを拒否する。
pairの再利用はphase-sensitiveで、`HEAD == checkpoint`のときだけ新しい依存preflightへ使う。HEAD advance後はstale pairを新規preflightや複数Taskへ横展開しない。ただしpair closure < preflight < implementationの既開始attemptは、直接preflight参照、`base_revision == checkpoint`、checkpoint ancestor、latest head/current==repo HEAD、changed paths/blob/clean、retry/currentness/identityを満たす場合に限りfrozen basisで通常verification/conformanceを続行する。host ledgerも同じ開始条件を検査するが、session evidenceからdurableなstart/completionを作らない。
host ledgerでcheckpoint frozen basisを使うimplementationを扱う場合だけ、`head_blob_digests`/`current_blob_digests`をchanged pathsと完全一致するsha256 mapとして必須化し、実Git blob・ancestry・clean statusと照合する。通常・historical implementationへ遡及せず、HEAD advance後もcheckpoint検証はskipせず、pairは新規preflightへ再利用しない。
clean statusで除外できるのは正規current receiptと検証済みlock/stagingだけであり、未知untracked、repo内raw、未参照・改変sealed receipt、任意`.ai`は拒否する。

実装changed pathsのうちGit treeから削除されたpathは、削除pathの意味論を未提供のためv2では拒否する。
失敗・変更要求・判断待ち・superseded eventは履歴として保持し、retry後の最新successful chainだけをcurrent-session投影へ反映する。

receiptは、review・承認結果とその時点の成果物を結び、後のAI誤操作や古い結果の再利用を検出する。`trusted/ledger.json`はtest fixtureであり、本番の信頼根拠ではない。本番ではhost/orchestratorからworkspace外event storeを注入する。hostの署名済みevent APIがない場合は誤操作検出までであり、project外からの改ざん不可を暗号学的に証明するものではない。

```sh
task workflow:check WORKFLOW_EVENT_LEDGER=/absolute/path/to/host-events.json
python3 documents/tools/workflowctl/project_adapter.py check . --event-ledger /absolute/path/to/host-events.json --gate implementation-start --subject-id TASK-002-03
python3 documents/tools/workflowctl/project_adapter.py check . --event-ledger /absolute/path/to/host-events.json --gate implementation-completion --subject-id TASK-002-03
```

## Migration

1. 旧YAMLを`legacy_observed`として読む。完了証拠へ昇格しない。
2. canonical成果物からindex/handoff JSONを生成する。
3. review・approvalを新eventで再確認した時点からreceiptを作る。過去の人間承認を推測で生成しない。
4. downstream reader移行中だけYAML compatibility viewを生成する。
5. readerが0件になったことを検索・CIで確認後、YAML viewを削除する。
