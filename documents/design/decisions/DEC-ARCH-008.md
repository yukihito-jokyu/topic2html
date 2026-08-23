# DEC-ARCH-008 — 外部device authorizationの本人照合を行わない境界

状態: **承認済み（L3、2026-08-22）**

## 課題

Googleでtopic2htmlへログインした許可済み管理者本人が、自身のCodex利用資格のあるChatGPT/Codex accountで外部device authorizationを完了する。この前提に対し、topic2htmlが外部accountの本人識別子を収集してGoogle管理者と照合・対応付ける必要があるかを決める。

## 判断

topic2htmlは外部ChatGPT/Codex accountの本人識別子を取得、保存、照合、対応付けしない。

Googleログインはtopic2html内の管理者認可だけに使う。Google login credential/sessionをCodex credentialへ転用せず、外部accountのメールアドレス、account ID、credential、認可code、refresh tokenをBrowser、Backend、PostgreSQL、ログ、fixtureへ出さない。

外部device authorizationが公式にサポートされた方式で完了し、broker専用永続volumeの認証状態をCodex app-serverが再利用できることだけを実装前smokeで確認する。認証不能・失効・brokerの認証状態を再検証できない場合は、`reauth_required`として生成を停止する。

## 影響

- FEAT-001は既存の許可メールと有効管理sessionによるcontrol-plane認可を維持する。
- FEAT-002は外部account識別子や本人照合結果をAPI、DB、監査、画面へ導入しない。
- 認証操作の監査には秘密情報を含めない。個人単位の追跡や保持期間の新設は、このDecisionの範囲外とする。
