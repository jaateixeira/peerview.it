"""In a group call, each member reviews other groups' work alone (ADR 0040), or each group
writes one shared review as before. The organizer chooses per round."""

from collections import Counter

import pytest

from peerview.application.allocation import StrategyRegistry
from peerview.application.artifacts import Upload
from peerview.application.rounds import RoundsService
from peerview.domain.identity import Email, User, UserId
from peerview.domain.party import GroupParty, UserParty
from peerview.domain.rounds import GroupReviews, InvalidRound
from peerview.plugins.allocation import (
    AcrossGroupsStrategy,
    ManualStrategy,
    RandomStrategy,
    RoundRobinStrategy,
)
from tests.unit.test_calls_service import TINA
from tests.unit.test_rounds_service import RoundsWorld


class GroupsWorld(RoundsWorld):
    """Five groups of three students; each group hands in one project."""

    def __init__(self, groups: int = 5, members: int = 3, **stores) -> None:
        super().__init__(**stores)
        self.stores = stores
        self.rr = RoundsService(
            self.rr._repo, self.review_repo, self.c._repo, self.t, self.t._repo, self.users,
            StrategyRegistry([
                RandomStrategy(), RoundRobinStrategy(), AcrossGroupsStrategy(), ManualStrategy()
            ]),
            self.rr._new_id, self.clock,
        )  # fmt: skip
        self.project = self.c.create_call(
            TINA, self.s.id, title="Project", artifact_type="text", group_work=True, published=True
        )
        self.team: dict[UserId, str] = {}  # member -> their group's id
        self.works = {}
        for g in range(groups):
            group = self.t.create_group(TINA, self.s.id, f"Team {g + 1}")
            for i in range(members):
                uid = UserId(f"t{g}m{i}")
                self.users.add_user(
                    User(uid, f"Member {g}.{i}", Email(f"{uid}@x.fi"), True, frozenset(), False),
                    None,
                )
                _, token = self.t.create_invite(TINA, self.s.id, roles=["author", "reviewer"])
                self.t.accept_invite(uid, token)
                self.t.add_to_group(TINA, self.s.id, group.id, uid)
                self.team[uid] = group.id
            self.works[group.id] = self.c.submit(
                UserId(f"t{g}m0"), self.project.id, title=f"Project {g + 1}",
                upload=Upload(text="ours"), group_id=group.id,
            )  # fmt: skip

    def alone(self, per_member: int = 1, **kw):
        kw.setdefault("strategy_key", "across_groups")
        return self.rr.create_round(
            TINA, self.project.id, per_submission=1, group_reviews="alone",
            per_member=per_member, **kw,
        )  # fmt: skip

    def tasks(self, round_id):
        return self.rr._repo.tasks_of_round(round_id)


@pytest.fixture
def w() -> GroupsWorld:
    return GroupsWorld()


def test_each_member_reviews_works_of_other_groups_alone(w: GroupsWorld):
    r = w.alone(per_member=2)
    assert r.group_reviews == GroupReviews.ALONE.value and r.per_member == 2
    report = w.rr.allocate(TINA, r.id, seed=5)
    assert report.created == 30 and report.short_members == 0
    tasks = w.tasks(r.id)
    assert all(isinstance(t.reviewer, UserParty) for t in tasks)
    per_member = Counter(UserId(t.reviewer.user_id) for t in tasks)  # type: ignore[union-attr]
    assert per_member == {uid: 2 for uid in w.team}
    owner = {s.id: s.author.group_id for s in w.works.values()}  # type: ignore[union-attr]
    for t in tasks:
        assert w.team[UserId(t.reviewer.user_id)] != owner[t.submission_id]  # type: ignore[union-attr]
    edges = {(w.team[UserId(t.reviewer.user_id)], owner[t.submission_id]) for t in tasks}  # type: ignore[union-attr]
    assert not {(a, b) for a, b in edges if (b, a) in edges}  # no two groups review each other
    assert sorted(Counter(t.submission_id for t in tasks).values()) == [6] * 5


def test_each_member_finds_their_own_reviews_and_not_their_groups(w: GroupsWorld):
    r = w.alone()
    w.rr.allocate(TINA, r.id, seed=1)
    member = UserId("t2m1")
    mine = w.rr.my_tasks(member, w.s.id)
    assert len(mine) == 1 and mine[0].submission_title != "Project 3"
    teammate = UserId("t2m2")
    assert [t.task.id for t in w.rr.my_tasks(teammate, w.s.id)] != [t.task.id for t in mine]


