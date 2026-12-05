"""Built-in allocation strategies: random, round robin, spread across groups, manual."""

from __future__ import annotations

import random

from peerview.domain.allocation import Allocation, Problem, across_groups, balanced_assign


class RandomStrategy:
    key = "random"
    label = "Random"
    automatic = True

    def allocate(self, problem: Problem, seed: int) -> Allocation:
        rng = random.Random(seed)
        reviewers, submissions = list(problem.reviewers), list(problem.submissions)
        rng.shuffle(reviewers)
        rng.shuffle(submissions)
        return balanced_assign(problem, reviewers, submissions)


class RoundRobinStrategy:
    key = "round_robin"
    label = "Round robin"
    automatic = True

    def allocate(self, problem: Problem, seed: int) -> Allocation:
        """Deterministic: the reviewer list is rotated for each submission, so neighbours
        review each other in a fixed pattern. `seed` shifts where the rotation starts."""
        reviewers, submissions = list(problem.reviewers), list(problem.submissions)
        n = len(reviewers)
        if n:
            shift = seed % n
            reviewers = reviewers[shift:] + reviewers[:shift]
        return balanced_assign(problem, reviewers, submissions)


class AcrossGroupsStrategy:
    """For members of groups who review other groups' work alone (ADR 0040)."""

    key = "across_groups"
    label = "Spread across groups, no swaps"
    automatic = True
    for_members = True  # only when each member of a group reviews alone

    def allocate(self, problem: Problem, seed: int) -> Allocation:
        return across_groups(problem, seed)


class ManualStrategy:
    key = "manual"
    label = "Manual"
    automatic = False

    def allocate(self, problem: Problem, seed: int) -> Allocation:
        missing = {s.key: problem.need(s.key) for s in problem.submissions}
        return Allocation((), {key: n for key, n in missing.items() if n})
