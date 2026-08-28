# TD-FEAT-002-001 実験計画

## 仮説

- H1: `golang.org/x/net/html` v0.58.0の`Parse`だけでは、暗黙補修されたParse errorを不合格にできない。
- H2: Nu HTML Checker 26.8.23は代表的なParse errorを検出できるが、Parse error以外のHTML conformance errorも同じerror分類で返す。
- H3: remote checkerは正確性候補であっても、生成HTMLを外部へ送るため採用できない。
- H4: JustGoHTMLはPure GoでParse error収集APIを持つが、versionとconformanceが開発途上ならproduction候補にできない。

## 候補

| 候補 | 期待 | 棄却条件 |
| --- | --- | --- |
| A. `x/net/html` + 明示的envelope検査 | 現行Go依存だけで軽量 | Parse errorが観測できず、独自HTML5 checkerが必要になる |
| B. self-hosted Nu HTML Checker | WHATWG準拠のParse/conformance errorをlocalで取得 | Java/別binaryの運用追加、またはformat-only判定との分離不能 |
| C. remote Nu HTML Checker | 自前runtimeを増やさずB相当の結果 | 生成HTMLを外部serviceへ送るtrust-boundary違反 |
| D. Parse error対応Pure Go Parser | Go process内で完結 | 安定release、十分なconformance evidence、保守性が不足 |

## Probe

1. Runtime、repository revision、dirty/untracked、候補version/digestを記録する。
2. `probe/xnet_parse.go`で全fixtureを`x/net/html.Parse`し、error有無をJSON Linesで出力する。
3. Nu HTML Checker 26.8.23を`--format json --errors-only --stdout --no-langdetect`で全fixtureへ実行し、errorとexitを記録する。
4. valid fixtureとinvalid fixtureの判定差、NuのParse errorとconformance errorの識別可能性を比較する。
5. 同じcommandを再実行し、出力checksumが一致するか確認する。

## Fixture分類

- 合格期待: 完全な最小文書、script/style/external resourceを含む完全文書。
- 形式上は合格期待: `img`の`alt`欠落を含むが、完全な文書構造を持つ文書。
- 不合格期待: doctype欠落、fragment、code fence、前置き、空title、空body、重複属性、誤nesting、未終了comment。

## 実行環境と再現

- Probeはrepositoryに保存し、fixtureも固定する。
- Nu JARは公式release artifactを使用し、SHA-256を照合する。
- 外部serviceへfixtureを送信しない。remote候補は一次資料による境界評価だけで棄却する。
- raw command、時刻、identity、checksum、exit、stdout/stderrを`evidence/runs/`へ記録する。

