# AI Development Workflow

日本語で簡潔かつ丁寧に回答する。

## Routing

- Requirements、Feature分割、Initial/Feature Design、Task分割、Planning再開は`planning-orchestrator`。
- 未検証の技術選択・version/API/runtime挙動は`technical-discovery`。
- Feature設計後は`feature-assurance-review`をprovenance/implementabilityで別々に実行する。
- 実装準備後は親repositoryの`implementation-orchestrator`へ渡す。
- Skill/workflowの再発可能な不具合は`skill-maintainer`。Product成果物を曲げて隠さない。
- 非自明・高risk・境界横断の認識監査は`metacognition`。

## Workflow source of truth

`.agents/skill-references/workflow-contract.md`と`artifact-contract.md`を共通規約とする。

- 利用者へworkflow YAML、digest、state enumの手書きを要求しない。
- `.ai/workflow/implementation-skills.yaml`とhandoff JSONは生成viewであり手編集禁止。`state.yaml`とhandoff YAMLは旧workflowのlegacy snapshotでありcurrent gateの根拠にしない。artifact mapは移行中のOwner設定であり、Skill構成変更時に検査を必須とする。
- Owner Skillだけがcanonical成果物を変更する。Orchestratorはroutingとevent接続だけを行う。
- root Taskfileの`workflow:status/check`（実repo adapter）で状態を復元し、`workflow:fixture-check`を完了根拠にしない。host event storeが使える場合はproject adapterの`--event-ledger`とprepare/bind/sealを使う。
- receiptはevent ID単位でappend-only。final receiptを再bind/resealしない。

## Decision policy

`.ai/workflow/decision-policy.md`を使う。L1/L2はAssumptionと検証方法を明示して自走し、Product意味・公開contract・security policy等のL3/L4だけを人間へ説明付きで求める。

## Planning / Implementation boundary

Planning TaskはID、論理責務、Acceptance、依存だけを持つ。承認済み設計で固定されていないfile path、symbol、framework API、library手順、implementation event IDを埋め込まない。

## Review independence

- provenance reviewer、implementability reviewer、Feature designerは相互に異なるidentity。
- 人間承認は両review current後に自然言語で取得する。沈黙やreview passを承認扱いしない。
- `changes_requested`、`failed`、`decision_required`をmalformed/missingと区別し、Ownerへ戻す。

## 検証と継続改善

- 変更前後のdiff、最も強い関連check、edge/failure pathを確認する。
- アーキテクチャ・責務境界・広範変更は独立subagent reviewを最終化前に行う。
- 人間の指摘後、個別問題か再発可能なSkill/AGENTS/workflow不足かを判定する。後者だけを一般化しregression scenarioを追加する。
- 人間へ判断を求める前に、背景、未確定点、影響、推奨を平易に説明する。内部用語だけを突然提示しない。
