"""Allocation: who reviews what. A pure function, no I/O, no knowledge of artifacts.

A *reviewer* and an *author* are both Parties; each carries the set of people behind it
(one person, or a group's members). Two Parties conflict when those sets overlap, which
covers "not yourself" and "not your own group" in every direction (person to group, group
to person, group to group) with one rule. Organizers can add extra conflicts (for example
declared conflicts of interest).

Reviews a submission already has, from reviewers added by hand or by invitation, stay: they
count towards its target (`already`), and their pairs are never made twice (`existing`).

When members of groups review other groups' work alone (ADR 0040), each reviewer gets a
number of works instead (`per_reviewer`), and `across_groups` shares them out.
"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Slot:
    """One side of a pairing: a stable key plus the people behind it."""

    key: str
    people: frozenset[str]
    group: str = ""  # the group a member reviews from, or a work's group (ADR 0040)


@dataclass(frozen=True)
class Problem:
    reviewers: Sequence[Slot]
    submissions: Sequence[Slot]  # the slot of a submission is its author
    per_submission: int  # how many reviews each submission should get
    extra_conflicts: frozenset[tuple[str, str]] = frozenset()  # (reviewer key, submission key)
    existing: frozenset[tuple[str, str]] = frozenset()  # pairs that must not be repeated
    # submission key -> reviews it already has, which count towards `per_submission`
    already: Mapping[str, int] = field(default_factory=dict[str, int])
    # When members review other groups' work alone: how many works each reviewer gets
    per_reviewer: int = 0

    def need(self, submission_key: str) -> int:
        """How many more reviews this submission should get."""
        return max(self.per_submission - self.already.get(submission_key, 0), 0)


@dataclass(frozen=True)
class Allocation:
    pairs: tuple[tuple[str, str], ...]  # (reviewer key, submission key)
    shortfall: dict[str, int] = field(default_factory=dict[str, int])  # submission key -> missing
    # reviewer key -> works fewer than `per_reviewer` (too few works they may review)
    short_reviewers: dict[str, int] = field(default_factory=dict[str, int])


def conflicts(reviewer: Slot, author: Slot, extra: Collection[tuple[str, str]] = ()) -> bool:
    return bool(reviewer.people & author.people) or (reviewer.key, author.key) in extra


def eligible(problem: Problem, reviewer: Slot, submission: Slot) -> bool:
    pair = (reviewer.key, submission.key)
    return pair not in problem.existing and not conflicts(
        reviewer, submission, problem.extra_conflicts
    )


def balanced_assign(
    problem: Problem, reviewers: Sequence[Slot], submissions: Sequence[Slot]
) -> Allocation:
    """Give each submission the reviews it still needs (`Problem.need`) from distinct,
    non-conflicting reviewers, always
    choosing the reviewers with the fewest reviews so far (ties go to the earlier one in
    `reviewers`). Submissions with the fewest eligible reviewers are served first, so scarce
    reviewers are not used up early. If a submission has too few eligible reviewers it gets
    all it can and the gap is reported in `shortfall`."""
    load = {r.key: 0 for r in reviewers}
    position = {r.key: i for i, r in enumerate(reviewers)}
    options = {s.key: [r for r in reviewers if eligible(problem, r, s)] for s in submissions}
    order = sorted(submissions, key=lambda s: len(options[s.key]))  # stable
    pairs: list[tuple[str, str]] = []
    shortfall: dict[str, int] = {}
    for s in order:
        chosen = sorted(options[s.key], key=lambda r: (load[r.key], position[r.key]))
        need = problem.need(s.key)
        chosen = chosen[:need]
        for r in chosen:
            load[r.key] += 1
            pairs.append((r.key, s.key))
        if len(chosen) < need:
            shortfall[s.key] = need - len(chosen)
    pairs = rebalance(problem, reviewers, pairs)
    index = {s.key: i for i, s in enumerate(submissions)}
    pairs.sort(key=lambda p: (index[p[1]], position[p[0]]))
    return Allocation(tuple(pairs), shortfall)


def rebalance(
    problem: Problem, reviewers: Sequence[Slot], pairs: list[tuple[str, str]]
) -> list[tuple[str, str]]:
    """Even out the load without changing who reviews each submission how many times.

    Greedy choice can leave one reviewer with more work than another even though a swap
    exists. Moving a review from reviewer A to B (B eligible, not already on it) may need a
    chain A -> B -> C where B hands one of its own reviews to C. This searches such chains
    from the busiest reviewers to any reviewer at least two reviews lighter, and applies them
    until no chain exists. The result is as even as the constraints allow."""
    by_key = {r.key: r for r in reviewers}
    subs = {s.key: s for s in problem.submissions}
    position = {r.key: i for i, r in enumerate(reviewers)}
    assigned: dict[str, set[str]] = {r.key: set() for r in reviewers}  # reviewer -> submissions
    reviewed_by: dict[str, set[str]] = {s.key: set() for s in problem.submissions}
    for rk, sk in pairs:
        assigned[rk].add(sk)
        reviewed_by[sk].add(rk)

    def can_take(rk: str, sk: str) -> bool:
        return rk not in reviewed_by[sk] and eligible(problem, by_key[rk], subs[sk])

    def find_chain(level: int) -> list[tuple[str, str, str]] | None:
        """A list of moves (from reviewer, submission, to reviewer) ending at a light reviewer."""
        sources = [r.key for r in reviewers if len(assigned[r.key]) == level]
        seen = set(sources)
        queue: list[tuple[str, list[tuple[str, str, str]]]] = [(k, []) for k in sources]
        for current, path in queue:
            for sk in sorted(assigned[current]):
                for r in reviewers:
                    rk = r.key
                    if rk in seen or not can_take(rk, sk):
                        continue
                    seen.add(rk)
                    step = [*path, (current, sk, rk)]
                    if len(assigned[rk]) <= level - 2:
                        return step
                    queue.append((rk, step))
        return None

    while True:
        counts = [len(a) for a in assigned.values()]
        if not counts or max(counts) - min(counts) <= 1:
            break
        for level in range(max(counts), min(counts) + 1, -1):
            chain = find_chain(level)
            if chain:
                for frm, sk, to in chain:
                    assigned[frm].discard(sk)
                    reviewed_by[sk].discard(frm)
                    assigned[to].add(sk)
                    reviewed_by[sk].add(to)
                break
        else:
            break
    result = [(rk, sk) for rk, subs_ in assigned.items() for sk in subs_]
    result.sort(key=lambda p: (position[p[0]], p[1]))
    return result


def loads(pairs: Iterable[tuple[str, str]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for reviewer, _ in pairs:
        counts[reviewer] = counts.get(reviewer, 0) + 1
    return counts


# -- members review other groups' work alone (ADR 0040) -------------------------------------------


def across_groups(problem: Problem, seed: int) -> Allocation:
    """Give each reviewer `problem.per_reviewer` works of other groups, or all they may
    review if there are fewer.

    The groups that handed in work sit on a circle, in an order the seed decides. A member
    reviews the works of the groups ahead of their own, up to half way round, so that two
    groups do not review each other; only when a member needs more works than that do they
    go further, and then swaps cannot be avoided. Among the works they may take, a member
    takes the one with the fewest reviews so far, and then one that fewer of their own group
    review: the works get even numbers of reviews, from several groups. Last, reviews move
    from the busiest works to the quietest, where that makes no swap."""
    rng = random.Random(seed)
    reviewers = list(problem.reviewers)
    rng.shuffle(reviewers)
    works = list(problem.submissions)
    ahead = _circle(sorted({w.group for w in works}), rng)
    tiebreak = {w.key: rng.random() for w in works}
    count = Counter({w.key: problem.already.get(w.key, 0) for w in works})
    from_group: Counter[tuple[str, str]] = Counter()  # (work, group) -> its reviewers from it
    taken: dict[str, set[str]] = {r.key: set() for r in reviewers}
    for _ in range(problem.per_reviewer):
        for r in reviewers:
            options = [w for w in works if w.key not in taken[r.key] and eligible(problem, r, w)]
            if not options:
                continue
            w = min(
                options,
                key=lambda w: (
                    not ahead(r.group, w.group),
                    count[w.key],
                    from_group[(w.key, r.group)],
                    tiebreak[w.key],
                ),
            )
            taken[r.key].add(w.key)
            count[w.key] += 1
            from_group[(w.key, r.group)] += 1
    _even_out(problem, reviewers, works, ahead, taken, count)
    order = {r.key: i for i, r in enumerate(problem.reviewers)}
    index = {w.key: i for i, w in enumerate(works)}
    pairs = sorted(
        ((rk, wk) for rk, picked in taken.items() for wk in picked),
        key=lambda p: (index[p[1]], order[p[0]]),
    )
    short = {
        r.key: problem.per_reviewer - len(taken[r.key])
        for r in problem.reviewers
        if len(taken[r.key]) < problem.per_reviewer
    }
    return Allocation(tuple(pairs), short_reviewers=short)


def _circle(groups: list[str], rng: random.Random) -> Callable[[str, str], bool]:
    """Whether a member of group `a` may review group `b` with no risk of a swap: `b` is
    ahead of `a` on the circle, no more than half way round. With an even number of groups,
    the group exactly opposite counts for the first half of the circle only. A group with no
    work of its own is never reviewed, so whoever it reviews cannot review it back."""
    rng.shuffle(groups)
    where = {g: i for i, g in enumerate(groups)}
    size = len(groups)

    def ahead(a: str, b: str) -> bool:
        if a not in where or b not in where:
            return True
        step = (where[b] - where[a]) % size
        if step == 0:
            return False
        if step * 2 < size:
            return True
        return step * 2 == size and where[a] * 2 < size

    return ahead


def _even_out(
    problem: Problem,
    reviewers: Sequence[Slot],
    works: Sequence[Slot],
    ahead: Callable[[str, str], bool],
    taken: dict[str, set[str]],
    count: Counter[str],
) -> None:
    """Move reviews from the busiest works to the quietest, by chains of single moves (one
    member trades a work for another), never making a swap that was not there. Each member
    keeps their number of works. Stops when the counts differ by at most one, or no chain is
    left."""
    by_key = {w.key: w for w in works}
    for _ in range(4 * sum(len(t) for t in taken.values()) + 1):
        busiest, quietest = max(count[w.key] for w in works), min(count[w.key] for w in works)
        if busiest - quietest <= 1:
            return
        chain = _chain(problem, reviewers, by_key, ahead, taken, count, busiest)
        if chain is None:
            return
        for member, frm, to in chain:
            taken[member].discard(frm)
            taken[member].add(to)
            count[frm] -= 1
            count[to] += 1


def _chain(
    problem: Problem,
    reviewers: Sequence[Slot],
    works: Mapping[str, Slot],
    ahead: Callable[[str, str], bool],
    taken: dict[str, set[str]],
    count: Counter[str],
    busiest: int,
) -> list[tuple[str, str, str]] | None:
    """A chain of moves (member, from work, to work) from a work with `busiest` reviews to
    one with at least two fewer."""
    starts = sorted(k for k in works if count[k] == busiest)
    seen = set(starts)
    queue: list[tuple[str, list[tuple[str, str, str]]]] = [(k, []) for k in starts]
    for current, path in queue:
        for r in reviewers:
            if current not in taken[r.key]:
                continue
            safe = ahead(r.group, works[current].group)
            for key, w in sorted(works.items()):
                if key in seen or key in taken[r.key] or not eligible(problem, r, w):
                    continue
                if safe and not ahead(r.group, w.group):
                    continue  # the move would make a swap
                step = [*path, (r.key, current, key)]
                if count[key] <= busiest - 2:
                    return step
                seen.add(key)
                queue.append((key, step))
    return None
