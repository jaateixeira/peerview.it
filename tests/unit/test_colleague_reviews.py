"""Members of a group review their colleagues (ADR 0041): one review per pair, answering the
round's colleague questions; a member reads what colleagues wrote about them, under
"Colleague A" unless the round names them, all at once after the due time; organizers see
each member's scores."""

from datetime import timedelta

import pytest

from peerview.application.allocation import StrategyRegistry
from peerview.application.artifacts import Upload
from peerview.application.reviews import InvalidReview
from peerview.application.rounds import RoundsService
from peerview.application.rubrics import RubricInUse
from peerview.application.tenancy import NotFound
from peerview.domain.identity import Email, User, UserId
from peerview.domain.party import GroupParty, UserParty
from peerview.domain.rounds import InvalidRound
from peerview.domain.rubrics import RubricId
from peerview.plugins.allocation import AcrossGroupsStrategy, ManualStrategy, RandomStrategy
from tests.unit.test_calls_service import PAT, SAM, SUE, TINA
from tests.unit.test_feedback_service import FeedbackWorld

ADA, BEN = UserId("ada"), UserId("ben")
DAY = timedelta(days=1)


class ColleagueWorld(FeedbackWorld):
    """Sam, Sue and Pat are Group 1; Ada and Ben are Group 2. Each group hands in a project."""

    def __init__(self, **kw) -> None:
        super().__init__(**kw)
        self.rr = RoundsService(
            self.rr._repo, self.review_repo, self.c._repo, self.t, self.t._repo, self.users,
            StrategyRegistry([RandomStrategy(), AcrossGroupsStrategy(), ManualStrategy()]),
            self.rr._new_id, self.clock, rubrics=self.rub,
        )  # fmt: skip
        for uid in (ADA, BEN):
            self.users.add_user(
                User(uid, uid.title(), Email(f"{uid}@x.fi"), True, frozenset(), False), None
            )
            _, token = self.t.create_invite(TINA, self.s.id, roles=["author", "reviewer"])
            self.t.accept_invite(uid, token)
        self.project = self.c.create_call(
            TINA, self.s.id, title="Project", artifact_type="text", group_work=True, published=True
        )
        self.g1 = self.t.create_group(TINA, self.s.id, "Group 1")
        self.g2 = self.t.create_group(TINA, self.s.id, "Group 2")
        for group, people in ((self.g1, (SAM, SUE, PAT)), (self.g2, (ADA, BEN))):
            for uid in people:
                self.t.add_to_group(TINA, self.s.id, group.id, uid)
        self.p1 = self.c.submit(SAM, self.project.id, title="Project 1",
                                upload=Upload(text="ours"), group_id=self.g1.id)  # fmt: skip
        self.p2 = self.c.submit(ADA, self.project.id, title="Project 2",
                                upload=Upload(text="theirs"), group_id=self.g2.id)  # fmt: skip
        self.rub.attach(TINA, self.project.id, self.score.rubric_id)  # the work's questions
        self.rub._rounds = self.rr._repo  # a rubric a round asks cannot be deleted

    def colleague_round(self, **kw):
        kw.setdefault("strategy_key", "across_groups")
        kw.setdefault("group_reviews", "alone")
        kw.setdefault("per_member", 1)
        kw.setdefault("closes_at", self.clock.now + 7 * DAY)
        return self.rr.create_round(TINA, self.project.id, per_submission=1, colleagues=True, **kw)

    def colleague_tasks(self, round_id):
        return [t for t in self.rr._repo.tasks_of_round(round_id) if t.subject is not None]

    def task_about(self, round_id, reviewer, subject):
        (task,) = [
            t
            for t in self.colleague_tasks(round_id)
            if t.reviewer == UserParty(reviewer) and t.subject == subject
        ]
        return task

    def questions(self, round_):
        rubric = RubricId(str(round_.colleague_rubric_id))
        return {c.title: str(c.id) for c in self.rub._repo.criteria_of(rubric)}

    def rate(self, round_, reviewer, subject, levels=("3", "3", "3"), comment="Good work"):
        q = self.questions(round_)
        answers = dict(zip(("Contribution", "Communication", "Reliability"), levels, strict=True))
        answers = {q[title]: value for title, value in answers.items()}
        answers[q["Comment"]] = comment
        task = self.task_about(round_.id, reviewer, subject)
        return self.rv.save(reviewer, task.id, answers, 0, submit=True)


