"""Paying to keep a video longer (ADR 0039): only an organizer pays, by size, from credit;
the day moves 30 days on; and nothing is taken twice."""

from __future__ import annotations

from datetime import timedelta
from itertools import count

import pytest

from peerview.adapters.persistence.memory_credits import InMemoryCreditRepository
from peerview.application.credits import CreditsService, NotEnoughCredit
from peerview.application.keeping import (
    DayMoved,
    KeepingService,
    NothingToKeep,
    NotSelling,
)
from peerview.application.tenancy import Forbidden, NotFound
from peerview.domain.credits import CreditKind, CreditPack
from peerview.domain.identity import Email
from peerview.domain.removal import KeepPrice, RemovalRule
from tests.unit.test_calls_service import SAM, SUE, TINA, ZED
from tests.unit.test_file_removal_service import MP4, RULE, RemovalWorld

DAY = timedelta(days=1)
PRICE = KeepPrice(cents_per_10mb=10)
BIG = MP4 + b"\x00\x00\x00\x10free" + b"\x00" * 25_000_000  # the same film in 25 MB


class KeepWorld(RemovalWorld):
    """The removal world, where Tina organizes and Sam's work has a video, plus credit and
    the service behind "Keep 30 more days"."""

    def __init__(self, tmp_path, rule: RemovalRule = RULE, price: KeepPrice = PRICE) -> None:
        super().__init__(tmp_path, rule)
        ids = count(1)
        self.users.mark_email_verified(TINA, Email("tina@x.fi"))
        self.credits = CreditsService(
            InMemoryCreditRepository(), self.users, (CreditPack("pri_5", 5),),
            ids=lambda: f"e{next(ids)}", now=self.clock,
        )  # fmt: skip
        self.job = self.job_with(rule)
        self.job._keep_price = price if price.selling else None
        self.keeping = self.keeping_with(price)
        self.sid = self.subs[SAM].id

    def keeping_with(self, price: KeepPrice, *, with_credit: bool = True) -> KeepingService:
        credits = self.credits if with_credit else None
        return KeepingService(self.job, self.c, credits, price, self.clock)

    def buy(self, user=TINA, packs: int = 1) -> None:
        number = len(self.credits.history(user)) + 1
        self.credits.record_purchase(
            f"txn_{user}_{number}", user, [("pri_5", packs)], paid_cents=500 * packs
        )

    def day(self, days: float) -> None:
        self.clock.now = self.start + days * DAY


@pytest.fixture
def w(tmp_path) -> KeepWorld:
    return KeepWorld(tmp_path)


def test_nothing_is_offered_while_the_video_is_not_due_to_go(tmp_path):
    quiet = KeepWorld(tmp_path, RemovalRule())
    quiet.video()
    assert quiet.keeping.offer(TINA, quiet.sid) is None  # this site removes nothing
    w = KeepWorld(tmp_path / "b")
    assert w.keeping.offer(TINA, w.sid) is None  # an essay: no video at all
    w.video()
    w.reviewed(closes_in=7)
    assert w.keeping.offer(TINA, w.sid) is None  # under review: no day yet
    with pytest.raises(NothingToKeep):
        w.keeping.pay(TINA, w.sid, "2027-01-01")


def test_the_author_sees_the_day_and_no_price(w):
    w.video()
    offer = w.keeping.offer(SAM, w.sid)
    assert offer is not None and offer.stays_until == w.start + 60 * DAY
    assert offer.revisions == (2,) and not offer.manages and not offer.selling
    assert (offer.cents, offer.until) == (0, None)  # students are never asked to pay
    with pytest.raises(Forbidden):
        w.keeping.pay(SAM, w.sid, "2027-02-10")


def test_other_people_are_told_nothing(w):
    w.video()
    for other in (SUE, ZED):  # another author in the space, and a stranger
        with pytest.raises((Forbidden, NotFound)):
            w.keeping.offer(other, w.sid)
        with pytest.raises((Forbidden, NotFound)):
            w.keeping.pay(other, w.sid, "2027-02-10")


def test_an_organizer_sees_the_price_by_size_and_their_credit(w):
    w.video()
    w.buy()
    offer = w.keeping.offer(TINA, w.sid)
    assert offer is not None and offer.manages and offer.selling and offer.enough
    assert (offer.cents, offer.days, offer.balance) == (10, 30, 500)  # a clip under 10 MB
    assert offer.until == w.start + 90 * DAY
    w.video(content=BIG)  # a new revision of 25 MB: both files are kept
    both = w.keeping.offer(TINA, w.sid)
    assert both is not None and both.cents == 30  # 25 MB and a little: 3 started units
    assert both.revisions == (2, 3)


