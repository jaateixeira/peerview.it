# What peerview.it does today

**As of 4 December 2026.** This page lists what is built and tested, by who uses it. Each line names the decision record (ADR) that explains it; the [user manual](manuals/user-manual.md) says how to use it and the [deployment manual](manuals/deployment-manual.md) how to run it. Every feature here has an acceptance scenario in `tests/acceptance`. What is planned and not built is at the end.

## 1. Three people

Everything is done by an **organizer**, an **author** or a **reviewer** ([ADR 0017](adr/0017-actors-calls-and-invitations.md)). One person can be all three. A verified email address is the only requirement; a reviewer needs only the invitation link.

## 2. Ways to start

| Way | What it does | ADR |
|---|---|---|
| **Request a review** | One page: your work, the reviewers' email addresses, a due date. peerview.it makes the space, the call, the round and one personal invitation per reviewer. | [0018](adr/0018-request-a-review.md) |
| Before signing in | A visitor fills in Request a review first; the form and a file of up to 10 MB wait one hour while they sign in. | [0024](adr/0024-request-before-signing-in.md) |
| **Organize a review** | One page makes a call for authors with its link; authors hand in work, then the organizer opens a round. | [0034](adr/0034-two-ways-to-start.md) |
| From an AI assistant | An assistant prepares a request through the MCP service at `/mcp`; the person checks and sends it. | [0023](adr/0023-mcp-service-for-ai-assistants.md) |
| Share a link | An author or organizer shares one work, or a call, by link. | [0011](adr/0011-calls-submissions-revisions.md) |

Reviewers' addresses are typed, pasted or imported from a `.txt`, `.csv`, `.json` or `.xml` file, and checked while typing.

## 3. Kinds of work

Each kind is a plugin (`peerview.plugins`); the core never asks which kind it has.

| Kind | What an author gives | Limit | A comment is pinned to | ADR |
|---|---|---|---|---|
| Text | Pasted text or a text file | 10 MB | Selected words | [0011](adr/0011-calls-submissions-revisions.md), [0015](adr/0015-review-workspace.md) |
| PDF | A PDF file | 10 MB | An area of a page, or a whole page, drawn in the browser | [0032](adr/0032-pdf-annotations-in-the-browser.md) |
| Web page | The address of a public page; checked for reach, never copied | | The whole page | [0022](adr/0022-review-a-web-page.md) |
| Code | One source file, or a zip or tar of up to 2,000 files; shown one file at a time with coloured, numbered lines | 10 MB | A line, several lines, or a file | [0035](adr/0035-code-review.md) |
| Video | An MP4 (H.264) or a WebM; nothing is converted, and an `.avi` is refused with what to export | 95 MB; 500 MB a person | A moment or a stretch | [0037](adr/0037-video-review.md) |

Every kind also takes comments about the whole work. An author can hand in a new revision while the call is open; a review stays on the revision it was written for.

## 4. Reviewer

| Feature | ADR |
|---|---|
| Review from a personal invitation link with no account; join afterwards to keep the reviews. | [0020](adr/0020-review-without-an-account.md) |
| The work on the left, the questions on the right; everything saves as you write. | [0015](adr/0015-review-workspace.md) |
| A reviewing group writes one shared review; each edit is recorded and two people cannot overwrite each other. | [0015](adr/0015-review-workspace.md) |
| Questions of five kinds: a number, levels with descriptions, yes or no, free text, and a vote. | [0013](adr/0013-rubrics-criterion-plugins.md), [0036](adr/0036-statement-and-vote.md) |
| A final **statement and a vote** on a range the person asking sets (−2 to +2 unless changed). | [0036](adr/0036-statement-and-vote.md) |
| With no rubric, the comments are the review. | [0031](adr/0031-allocation-keeps-invited-reviewers.md) |
| Code: browse the files, comment on lines, download the code as a zip. | [0035](adr/0035-code-review.md) |
| Video: play, pause, step back and forward 5 seconds, **Comment at 1:23**, a stretch with **To** and **Now**, numbered marks on a line under the video. | [0037](adr/0037-video-review.md) |
| In a paid round, the fee and the terms show before starting, and later that the review was marked paid. | [0030](adr/0030-paid-reviews-terms-only.md) |

