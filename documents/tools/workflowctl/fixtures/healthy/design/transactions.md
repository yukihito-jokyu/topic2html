# Transaction Contracts

[contract:TX-T4-REQUEST-ONLY operations=OP-CREATE entities=generation_request]

`shutdown_rejected`では外部interactionがないため、attemptを追加せずrequestだけを終端化する。

[contract:TX-DELIVERY operations=OP-DELIVER entities=delivery_record]

配送記録は生成requestと独立して確定する。
