"""Ports: what the application layer needs from the outside world."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import BinaryIO, Protocol, runtime_checkable

from peerview.application.artifacts import KeptFile
from peerview.domain.calls import (
    Artifact,
    Call,
    CallId,
    Revision,
    RevisionInfo,
    ShareGrant,
    ShareLink,
    ShareTarget,
    Submission,
    SubmissionId,
)
from peerview.domain.identity import Email, IdentityKey, User, UserId
from peerview.domain.invitations import Invitation
from peerview.domain.party import Party
from peerview.domain.removal import RemovalRecord
from peerview.domain.reviews import Annotation, AnnotationId, Review, ReviewEdit, ReviewId
from peerview.domain.rounds import ReviewRound, ReviewTask, RoundId, TaskId
from peerview.domain.rubrics import Criterion, CriterionId, Rubric, RubricId
from peerview.domain.tenancy import (
    Group,
    GroupId,
    Invite,
    Organization,
    OrgId,
    OrgRole,
    Roles,
    Space,
    SpaceId,
    SpaceMember,
)


class DuplicateEmail(Exception):
    """Another user already has this email."""


class DuplicateIdentity(Exception):
    """This external identity is already linked to a user."""


class UserRepository(Protocol):
    def get(self, user_id: UserId) -> User | None: ...

    def get_many(self, user_ids: Sequence[UserId]) -> dict[UserId, User]: ...

    def find_by_identity(self, key: IdentityKey) -> User | None: ...

    def find_by_email(self, email: Email) -> User | None: ...

    def add_user(self, user: User, password_hash: str | None) -> None:
        """Store a new user (with its identities). May raise DuplicateEmail/DuplicateIdentity."""
        ...

    def add_identity(
        self,
        user_id: UserId,
        key: IdentityKey,
        *,
        clear_password: bool = False,
        verify_email: bool = False,
    ) -> None:
        """Link an identity; optionally drop the password and mark the email verified."""
        ...

    def get_password_hash(self, user_id: UserId) -> str | None: ...

    def set_password_hash(self, user_id: UserId, password_hash: str) -> None: ...

    def complete_guest(
        self, user_id: UserId, email: Email, display_name: str, password_hash: str
    ) -> bool:
        """Turn a guest (no password, no identity) into an account with this unverified
        email. False if the user is not a guest any more. May raise DuplicateEmail."""
        ...

    def mark_email_verified(self, user_id: UserId, email: Email) -> bool:
        """Verify the email only if it is still the account's email. True if now verified."""
        ...


class Cache(Protocol):
    """A fast, lossy key-value store for data that is read far more often than it changes.

    Only a copy: the database stays the source of truth. A cache that is down must behave
    like an empty one, never like an error.
    """

    def get(self, key: str) -> str | None: ...

    def set(self, key: str, value: str, ttl_seconds: int) -> None: ...

    def delete(self, key: str) -> None: ...


class PasswordHasher(Protocol):
    def hash(self, password: str) -> str: ...

    def verify(self, password_hash: str, password: str) -> bool: ...

    def needs_rehash(self, password_hash: str) -> bool: ...

    def dummy_hash(self) -> str:
        """A valid hash nobody knows the password of, to equalise login timing."""
        ...


@dataclass(frozen=True)
class EmailToken:
    user_id: UserId
    email: Email


class EmailTokenRepository(Protocol):
    """One-time email verification tokens. Only SHA-256 hashes are stored."""

    def add(
        self,
        token_hash: str,
        user_id: UserId,
        email: Email,
        created_at: datetime,
        expires_at: datetime,
    ) -> None: ...

    def delete_for_user(self, user_id: UserId) -> None: ...

    def last_created_at(self, user_id: UserId) -> datetime | None: ...

    def consume(self, token_hash: str, now: datetime) -> EmailToken | None:
        """Atomically mark an unused, unexpired token as used and return it."""
        ...


class Mailer(Protocol):
    def send(self, to: str, subject: str, body: str) -> None:
        """Send a plain-text mail. Raises MailError on failure."""
        ...


class MailError(Exception):
    pass


