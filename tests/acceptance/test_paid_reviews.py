"""Paid reviews, terms only (ADR 0030): the editor says each review is paid and how, the
invited reviewer sees it before starting, and the editor marks the review paid once it is in.
peerview.it never handles the money; the author never sees the fee."""

import uuid

import pytest
from playwright.sync_api import Browser, Page, expect
from tests.acceptance.test_anonymous_feedback import FeedbackPage
from tests.acceptance.test_calls import TeacherPage
from tests.acceptance.test_review_workspace import ReviewPage
from tests.acceptance.test_rounds import join_and_submit

pytestmark = pytest.mark.acceptance


class PaidRoundPage:
    """The editor's round with a fee per review, and the paid marks."""

    def __init__(self, page: Page) -> None:
        self.page = page

    def create(self, fee: str, terms: str) -> None:
        self.page.get_by_role("link", name="Review rounds").click()
        form = self.page.locator("form", has=self.page.get_by_role("heading", name="Add round 1"))
        form.get_by_label("Reviews each submission gets").fill("1")
        form.get_by_label("Allocation").select_option(value="manual")
        form.get_by_label("Fee per review").fill(fee)
        form.get_by_label("Payment terms").fill(terms)
        form.get_by_role("button", name="Create round").click()
        expect(self.page.get_by_role("heading", name="Round 1")).to_be_visible()

    def invite(self, email: str, work: str) -> str:
        self.page.get_by_text("Invite a reviewer by email").click()
        self.page.get_by_label("Email address").fill(email)
        self.page.get_by_role("checkbox", name=work).check()
        self.page.get_by_role("button", name="Create invitation for round 1").click()
        return self.page.locator("code.link").inner_text()


def test_an_editor_pays_an_invited_reviewer_and_marks_the_review_paid(
    page: Page, browser: Browser, base_url: str
):
    teacher = TeacherPage(page, base_url)
    join_link = teacher.create_course()
    teacher.create_assignment("Essay one")
    author_ctx, sam = join_and_submit(browser, base_url, join_link, "Sam", "On testing")
    rita_ctx = browser.new_context()
    try:
        page.reload()
        editor = PaidRoundPage(page)
        editor.create("49,90", "Bank transfer within 30 days of the review")
        expect(page.locator("#round-1")).to_contain_text("Reviews are paid: €49.90 each.")
        link = editor.invite(f"{uuid.uuid4().hex[:8]}@example.org", "On testing (Sam)")

        # The reviewer learns the fee and the terms before starting
        rita = rita_ctx.new_page()
        rita.goto(link)
        expect(rita.locator("main")).to_contain_text("Reviews in this round are paid: €49.90")
        expect(rita.locator("main")).to_contain_text("Bank transfer within 30 days")
        expect(rita.locator("main")).to_contain_text("peerview.it does not handle the payment")
        rita.get_by_label("Your name").fill("Rita Reviewer")
        rita.get_by_role("button", name="Start reviewing").click()
        card = rita.locator("li.card")
        expect(card).to_contain_text("Paid review: €49.90")

        # The review goes in; only then can the editor mark it paid
        page.reload()
        expect(page.get_by_role("button", name="Mark paid")).to_have_count(0)
        card.locator("a").first.click()
        expect(rita.get_by_role("heading", name="The work", exact=True)).to_be_visible()
        ReviewPage(rita).add_comment("Text", "The tests are thin.")
        rita.get_by_role("button", name="Submit review").click()
        expect(rita.get_by_text("Review submitted")).to_be_visible()
        page.reload()
        page.get_by_role("button", name="Mark paid").click()
        row = page.locator("#round-1 table tbody tr", has_text="Rita Reviewer")
        expect(row).to_contain_text("Paid")
        expect(row.get_by_role("button", name="Not paid")).to_be_visible()

        # The reviewer sees the mark; the author never sees the fee
        rita.get_by_role("link", name="My reviews").first.click()
        expect(rita.locator("li.card")).to_contain_text("Marked paid")
        FeedbackPage(sam).open_work("On testing")
        expect(sam.locator("main")).to_contain_text("The tests are thin.")
        expect(sam.locator("main")).not_to_contain_text("€")
    finally:
        rita_ctx.close()
        author_ctx.close()
