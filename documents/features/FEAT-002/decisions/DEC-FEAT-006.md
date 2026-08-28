# DEC-FEAT-006 — HTML適合性Checkerの実行境界

状態: **承認済み（2026-08-26、L3）**

## 課題

[TD-FEAT-002-001](../../../technical-discovery/TD-FEAT-002-001/conclusion.md)では、現行Go依存の`x/net/html`がHTML5 Parse errorを報告せず、暗黙補修が必要な不正fixtureもerrorなしで処理することを確認した。Nu HTML Checkerは必要な構造エラーを検出できるが、Parse error以外のHTML conformance errorも同じerror分類で返し、現行のGo/Node実行基盤へ新しいchecker実行境界を追加する。DEC-FEAT-005の厳格さを保つ方式を確定する。

## 選択肢

### A. self-hosted Nu HTML Checkerの全errorを不合格にする（推奨）

version、commit、artifact digestを固定したNu HTML Checkerを、信頼済みアプリからだけ到達できるlocal processまたは内部serviceとして運用する。生成HTMLを外部共有serviceへ送信しない。Nuが返す全error-level HTML conformance violationと、FEAT-002固有のUTF-8・doctype・単一envelope・空でないtitle/body・文書外text検査のいずれかが失敗した場合に不合格とする。warning/infoだけでは不合格にしない。

`img`の`alt`欠落など、Parse errorではないHTML conformance errorも不合格になる。Go/Node以外のchecker artifact、起動・timeout・crash recovery・resource制限・更新検証が必要になるため、Initial Designの技術制約を変更する。

### B. `x/net/html`と固有envelope検査に限定する

現行Go依存だけを使い、UTF-8、doctype、明示的な`html`・`head`・`title`・`body`、空でないtitle/body、文書外textを検査する。新しいruntimeは不要だが、重複属性、誤nesting、未終了commentなどをParserが補修して合格にするため、DEC-FEAT-005の条件を緩和する必要がある。

### C. 新規Pure Go Parserまたは独自checkerを採用する

Go process内で完結できる可能性はあるが、調査時点でParse error APIを持つ候補は安定versionと十分なconformance evidenceを満たさない。独自checkerはHTML5 parsing algorithmの再実装になるため採用しない。

## 決定

**選択肢Aを採用する。** 管理者が確認する前の版候補を、暗黙補修に依存しないHTML適合文書へ限定する。Nuをself-hostし、固定artifactとして運用することで、生成HTMLを外部へ送らず厳格さを維持する。Checkerの横断的なtrust boundary、runtime、固定・更新方針は[DEC-ARCH-004](../../../design/decisions/DEC-ARCH-004.md)を正本とする。

## 承認後の影響

- Nu HTML Checkerの実行境界、固定・更新・配備・監視はDEC-ARCH-004に従う。
- error-levelのHTML conformance violationをすべて形式不合格とする。warning/infoは記録できるが合否へ使わない。
- Nuの生messageやmessage文字列を公開APIの判定codeにしない。`html_conformance_failed`等の安定した内部codeと安全な管理者向け要約へ写像する。
- FEAT-002固有のUTF-8、完全envelope、空title/body、文書外text、1 MiB size上限はGo側で先に検査する。
- [TD-FEAT-002-005](../../../technical-discovery/TD-FEAT-002-005/conclusion.md)に従い、Nu 26.8.23を要求単位のlocal child processとして`-Xmx256m`、stdin入力、JSON出力、hard timeout付きで実行する。[TD-FEAT-002-006](../../../technical-discovery/TD-FEAT-002-006/conclusion.md)により、このchildはGo Backendと同じnetwork namespaceでなく、networkなしvalidator sidecarが所有し、BackendはUDSだけで依頼する。TCP/HTTP serviceは使わない。
- Nu unavailable、timeout、indeterminateは生成結果不合格と区別した内部検証不能として扱い、LLM生成試行回数を消費させない。[DEC-FEAT-013](DEC-FEAT-013.md)に従い、回復専用の一時payloadからNu検証だけを再開する。回復上限到達時は安全な基盤障害として終了し、payloadを削除する。
- 通常CIでは固定checker artifactとfixtureを使い、実外部serviceや資格情報を使用しない。

## 見直し条件

- 十分なconformance evidenceと安定releaseを持つPure Go ParserがParse error APIを提供した場合。
- checker artifact/runtimeを安全にself-hostできないことが配備probeで判明した場合。
- error-level HTML conformance全体ではなく、approved subsetだけを合格条件にする製品要件へ変更する場合。