class TenancyRepository(Protocol):
    """Organizations, spaces, memberships, groups and invites.

    Every row carries its org_id. Callers authorise first; ids of other tenants
    simply are not found.
    """

    # organizations
    def add_org(self, org: Organization, owner: UserId) -> None: ...
    def get_org(self, org_id: OrgId) -> Organization | None: ...
    def org_role(self, org_id: OrgId, user_id: UserId) -> OrgRole | None: ...
    def add_org_member(self, org_id: OrgId, user_id: UserId, role: OrgRole) -> None:
        """Idempotent: an existing membership (and its role) is kept."""
        ...

    def orgs_for_user(self, user_id: UserId) -> list[tuple[Organization, OrgRole]]: ...

    # spaces
    def add_space(self, space: Space, creator: SpaceMember) -> None: ...
    def get_space(self, space_id: SpaceId) -> Space | None: ...
    def spaces_in_org(self, org_id: OrgId) -> list[Space]: ...
    def spaces_of_member(self, org_id: OrgId, user_id: UserId) -> list[Space]: ...
    def spaces_for_user(self, user_id: UserId) -> list[Space]:
        """Spaces the user is a member of, across organizations."""
        ...

    def space_member(self, space_id: SpaceId, user_id: UserId) -> SpaceMember | None: ...
    def space_members(self, space_id: SpaceId) -> list[SpaceMember]: ...
    def add_space_member(self, member: SpaceMember) -> None:
        """Idempotent: an existing membership (and its role) is kept."""
        ...

    def set_space_member_roles(self, space_id: SpaceId, user_id: UserId, roles: Roles) -> None: ...
    def remove_space_member(self, space_id: SpaceId, user_id: UserId) -> None:
        """Also removes the user from every group of the space."""
        ...

    # groups
    def add_group(self, group: Group) -> None: ...
    def get_group(self, group_id: GroupId) -> Group | None: ...
    def groups_in_space(self, space_id: SpaceId) -> list[Group]: ...
    def rename_group(self, group_id: GroupId, name: str) -> None: ...
    def delete_group(self, group_id: GroupId) -> None: ...
    def add_group_member(self, group_id: GroupId, user_id: UserId) -> None: ...
    def remove_group_member(self, group_id: GroupId, user_id: UserId) -> None: ...

    # invites (stored by the hash of their secret)
    def add_invite(self, invite: Invite) -> None: ...
    def get_invite(self, invite_id: str) -> Invite | None: ...
    def invites_in_space(self, space_id: SpaceId) -> list[Invite]: ...
    def revoke_invite(self, invite_id: str) -> None: ...
    def use_invite(self, invite_id: str, now: datetime) -> bool:
        """Atomically count one use if the invite is still usable. False if not."""
        ...


class DuplicateSubmission(Exception):
    """This party already has a submission for this call."""


class DuplicateRound(Exception):
    """A round with that number already exists for the call (two organizers at once)."""


class DuplicateReview(Exception):
    """This task already has a review."""


class DuplicateTask(Exception):
    """That reviewer already has that submission in the round."""


class CallRepository(Protocol):
    """Calls, submissions, revisions and share links. Rows carry org_id; callers authorise first."""

    def add_call(self, call: Call) -> None: ...

    def get_call(self, call_id: CallId) -> Call | None: ...

    def update_call(self, call: Call) -> None: ...

    def delete_call(self, call_id: CallId) -> None: ...

    def calls_in_space(self, space_id: SpaceId) -> list[Call]: ...

    def calls_using_rubric(self, rubric_id: RubricId) -> list[Call]: ...

    def add_submission(
        self, submission: Submission, artifact: Artifact, created_by: UserId, now: datetime
    ) -> Revision:
        """Store the submission and its revision 1 together. May raise DuplicateSubmission."""
        ...

    def get_submission(self, submission_id: SubmissionId) -> Submission | None: ...

    def submissions_in_call(self, call_id: CallId) -> list[Submission]: ...

    def submissions_of_parties(
        self, call_id: CallId, parties: Sequence[Party]
    ) -> list[Submission]: ...

    def add_revision(
        self, submission_id: SubmissionId, artifact: Artifact, created_by: UserId, now: datetime
    ) -> Revision:
        """Append the next revision (numbers are 1, 2, 3, ... without gaps)."""
        ...

    def revision_infos(self, submission_id: SubmissionId) -> list[RevisionInfo]: ...

    def get_revision(self, submission_id: SubmissionId, number: int) -> Revision | None: ...

    def revisions_of_kinds(
        self, type_keys: Sequence[str], submission_id: SubmissionId | None = None
    ) -> list[Revision]:
        """Every revision whose work is of one of these kinds, oldest first (ADR 0038); with
        `submission_id`, those of that one work."""
        ...

    def forget_file(self, submission_id: SubmissionId, number: int, artifact: Artifact) -> None:
        """Replace a revision's note about its kept file once the file is removed (ADR
        0038). The one edit a revision ever gets; never used for work kept in the database."""
        ...

    def add_share_link(self, link: ShareLink) -> None: ...

    def get_share_link(self, link_id: str) -> ShareLink | None: ...

    def share_links_for(self, target: ShareTarget, target_id: str) -> list[ShareLink]: ...

    def revoke_share_link(self, link_id: str) -> None: ...

    def count_share_links(self, created_by: UserId) -> int: ...

    def add_share_grant(self, grant: ShareGrant) -> None:
        """Idempotent."""
        ...

    def has_share_grant(self, user_id: UserId, target: ShareTarget, target_id: str) -> bool: ...

    def share_grants_for(self, user_id: UserId) -> list[ShareGrant]: ...


