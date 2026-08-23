---
name: topic2html-orchestrator
description: topic2htmlの要件整理からimplementation-ready handoffまでのPlanning workflowを開始・再開・進捗確認する。要件、Feature分割、Initial Design、Feature Design、独立レビュー、利用者承認、Task分割を依頼されたときに使用し、プロダクトコードや実装Skill自体は変更しない。
---

# topic2html Orchestrator

## Goal

`documents/`にある正本workflowを使い、要件から実装完了前の独立監査までを正しいSkillへルーティングする。各工程はSkillごとにsubagentへ委譲し、自身で要件・設計・Task・コードを代筆しない。workflow stateだけを進行管理する。

## Use When

- Planning workflowの開始、再開、現在工程の確認を依頼された。
- 要件整理、Feature分割、Initial Design、Feature Design、Task分割を依頼された。
- Featureの詳細設計レビュー、実装準備性レビュー、利用者承認、handoff、実装前後の独立レビューの進行を依頼された。

## Do Not Use When

- 実装コードやテストだけを変更する。
- Go / React / PostgreSQLの実装手順を作る（対応する`impl-*` Skillを使用）。
- Planning Skillやworkflow policy自体の不具合を直す（`skill-maintainer`を使用）。

## Required Inputs

- `documents/AGENTS.md`
- `documents/.ai/workflow/artifact-map.yaml`
- `documents/.ai/workflow/decision-policy.md`
- `documents/.ai/workflow/state.yaml`
- 対象Featureの`documents/features/{feature_id}/`配下成果物

## Procedure

1. 作業基準を`documents/`へ切り替え、`documents/AGENTS.md`とworkflow stateを読む。
2. stateと成果物を照合し、未完了の最上流工程を特定する。
3. `documents/.agents/skills/planning-orchestrator/SKILL.md`の手順に従い、各Owner Skillを実行するsubagentを起動する。subagentの報告を待ってから次工程へ進む。
4. design-reviewとimplementation-readiness-reviewは、設計担当と異なるfresh subagentへ委譲し、両方の`pass`と利用者の明示承認を待ってからTask Breakdownへ進む。
5. Task Breakdown後は、`task-breakdown` Ownerが生成したIssue追跡情報と一意の`next_action`を、planning-orchestratorの検証ゲートへ渡す。Task追跡の形式・生成・更新はこのSkillで定義または代筆しない。
6. `next_action: create_issue`であっても、利用者の明示許可なしにGitHub Issueを作成しない。許可後のIssue作成と、その参照を正本成果物へ反映するTask Breakdownの最終報告を待つ。
7. 実装開始前は、対象Featureのfeature-design担当、design-review担当、implementation-readiness-review担当、実装担当の全てと異なるfresh subagentへ`implementation-preflight-review`を委譲する。`return_to_implementation`なら承認済み仕様を変更せず、指摘された依存Taskを対応する`impl-*` Skillへ戻して再preflightする。`return_to_planning`または`human_decision_required`では下流へ進めず、`pass`を待つ。
8. `pass`後に、planning-orchestratorで検証済みの`next_action: implement_issue`が特定する対象責務の`impl-*` Skillを使う実装subagentへTaskを委譲する。委譲時に、対象TaskのIssue参照、受け入れ基準、必須検証、未完了の依存Task、実装後conformance reviewを完了ゲートとして列挙する。
9. 実装中は、完了ゲートの未達項目を保持して次の実装または検証へ進める。個別packageのtest成功、限定的なUI動作、途中の進捗報告だけではTaskを完了扱いにしない。安全に続行可能な未達項目がある間は、進捗を共有しても作業を終了しない。subagentへ実装・検証・監査を委譲した場合は、その最終報告を待ち、指摘を是正した後にfreshな再確認の最終報告を待つまで、Taskの判断または終了を行わない。
10. 実装後は、対象Featureのfeature-design担当、design-review担当、implementation-readiness-review担当、実装担当、実装前reviewerの全てと異なるfresh subagentへ`implementation-conformance-review`を委譲し、`pass`を完了ゲートへ記録する。`pass`以外は実装完了にしない。対象Taskを`completed`にする更新と次の`next_action`の再計算は、Task Breakdown Ownerへ委譲し、その最終報告を待つ。
11. 完了ゲートの全項目が達成された場合だけ完了を報告する。外部権限、未承認Decision、または環境制約により安全に続行できない場合は、未達項目・試した代替・必要な利用者判断を示してblockとして報告する。
12. Owner SkillのExit Criteriaを確認してからstateを更新し、`implementation-handoff.yaml`完成後だけImplementation領域へ渡す。

## Guardrails

- `documents/.ai/workflow/artifact-map.yaml`のOwnerではない成果物を直接編集しない。
- 利用者の設計承認、または必須の独立レビュー結果を待たずに下流工程へ進めない。
- L3/L4 DecisionはDecision Ownerに記録・提示させ、独自に決定しない。
- Planningに必要なSkillが欠ける、またはworkflow規約に不整合がある場合は`skill-maintainer`へ委譲する。
- 実装前後のreviewerが同じagent、または実装担当agentになる割当てを禁止する。
- 実装Taskの未達受け入れ基準、必須検証、conformance reviewを完了ゲートから外して最終報告しない。
- Issue参照はTaskの正本ではない。Issue作成・更新によって利用者承認、implementation preflight、conformance reviewのgateを迂回しない。

## Completion Criteria

- 次工程のOwner Skillが特定され、正本workflowに従って委譲されている。
- または対象Featureが`implementation_ready`となり、handoffとstateが整合している。
