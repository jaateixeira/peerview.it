"""Removing videos (ADR 0038): the daily job emails an author three days before her video
leaves the server, the link in the email downloads it, and after the day her work's page
says the video was removed while the rest of the page stays."""

import os
import re
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect
from tests.acceptance.test_request_a_review import RequestReviewPage, unique

from peerview import bootstrap
from peerview.adapters.settings import load_settings
from peerview.domain.removal import RemovalRule

pytestmark = pytest.mark.acceptance

CLIP = (Path(__file__).parent.parent / "fixtures" / "clip.webm").read_bytes()


class RemovalJob:
    """The job cron runs, on the site's own database, folder and mail, at a day we choose."""

    def __init__(self, rule: RemovalRule) -> None:
        settings = replace(load_settings(os.environ), removal_rule=rule)
        self.job = bootstrap.build_file_removal(settings)
        self.days = 0.0
        self.job._now = lambda: datetime.now(UTC) + timedelta(days=self.days)
        # Only the videos of this scenario: the database is shared with other scenarios,
        # and with whoever runs the tests on their own machine.
        started = datetime.now(UTC) - timedelta(seconds=5)
        every = self.job._calls.revisions_of_kinds
        self.job._calls.revisions_of_kinds = lambda kinds, only=None: [  # type: ignore[method-assign]
            revision for revision in every(kinds, only) if revision.created_at >= started
        ]

    def run_on_day(self, days: float):
        self.days = days
        return self.job.run()


def test_an_author_is_told_before_her_video_goes_and_then_her_page_says_it_was_removed(
    page: Page, base_url: str, outbox
):
    job = RemovalJob(RemovalRule(reviewed_days=1))
    request = RequestReviewPage(page, base_url)
    email = unique("vera")
    request.sign_up_from_the_home_page("Vera Maker", email)
    request.confirm_email(outbox, email)  # the job only writes to a confirmed address

    # Vera asks for a review of her video; the reviews are due in two weeks
    request.title("Pitch")
    request.attach("vera-pitch.webm", CLIP, "video/webm")
    request.type_reviewers(unique("rita"))
    request.send()
    expect(page.get_by_role("heading", name="Sent!")).to_be_visible()

    # The site keeps a video one day after its review is over, and tells people 3 days before
    assert not [m for m in outbox.sent if m[0] == email and "leaves peerview.it" in m[1]]
    job.run_on_day(5)  # the round is still open: nothing happens
    assert not [m for m in outbox.sent if m[0] == email and "leaves peerview.it" in m[1]]

    job.run_on_day(16)  # the round closed two days ago
    (mail,) = [m for m in outbox.sent if m[0] == email and "leaves peerview.it" in m[1]]
    assert 'Your video "Pitch" leaves peerview.it on' in mail[1]
    # this site sells more time (ADR 0039): the email names the price, for an organizer
    assert "an organizer of the review space can keep it for 30 more days, for €0.10" in mail[2]
    link = re.search(r"\S+/raw\?download=1", mail[2])
    work = re.search(r"\S+/submissions/\w+$", mail[2], re.MULTILINE)
    assert link and work

    # The link in the email downloads her video, so she can keep a copy
    with page.expect_download() as got:
        page.evaluate("address => { window.location.href = address; }", link.group())
    assert Path(got.value.path()).read_bytes() == CLIP

    # Her page still plays the video until the day
    job.run_on_day(18.9)
    page.goto(work.group())
    expect(page.locator(".video-review video")).to_be_visible()

    # After the day the video is gone; the page says so and keeps the rest
    job.run_on_day(19.1)
    page.reload()
    expect(page.locator(".video-review video")).to_have_count(0)
    expect(page.locator(".video-gone")).to_contain_text("This video was removed from peerview.it")
    expect(page.locator(".video-gone")).to_contain_text("The reviews and the comments stay.")
    expect(page.get_by_role("heading", name="Pitch")).to_be_visible()
    expect(page.get_by_role("link", name="Reviews received")).to_be_visible()
