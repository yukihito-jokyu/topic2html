# FEAT-002 管理HTTP契約

## 共通

全operationは信頼済みアプリoriginの`/admin`配下に限定する。GETはFEAT-001 read guard、POSTはmutation guard（session、trusted Origin、`X-CSRF-Token`）を必須とする。全応答は`Cache-Control: no-store`、JSONは`application/json; charset=utf-8`。CORSでcredential付きcross-originを許可しない。

request bodyは64 KiBまで。bodyを持つrequestの`Content-Type`は`application/json`とし、未知field、重複JSON key、不正UUID、不正UTF-8、末尾の別JSON値を拒否する。日時はUTCのRFC 3339、IDは小文字・hyphen付きのUUID文字列、整数はJSON numberで返す。生成HTML本文、完成済みprovider request、生error、生Nu messageは返さない。

requestの任意fieldは省略またはJSON stringだけを許可し、`null`は型違反とする。responseは型ごとに後述する全fieldを常に返し、値がまだないfieldだけを明示的な`null`にする。list itemはdetailのfieldを任意に省略したものではなく、独立した固定型である。responseへ将来fieldを追加する場合、Clientは未知fieldを無視する。field削除、型変更、enumの意味変更は新しい公開契約としてDecisionを要する。

## Error representation

FEAT-002が所有する基本errorは次の型とする。

```json
{"error":{"code":"not_found","summary":"対象が見つかりません。"}}
```

`summary`はcodeごとの固定された安全な管理者向け文言で、内部接続先、model名、Secret、SQL、HTML抜粋を含めない。guard由来の`401 unauthenticated`、`403 forbidden`、`503 authentication_unavailable`はFEAT-001正本の`{"error":{"code":"..."}}`をそのまま返し、本Featureがsummaryやfieldを追加しない。

`invalid_request`だけは次の固定型を使う。

```json
{
  "error": {
    "code": "invalid_request",
    "summary": "入力を確認してください。",
    "reason": null,
    "fields": [
      {"field": "topic", "reason": "required"}
    ]
  }
}
```

- `field`は`topic`、`presentation_instruction`、`correction_instruction`、`idempotency_key`だけを許可する。
- field `reason`は`required`、`invalid_type`、`must_be_uuid`、`must_be_single_line`、`too_many_code_points`、`too_many_bytes`、`forbidden_control_character`だけを許可する。
- body/path/query全体の違反では`fields`を空配列にし、error直下の`reason`を`body_too_large`、`invalid_content_type`、`invalid_utf8`、`malformed_json`、`unknown_field`、`duplicate_field`、`trailing_json`、`invalid_path_parameter`、`invalid_query`のいずれかにする。
- field違反だけならerror直下の`reason`は`null`とする。global違反を検出したrequestではfield検証を行わない。
- field値、未知field名、生parse errorを返さない。`fields`は上記field順、次にreasonの上記順で整列し、重複を除く。

FEAT-002 HTTP errorの固定summaryは次のとおりとする。

| code | `summary` |
| --- | --- |
| `invalid_request` | 入力を確認してください。 |
| `idempotency_key_reused` | 同じ再送キーを異なる入力には使用できません。 |
| `generation_already_running` | このコンテンツの生成は既に進行中です。 |
| `generation_recovery_required` | 保存状態の復旧が必要なため、この操作は実行できません。 |
| `not_found` | 対象が見つかりません。 |
| `generation_unavailable` | 生成情報を現在利用できません。時間を置いて再試行してください。 |

`generation_already_running`は既存jobへの安全な導線を持つ専用型とする。

```json
{
  "error": {
    "code": "generation_already_running",
    "summary": "このコンテンツの生成は既に進行中です。",
    "generation_id": "uuid",
    "ui_path": "/admin/generations/uuid"
  }
}
```

この応答は`Location: /admin/api/generations/{generation_id}`も返す。`idempotency_key_reused`、`generation_recovery_required`、`not_found`、`generation_unavailable`は基本error型だけを使う。

## JSON types

### `GenerationJobListItem`

| field | JSON型 | 契約 |
| --- | --- | --- |
| `id` | string | job UUID。 |
| `ui_path` | string | `/admin/generations/{id}`。 |
| `kind` | string enum | `new_content` / `revision`。 |
| `status` | string enum | [状態・永続化契約](state-and-persistence.md)のjob status。 |
| `display_phase` | string enum | `queued` / `generating` / `validating` / `retry_wait` / `saving` / `attention_required` / `succeeded` / `failed` / `cancelled`。 |
| `recovery_state` | string enum | `normal` / `operator_attention_required`。永続`integrity_state`の安全な表現。 |
| `topic` | string | 受付時の正規化済みtopic。 |
| `content_id` | string / null | revision対象。new content受付中または初回失敗ではnull。 |
| `source_version_id` | string / null | revisionの固定source。new contentではnull。 |
| `attempts_started` | integer | 0–4。 |
| `attempts_consumed` | integer | 0–4。 |
| `max_attempts` | integer | 常に4。 |
| `terminal_error` | `SafeError` / null | failed/cancelledだけ非null。 |
| `created_at` | string | 受付時刻。 |
| `updated_at` | string | 最終更新時刻。 |
| `completed_at` | string / null | terminal確定時刻。 |

