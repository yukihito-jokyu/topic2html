# FEAT-002 詳細設計 — 解説HTMLの生成と失敗復旧

## Feature Summary

管理者がトピックと任意の表現指示を送信すると、信頼済みアプリケーションがCodex app-serverをServer側から利用し、HTML形式を検証する。初回1回と自動再生成最大3回、合計最大4回を実行する。合格出力は検証済みHTML候補として保存し、全失敗時は安全な要約を返す。

候補を合格済み版へ採用するのはFEAT-003、候補または版を別originで確認表示するのはFEAT-005である。[DEC-FEAT-001](decisions/DEC-FEAT-001.md)でこのFeature間契約を承認済みとした。

## Scope / Out of Scope

対象・対象外は[Feature要件](requirements.md)を正本とする。候補の公開、合格済み版・コンテンツ・タグの管理、別originを実際に配信・表示する実装は対象外である。

## Related Requirements / Business Rules

REQ-001–014・REQ-031–034、BR-002–005・BR-016–020、NFR-001・003–006、CON-001・003–007、ASM-001に対応する。HTML形式以外の対象トピック制限、内容品質の自動評価、外部通信の成功や完了時間の保証を追加しない。

## Behavioral Scenarios

### 初回生成が合格する

1. 認証済み管理者がトピックと任意の指示で生成を開始する。
2. 管理mutation guardがsession、Origin、CSRFを検査し、生成要求を受理する。
3. 最大4回まで、Codex app-serverからHTMLを取得して形式検証する。
4. 最初に合格したHTMLを候補として保存し、試行結果を全件記録して成功応答を返す。
5. 管理UIは候補の保存と試行回数を表示する。隔離表示はFEAT-005で提供する。

### 修正生成が合格する

1. 管理者がFEAT-003の合格済み版を選び、修正指示を送る。
2. FEAT-002はversion source portにより、その版の検証済みHTMLと参照可能性を取得する。
3. 元HTMLと修正指示をCodex app-serverへ渡し、初回生成と同じ検証・最大試行・候補保存を行う。
4. 新規候補だけを返し、元の合格済み版・公開状態を変更しない。

### すべての試行が失敗する

1. 取得不能またはHTML形式不合格を、試行失敗として記録する。
2. 失敗した回数が4未満なら次の試行を始める。4回目なら停止する。
3. 生成要求を最終失敗として保存し、管理者へ一般化済み失敗要約を返す。
4. 管理者は新しい生成要求を開始できる。失敗要求を再開・再利用はしない。

```mermaid
flowchart TD
  A[認可済み生成要求] --> B[生成要求を作成]
  B --> C[試行を開始]
  C --> D[Codex app-serverからHTMLを取得]
  D --> E{取得成功}
  E -->|はい| F[HTML形式を検証]
  F --> G{形式合格}
  G -->|はい| H[試行成功と候補を同一transactionで保存]
  H --> I[成功応答]
  G -->|いいえ| J{試行回数が4未満}
  E -->|いいえ| J
  J -->|はい| K[失敗試行を保存]
  K --> C
  J -->|いいえ| L[4回目の失敗試行と最終失敗を同一transactionで保存]
  L --> M[失敗応答]
```

## Selected Design Analyses

シナリオ、主・代替・異常フロー、状態遷移、責務、外部port、永続化、エラー、セキュリティ、画面、テスト、operation別フローチャートとシーケンス図を採用した。Codex app-server、PostgreSQL、認可済み管理HTTP、Browserが相互作用するためである。

コンテンツライフサイクルの状態遷移は扱わない。候補は不変で、生成要求は同期operation中に`running`となり、完了時にだけ`completed_succeeded`または`completed_failed`となる。

## Responsibilities

