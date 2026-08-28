# TD-FEAT-002-006 結論

Outcome: **pass — networkなしvalidator sidecar + Unix domain socketを採用可能**

## Fact

- 現行案のようにBackendと同じcontainerでNu childを起動すると、childはBackendのnetwork namespaceを継承する。local childであることだけではDEC-ARCH-004のnetwork非到達を保証しない。
- Docker Engine 28.4.0、Linux 6.8.0、arm64で、`cap-drop ALL`と`no-new-privileges`を付けたcontainer内の`unshare --user --map-root-user --net`はexit 1、`Operation not permitted`となった。要求単位namespace方式は、Backend側のcapability/seccompを広げない制約と両立しなかった。
- `--network none`、read-only root、全capability削除、`no-new-privileges`、non-root UID/GID 65532、PID 128、memory 768 MiB、公開portなしのvalidator sidecarを起動できた。環境変数はbase JREのPATH/JAVA/localeだけで、アプリのSecretを注入しなかった。
- Backend相当clientとsidecarは共有volume上のUnix domain socketだけで通信した。1,048,560 byteのvalid HTML 2件を並行送信し、要求ごとに固定`vnu.jar` childがexit 0、同じJSON digest、stderr 0で約3.36秒以内に完了した。
- sidecar内から`1.1.1.1:53`への接続は`SocketException`で拒否された。timeout用childは強制停止後にwait済みとなった。
- Docker公式資料は`--network none`がcontainerのnetwork stackを隔離しloopbackだけを作ること、および`--cap-drop`でLinux capabilityを削除できることを説明している。

## Interpretation

候補Cの**networkなしvalidator sidecar + Unix domain socket**なら、Backendへcontainer runtime socketや`CAP_SYS_ADMIN`を渡さず、Checkerだけをnetworkから切り離せる。Nuの要求単位child、stdin、JSON、2並行、5秒timeoutという既存contractも維持できる。

したがって、production baselineは「Go Backendが直接Java childを起動する」から、「信頼済みBackend host上の専用validator sidecarへUDSで要求し、sidecarが要求単位Java childを起動する」へ変更する。TCP/HTTP listener、一時HTML file、Docker socket、shared remote checkerは使用しない。

## Limitation

- probeはColima上のLinuxであり、production hostingそのものではない。target hostingが`network none`相当、read-only root、capability削除、non-root、共有UDS volume、resource limit、固定image digestを提供することはproduction gateで再確認する。
- probe wrapperはarchitecture候補の実証用であり、そのまま製品codeとして採用しない。UDS wire、request size、concurrency、deadline、client disconnect、malformed request、readiness、shutdownをFeature Designで固定し、実装では同じfailure injectionを行う。
- 2並行時はDarwin直接childより遅い約3.36秒だったが、5秒hard timeout内だった。production architecture/CPUで余裕が不足する場合はresource配分またはtimeoutを再評価する。
- base imageとprobe imageは検証用である。製品imageはJRE、固定JAR、最小wrapperだけを含む再現可能buildとmanifest digestを別途固定する。

## Decision impact

- DEC-ARCH-004とtechnology constraintsをvalidator sidecar + UDSへ更新し、同一Backend containerの直接childをproduction候補から外す。
- FEAT-002のNu adapterをUDS client/sidecar wireへ変更し、sidecarだけが要求単位Nu childを所有する。
- target hosting上の同等隔離、image digest、CPU/memory、readiness/restartはproduction gateに残す。実Z.AI gateとは独立に確認する。
