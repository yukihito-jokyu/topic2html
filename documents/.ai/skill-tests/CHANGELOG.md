# Skill Test Changelog

## 2026-08-28

- 対象: `implementation-orchestrator`、Workflow Contract
- 症状: Feature設計とTaskの承認後、Planning変更をrepository commitへ固定せず、そのままimplementation preflightへ進む規則になっていた。
- Root Cause: approval evidenceとimplementation eventの境界は定義されていたが、承認済みcanonicalを不変なGit baseへ固定するcheckpointとcommit規約のfallbackがなかった。
- 修正: approval current後・preflight前に承認対象だけを小さい論理単位でcommitするcheckpointを追加した。明示規約を優先し、規約がない場合は`.claude/commands/commit.md`をfallback正本、`.commit-template`を補助資料、最近の履歴を実例として使う。stage前後のindex allowlist確認、無関係なstage済み変更での停止、canonicalを変更するhook後のreview・再承認、derived viewだけの安全な再生成を要求し、空commitとhook skipを禁止した。
- Regression Scenario: `implementation-orchestrator/approval-checkpoint-commit.yaml`

- 対象: `feature-design`、`task-breakdown`
- 症状: `1結果ID = 1画面oracle`規則の追加後も、「手動再読込み以外の業務操作が表示されない」という集合否定と、「非再試行の失敗状態」という修飾語に複数predicateを隠した項目が残った。また、検証戦略がDB内部結果とBrowser通信payloadを画面E2Eへ要求していた。
- Root Cause: 複合結果の例が接続詞を使う肯定文に偏り、集合否定・意味を圧縮した状態名を対象にしていなかった。画面E2Eと下位境界検証のoracle所有も、内部件数・公開状態・通信payloadまで明示していなかった。
- 修正: 否定oracleを一つの具体的な操作またはphaseへ限定し、集合否定と修飾語に隠れたpredicateを分割する規則を追加した。DB行・永続件数・公開状態・Browser通信payloadを画面結果IDから除外し、下位境界検証へ割り当てた。
- Regression Scenario: `feature-design/integration-test-specification.yaml`、`task-breakdown/integration-test-case-allocation.yaml`

- 対象: `feature-design`、`task-breakdown`
- 症状: 結合テスト仕様の`画面で確認する結果`とTask検証項目が、一つのID・一つの項目に状態表示、操作可否、画面遷移、accessibility等の複数結果を要求していた。
- Root Cause: Skillは画面E2E caseの構成とTaskへの一意割当てを要求したが、期待結果の最小単位と、シナリオ・結果IDの分離を規定していなかった。
- 修正: Browser開始点と操作列はシナリオ単位で共有し、各期待結果を`1結果ID = 1項目 = 1画面oracle`へ分割する規則を追加した。Task側も結果IDごとの個別項目とし、範囲参照・複数ID一括・複合oracleを禁止した。
- Regression Scenario: `feature-design/integration-test-specification.yaml`、`task-breakdown/integration-test-case-allocation.yaml`

- 対象: `feature-design`、`task-breakdown`
- 症状: 結合テスト仕様へPostgreSQL、HTTP、LiteLLM adapter、Nu UDS等のAPI・下位境界testを含め、利用者が要求する「画面から行うE2E」以外を結合テストとしてTaskへ割り当てた。
- Root Cause: Skillにproject固有の結合テスト定義がなく、複数componentを接続すればAPI直接呼出しやDB・adapter testも結合テストにできる規則になっていた。
- 修正: 結合テストをBrowser画面から操作・確認するE2Eに限定した。製品API直接呼出し、API responseだけのassert、DB・adapter・UDSだけのtestを下位検証へ分離し、Browser開始点、画面操作、画面oracleを持つcaseだけをTaskへ一意に割り当てる規則へ変更した。
- Regression Scenario: `feature-design/integration-test-specification.yaml`、`task-breakdown/integration-test-case-allocation.yaml`

