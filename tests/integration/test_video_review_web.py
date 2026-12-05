"""Video review through the web layer (ADR 0037): the file is kept outside the database and
sent in byte ranges, a comment is pinned to a moment or a stretch, the author decides
whether reviewers may download, and what a browser cannot play is refused in words."""

import struct
from pathlib import Path

from tests.integration.test_calls_web import create_call
from tests.integration.test_pdf_pins_web import find
from tests.integration.test_quick_review_web import NEW, organizer
from tests.integration.test_tenancy_web import Course, csrf_token, post
from tests.integration.web_fakes import make_harness

FIXTURES = Path(__file__).parent.parent / "fixtures"
MP4 = (FIXTURES / "clip.mp4").read_bytes()  # 12 seconds
WEBM = (FIXTURES / "clip.webm").read_bytes()
AVI = b"RIFF" + struct.pack("<I", 1000) + b"AVI LIST" + b"\x00" * 200


def padded(megabytes: int) -> bytes:
    """The same film in a larger file: free space in a box of its own after the last box."""
    room = megabytes * 1_000_000
    return MP4 + struct.pack(">I", 8 + room) + b"free" + b"\x00" * room


class VideoReview:
    """Sam's talk, and Sue asked to review it."""

    def __init__(
        self, anonymity: str = "reviewers_hidden", *, download: bool = False, **site
    ) -> None:
        self.c = Course(**site)  # `site`: the site's rule for removing videos, and its price
        self.sam = self.c.join_student("sam@x.fi", "Sam")
        self.sue = self.c.join_student("sue@x.fi", "Sue")
        self.call = create_call(self.c, "Talk", "video")
        r = self.hand_in(MP4, "sam-talk.mp4", download=download)
        assert r.status_code == 303, r.text
        self.work = r.headers["location"]
        rounds = f"{self.call}/rounds"
        post(self.c.teacher, rounds, {"per_submission": "1", "strategy": "manual",
             "release": "each", "anonymity": anonymity}, page=rounds)  # fmt: skip
        page = self.c.teacher.get(rounds).text
        round_id = find(r"/rounds/(\w+)/edit", page)
        data = {
            "submission_id": find(r'<option value="(\w+)">My talk', page),
            "reviewer": find(r'<option value="(user:\w+)">Sue', page),
        }
        post(self.c.teacher, f"/rounds/{round_id}/tasks", data, page=rounds)
        self.task = find(r'href="(/tasks/\w+)"', self.sue.get(f"{self.c.space}/reviews").text)

    def hand_in(self, content: bytes, name: str, *, download: bool = False, client=None):
        client = client or self.sam
        data = {"csrf": csrf_token(client, self.call), "title": "My talk"}
        if download:
            data["opt_download"] = "on"
        return client.post(
            f"{self.call}/submissions", data=data, files={"file": (name, content, "video/mp4")}
        )

    def comment(self, body: str, **pin: str):
        return post(self.sue, f"{self.task}/annotations", {**pin, "body": body}, page=self.task)

    def kept(self) -> list[Path]:
        return [p for p in self.c.h.files_dir.rglob("*") if p.is_file()]


def test_the_video_is_kept_as_a_file_and_the_review_page_plays_it():
    s = VideoReview()
    assert [p.read_bytes() for p in s.kept()] == [MP4]
    page = s.sue.get(s.task).text
    assert "data-annotatable" in page and 'data-video data-seconds="12.0"' in page
    assert f'<video controls preload="metadata" playsinline src="{s.task}/raw"' in page
    assert 'controlslist="nodownload"' in page and "Download the video" not in page
    assert "js/video-review.js" in page
    own = s.sam.get(s.work).text
    assert f'src="{s.work}/revisions/1/raw"' in own and f"{len(MP4)} bytes" in own


def test_the_file_is_sent_in_the_byte_ranges_the_player_asks_for():
    s = VideoReview()
    whole = s.sue.get(f"{s.task}/raw")
    assert whole.status_code == 200 and whole.content == MP4
    assert whole.headers["content-type"] == "video/mp4"
    assert whole.headers["accept-ranges"] == "bytes"
    assert whole.headers["x-content-type-options"] == "nosniff"
    assert whole.headers["cache-control"].startswith("private")
    # never the author's file name: the reviewer may not know who made the video
    assert whole.headers["content-disposition"] == 'inline; filename="work.mp4"'
    piece = s.sue.get(f"{s.task}/raw", headers={"Range": "bytes=100-299"})
    assert piece.status_code == 206 and piece.content == MP4[100:300]
    assert piece.headers["content-range"] == f"bytes 100-299/{len(MP4)}"
    tail = s.sam.get(f"{s.work}/revisions/1/raw", headers={"Range": "bytes=-50"})
    assert tail.status_code == 206 and tail.content == MP4[-50:]
    assert 'filename="sam-talk.mp4"' in tail.headers["content-disposition"]
    past = s.sue.get(f"{s.task}/raw", headers={"Range": f"bytes={len(MP4) + 5}-"})
    assert past.status_code == 416


