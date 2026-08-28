# TD-FEAT-002-002 結論

Outcome: **decision_required**

後続決定: [DEC-FEAT-009](../../../features/FEAT-002/decisions/DEC-FEAT-009.md)で、生成基盤をLiteLLM Proxy経由のZ.AI GLMへ変更した。

## Fact

- Probe環境は`codex-cli 0.145.0`、Go 1.26.6、darwin/arm64、repository revision `5b6b87b87e925f3e82b19a3c920bbadbde2b282f`である。
- OpenAI公式資料は、app-serverを深い製品統合のinterfaceとして説明する一方、app-serverコマンドとWebSocket transportをexperimentalかつproduction workloadではunsupportedと明記し、job automationやCIにはCodex SDKを推奨している。
- stable schemaだけで`initialize`、`thread/start`、`thread/resume`、`turn/start`、`turn/interrupt`と、`turn/completed`を含む必要な通知を表現できる。version固定したstable v2 aggregate schemaのSHA-256は`9384f8510d827ea1c814d54a6e9723e0eb7a969763a6ec887dfa85a8530a32a3`である。
- fresh temporary Codex state、資格情報除外、stdio、analytics/apps/plugins/agents無効、read-only、approval neverでoffline handshakeに成功した。初期化前requestは`Not initialized`となり、初期化は成功した。
- 初回probeではfresh stateでも`remoteControl/status/changed`が端末名とinstallation IDをstdoutへ出した。`initialize.capabilities.optOutNotificationMethods`へ当該methodを明示すると通知を抑止できた。Browserへapp-server streamを透過公開してはならない。
- localhostのfake Responses APIを使う隔離probeで、`thread/start`から`turn/start`、stream通知、`turn/completed: completed`、agent message `MOCK_OK`の取得まで成功した。
- 同じfake providerで`turn/interrupt`を送ると、終端statusは`interrupted`となり、app-serverは進行中の上流HTTP requestをcancelした。
- 認証済みの実OpenAI model callは行っていない。専用API project/keyは提供されておらず、既存の個人ChatGPT stateを使う追加probeは認証済み通信と端末metadata送信のriskから安全レビューで停止した。

## Interpretation

- app-server 0.145.0のstdio protocolは、資格情報を持たない隔離環境で生成完了と論理中断を実装できるだけのruntime挙動を示した。Aについて実証したのはprotocol prototypeまでであり、Server専用credentialによる認証は実証していない。
- Bの個人ChatGPT login/state再利用は、個人account、端末設定、remote-control、識別metadataをServerへ混入させるため棄却する。CのBrowser loginは現行要件にない利用者account連携とtoken保管を追加するため棄却する。
- ただしAでも、OpenAI自身がapp-serverをproduction非サポートとしている事実は解消しない。runtime probeの成功は、互換性保証、security fix、upgrade path、production supportを代替しない。
- したがって、現行の「production生成基盤をCodex app-serverに固定する」制約のまま採用できるA/B/Cはない。Codex SDKもGo Backendとの接続、中断、再開、認証境界を未検証であり、直ちに採用できない。app-server固定制約を外してproduction-supported候補を比較検証するか、app-serverがproduction supportedになるまでFEAT-002を保留する必要がある。

## Limitation

- 実OpenAI APIに対する認証、課金、rate limit、model output、timeoutは未検証である。ただしproduction supportの棄却条件は公式資料だけで既に成立しており、実課金probeを追加しても覆らない。
- fake providerはResponses APIの正常streamとcancelを再現するが、実serviceの全event、error、retry、usage accountingを再現しない。
- process kill後のthread resume、schema upgrade互換性、長時間負荷は未検証である。production非採用の結論を覆さないため、現段階では追加probeしない。
- notification opt-outはapp-serverからclientへのfield出力を抑止するだけで、remote-controlや別の外部通信を停止するcontrolではない。prototypeでも不要機能停止、strict config、egress allowlistを別途強制する必要がある。
- localhost fake provider probeは外部APIを設定・利用していないが、OS/network layerで非loopback egressを遮断した証拠ではない。egress policyはproduction例外時の独立oracleが必要である。
- unsupported例外を選ぶ場合は、認証失効、rate limit、timeout、retry、usage、process kill後resume、遅延・二重終端、Backend adapterのallowlist写像をproduction gateとして追加検証する必要がある。
- app-serverのproduction support表記またはCodex SDKのGo Backend統合方法が将来変わった場合は再調査が必要である。

## Decision impact

認証方式A/B/Cからproduction採用品を選ぶことはできない。BとCは技術的不可能ではなくsecurity・scope policyにより候補外とし、Aは資格情報なしprotocol prototypeだけが成立したものとする。FEAT-002のproduction設計は、次のL3判断まで進めない。

1. Codex app-server固定制約を外し、production-supported候補の比較調査を承認する（推奨）。Codex SDKは比較候補の一つであり、採用前に別Technical Discoveryを行う。
2. app-serverがproduction supportedになるまでFEAT-002を保留する。
3. unsupportedであることを承知してapp-serverをproduction採用する。この案は、明示された非サポートriskとprojectのproduction品質基準に反するため推奨しない。

## 一次資料

- OpenAI App Server: https://learn.chatgpt.com/docs/app-server
- OpenAI Authentication: https://learn.chatgpt.com/docs/auth
- OpenAI Codex environment variables: https://learn.chatgpt.com/docs/config-file/environment-variables
- OpenAI Codex configuration reference: https://learn.chatgpt.com/docs/config-file/config-reference
- OpenAI Codex SDK: https://learn.chatgpt.com/docs/codex-sdk
- OpenAI Responses API: https://developers.openai.com/api/reference/typescript/resources/beta/subresources/responses/methods/create