@runtime_checkable
class FileStore(Protocol):
    """Large files kept outside the database (videos, ADR 0037), named by the SHA-256 of
    their bytes, with a note of who keeps which."""

    def keep(self, source: BinaryIO, *, owner: UserId, org_id: OrgId, media_type: str) -> KeptFile:
        """Copy the file from its start to its end and keep it for `owner`."""
        ...

    def path(self, key: str) -> str | None:
        """Where the kept file is, for the web server to send it; None if there is none."""
        ...

    def kept_by(self, owner: UserId) -> int:
        """Bytes of the files this person keeps."""
        ...

    def release(self, owner: UserId, key: str) -> int:
        """`owner` no longer keeps this file (ADR 0038): it stops counting for them, and
        it leaves the disk once nobody keeps it. Returns the bytes that left the disk."""
        ...


class RemovalRepository(Protocol):
    """What the removal job remembers about each work (ADR 0038). Rows carry org_id."""

    def get(self, submission_id: SubmissionId) -> RemovalRecord | None: ...

    def save(self, record: RemovalRecord) -> None:
        """Add the record, or replace the one this work has."""
        ...

    def claim_notice(self, record: RemovalRecord) -> bool:
        """Note that the work's authors are being told (`notified_at`, `remove_on`), unless
        someone already noted it. False: another run of the job got there first."""
        ...


class Entitlements(Protocol):
    """What a user's plan allows. Limits are decided here, never by `if plan == ...`."""

    def file_allowance(self, user_id: UserId) -> int:
        """Bytes of kept files (videos, ADR 0037) this person may have in all."""
        ...

    def may_create_share(self, user_id: UserId, shares_so_far: int) -> bool: ...

    def may_request_free_ai_review(self, user_id: UserId, free_today: int) -> bool:
        """Free AI reviews run on peerview.it's own small server (ADR 0025)."""
        ...


class RubricRepository(Protocol):
    """Rubrics and their criteria. Rows carry org_id; callers authorise first."""

    def add_rubric(self, rubric: Rubric, items: Sequence[Criterion] = ()) -> None: ...

    def get_rubric(self, rubric_id: RubricId) -> Rubric | None: ...

    def update_rubric(self, rubric: Rubric) -> None: ...

    def delete_rubric(self, rubric_id: RubricId) -> None: ...

    def rubrics_in_space(self, space_id: SpaceId) -> list[Rubric]: ...

    def add_criterion(self, criterion: Criterion) -> None: ...

    def get_criterion(self, criterion_id: CriterionId) -> Criterion | None: ...

    def update_criterion(self, criterion: Criterion) -> None: ...

    def delete_criterion(self, criterion_id: CriterionId) -> None: ...

    def criteria_of(self, rubric_id: RubricId) -> list[Criterion]:
        """In display order."""
        ...

    def set_positions(self, rubric_id: RubricId, order: Sequence[CriterionId]) -> None:
        """Renumber the rubric's criteria 0, 1, 2, ... in this order."""
        ...


