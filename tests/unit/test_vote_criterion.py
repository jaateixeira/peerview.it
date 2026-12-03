"""The vote at the end of a review (ADR 0036): one number on a range the person asking sets,
with words for its two ends, and a summary of a round's votes."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from peerview.application.criteria import CriterionError, CriterionType, ShowsAnswers, Tallies
from peerview.domain.rubrics import DEFAULT_VOTE, VoteScale, statement_and_vote
from peerview.plugins.criteria import MAX_VOTE_STEPS, VoteCriterion

VOTE = VoteCriterion()
GERRIT = VOTE.parse_config(
    {"min": "-2", "max": "2", "low_label": "Needs major work", "high_label": " Ready as it is "}
)
STARS = VOTE.parse_config({"min": "1", "max": "5"})


def test_a_vote_is_a_kind_of_question_that_shows_and_sums_up_its_answers():
    assert isinstance(VOTE, CriterionType) and VOTE.key == "vote" and VOTE.label == "Vote"
    assert isinstance(VOTE, ShowsAnswers) and isinstance(VOTE, Tallies)
    assert [f.name for f in VOTE.fields] == ["min", "max", "low_label", "high_label"]
    assert {f.name: f.kind for f in VOTE.fields}["low_label"] == "text"


def test_the_range_may_go_below_zero_and_its_ends_have_words():
    assert GERRIT == {
        "min": -2,
        "max": 2,
        "low_label": "Needs major work",
        "high_label": "Ready as it is",
    }
    assert VOTE.to_form(GERRIT)["min"] == "-2" and VOTE.parse_config(VOTE.to_form(GERRIT)) == GERRIT
    assert VOTE.describe(GERRIT) == "−2 to +2" and VOTE.describe(STARS) == "1 to 5"
    assert VOTE.max_score(GERRIT) == 2
    assert STARS == {"min": 1, "max": 5, "low_label": "", "high_label": ""}
    assert VOTE.parse_config({}) == VOTE.parse_config(
        {"min": "-2", "max": "2", "low_label": "", "high_label": ""}
    )


@pytest.mark.parametrize(
    "raw",
    [
        {"min": "2", "max": "2"},
        {"min": "3", "max": "1"},
        {"min": "a", "max": "2"},
        {"min": "-2", "max": ""},
        {"min": "-101", "max": "0"},
        {"min": "0", "max": str(MAX_VOTE_STEPS)},  # one step too many
        {"min": "-2", "max": "2", "low_label": "x" * 61},
    ],
)
def test_a_range_that_cannot_be_voted_on_is_refused(raw):
    with pytest.raises(CriterionError):
        VOTE.parse_config(raw)


def test_the_reviewer_chooses_one_number_with_the_ends_explained():
    html = VOTE.render_html(GERRIT, "criterion-c1", "1")
    assert html.count('type="radio"') == 5 and html.count('name="criterion-c1"') == 5
    assert 'value="-2"' in html and "−2" in html and 'value="1" checked' in html
    assert html.count("checked") == 1
    assert "−2 = Needs major work" in html and "+2 = Ready as it is" in html
    plain = VOTE.render_html(STARS, "c")
    assert "checked" not in plain and "=" not in plain.split("</div>")[1] and ">+" not in plain
    assert "<script>" not in VOTE.render_html(GERRIT, '"><script>')
    labelled = VOTE.parse_config({"min": "0", "max": "1", "low_label": "<b>no</b>"})
    assert "<b>" not in VOTE.render_html(labelled, "c")


def test_a_vote_is_checked_scored_and_put_into_words():
    assert VOTE.check_answer(GERRIT, " -1 ") == "-1" and VOTE.check_answer(GERRIT, "+2") == "2"
    assert VOTE.check_answer(GERRIT, "") == ""
    for bad in ("3", "-3", "one", "1.5"):
        with pytest.raises(CriterionError):
            VOTE.check_answer(GERRIT, bad)
    assert VOTE.score(GERRIT, "-1") == -1
    assert VOTE.answer_text(GERRIT, "1") == "+1 (−2 to +2)"
    assert VOTE.answer_text(GERRIT, "-2") == "−2: Needs major work (−2 to +2)"
    assert VOTE.answer_text(GERRIT, "2") == "+2: Ready as it is (−2 to +2)"
    assert VOTE.answer_text(GERRIT, "0") == "0 (−2 to +2)"
    assert VOTE.answer_text(STARS, "4") == "4 (1 to 5)"


def test_a_rounds_votes_are_listed_with_their_total_and_average():
    assert VOTE.tally(GERRIT, ["2", "-1", "1"]) == "+2, −1, +1 · total +2 · average +0.7"
    assert VOTE.tally(GERRIT, ["-2", "-1"]) == "−2, −1 · total −3 · average −1.5"
    assert VOTE.tally(GERRIT, ["1", "-1"]) == "+1, −1 · total 0 · average 0"
    assert VOTE.tally(STARS, ["4", "5", "3"]) == "4, 5, 3 · total 12 · average 4"
    assert VOTE.tally(GERRIT, ["2"]) == "+2"
    assert VOTE.tally(GERRIT, []) == ""
    assert VOTE.tally(GERRIT, ["2", "", "junk", "1"]) == "+2, +1 · total +3 · average +1.5"


@given(st.integers(-100, 80), st.integers(1, MAX_VOTE_STEPS - 1), st.data())
def test_every_number_on_the_range_and_none_outside_it_is_a_vote(low, steps, data):
    config = VOTE.parse_config({"min": str(low), "max": str(low + steps)})
    inside = data.draw(st.integers(low, low + steps))
    assert VOTE.check_answer(config, str(inside)) == str(inside)
    assert f'value="{inside}"' in VOTE.render_html(config, "c")
    assert VOTE.score(config, str(inside)) == inside
    for outside in (low - 1, low + steps + 1):
        with pytest.raises(CriterionError):
            VOTE.check_answer(config, str(outside))


def test_the_ready_made_rubric_asks_for_a_statement_and_a_vote():
    template = statement_and_vote(VoteScale("0", "3", "Reject", "Accept"))
    assert template.name == "Statement and vote"
    statement, vote = template.criteria
    assert (statement.title, statement.type_key, statement.required) == ("Statement", "text", True)
    assert statement.weight == 0 and statement.guidance
    assert (vote.title, vote.type_key, vote.required) == ("Vote", "vote", True)
    assert VOTE.parse_config(vote.raw_config) == {
        "min": 0,
        "max": 3,
        "low_label": "Reject",
        "high_label": "Accept",
    }
    assert VOTE.parse_config(statement_and_vote(DEFAULT_VOTE).criteria[1].raw_config) == GERRIT
