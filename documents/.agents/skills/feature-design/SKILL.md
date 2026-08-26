---
name: feature-design
description: 承認済みfoundationと正規化要件から1 Featureの実装中立な詳細contractを設計する。必要な分析を選択し、技術的未知は実験してから確定する。
---

# Feature Design

## Owner

`features/{feature_id}/{requirements.md,design.md,design/**,decisions/**}`のoperation/shared contract、Feature Decision、正式なdesign change requestを所有する。`design/index.md`はnavigationであり、意味contractの本文を重複させない。

## Flow

1. Goal、Actor、Requirement、Out of Scope、上流Decisionを固定する。
2. Featureのriskから必要な分析を選ぶ: scenario、flow、state、sequence、domain、UI state、interface/wire、data/persistence、error、security、concurrency、migration、operation、test。
3. 選ばなかった分析は不要理由を記録する。重要な分岐・境界を文章だけで曖昧にしない。
4. 高影響のDesign Questionに、decision driver、実質的な代替案、採否理由、反証条件、Decision Level、可逆性を記録する。一案だけの説明を「検討」としない。
5. 採用技術、version、library/API、runtime挙動が実装を左右し未検証なら`technical-discovery`を実行し、動作証拠を得る。
6. operationごとにtrigger、precondition、input、validation、main/alternate/error flow、state change、output/error、transaction/rollback、test oracleを定義する。
7. 永続化・wire・設定・migration・外部境界は、実装者が再設計しない具体度まで形式contractを定義する。ただし未承認のfile/symbol/framework APIをTaskへ押し込まない。
8. operation/state/transactionの意味は一つのcanonical資料に置き、概要・HTTP契約・図はID/linkまたは生成viewで接続する。
9. contract IDとoperation/entity IDの関係を登録し、Scriptでconsumer coverageを検査する。markerは意味一致を保証しない。
10. Product意味・security policy・横断architecture変更はDecision/change requestへ送る。

## Exit

- Requirement、Decision、discovery evidenceとtraceできる。
- 正常・異常・edge、運用・migration・testが実装可能な具体度である。
- 「実装時に決める」が公開contractに残っていない。
- 次の`feature-assurance-review`が独立に反証できる。
