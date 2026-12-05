# peerview.it — Project Plan

A fast, friendly, open-source peer-review system for **any organization** that wants work reviewed by peers: universities, journals and conferences, engineering teams, companies, NGOs, communities. Individuals review individuals, groups review individuals, individuals review groups, groups review groups. Reviewers comment directly on free text or PDFs and score against criteria. Other artifact types (code, Jira documentation, 3D models, video, …) arrive as plugins.

Education (students reviewing students) is the first *preset*, not a baked-in assumption. The core knows only Organizations, Spaces, Parties and Reviews.

Stack: Python · FastAPI · Jinja2 · HTMX · server-rendered, no SPA.

Business context and founder decisions: [`docs/business/`](business/README.md). Hosted-first and Debian-only: [ADR 0005](adr/0005-hosted-first-debian-only.md).

**ASAP:** the ordered actions to go live with credit through Paddle are in [`docs/business/actions-now.md`](business/actions-now.md), each a GitHub issue in the *Go live* milestone. The brand is peerview.it everywhere ([ADR 0027](adr/0027-brand-peerview-it.md)).

---

## 1. Principles

1. **Domain first.** Rules about reviews, groups, allocation and anonymity live in pure Python with no FastAPI, SQL or HTTP imports. They are unit-testable in milliseconds.
2. **Hexagonal (ports & adapters) modular monolith.** One deployable, strict internal boundaries. No microservices.
3. **Boundaries are enforced by tooling, not goodwill.** `import-linter` fails CI if `domain` imports `adapters`.
4. **Hypermedia over JSON.** The server returns HTML fragments; HTMX swaps them. JS is tiny, optional, progressive.
5. **Everything extensible is a plugin from day one**, including the built-in text and PDF types (we eat our own dog food).
6. **Tests before features.** Each milestone ends with passing unit, integration and acceptance tests.
7. **Fast is a feature with a budget** (see §7), checked in CI.
8. **Privacy by design.** Anonymity leaks (names in filenames, PDF metadata, URLs) are a tested requirement, not an afterthought. GDPR applies.

---

## 2. Domain model

Key idea: a **Party** is either a User or a Group. That one abstraction makes all four review directions work with no special cases.

```
Organization (tenant) ──< Member(user, org_role)
Organization ──< Space            # a course, a thesis seminar, a conference track, a journal issue, a team
Space ──< Membership(user, roles ⊆ {organizer, author, reviewer})   # auditor reserved (ADR 0017)
Space ──< Group ──< GroupMembership(user)
Space ──< Call                    # call for authors: public URL or URL with token
ReviewRound ──< Invitation(email, token, tasks)       # call for reviewers: one personal link per reviewer
Call ──1 Rubric ──< Criterion
Call ──< Submission(author: Party, artifact)
Submission ──< Revision(n, artifact_version)          # same work, improved between rounds
Call ──< ReviewRound(n, opens, closes, targets_revision, anonymity_policy, allocation_strategy)
ReviewRound ──< ReviewTask(reviewer: Party, target: Submission, conflicts checked)
ReviewTask ──1 Review ──< CriterionScore(criterion, score, comment)
Review ──< Annotation(selector, body)
Submission ──< AuthorResponse(round, per-review reply)  # rebuttal / revision notes
Call ──< Decision(submission, outcome, by: chair)       # optional, for papers
```

| Concept | Notes |
|---|---|
| **Party** | `UserParty(user_id)` or `GroupParty(group_id)`. Used as submission author *and* reviewer. |
| **Artifact** | Content under review. Type-specific (`text`, `pdf`, later `code`, …) via plugin. Immutable versions, so annotations never drift. |
| **Annotation** | One model, polymorphic *selector* (W3C Web Annotation style): text = quote + offset; PDF = page + normalized rects; code = file + line range. |
| **Rubric / Criterion** | Reusable. Scale types: numeric, levels (e.g. 1–4 with descriptors), yes/no, free text. Optional weights. |
| **ReviewRound** | Deadline, target revision, `AnonymityPolicy`, allocation strategy, release rule. |
| **Group review** | One shared Review per reviewing group. Any member can edit (optimistic version check); each edit is attributed in an audit trail. Live co-editing is post-MVP. |
| **Allocation** | Pure function `(submissions, reviewers, constraints) → tasks`. Constraints: no self-review, no own group, N reviews each, balanced load. Strategies: random, round-robin, manual. |

