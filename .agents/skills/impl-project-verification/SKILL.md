---
name: impl-project-verification
description: topic2htmlのGo、React、PostgreSQL、外部境界を横断するtest harness、fixture、unit/integration/HTTP/E2E検証を実装・実行する。製品仕様は決めない。
---

# Project Verification

## Scope

- Feature実装Skillが所有する局所testを奪わず、複数component/境界を跨ぐmatrixとfixtureを所有する。
- approved acceptanceからunit、integration、HTTP、migration、E2Eの必要範囲を決める。
- command、cwd、tool version、git revision、base/head、input/output checksum、exit、untracked/generated分類をraw evidenceへexclusive-createする。`--input`はcanonical root-relative keyへ正規化し、capture時worktree bytesと観測revisionのGit regular blob（100644/100755）を一致確認する。
- `pass`は全required command 0、`failed`は少なくとも一つの非0 evidenceと対応させる。
- verification eventをcurrent implementation event IDへ結び付ける。retry後に旧verificationを再利用しない。
- 実行matrix自体はSkillを使わないCIでも必要なためroot script/Taskfileが所有する。

## Matrix design

Acceptanceごとに`oracle`、`command`、`fixture`、`failure injection`、`evidence path`を対応させる。concurrency、migration rollback、external process cleanup、timeout、security境界がcontractにある場合は、coverage率だけで代替しない。

checkpoint依存attestationを検証する場合は、`checkpoint-verification`と`checkpoint-conformance`を別matrix行・別eventとして扱う。raw evidenceを所有するのは`checkpoint-verification`だけであり、checkpoint-conformanceはそのcurrent verification/raw bindingを参照して、承認済みcheckpoint revision、canonical/handoff bytes、repository/current HEAD、active session、参照順・identity分離・retry chainとapproved contract適合を確認する。checkpoint-conformance用の別raw evidenceは作成しない。

検証結果から導出できる依存解放の投影名は`dependency_attested_tasks_in_current_session`に限定する。これは同一session内の依存Task開始判断にだけ使い、通常のTask/Feature completion、`implementation-completion`、host ledger completion、`external_dependencies`へ昇格させない。片側欠落、順序・identity違反、staleなapproval/checkpoint/canonical/handoff/session/repository、改変・symlink・owner/mode不正のraw evidence、過去implementationの帰属はすべてfail-closed failure injectionへ含め、旧verification/conformanceを再利用しない。

phase-sensitive回帰ではHEAD==checkpointのpair解放と、HEAD advance後の新規preflight拒否を分けて検証する。pair closure < preflight < implementationの開始済みattemptだけは、base checkpoint、checkpoint ancestor、記録済みcurrentからHEADまでのstrict workflow-only chain（effective current==repo HEAD）、changed paths/blob/clean、retry/currentness/identityを確認したうえでfrozen basisによる通常verification/conformanceを許可する。通常phaseではhead==current==repo HEADを要求する。stale pairを複数Taskへ横展開せず、host ledgerでもこの開始条件を共有する。

post-head後に旧verification/conformance rawがstaleになった場合は、旧event/receiptを再利用せず、同一implementation eventを参照する新verification→新conformance retryをcurrent effective revisionへ束縛する。subject-id付き検証ではsemantic stale/failed attemptをdependency closureへ限定し、malformed/security/contract findingはglobal blockingとして残す。
host ledgerのcheckpoint frozen basisを使うimplementationだけに、changed pathsと完全一致する`head_blob_digests`/`current_blob_digests`を必須入力としてGit blobとclean statusを検証する。通常・historical implementationへ遡及せず、HEAD advance後もcheckpoint検証自体はskipせず、pairを新規preflightへ再利用しないことを確認する。
clean statusの除外は正規current receiptと検証済みlock/stagingに限定し、未知untracked、製品/契約変更、repo内raw、未参照・改変sealed receipt、任意`.ai`をfailure injectionへ含める。

## Escalation and completion

testがcontractの欠落・矛盾を示す場合は期待値を実装都合で変えずOwnerへ戻す。verification eventをcurrent implementation eventへ結び、conformance reviewerが同じraw evidenceを再検証できるまで完了にしない。
checkpoint attestationだけで実装・Task・Featureの完了を報告しない。host_ledgerおよびsession evidence schema v1/v2の既存互換経路を維持し、session evidenceからdurableなreceiptやstart/completion gateを生成しない。
