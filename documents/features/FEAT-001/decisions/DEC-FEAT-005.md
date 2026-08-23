# DEC-FEAT-005 — Codex認証操作を許可する運用者の固定

状態: **Superseded（2026-08-22）**

## Supersededの理由

この提案は、Codex subscription認証control-planeを固定Google OIDC `sub` allowlistにより通常管理者から分離する案だった。その後、承認済み[DEC-ARCH-005](../../../design/decisions/DEC-ARCH-005.md)が、事前登録済みGoogleメールアドレスによる認可を通過したすべての管理者へ同control-planeを許可し、固定`sub` allowlistおよびGoogle identityとCodex/ChatGPT subscription identityの対応付けを設けないことを確定した。

したがって、この文書に記録した`OPERATOR_GOOGLE_SUBJECT_ALLOWLIST`、運用者ロール、`sub`による追加拒否、`sub`を監査主体として保存する案は実装対象ではない。現行の認可根拠、非露出、brokerの共有credential状態、single-flightおよびfail-closedはDEC-ARCH-005とFEAT-001/FEAT-002の詳細設計を正本とする。以下は判断経緯の保存であり、承認依頼・Task・implementation-readyの根拠に用いない。

## 課題

既存のFEAT-001は、検証済みGoogleメールアドレスが許可メールと一致する利用者を「管理者」として認可する。これは通常の管理操作には足りるが、運用者所有のChatGPT subscriptionをbrokerへ接続・失効させるCodex認証操作まで同じ権限で許可すると、通常管理者と高影響な資格情報操作の境界がない。

Codex device authenticationの開始、状態確認、logoutは、Browserへcredentialを渡さずbroker内部で完結するcontrol-plane操作である。この操作を許可する責任主体と、その本人確認結果を何で固定照合するかは、対象ユーザー・権限を決めるL4判断である。

## 提案する判断

通常管理者と運用者を分離する。通常管理者は既存どおり許可メールによる管理sessionを得られるが、Codex認証control-plane操作は実行できない。運用者は、通常管理者として有効なsessionを持ち、かつGoogle OIDCの検証済みで不変な`sub` claimがServer限定の許可リストに一致する者だけとする。

許可リストの論理設定識別子は`OPERATOR_GOOGLE_SUBJECT_ALLOWLIST`とする。値はGoogle OIDCの`sub`を一件以上列挙するServer限定設定であり、`cmd`だけが起動時に読取り、空値、形式不正、重複を拒否する。Frontend、handler、usecaseの公開入出力、broker、生成HTMLはこの設定値を読まない。

`sub`はGoogle OAuth Client内で安定する主体識別子であり、メールアドレス変更や表示名変更に依存しない。照合対象は、callbackで署名・issuer・audience・nonce・期限を検証済みのID Tokenに含まれる`sub`だけとする。メールアドレス、表示名、未検証claim、Browserから送られた値、cookie、URL parameterで運用者権限を判定してはならない。

## 選択肢

### A. Google OIDCの不変`sub`をServer限定許可リストと照合する（推奨）

Googleで本人確認済みの通常管理者sessionを前提とし、検証済みID Tokenの`sub`を`OPERATOR_GOOGLE_SUBJECT_ALLOWLIST`と完全一致で照合する。通常管理者と運用者を別権限として扱い、運用者だけがCodex device authentication開始、認証状態確認、logoutを実行できる。

メールアドレスの変更・表示変更に権限が追随せず、許可対象をServer運用設定だけで明示的に管理できる。認可の根拠と監査の主体を安定識別子で結び付けられる。

### B. 既存の許可メール一致だけでCodex認証操作も許可する

追加設定なしで既存管理者に操作を許可する。

通常管理とsubscription資格情報に影響する操作を分離できず、メールアドレス変更・再利用を運用者固定の根拠にしてしまうため採用しない。

### C. Browserで入力したメールアドレスまたは運用者フラグを照合する

画面入力・URL・local storageなどを使って運用者を指定する。

Browserが認可根拠を選べてしまい、改ざん・漏えい・監査不整合を防げないため採用しない。

### D. 共有された別password、API key、またはbroker credentialの有無で運用者を判定する

