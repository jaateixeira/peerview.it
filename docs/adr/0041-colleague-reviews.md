# 0041. Colleague reviews: members of a group review each other

Status: accepted (2026-12-05). Builds on ADR 0040 (members review other groups' work alone), ADR 0013 (rubrics) and ADR 0028 (release and the IdentityMask).

## Context
The founder asked that, in group work, individuals review the colleagues inside their group individually, anonymously or not, as well as the work of competing groups (ADR 0040). The research notes listed this as *teammate evaluation* (CATME, WebPA, SPARKPLUS [Ohland12, Willey08]) and as blocked: a ReviewTask paired a reviewer with a Submission, never with a person. The glossary keeps *team* for another preset, so the founder chose the word **colleague** for another member of one's own group.

The founder chose (2026-12-05):
- A member reviews each colleague's **contribution**: a short form per colleague (contribution, communication, reliability, and a comment), from a ready-made list the organizer can change. Nobody annotates the work for this.
- The organizer chooses per round whether members see who wrote what; **hidden by default** ("Colleague A").
- Members read what colleagues wrote **all at once after the due time**, never one by one, so the order of arrival gives nothing away; an organizer can release earlier, all at once.
- No self-rating in this step.
- Organizers get **scores per member**: averages, the spread, and the comments with names. No mark or contribution factor is computed.

## Decision
- **A task can be about a person.** `ReviewTask.subject` names the colleague a review is about; the work of their group stays its context (`submission_id`). A task with no subject is a review of the work, as before. Stored as `review_tasks.subject_id` (empty for the work), which joins the unique pair.
- **A round in a group call may ask for colleague reviews** (`colleagues`), with its questions (`colleague_rubric_id`) and whether members see names (`colleagues_named`, off by default). The ready-made rubric "Colleague review" (three questions on four levels, and an optional comment) is made the first time in a space and reused; an organizer may choose any rubric of the space instead. A rubric a round asks cannot be deleted.
- **Who reviews whom.** Allocation makes one task for each ordered pair of colleagues: every member of a group that handed in work who holds the reviewer role reviews every other member; a member without the role is still reviewed. This happens with any allocation rule, also "Manual". A round may hold colleague reviews only ("each member reviews 0 works of other groups"), or both kinds.
- **The reviewer's page** names the colleague, shows the questions and not the work, and takes no comments on the work. The reviewer always knows whom they review.
- **What a member reads**, on their group work's review page, under "What your colleagues wrote about you": only reviews about them, round by round, all at once once the round is due or released. Hidden rounds label them "Colleague A", "Colleague B" in an order nobody can guess; named rounds show names. With one colleague the page says the writer is known.
- **What organizers see**, on a page per round: for each group and member, reviews handed in of those asked, each question's average in its own scale, the overall average as a share of the top level, the lowest and highest one colleague gave, and the comments with their writers.
- **Kept apart from the work's reviews.** Colleague reviews never appear among the reviews of the work, never count towards its release ("as each review is handed in", "when all are in"), and do not decide when a video leaves the server (ADR 0038).
- New columns `colleagues`, `colleague_rubric_id`, `colleagues_named` on `review_rounds` and `subject_id` on `review_tasks` (migration 0022).

## Consequences
- **Groups of two cannot hide** who wrote what; the form, the reviewer's page and the member's page say so.
- **The number of reviews grows with the square of group size**: a group of five makes twenty colleague reviews.
- **Reciprocity and friendship bias** stay possible within a group [Magin01, Pan13]; the organizer sees the spread and the names to judge.
- **Not in this step:** self-rating, a contribution factor that turns a group mark into individual marks, and exporting the scores (M7's CSV export should include them).
