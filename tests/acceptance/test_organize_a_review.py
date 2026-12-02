"""Two ways to start (ADR 0034): the home page asks whether you want feedback on your own work
or organize a review for a group, and Organize a review makes the call for authors in one step."""

import uuid

import pytest
from playwright.sync_api import Browser, Page, expect
from tests.acceptance.test_calls import PASSWORD

pytestmark = pytest.mark.acceptance


class HomePage:
    def __init__(self, page: Page, base_url: str) -> None:
        self.page = page
        page.goto(base_url)

    def choice(self, heading: str):
        return self.page.locator(
            "article.choice", has=self.page.get_by_role("heading", name=heading)
        )

    def organize(self) -> None:
        self.choice("Run a review for a group").get_by_role(
            "link", name="Organize a review"
        ).click()


class OrganizePage:
    """One page that makes a review space and its call for authors."""

    def __init__(self, page: Page) -> None:
        self.page = page

    def sign_up(self, name: str) -> None:
        expect(self.page.get_by_role("heading", name="Create your account")).to_be_visible()
        self.page.get_by_label("Name").fill(name)
        self.page.get_by_label("Email").fill(f"{uuid.uuid4().hex[:8]}@example.org")
        self.page.get_by_label("Password").fill(PASSWORD)
        self.page.get_by_role("button", name="Sign up").click()
        expect(self.page.get_by_role("heading", name="Organize a review")).to_be_visible()

    def ask_for(self, title: str, kind: str, instructions: str = "") -> None:
        self.page.get_by_label("Title").fill(title)
        self.page.get_by_label("Instructions for the authors").fill(instructions)
        self.page.get_by_label("Kind of work").select_option(kind)

    def anyone_with_the_address_may_submit(self) -> None:
        self.page.get_by_label("Anyone who has the address").check()

    def create(self) -> str:
        """Creates the call and returns the address to send to the authors."""
        self.page.get_by_role("button", name="Create the call for authors").click()
        expect(self.page.get_by_role("heading", name="Your call is open")).to_be_visible()
        return self.page.get_by_label("Address of the call for authors").input_value()


def test_the_home_page_offers_two_ways_to_start(page: Page, base_url: str):
    home = HomePage(page, base_url)
    own = home.choice("Get feedback on my work")
    group = home.choice("Run a review for a group")
    expect(own.get_by_role("link", name="Request a review")).to_be_visible()
    expect(group.get_by_role("link", name="Organize a review")).to_be_visible()
    expect(own.locator("svg.drawing")).to_be_visible()
    expect(group.locator("svg.drawing")).to_be_visible()

    own.get_by_role("link", name="Request a review").click()
    expect(page.get_by_role("heading", name="Get your work reviewed")).to_be_visible()


def test_an_organizer_starts_from_the_home_page_and_an_author_submits(
    page: Page, browser: Browser, base_url: str
):
    HomePage(page, base_url).organize()
    organize = OrganizePage(page)
    organize.sign_up("Olga Organizer")
    organize.ask_for("Essay one", "Text", "Two pages at most.")
    organize.anyone_with_the_address_may_submit()
    address = organize.create()
    assert "/c/" in address
    expect(page.get_by_text("What happens next")).to_be_visible()

    context = browser.new_context()
    try:
        author = context.new_page()
        author.goto(address)
        expect(author.get_by_text("Two pages at most.")).to_be_visible()
        author.get_by_role("link", name="Create an account").click()
        author.get_by_label("Name").fill("Ada Author")
        author.get_by_label("Email").fill(f"{uuid.uuid4().hex[:8]}@example.org")
        author.get_by_label("Password").fill(PASSWORD)
        author.get_by_role("button", name="Sign up").click()
        author.get_by_role("button", name="Join and submit").click()
        author.get_by_label("Title").fill("Peers and tests")
        author.get_by_label("Your text").fill("Review makes work better.")
        author.get_by_role("button", name="Submit").click()
        expect(author.get_by_role("heading", name="Peers and tests", level=1)).to_be_visible()

        page.get_by_role("link", name="Open the call").click()
        expect(page.get_by_role("heading", name="Essay one", level=1)).to_be_visible()
        expect(page.get_by_text("Peers and tests")).to_be_visible()  # the organizer follows it
    finally:
        context.close()