- 対象: `feature-design`
- 症状: 生成管理の画面動線が対象Feature内の生成履歴から始まり、未認証利用者が管理ログインを経て到達する入口を示していなかった。
- Root Cause: Skillは画面間の関係と入出力境界を要求していたが、他Feature所有の認証・共通shell等の前提入口、直接URL到達、上流contractに基づく復帰制約を端から端まで示す基準がなかった。
- 修正: 画面overviewに、他Feature所有の前提入口、直接到達、内部動線、後続退出を要求した。外部所有画面は境界として表示し、対象画面数へ含めず内部を再設計しないこと、認証後の復帰先を推測しないことを明記した。
- Regression Scenario: `feature-design/screen-navigation-entry-boundaries.yaml`

- 対象: `feature-design`
- 症状: sequence diagramのparticipant内部IDへMermaid予約語`Loop`を使用してparse errorを起こしたうえ、code fenceと制御構文数の静的検査を「Mermaid構造検査」として完了報告した。
- Root Cause: Skillに実parser検証とblock単位のrender output確認がなく、Markdown全体を無処理でexit 0にするCLI挙動や予約語衝突を検出できなかった。
- 修正: 全Mermaid blockを個別抽出し、target互換の実parserで各blockから非空SVG等を生成し、block数と成功数を一致させる規則を追加した。静的検査・目視・reviewによる代用と予約語内部IDを禁止した。
- Regression Scenario: `feature-design/mermaid-parser-validation.yaml`

- 対象: `feature-design`
- 症状: sequence diagramと処理flowchartがClean Architectureの層を示さず、Feature ID・operation ID・英語状態名だけのlabelが図単体の理解を妨げた。
- Root Cause: Mermaid形式と境界間相互作用は要求していたが、採用済みlayerでのgrouping、実行時呼出しとsource dependencyの分離、自己説明的labelの基準がなかった。
- 修正: layer採用時は外部、composition/handler、usecase、domain、repository、外部I/Oを明示し、全Backend処理nodeを責務layer内へ置き、Portによる依存逆転を維持する規則を追加した。domainへの画面model混入、workerの外部I/O扱い、非HTTP actor・起動境界・usecaseの混同を禁止した。ID・略語・codeだけの表示labelを禁止し、画面遷移図はstate diagram等へ分離する。
- Regression Scenario: `feature-design/clean-architecture-diagram-legibility.yaml`、`feature-design/sequence-flow-mermaid-canonical.yaml`

- 対象: `feature-design`
- 症状: FEAT-002のsequence diagramとflowchartを手書きdiscussion HTMLだけに置き、Markdownから図を直接保守・レビューできなかった。
- Root Cause: 高認知負荷ならsequence/flowもdiscussion HTMLへ置ける規則があり、画面比較用HTMLと設計図の保存形式を区別していなかった。
- 修正: sequence diagramとflowchartはcanonical Markdown内のMermaidへ置き、HTML・画像・ASCII artを正規表現にしない規則へ変更した。discussion HTMLを併用しても図は複製せずMarkdownへlinkする。
- Regression Scenario: `feature-design/sequence-flow-mermaid-canonical.yaml`、`feature-design/selected-sequence-flow-must-exist.yaml`

- 対象: `feature-design`、`task-breakdown`
- 症状: sequence/flow分析を選択済みと記載しただけで実物図がなく、TaskをDB・HTTP・worker・外部adapter・UI・横断検証のlayer単位へ分割した。画面と利用APIが別Taskになり、外部LiteLLM serviceのruntime責務まで製品Taskへ取り込んだ。
- Root Cause: Feature DesignのExitが選択分析の実体を要求せず、Task Breakdownが画面Featureの価値境界、動線依存、Task内検証、外部service ownershipを規定していなかった。
- 修正: APIを持つ画面Featureでは画面/API mappingと実物sequence/flowをTask化前に要求した。Taskは画面＋直接利用API＋同Task内検証をdefaultとし、動線上の依存が少ない画面から進むDAG、共有非画面責務の限定、外部service内部責務と独立最終検証Taskの除外を追加した。
- Regression Scenario: `feature-design/selected-sequence-flow-must-exist.yaml`、`task-breakdown/screen-api-vertical-slice.yaml`

