"""The review workspace: answering a rubric, pinning comments, group-shared editing."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime

from peerview.application.artifacts import (
    ArtifactError,
    ArtifactRegistry,
    ArtifactType,
    HasParts,
    NamesPlaces,
    Part,
    anonymous_copy,
    render_work,
)
from peerview.application.criteria import CriterionError, CriterionRegistry
from peerview.application.identity_mask import IdentityMask
from peerview.application.ports import (
    CallRepository,
    DuplicateReview,
    ReviewRepository,
    RoundRepository,
    RubricRepository,
    TenancyRepository,
    UserRepository,
)
from peerview.application.tenancy import Forbidden, NotFound, TenancyService
from peerview.domain.anonymity import Viewer
from peerview.domain.calls import Call, Revision, Submission
from peerview.domain.identity import UserId
from peerview.domain.party import GroupParty, Party, UserParty
from peerview.domain.reviews import (
    WHOLE_WORK,
    Annotation,
    AnnotationId,
    EditConflict,
    InvalidReview,
    Review,
    ReviewClosed,
    ReviewEdit,
    ReviewId,
    clean_comment,
)
from peerview.domain.rounds import ReviewRound, ReviewTask, RoundStatus, TaskId
from peerview.domain.rubrics import Criterion, RubricId
from peerview.domain.tenancy import GroupId, Permission

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class QuestionView:
    criterion: Criterion
    input_html: str  # the plugin's input, filled with the saved answer
    answer: str
    error: str | None = None


@dataclass(frozen=True)
class AnnotationView:
    annotation: Annotation
    author_label: str
    can_delete: bool
    place: str = ""  # where it is pinned, when the type names places ("Page 3", ADR 0032)
    href: str = ""  # what opens the page at that place, when the work has parts (ADR 0035)


@dataclass(frozen=True)
class EditView:
    version: int
    user_label: str
    at: datetime


@dataclass(frozen=True)
class Workspace:
    task: ReviewTask
    call: Call
    submission: Submission
    revision: Revision
    round: ReviewRound
    artifact_type: ArtifactType
    artifact_html: str
    raw_url: str
    questions: list[QuestionView]
    rubric_name: str | None
    review: Review | None
    version: int  # 0 until the first save
    can_edit: bool
    closed: bool
    reviewer_label: str
    shared: bool  # a group review: several people may edit
    annotations: list[AnnotationView]
    trail: list[EditView]
    annotatable: bool
    author_label: str  # the author's name, or "Anonymous author" (ADR 0028)
    about: str | None = None  # a colleague review: the colleague's name (ADR 0041)


@dataclass(frozen=True)
class Access:
    task: ReviewTask
    round: ReviewRound
    call: Call
    is_reviewer: bool  # you, or your group, were given the task
    can_edit: bool
    manager: bool = False  # organizers see everyone (ADR 0028)


class ReviewsService:
    def __init__(
        self,
        repo: ReviewRepository,
        rounds_repo: RoundRepository,
        calls_repo: CallRepository,
        rubrics_repo: RubricRepository,
        tenancy: TenancyService,
        tenancy_repo: TenancyRepository,
        users: UserRepository,
        criteria: CriterionRegistry,
        artifacts: ArtifactRegistry,
        new_id: Callable[[], str],
        clock: Callable[[], datetime],
    ) -> None:
        self._repo = repo
        self._rounds = rounds_repo
        self._calls = calls_repo
        self._rubrics = rubrics_repo
        self._tenancy = tenancy
        self._tenancy_repo = tenancy_repo
        self._users = users
        self._mask = IdentityMask(users, tenancy_repo)
        self._criteria = criteria
        self._artifacts = artifacts
        self._new_id = new_id
        self._now = clock
        self._hand_in_listeners: list[Callable[[ReviewTask], None]] = []

    def when_handed_in(self, listener: Callable[[ReviewTask], None]) -> None:
        """Call `listener` with the task each time a review is handed in for the first time
        (the feedback service releases it to authors and notifies them, ADR 0028)."""
        self._hand_in_listeners.append(listener)

    # -- reading ----------------------------------------------------------

    def workspace(
        self,
        actor: UserId,
        task_id: TaskId,
        *,
        draft: Mapping[str, str] | None = None,
        errors: Mapping[str, str] | None = None,
        part: str = "",
    ) -> Workspace:
        """Everything the review page shows. `draft` and `errors` re-show unsaved answers;
        `part` opens work that has parts at one of them (a file of code, ADR 0035)."""
        access = self._access(actor, task_id)
        task, round_, call = access.task, access.round, access.call
        submission = self._calls.get_submission(task.submission_id)
        revision = self._calls.get_revision(task.submission_id, task.revision_number)
        if submission is None or revision is None:
            raise NotFound
        review = self._repo.review_of_task(task.id)
        saved = review.answers if review else {}
        shown = {**saved, **(draft or {})}
        artifact_type = self._artifacts.get(call.artifact_type)
        raw_url = f"/tasks/{task.id}/raw"
        questions: list[QuestionView] = []
        rubric_name = None
        rubric_id = self._rubric_id(access)
        if rubric_id is not None:
            rubric = self._rubrics.get_rubric(rubric_id)
            rubric_name = rubric.name if rubric else None
            for c in self._rubrics.criteria_of(rubric_id):
                kind = self._criteria.get(c.type_key)
                value = shown.get(c.id, "")
                html = kind.render_html(c.config, f"criterion-{c.id}", value)
                questions.append(QuestionView(c, html, value, (errors or {}).get(c.id)))
        # A review of a colleague asks about the person: the work is not shown (ADR 0041)
        colleague = task.subject
        annotatable = bool(artifact_type.annotation_kind) and colleague is None
        about = self._mask.people([colleague])[colleague] if colleague else None
        return Workspace(
            task,
            call,
            submission,
            revision,
            round_,
            artifact_type,
            render_work(artifact_type, revision.artifact, raw_url, part) if about is None else "",
            raw_url,
            questions,
            rubric_name,
            review,
            review.version if review else 0,
            access.can_edit,
            round_.status(self._now()) is RoundStatus.CLOSED,
            self._party_label(task.reviewer),
            isinstance(task.reviewer, GroupParty),
            self._annotation_views(actor, review, access) if review else [],
            self._trail(review) if review else [],
            annotatable,
            self._author_label(access, submission),
            about,
        )

    def raw(self, actor: UserId, task_id: TaskId) -> Revision:
        """The revision a task points at, for the artifact viewer (for example a PDF)."""
        access = self._access(actor, task_id)
        revision = self._calls.get_revision(access.task.submission_id, access.task.revision_number)
        if revision is None:
            raise NotFound
        if access.manager or access.round.anonymity.may_see_author(Viewer.REVIEWER):
            return revision
        artifact_type = self._artifacts.get(access.call.artifact_type)
        try:
            return replace(revision, artifact=anonymous_copy(artifact_type, revision.artifact))
        except ArtifactError:
            logger.warning("Could not make an anonymous copy of a revision for its reviewer")
            raise NotFound from None

    def raw_part(self, actor: UserId, task_id: TaskId, name: str) -> Part:
        """One part of the work a task points at (a file of code, ADR 0035), as a piece of the
        review page."""
        revision = self.raw(actor, task_id)
        kind = self._artifacts.get(revision.artifact.type_key)
        found = None
        if isinstance(kind, HasParts):
            found = kind.part(revision.artifact, name, f"/tasks/{task_id}/raw")
        if found is None:
            raise NotFound
        return found

    def place_href(self, actor: UserId, task_id: TaskId, selector: Mapping[str, str]) -> str:
        """What to add to the review page's address to open it where a comment is pinned."""
        kind = self._artifacts.get(self._access(actor, task_id).call.artifact_type)
        return kind.part_of(selector) if isinstance(kind, HasParts) else ""

    # -- the review form --------------------------------------------------

    def save(
        self,
        actor: UserId,
        task_id: TaskId,
        answers: Mapping[str, str],
        expected_version: int,
        *,
        submit: bool = False,
    ) -> Review:
        """Save a draft (or submit). Raises CriterionErrors for bad answers, InvalidReview for
        missing required ones on submit, EditConflict if someone saved since you loaded.

        With no rubric questions, the comments on the work are the review: it is handed in
        like any other, once it has at least one."""
        access = self._access(actor, task_id, write=True)
        existing = self._repo.review_of_task(task_id)
        rubric_id = self._rubric_id(access)
        clean, problems = self._check(rubric_id, answers)
        if problems:
            raise AnswerErrors(problems)
        final = submit or bool(existing and existing.submitted)
        if final:
            missing = self._missing_required(rubric_id, clean)
            if missing:
                raise InvalidReview("Answer the required questions: " + ", ".join(missing) + ".")
            if not self._has_questions(rubric_id) and not (
                existing and self._repo.annotations_of(existing.id)
            ):
                raise InvalidReview("Add at least one comment on the work before you submit.")
        review = self._store(actor, access, existing, clean, expected_version, final)
        if final and not (existing and existing.submitted):
            for listener in self._hand_in_listeners:
                listener(access.task)
        return review

    # -- annotations ------------------------------------------------------

    def add_annotation(
        self, actor: UserId, task_id: TaskId, selector: Mapping[str, str], body: str
    ) -> Annotation:
        """A comment pinned to a place (the selector), or about the whole work when nothing is
        selected. Every kind of work takes comments on the whole of it."""
        access = self._access(actor, task_id, write=True)
        if access.task.subject is not None:
            raise InvalidReview(
                "This review is about a colleague, not the work: answer the questions instead."
            )
        call = access.call
        artifact_type = self._artifacts.get(call.artifact_type)
        revision = self._calls.get_revision(access.task.submission_id, access.task.revision_number)
        if revision is None:
            raise NotFound
        kind, normalised = WHOLE_WORK, {}
        if any(value.strip() for value in selector.values()):
            if not artifact_type.annotation_kind:
                raise InvalidReview("Comments cannot be pinned to this kind of work yet.")
            try:
                normalised = artifact_type.check_selector(revision.artifact, selector)
            except ArtifactError as e:
                raise InvalidReview(str(e)) from None
            kind = artifact_type.annotation_kind
        text = clean_comment(body)
        review = self._repo.review_of_task(task_id)
        if review is None:  # the first thing written is a pinned comment: start the review
            review = self._store(actor, access, None, {}, 0, False)
        annotation = Annotation(
            AnnotationId(self._new_id()),
            review.org_id,
            review.space_id,
            review.id,
            access.task.revision_number,
            kind,
            normalised,
            text,
            actor,
            self._now(),
        )
        self._repo.add_annotation(annotation)
        return annotation

    def delete_annotation(
        self, actor: UserId, task_id: TaskId, annotation_id: AnnotationId
    ) -> None:
        self._access(actor, task_id, write=True)
        review = self._repo.review_of_task(task_id)
        annotation = self._repo.get_annotation(annotation_id)
        if review is None or annotation is None or annotation.review_id != review.id:
            raise NotFound
        self._repo.delete_annotation(annotation_id)

    # -- helpers ----------------------------------------------------------

    def _access(self, actor: UserId, task_id: TaskId, *, write: bool = False) -> Access:
        task = self._rounds.get_task(task_id)
        round_ = self._rounds.get_round(task.round_id) if task else None
        call = self._calls.get_call(round_.call_id) if round_ else None
        if task is None or round_ is None or call is None:
            raise NotFound
        view = self._tenancy.space_view(actor, call.space_id)  # NotFound for outsiders
        manager = Permission.ROUNDS_MANAGE in view.permissions
        mine = self._is_reviewer(actor, task.reviewer)
        if manager and not mine and self._authored(actor, task):
            manager = False  # her own work's reviews: she reads them as its author (ADR 0029)
        if not mine and not manager:
            raise NotFound  # other people's tasks do not exist for you
        status = round_.status(self._now())
        if mine and not manager and (not call.published or status is RoundStatus.SCHEDULED):
            raise NotFound
        can_edit = mine and status is not RoundStatus.CLOSED
        if write:
            if not mine:
                raise Forbidden  # staff can read a review, only the reviewer writes it
            if status is RoundStatus.CLOSED:
                raise ReviewClosed
        return Access(task, round_, call, mine, can_edit, manager)

    def _authored(self, actor: UserId, task: ReviewTask) -> bool:
        submission = self._calls.get_submission(task.submission_id)
        return submission is not None and self._mask.belongs(actor, submission.author)

    def _is_reviewer(self, actor: UserId, party: Party) -> bool:
        if isinstance(party, UserParty):
            return party.user_id == actor
        group = self._tenancy_repo.get_group(GroupId(party.group_id))
        return group is not None and actor in group.members

    @staticmethod
    def _rubric_id(access: Access) -> RubricId | None:
        """What the reviewer answers: the round's colleague questions for a review of a
        colleague (ADR 0041), else the call's rubric."""
        if access.task.subject is not None:
            return access.round.colleague_rubric_id
        return access.call.rubric_id

    def _check(
        self, rubric_id: RubricId | None, answers: Mapping[str, str]
    ) -> tuple[dict[str, str], dict[str, str]]:
        clean: dict[str, str] = {}
        problems: dict[str, str] = {}
        if rubric_id is None:
            return clean, problems
        for c in self._rubrics.criteria_of(rubric_id):
            kind = self._criteria.get(c.type_key)
            try:
                value = kind.check_answer(c.config, answers.get(c.id, ""))
            except CriterionError as e:
                problems[c.id] = str(e)
                continue
            if value:
                clean[c.id] = value
        return clean, problems

    def _has_questions(self, rubric_id: RubricId | None) -> bool:
        return rubric_id is not None and bool(self._rubrics.criteria_of(rubric_id))

    def _missing_required(self, rubric_id: RubricId | None, clean: Mapping[str, str]) -> list[str]:
        if rubric_id is None:
            return []
        return [
            c.title
            for c in self._rubrics.criteria_of(rubric_id)
            if c.required and c.id not in clean
        ]

    def _store(
        self,
        actor: UserId,
        access: Access,
        existing: Review | None,
        answers: dict[str, str],
        expected_version: int,
        submitted: bool,
    ) -> Review:
        now = self._now()
        task = access.task
        if existing is None:
            if expected_version != 0:
                raise EditConflict
            review = Review(
                ReviewId(self._new_id()), task.org_id, task.space_id, task.round_id, task.id,
                answers, 1, submitted, actor, now,
            )  # fmt: skip
            try:
                self._repo.add_review(review, ReviewEdit(review.id, 1, actor, now))
            except DuplicateReview:
                raise EditConflict from None  # a group mate saved first
            return review
        if existing.version != expected_version and existing.updated_by != actor:
            # Someone else saved after you loaded the page. Your own earlier saves (for example
            # an autosave that finished while you pressed Submit) are not a conflict.
            raise EditConflict
        expected_version = existing.version
        review = replace(
            existing,
            answers=answers,
            version=existing.version + 1,
            submitted=submitted,
            updated_by=actor,
            updated_at=now,
        )
        edit = ReviewEdit(review.id, review.version, actor, now)
        if not self._repo.update_review(review, expected_version, edit):
            raise EditConflict
        return review

    def _author_label(self, access: Access, submission: Submission) -> str:
        viewer = Viewer.ORGANIZER if access.manager else Viewer.REVIEWER
        return self._mask.author(submission.author, access.round.anonymity, viewer)

    def _party_label(self, party: Party) -> str:
        """The reviewer's own name, or their group's: shown to them and to organizers."""
        return self._mask.name(party)

    def _names(self, ids: list[UserId]) -> dict[UserId, str]:
        return self._mask.people(ids)

    def _annotation_views(
        self, actor: UserId, review: Review, access: Access
    ) -> list[AnnotationView]:
        found = self._repo.annotations_of(review.id)
        names = self._names([a.created_by for a in found])
        kind = self._artifacts.get(access.call.artifact_type)
        return [
            AnnotationView(
                a,
                names.get(a.created_by, "Unknown"),
                access.can_edit,
                kind.place_of(a.selector) if isinstance(kind, NamesPlaces) else "",
                kind.part_of(a.selector) if isinstance(kind, HasParts) else "",
            )
            for a in found
        ]

    def _trail(self, review: Review) -> list[EditView]:
        edits = self._repo.edits_of(review.id)
        names = self._names([e.user_id for e in edits])
        return [EditView(e.version, names.get(e.user_id, "Unknown"), e.at) for e in edits]


class AnswerErrors(Exception):
    """Some answers are not acceptable: criterion id -> message."""

    def __init__(self, problems: dict[str, str]) -> None:
        super().__init__("some answers are not acceptable")
        self.problems = problems
