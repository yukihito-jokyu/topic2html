# Experiment Contract

## Question

- decisionに必要な一つの反証可能な主張
- 比較候補と現状維持案
- 判定指標、許容範囲、棄却条件
- 対象version、runtime、OS、外部境界

## Experiment

production全体を作らず、判断を覆せる最小のprobeを使う。成功経路だけでなく、失敗、timeout、互換性、再実行、必要なら性能の境界を含める。

raw evidenceには少なくとも次を含める。

- argvとcwd
- tool/library/runtime version
- repository revisionとdirty/untrackedの有無
- input/outputのchecksum
- exit code、stdout/stderr参照
- 開始・終了時刻と実行identity

## Conclusion

`fact`、`interpretation`、`limitation`、`decision impact`を分ける。一般的な推測より実際のprobeを優先し、再現できない結果を確定contractの根拠にしない。証拠が棄却条件を満たす場合、元の候補へ都合よく戻さずDecisionと下流設計を更新する。
