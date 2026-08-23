# FEAT-002 画面設計

## 画面と責務

管理同一originに「解説HTMLを生成」画面を提供する。初回生成を開始し、直後の最終結果または安全な失敗を確認する画面である。FEAT-003の版詳細から修正生成へ遷移する場合は、`source_version_id`を画面内部の文脈として受け取り、修正元版IDを編集可能な入力欄として露出しない。

候補HTMLをこの画面に埋込み・直接表示しない。FEAT-005が候補IDを使う隔離表示を提供した後だけ、「隔離表示で確認」の遷移を有効にできる。FEAT-002単独では、候補が保存済みであることと後続Featureの表示責務だけを示す。

| 到達元 | 初期文脈 | 退出先 |
| --- | --- | --- |
| 管理ナビゲーション | 初回生成 | 成功・失敗後の新規初回、ログイン。 |
| FEAT-003の合格済み版詳細 | 修正生成。source versionは内部文脈 | 成功・失敗後の新規修正または元版詳細。 |
| 記録済みrequestの再読込み | GETで最終結果または`running`を取得 | 成功・失敗後の新規初回、または中断記録から新規初回。 |

初回画面は`/admin/generate`、結果再表示画面は`/admin/generate/requests/{generation_request_id}`とする。POSTの201 resourceまたは422の`generation_request`から得たrequest IDをこの結果画面のpath parameterへ渡す。結果画面は初回表示・reloadのどちらでも、そのIDを`GET /admin/generation-requests/{id}`へ渡す。revisionのsource versionはFEAT-003から画面遷移時にのみ渡す内部文脈であり、URL、DOM、編集inputには置かない。

POST operationは201または422のいずれでもrequest IDを結果routeへ引き渡すだけで、POST応答本文から成功・失敗の結果を表示してはならない。結果routeの初期表示・reload・状態表示は、必ずGET operationが完了してから行う。したがってTask分割では、POST Taskが送信、201/422からのrequest ID抽出、route遷移までを所有し、GET Taskがmount/reload時のGET、GET成功後の`completed_succeeded`/`completed_failed`/`running`表示、GET失敗時の安全な案内を所有する。この統合契約は両Taskの受入れ基準と結合E2Eへ同じ文言で反映する必要がある。

## レイアウトと入力

画面は次の論理領域を上から順に持つ。固定pixel値を契約にせず、狭い画面では一列、十分な幅では操作群を横並びにできる。

| 領域 | 初回生成 | 修正生成 | 操作・内容 |
| --- | --- | --- | --- |
| 見出し | 「解説HTMLを生成」 | 「解説HTMLを修正生成」 | 現在の目的を明確にする。 |
| topic | 必須textareaまたはtext input | 表示しない | 自然言語の題材を入力する。 |
| 修正元 | 表示しない | 元の合格済み版を識別する非編集summary | source version IDそのものは通常表示しない。 |
| instructions | 任意textarea | 必須textarea | 表現、構成、修正内容を自然言語で入力する。 |
| 実行 | 「生成する」 | 「修正して生成する」 | 有効な入力時だけ送信する。 |
| 結果 | 共通 | 共通 | 試行結果と候補metadata、または安全な失敗を示す。 |

入力はlabelを持ち、topicとrevision instructionsには必須を文字とprogrammaticなrequired stateの両方で示す。説明文は「HTMLとして検証できた結果だけが候補として保存される」「生成完了時間は保証されない」を伝える。生成時に内容を自動分類・拒否するUIは設けない。

## 状態と遷移

```mermaid
stateDiagram-v2
  [*] --> session_loading
  session_loading --> sign_in_required: 未認証
  session_loading --> availability_loading: 初回または修正文脈
  availability_loading --> ready_initial: 初回文脈かつavailable
  availability_loading --> ready_revision: 修正文脈かつavailable
  availability_loading --> generation_unavailable: unavailableまたは安全な可否確認失敗
  session_loading --> succeeded: GETで成功済みrequest
  session_loading --> failed: GETで最終失敗request
  ready_initial --> submitting: 有効な初回送信
  ready_revision --> submitting: 有効な修正送信
  submitting --> result_loading: 201または422で結果画面へ遷移
  result_loading --> succeeded: GETでcompleted_succeeded
  result_loading --> failed: GETでcompleted_failed
  result_loading --> retrieved_running: GETでrunning記録
  submitting --> ready_initial: 初回の400 / 500
  submitting --> ready_revision: 修正の400 / 409 / 500
  submitting --> session_error: 401 / 403 / 503
  generation_unavailable --> availability_loading: 可否を再確認
  session_loading --> retrieved_running: GETでrunning記録
  failed --> ready_initial: 新規初回を選ぶ
  failed --> ready_revision: 修正文脈を維持して入力を直す
  succeeded --> ready_initial: 新規初回を開始
  retrieved_running --> ready_initial: 新規初回を開始
  retrieved_running --> ready_revision: 修正文脈へ戻る
  session_error --> session_loading: 再確認
```