def test_only_who_may_see_the_work_gets_the_file():
    s = VideoReview()
    pat = s.c.join_student("pat@x.fi", "Pat")
    assert pat.get(f"{s.task}/raw").status_code in (403, 404)
    assert pat.get(f"{s.work}/revisions/1/raw").status_code in (403, 404)
    assert s.sue.get(f"{s.work}/revisions/1/raw").status_code in (403, 404)
    assert s.c.h.new_client().get(f"{s.task}/raw").status_code in (303, 401, 403, 404)


def test_the_author_decides_whether_reviewers_may_download():
    kept = VideoReview()
    refused = kept.sue.get(f"{kept.task}/raw", params={"download": "1"})
    assert refused.status_code == 403 and "for watching here" in refused.text
    mine = kept.sam.get(f"{kept.work}/revisions/1/raw", params={"download": "1"})
    assert mine.status_code == 200  # the author's own choice does not bind the author
    assert mine.headers["content-disposition"].startswith("attachment")
    offered = VideoReview(download=True)
    page = offered.sue.get(offered.task).text
    assert f'href="{offered.task}/raw?download=1"' in page and "Download the video" in page
    assert "nodownload" not in page
    got = offered.sue.get(f"{offered.task}/raw", params={"download": "1"})
    assert got.status_code == 200 and got.content == MP4
    assert got.headers["content-disposition"] == 'attachment; filename="work.mp4"'


def test_the_form_that_hands_a_video_in_offers_the_choice_and_says_the_limit():
    c = Course()
    sam = c.join_student("sam@x.fi", "Sam")
    page = sam.get(create_call(c, "Talk", "video")).text
    assert '<input type="checkbox" name="opt_download"> Reviewers may download the video' in page
    assert "(up to 95 MB)" in page and 'accept=".mp4,.m4v,.webm,video/mp4,video/webm"' in page
    essay = sam.get(create_call(c, "Report", "pdf")).text
    assert "opt_download" not in essay and "(up to 10 MB)" in essay


def test_a_comment_is_pinned_to_a_moment_or_a_stretch_or_is_about_the_whole_video():
    s = VideoReview()
    r = s.comment("The sound drops here.", at="5.42", to="")
    assert r.status_code == 303 and r.headers["location"] == f"{s.task}#t=5.4"
    r = s.comment("This part is too fast.", at="0:07", to="0:10.5", quote="", start="", end="")
    assert r.headers["location"] == f"{s.task}#t=7.0"
    assert s.comment("A clear talk.").headers["location"] == f"{s.task}#comments"
    page = s.sue.get(s.task).text
    assert '<a href="#t=5.4" hx-boost="false">0:05</a>' in page
    assert '<a href="#t=7.0" hx-boost="false">0:07 to 0:10</a>' in page
    assert page.count("data-pin=") == 2 and 'data-pin-text="The sound drops here."' in page
    assert "&#34;at&#34;: &#34;7.0&#34;" in page and "About the whole work" in page
    late = s.comment("After the end", at="40")
    assert late.status_code == 400 and "after the end of the video" in late.text
    assert s.comment("No moment", at="soon").status_code == 400
    assert s.comment("Only an end", to="5").status_code == 400


def test_the_author_finds_each_comment_at_its_moment_on_reviews_received():
    s = VideoReview()
    s.comment("The sound drops here.", at="5.4")
    s.comment("A clear talk.")
    post(s.sue, s.task, {"intent": "submit", "version": "1"}, page=s.task)
    feedback = s.sam.get(f"{s.work}/feedback").text
    assert "Show the comments on the video" in feedback
    assert f'src="{s.work}/revisions/1/raw"' in feedback and "data-video" in feedback
    assert 'data-pin-label="1"' in feedback and "0:05" in feedback
    assert 'data-pin-text="The sound drops here."' in feedback and "On the whole work:" in feedback


def test_a_webm_is_taken_and_served_as_webm():
    s = VideoReview()
    r = s.hand_in(WEBM, "sue-talk.webm", client=s.sue)
    assert r.status_code == 303
    raw = s.sue.get(f"{r.headers['location']}/revisions/1/raw")
    assert raw.headers["content-type"] == "video/webm" and raw.content == WEBM
    assert "data-seconds" not in s.sue.get(r.headers["location"]).text  # the player finds out


def test_an_avi_is_refused_with_what_to_do_and_nothing_is_kept():
    s = VideoReview()
    r = s.hand_in(AVI, "talk.avi", client=s.sue)
    assert r.status_code == 400
    assert "That is an .avi video, which web browsers cannot play." in r.text
    assert "MP4 (H.264)" in r.text and "HandBrake" in r.text
    assert len(s.kept()) == 1  # Sam's, from before


