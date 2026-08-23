# FEAT-002 実装準備レビュー

## 独立再確認（2026-08-22、TASK-002-04開始前）

レビュー担当: fresh independent Implementation Readiness Reviewer（Feature Design、Task Breakdown、実装担当とは独立）

### 判定

**return_to_planning**

承認済みのDEC-FEAT-007/008、`design-review.md`のpass、`tasks.md`、`implementation-handoff.yaml`、workflow stateを再照合した。TASK-002-04の開始契約自体は、TASK-002-01、TASK-002-03、FEAT-001 TASK-001-05への依存、read/mutation guard、最小監査、短命値非保持、本人照合なしの境界まで明確である。

しかし、隔離conformanceの実行順が正本間で不整合である。

| 正本 | TASK-002-08の依存 |
| --- | --- |
| `tasks.md` | TASK-002-01、02、03、**04**、05。TASK-002-04が管理sessionで保護したdevice authorization control-planeを提供した後に、人が隔離brokerでsubscriptionを完了すると明記。 |
| `implementation-handoff.yaml` の `tasks` | TASK-002-01、02、03、05。**TASK-002-04が欠落。** |
| `implementation-handoff.yaml` の `issue_tracking` と `next_action` | TASK-002-04を含む。 |

このままではhandoffだけを根拠にTASK-002-08をTASK-002-04未完了で開始でき、URL/codeを画面メモリだけで扱う管理control-planeを通さずに実subscription conformanceを行う余地が生じる。これは承認済み設計の再判断ではなく、Task Breakdown Ownerがhandoff `tasks` のTASK-002-08 `depends_on`へTASK-002-04を追加して正本を一致させる追跡修正である。

Issue #105のlive本文はGitHub API接続不能のため本レビューでは再取得できなかった。local Task/handoffの不整合だけで開始を止める十分な根拠がある。

### 再開条件

1. `implementation-handoff.yaml` のTASK-002-08依存を`tasks.md`、`issue_tracking`、`next_action`と同じTASK-002-01〜05に揃える。
2. freshな実装準備レビューで整合を再確認する。

この修正後、TASK-002-04は依存実装の完了を確認した上で開始できる。TASK-002-08はTASK-002-04とTASK-002-05の完了後に限り開始できる。実装中のfixed CLI供給（TASK-002-02/03）はこの追跡修正を待たずに、承認済みの独立Taskとして継続できる。

## 最終再レビュー（2026-08-22）

レビュー担当: fresh independent Implementation Readiness Review Owner（Feature Design Owner、Design Review Owner、Task Breakdown Owner、実装担当とは独立）

### 監査結果

**判定: pass**

