"""Paying to keep a work's video longer (ADR 0039).

The author and the organizers of a work see the day its video leaves the server. An
organizer can pay, from credit and by size, to move that day 30 days on. Authors and
reviewers never pay: an author who is not an organizer sees no price and no button.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from peerview.application.calls import CallsService
from peerview.application.credits import CreditsService
from peerview.application.file_removal import FileRemovalService
from peerview.application.tenancy import Forbidden
from peerview.domain.calls import SubmissionId
from peerview.domain.credits import CreditKind
from peerview.domain.identity import UserId
from peerview.domain.removal import KEEP_DAYS, KeepPrice


class NothingToKeep(Exception):
    """The work has no video that is due to go: there is nothing to pay for."""


class NotSelling(Exception):
    """This site does not sell keeping a video longer."""


class DayMoved(Exception):
    """The day changed since the page was shown (paid already, or a new round): nothing is
    taken, and the page shows the day as it is now."""


@dataclass(frozen=True)
class KeepOffer:
    """What the work's page says about its video's time on the server."""

    stays_until: datetime  # the day the video leaves the server
    revisions: tuple[int, ...]  # the revisions that still have their video, to download
    manages: bool  # the viewer is an organizer of the work's space
    selling: bool  # the viewer may pay here to keep it longer
    days: int = KEEP_DAYS
    cents: int = 0  # the price of that
    until: datetime | None = None  # the day it would then stay until
    balance: int = 0  # the viewer's credit, in cents

    @property
    def enough(self) -> bool:
        return self.balance >= self.cents


class KeepingService:
    def __init__(
        self,
        removal: FileRemovalService,
        calls: CallsService,
        credits: CreditsService | None,
        price: KeepPrice,
        now: Callable[[], datetime],
    ) -> None:
        self._removal = removal
        self._calls = calls
        self._credits = credits
        self._price = price
        self._now = now

    def offer(self, actor: UserId, submission_id: SubmissionId) -> KeepOffer | None:
        """What to show `actor` on the work's page; None when there is nothing to say: the
        video is not due to go, or the viewer is neither its author nor an organizer."""
        view = self._calls.submission_view(actor, submission_id)
        if not (view.is_author or view.manages):
            return None
        standing = self._removal.standing(submission_id)
        if standing is None or standing.stays_until is None:
            return None
        selling = view.manages and self._price.selling and self._credits is not None
        if not selling or self._credits is None:
            return KeepOffer(standing.stays_until, standing.revisions, view.manages, False)
        return KeepOffer(
            standing.stays_until,
            standing.revisions,
            True,
            True,
            cents=self._price.cents(standing.size),
            until=self._price.until(standing.stays_until, now=self._now()),
            balance=self._credits.balance(actor),
        )

    def pay(self, actor: UserId, submission_id: SubmissionId, expected: str) -> datetime:
        """Take the price from the organizer's credit and keep the work's video 30 more
        days. `expected` is the new day the page showed (`2027-02-10`): if the day has moved
        since, nothing is taken. Returns the day the video now stays until.
        Raises Forbidden, NotSelling, NothingToKeep, DayMoved, NotEnoughCredit."""
        offer = self.offer(actor, submission_id)  # NotFound or Forbidden for who may not see it
        view = self._calls.submission_view(actor, submission_id)
        if not view.manages:
            raise Forbidden
        if not self._price.selling or self._credits is None:
            raise NotSelling
        if offer is None or offer.until is None:
            raise NothingToKeep
        if offer.until.date().isoformat() != expected:
            raise DayMoved
        # Paid once for this work and day, however often the form arrives
        reference = f"{submission_id}:{offer.until.date().isoformat()}"
        self._credits.spend(actor, CreditKind.KEEP, reference, offer.cents)
        self._removal.keep(submission_id, offer.until)
        return offer.until
