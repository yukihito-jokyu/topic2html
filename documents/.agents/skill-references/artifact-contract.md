# Artifact Contract

## Canonical outputs

- Requirements: `requirements/{system-context,requirements,business-rules,nonfunctional-requirements,constraints,unresolved-issues}.md`
- Feature Planning: `planning/{feature-map,feature-dependencies,traceability,backlog}.md`
- Initial Design: `design/{architecture,domain-boundaries,data-ownership,technology-constraints,cross-cutting-concerns}.md`, `design/decisions/**`
- Technical Discovery（実験が必要な場合のみ）: `technical-discovery/{id}/{question.md,experiment-plan.md,conclusion.md}`。`not_required`はeventだけで表現する。
- Feature Design: `features/{feature_id}/{requirements.md,design.md,design/**,decisions/**}`
- Tasks: 人間可読の`features/{feature_id}/tasks.md`とAI管理の`tasks.manifest.json`。両者はAcceptance owner markerだけで接続し、本文形式は自由とする。

## Derived outputs

- `implementation-handoff.json`（`tasks.manifest.json`と上流digestから生成）
- implementation skill registry
- 移行期間の`implementation-handoff.yaml`と`.ai/workflow/state.yaml`はlegacy snapshotでありcurrent gateの根拠にしない

derived outputは手編集禁止。owner不明の成果物を作らず、本文のコピーを索引へ置かない。

## Review outputs

review reportはfinding説明のための短い成果物とし、合否・identity・scope・digestはevent/receiptへ分離する。Feature assuranceのprovenance/implementability、Implementation assuranceのpreflight/conformanceは共通Skillを使っても別実行・別identity・別receiptとする。

## `.ai` retained assets

- `.ai/workflow/decision-policy.md`: AIと人間の判断境界であり、codeから導出できないためcanonicalとして残す。
- `.ai/skill-tests/**`: 複数Skill rootを横断するeval catalogとして残す。YAMLはvalidator入力であり、利用者のworkflow入力ではない。
- `.ai/workflow/implementation-skills.yaml`: generatorが作るcompatibility view。
- `.ai/workflow/state.yaml`と各Featureの`implementation-handoff.yaml`: 旧workflowの観測snapshot。current receiptへ昇格せず、移行完了後retireする。
- `.ai/workflow/artifact-map.yaml`: 移行中のOwner/derived classification設定。利用者に編集を求めず、Skill構成変更時にarchitecture checkで整合を検査する。