| 論理責務 | 責務 |
| --- | --- |
| `handler` | HTTPの入力・認可結果・安全なJSON応答への変換。 |
| `usecase` | 入力検査、再試行上限、失敗分類、HTML検証、候補・試行履歴の保存順序を制御する。 |
| `domain` | 最大4試行、成功時停止、未検証HTMLを候補にしない不変条件を保持する。 |
| `repository` | PostgreSQL、Codex execution broker、時刻をusecase portとして実装する。broker clientはServer側で入力・安全な結果だけを変換し、brokerがCodex app-server JSON-RPCと子processを所有する。 |
| `cmd` | BackendのDocker内部TCP+mTLS broker channelのendpoint、期待server identity、Backend用TLS素材参照を読取り検証し、broker clientへ注入する。brokerの実行可能ファイル・workdir・資格情報は読取らない。詳細は[Backend–broker mTLS channel](design/backend-broker-mtls-channel.md)。 |
| Frontend | 同一origin HTTP契約だけで生成状態・失敗要約・候補参照を表示する。 |
| admin authentication control-plane | 状態照会には許可メールに基づく有効管理sessionを、device authorization開始・取消には同session、Origin、CSRFを検査してbrokerへ中継し、安全な監査を行う。固定Google `sub` allowlist、operator role、Google主体とCodex identityの対応付けを設けない。credential・OAuth authorization code・tokenは扱わない。詳細は[管理者Codex認証](design/admin-codex-authentication.md)。 |

Codex app-serverはrepository側のbroker clientだけが要求し、brokerがv2 JSON-RPCと子processを所有する。ローカルのv2 schemaで確認した`thread/start`、`turn/start`、`item/completed`、`turn/completed`のwire、出力選択、実行/認証分離、shutdownは[Codex app-server adapter契約](design/codex-app-server-adapter.md)を正本とする。JSON-RPC message、thread/turn ID、モデル設定、接続資格情報、外部詳細エラーをusecase・domain・Browser・候補へ出さない。

Docker配備では、[DEC-ARCH-005](../../design/decisions/DEC-ARCH-005.md)、[DEC-ARCH-006](../../design/decisions/DEC-ARCH-006.md)、[DEC-FEAT-006](decisions/DEC-FEAT-006.md)に従い、device authorizationで確立したCodex利用資格のあるChatGPT account/subscriptionのcurrent credential一組をbroker専用に配備し、Backendとbrokerを別containerとしてDocker内部TCP+mTLSで接続する。許可メールに基づく管理sessionとOrigin/CSRFを満たす全管理者が管理UI→Backend→broker control-planeからdevice authorizationを開始できる。device authorizationの外部通信だけは[DEC-FEAT-010](decisions/DEC-FEAT-010.md)で承認済みの専用HTTPS CONNECT proxyへ固定し、brokerはdirect egressとproxy迂回fallbackを持たない。proxyはbrokerとの第二内部networkおよびproxyだけの外部到達可能networkに参加し、hostへportをpublishせず、他componentを拒否する。`auth.openai.com:443`完全一致以外のCONNECT、IP literal、別host、別port、非CONNECT、非global DNS解決を拒否する。Google管理者認可はChatGPT subscriptionまたはCodex利用資格を付与・代替・対応付けず、固定Google `sub` allowlistまたはoperator roleを設けない。Browser、管理Webアプリ、Backendはcredential値・path・OAuth authorization code・access token・refresh tokenを中継・保存しない。短命なverification URLとdevice user codeだけを開始画面メモリに表示できる。device authorization、credential volumeでのlogin再利用、app-server起動継続の**実装前実現可能性**は確認済みである。これは`ready`や生成成功の確認ではない。brokerは実装後、CLI login再検証と同一認証状態を継承するapp-server内部readiness probeの両方が成功した場合だけ`ready`となる。proxy停止、allowlist拒否、DNS/TLS/CONNECT失敗時は開始操作を短命値・credential・詳細なしの503へ写像し、direct egressへfallbackしない。最小実生成、credential volumeの所有権、mTLS内部channel、proxy隔離、失効時fail-closedは実装受入で確認する。broker imageへは[DEC-FEAT-007](decisions/DEC-FEAT-007.md)に従い、固定versionと完全性検証を伴う公式artifactだけを導入する。正確な固定値、`linux/arm64`単一配布、Apple Silicon Macでのnative検証、更新契約は[DEC-FEAT-009](decisions/DEC-FEAT-009.md)でL3承認済みである。latest取得を採用しない。

