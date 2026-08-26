---
name: impl-react-admin-ui
description: topic2htmlの承認済みReact管理画面、画面状態、操作、同一origin HTTP連携、accessibility、responsive挙動を実装する。Server policyや業務要件を決めない。
---

# React Admin UI Implementation

## Scope

- Taskに含まれる画面state、操作、same-origin client、component composition、accessibility、responsive、局所testを担当する。
- shadcn固有のregistry/preset/component変更は`shadcn`へ委譲し、変更fileと検証結果を受け取る。

1. current Task、画面/operation contract、Decision、preflightを確認する。
2. 現在のcomponent、CSS、Storybook、test、HTTP client patternをrepositoryから観測する。「コードがまだない」等の固定記述を使わない。
3. loading/empty/success/validation/authorization/service failure、keyboard/focus、responsive、秘密情報非表示を実装する。
4. shadcn component、registry、preset操作が必要なら`shadcn`をcalleeとして使用し、registry規約を複製しない。
5. 承認されていないServer auth、business rule、pixel仕様を発明しない。
6. format/lint/build/Storybook/unit/E2E evidenceを記録する。

## Failure inventory

loading/empty/successだけでなく、double submit、stale response、unmount、focus restoration、authorization/service failure、狭幅、秘密非露出を対象画面のriskに応じて検討する。

## Escalation and validation

Server認可、business rule、画面のpublic operationを変える必要があれば`decision_required`。局所component境界は現行patternから自律的に決める。root `frontend:verify`のうち関連format/lint/build/CSS/Storybook/unit/E2Eを実行する。

Project-wide a11y/boundary checkはroot script/CIが所有する。完了はverification/conformanceから導出する。
