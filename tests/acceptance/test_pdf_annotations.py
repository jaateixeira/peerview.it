"""M5b (ADR 0032): a reviewer marks an area of a PDF page, or a whole page, and pins a
comment to it; the author then sees each comment numbered on its spot of the page."""

import uuid

import pytest
from playwright.sync_api import Browser, Page, expect
from tests.acceptance.test_anonymous_feedback import FeedbackPage
from tests.acceptance.test_calls import PASSWORD, TeacherPage
from tests.unit.test_reading_text import pdf_with_text

pytestmark = pytest.mark.acceptance


class PdfReviewPage:
    """A reviewer's view of a PDF drawn page by page, with areas to mark."""

    def __init__(self, page: Page) -> None:
        self.page = page

    def sheet(self, number: int):
        return self.page.locator(f'.pdf-page[data-page="{number}"]')

    def wait_for_pages(self, count: int) -> None:
        expect(self.page.locator(".pdf-page")).to_have_count(count)
        expect(self.sheet(1)).to_have_attribute("data-drawn", "1")

    def mark(self, number: int, left: float, top: float, right: float, bottom: float) -> None:
        """Drag a box over a page, from (left, top) to (right, bottom), as fractions."""
        sheet = self.sheet(number)
        # A page can be taller than the pane it scrolls in: bring its top into view, since
        # the box is dragged from there.
        sheet.evaluate("el => el.scrollIntoView({block: 'start'})")
        expect(sheet).to_have_attribute("data-drawn", "1")
        box = sheet.locator(".pdf-pins").bounding_box()
        assert box
        x = lambda f: box["x"] + f * box["width"]  # noqa: E731
        y = lambda f: box["y"] + f * box["height"]  # noqa: E731
        self.page.mouse.move(x(left), y(top))
        self.page.mouse.down()
        self.page.mouse.move(x((left + right) / 2), y((top + bottom) / 2))
        self.page.mouse.move(x(right), y(bottom))
        self.page.mouse.up()

    def comment(self, text: str) -> None:
        self.page.get_by_label("Comment", exact=True).last.fill(text)
        self.page.get_by_role("button", name="Add comment").click()
        expect(self.page.locator("#comments")).to_contain_text(text)


def test_a_reviewer_pins_comments_to_a_pdf_and_the_author_sees_them_on_the_pages(
    page: Page, browser: Browser, base_url: str
):
    teacher = TeacherPage(page, base_url)
    join_link = teacher.create_course()
    page.get_by_role("link", name="Assignments").click()
    page.get_by_label("Title").fill("Paper one")
    page.get_by_label("Kind of work").select_option("PDF")
    page.get_by_role("button", name="Create assignment").click()
    expect(page.get_by_role("heading", name="Paper one", level=1)).to_be_visible()

    contexts = []
    try:
        people = {}
        for name in ("Sam", "Pat"):
            ctx = browser.new_context()
            contexts.append(ctx)
            person = ctx.new_page()
            person.goto(join_link)
            person.get_by_role("link", name="Create an account").click()
            person.get_by_label("Name").fill(name)
            person.get_by_label("Email").fill(f"{uuid.uuid4().hex[:8]}@example.org")
            person.get_by_label("Password").fill(PASSWORD)
            person.get_by_role("button", name="Sign up").click()
            person.get_by_role("button", name="Join").click()
            people[name] = person
        sam, pat = people["Sam"], people["Pat"]

        # Sam hands in a two-page PDF
        sam.get_by_role("link", name="Assignments").click()
        sam.get_by_role("link", name="Paper one").click()
        sam.get_by_label("Title").fill("Kale in winter")
        sam.get_by_label("File").set_input_files(
            files=[
                {
                    "name": "kale.pdf",
                    "mimeType": "application/pdf",
                    "buffer": pdf_with_text("Kale grows slowly.", "Frost makes it sweet."),
                }
            ]
        )
        sam.get_by_role("button", name="Submit").click()
        expect(sam.get_by_role("heading", name="Kale in winter", level=1)).to_be_visible()

        # The editor gives the paper to Pat, comments released as each review is handed in
        page.reload()
        page.get_by_role("link", name="Review rounds").click()
        form = page.locator("form", has=page.get_by_role("heading", name="Add round 1"))
        form.get_by_label("Reviews each submission gets").fill("1")
        form.get_by_label("Allocation").select_option(value="manual")
        form.get_by_label("Authors see the reviews").select_option(value="each")
        form.get_by_role("button", name="Create round").click()
        page.get_by_text("Add a reviewer by hand").click()
        page.locator("select[name=reviewer]").select_option(label="Pat")
        page.get_by_role("button", name="Add reviewer to round 1").click()

        # Pat sees the pages, marks an area of page 2 and comments on the whole of page 1
        pat.get_by_role("link", name="Spaces").first.click()
        pat.get_by_role("link", name="Software Engineering").click()
        pat.get_by_role("link", name="My reviews").click()
        pat.locator("li.card a").first.click()
        review = PdfReviewPage(pat)
        review.wait_for_pages(2)
        review.mark(2, 0.1, 0.05, 0.6, 0.2)
        expect(pat.locator("#comment-selected")).to_have_text("Page 2, the marked area")
        review.comment("This line needs a source.")
        review.wait_for_pages(2)
        pat.get_by_role("button", name="Comment on page 1").click()
        expect(pat.locator("#comment-selected")).to_have_text("Page 1")
        review.comment("The first page is clear.")
        comments = pat.locator("#comments li")
        expect(comments.filter(has_text="This line needs a source.")).to_contain_text(
            "Page 2, marked area"
        )
        review.wait_for_pages(2)
        expect(review.sheet(2).locator("a.pdf-pin")).to_have_count(1)
        expect(review.sheet(1).locator("a.pdf-pin")).to_have_count(1)
        pat.get_by_role("button", name="Submit review").click()
        expect(pat.get_by_text("Review submitted")).to_be_visible()

        # Sam reads the comments and sees them numbered on the pages
        FeedbackPage(sam).open_work("Kale in winter")
        main = sam.locator("main")
        expect(main).to_contain_text("Page 2, marked area")
        expect(main).to_contain_text("This line needs a source.")
        sam.get_by_text("Show the comments on the pages").click()
        pages = PdfReviewPage(sam)
        pages.wait_for_pages(2)
        pin = pages.sheet(2).locator("a.pdf-pin")
        expect(pin).to_have_count(1)
        expect(pin).to_have_text("1")
        expect(pages.sheet(1).locator("a.pdf-pin")).to_have_text("2")
        expect(sam.locator(".pdf-markable")).to_have_count(0)  # authors only read
    finally:
        for ctx in contexts:
            ctx.close()