## State / Interaction

```mermaid
stateDiagram-v2
  [*] --> running: 認可済み要求を受理
  running --> running: 失敗試行が1〜3回目
  running --> completed_succeeded: HTML形式合格
  running --> completed_failed: 4回目の失敗
  running --> completed_failed: shutdownでadmission拒否または稼働attempt中断
  completed_succeeded --> [*]
  completed_failed --> [*]
```

```mermaid
sequenceDiagram
  participant UI as 管理UI
  participant H as handler
  participant U as 生成usecase
  participant S as PostgreSQL Store
  participant B as execution broker
  participant C as Codex app-server
  UI->>H: POST generation request
  H->>U: 正規化入力と認可済み主体
  U->>S: 生成要求をrunningで保存
  loop 最大4回、成功または終端失敗時に停止
    U->>B: 次attemptのadmissionを要求
    alt brokerがshutdownで拒否
      B-->>U: shutdown_rejected
      U->>S: requestを終端失敗で保存（attemptなし）
    else admission済み
      B->>C: thread/start と turn/start
      alt HTML取得成功
        C-->>B: 完了assistant出力
        B-->>U: HTML
        U->>U: HTML形式検証
        alt 形式合格
          U->>S: 試行成功、候補、要求成功をtransactionで保存
          U-->>H: 候補を含む成功結果
        else 形式不合格
          U->>S: 試行失敗を保存
        end
      else 接続・完了失敗または形式不合格
        C-->>B: 外部失敗
        B-->>U: 安全な失敗分類
        alt shutdown中断
          U->>S: failed attemptとrequest失敗を同一transactionで保存
        else 1〜3回目
          U->>S: 失敗試行を保存
        else 4回目
          U->>S: 失敗試行と最終失敗を同一transactionで保存
        end
      end
    end
  end
  opt 全試行失敗
    U-->>H: generation_failed
  end
  H-->>UI: JSON応答
```

外部I/Oを含むため、DB transactionをbroker経由のCodex呼出し中に保持しない。要求・1〜3回目の失敗試行は個別transactionで記録し、成功試行、候補、要求成功状態は同一transactionで確定する。成功候補がない最終失敗では、4回目またはshutdown中断の試行記録と要求失敗状態を同一transactionで確定する。brokerがadmissionを拒否した場合は外部interactionがないため、要求失敗状態だけを同一transactionで確定する。

## Interfaces / Data

| port | 入力 | 出力・規則 |
| --- | --- | --- |
| CandidateGeneration | 完成済みの初回または修正プロンプト | brokerが原子的にadmitした場合はHTML本文1件または安全な`generation_unavailable`分類を一回だけ返す。brokerが`closing`/`closed`なら`shutdown_rejected`を返し、外部interaction・attempt履歴を作らない。app-serverの内部IDや詳細エラーは返さない。 |
| HTMLFormatValidator | HTML本文 | `valid`または`invalid_html`。 |
| GenerationStore | 要求、admit済み試行、候補、終端失敗の種別 | [DB schema](design/database-schema.md)どおりにtransaction境界を守る。4回目またはshutdown中断はattempt付きT4、brokerの`shutdown_rejected`はrequest-only T4であり、後者でattemptを作らない。 |
| VersionSource | 合格済み版ID | 修正用の検証済みHTMLを返す。見つからない・非合格・非参照可能は`source_version_not_available`。FEAT-003が実装する。 |
| Clock | 現在時刻 | 試行順・記録時刻に使う。 |
| AdminCodexAuthentication | 許可済み管理者が開始・状態照会・取消を行うdevice authorization control-plane | safe status、短命なURL/code、試行ID、有効期限だけを返す。credential・token・CLI詳細を返さない。固定Google `sub` allowlistまたはoperator roleを要求しない。実装前の実現可能性は完了済みであり、実装受入で安全契約を確認する。logoutは公式CLI logout・credential破棄・未認証再検証のimplementation conformance passまでUI/API/control-planeに提供しない。 |
| GenerationAvailability | 全認証済み管理者が生成前に確認するread-only可否 | `available`/`unavailable`だけを返す。認証詳細・試行ID・reasonを返さず、生成・認証・永続化・外部interactionを開始しない。 |

