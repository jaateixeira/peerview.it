"""Code review (ADR 0035): an author hands over a zip of code and a reviewer's address; the
reviewer browses the files with coloured code, pins comments to lines and to a file, and
hands the review in; the author finds each comment under its lines."""

import re

import pytest
from playwright.sync_api import Browser, Page, expect
from tests.acceptance.test_request_a_review import RequestReviewPage, unique
from tests.unit.test_code_artifact import FILES, zip_of

pytestmark = pytest.mark.acceptance


class CodePage:
    """Code shown one file at a time, on the review page and on Reviews received."""

    def __init__(self, page: Page, within: str = "") -> None:
        self.page = page
        self.root = page.locator(f"{within} .code-browser".strip())

    def open_file(self, name: str, path: str) -> None:
        self.root.locator(".code-tree").get_by_role("link", name=name, exact=False).first.click()
        expect(self.root.locator(".code-file")).to_have_attribute("data-part", path)

    def line(self, number: int):
        return self.root.locator(f'.code-lines tr[data-line="{number}"]')

    def pick(self, first: int, last: int | None = None) -> None:
        self.line(first).get_by_role("link", name=str(first), exact=True).click()
        if last is not None:
            self.line(last).get_by_role("link", name=str(last), exact=True).click(
                modifiers=["Shift"]
            )

    def comment(self, text: str) -> None:
        self.page.get_by_label("Comment", exact=True).fill(text)
        self.page.get_by_role("button", name="Add comment").click()
        expect(self.page.locator("#comments")).to_contain_text(text)

    def note_after(self, number: int):
        """The comment shown right under a line."""
        return self.line(number).locator("xpath=following-sibling::tr[1]")


def test_a_reviewer_comments_on_lines_of_code_and_the_author_finds_them_there(
    page: Page, browser: Browser, base_url: str
):
    request = RequestReviewPage(page, base_url)
    request.sign_up_from_the_home_page("Maya Maker", unique("maya"))
    rita = unique("rita")

    # Maya hands over a zip and one reviewer; she sends the link herself
    request.title("Kale counter")
    request.attach("kale-main.zip", zip_of(FILES, prefix="kale-main/"), "application/zip")
    # Code ticks "a statement and a vote" for her (ADR 0036); here she wants comments only
    page.get_by_label("Ask each reviewer for a final statement and a vote").uncheck()
    request.type_reviewers(rita)
    request.send()
    expect(page.get_by_role("heading", name="Ready!")).to_be_visible()
    link = page.locator("ul.reviewers li input.link-box").input_value()

    reviewer_ctx = browser.new_context()
    try:
        reviewer = reviewer_ctx.new_page()
        reviewer.goto(link)
        reviewer.get_by_label("Your name").fill("Rita Reviewer")
        reviewer.get_by_role("button", name="Start reviewing").click()
        reviewer.locator("li.card a").first.click()

        # The files are listed, the README is open, and the code can be downloaded
        code = CodePage(reviewer)
        expect(code.root.locator(".code-file")).to_have_attribute("data-part", "README.md")
        expect(code.root.locator(".code-tree a")).to_have_count(4)
        expect(code.root.get_by_role("link", name="Download the code")).to_be_visible()
        expect(reviewer.locator("#comment-selected")).to_contain_text("press its number")

        # Another file opens in place, coloured, and the address follows it
        code.open_file("app.py", "src/app.py")
        expect(code.line(4).locator("span.k")).to_have_text("def")
        expect(reviewer).to_have_url(re.compile(r"\?part=src/app\.py$"))

        # A comment on three lines: the form opens under them
        code.pick(4, 6)
        expect(reviewer.locator("#comment-selected")).to_have_text("src/app.py, lines 4 to 6")
        expect(code.root.locator(".code-form-row")).to_be_visible()
        expect(reviewer.get_by_label("Through line")).to_have_value("6")
        code.comment("Say it once: one print is enough.")

        # The page comes back to the file, with the comment under its last line
        expect(code.root.locator(".code-file")).to_have_attribute("data-part", "src/app.py")
        expect(code.note_after(6)).to_contain_text("Say it once: one print is enough.")
        expect(code.root.locator('.code-tree a[data-part="src/app.py"] .pin-count')).to_have_text(
            "1"
        )

        # One line, picked with the keyboard, and the range set in the form
        code.line(1).get_by_role("link", name="1", exact=True).press("Enter")
        expect(reviewer.locator("#comment-selected")).to_have_text("src/app.py, line 1")
        reviewer.get_by_label("Through line").fill("2")
        reviewer.get_by_label("Through line").press("Tab")
        expect(reviewer.locator("#comment-selected")).to_have_text("src/app.py, lines 1 to 2")
        reviewer.get_by_role("button", name="About the whole work instead").click()
        expect(code.root.locator(".code-form-row")).to_have_count(0)

        # A comment on a whole file, and one on the whole work
        code.open_file("util.py", "src/util.py")
        reviewer.get_by_role("button", name="Comment on this file").click()
        expect(reviewer.locator("#comment-selected")).to_have_text("src/util.py")
        code.comment("This file could live in app.py.")
        expect(code.root.locator(".code-file-note")).to_contain_text("could live in app.py")
        code.comment("A tidy little project.")

        # The list of comments leads back to the lines
        comments = reviewer.locator("#comments li")
        expect(comments).to_have_count(3)
        comments.get_by_role("link", name="src/app.py, lines 4 to 6").click()
        expect(code.root.locator(".code-file")).to_have_attribute("data-part", "src/app.py")
        expect(code.line(4)).to_have_class("code-commented code-shown")

        reviewer.get_by_role("button", name="Submit review").click()
        expect(reviewer.get_by_text("Review submitted")).to_be_visible()
    finally:
        reviewer_ctx.close()

    # Maya reads the review and finds each comment in her code
    page.get_by_role("link", name="Open the review space").click()
    page.get_by_role("link", name="Feedback received").click()
    page.get_by_role("link", name="Kale counter").click()
    main = page.locator("main")
    expect(main).to_contain_text("src/app.py, lines 4 to 6")
    expect(main.locator(".quote-code").first).to_contain_text("def main():")
    expect(main).to_contain_text("A tidy little project.")
    expect(main).not_to_contain_text("Rita")
    page.get_by_text("Show the comments in the code").click()
    code = CodePage(page, ".pins-on-work")
    expect(code.root.locator('.code-tree a[data-part="src/app.py"] .pin-count')).to_have_text("1")
    code.open_file("app.py", "src/app.py")
    expect(code.note_after(6)).to_contain_text("Say it once: one print is enough.")
    expect(code.note_after(6).locator(".pin-number")).to_have_text("1")
    expect(page.get_by_role("button", name="Comment on this file")).to_have_count(
        0
    )  # she only reads
