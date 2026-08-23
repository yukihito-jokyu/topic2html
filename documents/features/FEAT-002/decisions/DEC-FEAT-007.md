# DEC-FEAT-007 — broker imageへ固定版Codex CLIを供給する方式

状態: **承認済み（L3、2026-08-22、選択肢A）**

## 課題

brokerはCodex CLIと`app-server`を専有し、固定argvで起動する承認済み設計である。一方、現行のbroker imageはGo brokerだけを含み、`/usr/local/bin/codex`を導入していない。このままでは設定済みの実行可能ファイルが存在せず、device authorization、login再検証、app-server readiness probe、生成のいずれも成立しない。

OpenAI公式のmacOS/Linux向けstandalone installerは`curl -fsSL https://chatgpt.com/codex/install.sh | sh`を案内する。しかし、この取得方法だけではimageに入るCLI version、取得物の完全性、Alpineとの実行互換性、build時network利用、更新の承認単位を固定できない。credential配備方式の問題ではなく、broker imageのソフトウェア供給・更新責任の問題である。

## 選択肢

### A. 承認済みの固定versionと完全性情報を使い、broker image buildで公式配布物を検証して導入する

- 運用者が更新ごとにCodex CLIのversion、対象OS/CPUの公式配布物、SHA-256等の完全性情報、対応するbase imageを明示して承認する。image buildは固定versionの配布物だけを取得し、完全性検証に成功した場合だけ導入する。
- 公式installerは、固定versionの配布物と検証値を選べることが公式に保証される場合にだけ利用できる。そうでなければinstaller scriptを直接実行せず、同じ公式配布元の固定artifactを取得・検証する。
- 現行Alpine baseで当該artifactの実行互換性を実証できない場合は、glibc互換の最小base imageへ変更する。導入後もbrokerは非root userで実行し、CLI実行可能ファイルはroot所有・非書込みとする。Codex home/credentialだけをbroker専用RW volumeに残す。
- build時networkは固定artifact取得に限定し、取得失敗・version不一致・checksum不一致・実行不可ではimage buildを失敗させる。`latest`へのfallback、起動時download、自動upgradeは行わない。

### B. build時に公式installerまたはpackage managerでlatestを取得する

- Dockerfile build時に`install.sh`、npm等でその時点のlatestを導入する。
- version pin、artifact checksum、更新差分の承認を要求しない。base image互換性はbuild時または実行時に判明する。

## 推奨と根拠

利用者は**Aを承認した。** brokerは認証済みsubscription credentialとapp-serverを隔離して所有するため、同じDockerfileから異なるCLIを再現性なく供給すると、認証・readiness・固定wireの受入結果を再現できない。固定artifactと検証値でimage内容を追跡可能にし、更新を明示承認にすると、CLI更新による認証挙動・app-server protocol・Linux互換性の変更を受入前に検出できる。

Bは導入を短くできるが、同一のsource revisionでも異なるCLIが入り得る。公式installerが利用可能であることはlatest取得を承認なしに許す根拠にはならないため、採用しない。

## 承認後の影響

- broker Dockerfileとdeployment manifestは、固定version、完全性検証、対象OS/CPU、非root実行、CLI binaryの非書込み、Codex homeのbroker専用RW volumeを満たす。credential、OAuth authorization code、access token、refresh tokenはimage layer、build arg、environment、ログへ入れない。
- CLI更新は、固定versionと完全性情報、base image互換性、app-server protocol/readiness、device authorization、失効時fail-closedを隔離環境で再検証する明示的な運用変更とする。自動更新・起動時更新は提供しない。
- CIは実credentialを使わず、固定versionが存在すること、checksum不一致・binary不在・非実行・root実行がimage buildまたは起動をfail-closedにすることを確認する。隔離実機のconformanceでは、固定されたCLIでlogin再検証、app-server readiness probe、最小生成を確認する。
- Google管理sessionとCodex identityを対応付けないこと、利用者がdevice authorizationを完了すること、credentialをbroker専用volumeだけに置くことは変更しない。

## 固定値を定める追加Decision

方式Aの具体的なrelease source、version、OS/CPU別artifact・SHA-256、Alpine/Go base image digest、build時検証、更新時の再承認は[DEC-FEAT-008](DEC-FEAT-008.md)に分離する。DEC-FEAT-007の選択肢Aは承認済みだが、正確な固定値はDEC-FEAT-008のL3承認待ちであり、その承認前にCLI供給実装を開始しない。

## 根拠

- 現行broker DockerfileにはCodex CLI導入がなく、`/usr/local/bin/codex`だけがdeployment設定で指定されている。
- [OpenAI Codex CLIの公式インストール案内](https://chatgpt.com/codex/install.sh)はstandalone installerを提供するが、固定version・checksum・container OS互換性・更新方針まではこのFeatureの契約として定義していない。
- [Codex app-server adapter](../design/codex-app-server-adapter.md)はbrokerだけが設定済みの実行可能ファイルを固定argvで起動することを、[Docker配備とCodex認証](../design/deployment-and-authentication.md)はbroker専用container/volume境界を定める。
