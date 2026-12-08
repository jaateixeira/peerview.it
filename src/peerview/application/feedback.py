"""Feedback received: authors read the reviews of their work (ADR 0028).

A round's release rule decides when the handed-in reviews of each Submission reach its
authors. The first time they do, peerview.it records it (so feedback never disappears again,
even if a reviewer is added later) and sends the authors one email. Names go through the
IdentityMask: authors see "Reviewer A", "Reviewer B", ... unless the round's anonymity
policy shows reviewers. Organizers see everything, released or not.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime

from peerview.application.artifacts import ArtifactRegistry, NamesPlaces
from peerview.application.criteria import (
    CriterionRegistry,
    CriterionType,
    Tallies,
    UnknownCriterionType,
    answer_text,
)
from peerview.application.identity_mask import IdentityMask
from peerview.application.ports import (
    CallRepository,
    Mailer,
    MailError,
    ReviewRepository,
    RoundRepository,
    RubricRepository,
    TenancyRepository,
    UserRepository,
)
from peerview.application.tenancy import Forbidden, NotFound, TenancyService
from peerview.domain.anonymity import Viewer, is_revealed, reviewer_pseudonym
from peerview.domain.calls import Call, Submission, SubmissionId
from peerview.domain.colleagues import Answered, MemberScores, summarize
from peerview.domain.identity import UserId
from peerview.domain.party import GroupParty, Party, UserParty
from peerview.domain.release import RELEASE_OPTIONS
from peerview.domain.reviews import WHOLE_WORK, Review
from peerview.domain.rounds import ReviewRound, ReviewTask, RoundId, RoundStatus, TaskId
from peerview.domain.rubrics import Criterion
from peerview.domain.tenancy import GroupId, Permission, SpaceId

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AnswerView:
    title: str
    text: str  # the answer in words (the criterion plugin puts it so)
    score: int | None
    max_score: int | None


@dataclass(frozen=True)
class NoteView:
    """A comment from the review: pinned to a passage (`quote`), to a place the work's type
    names (`place`, such as "Page 3", ADR 0032), or about the whole work."""

    quote: str
    body: str
    place: str = ""
    pin: dict[str, str] | None = None  # where to draw it on the work shown with the round
    number: int | None = None  # its number on that drawing


@dataclass(frozen=True)
class ReceivedReview:
    reviewer_label: str  # through the IdentityMask
    answers: list[AnswerView]
    notes: list[NoteView]
    revision_number: int = 1  # the revision the reviewer was given


@dataclass(frozen=True)
class RoundFeedback:
    round: ReviewRound
    released: bool  # authors may read the handed-in reviews
    handed_in: int
    expected: int
    reviews: list[ReceivedReview]  # for authors, only once released
    rule_label: str
    work_html: str = ""  # the reviewed work with its numbered pins, when comments have places
    work_label: str = ""  # what opens it: "Show the comments on the pages"
    # (question, summary) of the answers that can be summed up: the votes of the round
    tallies: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])


@dataclass(frozen=True)
class ColleagueReview:
    label: str  # "Colleague A", or the colleague's name where the round names them
    answers: list[AnswerView]


@dataclass(frozen=True)
class ColleagueFeedback:
    """What a member's colleagues wrote about them in one round (ADR 0041)."""

    round: ReviewRound
    shown: bool  # after the due time, or when an organizer released the round
    handed_in: int
    expected: int
    reviews: list[ColleagueReview]  # only once shown, all at once
    pair: bool  # one colleague only: who wrote it cannot be hidden


@dataclass(frozen=True)
class MemberRow:
    name: str
    expected: int  # colleagues asked to review this member
    scores: MemberScores
    comments: list[tuple[str, str]]  # (colleague, what they wrote): organizers see names


@dataclass(frozen=True)
class GroupRow:
    name: str
    work_title: str
    members: list[MemberRow]


@dataclass(frozen=True)
class ColleagueScores:
    """For organizers: each member's scores from their colleagues in one round."""

    round: ReviewRound
    call: Call
    questions: list[str]  # the questions answered with a score
    groups: list[GroupRow]


@dataclass(frozen=True)
class FeedbackView:
    submission: Submission
    call: Call
    author_name: str
    organizer: bool  # sees every handed-in review and may release a round early
    rounds: list[RoundFeedback]


