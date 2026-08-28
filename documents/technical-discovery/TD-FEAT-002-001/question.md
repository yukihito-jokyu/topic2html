# TD-FEAT-002-001 — 完全HTML文書の構造エラー検出

## Question

Go Serverが生成HTMLを外部サービスへ送信せず、DEC-FEAT-005で承認された完全HTML文書の条件と、HTML5 Parserが暗黙補修する構造エラーを決定論的に検出できるか。

## 対象条件

- Runtime: Go 1.26系、darwin/arm64でprobeし、production/CIのlinux/arm64またはlinux/amd64でも再現可能であること。
- 現行依存: `golang.org/x/net/html` v0.58.0。
- 比較対象: `x/net/html`、self-hosted Nu HTML Checker、remote Nu HTML Checker、parse error収集機能を持つ新規Pure Go Parser。
- 生成HTML本文を、信頼境界外の共有Validator serviceへ送信しない。
- 入力は有効なUTF-8、完全なHTML文書、最大サイズ制限適用後であることを前提にする。

## Acceptance

1. 承認済みの完全文書条件に合うfixtureを合格にできる。
2. doctype・`html`・`head`・`title`・`body`の欠落、空の`title`/`body`、文書外説明、Markdown code fenceを不合格にできる。
3. 重複属性、壊れたcomment、誤ったnestingなど、Browser向けParserが暗黙補修する代表的なParse errorを不合格にできる。
4. `script`、`style`、外部resource参照を、形式以外の理由で書き換えない。
5. 判定結果を安定した内部診断codeへ写像でき、Parserの生messageを公開契約にしない。
6. 通常の検証時に外部network、Browser、管理資格情報を必要としない。

## Rejection criteria

- malformed fixtureを合格にする。
- HTML5の誤り回復結果しか観測できず、Parse errorの有無を取得できない。
- 生成HTMLをproject外の共有serviceへ送る必要がある。
- release/versionを固定できない、または現行のGo/CI/配備境界に未承認のruntimeを必須化する。