Google本人確認とは別の共有値・資格情報により許可する。

subscription資格情報の境界を拡大し、失効・rotation・監査の責任主体を曖昧にする。ユーザーが指定したsubscription経由の認証方針とも整合しないため採用しない。

## fail-closedと変更時の扱い

- `OPERATOR_GOOGLE_SUBJECT_ALLOWLIST`が未設定、空、形式不正、または重複を含む場合、Serverは運用者control-plane endpointを有効化せず起動を失敗させる。通常管理機能へ暗黙に降格して許可してはならない。
- 有効な管理sessionでも、検証済み`sub`が許可リストにない場合は、Codex認証開始・状態確認・logoutを拒否し、brokerへ要求しない。
- ID Token検証不能、`sub`欠落、sessionと照合した主体の対応を確認できない場合は、運用者権限を認めない。
- 許可リストを変更した場合は、Serverが新設定を起動時に再検証してから有効にする。対象`sub`を削除・置換した運用者の既存sessionは、次の運用者control-plane要求時に新設定へ再照合し、不一致なら直ちに拒否する。設定reloadや不整合を理由に旧許可を継続してはならない。
- 認可拒否・設定異常・監査記録不能時はdevice codeの発行・brokerへの接続・Codex状態変更を行わない。既存のbroker credentialを通常管理者に公開・破棄させない。

## 監査と非露出

運用者control-plane操作の監査は、実行を許可した検証済み`sub`を安定主体IDとして保持する。監査には操作種別、結果、時刻、対象環境、相関IDを保持し、Google access/refresh token、ID Token本文、OAuth code、device user code、verification URL、session cookie参照値、CSRF token、Codex credential、許可リスト全体は保持しない。

`sub`の許可リスト設定値、Google Client Secret、Google/Codex token、OAuth code、device user code、verification URL、session cookie参照値、CSRF token、broker credential、TLS鍵・証明書本文はBrowser、生成HTML、URL、Browser storage、通常のアプリケーションDB、通常ログ、監視イベント、fixtureへ出してはならない。`sub`そのものはBrowser・URL・ログへ出さず、上記の運用者監査記録に限りServer保護DBへ保存する。

## 運用手順

1. 配置運用責任者は、対象Googleアカウントの検証済みOIDC `sub`を安全な管理経路で取得する。メールアドレス・表示名から推測してはならない。
2. 環境ごとに`OPERATOR_GOOGLE_SUBJECT_ALLOWLIST`をServer限定Secret/configへ設定し、Google OAuth Clientのissuer・audience前提とともに変更管理する。値をリポジトリ、compose定義、画面、ログへ置かない。
3. Server起動時の形式検証と、許可対象でのGoogleログイン・運用者control-plane認可・監査記録を確認する。未許可の通常管理者が同操作を拒否されることも確認する。
4. 運用者交代・アカウント侵害・不要化時は、許可リストから対象`sub`を削除または置換してServerを再起動する。以後のcontrol-plane要求は拒否されることを確認する。必要なら別の許可済み運用者がbroker credentialをlogoutし、再認証する。

## 承認時に確定する影響

この提案を承認した場合に限り、Feature Designは次を詳細化する。

- Google本人確認portが検証済み`sub`を扱い、通常管理者と運用者の権限をServer内で分離する契約。
- 運用者sessionと操作監査における安定主体IDの保護記録、保存期間、アクセス境界。
- Codex control-plane endpointの認可順序、拒否時HTTP契約、CSRF、brokerへ要求を渡さないfail-closed条件。
- 設定の形式・起動時検証、許可リスト変更時の再照合、通常管理者拒否、監査非露出を含むunit/integration/HTTP/E2E検証。

承認前は、既存の許可メールによる単一管理者認可設計を変更せず、このDecisionを実装・Task・implementation-readyの根拠にしない。

## 承認依頼

**選択肢AをL4として承認するか決定してください。** 承認対象は、通常管理者と運用者の分離、Google OIDCの検証済み不変`sub`と`OPERATOR_GOOGLE_SUBJECT_ALLOWLIST`の完全一致による運用者固定、未設定・不一致・変更時のfail-closed、監査に限定した安定主体ID保存です。
