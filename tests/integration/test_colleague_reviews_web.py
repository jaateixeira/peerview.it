"""Colleague reviews through the web layer (ADR 0041): the round form in a group call, the
colleague's page for the reviewer, what a member reads, and the organizer's scores."""

from __future__ import annotations

import re

from tests.integration.test_members_review_groups_web import Project
from tests.integration.test_pdf_pins_web import find
from tests.integration.test_tenancy_web import post


def colleague_round(p: Project, **fields: str) -> str:
    data = {"group_reviews": "alone", "per_member": "0", "strategy": "across_groups",
            "colleagues": "on", "closes_on": "2099-01-01", **fields}  # fmt: skip
    assert p.new_round(**data).status_code == 303
    page = p.tina.get(p.rounds).text
    round_id = find(r"/rounds/(\w+)/allocate", page)
    done = post(p.tina, f"/rounds/{round_id}/allocate", {}, page=p.rounds)
    assert "Made 8 reviews of colleagues." in done.text, done.text  # 4 groups of 2: 2 each
    return round_id


def tasks_of(client, space: str) -> list[tuple[str, str]]:
    page = client.get(f"{space}/reviews").text
    return re.findall(r'href="(/tasks/\w+)">About ([^,<]+), your colleague', page)


def rate(client, task: str, levels=("3", "3", "3"), comment="Good work"):
    page = client.get(task).text
    names = re.findall(r'name="(criterion-\w+)"', page)
    criteria = list(dict.fromkeys(names))
    data = {name: value for name, value in zip(criteria[:3], levels, strict=True)}
    data[criteria[3]] = comment
    data["version"] = find(r'id="version" name="version" value="(\d+)"', page)
    data["intent"] = "submit"
    return post(client, task, data, page=task)


def test_the_form_offers_colleague_reviews_in_a_group_call():
    p = Project()
    form = " ".join(p.tina.get(p.rounds).text.split())
    assert "Each member also reviews each colleague in their group" in form
    assert '<option value="">Ready-made: contribution, communication, reliability</option>' in form
    assert "Members see which colleague wrote what" in form


def test_a_member_reviews_a_colleague_on_a_page_about_them():
    p = Project()
    colleague_round(p)
    member = p.members[0][0]
    ((task, about),) = tasks_of(member, p.c.space)
    assert about == "Member 0.1"
    page = " ".join(member.get(task).text.split())
    assert "<h1>About Member 0.1</h1>" in page and "Your colleague in Project 1." in page
    assert "The work" not in page and "Comments on the work" not in page
    assert "Contribution" in page and "Reliability" in page and "(optional)" in page
    assert 'reads it as "Colleague A"' in page
    assert rate(member, task).status_code == 303
    assert "submitted" in member.get(f"{p.c.space}/reviews").text


def test_a_member_reads_it_after_the_due_time_and_only_about_themselves():
    p = Project()
    round_id = colleague_round(p, closes_on="")  # no due time: shown when released
    first, second = p.members[0]
    ((task, _),) = tasks_of(first, p.c.space)
    rate(first, task, ("4", "4", "4"), "Did the hard part")
    work = find(r'href="(/submissions/\w+)/feedback"', second.get(f"{p.c.space}/feedback").text)
    waiting = " ".join(second.get(f"{work}/feedback").text.split())
    assert "What your colleagues wrote about you" in waiting
    assert "1 of 1 colleague have written about you." in waiting
    assert "when an organizer shows it" in waiting and "Did the hard part" not in waiting
    assert "1 from colleagues" not in second.get(f"{p.c.space}/feedback").text
    post(p.tina, f"/rounds/{round_id}/release", {}, page=p.rounds)
    shown = " ".join(second.get(f"{work}/feedback").text.split())
    assert "Colleague A" in shown and "Did the hard part" in shown
    assert "you know who wrote this" in shown  # a group of two
    assert "Member 0.0" not in shown.split("What your colleagues wrote about you")[1]
    assert "1 from colleagues" in second.get(f"{p.c.space}/feedback").text
    mine = " ".join(first.get(f"{work}/feedback").text.split())
    assert "Did the hard part" not in mine  # nobody else reads what was said about them
    organizer = p.tina.get(f"{work}/feedback").text
    assert "What your colleagues wrote about you" not in organizer


def test_the_organizer_sees_scores_per_member_with_names():
    p = Project()
    round_id = colleague_round(p)
    first = p.members[0][0]
    ((task, _),) = tasks_of(first, p.c.space)
    rate(first, task, ("4", "2", "3"), "Kept us going")
    page = " ".join(p.tina.get(p.rounds).text.split())
    assert f'href="/rounds/{round_id}/colleagues">Colleague reviews: scores per member' in page
    assert "Member 0.1 <small>(colleague; Project 1)</small>" in page
    scores = " ".join(p.tina.get(f"/rounds/{round_id}/colleagues").text.split())
    assert "<h1>Colleague reviews, round 1</h1>" in scores
    assert "<th>Contribution</th><th>Communication</th><th>Reliability</th>" in scores
    row = scores.split("<td>Member 0.1</td>")[1].split("</tr>")[0]
    assert "1 of 1" in row and "4.0 <small>of 4</small>" in row and "75%" in row
    assert "<strong>Member 0.0:</strong> Kept us going" in scores
    assert first.get(f"/rounds/{round_id}/colleagues").status_code == 404


def test_colleague_reviews_are_refused_where_they_do_not_fit():
    p = Project()
    r = p.new_round(group_reviews="alone", per_member="0", strategy="across_groups")
    assert r.status_code == 400 and "between 1 and 20 works" in r.text
    r = p.new_round(group_reviews="alone", per_member="1", strategy="across_groups",
                    colleagues="on", colleague_rubric="nope")  # fmt: skip
    assert r.status_code == 400 and "questions about each colleague" in r.text


def test_named_rounds_show_names_to_members():
    p = Project()
    round_id = colleague_round(p, colleagues_named="on")
    first, second = p.members[1]
    ((task, _),) = tasks_of(first, p.c.space)
    rate(first, task)
    post(p.tina, f"/rounds/{round_id}/release", {}, page=p.rounds)
    work = find(r'href="(/submissions/\w+)/feedback"', second.get(f"{p.c.space}/feedback").text)
    shown = " ".join(second.get(f"{work}/feedback").text.split())
    assert "<h4>Member 1.0</h4>" in shown and "Colleague A" not in shown
    assert "you know who wrote this" not in shown
