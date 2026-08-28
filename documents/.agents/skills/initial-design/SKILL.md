---
name: initial-design
description: Feature横断で変更コストが高い設計基盤だけを確立する。system/domain/data ownership、security、interface、technology constraintsを扱い、全Featureの詳細設計は行わない。
---

# Initial Design

## Owner

`design/{architecture,domain-boundaries,data-ownership,technology-constraints,cross-cutting-concerns}.md`と`design/decisions/**`を所有する。同じruleを複数資料へ書かずID/linkで接続し、Feature固有contractは変更しない。

最初に`../../skill-references/workflow-contract.md`、`artifact-contract.md`、`../../../.ai/workflow/decision-policy.md`を読む。

## Flow

1. Feature mapから横断境界と高変更コストDecisionだけを抽出する。
2. system/domain/data ownership、trust boundary、external boundaryを定義する。
3. error、security、logging、testing、migration、compatibilityの共通原則を置く。
4. 技術候補、version/API、runtime挙動など未検証の主張を`technical-discovery`へ送る。
5. 実験証拠がない技術選択を確定しない。採用・棄却理由と影響FeatureをDecisionへ記録する。
6. deferred項目にはownerと解決時点を付ける。
7. Decision link、coverage、責務重複をScriptで検査する。

## Exit

Feature Designが横断architectureを再決定せず進められ、未検証技術主張が残っていないか明示されている。

次は`feature-design`。技術的未知があれば先に`technical-discovery`。
