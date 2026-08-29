# Workflow Contract

## 基本原則

- 利用者は自然言語で要求・承認・指摘を行い、workflow YAML、digest、state enumを手書きしない。
- LLMは意味、代替案、設計、反証、実装を担当する。
- ScriptはID、参照、DAG、依存閉包、event identity、digest、receipt、derived stateを担当する。
- stateを直接編集しない。成果物、外部event、append-only receipt、repository観測から復元する。
- 同じ事実を複数のcanonical成果物へ書かない。別資料はIDとlinkで接続する。

## Artifact classes

- canonical: 人またはOwner Skillが意味を更新する唯一の正本。
- derived view: canonicalから再生成できる索引・互換出力。
- discussion view: 高認知負荷の議論に使うrepository内の永続HTML。意味の正本やreview証拠にはせず、Script生成manifestで参照canonicalとHTMLのdigestを管理する。
- event: 実行主体、outcome、assertion digestをhost/orchestratorが記録する外部入力。
- receipt: eventを対象成果物のdigestと参照元eventのdigestへ束縛するappend-only証拠。
- cache: 削除・再生成可能。破損は`repairable`であり意味工程をやり直さない。

discussion viewは`discussion-views/{feature_id}/{topic_id}/index.html`へ置き、Scriptやactive embedded contentを含まない必須CSP付き静的HTMLに限定する。repository rootで実行する`project_adapter.py register-discussion-view`だけが、対象Feature配下のcanonicalを1件以上含むsource集合からmanifestを生成し、`status`と`check-discussion-views`が未登録、stale、orphan、構造不正を導出する。`current`は登録されたsource/html bytesが未変更という機械的状態であり、意味的一致の証明ではない。discussion viewとmanifestはcanonical scope、receipt、handoff digestから除外し、利用者へmanifestやdigestの手書きを求めない。

## Evidence mode

Planning開始時に次のmodeを一つだけ選ぶ。両方を混在させず、存在しないhost ledgerを後工程で突然必須にしない。

- `host_ledger`: workspace外から注入されたhost event ledgerとappend-only receiptを使う。durableなcurrent gate、retry、supersession、implementation completionはこのmodeだけが主張できる。
- `session_evidence`: host ledgerを利用できない場合に、active orchestratorが同一sessionで直接観測した設計完了、独立review二件のpass、その後の明示的人間承認を使う。`authenticity`は`active_orchestrator_observation`、`durability`は`current_session_only`とし、Task分割と同一session内のpreflightへのroutingだけに使う。

session evidenceのschema v1入力は上記のplanning-ready互換経路に限定する。schema v2は、`feature-design`→`feature-assurance-provenance`→`feature-assurance-implementability`→`human-approval`→（checkpoint依存時は`checkpoint-verification`→`checkpoint-conformance`）→`preflight`→`implementation`→`verification`→`conformance`のイベント列を同一envelopeで検査し、active `CODEX_SESSION_ID`、repository、canonical digest、参照順、identity分離、retry/supersedes、Git/raw evidenceをfail-closedに検査する専用導出器である。v2の出力フィールドは`*_in_current_session`および`session_completed_features`に限定し、host receipt、durableなstart/completion gate、repository ledger/statusを生成・代替しない。
v2の`check`は三つのgate名を受け付けるが、いずれも同一envelopeから導出したcurrent-session-only投影だけで判定する。schema v1はplanning-ready以外を拒否する。
failed/changes_requested/decision_required/supersededのeventはappend-only履歴として保持し、後続retryがない限りcurrent成功とは扱わない。retryは同一type・subjectの連続sequenceと直前eventへの`supersedes`を要求し、freshなpreflight/verification/conformanceだけを最新chainへ束付ける。

checkpoint pairの再利用はphase-sensitiveである。`HEAD == checkpoint`の間だけcurrentなpairを`dependency_attested_tasks_in_current_session`と新しい依存preflightのbasisへ投影する。HEADがcheckpointから進んだ後はpairを新しいpreflightのunlockや複数Taskへの横展開へ使わない。ただし、pairの閉包より後、current preflightより前にcurrent implementationが続く同一attemptは、implementationがpreflightを直接参照し、`base_revision == checkpoint`、checkpointがimplementation headの祖先、記録済みcurrentからrepository HEADまでのstrict workflow-only extension（導出される`effective_current_revision == repository HEAD`を含む）、changed paths/blob/clean、retry/currentness/identityが成立する場合だけ、凍結したdependency basisでstart/completionを継続できる。verification/conformanceはeffective currentへ新規retryされた通常chainを要求する。これは新しいschema fieldを導入せず、既存eventの順序・revision・digestから導出する。
host ledgerのcheckpoint frozen basisを使うimplementation attemptでは、`head_blob_digests`と`current_blob_digests`をchanged pathsと完全一致するsha256 mapとして必須化し、実Git blobとclean statusを照合する。checkpointに無関係な通常・historical implementationへこの要件を遡及しない。checkpoint検証はHEAD advance後もancestor/raw/approval/pairを再検査するが、pairを新規preflightへ再利用しない。
hostのclean判定は正規workflow toolが管理するcurrent receiptと、その検証済みlock/stagingだけを比較から除外する。製品変更、契約/ソース変更、未知のuntracked、repo内raw evidence、未参照・改変sealed receipt、任意`.ai`は常に不成立とする。

