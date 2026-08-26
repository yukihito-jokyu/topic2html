---
name: implementation-assurance-review
description: 実装前preflightまたは実装後conformanceを独立に監査する。製品仕様を決めずコードを変更せず、profileごとに別event/receiptを作る。
---

# Implementation Assurance Review

## Profiles

- `preflight`: current approval/handoff、Task scope、baseline、必要Skill、未決定Decision、開始条件を実装前に監査する。
- `conformance`: approved requirements/design/Decision、implementation event、diff、verification evidence、scope逸脱を実装後に監査する。

共通入力収集とfinding schemaだけを共有し、二つの実行を兼任しない。preflight/conformance reviewer、実装者は相互に異なり、Feature designerと二つのFeature assurance reviewerとも重複させない。

profile固有の入力、監査matrix、finding routingは`references/profile-contract.md`を読む。

## Flow

1. profile、Task ID、base/head、authoritative inputsを固定する。
2. preflightはimplementation eventを要求しない。`implementation: absent`は正常。
3. conformanceはcurrent implementation attemptとcurrent verification receiptを対象scopeへ含める。
4. findingに根拠、逸脱contract、severity、Owner、戻り先を付ける。
5. `pass`、`failed`、`changes_requested`、`decision_required`を意味どおり返す。
6. event ID単位のstagingをexclusive finalizeし、旧eventを再封印しない。

finding説明が必要な場合だけ`documents/features/{feature_id}/implementation-assurance/{task_id}/{profile}/{event_id}.md`へreportを置く。合否、identity、scope、digestはevent/receiptが所有する。

preflight passだけで実装完了にせず、conformance passだけでverification欠落を隠さない。
