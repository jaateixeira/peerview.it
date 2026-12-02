"""The call for reviewers: personal invitations to review (ADR 0017).

Process 2 (organizing peer review): the organizer invites each reviewer by email and may
attach the work they should review. Process 3 (review by invitation): the invited person
opens the link, becomes a Reviewer in the Space and finds their review tasks. A token is a
secret: only its hash is stored, and it works for one email.

No account is needed (ADR 0020): a visitor without one reviews as a guest made for that one
invitation, and is invited to join peerview.it afterwards. An address that already has an
account logs in first, because a link must never open someone's account.
"""

from __future__ import annotations

import secrets
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from peerview.application.calls import ShareLimitReached
from peerview.application.ports import (
    CallRepository,
    DuplicateTask,
    Entitlements,
    Mailer,
    RoundRepository,
    TenancyRepository,
    UserRepository,
)
from peerview.application.rounds import slot_of
from peerview.application.tenancy import Forbidden, NotFound, TenancyService, VerificationRequired
from peerview.application.verification import hash_token
from peerview.domain.allocation import conflicts
from peerview.domain.anonymity import Viewer
from peerview.domain.calls import Call, SubmissionId
from peerview.domain.credits import euros
from peerview.domain.identity import User, UserId
from peerview.domain.invitations import (
    MAX_COVER_LETTER,
    MAX_SUBMISSIONS_PER_INVITATION,
    InvalidInvitation,
    Invitation,
    clean_email,
    mask_email,
)
from peerview.domain.party import GroupParty, Party, UserParty
from peerview.domain.policy import DEFAULT_POLICY, Action, VerificationPolicy
from peerview.domain.rounds import ReviewRound, ReviewTask, RoundId, RoundStatus, TaskId
from peerview.domain.tenancy import Permission, Role, SpaceId

DEFAULT_INVITATION_TTL = timedelta(days=30)
MAX_GUEST_NAME = 80


class InvalidInvitationLink(Exception):
    """The token is unknown, revoked, expired, used by someone else or for a closed round."""


class AccountExists(Exception):
    """The invited address has an account: its owner logs in instead of reviewing as a guest."""

    def __init__(self, hint: str) -> None:
        super().__init__(hint)
        self.hint = hint


class WrongEmail(Exception):
    """The signed-in person's email is not the one the invitation was sent to."""

    def __init__(self, hint: str) -> None:
        super().__init__("this invitation is for another email address")
        self.hint = hint  # the invited address with most of it hidden


ANONYMOUS_INVITER = "An author"  # who invites, when the author is hidden (ADR 0029)


@dataclass(frozen=True)
class InvitationView:
    id: str
    email: str
    status: str  # waiting | accepted | revoked | expired
    work: list[str]  # titles of the submissions the reviewer is asked to review
    expires_at: datetime
    accepted_by: str | None
    sent: bool  # peerview.it mailed it


@dataclass(frozen=True)
class InvitationPreview:
    call_title: str
    round_number: int
    space_name: str
    organization_name: str
    invited_by: str
    email_hint: str
    work_count: int
    fee_cents: int | None = None  # the round's reviews are paid (ADR 0030)
    fee_terms: str = ""


@dataclass(frozen=True)
class Accepted:
    space_id: SpaceId
    created: int  # review tasks made now
    skipped: int  # work the person could not be given, such as their own