## 2026-08-27

- 対象: `planning-orchestrator`、`task-breakdown`、`implementation-orchestrator`、Workflow Contract、project adapter
- 症状: workflowがhost event ledgerを任意入力として開始する一方、Task BreakdownとImplementation Orchestratorがcurrent receiptを必須にし、production ledger producerがない環境では完了済みreviewと明示承認の後に進行不能になった。
- Root Cause: durableなhost証跡とactive orchestratorが現在sessionで直接観測できる証拠を区別するevidence modeがなく、host integrationの欠落を下流Skillへ押し付けていた。
- 修正: 厳格な`host_ledger` modeを維持しつつ、host ledger不在時だけ`session_evidence` modeを選ぶ規約とadapter検査を追加した。同一sessionの設計完了、別identityのreview二件、その後の明示承認、canonical digest、host注入session identityとの一致を検査してTask分割とpreflightへrouteし、永続receipt・別session再利用・completion主張は禁止した。独立レビューで判明した過去session再生をhost session identity照合で拒否し、gate/subject不一致時の出力生成も防止した。
- Regression Scenario: `planning-orchestrator/session-evidence-without-host-ledger.yaml`、`task-breakdown/session-evidence-precondition.yaml`、`implementation-orchestrator/session-evidence-preflight-routing.yaml`

## 2026-08-26

- 対象: `feature-design`、Artifact Map
- 症状: 非canonicalなdiscussion HTMLを`/private/tmp`へ置き、消失し得るうえ、利用者がrepository内で再訪できない状態にした。
- Root Cause: canonicalではないことだけを定義し、discussion viewのOwner、安定した配置先、更新・削除lifecycleを定義していなかった。
- 修正: `discussion-views/{feature_id}/{topic}/index.html`をFeature Design所有のdiscussion viewとして登録した。project adapterがmanifest生成、source/html digest、current/stale/orphan、canonical scope除外を管理し、同一path更新、temporary/private配置禁止、原則保持を強制する規則へ改めた。
- Regression Scenario: `feature-design/discussion-html-repository-placement.yaml`

- 対象: `feature-design`
- 症状: 高認知負荷な画面設計の議論を、visualを含めてもMarkdown内で行う規則に留まり、利用者が希望するHTMLの比較・操作可能な議論面へ切り替えられなかった。
- Root Cause: canonical保存形式と利用者向けdiscussion形式を分離する規則、およびHTMLへ切り替える認知負荷条件がなかった。
- 修正: 複数画面・領域・状態・選択肢を同時比較する議論、または利用者が指定した場合は、自己完結discussion HTMLを主表示にする規則を追加した。HTMLは一時viewとし、確定内容だけをcanonical Markdownへ同期する。
- Regression Scenario: `feature-design/high-cognitive-load-html-discussion.yaml`

- 対象: `feature-design`
- 症状: 複数画面・状態・responsive配置を持つ画面設計を、長いMarkdownの文章と表だけで提示し、画面構成と操作差の把握に全文の順読を必要とした。
- Root Cause: `interface/wire`の選択と画面要素のcoverageは要求していたが、低い認知負荷で全体像を先に示す表現選択とExit基準がなかった。
- 修正: 詳細文より先にcompact overviewを置き、空間構成・反復mapping・遷移でwireframe/table/flowを使い分ける規則を追加した。単純画面への不要な図、装飾図、pixel-perfect化、visualによる詳細contract代替は禁止した。
- Regression Scenario: `feature-design/screen-design-cognitive-load.yaml`

