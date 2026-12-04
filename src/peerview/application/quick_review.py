"""Request a review in one step (ADR 0018).

For someone who just wants feedback on a file: one request makes the review space, publishes a
call, submits the file, opens a round and creates one personal invitation per reviewer, and
peerview.it can mail them. It composes the other services; it adds no rules of its own.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta, tzinfo

from peerview.application.artifacts import (
    ArtifactError,
    ArtifactRegistry,
    ClaimsFiles,
    HasUploadOptions,
    NamesItself,
    Upload,
)
from peerview.application.calls import CallsService, ShareLimitReached
from peerview.application.criteria import CriterionError
from peerview.application.invitations import InvitationsService
from peerview.application.ports import MailError, UserRepository
from peerview.application.rounds import RoundsService
from peerview.application.rubrics import RubricsService
from peerview.application.tenancy import TenancyService, VerificationRequired
from peerview.application.work_files import megabytes
from peerview.domain.calls import CallAccess, CallId, InvalidCall, SubmissionId, clean_title
from peerview.domain.identity import Email, UserId
from peerview.domain.invitations import InvalidInvitation
from peerview.domain.policy import Action
from peerview.domain.rounds import DEFAULT_ANONYMITY, RoundId
from peerview.domain.rubrics import VoteScale, statement_and_vote
from peerview.domain.tenancy import MAX_NAME_LENGTH, OrgRole, Role, SpaceId

DEFAULT_DAYS = 14
MAX_DAYS = 365
DUE_TIME = time(16, 0)  # reviews are due at 16:00 unless the organizer says otherwise
GENERAL_PRESET = "general"


# What an author may choose when they ask for reviews themselves (ADR 0029): they never see
# who wrote which review, and they may hide their own name from the reviewers too.
AUTHOR_ANONYMITY = (DEFAULT_ANONYMITY, "double_anonymous")


class InvalidReviewRequest(ValueError):
    """Something in the request cannot work. The message is for the person."""


@dataclass(frozen=True)
class ReviewRequest:
    title: str
    upload: Upload  # a PDF, a text file, pasted text or a web page's address
    reviewers: Sequence[Email]
    cover_letter: str = ""
    send_emails: bool = True
    due: datetime | None = None  # when the reviews are due; two weeks from today if empty
    due_time: time = DUE_TIME  # the time of day for the default due date
    zone: tzinfo = UTC  # the organizer's time zone, for the default due date
    anonymity_key: str = DEFAULT_ANONYMITY  # one of AUTHOR_ANONYMITY
    vote: VoteScale | None = None  # every review ends with a statement and a vote (ADR 0036)


def default_due(now: datetime, zone: tzinfo, at: time = DUE_TIME) -> datetime:
    """Two weeks from today in the organizer's zone, at `at` (16:00), as UTC."""
    day = now.astimezone(zone).date() + timedelta(days=DEFAULT_DAYS)
    return datetime.combine(day, at, zone).astimezone(UTC)


@dataclass(frozen=True)
class InviteResult:
    address: str
    token: str  # shown once, to copy
    sent: bool  # peerview.it mailed it
    error: str | None = None  # why it was not mailed


@dataclass(frozen=True)
class ReviewRequested:
    space_id: SpaceId
    call_id: CallId
    submission_id: SubmissionId
    round_id: RoundId
    invites: tuple[InviteResult, ...]
    not_invited: tuple[str, ...]  # left out because the sharing limit was reached
    title: str = ""  # as given, or as the work named itself (a web page's title)