class InvitationsService:
    def __init__(
        self,
        repo: RoundRepository,
        calls_repo: CallRepository,
        tenancy: TenancyService,
        tenancy_repo: TenancyRepository,
        users: UserRepository,
        entitlements: Entitlements,
        new_id: Callable[[], str],
        now: Callable[[], datetime],
        *,
        mailer: Mailer,
        base_url: str,
        policy: VerificationPolicy = DEFAULT_POLICY,
    ) -> None:
        self._repo = repo
        self._calls = calls_repo
        self._tenancy = tenancy
        self._tenancy_repo = tenancy_repo
        self._users = users
        self._entitlements = entitlements
        self._new_id = new_id
        self._now = now
        self._mailer = mailer
        self._base_url = base_url.rstrip("/")
        self._policy = policy

    # -- the organizer's side ---------------------------------------------------------------

    def invite(
        self,
        actor: UserId,
        round_id: RoundId,
        email: str,
        submission_ids: Sequence[SubmissionId] = (),
        *,
        ttl: timedelta = DEFAULT_INVITATION_TTL,
    ) -> tuple[Invitation, str]:
        round_, call = self._managed(actor, round_id)
        self._need_verified(actor, Action.INVITE)
        address = clean_email(email)
        if round_.status(self._now()) is RoundStatus.CLOSED:
            raise InvalidInvitation("This round has closed.")
        work = tuple(dict.fromkeys(submission_ids))
        if len(work) > MAX_SUBMISSIONS_PER_INVITATION:
            raise InvalidInvitation(
                f"One invitation can carry up to {MAX_SUBMISSIONS_PER_INVITATION} submissions."
            )
        for submission_id in work:
            submission = self._calls.get_submission(submission_id)
            if submission is None or submission.call_id != call.id:
                raise NotFound
        now = self._now()
        if any(
            i.email == address and i.usable(now) and i.accepted_by is None
            for i in self._repo.invitations_of_round(round_id)
        ):
            raise InvalidInvitation(
                "This person already has an invitation to this round. Revoke it to send another."
            )
        shares = self._calls.count_share_links(actor) + self._repo.count_invitations(actor)
        if not self._entitlements.may_create_share(actor, shares):
            raise ShareLimitReached
        token = secrets.token_urlsafe(32)
        invitation = Invitation(
            hash_token(token),
            round_.org_id,
            round_.space_id,
            round_.id,
            address,
            work,
            actor,
            now + ttl,
            False,
            None,
        )
        self._repo.add_invitation(invitation)
        return invitation, token

    def invitations(self, actor: UserId, round_id: RoundId) -> list[InvitationView]:
        self._managed(actor, round_id)
        now = self._now()
        views: list[InvitationView] = []
        for inv in self._repo.invitations_of_round(round_id):
            titles = [
                s.title
                for sid in inv.submission_ids
                if (s := self._calls.get_submission(sid)) is not None
            ]
            who = self._users.get(inv.accepted_by) if inv.accepted_by else None
            views.append(
                InvitationView(
                    inv.id,
                    inv.email.value,
                    inv.status(now),
                    titles,
                    inv.expires_at,
                    who.display_name if who else None,
                    inv.sent_at is not None,
                )
            )
        return views

    def send(self, actor: UserId, round_id: RoundId, token: str, cover_letter: str) -> str:
        """Mail the invitation to its address, once, with the organizer's cover letter.
        Returns the address it went to.

        The mail goes out in the organizer's name, so their own email must be verified. The
        token is known only to whoever just created the invitation; peerview.it keeps its hash."""
        round_, call = self._managed(actor, round_id)
        sender = self._users.get(actor)
        if sender is None or not sender.email_verified:
            raise VerificationRequired(Action.INVITE)
        found = self._live(token)
        if found is None or found[0].round_id != round_id:
            raise InvalidInvitationLink
        inv = found[0]
        if inv.sent_at is not None:
            raise InvalidInvitation("peerview.it has already sent this invitation.")
        if inv.accepted_by is not None:
            raise InvalidInvitation("This invitation has already been opened.")
        letter = cover_letter.strip()
        if len(letter) > MAX_COVER_LETTER:
            raise InvalidInvitation(
                f"The cover letter can have up to {MAX_COVER_LETTER} characters."
            )
        space = self._tenancy_repo.get_space(inv.space_id)
        hidden = self._hides_inviter(round_, call, actor)
        who = ANONYMOUS_INVITER if hidden else sender.display_name
        message = f"{'The author' if hidden else who} writes:\n\n{letter}\n\n" if letter else ""
        why = (
            "Their name is hidden from you, and yours from them: this review is anonymous both "
            "ways.\n\n"
            if hidden
            else ""
        )
        asked = "an author on peerview.it" if hidden else who
        fee = ""
        if round_.fee_cents is not None:
            terms = f" Payment terms: {round_.fee_terms}" if round_.fee_terms else ""
            fee = (
                f"Reviews in this round are paid: {euros(round_.fee_cents)} each.{terms}\n"
                "The organizer pays you directly; peerview.it does not handle the payment.\n\n"
            )
        self._mailer.send(
            inv.email.value,
            f"Invitation to review: {call.title}",
            f'Hello,\n\n{who} invited you to review in "{space.name if space else ""}": '
            f"{call.title}, round {round_.number}.\n\n{why}{fee}{message}"
            f"Open your invitation:\n{self._base_url}/i/{token}\n\n"
            f"The link is personal and works for {inv.email.value} only: sign up or log in with "
            f"this address and confirm it. It expires on {inv.expires_at:%Y-%m-%d}. "
            f"You received this because {asked} asked peerview.it to send it. If you did not "
            "expect it, ignore this mail.\n",
        )
        self._repo.update_invitation(replace(inv, sent_at=self._now()))
        return inv.email.value

    def revoke(self, actor: UserId, round_id: RoundId, invitation_id: str) -> None:
        self._managed(actor, round_id)
        inv = self._repo.get_invitation(invitation_id)
        if inv is None or inv.round_id != round_id:
            raise NotFound
        self._repo.update_invitation(replace(inv, revoked=True))

    # -- the reviewer's side ----------------------------------------------------------------

    def preview(self, token: str) -> InvitationPreview | None:
        """What an anonymous visitor may know about a link: no names of authors, no work."""
        found = self._live(token)
        if found is None:
            return None
        inv, round_, call = found
        space = self._tenancy_repo.get_space(inv.space_id)
        org = self._tenancy_repo.get_org(inv.org_id)
        inviter = self._users.get(inv.created_by)
        if space is None or org is None:
            return None
        hidden = self._hides_inviter(round_, call, inv.created_by)
        return InvitationPreview(
            call.title,
            round_.number,
            space.name,
            "" if hidden else org.name,  # an author's own organization carries their name
            ANONYMOUS_INVITER if hidden else (inviter.display_name if inviter else "Someone"),
            mask_email(inv.email),
            len(inv.submission_ids),
            round_.fee_cents,
            round_.fee_terms,
        )

    def _hides_inviter(self, round_: ReviewRound, call: Call, inviter: UserId) -> bool:
        """An author who invites reviewers to a round that hides authors is not named to
        them (ADR 0029). An organizer who is not an author is."""
        if round_.anonymity.may_see_author(Viewer.REVIEWER):
            return False
        parties: list[Party] = [UserParty(inviter)]
        parties += [
            GroupParty(g.id)
            for g in self._tenancy_repo.groups_in_space(call.space_id)
            if inviter in g.members
        ]
        return bool(self._calls.submissions_of_parties(call.id, parties))

    def guests_allowed(self) -> bool:
        """False when the operator requires a verified email to review or join (config
        `policy`): a guest has no email at all."""
        return not ({Action.REVIEW, Action.JOIN} & self._policy.required_for)

    def readiness(self, actor: UserId, token: str) -> str:
        """What the signed-in person must do before opening: `ready`, `confirm_email` (their
        address matches but the operator wants it verified first), `other_email` (a
        different account) or `anonymous` (a guest from another invitation: treat as signed
        out)."""
        found = self._live(token)
        if found is None:
            raise InvalidInvitationLink
        inv = found[0]
        user = self._users.get(actor)
        if user is not None and user.is_guest:
            return "ready" if inv.accepted_by == actor else "anonymous"
        if user is None or user.email != inv.email:
            return "other_email"
        return "ready" if self._policy.allows(user, Action.REVIEW) else "confirm_email"

    def accept(self, actor: UserId, token: str) -> Accepted:
        found = self._live(token)
        if found is None:
            raise InvalidInvitationLink
        inv, round_, _ = found
        if inv.accepted_by is not None and inv.accepted_by != actor:
            raise InvalidInvitationLink
        user = self._users.get(actor)
        if user is None or (user.is_guest and inv.accepted_by != actor):
            raise InvalidInvitationLink
        if not user.is_guest:
            if user.email != inv.email:
                raise WrongEmail(mask_email(inv.email))
            if not self._policy.allows(user, Action.REVIEW):
                raise VerificationRequired(Action.REVIEW)
        return self._admit(actor, inv, round_)

    def start_as_guest(self, token: str, display_name: str = "") -> tuple[UserId, Accepted]:
        """Review without an account (ADR 0020). The first visit makes a guest for this one
        invitation; a later visit with the same link continues as that guest. Returns the
        user to sign in as."""
        found = self._live(token)
        if found is None:
            raise InvalidInvitationLink
        inv, round_, _ = found
        if not self.guests_allowed():
            raise VerificationRequired(Action.REVIEW)
        if inv.accepted_by is None:
            if self._users.find_by_email(inv.email) is not None:
                raise AccountExists(mask_email(inv.email))
            name = " ".join(display_name.split())[:MAX_GUEST_NAME]
            guest = User(
                UserId(self._new_id()),
                name or inv.email.value.split("@")[0],
                None,
                False,
                frozenset(),
                False,
            )
            self._users.add_user(guest, None)
            if self._repo.claim_invitation(inv.id, guest.id):
                return guest.id, self._admit(guest.id, replace(inv, accepted_by=guest.id), round_)
            inv = self._repo.get_invitation(inv.id) or inv  # opened twice at once: one wins
        earlier = self._users.get(inv.accepted_by) if inv.accepted_by else None
        if earlier is None or not earlier.is_guest:
            raise AccountExists(mask_email(inv.email))  # an account opened it: log in
        return earlier.id, self._admit(earlier.id, inv, round_)

    def invitation_of_guest(self, actor: UserId) -> Invitation | None:
        """The invitation a guest opened, for the address they may join with."""
        user = self._users.get(actor)
        if user is None or not user.is_guest:
            return None
        return next(iter(self._repo.invitations_accepted_by(actor)), None)

    def _admit(self, actor: UserId, inv: Invitation, round_: ReviewRound) -> Accepted:
        """Make `actor` a Reviewer in the Space and give them the invitation's work."""
        self._tenancy.admit(actor, inv.space_id, {Role.REVIEWER}, extend=True)
        groups = {g.id: g.members for g in self._tenancy_repo.groups_in_space(inv.space_id)}
        me = UserParty(actor)
        created = skipped = 0
        for submission_id in inv.submission_ids:
            submission = self._calls.get_submission(submission_id)
            if submission is None or conflicts(
                slot_of(me, groups), slot_of(submission.author, groups)
            ):
                skipped += 1
                continue
            latest = max((r.number for r in self._calls.revision_infos(submission.id)), default=1)
            task = ReviewTask(
                TaskId(self._new_id()),
                round_.org_id,
                round_.space_id,
                round_.id,
                me,
                submission.id,
                latest,
                True,
            )
            try:
                self._repo.add_tasks([task])
            except DuplicateTask:
                continue  # opened before: the task is already there
            created += 1
        if inv.accepted_by is None:
            self._repo.update_invitation(replace(inv, accepted_by=actor))
        return Accepted(inv.space_id, created, skipped)

    # -- helpers ----------------------------------------------------------------------------

    def _managed(self, actor: UserId, round_id: RoundId) -> tuple[ReviewRound, Call]:
        round_ = self._repo.get_round(round_id)
        call = self._calls.get_call(round_.call_id) if round_ else None
        if round_ is None or call is None:
            raise NotFound
        view = self._tenancy.space_view(actor, call.space_id)  # NotFound for outsiders
        if Permission.ROUNDS_MANAGE not in view.permissions:
            raise Forbidden
        return round_, call

    def _live(self, token: str) -> tuple[Invitation, ReviewRound, Call] | None:
        if not token:
            return None
        inv = self._repo.get_invitation(hash_token(token))
        if inv is None or not inv.usable(self._now()):
            return None
        round_ = self._repo.get_round(inv.round_id)
        call = self._calls.get_call(round_.call_id) if round_ else None
        if round_ is None or call is None or round_.status(self._now()) is RoundStatus.CLOSED:
            return None
        return inv, round_, call

    def _need_verified(self, actor: UserId, action: Action) -> None:
        if action not in self._policy.required_for:
            return
        user = self._users.get(actor)
        if user is None or not self._policy.allows(user, action):
            raise VerificationRequired(action)
