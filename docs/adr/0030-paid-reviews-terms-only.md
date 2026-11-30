# 0030. Paid reviews: the organizer states the terms and pays outside peerview.it

Status: accepted

## Context
The founder asked whether an editor running peer review, as a small conference or journal would, can pay reviewers. Paying reviewers through peerview.it would mean taking money from organizers and paying it out to people. Paddle, the merchant of record (ADR 0026), is there to sell peerview.it's own credit to buyers, not to pay other people. Paying out would need another service and may bring identity checks and tax reporting duties for platforms, so it needs legal advice first. Most editors who pay reviewers already pay them by their own means; what they lack is a place to say so and to keep track.

## Decision
- **A round may say its reviews are paid.** In the round settings, under *Paid reviews*, the organizer may give a **fee per review** in euros and the **payment terms** (how and when she pays, up to 300 characters). No fee means the reviews are not paid; terms without a fee are refused. The fee is kept in integer euro cents, between €0.01 and €10,000. It is a stated amount, never a balance.
- **Reviewers see it before they start.** The invitation page and the invitation email state the fee and the terms, and say that the organizer pays directly and peerview.it does not handle the payment. Each card in *My reviews* shows *Paid review* with the fee.
- **The organizer marks each review paid.** Once a review is handed in, the round page offers **Mark paid** on its row; the mark records when, and can be taken back (**Not paid**). The reviewer sees *Marked paid* with the date on their card. The mark is the organizer's note, not a payment.
- **Authors never see the fee**, and nothing about it reaches the Reviews received page.
- **peerview.it never handles the money.** The terms page says so: the payment is between the organizer and the reviewer, and peerview.it is not a party to it.

## Consequences
- The fee applies to every review in the round. An editor who pays only outside reviewers, and not authors reviewing each other, says so in the terms; a fee per reviewer can come later.
- A review of the organizer's own work, whose reviewer she does not know (ADR 0029), cannot be marked paid.
- *Request a review* and the MCP tool do not offer a fee yet.
- Paying reviewers through peerview.it stays out of scope until legal advice says how. It would need a payout service other than Paddle.
