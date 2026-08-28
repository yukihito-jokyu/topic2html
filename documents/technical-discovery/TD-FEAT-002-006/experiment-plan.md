# TD-FEAT-002-006 実験計画

## 候補

| 候補 | 構成 | 予想される判定 |
| --- | --- | --- |
| A. 同一Backend containerのlocal child | Goと同じnetwork namespaceで`java -jar` | stdin・process制御は既存probe済みだが、CheckerもDB/LiteLLM向けnetworkを継承するためnetwork非到達を満たさない。 |
| B. 要求単位namespace wrapper | `unshare`/sandbox wrapperでnetwork namespaceを作ってchild起動 | UDS service不要だが、Backendへuser namespace/capability/seccomp緩和が必要なら棄却。 |
| C. networkなしvalidator sidecar + Unix domain socket | 起動時から`--network none`、read-only、cap dropした信頼済みsidecarが共有volumeのUDSだけで要求を受け、要求単位Nu childを起動 | Backendのnetwork/capabilityを増やさず隔離可能な本命。wrapperとUDS protocolの追加を要する。 |

## 最小probe

1. Docker/ColimaのLinux kernel/runtime versionと利用可能imageを記録する。
2. Bをdefault capability/seccompのcontainerで試し、network namespace作成可否を確認する。
3. Cを`--network none --read-only --cap-drop ALL --security-opt no-new-privileges`で起動し、共有volumeのUnix socketだけでclient→validator通信する。
4. validator内から外部TCP接続を試み、拒否を確認する。container inspectでnetwork、capability、Secret allowlist、mountを確認する。
5. 固定fixture相当のpayload、2並行、timeout childを通し、response、経過時間、child回収を確認する。

## 証拠

commandは既存`capture_command.py`または同等のexclusive-create evidenceで、argv、cwd、runtime、git revision、dirty/untracked、input/output checksum、exit、開始・終了時刻、identityを記録する。実Z.AI key、HTML本文、hostのSecretは保存・表示しない。

## 限界

local Colima Linuxはproduction hostingそのものではない。passしても、target hostingで同じnetwork-none、UDS volume、read-only、capability、resource制限が使えることをproduction gateで再確認する。