`SafeError`は`code`と`summary`の2 string fieldだけを持つ。code集合とjobへの割当ては[結果分類matrix](outcome-matrix.md)、固定文言は後述の安全なsummary catalogを正本とする。

### `GenerationJobDetail`

`GenerationJobListItem`の全fieldに次を加えた固定型とする。

| field | JSON型 | 契約 |
| --- | --- | --- |
| `presentation_instruction` | string / null | new contentの正規化済み任意指示。revisionではnull。 |
| `correction_instruction` | string / null | revisionの正規化済み修正指示。new contentではnull。 |
| `next_action_at` | string / null | retry/deadline待ちの次時刻。それ以外はnull。 |
| `result_content_id` | string / null | succeededだけ非null。 |
| `result_version_id` | string / null | succeededだけ非null。 |
| `poll_after_ms` | integer / null | 通常activeでは2,000–10,000、terminalまたは`operator_attention_required`ではnull。 |
| `attempts` | `GenerationAttempt[]` | attempt番号の昇順。未開始なら空配列。 |

### `GenerationAttempt`

| field | JSON型 | 契約 |
| --- | --- | --- |
| `attempt_no` | integer | job内で1–4、再利用しない。 |
| `status` | string enum | `running` / `succeeded` / `failed` / `outcome_unknown` / `cancelled`。 |
| `consumes_business_attempt` | boolean | 業務枠を消費済みとして確定したか。runningとcancelledはfalse。 |
| `source_read_failures` | integer | revision source payloadの一時読取り失敗回数、0–5。new contentは0。 |
| `result` | `SafeResult` / null | runningではnull。それ以外は結果分類matrixのcodeと固定summary。 |
| `output_bytes` | integer / null | 完全取得できた場合だけ0–1,048,576。上限中断や未取得はnull。 |
| `usage` | `GenerationUsage` / null | providerから1項目以上の安全なusageを得た場合だけ非null。請求の正本ではない。 |
| `external_stop_attempted_at` | string / null | 管理中断後に外部停止を試みた時刻。停止完了を意味しない。 |
| `late_result_discarded_at` | string / null | terminal後の結果を不採用にした時刻。 |
| `late_result_stage` | string / null | 前fieldが非nullのとき`llm` / `checker` / `version_registration`。 |
| `started_at` | string | attempt開始時刻。 |
| `completed_at` | string / null | attempt終端時刻。runningではnull。 |

`SafeResult`は`code`と`summary`の2 string fieldだけを持ち、attemptへのcode割当ては[結果分類matrix](outcome-matrix.md)を正本とする。成功時も`{"code":"html_registered","summary":"HTMLを確認し、版として保存しました。"}`を返す。

`GenerationUsage`は`input_tokens`、`output_tokens`、`total_tokens`の3 fieldを持ち、各値は0以上のintegerまたはnullとする。3 fieldすべてnullのobjectは返さず`usage: null`にする。不明値を0へ置換しない。

### 安全なsummary catalog

同じcodeでも、継続する可能性があるattemptの説明とterminal jobの説明を分ける。`—`はそのcodeがjob terminal errorにならないことを表す。文言へprovider名、model名、endpoint、原文を補足しない。

