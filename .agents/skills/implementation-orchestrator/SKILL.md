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
