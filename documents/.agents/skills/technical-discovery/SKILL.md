---
name: technical-discovery
description: 設計を左右する未検証の技術主張について候補比較、実験、version/runtime確認を行い、採用判断に使える証拠を作る。単なる一般調査には使わない。
---

# Technical Discovery

## Trigger

Initial/Feature Designで、技術、library、version、API、性能、互換性、migration、外部境界の未検証仮定が実装contractを左右するとき。

最初に`../../skill-references/workflow-contract.md`、`artifact-contract.md`、`../../../.ai/workflow/decision-policy.md`を読む。

## Outputs

実験が必要な場合だけ`technical-discovery/{id}/question.md`、`experiment-plan.md`、`conclusion.md`をcanonicalとする。raw command evidenceは`evidence/runs/{run_id}.json`へexclusive-createし、`evidence.json`は索引とする。未検証の技術主張がなく`not_required`の場合はevent assertionだけを記録し、空のDiscovery成果物を作らない。

実験設計とevidenceの必須項目は`references/experiment-contract.md`に従う。Skill配下にscriptを追加する場合は`../../skill-references/skill-directory-contract.md`の所有条件を満たすこと。

## Flow

1. 一つの反証可能なquestion、制約、acceptanceを定義する。
2. 現状維持を含む候補を比較し、棄却条件を置く。
3. 最小prototypeまたは実commandで動作を検証する。version、cwd、git revision、input/output checksum、exitをcaptureする。
4. evidenceと解釈を分離し、再現手順と限界を書く。
5. `pass`、`failed`、`decision_required`を意味どおりeventへ返す。技術実験の`question.md`を人間Decisionの記録に流用せず、証拠後も人間の意味選択が必要なら依存先OwnerのDecisionへ戻す。調査不要なら成果物を作らず`not_required`を返す。
6. 結論を依存Decision/Feature Designへ反映し、evidence変更で下流receiptがstaleになることを確認する。

ユーザーへYAMLや実験schemaを書かせない。外部event APIがない環境では誤操作検出までを保証し、暗号的真正性を主張しない。