承認済みの[DEC-FEAT-007](decisions/DEC-FEAT-007.md)・[DEC-FEAT-008](decisions/DEC-FEAT-008.md)、`design-review.md`のpass、更新済み`tasks.md`・`implementation-handoff.yaml`、workflow state、既存Issue [#105](https://github.com/yukihito-jokyu/topic2html/issues/105)、および実装対象の[`docker/broker/Dockerfile`](../../../docker/broker/Dockerfile)と`docker-compose.production.yml`を再照合した。

| 確認項目 | 結果 |
| --- | --- |
| 固定CLI供給のDecision | DEC-FEAT-007/008は承認済みで、release、対象architecture、artifact URL、SHA-256、base digest、非root、fail-closed、更新時の別L3承認を固定している。 |
| 独立設計レビュー | `design-review.md`はR-005を解消済みとしてpassである。 |
| Task・handoff | TASK-002-02/03/08、AC-002-02/03/08、`approved_decisions`、制約、`issue_tracking`が固定CLI供給、両architectureのbuild/probe、同一releaseによる隔離subscription conformanceを追跡する。 |
| #105との整合 | #105はTASK-002-08を含み、固定artifact・checksum/digest・multi-arch・隔離conformanceを受入基準に含める。対象外はGET、認証control-plane、availability等であり、実subscription conformanceを対象外にしていない。TASK-002-08も`created`かつ#105を参照する。 |
| 現行Dockerfile | CLI未導入、tag base、architecture分岐なしであり、DEC-FEAT-008に未適合である。ただしこれはTASK-002-02の明示された未実装範囲であり、実装者が仕様を決め直す必要はない。composeの`/usr/local/bin/codex`指定とも一致する実装対象である。 |

前回の「#105に含むTASK-002-08と実subscription conformanceを対象外にする矛盾」および`issue_tracking`の不整合は解消された。固定CLI供給、broker三plane、POST、隔離conformanceの実装順序もhandoffの`next_action`で一意に追跡できる。

### implementation-readyへの遷移

このレビューOwnerはreview記録だけを更新する。Planning Orchestratorは次の順で正本を同期する。

1. `implementation-handoff.yaml`の`design_readiness_audit`を、`result: pass`、`outcome: implementation_ready`、本最終再レビューをevidenceとして更新する。
2. `state.yaml`のFEAT-002を、`implementation_readiness_review: completed`、本passを示す`implementation_readiness_review_result`、`implementation_handoff: ready`へ同期する。
3. `implementation_ready_features`にFEAT-002が一度だけ存在することを確認する。現行stateには既に存在するため、重複追加はしない。

handoff schemaには独立した`implementation_ready` booleanはなく、上記`design_readiness_audit`とworkflow stateの整合で開始可否を表す。同期後、#105の未完了Taskを依存順に実装再開できる。

### 残存リスク

固定CLI供給、両architectureのimage build/probe、実subscription conformanceは未実装・未実施であり、#105の完了条件である。通常CIに実credentialを持ち込まず、TASK-002-08と独立implementation conformance reviewがpassするまで、FEAT-002および#105を完了・production有効化してはならない。

## 再レビュー（2026-08-22）

レビュー担当: fresh independent Implementation Readiness Review Owner（Feature Design Owner、Design Review Owner、Task Breakdown Owner、実装担当とは独立）

### 監査対象と方法

承認済みの[DEC-FEAT-007](decisions/DEC-FEAT-007.md)・[DEC-FEAT-008](decisions/DEC-FEAT-008.md)、`design-review.md`の`pass`、更新後の[`tasks.md`](tasks.md)・[`implementation-handoff.yaml`](implementation-handoff.yaml)、workflow state、既存Issue [#105](https://github.com/yukihito-jokyu/topic2html/issues/105)を、実装者が仕様を再決定せず着手できるかという観点で照合した。コード、state、Task、handoff、Issueは変更していない。

### 解消済みの前回指摘

前回の固定CLI供給の不足は解消済みである。DEC-FEAT-008は`rust-v0.149.0`、amd64/arm64 Linux musl artifact URL・SHA-256、platform別base digestを固定する。`TASK-002-02`には取得、architecture allowlist、解凍前照合、固定version、non-root、build fail-closedが、`TASK-002-03`には固定CLIのversion/login/readiness検証と失敗時data-plane拒否が、`TASK-002-08`には両architectureのimage build・`codex --version`・app-server probe・固定releaseでの隔離conformanceが記録されている。handoffとIssue #105にもDEC-FEAT-007/008の追跡がある。

この範囲には、実装者が決め直す製品・security・運用契約はない。

### 残る矛盾

Issue #105本文は`TASK-002-08`を含むTaskおよび隔離conformanceを受入基準に含める一方、同じIssueの対象外に「実subscription conformance」を置いている。これは、実subscriptionによるdevice authorization・最小実生成・失効時停止を必須とする`TASK-002-08`および`AC-002-08`と矛盾する。

さらにhandoffの`issue_tracking`は`TASK-002-08`を`creation_required`・`issue_ref: null`とし、#105と#106を依存参照にする。#105本文の「含む」と整合しない。`TASK-002-08`は`TASK-002-05`（POST実装）の依存ではないため、#105のPOST bundleの完了条件へ含めるか後続追跡へ分離するかを、実装者が判断する状態である。

### 総合判定

**return_to_feature_design**

固定CLI供給の設計・Task・handoff反映は合格である。しかしIssue #105の完了条件と対象外の矛盾により、実subscription conformanceをこのIssueで実施・完了判定するかを実装者が決めることになるため、開始根拠としては不十分である。

### 差し戻し先と必要な更新

Task Breakdown / handoff Ownerは、新規Issueを作らず既存Issue #105を次のどちらか一つへ整合させる。

1. #105に`TASK-002-08`を含めるなら、対象外から実subscription conformanceを削除し、`issue_tracking`のTASK-002-08を`created`・#105へ揃える。#106への依存参照は外す。
2. #105をPOST bundleに限定するなら、TASK-002-08を#105の含むTask・受入基準から外し、既存の後続追跡先へ明示的に対応付ける。

これは承認済み契約を変えない追跡整合であり、L3/L4の再判断は不要である。

### 次のゲート

上記更新後にfreshな本レビューを再実施する。`pass`後のみ、Planning Orchestratorはhandoffの`design_readiness_audit.result`を`pass`へ、stateのFEAT-002実装準備レビューを`completed`へ更新し、handoff `ready`と`implementation_ready_features`を整合させたまま#105の未完了Task実装を再開できる。

以下は前回レビュー記録であり、この再レビューにより総合判定を置換する。

## 最終独立再レビュー（2026-08-22、TASK-002-04開始判定）

レビュー担当: fresh independent Implementation Readiness Reviewer（Feature Design、Task Breakdown、先行TASK実装、TASK-002-04実装担当とは独立）

### 照合結果

承認済みのDEC-FEAT-007/008、`design-review.md`のpass、`tasks.md`、`implementation-handoff.yaml`、workflow state、及び先行実装を照合した。

- `TASK-002-08`の依存は、`tasks.md`、handoff `tasks`、handoff `issue_tracking` の全てで`TASK-002-01`〜`TASK-002-05`となっている。したがって、管理sessionで保護されたTASK-002-04のcontrol-planeなしに実subscription conformanceを開始できない。
- `TASK-002-04`の設計契約（管理read/mutation guard、最小監査、短命値非保持、本人照合・credential中継・logoutを導入しない境界）は承認済み資料へ対応付けられる。実装者が製品・security・運用方針を決め直す必要はない。
- #105に含めるTaskは両資料で`TASK-001-01`〜`05`と`TASK-002-01`〜`05`、`08`で一致する。live Issue本文はGitHub API接続不能のため再取得できなかったが、local追跡資料の一致は確認した。

ただしhandoff `issue_tracking`では先行済みの`TASK-001-01`〜`05`と`TASK-002-01`〜`03`が全て`created`のままであり、`next_action`も`TASK-002-01`を指している。handoff schemaは、`next_action`を「依存Taskがすべて`completed`である最初の未完了Task」と定義する。この状態ではTASK-002-04の依存が正式に`completed`と追跡されず、同Taskを次に実装する根拠と`next_action`が一致しない。

### 判定

**return_to_planning**

設計または実装内容の差し戻しではない。Task Breakdown / handoff Ownerが、#105を閉じず新規Issueも作らずに、完了した先行Taskを`completed`へ反映し、`next_action`を`TASK-002-04`へ更新する追跡整合が必要である。更新後にfreshな本レビューで確認できた場合に限り、**TASK-002-04の実装開始可**とする。

レビュー日: 2026-08-22
レビュー担当: fresh independent Implementation Readiness Review Owner（Feature Design Owner、Design Review Owner、実装担当とは独立）

## 監査対象と方法

承認済みの[DEC-FEAT-007](decisions/DEC-FEAT-007.md)と[DEC-FEAT-008](decisions/DEC-FEAT-008.md)、それらを反映した[詳細設計](design.md)・[実行時設定](design/runtime-configuration.md)・[配備と認証](design/deployment-and-authentication.md)、`design-review.md`のpass、既存`tasks.md`、`implementation-handoff.yaml`、Issue [#105](https://github.com/yukihito-jokyu/topic2html/issues/105)、現行`docker/broker/Dockerfile`と`docker-compose.production.yml`を実装者視点で独立照合した。

コード、workflow state、Task、handoffは変更していない。本レビューは既存実装の正当化ではなく、固定CLI供給を追加してIssue #105の実装を再開できるかを反証的に確認するものである。

## 実装者が依存できる確定契約

| 領域 | 結果 | 実装に必要な契約 |
| --- | --- | --- |
| 供給方式 | pass | 公式固定artifactをbuild時だけに取得し、解凍前SHA-256照合、`codex --version`確認、非root broker実行とする。installer直実行、latest、runtime download、自動upgradeは禁止される。 |
| 固定値とplatform | pass | `rust-v0.149.0`、Linux muslのamd64/arm64 artifact URL・SHA-256、各platformのAlpine runtime / Go build base digest、`TARGETARCH` allowlistと対象外fail-closed、更新時の別L3 DecisionがDEC-FEAT-008で固定されている。 |
| 隔離と秘密 | pass | brokerだけがCLIとCodex home・credential volumeを所有し、Backend・Browser・image layer・build arg・環境・ログへcredentialを出さない。Backend/brokerは別container、内部TCP+mTLSとする。 |
| broker利用 | pass | `ready`はCLI login再検証と同一credentialを使うapp-server readiness probeの双方成功時のみ成立し、未認証・不明・失効・取消・protocol異常はdata-planeをfail-closedにする。 |
| CIとconformance | pass | CIは各対象architectureでimage build、固定version確認、credentialなしapp-server probeを行う。実subscriptionのdevice authorization、最小生成、失効時fail-closedは隔離conformanceで行う。 |

## 反証的照合

現行[broker Dockerfile](../../../docker/broker/Dockerfile)は`golang:1.26.5-alpine`と`alpine:3.21`をtagで使用し、broker binaryだけをcopyする。`/usr/local/bin/codex`を導入せず、`TARGETARCH`分岐、checksum照合、version確認、base digest固定もない。一方、production composeは同pathを`TOPIC2HTML_CODEX_APP_SERVER_EXECUTABLE`として設定している。このままではdevice authorization、CLI再検証、app-server readiness、生成のいずれも実行不能である。

これは未決の製品・security・運用Decisionではない。DEC-FEAT-007/008が必要な値と挙動を承認済みにしているため、Dockerfile・CI・隔離conformanceへ実装する作業である。

ただし、既存Task/handoff/Issue #105にはその作業を受け入れる追跡可能な契約がない。

| 成果物 | 確認結果 | 不足 |
| --- | --- | --- |
| `TASK-002-02` | mTLS、container・volume・secret分離は定義済み。 | 固定artifactのbuild時取得、architecture allowlist、SHA-256、digest固定、root所有/非root、取得・照合・実行不能のbuild fail-closedがない。 |
| `TASK-002-03` | three plane、CLI login再検証、app-server readinessは定義済み。 | brokerがDEC-FEAT-008の固定CLIを実際に供給・利用すること、`codex --version`確認、CLI欠落/非実行をreadyにしないことが受入条件にない。 |
| `TASK-002-08` | 実subscription、最小生成、失効、mTLS/volume隔離を対象にする。 | 対象archごとのcredentialなしimage build・固定version・app-server probe、および隔離conformanceが固定releaseで行われることがない。 |
| `implementation-handoff.yaml` | runtime/deployment設計への参照はある。 | `approved_decisions`がDEC-FEAT-006まででDEC-FEAT-007/008を含まず、Task目的・受入基準・`design_readiness_audit`が固定供給の実装・検証を追跡しない。 |
| Issue #105 | broker隔離、mTLS、three plane、readinessを含む既存bundleである。 | 固定official artifact、checksum/digest、multi-arch fail-closed、CI probeの受入基準がなく、実装の完了条件として追跡できない。 |

既存の`implementation_handoff: ready`および`implementation_ready_features`は、DEC-FEAT-007/008以前の記録を流用している。現時点では追加Decisionに対して整合しておらず、実装再開の根拠にできない。

## 総合判定

**return_to_feature_design**

詳細設計とL3 Decisionは実装に十分であり、設計内容そのものへの差し戻しではない。Task Breakdown / handoffのOwnerが、承認済みDEC-FEAT-007/008の実装・検証を既存Taskへ注入し、handoffとworkflow stateを同期する必要がある。このSkillの判定名は、そのOwner更新をPlanning側で行うことを意味する。

## 差し戻し内容

Task Breakdown / handoff Ownerは、**新規Issueを作らず既存Issue #105を更新する**。少なくとも次を同一bundleへ追記し、DEC-FEAT-007/008を参照可能にする。

1. `TASK-002-02`へ、amd64/arm64だけのallowlist、対応URL・SHA-256・base digest、解凍前照合、`codex --version`、root所有・broker非root、禁止された取得方式、すべての異常時のimage build fail-closedを追加する。
2. `TASK-002-03`へ、固定CLIのpath/versionを使用し、CLI欠落・非実行・version検証失敗ではlogin/readiness/data-planeを許可しない受入条件を追加する。
3. `TASK-002-08`へ、各対象architectureのcredentialなしimage build、固定version、`codex app-server --stdio` probe、さらに同一固定releaseでの隔離subscription conformanceを追加する。
4. `implementation-handoff.yaml`のapproved decisions、Task/acceptance追跡、設計監査、実装順を更新し、`implementation_ready`とworkflow stateをこの更新後の根拠にだけ同期する。
5. Issue #105の概要または受入基準へ、上記の固定供給・完全性・platform・CI/conformance要件を追記する。#106および新規Issueは不要である。

## 次のゲート

上記Owner更新後、freshなimplementation-readiness-reviewを再実施する。`pass`になるまで、固定CLI供給に関するDockerfile実装およびIssue #105の完了判定を再開してはならない。

## 最終独立再確認（2026-08-22、TASK-002-04開始可否）

レビュー担当: fresh independent Implementation Readiness Reviewer（先行Task実装、Feature Design、Task Breakdown、TASK-002-04実装担当とは独立）

### 判定

**pass — TASK-002-04を開始可能。**

### 根拠

- workflow stateのFEAT-002は`implementation_readiness_review: completed`、handoffは`planning_status: implementation_ready`かつ`design_readiness_audit.result: pass`であり、`implementation_ready_features`にもFEAT-002が一度だけ記録されている。
- handoffの追跡でTASK-002-01、02、03および依存するFEAT-001 TASK-001-05は`completed`である。次の未完了Taskは`next_action.task_id: TASK-002-04`であり、`tasks.md`の依存と一致する。
- TASK-002-04のHTTP/control-plane契約は承認済みの`admin-codex-authentication.md`・HTTP契約・DEC-ARCH-005/008・DEC-FEAT-006/007/008へ対応付く。管理read/mutation guard、開始前の最小監査、短命URL/codeの非保持、同一試行IDでの回復、outbox reconcile/acknowledge、本人照合・credential中継・公開logoutを導入しない境界に未決Decisionはない。
- 現行brokerはcontrol-planeのallowlist、opaque attempt ID、terminal outbox、readiness portを提供する。一方、`unavailableAuthenticationDriver`により実device authorizationはfail-closedであり、実CLI driver、Backend adapter、HTTP/UI、監査reconcileを接続することはTASK-002-04の実装範囲である。先行Taskの未達や仕様欠落ではない。
- `go test ./cmd/codex-broker ./cmd/server ./handler/gin ./repository/codex ./repository/postgres ./usecase/auth`は成功した。通常sandboxではlistener bindが禁止されたため、許可済みの実行環境で再実行して確認した。`git diff --check`も成功した。

### 実装時の境界

TASK-002-04はTASK-002-08の隔離実subscription conformanceを代替しない。実credentialをCI・fixture・Browser storage・Backend・DB・ログへ持ち込まず、TASK-002-08と独立implementation conformance reviewがpassするまで、#105を完了扱いまたはproduction有効化してはならない。

## 最終独立再レビュー（2026-08-22、DEC-FEAT-009 / TASK-002-02開始判定）

レビュー担当: fresh independent Implementation Readiness Reviewer（Feature Design、Task/Handoff更新、先行実装、これからのTASK-002-02実装担当とは独立）

### 監査範囲

承認済みの[DEC-FEAT-009](decisions/DEC-FEAT-009.md)、[`tasks.md`](tasks.md)、[`implementation-handoff.yaml`](implementation-handoff.yaml)、[`state.yaml`](../../.ai/workflow/state.yaml)、およびlive Issue [#105](https://github.com/yukihito-jokyu/topic2html/issues/105)を直接照合した。コードは未実装Taskとして扱い、本レビューでは変更していない。

### 反証的照合

| 確認項目 | 結果 |
| --- | --- |
| 承認済みarchitecture契約 | DEC-FEAT-009は`linux/arm64`だけを対象とし、Apple Silicon Mac host、Docker Server、短命Linux arm64 containerのnative一致をbuild前に必須化する。`linux/amd64`、Intel Mac、QEMU/emulation、Buildx multi-platform manifestは対象外である。 |
| Task・handoff | TASK-002-02/03/08とAC-002-02/03/08、constraints、CLI supply参照、approved decisionsがDEC-FEAT-009のarm64 artifact、SHA-256、base digest、allowlist、fail-closedへ一致する。TASK-002-08はTASK-002-04を含むTASK-002-01〜05へ依存し、control-planeを迂回できない。 |
| workflow state | FEAT-002は`implementation_readiness_review: completed`、handoffは`planning_status: implementation_ready`かつ`design_readiness_audit.result: pass`で、`implementation_ready_features`に一度だけ記録されている。 |
| Issue #105 | live本文はTASK-002-02、03、04、08を含み、単一linux/arm64、Apple Silicon native事前判定、credential不要probe、隔離実subscription conformanceを受入基準に含める。旧multi-archや実subscription conformanceを対象外に置く矛盾はない。 |
| 実装開始順 | TASK-002-02は`created`で#105を参照し、唯一の依存TASK-001-01は完了済みである。handoff `next_action`もTASK-002-02を指す。TASK-002-03、04、08は依存未完了のため開始対象ではない。 |

### 判定

**pass — #105内のTASK-002-02を開始可能。**

実装者が製品、security、architecture、platform運用を決め直す未承認事項はない。TASK-002-02の実装・検証は、Apple Silicon Mac上のnative `linux/arm64` Docker contextで、`--platform=linux/arm64`を明示して行う。実subscriptionを伴うTASK-002-08は後続の隔離conformanceであり、#105の完了・production有効化はその実施と独立implementation conformance reviewのpassまで許可されない。

## 最終独立再レビュー（2026-08-23、TASK-002-09開始可否）

レビュー担当: fresh independent Implementation Readiness Reviewer（Feature Design、Design Review、Task Breakdown、実装担当とは独立）

### 判定

**pass — TASK-002-09を開始可能。**

### 照合結果

| 確認項目 | 結果 | 根拠 |
| --- | --- | --- |
| 承認済みsecurity/architecture契約 | pass | [DEC-FEAT-010](decisions/DEC-FEAT-010.md)選択肢A、[DEC-ARCH-006](../../design/decisions/DEC-ARCH-006.md)、詳細設計、`design-review.md`のpassは、三network隔離、固定proxy、`auth.openai.com:443`完全一致CONNECT、proxyによるDNS解決と非global到達先拒否、direct/fallback禁止、host非公開、非露出、失敗時503を一意に固定する。allowlist拡張・規則緩和は別L3承認であり、実装者へ委ねられていない。 |
| Task・handoff・依存順 | pass | TASK-002-09とAC-002-09は、上記契約およびcredential不要の正負結合確認を明示する。`implementation-handoff.yaml`はDEC-FEAT-010、egress interface、constraint、TASK-002-09/AC-002-09、`next_action: TASK-002-09`を含む。依存するTASK-002-02、03、04はすべて`completed`で、TASK-002-08はTASK-002-09に依存する。 |
| Issue #105 | pass | 2026-08-23に直接再取得したlive [#105](https://github.com/yukihito-jokyu/topic2html/issues/105) はTASK-002-09、DEC-FEAT-010、三network・host非公開、固定proxy/direct fallback禁止、CONNECT/DNS拒否、秘密非露出、正負のcredential不要結合確認、TASK-002-09完了後のTASK-002-08を含む。`tasks.md`とhandoffの追跡に一致する。 |
| 現行コードとの境界 | pass | production/conformance Composeにproxyと第二内部networkは未実装で、broker childは`CODEX_HOME`だけで起動する。この差分はTASK-002-09の明示された実装範囲であり、既存のBackend–broker mTLS、credential volume、三plane、管理認証control-planeを再設計する必要はない。 |
| 必須検証 | pass | TASK-002-09はcredential不要で、許可CONNECT、broker direct egressなし、proxy host非公開、他component拒否、許可外host/IP literal/port/非CONNECT/非global DNS、proxy停止、DNS/TLS/CONNECT失敗時の安全な503とfallbackなしを要求する。TASK-002-08はその完了後に固定proxy経由の実subscription開始成功、最小実生成、失効時fail-closedを同一固定releaseで検証する。 |

### workflow stateの同期

本レビュー開始時の`state.yaml`は、正しく`implementation_readiness_review: pending`および`implementation_handoff: pending`としていた。上記passを根拠に、workflow state / handoff Ownerは`design_readiness_audit`とFEAT-002の実装準備状態を`completed`・`ready`へ同期し、`implementation_ready_features`へFEAT-002を一度だけ復帰させる。同期後、#105内の**TASK-002-09だけ**を開始できる。TASK-002-08、Issue #105の完了、production有効化は、TASK-002-09の実装、隔離実subscription conformance、および独立implementation conformance reviewのpassまで許可されない。

## 独立再々レビュー（2026-08-23、TASK-002-09開始可否）

レビュー担当: fresh independent Implementation Readiness Reviewer（Feature Design、Design Review、Task Breakdown、実装担当とは独立）

### 判定

**return_to_task_breakdown — TASK-002-09を開始してはならない。**

### 照合した正本と直接証拠

- [DEC-FEAT-010](decisions/DEC-FEAT-010.md) 選択肢A、[DEC-ARCH-006](../../design/decisions/DEC-ARCH-006.md)、更新済み詳細設計、`design-review.md`のpassは、三network隔離、`auth.openai.com:443`完全一致CONNECT、proxy自身のDNS global到達先検査、broker direct egress/fallback禁止、秘密非露出、および失敗時安全な503を固定している。
- `tasks.md`のTASK-002-09と`implementation-handoff.yaml`のTASK-002-09/AC-002-09は、上記実装とcredential不要の正負結合確認を受け入れ、依存するTASK-002-02、03、04はすべて`completed`、`next_action`はTASK-002-09である。設計契約とTask/Handoff間には、実装者が新しいsecurityまたはarchitecture判断を行う余地はない。
- 現行Composeはbrokerだけを単一の`internal: true` networkへ参加させ、proxy service、第二内部network、proxy専用外部network、固定proxy設定を持たない。broker childも`CODEX_HOME`だけで起動する。この未実装状態はTASK-002-09の明示された実装範囲であり、それ自体は開始阻害ではない。
- ただし、2026-08-23に直接取得したlive Issue [#105](https://github.com/yukihito-jokyu/topic2html/issues/105) は、含むTaskをTASK-002-01〜05、08と列挙するだけで、**TASK-002-09およびDEC-FEAT-010のproxy topology・allowlist・拒否検証を含まない**。Issue本文の受入基準・正本一覧にもDEC-FEAT-010がない。一方、`tasks.md`とhandoff `issue_tracking`はTASK-002-09を`created`・#105としているため、実際のtrackerとTask/Handoffが不整合である。
- workflow stateはFEAT-002を`implementation_readiness_review: completed`、`implementation_handoff: ready`、`implementation_ready_features`に置くが、結果・Task Breakdown承認記録は2026-08-22のDEC-FEAT-009時点のままで、DEC-FEAT-010/TASK-002-09の再整合を根拠としていない。handoffの現行`design_readiness_audit`はDEC-FEAT-010を含むため、stateとの根拠記録も一致しない。

### 必要な最小更新

Task Breakdown / workflow state Ownerは、既存Issue #105を維持したまま次を行う。

1. #105の含むTask、受入基準、正本へTASK-002-09、DEC-FEAT-010、およびAC-002-09の範囲を反映する。少なくとも、三network・host非公開、固定proxyとdirect/fallback禁止、`auth.openai.com:443`完全一致CONNECT、IP literal/他host/port/非CONNECT/非global DNSの拒否、他component拒否、秘密非露出、proxy停止/DNS/TLS/CONNECT失敗時の503とfallbackなしのcredential不要結合確認を追跡可能にする。
2. `state.yaml`のFEAT-002に、DEC-FEAT-010承認、TASK-002-09追加、今回のTask/Handoff再整合を根拠とする実装準備レビュー結果とTask Breakdown承認記録を同期する。`implementation_ready_features`の重複は追加しない。
3. 上記更新後、freshなimplementation-readiness reviewを再実施する。pass後だけTASK-002-09を開始する。

この差し戻しは承認済みDecisionの追跡整合だけであり、新しいL3/L4判断は不要である。実装後はTASK-002-09の受入基準とTASK-002-08の実subscription conformanceを満たし、独立implementation conformance reviewがpassするまで#105を完了またはproduction有効化してはならない。

## 最終独立再レビュー（2026-08-23、TASK-002-09開始可否）

レビュー担当: fresh independent Implementation Readiness Reviewer（Feature Design、Design Review、Task Breakdown、実装担当とは独立）

### 判定

**pass — TASK-002-09を開始可能。**

### 照合結果

| 確認項目 | 結果 | 根拠 |
| --- | --- | --- |
| 承認済みsecurity/architecture契約 | pass | [DEC-FEAT-010](decisions/DEC-FEAT-010.md)選択肢A、[DEC-ARCH-006](../../design/decisions/DEC-ARCH-006.md)、詳細設計、`design-review.md`のpassは、三network隔離、固定proxy、`auth.openai.com:443`完全一致CONNECT、proxyによるDNS解決と非global到達先拒否、direct/fallback禁止、host非公開、非露出、失敗時503を一意に固定する。allowlist拡張・規則緩和は別L3承認であり、実装者へ委ねられていない。 |
| Task・handoff・依存順 | pass | TASK-002-09とAC-002-09は、上記契約およびcredential不要の正負結合確認を明示する。`implementation-handoff.yaml`はDEC-FEAT-010、egress interface、constraint、TASK-002-09/AC-002-09、`next_action: TASK-002-09`を含む。依存するTASK-002-02、03、04はすべて`completed`で、TASK-002-08はTASK-002-09に依存する。 |
| Issue #105 | pass | 2026-08-23に直接再取得したlive [#105](https://github.com/yukihito-jokyu/topic2html/issues/105) はTASK-002-09、DEC-FEAT-010、三network・host非公開、固定proxy/direct fallback禁止、CONNECT/DNS拒否、秘密非露出、正負のcredential不要結合確認、TASK-002-09完了後のTASK-002-08を含む。`tasks.md`とhandoffの追跡に一致する。 |
| 現行コードとの境界 | pass | production/conformance Composeにproxyと第二内部networkは未実装で、broker childは`CODEX_HOME`だけで起動する。この差分はTASK-002-09の明示された実装範囲であり、既存のBackend–broker mTLS、credential volume、三plane、管理認証control-planeを再設計する必要はない。 |
| 必須検証 | pass | TASK-002-09はcredential不要で、許可CONNECT、broker direct egressなし、proxy host非公開、他component拒否、許可外host/IP literal/port/非CONNECT/非global DNS、proxy停止、DNS/TLS/CONNECT失敗時の安全な503とfallbackなしを要求する。TASK-002-08はその完了後に固定proxy経由の実subscription開始成功、最小実生成、失効時fail-closedを同一固定releaseで検証する。 |

### workflow stateの同期

本レビュー開始時の`state.yaml`は、正しく`implementation_readiness_review: pending`および`implementation_handoff: pending`としていた。上記passを根拠に、workflow state / handoff Ownerは`design_readiness_audit`とFEAT-002の実装準備状態を`completed`・`ready`へ同期し、`implementation_ready_features`へFEAT-002を一度だけ復帰させる。同期後、#105内の**TASK-002-09だけ**を開始できる。TASK-002-08、Issue #105の完了、production有効化は、TASK-002-09の実装、隔離実subscription conformance、および独立implementation conformance reviewのpassまで許可されない。

## 独立再レビュー（2026-08-23、DEC-FEAT-010 選択肢A）

レビュー担当: fresh independent Implementation Readiness Review Owner（Feature Design Owner、Design Review Owner、Task Breakdown Owner、実装担当とは独立）

### 監査対象と前提

利用者が2026-08-23にL3承認した[DEC-FEAT-010](decisions/DEC-FEAT-010.md)選択肢A、同Decisionを反映してpassした`design-review.md`、Initial Designの[DEC-ARCH-006](../../design/decisions/DEC-ARCH-006.md)、更新済み詳細設計、`tasks.md`、`implementation-handoff.yaml`、workflow state、および現行の`docker-compose.production.yml`、`docker-compose.conformance.yml`、`scripts/run-codex-conformance.sh`、broker実装を独立照合した。コード、Decision、設計、Task、handoff、stateは変更していない。

### 実装者が依存できる確定契約

| 領域 | 結果 | 実装契約 |
| --- | --- | --- |
| topology | pass | brokerは既存のBackend–broker内部networkとbroker/proxy専用の第二`internal: true` networkだけへ参加し、proxyだけが第二networkと外部到達可能networkへ参加する。broker、Backend、Frontend、Browser、PostgreSQLを外部到達可能networkへ参加させない。proxy/broker portはhost publishしない。 |
| egress allowlist | pass | proxyは`auth.openai.com:443`の完全一致CONNECTだけを許可する。IP literal、他host、suffix/wildcard、他port、非CONNECTを拒否し、宛先DNS解決と外部接続はproxyだけが行う。DNS解決先がloopback、link-local、private、内部network、予約済みその他の非global到達先なら拒否する。 |
| broker強制 | pass | brokerは固定proxy endpointだけを利用し、利用者入力、環境例外、direct egress、proxy迂回fallbackを持たない。proxy停止、allowlist拒否、DNS/TLS/CONNECT失敗は短命値・credential・詳細を出さない`codex_authentication_unavailable`（503）へ収束する。 |
| 秘密と既存境界 | pass | proxy追加はBackend–broker mTLS、plane別allowlist、broker専用credential volume、用途別TLS secretを置換しない。proxy log、HTTP、DB、監査、fixture、Browserへpayload、credential、URL query、device user code、tokenを出さない。 |

### 反証的照合

| 確認項目 | 結果 | 直接証拠と影響 |
| --- | --- | --- |
| 現行Compose topology | fail | production/conformanceのbrokerは`broker`一つの`internal: true` networkだけに参加し、proxy service、第二内部network、proxy専用外部networkがない。この構成ではbrokerに外部Gatewayがなく、device authorizationを開始できない。 |
| fixed proxyのbroker強制 | fail | `backend/cmd/codex-broker/main.go`はdevice authorization childを`CODEX_HOME`だけの`command.Env`で起動する。固定proxy endpointを渡す設定、起動時検証、直接接続禁止、fallback拒否はなく、proxy用設定もComposeにない。実装者がproxy設定方式や直接経路遮断を推測してはならない。 |
| proxyのallowlist/DNS安全性 | fail | proxy実装・設定・テストが存在しないため、CONNECT method、`auth.openai.com:443`完全一致、IP literal/別host/port拒否、proxy自身によるDNS解決、解決先のglobal判定、再解決・redirect迂回拒否を強制できない。 |
| 他component隔離と非露出 | fail | 現行runnerの`assert_isolation`はbroker networkのinternal性、broker port非公開、credential/TLS volumeだけを確認する。proxyのhost publishなし、network所属、Backend/Frontend/Browser/PostgreSQLからの接続拒否、proxyの秘密非露出ログを検証しない。 |
| 503/fallbackと実測device-auth | fail | handlerの安全な503写像自体は既存テストで確認できるが、proxy停止、allowlist/DNS/TLS/CONNECT失敗時の503およびdirect fallbackなしは未検証である。実subscriptionによるproxy経由の開始成功も未実測であり、DEC-FEAT-010が必須とする実装前smokeの合格証跡はない。 |

### Task・handoff整合

`tasks.md`の完了済みTASK-002-02/03はmTLS、broker三plane、固定CLI供給を対象とし、未完了TASK-002-08は隔離**conformance**である。いずれにも、専用CONNECT proxyの実装、fixed proxy設定のbroker注入と起動時fail-closed、三network topology、CONNECT/DNS global判定、proxyログの非露出、正負のnetwork実測を受け入れる基準がない。`implementation-handoff.yaml`もDEC-FEAT-010を`approved_decisions`、interface、constraint、acceptance criteria、Task目的、next action、design readiness evidenceへ反映していない。

この差分は承認済みDEC-FEAT-010とpass済み詳細設計へ追従する追跡不足であり、新しいproduct/security判断は不要である。ただし、全ての既存依存Taskが`completed`のため、TASK-002-08へconformanceだけでなくproxy実装まで暗黙に含めることはできない。Task Breakdown Ownerは#105を維持して、proxy実装とTASK-002-08のconformanceを分離して追跡できる未完了Taskを追加または既存Taskを正式に再開し、依存と`next_action`を再計算する必要がある。

### 総合判定

**return_to_task_breakdown**

承認済みの設計・Decisionだけで実装契約は十分である一方、Task/HandoffがDEC-FEAT-010の実装と検証を引き受けていない。現在の`implementation_ready`、`implementation_ready_features`、TASK-002-08開始を根拠にproxy実装または実subscription conformanceを開始してはならない。

### Task Breakdown Ownerへの必要更新

既存Issue #105を維持し、承認済み契約を超えずに少なくとも次をTask/Handoffへ反映する。

1. broker専用CONNECT proxy、broker/proxy/外部network topology、host port非公開、brokerの固定proxy設定・直接/fallback禁止、proxyの完全一致CONNECT allowlist、proxy自身のDNS解決と非global宛先拒否、payload等を出さないログを実装する未完了Taskを定義する。実装前smokeは、固定proxy経由の公式CLI device authorization開始が実際に可能なことを、credential・短命値を証跡へ出さず確認する。
2. broker/Compose/conformance runnerの検証責務を、proxyなしでは起動失敗または安全な503になること、broker direct egress不可、他componentのproxy接続不可、proxy host publishなし、許可外CONNECT・IP literal・別host・別port・非CONNECT・非global DNS・DNS再解決/redirect・環境例外の拒否、proxy停止/DNS/TLS/CONNECT失敗時の503とfallbackなしへ対応付ける。
3. TASK-002-08を、上記実装Task完了後の隔離conformanceとして維持し、proxy経由の実device authorization開始成功、既存の短命値非露出、mTLS/credential volume隔離、最小実生成、失効時fail-closedを同一固定releaseで確認する受入条件へ更新する。
4. `approved_decisions`、interfaces、constraints、acceptance criteria、issue tracking、`next_action`、design readiness evidence、workflow stateをDEC-FEAT-010と新しい依存順へ同期する。再整合後にfreshな本レビューを再実行する。

### 次のゲート

Task/Handoff/stateのOwner更新後、fresh implementation-readiness reviewがTask分割、依存、実装前smoke、正負conformanceを再照合する。`pass`後だけ、proxy実装Taskを開始できる。実装後は独立implementation conformance reviewで、実測device-authの成功と失敗時503/fallbackなしを確認するまで#105を完了またはproduction有効化してはならない。

# 最終独立再レビュー（2026-08-22、DEC-FEAT-009 / Apple Silicon Mac単一architecture）

レビュー担当: fresh independent Implementation Readiness Reviewer（Feature Design、Design Review、Task/Handoff更新、実装担当とは独立）

## 監査範囲と直接証拠

利用者が明示承認した「単一向け」と「macで検証する際の考慮」を根拠に、最新の[DEC-FEAT-009](decisions/DEC-FEAT-009.md)、FEAT-002全設計、Task、handoff、workflow state、Dockerfile、検証script、CIを反証的に照合した。Task、handoff、state、コードは編集していない。

- host CPU は `uname -m` で `arm64`、Docker context は `colima` だった。
- 選択contextに対する実測は Docker Server `linux/arm64`、`docker run --rm --platform=linux/arm64 alpine:3.21 uname -m` は `aarch64` だった。したがって、Apple Silicon host + Colima Linux VM で native `linux/arm64` container を実行するというDEC-FEAT-009の開始前条件は満たす。
- 固定 artifact、SHA-256、Go/Alpine digest、build時のみの取得、root所有/broker非root、credentialをbroker専用volumeへ限定し、host bind mount・build context・image layer・build logへ出さないという契約は、DEC-FEAT-009および配備/実行時設定に存在する。

## 反証的照合

| 領域 | 結果 | 根拠・不足 |
| --- | --- | --- |
| Apple Silicon native実行 | pass | host `arm64`、Colima Server `linux/arm64`、短命Linux container `aarch64`の三者が一致した。macOS binaryをimageに入れず `--platform=linux/arm64` を明示する契約もDEC-FEAT-009に固定済み。 |
| 固定供給・secret隔離の設計 | pass | arm64 musl artifact、checksum、base digest、fail-closed、broker専用credential volumeとmTLS secret分離は承認済みであり、実装者が再設計する余地はない。 |
| Task と handoff | fail | `TASK-002-02`、`TASK-002-08`、handoff task目的、AC-002-02/08、constraints はまだ「amd64/arm64」「両対象architecture」「DEC-FEAT-008のallowlist」と記載する。handoffのapproved decisions・CLI supply参照・design readiness evidence・workflow stateにもDEC-FEAT-009がない。承認済みの単一targetと矛盾する。 |
| 実装・自動検証の開始契約 | fail | `docker/broker/Dockerfile`はamd64/arm64 stageとfallbackではない二分岐を残し、`scripts/verify-broker-image.sh`は両architectureを`docker buildx`でbuildする。CIもQEMU/Buildxを設定する。これはDEC-FEAT-009が受入対象から外したcross-platform/QEMU/multi-platform運用を実行前提にしている。 |

## 総合判定

**return_to_planning**

Apple Silicon/Colimaのnative `linux/arm64`検証そのもの、固定供給、checksum/digest、credential/secret隔離の承認済み設計は十分である。しかしTask、handoff、workflow state、実装開始時に従う自動検証契約が旧DEC-FEAT-008のmulti-arch前提を保持している。このまま実装を進めると、実装者が「単一arm64固定」をどこまで変更するかを再判断することになるため、implementation-readyとは判定できない。

## Planning Ownerが行う最小更新

新規Decisionや再承認は不要である。DEC-FEAT-009がDEC-FEAT-008の対象architecture、artifact/base digest、CI/conformance対象を置換済みだからである。Task Breakdown / handoff Ownerは既存Issue #105を維持したまま、次を整合させる必要がある。

1. `TASK-002-02`、`TASK-002-08`、AC-002-02/08、handoff task目的・constraintsを`linux/arm64`だけへ置換し、amd64 artifact/digest、両architecture受入を削除する。
2. handoffのapproved decisions、CLI supply参照、design readiness evidence、およびworkflow stateをDEC-FEAT-009を根拠に更新する。
3. #105の受入基準を、Apple Silicon host、Docker Server architecture、短命`linux/arm64` containerの事前一致、単一arm64 image build、固定version、credentialなしapp-server probe、隔離subscription conformanceへ対応付ける。Buildx/QEMU/multi-platform manifestは受入条件から除外する。
4. 実装担当へは、`linux/arm64`だけを受理してそれ以外をfail-closedにするDockerfile、単一targetの検証script/CI、既存のbroker専用volumeと用途別mTLS secretを変更せず利用することを引き継ぐ。

上記更新後にfreshなimplementation-readiness reviewで、Task/handoff/stateと実装開始契約の一致を確認するまで、#105の単一architecture実装・完了判定を開始してはならない。

## 最終独立再レビュー（2026-08-22、DEC-FEAT-009 / TASK-002-02開始判定）

レビュー担当: fresh independent Implementation Readiness Reviewer（Feature Design、Task/Handoff更新、先行実装、これからのTASK-002-02実装担当とは独立）

### 監査範囲

承認済みの[DEC-FEAT-009](decisions/DEC-FEAT-009.md)、[`tasks.md`](tasks.md)、[`implementation-handoff.yaml`](implementation-handoff.yaml)、[`state.yaml`](../../.ai/workflow/state.yaml)、およびlive Issue [#105](https://github.com/yukihito-jokyu/topic2html/issues/105)を直接照合した。コードは未実装Taskとして扱い、本レビューでは変更していない。

### 反証的照合

| 確認項目 | 結果 |
| --- | --- |
| 承認済みarchitecture契約 | DEC-FEAT-009は`linux/arm64`だけを対象とし、Apple Silicon Mac host、Docker Server、短命Linux arm64 containerのnative一致をbuild前に必須化する。`linux/amd64`、Intel Mac、QEMU/emulation、Buildx multi-platform manifestは対象外である。 |
| Task・handoff | TASK-002-02/03/08とAC-002-02/03/08、constraints、CLI supply参照、approved decisionsがDEC-FEAT-009のarm64 artifact、SHA-256、base digest、allowlist、fail-closedへ一致する。TASK-002-08はTASK-002-04を含むTASK-002-01〜05へ依存し、control-planeを迂回できない。 |
| workflow state | FEAT-002は`implementation_readiness_review: completed`、handoffは`planning_status: implementation_ready`かつ`design_readiness_audit.result: pass`で、`implementation_ready_features`に一度だけ記録されている。 |
| Issue #105 | live本文はTASK-002-02、03、04、08を含み、単一linux/arm64、Apple Silicon native事前判定、credential不要probe、隔離実subscription conformanceを受入基準に含める。旧multi-archや実subscription conformanceを対象外に置く矛盾はない。 |
| 実装開始順 | TASK-002-02は`created`で#105を参照し、唯一の依存TASK-001-01は完了済みである。handoff `next_action`もTASK-002-02を指す。TASK-002-03、04、08は依存未完了のため開始対象ではない。 |

### 判定

**pass — #105内のTASK-002-02を開始可能。**

実装者が製品、security、architecture、platform運用を決め直す未承認事項はない。TASK-002-02の実装・検証は、Apple Silicon Mac上のnative `linux/arm64` Docker contextで、`--platform=linux/arm64`を明示して行う。実subscriptionを伴うTASK-002-08は後続の隔離conformanceであり、#105の完了・production有効化はその実施と独立implementation conformance reviewのpassまで許可されない。
