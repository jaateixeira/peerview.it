"""Code review through the web layer (ADR 0035): the review page lists the files and shows
one at a time, a comment is pinned to lines, and the author finds it under those lines."""

import io
import zipfile

from tests.integration.test_calls_web import create_call
from tests.integration.test_pdf_pins_web import find
from tests.integration.test_tenancy_web import Course, csrf_token, post
from tests.unit.test_code_artifact import FILES, tar_of, zip_of


class CodeReview:
    """Sam's small project, and Sue asked to review it by hand."""

    def __init__(self, anonymity: str = "reviewers_hidden", upload: bytes | None = None) -> None:
        self.c = Course()
        self.sam = self.c.join_student("sam@x.fi", "Sam")
        self.sue = self.c.join_student("sue@x.fi", "Sue")
        self.call = create_call(self.c, "Project", "code")
        token = csrf_token(self.sam, self.call)
        r = self.sam.post(
            f"{self.call}/submissions",
            data={"csrf": token, "title": "Kale counter"},
            files={"file": ("sam-kale.tgz", upload or tar_of(FILES, "w:gz"), "application/gzip")},
        )
        assert r.status_code == 303, r.text
        self.work = r.headers["location"]
        rounds = f"{self.call}/rounds"
        post(self.c.teacher, rounds, {"per_submission": "1", "strategy": "manual",
             "release": "each", "anonymity": anonymity}, page=rounds)  # fmt: skip
        page = self.c.teacher.get(rounds).text
        round_id = find(r"/rounds/(\w+)/edit", page)
        data = {
            "submission_id": find(r'<option value="(\w+)">Kale counter', page),
            "reviewer": find(r'<option value="(user:\w+)">Sue', page),
        }
        post(self.c.teacher, f"/rounds/{round_id}/tasks", data, page=rounds)
        self.task = find(r'href="(/tasks/\w+)"', self.sue.get(f"{self.c.space}/reviews").text)

    def comment(self, body: str, **pin: str):
        return post(self.sue, f"{self.task}/annotations", {**pin, "body": body}, page=self.task)


def test_the_review_page_lists_the_files_and_shows_one_at_a_time():
    s = CodeReview()
    page = s.sue.get(s.task).text
    assert f'data-code="{s.task}/raw"' in page and "data-annotatable" in page
    assert 'class="code-file" data-part="README.md"' in page and "A small project." in page
    assert 'href="?part=src/app.py"' in page
    opened = s.sue.get(f"{s.task}?part=src/app.py").text
    assert (
        'class="code-file" data-part="src/app.py"' in opened
        and '<span class="k">def</span>' in opened
    )
    assert "That file is not in this code." in s.sue.get(f"{s.task}?part=nope.py").text


def test_one_file_is_served_as_a_piece_of_the_page_only_to_who_may_see_the_work():
    s = CodeReview()
    piece = s.sue.get(f"{s.task}/raw", params={"part": "src/util.py"})
    assert piece.status_code == 200 and piece.headers["content-type"].startswith("text/html")
    assert piece.text.startswith('<div class="code-file" data-part="src/util.py"')
    assert "<html" not in piece.text and piece.headers["cache-control"] == "private, no-store"
    assert s.sue.get(f"{s.task}/raw", params={"part": "nope.py"}).status_code == 404
    pat = s.c.join_student("pat@x.fi", "Pat")
    assert pat.get(f"{s.task}/raw", params={"part": "src/util.py"}).status_code in (403, 404)
    assert pat.get(s.task).status_code in (403, 404)


def test_the_reviewer_downloads_the_code_as_a_zip_without_the_authors_file_name():
    s = CodeReview("double_anonymous")
    raw = s.sue.get(f"{s.task}/raw")
    assert raw.headers["content-type"] == "application/zip"
    assert raw.headers["content-disposition"] == 'inline; filename="work.zip"'
    with zipfile.ZipFile(io.BytesIO(raw.content)) as z:
        assert z.namelist() == sorted(FILES)
    assert "sam" not in s.sue.get(s.task).text.lower().replace("sample", "")


def test_a_comment_is_pinned_to_lines_and_the_page_comes_back_to_them():
    s = CodeReview()
    r = s.comment("Why two lines?", file="src/app.py", start="5", end="6", quote="", x="ignored")
    assert r.status_code == 303 and r.headers["location"] == f"{s.task}?part=src/app.py#L5"
    r = s.comment("Short and clear.", file="src/util.py", start="", end="")
    assert r.headers["location"] == f"{s.task}?part=src/util.py"
    assert s.comment("Nice work overall.").headers["location"] == f"{s.task}#comments"
    page = s.sue.get(f"{s.task}?part=src/app.py").text
    assert (
        "src/app.py, lines 5 to 6" in page
        and '<a href="?part=src/app.py#L5" hx-boost="false">' in page
    )
    assert "&#34;&#34;&#34;Say hello," in page and "twice.&#34;&#34;&#34;</pre>" in page
    assert page.count("data-pin=") == 2 and 'data-pin-text="Why two lines?"' in page
    assert "About the whole work" in page
    bad = s.comment("Nowhere", file="src/app.py", start="70", end="71")
    assert bad.status_code == 400 and "Those lines are not in this file." in bad.text
    assert s.comment("No file", file="nope.py", start="1", end="1").status_code == 400


def test_the_author_finds_each_comment_at_its_lines_on_reviews_received():
    s = CodeReview()
    s.comment("Why two lines?", file="src/app.py", start="5", end="6")
    s.comment("Nice work overall.")
    post(s.sue, s.task, {"intent": "submit", "version": "1"}, page=s.task)
    feedback = s.sam.get(f"{s.work}/feedback").text
    assert "Show the comments in the code" in feedback
    assert f'data-code="{s.work}/revisions/1/raw"' in feedback
    assert 'data-pin-label="1"' in feedback and "src/app.py, lines 5 to 6" in feedback
    assert 'data-pin-text="Why two lines?"' in feedback and "On the whole work:" in feedback
    piece = s.sam.get(f"{s.work}/revisions/1/raw", params={"part": "src/app.py"})
    assert piece.status_code == 200 and 'id="L7"' in piece.text
    assert s.sam.get(f"{s.work}/revisions/1/raw", params={"part": "x"}).status_code == 404
    assert s.sue.get(f"{s.work}/revisions/1/raw", params={"part": "src/app.py"}).status_code in (
        403,
        404,
    )


def test_the_author_browses_her_own_code_and_downloads_it():
    s = CodeReview()
    page = s.sam.get(f"{s.work}?part=tests/test_app.py").text
    assert 'class="code-file" data-part="tests/test_app.py"' in page
    raw = s.sam.get(f"{s.work}/revisions/1/raw")
    assert raw.headers["content-type"] == "application/zip"
    assert 'filename="sam-kale.zip"' in raw.headers["content-disposition"]


def test_what_is_not_code_is_refused_in_words():
    s = CodeReview()
    token = csrf_token(s.sue, s.call)
    r = s.sue.post(
        f"{s.call}/submissions",
        data={"csrf": token, "title": "Essay"},
        files={"file": ("essay.docx", zip_of({"[Content_Types].xml": "<x/>"}), "application/zip")},
    )
    assert r.status_code == 400 and "office document" in r.text
