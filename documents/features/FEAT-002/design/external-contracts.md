# FEAT-002 外部adapter契約

## 外部LiteLLM service port

Go usecaseが要求する入力は、model alias、system/user message、`max_tokens`、stream可否、deadline、相関IDだけである。repository adapterはOpenAI互換Chat Completionsへ次を送る。

- route: `POST /v1/chat/completions`
- model: `topic2html-glm`
- `stream: true`
- `max_tokens: 64000`
- `thinking`、tools、tool choice、response formatを送らない
- service発行client credentialで認証する
- 相関用call IDは冪等性・結果照会を保証しない

streamはtext contentだけを順に連結し、1 MiBを超えた時点でcontextをcancelする。完了marker前の切断、空content、JSON/SSE不正は安定した失敗にする。JSONとして有効でもtext contentにNULがあれば、candidate保存前のGo検査で`html_forbidden_character`にする。usageは得られた場合だけmetadataへ保存し、欠落をHTML失敗にしない。

### Prompt contract

- system templateは、単一の完全HTML5文書、doctype/html/head/title/body、文書外textなし、1 MiB以内、Nu error-level違反なしを要求する。template versionをjobへ固定する。
- 初回user messageはtopicと任意の表現・重点指示だけを含む。
- revisionはtopic、固定source HTML、修正指示を含む。管理者情報、内部ID、試行履歴、公開状態を含めない。
- 形式失敗後はDEC-FEAT-016の安定codeから固定retry templateを追加する。生HTML・Nu message・provider errorを含めない。
- 完成済みmessage/request本文は永続化・通常ログへ出さない。

### Error wireとmapping

adapterはHTTP status、SSE/JSONの構造、client側timeoutだけで分類し、`error.message`やprovider名を解析しない。非2xx bodyはOpenAI互換の`{"error":{"type":string,"code":string|null,"message":string}}`として構造検査だけを行うが、`type`、`code`、`message`は分類・公開・保存・logに使わない。bodyが不正でもHTTP statusによる分類を優先する。

| Adapter観測 | code | 業務試行 |
| --- | --- | --- |
| HTTP 401 / 403 | `llm_client_auth_failed` | failed attemptを記録するが消費せず、job terminal |
| HTTP 400 / 404 / 422 | `llm_request_rejected` | failed attemptを記録するが消費せず、job terminal |
| HTTP 429 | `llm_rate_limited` | 消費する。有効な`Retry-After`だけを次時刻へ反映 |
| HTTP 408 / 504、client total/idle deadline | `llm_timeout` | 消費する |
| HTTP 500–503、接続・TLS失敗 | `llm_service_unavailable` | 消費する |
| 2xx後の完了marker前切断 | `llm_stream_incomplete` | 消費する |
| 2xxの空content、不正JSON/SSE、text以外 | `llm_invalid_response` | 消費する |
| 2xx contentの1 MiB超過 | `html_too_large` | 消費する |
| 上記以外のHTTP status・client failure | `llm_unknown_failure` | 消費してfail closed |

failure injectionでは各status、malformed error body、2xx malformed SSE、途中切断、timeout、TLS/connection failureを個別に与え、bodyの任意messageを変えても安定codeが変わらないことをoracleとする。生status本文・header・provider型をusecaseへ返さない。Goから同一業務試行を再送せず、requestにprovider retry制御値を含めない。LiteLLM service自体のruntime、model/provider route、provider credential、内部retry、費用制御は外部責務であり、FEAT-002の実装Taskや合否条件にしない。

## Nu validator port

Go repository adapterは`/run/topic2html/nu.sock`のUnix domain socketへ接続し、loopbackだけを持つnetwork-none隔離namespaceのvalidator sidecarへ検証を依頼する。Go processはJava child、container runtime、Nu JSONを直接扱わない。

### UDS wire v1

- socket directoryは専用UID/GIDだけが探索できる`0750`、socketは`0660`。sidecarはLinux peer credentialを確認し、構成済みBackend UID/GID以外を拒否する。
- 一接続一要求とする。request headerは26 byte固定で、offset 0–3がASCII magic `T2NV`、4がunsigned 8 bit version `0x01`、5がunsigned 8 bit operation（`0x01 validate` / `0x02 health`）、6–21がRFC 4122 UUIDのnetwork byte order 16 byte request ID、22–25がbig-endian unsigned 32 bit payload長、26以後がpayloadである。
- `validate` payloadは1–1,048,576 byteのUTF-8 HTML。NUL/size/固有構造はGoで検査済みだが、sidecarもframe長を独立検査する。`health`はpayload 0 byte。
- clientはpayload送信後にwrite側をcloseする。sidecarは宣言長の後を1 byte読んでEOFを確認し、trailing byteを拒否する。request IDは全0を拒否する。
- responseは26 byte固定で、offset 0–3がASCII magic `T2NR`、4がversion `0x01`、5がunsigned 8 bit status（`0x00 valid` / `0x01 invalid` / `0x02 unavailable` / `0x03 busy` / `0x04 healthy` / `0x05 protocol_error`）、6–21が同じrequest ID、22–25がbig-endian unsigned 32 bit duration msである。payloadとtrailing byteを持たず、送信後にsidecarが接続をcloseする。
- `health`成功は`healthy`だけを返す。`validate`は`valid/invalid/unavailable/busy`だけを返す。header 26 byteとrequest IDまで安全に読めた未知version/operationは`protocol_error`を返し、それ以前のmagic不一致、短いheader、peer不一致、長さ不一致、過大frame、trailing byteではresponseなしでcloseする。いずれもchildを起動しない。
- unsigned値はnetwork byte order、文字列はmagic以外に使わない。Go/sidecarはこのbyte列のgolden fixtureを共有し、Java `writeUTF/readUTF`等のruntime固有framingを使用しない。HTML、Nu message、stderr、生errorを返さず、通常ログへframe/payloadを出さない。
- client deadlineは接続から5.5秒。切断またはdeadline時はsidecarが対応childをkill/waitする。最大2要求を実行し、超過は`busy`として同じcandidateのChecker再検証へ写像する。

