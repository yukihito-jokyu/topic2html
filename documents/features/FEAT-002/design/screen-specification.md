# FEAT-002 画面設計仕様

## 画面と責務

| 画面 | 目的 | 主操作 |
| --- | --- | --- |
| 新規生成 `/admin/generate` | topicと任意の表現・重点指示を入力し、初回jobを開始する。 | `生成を開始` |
| 修正生成 `/admin/contents/{content_id}/versions/{version_id}/revise` | FEAT-003の固定source版へ修正指示を与え、新しい版のjobを開始する。 | `修正版を生成` |
| 生成処理詳細 `/admin/generations/{id}` | 不変入力、現在状態、attempt履歴、安全な失敗、結果を確認する。 | 通常active時`生成を中断`、隔離時`再読み込み`、成功時`結果を確認`・`同じ内容からもう一度生成`、失敗・中断時`同じ内容で再実行` |
| 生成履歴 `/admin/generations` | コンテンツ未作成で失敗した初回jobを含む全jobを新しい順に探す。 | `新しく生成`、行の`詳細を表示` |

上表の4画面だけをFEAT-002の画面設計対象とする。全画面はFEAT-001が所有する認証済み管理領域を前提とするが、そのshell自体は本仕様で設計しない。FEAT-003が所有するcontent/versionは修正生成の入力境界、FEAT-005は成功結果IDの引渡し先であり、それらの画面構成、URL、表示方法、操作は本仕様の対象外とする。

FEAT-002の各画面では、ページ先頭をパンくず、`h1`、補足説明、ページ固有の主操作の順にし、通信・業務状態の通知領域をその直後へ置く。生成HTML本文は信頼済み管理originへ取得・描画しない。成功時の`結果を確認`は`result_content_id`と`result_version_id`をFEAT-005との連携境界へ渡す操作であり、引渡し後のUIを規定しない。

## 画面間の動線

```mermaid
stateDiagram-v2
    state "管理画面の認証状態確認（管理認証機能が所有）" as AuthCheck
    state "管理ログイン画面（管理認証機能が所有）" as Login
    state "生成履歴画面" as History
    state "新規生成画面" as New
    state "修正生成画面" as Revision
    state "生成処理詳細画面" as Detail
    state "コンテンツ・版管理から受け取る修正元" as Source
    state "隔離プレビューへ渡す生成結果" as Result

    [*] --> AuthCheck: 管理領域または生成画面URLへ到達
    AuthCheck --> Login: sessionがない、または無効
    Login --> Login: 本人確認の失敗後に再試行
    Login --> AuthCheck: 本人確認に成功し /admin へ戻る
    AuthCheck --> History: 認証済みで生成管理を開く
    AuthCheck --> New: 認証済みで新規生成URLへ直接到達
    AuthCheck --> Revision: 認証済みで修正生成URLへ直接到達
    AuthCheck --> Detail: 認証済みで生成処理詳細URLへ直接到達
    History --> New: 新しく生成
    History --> Detail: 詳細を表示
    New --> Detail: 生成受付後に返された画面URL
    Source --> Revision: コンテンツと修正元版を固定
    Revision --> Detail: 修正生成受付後に返された画面URL
    Revision --> Detail: 同じコンテンツの生成が進行中
    Detail --> Detail: 直接URL・状態更新・再読込み・中断後
    Detail --> Result: 成功した結果を確認
    Detail --> New: 初回生成の成功結果からもう一度生成
    Detail --> New: 初回生成の失敗・中断から再実行
    Detail --> Revision: 修正生成の成功結果からもう一度生成
    Detail --> Revision: 修正生成の失敗・中断から再実行
    Revision --> History: 修正元が見つからず履歴へ戻る
    Detail --> History: 生成処理が見つからず履歴へ戻る
```

管理ログイン画面と認証状態確認はFEAT-001が所有し、本仕様では画面内部を設計しない。未認証時はFEAT-001の契約どおりログイン成功後に`/admin`へ戻り、元の生成画面URLへ自動復帰するとはみなさない。認証済み管理領域から生成管理を開く場合は生成履歴へ入り、有効sessionを持つ利用者が生成画面URLへ直接到達した場合は対応画面を復元する。

開始POSTの成功後はresponse bodyの`ui_path`で生成処理詳細へ移る。初回生成と修正生成は同じ詳細画面へ合流し、通常active中のpoll、隔離時の手動再読込み、cancel後、terminal到達後もjob IDを持つ同じURLに留まる。成功時はresult IDsをFEAT-005との境界へ引き渡し、失敗・中断時の再実行は既存jobを再開せず、元jobの`kind`と不変入力に対応する開始画面へ戻って新jobを作る。

