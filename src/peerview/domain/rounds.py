"""Review rounds and the tasks that allocation produces.

A Call can have any number of rounds, numbered 1, 2, 3, ... Each round has its own
cardinality, allocation strategy and anonymity policy. A ReviewTask says that one reviewer
Party reviews one Submission's revision in that round. Both sides are Parties, so nothing
here cares whether people review groups, groups review people, or anything else.

In a group call a round says who reviews other groups' work (ADR 0040): each member alone,
a number of works each, or each group together, one shared review (as before). It may also
have each member review their colleagues, the other members of their group (ADR 0041): such
a task is about a person (`subject`), with the group's work as its context.

A round may say that its reviews are paid: a fee per review and the terms of payment, which
reviewers see (ADR 0030). The organizer pays them outside peerview.it and marks each review
as paid; peerview.it never handles that money. The fee is kept in integer euro cents.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import NewType

from peerview.domain.anonymity import AnonymityPolicy
from peerview.domain.calls import CallId, SubmissionId
from peerview.domain.credits import euros
from peerview.domain.identity import UserId
from peerview.domain.party import Party
from peerview.domain.release import DEFAULT_RELEASE, ReleaseRule, feedback_released
from peerview.domain.rubrics import RubricId
from peerview.domain.tenancy import OrgId, SpaceId

RoundId = NewType("RoundId", str)
TaskId = NewType("TaskId", str)

MAX_PER_SUBMISSION = 20
MAX_FEE_CENTS = 1_000_000  # €10,000 per review
MAX_FEE_TERMS = 300
_FEE = re.compile(r"(\d{1,7})(?:[.,](\d{1,2}))?")


class InvalidRound(ValueError):
    pass


class GroupReviews(StrEnum):
    """Who reviews other groups' work in a group call (ADR 0040)."""

    ALONE = "alone"  # each member reviews works of other groups on their own
    TOGETHER = "together"  # each group writes one shared review of another group's work


def group_reviews(value: str) -> GroupReviews:
    try:
        return GroupReviews(value)
    except ValueError:
        raise InvalidRound("Choose who reviews other groups' work.") from None


def clean_per_member(value: int) -> int:
    if not 1 <= value <= MAX_PER_SUBMISSION:
        raise InvalidRound(f"Each member reviews between 1 and {MAX_PER_SUBMISSION} works.")
    return value


def clean_per_submission(value: int) -> int:
    if not 1 <= value <= MAX_PER_SUBMISSION:
        raise InvalidRound(f"Each submission needs between 1 and {MAX_PER_SUBMISSION} reviews.")
    return value


def parse_fee(text: str) -> int | None:
    """The fee per review as an organizer types it, in euros ("50", "49.90", "49,90",
    "€50"), as cents. Nothing typed means the reviews are not paid."""
    value = text.replace("€", "").strip()
    if not value:
        return None
    found = _FEE.fullmatch(value)
    if found is None:
        raise InvalidRound("Write the fee per review in euros, such as 50 or 49.90.")
    cents = int(found.group(1)) * 100 + int((found.group(2) or "").ljust(2, "0"))
    return clean_fee(cents, "")[0]


def clean_fee(cents: int | None, terms: str) -> tuple[int | None, str]:
    """A valid fee per review (or none) and its payment terms, trimmed."""
    terms = terms.strip()
    if cents is None:
        if terms:
            raise InvalidRound("Give the fee per review, or leave the payment terms empty.")
        return None, ""
    if not 1 <= cents <= MAX_FEE_CENTS:
        raise InvalidRound(f"The fee per review must be between €0.01 and {euros(MAX_FEE_CENTS)}.")
    if len(terms) > MAX_FEE_TERMS:
        raise InvalidRound(f"The payment terms can have up to {MAX_FEE_TERMS} characters.")
    return cents, terms