### 2.1 Cardinality: 1:n and n:n

A `ReviewTask` links one reviewer **Party** to one **Submission**. Cardinality is entirely a matter of *allocation*:

| Pattern | Example |
|---|---|
| 1 → 1 | Student reviews one peer |
| 1 → n | Student reviews 3 peers; a teacher reviews all |
| n → 1 | 3 reviewers per paper |
| n → n | Every reviewer gets k submissions, every submission gets k reviewers |
| Group ↔ Group, Group ↔ Student, Student ↔ Group | Any Party on either side |

Nothing in the domain assumes one direction or a fixed ratio. Allocation strategies are pure functions, property-tested for invariants (no self/own-group review, no conflicts of interest, balanced load, exact review count).

### 2.2 Anonymity as a policy, not a mode

Instead of fixed modes, a round carries an `AnonymityPolicy` with independent directions:

- `author_visible_to_reviewer` (false → double-anonymous)
- `reviewer_visible_to_author` (false → single-anonymous, authors don't know reviewers)
- `reviewer_visible_to_other_reviewers`
- `reveal_after` (never / round close / decision)

This covers open, single-anonymous in **either** direction, and double-anonymous, with presets for each. A single **IdentityMask** service is the only code allowed to turn a Party into a display name, so every template and API goes through it. Pseudonyms are stable within a round ("Reviewer B") so discussions stay coherent. Leak tests cover filenames, PDF/Office metadata, URLs, timing and exports.

### 2.3 Rounds and revisions

A `Submission` has ordered `Revision`s. `ReviewRound n` targets a specific revision; reviewers in round 2 see the previous reviews, the author's response and a diff/changes summary (plugin-provided where the artifact type can diff). Rounds are unbounded (1, 2, 3, …). Annotations are pinned to a revision, so they never drift.

### 2.4 Academic papers (year-2 preset)

A `Space` can be configured as a venue (conference track or journal). That adds, as optional features rather than core assumptions:

- reviewer bidding / expertise tags and **conflict-of-interest** declarations used by allocation
- structured review forms (summary, strengths, weaknesses, confidence score)
- author response / rebuttal phase and chair **Decision** with notification
- BibTeX/DOI metadata on submissions

### 2.5 Domain-neutral core, presets on top

The core never says "student", "teacher" or "course". It uses **Space**, **Member**, **Party**, **Call**, **Submission**, **Review**. Every word is defined in the [glossary](glossary.md). A **Preset** supplies vocabulary, default roles, rubric templates and workflow defaults:

| Preset | Space is a… | Roles | Typical defaults |
|---|---|---|---|
| Education | Course | organizer = teacher, author, reviewer | Peer-to-peer, groups, single-anonymous, 2–3 reviews each |
| Academic venue | Conference track / journal | chair, reviewer, author | Double-anonymous, COI checks, rebuttal, decisions |
| Engineering team | Project / repo | lead, engineer | Open review, code/doc plugins, 1–2 reviewers |
| Company / generic | Team / programme | admin, member | Configurable |

The three roles (organizer, author, reviewer) are fixed in the core (ADR 0017); a preset only renames them. Labels come from the preset's translation catalogue, so an organization can rename anything ("Reviewer" → "Peer", "Call" → "Assignment").

### 2.6 Actors, calls and key processes (ADR 0017)

Three actors, one fixed role each in a Space. A Member can hold several, and only a verified email is needed to take part, wherever the person works. An invited reviewer needs only the link and is invited to join after reviewing (ADR 0020).

| Actor | Does | Receives |
|---|---|---|
| **Organizer** | Calls for authors, calls for reviewers, builds rubrics, runs rounds, releases feedback | Everything |
| **Author** | Submits items (artifacts) to a call, revises, reads and answers feedback | A call link |
| **Reviewer** | Reviews the work of authors | An invitation link |

An **Auditor** (audits the review process, read-only) is reserved for later.

Calls travel as URL links with tokens:

- **Call for authors.** The call's own URL. **Public:** the plain URL accepts submissions. **Protected:** only the URL with the call's token does. The organizer can revoke or replace the token. Neither is listed in a directory.
- **Call for reviewers.** A personal **Invitation** per reviewer: its own token, bound to the invited email, carrying the submissions to review.

The three key processes:

1. **Organizing a call for authors.** Create a space, create the call (instructions, artifact type, deadline, access mode), publish, send the link, follow who has submitted.
2. **Organizing peer review of the items.** Build a rubric, configure a round (reviews per submission, anonymity, allocation, window), pick the reviewers, allocate, send the call for reviewers, follow progress, release feedback, run further rounds.
3. **Reviewing work by invitation.** Open the invitation (no account needed), see the allocated work, review it (comments and scores), submit, and join peerview.it afterwards if you like (ADR 0020).

### 2.7 Multi-tenancy and hosting

- `Organization` is the tenant. Every tenant-owned row carries `org_id`, enforced in the repository layer and tested (cross-tenant access tests are mandatory).
- **Hosted mode is the product:** many organizations, free tier with quotas. **Self-hosted mode:** single organization, no billing; expert-only and unsupported (Debian Linux, PostgreSQL; ADR 0005).
- An `Entitlements` port decides limits. Free tier: 50 MB of storage and 100 shares per user; the organizer pays above that; students and reviewers never pay. The domain asks "is this allowed?", never "which plan?". Billing (Stripe etc.) is an adapter, off by default.
- Per-tenant branding, per-tenant retention and data export/deletion for GDPR.

---

## 3. Architecture

```
peerview/
├─ src/peerview/
│  ├─ domain/          # entities, value objects, domain services. PURE PYTHON
│  ├─ application/     # use cases (commands/queries), ports (Protocols)
│  ├─ adapters/
│  │   ├─ web/         # FastAPI routers, Jinja2 templates, HTMX fragments, static
│  │   ├─ persistence/ # SQLAlchemy repos, Alembic migrations, unit of work
│  │   ├─ storage/     # file storage port: local FS now, S3 later
│  │   ├─ auth/        # local password (argon2) now; OIDC/LTI later
│  │   └─ notify/      # email, in-app
│  ├─ plugins/         # pluggy hookspecs + built-ins: text, pdf
│  └─ bootstrap.py     # composition root: wires adapters to ports
├─ tests/
│  ├─ unit/            # domain + application, in-memory fakes, no I/O
│  ├─ integration/     # repos vs real DB, routers via httpx
│  ├─ contract/        # one suite run against in-memory AND SQL adapters
│  └─ acceptance/      # Playwright, full browser
├─ docs/               # PLAN.md, ADRs, plugin guide
└─ pyproject.toml, CLAUDE.md, .github/
```

Dependency rule: `adapters → application → domain`. Never the reverse.

**Technology choices**

| Concern | Choice | Why |
|---|---|---|
| Packaging/env | `uv` | Fast, reproducible lockfile |
| DB | SQLAlchemy 2.0 + Alembic; PostgreSQL is the only supported production database; SQLite for local development and fast tests | Easy contributor setup, one production stack |
| Cache | **Valkey** for the hottest reads (the signed-in user on every request); an in-process cache when none is configured; a down cache behaves as empty (ADR 0012) | Fast entry into the system without making the cache a dependency |
| Logs and console | **loguru** (levels TRACE to ERROR, standard logging captured) and **rich** (startup panel) | Debuggable in development, readable for operators |
| Frontend | Jinja2 + HTMX + a little Alpine.js; hand-written CSS with design tokens and self-hosted fonts (no Node build) | Lightning fast, zero JS toolchain for contributors |
| PDF | PDF.js for rendering; annotation layer in our own small JS module | Mature, open source |
| Text annotation | Server stores selectors; small JS captures the selection | Keeps JS minimal |
| Plugins | `pluggy` + Python entry points (`peerview.plugins`) | Standard, proven (pytest uses it) |
| Auth | Session cookie, argon2, CSRF tokens; `AuthProvider` port | OIDC/Shibboleth/Google later with no domain change |
| i18n | gettext/Babel from the start (EN + FI) | Cheap now, painful to retrofit |
| Quality | ruff, pyright (strict on `domain`), pre-commit, import-linter | |
| CI | GitHub Actions: lint → unit → integration → acceptance, coverage gate | |
| Deployment | Debian Linux (stable) only; no container image, no installer | Hosted-first (ADR 0005) |

**Plugin extension points (hookspecs)**
`ArtifactType` (ingest, render, annotation selector) · `AllocationStrategy` · `CriterionType` · `Exporter` · `Notifier` · `AuthProvider`.
The core never imports a plugin; it asks the registry. Plugin API is marked *unstable* until v0.2.

---

## 4. Design & UX

- **Look and feel:** an editor's desk: paper, ink and one highlighter yellow; serif headings (Newsreader), a sans drawn to be easy to read (Atkinson Hyperlegible Next), hairlines in place of shadows, generous whitespace, quick feedback. Own palette, name and assets, nothing copied ([ADR 0033](adr/0033-look-and-feel.md)).
- Design tokens (colour, spacing, radius, type scale) in one CSS file. Light and dark from the start.
- Key screens: space dashboard · "My reviews to do" (card per task, progress) · review workspace (artifact left, criteria + comments right, autosave) · "Feedback I received" · organizer setup wizard (call → rubric → round → allocate → release).
- Friendly by default (important for students, equally good for colleagues): friendly microcopy, rubric descriptors shown inline, "sentence starters" for constructive feedback, clear anonymity badge ("Your name is hidden").
- Accessibility: WCAG 2.2 AA, keyboard-complete review workspace, axe-core checks in acceptance tests.

---

## 5. Testing strategy

| Layer | Tooling | What it proves |
|---|---|---|
| **Unit** | pytest, in-memory fakes, `hypothesis` | Domain rules, allocation (property tests: nobody reviews self/own group, loads balanced), anonymity rules, scoring |
| **Contract** | pytest, parametrised over adapters | In-memory and SQL repos behave identically |
| **Integration** | pytest + httpx, real SQLite/Postgres | Routers, HTMX fragments, migrations, uploads, permissions |
| **Acceptance (E2E)** | **Playwright** (`pytest-playwright`) + optional `pytest-bdd` for Gherkin scenarios | Real user journeys in a real browser |
| **Non-functional** | axe-core in E2E, response-time assertions, Lighthouse CI | Accessibility and speed budgets |
| **Security** | Dedicated tests: authorisation matrix, anonymity-leak tests, CSRF | Nobody sees what they shouldn't |

**Selenium vs Playwright:** I recommend Playwright. It auto-waits (far fewer flaky tests, which matters with HTMX swaps), is faster, runs in parallel, has trace viewer and video on failure, and has first-class Python/pytest support. Selenium works fine if you prefer it; acceptance tests go through a thin page-object layer either way, so swapping is cheap.

**Acceptance scenarios (written first, one per milestone)**
1. Member A reviews Member B's text; B sees the feedback after release.
2. Group G reviews Member S's PDF with a comment anchored to page 2.
3. Member reviews a group's submission under double-anonymous; no identity appears anywhere.
4. Organizer creates a rubric, allocates 3 reviews each, and no one gets themselves or their own group.
5. Round 2: author submits a revision with a response; reviewers see the earlier reviews and the changes.
6. Paper flow: 3 reviewers per paper, conflicts respected, chair records a decision.

---

## 6. Roadmap

**Status:** M0 done (licence: AGPL-3.0-or-later) (walking skeleton, tooling, CI, ADRs, `Party` and `AnonymityPolicy` domain with unit tests, Playwright test). Login (Google, Apple, HAKA, email + password) is implemented ahead of M1 (see ADR 0007). Organizations, spaces, roles (preset-defined), invite links and groups are implemented (ADR 0009); M1 is done (authorisation matrix and cross-tenant tests pass). M2 is done (calls, submissions, revisions, text and PDF plugins, review by link; ADR 0011). M3 is done (rubrics, criterion-type plugins, templates, attach to a call, preview; ADR 0013). M4 is done (review rounds, random, round-robin and manual allocation with property tests, "my reviews"; ADR 0014). M5 is done (review form with autosave, group-shared editing with version check and edit trail, text comments, review state on the round page; ADR 0015; comments pinned to areas of PDF pages, drawn with PDF.js; ADR 0032). ADR 0017 (three actors, public or protected calls for authors, reviewer invitations) is being delivered in four steps before M6: A documentation, B fixed roles (done), C call access (done), D reviewer invitations (done). ADR 0018 adds the quick way in (*Request a review*, one page from file and reviewers to invitations sent). ADR 0019 shows times in each viewer's zone, with reviews due at 16:00 by default. ADR 0020 lets reviewers review without an account and join afterwards. ADR 0022 adds web pages as a third artifact type (checked for reach, never copied) and comments on the whole work. ADR 0023 adds an MCP service: AI assistants prepare review requests that the person checks and sends. ADR 0024 lets visitors fill in Request a review before signing in; the form and its file wait an hour. ADR 0025 adds AI reviews (MI) and ADR 0026 credit sold through Paddle (MC); ADR 0027 makes peerview.it the one brand. M6 step 1 is done (ADR 0028): the IdentityMask, release rules, Feedback received, the email on release and leak tests; scenario 3 passes. ADR 0029 lets authors choose single- or double-anonymous review in Request a review, and treats an organizer as the author of her own work. ADR 0031 closes two gaps in an editor's run of n:n review (allocation keeps invited reviewers; comments alone make a review), and ADR 0030 lets a round state that reviews are paid, with the organizer paying outside peerview.it. ADR 0035 brings code review by people into year 1: code is a kind of work (a file, a zip or a tar), browsed one file at a time with coloured lines and comments pinned to lines; ADR 0036 ends a review with a statement and a vote on a range the person asking sets (a new kind of question, and a ready-made rubric, for every kind of work); public git repositories and changes between versions follow as the next steps. ADR 0037 brings video review into year 1: a video (MP4 with H.264, or WebM, up to 95 MB, nothing converted) is a kind of work whose file is kept on disk, sent in byte ranges, with comments pinned to a moment or a stretch, 500 MB of kept files per person through `Entitlements`, and the author deciding whether reviewers may download. ADR 0038 removes video files when their review is over: a rule in `[storage]`, a daily command for cron, an email to the authors at least three days before, and only the file goes. ADR 0039 lets an organizer pay from credit to keep a video 30 more days, by size (€0.10 for every started 10 MB); authors see the day on their work's page and never a price. ADR 0040 lets each member of a group review other groups' work alone, spread across groups with no swaps; ADR 0041 adds colleague reviews, where members review each other's part, anonymous to each other unless the organizer names them, with scores per member for organizers. Next: those steps, the go-live actions in `docs/business/actions-now.md` and M6 step 2 (author responses, the later-round view).

Every milestone: small PRs, tests first, CI green, ADR for each notable decision.

| # | Milestone | Deliverables | Exit criteria |
|---|---|---|---|
| **M0** | **Foundations & walking skeleton** | Repo, `pyproject`, ruff/pyright/import-linter, pre-commit, CI, CLAUDE.md, ADR template, design tokens, base layout, "hello" page via HTMX, one Playwright test in CI, LICENSE/CONTRIBUTING/CoC | Empty app deploys; E2E test runs in CI; layering rule enforced |
| **M1** | Organizations, identity, spaces, groups | Org (tenant) + isolation tests, sign-up/login, data-driven roles, space create/join (invite), groups CRUD, preset mechanism with Education preset | Authorisation matrix and cross-tenant tests pass |
| **M2** | Calls, submissions & revisions | Call CRUD, `ArtifactType` plugin API, built-in **text** and **PDF** types, versioned artifacts, revisions, Party-authored submissions, **review by link** (share a call or a submission; minimal sign-up) | Individual and group submissions work E2E |
| **M3** | Rubrics | Criteria builder, scale types, reusable rubrics | Rubric renders in review form |
| **M4** | Review rounds & allocation | Multi-round config, 1:n / n:n allocation (random, round-robin, manual), property tests | Allocation invariants hold for random inputs |
| **M5** | Review workspace | Criteria form with autosave, text annotations, PDF annotations, group-shared review editing | Acceptance scenarios 1 and 2 pass |
| **MA** | Actors and invitations (ADR 0017) | A: docs. B: fixed roles organizer/author/reviewer replace preset roles. C (done): call for authors public or token; opening the link makes the visitor an author member. D (done): reviewer invitations, bound to the invited email, and review by invitation; reviewers need no account (ADR 0020) | Scenarios: organize a call for authors; organize peer review; review by invitation |
| **MC** | Credit through Paddle (ADR 0026), step 2 of MI | Credit packs in euros sold through Paddle as merchant of record (sandbox first); AI reviews paid from credit with peerview.it's own keys (hold the most, give back the rest); signed notifications add and refund credit; public Pricing, Terms, Refunds (30 days, any reason), Privacy and Contact pages linked from every page, with the seller from `[seller]` | Scenarios: a visitor finds the pages Paddle reviews from the footer; an author with credit asks an AI model without a key |
| **MQ** | Request a review (ADR 0018) | One page: sign in, add a PDF, text or a web page's address (checked for reach, ADR 0022), type or import the reviewers' emails (`.txt`, `.csv`, `.json`, `.xml`, with samples), send. Makes the space, call, round and invitations in one step; peerview.it can email them. An AI assistant can prepare it through the MCP service for the person to send (ADR 0023) | Scenarios: sign up from the home page and have a reviewer find the work; review a web page; an assistant prepares, the person sends |
| **MQ2** | Two ways to start (ADR 0034) | The home page offers two choices, each with a drawing: feedback on one's own work (Request a review) or a review for a group. Organize a review is one page: a title, the kind of work, who may submit; it makes the review space and the call for authors and shows the link to send. Not built: adding works the organizer already holds | Scenario: start from the home page, create the call, an author submits through its address (done) |
| **MI** | AI reviews (ADR 0025), step 1 | After the human reviewers, the request form offers AI models: three suggested from three makers (a free one on peerview.it's own Ollama server, a strong one, a good-value one), up to 20 on *See more*, with where each runs (a flag) and what a review costs with the person's own key and without one. Keys are used once and never stored. Reviews are written in the background and shown to the author and the organizers only; more can be asked from the work's page. Step 2 (with M8): credits and payments, so peerview.it can pay and charge | Scenario: an author asks a free model with their request, reads its review on the work's page; the reviewer never sees it |
| **M6** | Anonymity, release & feedback | Directional `AnonymityPolicy` + `IdentityMask`, release rules, "feedback received", author responses, later-round view, notifications, leak tests | Scenario 3 passes; leak tests pass |
| **M7** | Polish & v0.1 | Performance pass, a11y audit, EN/FI strings, docs, seed demo data, organizer export (CSV) | Budgets met; **v0.1.0 tagged** |
| **M8** | Hosted service | Multi-tenant hosted mode, `Entitlements` port with storage and share quotas, reminders before the due time (a paid plan chooses when; ADR 0019), usage display and upgrade prompt, payment adapter, abuse controls (rate limits, upload checks, takedown), terms and privacy pages | A stranger signs up and runs a round unaided; quotas enforced and tested |
| **M9** | Moodle via LTI 1.3 | LTI 1.3 launch, roster and grade return, sign-in from the LMS | A Moodle course launches a call and receives grades |

**After M9 (year 2):** stabilise plugin API (v0.2) and a first non-document plugin → Academic-venue preset (bidding, COI, rebuttal, decisions) → OIDC/Shibboleth/SAML → code review beyond ADR 0035 (private repositories, merge decisions) → external-reference artifacts (Jira, Confluence, Figma, Blender, a video kept elsewhere) → review-of-review → analytics → live group co-editing (SSE) → AI-assisted feedback hints (opt-in).

---

## 7. Performance budgets (checked in CI)

- Server response p95 < 100 ms for page loads on seeded data
- HTML fragment swaps < 50 ms server-side
- JS shipped < 50 KB gzipped (excluding PDF.js, lazy-loaded only on PDF pages)
- Fonts self-hosted; no third-party requests
- Gzip/Brotli, ETags, indexed queries, no N+1 (assert query counts in integration tests)

---

## 8. Security & privacy

- Authorisation in the application layer, tested as a role × resource matrix
- Uploads: size and type limits, content sniffing, stored outside web root under random IDs
- Reviewer-facing artifacts are stripped of PDF/document metadata in anonymous modes
- CSRF tokens, secure cookies, rate limiting on auth, argon2 password hashes
- GDPR: data export and deletion per user, retention settings per organization and space, audit log

---

## 9. Open-source & workflow

- **Licence (your decision):** with a freemium hosted offering, **AGPL-3.0** (optionally dual-licensed commercially) stops competitors from running a closed hosted fork, while organizations can still self-host freely. Apache-2.0 / MIT maximise adoption but allow closed hosted forks. **Decision: AGPL-3.0-or-later.** Note: a later commercial dual licence needs contributors to grant relicensing rights (a CLA); DCO sign-off alone does not, so decide on a CLA before accepting outside contributions you may want to relicense.
- Conventional commits, trunk-based with short-lived branches, required CI to merge
- Issue/PR templates, `good first issue` labels, plugin author guide, ADRs in `docs/adr/`
- **Claude Code setup:** `CLAUDE.md` holding the dependency rule, test-first rule, commands (`uv run pytest`, `ruff`, `playwright`), and "never import adapters from domain". Work milestone by milestone: ask for the failing test first, then the implementation.

---

## 10. Assumptions to confirm

1. Name/package: `peerview`.
2. SQLite for local development and tests only; PostgreSQL is the only supported production database.
3. Local accounts plus Google, Apple and HAKA login were pulled forward (ADR 0007); organizations and roles remain in M1.
4. English + Finnish UI; vocabulary overridable per organization.
5. Group review = one shared review editable by any member (no live co-editing yet).
6. Default anonymity = reviewer hidden from author, configurable per round and direction.
7. Target scale: the hosted service with many tenants. Self-hosting is not sized for small servers.
8. Plain CSS with design tokens in M0 (no Tailwind/Node); revisit if CSS grows unwieldy.
9. Hosted multi-tenant, quotas and billing arrive in M8, but `org_id` is in the schema from M1. Self-hosted = single organization, Debian only, unsupported.
