# Implementation Assurance Profiles

## Preflight

- Task IDとcurrent approval/handoff digestを固定する。
- dependency Task、未解決Decision、technology surfaceに対するSkill capability、baseline revisionを確認する。
- `implementation: absent`を正常とし、実装eventや完了evidenceを要求しない。
- 不足が実装方法の局所選択なら開始可、Product・architecture・security contractなら開始不可とする。
- `session_evidence` schema v2では、active session、同一repository/canonical、イベント参照順とretry chain、preflight/実装/verification/conformance identityの相互分離を検査する。v1はplanning-ready専用であり、session evidenceからdurable gateやreceiptを導出しない。

## Checkpoint conformance

- `checkpoint-verification`のcurrent eventを必須入力とし、`host_ledger`ではそのcurrent receiptも束縛する。approval、checkpoint revision、canonical/handoff bytes、repository/current HEAD、active session、raw evidenceのowner/mode/symlink/revision/digestと機械可読bindingを同じsubjectへ束縛して検査する。raw evidenceはcheckpoint-verificationだけが所有し、checkpoint-conformanceはそのcurrent raw bindingを意味監査する。
- `checkpoint-verification → checkpoint-conformance → preflight`の参照順、別identity、同一current checkpoint、retryのsequence/直前`supersedes`を確認する。片側欠落、stale、順序逆転、identity衝突、過去eventの再利用は`failed`または`changes_requested`としてfail-closedにする。
- checkpointが直接観測した依存Taskだけを`dependency_attested_tasks_in_current_session`へ投影できる。投影は同一sessionの依存解放に限定し、Task/Feature completion、通常の`implementation-completion`、host ledger completion、`external_dependencies`の充足を導出しない。
- historical implementation attributionを禁止する。過去のimplementation、verification、conformance、completionをcurrent checkpointの適合・依存attestationとして再利用しない。
- pairは`HEAD == checkpoint`時だけ新規preflightのdependency basisへ再利用できる。HEAD advance後はstale pairを新規preflightまたは複数Taskへ横展開せず、pair closure < preflight < implementationの既開始attemptだけを、直接preflight参照、`base_revision == checkpoint`、checkpoint ancestor、frozen phaseでは記録済みcurrentからHEADまでのstrict workflow-only chain（導出される`effective_current_revision == repo HEAD`を含む）、changed paths/blob/clean、retry/currentness/identityの再検証後にfrozen basisで継続させる。通常phaseでは`head_revision == current_revision == repo HEAD`を要求する。
- host ledgerのcheckpoint frozen basisを使うimplementationだけにchanged pathsと完全一致する`head_blob_digests`/`current_blob_digests` sha256 mapを要求し、通常・historical implementationには遡及せず、HEAD advance後もcheckpoint pairのancestor/raw/approval/currentnessを検証する。
- host clean判定はcurrent receiptと検証済みlock/stagingだけを除外し、未知untracked、repo内raw、未参照・改変sealed receipt、任意`.ai`を不成立とする。
- `checkpoint-conformance`は実装後`conformance`、実装前`preflight`、および`checkpoint-verification`と兼任せず、別reviewer identity・別eventを作る。`host_ledger`では別receiptも作成し、`session_evidence`ではreceiptを生成・要求しない。
- post-head chainではfrozen attempt（`base < head < current`）からHEADまでのlinear/non-merge・clean history、`changed_paths == git diff base..head`、実装各commitのpath限定、post-head各commit/aggregateの13 path workflow allowlistを確認する。canonical/handoff/product/implementation/receipt/raw/ledger/discussion交差、modify→revert、add-then-revert、rename/delete/type changeを拒否し、frozen attemptだけblob mapを要求する。`head == current == HEAD`の通常attemptと、HEADが後続へ進んだhistorical attemptは既存event shapeとcommit履歴互換を維持し、post-head限定検査を適用しない。raw verificationはeffective current revisionへ新規retryされたものだけ、通常conformanceはbase..effective_current全体を対象とし、host ledger/session evidence v2で同じvalidatorを共有する。
- `subject-id`付きgateでは構造不正・security・contract malformedをglobal blocking、意味的なstale/failed attemptを対象dependency closureだけへ適用する。statusの全finding表示とgate判定用集合を分離する。

## Conformance

- implementation eventのbase/head/current revision、changed paths、dirty/untracked/generatedの範囲を固定する。
- Acceptance→approved contract→diff→fresh verification evidenceの対応を全件確認する。
- test passと仕様適合を分け、Task外のpublic contract、migration、secret、隔離境界の変更を監査する。
- 古いverification、実装者の自己申告、coverage率だけをpass根拠にしない。
- raw verificationはOS一時領域のregular fileだけを対象にし、owner/mode/symlink、session/repository/cwd/revision/argv/exit/digest、canonical root-relative input key、対象revisionのGit regular blob digest、実装base/head ancestryとchanged paths/blob不変性を再検査する。checkpoint rawはcheckpoint revision、通常／post-head verification rawはcurrent revisionへ束縛し、current worktree bytesを過去revisionの代用にしない。
- checkpoint attestationを実装の完了根拠へ昇格させず、current implementation eventとfresh verification evidenceのないcompletionを拒否する。

## Finding routing

- implementation defect: implementation ownerへ戻す。
- test/evidence defect: verification ownerへ戻す。
- design/requirement defect: planning ownerへchange requestを返す。
- Product・securityの価値判断: 影響と選択肢を説明し`decision_required`とする。