def test_the_round_page_says_who_reviews_and_how_many(w: GroupsWorld):
    view = w.rr.round_view(TINA, w.alone(per_member=2).id)
    assert view.reviewers_label == "Each member reviews 2 works of other groups, alone"
    assert view.strategy_label == "Spread across groups, no swaps"
    together = w.rr.create_round(TINA, w.project.id, per_submission=3, strategy_key="random")
    assert together.group_reviews == GroupReviews.TOGETHER.value  # as before, unless asked
    label = w.rr.round_view(TINA, together.id).reviewers_label
    assert label == "Each group writes one shared review; 3 reviews per submission"
    essays = w.rr.create_round(TINA, w.call.id, per_submission=2, strategy_key="random")
    assert w.rr.round_view(TINA, essays.id).reviewers_label == "2 reviews per submission"


def test_together_works_as_before_with_groups_reviewing_groups(w: GroupsWorld):
    r = w.rr.create_round(
        TINA, w.project.id, per_submission=1, strategy_key="random", group_reviews="together"
    )
    w.rr.allocate(TINA, r.id, seed=2)
    assert all(isinstance(t.reviewer, GroupParty) for t in w.tasks(r.id))
    assert len(w.tasks(r.id)) == 5


def test_the_allocation_rule_must_fit_who_reviews(w: GroupsWorld):
    with pytest.raises(InvalidRound, match="Spread across groups"):
        w.alone(strategy_key="random")
    with pytest.raises(InvalidRound, match="each member of a group reviews alone"):
        w.rr.create_round(
            TINA, w.project.id, per_submission=1, strategy_key="across_groups",
            group_reviews="together",
        )  # fmt: skip
    with pytest.raises(InvalidRound, match="each member of a group reviews alone"):
        w.rr.create_round(TINA, w.call.id, per_submission=1, strategy_key="across_groups")
    by_hand = w.alone(strategy_key="manual")
    assert by_hand.group_reviews == "alone"
    with pytest.raises(InvalidRound, match="between 1 and 20 works"):
        w.alone(per_member=0)
    with pytest.raises(InvalidRound, match="who reviews"):
        w.rr.create_round(
            TINA, w.project.id, per_submission=1, strategy_key="random", group_reviews="pairs"
        )


def test_in_a_call_for_people_members_review_people_whatever_the_form_says(w: GroupsWorld):
    r = w.rr.create_round(
        TINA, w.call.id, per_submission=1, strategy_key="random", group_reviews="alone"
    )
    assert r.group_reviews == GroupReviews.TOGETHER.value and r.per_member == 0


def test_members_short_of_works_are_counted(w: GroupsWorld):
    r = w.alone(per_member=5)  # there are only four other groups' works
    report = w.rr.allocate(TINA, r.id, seed=0)
    assert report.short_members == 15 and report.created == 60


def test_a_member_without_the_reviewer_role_is_not_given_reviews(w: GroupsWorld):
    w.t.change_roles(TINA, w.s.id, UserId("t0m1"), ["author"])
    r = w.alone()
    w.rr.allocate(TINA, r.id, seed=3)
    assert UserParty("t0m1") not in {t.reviewer for t in w.tasks(r.id)}
    assert len(w.tasks(r.id)) == 14


def test_a_reviewer_added_by_hand_stays_and_counts(w: GroupsWorld):
    r = w.alone()
    project1 = w.works[w.team[UserId("t0m0")]]
    w.rr.add_task(TINA, r.id, project1.id, UserParty(TINA))  # the organizer reviews one too
    w.rr.allocate(TINA, r.id, seed=4)
    tasks = w.tasks(r.id)
    assert UserParty(TINA) in {t.reviewer for t in tasks} and len(tasks) == 16


def test_who_reviews_cannot_change_once_reviews_are_written(w: GroupsWorld):
    r = w.alone()
    w.rr.allocate(TINA, r.id, seed=1)
    w.start_review(w.tasks(r.id)[0])
    with pytest.raises(InvalidRound, match="Reviews have been written"):
        w.rr.update_round(
            TINA, r.id, per_submission=1, strategy_key="random", anonymity_key="reviewers_hidden",
            opens_at=None, closes_at=None, group_reviews="together",
        )  # fmt: skip
    same = w.rr.update_round(
        TINA, r.id, per_submission=1, strategy_key="across_groups",
        anonymity_key="reviewers_hidden", opens_at=None, closes_at=None,
        group_reviews="alone", per_member=1,
    )  # fmt: skip
    assert same.group_reviews == "alone"
