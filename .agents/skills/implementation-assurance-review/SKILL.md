---
name: implementation-assurance-review
description: 実装前preflightまたは実装後conformanceを独立に監査する。製品仕様を決めずコードを変更せず、profileごとに別event/receiptを作る。
---

# Implementation Assurance Review

## Profiles

- `preflight`: current approval/handoff、Task scope、baseline、必要Skill、未決定Decision、開始条件を実装前に監査する。
- `checkpoint-conformance`: current `checkpoint-verification`を入力に、approved approval・checkpoint・canonical・handoff・session・repository契約への適合を、実装・通常conformanceとは独立して実装前に監査する。`host_ledger`ではprofile固有のreceiptを作り、`session_evidence`ではcurrent-session eventだけを検査する。checkpointが依存Taskを直接証明する場合でも、completionや外部依存の充足は判定しない。
- `conformance`: approved requirements/design/Decision、implementation event、diff、verification evidence、scope逸脱を実装後に監査する。

共通入力収集とfinding schemaだけを共有し、profileの実行を兼任しない。checkpoint-verification、checkpoint-conformance、preflight、conformance reviewer、実装者は相互に異なり、Feature designerと二つのFeature assurance reviewerとも重複させない。host_ledgerのreceiptもprofileごとに分離する。

profile固有の入力、監査matrix、finding routingは`references/profile-contract.md`を読む。

## Flow

1. profile、Task ID、base/head、authoritative inputsを固定する。
2. preflightはimplementation eventを要求しない。`implementation: absent`は正常。
3. checkpoint-conformanceはcurrent checkpoint-verification event/receipt、approval・canonical・handoff digest、active session、repository revision、依存attestationの直接参照だけを対象scopeへ含める。過去のimplementation/verification/conformanceを根拠として帰属させない。
4. conformanceはcurrent implementation attemptとcurrent verification receiptを対象scopeへ含める。
5. findingに根拠、逸脱contract、severity、Owner、戻り先を付ける。
6. `pass`、`failed`、`changes_requested`、`decision_required`を意味どおり返す。
7. event ID単位のstagingをexclusive finalizeし、旧eventを再封印しない。

finding説明が必要な場合だけ`documents/features/{feature_id}/implementation-assurance/{task_id}/{profile}/{event_id}.md`へreportを置く。合否、identity、scope、digestはevent/receiptが所有する。

checkpoint-conformanceまたはpreflight passだけで実装完了にせず、conformance passだけでverification欠落を隠さない。checkpoint attestationによる`dependency_attested_tasks_in_current_session`は依存解放にのみ使い、通常completion、Feature completion、`external_dependencies`へ昇格させない。