@pytest.fixture
def w() -> ColleagueWorld:
    return ColleagueWorld()


# --- setting a round up ------------------------------------------------------------------------


def test_the_ready_made_questions_are_made_once_per_space_and_reused(w: ColleagueWorld):
    first = w.colleague_round()
    rubric = w.rub._repo.get_rubric(RubricId(str(first.colleague_rubric_id)))
    assert rubric is not None and rubric.name == "Colleague review"
    assert list(w.questions(first)) == ["Contribution", "Communication", "Reliability", "Comment"]
    second = w.colleague_round()
    assert second.colleague_rubric_id == first.colleague_rubric_id
    assert not first.colleagues_named  # hidden unless the organizer names them


def test_the_organizer_may_choose_other_questions_of_this_space(w: ColleagueWorld):
    own = w.rub.create_rubric(TINA, w.s.id, "Our own")
    chosen = w.colleague_round(colleague_rubric=own.id, colleagues_named=True)
    assert chosen.colleague_rubric_id == own.id and chosen.colleagues_named
    with pytest.raises(InvalidRound, match="questions about each colleague"):
        w.colleague_round(colleague_rubric="no-such-rubric")


def test_colleague_reviews_are_for_group_work_only(w: ColleagueWorld):
    with pytest.raises(InvalidRound, match="groups hand in work"):
        w.rr.create_round(TINA, w.call.id, per_submission=1, strategy_key="random",
                          colleagues=True)  # fmt: skip


def test_a_round_of_colleague_reviews_only(w: ColleagueWorld):
    r = w.colleague_round(per_member=0)
    report = w.rr.allocate(TINA, r.id, seed=1)
    assert report.created == 0 and report.colleague_tasks == 8  # 3 x 2 in Group 1, 2 x 1
    with pytest.raises(InvalidRound, match="between 1 and 20 works"):
        w.rr.create_round(TINA, w.project.id, per_submission=1, strategy_key="across_groups",
                          group_reviews="alone", per_member=0)  # fmt: skip


# --- who reviews whom --------------------------------------------------------------------------


def test_each_member_reviews_each_colleague_once_and_works_as_asked(w: ColleagueWorld):
    r = w.colleague_round()
    report = w.rr.allocate(TINA, r.id, seed=2)
    assert report.created == 5 and report.colleague_tasks == 8
    pairs = {(t.reviewer, t.subject, t.submission_id) for t in w.colleague_tasks(r.id)}
    assert (UserParty(SAM), SUE, w.p1.id) in pairs and (UserParty(SUE), SAM, w.p1.id) in pairs
    assert (UserParty(ADA), BEN, w.p2.id) in pairs
    assert not any(t.reviewer == UserParty(str(t.subject)) for t in w.colleague_tasks(r.id))
    assert all(isinstance(t.reviewer, UserParty) for t in w.colleague_tasks(r.id))
    w.rr.allocate(TINA, r.id, seed=3)  # allocating again replaces, never doubles
    assert len(w.colleague_tasks(r.id)) == 8


def test_a_member_who_does_not_review_is_still_reviewed(w: ColleagueWorld):
    w.t.change_roles(TINA, w.s.id, PAT, ["author"])
    r = w.colleague_round(per_member=0)
    w.rr.allocate(TINA, r.id, seed=1)
    tasks = w.colleague_tasks(r.id)
    assert UserParty(PAT) not in {t.reviewer for t in tasks}
    assert sum(1 for t in tasks if t.subject == PAT) == 2


def test_with_reviewers_paired_by_hand_allocation_still_makes_the_colleague_reviews(
    w: ColleagueWorld,
):
    r = w.colleague_round(strategy_key="manual", per_member=0)
    w.rr.add_task(TINA, r.id, w.p2.id, UserParty(SAM))
    report = w.rr.allocate(TINA, r.id, seed=1)
    assert report.colleague_tasks == 8
    assert len(w.rr._repo.tasks_of_round(r.id)) == 9  # the one paired by hand stays


