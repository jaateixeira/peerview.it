"""Colleague reviews (ADR 0041): in a group project, each member reviews each colleague on
contribution, communication and reliability. The teacher sees each member's scores with
names; when the teacher shows them, each member reads what colleagues wrote about them as
"Colleague A", and never what was written about anyone else."""

import re

import pytest
from playwright.sync_api import Browser, BrowserContext, Page, expect
from tests.acceptance.test_calls import TeacherPage
from tests.acceptance.test_members_review_groups import GroupsPage, RoundFormPage, join

pytestmark = pytest.mark.acceptance

TEAMS = {"Team Red": ("Rae", "Rob"), "Team Blue": ("Bea", "Ben")}
LEVELS = {"Contribution": 3, "Communication": 4, "Reliability": 2}  # 1 to 4 on each


class ColleaguePage:
    """A member's review of one colleague: questions only, no work beside them."""

    def __init__(self, page: Page) -> None:
        self.page = page

    def question(self, title: str):
        return self.page.locator("fieldset.criterion").filter(
            has=self.page.locator("legend", has_text=re.compile(f"^{title}"))
        )

    def answer(self, levels: dict[str, int], comment: str) -> None:
        for title, level in levels.items():
            self.question(title).get_by_role("radio").nth(level - 1).check()
        self.question("Comment").locator("textarea").fill(comment)
        self.page.get_by_role("button", name="Submit review").first.click()
        expect(self.page.get_by_text("Submitted").first).to_be_visible()


def test_members_review_their_colleagues_and_read_what_was_said_about_them(
    page: Page, browser: Browser, base_url: str
):
    teacher = TeacherPage(page, base_url)
    link = teacher.create_course()
    contexts: list[BrowserContext] = []
    try:
        students: dict[str, Page] = {}
        for members in TEAMS.values():
            for name in members:
                ctx, students[name] = join(browser, link, name)
                contexts.append(ctx)

        # Groups, a group project, and each group's project handed in
        page.reload()
        groups = GroupsPage(page)
        for team, members in TEAMS.items():
            groups.make(team, members)
        page.get_by_role("link", name="Assignments").click()
        page.get_by_label("Title").fill("Project")
        page.get_by_label("Kind of work").select_option("Text")
        page.get_by_text("Groups submit together").click()
        page.get_by_role("button", name="Create assignment").click()
        expect(page.get_by_role("heading", name="Project", level=1)).to_be_visible()
        for team, (first, _) in TEAMS.items():
            student = students[first]
            student.get_by_role("link", name="Assignments").click()
            student.get_by_role("link", name="Project").click()
            student.get_by_label("Title").fill(f"{team} project")
            student.get_by_label("Your text").fill(f"What {team} built.")
            student.get_by_role("button", name="Submit").click()
            expect(student.get_by_role("heading", name=f"{team} project", level=1)).to_be_visible()

        # A round of colleague reviews only, colleagues anonymous to each other
        page.reload()
        page.get_by_role("link", name="Review rounds").click()
        form = RoundFormPage(page)
        form.form.wait_for()
        form.per_member.fill("0")
        form.form.get_by_label("Each member also reviews each colleague in their group").check()
        expect(form.form.get_by_label("Questions about each colleague")).to_have_value("")
        expect(form.form.get_by_label("Members see which colleague wrote what")).not_to_be_checked()
        form.form.get_by_role("button", name="Create round").click()
        expect(page.locator("#round-1")).to_contain_text(
            "Each member reviews each colleague (anonymous to each other)"
        )
        page.get_by_role("button", name="Allocate reviewers (round 1)").click()
        expect(page.get_by_text("Made 4 reviews of colleagues.")).to_be_visible()

        # Each member reviews their one colleague, on a page about them
        said = {"Rae": "Rob kept the tests green.", "Rob": "Rae planned the work.",
                "Bea": "Ben drew the diagrams.", "Ben": "Bea wrote the report."}  # fmt: skip
        for members in TEAMS.values():
            for name in members:
                colleague = next(m for m in members if m != name)
                student = students[name]
                student.get_by_role("link", name="Spaces").first.click()
                student.get_by_role("link", name="Software Engineering").click()
                student.get_by_role("link", name="My reviews").click()
                card = student.locator("li.card")
                expect(card).to_have_count(1)
                card.get_by_role("link", name=f"About {colleague}, your colleague").click()
                expect(student.get_by_role("heading", name=f"About {colleague}")).to_be_visible()
                expect(student.get_by_role("heading", name="The work")).to_have_count(0)
                ColleaguePage(student).answer(LEVELS, said[name])

        # The teacher sees each member's scores, and who said what
        page.get_by_role("link", name="Colleague reviews: scores per member").click()
        expect(page.get_by_role("heading", name="Colleague reviews, round 1")).to_be_visible()
        rob = page.locator("tr", has=page.get_by_role("cell", name="Rob", exact=True))
        expect(rob).to_contain_text("1 of 1")
        expect(rob).to_contain_text("3.0 of 4")
        expect(rob).to_contain_text("75%")
        page.get_by_text("What colleagues wrote about Rob").click()
        expect(page.get_by_text("Rae: Rob kept the tests green.")).to_be_visible()

        # Nothing shows to members until the teacher shows it; then all at once
        rob_page = students["Rob"]
        rob_page.get_by_role("link", name="Spaces").first.click()
        rob_page.get_by_role("link", name="Software Engineering").click()
        rob_page.get_by_role("link", name="Feedback received").click()
        rob_page.get_by_role("link", name="Team Red project").click()
        part = rob_page.locator("#colleagues")
        expect(part).to_contain_text("1 of 1 colleague have written about you.")
        expect(part).not_to_contain_text("Rob kept the tests green.")

        page.get_by_role("link", name="Review rounds").click()
        page.get_by_role("button", name="Show authors the reviews now (round 1)").click()

        rob_page.reload()
        expect(part.get_by_role("heading", name="Colleague A")).to_be_visible()
        expect(part).to_contain_text("Rob kept the tests green.")
        expect(part).to_contain_text("you know who wrote this")
        expect(part).not_to_contain_text("Rae planned the work.")  # that is about Rae
        expect(part).not_to_contain_text("Rae:")
    finally:
        for ctx in contexts:
            ctx.close()
