"""What colleagues said about each member of a group, as numbers (ADR 0041).

For an organizer: each member's average score from their colleagues on each question, the
average of those, and the spread between the lowest and the highest colleague. Scores are
shown as fractions of each question's top level, so questions with different numbers of
levels add up fairly. No mark is computed.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Answered:
    """One colleague's scores about one member: question -> (score, top score)."""

    scores: Mapping[str, tuple[int, int]]


@dataclass(frozen=True)
class QuestionAverage:
    question: str
    average: float  # in the question's own scale, 1 .. top
    top: int


@dataclass(frozen=True)
class MemberScores:
    reviews: int  # handed-in reviews about this member
    questions: tuple[QuestionAverage, ...]  # in the order asked
    overall: float | None  # average share of the top level over all questions, 0 .. 1
    lowest: float | None  # the lowest one colleague gave, as a share of the top
    highest: float | None


def _share(scores: Mapping[str, tuple[int, int]]) -> float | None:
    parts = [score / top for score, top in scores.values() if top]
    return sum(parts) / len(parts) if parts else None


def summarize(questions: Sequence[str], answered: Sequence[Answered]) -> MemberScores:
    """The numbers for one member, from the reviews their colleagues handed in."""
    averages: list[QuestionAverage] = []
    for question in questions:
        given = [a.scores[question] for a in answered if question in a.scores]
        if given:
            top = given[0][1]
            averages.append(QuestionAverage(question, sum(s for s, _ in given) / len(given), top))
    each = [share for a in answered if (share := _share(a.scores)) is not None]
    return MemberScores(
        len(answered),
        tuple(averages),
        sum(each) / len(each) if each else None,
        min(each) if each else None,
        max(each) if each else None,
    )