## 5. Author

| Feature | ADR |
|---|---|
| Read what your colleagues wrote about you, all at once after the reviews are due, as "Colleague A" unless the round names them; never what was written about others. | [0041](adr/0041-colleague-reviews.md) |
| Hand in work from a call's link, alone or for a group. | [0011](adr/0011-calls-submissions-revisions.md), [0017](adr/0017-actors-calls-and-invitations.md) |
| **Feedback received**: every released review, with the answers and each comment beside its place. One email per round when feedback is ready. | [0028](adr/0028-release-and-identity-mask.md) |
| See the comments on the work itself: on the PDF's pages, under the lines of code, as marks on the video. | [0032](adr/0032-pdf-annotations-in-the-browser.md), [0035](adr/0035-code-review.md), [0037](adr/0037-video-review.md) |
| When reviewers voted: every vote, the total and the average. | [0036](adr/0036-statement-and-vote.md) |
| Choose, in Request a review, whether reviewers see your name. | [0029](adr/0029-authors-choose-anonymity.md) |
| Decide whether reviewers may download your video. | [0037](adr/0037-video-review.md) |
| An email at least three days before a video is removed from the server, with a link to download it. The work, its reviews and its comments stay. | [0038](adr/0038-removing-videos.md) |

## 6. Organizer

| Feature | ADR |
|---|---|
| Organizations and spaces; members join by invite link with the roles the link gives; groups. | [0009](adr/0009-organizations-spaces-roles.md) |
| Calls for authors: public (a plain address) or protected (a link with a token that can be withdrawn). | [0017](adr/0017-actors-calls-and-invitations.md) |
| Rubrics: reusable, with templates, a preview, and a ready-made "statement and vote". | [0013](adr/0013-rubrics-criterion-plugins.md), [0036](adr/0036-statement-and-vote.md) |
| Rounds: opening and due time, anonymity, reviews per work, and when authors see the reviews. | [0014](adr/0014-review-rounds-and-allocation.md), [0028](adr/0028-release-and-identity-mask.md) |
| Allocation: random, round-robin or by hand. Nobody reviews their own or their group's work; the load is balanced; invited reviewers stay. | [0014](adr/0014-review-rounds-and-allocation.md), [0031](adr/0031-allocation-keeps-invited-reviewers.md) |
| Group work: each member reviews a number of other groups' works alone (the default), or each group writes one shared review. Members alone are spread across groups, and two groups do not review each other where that can be avoided. | [0040](adr/0040-members-review-other-groups-alone.md) |
| Colleague reviews: each member of a group reviews each colleague (contribution, communication, reliability, a comment, or questions of your own), anonymous to each other unless you name them. Scores per member, with the spread and who said what. | [0041](adr/0041-colleague-reviews.md) |
| Authors review each other (n:n), as in a conference, and outside reviewers can be invited too. | [0031](adr/0031-allocation-keeps-invited-reviewers.md) |
| One personal invitation per reviewer, emailed in the organizer's name or copied as a link. | [0017](adr/0017-actors-calls-and-invitations.md) |
| Progress: who handed in, who reviewed. | [0015](adr/0015-review-workspace.md) |
| Paid reviews, terms only: a fee per review and payment terms, shown to reviewers; **Mark paid**. peerview.it handles no money for this. | [0030](adr/0030-paid-reviews-terms-only.md) |
| Release: when all reviews are in or at the due time, as each is handed in, or when the organizer says. | [0028](adr/0028-release-and-identity-mask.md) |
| Keep a video on the server 30 more days, paid from credit by size (€0.10 for every started 10 MB). Only organizers pay; the author sees the day and a download, never a price. | [0039](adr/0039-paying-to-keep-a-video.md) |

## 7. Anonymity

