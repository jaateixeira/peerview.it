"""A statement and a vote at the end of a review, through the web layer (ADR 0036)."""

import re

from tests.integration import test_organize_web as organize_web
from tests.integration.test_quick_review_web import NEW, make_harness, organizer, send
from tests.integration.test_tenancy_web import post, signup
from tests.integration.web_fakes import csrf_token

VOTE = {"vote": "on", "vote_low": "-2", "vote_high": "2",
        "vote_low_label": "Needs major work", "vote_high_label": "Ready as it is"}  # fmt: skip


def invitation(h, address: str) -> str:
    body = next(b for to, _, b in reversed(h.outbox.sent) if to == address and "/i/" in b)
    return re.search(r"(/i/[\w-]+)", body).group(1)  # type: ignore[union-attr]


def reviewer_at_work(h, address: str, name: str):
    """A reviewer who followed the invitation and started without an account (ADR 0020);
    returns (client, the address of the review page)."""
    client = h.new_client()
    link = invitation(h, address)
    started = post(client, f"{link}/guest", {"name": name}, page=link)
    assert started.status_code == 303, started.text
    task = re.search(r'href="(/tasks/\w+)"', client.get(started.headers["location"]).text)
    assert task, "the reviewer has no task"
    return client, task.group(1)


def test_the_request_page_offers_a_statement_and_a_vote_with_the_usual_range():
    _, client = organizer()
    page = client.get(NEW).text
    assert 'name="vote"' in page and "data-vote-for-code" in page
    assert 'name="vote" data-vote-for-code checked' not in page
    assert 'name="vote_low" value="-2"' in page and 'name="vote_high" value="2"' in page
    assert 'value="Needs major work"' in page and 'value="Ready as it is"' in page


def test_reviewers_end_with_a_statement_and_a_vote_and_the_author_sees_the_summary():
    h, client = organizer()
    r = send(client, {"emails": "ana@x.fi, bo@x.fi", "send_emails": "on", **VOTE})
    assert r.status_code == 200, r.text
    for address, name, vote in (("ana@x.fi", "Ana", "2"), ("bo@x.fi", "Bo", "-1")):
        reviewer, task = reviewer_at_work(h, address, name)
        page = reviewer.get(task).text
        assert "Statement and vote" in page and page.count('type="radio"') == 5
        assert "−2 = Needs major work" in page and "+2 = Ready as it is" in page
        names = list(dict.fromkeys(re.findall(r'name="(criterion-\w+)"', page)))
        assert len(names) == 2
        statement, ballot = names
        bare = post(reviewer, task, {"intent": "submit", "version": "0", ballot: vote}, page=task)
        assert bare.status_code == 400 and "Statement" in bare.text  # a number needs a reason
        done = post(
            reviewer,
            task,
            {"intent": "submit", "version": "0", statement: f"{name} says: fine.", ballot: vote},
            page=task,
        )
        assert done.status_code == 303, done.text
        assert "total" not in reviewer.get(task).text  # reviewers see no summary
    spaces = client.get("/spaces").text
    space = re.search(r'href="(/spaces/\w+)"', spaces).group(1)  # type: ignore[union-attr]
    received = client.get(f"{space}/feedback").text
    work = re.search(r'href="(/submissions/\w+/feedback)"', received).group(1)  # type: ignore[union-attr]
    page = client.get(work).text
    # in the order of Reviewer A and Reviewer B, which is not the order they reviewed in
    assert re.search(r"(\+2, −1|−1, \+2) · total \+1 · average \+0\.5", page)
    assert "+2: Ready as it is (−2 to +2)" in page and "Ana says: fine." in page


def test_a_range_that_cannot_work_is_said_and_what_was_typed_is_kept():
    _, client = organizer()
    r = send(client, {"emails": "ana@x.fi", **VOTE, "vote_low": "3", "vote_high": "1"})
    assert r.status_code == 400 and "Check the vote" in r.text
    assert 'name="vote" data-vote-for-code checked' in r.text
    assert 'name="vote_low" value="3"' in r.text and "ana@x.fi" in r.text
    assert "/spaces/" not in client.get("/spaces").text  # nothing was made


def test_without_the_tick_the_range_is_ignored():
    h, client = organizer()
    fields = {k: v for k, v in VOTE.items() if k != "vote"}
    r = send(client, {"emails": "ana@x.fi", "send_emails": "on", **fields, "vote_low": "9"})
    assert r.status_code == 200
    reviewer, task = reviewer_at_work(h, "ana@x.fi", "Ana")
    assert "Statement and vote" not in reviewer.get(task).text


def test_a_visitors_choice_waits_while_they_sign_in():  # ADR 0024
    h = make_harness()
    visitor = h.new_client()
    r = visitor.post(
        "/review",
        data={"csrf": csrf_token(visitor, NEW), "title": "My essay", "text": "Read me.",
              "emails": "ana@x.fi", **VOTE, "vote_high": "3", "vote_high_label": "Ship it"},
        follow_redirects=False,
    )  # fmt: skip
    assert r.status_code == 303 and "/login?next=" in r.headers["location"]
    kept = re.search(r"%2Fprepared%2F([\w-]+)", r.headers["location"]).group(1)  # type: ignore[union-attr]
    signup(visitor, "vera@x.fi", "Vera Visitor", next_=f"/prepared/{kept}")
    page = visitor.get(f"/prepared/{kept}").text
    assert 'name="vote" data-vote-for-code checked' in page
    assert 'name="vote_high" value="3"' in page and 'value="Ship it"' in page


def test_organize_a_review_can_ask_for_a_statement_and_a_vote():
    _, client = organize_web.organizer()
    page = client.get("/organize").text
    assert 'name="vote"' in page and 'name="vote_low" value="-2"' in page
    r = organize_web.send(client, artifact_type="code", **VOTE)
    assert r.status_code == 200, r.text
    call = re.search(r'href="(/calls/\w+)"', r.text).group(1)  # type: ignore[union-attr]
    assert "Statement and vote" in client.get(call).text
    bad = organize_web.send(client, title="Second", **{**VOTE, "vote_high": "-5"})
    assert bad.status_code == 400 and "Check the vote" in bad.text
    assert 'name="vote" data-vote-for-code checked' in bad.text


def test_a_rubric_can_have_a_vote_among_its_questions():
    _, client = organize_web.organizer()
    r = organize_web.send(client, **VOTE)
    call = re.search(r'href="(/calls/\w+)"', r.text).group(1)  # type: ignore[union-attr]
    rubrics = re.search(r'href="(/spaces/\w+/rubrics)"', client.get(call).text).group(1)  # type: ignore[union-attr]
    rubric = re.search(r'href="(/rubrics/\w+)"', client.get(rubrics).text).group(1)  # type: ignore[union-attr]
    page = client.get(rubric).text
    assert 'value="vote"' in page
    assert 'name="cfg_low_label"' in page and 'value="Needs major work"' in page
