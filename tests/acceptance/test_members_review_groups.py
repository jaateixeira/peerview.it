"""Group work, reviewed by members alone (ADR 0040): a teacher puts students in groups, each
group hands in a project, and in the review round each member reviews another group's
project on their own. Two groups never review each other, and each group reads the reviews
of its project."""

import uuid

import pytest
from playwright.sync_api import Browser, BrowserContext, Page, expect
from tests.acceptance.test_anonymous_feedback import FeedbackPage
from tests.acceptance.test_calls import PASSWORD, TeacherPage
from tests.acceptance.test_editor_runs_peer_review import ReviewerPage

pytestmark = pytest.mark.acceptance

TEAMS = {"Team Red": ("Rae", "Rob"), "Team Blue": ("Bea", "Ben"), "Team Green": ("Gil", "Gus")}


def join(browser: Browser, link: str, name: str) -> tuple[BrowserContext, Page]:
    ctx = browser.new_context()
    student = ctx.new_page()
    student.goto(link)
    student.get_by_role("link", name="Create an account").click()
    student.get_by_label("Name").fill(name)
    student.get_by_label("Email").fill(f"{uuid.uuid4().hex[:8]}@example.org")
    student.get_by_label("Password").fill(PASSWORD)
    student.get_by_role("button", name="Sign up").click()
    student.get_by_role("button", name="Join").click()
    expect(student.get_by_role("heading", name="Software Engineering", level=1)).to_be_visible()
    return ctx, student


class GroupsPage:
    """The teacher's groups, on the course page."""

    def __init__(self, page: Page) -> None:
        self.page = page

    def make(self, name: str, members: tuple[str, ...]) -> None:
        self.page.get_by_label("Name").last.fill(name)
        self.page.get_by_role("button", name="Create group").click()
        group = self.page.locator(".group", has=self.page.get_by_role("heading", name=name))
        for member in members:
            group.get_by_label(f"Add to {name}").select_option(label=member)
            group.get_by_role("button", name="Add", exact=True).click()
            group = self.page.locator(".group", has=self.page.get_by_role("heading", name=name))
            expect(group).to_contain_text(member)


class RoundFormPage:
    """Round 1's form, in a group assignment."""

    def __init__(self, page: Page) -> None:
        self.page = page
        self.form = page.locator("form", has=page.get_by_role("heading", name="Add round 1"))
        self.per_member = self.form.get_by_label(
            "Each member reviews this many works of other groups"
        )
        self.per_work = self.form.get_by_label("Reviews each submission gets")
        self.allocation = self.form.get_by_label("Allocation")

    def who(self, choice: str) -> None:
        self.form.get_by_role("radio", name=choice).check()


def test_each_member_reviews_another_groups_project_alone(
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

        # The teacher puts them in three groups and asks for a project from each group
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

        # One member of each group hands in its project
        for team, (first, _) in TEAMS.items():
            student = students[first]
            student.get_by_role("link", name="Assignments").click()
            student.get_by_role("link", name="Project").click()
            expect(student.get_by_role("heading", name=f"Submit for {team}")).to_be_visible()
            student.get_by_label("Title").fill(f"{team} project")
            student.get_by_label("Your text").fill(f"What {team} built.")
            student.get_by_role("button", name="Submit").click()
            expect(student.get_by_role("heading", name=f"{team} project", level=1)).to_be_visible()

        # The round form asks who reviews; each member alone is the default
        page.reload()
        page.get_by_role("link", name="Review rounds").click()
        form = RoundFormPage(page)
        expect(form.form.get_by_role("radio", name="Each member alone")).to_be_checked()
        expect(form.per_member).to_be_visible()
        expect(form.per_work).to_be_hidden()
        expect(form.allocation).to_have_value("across_groups")
        form.who("Each group together, one shared review")
        expect(form.per_member).to_be_hidden()
        expect(form.per_work).to_be_visible()
        expect(form.allocation).to_have_value("random")
        form.who("Each member alone")
        expect(form.allocation).to_have_value("across_groups")
        form.per_member.fill("1")
        form.form.get_by_label("Authors see the reviews").select_option(value="complete_or_due")
        form.form.get_by_role("button", name="Create round").click()
        round_1 = page.locator("#round-1")
        expect(round_1).to_contain_text("Each member reviews 1 work of other groups, alone.")
        page.get_by_role("button", name="Allocate reviewers (round 1)").click()
        expect(page.get_by_text("Allocated 6 reviews.")).to_be_visible()

        # Each member reviews one project, never their own group's, and hands it in
        reviewed: dict[str, str] = {}
        for team, members in TEAMS.items():
            for name in members:
                student = students[name]
                me = ReviewerPage(student)
                me.my_reviews()
                cards = student.locator("li.card")
                expect(cards).to_have_count(1)
                expect(cards.first).not_to_contain_text(f"{team} project")
                reviewed[name] = cards.first.inner_text()
                cards.first.locator("a").first.click()
                expect(student.get_by_role("heading", name="The work", exact=True)).to_be_visible()
                me.add_comment("built", f"{name} read this closely.")
                student.get_by_role("button", name="Submit review").click()
                expect(student.get_by_text("Review submitted")).to_be_visible()

        # Both members of a group reviewed the same other group: never a swap
        target = {
            team: next(t for t in TEAMS if f"{t} project" in reviewed[members[0]])
            for team, members in TEAMS.items()
        }
        for team, members in TEAMS.items():
            assert f"{target[team]} project" in reviewed[members[1]]
            assert target[target[team]] != team

        # Each group reads two reviews of its project, from members it does not see named
        for team, members in TEAMS.items():
            reader = students[members[1]]
            FeedbackPage(reader).open_work(f"{team} project")
            main = reader.locator("main")
            expect(main.locator(".review-received")).to_have_count(2)
            expect(main).to_contain_text("Reviewer A")
            expect(main).to_contain_text("read this closely.")
    finally:
        for ctx in contexts:
            ctx.close()
