"""Members of groups review other groups' work alone (ADR 0040): each member gets the same
number of works, never their own group's; a work's reviewers come from several groups; and
two groups do not review each other while that can be avoided."""

from collections import Counter

from hypothesis import given, settings
from hypothesis import strategies as st

from peerview.domain.allocation import Problem, Slot, across_groups, eligible
from peerview.plugins.allocation import AcrossGroupsStrategy


def school(groups: int, members: int | list[int]) -> tuple[list[Slot], list[Slot]]:
    """`groups` groups that each handed in one work; every member reviews."""
    sizes = members if isinstance(members, list) else [members] * groups
    reviewers, works = [], []
    for g, size in enumerate(sizes):
        team = f"group:g{g}"
        people = frozenset(f"g{g}m{i}" for i in range(size))
        works.append(Slot(f"w{g}", people, team))
        reviewers += [Slot(f"user:{p}", frozenset({p}), team) for p in sorted(people)]
    return reviewers, works


def teams_of(problem: Problem) -> dict[str, str]:
    return {s.key: s.group for s in [*problem.reviewers, *problem.submissions]}


def swaps(problem: Problem, pairs) -> set[frozenset[str]]:
    """Pairs of groups whose members review each other's work."""
    team = teams_of(problem)
    directed = {(team[r], team[w]) for r, w in pairs}
    return {frozenset(edge) for edge in directed if (edge[1], edge[0]) in directed}


def test_each_member_reviews_works_of_other_groups_only():
    reviewers, works = school(5, 4)
    problem = Problem(reviewers, works, per_submission=0, per_reviewer=2)
    result = across_groups(problem, seed=7)
    team = teams_of(problem)
    assert Counter(r for r, _ in result.pairs) == {r.key: 2 for r in reviewers}
    assert all(team[r] != team[w] for r, w in result.pairs)
    assert result.short_reviewers == {} and result.shortfall == {}


def test_two_groups_do_not_review_each_other_and_each_work_hears_from_several():
    reviewers, works = school(5, 4)  # 20 members, one work each: 4 reviews per work
    problem = Problem(reviewers, works, per_submission=0, per_reviewer=1)
    result = across_groups(problem, seed=1)
    assert swaps(problem, result.pairs) == set()
    per_work = Counter(w for _, w in result.pairs)
    assert sorted(per_work.values()) == [4, 4, 4, 4, 4]
    team = teams_of(problem)
    for work in per_work:  # from two groups, two members each: not one group's opinion
        groups = Counter(team[r] for r, w in result.pairs if w == work)
        assert sorted(groups.values()) == [2, 2]


def test_with_an_even_number_of_groups_there_are_still_no_swaps():
    reviewers, works = school(6, 3)
    problem = Problem(reviewers, works, per_submission=0, per_reviewer=2)
    result = across_groups(problem, seed=3)
    assert swaps(problem, result.pairs) == set()
    assert (
        max(Counter(w for _, w in result.pairs).values())
        - min(Counter(w for _, w in result.pairs).values())
        <= 1
    )


def test_when_swaps_cannot_be_avoided_everyone_still_gets_their_works():
    reviewers, works = school(3, 2)  # each member wants both other groups' works
    problem = Problem(reviewers, works, per_submission=0, per_reviewer=2)
    result = across_groups(problem, seed=0)
    assert Counter(r for r, _ in result.pairs) == {r.key: 2 for r in reviewers}
    assert swaps(problem, result.pairs)  # three groups, each reviewing the other two


def test_a_member_short_of_works_is_reported():
    reviewers, works = school(3, 2)
    problem = Problem(reviewers, works, per_submission=0, per_reviewer=3)  # only 2 others
    result = across_groups(problem, seed=0)
    assert result.short_reviewers == {r.key: 1 for r in reviewers}
    assert Counter(r for r, _ in result.pairs) == {r.key: 2 for r in reviewers}


