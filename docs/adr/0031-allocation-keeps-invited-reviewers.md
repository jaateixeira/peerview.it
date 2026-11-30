# 0031. Allocation keeps invited reviewers, and comments alone make a review

Status: accepted (amends ADR 0014 and ADR 0015)

## Context
Running peer review as an editor does, end to end, showed two gaps in the existing flow:
- **Allocating replaced every task of the round.** An editor who invited an outside reviewer and then allocated the authors to each other's work lost the invited reviewer's tasks. Once that reviewer had started, allocation was refused altogether ("Reviews have been written"), so the authors could not be allocated at all.
- **A review with no rubric could not be handed in.** When a call has no rubric, reviewers can only comment. There was no **Submit review**, so the review never counted as handed in, and authors never read it.

## Decision
- **Allocation replaces only the tasks allocation made.** Tasks added by hand or by invitation stay. Their reviews count toward each submission's *Reviews each submission gets*, and nobody is paired twice with the same work. Allocation is refused only when a review has been written for a task it would replace. The domain's `Problem` carries these reviews as `already`, and the property tests check the counts with them.
- **With no rubric, the comments are the review.** The review page shows **Submit review**. A review needs at least one comment before it is handed in. After that it counts like any other: it is released by the round's rule and shown to authors under the round's anonymity.

## Consequences
- An editor can invite outside reviewers first and allocate the authors afterwards, in either order.
- With a target of 1 review per submission, a work that has an invited reviewer gets no peer reviewer from allocation. Raise the number to add peer reviewers as well.
