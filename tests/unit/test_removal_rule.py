"""When a kept file (a video) is due to be removed, and that its people always get their
days of notice first (ADR 0038)."""

from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from peerview.domain.removal import (
    InvalidRemovalRule,
    RemovalRule,
    RoundStanding,
    review_over_at,
)

T0 = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
DAY = timedelta(days=1)
RULE = RemovalRule(reviewed_days=30, unreviewed_days=60)


def standing(closes_in: float | None, *, handed_in=1, released=True, released_in=None):
    return RoundStanding(
        closes_at=None if closes_in is None else T0 + closes_in * DAY,
        released_at=None if released_in is None else T0 + released_in * DAY,
        handed_in=handed_in,
        released=released,
    )


def test_a_site_removes_nothing_until_its_file_says_so():
    quiet = RemovalRule()
    assert not quiet.active and quiet.notice_days == 3
    assert quiet.due(handed_in_at=T0, reviewed=False, over_at=None) is None
    assert quiet.due(handed_in_at=T0, reviewed=True, over_at=T0) is None
    assert RULE.active and RemovalRule(unreviewed_days=1).active


def test_a_reviewed_work_is_due_some_days_after_its_review_is_over():
    assert RULE.due(handed_in_at=T0 - 90 * DAY, reviewed=True, over_at=T0) == T0 + 30 * DAY
    # a review that is not over keeps the work, however old it is
    assert RULE.due(handed_in_at=T0 - 900 * DAY, reviewed=True, over_at=None) is None
    only_unreviewed = RemovalRule(unreviewed_days=60)
    assert only_unreviewed.due(handed_in_at=T0, reviewed=True, over_at=T0) is None


def test_a_work_never_sent_to_review_is_due_some_days_after_it_was_handed_in():
    assert RULE.due(handed_in_at=T0, reviewed=False, over_at=None) == T0 + 60 * DAY
    only_reviewed = RemovalRule(reviewed_days=30)
    assert only_reviewed.due(handed_in_at=T0, reviewed=False, over_at=None) is None


def test_a_work_someone_asked_to_keep_stays_until_that_day():
    later = T0 + 200 * DAY
    assert RULE.due(handed_in_at=T0, reviewed=False, over_at=None, keep_until=later) == later
    sooner = T0 + 5 * DAY  # a day already past the rule's own changes nothing
    assert RULE.due(handed_in_at=T0, reviewed=False, over_at=None, keep_until=sooner) == (
        T0 + 60 * DAY
    )
    assert (
        RemovalRule().due(handed_in_at=T0, reviewed=False, over_at=None, keep_until=later) is None
    )


def test_the_email_goes_three_days_before_and_the_promised_day_is_never_sooner():
    due = T0 + 30 * DAY
    assert RULE.notice_from(due) == due - 3 * DAY
    assert RULE.remove_on(due, notified_at=due - 3 * DAY) == due
    late = due + 10 * DAY  # the job did not run for a while
    assert RULE.remove_on(due, notified_at=late) == late + 3 * DAY


@pytest.mark.parametrize(
    "bad",
    [
        {"reviewed_days": -1},
        {"unreviewed_days": -5},
        {"notice_days": 0},
        {"notice_days": -3},
        {"reviewed_days": 40_000},
        {"notice_days": 400},
    ],
)
def test_a_rule_that_makes_no_sense_is_refused(bad):
    with pytest.raises(InvalidRemovalRule):
        RemovalRule(**bad)


@given(
    st.integers(0, 3650),
    st.integers(1, 60),
    st.integers(-400, 400),
    st.integers(-400, 400),
)
def test_nobody_loses_a_file_sooner_than_the_notice_promised(days, notice, over_ago, run_late):
    rule = RemovalRule(reviewed_days=days, notice_days=notice)
    due = rule.due(handed_in_at=T0 - 500 * DAY, reviewed=True, over_at=T0 - over_ago * DAY)
    if due is None:
        assert days == 0
        return
    notified = max(rule.notice_from(due), T0 + run_late * DAY)  # told at the earliest, or late
    gone = rule.remove_on(due, notified_at=notified)
    assert gone >= due and gone - notified >= notice * DAY


# --- when a review is over ---------------------------------------------------------------------


def test_a_review_is_over_when_its_rounds_have_closed_and_their_reviews_can_be_read():
    assert review_over_at([standing(-2)], T0) == T0 - 2 * DAY
    assert review_over_at([standing(-9), standing(-2)], T0) == T0 - 2 * DAY
    # released by the organizer after the due time: over from then
    assert review_over_at([standing(-9, released_in=-4)], T0) == T0 - 4 * DAY
    # released early: over when the round closed, not before
    assert review_over_at([standing(-2, released_in=-8)], T0) == T0 - 2 * DAY
    # nothing was handed in: there is nothing to wait for
    assert review_over_at([standing(-2, handed_in=0, released=False)], T0) == T0 - 2 * DAY


def test_a_review_is_not_over_while_a_round_is_open_or_holds_its_reviews_back():
    assert review_over_at([], T0) is None  # never sent to review
    assert review_over_at([standing(2)], T0) is None  # still open
    assert review_over_at([standing(None)], T0) is None  # no due time: never closes
    assert review_over_at([standing(-9), standing(1)], T0) is None  # a later round is open
    assert review_over_at([standing(-2, released=False)], T0) is None  # organizer holds them