| 起点 | 条件・操作 | 遷移先 | 引き継ぐもの |
| --- | --- | --- | --- |
| 管理画面の認証状態確認 | sessionがない、または無効 | FEAT-001の管理ログイン画面 | 元の生成画面URLを復帰先として引き継がない |
| 管理ログイン画面 | Google本人確認に成功 | `/admin`の認証状態確認 | FEAT-001が発行した管理session。生成機能は認証情報を扱わない |
| 認証済み管理領域 | 生成管理を開く | 生成履歴 | なし |
| 管理画面の認証状態確認 | 有効sessionで生成画面URLへ直接到達 | URLに対応する新規生成、修正生成、生成処理詳細 | URLが持つ識別子だけ |
| 新規生成 | `生成を開始`成功 | 返却された`ui_path`の生成処理詳細 | Serverが受理したtopic、任意指示、job ID |
| 修正生成 | `修正版を生成`成功 | 返却された`ui_path`の生成処理詳細 | 固定content/source version、修正指示、job ID |
| 修正生成 | `generation_already_running` | 既存jobの生成処理詳細 | error responseの`generation_id` / `ui_path` |
| 生成処理詳細 | 通常active中のpoll、中断、再読込み | 同じ生成処理詳細 | URLのjob ID。表示はServerのcurrent jobへ更新 |
| 生成処理詳細 | `attention_required`で手動再読込み | 同じ生成処理詳細 | URLのjob ID。operator recovery後のcurrent jobだけを反映 |
| 生成処理詳細 | succeededで`結果を確認` | FEAT-005との結果引渡し境界 | result content/version ID。本仕様は引渡し後の画面を規定しない |
| 生成処理詳細 | succeededで`同じ内容からもう一度生成` | `new_content`は新規生成、`revision`は修正生成 | 受付済み入力。revisionは元content/source versionを維持 |
| 生成処理詳細 | failedまたはcancelledで`同じ内容で再実行` | `new_content`は新規生成、`revision`は修正生成 | 受付済み入力。revisionは元content/source versionを維持 |
| 生成履歴 | 行の`詳細を表示` | 対象jobの生成処理詳細 | 行のjob ID |
| 生成履歴 | `新しく生成` | 新規生成 | なし |
| 修正生成・生成処理詳細 | `not_found`で`履歴へ戻る` | 生成履歴 | なし |

HTTP `Location`はAPI resource URIであり画面遷移には使わない。通信失敗時は表示中の画面と入力またはjob状態を保持し、業務上の別画面へ推測遷移しない。

## レイアウト

画面幅を次の3区分として扱う。

| 区分 | 幅 | 配置 |
| --- | --- | --- |
| wide | 1,024 px以上 | 詳細は主列と補助列の2列。履歴はtable。form本文は読みやすい最大幅に制限する。 |
| medium | 768–1,023 px | 詳細とformは1列。履歴はtableを維持するが、優先度の低い時刻を同じcell内へまとめる。 |
| narrow | 767 px以下 | 全画面1列。履歴は1 job 1 cardへ変換し、主操作を内容幅いっぱいにする。 |

ページ全体に横scrollを発生させない。UUID、安全なcode、長いtopicは単語境界がなくても折り返す。主操作、現在phase、最終失敗要約、入力fieldはすべての区分で最初のviewportから辿れる順序を維持する。

## 新規生成

上から次の領域を配置する。

1. 見出し`新しい解説を生成`と、受付後は最大4回の自動試行で処理される旨。
2. form全体error。`generation_unavailable`やbody全体のvalidationを表示する。
3. `トピック`。必須の単一行入力、説明、code point残数、field errorを一つのgroupにする。
4. `表現・重点の指示`。任意の複数行入力、例ではなく用途説明、code point残数、field errorを一つのgroupにする。空白だけなら未指定になることを説明する。
5. `生成を開始`。送信中だけ`受け付けています…`へ変え、二重submitを抑止する。

初期表示ではtopicへfocusしない。利用者がページ見出しから文脈を読める順序を守る。submit時にClient検証で拒否した場合は最初の不正fieldへfocusする。Serverのfield errorも同じfieldへ関連付け、form全体errorだけならerror要約へfocusする。

## 修正生成

上から次の領域を配置する。

1. 見出し`この版を修正して生成`。
2. 読取り専用の`修正元`。contentのtopic、版を識別する表示値、content ID、source version IDだけを示す。source HTML本文や抜粋はこの画面へ取得しない。
3. 読込み・not found・generation unavailableの通知領域。
4. `修正する内容`。必須の複数行入力、code point残数、field error。
5. `修正版を生成`。