def test_reviews_already_made_count_and_are_not_made_twice():
    reviewers, works = school(5, 2)
    first = reviewers[0]  # g0m0 already reviews w2, added by hand
    problem = Problem(
        reviewers, works, per_submission=0, per_reviewer=1,
        existing=frozenset({(first.key, "w2")}), already={"w2": 1},
    )  # fmt: skip
    result = across_groups(problem, seed=4)
    assert (first.key, "w2") not in result.pairs
    counts = Counter(w for _, w in result.pairs)
    counts["w2"] += 1
    assert max(counts.values()) - min(counts.values()) <= 1


def test_a_member_of_a_group_with_no_work_reviews_anyone_without_swaps():
    reviewers, works = school(3, 2)
    late = Slot("user:late", frozenset({"late"}), "group:late")  # their group handed nothing in
    problem = Problem([*reviewers, late], works, per_submission=0, per_reviewer=1)
    result = across_groups(problem, seed=2)
    assert [w for r, w in result.pairs if r == late.key]  # they review something
    assert swaps(problem, result.pairs) == set()


def test_the_same_seed_gives_the_same_pairs_and_the_strategy_is_built_in():
    reviewers, works = school(4, 3)
    problem = Problem(reviewers, works, per_submission=0, per_reviewer=1)
    assert across_groups(problem, 9) == across_groups(problem, 9)
    strategy = AcrossGroupsStrategy()
    assert (strategy.key, strategy.automatic, strategy.for_members) == ("across_groups", True, True)
    assert strategy.label == "Spread across groups, no swaps"
    assert strategy.allocate(problem, 9) == across_groups(problem, 9)


# --- for every school ----------------------------------------------------------------------------


@st.composite
def schools(draw):
    sizes = draw(st.lists(st.integers(1, 5), min_size=2, max_size=8))
    reviewers, works = school(len(sizes), sizes)
    reviewers = draw(st.lists(st.sampled_from(reviewers), unique_by=lambda s: s.key, min_size=1))
    per = draw(st.integers(1, 4))
    existing = draw(
        st.sets(
            st.tuples(
                st.sampled_from([r.key for r in reviewers]), st.sampled_from([w.key for w in works])
            ),
            max_size=3,
        )
    )
    return Problem(
        reviewers, works, per_submission=0, per_reviewer=per, existing=frozenset(existing)
    )


@settings(max_examples=300)
@given(schools(), st.integers(0, 2**32))
def test_every_member_gets_as_many_works_as_they_can_and_never_their_own(problem, seed):
    result = across_groups(problem, seed)
    assert len(set(result.pairs)) == len(result.pairs)  # nobody twice on one work
    slots = {s.key: s for s in [*problem.reviewers, *problem.submissions]}
    for r, w in result.pairs:
        assert eligible(problem, slots[r], slots[w])
    got = Counter(r for r, _ in result.pairs)
    for r in problem.reviewers:
        can = sum(1 for w in problem.submissions if eligible(problem, r, w))
        assert got[r.key] == min(problem.per_reviewer, can)
        assert result.short_reviewers.get(r.key, 0) == problem.per_reviewer - got[r.key]


@settings(max_examples=300)
@given(st.integers(3, 9), st.integers(1, 5), st.integers(1, 4), st.integers(0, 2**32))
def test_in_a_regular_school_no_two_groups_review_each_other_and_works_are_even(
    groups, members, per, seed
):
    room = (groups - 1) // 2 if groups % 2 else (groups - 2) // 2  # works ahead on the circle
    if per > room:
        per = max(room, 1)
    if per > room:
        return  # two groups only (or three with one ahead each): checked above
    reviewers, works = school(groups, members)
    problem = Problem(reviewers, works, per_submission=0, per_reviewer=per)
    result = across_groups(problem, seed)
    assert swaps(problem, result.pairs) == set()
    per_work = Counter(w for _, w in result.pairs)
    assert max(per_work.values()) - min(per_work.values()) <= 1
