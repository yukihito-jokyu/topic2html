# Feature依存関係

実装・Acceptanceの依存DAGは次のとおりとする。これは事業優先度ではない。

```text
Google本人確認 → FEAT-001 → FEAT-003 → FEAT-002
                                  ├────→ FEAT-004
                                  └────→ FEAT-005
```

| consumer | dependency type | provider | 必要な契約 |
| --- | --- | --- | --- |
| FEAT-002 | `requires` | FEAT-003 | 修正元metadata/payload read、合格HTMLのcontent/version原子登録。FEAT-002成功のAcceptanceに必須 |
| FEAT-003 | `shares_contract_with` | FEAT-002 | job ID、source IDs、合格HTML、result IDsの境界。FEAT-003自体はFEAT-002出力をfixtureで代替して独立検証可能 |
| FEAT-004 | `requires` | FEAT-003 | 管理対象content/version |
| FEAT-005 | `requires` | FEAT-003 | 表示対象versionと公開状態 |

FEAT-003はcontent/versionのOwnerであり、FEAT-002のtableやworkerを所有しない。FEAT-002のgeneration schemaはFEAT-003へ物理外部キーを持たず単独適用できる。FEAT-002はFEAT-003のread・registration portが利用可能になるまでrevision受付と成功確定を有効化しない。

Initial Designで確定する永続化・認可・生成HTML隔離方針は、FEAT-002、FEAT-003、FEAT-005の前提となる。FEAT-004は公開閲覧の前提ではない。
