---
name: feature-design
description: 承認済みfoundationと正規化要件から1 Featureの実装中立な詳細contractを設計する。必要な分析を選択し、技術的未知は実験してから確定する。
---

# Feature Design

## Owner

`features/{feature_id}/{requirements.md,design.md,design/**,decisions/**}`のoperation/shared contract、Feature Decision、正式なdesign change requestを所有する。`design/index.md`はnavigationであり、意味contractの本文を重複させない。

最初に`../../skill-references/workflow-contract.md`、`artifact-contract.md`、`../../../.ai/workflow/decision-policy.md`を読む。

## Flow

1. Goal、Actor、Requirement、Out of Scope、上流Decisionを固定する。
2. Featureのriskから必要な分析を選ぶ: scenario、flow、state、sequence、domain、UI state、interface/wire、data/persistence、error、security、concurrency、migration、operation、test。
3. 選ばなかった分析は不要理由を記録する。重要な分岐・境界を文章だけで曖昧にしない。
   - 画面を含むFeatureでは、詳細文より先に、画面間の関係と各画面の情報階層・主要領域・主操作・条件付き操作を一目で追えるoverviewを置く。空間構成はcompact wireframe、反復mappingはtable、遷移はflow/state viewを使い分ける。
   - 画面間のoverviewは、対象Featureが所有する最初の画面から開始してはならない。認証、共通shell、親画面など他Featureが所有する前提入口、bookmark・再読込み等の直接到達、対象Feature内の遷移、後続Featureへの退出を端から端まで示す。他Feature所有の画面・状態はOwnerと境界であることを表示し、対象画面数へ含めず、内部UIや未承認の復帰先を再設計しない。認証後の復帰先や直接URL復元は上流の公開contractを確認し、未定義なら推測せずその制約を明記する。
   - 複数領域または状態で配置・操作が変わる画面を、長い文章や箇条書きだけで表現しない。visualはcanonical contractを複製せず、screen/state/operation IDまたは見出しへ接続し、詳細は後段へ分離する。
   - 複数画面・領域・状態・選択肢の関係を同時に比較するなど、Markdownを順読しないと論点を把握できない議論は高認知負荷と判定する。利用者がHTMLを指定した場合も同様に扱う。この場合は自己完結したdiscussion HTMLを主な議論面として提示し、画面構成、状態差、選択肢、現在の質問を視覚的に操作・比較できるようにする。chatは要点と一度に扱う質問だけに絞る。ただしsequence diagramとflowchartはHTMLへ実装せず、Ownerのcanonical Markdown内にMermaidで記述する。
   - discussion HTMLはrepository内の`discussion-views/{feature_id}/{topic}/index.html`へ置き、利用者が再訪できる安定したlinkを提示する。OSの一時・private directory、cache、会話終了時に消える場所へ置かない。同じ論点は同じpathで更新し、timestamp別copyを増やさない。
   - HTML作成・更新後はrepository rootで`project_adapter.py register-discussion-view`へ、対象Feature配下を1件以上含むrepository-relativeな参照canonical pathを渡し、Script生成manifestへbindする。`check-discussion-views`がcurrentになるまで利用者へ完成viewとして提示しない。currentは登録bytesの未変更だけを表し、意味的同期はOwnerが確認する。Artifact Mapの宣言やSkill検査だけをScript管理成立の根拠にしない。
   - discussion HTMLは非canonicalな説明viewでありcanonical artifact、Decision、review evidence、receiptにしない。Script、外部resource、active embedded content、form送信、秘密値、生成HTML本文を埋め込まず、必須CSP付きの静的HTMLとして作る。必要な比較は同一pageへの並置、CSS、fragment内navigationで表現する。議論で確定した内容だけをOwnerのMarkdownへ反映する。HTMLとcanonical Markdownが矛盾する場合はMarkdownを正本とし、HTMLを再生成・再登録する。current viewは原則保持し、明示的にobsoleteとなった場合だけcanonical同期を確認して削除する。
   - 単純な一領域画面などvisualが理解を改善しない場合だけ省略し、その理由を短く記録する。装飾目的の図、根拠のないpixel-perfect指定、wireframeだけでerror・accessibility・responsive contractを代替することは禁止する。
