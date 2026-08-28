---
name: impl-project-verification
description: topic2htmlのGo、React、PostgreSQL、外部境界を横断するtest harness、fixture、unit/integration/HTTP/E2E検証を実装・実行する。製品仕様は決めない。
---

# Project Verification

## Scope

- Feature実装Skillが所有する局所testを奪わず、複数component/境界を跨ぐmatrixとfixtureを所有する。
- approved acceptanceからunit、integration、HTTP、migration、E2Eの必要範囲を決める。
- command、cwd、tool version、git revision、base/head、input/output checksum、exit、untracked/generated分類をraw evidenceへexclusive-createする。
- `pass`は全required command 0、`failed`は少なくとも一つの非0 evidenceと対応させる。
- verification eventをcurrent implementation event IDへ結び付ける。retry後に旧verificationを再利用しない。
- 実行matrix自体はSkillを使わないCIでも必要なためroot script/Taskfileが所有する。

## Matrix design

Acceptanceごとに`oracle`、`command`、`fixture`、`failure injection`、`evidence path`を対応させる。concurrency、migration rollback、external process cleanup、timeout、security境界がcontractにある場合は、coverage率だけで代替しない。

checkpoint依存attestationを検証する場合は、`checkpoint-verification`と`checkpoint-conformance`を別matrix行・別eventとして扱う。raw evidenceを所有するのは`checkpoint-verification`だけであり、checkpoint-conformanceはそのcurrent verification/raw bindingを参照して、承認済みcheckpoint revision、canonical/handoff bytes、repository/current HEAD、active session、参照順・identity分離・retry chainとapproved contract適合を確認する。checkpoint-conformance用の別raw evidenceは作成しない。

検証結果から導出できる依存解放の投影名は`dependency_attested_tasks_in_current_session`に限定する。これは同一session内の依存Task開始判断にだけ使い、通常のTask/Feature completion、`implementation-completion`、host ledger completion、`external_dependencies`へ昇格させない。片側欠落、順序・identity違反、staleなapproval/checkpoint/canonical/handoff/session/repository、改変・symlink・owner/mode不正のraw evidence、過去implementationの帰属はすべてfail-closed failure injectionへ含め、旧verification/conformanceを再利用しない。

## Escalation and completion

testがcontractの欠落・矛盾を示す場合は期待値を実装都合で変えずOwnerへ戻す。verification eventをcurrent implementation eventへ結び、conformance reviewerが同じraw evidenceを再検証できるまで完了にしない。
checkpoint attestationだけで実装・Task・Featureの完了を報告しない。host_ledgerおよびsession evidence schema v1/v2の既存互換経路を維持し、session evidenceからdurableなreceiptやstart/completion gateを生成しない。
