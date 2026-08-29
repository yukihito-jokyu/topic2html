# Skill Tests Changelog

## 2026-08-29

- `implementation-orchestrator` / `implementation-assurance-review` / `impl-project-verification`: frozen attemptの記録済みcurrent以降にworkflow-onlyのclean linear chainが続くと、現行検査がイベントを再作成するか実装を停止していた。Root Causeはeventのrecorded currentとrepositoryのeffective currentを分離して導出していなかったこと、旧verification/conformanceのstale判定とsubject依存閉包の分離不足。共有history validatorでeffective currentを導出し、同一implementation eventへの新verification/conformance retry、host/session共通検査、semantic stale/failedのsubject scopeとmalformed global blockingを追加した。effective extension、product/protected/merge/revert/dirty拒否、stale raw/retry、subject closure、retry replay/identityを既存phase-sensitive scenarioへ追加した。

- `implementation-orchestrator` / `workflowctl`: session evidence v2を複数工程から直接書き換えると、競合によるlost update、stale envelopeへの追記、検証前の部分更新が起き得た。Root Causeは一時証拠のappend操作がpersistent lock、現行再読込、全体validator、durability failure時の明示的復旧を一つの所有APIへ集約していなかったこと。`append-session-event`を追加し、owner/mode/symlink、O_NOFOLLOW、flock、sequence/retry/reference/identity、atomic replace・fsync・rollback、dry-runとUnicode/不正候補回帰を許可済みscenarioへ追加した。replace後rollback不成功はcritical failureとして復旧artifactを保持し、shell置換・手編集を禁止した。

- `workflowctl`のraw input digest検証がcheckpoint rawを検証時のcurrent worktreeへ照合し、checkpoint時点のGit内容を保証できなかった。Root Causeはcapture producerとsession/host receipt oracleがrevision tree bindingを共有せず、absolute/非canonical input keyもprojectionへ混入し得たこと。共通Git tree helper（exact commit、root-relative lexical path、100644/100755 regular blob、bytes sha256）を追加し、capture時のworktree bytes一致確認、checkpoint/current revision別binding、session/host receipt同一oracle、欠落・非regular・symlink・digest偽造の回帰を追加した。

- `implementation-orchestrator`、`implementation-assurance-review`、`impl-project-verification`: frozen attemptの実Git経路で`head == current`を誤って要求し、session/host status・checkが停止していた。Root Causeはfrozen phaseと通常・historical互換phaseを同じHEAD条件で扱っていたこと、およびworkflowctlが要求するverification bindingをcapture producerが生成できなかったこと。frozen時だけ共有history validatorとpost-head allowlistを適用し、`current == HEAD`・blob不変性・host receipt除外を検査、公式captureにimplementation event ID/profile/current revision bindingを追加した。実Gitのsession/host正例、ordinary/historical互換、13-path allowlist境界、modify→revert・rename/delete/type-change、capture→validator接続を回帰シナリオ化した。

- `implementation-orchestrator`、`implementation-assurance-review`、`impl-project-verification`: checkpoint attestationをphase-sensitiveに整理した。HEAD一致時だけpairを依存解放・新規preflightへ再利用し、HEAD advance後のstale pair横展開を禁止する一方、pair closure→preflight→implementationの順で既開始のattemptはcheckpoint base、HEAD/ancestry、changed paths/blob/clean、retry/currentness/identityを再検証してfrozen basisで継続する回帰シナリオを追加した。
- host ledgerのcheckpoint frozen basisを使うimplementationだけにchanged pathsと完全一致するblob digest mapを必須化し、通常・historical implementationへ遡及せず、HEAD advance後もcheckpoint検証をskipせず、既開始attemptだけをfrozen basisで継続する契約と回帰検査を同期した。

## 2026-08-29

- `implementation-orchestrator` / `implementation-assurance-review`: checkpoint依存attestationのverificationとconformanceを通常の実装completionへ混ぜず、依存解放専用の`dependency_attested_tasks_in_current_session`として扱う契約を追加した。Root Causeはcheckpointの成立検証、独立した適合監査、依存解放、completion・Feature間依存の境界が明文化されておらず、片側欠落や過去証跡の再利用を誤って成功扱いし得たこと。checkpoint、approval、canonical、handoff、session、repository、raw、identity、order、retryをfail-closedに検査し、新profile `checkpoint-conformance`、正常・片側欠落・順序・identity・retry・stale/raw・誤completion・external dependencyの回帰シナリオを追加した。既存host ledgerとsession evidence v1/v2互換は維持する。

## 2026-08-28

- `implementation-orchestrator`: session_evidence v2の導出器追加後、exit条件に同一sessionの正常完了と失効・replay反対系の回帰シナリオが不足していた。Root Causeはcurrent-session-only projection、依存順、Git/raw/canonical/handoff/checkpoint束付け、durable host receiptとの非同一性を一つのシナリオで検査していなかったこと。実Git・raw evidence・依存Featureを含む正常系と、session終了・replay・各digest/evidence変更時のfail-closed反対系を追加した。

- `implementation-orchestrator`: 利用者が指定した工程別サブエージェント・モデルを、依存ゲートを守って反映する規約と回帰シナリオを追加。
- `implementation-orchestrator`: gate未達を後続工程の固定停止にしていた。Root Causeは未達findingの分類と復旧後の同一gate再検査が手順に欠けていたこと。self-recoverableのadapter/Script所有derived再生成・構造検査、Owner routing（planning再検証・assurance retry・verification・外部ledgerはhost/orchestrator event adapter提供主体、receipt lifecycle/bindingはOrchestrator/workflow tool）、decision-requiredのcanonical記録・人間回答・再承認、external-onlyの真正性確認・最小入力・再開checkpoint、反復停止の`metacognition`/`skill-maintainer` routing、subject外findingのworkflow defect扱いを追加し、対象・通常・Human Decision反対ケースを回帰シナリオ化した。
- `implementation-orchestrator`: external-onlyがhost-managed入力とuser-authorizable操作を混同し、利用者へledger pathを求め得た。Root Causeはhost所有の証跡と人間の承認境界、およびhost能力欠落時の再開手順が未定義だったこと。host-managed入力のtool/env/context取得、host注入後の真正性検査、session_evidenceの同一session条件、平易な影響説明と内部checkpointを明文化し、利用者の自発的pathでも真正性未成立・通常host injection・Human Decisionの反対ケースを回帰シナリオとevalへ追加した。
- `implementation-orchestrator`: follow-upでhost-managedの所有範囲をhost注入ledger参照・external event payload・event ID/sequence/supersedes・active session identityへ限定し、receiptはworkflow tool、digest・derived state・gateはScriptの所有へ修正した。`session_evidence`の全成立条件と観測済み事実からのOS一時evidence生成、秘密値を会話で求めない規約、利用者向けの平易な影響説明を回帰シナリオとevalへ反映した。

## 2026-08-15

- `impl-go-server-postgres`: lint対応時に冗長なコメントが再発したため、コメントを一文で簡潔にする規約と回帰シナリオを追加。
- `impl-go-server-postgres`: package宣言直前のコメントを禁止する規約と回帰シナリオを追加。
- `impl-project-verification`: Project実行用scriptを`scripts/`へ置く規約と回帰シナリオを追加。
