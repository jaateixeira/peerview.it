# 0040. Members of groups review other groups' work alone

Status: accepted (2026-12-05). Builds on ADR 0004 (Party), ADR 0014 (rounds and allocation) and ADR 0031. Teammate reviews follow in ADR 0041.

## Context
In a group call each group hands in one work. Until now a round paired groups with groups: a group wrote one shared review of another group's work. The research notes say rating accuracy is lower for group-to-group review and advise letting members review individually where possible [Li16, Schunn]. The founder asked for group work where individuals review the work of competing groups as a whole, and review their teammates individually (ADR 0041).

The founder chose (2026-12-05):
- Each member reviews other groups' work **alone**. Works are shared out **spread across groups, with no swaps**: a work's reviewers come from several groups, and two groups do not review each other where that can be avoided, so competing groups have less room for tit-for-tat [Magin01].
- **The shared review stays** as a choice; new rounds in a group call start on "each member alone".

## Decision
- **A round in a group call says who reviews other groups' work** (`group_reviews`): `alone` or `together`. Rounds made before this are `together`, and so is any round of a call for people, where people review people anyway.
- **Alone: each member reviews a number of works** (`per_member`, 1 to 20), not "reviews per submission". A work then gets as many reviews as the members of the groups that review it.
- **Who reviews:** the members of the groups that handed in work who hold the reviewer role, as before for groups. Nobody reviews their own group's work (the conflict rule of ADR 0014 already covers it).
- **A new built-in allocation strategy, "Spread across groups, no swaps"** (`across_groups`), only for rounds where members review alone. The groups that handed in work sit on a circle in an order the seed decides. A member reviews works of the groups ahead of their own, up to half way round: with an odd number of groups no two groups then review each other; with an even number the group opposite counts for one side only. Among those works a member takes the one with the fewest reviews so far, then the one fewer of their own group review, so a group's members spread over different works. Last, chains of single trades even out the reviews per work without making a swap. Only when a member needs more works than half the circle holds do they review further round, and swaps then cannot be avoided.
- **The rest of the rules fit who reviews.** With members alone, an organizer chooses "Spread across groups, no swaps" or "Manual"; with a group together, the rules that pair groups (random, round robin, manual). The form shows only the number and the rules that fit (a small script); without the script, the server says what fits.
- **What stays as it was:** reviewers added by hand or invited stay and count (ADR 0031); who reviews cannot change once reviews are written; anonymity and release are the round's as before, so authors see each member's review under a pseudonym ("Reviewer A").
- **A member short of works** (more asked than there are other groups' works) gets all they can; allocation says how many members are short.
- Two new columns on `review_rounds`, `group_reviews` and `per_member` (migration 0021).

## Consequences
- **More reviews per work.** With five groups of four and one work each, each work gets four reviews. That is the point: more voices, each written by one person.
- **Groups of very different sizes** give their targets different numbers of reviews; the strategy evens them out only as far as the circle allows.
- **Not in this step:** members reviewing their teammates (ADR 0041), and choosing which groups review which by hand at group level.