### Sidecar child

sidecarは起動時にNu 26.8.23、固定JAR SHA-256 `5d9cca4d2067a0124f1c8ba73c37c03952f87ebf869fa156aef11840f4647067`、固定Java runtimeを検証する。各`validate`で次を要求単位child processとして実行する。

```text
java -Xmx256m -jar <pinned-vnu.jar> --format json --errors-only --stdout --no-langdetect -
```

HTMLはstdinだけへ渡し、file path/URLと一時HTML fileを使わない。5秒hard timeoutでprocess groupを停止・waitする。exit 0かつJSON error 0件は`valid`、exit 1かつerror 1件以上は`invalid`、それ以外（起動失敗、timeout、signal、OOM、不正JSON、version/digest不一致）は`unavailable`とする。warning/infoは`--errors-only`で合否に使わない。stdout/stderr、生message、HTMLをログへ出さない。

sidecarはread-only root、全capability削除、`no-new-privileges`、non-root、network none、PID/CPU/memory上限、Secret非注入で起動する。書込み先はUDS directoryとprocess用tmpfsだけとし、port公開、TCP/HTTP listener、Docker/containerd socket mountを禁止する。shutdown時はacceptを止め、active childをkill/waitし、socketを削除する。

## FEAT-003 content/version read・registration port

FEAT-003のsource version read境界は、用途ごとに返却dataを分けた二つのoperationを持つ。

- metadata読取りはcontent IDとversion IDの所属・修正利用可能性を検証し、content ID、version ID、contentのtopicだけを返す。修正画面のdirect route復元とrevision受付で使い、HTMLを読取り・返却しない。
- payload読取りはworkerがrevisionのprovider requestを組み立てる時だけ使う。同じ所属・利用可能性を再検証し、Server内部へcontentのtopicと合格済みHTMLを返す。

どちらも公開URL、隔離origin、Browserを経由せず、version HTMLを通常ログへ出さない。受付時にmetadataで所属と存在を確認し、worker実行時にも同じ不変IDでpayloadを再確認する。

payload再確認では失敗を次の安定分類へ変換し、FEAT-003のSQL・生errorをFEAT-002へ漏らさない。

- content/sourceの消失、所属不一致、修正利用不可は永続的な`source_version_unavailable`。同じIDで再読取りしても回復しないものとしてLLMを呼ばず終了する。
- transaction開始不能、接続断、timeoutなど、所属判定を完了できない障害は一時的な`source_read_unavailable`。同じattempt・同じsource IDで回復し、別sourceへ差し替えない。
- FEAT-003は一時障害と永続的不変条件違反を型で分離し、生DB errorや存在・所属の詳細を返さない。

入力はjob ID、kind、topic、content/source ID、Nu合格HTML、digest、byte数である。次を一つのPostgreSQL transactionで保証する。

- `new_content`: topicを初期topicとするcontentと、HTMLを持つ最初の非公開・未承認版を作る。
- `revision`: source versionがcontentに属することを確認し、同contentへ非公開・未承認の新版を作る。
- 新版作成だけでは現在公開版を変更しない。
- job IDで冪等化し、再呼出しは同じcontent/version IDを返す。
- commit結果不明の回復用に、job IDから登録済みcontent/version ID、kind、source version ID、保存済みHTML digestの組を照会できる。未登録と一時的な照会不能を型で区別し、HTML本文は返さない。
- version登録とjob/attempt成功、candidate削除は同じcommitに含める。

登録transactionのCOMMIT応答を失った場合、workerは同じjob IDで登録を即時再送しない。再接続後、FEAT-002 job/result IDs/candidateとFEAT-003のjob ID登録結果を同じread snapshotで照合する。原子commit済みならjobは`succeeded`かつ登録結果あり・candidateなし、rollback済みならjobは`registering_version`かつ登録結果なし・candidateありになる。照会不能は結果不明のままlease期限から再照合し、通常の登録失敗counterを増やさない。この2組以外は永続化不変条件違反として`integrity_state=quarantined`へ隔離・alertし、自動で別版を作らず、中断でも登録結果やcandidateを変更しない。operator recovery時も同じportのjob ID照合結果と登録版metadataを同じsnapshotで読み、FEAT-002側candidateとのcontent/source/digest一致を証明できる分岐だけを確定する。

FEAT-002はFEAT-003のtable/SQL型に依存せず、read・registration/reconciliation portの意味契約だけを使う。FEAT-003実装前はportを有効化せず、合格結果を成功扱いしない。