4. 高影響のDesign Questionは、利用者へ質問する前に`features/{feature_id}/decisions/DEC-FEAT-###.md`へ`decision_required`として記録する。decision driver、未確定点、影響、実質的な代替案、推奨と比較理由、反証条件、Decision Level、可逆性、回答欄を含め、一案だけの説明や会話だけの質問を「検討」としない。回答後は同じDecisionへ選択結果、理由、回答日・回答元を反映する。
5. 採用技術、version、library/API、runtime挙動が実装を左右し未検証なら`technical-discovery`を実行し、動作証拠を得る。
6. operationごとにtrigger、precondition、input、validation、main/alternate/error flow、state change、output/error、transaction/rollback、test oracleを定義する。
   - このprojectの「結合テスト」は、Browserで実画面を操作して表示・URL・画面遷移を確認するE2Eだけを指す。画面Featureでは`design/integration-test-specification.md`等の専用canonicalへ、安定したE2E case ID、Browser開始点、pointer/keyboard/form/navigationによる画面操作、表示・focus・accessibility・URL oracle、fixture・障害注入条件を定義する。テストコードから製品APIを直接呼ぶ操作・認証・結果確認、API responseだけのassert、DB行・永続件数・公開状態・Browser通信payload・HTTP handler・repository・adapter・UDSだけを接続するtestを結合テストの結果IDへ含めない。これらは`test-strategy.md`のunit、実環境、契約、security、境界検証へ分離する。fixture・障害注入用harnessと内部spyは許すが、画面操作と画面oracleを代替させない。実外部課金や他service内部責務も取り込まない。
   - 一つのE2Eシナリオで複数の結果を確認しても、結果項目は一つの安定した結果IDと一つの観測可能なpredicateだけを持つ。表示内容、操作可否、画面遷移、URL、focus、live region、responsive等の別結果を一行へ束ねず個別IDへ分ける。Browser開始点、前提、操作列、fixtureはシナリオ単位で共有できるが、「Aを表示しBへ遷移する」「AとBを表示する」のような複合結果を一項目にしない。否定形も一つの具体的な要素またはphaseへ限定し、「X以外の操作が表示されない」のような集合否定や、「非再試行の失敗状態」のように表示状態と別phaseの不在を修飾語へ埋め込んだ結果を使わない。
   - `sequence`または`flow`分析を選んだ場合、分析名を列挙するだけで完了扱いにしない。画面と公開API、非同期処理、concurrency、外部・内部API、transaction回復のうち実装順や責務判断へ影響する相互作用を、Ownerが所有するcanonical Markdown内のMermaid `sequenceDiagram`と`flowchart`で表現し、canonical operation/state/interface IDへ接続する。手書きHTML、画像、ASCII artをsequence diagramまたはflowchartの正規表現にしない。高認知負荷のdiscussion HTMLを併用する場合も図を複製せず、Mermaidを持つcanonical Markdownへlinkする。
   - Mermaid作成・更新後は、対象Markdownから全`mermaid` code blockを個別の`.mmd`へ抽出し、対象viewerと互換な実Mermaid parser/rendererで各blockをSVG等へ変換する。全blockでprocess成功と非空outputを確認するまで完成扱いにしない。Markdown全体をCLIへ渡しただけのexit 0、code fence・`end`数の静的確認、目視、review passをparser検証の代用にしない。participant/node内部IDには`loop`、`end`、`alt`等の予約語と大文字小文字だけが異なる名前を使わない。target versionが不明なら、現行versionに加えて利用中の旧majorでも確認する。
   - 承認済みアーキテクチャがlayerを定義している場合、sequence diagramとBackend処理flowchartはそのlayerをbox/subgraphで明示し、外部利用者・Frontend・composition root、`handler`、`usecase`、`domain`、`repository`、外部I/Oのどこを処理が通るかを表現する。Backend処理nodeは必ず責務を持つlayer内へ置く。実行時の呼出しとsource dependencyを混同せず、`handler`から`repository`への直行、`usecase`からrepository実装へのsource依存、外部詳細や画面model・HTTP結果の`domain`流入など、承認済み依存方向に反する線を描かない。workerは外部I/Oではなくcomposition rootから起動されるusecase実行主体として扱う。非HTTP操作は外部actor、承認済みdriving boundaryまたは業務判断を持たないcomposition entrypoint、usecaseを分離する。画面遷移だけを示す図はBackend処理flowchartではないため、state diagram等の適切な図種を使い、無関係なlayerを付けない。
   - 図の表示labelは、その図だけを見ても人・層・処理・外部境界の役割が分かる自然言語名にする。Feature/Decision/operation ID、略語、package名、status code、英語識別子だけをlabelにしない。layer名は`HTTP入出力変換層（handler）`のように責務名を主表示にし、HTTP statusや技術略語は`入力内容が不正のため受付拒否（HTTP 400）`のように意味名の補足としてだけ使う。traceability IDが必要なら、意味名に併記するか図の直前・直後の本文から接続する。
   - APIを持つ画面Featureでは、各画面と直接利用APIのmapping、正常・競合・失敗sequence、主要な分岐flowをTask Breakdown前に確認できるようにする。UDS、queue、typed portなど非HTTP APIも種類を明記し、wire/operationの正本へlinkする。単純な同期CRUDで図が理解を改善しない場合だけ、省略理由を記録する。
7. 永続化・wire・設定・migration・外部境界は、実装者が再設計しない具体度まで形式contractを定義する。ただし未承認のfile/symbol/framework APIをTaskへ押し込まない。
8. operation/state/transactionの意味は一つのcanonical資料に置き、概要・HTTP契約・図はID/linkまたは生成viewで接続する。
9. contract IDとoperation/entity IDの関係を登録し、Scriptでconsumer coverageを検査する。markerは意味一致を保証しない。
10. Product意味・security policy・横断architecture変更はDecision/change requestへ送る。

## Exit

- Requirement、Decision、discovery evidenceとtraceできる。
- 正常・異常・edge、運用・migration・testが実装可能な具体度である。
- 画面を含む場合、利用者と実装者が詳細文を順読しなくても、画面構成・情報階層・主要操作・状態差をoverviewから把握できる。
- 画面間のoverviewから、他Feature所有の前提入口、直接到達、対象Feature内の主動線、他Featureへの退出を追跡でき、所有境界と復帰制約が上流contractに一致する。
- 高認知負荷の議論ではdiscussion HTMLを主表示として使用し、Script上currentで、確定内容だけがcanonical Markdownへ同期されている。
- 「実装時に決める」が公開contractに残っていない。
- 選択したsequence/flow分析がcanonical Markdown内のMermaid実物図または明示的な省略理由として存在し、APIと画面・worker・外部境界の接続をTask Breakdownが再設計せず利用できる。
- 全Mermaid code blockが個別に実parserを通過し、block数と同数の非空render outputが生成されている。
- layerを持つ構成では図から各layerへの移動と外部I/O境界を追跡でき、各labelがID一覧を読まなくても理解できる。
- 結合テストが必要な場合、専用仕様の各結果IDから単一の画面oracleと所有Taskを一意に追跡でき、複合結果または製品API直接呼出しのcaseが混在しない。
- 次の`feature-assurance-review`が独立に反証できる。