| code | attempt `summary` | terminal `summary` |
| --- | --- | --- |
| `html_registered` | HTMLを確認し、版として保存しました。 | — |
| `source_version_unavailable` | 修正元の版を利用できませんでした。 | 同左 |
| `source_read_unavailable` | 修正元の情報を取得できませんでした。 | 修正元の情報を取得できない状態が続いたため生成を開始できませんでした。時間を置いて再実行してください。 |
| `llm_client_auth_failed` | 生成サービスへ接続できません。接続設定を確認してください。 | 同左 |
| `llm_request_rejected` | 生成サービスが要求を受理できませんでした。接続設定を確認してください。 | 同左 |
| `llm_rate_limited` | 生成先が混雑していたため、この試行を完了できませんでした。 | 混雑が続いたため生成できませんでした。時間を置いて再実行してください。 |
| `llm_service_unavailable` | 生成サービスを利用できなかったため、この試行を完了できませんでした。 | 生成サービスを利用できない状態が続いたため生成できませんでした。 |
| `llm_timeout` | 生成が時間内に完了しませんでした。 | 時間内に完了しない状態が続いたため生成できませんでした。 |
| `llm_stream_incomplete` | 生成結果を最後まで取得できませんでした。 | 生成結果を最後まで取得できない状態が続いたため生成できませんでした。 |
| `llm_invalid_response` | 生成結果を処理できませんでした。 | 処理できない生成結果が続いたため生成できませんでした。 |
| `llm_unknown_failure` | 生成中に確認できない問題が発生しました。 | 生成中の問題が続いたため生成できませんでした。 |
| `html_too_large` | 生成結果が保存可能な大きさを超えました。 | 大きすぎる生成結果が続いたため生成できませんでした。 |
| `llm_outcome_unknown` | 外部処理の結果を確認できなかったため、この試行を使用済みとして扱いました。 | 外部処理の結果を確認できない状態が続いたため生成を終了しました。 |
| `html_invalid_encoding` | 生成結果の文字形式を処理できませんでした。 | 処理できない文字形式が続いたため生成できませんでした。 |
| `html_forbidden_character` | 生成結果に保存できない文字が含まれていました。 | 保存できない文字を含む結果が続いたため生成できませんでした。 |
| `html_document_incomplete` | 生成結果が完全なHTML文書ではありませんでした。 | 完全でないHTML文書が続いたため生成できませんでした。 |
| `html_required_content_missing` | 生成結果に必要な内容がありませんでした。 | 必要な内容のない生成結果が続いたため生成できませんでした。 |
| `html_conformance_failed` | 生成結果がHTMLの形式確認に合格しませんでした。 | HTMLの形式確認に合格しない状態が続いたため生成できませんでした。 |
| `checker_unavailable` | HTMLの形式確認を完了できませんでした。 | 同左 |
| `version_registration_invalid` | 生成結果を版として保存できませんでした。 | 同左 |
| `generation_cancelled` | 管理者の操作により生成を中断しました。 | 同左 |

### 表示phase mapping

| internal `status` | `display_phase` |
| --- | --- |
| `queued` | `queued` |
| `generating`かつ`external_call_started_at`がnull、`source_read_failures`が1–4、`next_action_at`あり | `retry_wait` |
| その他の`generating`、`awaiting_external_deadline` | `generating` |
| `validating`、`validation_retry_wait` | `validating` |
| `generation_retry_wait` | `retry_wait` |
| `integrity_state=quarantined` | `attention_required` |
| `registering_version`かつ`integrity_state=normal` | `saving` |
| `succeeded`、`failed`、`cancelled` | 同名 |

通常active jobの`poll_after_ms`は通常2,000、retry/deadline待ちは`next_action_at`までの時間を考慮して2,000–10,000、terminalと隔離jobはnullとする。隔離jobは`status=registering_version`を維持しても通常active操作の対象ではない。

### Detail例

```json
{
  "id": "4f82cd22-97bb-4ee1-bc7d-d7612908ced3",
  "ui_path": "/admin/generations/4f82cd22-97bb-4ee1-bc7d-d7612908ced3",
  "kind": "new_content",
  "status": "generating",
  "display_phase": "generating",
  "recovery_state": "normal",
  "topic": "例示トピック",
  "content_id": null,
  "source_version_id": null,
  "attempts_started": 1,
  "attempts_consumed": 0,
  "max_attempts": 4,
  "terminal_error": null,
  "created_at": "2026-08-26T00:00:00Z",
  "updated_at": "2026-08-26T00:00:01Z",
  "completed_at": null,
  "presentation_instruction": null,
  "correction_instruction": null,
  "next_action_at": null,
  "result_content_id": null,
  "result_version_id": null,
  "poll_after_ms": 2000,
  "attempts": [
    {
      "attempt_no": 1,
      "status": "running",
      "consumes_business_attempt": false,
      "source_read_failures": 0,
      "result": null,
      "output_bytes": null,
      "usage": null,
      "external_stop_attempted_at": null,
      "late_result_discarded_at": null,
      "late_result_stage": null,
      "started_at": "2026-08-26T00:00:01Z",
      "completed_at": null
    }
  ]
}
```

## Operations

### 初回生成受付

`POST /admin/api/generations`

- header: `Idempotency-Key: {UUID}`。
- body: `{"topic":"..."}`または`{"topic":"...","presentation_instruction":"..."}`。topicは必須。任意指示は省略可能だがnullは不可。
- success: 新規は`202`、同key・同じ正規化入力の再送は`200`。どちらも`GenerationJobDetail`と`Location: /admin/api/generations/{id}`を返す。
- replayは同じjobのcurrent representationを返すため、最初の`202`とbyte一致を保証しない。