source情報の読込みが完了するまでformを表示せずskeletonを示す。content/versionが存在しないか所属しない場合は`修正元の版が見つかりません`と履歴へ戻る操作だけを示す。既存active jobとの競合時は新規jobを作らず、通知内の`進行中の生成を表示`で返されたjob詳細へ移動できる。

## 生成処理詳細

wideでは主列に`現在の処理`、`入力内容`、`試行履歴`を置き、補助列に`操作`と`結果`を置く。medium/narrowでは`現在の処理`、`操作`、`結果`、`入力内容`、`試行履歴`の順に積む。

### 現在の処理

- topicを`h1`の直後へ表示し、job種別、受付時刻、job IDを補助情報とする。
- phase名、説明、試行開始数、業務枠消費数`n / 4`を表示する。active時は確定率を表せないためpercentage progress barを使わない。
- `retry_wait`だけは安全な失敗要約と次回予定時刻を表示する。時刻未確定なら`再試行を準備しています`とする。
- revision sourceの一時読取り回復は`retry_wait`として`修正元の情報取得を再試行します`、現在の回復回数、次回予定を表示する。attemptは消費済みと表示せず、5回目の失敗では安全な最終要約へ切り替える。
- poll通信失敗は現在phaseを保持したまま`最新状態を取得できません`と手動`再読み込み`を示す。jobをfailed/cancelledと推測しない。

### 操作と結果

- `recovery_state=normal`のactive jobでは`生成を中断`だけを示す。押下後は確認dialogでtopicと「結果が戻った場合も採用されないが、外部処理や費用が直ちに停止する保証はない」ことを説明する。
- `operator_attention_required`では`保存状態を自動で確認できません。管理者による復旧が必要です。`を表示し、中断・再実行・結果確認を表示しない。通常管理画面から修復値を入力させず、operator recovery完了後の再読込みだけを案内する。
- 中断送信中はdialogの確定操作を無効化する。Serverから返ったcurrent jobが既にsucceededなら成功表示へ切り替え、cancelledと上書きしない。
- `succeeded`では作成されたcontent/version IDと主操作`結果を確認`、副操作`同じ内容からもう一度生成`を示す。FEAT-005連携が未提供の構成ではIDと副操作だけを示し、壊れた結果リンクを表示しない。
- `failed`と`cancelled`では`同じ内容で再実行`を示す。全terminalの再実行は既存jobを再開せず、kindに対応する開始画面を不変入力で初期化し、利用者のsubmit時に新しいidempotency keyを作る。
- succeededの`new_content`を再実行して成功した場合は別contentを作る。`revision`は元jobと同じcontent/source versionを固定した新jobを作り、新しい版を登録する。結果content/versionへ暗黙に修正元を変更しない。
- terminal jobに`生成を中断`を表示しない。

### 入力内容

受付時に正規化されたtopic、任意指示または修正指示、revision時のsource IDsを読取り専用で示す。未指定の任意指示は`指定なし`とする。入力を編集可能に見せない。

### 試行履歴

attempt番号の昇順によるsemantic listとする。各項目にstatus、開始・完了時刻、業務枠を消費したか、安全な結果分類と要約、完全取得時だけoutput byte数、利用可能時だけusageを示す。値がないusageやbyte数は`計測なし`とし、0と区別する。

`outcome_unknown`はHTTP契約の固定summary `外部処理の結果を確認できなかったため、この試行を使用済みとして扱いました。`と説明し、送信・課金を断定しない。外部停止試行と遅延結果破棄は該当attempt内の監査情報として時刻とstageだけを表示する。生provider/Nu error、HTML抜粋、Secret、内部endpoint、model実名は表示しない。

## 生成履歴

見出しの横に`新しく生成`を置き、その下に任意のcontent filter状態、一覧、ページ送りを配置する。filterはURLの`content_id`で表現し、画面内で任意UUIDを入力させない。filter中は対象content IDと`すべての生成を表示`を示す。

wide/mediumの各行、narrowの各cardにはtopic、job種別、phase、受付・更新時刻、試行`消費数 / 4`、安全なterminal要約、`詳細を表示`を含める。revisionではsource version IDも補助表示する。結果IDや指示全文は一覧へ出さない。

初回読込みは一覧skeleton、0件は`生成履歴はありません`と`新しく生成`、次ページ取得中は既存項目を保持してページ送りだけをbusyにする。opaque cursorの`次へ`だけを提供し、総件数や任意ページ番号を推測しない。通信・`generation_unavailable`による次ページ失敗では既存項目を消さず同じcursorの再試行を示す。Serverが`invalid_query`を返した場合はcursorを破棄して同じfilterの先頭pageを一度だけ自動再取得し、成功後に一覧を置換して`一覧を最初から更新しました`と通知する。再取得も失敗した場合は自動loopせず、既存項目と手動`最初から更新`を示す。