@dataclass(frozen=True)
class ReceivedItem:
    """One of my Submissions with reviews, for the Feedback received page."""

    submission: Submission
    call: Call
    shown: int  # reviews I may read now
    expected: int
    colleagues: int = 0  # what colleagues wrote about me that I may read now (ADR 0041)


@dataclass(frozen=True)
class _Standing:
    """Where one Submission stands in one round."""

    tasks: list[ReviewTask]  # ordered by id, so pseudonyms stay put
    reviews: dict[TaskId, Review]  # handed-in reviews by task
    released: bool


class FeedbackService:
    def __init__(
        self,
        rounds_repo: RoundRepository,
        reviews_repo: ReviewRepository,
        calls_repo: CallRepository,
        rubrics_repo: RubricRepository,
        tenancy: TenancyService,
        tenancy_repo: TenancyRepository,
        users: UserRepository,
        criteria: CriterionRegistry,
        mailer: Mailer,
        base_url: str,
        clock: Callable[[], datetime],
        artifacts: ArtifactRegistry | None = None,
    ) -> None:
        self._rounds = rounds_repo
        self._reviews = reviews_repo
        self._calls = calls_repo
        self._rubrics = rubrics_repo
        self._tenancy = tenancy
        self._tenancy_repo = tenancy_repo
        self._users = users
        self._criteria = criteria
        self._mailer = mailer
        self._artifacts = artifacts  # names the places of pinned comments (ADR 0032)
        self._base_url = base_url.rstrip("/")
        self._now = clock
        self._mask = IdentityMask(users, tenancy_repo)

    # -- reading ----------------------------------------------------------

    def feedback(self, actor: UserId, submission_id: SubmissionId) -> FeedbackView:
        """The reviews of one Submission, round by round. Its authors and the space's
        organizers only; anyone else gets NotFound."""
        submission = self._calls.get_submission(submission_id)
        call = self._calls.get_call(submission.call_id) if submission else None
        if submission is None or call is None:
            raise NotFound
        view = self._tenancy.space_view(actor, submission.space_id)  # NotFound for outsiders
        author = self._is_author(actor, submission)
        # An organizer reads the reviews of her own work as its author does (ADR 0029).
        organizer = Permission.ROUNDS_MANAGE in view.permissions and not author
        if not organizer and not author:
            raise NotFound
        viewer = Viewer.ORGANIZER if organizer else Viewer.AUTHOR
        rounds: list[RoundFeedback] = []
        for round_ in self._rounds.rounds_of_call(call.id):
            standing = self._standing(round_, submission.id)
            if not standing.tasks:
                continue
            shown = organizer or standing.released
            received = self._received(round_, call, standing, viewer) if shown else []
            received, work_html = self._pins(submission, call, received)
            places = self._places(call)
            rounds.append(
                RoundFeedback(
                    round_,
                    standing.released,
                    len(standing.reviews),
                    len(standing.tasks),
                    received,
                    RELEASE_OPTIONS[round_.release_key],
                    work_html,
                    places.pinned_view if places and work_html else "",
                    self._tallies(call, standing) if shown else [],
                )
            )
        return FeedbackView(submission, call, self._mask.name(submission.author), organizer, rounds)

    def colleagues(self, actor: UserId, submission_id: SubmissionId) -> list[ColleagueFeedback]:
        """What colleagues wrote about `actor`, round by round: only to that member, all at
        once after the due time (or when an organizer releases the round), under "Colleague
        A" unless the round names them (ADR 0041). Nobody else reads it here."""
        submission = self._calls.get_submission(submission_id)
        call = self._calls.get_call(submission.call_id) if submission else None
        if submission is None or call is None:
            raise NotFound
        self._tenancy.space_view(actor, submission.space_id)  # NotFound for outsiders
        if not self._is_author(actor, submission):
            raise NotFound
        now = self._now()
        result: list[ColleagueFeedback] = []
        for round_ in self._rounds.rounds_of_call(call.id):
            about_me = sorted(
                (
                    t
                    for t in self._rounds.tasks_of_round(round_.id)
                    if t.submission_id == submission.id and t.subject == actor
                ),
                key=lambda t: t.id,
            )
            if not about_me:
                continue
            ids = {t.id for t in about_me}
            done = {
                rv.task_id: rv
                for rv in self._reviews.reviews_in_round(round_.id)
                if rv.task_id in ids and rv.submitted
            }
            shown = round_.colleague_reviews_shown(now)
            reviews: list[ColleagueReview] = []
            if shown:
                criteria = (
                    self._rubrics.criteria_of(round_.colleague_rubric_id)
                    if round_.colleague_rubric_id
                    else []
                )
                names = self._mask.names([t.reviewer for t in about_me])
                for index, task in enumerate(about_me):
                    review = done.get(task.id)
                    if review is None:
                        continue
                    label = (
                        names[task.reviewer]
                        if round_.colleagues_named
                        else f"Colleague {reviewer_pseudonym(index).removeprefix('Reviewer ')}"
                    )
                    reviews.append(ColleagueReview(label, self._answers(criteria, review)))
            result.append(
                ColleagueFeedback(
                    round_, shown, len(done), len(about_me), reviews, len(about_me) == 1
                )
            )
        return result

    def colleague_scores(self, actor: UserId, round_id: RoundId) -> ColleagueScores:
        """Each member's scores from their colleagues, the spread and who said what, for the
        space's organizers (ADR 0041). No mark is computed."""
        round_ = self._rounds.get_round(round_id)
        call = self._calls.get_call(round_.call_id) if round_ else None
        if round_ is None or call is None:
            raise NotFound
        view = self._tenancy.space_view(actor, round_.space_id)
        if Permission.ROUNDS_MANAGE not in view.permissions:
            raise NotFound
        criteria = (
            self._rubrics.criteria_of(round_.colleague_rubric_id)
            if round_.colleague_rubric_id
            else []
        )
        kinds = {c.id: self._kind(c.type_key) for c in criteria}
        scored = [c for c in criteria if (k := kinds[c.id]) and k.max_score(c.config)]
        worded = [c for c in criteria if c not in scored]
        tasks = [t for t in self._rounds.tasks_of_round(round_.id) if t.subject is not None]
        done = {rv.task_id: rv for rv in self._reviews.reviews_in_round(round_.id) if rv.submitted}
        names = self._mask.names([t.reviewer for t in tasks])
        groups: list[GroupRow] = []
        for submission in self._calls.submissions_in_call(call.id):
            about = [t for t in tasks if t.submission_id == submission.id]
            if not about:
                continue
            people = sorted({t.subject for t in about if t.subject}, key=str)
            member_names = self._mask.people(people)
            rows: list[MemberRow] = []
            for person in sorted(people, key=lambda p: member_names[p].lower()):
                theirs = [t for t in about if t.subject == person]
                answered: list[Answered] = []
                comments: list[tuple[str, str]] = []
                for task in theirs:
                    review = done.get(task.id)
                    if review is None:
                        continue
                    found: dict[str, tuple[int, int]] = {}
                    for c in scored:
                        kind, value = kinds[c.id], review.answers.get(c.id, "")
                        top = kind.max_score(c.config) if kind else None
                        score = kind.score(c.config, value) if kind and value else None
                        if score is not None and top:
                            found[c.title] = (score, top)
                    answered.append(Answered(found))
                    comments += [
                        (names[task.reviewer], text)
                        for c in worded
                        if (text := review.answers.get(c.id, "").strip())
                    ]
                rows.append(
                    MemberRow(
                        member_names[person],
                        len(theirs),
                        summarize([c.title for c in scored], answered),
                        comments,
                    )
                )
            groups.append(GroupRow(self._mask.name(submission.author), submission.title, rows))
        groups.sort(key=lambda g: g.name.lower())
        return ColleagueScores(round_, call, [c.title for c in scored], groups)

    def _kind(self, type_key: str) -> CriterionType | None:
        try:
            return self._criteria.get(type_key)
        except UnknownCriterionType:
            return None

    def received(self, actor: UserId, space_id: SpaceId) -> list[ReceivedItem]:
        """My Submissions in this space that reviewers were given, newest first."""
        self._tenancy.space_view(actor, space_id)  # NotFound for outsiders
        parties = self._my_parties(actor, space_id)
        items: list[ReceivedItem] = []
        for call in self._calls.calls_in_space(space_id):
            for submission in self._calls.submissions_of_parties(call.id, parties):
                shown = expected = 0
                for round_ in self._rounds.rounds_of_call(call.id):
                    standing = self._standing(round_, submission.id)
                    expected += len(standing.tasks)
                    shown += len(standing.reviews) if standing.released else 0
                about_me = self.colleagues(actor, submission.id)
                read = sum(len(c.reviews) for c in about_me)
                if expected or about_me:
                    items.append(ReceivedItem(submission, call, shown, expected, read))
        return sorted(items, key=lambda i: i.submission.created_at, reverse=True)

    # -- releasing --------------------------------------------------------

    def release(self, actor: UserId, round_id: RoundId) -> ReviewRound:
        """An organizer shows authors the reviews handed in so far, whatever the rule."""
        round_ = self._rounds.get_round(round_id)
        if round_ is None:
            raise NotFound
        view = self._tenancy.space_view(actor, round_.space_id)
        if Permission.ROUNDS_MANAGE not in view.permissions:
            raise Forbidden
        self._rounds.mark_released(round_.id, self._now())
        round_ = self._rounds.get_round(round_id) or round_
        self._settle_round(round_)
        return round_

    def handed_in(self, task: ReviewTask) -> None:
        """A review was handed in: release its Submission's feedback if the rule says so."""
        round_ = self._rounds.get_round(task.round_id)
        if round_ is not None:
            self._settle(round_, task.submission_id)

    def send_due_notices(self) -> int:
        """At the due time, release rounds with the default rule and tell the authors. Run
        every few minutes; returns how many Submissions' authors were told."""
        told = 0
        for round_ in self._rounds.rounds_due_unreleased(self._now()):
            self._rounds.mark_released(round_.id, round_.closes_at or self._now())
            told += self._settle_round(replace(round_, released_at=round_.closes_at))
        return told

    # -- helpers ----------------------------------------------------------

    def _settle_round(self, round_: ReviewRound) -> int:
        tasks = self._rounds.tasks_of_round(round_.id)
        submission_ids = dict.fromkeys(t.submission_id for t in tasks)
        return sum(self._settle(round_, sid) for sid in submission_ids)

    def _settle(self, round_: ReviewRound, submission_id: SubmissionId) -> bool:
        """Record the release and notify the authors, once, when there is something to read."""
        standing = self._standing(round_, submission_id)
        if not standing.released or not standing.reviews:
            return False
        if not self._rounds.record_release(round_, submission_id, self._now()):
            return False  # already released and announced
        submission = self._calls.get_submission(submission_id)
        call = self._calls.get_call(round_.call_id)
        if submission is not None and call is not None:
            self._notify(submission, call, round_)
        return True

    def _standing(self, round_: ReviewRound, submission_id: SubmissionId) -> _Standing:
        """The reviews of the work itself: reviews of colleagues are not about the work and
        are read apart (ADR 0041)."""
        tasks = sorted(
            (
                t
                for t in self._rounds.tasks_of_round(round_.id)
                if t.submission_id == submission_id and t.about_work
            ),
            key=lambda t: t.id,
        )
        ids = {t.id for t in tasks}
        reviews = {
            rv.task_id: rv
            for rv in self._reviews.reviews_in_round(round_.id)
            if rv.task_id in ids and rv.submitted
        }
        recorded = self._rounds.releases_of_round(round_.id).get(submission_id)
        released = recorded is not None or round_.feedback_released(
            self._now(), handed_in=len(reviews), expected=len(tasks)
        )
        return _Standing(tasks, reviews, released)

    def _received(
        self, round_: ReviewRound, call: Call, standing: _Standing, viewer: Viewer
    ) -> list[ReceivedReview]:
        policy = round_.anonymity
        revealed = is_revealed(
            policy.reveal_at,
            round_closed=round_.status(self._now()) is RoundStatus.CLOSED,
            decided=False,
        )
        labels = self._mask.reviewers(
            [t.reviewer for t in standing.tasks], policy, viewer, revealed=revealed
        )
        criteria = self._rubrics.criteria_of(call.rubric_id) if call.rubric_id else []
        places = self._places(call)
        result: list[ReceivedReview] = []
        for task, label in zip(standing.tasks, labels, strict=True):
            review = standing.reviews.get(task.id)
            if review is None:
                continue
            result.append(
                ReceivedReview(
                    label,
                    self._answers(criteria, review),
                    self._notes(review, places),
                    task.revision_number,
                )
            )
        return result

    def _places(self, call: Call) -> NamesPlaces | None:
        kind = self._artifacts.get(call.artifact_type) if self._artifacts else None
        return kind if isinstance(kind, NamesPlaces) else None

    def _pins(
        self, submission: Submission, call: Call, received: list[ReceivedReview]
    ) -> tuple[list[ReceivedReview], str]:
        """Number the comments pinned to places, and show the reviewed revision with them.
        If a round's reviewers were given different revisions, the latest is shown and the
        others' comments keep only the name of their place."""
        pinned = [r.revision_number for r in received if any(n.pin for n in r.notes)]
        if not pinned or self._artifacts is None:
            return received, ""
        shown = max(pinned)
        revision = self._calls.get_revision(submission.id, shown)
        if revision is None:
            return received, ""
        number = 0
        numbered: list[ReceivedReview] = []
        for r in received:
            notes: list[NoteView] = []
            for n in r.notes:
                if n.pin is None:
                    notes.append(n)
                elif r.revision_number != shown:
                    notes.append(replace(n, pin=None))
                else:
                    number += 1
                    notes.append(replace(n, number=number))
            numbered.append(replace(r, notes=notes))
        kind = self._artifacts.get(call.artifact_type)
        raw = f"/submissions/{submission.id}/revisions/{shown}/raw"
        return numbered, kind.render_html(revision.artifact, raw)

    def _tallies(self, call: Call, standing: _Standing) -> list[tuple[str, str]]:
        """Each question whose answers can be summed up (a vote), with the summary of what
        the round's reviewers answered, in the order of the reviews."""
        if call.rubric_id is None:
            return []
        reviews = [standing.reviews[t.id] for t in standing.tasks if t.id in standing.reviews]
        found: list[tuple[str, str]] = []
        for c in self._rubrics.criteria_of(call.rubric_id):
            try:
                kind = self._criteria.get(c.type_key)
            except UnknownCriterionType:
                continue
            if not isinstance(kind, Tallies):
                continue
            values = [r.answers[c.id] for r in reviews if r.answers.get(c.id)]
            summary = kind.tally(c.config, values)
            if summary:
                found.append((c.title, summary))
        return found

    def _answers(self, criteria: list[Criterion], review: Review) -> list[AnswerView]:
        shown: list[AnswerView] = []
        for c in criteria:
            value = review.answers.get(c.id, "")
            if not value:
                continue
            try:
                kind = self._criteria.get(c.type_key)
            except UnknownCriterionType:
                shown.append(AnswerView(c.title, value, None, None))
                continue
            shown.append(
                AnswerView(
                    c.title,
                    answer_text(kind, c.config, value),
                    kind.score(c.config, value),
                    kind.max_score(c.config),
                )
            )
        return shown

    def _notes(self, review: Review, places: NamesPlaces | None = None) -> list[NoteView]:
        notes: list[NoteView] = []
        for a in self._reviews.annotations_of(review.id):
            if a.kind == WHOLE_WORK:
                notes.append(NoteView("", a.body))
                continue
            place = places.place_of(a.selector) if places else ""
            pin = dict(a.selector) if place else None
            notes.append(NoteView(a.selector.get("quote", ""), a.body, place, pin))
        return notes

    def _notify(self, submission: Submission, call: Call, round_: ReviewRound) -> None:
        link = f"{self._base_url}/submissions/{submission.id}/feedback"
        for user in self._users.get_many(self._author_people(submission.author)).values():
            if user.email is None or not user.email_verified:
                continue  # never mail an address nobody has confirmed
            try:
                self._mailer.send(
                    user.email.value,
                    f'Reviews of "{submission.title}" are ready',
                    f"Hello {user.display_name},\n\n"
                    f'The reviews of "{submission.title}" ({call.title}, round '
                    f"{round_.number}) are ready to read:\n{link}\n\n"
                    "You received this because you are an author of this work on "
                    "peerview.it.\n",
                )
            except MailError:
                logger.exception("Could not tell an author that feedback is ready")

    def _author_people(self, author: Party) -> list[UserId]:
        if isinstance(author, UserParty):
            return [UserId(author.user_id)]
        group = self._tenancy_repo.get_group(GroupId(author.group_id))
        return sorted(group.members) if group else []

    def _is_author(self, actor: UserId, submission: Submission) -> bool:
        return actor in self._author_people(submission.author)

    def _my_parties(self, actor: UserId, space_id: SpaceId) -> list[Party]:
        parties: list[Party] = [UserParty(actor)]
        parties += [
            GroupParty(g.id)
            for g in self._tenancy_repo.groups_in_space(space_id)
            if actor in g.members
        ]
        return parties
