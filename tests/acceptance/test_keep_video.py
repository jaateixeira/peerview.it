"""Paying to keep a video (ADR 0039): the author sees the day her video leaves the server
and is not asked to pay; the organizer buys credit, pays by size and the day moves on."""

import uuid
from pathlib import Path

import pytest
from playwright.sync_api import Browser, Page, expect
from tests.acceptance.test_credit import paddle_says_paid
from tests.acceptance.test_organize_a_review import PASSWORD, HomePage, OrganizePage

pytestmark = pytest.mark.acceptance

CLIP = (Path(__file__).parent.parent / "fixtures" / "clip.webm").read_bytes()


class KeepBox:
    """ "How long this video stays", on a work's page."""

    def __init__(self, page: Page) -> None:
        self.page = page
        self.root = page.locator("#keep")
        self.day = self.root.locator("strong").first

    def pay(self) -> None:
        self.root.get_by_role("button", name="Keep 30 more days for €0.10").click()
        expect(self.root.get_by_role("status")).to_contain_text("Done. This video now stays")


def test_an_organizer_pays_from_credit_to_keep_an_authors_video_thirty_more_days(
    page: Page, browser: Browser, base_url: str, paddle_secret: str
):
    # Olga asks a group for videos
    HomePage(page, base_url).organize()
    organize = OrganizePage(page)
    organize.sign_up("Olga Organizer")
    organize.ask_for("Talks", "Video")
    organize.anyone_with_the_address_may_submit()
    address = organize.create()

    context = browser.new_context()
    try:
        # Ada hands in her video. Her page says how long it stays, and asks her for nothing
        author = context.new_page()
        author.goto(address)
        author.get_by_role("link", name="Create an account").click()
        author.get_by_label("Name").fill("Ada Author")
        author.get_by_label("Email").fill(f"{uuid.uuid4().hex[:8]}@example.org")
        author.get_by_label("Password").fill(PASSWORD)
        author.get_by_role("button", name="Sign up").click()
        author.get_by_role("button", name="Join and submit").click()
        author.get_by_label("Title").fill("My talk")
        author.locator('input[type="file"][name="file"]').set_input_files(
            {"name": "ada-talk.webm", "mimeType": "video/webm", "buffer": CLIP}
        )
        author.get_by_role("button", name="Submit").click()
        expect(author.get_by_role("heading", name="My talk", level=1)).to_be_visible()
        hers = KeepBox(author)
        expect(hers.root).to_contain_text("This video stays on peerview.it until")
        expect(hers.root.get_by_role("link", name="Download the video")).to_be_visible()
        expect(hers.root).to_contain_text("An organizer of this review space can keep it here")
        expect(hers.root).to_contain_text("you are never asked to pay")
        expect(hers.root.get_by_role("button")).to_have_count(0)
        first_day = hers.day.inner_text()
        work = author.url

        # Olga sees the price, by size, and that she has no credit yet
        page.goto(work)
        box = KeepBox(page)
        expect(box.root).to_contain_text("for €0.10 from your credit. You have €0.00.")
        expect(box.root.get_by_role("button")).to_have_count(0)
        box.root.get_by_role("link", name="Buy credit").click()
        buyer = page.locator("#credit-buy").get_attribute("data-user")
        paddle_says_paid(base_url, paddle_secret, str(buyer))  # what Paddle sends after checkout

        # With credit she keeps the video 30 more days
        page.goto(work)
        expect(box.root).to_contain_text("You have €10.00.")
        box.pay()
        expect(box.root).to_contain_text("You have €9.90.")
        assert box.day.inner_text() != first_day
        page.goto(f"{base_url}/credit")
        expect(page.get_by_text("Kept a video 30 more days")).to_be_visible()
        expect(page.get_by_text("You have €9.90 of credit.")).to_be_visible()

        # Ada sees the new day
        author.reload()
        expect(hers.day).not_to_have_text(first_day)
        expect(hers.day).to_have_text(box_day(page, work))
    finally:
        context.close()


def box_day(page: Page, work: str) -> str:
    page.goto(work)
    return KeepBox(page).day.inner_text()


def test_the_pricing_page_says_what_keeping_a_video_costs(page: Page, base_url: str):
    page.goto(f"{base_url}/pricing")
    part = page.locator("#keeping")
    expect(part.get_by_role("heading", name="Keeping a video")).to_be_visible()
    expect(part).to_contain_text("€0.10 for every started 10 MB, for 30 days at a time")
    expect(part).to_contain_text("A full 95 MB video costs €1.00")
    expect(part).to_contain_text("Only an organizer of the review space can pay")
