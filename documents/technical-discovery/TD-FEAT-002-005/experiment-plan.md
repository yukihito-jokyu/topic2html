# TD-FEAT-002-005 実験計画

## 仮説

- H1: `vnu.jar`は`-`指定によりstdinだけからHTMLを読み、JSONとexit codeで合否を返せる。
- H2: `-Xmx256m`のchild processは1 MiB候補を5秒以内に検証できる。
- H3: Goのcontext deadlineでchild processを停止でき、timeoutをHTML不合格と区別できる。
- H4: 2件の並行processでも入力・出力を分離でき、10秒以内に完了する。

## Probe

1. repository revision、dirty/untracked、OS/architecture、Go、Java、Nu、JAR digestを記録する。
2. 4 KiB、256 KiB、1 MiBの決定論的なvalid HTMLをmemory上で生成し、stdinからNuへ各1回渡す。
3. 1 MiBのduplicate attributeを含むinvalid HTMLを渡し、exitとJSON message数を記録する。
4. 1 MiB valid HTMLを2 child processで並行検証する。
5. 50 millisecond deadlineで1 MiB検証を開始し、processが起動後にdeadlineで停止したことを観測する。
6. 各入力・stdout・stderrのSHA-256、byte数、argv、duration、exit、timeoutをJSONへ記録する。HTML本文とNu生messageは保存しない。

## 判定

- Acceptance 1から6を満たせば、要求単位local processを採用可能とする。
- service方式のJVM再利用による性能差は認めるが、local processが上限内なら、listener、認証、service lifecycleを追加しない方を採用する。
- probe値はdarwin/arm64の観測であり、production Linux、container、resource limitは実装前preflightで再検証する。

## 一次資料

- Nu HTML Checker README: https://github.com/validator/validator/blob/main/README.md
- Nu standalone server manual: https://github.com/validator/validator/blob/main/docs/vnu-server.1.md
- Nu CLI manual: pinned `vnu.jar --help` output