HTML形式は、UTF-8として扱える空でない文字列であり、HTML5 parserが解析でき、明示的な`<!doctype html>`、開始・終了する`html`、`head`、`body`要素をすべて持つ完全なHTML文書である場合にだけ合格とする。script、外部URL、内容の真偽・品質は検査しない。形式不合格本文は保存・表示しない。

物理schemaとmigrationは[DB schema](design/database-schema.md)、HTTP wire schemaとoperation別設計は[HTTP契約](design/http-contract.md)、外部process/wireは[Codex app-server adapter契約](design/codex-app-server-adapter.md)、画面状態は[画面設計](design/screen-specification.md)、operation資料の入口と検証は[設計索引](design/index.md)を参照する。

## Contract Completeness

| 対象 | 状態 | 根拠 |
| --- | --- | --- |
| 生成要求・試行・候補の論理データ | complete | 本資料とDB schema。 |
| PostgreSQL physical schema / migration | complete | [DB schema](design/database-schema.md)。`004_codex_authentication_audit_schema`は個人・session・外部identityを持たない最小監査tableとして、version・順序・transaction・前方互換性を固定する。 |
| 管理HTTP API | complete | [HTTP契約](design/http-contract.md)。 |
| operation documentation | complete | [設計索引](design/index.md)とoperation資料。 |
| Screen Design | complete（実装受入待ち） | 生成画面は[画面設計](design/screen-specification.md)、管理者認証画面は[管理者Codex認証](design/admin-codex-authentication.md)。実装前の実現可能性smokeは完了済みであり、実装後に安全契約とconformanceを確認する。 |
| Task分割との画面導線整合 | complete（Task Breakdownへの引渡し待ち） | POSTは201/422からrequest IDだけを用いて結果routeへ遷移し、GETがmount/reload後の唯一の結果読込み・表示を所有する。Task Breakdownはこの統合契約を両Taskと結合E2Eへ写す。 |
| 隔離表示の配信・結合 | not_applicable | FEAT-005が所有する。候補IDのみを後続契約へ渡す。 |

## Error / Edge Cases and Security

- 取得接続不能、途中切断、app-serverの異常完了、HTML抽出不能は`generation_unavailable`として扱う。[adapter契約](design/codex-app-server-adapter.md)のbroker admission、1 process group/attempt、固定wire、通知不整合、HTTP切断、shutdown cleanupの規則に従う。`shutdown_rejected`はattemptを作らず、requestだけを一回だけ終端失敗にする。
- 形式不合格は`invalid_html`として扱う。どちらも同じ再試行回数・最終失敗フローに入る。
- `generation_failed`応答と試行履歴には、分類・試行順・安全な要約だけを含める。Token、接続URI、内部ID、未検証HTML、stack traceは含めない。
- 同一要求の二重実行は、HTTP requestごとに別の生成要求として記録する。失敗要求の再開は許可せず、管理者は新規要求として実行する。
- DB書込みが失敗したら、それ以上の外部再試行をせず500を返す。request作成に失敗した場合は外部呼出しを行わない。外部呼出し後のattempt保存、成功確定、最終失敗確定が失敗した場合は、確定済みの`running`要求が残り得るが候補を作らず、GETでその状態を安全に観測できる。管理者は新規要求を開始できる。
- 修正元の合格済み版が参照不能なら、Codexを呼ばず`source_version_not_available`を返す。
- 管理者session、CSRF token、Codex資格情報、候補HTMLはURL・cookie・ログ・fixtureへ入れない。候補HTMLをBrowserへ配信するのはFEAT-005の別origin経路だけである。

## Security / NFR considerations