class RoundRepository(Protocol):
    """Review rounds and their tasks. Rows carry org_id; callers authorise first."""

    def add_round(self, round_: ReviewRound) -> None: ...

    def get_round(self, round_id: RoundId) -> ReviewRound | None: ...

    def update_round(self, round_: ReviewRound) -> None:
        """Changes the settings; `released_at` changes only through `mark_released`."""
        ...

    def delete_round(self, round_id: RoundId) -> None: ...

    def rounds_using_rubric(self, rubric_id: RubricId) -> list[ReviewRound]:
        """Rounds whose colleague reviews answer this rubric (ADR 0041)."""
        ...

    def rounds_of_call(self, call_id: CallId) -> list[ReviewRound]:
        """Ordered by number."""
        ...

    def add_tasks(self, tasks: Sequence[ReviewTask]) -> None: ...

    def replace_allocated_tasks(self, round_id: RoundId, tasks: Sequence[ReviewTask]) -> None:
        """Atomically swap the tasks allocation made (not `manual`) for these. Tasks added by
        hand or by invitation stay."""
        ...

    def get_task(self, task_id: TaskId) -> ReviewTask | None: ...

    def delete_task(self, task_id: TaskId) -> None: ...

    def set_task_paid(self, task_id: TaskId, at: datetime | None) -> None:
        """When the organizer marked the task's review paid, or None to take that back."""
        ...

    def tasks_of_round(self, round_id: RoundId) -> list[ReviewTask]: ...

    def tasks_for_parties(self, space_id: SpaceId, parties: Sequence[Party]) -> list[ReviewTask]:
        """Tasks in the space whose reviewer is one of these parties."""
        ...

    # When each Submission's feedback reached its authors (ADR 0028). Recording it keeps
    # feedback released even if a reviewer is added later, and sends one notice only.
    def record_release(
        self, round_: ReviewRound, submission_id: SubmissionId, at: datetime
    ) -> bool:
        """False if this Submission's release in this round was already recorded."""
        ...

    def releases_of_round(self, round_id: RoundId) -> dict[SubmissionId, datetime]: ...

    def mark_released(self, round_id: RoundId, at: datetime) -> None:
        """Set the round's `released_at` unless it is set already; nothing else changes."""
        ...

    def rounds_due_unreleased(self, now: datetime) -> list[ReviewRound]:
        """Rounds of every organization released by their due time (the default rule) whose
        due time has passed and that are not marked released yet: for the notice sweep."""
        ...

    # Reviewer invitations (ADR 0017). `Invitation.id` is the hash of the secret.
    def add_invitation(self, invitation: Invitation) -> None: ...

    def get_invitation(self, invitation_id: str) -> Invitation | None: ...

    def update_invitation(self, invitation: Invitation) -> None:
        """Changes `revoked`, `accepted_by` and `sent_at`; the rest never changes."""
        ...

    def invitations_of_round(self, round_id: RoundId) -> list[Invitation]: ...

    def count_invitations(self, created_by: UserId) -> int: ...

    def invitations_accepted_by(self, user_id: UserId) -> list[Invitation]: ...

    def claim_invitation(self, invitation_id: str, user_id: UserId) -> bool:
        """Record who opened an invitation, only if nobody has yet. True if this call did."""
        ...


class ReviewRepository(Protocol):
    """Reviews, their edit trail and annotations. Rows carry org_id; callers authorise first."""

    def get_review(self, review_id: ReviewId) -> Review | None: ...

    def review_of_task(self, task_id: TaskId) -> Review | None: ...

    def add_review(self, review: Review, edit: ReviewEdit) -> None:
        """Raises DuplicateReview if the task already has one."""
        ...

    def update_review(self, review: Review, expected_version: int, edit: ReviewEdit) -> bool:
        """Save only if the stored version is still `expected_version`; False if it moved."""
        ...

    def reviews_in_round(self, round_id: RoundId) -> list[Review]: ...

    def edits_of(self, review_id: ReviewId) -> list[ReviewEdit]:
        """Oldest first."""
        ...

    def add_annotation(self, annotation: Annotation) -> None: ...

    def get_annotation(self, annotation_id: AnnotationId) -> Annotation | None: ...

    def delete_annotation(self, annotation_id: AnnotationId) -> None: ...

    def annotations_of(self, review_id: ReviewId) -> list[Annotation]:
        """Oldest first."""
        ...