def test_a_video_that_does_not_fit_the_persons_allowance_is_refused():
    s = VideoReview()
    s.c.h.entitlements.files = len(MP4) + 100
    r = s.hand_in(WEBM, "talk.webm", client=s.sue)
    assert r.status_code == 400 and "does not fit" in r.text and len(s.kept()) == 1
    again = post(s.sam, f"{s.work}/revisions", {}, page=s.work)  # no file: asked for one
    assert again.status_code == 400
    token = csrf_token(s.sam, s.work)
    more = s.sam.post(
        f"{s.work}/revisions", data={"csrf": token}, files={"file": ("v2.webm", WEBM, "video/webm")}
    )
    assert more.status_code == 400 and "You keep" in more.text


def test_a_new_version_of_a_video_is_kept_beside_the_first():
    s = VideoReview()
    token = csrf_token(s.sam, s.work)
    r = s.sam.post(
        f"{s.work}/revisions",
        data={"csrf": token, "opt_download": "on"},
        files={"file": ("v2.webm", WEBM, "video/webm")},
    )
    assert r.status_code == 303 and len(s.kept()) == 2
    assert s.sam.get(f"{s.work}/revisions/2/raw").content == WEBM
    assert s.sam.get(f"{s.work}/revisions/1/raw").content == MP4
    assert s.sue.get(f"{s.task}/raw").content == MP4  # the review stays on what was sent


def test_a_video_over_ten_megabytes_is_read_from_where_the_upload_put_it():
    s = VideoReview()
    large = padded(13)
    r = s.hand_in(large, "long.mp4", client=s.sue)
    assert r.status_code == 303, r.text
    assert s.sue.get(f"{r.headers['location']}/revisions/1/raw").content == large
    essay = create_call(s.c, "Report", "pdf")
    token = csrf_token(s.sue, essay)
    r = s.sue.post(
        f"{essay}/submissions",
        data={"csrf": token, "title": "Big"},
        files={"file": ("big.pdf", b"%PDF-1.7\n" + b"0" * 13_000_000, "application/pdf")},
    )
    assert r.status_code == 400 and "too large" in r.text  # other kinds stay at 10 MB


# --- Request a review ---------------------------------------------------------------------------


def request_review(client, content: bytes, name: str, **more: str):
    data = {"csrf": csrf_token(client, NEW), "emails": "rae@x.fi", "title": "", **more}
    return client.post("/review", data=data, files={"file": (name, content, "video/mp4")})


def test_request_a_review_takes_a_video_and_keeps_the_download_choice():
    h, ann = organizer()
    form = ann.get(NEW).text
    assert 'data-for-files=".mp4,.m4v,.webm,video/mp4,video/webm"' in form
    assert 'name="opt_download"' in form and "a video up to 95 MB" in form
    r = request_review(ann, MP4, "pitch.mp4", opt_download="on")
    assert r.status_code == 200, r.text
    assert [p.read_bytes() for p in h.files_dir.rglob("*") if p.is_file()] == [MP4]
    call = find(r'href="(/calls/\w+)/rounds"', r.text)
    work = find(r'href="(/submissions/\w+)"', ann.get(call).text)
    page = ann.get(work).text
    assert "data-video" in page and "Download the video" in page and "pitch" in page


def test_request_a_review_takes_a_large_video_from_someone_signed_in_only():
    h = make_harness()
    large = padded(13)
    visitor = request_review(h.new_client(), large, "long.mp4")
    assert visitor.status_code == 413
    _, ann = organizer(h=h)
    r = request_review(ann, large, "long.mp4")
    assert r.status_code == 200, r.text
    kept = [p for p in h.files_dir.rglob("*") if p.is_file()]
    assert len(kept) == 1 and kept[0].stat().st_size == len(large)


def test_request_a_review_refuses_what_is_not_a_playable_video_in_words():
    h, ann = organizer()
    r = request_review(ann, AVI, "pitch.avi", opt_download="on")
    assert r.status_code == 400 and "That is an .avi video" in r.text
    assert 'name="opt_download" checked' in r.text  # what was ticked is still ticked
    h.entitlements.files = 10
    r = request_review(ann, MP4, "pitch.mp4")
    assert r.status_code == 400 and "does not fit" in r.text
    assert not [p for p in h.files_dir.rglob("*") if p.is_file()]
    assert "pitch" not in ann.get("/spaces").text  # nothing was made for it


def test_a_visitors_small_video_and_choice_are_kept_while_they_sign_in():
    h = make_harness()
    visitor = h.new_client()
    r = request_review(visitor, MP4, "pitch.mp4", opt_download="on")
    assert r.status_code == 303 and "/login?next=" in r.headers["location"]
    kept = next(iter(h.prepared_repo._rows.values()))
    assert kept.options == ("download",) and kept.file_content == MP4
    assert not [p for p in h.files_dir.rglob("*") if p.is_file()]  # only an account keeps files
    r = request_review(h.new_client(), padded(10), "long.mp4")
    assert r.status_code == 400 and "Sign in first to upload a file over 10 MB" in r.text