FEAT-001の許可メールに基づく管理read/mutation guardを全operationへ適用する。GET/HEADの可否・状態確認は有効な管理sessionだけを要求するread guardとし、Origin/CSRFを要求せずidle期限も延長しない。開始・取消・再認証などの状態変更は有効な管理session、trusted Origin、CSRFを要求するmutation guardとし、未認証・許可メール外・Origin/CSRF不正の状態変更要求をbrokerへ到達させない。固定Google `sub` allowlist、operator role、Google主体とCodex identityの対応付けを設けない。logoutは公式CLI logout・credential破棄・未認証再検証のimplementation conformance passまで公開route/UI/control-planeに存在せず、利用者を問わずbrokerへ到達させない。可否確認は、全認証済み管理者にBackendを通る`available`/`unavailable`だけのread-only queryとして提供する。Codex credentialはbroker専用containerだけが扱い、app-serverへBackendのDB、Google OAuth、CSRF、管理sessionの秘密を継承させない。Backendは生成入力と安全な結果、または可否だけをbrokerへ渡し、credentialの値・path・更新操作を指定できない。authentication control-planeが返せるのは短命なverification URL/device user codeと安全な状態だけである。Dockerのcredential volume、CLIによる公式device authorization、app-server再利用は[Docker配備とCodex認証](design/deployment-and-authentication.md)と[管理者Codex認証](design/admin-codex-authentication.md)に従う。内部channelは[Backend–broker mTLS channel](design/backend-broker-mtls-channel.md)のDocker内部TCP+mTLSに固定する。通常CIではCodex app-serverのtest doubleを使い、実接続は秘密を隔離した環境のsmoke testに限定する。

device authorization用proxyは`auth.openai.com:443`への固定CONNECTだけを許す。proxyはhost publishを持たず、broker以外のcomponentから接続できず、brokerはproxy endpoint以外の外部経路を持たない。IP literal、別host、suffix/wildcard、別port、非CONNECT、非global DNS解決を拒否し、proxy停止、allowlist拒否、DNS/TLS/CONNECT失敗は開始操作の`codex_authentication_unavailable`（503）だけへ安全に写像する。proxy log、Browser、Backend、DB、fixture、監査にpayload、credential、URL query、device user code、tokenを出さない。allowlist拡張は別L3 Decisionを要する。

## Acceptance / Test Design

- 初回要求はトピック必須・任意指示で生成を開始し、合格HTMLで候補と成功試行を保存する。
- 修正要求はFEAT-003の合格済み版だけを元にし、元版・公開状態を変更せず新候補を作る。
- 取得失敗とHTML形式不合格のいずれも、初回を含め最大4試行で停止し、全試行を順に記録する。
- 最初の合格時点で後続試行を実行せず、候補・成功試行・成功要求が整合する。
- 全失敗時は候補を作らず、安全な要約だけを返し、直後に別の新規要求を実行できる。
- shutdownとretry admissionが競合したときは、brokerの直列化順に従い、拒否ならattemptなし、admit済みなら一回だけ中断結果を保存し、いずれも後続retryなしで終端する。
- 未認証、Origin/CSRF不正、session障害ではCodexを呼ばず、FEAT-001の401/403/503契約に従う。
- 全認証済み管理者は生成前に`available`/`unavailable`だけを確認できる。可否確認は認証詳細・reasonを返さず、生成request、attempt、candidate、監査event、DB書込み、CLI/app-server/provider interactionを作らない。
- POSTの201/422はrequest IDだけを使って結果routeへ遷移し、結果の成功・最終失敗・`running`は、そのrouteでGETが完了してから表示する。POST応答本文を結果表示へ使わない。
- DB結合試験で`001`〜`004_codex_authentication_audit_schema`のmigration順、`004`のDDL・index・migration記録の同一transaction rollback/retry、既存`003`適用済みDBへの前方適用、監査に個人・session・外部identity・秘密値がないこと、制約、試行順、候補の不変性を確認する。HTTP・React・E2Eでloading、成功、全失敗、再実行、認可失敗を確認する。
- FEAT-005の結合テストで、候補表示が別originであり資格情報・管理データを渡さないことを確認する。これは共同受入れ条件であり、本Feature単独の完了条件ではない。
- UI/E2Eで、201と422の双方がrequest IDだけで結果routeへ遷移し、初回表示・reloadともGET後に結果を表示することを確認する。400/409/500は結果routeへ遷移せず、送信画面の安全なerrorとして表示する。
- broker imageは[DEC-FEAT-009](decisions/DEC-FEAT-009.md)の`linux/arm64`固定artifact・checksum・base digestだけでbuildし、Apple Silicon MacのDocker Linux VMでnative `linux/arm64`を確認してから、固定versionとcredentialなしapp-server probeを確認する。`amd64`、Intel Mac、QEMU/emulationを受入証跡に用いない。

