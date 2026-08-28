# FEAT-002 詳細設計 — 解説HTMLの生成と失敗復旧

## スコープ

管理者の自然言語入力を永続生成処理として受理し、外部LiteLLMサービスから完全HTMLを取得する。Go側固有検査とself-hosted Nu HTML Checkerに合格した結果だけをFEAT-003の版登録契約へ渡す。取得失敗・HTML不合格は最大4業務試行の同じ失敗フローへ、Checker障害は同じ試行の検証回復へ分ける。LiteLLM service自体の配備、GLM route、provider credential、内部retryはFEAT-002の責務外とする。

初回生成はコンテンツ未作成の`new_content`処理として開始し、合格後にコンテンツと最初の版を同時作成する。修正生成は受付時のコンテンツ・修正元版を固定する。生成処理、入力、試行、再試行判断はFEAT-002、コンテンツと版はFEAT-003が所有する。

## Selected Design Analyses

外部LLM、永続worker、最大試行、結果不明区間、未信頼HTML、別Ownerへの原子的登録が相互作用するため、scenario、state、sequence、domain、UI state、HTTP wire、data/persistence、error、security、concurrency、operation、runtime、testを選択した。migrationは新規schemaとして扱い、既存生成データのbackfillは不要である。検索・analytics・公開閲覧・版公開状態はFeature範囲外のため分析しない。

## 責務と依存方向

| 論理領域 | FEAT-002の責務 | 禁止事項 |
| --- | --- | --- |
| `domain` | 生成処理・試行・入力上限・状態遷移・最大4試行・結果分類の不変条件。 | Gin、SQL、LiteLLM、Nu、環境設定へ依存しない。 |
| `usecase` | 初回/修正受付、履歴照会、中断、worker進行、再試行、版登録完了のoperationとport。 | HTTP/SQL/provider型を公開modelにしない。 |
| `handler` | FEAT-001 guard後のHTTP入力、status、JSON、headerへの変換。 | repositoryを直接呼ばず、生成HTMLを返さない。 |
| `repository` | PostgreSQL、外部LiteLLM service client、Nu validator UDS client、時刻のport実装。 | 業務試行を独自に増減せず、環境変数を直接読まない。 |
| `cmd` | 設定・Secret検証、worker、非HTTP operator recovery usecase、adapterの組立てと起動・停止。operator commandではprocess引数をusecaseへ渡すだけにする。 | 入力妥当性や回復結果などの業務状態を決めず、container runtime socketを読まない。 |
| validator sidecar | UDS frameの検証、要求単位Nu child、timeout/kill/wait、Nu結果の安定分類。 | 業務job、PostgreSQL、LiteLLM、Secret、TCP/HTTP、外向きnetworkを持たない。 |
| Frontend | 入力、履歴、状態復元、中断、手動再実行の管理UI。 | Backend内部、DB、Secret、生成HTML本文へ依存しない。 |

依存方向はDEC-ARCH-003の`handler → usecase → domain`、`repository → usecase/domain`を維持する。LiteLLMとNuの具体型・生errorはrepositoryの外へ出さない。

## 主要シナリオ

### 初回生成成功

1. 管理者がトピックと任意指示を送る。
2. Serverが入力を正規化・検証し、冪等性識別子と入力スナップショットを持つ`new_content`処理を`queued`で保存する。
3. workerがlease/fencing tokenを得て試行を開始し、LiteLLMへstream要求を送る。
4. 1 MiB以下の完全応答へGo固有検査を行い、合格後に一時payloadへ保存してnetworkなしvalidator sidecarへUDSで検証を依頼する。sidecarだけがNu childを起動する。
5. 合格時、FEAT-003境界がコンテンツと最初の非公開・未承認版を同一transactionで作成する。
6. job・attemptを成功にし、一時payloadを削除する。管理者は結果IDからFEAT-005の隔離プレビューへ進める。

### 修正生成成功

受付時にコンテンツID、修正元版ID、修正指示を固定する。FEAT-003から修正元HTMLをServer内部portで取得し、topic、修正指示、完全HTML要求とともにLiteLLMへ渡す。合格時は同じコンテンツへ非公開・未承認の新版を追加し、現在公開版を変更しない。

### 取得失敗・HTML不合格

当該業務試行を消費する。残り枠があれば固定backoff後に新しい試行番号を作る。形式不合格時だけDEC-FEAT-016の安全な修正指示を追加し、生HTML・Nu messageは再送しない。4試行を消費したら安全な最終要約で`failed`にする。

### Checker障害

LLMが返した前段検査合格HTMLを非公開一時payloadに保持する。同じ試行でNuだけを再実行し、LLM業務試行を消費しない。Checker回復上限へ達した場合は基盤障害として終了し、payloadを削除する。

### 中断・停止回復

管理者の中断は条件付き更新で`cancelled`を先に確定し、fencing tokenを進める。worker停止時はlease期限から回収する。LiteLLM呼出し開始済みで結果不明なら外部deadlineまで待ち、`outcome_unknown`として試行を消費してから残り枠で新試行を開始する。

## 契約資料

状態・永続化・transactionの正本は[状態・永続化契約](design/state-and-persistence.md)、operationの正本は[操作契約](design/operations.md)とする。HTTP、外部adapter、画面、runtime、検証は[補助設計資料索引](design/index.md)から参照する。

## 承認済みの版登録隔離例外

[DEC-FEAT-018](decisions/DEC-FEAT-018.md)により、版登録COMMITの結果が不明な場合は同じjob IDを即時再送せず、lease期限後にjob/candidate/登録結果の原子的な組を照合する。照会不能は再照合し、不整合組は永続隔離して通常のclaim・中断・自動pollを止める。operator recoveryは同一transactionで登録済み一致、未登録かつcandidate整合、未登録かつcandidateなしのいずれかを証明できる場合だけ確定する。

## L2 Assumption

- worker数2、lease 30秒、heartbeat 10秒、LLM全体deadline 30分、stream idle 2分、Nu 5秒を初期値とする。外部LiteLLM client smokeまたは運用観測で反証された場合は、製品の最大4試行・中断・結果不明contractを変えずに運用値を再承認する。
- 自動再生成の待機は試行2/3/4の前に5秒/30秒/120秒とし、有効な`Retry-After`は最大1時間まで優先する。管理者は待機中も中断できる。
- Checkerは初回と4回の再検証を5秒/15秒/45秒/135秒の間隔で行う。5回目も検証不能なら`checker_unavailable`で終了する。
- revision source payloadの一時読取りは同じattemptで5秒/15秒/45秒/135秒後に再確認し、初回を含む5回目も判定不能なら業務試行を消費せず終了する。sourceの永続的不変条件違反は再試行しない。
- 版登録の一時DB障害はcandidateを保持し、5秒/15秒/60秒/300秒、以後300秒上限で同じjob IDの登録だけを回復する。自動回復回数に上限を設けず、5回連続または30分でalertし、成功、中断、永続的不変条件違反まで継続する。

## 未解決のproduction gate

製品・Feature DecisionのL3/L4未回答はない。実GLM model・provider endpoint・routing、provider credential、内部retry、data handlingは外部LiteLLM serviceが所有し、製品議論やTaskへ戻さない。FEAT-002のpreflightは外部serviceのclient契約、完全HTML、usage、timeout、error秘匿と、Nu resource・network隔離だけを検証する。
