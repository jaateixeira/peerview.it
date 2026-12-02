# 0034. Two ways to start, and Organize a review in one step

Status: accepted (2026-12-02)

## Context
The home page had one button, **Request a review** (ADR 0018). It serves a person with one piece of work. The other way in, organizing the review of work that other people submit, was a small link on the next page, and it led to an empty list of spaces: the organizer had to make an organization, a space and a call by hand before there was a link to send. The organizer is the person who pays (ADR 0005), and the first one we want is running a class.

The product owner asked for a choice on the first page between the review of one piece of work and the review of several, guided by drawings, and for the second to ask whether the works exist already or are still to be submitted.

## Decision
- **The home page asks one question with two answers,** side by side, each with a drawing:
  - **Get feedback on my work** leads to Request a review (ADR 0018), as before.
  - **Run a review for a group** leads to Organize a review, below.
- **The drawings are inline SVG** in the page: ink lines with the highlighter as the only colour (ADR 0033). They follow light and dark, ask no other site for anything, and are hidden from screen readers; the words beside them carry the meaning.
- **Organize a review is one page, one submit** (`/organize`). It asks what the organizer asks for (a title, instructions, the kind of work, an optional closing time) and who may submit (only people with the link, or anyone who has the address). One request makes the organization if the person owns none, a review space named after the title and a published call for authors. Everything is checked first, so a refusal leaves nothing behind.
- **The next page shows the link to send,** and what happens after: authors submit, the organizer opens a review round, authors read their reviews. A protected call gets its first link there, shown once. If that link cannot be made (the operator requires a confirmed email, or the sharing limit is reached), the call exists all the same and the page says how to make the link.
- **The words are chosen once.** Someone with no organization is asked who the review is for: any group, or a class at a school, which sets the preset. After that the question is not asked again.
- **A visitor is sent to sign up first** and comes back to the page. Filling it in before signing in, as Request a review allows (ADR 0024), is not built for this page.
- `OrganizeService` in the application layer composes the tenancy and calls services and adds no rules of its own, like the service behind Request a review.

## Not built yet
- **The works exist already.** An organizer who holds several works and wants them reviewed (an editor, a committee) cannot add them for their authors: only authors submit. Until that exists, the home page says to request a review for each work. The follow-up question ("do the works exist, or will people submit them?") appears on the home page when there is a second answer to lead to.
- The review round is still set up on its own page after work has come in. Choosing it in the same step (authors review each other, or invited reviewers) is a natural next piece.

## Consequences
- Both customers see their way in on the first screen, one click from the form.
- The link in Request a review for organizers ("Start here") now leads to Organize a review.
- The page under the home page's cards still shows the server check from the walking skeleton. It is not part of this decision.
