# TD-FEAT-002-006 — Nu Checkerのproduction Linux network隔離

## Question

Go Backendが1 MiB以下のHTMLをNu HTML Checker 26.8.23へ渡すとき、Checkerへ外向きnetwork到達性とアプリのSecretを与えず、2並行・5秒timeout・process停止を満たすproduction Linux実行境界を、Backendへcontainer runtime socketを渡さずに構成できるか。

## 制約

- DEC-ARCH-004のnetwork非到達、Secret非注入、固定JAR/digestを維持する。
- HTMLは外部共有serviceへ送らない。
- Browser、生成HTML、LiteLLM、Z.AIからCheckerへ到達させない。
- Goの業務試行とChecker再検証contractを変えない。
- Backend containerへDocker/containerd socketや広いLinux capabilityを渡さない。

## Acceptance

1. Linux runtimeでChecker側のTCP/UDP egressが拒否されることを観測できる。
2. Backend相当clientから1 MiB以下payloadを渡し、要求ごとのNu childを実行できる。
3. 2要求を並行処理でき、5秒timeout時にchild processを停止・waitできる。
4. Checker runtimeへZ.AI/LiteLLM/PostgreSQL/session等のSecretを注入しない構成を固定できる。
5. Backendへruntime管理socketまたは`CAP_SYS_ADMIN`を渡さない。

## 棄却条件

- network非到達を運用ルールだけに依存し、runtimeで強制できない。
- 通信のためにTCP listener、公開port、container runtime socket、広いcapabilityが必要になる。
- 1 MiB、2並行、timeout/kill/waitの既存契約を満たせない。
