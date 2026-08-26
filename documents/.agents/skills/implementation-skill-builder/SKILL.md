---
name: implementation-skill-builder
description: 承認済みhandoff、technology constraints、AGENTS、現行code patternから再利用可能なproject固有Implementation Skillを作成・更新する。Feature実装や新Decisionには使わない。
---

# Implementation Skill Builder

共通のmicro structureは`../../skill-references/skill-directory-contract.md`を使う。

1. approved handoff、Decision、AGENTS、repository code/test/commandをread-onlyで調査する。
2. 既存Skillとのtrigger・technology surface・Owner output重複を判定する。reference/profileで足りるなら新設しない。
3. 1 Task専用でなく、複数Taskに再利用できるcapability boundaryを定義する。
4. Skill directoryに`SKILL.md`、必要時だけ`references/`、Skill固有`scripts/`と`tests/`、`evals/`を置く。
5. 複数Skill/CIが使うDAG、state、receipt、project invariant scriptはSkill外へ置く。
6. current repository evidenceのpath/version/fingerprintと検証commandを記録し、固定的な「まだcodeがない」のような現況文を埋め込まない。
7. `draft → structural validation → positive/negative/edge evalの実行・採点 → independent review → atomic promotion`の順で更新し、旧versionへ戻せるsnapshotを保持する。catalogの存在をeval成功とみなさず、実出力とgrader結果を保存する。
8. registryはactive Skill metadataから生成し、手編集しない。generatorはcapability重複とstale evidenceを、architecture checkerはmissing eval catalogを拒否する。意味品質はScriptが推測せず、保存済みgrader結果と独立reviewで判定する。

Product rule、architecture、security policy、file/symbol contractを新しく発明しない。不足はOwner Decisionへ戻す。
