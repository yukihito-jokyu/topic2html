---
name: feature-assurance-review
description: 1 Feature設計をprovenanceまたはimplementabilityの独立lensで反証する。設計変更やTask作成は行わず、lensごとに別reviewer・別receiptを要求する。
---

# Feature Assurance Review

## Profiles

- `provenance`: Requirement、Business Rule、Decision、foundation、discovery evidenceからの由来・矛盾・範囲逸脱を監査する。
- `implementability`: persistence、wire、operation、configuration、migration、error、test、external boundaryが再設計なしで実装できるか監査する。

profile固有の入力と反証matrixは`references/provenance-profile.md`または`references/implementability-profile.md`を、directory責務は`../../skill-references/skill-directory-contract.md`を読む。

同じ実行で両profileを兼任しない。設計者、もう一方のreviewerと異なるidentityを使う。

## Flow

1. profile、feature ID、authoritative inputs、対象digestを固定する。
2. downstream Task/handoffや既存review結論を根拠に使わず、原典から反証する。
3. contract ID markerはcoverage evidenceにだけ使い、本文の意味一致を自分で確認する。
4. findingにseverity、根拠、反証されたcontract、Owner、必要な戻り先を付ける。
5. `pass`、`changes_requested`、`decision_required`を返す。report本文とevent/receiptを分離する。
6. current event IDだけをappend-only receiptへ封印する。旧eventを再封印しない。

finding説明が必要な場合だけ`features/{feature_id}/assurance/{profile}/{event_id}.md`へ短いreportを置く。合否、identity、scope、digestはevent/receiptが所有し、report本文へ複製しない。

## Exit

両profileが別々にcurrentになるまで、人間承認とTask Breakdownへ進めない。