Each round sets, in each direction, who sees whom: open, reviewers hidden (the default), authors hidden, or double-anonymous ([ADR 0004](adr/0004-party-anonymity-multitenancy.md), [0028](adr/0028-release-and-identity-mask.md)). Names are shown through one service, the IdentityMask, so a hidden party appears as "Anonymous author" or "Reviewer A" everywhere. Reviewers never get the author's file name. When authors are hidden, a PDF loses the names in its properties and code keeps only its files. A video is shown as it is.

## 8. AI reviews and credit

| Feature | ADR |
|---|---|
| Ask up to three AI models to review a text, a PDF or a web page (not code or video yet). Free small models run on peerview.it's own server (10 reviews a day each person). | [0025](adr/0025-ai-reviews.md) |
| Other models with the person's own key, used for one request and never stored, logged or shown; or paid from credit. | [0025](adr/0025-ai-reviews.md), [0026](adr/0026-credit-and-paddle.md) |
| Only the author and the organizers see AI reviews; reviewers never do. | [0025](adr/0025-ai-reviews.md) |
| Credit in euro packs, sold through Paddle; a refund within 30 days for any reason; every purchase, hold and refund listed. | [0026](adr/0026-credit-and-paddle.md) |
| The pages Pricing, Terms, Refunds, Privacy and Contact, linked from every page. | [0026](adr/0026-credit-and-paddle.md) |

## 9. Accounts, times and addresses

| Feature | ADR |
|---|---|
| Sign in with email and password, Google, Apple or HAKA; email verification. | [0007](adr/0007-identity-and-login.md), [0008](adr/0008-email-verification.md) |
| Times in each viewer's own zone; reviews due at 16:00 unless changed. | [0019](adr/0019-local-time-and-due-dates.md) |
| One brand and address, `peerview.it`; other names of the site lead to it. | [0021](adr/0021-site-addresses.md), [0027](adr/0027-brand-peerview-it.md) |
| Education words (course, teacher) through a preset; the core stays neutral. | [0016](adr/0016-common-vocabulary.md) |

## 10. For who runs a site

| Feature | ADR |
|---|---|
| One configuration file (TOML) or environment variables; secrets in files of their own. | [0010](adr/0010-configuration-file.md) |
| Debian and PostgreSQL in production; SQLite for development. Self-hosting is for experts and unsupported. | [0005](adr/0005-hosted-first-debian-only.md) |
| Valkey as a shared cache for several workers; a start summary that never shows a secret. | [0012](adr/0012-valkey-cache-loguru-rich.md) |
| Videos kept as files in `[storage] files_dir`, named by the SHA-256 of their bytes; everything else in the database. | [0037](adr/0037-video-review.md) |
| A daily command, `python -m peerview.remove_files`, removes video files some days after their review is over, by the rule in `[storage]`, after emailing the authors. `--dry-run` shows what it would do; `--keep` keeps one work's video longer. Off until the rule is set. | [0038](adr/0038-removing-videos.md) |

## 11. Not built yet

| Planned | Where it is written |
|---|---|
| Authors answer each review; reviewers of a later round see the earlier reviews (M6 step 2). | [PLAN.md](PLAN.md) |
| Export of scores as CSV (M7). | [PLAN.md](PLAN.md) |
| Usage shown in the account, and paying above the free limits (M8). | [PLAN.md](PLAN.md), [ADR 0005](adr/0005-hosted-first-debian-only.md) |
| Launch from Moodle with grades returned, LTI 1.3 (M9). | [PLAN.md](PLAN.md) |
| Code from a public git repository, and the changes between two versions. | [ADR 0035](adr/0035-code-review.md) |
| Converting `.avi` and other videos, videos over 95 MB, AI reviews of video. | [ADR 0037](adr/0037-video-review.md) |
| Paying for more than 500 MB of video a person, paying for several videos at once, and a summary for organizers of what is about to go. | [ADR 0039](adr/0039-paying-to-keep-a-video.md) |
| Export or deletion of a person's own data. | [User manual, section 10](manuals/user-manual.md) |
