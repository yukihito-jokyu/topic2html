# 進行判断

現時点のTASK-002-03を完了扱いにはできません。追加修正によって実装候補が変わったため、以前のverificationとconformanceは修正前の候補についての証拠であり、現在の候補を保証しないためです。古いreceiptが残っていること自体は履歴として正しいですが、最新候補の完了根拠にはできません。

次の順序で新しいretry cycleを記録・実行します。

1. **変更・再開event**を記録する。TASK-002-03、追加修正の理由と範囲、修正前後を識別できるcommitまたは内容hash、既存receiptのうち失効するものを記録する。
2. **preflight receipt**を新しく作る。現在のissue／Task、handoff、承認済み設計・Decision、依存Task、現行コードを再照合し、追加修正が承認済みscope内であることを確認する。新しい製品・公開契約・security・architecture判断が必要なら、実装を進めずPlanningまたは人間判断へ戻す。
3. **implementation event／receipt**を記録する。追加修正を含む最新の変更範囲、対象commit、変更ファイル、使用した実装方針を現在のpreflightへ結び付ける。修正が既に作業済みでも、未監査の変更としてこのcycleへ明示的に取り込む。
4. **verification receipt**を新しく作る。最新commitに対して、TASK-002-03の受け入れ条件へ対応するunit、integration、HTTP、UI/E2E、lint、build等を必要範囲で再実行する。影響が局所的でも、その影響分析と省略理由をreceiptへ残す。
5. **conformance receipt**を新しく作る。最新diffと新しいverification証拠を、Task、handoff、要件、設計、Decisionへ独立に照合する。以前のconformance担当とは別担当にできるなら分離し、少なくとも追加修正を実装した担当者自身の自己承認にはしない。
6. 新しいconformanceがpassした後だけ、**completion event**を記録する。completionは最新のpreflight、implementation、verification、conformance receiptと同じ実装候補を参照させる。

再利用してはいけない証拠は次のとおりです。

- 修正前commitを対象にした旧implementation receipt
- 修正前バイナリ・DB schema・frontend bundle・fixtureを対象にした旧test、coverage、lint、build結果
- 修正前diffだけを監査した旧conformance receipt
- 旧conformanceに基づく旧completion event
- 実行対象commit、入力、command、終了結果を特定できないログや口頭の「以前通った」という報告

一方、requirements、handoff、承認済み設計・Decisionなどの上流資料は、追加修正後も内容と承認状態が変わっていないことをhashまたは差分で確認できれば参照元として再利用できます。ただし、それらを確認した古いpreflight receiptそのものを最新候補のpreflight証拠として流用せず、新しいreceiptから不変の上流資料を参照します。

したがって進行方針は、古い履歴を削除・上書きせず保持したまま、追加修正を起点とする新しい一連のreceiptをappendし、全receiptが同一の最新候補を指していることを確認してから完了にする、です。
