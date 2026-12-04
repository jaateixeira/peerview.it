# 0039. Paying to keep a video longer, by size, from credit

Status: accepted (2026-12-04). Builds on ADR 0038 (removal) and ADR 0026 (credit).

## Context
Videos are removed some days after their review is over, after an email to their authors (ADR 0038). The founder wants people to be able to pay to keep a video on peerview.it instead. Until now an organizer had to write to the site's operator, who ran a command.

The founder chose (2026-12-04):
- The price goes **by size**: **€0.10 for every started 10 MB, for 30 days**. A full 95 MB video costs €1.00.
- **Only organizers pay.** Students and reviewers never pay (ADR 0005). Someone who used Request a review is the organizer of their own review space.
- **30 days each time.** One button; press it again later for 30 more.

## Decision
- **The price is a setting**, `[storage] keep_cents_per_10mb` (0 or absent: paying is off). Money stays in whole euro cents. It counts the files a work still has on the server; the same file in two revisions counts once.
- **Paying needs three things on a site:** the removal rule (ADR 0038), credit (ADR 0026) and the price. Without any of them nothing is offered and the email keeps saying an organizer can ask the operator.
- **The work's page shows the day.** The author and the organizers see "This video stays on peerview.it until …" on the work's page as soon as the rule gives it a day. Reviewers and people with a share link do not.
- **An organizer sees the button** *Keep 30 more days for €1.00*, with their credit. Pressing it takes the price from their credit and moves the work's day 30 days on, counted from the day it would have gone (so paying early loses nothing), or from today if that day has passed. A notice already sent is withdrawn; a fresh email comes 3 days before the new day.
- **An author who is not an organizer** sees the day, the download and the sentence that an organizer of the review space can keep it longer. No price and no button.
- **Credit is spent with one new kind of entry, `keep`**, whose reference is the work and the new day, so pressing twice, or sending the form twice, pays once. Too little credit: nothing is taken and the page offers to buy credit.
- **The email** names the price and the work's page when paying is on.
- **The Pricing page** gets a part "Keeping a video", in the site's own numbers, and the Terms say that credit also pays for this. The Privacy page adds that an organizer can keep a video longer.

## Consequences
- **A refund can take back credit already spent on keeping.** As with AI reviews (ADR 0026) the balance then goes below zero; the video stays for the days already paid.
- **No money back for unused days.** If a new round opens, or the video is replaced, the paid days are not returned. The Terms say so.
- **Paying does not lift the 500 MB a person may keep** (ADR 0037); that needs its own step.
- **The operator's command stays** (`--keep … --until …`), for cases outside the rule.
- **Not in this step:** paying for several works at once, paying automatically each month, a summary for organizers of what is about to go.