def test_each_member_finds_their_colleague_reviews_named(w: ColleagueWorld):
    r = w.colleague_round(per_member=0)
    w.rr.allocate(TINA, r.id, seed=1)
    mine = w.rr.my_tasks(SAM, w.s.id)
    assert sorted(t.about for t in mine) == ["Pat", "Sue"]
    assert {t.submission_title for t in mine} == {"Project 1"}
    view = w.rr.round_view(TINA, r.id)
    assert {(v.reviewer_label, v.about) for v in view.tasks if v.about} >= {("Sam", "Sue")}
    assert "colleague" in view.reviewers_label


# --- the review form ---------------------------------------------------------------------------


def test_a_colleague_review_shows_the_colleague_and_the_questions_not_the_work(
    w: ColleagueWorld,
):
    r = w.colleague_round(per_member=0)
    w.rr.allocate(TINA, r.id, seed=1)
    task = w.task_about(r.id, SAM, SUE)
    page = w.rv.workspace(SAM, task.id)
    assert page.about == "Sue" and page.artifact_html == "" and not page.annotatable
    assert [q.criterion.title for q in page.questions] == [
        "Contribution", "Communication", "Reliability", "Comment",
    ]  # fmt: skip
    assert page.rubric_name == "Colleague review"
    with pytest.raises(InvalidReview, match="about a colleague"):
        w.rv.add_annotation(SAM, task.id, {}, "A comment on the work")
    with pytest.raises(NotFound):
        w.rv.workspace(SUE, task.id)  # Sue never opens what Sam writes about her


def test_a_colleague_review_needs_its_required_answers(w: ColleagueWorld):
    r = w.colleague_round(per_member=0)
    w.rr.allocate(TINA, r.id, seed=1)
    task = w.task_about(r.id, SAM, SUE)
    with pytest.raises(InvalidReview, match="Contribution"):
        w.rv.save(SAM, task.id, {}, 0, submit=True)
    w.rate(r, SAM, SUE, comment="")  # the comment may be left out


# --- what members read -------------------------------------------------------------------------


def handed_in_all(w: ColleagueWorld, r):
    w.rr.allocate(TINA, r.id, seed=1)
    w.rate(r, SUE, SAM, ("4", "4", "4"), "Sam carried the testing.")
    w.rate(r, PAT, SAM, ("2", "3", "2"), "Sam was late twice.")
    w.rate(r, SAM, SUE, ("3", "3", "3"))
    w.rate(r, ADA, BEN, ("4", "3", "4"), "Ben did the design.")


def test_members_read_what_colleagues_wrote_all_at_once_after_the_due_time(w: ColleagueWorld):
    r = w.colleague_round(per_member=0)
    handed_in_all(w, r)
    (before,) = w.fb.colleagues(SAM, w.p1.id)
    assert not before.shown and before.reviews == []
    assert (before.handed_in, before.expected) == (2, 2)
    w.clock.now += 8 * DAY
    (after,) = w.fb.colleagues(SAM, w.p1.id)
    assert after.shown and not after.pair
    assert [rv.label for rv in after.reviews] == ["Colleague A", "Colleague B"]
    said = {a.text for rv in after.reviews for a in rv.answers}
    assert {"Sam carried the testing.", "Sam was late twice."} <= said
    assert not any("Sue" in rv.label or "Pat" in rv.label for rv in after.reviews)


def test_a_member_reads_only_what_was_written_about_them(w: ColleagueWorld):
    r = w.colleague_round(per_member=0)
    handed_in_all(w, r)
    w.clock.now += 8 * DAY
    (sue,) = w.fb.colleagues(SUE, w.p1.id)
    assert len(sue.reviews) == 1
    assert "Sam carried the testing." not in {a.text for rv in sue.reviews for a in rv.answers}
    # a round of colleague reviews only has no reviews of the work to show
    assert w.fb.feedback(SAM, w.p1.id).rounds == []


