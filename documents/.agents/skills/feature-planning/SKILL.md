---
name: feature-planning
description: 正規化要件を価値単位のFeature、shared ownership、typed dependency、traceabilityへ変換する。code layerだけの分割や優先順位の無断決定には使わない。
---

# Feature Planning

## Owner

`planning/{feature-map,feature-dependencies,traceability,backlog}.md`を所有する。Feature本文は`feature-map.md`の一箇所に置き、他資料はIDと関係だけを持つ。

最初に共通workflow/artifact contractと`../../../.ai/workflow/decision-policy.md`を読む。

## Feature contract

各FeatureにID、Goal、Actor、included Requirement/BR、Acceptance、Out of Scope、shared owner、dependency type、statusを持たせる。

## Flow

1. Requirementを利用者価値・観測可能な結果でcluster化する。
2. UI/API/DBなどcode layerだけをFeature境界にしない。
3. shared rule/data/capabilityのownerを一つ決め、consumerはID参照する。
4. dependencyを`requires`、`enables`、`shares_contract_with`、`migration_before`等で型付けする。
5. 全Requirementのcoverageと多重mapping理由を検査する。
6. DAG cycle、孤立Feature、Acceptance欠落をScriptで検査する。
7. MVP/順序は提案できるが、Product priorityは人間Decisionなしに確定しない。

## Exit

Feature境界、依存、shared ownership、要件coverageが一貫し、Initial/Feature Designの入力として十分である。

次はcross-cutting foundationが必要なら`initial-design`、それ以外は対象Featureの`feature-design`。