実装後にworkflow成果物だけを更新するfrozen attemptは、記録済み`base < head < current`からrepository HEADまでがlinear/non-merge、clean statusのstrict workflow-only extensionである場合、event/receiptを書き換えず`effective_current_revision=HEAD`を導出する。`changed_paths`は`base..head`のGit aggregateと一致させ、各commitの差分も同じ実装path集合へ限定し、post-headの各commit差分とaggregateを、現在観測された13個のworkflow path（実装adapter/engine、capture producer、workflow README/contract、指定Skill/reference、指定回帰scenario、CHANGELOG）だけへ限定する。canonical/handoff/product/implementation/receipt/raw/ledger/discussionのpath交差、modify→revert、add-then-revertでaggregateから消える変更、rename/delete/type changeは拒否する。frozen attemptだけがhead/current blob digest mapを必要とし、通常・historical attemptの既存event shapeと`head == current`のcommit履歴互換性は維持する。`head == current == HEAD`は通常のcurrent attempt、`head == current`かつHEADが後続に進んだものはhistorical attemptとして、post-head限定の検査を適用しない。raw verificationはeffective current revisionへ新規retryとして再bindされたものだけ、通常conformanceのsubjectは`base..effective_current`全体を対象とする。旧verification/conformanceはstaleとしてcompletionへ使わず、同じimplementation eventを参照する新verification→新conformanceだけを受理する。host ledgerとsession evidence v2は同じhistory validatorを共有し、retry/replayは新event ID・単調sequence・直前eventへの`supersedes`なしに再利用しない。

v2の実装changed pathsはGit tree上でregular fileとして存在するものに限定し、削除されたpathは明示的に拒否する（deleted-path semanticsは未対応）。

`session_evidence`はOSの一時directoryに置く構造化入力であり、repository内のledger、receipt、canonical、derived viewではない。Scriptはrepository、Feature、event順序、outcome、identity分離、current canonical digestに加え、入力のsession IDがhostからprocessへ注入されたactive session identity（現行Codex adapterでは`CODEX_SESSION_ID`）と一致することを検査する。host session identityがない場合、または過去sessionの入力はgate不成立とし、出力を作らない。利用者へJSON、digest、session ID、state enumの編集を求めない。session終了またはcanonical変更後は再利用せず、独立review二件と明示承認を再取得する。Task graph、Acceptance ownership、handoff、repository構造の検査はmodeに関係なく維持する。

schema v2 eventの追加は`project_adapter.py append-session-event`だけで行う。候補をlock取得前のsnapshotへ連結せず、persistent lock後の現行再読込、全体validator、prefix不変・末尾一件、global/type/subject sequence、retry/reference/identity bindingを通す。evidence parent/ancestor、evidence/lock、候補fileのowner/mode/symlinkをfail-closedに検査し、同一directoryのfsync済みatomic replaceを要求する。replace前failureは元bytesを保持し、replace後のdurability failureはrollback成功時だけ元へ復元する。rollback不成功はdurability不明のcritical failureとし、復旧artifactを削除しない。`--dry-run`もpersistent lockを取得して現行を再読込するが本体を変更せず、shell置換・手編集・repository内session evidenceを許可しない。

## Receipt lifecycle

```text
external event
→ prepare-receipt --event-id
→ bind-receipt --event-id
→ seal-receipt --event-id
→ .ai/workflow/receipts/{feature_id}/{kind}/{event_id}.json
```

prepare/bindは同receipt rootの`.staging`だけを更新する。fixtureは独立rootの`receipts/`へmapする。final receiptはexclusive finalize後に変更禁止。再review・再承認・再実装には新event ID、単調増加sequence、直前eventへの`supersedes`が必要。

`feature-design`と`implementation`は観測eventであり、自身のreceiptを作らない。直後のprovenance receipt、またはverification/conformance receiptが参照元eventのdigestを保持して改変を検出する。

## Checkpoint-dependent attestation

承認済みPlanningを固定したcheckpointを実装の前提として検査する場合、checkpointに対する証跡は二つの独立した段階へ分ける。

- `checkpoint-verification`: verification Ownerが、checkpoint revisionが現行repositoryのcommitであり、approved canonical・handoff・repository identity・必要なraw evidenceおよび宣言済み依存Taskの観測を検証する。これはcheckpointの機械的成立を示すだけで、implementation、verification、conformance、completionを示さない。
- `checkpoint-conformance`: `implementation-assurance-review`の新しいprofileとして、`checkpoint-verification`のcurrent event/receiptを入力に、approved approval/checkpoint/canonical/handoff/session/repository契約への適合を、別identity・別eventで独立監査する。raw evidenceを所有するのはcheckpoint-verificationだけで、conformanceはそのcurrent raw bindingを意味監査し別rawを作成しない。`host_ledger`では各eventに別receiptを束縛し、`session_evidence`ではcurrent-session event投影だけを使う。過去のimplementation、verification、conformanceをcheckpointの適合根拠へ帰属させない。

