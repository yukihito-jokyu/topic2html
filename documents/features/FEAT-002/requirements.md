# FEAT-002 要件

## 目的

管理者が技術トピックと任意の指示から解説HTMLを生成・修正し、形式に合格した結果だけを版登録へ渡せるようにする。外部生成・検証の失敗は永続処理として回復し、安全な履歴と要約を管理者へ提供する。

## 対象

- REQ-001–005、REQ-007–014
- REQ-006のうち、合格済み版を管理者が確認できる状態へ接続する生成側契約
- REQ-015のうち、合格した初回・修正結果を版登録へ一度だけ渡す共同契約
- BR-002–005、BR-015–016
- NFR-001–006、NFR-010
- CON-001、CON-003–005、ASM-001
- DEC-ARCH-001、DEC-ARCH-003–005
- DEC-FEAT-001–007、DEC-FEAT-009–018

## Actor

- 管理者: FEAT-001で認可された利用者。生成開始、状態・履歴確認、中断、手動再実行を行う。
- 生成worker: 永続処理をclaimし、外部LiteLLM service呼出し、形式検証、再試行、版登録を進める信頼済みBackend内部の実行主体。
- FEAT-003のコンテンツライフサイクル境界: 合格済みHTMLを、初回はコンテンツと最初の版、修正時は既存コンテンツの新版として登録する。

## 対象外

- 管理者本人確認・session・CSRFの実装。FEAT-001の共通guardを利用する。
- 版の一覧、承認、公開版切替、非公開化。FEAT-003が所有する。
- タグ・掲載場所。FEAT-004が所有する。
- 生成HTMLの管理者プレビュー・公開表示における別origin隔離。FEAT-005が所有する。
- 内容の正しさ、分かりやすさ、対象トピックへの適合性の機械判定。
- LiteLLM管理UI、virtual key DB、background Responses polling、tool calling、structured output、`thinking`。

## Acceptance summary

| ID | Acceptance |
| --- | --- |
| AC-F002-01 | 正規化済みの必須トピックと任意指示から、冪等な初回生成処理を受理できる。 |
| AC-F002-02 | 合格済みの既存版と修正指示から、修正元を固定した修正生成処理を受理できる。 |
| AC-F002-03 | 生成処理は画面・開始HTTP接続から独立し、再読込み・Server再起動後も永続状態から復元できる。 |
| AC-F002-04 | 自動処理は初回を含む最大4業務試行で、取得失敗とHTML不合格を同じ再生成フローへ入れる。 |
| AC-F002-05 | topic2htmlは同一業務試行をLiteLLMへ再送せず、結果不明試行を消費済みとして扱う。LiteLLM内部のprovider retryは外部service責務とする。 |
| AC-F002-06 | 1 MiB以下の完全HTML文書だけをNuと固有検査へ渡し、全error-level violationを不合格にする。 |
| AC-F002-07 | Checker障害ではLLM試行を消費せず、一時payloadから検証だけを再開する。 |
| AC-F002-08 | HTML合格後、初回はコンテンツと最初の版、修正時は新版を一度だけ登録し、登録完了後に生成成功とする。 |
| AC-F002-09 | `integrity_state=normal`の生成処理では中断が永続終了状態として成立し、新規試行と遅延結果の採用を拒否する。DEC-FEAT-018の版登録不整合で隔離した処理だけは通常中断を拒否し、証明済みのoperator recoveryだけを許す。 |
| AC-F002-10 | 全試行の安全なmetadata、入力スナップショット、管理者向け要約を保持し、生失敗出力・生診断・完成済みprovider requestを保持しない。 |
| AC-F002-11 | 管理者だけが生成履歴を照会でき、生成HTML・閲覧者・隔離originから管理記録、外部LiteLLMサービス、Checkerへ到達できない。 |
| AC-F002-12 | 外部LiteLLM serviceのclient契約が必要なcontext/output・stream・cancel・error秘匿を満たすことを確認し、service内部のruntime・GLM route・provider credential・retryをtopic2htmlの実装責務にしない。 |
