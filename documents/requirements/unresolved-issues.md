# 未解決事項

## 解決済みのL4判断

- Codex生成のDocker配備時の資格情報境界および管理UIからの対話認証は、`DEC-FEAT-006`、`DEC-ARCH-005`、`DEC-ARCH-008`で解決した。許可済み管理者は既存のGoogleメールアドレスによる認可で認証操作を行い、自身のCodex利用資格のあるChatGPT/Codex accountで外部device authorizationを完了する。topic2htmlは外部accountを本人照合・対応付けしない。GoogleログインcredentialはCodex credentialへ転用せず、brokerは現在の資格情報1組だけを扱う。

## 実装開始前に確認する技術的前提

- 許可済み管理者が開始した対話認証を、公式にサポートされたCodex/app-server認証方式で開始でき、Codex利用資格のあるChatGPT/Codex accountで完了後にapp-serverが認証済み状態を再利用できること。
- 認証済み状態とcredentialがbroker専用の永続領域だけに保存されること。

上記は責任主体の再判断ではなく、CON-007の実装前smokeを通過するための条件である。確認できない場合は推測したcredential形式、secret provider、transport、Browser callbackで代用せず、設計フェーズへ戻す。

## 実装完了・production有効化前に確認する技術的前提

- 外部device authorizationに必要な一時的な情報を、管理UIの画面メモリ以外のBrowser保存領域、Backend、PostgreSQL、ログ、fixtureへ保存・中継せずに認証完了を成立させられること。
- subscription loginを再利用したbrokerが、許可された生成要求に対して最小の実生成を実行できること。
- 生成実行環境の再作成、subscription失効、logout、認証の期限切れ、同時開始で、credentialを露出せず状態照合・監査・fail-closedが成立すること。
- Backend/broker channelが外部公開されず、許可されたBackendだけがcontrol-planeおよびdata-planeへ到達・認証できること。

この段階は実装開始を妨げないが、CON-007の実装後受入れ・conformanceを通過するまで、実装完了・production有効化にしてはならない。

ASM-001とASM-002はL2の追跡対象である。HTML検証方式、隔離機構、永続化技術、フレームワーク、Dockerのcontainer構成を含む配備詳細、本人確認プロトコルは、承認済みDecisionとCON-005からCON-007に反しない範囲でInitial Design以降に決める。
