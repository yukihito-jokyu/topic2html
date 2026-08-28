# Feature Map

| ID | 機能 | 対象要件 | 依存 |
| --- | --- | --- | --- |
| FEAT-001 | 管理者本人確認と管理アクセス | REQ-026–027 | Google本人確認 |
| FEAT-002 | 解説HTMLの生成と失敗復旧 | REQ-001–005、REQ-007–014、REQ-006（FEAT-005との共同） | FEAT-001、FEAT-003のcontent/version read・registration capability、外部LiteLLMサービスのclient contract、隔離方針 |
| FEAT-003 | 合格済み版と公開の管理 | REQ-015–020 | FEAT-001、永続化・アクセス境界。FEAT-002とは版read・registration contractを共有するが、FEAT-002の実装完了を前提にしない |
| FEAT-004 | 解説コンテンツの整理 | REQ-021–025 | FEAT-001、FEAT-003 |
| FEAT-005 | 安全な公開解説HTML閲覧 | REQ-006、REQ-020、REQ-028–030 | FEAT-003、隔離・認可方針 |

すべて初期リリース範囲である。順序は事業優先度ではなく依存関係からの提案である。
