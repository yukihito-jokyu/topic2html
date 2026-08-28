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

## Discussion views

- 配置は`discussion-views/{feature_id}/{topic_id}/{index.html,manifest.json}`。HTMLは利用者と高認知負荷の議論を行い、後から再訪するためrepositoryへ保持する。
- HTMLはOwner Skillがcanonicalから意味を選んで作る非canonical viewであり、Decision、review evidence、receipt、handoff入力にしない。意味が競合する場合はcanonicalを正本とする。Script、外部resource、active embedded content、form送信を含めず、必須Content-Security-Policyを持つ静的HTMLに限定する。
- `manifest.json`は`project_adapter.py register-discussion-view`が、Feature/topic、Owner、HTML digest、参照canonical path/digestから生成する。参照には対象Feature配下のcanonicalを1件以上含め、人間・LLMがmanifestを手編集しない。
- `status`と`check-discussion-views`は未登録、登録されたsource/html bytesの変更によるstale、orphan、構造不正を検出する。`current`は登録対象bytesが未変更であることだけを表し、参照sourceの意味的完全性やHTMLとの意味的一致を証明しない。stale viewは同じpathでHTMLを更新して再登録する。
- current HTMLは原則保持し、自動cleanupしない。明示的にobsoleteとなった場合だけ、canonical同期と利用者向けlinkの参照を確認して削除する。

## Review outputs

review reportはfinding説明のための短い成果物とし、合否・identity・scope・digestはevent/receiptへ分離する。Feature assuranceのprovenance/implementability、Implementation assuranceのpreflight/conformanceは共通Skillを使っても別実行・別identity・別receiptとする。

## Artifact lifecycle

要求、技術、設計方針の変更で既存成果物が不要になった場合、Owner Skillは下流工程へ進む前に、各成果物を次のいずれかへ分類する。同じ変更履歴を複数の現行成果物へ残さず、current contractの可読性を優先する。

| 処置                               | 適用基準                                                                                                                                                                                        |
| ---------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| activeのまま更新                   | 現在のRequirement、設計、Task、未解決事項、安全制約、現在有効な実装・migration状態の要約。古い技術名や失効した挙動は本文から削除し、現行contractへ直接置換する。                                |
| retained historyへ退避             | 承認済みL3/L4 Decision、重要な棄却理由、security finding、再発防止や現行判断の説明に必要なTechnical Discovery。current本文には後継IDと短い理由だけを残す。                                      |
| 完全削除                           | 未承認draft、重複説明、採用されなかった一時案、consumerと固有根拠を持たないprobe、再生成可能なderived view/cache。                                                                              |
| append-only recordとして原位置保持 | sealed event/receipt、exclusive-createされたraw evidence run、適用済みmigration file、deployment/audit記録など、過去の正確な実施内容自体が証拠である記録。current canonicalの要約とは分離する。 |

### 現行成果物の編集

- active canonicalを変更履歴や棄却案の保管場所にしない。現在の契約だけを自己完結して記載する。
- sealed receiptが参照するcanonicalもOwnerが更新できる。更新後は旧receiptを変更せず`stale`として扱い、新しいreview・approval等が必要なら新eventと新receiptを使う。
- 旧内容が現行判断の理解に不要なら、注記や打消し線を残さず削除する。
- 旧内容の理由が必要なら、現行本文には後継Decisionまたはretained historyへの一つのlinkと短い要約だけを置く。
- provider非依存の製品判断など、変更後も有効な部分は維持し、失効した技術固有表現だけを置換する。

### Retained history

- 履歴はOwnerを維持したまま`archive/{artifact-class}/...`へ退避できる。current successorまたは後継eventから、履歴ID/pathと短い退避理由を一度だけ参照し、archive専用indexや本文コピーは作らない。
- `archive/**`はcurrent canonicalでもderived viewでもなく、通常のPlanning入力として一括読込みしない。provenance review、migration、security/incident調査、regression分析、または利用者の明示要求がある場合だけ必要なIDを読む。
- receiptが参照するcanonicalを同じpathで更新した場合、旧receiptはdigest不一致により`stale`となる。退避・削除でsubject pathがなくなる場合は`missing`または`unknown`になり得る。いずれもcurrent扱いせず、旧receiptを再bind/resealしない。必要なら後継eventと新receiptを作る。

### 削除guard

削除または移動の前に、Owner Skillは次を確認する。

1. current canonical、Decision、Discovery、Task、handoffからの参照。
2. sealed receiptまたは外部eventとのdigest/path binding。
3. 実装、migration、外部system状態の説明に必要か。
4. L3/L4承認、security finding、非自明な棄却理由、再現に必要な固有evidenceを含むか。
5. 同じ意味を持つcurrent successorが存在するか。

1に該当する場合は先に参照をcurrent successorへ更新する。2に該当するcanonicalは更新・退避・削除できるが、旧receiptを`stale`、`missing`、`unknown`のいずれかとしてcurrent扱いせず、event/receipt自体は変更しない。3または4に該当する内容はactive要約、retained history、append-only recordのいずれかで保持する。L3/L4承認根拠、security判断、実装済み機能のdecommission記録を完全削除するには、影響と推奨処置を説明して人間Decisionを得る。

### 下流への影響

- canonicalの置換、退避、削除でdigestまたは参照が変わる場合、下流receiptをcurrent扱いしない。
- obsoleteなTaskはTask Ownerへ戻し、derived handoff/cacheは削除またはcanonicalから再生成する。derived outputを履歴保存のため手編集しない。
- current navigation、traceability、backlogはactive successorだけを指し、retained historyを通常の依存としてDAGへ戻さない。

## `.ai` retained assets

- `.ai/workflow/decision-policy.md`: AIと人間の判断境界であり、codeから導出できないためcanonicalとして残す。
- `.ai/skill-tests/**`: 複数Skill rootを横断するeval catalogとして残す。YAMLはvalidator入力であり、利用者のworkflow入力ではない。
- `.ai/workflow/implementation-skills.yaml`: generatorが作るcompatibility view。
- `.ai/workflow/state.yaml`と各Featureの`implementation-handoff.yaml`: 旧workflowの観測snapshot。current receiptへ昇格せず、移行完了後retireする。
- `.ai/workflow/artifact-map.yaml`: 移行中のOwner/derived classification設定。利用者に編集を求めず、Skill構成変更時にarchitecture checkで整合を検査する。