# The ways identities can be hidden, by name. M6 applies them; a round just records the choice.
ANONYMITY_PRESETS: dict[str, tuple[str, AnonymityPolicy]] = {
    "reviewers_hidden": (
        "Authors do not see who reviewed them",
        AnonymityPolicy.reviewers_hidden(),
    ),
    "double_anonymous": ("Neither side sees the other", AnonymityPolicy.double_anonymous()),
    "authors_hidden": (
        "Reviewers do not see who wrote the work",
        AnonymityPolicy.authors_hidden(),
    ),
    "open": ("Everyone sees everyone", AnonymityPolicy.open()),
}
DEFAULT_ANONYMITY = "reviewers_hidden"  # PLAN: default = reviewer hidden from author


def anonymity_policy(key: str) -> AnonymityPolicy:
    try:
        return ANONYMITY_PRESETS[key][1]
    except KeyError:
        raise InvalidRound("Choose one of the anonymity options.") from None


def release_rule(key: str) -> ReleaseRule:
    """When authors see the reviews (ADR 0028), by its key."""
    try:
        return ReleaseRule(key)
    except ValueError:
        raise InvalidRound("Choose when authors see the reviews.") from None


class RoundStatus(StrEnum):
    SCHEDULED = "scheduled"  # not open yet
    OPEN = "open"
    CLOSED = "closed"


@dataclass(frozen=True)
class ReviewRound:
    id: RoundId
    org_id: OrgId
    space_id: SpaceId
    call_id: CallId
    number: int
    per_submission: int
    strategy_key: str
    anonymity_key: str
    opens_at: datetime | None
    closes_at: datetime | None
    release_key: str = DEFAULT_RELEASE.value  # when authors see the reviews (ADR 0028)
    released_at: datetime | None = None  # an organizer released them early
    fee_cents: int | None = None  # paid reviews: the fee per review (ADR 0030)
    fee_terms: str = ""  # how and when the organizer pays
    # In a group call: who reviews other groups' work, and how many works each member
    # reviews when they review alone (ADR 0040)
    group_reviews: str = GroupReviews.TOGETHER.value
    per_member: int = 0
    # Each member also reviews their colleagues (ADR 0041), answering this rubric; who wrote
    # what is hidden from the colleague unless `colleagues_named`
    colleagues: bool = False
    colleague_rubric_id: RubricId | None = None
    colleagues_named: bool = False

    @property
    def members_alone(self) -> bool:
        return self.group_reviews == GroupReviews.ALONE.value

    def colleague_reviews_shown(self, now: datetime) -> bool:
        """Whether members may read what their colleagues wrote: all at once, after the due
        time or when an organizer releases the round, never one by one (ADR 0041)."""
        if self.released_at is not None:
            return True
        return self.closes_at is not None and now >= self.closes_at

    def status(self, now: datetime) -> RoundStatus:
        if self.opens_at is not None and now < self.opens_at:
            return RoundStatus.SCHEDULED
        if self.closes_at is not None and now >= self.closes_at:
            return RoundStatus.CLOSED
        return RoundStatus.OPEN

    @property
    def anonymity(self) -> AnonymityPolicy:
        return anonymity_policy(self.anonymity_key)

    @property
    def release(self) -> ReleaseRule:
        return release_rule(self.release_key)

    def feedback_released(self, now: datetime, *, handed_in: int, expected: int) -> bool:
        """Whether the authors of one Submission may read its handed-in reviews."""
        return feedback_released(
            self.release,
            now=now,
            closes_at=self.closes_at,
            released_at=self.released_at,
            handed_in=handed_in,
            expected=expected,
        )


def validate_window(opens_at: datetime | None, closes_at: datetime | None) -> None:
    if opens_at and closes_at and closes_at <= opens_at:
        raise InvalidRound("A round must close after it opens.")


@dataclass(frozen=True)
class ReviewTask:
    id: TaskId
    org_id: OrgId
    space_id: SpaceId
    round_id: RoundId
    reviewer: Party
    submission_id: SubmissionId
    revision_number: int  # the revision reviewers see: the latest when the task was made
    manual: bool  # added by hand or by invitation, as opposed to produced by a strategy
    paid_at: datetime | None = None  # the organizer marked the review paid (ADR 0030)
    # A review of a colleague: the member of the work's group it is about (ADR 0041). None:
    # a review of the work itself
    subject: UserId | None = None

    @property
    def about_work(self) -> bool:
        return self.subject is None
