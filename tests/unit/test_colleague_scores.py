"""Numbers about a member from their colleagues (ADR 0041)."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from peerview.domain.colleagues import Answered, summarize
from peerview.domain.rubrics import colleague_review

QUESTIONS = ("Contribution", "Communication", "Reliability")


def test_each_question_is_averaged_and_the_spread_is_between_colleagues():
    sue = Answered({"Contribution": (4, 4), "Communication": (3, 4), "Reliability": (4, 4)})
    pat = Answered({"Contribution": (2, 4), "Communication": (3, 4), "Reliability": (2, 4)})
    scores = summarize(QUESTIONS, [sue, pat])
    assert scores.reviews == 2
    assert [(q.question, q.average, q.top) for q in scores.questions] == [
        ("Contribution", 3.0, 4),
        ("Communication", 3.0, 4),
        ("Reliability", 3.0, 4),
    ]
    assert scores.overall == pytest.approx(0.75)
    assert scores.lowest == pytest.approx(7 / 12) and scores.highest == pytest.approx(11 / 12)


def test_nobody_said_anything_yet():
    scores = summarize(QUESTIONS, [])
    assert (scores.reviews, scores.questions, scores.overall) == (0, (), None)
    assert (scores.lowest, scores.highest) == (None, None)


def test_a_question_left_unanswered_is_left_out_not_counted_as_zero():
    scores = summarize(QUESTIONS, [Answered({"Contribution": (2, 4)}), Answered({})])
    assert [q.question for q in scores.questions] == ["Contribution"]
    assert scores.overall == pytest.approx(0.5) and scores.reviews == 2


@given(
    st.lists(
        st.fixed_dictionaries({q: st.integers(1, 4) for q in QUESTIONS}), min_size=1, max_size=8
    )
)
def test_the_overall_lies_between_the_lowest_and_the_highest(given_scores):
    answered = [Answered({q: (s, 4) for q, s in each.items()}) for each in given_scores]
    scores = summarize(QUESTIONS, answered)
    assert scores.lowest is not None and scores.highest is not None
    assert scores.overall is not None
    assert 0 < scores.lowest <= scores.overall <= scores.highest <= 1


def test_the_ready_made_questions_are_three_levels_and_a_comment():
    template = colleague_review()
    assert template.name == "Colleague review"
    assert [c.title for c in template.criteria] == [*QUESTIONS, "Comment"]
    assert [c.type_key for c in template.criteria] == ["levels"] * 3 + ["text"]
    assert not template.criteria[-1].required and template.criteria[0].required
