# DEC-FEAT-008 — broker imageのCodex CLI固定供給値

状態: **承認済み（L3）**

## 課題

[DEC-FEAT-007](DEC-FEAT-007.md)で、broker imageには公式の固定artifactを完全性検証して導入する方式（選択肢A）を承認した。しかし方式だけでは、再現可能なimage buildに必要なrelease source、version、OS/CPU別artifactとSHA-256、base image digest、更新責任が確定しない。この未確定のままDockerfileへ委ねると、同じ設計から異なるCLIまたはbase imageが作られ得る。

## 推奨する運用契約

次の値をこのDecisionの承認後に固定する。値は公式GitHub ReleaseのassetとDocker Official Imageのplatform manifestに対応する。

| 対象 | 固定値 |
| --- | --- |
| Codex release | `rust-v0.149.0`（CLI version `0.149.0`） |
| `linux/amd64` artifact | `https://github.com/openai/codex/releases/download/rust-v0.149.0/codex-x86_64-unknown-linux-musl.tar.gz` |
| `linux/amd64` SHA-256 | `7368b2055ed02157fea2695bb9f5af3ee7b0e40c5a3bebc81dfc596704244cfd` |
| `linux/arm64` artifact | `https://github.com/openai/codex/releases/download/rust-v0.149.0/codex-aarch64-unknown-linux-musl.tar.gz` |
| `linux/arm64` SHA-256 | `1cc3eb4c2fbab048c8afae0bebb1e54745f88d91e5249a448765d34a2a2ba9bb` |
| runtime base (`linux/amd64`) | `alpine:3.21@sha256:f27cad9117495d32d067133afff942cb2dc745dfe9163e949f6bfe8a6a245339` |
| runtime base (`linux/arm64`) | `alpine:3.21@sha256:1832327faf048390adc33852575d37c7ba155e064a339e78b9bd81983a8c7a00` |
| build base (`linux/amd64`) | `golang:1.26.5-alpine@sha256:111d79159b2326f7e80c4a4706e1ba166acb0e2611df853955f3621828cd49e8` |
| build base (`linux/arm64`) | `golang:1.26.5-alpine@sha256:787328cefd7937073af18fc4b3a725f47e011ffdde9c2908239a25cae6b2f02b` |

musl artifactを用いるため、固定したAlpine runtime baseで実行する。対象外のOS/CPUはimage buildを失敗させ、別assetへの推測fallbackをしない。

## 実装契約

- multi-arch Dockerfileは`TARGETARCH`を`amd64`と`arm64`だけにallowlistし、各architectureに対応する上表のURL、SHA-256、build base digest、runtime base digestだけを選択する。未対応値、空値、余分な値はfail-closedとする。
- artifactは固定URLからbuild時にだけ取得する。download後、解凍前に期待SHA-256を`sha256sum -c`で照合する。照合、download、解凍、`codex --version`のいずれかが失敗したimage buildは失敗させる。
- `curl | sh`、公式installer scriptの直接実行、package managerによるlatest取得、`latest` tag、runtime download、起動時upgrade、checksumなしのartifact導入はすべて禁止する。
- Codex executableはimage layerでroot所有かつ非書込みとし、brokerは非rootで実行する。Codex homeとcredentialは従来どおりbroker専用RW volumeだけに置く。credentialその他のsecretをbuild arg、environment、image layer、build logへ入れない。
- CIは各対象architectureについてimage build、`codex --version`、credentialを使わない`codex app-server --stdio` probeを実行する。実accountを使うdevice authorization、login再検証、最小生成はCIとは隔離した既存conformance環境で確認する。

## 更新規則

Codex release、asset URL、SHA-256、runtime/build base digest、または対象architectureを変更する更新は、自動更新ではなく**別のL3 Decision**とする。そのDecisionには変更後の全固定値、公式source、互換性への影響、CIで各対象architectureのimage build・`codex --version`・app-server probeを再実行する受入条件を記録し、独立design reviewと利用者承認を経てから実装する。

## 承認の意味

DEC-FEAT-007の承認済み選択肢Aは「固定official artifactを完全性検証して供給する方式」の承認である。このDecisionは、その方式を実装できる正確な固定値と更新の運用契約を定める追加L3判断であり、**本Decisionが承認されるまでCodex CLI供給の実装を再開してはならない。**

## 根拠

- [OpenAI Codex GitHub Release `rust-v0.149.0`](https://github.com/openai/codex/releases/tag/rust-v0.149.0) のLinux musl assetをsourceとする。
- [OpenAI Codex repository](https://github.com/openai/codex) はstandalone配布とrelease sourceを提供するが、topic2htmlの対象platform、base digest、更新承認の単位は定義しないため、本Decisionで固定する。
- [DEC-FEAT-007](DEC-FEAT-007.md)の再現可能な固定artifact・完全性検証・非root実行・自動更新禁止の方針を具体化し、credential隔離の責務境界は変更しない。
