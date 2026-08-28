# DEC-FEAT-017 — 管理者入力の正規化と長さ上限

状態: **承認済み（2026-08-26、L3）**

## 背景

REQ-001からREQ-003は、必須のトピックと任意の表現・重点指示を初回生成入力とする。REQ-007は、合格済み版への自然言語の修正指示を修正生成入力とする。[DEC-FEAT-012](DEC-FEAT-012.md)により、これらは不変入力スナップショットとしてPostgreSQLへ保持し、外部LiteLLMサービスへ送る。

空白だけのトピック、過大な入力、NULなどの制御文字を受理すると、意味のない生成、HTTP・DB・promptのresource消費、再試行ごとの費用増加につながる。一方、短すぎる上限は技術トピック、表現条件、修正意図を十分に記述できなくする。入力の正規化・上限は管理画面とHTTPの公開validation contractになる。

## 未確定点

トピック、任意指示、修正指示をどの規則で正規化し、どの長さまで受理するか。

## Decision driver

- 必須トピックが意味のある非空文字列であることを保証する。
- 日本語、英数字、記号、複数行の自然言語指示を扱える。
- HTTP、PostgreSQL、prompt、provider inputを過大入力から保護する。
- BrowserとServerで同じ上限を説明・検証できる。
- 自動再試行のたびに同じ正規化済み入力を再利用できる。

## 共通規則

全選択肢で、Serverを正本として次を適用する。

- UTF-8として受理し、改行はLFへ統一する。
- 先頭・末尾のUnicode whitespaceを除いてから長さを判定する。
- トピックは空文字を拒否する。任意指示はtrim後に空なら未指定として扱う。
- NULと、TAB・LF以外のC0制御文字を拒否する。
- Unicode normalizationや大文字小文字変換は行わず、管理者の本文を維持する。
- 入力digestは正規化後のUTF-8 byte列とfield境界から生成する。

## 選択肢

### A. トピック500文字・指示4,000文字を上限にする（推奨）

トピックは500 Unicode code pointかつ2 KiB以下、任意の表現・重点指示と修正指示は各4,000 code pointかつ16 KiB以下とする。JSON request body全体は64 KiB以下に制限する。トピックにLFは許可せず、任意指示と修正指示は複数行を許可する。

技術用語、版番号、比較対象を含むトピックと、具体的な表現・修正条件を十分に記述できる。provider contextに対して小さく、64,000 output tokenと修正元HTMLへ入力余裕を残せる。

### B. トピック200文字・指示2,000文字を上限にする

トピックは200 code pointかつ1 KiB以下、各指示は2,000 code pointかつ8 KiB以下、request body全体は32 KiB以下とする。resource消費はさらに抑えられるが、複数条件を持つ詳細な修正指示を分割・短縮する必要が生じやすい。

### C. field別上限を設けず、request body 64 KiBだけを上限にする

入力配分を管理者へ委ねられるが、トピックだけで大半を消費する、修正指示が極端に長いなどの偏りを許す。管理画面でfieldごとの残量を説明しにくく、生成目的に応じたServer validationも弱くなる。

## 推奨

**選択肢Aを推奨する。** トピックと詳細指示を実用的な長さで分け、UTF-8 byte上限とrequest全体上限を併用できる。日本語・記号を維持しつつ、DB、prompt、providerへの過大入力を早期に拒否できる。

## 決定

**選択肢Aを採用する。** トピックはtrim後1から500 Unicode code pointかつ2 KiB以下、任意の表現・重点指示と修正指示は各4,000 code pointかつ16 KiB以下、JSON request body全体は64 KiB以下とする。トピックに改行を許可せず、各指示は複数行を許可する。

Serverをvalidationの正本とし、UTF-8、LF改行、Unicode whitespaceのtrim、制御文字拒否を共通規則どおり適用する。上限または形式に違反した入力から生成処理、入力スナップショット、業務試行を作成しない。Frontendは同じ上限と残量を事前表示するが、Server判定を置き換えない。

## 回答による影響

- Aの場合、500 code point/2 KiB、各指示4,000 code point/16 KiB、body 64 KiBを管理画面とHTTP契約へ固定する。
- Bの場合、より短い上限と32 KiB bodyを固定する。
- Cの場合、field単位の残量表示を行わず、body超過だけを共通input errorとする。
- いずれの場合も、Server validationを正本とし、拒否した入力から生成処理、入力スナップショット、業務試行を作成しない。

## Decision属性

- Decision Level: L3
- 可逆性: 中。管理画面入力、HTTP validation、DB column/check、prompt作成へ影響する。
- 反証条件: 実利用で上限に達する正当な入力が継続的に発生する、provider context制約を変更する、または多言語入力でcode point/byte併用が不適切と判明した場合。

## 利用者回答

2026-08-26、利用者が会話で**選択肢A**を明示回答した。詳細な技術・表現・修正条件を記述できる余裕を残しながら、HTTP、DB、prompt、providerを過大入力から保護する上限として確定した。
