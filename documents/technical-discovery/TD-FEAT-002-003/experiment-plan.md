# TD-FEAT-002-003 実験計画

## 仮説

- H1: LiteLLM Proxy 1.94.1は`zai/glm-5`を既知modelとして扱い、model metadataとtoken costを取得できる。
- H2: Proxyのmodel alias、client master key、`ZAI_API_KEY`を分離し、Go Backendはprovider credentialを知らずに呼び出せる。
- H3: Chat Completionsの非stream・streamは同じHTML本文へ正規化できる。
- H4: Go clientのcontext cancelはProxyからupstream HTTP requestへ伝播する。
- H5: GLM-5.1はZ.AIの現行defaultだが、LiteLLM 1.94.1のmodel metadataに未登録なら、初期採用modelは既知のGLM-5へ固定する方が安全である。
- H6: 実GLM API keyなしのfake upstreamではtransportを確定できるが、生成品質、実service error、課金・rate limitは確定できない。

## 候補

| 候補 | 期待 | 棄却条件 |
| --- | --- | --- |
| A. self-hosted LiteLLM Proxy + `zai/glm-5` | GoからOpenAI互換HTTP、Secret隔離、model metadata既知 | stream/cancel/auth分離が成立しない |
| B. LiteLLM Python SDK child process | Proxy listener不要 | Goとの独自IPC、lifetime、並列性、Secret境界が複雑になる |
| C. GoからZ.AI APIを直接利用 | runtimeがGoだけで完結 | LiteLLMを使う承認済み変更を満たさない |
| D. LiteLLM Proxy + `zai/glm-5.1` | Z.AI現行defaultを利用 | model metadata欠落でcost/context gateを固定できない |

## Probe

1. LiteLLM、Python、Go、OS/architecture、repository revision、dirty/untrackedを記録する。
2. LiteLLM 1.94.1で`zai/glm-5`と`zai/glm-5.1`のprovider解決、supported params、model metadataを比較する。
3. localhost fake Z.AI upstreamと、loopbackだけで待ち受けるLiteLLM Proxyを起動する。
4. 正しいProxy key、誤ったProxy key、非stream、streamをGo HTTP clientから実行する。
5. 進行中streamをGo contextでcancelし、fake upstreamのrequest contextがcancelされるか確認する。
6. fake upstreamの429、5xx、不正JSON、timeoutをProxy responseへ写像し、status/error本文の漏洩を確認する。
7. Proxy stdout/stderrのdigestと、fake Secret・prompt・HTML本文の有無だけを記録し、raw本文は保存しない。
8. 専用`ZAI_API_KEY`が利用可能な環境では、固定promptで完全HTML生成を最小回数実行し、Nu＋固有envelope検査へ通す。

## 判定

- fake upstreamで確定できるprotocol/auth/cancel/error事項を`fact`とする。
- 実GLMを使わない生成品質、料金、provider SLAを`limitation`とし、成功contractへ昇格させない。
- model metadata欠落をcustom値で無断補完せず、既知modelを選ぶか別Decisionへ送る。

## 証拠

- raw command、runtime、revision、input/output checksum、exit、時刻、実行identityを`evidence/runs/`へexclusive-createする。
- Secret、prompt全文、生成HTML全文、生provider errorは保存しない。assertion、status、digest、sizeだけを残す。
