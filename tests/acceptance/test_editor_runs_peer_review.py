"""An editor runs n:n peer review, as a small conference would: she opens a call, authors
submit, an outside reviewer is invited, the authors are allocated each other's work, nobody
sees a name on the other side, and every author reads the reviews of their own work.

The reviews are comments only (the call has no rubric), and the outside reviewer starts
before the authors are allocated: both used to stop the flow."""

import uuid

import pytest
from playwright.sync_api import Browser, BrowserContext, Page, expect
from tests.acceptance.test_anonymous_feedback import FeedbackPage
from tests.acceptance.test_calls import TeacherPage
from tests.acceptance.test_review_workspace import ReviewPage
from tests.acceptance.test_rounds import join_and_submit

pytestmark = pytest.mark.acceptance

AUTHORS = (("Sam", "On testing"), ("Sue", "On design"), ("Pat", "On speed"))
NAMES = ("Sam", "Sue", "Pat", "Rita")


class EditorRoundPage:
    """The editor's round: settings, an invited outside reviewer, then allocation."""

    def __init__(self, page: Page) -> None:
        self.page = page

    def create(self, reviews: str, method: str, identities: str) -> None:
        self.page.get_by_role("link", name="Review rounds").click()
        form = self.page.locator("form", has=self.page.get_by_role("heading", name="Add round 1"))
        form.get_by_label("Reviews each submission gets").fill(reviews)
        form.get_by_label("Allocation").select_option(value=method)
        form.get_by_label("Identities").select_option(value=identities)
        form.get_by_label("Authors see the reviews").select_option(value="complete_or_due")
        form.get_by_role("button", name="Create round").click()
        expect(self.page.get_by_role("heading", name="Round 1")).to_be_visible()

    def invite(self, email: str, work: str) -> str:
        self.page.get_by_text("Invite a reviewer by email").click()
        self.page.get_by_label("Email address").fill(email)
        self.page.get_by_role("checkbox", name=work).check()
        self.page.get_by_role("button", name="Create invitation for round 1").click()
        return self.page.locator("code.link").inner_text()

    def allocate(self) -> None:
        self.page.get_by_role("button", name="Allocate reviewers (round 1)").click()


class ReviewerPage(ReviewPage):
    """A reviewer's side: the work to review, without names, then a review handed in."""

    def my_reviews(self) -> None:
        self.page.get_by_role("link", name="Spaces").first.click()
        self.page.get_by_role("link", name="Software Engineering").click()
        self.page.get_by_role("link", name="My reviews").click()
        expect(self.page.get_by_role("heading", name="My reviews", level=1)).to_be_visible()

    def review_each(self, me: str, comment: str) -> int:
        """Comment on every work in My reviews and submit; returns how many."""
        done = 0
        while True:
            open_cards = self.page.locator("li.card", has_text="not started")
            if open_cards.count() == 0:
                return done
            open_cards.first.locator("a").first.click()
            expect(self.page.get_by_role("heading", name="The work", exact=True)).to_be_visible()
            expect(self.page.locator("main")).to_contain_text("By Anonymous author")
            for name in NAMES:
                if name != me:
                    expect(self.page.locator("main")).not_to_contain_text(name)
            self.add_comment("Text", comment)
            self.page.get_by_role("button", name="Submit review").click()
            expect(self.page.get_by_text("Review submitted")).to_be_visible()
            done += 1
            self.page.get_by_role("link", name="My reviews").first.click()


def test_an_editor_runs_peer_review_with_authors_and_an_outside_reviewer(
    page: Page, browser: Browser, base_url: str
):
    teacher = TeacherPage(page, base_url)
    join_link = teacher.create_course()
    teacher.create_assignment("Essay one")

    contexts: list[BrowserContext] = []
    try:
        authors: dict[str, tuple[str, Page]] = {}
        for name, title in AUTHORS:
            ctx, author = join_and_submit(browser, base_url, join_link, name, title)
            contexts.append(ctx)
            authors[name] = (title, author)

        # The editor sets up a double-anonymous round and invites an outside reviewer
        page.reload()
        editor = EditorRoundPage(page)
        editor.create("1", "round_robin", "double_anonymous")
        link = editor.invite(f"{uuid.uuid4().hex[:8]}@example.org", "On testing (Sam)")

        # The outside reviewer starts at once, before the authors are allocated
        rita_ctx = browser.new_context()
        contexts.append(rita_ctx)
        rita = rita_ctx.new_page()
        rita.goto(link)
        rita.get_by_label("Your name").fill("Rita Reviewer")
        rita.get_by_role("button", name="Start reviewing").click()
        expect(rita.locator("li.card")).to_have_count(1)
        rita.locator("li.card a").first.click()
        expect(rita.locator("main")).to_contain_text("By Anonymous author")
        for name in NAMES[:3]:
            expect(rita.locator("main")).not_to_contain_text(name)
        ReviewPage(rita).add_comment("Text", "The tests are thin.")

        # Allocation pairs the authors and keeps the invited reviewer, who counts
        page.reload()
        editor.allocate()
        expect(page.get_by_text("Allocated 2 reviews.")).to_be_visible()
        rows = page.locator("#round-1 table tbody tr")
        expect(rows).to_have_count(3)
        expect(rows.filter(has_text="Rita Reviewer")).to_contain_text("On testing")

        # Rita hands in her comments as her review
        rita.get_by_role("button", name="Submit review").click()
        expect(rita.get_by_text("Review submitted")).to_be_visible()

        # Each author reviews what they were given, never their own, and sees no names
        written = 0
        for name, (title, author) in authors.items():
            reviewer = ReviewerPage(author)
            reviewer.my_reviews()
            expect(author.locator("main")).not_to_contain_text(title)
            written += reviewer.review_each(name, "A peer liked the structure.")
        assert written == 2

        # Every author reads the reviews of their own work, under pseudonyms only
        for name, (title, author) in authors.items():
            FeedbackPage(author).open_work(title)
            main = author.locator("main")
            expect(main.locator(".review-received")).to_have_count(1)
            expect(main).to_contain_text("Reviewer A")
            for other in NAMES:
                if other != name:
                    expect(main).not_to_contain_text(other)
        _, sam = authors["Sam"]
        expect(sam.locator("main")).to_contain_text("The tests are thin.")

        # The editor sees who reviewed whom, and that every review is in
        page.reload()
        expect(rows.filter(has_text="submitted")).to_have_count(3)
    finally:
        for ctx in contexts:
            ctx.close()