def test_the_round_can_name_colleagues_and_a_pair_cannot_hide(w: ColleagueWorld):
    r = w.colleague_round(per_member=0, colleagues_named=True)
    handed_in_all(w, r)
    w.clock.now += 8 * DAY
    (sam,) = w.fb.colleagues(SAM, w.p1.id)
    assert sorted(rv.label for rv in sam.reviews) == ["Pat", "Sue"]
    hidden = w.colleague_round(per_member=0)
    w.rr.allocate(TINA, hidden.id, seed=1)
    w.rate(hidden, ADA, BEN)
    w.clock.now += 8 * DAY
    named, ben = w.fb.colleagues(BEN, w.p2.id)
    assert ben.pair and ben.reviews[0].label == "Colleague A"  # the page says who it must be
    assert named.reviews[0].label == "Ada"


def test_an_organizer_can_show_them_early_all_at_once(w: ColleagueWorld):
    r = w.colleague_round(per_member=0)
    handed_in_all(w, r)
    w.fb.release(TINA, r.id)
    (shown,) = w.fb.colleagues(SAM, w.p1.id)
    assert shown.shown and len(shown.reviews) == 2


def test_someone_with_no_colleague_reviews_sees_none(w: ColleagueWorld):
    w.colleague_round(per_member=0)
    assert w.fb.colleagues(SAM, w.p1.id) == []  # not allocated yet
    with pytest.raises(NotFound):
        w.fb.colleagues(ADA, w.p1.id)  # not her group's work


# --- what organizers see -----------------------------------------------------------------------


def test_organizers_see_each_members_scores_and_who_said_what(w: ColleagueWorld):
    r = w.colleague_round(per_member=0)
    handed_in_all(w, r)
    scores = w.fb.colleague_scores(TINA, r.id)
    assert scores.questions == ["Contribution", "Communication", "Reliability"]
    group1 = next(g for g in scores.groups if g.name == "Group 1")
    sam = next(m for m in group1.members if m.name == "Sam")
    assert sam.scores.reviews == 2 and sam.expected == 2
    assert [q.average for q in sam.scores.questions] == [3.0, 3.5, 3.0]
    assert sam.scores.lowest is not None and sam.scores.highest is not None
    assert sam.scores.lowest < sam.scores.highest
    assert ("Sue", "Sam carried the testing.") in sam.comments
    pat = next(m for m in group1.members if m.name == "Pat")
    assert pat.scores.reviews == 0 and pat.expected == 2 and pat.scores.overall is None
    with pytest.raises(NotFound):
        w.fb.colleague_scores(SAM, r.id)


# --- changes ------------------------------------------------------------------------------------


def test_colleague_reviews_cannot_be_turned_off_once_written(w: ColleagueWorld):
    r = w.colleague_round(per_member=0)
    handed_in_all(w, r)
    with pytest.raises(InvalidRound, match="Reviews have been written"):
        w.rr.update_round(
            TINA, r.id, per_submission=1, strategy_key="across_groups",
            anonymity_key="reviewers_hidden", opens_at=None, closes_at=r.closes_at,
            group_reviews="alone", per_member=1, colleagues=False,
        )  # fmt: skip


def test_questions_a_round_uses_cannot_be_deleted(w: ColleagueWorld):
    r = w.colleague_round()
    with pytest.raises(RubricInUse):
        w.rub.delete_rubric(TINA, RubricId(str(r.colleague_rubric_id)))


def test_reviews_of_the_work_are_released_without_waiting_for_colleagues(w: ColleagueWorld):
    r = w.colleague_round(release_key="each")
    w.rr.allocate(TINA, r.id, seed=1)
    work_task = next(
        t for t in w.rr._repo.tasks_of_round(r.id)
        if t.subject is None and t.submission_id == w.p1.id
    )  # fmt: skip
    reviewer = work_task.reviewer
    assert isinstance(reviewer, UserParty)
    w.rv.save(UserId(reviewer.user_id), work_task.id, w.answers(), 0, submit=True)
    shown = w.fb.feedback(SAM, w.p1.id).rounds[0]
    # Ada and Ben both review Project 1; one review in is enough to read it, by this rule,
    # whatever the colleague reviews are doing
    assert shown.released and shown.expected == 2 and len(shown.reviews) == 1
    assert not isinstance(reviewer, GroupParty)
