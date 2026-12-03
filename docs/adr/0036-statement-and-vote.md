# 0036. A statement and a vote at the end of a review

Status: accepted (2026-12-03). The first of the steps planned in ADR 0035.

## Context
A code review on Gerrit ends with a vote from -2 to +2; on GitHub, with Approve or Request changes. The founder wants a review on peerview.it to be able to end the same way: a written statement and a vote on a range the author or the organizer sets. A review of a paper or a thesis ends like this too, so it is not only for code.

A rubric already asks reviewers questions, and a question's kind is a plugin. The number scale that exists starts at 0 or above and is typed into a box.

The founder chose, question by question (2026-12-03):
- a statement and **one vote on a number range**, suggested as -2 to +2;
- offered for **every kind of work**, as one tick box in Request a review and in Organize a review, ticked by default when the work is code;
- **words on the two ends** of the range, which the person asking can change;
- on Reviews received, **every vote, their total and their average**;
- a reviewer must give **both** the statement and the vote before submitting.

## Decision
- **A vote is a new kind of question**, the plugin `VoteCriterion` (key `vote`). Its range may go below zero, has at most 21 values between -100 and 100, and each end may carry up to 60 characters saying what it means. The reviewer presses one of the numbers (radio buttons, so the keyboard works). On a range that goes below zero the numbers show their sign: −2, −1, 0, +1, +2. Any rubric can have a vote among its questions.
- **A statement and a vote is a ready-made rubric**, *Statement and vote*: a free-text question, **Statement**, and a **Vote**, both required. `statement_and_vote(scale)` builds it and `RubricsService.create_from` makes it. Nothing new is stored: it is a rubric like any other, and the organizer can add questions to it afterwards.
- **One tick box asks for it**: *Ask each reviewer for a final statement and a vote*, with the range and the two meanings, in Request a review and in Organize a review. The usual range is -2 (*Needs major work*) to +2 (*Ready as it is*). The box is ticked for the person when the work is code: a small script ticks it when they choose a file that is not a document, or *Code* as the kind of work, until they tick or untick it themselves. What the box shows is what is sent. A range that cannot work is refused before anything is made. A visitor's choice waits with the rest of the form while they sign in (ADR 0024).
- **The summary.** A kind of question may sum up a round's answers in a line (`Tallies`, a new optional protocol). For a vote: *+2, −1, +1 · total +2 · average +0.7*. Reviews received shows it to the author once the round's reviews are released, and to organizers as reviews come in. Each review also shows its own vote, with the meaning of an end when the vote is one. Reviewers do not see each other's votes or the summary.

## Consequences
- With the box ticked, comments alone can no longer be submitted as a review (ADR 0031): the statement and the vote are required.
- The vote is advice to the author. peerview.it decides nothing from it: nothing is accepted, merged or blocked.
- Reviews of AI models (ADR 0025) give no vote.
- The MCP tool for assistants (ADR 0023) cannot ask for a statement and a vote yet; the person ticks the box when they check the request.
- Without JavaScript the box starts unticked for code too; the person ticks it.