def test_paying_takes_the_price_and_moves_the_day_thirty_days_on(w):
    w.video()
    w.buy()
    w.on_day(57)  # Sam was told: it goes on day 60
    assert len(w.mails_to("sam@x.fi")) == 1
    offer = w.keeping.offer(TINA, w.sid)
    assert offer.stays_until == w.start + 60 * DAY
    until = w.keeping.pay(TINA, w.sid, offer.until.date().isoformat())
    assert until == w.start + 90 * DAY and w.credits.balance(TINA) == 490
    entry = w.credits.history(TINA)[0]
    assert (entry.kind, entry.amount_cents) == (CreditKind.KEEP, -10)
    assert entry.reference == f"{w.sid}:{until.date().isoformat()}"
    assert w.on_day(60).removed == [] and len(w.on_disk()) == 1  # the old day passes
    assert w.keeping.offer(SAM, w.sid).stays_until == until  # the author sees the new day
    assert w.on_day(87).told == [w.sid] and len(w.mails_to("sam@x.fi")) == 2
    assert w.on_day(90).removed == [w.sid]
    assert w.keeping.offer(TINA, w.sid) is None  # nothing left to keep


def test_the_same_form_sent_twice_pays_once(w):
    w.video()
    w.buy()
    first = w.keeping.offer(TINA, w.sid).until.date().isoformat()
    w.keeping.pay(TINA, w.sid, first)
    with pytest.raises(DayMoved):
        w.keeping.pay(TINA, w.sid, first)
    assert w.credits.balance(TINA) == 490
    again = w.keeping.offer(TINA, w.sid)
    assert again.stays_until == w.start + 90 * DAY and again.until == w.start + 120 * DAY
    w.keeping.pay(TINA, w.sid, again.until.date().isoformat())  # 30 more, on purpose
    assert w.credits.balance(TINA) == 480
    assert w.keeping.offer(TINA, w.sid).stays_until == w.start + 120 * DAY


def test_a_payment_interrupted_after_the_credit_was_taken_is_finished_not_charged_again(w):
    w.video()
    w.buy()
    offer = w.keeping.offer(TINA, w.sid)
    day = offer.until.date().isoformat()
    w.credits.spend(TINA, CreditKind.KEEP, f"{w.sid}:{day}", offer.cents)  # then it stopped
    assert w.keeping.pay(TINA, w.sid, day) == offer.until
    assert w.credits.balance(TINA) == 490


def test_with_too_little_credit_nothing_is_taken_and_nothing_moves(w):
    w.video(content=BIG)
    offer = w.keeping.offer(TINA, w.sid)
    assert offer.selling and not offer.enough and (offer.cents, offer.balance) == (30, 0)
    with pytest.raises(NotEnoughCredit):
        w.keeping.pay(TINA, w.sid, offer.until.date().isoformat())
    assert w.keeping.offer(TINA, w.sid).stays_until == w.start + 60 * DAY


def test_a_day_that_has_passed_counts_from_today(w):
    w.video()
    w.buy()
    w.day(75)  # the job did not run: the video is still there
    offer = w.keeping.offer(TINA, w.sid)
    assert offer.until == w.start + 105 * DAY
    w.keeping.pay(TINA, w.sid, offer.until.date().isoformat())
    assert w.on_day(76).removed == [] and w.on_day(76).told == []


def test_a_site_that_does_not_sell_it_shows_the_day_only(tmp_path):
    w = KeepWorld(tmp_path, price=KeepPrice())
    w.video()
    w.buy()
    offer = w.keeping.offer(TINA, w.sid)
    assert offer is not None and offer.manages and not offer.selling and offer.until is None
    with pytest.raises(NotSelling):
        w.keeping.pay(TINA, w.sid, "2027-02-10")
    no_credit = w.keeping_with(PRICE, with_credit=False).offer(TINA, w.sid)
    assert no_credit is not None and not no_credit.selling
    assert w.credits.balance(TINA) == 500


def test_the_email_names_the_price_only_where_the_site_sells_keeping(w, tmp_path):
    w.video(content=BIG)
    w.on_day(57)
    body = w.mails_to("sam@x.fi")[0][2]
    assert "an organizer of the review space can keep it for 30 more days, for €0.30" in body
    assert "from their credit, on the work's page" in body and "/contact" not in body
    plain = KeepWorld(tmp_path / "b", price=KeepPrice())
    plain.video()
    plain.on_day(57)
    assert "can ask us" in plain.mails_to("sam@x.fi")[0][2]
