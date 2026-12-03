"""Organize a review in one step (ADR 0034).

For someone who organizes the review of work that other people will submit: one request makes
the review space and publishes the call for authors, and hands back the link to send them. The
round, the rubric and the reviewers come afterwards, on the pages that already exist; a
statement and a vote at the end of every review can be asked for here (ADR 0036). It composes
the other services; it adds no rules of its own.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from peerview.application.calls import CallsService, ShareLimitReached
from peerview.application.criteria import CriterionError
from peerview.application.ports import UserRepository
from peerview.application.rubrics import RubricsService
from peerview.application.tenancy import TenancyService, VerificationRequired
from peerview.domain.calls import (
    CallAccess,
    CallId,
    InvalidCall,
    ShareTarget,
    clean_description,
    clean_title,
)
from peerview.domain.identity import UserId
from peerview.domain.rubrics import VoteScale, statement_and_vote
from peerview.domain.tenancy import MAX_NAME_LENGTH, OrgId, OrgRole, SpaceId, get_preset

GENERAL_PRESET = "general"


class InvalidPlan(ValueError):
    """Something in the plan cannot work. The message is for the person."""


@dataclass(frozen=True)
class ReviewPlan:
    title: str  # names the call for authors and its review space
    artifact_type: str  # the kind of work authors submit
    description: str = ""  # instructions for the authors
    access: CallAccess = CallAccess.PROTECTED
    closes_at: datetime | None = None  # when the call stops accepting work
    preset_key: str = GENERAL_PRESET  # the words to use; only for a first organization
    vote: VoteScale | None = None  # every review ends with a statement and a vote (ADR 0036)


@dataclass(frozen=True)
class ReviewOrganized:
    space_id: SpaceId
    call_id: CallId
    title: str
    access: CallAccess
    token: str | None = None  # a protected call's first link; shown once, to send
    link_problem: str | None = None  # why a protected call has no link yet


class OrganizeService:
    def __init__(
        self,
        tenancy: TenancyService,
        calls: CallsService,
        users: UserRepository,
        now: Callable[[], datetime],
        rubrics: RubricsService,
    ) -> None:
        self._rubrics = rubrics
        self._tenancy = tenancy
        self._calls = calls
        self._users = users
        self._now = now

    def needs_words(self, actor: UserId) -> bool:
        """Someone with no organization of their own chooses its words (its preset) once."""
        return self._owned(actor) is None

    def organize(self, actor: UserId, plan: ReviewPlan) -> ReviewOrganized:
        # Check everything that can be checked first, so a refusal leaves nothing behind.
        user = self._users.get(actor)
        if user is None:
            raise InvalidPlan("Log in first.")
        try:
            title = clean_title(plan.title)
            description = clean_description(plan.description)
        except InvalidCall as error:
            raise InvalidPlan(f"Check the title and the instructions: {error}.") from None
        if plan.artifact_type not in {t.key for t in self._calls.artifact_types()}:
            raise InvalidPlan("Choose a kind of work.")
        if plan.closes_at is not None and plan.closes_at <= self._now():
            raise InvalidPlan("That closing time has passed. Choose a later one, or none.")
        ending = statement_and_vote(plan.vote) if plan.vote is not None else None
        if ending is not None:
            try:
                self._rubrics.check_template(ending)
            except CriterionError as error:
                raise InvalidPlan(f"Check the vote: {error}") from None
        org_id = self._owned(actor)
        if org_id is None and get_preset(plan.preset_key) is None:
            raise InvalidPlan("Choose which words to use.")

        if org_id is None:
            name = f"{user.display_name or 'My'}'s reviews"
            org_id = self._tenancy.create_organization(actor, name, plan.preset_key).id
        space = self._tenancy.create_space(actor, org_id, title[:MAX_NAME_LENGTH])
        call = self._calls.create_call(
            actor, space.id, title=title, description=description,
            artifact_type=plan.artifact_type, closes_at=plan.closes_at, published=True,
            access=plan.access,
        )  # fmt: skip
        if ending is not None:
            rubric = self._rubrics.create_from(actor, space.id, ending)
            self._rubrics.attach(actor, call.id, rubric.id)
        token, problem = None, None
        if plan.access is CallAccess.PROTECTED:
            token, problem = self._first_link(actor, call.id)
        return ReviewOrganized(space.id, call.id, title, plan.access, token, problem)

    # -- helpers ----------------------------------------------------------------------------

    def _owned(self, actor: UserId) -> OrgId | None:
        owned = [o for o, role in self._tenancy.my_organizations(actor) if role is OrgRole.OWNER]
        return owned[0].id if owned else None

    def _first_link(self, actor: UserId, call_id: CallId) -> tuple[str | None, str | None]:
        """The call exists either way: without a link, its page can make one later."""
        try:
            _, token = self._calls.create_share(actor, ShareTarget.CALL, call_id)
        except VerificationRequired:
            return None, (
                "Confirm your email address first: open the mail peerview.it sent you. "
                "Then create the link on the call's page."
            )
        except ShareLimitReached:
            return None, "You have reached the sharing limit of your plan."
        return token, None
