# DEC-FEAT-009 — broker imageの単一Linux architecture運用

状態: **承認済み（L3、2026-08-22）**

## 課題

[DEC-FEAT-008](DEC-FEAT-008.md)は`linux/amd64`と`linux/arm64`の二つを対象に固定した。しかし利用者は単一architecture運用を選択し、検証hostはApple Silicon Mac（`uname -m`が`arm64`、Docker contextはColima）である。二つのartifactとemulationを維持すると、対象外platformのbuild失敗を製品不具合と混同し、検証環境の再現性も下がる。

## 決定

- 配布・CI・隔離conformanceの対象は**`linux/arm64`だけ**とする。`linux/amd64`およびIntel Macは対象外であり、互換性を保証しない。
- Codex CLIは`rust-v0.149.0`（CLI version `0.149.0`）の`codex-aarch64-unknown-linux-musl.tar.gz`だけを用い、SHA-256 `1cc3eb4c2fbab048c8afae0bebb1e54745f88d91e5249a448765d34a2a2ba9bb`を解凍前に照合する。
- build baseは`golang:1.26.5-alpine@sha256:787328cefd7937073af18fc4b3a725f47e011ffdde9c2908239a25cae6b2f02b`、runtime baseは`alpine:3.21@sha256:1832327faf048390adc33852575d37c7ba155e064a339e78b9bd81983a8c7a00`に固定する。
- Dockerfileは`linux/arm64`だけを受理し、`TARGETOS`が`linux`でない場合、`TARGETARCH`が空・`arm64`以外の場合、または取得・checksum・version検証に失敗した場合はfail-closedとする。`amd64` artifact・base digestへのfallbackを持たない。
- CIは`linux/arm64`を実行できるnative executorでのみimage build、`codex --version`、credentialを使わない`codex app-server --stdio` probeを実行する。cross-platform build、QEMU emulation、Buildx multi-platform manifestの作成・検証は受入条件から外す。

## Apple Silicon Macでの検証契約

- 検証hostはmacOS arm64であることだけでは足りない。選択したDocker contextが`linux/arm64` containerを**native**に実行できることを、image build前に確認する。host CPU、Docker Serverのarchitecture、短命な`linux/arm64` Linux containerのarchitectureがいずれもarm64/aarch64として整合しなければ、検証を開始せずfail-closedとする。
- Apple Silicon Macでは、Docker DesktopまたはColimaのLinux VM内で`linux/arm64` containerを実行する。macOS binaryをimageへ混在させず、`--platform=linux/arm64`を明示してbuild・runの対象を固定する。
- これは単一platformのnative検証であり、macOS imageの配布やmacOS上でCodex CLIを直接実行する契約ではない。Intel Mac、`linux/amd64` runtime、emulationは同じ受入証跡の代替にしない。
- broker credentialは従来どおりbroker専用Docker volumeにのみ保存し、Mac hostのbind mount、Docker build context、image layer、build logへ渡さない。device authorizationと最小実生成は、native `linux/arm64` broker containerを使う隔離conformanceでのみ行う。

## DEC-FEAT-008との関係

DEC-FEAT-008の固定release、artifactをbuild時だけ取得する方式、解凍前checksum照合、固定version確認、root所有・broker非root、secret非露出、自動更新禁止は維持する。本Decisionは同Decisionの**対象architecture、対応artifact/base digest、CI・conformance対象**を置換する。DEC-FEAT-008にある`linux/amd64`値とmulti-arch受入条件は以後適用しない。

## 更新規則

release、asset URL、SHA-256、base digest、対象architecture、またはnative検証方式を変更する場合は、別のL3 Decision、独立design review、利用者承認を要する。変更後の全固定値、official source、Apple Silicon Macまたは後継targetでのnative build・version・app-server probe、隔離subscription conformanceへの影響をそのDecisionに記録する。

## 根拠

- 利用者は2026-08-22に「単一向けで良いです」とし、続けて「macで検証する際の考慮」を明示した。
- 現在の検証hostはApple Silicon Mac（`uname -m`が`arm64`）、Docker contextはColimaである。
- [OpenAI Codex GitHub Release `rust-v0.149.0`](https://github.com/openai/codex/releases/tag/rust-v0.149.0)のLinux arm64 musl assetをsourceとする。
- [DEC-FEAT-008](DEC-FEAT-008.md)の更新規則は対象architectureの変更を別L3 Decisionと定める。
