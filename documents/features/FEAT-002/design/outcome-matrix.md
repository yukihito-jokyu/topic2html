# FEAT-002 結果分類matrix

この表をattempt終端、業務試行消費、job遷移、candidate処分、安定codeの正本とする。安全な要約はcodeごとの固定文言とし、生provider error、生Nu message、HTML抜粋、内部endpointを含めない。

| 観測結果 | attempt | 業務枠 | job / candidate | 安定code・再試行情報 |
| --- | --- | --- | --- | --- |
| Nu合格後の版登録成功 | `succeeded` | `true`、`attempts_consumed + 1` | `succeeded`、candidate削除 | attempt `html_registered`。terminal errorなし。 |
| revision sourceの消失・所属不一致・修正利用不可 | `failed` | `false`、加算なし | `failed`、candidateなし | attempt/job `source_version_unavailable`。LLM呼出しなし、再試行なし。 |
| revision source一時read障害、1–4回目 | `running` | `false`、加算なし | `generating`、candidateなし。同じattempt/source IDで5/15/45/135秒後に回復 | 回復分類`source_read_unavailable`。attempt resultは未確定、LLM呼出しなし。 |
| revision source一時read障害、5回目 | `failed` | `false`、加算なし | `failed`、candidateなし | attempt/job `source_read_unavailable`。LLM呼出しなし。 |
| 外部serviceのHTTP 401/403 | `failed` | `false`、加算なし | `failed`、candidateなし | `llm_client_auth_failed`。再試行なし。 |
| 外部serviceのHTTP 400/404/422 | `failed` | `false`、加算なし | `failed`、candidateなし | `llm_request_rejected`。再試行なし。 |
| 429 | `failed` | `true`、`+1` | 残枠あり`generation_retry_wait`、なし`failed`。candidateなし | `llm_rate_limited`。HTML retry hintなし。有効なRetry-Afterを時刻へ反映。 |
| 500–503・接続/TLS不能 | `failed` | `true`、`+1` | 残枠に応じretry/failed。candidateなし | `llm_service_unavailable`。HTML retry hintなし。 |
| total/idle timeout・stream途中切断 | `failed` | `true`、`+1` | 残枠に応じretry/failed。candidateなし | `llm_timeout`または`llm_stream_incomplete`。HTML retry hintなし。 |
| 空・不正response・未知failure | `failed` | `true`、`+1` | 残枠に応じretry/failed。candidateなし | `llm_invalid_response`または`llm_unknown_failure`。HTML retry hintなし。 |
| 1 MiB超過 | `failed` | `true`、`+1` | 残枠に応じretry/failed。切詰め本文を保存しない | `html_too_large`。同名retry hintと固定template version。 |
| call-start後に結果を確定できない | `outcome_unknown` | `true`、`+1` | deadline後、残枠に応じretry/failed。candidateなし | `llm_outcome_unknown`。HTML retry hintなし。送信・課金を断定しない。 |
| UTF-8、NUL、doctype/envelope、title/body、文書外textの固有検査不合格 | `failed` | `true`、`+1` | 残枠に応じretry/failed。candidateを作らない | `html_invalid_encoding`、`html_forbidden_character`、`html_document_incomplete`、`html_required_content_missing`のいずれか。同じ分類の固定retry hint。 |
| Nu error-level violation | `failed` | `true`、`+1` | 残枠に応じretry/failed。candidate削除 | `html_conformance_failed`。同名retry hintと固定template version。 |
| Checker検証不能またはsidecar `busy`、1–4回目 | `running` | `false`、加算なし | `validation_retry_wait`、candidate保持 | attempt resultは未確定。`checker_failures + 1`、次時刻だけを設定。 |
| Checker検証不能またはsidecar `busy`、5回目 | `failed` | `false`、加算なし | `failed`、candidate削除 | `checker_unavailable`。LLM再生成なし。 |
| 版登録の一時DB障害 | `running` | `false`、加算なし | `registering_version`、candidate保持、lease解放、5/15/60/300秒後（以後300秒上限） | result未確定。同じjob IDで登録だけを無期限回復。5回連続または30分でalertし、成功/cancel/永続不変条件違反まで停止しない。 |
| 版登録COMMIT結果不明 | DB観測に従い`running`または`succeeded` | DB観測に従い加算なしまたは成功の`+1` | 状態を推測更新せずlease期限後にjob/candidate/job ID登録結果を照合 | commit済み組は既存successを採用、rollback組は通常登録回復、照会不能は再照合、不整合組は永続隔離・alert。自動再送・claim・中断なし。operator recoveryの整合条件が成立した場合だけsuccess、登録再開、または未登録証明済みfailedへ移す。 |
| source所属不一致等の版登録不変条件違反 | `failed` | `true`、`+1` | `failed`、candidate削除 | `version_registration_invalid`。LLM再生成なし。 |
| attempt開始前の管理中断 | attemptなし | 加算なし | `cancelled`、candidateなし | job `generation_cancelled`。 |
| active attempt中の管理中断 | `cancelled` | `false`、加算なし | `cancelled`、candidate削除 | `generation_cancelled`。外部停止試行と遅延結果破棄を監査fieldへ追記。 |

`html_too_large`、`html_invalid_encoding`、`html_forbidden_character`、`html_document_incomplete`、`html_required_content_missing`、`html_conformance_failed`の6分類だけが`retry_hint_code/retry_template_version`を次のattemptへ渡す。provider障害、結果不明、Checker障害、版登録障害、中断は管理者入力やprovider promptを変更しない。4業務枠を消費して終了する場合、jobのterminal codeは最後の消費済みattempt code、summaryはそのcodeの最終失敗用固定文言とする。
