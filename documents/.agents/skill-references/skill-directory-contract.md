# Skill Directory Contract

## 最小構造

```text
skill-name/
├── SKILL.md
├── references/   # profile、判定表、技術詳細など選択的に読む資料
├── assets/       # template・生成物の素材
├── scripts/      # このSkillだけが所有する決定論的処理
├── tests/        # Skill-local scriptのunit/fixture test
└── evals/        # trigger・意味判断・禁止行為の評価case
```

`SKILL.md`は該当するTrigger、Owner、フロー、停止条件、次ゲートだけを持つ。canonical artifactを持たないadvisory SkillにOwner/Exitを形式的に強制しない。OrchestratorはRouting/Exit、ReviewはProfile/Output/Exit、ImplementationはScope/Escalation/Validationを優先する。長い判定表やprofile詳細は`references/`へ分離する。実物の再利用がない空directoryは作らない。

このprojectではPlanning/Implementationの異なるSkill rootを一つのeval catalogで検査するため、Skill-local `evals/`の代わりに`documents/.ai/skill-tests/{skill}/`をcanonical配置とする。同じcaseを両方へ複製しない。YAMLはproject validatorの入力形式であり、workflowを利用するユーザーに作成・編集を求めない。

## ScriptをSkill内へ置く条件

次をすべて満たす場合だけ`scripts/`へ置く。

1. そのSkill固有のoutputだけを扱う。
2. 他Skill、CI、人間が共通利用するproject invariantではない。
3. そのSkillを削除するとscriptも不要になる。
4. 入力、出力、exit code、副作用、再実行性をtestで固定できる。

DAG、state導出、receipt、artifact ownership、複数Skillが使うschemaは`tools/`またはroot`scripts/`で所有する。Skill本文に擬似codeを複製しない。

## EvalとTestの分離

- `tests/`: 同じ入力に同じ出力を求める機械テスト。
- `evals/`: LLMの選択・説明・判断の評価。positive、negative、edgeを含める。
- 共通workflowのfixtureはSkill内でなく`tools/workflowctl/fixtures/`で所有する。

Evalは決定論的な構造検査と意味評価を区別する。構造チェックのpassを、設計内容の妥当性の証明として扱わない。
