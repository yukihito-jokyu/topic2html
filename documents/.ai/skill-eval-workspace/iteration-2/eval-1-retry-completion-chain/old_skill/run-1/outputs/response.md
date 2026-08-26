# 進行判断

現時点では `TASK-002-03` を完了扱いにできません。追加修正によって、旧implementationが指していた`head`と成果物digestは現状を表さなくなり、旧verification・旧conformanceも旧implementation attemptに対する証拠だからです。旧receiptはappend-onlyの履歴として残しますが、current chainには採用しません。

追加修正がすでに行われていても、codeの観測だけから完了を導出したり、後付けpreflightで実装前確認を装ったりしてはいけません。その変更は、正規のretry chainへ束縛されるまでは未束縛の変更として扱います。

## 次に進める順序

1. **Planning approvalのcurrent性を導出する。** Task、Acceptance、handoff、承認対象のdigestが変わっていなければ既存approvalを参照できる。いずれかが変わった場合はImplementationへ進まず、Planning側で新approval event/receiptを作る。
2. **新しいpreflightを実装より前に実行する。** 新event ID、単調増加sequence、旧preflight eventへの`supersedes`を持つpreflight eventを記録し、対象Task・承認済み成果物・retry開始baseへ束縛する。`prepare-receipt --event-id`、`bind-receipt --event-id`、`seal-receipt --event-id`の順で新preflight receiptを確定する。
3. **implementation-start gateを評価する。** approvalと新preflightがcurrentであり、対象Taskの新implementation eventがまだ存在しない状態を正常な開始状態とする。
4. **追加修正を新しいimplementation attemptとして実行・記録する。** 新implementation eventは、新event ID、増加したsequence、旧implementation eventへの`supersedes`、`TASK-002-03`、新preflight event ID、base/head、changed paths、実装identityを持つ。既に無手順で入った修正を後から実施済みと偽装せず、新preflight後の管理されたretryとして再現・確定する。そのeventにもprepare/bind/sealで新receiptを作る。
5. **新verificationを実行する。** 新implementation event IDとそのhead/digestへ束縛したverification event/receiptを作り、sequenceを増やし、旧verification eventを`supersedes`で指す。
6. **新conformance reviewを実行する。** 新implementation attemptと新verificationを入力にし、新conformance event/receiptを作る。これもsequenceを増やし、旧conformance eventを`supersedes`で指す。
7. **implementation-completion gateを再導出する。** approval、preflight、新implementation、新verification、新conformanceが同じcurrent chainを構成し、各outcomeが成功である場合にだけ完了とする。stateは直接編集しない。

## 再利用してはいけない証拠

- 旧implementation eventのbase/head、changed paths、成果物digestを、追加修正後の実装証拠として使わない。
- 旧implementation attemptに結び付いたverification receiptとconformance receiptを、新attemptへ流用しない。
- 新implementationの後に実行したpreflightを、そのimplementationの開始前preflightとして扱わない。
- 旧receiptを編集・再sealしない。retryでは必ず新event ID、sequence、`supersedes`を使う。
- 旧テスト結果、旧review結果、現在のcodeが見た目上正しいという観測だけでcompletionを導出しない。
- Task、Acceptance、handoffのdigestが変わっている場合、旧approval receiptも再利用しない。

したがって進行方針は、旧chainを履歴として保持したまま、新preflightから始まるretry chainを作り、新implementation attemptに対してverificationとconformanceをやり直すことです。