## Assumptions

- ASM-001を採用し、再生成最大3回は初回に加算する（L2）。
- 生成要求は同期HTTP operationとして完了結果を返す。NFR-006により完了時間の上限は保証しない。DB transactionは外部呼出しをまたがない。
- 未採用候補はFEAT-002が保持し、自動削除しない。候補の採用後の保持・削除はFEAT-003のライフサイクル設計で決める。
- ASM-002（L2）: `attempt`はbrokerにadmitされた外部interactionを指す。したがってshutdown先行の`shutdown_rejected`はattemptではなく、request-only T4で終端化する。根拠はDEC-FEAT-004の「新規attemptを起動しない」と「稼働attemptだけを中断記録する」の区別である。

## Decisions

- [DEC-FEAT-001](decisions/DEC-FEAT-001.md): 選択肢Aを承認済み。
- [DEC-FEAT-002](decisions/DEC-FEAT-002.md): 選択肢Aを承認済み。
- [DEC-FEAT-003](decisions/DEC-FEAT-003.md): same-host service account前提はDEC-FEAT-005/006のcontainer隔離へ置換済み。
- [DEC-FEAT-004](decisions/DEC-FEAT-004.md): shutdown時の生成停止とprocess group契約を承認済み（L3）。
- [DEC-FEAT-005](decisions/DEC-FEAT-005.md): broker専用配備と別containerは維持し、管理Webアプリ非経由の制約はDEC-FEAT-006で置換済み。
- [DEC-FEAT-006](decisions/DEC-FEAT-006.md): 許可済み全管理者がUIから開始するChatGPT subscription device authorizationを承認済み（L4）。
- [DEC-FEAT-007](decisions/DEC-FEAT-007.md): broker imageへのCodex CLI供給方式、固定version・完全性検証・OS互換性・更新方針をL3承認済み。
- [DEC-FEAT-008](decisions/DEC-FEAT-008.md): Codex CLI供給の初期固定値。対象architecture、対応artifact/base digest、CI・conformance対象はDEC-FEAT-009により置換済み。
- [DEC-FEAT-009](decisions/DEC-FEAT-009.md): `linux/arm64`単一配布、Apple Silicon Macでのnative検証、固定artifact/base digest、更新時の再承認をL3承認済み。
- [DEC-FEAT-010](decisions/DEC-FEAT-010.md): device authorizationに必要なbroker限定egressを、専用CONNECT proxyで提供する選択肢AをL3承認済み（2026-08-23）。allowlist拡張は別L3 Decisionとする。
- [DEC-ARCH-008](../../design/decisions/DEC-ARCH-008.md): Google管理者認可と外部ChatGPT/Codex accountの本人照合・対応付けをアプリケーションが行わない境界を承認済み（L3）。

## Open Issues

