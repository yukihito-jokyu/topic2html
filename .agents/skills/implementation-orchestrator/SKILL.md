---
name: implementation-orchestrator
description: 承認済みTaskをpreflight、technology capability routing、実装、verification、conformanceへ段階的に進める。製品コードやstateを自分で書かない。
---

# Implementation Orchestrator

`documents/.agents/skill-references/workflow-contract.md`を共通規約とする。

```text
approval current
→ approved planning commit checkpoint
→ [checkpoint依存時: checkpoint-verification → checkpoint-conformance]
→ implementation-assurance-review: preflight
→ implementation-start gate
→ implementation event
→ impl-go / impl-react / impl-project-verification
→ verification receipt
→ implementation-assurance-review: conformance
→ implementation-completion gate
```

- approvalがcurrentになった後、preflightより前に、承認対象のPlanning成果物とそこから再生成したviewをGit commitへ固定する。既に同一内容がcommit済みなら空commitを作らず、そのcommitをcheckpointとして使う。
- checkpoint作成前に`git status`、対象diff、index、最近のcommit subject/body/file groupingを確認する。commit規約はsystem/developer/user指示、適用されるAGENTS、repositoryが参照するCONTRIBUTING・README等、active Skillの順に確認する。明示規約がなければ`.claude/commands/commit.md`をfallback正本として読み、`.commit-template`はmessage形式の補助資料として使う。両者が競合する場合は`.claude/commands/commit.md`を優先する。最近の履歴はsubject/body/file groupingの実例として使い、明示規約を上書きしない。このrepositoryのfallbackからは、日本語subject、変更種別に合うemoji、既知の場合だけ末尾の`#Issue番号`、目的と結果を説明する短いbody、Co-Authored-Byを追加しない規則を適用する。
- commitは過去履歴の粒度に合わせた小さい論理単位に分け、承認対象と同じ責務を持つfileだけを明示的にstageする。stage前から存在するcached path・hunkを確認し、commit直前のcached diffが承認対象allowlistと完全一致する場合だけ進める。無関係な変更が既にstageされている場合はcommitせず、利用者のindexを無断でunstageせず、対象と影響を説明して判断を求める。`git add .`や`git add -A`で無関係なdirty changeを取り込まず、承認対象外の利用者変更を保持する。同じfileに承認対象外のhunkが混在し安全に分離できない場合もcommitしない。
- commit前に対象Task/Featureの最強の関連checkと`git diff --cached`を確認する。pre-commit hookがcanonical Planning成果物を変更した場合はcommitを停止し、Owner検証、二つのFeature assurance、明示承認を新digestに対して再成立させる。hookがderived viewだけを変更した場合は、canonicalが不変であることを確認し、正本から再生成して構造・digest検査を通した同じ明示pathだけを再stageできる。hookをskipしない。commit後はcommit内容と残存dirty changeを確認し、checkpoint commitをpreflightのbase観測へ渡す。
- preflight current、implementation absentは正常な開始状態である。
- checkpointを依存解放の根拠にする場合、`checkpoint-verification`と`checkpoint-conformance`を別event・別identityで順序どおりに完了させる。`host_ledger`では別receiptも束縛し、`session_evidence`ではcurrent-session event投影だけを使う。前者はcheckpointとraw evidenceの機械的検証、後者はapproved contractへの独立適合監査を担当し、どちらもimplementationやcompletionの証明ではない。
- checkpoint attestationが依存Taskを解放できるのは、同一active sessionのcurrent chainから直接導出された`dependency_attested_tasks_in_current_session`だけである。これは依存Taskの開始判断に限定し、通常のTask/Feature completion、`implementation-completion`、host ledger completion、別Featureの`external_dependencies`へ昇格・代用しない。
- pairの依存解放は`HEAD == checkpoint`のphaseに限定する。HEAD advance後はstale pairを新しいpreflightへ再利用せず、複数Taskへ横展開しない。ただしpair closure < current preflight < current implementationの順で既に開始されたattemptは、implementationの直接preflight参照、`base_revision == checkpoint`、checkpoint ancestor、frozen phaseでは記録済みcurrentからHEADまでのstrict workflow-only chainを再検査し、`effective_current_revision == repo HEAD`を導出できる場合に限り、frozen dependency basisでverification/conformanceまで継続できる。通常phaseでは`head_revision == current_revision == repo HEAD`を要求する。host ledgerでも同じ開始条件を適用し、session evidence v2はこの投影をcurrent-session-onlyとして扱う。
- host ledgerのcheckpoint frozen basisを使うimplementation attemptだけに`head_blob_digests`/`current_blob_digests`をchanged pathsと完全一致するsha256 mapとして要求し、checkpoint検証をHEAD advance後もancestor/raw/approval/pairまで再検査する。checkpointに無関係な通常・historical implementationへ遡及せず、advanced pairは新規preflightや別Taskへ再利用しない。
- host frozen attemptのclean判定はcurrent ledger receiptと検証済みlock/stagingだけを除外し、製品/契約変更、未知untracked、repo内raw、未参照・改変receipt、任意`.ai`は拒否する。checkpoint raw capture時はcleanを維持し、HEAD advance後だけ正規receipt生成分を許可する。
- post-head workflow-only chainはfrozen attempt（`base < head < current`）からHEADまでにだけ適用し、linear/non-merge、clean status、`changed_paths == git diff base..head`、実装範囲の各commitをchanged pathsへ限定する。head後の各commitとaggregateは現在観測済み13 workflow pathのallowlistだけを許可し、canonical/handoff/product/implementation/receipt/raw/ledger/discussionとの交差、modify→revert、add-then-revert、rename/delete/type changeを拒否する。`head == current == HEAD`は通常のcurrent attempt、`head == current`かつHEADが後続に進んだものはhistorical attemptとして既存event shapeとcommit履歴互換性を維持し、post-head限定検査を適用しない。frozen attemptだけblob digest mapを要求する。raw verificationはeffective current revisionへ新規retryとしてbindし、通常conformanceはbase..effective_current全体を検査する。host ledger/session evidence v2は同じvalidatorを使い、retry/replayの旧event・receiptを再利用しない。
- checkpoint-verification/conformanceはapproval、checkpoint、canonical、handoff、session、repository、raw evidence、raw inputのcanonical keyとrevision tree regular blob digest、参照順、identity分離、retry/supersedesをすべてfail-closedで検査する。checkpoint rawはcheckpoint revision、通常／post-head verification rawはeffective current revisionへ新規retryとして束縛し、検証時worktreeの再計算を過去revisionの証拠に使わない。旧verification/conformanceがstaleな場合は同じimplementation eventを参照する新retryが成立するまでcompletionを許可しない。片側欠落、stale、順序逆転、identity重複、過去implementationの帰属があればpreflightや実装担当を起動しない。retryは新event ID・単調sequence・直前eventへの`supersedes`を使い、旧event/receiptを再利用しない。
- `implementation-assurance-review: checkpoint-conformance`はpreflight/conformanceと兼任せず、同じcheckpointに対して独立したevent/receiptを作る。既存host_ledgerとsession evidence schema v1/v2の互換経路を維持し、checkpoint attestationからhost receiptやdurableなstart/completion gateを生成しない。
- `session_evidence` schema v1はplanning-ready互換経路だけで受け付ける。schema v2専用導出器は、同一envelopeの全工程・依存閉包・Task状態を`*_in_current_session`/`session_completed_features`として報告するが、host receiptやdurableなimplementation start/completionを成立扱いしない。
- schema v2 eventの追加は`project_adapter.py append-session-event`へ集約し、`--dry-run`も含めpersistent lock後に現行を再読込する。候補全体の既存validator、prefix不変・末尾一件、global/type/subject sequence、retry/reference/identity binding、owner/mode/symlink、atomic replace/fsyncを満たす。replace前failureは元bytes保持、replace後durability failureはrollback成功時だけ元へ復元し、rollback不成功はcritical failureとして復旧artifactを保持する。shell置換・手編集・repository内evidenceを使わない。
- v2の`check`は`planning-ready`、`implementation-start`、`implementation-completion`のいずれもこの一時投影からのみ判定し、v1でstart/completionを判定しない。v2の結果をhost ledgerのcurrent gateへ昇格させない。
- Taskのtechnology surfaceからImplementation Skillを選び、未承認のProduct/architecture判断を実装へ持ち込まない。
- implementation eventがTask ID、base/head、changed paths、identityを所有する。Planning Taskを逆更新しない。
- implementation event自体にはreceiptを作らない。後続のverification/conformance receiptがimplementation event IDとevent digestを束縛する。`prepare/bind/seal`するのは`technical-discovery`、各assurance、approval、checkpoint-verification、checkpoint-conformance、preflight、verification、conformanceだけである。checkpoint-conformanceはcurrent checkpoint-verification receiptを参照し、raw evidenceを新規に所有しない。
- 現在stageのevent IDだけをprepare/bind/sealし、下流receiptを先取りしない。
- retry/rollbackでは新event ID、sequence、supersedesを使い、旧receiptを保持する。
- code観測だけで完了にせず、approval、preflight、verification、conformanceがcurrentのときだけcompletionを導出する。
- evidence modeはPlanningから引き継ぎ、途中で混在させない。`host_ledger`では従来どおりreceiptを使う。`session_evidence`では、host ledgerを利用できず、Planningから同modeを引き継ぎ、activeなhost session identityをtool/env/contextから確認し、同一session内でactive orchestratorが直接観測した設計完了と、その後の相互に独立したreview二件のpassおよび明示的人間承認、current canonical digestとの一致、event順序とidentity分離の検査がすべて成立した場合だけ、観測済み事実からOrchestratorがOS一時領域へ一時証拠を生成する。生成したpathを利用者へ求めず、`project_adapter.py check <root> --session-evidence <temporary-json> --gate planning-ready --subject-id <FEAT-ID>`とhandoffの構造・digest検査を同じsession内で再実行してから、別identityの`implementation-assurance-review: preflight`へrouteする。session evidenceをapproval receiptやdurableなimplementation-start/completion gateとして表示せず、session終了時は再review・再承認を要求する。
- `host_ledger`の開始前は、host adapterがtool/env/contextへ注入した内部参照`<ledger>`を使って`project_adapter.py check <root> --event-ledger <ledger> --gate implementation-start --subject-id <TASK-ID>`を実行し、完了時は同じcommandの`implementation-completion`を使う。利用者に`<ledger>`のpathや内容を尋ねない。`session_evidence`はpreflightへのroutingまでであり、host receiptを必要とする永続的な開始・完了判定を代替しない。Feature間依存は参照先FeatureのcompletionからScriptが導出し、会話中の自己申告で解除しない。

