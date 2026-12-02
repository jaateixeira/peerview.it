"""Comments pinned to areas of PDF pages, through the web layer (ADR 0032): the review page
sends the page and the area, and Reviews received shows the work with numbered pins."""

import re

from tests.integration.test_calls_web import create_call
from tests.integration.test_tenancy_web import Course, csrf_token, post
from tests.unit.test_reading_text import pdf_with_text


def find(pattern: str, text: str) -> str:
    found = re.search(pattern, text)
    assert found, pattern
    return found.group(1)


class PdfReview:
    """Sam's two-page paper, and Sue asked to review it by hand."""

    def __init__(self) -> None:
        self.c = Course()
        self.sam = self.c.join_student("sam@x.fi", "Sam")
        self.sue = self.c.join_student("sue@x.fi", "Sue")
        self.call = create_call(self.c, "Paper", "pdf")
        token = csrf_token(self.sam, self.call)
        r = self.sam.post(
            f"{self.call}/submissions",
            data={"csrf": token, "title": "Our paper"},
            files={"file": ("paper.pdf", pdf_with_text("One", "Two"), "application/pdf")},
        )
        assert r.status_code == 303, r.text
        self.work = r.headers["location"]
        rounds = f"{self.call}/rounds"
        post(self.c.teacher, rounds, {"per_submission": "1", "strategy": "manual",
             "release": "each"}, page=rounds)  # fmt: skip
        page = self.c.teacher.get(rounds).text
        round_id = find(r"/rounds/(\w+)/edit", page)
        data = {
            "submission_id": find(r'<option value="(\w+)">Our paper', page),
            "reviewer": find(r'<option value="(user:\w+)">Sue', page),
        }
        post(self.c.teacher, f"/rounds/{round_id}/tasks", data, page=rounds)
        self.task = find(r'href="(/tasks/\w+)"', self.sue.get(f"{self.c.space}/reviews").text)

    def comment(self, body: str, **pin: str):
        return post(self.sue, f"{self.task}/annotations", {**pin, "body": body}, page=self.task)


def test_a_reviewer_pins_comments_to_areas_of_pdf_pages():
    s = PdfReview()
    page = s.sue.get(s.task).text
    assert f'data-pdf="{s.task}/raw"' in page and "data-annotatable" in page
    assert (
        s.comment("Repeats page one.", page="2", x="0.1", y="0.2", w="0.3", h="0.1").status_code
        == 303
    )
    assert s.comment("A busy page.", page="1", x="0", y="0", w="1", h="1").status_code == 303
    assert s.comment("Clear overall.").status_code == 303
    page = s.sue.get(s.task).text
    assert "Page 2, marked area" in page and "Page 1</small>" in page
    assert page.count("data-pin=") == 2 and "About the whole work" in page
    bad = s.comment("Nowhere", page="3", x="0", y="0", w="1", h="1")
    assert bad.status_code == 400 and "That page is not in this PDF." in bad.text


def test_the_author_sees_the_numbered_pins_on_reviews_received():
    s = PdfReview()
    s.comment("Repeats page one.", page="2", x="0.1", y="0.2", w="0.3", h="0.1")
    post(s.sue, s.task, {"intent": "submit", "version": "1"}, page=s.task)
    feedback = s.sam.get(f"{s.work}/feedback").text
    assert "Show the comments on the pages" in feedback
    assert f'data-pdf="{s.work}/revisions/1/raw"' in feedback
    assert 'data-pin-label="1"' in feedback and "Page 2, marked area" in feedback
    assert s.sam.get(f"{s.work}/revisions/1/raw").status_code == 200
