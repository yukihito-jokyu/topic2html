---
name: impl-go-server-postgres
description: topic2htmlの承認済みGo Server、PostgreSQL、migration、外部Server境界を実装する。Reactだけの変更や製品rule再決定には使わない。
---

# Go Server / PostgreSQL Implementation

## Scope

- Gin HTTP adapter、usecase/domain、outbound port、PostgreSQL/external adapter、migrationのうち、Taskのtechnology surfaceに含まれる部分だけを担当する。
- capability metadataは`capability.json`、共通検証入口はroot `Taskfile.yml`と`scripts/`が所有する。
- broker-only TaskでDB/migrationを、migration-only TaskでHTTPを先取りしない。

1. current Task/handoff、Decision、operation/data/error/test contractとpreflight receiptを確認する。
2. 現行repositoryのpackage、HTTP adapter、usecase/domain、port、PostgreSQL adapter、migration、test patternを観測する。固定の現況説明をSkillへ書かない。
3. request validation、認可境界、parameterized SQL、transaction/rollback、migration順序、外部Server timeout/error mappingを承認contractどおり実装する。
4. Browser、生成HTML、log、fixtureへ秘密値を出さない。
5. Task scope外のProduct/architecture判断が必要なら実装で決めず`decision_required`を返す。
6. format、unit/integration、migration、HTTP contract検証を実行し、command evidenceを外部captureへ渡す。

## Escalation

public wire、永続dataの意味、migration compatibility、認可・secret policy、外部serviceの再試行方針を承認済みcontractから変える必要があれば`decision_required`を返す。局所的なpackage/file/symbolの選択は現行codeとtestから自律的に決める。

## Validation

Taskに関連する`backend:lint`、`backend:coverage`、`backend:integration`、migration/HTTP testをroot Taskfileから選ぶ。coverageやarchitecture gateをSkill内に複製しない。

Project invariantの秘密値・SQL・migration checkはSkill-localでなくroot`scripts/`/CIが所有する。完了宣言はverification/conformance後にorchestratorが導出する。
