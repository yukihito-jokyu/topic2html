# TD-FEAT-002-001 結論

Outcome: **decision_required**

## Fact

- Probe環境はGo 1.26.6、darwin/arm64、repository revision `5b6b87b87e925f3e82b19a3c920bbadbde2b282f`である。設計資料のGo 1.26.5とpatch versionが異なるため、Feature Designでは1.26系の固定方法を別途整合させる必要がある。
- 現行依存の`golang.org/x/net/html` v0.58.0は、12 fixtureすべてをParse errorなしで処理した。重複属性、誤nesting、未終了comment、code fence、前置きもerrorにならなかった。公式資料も、`Parse`が暗黙node生成、親子関係変更、明示tagの破棄を行いうることを説明している。
- Nu HTML Checker 26.8.23（commit `9b5b796`、JAR SHA-256 `5d9cca4d2067a0124f1c8ba73c37c03952f87ebf869fa156aef11840f4647067`）は、代表的なParse error、doctype欠落、fragment、code fence、前置き、空titleを検出した。空bodyはerrorにしないため、DEC-FEAT-005固有条件は別検査が必要である。
- Nu HTML Checkerは、構造が完全な`valid-format-only.html`も`img`の`alt`属性欠落というHTML conformance errorで不合格にした。JSONの`type: error`はParse errorとほかのspec violationを安定したcodeで区別せず、message文字列filterは公開契約にできない。
- Nuの同一commandを2回実行したstdout digestは一致した。fixture範囲では決定論的である。
- remote Nu serviceはHTML本文をproject外へ送信する。生成HTMLと入力由来情報を外部共有serviceへ送らない境界に適合しない。
- JustGoHTMLの公式package資料はParse error収集APIを示す一方、version定数が`0.1.0-dev`で、tree constructionのHTML5 edge case対応を開発途上としているため、現時点のproduction判定基盤には採用できない。

## Interpretation

- `x/net/html`と明示的なdoctype・envelope・title・body検査だけでは、DEC-FEAT-005の「Parserの暗黙補修が必要な構造エラーを不合格にする」を満たさない。これを補う独自HTML5 Parse error checkerの実装は、HTML parsing algorithmを再実装する高riskな選択になる。
- self-hosted Nu HTML CheckerとFEAT-002固有のenvelope検査を組み合わせれば、承認済みの厳格さを実現できる。ただしParse errorだけを安定して選別できないため、error-levelのHTML conformance violation全体を不合格にする必要がある。
- self-hosted Nuの採用は生成HTMLを外部へ送らないが、Go/Nodeだけだった実行・依存・更新・配備境界へchecker binaryまたはJava runtimeを追加する。これはFeature内のlibrary選択ではなく、Initial Designの技術制約変更を要する。

## Limitation

- Fixtureは代表例であり、WHATWG/W3Cの全conformance corpusを再実行していない。
- Nuを常駐serviceにする場合の起動、timeout、crash recovery、resource上限、linux環境は未検証である。採用後に接続方式の追加probeが必要である。
- Nu releaseの`latest`はrolling tagである。採用時はversion、commit、artifact digestを固定し、更新時にfixtureを再実行する必要がある。
- 実生成物のサイズ分布と検証性能は未測定である。

## Decision impact

現行制約内で全Acceptanceを満たす候補はない。次のいずれかを人間が選ぶ必要がある。

1. self-hosted Nu HTML Checkerを技術境界へ追加し、Nuの全error-level conformance violationとFEAT-002固有envelope違反を不合格にする。
2. `x/net/html`と固有envelope検査だけを使い、HTML5 Parserの暗黙補修を許容するようDEC-FEAT-005を緩和する。

厳格な完全文書を版にする承認済み意図を維持できるため、1を推奨する。ただしInitial Designの技術制約変更として承認・記録し、Nuをremote共有serviceとして利用しない。

## 再現手順

- `go run probe/xnet_parse.go fixtures`
- `java -jar vnu.jar --format json --errors-only --stdout --no-langdetect fixtures`
- JARのSHA-256を公式release asset digestと照合する。

## 一次資料

- `golang.org/x/net/html`: https://pkg.go.dev/golang.org/x/net/html
- WHATWG HTML parsing errors: https://html.spec.whatwg.org/multipage/parsing.html#parse-errors
- Nu HTML Checker: https://github.com/validator/validator
- Nu JSON result model: https://github.com/validator/validator/wiki/Output-%C2%BB-JSON
- JustGoHTML: https://pkg.go.dev/github.com/danielzayas/justgohtml