- Docker配備時のbroker container境界、Codex利用資格のあるChatGPT account/subscriptionによるdevice authorization、許可済み管理者がUIから開始する認証、内部channelのDocker内部TCP+mTLSはDEC-ARCH-005/006およびDEC-FEAT-006で決定済みである。broker専用volumeを介したlogin再利用とapp-server起動継続は実現可能性として確認済みである。CLI出力形式、credential保存形式、secret provider、実装用のpath/symbolは推測して契約化しない。
- [CR-001](design-change-requests/CR-001.md)はDEC-ARCH-004で解消済みである。
- Task Breakdownは、POSTの201/422からrequest IDだけを抽出して結果routeへ遷移する責務と、GETが結果routeのmount/reload後に唯一の結果表示を行う責務を、別Taskの受入れ基準と結合E2Eへ同期する必要がある。Task/Handoffは本Feature Design ownerの所有外であり、本資料では変更しない。
- brokerのinternal protocol表現、package・symbol・test helper、secret providerと実ファイルpathは、[Backend–broker mTLS channel](design/backend-broker-mtls-channel.md)のidentity、最小secret mount、plane別allowlist、fail-closedを満たす局所実装として選べる。
- **R-001対応:** `GET /admin/generation-availability`を、許可メールによる認可を通過した有効な管理sessionが`available`/`unavailable`だけを受け取るread-only operationとして定義した。この確認はOrigin/CSRFを要求せずidle期限を延長せず、生成request、attempt、監査event、DB書込み、CLI/app-server/provider interactionを起こさない。未認証・許可メール外はread guardで拒否されbrokerに到達しない。HTTP、画面、adapter、runtime、テスト戦略へ同じ境界を同期した。
- **R-002対応:** broker到達不能・broker状態不明・broker応答形式不正は、Backendが安全なJSON応答を構成できる限り200 `unavailable`へ統一した。503はsession store障害またはsession guard通過後にもBackend自身が安全なHTTP応答を構成不能な場合に限定し、HTTP共通guard表、可否詳細、画面状態、テスト戦略を同期した。
- **R-003対応:** 認証監査は`004_codex_authentication_audit_schema`として`001`〜`003`の後に追加する。`003`を変更せず、個人・session・外部identityを持たない監査table・二つのindex・`schema_migrations`記録を同一transactionで適用する。失敗・中断時は全てrollbackし、未記録ならrunner再実行、記録済みならDDLを再実行しない。詳細は[DB schema](design/database-schema.md)を正本とする。
- **CR-003:** [CR-003](design-change-requests/CR-003.md)はDEC-ARCH-007の撤回およびDEC-ARCH-008により解消済みである。`admin_subject_id`、`authorized_session_id`、外部account識別子、本人照合結果を導入せず、監査は認証試行と値を含まないeventだけを保存する。
- **Design Readiness Audit:** 監査主体の未解消事項はない。独立Design Review・implementation-readiness review・Task Breakdownは、更新済みの最小監査契約を前提に再開できる。実装前smokeの確認済み事実を最小実生成、mTLS隔離、失効時fail-closedの受入証跡へ拡張してはならない。
- **Task Breakdownへの引継ぎ条件:** independent reviewとimplementation-readiness reviewのpass後は、(1) FEAT-001の許可メール・有効管理session read guardによるGET/HEADの可否・状態確認、および有効管理session・Origin/CSRF mutation guardによる開始・取消・再認証を前提にしたBackend control-planeと、開始前監査・broker outbox終端reconcile/acknowledge、(2) brokerのdevice authorization・専用volume・single-flight・TTL/取消/logout/失効/再作成fail-closed・非秘密監査outbox、(3) Docker内部TCP+mTLSとdata/control/availabilityのplane分離、(4) 許可済み管理者向けの`available`/`unavailable`だけを返すread-only可否確認、未認証・許可メール外のbroker到達なし、状態変更時のOrigin/CSRF不正のbroker到達なし、短命値の201限定・reload後の試行IDによる取消・URL/code消去、監査非露出と一回性、生成POST/GET/T4回帰を含む統合E2E、(5) CIと分離した実機smoke testの再現手順を、相互に検証可能なTaskとして分割する。既存のPOST/GET/T4 Task境界は変更しない。
- **R-004対応:** 利用者は2026-08-23に`DEC-FEAT-010`選択肢AをL3承認し、Initial Designの配備境界は更新済みである。brokerは第二内部network上の固定HTTPS CONNECT proxyだけを使い、proxyだけが外部到達可能networkへ参加する。proxyは`auth.openai.com:443`完全一致以外、IP literal、別host、別port、非CONNECT、非global DNS解決を拒否し、broker direct egress、fallback、host publish、他componentのproxy接続を許可しない。proxy停止、allowlist拒否、DNS/TLS/CONNECT失敗は認証開始の安全な503へ収束し、秘密を露出しない。CR-004は解消済みである。Feature Designの独立review、implementation-readiness review、Task/Handoff再整合が終わるまでFEAT-002を実装可能として扱わない。
