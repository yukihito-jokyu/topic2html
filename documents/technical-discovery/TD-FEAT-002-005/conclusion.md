# TD-FEAT-002-005 結論

Outcome: **pass — 要求単位local processを採用可能**

## Fact

- Nu HTML Checker 26.8.23、OpenJDK 25、darwin/arm64で、`vnu.jar`へstdinだけから4 KiB、256 KiB、1 MiBのvalid HTMLを渡した。すべてexit 0、JSON message 0件、stderr 0 byteで、308–396 msに完了した。
- 1 MiBのduplicate attributeを含むinvalid HTMLは414 ms、exit 1、JSON message 1件となり、valid結果と区別できた。
- 1 MiB valid HTMLを2 processで並行実行した結果は514 msと540 msで、両方ともexit 0、同じ入力・出力digest、stderr 0 byteだった。
- 1 MiB検証へ50 ms deadlineを設定すると、processは起動後にwaitされ、53 msでtimeoutとなった。wait後に同じPIDの生存は検出されなかった。
- すべての検証は`-`を入力に指定し、file pathまたはURLをNuへ渡さなかった。一時fileもnetwork listenerも使用していない。
- Nu公式READMEはCLIとstandalone HTTP serviceの両方を提供する。standalone server manualのdocumented default bind addressは`0.0.0.0`であり、loopback限定にはsystem propertyの明示が必要である。

## Interpretation

1 MiB以下の生成HTMLを初期リリースで検証する限り、要求単位のlocal child processはAcceptanceを満たす。JVM起動を含めてもprobe最大540 msであり、NFR-006が完了時間を保証しない単一管理者向け初期構成では、常駐HTTP serviceのlistener、HTTP size/auth、readiness、再起動監視を追加する根拠はない。

FEAT-002はGo側で承認済みbyte上限を超える候補をNu起動前に`html_too_large`として不合格にし、上限内だけを`-Xmx256m`のNu child processへstdinで渡す。Nuのhard timeout時はprocessを停止して検証不能とし、DEC-FEAT-013の一時payloadから検証だけを再開する。process数は生成worker数以下へ制限し、NuへURLを渡さない。1 MiBは本probeで成立した上限候補であり、製品上の生成長さはDEC-FEAT-014で人間承認を得る。

## Limitation

- probeはdarwin/arm64とOpenJDK 25であり、production Linux/container、Java distribution、cgroup memory、read-only filesystem、network namespaceを検証していない。固定artifactをproduction相当containerで動かすpreflightを別途必須とする。
- `-Xmx256m`はJava heap上限であり、process全体のRSS上限を証明しない。container/process単位のmemory limitと、OOM時の検証不能写像が必要である。
- 1 MiB fixtureは単純なtext中心のHTMLであり、深いnesting、大量属性、CSSなどのworst-case parse costを網羅しない。timeoutとprocess memory limitを安全境界として維持する。
- 常駐serviceのthroughput優位性は測定していない。複数管理者、高頻度batch生成、process起動costが運用上問題になった場合に再評価する。
- LiteLLM 1.94.1の`zai/glm-5` metadataは最大128,000 output tokenを示すが、token数とUTF-8 byte数は一致しない。1 MiBはChecker能力を確認した候補であり、実Z.AI出力分布と品質はproduction gate待ちである。

## Decision impact

- FEAT-002のChecker adapterは要求単位local child process、stdin/stdout、JSON、固定argvをcontractとする。常駐HTTP serviceは初期リリースで採用しない。
- 要求単位local processは、少なくとも1 MiBまでの候補に採用可能である。生成HTMLのtoken/byte上限と超過時の製品挙動はDEC-FEAT-014で確定する。
- Nu timeout、起動失敗、OOM、不正JSONはHTML不合格ではなく検証不能とし、LLM業務試行を消費しない。
- Linux/containerで同じ上限、timeout、process停止、network非到達、resource制限が成立しない場合はTask化前のproduction preflightでblockする。

## 再現手順

```text
go run technical-discovery/TD-FEAT-002-005/probe/nu_boundary.go /path/to/pinned/vnu.jar
```

## 一次資料

- https://github.com/validator/validator/blob/main/README.md
- https://github.com/validator/validator/blob/main/docs/vnu-server.1.md