- 対象: `planning-orchestrator`
- 症状: 製品とBackendが安定aliasだけを参照し、利用者が実model routingをLiteLLM責務と明示しているのに、model名と従量料金をL3選択肢として質問した。
- Root Cause: 外部adapterへ委譲された内部routingと、公開品質・予算・securityを変えるProduct Decisionの境界がOrchestratorに明記されていなかった。
- 修正: adapter内部候補を質問せず、外部契約・security・能力・固定・再検証条件だけをPlanningでcontract化し、compatible route選定をTechnical Discovery/Implementation configへrouteする規則を追加した。公開品質・SLA・security/data policy・明示予算上限が変わる反対ケースは人間Decisionを維持する。
- Regression Scenario: `planning-orchestrator/adapter-internal-model-ownership.yaml`

- 対象: `planning-orchestrator`
- 症状: 利用者が既存方向を維持したまま「この議論は不要」と明示した後も、論点を縮小・言い換えして同じDecisionを再質問した。
- Root Cause: Markdown先行質問の規則はあったが、明示的な検討打ち切りを人間Decisionとして処理し、obsoleteな質問をcurrent contextから外す手順がなかった。
- 修正: 採用方向が利用者自身の既存発言から一意な場合だけOwnerへ確定更新をrouteし、同じ論点を再質問しない規則を追加した。方向がAIの推奨にしかない場合や利用者の選択が一意でない反対ケースでは一つのMarkdown先行質問を要求し、L3/L4の無断確定を防いだ。
- Regression Scenario: `planning-orchestrator/explicit-discussion-dismissal.yaml`。近接正常系は`planning-orchestrator/human-decision-markdown-first.yaml`で維持する。

- 対象: `planning-orchestrator`
- 症状: 明示的な議論打ち切り後に一次資料から外部契約のhard constraintが判明した際、打ち切りruleで利用者方向を確定すると契約違反を設計へ取り込む余地があった。
- Root Cause: 再質問防止ruleに、後から反証された利用者方向と法令・外部契約・security constraintの優先関係がなかった。
- 修正: hard constraintは打ち切りで上書きせず、同じ選好質問を再提示せずblockerを記録・報告し、代替方向も無断採用しない境界を追加した。
- Regression Scenario: `planning-orchestrator/explicit-dismissal-hard-constraint.yaml`

- 対象: `planning-orchestrator`、`feature-design`、Decision Policy
- 症状: FEAT-002の次のDesign QuestionをDecision Markdownへ記録せず、会話だけで選択肢を提示して利用者回答を待った。
- Root Cause: 回帰シナリオには承認待ちDecisionの配置期待があったが、共通PolicyとSkill本文に「質問前にcanonical Markdownへ記録する」順序、会話のみを禁止する規則、回答後の更新責務がなかった。
- 修正: 意味を決める質問のMarkdown先行記録をDecision Policyへ追加し、全Planning OwnerからPolicyを必読化した。Orchestratorの確認・提示順序、Feature DesignのDecision保存・確定更新、Technical Discoveryの実験questionと人間Decisionの分離を明記した。
- Regression Scenario: `planning-orchestrator/human-decision-markdown-first.yaml`、`feature-design/feature-local-decision-naming.yaml`、`initial-design/human-decision-markdown-first.yaml`

- 対象: `planning-orchestrator`
- 症状: Planningの内部規約は存在するが、利用者が何を依頼し、どの順序で議論・技術調査・承認へ進むかを読める入口がなかった。
- Root Cause: Orchestratorの開始手順が内部stateとOwner routingに偏り、利用者向け説明契約と明示Feature開始時のlegacy証跡の扱いを定義していなかった。
- 修正: `documents/README.md`を利用者向け正本として追加し、開始・再開時の説明項目と、無関係なlegacy証跡で議論を止めないrouting規則を追加した。
- Regression Scenario: `planning-orchestrator/user-facing-planning-entry.yaml`
