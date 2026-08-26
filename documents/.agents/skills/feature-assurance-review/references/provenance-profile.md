# Provenance Profile

## Authoritative inputs

Requirement、Business Rule、NFR、Constraint、approved Decision、Initial Design、Technical Discovery evidence、対象Feature Designを使う。Task、handoff、実装、過去reviewの結論はpassの根拠にしない。

## Review matrix

全contract/operation/state/error/transaction IDを`checked`、`finding`、`not_applicable`の一つに対応させる。次を反証する。

- 原典と設計の意味が一致するか
- 資料間でstate、error、transaction、権限の意味が矛盾しないか
- Assumptionがpublic contract、security、永続dataの意味を無承認で変えていないか
- Technical Discoveryの結論と対象versionが引用されているか
- 非対象やshared ownerをFeature側で再定義していないか

ID markerの存在は全件閲覧の証拠にはなるが、意味一致の証拠にはならない。