class QuickReviewService:
    def __init__(
        self,
        tenancy: TenancyService,
        calls: CallsService,
        rounds: RoundsService,
        invitations: InvitationsService,
        artifacts: ArtifactRegistry,
        users: UserRepository,
        now: Callable[[], datetime],
        rubrics: RubricsService,
    ) -> None:
        self._rubrics = rubrics
        self._tenancy = tenancy
        self._calls = calls
        self._rounds = rounds
        self._invitations = invitations
        self._artifacts = artifacts
        self._users = users
        self._now = now

    def request_review(self, actor: UserId, request: ReviewRequest) -> ReviewRequested:
        # Check everything that can be checked first, so a refusal leaves nothing behind.
        user = self._users.get(actor)
        if user is None:
            raise InvalidReviewRequest("Log in first.")
        if not request.reviewers:
            raise InvalidReviewRequest("Add at least one reviewer's email address.")
        if request.anonymity_key not in AUTHOR_ANONYMITY:
            raise InvalidReviewRequest("Choose whether reviewers may see your name.")
        now = self._now()
        due = request.due or default_due(now, request.zone, request.due_time)
        if due <= now:
            raise InvalidReviewRequest("That due date has passed. Choose today or a later day.")
        if due > now + timedelta(days=MAX_DAYS):
            raise InvalidReviewRequest("Choose a due date within the next year.")
        upload, kind = self._recognise(request.upload)
        plugin = self._artifacts.get(kind)
        # ArtifactError now, not after the space exists: the kind's own checks and, for a
        # video, the room this person has left (ADR 0037)
        artifact = self._calls.checked(actor, kind, upload)
        named = plugin.title_of(artifact) if isinstance(plugin, NamesItself) else ""
        try:
            title = clean_title(request.title.strip() or named[:200])
        except InvalidCall as error:
            raise InvalidReviewRequest(f"Give the review a title: {error}.") from None
        ending = statement_and_vote(request.vote) if request.vote is not None else None
        if ending is not None:
            try:
                self._rubrics.check_template(ending)
            except CriterionError as error:
                raise InvalidReviewRequest(f"Check the vote: {error}") from None
        if request.send_emails and not user.email_verified:
            raise VerificationRequired(Action.INVITE)  # the mail goes out in their name

        org = self._organization(actor, user.display_name or "My")
        space = self._tenancy.create_space(actor, org, title[:MAX_NAME_LENGTH])
        self._tenancy.change_roles(actor, space.id, actor, {Role.ORGANIZER, Role.AUTHOR})
        call = self._calls.create_call(
            actor, space.id, title=title, artifact_type=kind, published=True,
            access=CallAccess.PROTECTED,
        )  # fmt: skip
        if ending is not None:  # every review ends with a statement and a vote (ADR 0036)
            rubric = self._rubrics.create_from(actor, space.id, ending)
            self._rubrics.attach(actor, call.id, rubric.id)
        submission = self._calls.submit(actor, call.id, title=title, upload=upload)
        round_ = self._rounds.create_round(
            actor, call.id, per_submission=min(len(request.reviewers), 5),
            strategy_key="manual", closes_at=due, anonymity_key=request.anonymity_key,
        )  # fmt: skip

        invites: list[InviteResult] = []
        left_out: list[str] = []
        for email in request.reviewers:
            try:
                _, token = self._invitations.invite(actor, round_.id, email.value, [submission.id])
            except ShareLimitReached:
                left_out.append(email.value)
                continue
            except InvalidInvitation as error:  # cannot happen for a fresh round; keep it honest
                left_out.append(f"{email.value} ({error})")
                continue
            invites.append(self._deliver(actor, round_.id, email, token, request))
        return ReviewRequested(
            space.id, call.id, submission.id, round_.id, tuple(invites), tuple(left_out), title
        )

    def file_choices(self) -> list[FileChoice]:
        """The choices kinds of work offer for a file ("Reviewers may download the video"),
        each with the endings of the files it is about."""
        return [
            FileChoice(option.name, option.label, kind.accept)
            for kind in self._artifacts.all()
            if isinstance(kind, HasUploadOptions)
            for option in kind.upload_options
        ]

    def check_upload(self, upload: Upload) -> None:
        """What can be checked before signing in (ADR 0024): the kind and size of a file.
        Raises ArtifactError. A web page waits: only accounts make peerview.it fetch."""
        if upload.content is None and upload.file is None:
            return
        upload, kind = self._recognise(upload)
        self._artifacts.get(kind).ingest(upload)

    # -- helpers ----------------------------------------------------------------------------

    def _deliver(
        self, actor: UserId, round_id: RoundId, email: Email, token: str, request: ReviewRequest
    ) -> InviteResult:
        if not request.send_emails:
            return InviteResult(email.value, token, False)
        try:
            self._invitations.send(actor, round_id, token, request.cover_letter)
        except (MailError, OSError) as error:
            return InviteResult(
                email.value, token, False, f"The email could not be sent ({error})."
            )
        return InviteResult(email.value, token, True)

    def _organization(self, actor: UserId, name: str):
        owned = [o for o, role in self._tenancy.my_organizations(actor) if role is OrgRole.OWNER]
        if owned:
            return owned[0].id
        return self._tenancy.create_organization(actor, f"{name}'s reviews", GENERAL_PRESET).id

    def _recognise(self, upload: Upload) -> tuple[Upload, str]:
        return recognise(self._artifacts, upload)


@dataclass(frozen=True)
class FileChoice:
    name: str
    label: str
    endings: str  # what the kind accepts, as a file picker names it: ".mp4,.webm,video/mp4"


def recognise(artifacts: ArtifactRegistry, upload: Upload) -> tuple[Upload, str]:
    """A PDF file stays a PDF. A file that a type claims is that type's (code, ADR 0035).
    Any other file must be plain UTF-8 text. Pasted text is text. An address goes to the type
    that takes addresses (web pages, ADR 0022)."""
    if upload.url is not None:
        web = artifacts.for_input("url")
        if web is None:
            raise ArtifactError("This peerview.it does not review web pages.")
        return upload, web.key
    if upload.content is None and upload.file is None:
        return upload, "text"
    if upload.head(5) == b"%PDF-":
        return upload, "pdf"
    for kind in artifacts.all():
        if isinstance(kind, ClaimsFiles) and kind.claims(upload):
            return upload, kind.key
    refusal = ArtifactError(
        "peerview.it reviews PDF files, code, videos and plain text. Save your file as a PDF, "
        "upload source files (or a zip or tar of them), or paste the text."
    )
    if upload.content is None:  # too large to be read as text
        raise ArtifactError(f"That file is too large ({megabytes(upload.size)}; limit: 10 MB).")
    try:
        text = upload.content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise refusal from None
    if any(c < " " and c not in "\t\n\r\f" for c in text):  # a binary file that decodes
        raise refusal
    return Upload(text=text), "text"
