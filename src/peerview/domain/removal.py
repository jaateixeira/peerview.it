"""When a kept file (a video, ADR 0037) leaves the server (ADR 0038).

A site's rule says how many days a work's files stay after its review is over, or after
it was handed in when it was never sent to review, and how many days before that its
authors are told. Nothing here removes anything: these are the dates.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from peerview.domain.calls import SubmissionId
from peerview.domain.tenancy import OrgId

MAX_DAYS = 36_500  # a hundred years: more is a typing mistake
MAX_NOTICE_DAYS = 365


class InvalidRemovalRule(ValueError):
    """The rule in the configuration makes no sense; the message says which number."""


@dataclass(frozen=True)
class RemovalRule:
    reviewed_days: int = 0  # days a work's files stay after its review is over; 0: for ever
    unreviewed_days: int = 0  # days they stay when the work was never sent to review; 0: ever
    notice_days: int = 3  # days between telling the authors and removing

    def __post_init__(self) -> None:
        for name in ("reviewed_days", "unreviewed_days"):
            if not 0 <= getattr(self, name) <= MAX_DAYS:
                raise InvalidRemovalRule(f"{name} must be 0 (never) or a number of days.")
        if not 1 <= self.notice_days <= MAX_NOTICE_DAYS:
            raise InvalidRemovalRule("notice_days must be at least 1: people are told first.")

    @property
    def active(self) -> bool:
        """Whether this rule ever removes anything."""
        return self.reviewed_days > 0 or self.unreviewed_days > 0

    def due(
        self,
        *,
        handed_in_at: datetime,
        reviewed: bool,
        over_at: datetime | None,
        keep_until: datetime | None = None,
    ) -> datetime | None:
        """The day a work's files are due to go; None while they stay. `reviewed`: a round
        reviews the work. `over_at`: when its review was over, None while it is not."""
        if reviewed:
            if over_at is None or not self.reviewed_days:
                return None
            due = over_at + timedelta(days=self.reviewed_days)
        elif self.unreviewed_days:
            due = handed_in_at + timedelta(days=self.unreviewed_days)
        else:
            return None
        return max(due, keep_until) if keep_until is not None else due

    def notice_from(self, due: datetime) -> datetime:
        """From when the authors are told."""
        return due - timedelta(days=self.notice_days)

    def remove_on(self, due: datetime, *, notified_at: datetime) -> datetime:
        """The day promised in the email: the due day, and never sooner than the days of
        notice after the email, even when the job ran late."""
        return max(due, notified_at + timedelta(days=self.notice_days))


KEEP_DAYS = 30  # what one payment keeps a work's files for (ADR 0039)
KEEP_UNIT = 10_000_000  # bytes: the price goes by every started 10 MB
MAX_KEEP_CENTS = 100_000  # a thousand euros for 10 MB: more is a typing mistake


@dataclass(frozen=True)
class KeepPrice:
    """What an organizer pays to keep a work's files 30 more days (ADR 0039)."""

    cents_per_10mb: int = 0  # 0: this site does not sell it

    def __post_init__(self) -> None:
        if not 0 <= self.cents_per_10mb <= MAX_KEEP_CENTS:
            raise InvalidRemovalRule("keep_cents_per_10mb must be 0 (off) or a price in cents.")

    @property
    def selling(self) -> bool:
        return self.cents_per_10mb > 0

    def cents(self, size: int) -> int:
        """The price for files of `size` bytes: every started 10 MB counts."""
        return -(-max(size, 0) // KEEP_UNIT) * self.cents_per_10mb

    def until(self, due: datetime, *, now: datetime) -> datetime:
        """The day a payment made now keeps the files until: 30 days after the day they
        would have gone, or after today if that day has passed."""
        return max(due, now) + timedelta(days=KEEP_DAYS)


@dataclass(frozen=True)
class RoundStanding:
    """One round that reviews a work, as the removal rule sees it."""

    closes_at: datetime | None
    released_at: datetime | None  # an organizer released its reviews then
    handed_in: int  # reviews of this work handed in
    released: bool  # the authors may read them


def review_over_at(rounds: Sequence[RoundStanding], now: datetime) -> datetime | None:
    """When the review of a work was over: every round that reviews it has passed its due
    time and, where reviews were handed in, the authors can read them. None while it is not
    over, and for a work no round reviews."""
    over: datetime | None = None
    for round_ in rounds:
        if round_.closes_at is None or now < round_.closes_at:
            return None
        if round_.handed_in and not round_.released:
            return None
        ended = max(round_.closes_at, round_.released_at or round_.closes_at)
        over = ended if over is None else max(over, ended)
    return over


@dataclass(frozen=True)
class RemovalRecord:
    """What the removal job remembers about one work."""

    submission_id: SubmissionId
    org_id: OrgId
    notified_at: datetime | None = None  # its authors were told then
    remove_on: datetime | None = None  # the day that email promised
    keep_until: datetime | None = None  # not before this day, whatever the rule says
    removed_at: datetime | None = None  # its files were last removed then