## 利用者指定の担当分離

- 利用者が工程ごとのサブエージェント、独立性、またはモデル・reasoning effortを明示した場合は、その指定を工程計画へ反映する。指定がないときにサブエージェントを必須とはしない。
- ゲート確認、checkpoint確認、preflight、実装、verification、conformanceは、それぞれの責務と順序を利用者へ先に示す。利用者が各工程の分担を求めた場合、各工程を担当するサブエージェントを起動する。
- preflight reviewer、conformance reviewer、実装担当は相互に異なるidentityへ割り当てる。実装は利用者指定の実装担当へ、technology surfaceに対応するImplementation Skillとともにrouteする。
- 後続工程は前工程のgateが成立してから起動する。開始条件が未達でも停止を終端扱いせず、findingと観測事実を次の順で分類・処理する。後続の実装担当は起動せず、event・receipt・stateを先取りして作成しない。
  - `self-recoverable`: malformed/staleな生成cache・derived view・indexなど、意味のcanonicalを変更しない安全な範囲だけを対象とする。実在する`documents/tools/workflowctl/project_adapter.py generate-handoffs <root>`、同Scriptの`check <root>`、またはScript所有のcache/derived index再生成を実行し、構造・digest検査を通す。修復後は同じgateを同じsubject/modeで再検査する。Git index、canonical、event、sealed receipt、外部ledgerは自動修復しない。
  - `owner-routable`: requirement/design/Task/handoffの不整合は該当するPlanning Ownerへ再検証を返し、verification/evidenceの不備はverification Ownerへ、implementation defectは実装担当へrouteする。external event ledgerの欠落・不正はhost/orchestratorのevent adapter提供主体（外部ledgerを注入する責務）へ、receiptのprepare/bind/sealまたはbinding defectはOrchestrator/workflow toolの責務へrouteする。sealed receiptのmismatch/staleは旧receiptを保持したまま新event chainで再実行する。assuranceの`failed`/`changes_requested`は、まずfinding種別の本来Ownerが修復し、その完了を確認してから同じprofileの独立reviewを新eventでretryする。retryは新event ID・単調増加sequence・`supersedes`を使い、修復後に同じgateを再検査する。canonicalやapproval digestが変わった場合は古いreceiptを再利用せず、必要なreview/approvalを新digestで取り直す。
  - `decision-required`: Product・security・architectureの価値判断はexternal-onlyと混同しない。Planning Ownerが先にcanonical Markdownへ未決事項、影響、選択肢、推奨、回答欄を記録し、`decision_required`として人間へrouteする。人間の自然言語回答を受けた後、同じOwnerが同じMarkdownを更新し、新canonical digestで必要なreview/approvalを取り直してから同じgateを再検査する。AI推奨、会話上の自己申告、自動修復で確定しない。
  - `external-only`: Orchestratorが安全に作れない外部境界だけを指し、`host-managed`と`user-authorizable`を混同しない。
    - `host-managed`: host adapterが注入するledger参照、external ledger/event payload、そのevent ID・sequence・supersedes、active host session identityに限定する。これらはhostのtool/env/contextから取得し、利用者にpath、JSON/YAML、event ID、sequence、supersedes、session IDを作成・提供・自己申告させない。receiptのprepare/bind/sealはworkflow toolが管理し、canonical digest・derived state・gateはScriptが算出・照合するため、これらの値も利用者に作成・提供・自己申告させず、host-managed入力として取得したとは扱わない。host-managed入力、workflow toolのreceipt、Scriptの算出結果をそれぞれの所有元で確認し、対象subject、evidence mode、event/receipt chain、canonicalとの束付けを検査して、同じsubject・mode・gateを再検査する。
    - `user-authorizable`: 外部サービスの操作、費用発生、秘密値を使う接続など、利用者の自然言語による承認・Decision・権限が必要な操作。秘密値そのものはhost secret入力または許可されたconnectorから取得し、会話で値を求めない。承認を求める場合もhost-managed入力のpathや証跡値を質問せず、承認後は許可された外部境界へrouteする。
    - host能力がない、またはhost-managed入力を真正性確認できない場合は、証跡を捏造せず、実装開始・完了を成立扱いしない。利用者には「実装開始に必要な実行環境の確認情報を取得できないため、現在は安全に実装を開始／完了確認できません」と平易に影響を説明し、Orchestrator内部に対象Task/Feature、gate、evidence mode、base/current digest、直前eventを再開checkpointとして保持する。利用者への追加依頼は自然言語の承認・Decision・権限だけとし、modeを勝手に切り替えず、入力待ちの間もmode非依存の診断・修復や独立した作業を継続する。
    - Planningから`session_evidence`を引き継ぎ、active host session identity、同一session内でactive orchestratorが直接観測した設計完了と、その後の相互に独立したreview二件のpassおよび明示的人間承認、current canonical digest一致、event順序・identity分離の検査がすべて確認できた場合だけ、観測済み事実からOS一時領域のevidenceを生成して同一session内の検査へ進む。それ以外は一時evidence、repository内fixture、local fake ledgerを作らず、gate bypassもしない。
  - subject外のfindingは元findingを本来のOwnerへrouteし、Scriptで対象Taskのdependency closureを再評価する。構造不正・security・contract malformedはglobal blocking、意味的なstale/failed attemptだけをdependency closureへscopeする。全findingはstatusへ残し、gate判定集合を分離する。対象Taskを止めるのは明示された依存関係・contractがある場合だけであり、不正なblocking波及で停止した場合に限ってworkflow defectとして`metacognition`へ渡し、`skill-maintainer`へ戻す。
  - 自動修復・Owner routing後の同一gate再検査でも同じ、または同型の停止が繰り返される場合は、無限retryせず原因と履歴を`metacognition`へ渡し、workflow/Skill defectなら`skill-maintainer`へ戻す。