## phase表示契約

| display phase | 表示・操作 |
| --- | --- |
| `queued` | `受付済み`。中断可能。 |
| `generating` | `HTMLを生成しています`。結果不明deadline待ちも含むが送信済み・課金確定とは表示しない。中断可能。 |
| `validating` | `HTMLを確認しています`。Checker回復待ちを含む。中断可能。 |
| `retry_wait` | `再試行を待っています`。安全な失敗要約、試行数、次回予定を示す。中断可能。 |
| `saving` | `結果を保存しています`。版登録backoffとCOMMIT結果の再照合を含み、Serverが原子的な成功組を観測するまで成功とは表示しない。中断と成功の競合はServer結果へ従う。 |
| `attention_required` | `保存状態の確認が必要です`。安全な固定説明と手動`再読み込み`だけを示し、中断・結果確認・再実行を隠す。 |
| `succeeded` | `生成が完了しました`。結果操作を示す。 |
| `failed` | `生成できませんでした`。最終の安全な要約と手動再実行を示す。 |
| `cancelled` | `生成を中断しました`。手動再実行を示す。 |

通常active detailは`poll_after_ms`に従って再取得する。通常2秒、Server指定または背景tabでは最大10秒とし、再読込み・別tabでもURLのjob IDから復元する。`attention_required`は自動pollせず手動再読込みだけを使う。poll中に前回の内容をskeletonへ戻さない。phase変更、terminal到達、利用者操作の結果だけを控えめなlive regionで通知する。

## 画面状態とHTTPエラー

| 状態 | 画面挙動 |
| --- | --- |
| 初回読込み中 | ページ見出しを残して対象領域だけskeletonにする。 |
| `400 invalid_request` | field allowlistを該当fieldへ、global reasonをform全体へ表示する。入力を保持する。 |
| `404 not_found` | 対象なしの専用状態と履歴へ戻る操作を示す。入力画面へ自動転送しない。 |
| `409 idempotency_key_reused` | 応答不明requestの自動再送を止め、入力を保持して`もう一度開始`により新しいkeyで明示的にsubmitできるようにする。 |
| `409 generation_already_running` | 返された既存jobへの遷移を主操作にする。 |
| `409 generation_recovery_required` | 表示中detailを保持し、再取得して`attention_required`へ同期する。中断成功と推測しない。 |
| `503 generation_unavailable` | 認証状態とCSRF token、入力、表示中jobを維持し、本画面の通信再試行を案内する。 |
| `401` / `403` / `503 authentication_unavailable` | FEAT-001共通処理へ渡す。特にauthentication unavailableではCSRF tokenを破棄して再bootstrapする。 |

status codeだけで2種類の503を分類しない。

## 入力・idempotency

- topicは単一行、500 code point/2 KiB。任意指示と修正指示は複数行、各4,000 code point/16 KiB。
- Clientはcode point残数と上限を表示し、空白だけ、禁止制御文字、過大bodyを送らない。byte上限のServer拒否はfield errorとして扱う。
- submitごとに新しいUUID idempotency keyを生成し、応答不明時の再送では同じkeyを使う。利用者が入力を変更した後、または手動で新しい実行を選んだ場合だけ新しいkeyを使う。
- Serverが受理した正規化入力をjobの正本とする。受付後の別tabや開始画面の入力変更は実行中jobへ影響しない。
- 受付成功後はJSONの`ui_path`へ遷移する。HTTP `Location`はAPI resource URIであり画面routeに使わない。

## アクセシビリティとfocus

- label、説明、残数、validationをfieldへ関連付ける。必須状態を見た目だけで示さない。
- statusとattempt statusは文字と意味のあるlabelを持ち、色やspinnerだけで表現しない。
- 受付成功後の詳細画面への遷移とnot found表示ではページ見出しへfocusを移す。pollによるphase変更やterminal到達ではfocusを奪わず、live regionだけで通知する。
- cancel確認dialogは初期focus、focus containment、Escape、cancel後の起点復帰を備える。確定操作を破壊的操作として区別する。
- submit、cancel、再実行、詳細遷移、ページ送りをキーボードで完結できる。busy中は理由を支援技術へ伝える。
- 操作対象は隣接操作と誤認しない配置と可視状態を持ち、文字・control・focus indicationは背景から識別できるようにする。見出し順とlandmarkは画面の読上げ順に一致させる。NFR-007–008どおり、特定browser・端末の保証や数値による合否基準は追加しない。
