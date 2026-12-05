"""Members review other groups' work alone, through the web layer (ADR 0040): the round
form asks who reviews in a group call, allocation shares the works out, and each member
finds their own reviews."""

from __future__ import annotations

import re

from tests.integration.test_calls_web import create_call
from tests.integration.test_pdf_pins_web import find
from tests.integration.test_tenancy_web import Course, post


def make_group(c: Course, name: str, people: list[str]) -> None:
    """The organizer makes a group of these people (their display names)."""
    post(c.teacher, f"{c.space}/groups", {"name": name}, page=c.space)
    page = c.teacher.get(c.space).text
    group = re.findall(r"/groups/([^/]+)/rename", page)[-1]
    for person in people:
        option = re.search(rf'<option value="([^"]+)">{re.escape(person)}</option>', page)
        assert option, person
        r = post(c.teacher, f"{c.space}/groups/{group}/members", {"user_id": option.group(1)},
                 page=c.space)  # fmt: skip
        assert r.status_code == 303
        page = c.teacher.get(c.space).text


class Project:
    """Tina's course with four groups of two; each group hands in its project."""

    def __init__(self) -> None:
        self.c = Course()
        self.tina = self.c.teacher
        self.members = {}
        for g in range(4):
            names = [f"Member {g}.{i}" for i in range(2)]
            self.members[g] = [self.c.join_student(f"g{g}m{i}@x.fi", names[i]) for i in range(2)]
            make_group(self.c, f"Team {g + 1}", names)
        self.call = create_call(self.c, "Project", "text", group_work="on")
        for g, people in self.members.items():
            r = post(people[0], f"{self.call}/submissions",
                     {"title": f"Project {g + 1}", "text": "ours"}, page="/spaces")  # fmt: skip
            assert r.status_code == 303, r.text
        self.rounds = f"{self.call}/rounds"

    def new_round(self, **fields: str):
        data = {"per_submission": "1", "anonymity": "reviewers_hidden", "release": "each",
                **fields}  # fmt: skip
        return post(self.tina, self.rounds, data, page=self.rounds)


def test_the_round_form_asks_who_reviews_in_a_group_call_only():
    p = Project()
    form = " ".join(p.tina.get(p.rounds).text.split())
    assert "Who reviews other groups' work" in form
    assert (
        '<input type="radio" name="group_reviews" value="alone" checked> Each member alone' in form
    )
    assert "Each group together, one shared review" in form
    assert 'name="per_member" min="1" max="20" value="2"' in form
    assert 'value="across_groups" data-fits="alone" selected>Spread across groups, no swaps' in form
    assert "js/round-form.js" in form
    essays = create_call(p.c, "Essay", "text")
    plain = " ".join(p.tina.get(f"{essays}/rounds").text.split())
    assert "Who reviews other groups' work" not in plain and "across_groups" not in plain


def test_each_member_gets_their_own_works_of_other_groups():
    p = Project()
    r = p.new_round(group_reviews="alone", per_member="1", strategy="across_groups")
    assert r.status_code == 303
    page = " ".join(p.tina.get(p.rounds).text.split())
    assert "Each member reviews 1 work of other groups, alone." in page
    assert "Spread across groups, no swaps allocation." in page
    round_id = find(r"/rounds/(\w+)/allocate", page)
    done = post(p.tina, f"/rounds/{round_id}/allocate", {}, page=p.rounds)
    assert "Allocated 8 reviews." in done.text
    for g, people in p.members.items():
        for person in people:
            mine = person.get(f"{p.c.space}/reviews").text
            titles = re.findall(r"Project \d", mine)
            assert len(titles) == 1 and titles[0] != f"Project {g + 1}"


def test_the_form_refuses_a_rule_that_does_not_fit_who_reviews():
    p = Project()
    r = p.new_round(group_reviews="alone", per_member="1", strategy="random")
    assert r.status_code == 400
    assert "When each member reviews alone, choose" in r.text
    assert "Spread across groups, no swaps" in r.text
    r = p.new_round(group_reviews="together", strategy="across_groups")
    assert r.status_code == 400 and "each member of a group reviews alone" in r.text
    r = p.new_round(group_reviews="together", strategy="random")
    assert r.status_code == 303
    page = " ".join(p.tina.get(p.rounds).text.split())
    assert "Each group writes one shared review; 1 review per submission." in page


def test_members_short_of_works_are_told_to_the_organizer():
    p = Project()
    p.new_round(group_reviews="alone", per_member="4", strategy="across_groups")
    page = p.tina.get(p.rounds).text
    round_id = find(r"/rounds/(\w+)/allocate", page)
    done = post(p.tina, f"/rounds/{round_id}/allocate", {}, page=p.rounds)
    assert "Allocated 24 reviews." in done.text
    assert "8 member(s) have fewer works than asked for" in done.text
