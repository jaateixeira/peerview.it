# Glossary: the words peerview.it uses

One concept, one word. Use these words in code, tests, docs, ADRs, issues and commit messages. The reasoning is in [ADR 0016](adr/0016-common-vocabulary.md). The list of review concepts it starts from is the standard literature vocabulary of peer, code and inspection review.

## How to use it

Every concept has up to three names:

| Layer | Where | Rule |
|---|---|---|
| **Core term** | code, tests, docs, ADRs | Domain-neutral. Always the word in the *Core term* column. |
| **Preset word** | what a user sees | Comes from the organization's preset (`Preset.word(concept)`). Education says *course* for Space and *assignment* for Call. Never hard-code it in a template or in `domain/`, `application/`, `plugins/`. |
| **Code name** | identifiers | The class or field in the *Code* column. Rename the code if the word changes. |

Status column:

- **Core**: built and in the code today.
- **Planned (Mn)**: designed, delivered by that milestone in [PLAN.md](PLAN.md).
- **Presentation**: shapes help text, templates and rubric templates. Not modelled.
- **Deferred**: out of year-1 scope (Education, text and PDF). The word is reserved so nobody invents another.
- **Avoid**: do not use for this concept, for the reason given.

## 1. Core nouns

| Core term | Meaning | Status | Code | Education says | Avoid |
|---|---|---|---|---|---|
| **Organization** | The tenant. Owns every row (`org_id`), the preset and billing. | Core | `Organization`, `OrgId` | school | tenant (in UI), account |
| **peerview.it** | The product, the site and the brand (ADR 0027). Written all lowercase with its `.it`, also at the start of a sentence; `peerview` where a dot cannot go (package, settings `PEERVIEW_*`, files). | Core | package `peerview` | (none) | Previewit (the old name), PeerView, Peerview, Peer View |
| **Space** | A place where a set of Members reviews each other's work. | Core | `Space`, `SpaceId` | course | project, class, workspace |
| **Review space** | The full name of a Space, not another concept. Use *Space* in code, tables and short docs; use *Review space* in prose where "space" alone is unclear, such as emails and the manual. Its Members are the people with a role in it: the organizer who created it, authors admitted through a call for authors and reviewers admitted through an Invitation. | Core (long form) | `Space` | course | project, class, workspace |
| **Member** | A user with one or more roles in a Space. A verified email is enough to be one. | Core | `SpaceMember` | participant | participant (outside Education), user (when a role matters) |
| **Party** | Someone or something that can author a Submission or write a Review: a user or a group. | Core | `Party`, `UserParty`, `GroupParty` | (none) | actor, principal |
| **Group** | A named set of Members in a Space that acts as one Party. | Core | `Group`, `GroupId` | (none) | team (reserved for the engineering preset's Space) |
| **Role** | One of the fixed roles in a Space: **organizer**, **author**, **reviewer**. A Member holds a set of them. **Auditor** is reserved (Deferred). Presets only rename them. | Core | `Role` | teacher, author, reviewer | preset-defined roles, assistant |
| **Organizer** | The role that calls for authors and calls for reviewers, builds rubrics, runs Rounds and reads everything. The Organization owner is organizer in every Space. | Core | `Role.ORGANIZER`, `Permission` | teacher | moderator, facilitator, chair (see section 5) |
| **Call** (for authors) | The Organizer's invitation to submit work, with a deadline, an artifact type and optionally a Rubric. Sent as a link. Access is **public** (plain URL) or **protected** (URL with a token). *Call* alone always means this one. | Core (access modes done) | `Call`, `CallId` | assignment | task, activity |
| **Call for reviewers** | The Organizer's invitation to review the submitted work of a Round: a set of Invitations. | Core | (a set of `Invitation`) | (none) | review assignment |
| **Invitation** | One personal link with a token for one invited reviewer (an email address), bound to that address, carrying the Submissions to review. peerview.it can email it with the organizer's cover letter, or the organizer sends the link. | Core | `Invitation` | (none) | invite (an invite adds a Member) |
| **Token** | The random secret in a link. At least 128 bits, one purpose, revocable. | Core (share links), Planned (C, D) | | | key, password |
| **Submission** | What a Party hands in to a Call. It is the **review unit**: one Submission is reviewed as a whole. | Core | `Submission` | (none) | work product, review object, review item, deliverable |
| **Revision** | A numbered, immutable version of a Submission. Reviews and Annotations are pinned to one Revision. | Core | `Revision` | (none) | version (ambiguous with `version` on a Review) |
| **Artifact** | The content of a Revision, of a type supplied by a plugin (text, PDF, web page). | Core | `Artifact`, `ArtifactType` | (none) | attachment |
| **Web page** | An artifact type: a public page given by its address. peerview.it checks it can reach it and keeps a record of what it found (title, description), not a copy; reviewers open the page itself and comment on the whole of it (ADR 0022). | Core | `WebPageArtifact` (`webpage`), `PageChecker`, `normalise_address` | (none) | link (a link is how peerview.it sends a call or Invitation), URL in user-facing text (say *address*) |
| **Review** | The reviewer Party's response to one Submission: answers to the Rubric plus Annotations. | Core | `Review` | (none) | feedback (that is what an author *receives*), evaluation |
| **Reviewer** / **Author** | Two roles (above) and, per task, two *relations* a Party has to a Submission. The same Party can be author of one Submission and reviewer of another. | Core | `ReviewTask.reviewer`, `Submission.author` | (none) | grader, evaluator, student author |
| **Guest reviewer** | A Reviewer who opened an Invitation without an account. peerview.it makes a user with no email or password for that one Invitation; the link brings the guest back. After the review, the guest is invited to **join** (choose a password) and keeps the reviews (ADR 0020). Not the `guest` flag of a call or Submission view, which means read-only access through a Share link. | Core | `User.is_guest`, `InvitationsService.start_as_guest` | (none) | anonymous user, temporary account |
| **Share link** | A link that gives access to one Call or Submission with minimal sign-up. The author is the sender; an Invitation is personal and bound to an email; a share link is not. | Core | `ShareLink` | (none) | invite (an invite adds a Member) |
| **Preset** | A bundle of vocabulary, roles, rubric templates and defaults for a kind of organization. | Core | `Preset` | (Education) | mode, template (a template is a Rubric template) |
| **Request a review** | The quick way to start: one page where a person adds a file, a web page's address or some text, and the reviewers' email addresses, and sends it out. It makes the Review space, call, Submission, Round and Invitations in one step (ADR 0018). | Core | `QuickReviewService`, `/review/new` | (none) | wizard, quick start, upload form |
| **Prepared request** | A *Request a review* form filled in and kept under a secret link until a person signs in, checks it and sends it; nothing is sent before. Two kinds: prepared by an AI assistant through the MCP service, kept 7 days (ADR 0023); filled in by a visitor before signing in, kept 1 hour with its file (ADR 0024). | Core | `PreparedRequest`, `PreparedRequestsService`, `/prepared/{token}` | (none) | draft (a draft is an unsubmitted Review) |
| **MCP service** | Where AI assistants connect to peerview.it, over the Model Context Protocol, at `/mcp`. Its one tool prepares a Prepared request (ADR 0023). | Core | `McpServer`, `prepare_review_request` | (none) | API, bot |
| **AI review** | Feedback on one Revision written by an AI model the author or an organizer chose. Not a Review: no Party writes it, it has no Rubric or Round, and only the author and the organizers see it, never reviewers (ADR 0025). | Core | `AiReview`, `AiReviewsService` | (none) | bot review, machine review, automatic review |
| **AI model** | One model an AI review can come from, as the catalogue describes it: its maker, the service that runs it, where it runs and its price. *Free* models run on peerview.it's own server; the others need the person's own key (ADR 0025). | Core | `ModelCard`, `models.toml` | (none) | AI reviewer (a reviewer is a person), bot, agent |
| **Key** | A person's secret for a model's service, used for one AI review request and never stored (ADR 0025). Not a Token. | Core | `AiChoice.key` | (none) | token (a Token is peerview.it's own secret in a link), password |
| **Credit** | Euros a person bought in packs through Paddle and spends on AI reviews when they give no key of their own. Kept as entries (purchase, refund, hold, release); the balance is their sum (ADR 0026). | Core | `CreditsService`, `CreditEntry` | (none) | tokens, coins, wallet, balance (the balance is only the sum) |
| **Credit pack** | One thing to buy: a whole number of euros of credit for that price, VAT included, as a Paddle price (ADR 0026). | Core | `CreditPack` | (none) | plan, subscription, bundle |
| **Review fee** | What a Round says each Review is paid, in euros, with its payment terms. The Organizer pays the reviewer outside peerview.it and marks each handed-in Review paid; peerview.it handles no money (ADR 0030). | Core | `ReviewRound.fee_cents`, `fee_terms`, `ReviewTask.paid_at`, `RoundsService.mark_paid` | (none) | honorarium, payout, payment (peerview.it makes none), bounty |
| **Merchant of record** | Who sells to the buyer, takes the payment, pays the tax and handles refunds: Paddle, for peerview.it's credit (ADR 0026). | Core | `PaddleNotifications` | (none) | payment provider (Paddle is more than that) |
| **General preset** | The preset used when a Review space is made by *Request a review*: it says *review space* and nothing from a school. | Core | `GENERAL` | (none) | default preset (Education stays the first preset) |

**The three processes** are the way to explain peerview.it. Each is a flow between the three roles:

1. **Organizing a call for authors**: the Organizer creates and sends a Call; Authors submit.
2. **Organizing peer review**: the Organizer builds a Rubric and a Round, allocates, sends a call for reviewers and follows progress.
3. **Reviewing by invitation**: a Reviewer opens an Invitation and reviews, with or without an account; a guest is invited to join afterwards (ADR 0020).

An **Auditor** (Deferred) will audit the review process: read-only over reviews, allocation and the edit trail.

## 2. Models of review (source section A)

| Core term | Meaning | Status | Code | Notes |
|---|---|---|---|---|
| **Review design** | The set of choices that organizes review on a Call: who reviews, the Review unit, the number of Reviews per Submission, Allocation, Anonymity, how reviewers and authors interact, the instrument (Rubric, Annotations), the number of Rounds and the outcome. A Preset supplies the defaults; the Organizer adjusts them per Round. | Core (partial) | Not an entity. Today: `ReviewRound.per_submission`, `strategy_key` and `anonymity_key`, plus the Call's Rubric. | The simplest design is review by Share link: one author, one reviewer, comments only. Ten designs from different industries are in [research/review-designs.md](research/review-designs.md). Avoid *configuration*, *setup*, *scheme* and *format* for this. |
| **Formative** / **Summative** | The *purpose* of a Round: help the author improve, or judge against a standard. | Deferred | (a future `purpose` on `ReviewRound`) | Education defaults to formative. Do not use as an anonymity or allocation setting. |
| **Anonymity** | Who may see whose identity, per direction, with a reveal time. | Core | `AnonymityPolicy`, `RevealAt` | Say *anonymous*, never *blind*. The literature has moved to *anonymous*, and *blind* is a disability metaphor. |
| **Single-anonymous** | One side is hidden. Two directions exist, so we name the hidden side: **reviewers hidden** (default) and **authors hidden**. | Core | preset keys `reviewers_hidden`, `authors_hidden` | Plain "single-anonymous" is ambiguous in a system where authors can also review. |
| **Double-anonymous** | Neither side sees the other. | Core | preset key `double_anonymous` | Was `double_blind` before ADR 0016. |
| **Open review** | Everyone sees everyone. | Core | preset key `open` | |
| **Conflict of interest** | An Organizer who is an author of a Submission sees its Reviews as its author does: released, under Pseudonyms, and not their tasks (ADR 0029). | Core | `IdentityMask.belongs`, `TaskView.own_work` | The general rule behind an author who organizes her own Request a review. |
| **Anonymous space** | A Space with a Round that hides authors from reviewers or reviewers from one another. People who do not manage its members see no member list and no organization name there (ADR 0029). | Core | `RoundsService.anonymous_spaces` | |
| **Pseudonym** | The name a hidden party goes by: **Anonymous author**, or **Reviewer A**, **Reviewer B**, ... for the reviewers of one Submission in one Round (ADR 0028). | Core | `IdentityMask`, `reviewer_pseudonym` | Stable within a Round. Not *alias* or *nickname*. |
| **Release** | When the handed-in Reviews of a Submission reach its authors, by the Round's **release rule**: when every Review is in or at the due time (default), as each is handed in, or when an Organizer releases them (ADR 0028). Once released, always released. | Core | `ReviewRound.release_key`, `released_at`, `FeedbackService` | Not *publish* (Calls are published) or *share*. |
| **Inspection** (formal review) | Structured review with roles, checklist, prescribed process and defect log. | Deferred | | Year 2, engineering and academic presets. Do not use "inspection" for ordinary review. |
| **Walkthrough**, **over-the-shoulder**, **pair review** | Synchronous, informal modes. | Avoid | | Out of scope. peerview.it is asynchronous. |

## 3. The object and scope of review (source section B)

| Core term | Meaning | Status | Code | Notes |
|---|---|---|---|---|
| **Submission** | See section 1. The thing under review. | Core | `Submission` | Prose may say "the work" informally. Never "work product", "review object" or "review item". |
| **Review unit** | The bounded slice a Round examines: one Submission. | Core | `Submission` | Not a separate entity. Smaller units give better feedback; advise organizers in help text. |
| **Scope** | What is in and out of bounds for reviewers, written by the organizer. | Core | `Call.description` | Free text for now. |
| **Coverage** | How much of the Submission the reviewer says they examined. | Deferred | (a future criterion type) | Needed so an author knows silence is not approval. |
| **Changeset size** | Size of a code change. | Deferred | | Code-review plugin, year 2. |
| **Entry criteria** / **reviewability** | When a Submission may be reviewed. | Core (partial) | `Call.published`, `Call.closes_at` | A Call must be published, and a Submission needs at least one Revision. |
| **Code** | A kind of work: source files, given as one file or a zip or tar archive, kept as peerview.it's own zip and shown one file at a time with coloured, numbered lines (ADR 0035). | Core | `CodeArtifact` (`peerview.plugins.code`), `code_lines` | Not *repository* (a source to copy from, planned), *patch* or *change* (the difference between two versions, planned). |
| **Part** | One piece of a work that is shown a piece at a time: a file of code. The addresses that serve a work's file serve one part with `?part=`. | Core | `HasParts`, `Part` | Not *page* (a PDF's pages are drawn in the browser) or *chunk*. |
| **Vote** | One number a Reviewer gives at the end of a Review, on a range the person asking set (suggested −2 to +2), whose two ends may say what they mean. A kind of Criterion. A round's votes are summed up for the Author and the Organizers: each vote, their total and their average (ADR 0036). It is advice: peerview.it decides nothing from it. | Core | `VoteCriterion` (`vote`), `VoteScale`, `Tallies` | Not *score* (what a rubric adds up), *grade*, *rating* or *approval*. |
| **Statement** | The few sentences a Reviewer writes to sum up a Review, asked together with a Vote by the ready-made rubric *Statement and vote* (ADR 0036). | Core | `statement_and_vote` | Not *verdict*, *decision* or *summary* (the line that sums up a round's votes). |
| **Finding** | A single issue a reviewer raises. | Avoid as a type | | Use **Annotation** (located) or an **Answer** to a criterion (general). *Review item* is avoided for the same reason: it could mean either. |
| **Video** | A kind of work: one MP4 (H.264) or WebM file of up to 95 MB, played by the browser's own player. Its file is a **kept file**; a comment is pinned to a **moment** or a **stretch** (ADR 0037). | Core | `VideoArtifact` (`peerview.plugins.video`), `video_time` | Not *clip*, *recording* or *media*. Nothing is converted: an `.avi` is refused in words. |
| **Kept file** | A large file of a work, kept on the server's disk instead of in the database, named by the SHA-256 of its bytes; the work holds only a note about it. Each person has an allowance of kept files, asked of `Entitlements` (ADR 0037). | Core | `KeepsFile`, `KeptFile`, `FileStore`, `kept_files`, `file_allowance` | Not *attachment*, *blob* or *upload* (an upload is what arrives; a kept file is what stays). |
| **Removal** | Taking a work's kept file off the server when its review is over, by the site's rule (`[storage]`), after a **notice**: an email to the work's authors some days before. The work, its reviews and its comments stay (ADR 0038). | Core | `RemovalRule`, `RemovalRecord`, `FileRemovalService`, `file_removals`, `python -m peerview.remove_files` | Not *deletion* (the work is not deleted), *retention*, *expiry* or *purge*. |
| **Keeping (a video longer)** | An organizer paying, from credit and by size, to move the day a work's video is removed 30 days on (ADR 0039). | Core | `KeepPrice`, `KeepingService`, `KeepOffer`, `CreditKind.KEEP`, `keep_cents_per_10mb` | Not *storage plan*, *subscription* (nothing renews) or *extension*. |
| **Colleague** | Another member of one's own Group. A **colleague review** is a Review about a colleague's part in the group's work, answered on the round's colleague questions (ADR 0041). | Core | `ReviewTask.subject`, `colleagues`, `colleague_rubric_id`, `colleagues_named`, `ColleagueFeedback`, `ColleagueScores` | Not *teammate* (*team* is reserved), *groupmate* or *peer* (every reviewer is a peer). Members read "Colleague A" unless the round names colleagues. |
| **Moment** | A time in a video, in seconds from its start, shown as a clock (*1:23*). A **stretch** runs from one moment to a later one (*1:23 to 1:40*). | Core | selector `at`, `to` | Not *timestamp* (that is when something happened), *timecode* or *marker*. |
| **Annotation** | A comment on one Revision: pinned to a place, with a selector defined by the artifact type (quote and offsets for text; page and area, as fractions of the page, for PDF, ADR 0032; file and first and last line for code, ADR 0035; a moment or a stretch for a video, ADR 0037), or about the whole work, with no selector (`kind = "whole"`, every artifact type, ADR 0022). Where it is pinned is named by the type (`NamesPlaces.place_of`: *Page 3, marked area*) and shown as a numbered **pin** on the page. | Core | `Annotation`, `WHOLE_WORK`, `pdf_area` | Not *highlight* or *sticky note*; *pin* is the drawn mark, not the comment. |

## 4. Standards and instruments (source section C)

| Core term | Meaning | Status | Code | Notes |
|---|---|---|---|---|
| **Rubric** | The list of Criteria a Call's reviewers answer. | Core | `Rubric` | **Analytic** = several Criteria. **Holistic** = one Criterion with levels. Same entity. |
| **Criterion** | One question in a Rubric, of a type supplied by a plugin (numeric, levels, yes/no, text). | Core | `Criterion`, `CriterionType` | |
| **Answer** | A reviewer's response to one Criterion. | Core | `Review.answers` | |
| **Checklist** | A Rubric made of yes/no Criteria. | Presentation | rubric template "Quick check" | A template name, not a type. |
| **Calibration** | Aligning reviewers before they review. | Deferred | | Year 2 academic preset. |

## 5. Roles and process discipline (source section D)

| Core term | Meaning | Status | Code | Notes |
|---|---|---|---|---|
| **Organizer** | See section 1. Leads the process: opens Rounds, allocates, reads everything. | Core | `Permission.ROUNDS_MANAGE` | *Moderator* and *facilitator* describe live meetings and are not used. *Chair* is reserved for the academic-venue preset. |
| **Recorder** (scribe) | One person who writes the group's response. | Deferred | | Today any Member of a reviewing Group may edit the shared Review, and `ReviewEdit` records who did. |
| **Author-as-observer** | The author listens and does not defend the work. | Presentation | | A norm for help text. In an asynchronous system it is enforced by release rules (ADR 0028): authors see Reviews only when released. |
| **Re-review** | A later Round on a newer Revision, which checks that earlier feedback was dealt with. | Core | `ReviewRound` (round 2 allocates against the then-latest Revisions) | Say *re-review*, not *reinspection* or *follow-up*. |

## 6. Feedback principles (source section E)

These are guidance for the words we write (help text, rubric templates, empty states), not entities in the model.

| Principle | Status | How it shows up |
|---|---|---|
| **Constructive feedback** | Presentation | Criterion prompts ask what to change, not only how good the work is. |
| **Specificity and actionability** | Presentation | Prefer Annotations (pinned to a place) over general comments. |
| **Focus on the work, not the author** | Presentation | Write prompts about the work ("Is it easy to follow?"), never about the person. Anonymity reinforces it. |
| **Balance of positive and negative** | Presentation | The Essay feedback template includes "What worked well?" next to the improvement prompts. |
| **Feedback sandwich** | Presentation | Not enforced. Mechanical praise is worse than none, so there is no required "positive" field. |

**Feedback** as a noun means what an author *receives*: the Reviews and Annotations released to them (the "Feedback received" page, ADR 0028). A reviewer writes a **Review**, never "gives feedback" in code.

## 7. Cognitive, social and ethical concepts (source section F)

| Core term | Meaning | Status | Code | Notes |
|---|---|---|---|---|
| **Conflict** | Two Slots whose sets of people overlap, so they may not be paired. Covers self-review and own-group review. | Core | `domain/allocation.py` | Only about allocation. |
| **Conflict of interest** (COI) | A *declared* stake in the outcome. Disclosure and recusal. | Deferred | | Year 2. When built it feeds allocation Conflicts. |
| **Edit conflict** | Two people saved the same Review from the same version. | Core | `EditConflict` | Was `ReviewConflict` before ADR 0016. Never plain "conflict". |
| **Reviewer bias** | Confirmation, preference and territorial bias. | Not modelled | | Mitigated by anonymity, rubrics and (later) calibration. |
| **Anonymity and accountability** | Anonymity protects candor, but the organizer can always see who wrote what. | Core | `AnonymityPolicy.reveal_at`, `ReviewEdit`, `IdentityMask` | Every display of a name goes through `IdentityMask` (ADR 0028). |
| **Psychological safety**, **group accountability** | Honest feedback without fear, and visible participation. | Presentation | `ReviewEdit` shows who edited a group Review | Help text only. |

## 8. Rounds, loops and lifecycle (source section G)

| Core term | Meaning | Status | Code | Notes |
|---|---|---|---|---|
| **Round** | One cycle of review on a Call: reviewers write Reviews. Numbered 1, 2, 3 per Call. Status (scheduled, open, closed) is computed from the clock. | Core | `ReviewRound`, `RoundStatus` | Say *Round*, not *iteration* or *cycle*. Its closing time is shown as **Reviews due**: a day and a time, 16:00 by default, in the viewer's time zone (ADR 0019). |
| **Reminder** | A message peerview.it sends before the Reviews are due. | Deferred (M8) | | On a paid plan the Organizer chooses when it goes out (ADR 0019). |
| **Review task** | One reviewer Party paired with one Submission, at a given Revision. | Core | `ReviewTask` | "Task" alone is not used. Users see "My reviews". |
| **Allocation** | Deciding which reviewers get which Submissions, honouring Conflicts and balancing load. | Core | `AllocationStrategy`, `Allocation`, `Slot` | Strategies: random, round-robin, manual, and for members of groups reviewing alone, spread across groups with no swaps (`across_groups`, ADR 0040). Allocation replaces only the pairs it made; reviewers added by hand or by Invitation stay and count (ADR 0031). **Never "assignment"**: Education calls a Call an *assignment*, and "assigning reviewers" would be ambiguous. The Education button reads "Allocate reviewers". |
| **Load balancing** | A property of an Allocation: loads differ by at most one when only authorship Conflicts exist. | Core | `balanced_assign`, `rebalance` | Not a feature name. |
| **Review loop** | Submit, review, revise, resubmit, re-review. | Presentation | | It is just consecutive Rounds on new Revisions. The stopping rule is the **Sign-off**. |
| **Resolution** | The author's response to an Annotation: *addressed*, *disputed*, *deferred* or *withdrawn*. | Planned (M6) | | Use these four words exactly. Ensures feedback is never silently ignored. |
| **Latency** / **turnaround** | Time from a Round opening to the first saved Review (latency) and to the Round closing (turnaround). | Deferred | | Analytics. Names fixed now. |
| **False positive** (noise) | A flagged non-issue. | Avoid as a field | | If measured, it will be a rating authors give a Review. No term chosen until then. |
| **Consensus review** | Reconciling divergent judgments before a decision. | Deferred | | Year 2. |
| **Sign-off** | Formally closing a Round and authorizing the next stage. Includes the academic **Decision**. | Deferred | | *Approval gate* is a synonym we do not use. |
| **Audit trail** | Who reviewed what, when, with what changes. | Core | `ReviewEdit` (table `review_edits`), append-only | |

## 9. Words that mean two things (read before you name anything)

| Word | In peerview.it | Not |
|---|---|---|
| **assignment** | Only the Education preset's word for a Call, shown to users. | Never in core code, docs or ADRs. Reviewer matching is **allocation**. |
| **conflict** | Allocation overlap (section 7). | An edit conflict is `EditConflict`. A conflict of interest is COI. |
| **version** | The counter on a Review used for edit conflicts. | Use **Revision** for versions of a Submission. |
| **review** | The noun: a Review entity. The verb *to review* is the activity. | *Round* is the cycle, *task* is the pairing. |
| **feedback** | What an author receives. | What a reviewer writes is a Review. |
| **item** | Nothing. | Avoid *review item* (finding or artifact?). |
| **blind** | Nothing. | Say anonymous. |
| **design** | A **Review design** (section 2): how review is organized. | The look of the product is *look and feel*. A formal review of an engineering design is an **Inspection**. |
| **member** / **participant** | Member in core, *participant* in Education. | |

## 10. Adding or changing a word

1. Check this page. If the concept exists, use its word.
2. If it is new, add it here in the same pull request, with a status and a code name.
3. If you rename something, rename code, tests and docs together. Record a notable rename in an ADR.
4. `tests/unit/test_vocabulary.py` fails the build when education words or *blind* appear in `domain/`, `application/`, `plugins/` or templates outside the preset files.
