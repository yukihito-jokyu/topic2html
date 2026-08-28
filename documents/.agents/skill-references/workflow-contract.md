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

session evidenceのschema v1入力は上記のplanning-ready互換経路に限定する。schema v2は、`feature-design`→`feature-assurance-provenance`→`feature-assurance-implementability`→`human-approval`→`preflight`→`implementation`→`verification`→`conformance`のイベント列を同一envelopeで検査し、active `CODEX_SESSION_ID`、repository、canonical digest、参照順、identity分離、retry/supersedes、Git/raw evidenceをfail-closedに検査する専用導出器である。v2の出力フィールドは`*_in_current_session`および`session_completed_features`に限定し、host receipt、durableなstart/completion gate、repository ledger/statusを生成・代替しない。
v2の`check`は三つのgate名を受け付けるが、いずれも同一envelopeから導出したcurrent-session-only投影だけで判定する。schema v1はplanning-ready以外を拒否する。
failed/changes_requested/decision_required/supersededのeventはappend-only履歴として保持し、後続retryがない限りcurrent成功とは扱わない。retryは同一type・subjectの連続sequenceと直前eventへの`supersedes`を要求し、freshなpreflight/verification/conformanceだけを最新chainへ束付ける。

v2の実装changed pathsはGit tree上でregular fileとして存在するものに限定し、削除されたpathは明示的に拒否する（deleted-path semanticsは未対応）。

`session_evidence`はOSの一時directoryに置く構造化入力であり、repository内のledger、receipt、canonical、derived viewではない。Scriptはrepository、Feature、event順序、outcome、identity分離、current canonical digestに加え、入力のsession IDがhostからprocessへ注入されたactive session identity（現行Codex adapterでは`CODEX_SESSION_ID`）と一致することを検査する。host session identityがない場合、または過去sessionの入力はgate不成立とし、出力を作らない。利用者へJSON、digest、session ID、state enumの編集を求めない。session終了またはcanonical変更後は再利用せず、独立review二件と明示承認を再取得する。Task graph、Acceptance ownership、handoff、repository構造の検査はmodeに関係なく維持する。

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

## Outcome routing

- `pass` / `approved` / `not_required`: 次工程候補。
- `failed` / `changes_requested`: findingのOwnerへ戻す。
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
