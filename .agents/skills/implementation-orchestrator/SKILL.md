---
name: implementation-orchestrator
description: 承認済みTaskをpreflight、technology capability routing、実装、verification、conformanceへ段階的に進める。製品コードやstateを自分で書かない。
---

# Implementation Orchestrator

`documents/.agents/skill-references/workflow-contract.md`を共通規約とする。

```text
approval current
→ implementation-assurance-review: preflight
→ implementation-start gate
→ implementation event
→ impl-go / impl-react / impl-project-verification
→ verification receipt
→ implementation-assurance-review: conformance
→ implementation-completion gate
```

- preflight current、implementation absentは正常な開始状態である。
- Taskのtechnology surfaceからImplementation Skillを選び、未承認のProduct/architecture判断を実装へ持ち込まない。
- implementation eventがTask ID、base/head、changed paths、identityを所有する。Planning Taskを逆更新しない。
- implementation event自体にはreceiptを作らない。後続のverification/conformance receiptがimplementation event IDとevent digestを束縛する。`prepare/bind/seal`するのは`technical-discovery`、各assurance、approval、preflight、verification、conformanceだけである。
- 現在stageのevent IDだけをprepare/bind/sealし、下流receiptを先取りしない。
- retry/rollbackでは新event ID、sequence、supersedesを使い、旧receiptを保持する。
- code観測だけで完了にせず、approval、preflight、verification、conformanceがcurrentのときだけcompletionを導出する。
- 開始前は`project_adapter.py check <root> --event-ledger <ledger> --gate implementation-start --subject-id <TASK-ID>`、完了時は同じcommandの`implementation-completion`を使う。Feature間依存は参照先FeatureのcompletionからScriptが導出し、会話中の自己申告で解除しない。
