"""The two ways to start on the home page, and Organize a review (ADR 0034) through the web
layer: one page, one submit, and the link to send to the authors."""

import re

from fastapi.testclient import TestClient

from tests.integration.test_quick_review_web import confirm_email
from tests.integration.test_tenancy_web import post, signup
from tests.integration.web_fakes import Harness, csrf_token, make_harness

PAGE = "/organize"


def organizer(h: Harness | None = None) -> tuple[Harness, TestClient]:
    h = h or make_harness()
    client = h.new_client()
    signup(client, "olga@x.fi", "Olga Organizer", next_=PAGE)
    return h, client


def send(client: TestClient, **fields: str):
    data = {"title": "Essay one", "artifact_type": "text", "access": "public", **fields}
    return post(client, PAGE, data, page=PAGE)


# -- the home page ---------------------------------------------------------------------------


def test_the_home_page_offers_two_ways_to_start_each_with_a_drawing():
    page = make_harness().client.get("/").text
    choices = re.findall(r'<article class="card choice">.*?</article>', page, flags=re.S)
    assert len(choices) == 2
    one, several = choices
    assert 'href="/review/new"' in one and "Request a review" in one
    assert 'href="/organize"' in several and "Organize a review" in several
    for choice in choices:  # the drawing decorates; the words beside it carry the meaning
        assert re.search(r'<svg[^>]*aria-hidden="true"', choice)
        assert "<h2" in choice


def test_the_drawings_ask_no_other_site_for_anything():
    page = make_harness().client.get("/").text
    for svg in re.findall(r"<svg.*?</svg>", page, flags=re.S):
        assert "http" not in svg.replace("http://www.w3.org/2000/svg", "")


# -- the way in ------------------------------------------------------------------------------


def test_a_visitor_is_sent_to_sign_up_and_comes_back():
    client = make_harness().client
    r = client.get(PAGE)
    assert r.status_code == 303 and r.headers["location"] == "/signup?next=%2Forganize"
    _, client = organizer()
    assert client.get(PAGE).status_code == 200


def test_the_page_asks_for_the_call_and_who_may_submit():
    _, client = organizer()
    page = client.get(PAGE).text
    assert "Organize a review" in page
    for name in ("title", "description", "artifact_type", "closes_at", "access", "preset"):
        assert f'name="{name}"' in page, name
    assert 'value="text"' in page and 'value="pdf"' in page
    assert re.search(r'name="access" value="protected"[^>]*checked', page)


def test_the_words_are_asked_only_once():
    _, client = organizer()
    assert send(client).status_code == 200
    assert 'name="preset"' not in client.get(PAGE).text  # the organization has its words now


# -- one submit ------------------------------------------------------------------------------


def test_a_public_call_is_made_and_its_address_shown():
    h, client = organizer()
    r = send(client, description="Two pages at most.")
    assert r.status_code == 200, r.text
    assert "Essay one" in r.text
    address = re.search(r'value="(http://testserver/c/[^"]+)"', r.text)
    assert address, r.text
    call_id = address.group(1).rsplit("/", 1)[1]
    assert f'href="/calls/{call_id}"' in r.text and f'href="/calls/{call_id}/rounds"' in r.text
    # the address works for someone who is not signed in
    preview = h.new_client().get(f"/c/{call_id}")
    assert preview.status_code == 200 and "Two pages at most." in preview.text
    # and the organizer finds the review space under Spaces
    assert "Essay one" in client.get("/spaces").text


def test_a_protected_call_comes_with_its_link_shown_once():
    h, client = organizer()
    confirm_email(h, client, "olga@x.fi")
    r = send(client, access="protected")
    assert r.status_code == 200, r.text
    link = re.search(r'value="(http://testserver/s/[^"]+)"', r.text)
    assert link and "shown only once" in r.text
    opened = h.new_client().get(link.group(1).removeprefix("http://testserver"))
    assert opened.status_code == 200 and "Essay one" in opened.text


def test_the_school_words_are_used_when_chosen():
    _, client = organizer()
    r = send(client, preset="education")
    assert r.status_code == 200
    org = re.search(r'href="(/orgs/[^"]+)"', client.get("/spaces").text)
    assert org and "course" in client.get(org.group(1)).text.lower()


def test_a_problem_is_said_and_what_was_typed_is_kept():
    _, client = organizer()
    r = send(client, title="", description="Bring two copies.")
    assert r.status_code == 400
    assert 'role="alert"' in r.text and "title" in r.text
    assert "Bring two copies." in r.text
    assert re.search(r'name="access" value="public"[^>]*checked', r.text)
    assert "Essay one" not in client.get("/spaces").text  # nothing was made


def test_a_closing_time_that_is_not_a_time_is_refused():
    _, client = organizer()
    r = send(client, closes_at="next week")
    assert r.status_code == 400 and 'role="alert"' in r.text


def test_the_form_needs_its_token_and_a_person():
    _, client = organizer()
    r = client.post(PAGE, data={"title": "Essay one", "artifact_type": "text"})
    assert r.status_code == 403
    visitor = make_harness().client
    token = csrf_token(visitor, "/login")
    r = visitor.post(PAGE, data={"csrf": token, "title": "Essay one", "artifact_type": "text"})
    assert r.status_code == 303 and r.headers["location"].startswith("/login")