両段階は同一subject・同一current checkpoint・同一canonical/handoff digestへ束縛し、`approval → checkpoint-verification → checkpoint-conformance → preflight`の順序を満たす。片側だけのevent、順序逆転、identity重複、retryでsupersedeされていない旧event、staleなcheckpointまたはraw evidenceはfail-closedで不成立とする。retryは新event ID、単調増加sequence、直前eventへの`supersedes`を持ち、host_ledgerの旧receiptを再封印・再利用しない。

checkpoint依存のTask解放は、同一active sessionでcurrentなcheckpoint attestationが直接証明したTaskだけを`dependency_attested_tasks_in_current_session`へ投影する。この投影は依存Taskの開始判断にのみ使い、`implementation_completed_tasks_in_current_session`、`session_completed_features`、通常の`implementation-completion`、host ledgerのcompletion、または別Featureの`external_dependencies`を生成・更新・代替しない。checkpoint attestationだけ、部分的なTask群、会話上の自己申告、過去sessionや過去implementationの帰属から、Task/Feature completionや外部依存の充足を導出してはならない。

checkpoint検査は`approval`、checkpoint revision、canonical bytes、handoff bytes、active session identity、repositoryとcurrent HEAD、raw evidenceのowner/mode/symlink/revision/digest、raw inputのcanonical root-relative keyとcheckpoint Git regular blob bytes、event参照順、identity分離、retry chainをすべて照合する。いずれかが欠落・stale・不一致・unknownなら成功投影を出力せず、対象subject・mode・gateを再開checkpointとして保持する。通常／post-head verification rawはcurrent revisionのGit regular blobへ束縛し、検証時の作業ツリー内容を過去revisionの代用にしない。既存の`host_ledger` receiptとsession evidence schema v1/v2は互換維持し、checkpoint attestationをhost receiptやdurableなstart/completion gateへ昇格させない。

## Outcome routing

- `pass` / `approved` / `not_required`: 次工程候補。
- `failed` / `changes_requested`: findingのOwnerへ戻す。
- `subject-id`付きgateでは構造不正・security・contract malformedはglobal blocking、意味的なstale/failed attemptは対象Task/Featureのdependency closureだけへ適用する。全findingはstatus出力に残し、gate判定用blocking集合は分離する。
- `decision_required`: 前提説明を添えて人間へ判断依頼。
- `rejected`: 設計へ戻すかworkflowを終了。
- `superseded`: 後継eventを選ぶ。
- `missing` / `stale` / `unknown`: 成功扱いしない。

## Semantic artifact supersession

eventとreceiptはappend-onlyであり、後継eventを`supersedes`で選ぶ。一方、Requirement、Design、Taskなどの意味成果物はappend-only logではない。要求や方針の変更時は`artifact-contract.md`のArtifact lifecycleに従い、Owner Skillがcurrent本文の置換、retained historyへの退避、完全削除、append-only recordの原位置保持を判定する。古い意味成果物をevent保持規則だけを理由にdefault contextへ残し続けない。

## Planning / Implementation boundary

Planning TaskはTask ID、論理責務、Acceptance、依存だけを持つ。人間向け本文とAI管理のtyped Task manifestを分け、Scriptは自由記述Markdownを解析しない。file path、symbol、framework API、将来のimplementation event IDを埋め込まない。Implementation eventがTask ID、base/head、changed paths、implementation identityを所有する。

人間承認がcurrentになった後、implementation preflightより前に、承認対象のcanonical Planning成果物と対応するderived viewをrepository commitへ固定する。既に同一内容がcommit済みなら空commitを作らない。commitは明示的なrepository規約を優先し、最近の履歴をmessage・file groupingの実例として使った小さい論理単位とする。明示規約がない場合は`.claude/commands/commit.md`をfallback正本、`.commit-template`を補助資料とする。stage前後のindexを確認し、cached path・hunkが承認対象allowlistと完全一致する場合だけcommitする。無関係なstage済み変更は無断でunstageせず、commitを停止する。hookがcanonicalを変更した場合は新digestでreviewとapprovalを再成立させ、derived viewだけならcanonical不変と再生成検査を確認する。checkpoint commitはPlanningの意味正本やapproval evidenceを代替せず、preflightが観測する不変なbaseを提供する。

## Trust boundary

approval/review receiptの目的は、「利用者またはreviewerが確定した結果」と「その時点の成果物」を結び、後のAI誤操作や古い結果の再利用を検出することである。

hostが会話やreview結果に署名するAPIをproject scriptから使えない場合、上記の誤操作検出はできるが、project外の攻撃者による改ざんが不可能とは証明できない。この制限を補うために、利用者へYAML編集を求めない。host側の署名済みevent storeが将来提供された場合は、event adapterを差し替える。
