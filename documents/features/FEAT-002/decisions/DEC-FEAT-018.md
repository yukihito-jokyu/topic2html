# DEC-FEAT-018 — 版登録不整合で隔離した生成処理の中断

状態: **承認済み（2026-08-27、L3）**

## 背景

[DEC-FEAT-004](DEC-FEAT-004.md)は、待機中・実行中・自動再試行待ちの生成処理に中断を提供し、中断と成功の競合を先に永続化されたterminal状態で裁定すると定めている。

FEAT-002の版登録transactionは、FEAT-003のcontent/version作成、FEAT-002 job/attempt成功、candidate削除を一つのcommitで行う。COMMIT応答を失った後の再照合で、正常なcommit済み組にもrollback済み組にも一致しない場合、登録済みversionの有無を安全に確定できない不整合状態になる。この状態で通常の中断処理がcandidateを削除してjobを`cancelled`にすると、実際には登録済みversionが残り、原子的登録と単一terminal状態を壊す可能性がある。

## 未確定点

版登録不整合で永続隔離した非終端jobについて、管理者の中断契約をどのように扱うか。

## Decision driver

- content/versionとgeneration jobの原子的登録を壊さない。
- 同じjob IDから別版を重複作成しない。
- 管理者が通常処理と異常隔離を画面上で区別できる。
- DEC-FEAT-004の中断目的を可能な限り維持する。
- operatorが証拠なしに成功・中断・失敗を推測確定しない。

## 選択肢

### A. 隔離中だけ通常の中断を拒否する（推奨）

正常な待機中・実行中・再試行待ちはDEC-FEAT-004どおり中断できる。不整合を永続`quarantined`として確定したjobだけはclaim・自動poll・中断から除外し、同じ詳細画面に`保存状態の確認が必要です`と手動再読込みを表示する。

operator recoveryは同じsnapshotとtransactionで次のいずれかを証明できる場合だけ状態を進める。

- 登録済み版のcontent/source/digestがcandidateと一致する: 同じresult IDsで成功確定する。
- 未登録かつcandidateが整合する: 隔離を解除して版登録を再開する。
- 未登録かつcandidateが存在しない: 新版0件を証明して安全な失敗へ確定する。

それ以外は隔離を維持する。公開契約には狭い例外が加わるが、原子的登録とdata ownershipを維持できる。

### B. 中断要求だけ受け付け、復旧後に遅延確定する

隔離画面にも`生成を中断`を表示し、要求時刻だけを保存する。candidate、version、job terminal状態はその場で変更しない。operator recoveryで未登録を証明できた場合は`cancelled`、登録済みを証明できた場合は先行成功として`succeeded`へ確定する。

管理者は中断意図を記録できるが、DEC-FEAT-004の「中断要求の永続化によって中断済みへ遷移する」は満たさず、画面上も中断完了まで待つ必要がある。隔離中に新しい生成を受理できない点も変わらない。

### C. 隔離中も通常どおり即時中断する

jobとattemptを`cancelled`にしてcandidateを削除する。操作は一貫するが、既にcommitされたversionがある不整合組ではversionだけが残り得る。FEAT-003のimmutable版を補償削除する契約もなく、原子的登録と所有権を破るため採用しない。

## 推奨

**選択肢Aを推奨する。** 不整合は通常の処理遅延ではなく、成功・rollbackのどちらも証明できない安全隔離である。中断の一貫性より、登録済み版とjob結果を推測で分離しないことを優先する。通常jobの中断契約は変更せず、例外の表示・HTTP 409・operator回復条件を明示する。

## 決定

**選択肢Aを採用する。** 正常な待機中、実行中、自動再試行待ちのjobは[DEC-FEAT-004](DEC-FEAT-004.md)どおり中断できる。版登録COMMITの再照合で正常なcommit済み組・rollback済み組のどちらも証明できず、永続`quarantined`へ隔離したjobだけは通常の中断対象から除外する。

隔離jobの中断POSTは業務行、candidate、versionを変更せず`409 generation_recovery_required`とする。詳細画面は`attention_required`を示し、中断・結果確認・再実行と自動pollを提供しない。operator recoveryは選択肢Aの3条件を同じsnapshotとtransactionで証明できる場合だけ状態を進め、それ以外は隔離を維持する。

## 回答による影響

- A: DEC-FEAT-004へ隔離例外を追記し、現在の`409 generation_recovery_required`、`attention_required`、operator recovery設計を確定する。
- B: 中断要求の受付状態・表示・回復後の裁定を状態、HTTP、画面、testへ追加し、現在の中断拒否を置き換える。
- C: 原子的登録とFEAT-003 immutable版の契約変更が追加で必要になるため、本Decisionだけでは確定できない。

## Decision属性

- Decision Level: L3
- 可逆性: 中。HTTP中断結果、画面操作、永続状態、運用復旧、test oracleへ影響する。
- 反証条件: PostgreSQL transactionとjob ID照合だけで不整合状態が発生しないことを形式的・運用的に保証できる、またはFEAT-003に安全な補償取消契約が承認された場合。

## 利用者回答

2026-08-27、利用者が会話で**選択肢A**を明示回答した。版登録済みか不明な状態で通常中断を推測適用せず、原子的登録とFEAT-003のdata ownershipを優先する狭い例外として確定した。
