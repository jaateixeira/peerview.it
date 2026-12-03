"""A statement and a vote (ADR 0036): the person asking sets the range and what its ends
mean; each reviewer ends with a few sentences and one number; the author sees every vote,
their total and their average."""

import re

import pytest
from playwright.sync_api import Browser, Page, expect
from tests.acceptance.test_request_a_review import RequestReviewPage, unique
from tests.unit.test_code_artifact import FILES, zip_of

pytestmark = pytest.mark.acceptance


class VotePage:
    """The end of a review: the statement and the vote."""

    def __init__(self, page: Page) -> None:
        self.page = page
        self.form = page.locator("#review-form")

    def state(self, text: str) -> None:
        self.form.get_by_role("group", name="Statement").get_by_role("textbox").fill(text)

    def vote(self, shown: str) -> None:
        self.form.locator(".vote-step", has_text=shown).click()

    def submit(self) -> None:
        self.form.get_by_role("button", name="Submit review").click()


def start_reviewing(browser: Browser, link: str, name: str):
    context = browser.new_context()
    reviewer = context.new_page()
    reviewer.goto(link)
    reviewer.get_by_label("Your name").fill(name)
    reviewer.get_by_role("button", name="Start reviewing").click()
    reviewer.locator("li.card a").first.click()
    return context, reviewer


def test_reviewers_end_with_a_statement_and_a_vote_and_the_author_sees_them_summed_up(
    page: Page, browser: Browser, base_url: str
):
    request = RequestReviewPage(page, base_url)
    request.sign_up_from_the_home_page("Maya Maker", unique("maya"))
    box = page.get_by_label("Ask each reviewer for a final statement and a vote")
    expect(box).not_to_be_checked()

    # Code ticks the box for her; a document unticks it; her own choice then stays
    request.attach("kale.zip", zip_of(FILES), "application/zip")
    expect(box).to_be_checked()
    request.attach("notes.pdf", b"%PDF-1.4\n", "application/pdf")
    expect(box).not_to_be_checked()
    request.attach("kale.zip", zip_of(FILES), "application/zip")
    expect(box).to_be_checked()
    expect(page.get_by_label("Votes go from")).to_have_value("-2")
    page.get_by_label("The highest vote means").fill("Merge it")

    request.title("Kale counter")
    request.type_reviewers(f"{unique('rita')}, {unique('bo')}")
    request.send()
    expect(page.get_by_role("heading", name="Ready!")).to_be_visible()
    links = [box.input_value() for box in page.locator("ul.reviewers li input.link-box").all()]
    assert len(links) == 2

    contexts = []
    try:
        # Rita: a number alone is not enough, and neither are words alone
        context, rita = start_reviewing(browser, links[0], "Rita Reviewer")
        contexts.append(context)
        ballot = VotePage(rita)
        expect(ballot.form.get_by_role("heading", name="Statement and vote")).to_be_visible()
        expect(ballot.form.locator(".vote-step")).to_have_text(["−2", "−1", "0", "+1", "+2"])
        expect(ballot.form.locator(".vote-ends")).to_have_text(
            "−2 = Needs major work · +2 = Merge it"
        )
        ballot.vote("+2")
        ballot.submit()
        expect(rita.get_by_role("alert")).to_contain_text("Statement")
        expect(ballot.form.get_by_role("radio", name="+2")).to_be_checked()  # her vote is kept
        ballot.state("Small, clear and tested. Ship it.")
        ballot.submit()
        expect(rita.get_by_text("Review submitted")).to_be_visible()

        # Bo votes with the keyboard and disagrees
        context, bo = start_reviewing(browser, links[1], "Bo Reviewer")
        contexts.append(context)
        ballot = VotePage(bo)
        ballot.state("One print too many, and no test for it.")
        ballot.form.get_by_role("radio", name="0", exact=True).focus()
        bo.keyboard.press("ArrowLeft")
        expect(ballot.form.get_by_role("radio", name="−1")).to_be_checked()
        ballot.submit()
        expect(bo.get_by_text("Review submitted")).to_be_visible()
        expect(bo.locator("main")).not_to_contain_text("total")  # no summary for reviewers
    finally:
        for context in contexts:
            context.close()

    # Maya sees each vote with its review, and the round summed up
    page.get_by_role("link", name="Open the review space").click()
    page.get_by_role("link", name="Feedback received").click()
    page.get_by_role("link", name="Kale counter").click()
    main = page.locator("main")
    # in the order of Reviewer A and Reviewer B, which is not the order they reviewed in
    expect(main.locator(".tally")).to_have_text(
        re.compile(r"^Vote: (\+2, −1|−1, \+2) · total \+1 · average \+0\.5$")
    )
    expect(main).to_contain_text("+2: Merge it (−2 to +2)")
    expect(main).to_contain_text("Small, clear and tested. Ship it.")
    expect(main).to_contain_text("One print too many, and no test for it.")
    expect(main).not_to_contain_text("Rita")
