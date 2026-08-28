---
name: implementation-orchestrator
description: 承認済みTaskをpreflight、technology capability routing、実装、verification、conformanceへ段階的に進める。製品コードやstateを自分で書かない。
---

# Implementation Orchestrator

`documents/.agents/skill-references/workflow-contract.md`を共通規約とする。

```text
approval current
→ approved planning commit checkpoint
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
- Taskのtechnology surfaceからImplementation Skillを選び、未承認のProduct/architecture判断を実装へ持ち込まない。
- implementation eventがTask ID、base/head、changed paths、identityを所有する。Planning Taskを逆更新しない。
- implementation event自体にはreceiptを作らない。後続のverification/conformance receiptがimplementation event IDとevent digestを束縛する。`prepare/bind/seal`するのは`technical-discovery`、各assurance、approval、preflight、verification、conformanceだけである。
- 現在stageのevent IDだけをprepare/bind/sealし、下流receiptを先取りしない。
- retry/rollbackでは新event ID、sequence、supersedesを使い、旧receiptを保持する。
- code観測だけで完了にせず、approval、preflight、verification、conformanceがcurrentのときだけcompletionを導出する。
- evidence modeはPlanningから引き継ぎ、途中で混在させない。`host_ledger`では従来どおりreceiptを使う。`session_evidence`では`project_adapter.py check <root> --session-evidence <temporary-json> --gate planning-ready --subject-id <FEAT-ID>`とhandoffの構造・digest検査を再実行してから、同じsession内で別identityの`implementation-assurance-review: preflight`へrouteする。session evidenceをapproval receiptやdurableなimplementation-start/completion gateとして表示せず、session終了時は再review・再承認を要求する。
- `host_ledger`の開始前は`project_adapter.py check <root> --event-ledger <ledger> --gate implementation-start --subject-id <TASK-ID>`、完了時は同じcommandの`implementation-completion`を使う。`session_evidence`はpreflightへのroutingまでであり、host receiptを必要とする永続的な開始・完了判定を代替しない。Feature間依存は参照先FeatureのcompletionからScriptが導出し、会話中の自己申告で解除しない。

## 利用者指定の担当分離

- 利用者が工程ごとのサブエージェント、独立性、またはモデル・reasoning effortを明示した場合は、その指定を工程計画へ反映する。指定がないときにサブエージェントを必須とはしない。
- ゲート確認、checkpoint確認、preflight、実装、verification、conformanceは、それぞれの責務と順序を利用者へ先に示す。利用者が各工程の分担を求めた場合、各工程を担当するサブエージェントを起動する。
- preflight reviewer、conformance reviewer、実装担当は相互に異なるidentityへ割り当てる。実装は利用者指定の実装担当へ、technology surfaceに対応するImplementation Skillとともにrouteする。
- 後続工程は前工程のgateが成立してから起動する。開始条件が未達でも停止を終端扱いせず、findingと観測事実を次の順で分類・処理する。後続の実装担当は起動せず、event・receipt・stateを先取りして作成しない。
  - `self-recoverable`: malformed/staleな生成cache・derived view・indexなど、意味のcanonicalを変更しない安全な範囲だけを対象とする。実在する`documents/tools/workflowctl/project_adapter.py generate-handoffs <root>`、同Scriptの`check <root>`、またはScript所有のcache/derived index再生成を実行し、構造・digest検査を通す。修復後は同じgateを同じsubject/modeで再検査する。Git index、canonical、event、sealed receipt、外部ledgerは自動修復しない。
  - `owner-routable`: requirement/design/Task/handoffの不整合は該当するPlanning Ownerへ再検証を返し、verification/evidenceの不備はverification Ownerへ、implementation defectは実装担当へrouteする。external event ledgerの欠落・不正はhost/orchestratorのevent adapter提供主体（外部ledgerを注入する責務）へ、receiptのprepare/bind/sealまたはbinding defectはOrchestrator/workflow toolの責務へrouteする。sealed receiptのmismatch/staleは旧receiptを保持したまま新event chainで再実行する。assuranceの`failed`/`changes_requested`は、まずfinding種別の本来Ownerが修復し、その完了を確認してから同じprofileの独立reviewを新eventでretryする。retryは新event ID・単調増加sequence・`supersedes`を使い、修復後に同じgateを再検査する。canonicalやapproval digestが変わった場合は古いreceiptを再利用せず、必要なreview/approvalを新digestで取り直す。
  - `decision-required`: Product・security・architectureの価値判断はexternal-onlyと混同しない。Planning Ownerが先にcanonical Markdownへ未決事項、影響、選択肢、推奨、回答欄を記録し、`decision_required`として人間へrouteする。人間の自然言語回答を受けた後、同じOwnerが同じMarkdownを更新し、新canonical digestで必要なreview/approvalを取り直してから同じgateを再検査する。AI推奨、会話上の自己申告、自動修復で確定しない。
  - `external-only`: host ledger/session identity、外部サービス、host/orchestratorのevent adapter入力など、Orchestratorが安全に作れない外部入力だけを指す。入力取得後はhost注入元またはactive session identity、対象subject、evidence mode、gate、canonical digestの真正性を確認し、確認後に同じsubject/mode/gateを再検査する。確認できない場合は証跡を捏造せず、必要な最小入力と再開checkpoint（対象Task/Feature、gate、evidence mode、base/current digest、直前event）を明示する。入力待ちの間も対象gateに依存しない診断・修復や独立した作業は継続できる。
  - subject外のfindingは元findingを本来のOwnerへrouteし、Scriptで対象Taskのdependency closureを再評価する。対象Taskを止めるのは明示された依存関係・contractがある場合だけであり、不正なblocking波及で停止した場合に限ってworkflow defectとして`metacognition`へ渡し、`skill-maintainer`へ戻す。
  - 自動修復・Owner routing後の同一gate再検査でも同じ、または同型の停止が繰り返される場合は、無限retryせず原因と履歴を`metacognition`へ渡し、workflow/Skill defectなら`skill-maintainer`へ戻す。
