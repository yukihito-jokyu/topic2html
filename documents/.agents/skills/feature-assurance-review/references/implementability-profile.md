# Implementability Profile

## Authoritative inputs

provenance receiptと同じdesign digest、Feature Design、approved Decision、Technical Discovery evidence、brownfieldでは現行code・toolchain・migration履歴・test入口を使う。Task/handoffは下流なので参照しない。

## Review matrix

- persistence: schema、constraint、transaction、rollback、migration、compatibility
- wire: request/response、validation、error、versioning、idempotency
- operation/UI: 正常・異常・edge、画面state、操作可能条件、accessibility
- configuration/operation: owner、default、secret、rotation、observability、failure recovery
- external boundary: timeout、retry、partial failure、rate limit、sandbox/trust
- verification: acceptanceごとのoracle、fixture、failure injection、実行入口

現行基盤との差は`expected_change`、`design_gap`、`architecture_conflict`、`migration_risk`に分類する。file pathやframework APIが未固定であること自体を不合格理由にせず、実装者がpublic/persistent/operational contractを再設計する必要があるかで判定する。
