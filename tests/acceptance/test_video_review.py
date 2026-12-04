"""Video review (ADR 0037): an author hands over a video and a reviewer's address; the
reviewer plays it, steps back and forward, pins comments to a moment and to a stretch, and
comments on the whole video; the author finds each comment at its moment."""

from pathlib import Path

import pytest
from playwright.sync_api import Browser, Page, expect
from tests.acceptance.test_request_a_review import RequestReviewPage, unique

pytestmark = pytest.mark.acceptance

# WebM (VP8): every browser the tests run in plays it. The clip lasts 12 seconds.
CLIP = (Path(__file__).parent.parent / "fixtures" / "clip.webm").read_bytes()


class VideoPage:
    """A video with its steps, its line of marks and, for a reviewer, "Comment at"."""

    def __init__(self, page: Page, within: str = "") -> None:
        self.page = page
        self.root = page.locator(f"{within} .video-review".strip())
        self.now = self.root.locator(".video-now")
        self.marks = self.root.locator(".video-mark")

    def ready(self) -> None:
        expect(self.now).to_contain_text("/ 0:12")  # the player knows how long it is

    def press(self, name: str) -> None:
        self.root.get_by_role("button", name=name, exact=True).click()

    def at(self, clock: str) -> None:
        expect(self.now).to_have_text(f"{clock} / 0:12")

    def seconds(self) -> float:
        return self.root.locator("video").evaluate("video => video.currentTime")

    def comment(self, text: str) -> None:
        self.page.get_by_label("Comment", exact=True).fill(text)
        self.page.get_by_role("button", name="Add comment").click()
        expect(self.page.locator("#comments")).to_contain_text(text)


def test_a_reviewer_comments_at_moments_of_a_video_and_the_author_finds_them_there(
    page: Page, browser: Browser, base_url: str
):
    request = RequestReviewPage(page, base_url)
    request.sign_up_from_the_home_page("Vera Maker", unique("vera"))
    rita = unique("rita")

    # Vera hands over a video; the choice about downloads shows once the file is a video
    request.title("Pitch")
    download = page.get_by_label("Reviewers may download the video")
    expect(download).to_be_hidden()
    request.attach("vera-pitch.webm", CLIP, "video/webm")
    download.check()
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

        # The video is there with its steps, and may be downloaded: Vera said so
        video = VideoPage(reviewer)
        video.ready()
        expect(video.root.get_by_role("link", name="Download the video")).to_be_visible()
        expect(reviewer.locator("#comment-selected")).to_contain_text("press “Comment at …”")

        # Play and pause
        video.press("Play")
        expect(video.root.get_by_role("button", name="Pause", exact=True)).to_be_visible()
        video.press("Pause")
        expect(video.root.get_by_role("button", name="Play", exact=True)).to_be_visible()

        # Forward and back, five seconds at a time
        video.root.locator("video").evaluate("video => { video.currentTime = 0; }")
        video.at("0:00")
        video.press("Forward 5 s")
        video.at("0:05")
        video.press("Forward 5 s")
        video.at("0:10")
        video.press("Back 5 s")
        video.at("0:05")

        # A comment at a moment: the page comes back to it, with a numbered mark on the line
        video.press("Comment at 0:05")
        expect(reviewer.locator("#comment-selected")).to_have_text("Your comment is at 0:05.")
        video.comment("The sound drops here.")
        video.ready()
        expect(video.marks).to_have_count(1)
        expect(video.marks.first).to_have_text("1")
        video.at("0:05")

        # A stretch: from where the video is to where it is played on to
        video.press("Back 5 s")
        video.press("Comment at 0:00")
        video.press("Forward 5 s")
        video.at("0:05")
        reviewer.get_by_role("button", name="Now", exact=True).click()
        expect(reviewer.get_by_label("To", exact=True)).to_have_value("0:05.0")
        video.comment("This part is too fast.")
        video.ready()
        expect(reviewer.locator("#comments")).to_contain_text("0:00 to 0:05")
        expect(video.root.locator(".video-stretch")).to_have_count(1)

        # A moment picked, then given up: the comment is about the whole video
        video.press("Comment at 0:00")
        reviewer.get_by_role("button", name="About the whole video instead").click()
        expect(reviewer.locator("#comment-selected")).to_contain_text("the whole video")
        video.comment("A clear pitch.")
        comments = reviewer.locator("#comments li")
        expect(comments).to_have_count(3)
        expect(video.marks).to_have_count(2)

        # The list of comments and the marks both lead to the moment
        comments.get_by_role("link", name="0:05", exact=True).click()
        video.at("0:05")
        video.press("Forward 5 s")
        video.marks.nth(1).click()
        video.at("0:00")
        video.marks.first.click()
        assert abs(video.seconds() - 5.0) < 0.2

        reviewer.get_by_role("button", name="Submit review").click()
        expect(reviewer.get_by_text("Review submitted")).to_be_visible()
    finally:
        reviewer_ctx.close()

    # Vera reads the review and finds each comment at its moment of her video
    page.get_by_role("link", name="Open the review space").click()
    page.get_by_role("link", name="Feedback received").click()
    page.get_by_role("link", name="Pitch").click()
    main = page.locator("main")
    expect(main).to_contain_text("The sound drops here.")
    expect(main).to_contain_text("0:00 to 0:05")
    expect(main).to_contain_text("A clear pitch.")
    expect(main).not_to_contain_text("Rita")
    page.get_by_text("Show the comments on the video").click()
    video = VideoPage(page, ".pins-on-work")
    video.ready()
    expect(video.marks).to_have_count(2)
    video.marks.first.click()
    video.at("0:05")
    expect(page.get_by_role("button", name="Comment at 0:05")).to_have_count(0)  # she only reads


def test_an_avi_is_refused_with_what_to_do(page: Page, base_url: str):
    request = RequestReviewPage(page, base_url)
    request.sign_up_from_the_home_page("Ari Maker", unique("ari"))
    request.title("Old film")
    request.attach("film.avi", b"RIFF\xe8\x03\x00\x00AVI LIST" + b"\x00" * 200, "video/x-msvideo")
    request.type_reviewers(unique("rita"))
    request.send()
    alert = page.get_by_role("alert")
    expect(alert).to_contain_text("That is an .avi video, which web browsers cannot play.")
    expect(alert).to_contain_text("MP4 (H.264)")
