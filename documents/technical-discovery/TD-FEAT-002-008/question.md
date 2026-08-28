# TD-FEAT-002-008 — GLM Coding Planのapplication利用可否とLiteLLM候補

## Question

契約済みGLM Coding Planのquotaをtopic2htmlからself-hosted LiteLLM経由で利用できるか。利用できない場合、どの技術証拠を一般API候補へ保持できるか。

## 背景

- 利用者はGLM Coding Planを契約済みであり、Coding PlanをLiteLLMから利用する方針を示した。
- Coding Planは一般APIとは異なる専用endpointとsubscription quotaを使う。
- topic2htmlは利用者自身が使うapplicationだが、Coding Planの契約条件は利用人数とは別に利用scenarioを制限する可能性がある。
- Coding Planの現行対象modelと、TD-FEAT-002-007で選んだ`zai/glm-5`は一致しない可能性がある。

## Acceptance

1. Z.AI公式の契約条件から、独自applicationによるCoding Plan quota利用可否を確定できる。
2. Coding Plan専用endpointと現行対象modelを区別できる。
3. LiteLLM 1.97.0のmetadata比較から、Coding Plan判断が棄却された後も保持できる技術証拠を特定できる。

## 棄却条件

- 独自application利用の可否を公式契約条件から判断できない。
- 一般APIとCoding Planのendpoint/model判断を混同する。
