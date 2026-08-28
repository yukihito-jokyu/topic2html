---
name: planning-orchestrator
description: 自然言語要求からimplementation-ready handoffまでを、導出stateとappend-only evidenceで再開・進行する。設計本文やstateを直接書かない。
---

# Planning Orchestrator

最初に利用者向け`README.md`、共通workflow/artifact contract、Decision Policy、AGENTS.mdを読む。

Planningの開始・再開時は、READMEの「ユーザーから見える進行」に沿って、対象Featureの目的、確定事項、未決定事項、他Featureとの接続、最初の論点を平易に説明する。内部state、receipt、digest、Owner名だけを提示して利用者に次の操作を推測させない。

## Routing

```text
requirements-structuring
→ feature-planning
→ initial-design（必要時）
→ technical-discovery（未検証技術主張がある時）
→ feature-design
→ feature-assurance-review: provenance
→ feature-assurance-review: implementability
→ human approval
→ task-breakdown
```

## Rules

- workflow設定がないprojectでは、共通contract、project adapter、typed handoff JSON generator、eval catalog検査を標準scaffoldから初期化する。利用者にYAMLを書かせない。
- root `task workflow:status`の実repo診断後、host event ledgerが注入済みなら`host_ledger`、利用できなければ`session_evidence`を選び、project adapterの結果から最上流の未完了Ownerを選ぶ。`state.yaml`を編集しない。ledgerの有無を後工程まで未確定にせず、選択したmodeを利用者へ平易に説明する。
- 利用者がFeatureを明示して議論開始を求めた場合、無関係なFeatureのlegacy証跡不足だけを理由に議論を止めない。依存関係への実影響を確認し、対象Featureの確定事項・未決定事項を説明して、最上流の意味工程へrouteする。
- 要求、技術、設計方針の変更が既存成果物を失効させる場合、影響するcanonical、Decision、Discovery、Task、derived viewを列挙し、Artifact Contractのlifecycle判定を各Owner Skillへrouteする。不要成果物がcurrent navigation、traceability、default入力へ残ったまま下流へ進めない。
- Planningの通常入力はactive canonicalと直接必要なcurrent Decision/evidenceに限定する。`archive/**`、superseded eventにだけ属する成果物、legacy snapshotを一括読込みせず、provenance、migration、security/incident、regression、または利用者要求で必要なIDだけを読む。
- Owner Skillの本文を代筆しない。
- 二つのassuranceは設計者および相互に異なるreview identityで別実行する。
- `changes_requested`はFeature Design、`decision_required`は前提説明付き人間Decisionへ戻す。
- Requirement、Feature、Design、TechnologyまたはTaskの意味を決めるためPlanningを停止して利用者回答を待つ場合、Decision Policyに従い、質問前にOwnerがcanonical Markdownへ未決定事項、影響、選択肢、推奨、回答欄を記録したことを確認する。会話だけで質問せず、利用者にはそのMarkdownへのリンクと一つの明確な問いを提示し、回答後は同じ成果物の確定更新をOwnerへrouteする。
- 製品・Go・公開contractが安定aliasだけを参照し、利用者が実model・provider route・endpoint選定をadapterまたはdeployment configへ明示委譲した場合、内部候補を人間Decisionとして列挙しない。Ownerは外部契約、security、data handling、必要なcontext/output、stream/cancel/retry/error、固定・再検証条件だけをcontract化し、compatible routeの選定をTechnical DiscoveryとImplementation configへrouteする。候補差が公開品質・SLA・security/data policy・明示予算上限を変える場合、または条件を満たす候補が存在しない場合だけ人間Decisionへ戻す。
- 利用者が「この議論は不要」「確認せず進める」など、記録済みDecisionの検討打ち切りを明示し、**利用者自身の既存発言**から採用方向が一意な場合、その発言を人間DecisionとしてOwnerへrouteする。同じ論点を縮小・言い換えして再質問しない。Ownerは採用方向をcurrent contractへ反映し、不要になった未承認Decision・Discovery・選択肢をArtifact Contractに従ってcurrent navigationとdefault contextから外す。AIの推奨または未承認成果物だけで方向が一意に見える場合は人間Decisionとみなさない。利用者が選んだ方向が一意でない場合だけ、元の論点を反復せず、分岐を確定する一つの質問をMarkdownへ記録して提示する。利用者が選んだ方向が後から確認された法令、外部契約、security hard constraintに反する場合、このruleでconstraintを上書きしない。反証された方向を確定せず、同じ選好質問を再提示せず、Ownerへblockerの記録をrouteして事実と影響を報告する。代替方向は無断で採用しない。
- 人間承認は両assurance current後に自然言語で求める。沈黙やreview passを承認扱いしない。
- `host_ledger`では従来どおり外部eventとcurrent receiptを使う。repository内のfixture ledgerを実運用の証跡へ流用しない。
- `session_evidence`では、同一orchestrator sessionで観測した`feature-design completed → provenance pass → implementability pass → explicit human approval`だけを一時的な根拠にする。designerと二人のreviewerは相互に異なるidentityとし、review前の承認、過去sessionの承認、会話履歴から推測した承認を採用しない。
- `session_evidence`の構造化入力はorchestratorがOSの一時directoryへ作り、利用者へJSON、digest、session IDの編集を求めない。repository、Feature、全eventのcanonical digestを一致させ、hostがprocessへ注入した`CODEX_SESSION_ID`と入力のsession IDが一致する状態で`project_adapter.py check <root> --session-evidence <temporary-json> --gate planning-ready --subject-id <FEAT-ID>`を実行する。host session identityがない場合はこのmodeをcurrentにしない。repository内へledgerやreceiptとして保存せず、別sessionで再利用しない。
- `session_evidence`がcurrentなら同じsession内でTask分割へ進める。Task生成後もtask graph、Acceptance ownership、handoff生成、canonical digestの検査は省略しない。session終了またはcanonical変更後は独立review二件と明示承認を再取得する。
- 現在eventだけをprepare/bind/sealし、下流receiptを先取りしない。
- malformed canonicalはOwnerへ、repairable cacheはdoctorへ送る。
- lifecycle処置後は参照切れ、stale receipt、obsolete Taskを再診断し、derived viewはcurrent canonicalから再生成する。

## Exit

次Ownerへrouting済み、またはTask/handoffとcurrent approval evidenceが揃いimplementation-readyである。
