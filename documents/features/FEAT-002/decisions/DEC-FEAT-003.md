# DEC-FEAT-003 — Codex実行資格情報をGo Serverから分離する運用境界

状態: **置換済み（2026-08-22、DEC-FEAT-006およびDEC-ARCH-005）**

## 課題

現在のGo Serverは、PostgreSQL接続、Google OAuth client secret、CSRF保護鍵を同じ実行環境から読み取る。OSの通常の子process起動では、この環境と実効UIDが継承されるため、既存の「専用service accountのapp-server実行環境だけがCodex認証を扱う」という記述だけでは、子processにアプリ秘密を渡さないことも、Go ServerにCodex認証を読ませないことも保証できない。

このDecisionはCodexアカウントの発行・権限・課金主体を決めない。ServerとCodex実行環境をどのOS/プロセス境界で分離するかだけを決める。

2026-08-22に[DEC-FEAT-006](DEC-FEAT-006.md)と[DEC-ARCH-005](../../../design/decisions/DEC-ARCH-005.md)が、broker専用の共有credential配備、管理UIからのdevice-auth control-plane、Backend/brokerの別containerを承認した。別OS service accountとsame-host IPCはDockerのsecret mount、container lifecycle、内部通信を規定しないため、本Decisionの選択肢Aは新規実装の前提として用いない。秘密の双方向非露出、brokerだけがapp-server子processを所有するという目的はこれらのDecisionへ引き継ぐ。

## 選択肢

### A. 専用service accountのローカル実行brokerを設ける

- Go Serverとは異なるOS service accountで、Codex認証情報、Codex用home、空workdir、app-server子processを所有する実行brokerを運用する。
- Go Serverは、認可済みの生成入力だけをprivate local IPCでbrokerへ渡す。brokerは固定実行可能ファイル・固定argv・allowlistした最小環境だけでapp-serverを起動し、HTML本文または安全な失敗分類だけを返す。
- Google OAuth client secret、PostgreSQL接続文字列、CSRF保護鍵、管理session情報はbrokerの環境、workdir、IPC payloadへ渡さない。Codex認証情報はGo Serverの環境、設定、ログ、DB、Browserへ渡さない。
- IPC endpointは同一hostのprivate endpointとし、OS所有者・modeでGo Serverだけをclientとして許可する。brokerは外部networkからlistenせず、任意command・argv・cwd・環境・認証pathをclientに指定させない。
- brokerが実行可能ファイルとworkdirを起動時に検証し、Backendは[Backend–broker mTLS channel](../design/backend-broker-mtls-channel.md)のendpoint・server identity・TLS素材参照だけを起動時に検証する。これはDEC-FEAT-002の「Go Serverが実行可能ファイルとworkdirを直接検証する」配置を置き換えるが、固定argvとfail-fastの不変条件は維持する。

### B. Go Serverが固定の権限昇格wrapperを直接起動する

- Go Serverは固定pathのwrapperだけを起動し、wrapperが別service accountへ切り替えてCodex認証を持つ最小環境でapp-serverを開始する。
- wrapperの権限、入力検証、process group、ログ、更新手順を別途運用・監査する。

## 推奨と根拠

当時、利用者は**Aを承認した。** ただしDocker配備を前提とする現在は、異なるOS identityとprivate IPCではsecret mount、container lifecycle、内部通信の隔離を規定できないため、Aは[DEC-FEAT-006](DEC-FEAT-006.md)、[DEC-ARCH-005](../../../design/decisions/DEC-ARCH-005.md)、[DEC-ARCH-006](../../../design/decisions/DEC-ARCH-006.md)の別container・broker専用credential・Docker内部TCP+mTLS境界へ置換された。Bを採用しない理由は維持する。

## 承認後の影響

- `CandidateGeneration`のCodex adapterはbroker clientとなり、brokerが子processとCodex認証を所有する。runtime設定、adapter契約、smoke test、運用配備はDEC-FEAT-006/DEC-ARCH-005のcontainer・broker専用volume・内部channel境界に従う。
- device-auth、broker専用volumeを介したlogin状態再利用、app-server起動の実現可能性は確認済みである。transportはDocker内部TCP+mTLSとし、外部非公開・Backend限定・credential非読取を[Backend–broker mTLS channel](../design/backend-broker-mtls-channel.md)に従って実装・受入確認する。通常CIは決定的test doubleを使い、実Codex認証情報を使わない。最小実生成と失効時fail-closedは実装受入で確認する。
