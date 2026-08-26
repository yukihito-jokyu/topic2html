# Workflow Contract

## 基本原則

- 利用者は自然言語で要求・承認・指摘を行い、workflow YAML、digest、state enumを手書きしない。
- LLMは意味、代替案、設計、反証、実装を担当する。
- ScriptはID、参照、DAG、依存閉包、event identity、digest、receipt、derived stateを担当する。
- stateを直接編集しない。成果物、外部event、append-only receipt、repository観測から復元する。
- 同じ事実を複数のcanonical成果物へ書かない。別資料はIDとlinkで接続する。

## Artifact classes

- canonical: 人またはOwner Skillが意味を更新する唯一の正本。
- derived view: canonicalから再生成できる索引・互換出力。
- event: 実行主体、outcome、assertion digestをhost/orchestratorが記録する外部入力。
- receipt: eventを対象成果物のdigestと参照元eventのdigestへ束縛するappend-only証拠。
- cache: 削除・再生成可能。破損は`repairable`であり意味工程をやり直さない。

## Receipt lifecycle

```text
external event
→ prepare-receipt --event-id
→ bind-receipt --event-id
→ seal-receipt --event-id
→ .ai/workflow/receipts/{feature_id}/{kind}/{event_id}.json
```

prepare/bindは同receipt rootの`.staging`だけを更新する。fixtureは独立rootの`receipts/`へmapする。final receiptはexclusive finalize後に変更禁止。再review・再承認・再実装には新event ID、単調増加sequence、直前eventへの`supersedes`が必要。

`feature-design`と`implementation`は観測eventであり、自身のreceiptを作らない。直後のprovenance receipt、またはverification/conformance receiptが参照元eventのdigestを保持して改変を検出する。

## Outcome routing

- `pass` / `approved` / `not_required`: 次工程候補。
- `failed` / `changes_requested`: findingのOwnerへ戻す。
- `decision_required`: 前提説明を添えて人間へ判断依頼。
- `rejected`: 設計へ戻すかworkflowを終了。
- `superseded`: 後継eventを選ぶ。
- `missing` / `stale` / `unknown`: 成功扱いしない。

## Planning / Implementation boundary

Planning TaskはTask ID、論理責務、Acceptance、依存だけを持つ。人間向け本文とAI管理のtyped Task manifestを分け、Scriptは自由記述Markdownを解析しない。file path、symbol、framework API、将来のimplementation event IDを埋め込まない。Implementation eventがTask ID、base/head、changed paths、implementation identityを所有する。

## Trust boundary

approval/review receiptの目的は、「利用者またはreviewerが確定した結果」と「その時点の成果物」を結び、後のAI誤操作や古い結果の再利用を検出することである。

hostが会話やreview結果に署名するAPIをproject scriptから使えない場合、上記の誤操作検出はできるが、project外の攻撃者による改ざんが不可能とは証明できない。この制限を補うために、利用者へYAML編集を求めない。host側の署名済みevent storeが将来提供された場合は、event adapterを差し替える。
