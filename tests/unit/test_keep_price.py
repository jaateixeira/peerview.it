"""What it costs to keep a work's files 30 more days (ADR 0039), and spending credit on it."""

from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from peerview.application.credits import NotEnoughCredit
from peerview.domain.credits import CreditKind
from peerview.domain.removal import KEEP_DAYS, InvalidRemovalRule, KeepPrice
from tests.unit.test_credits import ADA, World

T0 = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
PRICE = KeepPrice(cents_per_10mb=10)


@pytest.mark.parametrize(
    ("size", "cents"),
    [
        (1, 10),  # every started 10 MB
        (7_730, 10),
        (10_000_000, 10),
        (10_000_001, 20),
        (20_000_000, 20),
        (95_000_000, 100),  # a full video: one euro
        (500_000_000, 500),
    ],
)
def test_the_price_goes_by_every_started_ten_megabytes(size, cents):
    assert PRICE.cents(size) == cents


def test_a_site_with_no_price_sells_nothing_and_nothing_costs_nothing():
    assert not KeepPrice().selling and KeepPrice().cents(95_000_000) == 0
    assert PRICE.selling and PRICE.cents(0) == 0 and KEEP_DAYS == 30
    for bad in (-1, 100_001):
        with pytest.raises(InvalidRemovalRule):
            KeepPrice(bad)


def test_the_new_day_counts_from_the_day_it_would_have_gone_or_from_today():
    due = T0 + timedelta(days=10)
    assert PRICE.until(due, now=T0) == due + timedelta(days=30)  # paying early loses nothing
    late = T0 + timedelta(days=40)
    assert PRICE.until(due, now=late) == late + timedelta(days=30)


@given(st.integers(1, 2_000_000_000), st.integers(1, 1000))
def test_a_larger_file_never_costs_less(size, cents):
    price = KeepPrice(cents)
    assert price.cents(size) >= cents and price.cents(size + 1) >= price.cents(size)
    assert price.cents(size) * 10_000_000 >= size * cents  # never under the rate


# --- spending credit on it ---------------------------------------------------------------------


def test_credit_is_spent_once_for_one_work_and_day():
    w = World()
    w.credits.record_purchase("txn_1", ADA, [("pri_5", 1)], paid_cents=500)
    assert w.credits.spend(ADA, CreditKind.KEEP, "work1:2027-01-10", 100) is True
    assert w.credits.balance(ADA) == 400
    assert w.credits.spend(ADA, CreditKind.KEEP, "work1:2027-01-10", 100) is False  # twice
    assert w.credits.balance(ADA) == 400
    assert w.credits.spend(ADA, CreditKind.KEEP, "work1:2027-02-09", 100) is True
    last = w.credits.history(ADA)[0]
    assert (last.kind, last.amount_cents, last.reference) == ("keep", -100, "work1:2027-02-09")


def test_with_too_little_credit_nothing_is_taken():
    w = World()
    w.credits.record_purchase("txn_1", ADA, [("pri_5", 1)], paid_cents=500)
    w.credits.spend(ADA, CreditKind.KEEP, "other:2027-01-01", 450)
    with pytest.raises(NotEnoughCredit) as refused:
        w.credits.spend(ADA, CreditKind.KEEP, "work1:2027-01-10", 100)
    assert (refused.value.balance, refused.value.needed) == (50, 100)
    assert w.credits.balance(ADA) == 50
    with pytest.raises(ValueError, match="positive"):
        w.credits.spend(ADA, CreditKind.KEEP, "work1:2027-01-10", 0)
