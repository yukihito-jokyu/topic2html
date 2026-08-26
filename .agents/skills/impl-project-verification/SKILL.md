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

## Escalation and completion

testがcontractの欠落・矛盾を示す場合は期待値を実装都合で変えずOwnerへ戻す。verification eventをcurrent implementation eventへ結び、conformance reviewerが同じraw evidenceを再検証できるまで完了にしない。