### 修正元metadata取得

`GET /admin/api/contents/{content_id}/versions/{version_id}/generation-source`

- success: `200 {"content_id":"uuid","version_id":"uuid","topic":"..."}`。3 fieldを常に返す。
- content/versionがない、所属しない、修正生成に利用できない場合は情報を区別せず`404 not_found`。
- HTML、公開状態、指示、他versionは返さない。direct routeから修正formを復元するためのFEAT-002 read modelである。

### 修正生成受付

`POST /admin/api/contents/{content_id}/versions/{version_id}/generations`

- header: `Idempotency-Key: {UUID}`。
- body: `{"correction_instruction":"..."}`。fieldは必須stringで、nullは不可。
- success: 初回生成受付と同じ`202` / replay `200`、`GenerationJobDetail`、Location。
- 同contentに別のnon-terminal jobがある場合は`409 generation_already_running`。

### job detail

`GET /admin/api/generations/{id}`

- success: `200 GenerationJobDetail`。
- path UUIDが形式不正なら`400 invalid_request`のglobal `invalid_path_parameter`、存在しなければ`404 not_found`。

### job list

`GET /admin/api/generations?limit=20&cursor=...&content_id=...`

- `limit`は省略時20、1–100の十進整数。`cursor`はServer発行のopaque string。`content_id`は任意UUID filter。
- success: `200 {"items":[GenerationJobListItem],"next_cursor":null}`。`next_cursor`は次項目がある場合だけstring、それ以外はnull。
- 並び順は`created_at DESC, id DESC`。最初のrequestでsnapshot境界をcursorへ固定し、後続pageへ新着jobを混入させない。
- cursorに契約上の有効期限を設けず、同じfilterなら再送と後日の続きを受理する。cursorはlimit以外のfilter条件と結び付ける。cursor発行時と異なる`content_id`、改変または解釈不能なcursor、未知query、重複queryは`400 invalid_request`のglobal `invalid_query`。

### 中断

`POST /admin/api/generations/{id}/cancel`

- bodyは無し、または空object`{}`だけを許可する。他のJSON値やfieldは`400 invalid_request`。
- success: `integrity_state=normal`では常に`200 GenerationJobDetail`。既にterminalでもcurrent jobを返す冪等operationで、succeededをcancelledへ変更しない。
- 隔離中: `409 generation_recovery_required`。current jobを変更せず、利用者はdetail GETで`attention_required`を確認する。operator recoveryは管理HTTPへ公開しない。

## UI routeとの分離

管理UI routeは新規生成`/admin/generate`、生成履歴`/admin/generations`、job詳細`/admin/generations/{id}`、修正生成`/admin/contents/{content_id}/versions/{version_id}/revise`とする。`/admin/api/*`はJSONだけを返してSPA fallbackしない。それ以外の上記管理UI routeを直接GETまたは再読込みした場合は管理SPA entryを返し、起動後に対応APIをfetchする。

Frontendは開始成功後に`GenerationJobDetail.ui_path`へ画面遷移する。HTTP `Location`はJSON resource URIでありUI routeとして使わない。

## Status / error mapping

| 条件 | HTTP / body |
| --- | --- |
| 未認証 | `401`、FEAT-001 `unauthenticated`。 |
| Origin/CSRF不正 | `403`、FEAT-001 `forbidden`。 |
| JSON/入力上限・正規化違反 | `400 invalid_request`。 |
| 同じidempotency keyを異なる入力に再利用 | `409 idempotency_key_reused`。 |
| revision対象contentに別のactive job | `409 generation_already_running`、専用error型とLocation。 |
| 隔離jobの中断 | `409 generation_recovery_required`。candidate、version、job/attemptは不変。 |
| job/content/versionなし、所属不一致、利用不可 | `404 not_found`。 |
| 読取り、または共通mutation callback内の業務SQLを安全に完了できない | `503 generation_unavailable`、基本error型。可能なら整数秒の`Retry-After`。mutationではidle/業務更新をrollbackする。 |
| 共通mutation executorのtransaction begin、session/idle条件更新、commitが失敗 | FEAT-001正本の`503 authentication_unavailable`。Feature結果より優先し、tokenを破棄してbootstrapする。 |

非同期処理のLLM、HTML、Checker、登録失敗は開始POSTのHTTP失敗へ戻さず、job/attemptの永続状態としてdetailへ反映する。

FEAT-001共通guardの`503 authentication_unavailable`と本Featureの`503 generation_unavailable`はstatusとerror codeの組で区別する。前者だけが共通認証状態をfail closedへ移し、後者はCSRF tokenを保持して本Featureの通信再試行へ渡す。commit結果不明を`generation_unavailable`へ下げない。
