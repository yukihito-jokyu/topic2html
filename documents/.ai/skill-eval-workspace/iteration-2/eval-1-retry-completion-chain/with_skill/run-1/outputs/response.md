# 進行判断

現時点の `TASK-002-03` は完了扱いにできません。追加修正後のcodeは旧implementation eventの`head`・changed paths・event digestと一致せず、旧verification receiptと旧conformance receiptは旧implementation attemptだけを検証した証拠だからです。旧event/receiptはappend-onlyの履歴として保持しますが、current chainの成功証拠には使いません。

追加修正が既に入っていて、その修正より前のcurrent preflightがない場合、後からpreflightを実行して「修正前に確認済みだった」と扱うこともできません。その変更は未束縛の変更として扱い、正規のretryをpreflightから開始します。

## 次に記録・実行する順序

1. **Planning approvalのcurrent性を確認する。** Task、Acceptance、handoff、承認対象のdigestが不変なら既存approvalを参照できる。変更されていればImplementationを止め、Planning側で新approval eventを記録し、prepare/bind/sealした新approval receiptを得る。
2. **新preflightを、retry実装より前に実行する。** 新event ID、単調増加sequence、直前preflight eventへの`supersedes`を持たせ、Task、approval、retry開始baseへ束縛する。新preflight eventについて`prepare-receipt`、`bind-receipt`、`seal-receipt`を順に実行する。
3. **implementation-start gateをScriptで確認する。** `project_adapter.py check <root> --event-ledger <ledger> --gate implementation-start --subject-id TASK-002-03`を使い、approvalとpreflightがcurrent、かつ新implementation attemptがまだ始まっていない状態を確認する。
4. **追加修正を新implementation attemptとして実行し、新implementation eventを記録する。** eventには新event ID、増加したsequence、旧implementation eventへの`supersedes`、`TASK-002-03`、current preflight event ID、base/head、changed paths、implementation identityを持たせる。既に無手順で入った修正は、後付けで旧chainへ結び付けず、新preflight後の管理されたretryとして再現・確定する。
5. **新verificationを実行する。** 新implementation event IDとevent digest、対象headへ束縛した新verification eventを記録し、旧verification eventを`supersedes`で指す。新verification receiptだけをprepare/bind/sealする。
6. **新conformance reviewを実行する。** 新implementation eventと新verificationを対象に新conformance eventを記録し、旧conformance eventを`supersedes`で指す。新conformance receiptをprepare/bind/sealする。
7. **implementation-completion gateを再導出する。** `project_adapter.py check <root> --event-ledger <ledger> --gate implementation-completion --subject-id TASK-002-03`を実行し、approval、preflight、新implementation、新verification、新conformanceが同じcurrent chainを構成し、必要なoutcomeが成功している場合だけ完了とする。stateは直接編集しない。

implementationは観測eventであり、**implementation event自身のreceiptは作りません**。そのevent IDとevent digestは、後続のverification/conformance receiptが束縛します。

## 再利用してはいけない証拠

- 旧implementation eventのbase/head、changed paths、event digestを追加修正後の実装証拠として使わない。
- 旧implementation attemptに束縛されたverification receipt、conformance receipt、旧テスト結果、旧review結果を新attemptへ流用しない。
- 新implementationの後に実行したpreflightを、そのimplementationの開始前preflightとして使わない。
- 旧receiptを編集、再bind、再sealしない。retryでは新event ID、増加sequence、`supersedes`を使う。
- codeが現在動くという観測や、旧chainの一部だけがcurrentであることからcompletionを自己申告しない。
- Task、Acceptance、handoffのdigestが変わった場合は、旧approval receiptも再利用しない。
- Feature間依存を会話上の完了申告で解除しない。参照先FeatureのcompletionからScriptが導出した結果だけを使う。

したがって、旧chainは履歴として残し、新preflightを起点に新implementation event、新verification receipt、新conformance receiptを順番に作り、最後にScriptでcurrent completion chainを確認するのが進行方針です。
