"""Organize a review in one step (ADR 0034): a review space and a call for authors, with its
link, ready to send."""

from datetime import timedelta
from itertools import count

import pytest

from peerview.adapters.persistence.memory_rubrics import InMemoryRubricRepository
from peerview.application.criteria import CriterionRegistry
from peerview.application.organize import InvalidPlan, OrganizeService, ReviewPlan
from peerview.application.rubrics import RubricsService
from peerview.domain.calls import CallAccess
from peerview.domain.identity import Email, User, UserId
from peerview.domain.policy import Action, VerificationPolicy
from peerview.domain.rubrics import DEFAULT_VOTE, VoteScale
from peerview.domain.tenancy import OrgRole, Role
from peerview.plugins.criteria import TextCriterion, VoteCriterion
from tests.unit.test_invitations_service import InviteWorld

QUINN = UserId("quinn")  # signed up a minute ago: no organization yet


class OrganizeWorld(InviteWorld):
    def __init__(self, *args, quinn_verified=True, **kw):
        super().__init__(*args, **kw)
        quinn = User(QUINN, "Quinn", Email("quinn@x.fi"), quinn_verified, frozenset(), False)
        self.users.add_user(quinn, None)
        ids = count(1)
        self.rub = RubricsService(
            InMemoryRubricRepository(),
            self.c._repo,
            self.t,
            CriterionRegistry([TextCriterion(), VoteCriterion()]),
            lambda: f"rb{next(ids)}",
        )
        self.o = OrganizeService(self.t, self.c, self.users, self.clock, self.rub)

    def plan(self, **kw) -> ReviewPlan:
        return ReviewPlan(**{"title": "Essay one", "artifact_type": "text", **kw})


class NoShares:
    """An organizer who has used up the plan's sharing limit."""

    def file_allowance(self, user_id: UserId) -> int:
        return 0

    def may_create_share(self, user_id: UserId, shares_so_far: int) -> bool:
        return False

    def may_request_free_ai_review(self, user_id: UserId, free_today: int) -> bool:
        return True


@pytest.fixture
def w() -> OrganizeWorld:
    return OrganizeWorld()


def test_one_step_makes_the_space_and_an_open_call_with_its_link(w: OrganizeWorld):
    done = w.o.organize(QUINN, w.plan(description="Two pages at most."))
    [(org, role)] = w.t.my_organizations(QUINN)
    assert role is OrgRole.OWNER and org.preset_key == "general" and "Quinn" in org.name
    view = w.t.space_view(QUINN, done.space_id)
    assert view.space.name == "Essay one" and Role.ORGANIZER in view.roles
    call = w.c.call_view(QUINN, done.call_id).call
    assert (call.title, call.artifact_type, call.description) == (
        "Essay one",
        "text",
        "Two pages at most.",
    )
    assert call.published and call.accepting(w.clock.now)
    assert call.access is CallAccess.PROTECTED and done.access is CallAccess.PROTECTED
    # a protected call comes with its first link, which really opens the call
    assert done.token and done.link_problem is None
    preview = w.c.preview_share(done.token)
    assert preview is not None and preview.title == "Essay one"


def test_a_public_call_needs_no_link(w: OrganizeWorld):
    done = w.o.organize(QUINN, w.plan(access=CallAccess.PUBLIC))
    assert done.access is CallAccess.PUBLIC and done.token is None and done.link_problem is None
    assert w.c.public_preview(done.call_id) is not None  # its plain address works


def test_the_first_organization_takes_the_chosen_words(w: OrganizeWorld):
    w.o.organize(QUINN, w.plan(preset_key="education"))
    [(org, _)] = w.t.my_organizations(QUINN)
    assert org.preset_key == "education"


def test_an_organization_the_person_owns_is_used_again(w: OrganizeWorld):
    first = w.o.organize(QUINN, w.plan())
    second = w.o.organize(QUINN, w.plan(title="Essay two", preset_key="education"))
    [(org, _)] = w.t.my_organizations(QUINN)
    assert org.preset_key == "general"  # the words were chosen once, with the organization
    assert first.space_id != second.space_id
    assert not w.o.needs_words(QUINN)


def test_someone_new_is_asked_which_words_to_use(w: OrganizeWorld):
    assert w.o.needs_words(QUINN)


def test_the_closing_time_is_kept(w: OrganizeWorld):
    closes = w.clock.now + timedelta(days=7)
    done = w.o.organize(QUINN, w.plan(closes_at=closes))
    assert w.c.call_view(QUINN, done.call_id).call.closes_at == closes


def test_where_links_need_a_confirmed_email_the_call_is_made_and_the_link_waits():
    w = OrganizeWorld(quinn_verified=False)
    w.c._policy = VerificationPolicy(frozenset({Action.INVITE}))  # the operator's choice
    done = w.o.organize(QUINN, w.plan())
    assert w.c.call_view(QUINN, done.call_id).call.access is CallAccess.PROTECTED
    assert done.token is None
    assert done.link_problem and "Confirm your email" in done.link_problem


def test_at_the_sharing_limit_the_call_is_made_and_the_link_waits(w: OrganizeWorld):
    w.c._entitlements = NoShares()
    done = w.o.organize(QUINN, w.plan())
    assert done.token is None
    assert done.link_problem and "sharing limit" in done.link_problem


@pytest.mark.parametrize(
    ("change", "says"),
    [
        ({"title": "   "}, "title"),
        ({"title": "x" * 201}, "title"),
        ({"description": "x" * 5001}, "description"),
        ({"artifact_type": "hologram"}, "kind of work"),
        ({"preset_key": "guild"}, "words"),
    ],
)
def test_a_refusal_says_why_and_leaves_nothing_behind(w: OrganizeWorld, change, says):
    with pytest.raises(InvalidPlan, match=says):
        w.o.organize(QUINN, w.plan(**change))
    assert w.t.my_organizations(QUINN) == []


def test_a_closing_time_in_the_past_is_refused(w: OrganizeWorld):
    with pytest.raises(InvalidPlan, match="passed"):
        w.o.organize(QUINN, w.plan(closes_at=w.clock.now - timedelta(minutes=1)))
    assert w.t.my_organizations(QUINN) == []


def test_a_stranger_is_refused(w: OrganizeWorld):
    with pytest.raises(InvalidPlan, match="Log in"):
        w.o.organize(UserId("nobody"), w.plan())


# --- a statement and a vote (ADR 0036) ---------------------------------------------------------


def test_a_call_can_ask_every_reviewer_for_a_statement_and_a_vote(w: OrganizeWorld):
    done = w.o.organize(QUINN, w.plan(vote=DEFAULT_VOTE))
    call = w.c.call_view(QUINN, done.call_id).call
    assert call.rubric_id is not None
    view = w.rub.rubric_view(QUINN, call.rubric_id)
    assert view.rubric.name == "Statement and vote"
    assert [c.criterion.title for c in view.criteria] == ["Statement", "Vote"]
    assert view.criteria[1].summary == "\u22122 to +2"
    plain = w.o.organize(QUINN, w.plan(title="Essay two"))
    assert w.c.call_view(QUINN, plain.call_id).call.rubric_id is None


def test_a_vote_range_that_cannot_work_stops_the_plan_before_anything_is_made(w: OrganizeWorld):
    with pytest.raises(InvalidPlan, match="vote"):
        w.o.organize(QUINN, w.plan(vote=VoteScale("5", "1")))
    assert w.t.my_organizations(QUINN) == []
