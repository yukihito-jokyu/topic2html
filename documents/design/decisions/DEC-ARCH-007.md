# DEC-ARCH-007 — Codex subscription認証監査の実行主体と同一人物性の記録

状態: **撤回（2026-08-22）**

## 撤回理由

このDecisionは、topic2htmlのGoogleログイン管理者と外部device authorizationを完了するChatGPT/Codex account利用者の同一人物性を、topic2htmlが技術的に検証・監査する前提で作成した。

利用者が明確にした前提は、開始した管理者本人が自身のChatGPT/Codex accountで認証を完了することであり、topic2htmlが外部accountの本人識別子を取得、保存、照合、対応付けることではない。よって、`authorized_session_id`、`identity_link_verification`、90日保持を新設する問題定義は不要である。

## 維持する境界

- 認証操作の監査には、credential、認可code、refresh token、verification URL、device user code、外部account識別子を含めない。
- Googleログインcredential/sessionをCodex credentialへ転用しない。
- brokerの認証状態は、broker専用永続volumeだけが扱う。

認証操作の安全な監査の具体的なevent項目と保持方針は、外部accountとの本人照合を前提にせず、FEAT-002で必要最小限に定義する。

## 後続

本人照合・対応付けを行わない境界は、承認済みの[DEC-ARCH-008](DEC-ARCH-008.md)を正本とする。
