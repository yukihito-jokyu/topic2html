# Implementation Assurance Profiles

## Preflight

- Task IDとcurrent approval/handoff digestを固定する。
- dependency Task、未解決Decision、technology surfaceに対するSkill capability、baseline revisionを確認する。
- `implementation: absent`を正常とし、実装eventや完了evidenceを要求しない。
- 不足が実装方法の局所選択なら開始可、Product・architecture・security contractなら開始不可とする。
- `session_evidence` schema v2では、active session、同一repository/canonical、イベント参照順とretry chain、preflight/実装/verification/conformance identityの相互分離を検査する。v1はplanning-ready専用であり、session evidenceからdurable gateやreceiptを導出しない。

## Conformance

- implementation eventのbase/head/current revision、changed paths、dirty/untracked/generatedの範囲を固定する。
- Acceptance→approved contract→diff→fresh verification evidenceの対応を全件確認する。
- test passと仕様適合を分け、Task外のpublic contract、migration、secret、隔離境界の変更を監査する。
- 古いverification、実装者の自己申告、coverage率だけをpass根拠にしない。
- raw verificationはOS一時領域のregular fileだけを対象にし、owner/mode/symlink、session/repository/cwd/revision/argv/exit/digest、実装base/head ancestryとchanged paths/blob不変性を再検査する。

## Finding routing

- implementation defect: implementation ownerへ戻す。
- test/evidence defect: verification ownerへ戻す。
- design/requirement defect: planning ownerへchange requestを返す。
- Product・securityの価値判断: 影響と選択肢を説明し`decision_required`とする。
