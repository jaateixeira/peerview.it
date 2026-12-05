"""Review rounds: configuring them, allocating reviewers and listing who reviews what."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import datetime

from peerview.application.allocation import AllocationStrategy, StrategyRegistry
from peerview.application.identity_mask import IdentityMask
from peerview.application.ports import (
    CallRepository,
    DuplicateRound,
    DuplicateTask,
    ReviewRepository,
    RoundRepository,
    TenancyRepository,
    UserRepository,
)
from peerview.application.rubrics import RubricsService
from peerview.application.tenancy import Forbidden, NotFound, TenancyService
from peerview.domain.allocation import Problem, Slot, conflicts
from peerview.domain.anonymity import Viewer
from peerview.domain.calls import Call, CallId, Submission, SubmissionId
from peerview.domain.identity import UserId
from peerview.domain.party import GroupParty, Party, UserParty
from peerview.domain.release import DEFAULT_RELEASE, RELEASE_OPTIONS
from peerview.domain.rounds import (
    ANONYMITY_PRESETS,
    DEFAULT_ANONYMITY,
    GroupReviews,
    InvalidRound,
    ReviewRound,
    ReviewTask,
    RoundId,
    RoundStatus,
    TaskId,
    anonymity_policy,
    clean_fee,
    clean_per_member,
    clean_per_submission,
    group_reviews,
    release_rule,
    validate_window,
)
from peerview.domain.rubrics import COLLEAGUE_REVIEW_NAME, RubricId, colleague_review
from peerview.domain.tenancy import GroupId, Permission, Role, SpaceId


@dataclass(frozen=True)
class TaskView:
    task: ReviewTask
    reviewer_label: str
    author_label: str  # this view is for organizers, who see everyone
    submission_title: str
    state: str  # "not started", "draft" or "submitted"
    own_work: bool = False  # the organizer's own: reviewers masked, no link (ADR 0029)
    payable: bool = False  # a handed-in review of a paid round: it can be marked paid
    about: str = ""  # a colleague review: the colleague it is about (ADR 0041)


@dataclass(frozen=True)
class Gap:
    """A submission that has fewer reviewers than the round asks for."""

    submission_title: str
    have: int


@dataclass(frozen=True)
class RoundView:
    round: ReviewRound
    status: RoundStatus
    strategy_label: str
    anonymity_label: str
    release_label: str  # when authors see the reviews (ADR 0028)
    automatic: bool
    tasks: list[TaskView]
    gaps: list[Gap]
    submissions: int
    reviewers_label: str = ""  # who reviews and how many (ADR 0040)


@dataclass(frozen=True)
class AllocationReport:
    created: int
    gaps: list[Gap]
    short_members: int = 0  # members given fewer works than asked: too few to go round
    colleague_tasks: int = 0  # reviews of colleagues made (ADR 0041)


@dataclass(frozen=True)
class MyTask:
    task: ReviewTask
    call_id: CallId
    call_title: str
    submission_title: str
    round_number: int
    status: RoundStatus
    closes_at: datetime | None
    state: str = "not started"
    fee_cents: int | None = None  # the round's reviews are paid (ADR 0030)
    fee_terms: str = ""
    paid_at: datetime | None = None  # the organizer marked this review paid
    about: str = ""  # a colleague review: the colleague's name; the reviewer knows (ADR 0041)


PAIRABLE_ROLES = frozenset({Role.REVIEWER, Role.ORGANIZER})  # by hand, an organizer may review


@dataclass(frozen=True)
class ReviewerOption:
    party: Party
    label: str


def party_key(party: Party) -> str:
    return f"user:{party.user_id}" if isinstance(party, UserParty) else f"group:{party.group_id}"


def slot_of(party: Party, groups: dict[GroupId, frozenset[UserId]]) -> Slot:
    """The people behind a party, for conflict checks."""
    if isinstance(party, UserParty):
        return Slot(party_key(party), frozenset({party.user_id}))
    members = groups.get(GroupId(party.group_id), frozenset())
    return Slot(party_key(party), frozenset(str(m) for m in members))


def reviewers_label(round_: ReviewRound, call: Call) -> str:
    """Who reviews in this round and how many, in words (ADR 0040)."""
    per = round_.per_submission
    per_work = f"{per} review{'' if per == 1 else 's'} per submission"
    if not call.group_work:
        return per_work
    hidden = "named" if round_.colleagues_named else "anonymous to each other"
    also = f"; each member also reviews each colleague ({hidden})" if round_.colleagues else ""
    if round_.members_alone and round_.per_member == 0:
        return f"Each member reviews each colleague ({hidden})" if round_.colleagues else ""
    if round_.members_alone:
        n = round_.per_member
        return f"Each member reviews {n} work{'' if n == 1 else 's'} of other groups, alone{also}"
    return f"Each group writes one shared review; {per_work}{also}"


class RoundsService:
    def __init__(
        self,
        repo: RoundRepository,
        reviews: ReviewRepository,
        calls_repo: CallRepository,
        tenancy: TenancyService,
        tenancy_repo: TenancyRepository,
        users: UserRepository,
        registry: StrategyRegistry,
        new_id: Callable[[], str],
        clock: Callable[[], datetime],
        *,
        rubrics: RubricsService | None = None,
    ) -> None:
        self._repo = repo
        # the questions about each colleague, and the ready-made ones (ADR 0041)
        self._rubrics = rubrics
        self._reviews = reviews
        self._calls = calls_repo
        self._tenancy = tenancy
        self._tenancy_repo = tenancy_repo
        self._users = users
        self._mask = IdentityMask(users, tenancy_repo)
        self._registry = registry
        self._new_id = new_id
        self._now = clock

    # -- catalogue --------------------------------------------------------

    def strategies(self) -> list[AllocationStrategy]:
        return self._registry.all()

    @staticmethod
    def anonymity_options() -> list[tuple[str, str]]:
        return [(key, label) for key, (label, _) in ANONYMITY_PRESETS.items()]

    @staticmethod
    def release_options() -> list[tuple[str, str]]:
        """When authors see the reviews (ADR 0028)."""
        return list(RELEASE_OPTIONS.items())

    # -- rounds -----------------------------------------------------------

    def create_round(
        self,
        actor: UserId,
        call_id: CallId,
        *,
        per_submission: int,
        strategy_key: str,
        anonymity_key: str = DEFAULT_ANONYMITY,
        opens_at: datetime | None = None,
        closes_at: datetime | None = None,
        release_key: str = DEFAULT_RELEASE.value,
        fee_cents: int | None = None,
        fee_terms: str = "",
        group_reviews: str = GroupReviews.TOGETHER.value,
        per_member: int = 0,
        colleagues: bool = False,
        colleague_rubric: str = "",
        colleagues_named: bool = False,
    ) -> ReviewRound:
        """`colleague_rubric`: the id of a rubric of this space, or empty for the ready-made
        colleague questions (ADR 0041)."""
        call = self._managed_call(actor, call_id)
        who, per_member = self._who_reviews(
            call, strategy_key, group_reviews, per_member, colleagues=colleagues
        )
        rubric_id = self._colleague_rubric(actor, call, colleagues, colleague_rubric)
        anonymity_policy(anonymity_key)
        release_rule(release_key)
        validate_window(opens_at, closes_at)
        per = clean_per_submission(per_submission)
        fee, terms = clean_fee(fee_cents, fee_terms)
        for _attempt in range(2):  # two organizers creating at once: take the next number
            number = max((r.number for r in self._repo.rounds_of_call(call.id)), default=0) + 1
            round_ = ReviewRound(
                RoundId(self._new_id()),
                call.org_id,
                call.space_id,
                call.id,
                number,
                per,
                strategy_key,
                anonymity_key,
                opens_at,
                closes_at,
                release_key,
                fee_cents=fee,
                fee_terms=terms,
                group_reviews=who,
                per_member=per_member,
                colleagues=colleagues,
                colleague_rubric_id=rubric_id,
                colleagues_named=colleagues and colleagues_named,
            )
            try:
                self._repo.add_round(round_)
                return round_
            except DuplicateRound:
                continue
        raise InvalidRound("Another round was created at the same moment. Try again.")

    def update_round(
        self,
        actor: UserId,
        round_id: RoundId,
        *,
        per_submission: int,
        strategy_key: str,
        anonymity_key: str,
        opens_at: datetime | None,
        closes_at: datetime | None,
        release_key: str | None = None,
        fee_cents: int | None = None,
        fee_terms: str = "",
        group_reviews: str | None = None,
        per_member: int | None = None,
        colleagues: bool | None = None,
        colleague_rubric: str | None = None,
        colleagues_named: bool | None = None,
    ) -> ReviewRound:
        """The round's settings, all of them, as the form sends them: no fee means the
        reviews are not paid. Who reviews, and the colleague reviews and their questions,
        cannot change once reviews are written."""
        round_, call = self._managed_round(actor, round_id)
        colleagues = round_.colleagues if colleagues is None else colleagues
        who, per_member = self._who_reviews(
            call,
            strategy_key,
            round_.group_reviews if group_reviews is None else group_reviews,
            round_.per_member if per_member is None else per_member,
            colleagues=colleagues,
        )
        if colleague_rubric is None:
            colleague_rubric = round_.colleague_rubric_id or ""
        rubric_id = self._colleague_rubric(actor, call, colleagues, colleague_rubric)
        if (who, colleagues, rubric_id) != (
            round_.group_reviews,
            round_.colleagues,
            round_.colleague_rubric_id,
        ):
            self._refuse_if_reviewed(
                round_.id, "Reviews have been written, so who reviews can no longer change."
            )
        named = round_.colleagues_named if colleagues_named is None else colleagues_named
        anonymity_policy(anonymity_key)
        release_rule(release_key or round_.release_key)
        validate_window(opens_at, closes_at)
        fee, terms = clean_fee(fee_cents, fee_terms)
        updated = replace(
            round_,
            per_submission=clean_per_submission(per_submission),
            strategy_key=strategy_key,
            anonymity_key=anonymity_key,
            opens_at=opens_at,
            closes_at=closes_at,
            release_key=release_key or round_.release_key,
            fee_cents=fee,
            fee_terms=terms,
            group_reviews=who,
            per_member=per_member,
            colleagues=colleagues,
            colleague_rubric_id=rubric_id,
            colleagues_named=colleagues and named,
        )
        self._repo.update_round(updated)
        return updated

    def delete_round(self, actor: UserId, round_id: RoundId) -> None:
        self._managed_round(actor, round_id)
        self._refuse_if_reviewed(round_id, "Reviews have been written in this round.")
        self._repo.delete_round(round_id)

    def rounds(self, actor: UserId, call_id: CallId) -> list[RoundView]:
        call = self._managed_call(actor, call_id)
        return [self._view(actor, r, call) for r in self._repo.rounds_of_call(call.id)]

    def round_view(self, actor: UserId, round_id: RoundId) -> RoundView:
        round_, call = self._managed_round(actor, round_id)
        return self._view(actor, round_, call)

    def anonymous_spaces(self, space_ids: Iterable[SpaceId]) -> set[SpaceId]:
        """Spaces with a round that hides authors from reviewers or reviewers from one
        another. People who do not manage such a space see neither its member list nor its
        organization's name, which may carry an author's name (ADR 0029)."""
        found: set[SpaceId] = set()
        for space_id in dict.fromkeys(space_ids):
            for call in self._calls.calls_in_space(space_id):
                for round_ in self._repo.rounds_of_call(call.id):
                    policy = round_.anonymity
                    if not (
                        policy.author_visible_to_reviewer
                        and policy.reviewer_visible_to_other_reviewers
                    ):
                        found.add(space_id)
        return found

    # -- allocation -------------------------------------------------------

    def allocate(
        self, actor: UserId, round_id: RoundId, seed: int | None = None
    ) -> AllocationReport:
        """Replace the tasks allocation made with a fresh allocation by the round's strategy.

        Authors are the reviewers (a Party is both), so in a group call groups review
        groups and in an individual one people review people. Reviewers added by hand or by
        invitation stay: their reviews count towards each submission's number, and nobody is
        paired twice with the same work. So an outside reviewer may start before the authors
        are allocated."""
        round_, call = self._managed_round(actor, round_id)
        strategy = self._registry.get(round_.strategy_key)
        if not strategy.automatic and not round_.colleagues:
            raise InvalidRound("This round pairs reviewers by hand. Add tasks one by one.")
        if round_.status(self._now()) is RoundStatus.CLOSED:
            raise InvalidRound("This round has closed.")
        current = self._repo.tasks_of_round(round_.id)
        kept = [t for t in current if t.manual]
        replaced = {t.id for t in current if not t.manual}
        if any(rv.task_id in replaced for rv in self._reviews.reviews_in_round(round_.id)):
            raise InvalidRound("Reviews have been written, so the pairs can no longer be replaced.")
        submissions = self._repo_submissions(call)
        if not submissions:
            raise InvalidRound("There are no submissions to allocate yet.")
        colleague = self._colleague_tasks(round_, call, submissions)
        if not strategy.automatic:  # pairs by hand: only the colleague reviews are made here
            self._repo.replace_allocated_tasks(round_.id, colleague)
            return AllocationReport(0, [], colleague_tasks=len(colleague))
        if call.group_work and round_.members_alone:
            return self._allocate_members(
                round_, call, strategy, submissions, kept, seed, colleague
            )
        groups = self._groups(call.space_id)
        reviewers = self._reviewer_ids(call.space_id)
        authors = {
            party_key(s.author): slot
            for s in submissions
            if (slot := self._slot(s.author, groups)).people <= reviewers  # only reviewers review
        }
        already: dict[str, int] = {}
        for t in kept:
            if t.about_work:
                already[t.submission_id] = already.get(t.submission_id, 0) + 1
        problem = Problem(
            reviewers=list(authors.values()),
            submissions=[Slot(s.id, self._slot(s.author, groups).people) for s in submissions],
            per_submission=round_.per_submission,
            existing=frozenset((party_key(t.reviewer), str(t.submission_id)) for t in kept),
            already=already,
        )
        chosen = strategy.allocate(problem, self._seed() if seed is None else seed)
        by_id = {s.id: s for s in submissions}
        reviewer_party = {party_key(s.author): s.author for s in submissions}
        tasks = [
            ReviewTask(
                TaskId(self._new_id()),
                round_.org_id,
                round_.space_id,
                round_.id,
                reviewer_party[reviewer_key],
                SubmissionId(sub_id),
                self._latest_revision(SubmissionId(sub_id)),
                False,
            )
            for reviewer_key, sub_id in chosen.pairs
        ]
        self._repo.replace_allocated_tasks(round_.id, tasks + colleague)
        gaps = [
            Gap(by_id[SubmissionId(k)].title, round_.per_submission - m)
            for k, m in chosen.shortfall.items()
        ]
        return AllocationReport(len(tasks), gaps, colleague_tasks=len(colleague))

    def _allocate_members(
        self,
        round_: ReviewRound,
        call: Call,
        strategy: AllocationStrategy,
        submissions: list[Submission],
        kept: list[ReviewTask],
        seed: int | None,
        colleague: list[ReviewTask],
    ) -> AllocationReport:
        """Each member of a group that handed in work, who holds the reviewer role, reviews
        `per_member` works of other groups alone (ADR 0040)."""
        groups = self._groups(call.space_id)
        reviewers = self._reviewer_ids(call.space_id)
        members: dict[str, Slot] = {}
        for s in submissions:
            group = party_key(s.author)
            for uid in sorted(slot_of(s.author, groups).people & reviewers):
                key = party_key(UserParty(uid))
                members.setdefault(key, Slot(key, frozenset({uid}), group))
        already: dict[str, int] = {}
        for t in kept:
            already[t.submission_id] = already.get(t.submission_id, 0) + 1
        problem = Problem(
            reviewers=list(members.values()),
            submissions=[
                Slot(s.id, slot_of(s.author, groups).people, party_key(s.author))
                for s in submissions
            ],
            per_submission=0,
            existing=frozenset((party_key(t.reviewer), str(t.submission_id)) for t in kept),
            already=already,
            per_reviewer=round_.per_member,
        )
        chosen = strategy.allocate(problem, self._seed() if seed is None else seed)
        tasks = [
            ReviewTask(
                TaskId(self._new_id()),
                round_.org_id,
                round_.space_id,
                round_.id,
                UserParty(reviewer_key.removeprefix("user:")),
                SubmissionId(sub_id),
                self._latest_revision(SubmissionId(sub_id)),
                False,
            )
            for reviewer_key, sub_id in chosen.pairs
        ]
        self._repo.replace_allocated_tasks(round_.id, tasks + colleague)
        return AllocationReport(len(tasks), [], len(chosen.short_reviewers), len(colleague))

    def _colleague_tasks(
        self, round_: ReviewRound, call: Call, submissions: list[Submission]
    ) -> list[ReviewTask]:
        """Each member of a group, who holds the reviewer role, reviews each colleague: the
        other members of the group, whether they review or not (ADR 0041)."""
        if not (round_.colleagues and call.group_work):
            return []
        groups = self._groups(call.space_id)
        reviewers = self._reviewer_ids(call.space_id)
        tasks: list[ReviewTask] = []
        for s in submissions:
            if not isinstance(s.author, GroupParty):
                continue
            members = sorted(groups.get(GroupId(s.author.group_id), frozenset()))
            revision = self._latest_revision(s.id)
            for reviewer in members:
                if reviewer not in reviewers:
                    continue
                tasks += [
                    ReviewTask(
                        TaskId(self._new_id()),
                        round_.org_id,
                        round_.space_id,
                        round_.id,
                        UserParty(reviewer),
                        s.id,
                        revision,
                        False,
                        subject=colleague,
                    )
                    for colleague in members
                    if colleague != reviewer
                ]
        return tasks

    def colleague_rubrics(self, actor: UserId, call_id: CallId) -> list[tuple[str, str]]:
        """(id, name) of the rubrics an organizer may ask about colleagues (ADR 0041)."""
        call = self._managed_call(actor, call_id)
        if self._rubrics is None or not call.group_work:
            return []
        return [(r.id, r.name) for r in self._rubrics.rubrics(actor, call.space_id)]

    def _reviewer_ids(self, space_id: SpaceId) -> frozenset[str]:
        """People who hold the reviewer role: the pool automatic allocation draws from."""
        return frozenset(
            str(m.user_id)
            for m in self._tenancy_repo.space_members(space_id)
            if Role.REVIEWER in m.roles
        )

    def reviewer_options(self, actor: UserId, round_id: RoundId) -> list[ReviewerOption]:
        """Everyone who could be added by hand: the space's people and groups."""
        _, call = self._managed_round(actor, round_id)
        members = self._tenancy.members(actor, call.space_id)
        options = [
            ReviewerOption(UserParty(m.user_id), m.display_name)
            for m in members
            if m.roles & PAIRABLE_ROLES
        ]
        options += [
            ReviewerOption(GroupParty(g.id), f"{g.name} (group)")
            for g in self._tenancy_repo.groups_in_space(call.space_id)
        ]
        return options

    def add_task(
        self, actor: UserId, round_id: RoundId, submission_id: SubmissionId, reviewer: Party
    ) -> ReviewTask:
        round_, call = self._managed_round(actor, round_id)
        submission = self._calls.get_submission(submission_id)
        if submission is None or submission.call_id != call.id:
            raise NotFound
        groups = self._groups(call.space_id)
        if isinstance(reviewer, UserParty):
            member = self._tenancy_repo.space_member(call.space_id, UserId(reviewer.user_id))
            if member is None or not member.roles & PAIRABLE_ROLES:
                raise NotFound
        elif GroupId(reviewer.group_id) not in groups:
            raise NotFound
        if conflicts(self._slot(reviewer, groups), self._slot(submission.author, groups)):
            raise InvalidRound("Reviewers cannot review their own work or their own group's.")
        task = ReviewTask(
            TaskId(self._new_id()),
            round_.org_id,
            round_.space_id,
            round_.id,
            reviewer,
            submission.id,
            self._latest_revision(submission.id),
            True,
        )
        try:
            self._repo.add_tasks([task])
        except DuplicateTask:
            raise InvalidRound("That reviewer already has this submission.") from None
        return task

    def remove_task(self, actor: UserId, task_id: TaskId) -> None:
        task = self._repo.get_task(task_id)
        if task is None:
            raise NotFound
        self._managed_round(actor, task.round_id)
        if self._reviews.review_of_task(task.id) is not None:
            raise InvalidRound("This reviewer has already started a review.")
        self._repo.delete_task(task_id)

    def mark_paid(self, actor: UserId, task_id: TaskId, *, paid: bool) -> ReviewTask:
        """The organizer notes that she paid (or has not paid) a handed-in review of a paid
        round. peerview.it handles no money; this is the organizer's note (ADR 0030)."""
        task = self._repo.get_task(task_id)
        if task is None:
            raise NotFound
        round_, _ = self._managed_round(actor, task.round_id)
        if round_.fee_cents is None:
            raise InvalidRound("The reviews of this round are not paid.")
        review = self._reviews.review_of_task(task.id)
        if review is None or not review.submitted:
            raise InvalidRound("A review can be marked paid once it is handed in.")
        at = self._now() if paid else None
        self._repo.set_task_paid(task.id, at)
        return replace(task, paid_at=at)

    # -- the reviewer's side ----------------------------------------------

    def my_tasks(self, actor: UserId, space_id: SpaceId) -> list[MyTask]:
        """Tasks that are mine or my groups', in rounds that have opened. Authors are not
        named here: who may see them is the anonymity policy's business (M6)."""
        self._tenancy.space_view(actor, space_id)  # NotFound for outsiders
        parties: list[Party] = [UserParty(actor)]
        parties += [
            GroupParty(g.id)
            for g in self._tenancy_repo.groups_in_space(space_id)
            if actor in g.members
        ]
        now = self._now()
        result: list[MyTask] = []
        for task in self._repo.tasks_for_parties(space_id, parties):
            round_ = self._repo.get_round(task.round_id)
            call = self._calls.get_call(round_.call_id) if round_ else None
            submission = self._calls.get_submission(task.submission_id)
            if round_ is None or call is None or submission is None or not call.published:
                continue
            status = round_.status(now)
            if status is RoundStatus.SCHEDULED:
                continue
            review = self._reviews.review_of_task(task.id)
            state = (
                "not started" if review is None else ("submitted" if review.submitted else "draft")
            )
            result.append(
                MyTask(
                    task,
                    call.id,
                    call.title,
                    submission.title,
                    round_.number,
                    status,
                    round_.closes_at,
                    state,
                    round_.fee_cents,
                    round_.fee_terms,
                    task.paid_at,
                    self._mask.people([task.subject])[task.subject] if task.subject else "",
                )
            )
        far = datetime.max.replace(tzinfo=now.tzinfo)
        return sorted(result, key=lambda t: (t.closes_at or far, t.call_title, t.round_number))

    # -- helpers ----------------------------------------------------------

    def _managed_call(self, actor: UserId, call_id: CallId) -> Call:
        call = self._calls.get_call(call_id)
        if call is None:
            raise NotFound
        view = self._tenancy.space_view(actor, call.space_id)
        if Permission.ROUNDS_MANAGE not in view.permissions:
            raise Forbidden
        return call

    def _managed_round(self, actor: UserId, round_id: RoundId) -> tuple[ReviewRound, Call]:
        round_ = self._repo.get_round(round_id)
        if round_ is None:
            raise NotFound
        return round_, self._managed_call(actor, round_.call_id)

    def _who_reviews(
        self, call: Call, strategy_key: str, who: str, per_member: int, *, colleagues: bool
    ) -> tuple[str, int]:
        """Who reviews other groups' work, checked against the call and the allocation rule
        (ADR 0040). In a call for people, people review people: the choice does not apply."""
        strategy = self._registry.get(strategy_key)  # UnknownStrategy for a bad key
        for_members = getattr(strategy, "for_members", False)
        alone = call.group_work and group_reviews(who) is GroupReviews.ALONE
        if for_members and not alone:
            raise InvalidRound(
                f"'{strategy.label}' is for rounds where each member of a group reviews alone."
            )
        if not alone:
            return GroupReviews.TOGETHER.value, 0
        if strategy.automatic and not for_members:
            names = ", ".join(
                f"'{s.label}'"
                for s in self._registry.all()
                if getattr(s, "for_members", False) or not s.automatic
            )
            raise InvalidRound(f"When each member reviews alone, choose {names}.")
        if colleagues and per_member == 0:
            return GroupReviews.ALONE.value, 0  # a round of colleague reviews only
        return GroupReviews.ALONE.value, clean_per_member(per_member)

    def _colleague_rubric(
        self, actor: UserId, call: Call, colleagues: bool, chosen: str
    ) -> RubricId | None:
        """The questions about each colleague: a rubric of this space, or the ready-made
        ones, made the first time and then reused (ADR 0041)."""
        if not colleagues:
            return None
        if not call.group_work:
            raise InvalidRound("Colleague reviews are for calls where groups hand in work.")
        if self._rubrics is None:
            raise InvalidRound("This site cannot ask about colleagues yet.")
        own = self._rubrics.rubrics(actor, call.space_id)
        if chosen:
            if not any(r.id == chosen for r in own):
                raise InvalidRound("Choose the questions about each colleague.")
            return RubricId(chosen)
        ready = next((r for r in own if r.name == COLLEAGUE_REVIEW_NAME), None)
        if ready is None:
            ready = self._rubrics.create_from(actor, call.space_id, colleague_review())
        return ready.id

    def _refuse_if_reviewed(self, round_id: RoundId, message: str) -> None:
        if self._reviews.reviews_in_round(round_id):
            raise InvalidRound(message)

    def _repo_submissions(self, call: Call) -> list[Submission]:
        return self._calls.submissions_in_call(call.id)

    def _latest_revision(self, submission_id: SubmissionId) -> int:
        return max((r.number for r in self._calls.revision_infos(submission_id)), default=1)

    def _groups(self, space_id: SpaceId) -> dict[GroupId, frozenset[UserId]]:
        return {g.id: g.members for g in self._tenancy_repo.groups_in_space(space_id)}

    @staticmethod
    def _slot(party: Party, groups: dict[GroupId, frozenset[UserId]]) -> Slot:
        return slot_of(party, groups)

    def _seed(self) -> int:
        return int.from_bytes(hashlib.sha256(self._new_id().encode()).digest()[:4], "big")

    def _view(self, actor: UserId, round_: ReviewRound, call: Call) -> RoundView:
        strategy = self._registry.get(round_.strategy_key)
        submissions = {s.id: s for s in self._repo_submissions(call)}
        tasks = self._repo.tasks_of_round(round_.id)
        # Only organizers see this view, and they see everyone (ADR 0028), except who
        # reviews their own work: there they are its author (ADR 0029).
        names = self._mask.names(
            [t.reviewer for t in tasks] + [s.author for s in submissions.values()]
        )
        own = {sid for sid, s in submissions.items() if self._mask.belongs(actor, s.author)}
        labels = {t.id: names[t.reviewer] for t in tasks}
        about = self._mask.people([t.subject for t in tasks if t.subject])
        for sid in own:
            mine = sorted((t for t in tasks if t.submission_id == sid), key=lambda t: t.id)
            masked = self._mask.reviewers(
                [t.reviewer for t in mine], round_.anonymity, Viewer.AUTHOR
            )
            labels.update({t.id: label for t, label in zip(mine, masked, strict=True)})
        started = {rv.task_id: rv for rv in self._reviews.reviews_in_round(round_.id)}

        def state(t: ReviewTask) -> str:
            if t.id not in started:
                return "not started"
            return "submitted" if started[t.id].submitted else "draft"

        views = [
            TaskView(
                t,
                labels[t.id],
                names[submissions[t.submission_id].author],
                submissions[t.submission_id].title,
                state(t),
                t.submission_id in own,
                round_.fee_cents is not None
                and state(t) == "submitted"
                and t.submission_id not in own,
                about[t.subject] if t.subject else "",
            )
            for t in tasks
            if t.submission_id in submissions
        ]
        views.sort(
            key=lambda v: (v.submission_title.lower(), bool(v.about), v.reviewer_label.lower())
        )
        count: dict[SubmissionId, int] = {}
        for t in tasks:
            if t.about_work:
                count[t.submission_id] = count.get(t.submission_id, 0) + 1
        alone = call.group_work and round_.members_alone
        gaps = [
            Gap(s.title, count.get(s.id, 0))
            for s in submissions.values()
            if not alone and count.get(s.id, 0) < round_.per_submission
        ]
        return RoundView(
            round_,
            round_.status(self._now()),
            strategy.label,
            ANONYMITY_PRESETS[round_.anonymity_key][0],
            RELEASE_OPTIONS[round_.release_key],
            strategy.automatic,
            views,
            gaps,
            len(submissions),
            reviewers_label(round_, call),
        )
