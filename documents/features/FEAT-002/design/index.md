# FEAT-002 補助設計資料索引

| 資料 | 内容 |
| --- | --- |
| [HTTP契約](http-contract.md) | 共通JSON envelope、管理operation、エラー、認可の写像。 |
| [生成operation](operations/create-generation-request.md) | 初回・修正のI/O、検証、フロー、シーケンス、DB接続。 |
| [生成要求取得operation](operations/get-generation-request.md) | 再読込み用のread-only I/O、失敗写像、シーケンス。 |
| [DB schema](database-schema.md) | table、migration、制約、index、access map。 |
| [実行時設定](runtime-configuration.md) | container間の内部channel、資格情報隔離、broker限定CONNECT egress、実装前検証、運用確認。 |
| [Backend–broker mTLS channel](backend-broker-mtls-channel.md) | Docker内部TCP+mTLS、identity、secret分離、plane別認可・入出力、broker限定CONNECT egress、rotation、fail-closed、隔離受入。 |
| [Docker配備とCodex認証](deployment-and-authentication.md) | broker専用container/永続volume、共有credential一組、許可済み管理者向け管理Web control-plane、broker direct egressなしのCONNECT proxy、実装前の実現可能性確認と実装受入条件。 |
| [DEC-FEAT-007](../decisions/DEC-FEAT-007.md) | broker imageへの固定版Codex CLI供給方式、完全性検証、OS互換性、更新の承認方針（L3承認済み）。 |
| [DEC-FEAT-008](../decisions/DEC-FEAT-008.md) | 初期のmulti-arch固定値。対象architecture、対応artifact/base digest、CI・conformance対象はDEC-FEAT-009により置換済み。 |
| [DEC-FEAT-009](../decisions/DEC-FEAT-009.md) | `linux/arm64`単一のartifact、SHA-256、base image digest、Apple Silicon Macでのnative検証、更新時の再承認（L3承認済み）。 |
| [管理者Codex認証](admin-codex-authentication.md) | 許可済み管理者が開始するsubscription device authorization、UI、HTTP、broker control-plane、監査、実装受入smoke test。 |
| [生成可否確認](http-contract.md#GET-admin-generation-availability) | 全認証済み管理者向けのcredentialを含まないread-only生成可否確認。 |
| [Codex app-server adapter](codex-app-server-adapter.md) | brokerのprocess所有、v2 JSON-RPC wire、admission、出力抽出、cleanup。 |
| [画面設計](screen-specification.md) | 管理生成画面の状態・操作・HTTP対応。 |
| [テスト戦略](test-strategy.md) | unit、repository、HTTP、UI/E2E、境界の検証。 |

提供operationは`create_generation_request`、`get_generation_request`、`get_generation_availability`、`get_codex_authentication_status`、`start_codex_device_authentication`、`get_codex_device_authentication`、`cancel_codex_device_authentication`である。後半4 operationは[管理者Codex認証](admin-codex-authentication.md)が所有する。GET/HEADの`get_generation_availability`・状態照会は許可メールに基づく有効管理sessionだけを要求し、状態変更である開始・取消・再認証はOrigin/CSRFも要求する。固定Google `sub` allowlistまたはoperator roleは要求しない。認証方式の実現可能性は実機確認済みであり、各operationの安全契約と実機による実生成・失効・内部channel検証は実装受入の完了条件とする。`logout_codex_authentication`は公式CLI logout・credential破棄・未認証再検証のimplementation conformance passまでUI/API/control-planeに提供しない。`get_generation_availability`は全認証済み管理者が使うread-only operationで、`available`/`unavailable`以外を返さず、生成・認証の操作を行わない。結果画面を利用する操作列では、`create_generation_request`が201または422でrequest IDを返した後、画面はそのIDの結果routeへ遷移し、`get_generation_request`が最終状態または`running`を表示するための唯一のresource読込みを行う。POST応答本文を結果表示へ使わない。

監査結果: `create_generation_request`は生成開始と結果routeへの遷移、`get_generation_request`は結果routeの初期表示・reloadに対応する。成功・最終失敗ともPOST→route→GETの一つの操作列を使い、POST結果表示とGET結果表示の重複はない。`get_generation_availability`は全認証済み管理者に許す最小の安全なread-only operationであり、control-plane、生成data-plane、候補、試行、T4を変更しない。`get_codex_authentication_status`、`start_codex_device_authentication`、`get_codex_device_authentication`、`cancel_codex_device_authentication`は許可済み全管理者のbroker control-planeである。logoutは公開操作に含めない。候補の版採用、公開、隔離表示operationは含めない。これらはFEAT-003/005の責務であり、公開操作の重複・範囲外混入はない。
