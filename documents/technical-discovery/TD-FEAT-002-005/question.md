# TD-FEAT-002-005 — Nu Checkerの接続方式と入力上限

## Question

固定済みのNu HTML Checker 26.8.23を、生成HTMLごとのlocal child processとしてstdin経由で実行し、1 MiB以下の候補をhard timeout付きで検証する方式は、内部常駐HTTP serviceを追加せずにFEAT-002の回復・隔離・resource制限contractを実装できるか。

## 対象条件

- Nu HTML Checker: 26.8.23、commit `9b5b796`、`vnu.jar` SHA-256 `5d9cca4d2067a0124f1c8ba73c37c03952f87ebf869fa156aef11840f4647067`
- Java: 17以上。probe環境はOpenJDK 25、darwin/arm64
- Backend候補: Go 1.26系からchild processを起動
- 入力候補: UTF-8とGo側envelope検査に合格したHTML、最大1 MiB
- network: child processにはURLを入力せず、stdinだけを使う。Checkerからの外向きnetworkは配備境界で禁止する

## 比較候補

| 候補 | 利点 | 棄却条件 |
| --- | --- | --- |
| A. 要求単位のlocal child process | listenerと認証を追加せず、timeout時にprocess単位で停止可能 | 1 MiBで期限内に完了しない、stdin/JSON/exitが不安定、停止不能 |
| B. loopback/internal HTTP service | JVM起動costを共有し、繰返し応答を高速化できる | listener、service監視、HTTP size/auth境界の追加が初期規模に見合わない |
| C. remote Nu service | Java運用をアプリ外へ移せる | 生成HTMLをproject外へ送るためtrust boundary違反 |

## Acceptance

1. valid HTMLはstdinから受け取り、JSON応答、exit 0、error message 0件になる。
2. invalid HTMLはJSON応答、exit 1、error message 1件以上になり、validと区別できる。
3. 4 KiB、256 KiB、1 MiBのvalid候補が各5秒以内に完了する。
4. 1 MiB候補2件の並行実行が各10秒以内に完了し、結果を取り違えない。
5. deadline超過時にchild processを停止し、timeoutとして区別できる。
6. file pathまたはURLをNuへ渡さず、一時fileなしで検証できる。

## Rejection criteria

- 1 MiB入力がprobe環境で5秒を超える、OOMまたは不安定な応答になる。
- timeout後もchild processが残留する。
- JSONとexit codeだけでは合格、不合格、Checker障害を区別できない。
- local process方式でもnetwork listenerまたは共有一時fileが必要になる。
