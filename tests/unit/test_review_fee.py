"""Paid reviews, terms only (ADR 0030): the fee per review an organizer states, kept in
integer euro cents. peerview.it never handles the money."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from peerview.domain.credits import euros
from peerview.domain.rounds import (
    MAX_FEE_CENTS,
    MAX_FEE_TERMS,
    InvalidRound,
    clean_fee,
    parse_fee,
)


@pytest.mark.parametrize(
    ("text", "cents"),
    [
        ("50", 5000),
        ("49.90", 4990),
        ("49,90", 4990),  # a Finnish decimal comma
        ("€50", 5000),
        ("50 €", 5000),
        (" 12.5 ", 1250),
        ("0.50", 50),
    ],
)
def test_a_fee_is_read_in_euros_and_kept_in_cents(text, cents):
    assert parse_fee(text) == cents


def test_no_fee_means_the_reviews_are_not_paid():
    assert parse_fee("") is None
    assert parse_fee("   ") is None


@pytest.mark.parametrize("text", ["abc", "1.234", "-5", "0", "0.00", "50.5.5", "1e3", "5 0"])
def test_a_fee_that_is_not_a_positive_amount_of_euros_is_refused(text):
    with pytest.raises(InvalidRound, match="fee"):
        parse_fee(text)


def test_a_fee_has_a_ceiling():
    with pytest.raises(InvalidRound, match="fee"):
        parse_fee(f"{MAX_FEE_CENTS // 100 + 1}")


@given(st.integers(1, MAX_FEE_CENTS))
def test_what_peerview_shows_reads_back_as_the_same_fee(cents):
    assert parse_fee(euros(cents)) == cents


def test_the_terms_go_with_a_fee_and_are_short():
    assert clean_fee(None, "") == (None, "")
    assert clean_fee(5000, "  Bank transfer within 30 days  ") == (
        5000,
        "Bank transfer within 30 days",
    )
    assert clean_fee(5000, "") == (5000, "")
    with pytest.raises(InvalidRound, match="fee"):
        clean_fee(None, "Bank transfer")  # terms without a fee
    with pytest.raises(InvalidRound, match="terms"):
        clean_fee(5000, "x" * (MAX_FEE_TERMS + 1))
    for bad in (0, -1, MAX_FEE_CENTS + 1):
        with pytest.raises(InvalidRound, match="fee"):
            clean_fee(bad, "")