| UI state | 表示 | 有効な操作 |
| --- | --- | --- |
| `session_loading` | 最小の読込表示 | 入力・送信は無効。 |
| `sign_in_required` | FEAT-001のログイン導線 | ログイン。 |
| `availability_loading` | 生成可否を確認する最小の読込表示 | 入力・送信は無効。`GET /admin/generation-availability`だけを呼ぶ。 |
| `ready_initial` / `ready_revision` | 入力フォーム | 入力、送信。 |
| `generation_unavailable` | 「現在、生成を開始できません。しばらくしてから再確認してください。」という安全な定型文 | 可否の再確認。認証状態・URL/code・credential・認証操作への導線を表示しない。 |
| `submitting` | 「生成中」および時間上限を保証しない説明 | 二重送信防止のため全入力・送信を無効。取消・同一要求の再開は提供しない。 |
| `result_loading` | 結果を確認する読込表示 | 入力・送信は無効。GET完了前にPOST応答本文を結果として表示しない。 |
| `succeeded` | GETで取得した候補保存済み、成功までの試行番号・失敗分類 | 新規初回。FEAT-005導入後だけ隔離表示。候補IDは画面に表示しない。 |
| `failed` | GETで取得したcodeに対応する安全な要約、記録された試行回数 | 入力修正または新規要求。 |
| `retrieved_running` | 前回の生成記録を完了確認できなかった安全な説明 | 新規要求。以前のrequestを再開しない。 |
| `session_error` | FEAT-001の安全な認証・接続エラー | 再確認またはログイン。 |

送信前のクライアント検証では、必須のtopicまたはrevision instructionsが空なら該当fieldへinline errorを表示し、最初の不正fieldへfocusする。初回・修正の入力フォームは、`GET /admin/generation-availability`が`available`を返した後だけ有効化する。可否確認は画面到達時と利用者による再確認時にだけ行い、生成request、attempt、外部interactionを作らない。broker到達不能・状態不明・応答形式不正は200 `unavailable`として`generation_unavailable`へ遷移する。一方、session store障害またはBackend自身が安全な応答を構成できない503は`session_error`として扱い、`unavailable`へ畳み込まない。`available`はPOST時のadmissionを予約・保証しないため、送信時は既存のfail-closed契約をそのまま適用する。422の`generation_failed`はrequest IDを使って結果routeへ遷移し、GETで最終失敗を表示する。結果画面から新規要求へ戻る場合だけ、以前の入力を再利用できる。ただし以前のrequestを再開する操作にはしない。Serverの400はfieldを特定しないform全体の安全なerror、409は修正元summary付近のerror、500はform全体の安全なerrorとして表示する。

## アクセシビリティと安全性

- loading・成功・失敗は`aria-live`で通知し、送信直後のfocusは進行状況へ、入力エラー時のfocusは最初の不正fieldへ移す。
- `generation_unavailable`の定型文と再確認結果も`aria-live`で通知し、再確認後に入力が有効になった場合は見出しへfocusを戻す。生成画面には認証画面へのリンク、認証詳細、reason分類を置かない。認証画面自体は許可メールにより認可された管理者が別の導線から利用する。
- textarea、送信、再試行はキーボードだけで操作でき、可視focusを持つ。色だけで成功・失敗を区別しない。
- 応答にない候補HTML、Codex応答、資格情報、Codex内部識別子をDOM・console・URL・analyticsに入れない。candidate IDは画面表示せず、後続の隔離表示遷移にだけ内部的に使う。
- 隔離表示導線は管理画面内iframeを作らず、FEAT-005が定義する別originへの通常遷移だけを使う。

## 管理者Codex subscription認証画面

通常の生成画面とは別に、許可メールにより認可されたすべての管理者が利用できる認証画面を設ける。状態読取りは有効な管理sessionだけを要求し、Origin/CSRFを要求しない。開始・取消などの状態変更でだけ、許可メール外・Origin/CSRF不正を安全な403として拒否する。未認証は401とし、いずれの拒否でも状態変更操作をbrokerへ到達させない。画面状態、URL/codeの一時表示、focus/live region、reload後の扱い、HTTP対応は[管理者Codex認証](admin-codex-authentication.md)を正本とする。

この画面はcredential・OAuth authorization code・tokenを表示、保存、中継しない。短命なverification URLとdevice user codeは開始201応答でだけ表示し、画面更新、reload、取消、完了、期限切れ時に消去する。認証方式の実現可能性は実機確認済みであり、短命値の非露出と状態遷移は実装受入で検証する。

## HTTP対応と画面検証

| 操作 | HTTP | 期待する画面結果 |
| --- | --- | --- |
| 初回送信 | POST initial | 201/422からrequest IDだけを用いて結果routeへ遷移する。400/500はフォームに留まる。 |
| 修正送信 | POST revision | 201/422からrequest IDだけを用いて結果routeへ遷移する。409は修正元利用不可としてフォームに留まる。 |
| 初回・修正画面の到達と再確認 | GET generation availability | `available`なら入力を有効化する。broker障害を含む200 `unavailable`なら入力を無効のままにし、認証詳細を含まない定型文と再確認だけを表示する。503はFEAT-001の`session_error`として扱う。 |
| 結果routeの初期表示・再読込み | GET request | GET完了後に記録済み成功・最終失敗・`running`を表示する。 |
| 未認証・session障害 | FEAT-001共通結果 | ログインまたは安全なsession error。 |
| 状態変更時のCSRF/Origin不正 | FEAT-001共通結果 | token再取得後の再試行または安全なerror。 |

UI component testで必須・任意入力、可否確認中/`available`/broker障害を含む200 `unavailable`/503 `session_error`、生成画面のDOMに認証詳細・認証画面導線がないこと、busy状態、201/422から結果routeへ遷移してGET完了後に表示すること、各error、`running`記録、候補本文非表示、focus/live regionを確認する。E2Eでは許可メールによる認可を通過した有効管理sessionの可否確認がOrigin/CSRFを要求せず生成request/attempt/外部interactionを作らないこと、未認証・許可メール外の読取りと、状態変更時のOrigin/CSRF不正がbrokerへ到達しないこと、broker障害時の200 `unavailable`、session障害時の503 `session_error`、初回成功、422後の結果route表示と新規要求、修正生成、結果route reloadを確認する。隔離表示はFEAT-005との共同E2Eで確認する。
