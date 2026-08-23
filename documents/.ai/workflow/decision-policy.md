# Decision Policy

## Planning成果物の言語

利用者またはプロジェクト規約が別言語を指定しない限り、Planning成果物は日本語で記述する。外部システム名、識別子、コード、引用元の固有表記は必要に応じて原文を維持する。

## L1 — 自律判断

局所的で可逆的かつ、既存の要件・規約・証拠から一意に決まる整理はAIが行う。

## L2 — 仮定付きの自律判断

影響が限定的で後から修正可能な不足情報は、Assumptionとして明示してAIが進める。

## L3 — 人間承認

公開契約、受け入れ条件、運用に影響するが、合理的な推奨案を提示できる判断は人間の承認を得る。

## L4 — 人間決定

製品の目的、対象ユーザー・権限、責任主体、事業ルール、または複数の合理的解釈が振る舞いを大きく変える判断は、人間と議論して決める。

## 承認済みFeature-local Decisionによる再整合

すでに`implementation_ready`となったFeatureで、Feature-localのL3/L4 Decisionが実装契約を変更した場合でも、次のすべてを満たすときに限り、Task/Handoffの再整合を行える。

- Decision本文に利用者の明示承認が記録されている。
- 未承認のL3/L4 Decisionまたは未解決の契約欠落がない。
- 変更は承認済みDecisionとFeature Designへ追従するTask/Handoffの記述・追跡情報に限られ、新しい製品・業務・アーキテクチャ・security判断を加えない。

この再整合は`task-breakdown`が所有するTask/Handoffを更新し、その後に`implementation-readiness-review`を再実行して`pass`を得るまで、Featureを実装可能として扱わない。Decision本文の明示承認は、この限定的な再整合に必要な人間承認記録として使えるが、新しい未承認Decisionを通過させる根拠にはならない。
