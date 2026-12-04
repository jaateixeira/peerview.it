"""The job that removes videos (ADR 0038): it tells the authors first, waits its days,
removes only the file, and leaves alone what is still under review or asked to be kept."""

from __future__ import annotations

import io
import json
from datetime import timedelta
from itertools import count
from pathlib import Path

import pytest

from peerview.adapters.files import DiskFileStore
from peerview.adapters.persistence.memory_files import InMemoryFileLedger, InMemoryRemovalRepository
from peerview.application.artifacts import ArtifactRegistry, Upload
from peerview.application.file_removal import FileRemovalService
from peerview.application.tenancy import NotFound
from peerview.domain.calls import SubmissionId
from peerview.domain.identity import Email
from peerview.domain.removal import RemovalRule
from peerview.plugins.pdf import PdfArtifact
from peerview.plugins.text import TextArtifact
from peerview.plugins.video import VideoArtifact
from tests.unit.test_calls_service import PAT, SAM, SUE, TINA
from tests.unit.test_feedback_service import FeedbackWorld

BASE = "https://peerview.example"
DAY = timedelta(days=1)
MP4 = (Path(__file__).parent.parent / "fixtures" / "clip.mp4").read_bytes()
OTHER = MP4 + b"\x00\x00\x00\x10free" + b"\x00" * 8  # another film
VIDEO = VideoArtifact()
RULE = RemovalRule(reviewed_days=30, unreviewed_days=60)


class RemovalWorld(FeedbackWorld):
    """The feedback world, where Sam, Sue and Pat each handed in an essay, plus a folder of
    kept files and the removal job. A video is added to a work as a new revision."""

    def __init__(self, tmp_path: Path, rule: RemovalRule = RULE, **kw) -> None:
        super().__init__(**kw)
        ids = count(1)
        self.folder = tmp_path / "files"
        self.ledger = InMemoryFileLedger()
        self.files = DiskFileStore(self.folder, self.ledger, lambda: f"k{next(ids)}", self.clock)
        self.records = InMemoryRemovalRepository()
        self.start = self.clock.now
        self.job = self.job_with(rule)

    def job_with(self, rule: RemovalRule, files=...) -> FileRemovalService:
        return FileRemovalService(
            self.c._repo,
            self.rr._repo,
            self.review_repo,
            self.t._repo,
            self.users,
            ArtifactRegistry([TextArtifact(), PdfArtifact(), VIDEO]),
            self.files if files is ... else files,
            self.records,
            self.outbox,
            BASE,
            self.clock,
            rule,
        )

    def video(self, user=SAM, content: bytes = MP4, submission=None):
        """`user` hands in a video as the next revision of a work (their own essay's)."""
        submission = submission or self.subs[user]
        kept = self.files.keep(
            io.BytesIO(content), owner=user, org_id=submission.org_id, media_type="video/mp4"
        )
        artifact = VIDEO.with_file(VIDEO.ingest(Upload(content=content, filename="t.mp4")), kept)
        return self.c._repo.add_revision(submission.id, artifact, user, self.clock())

    def on_day(self, days: float):
        self.clock.now = self.start + days * DAY
        return self.job.run()

    def on_disk(self) -> list[Path]:
        return [p for p in self.folder.rglob("*") if p.is_file()]

    def note_of(self, user=SAM, number: int = 2) -> dict:
        revision = self.c._repo.get_revision(self.subs[user].id, number)
        assert revision is not None
        return json.loads(revision.artifact.content)

    def reviewed(self, user=SAM, *, closes_in: float = 7, **kw):
        """A round reviews the work: Sue reviews it and hands her review in."""
        round_ = self.new_round(closes_at=self.clock.now + closes_in * DAY, **kw)
        (task,) = self.assign(round_, user, SUE)
        self.hand_in(SUE, task)
        return round_


@pytest.fixture
def w(tmp_path) -> RemovalWorld:
    return RemovalWorld(tmp_path)


def test_a_site_that_set_no_days_removes_nothing(tmp_path):
    w = RemovalWorld(tmp_path, RemovalRule())
    w.video()
    report = w.on_day(5000)
    assert (report.told, report.removed, report.kept) == ([], [], 1)
    assert len(w.on_disk()) == 1 and not w.outbox.sent


def test_the_author_is_told_three_days_before_a_video_never_sent_to_review_goes(w):
    w.video()
    assert w.on_day(56).told == [] and not w.outbox.sent
    report = w.on_day(57)
    assert report.told == [w.subs[SAM].id] and report.removed == []
    ((to, subject, body),) = w.outbox.sent
    assert to == "sam@x.fi"
    assert subject == 'Your video "sam essay" leaves peerview.it on 11 January 2027'
    assert f"{BASE}/submissions/{w.subs[SAM].id}/revisions/2/raw?download=1" in body
    assert "download it before then" in body and "The reviews and the comments stay" in body
    assert "it was handed in on 12 November 2026 and has not been sent to review" in body
    assert "an organizer of the review space can ask us" in body and f"{BASE}/contact" in body
    assert "pay" not in body.lower()  # nobody is asked to pay in this step
    assert w.on_day(58).told == [] and len(w.outbox.sent) == 1  # told once
    assert len(w.on_disk()) == 1


def test_on_its_day_only_the_video_file_goes(w):
    revision = w.video()
    before = VIDEO.render_html(revision.artifact, "/raw")
    w.on_day(57)
    assert w.on_day(59.9).removed == []
    report = w.on_day(60)
    assert report.removed == [w.subs[SAM].id] and report.freed == len(MP4)
    assert w.on_disk() == [] and w.files.kept_by(SAM) == 0  # the room is the person's again
    note = w.note_of()
    assert note == {"seconds": 12.0, "download": False, "removed": "2027-01-11"}
    gone = w.c._repo.get_revision(w.subs[SAM].id, 2)
    assert gone is not None and gone.artifact.size == 0 and gone.artifact.filename == "t.mp4"
    page = VIDEO.render_html(gone.artifact, "/raw")
    assert "<video" in before and "<video" not in page and "data-video" not in page
    assert "This video was removed from peerview.it on 11 January 2027." in page
    assert "The reviews and the comments stay." in page
    assert VIDEO.file_of(gone.artifact) is None and not VIDEO.offers_download(gone.artifact)
    assert VIDEO.check_selector(gone.artifact, {"at": "5"}) == {"at": "5.0"}  # moments stay
    first = w.c._repo.get_revision(w.subs[SAM].id, 1)
    assert first is not None and first.artifact.content == b"Hello"  # the essay is untouched
    assert w.on_day(61).removed == [] and len(w.outbox.sent) == 1


def test_a_video_is_never_removed_sooner_than_three_days_after_its_email(w):
    w.video()
    assert w.on_day(100).told == [w.subs[SAM].id]  # the job did not run for a while
    assert "leaves peerview.it on 23 February 2027" in w.outbox.sent[0][1]
    assert w.on_day(102.9).removed == [] and len(w.on_disk()) == 1
    assert w.on_day(103).removed == [w.subs[SAM].id]


def test_a_video_under_review_stays_until_its_review_is_over(w):
    w.video()
    w.reviewed(closes_in=7)
    assert w.on_day(5).told == []  # the round is open
    assert w.on_day(7 + 26).told == []  # over on day 7; due on day 37
    report = w.on_day(7 + 27)
    assert report.told == [w.subs[SAM].id]
    assert "its review is over (since 19 November 2026)" in w.outbox.sent[-1][2]
    assert w.on_day(37).removed == [w.subs[SAM].id]
    assert w.sam_feedback().reviews  # the reviews stay readable


def test_a_round_with_no_due_time_or_with_reviews_held_back_keeps_the_video(w):
    w.video()
    round_ = w.new_round(release_key="manual", closes_at=w.clock.now + 7 * DAY)
    (task,) = w.assign(round_, SAM, SUE)
    w.hand_in(SUE, task)
    assert w.on_day(400).told == []  # the organizer has not released the reviews
    w.fb.release(TINA, round_.id)
    assert w.on_day(400 + 26).told == [] and w.on_day(400 + 27).told == [w.subs[SAM].id]

    w.video(PAT)
    open_ended = w.new_round()
    w.assign(open_ended, PAT, SUE)
    assert w.subs[PAT].id not in w.on_day(5000).told


def test_a_work_whose_invited_reviewer_has_not_started_counts_as_sent_to_review(w):
    from peerview.domain.identity import Email as Address
    from peerview.domain.invitations import Invitation

    w.video()
    round_ = w.new_round(closes_at=w.clock.now + 14 * DAY)
    w.rr._repo.add_invitation(
        Invitation(
            "i1",
            round_.org_id,
            round_.space_id,
            round_.id,
            Address("rae@x.fi"),
            (w.subs[SAM].id,),
            TINA,
            w.clock.now + 30 * DAY,
            False,
            None,
        )
    )
    assert w.on_day(13).told == [] and w.on_day(14 + 26).told == []  # not the unreviewed rule
    assert w.on_day(14 + 27).told == [w.subs[SAM].id]  # over when the round closed


def test_a_new_round_withdraws_the_notice_and_a_fresh_email_goes_out_later(w):
    w.video()
    w.on_day(57)
    w.reviewed(closes_in=10)  # sent to review after all, on day 57
    assert w.on_day(60).removed == [] and len(w.on_disk()) == 1
    record = w.records.get(w.subs[SAM].id)
    assert record is not None and record.notified_at is None and record.remove_on is None
    assert w.on_day(67 + 27).told == [w.subs[SAM].id] and len(w.mails_to("sam@x.fi")) == 3
    assert w.on_day(67 + 30).removed == [w.subs[SAM].id]


def test_a_video_someone_asked_to_keep_stays_until_that_day(w):
    w.video()
    w.on_day(57)
    record = w.job.keep(w.subs[SAM].id, w.start + 200 * DAY)
    assert record.keep_until == w.start + 200 * DAY and record.notified_at is None
    assert w.on_day(60).removed == [] and w.on_day(196).told == []
    assert w.on_day(197).told == [w.subs[SAM].id]
    assert w.on_day(200).removed == [w.subs[SAM].id]
    with pytest.raises(NotFound):
        w.job.keep(SubmissionId("nope"), w.start + 200 * DAY)


def test_when_no_email_can_be_sent_nobody_counts_as_told(tmp_path):
    w = RemovalWorld(tmp_path, broken_mail=True)
    w.video()
    report = w.on_day(57)
    assert report.told == [] and len(report.problems) == 1 and "sam essay" in report.problems[0]
    assert w.on_day(70).removed == [] and len(w.on_disk()) == 1
    w.outbox.broken = False
    assert w.on_day(71).told == [w.subs[SAM].id]
    assert w.on_day(73.9).removed == [] and w.on_day(74).removed == [w.subs[SAM].id]


def test_every_author_of_a_group_with_a_confirmed_address_is_told(w):
    from peerview.domain.party import GroupParty
    from peerview.domain.tenancy import Group, GroupId

    group = Group(GroupId("g1"), w.s.org_id, w.s.id, "Team", frozenset({SAM, PAT, TINA}))
    w.t._repo.add_group(group)
    submission = w.subs[SAM]
    w.c._repo._submissions[submission.id] = type(submission)(
        submission.id, submission.org_id, submission.space_id, submission.call_id,
        GroupParty(group.id), submission.title, submission.created_at,
    )  # fmt: skip
    w.video()
    w.on_day(57)
    assert sorted(m[0] for m in w.outbox.sent) == ["pat@x.fi", "sam@x.fi"]  # tina: unconfirmed


def test_a_video_stays_while_no_author_can_be_told(w):
    w.users._users[SAM] = type(w.users._users[SAM])(
        SAM, "Sam", Email("sam@x.fi"), False, frozenset(), False
    )  # Sam's address was never confirmed
    w.video()
    report = w.on_day(500)
    assert (report.told, report.removed, report.untold) == ([], [], [w.subs[SAM].id])
    assert len(w.on_disk()) == 1 and not w.outbox.sent and w.records.get(w.subs[SAM].id) is None
    w.users.mark_email_verified(SAM, Email("sam@x.fi"))
    assert w.on_day(501).told == [w.subs[SAM].id] and w.on_day(501).untold == []
    assert w.on_day(504).removed == [w.subs[SAM].id]


def test_a_file_two_works_share_stays_until_the_last_of_them_lets_it_go(w):
    w.video(SAM)
    w.clock.now = w.start + 10 * DAY
    w.video(SAM, submission=w.subs[SUE])  # the same film, handed in by Sam into another work
    w.video(PAT, OTHER)
    assert w.files.kept_by(SAM) == len(MP4) and len(w.on_disk()) == 2
    w.on_day(57)
    assert w.on_day(60).removed == [w.subs[SAM].id]
    assert len(w.on_disk()) == 2 and w.files.kept_by(SAM) == len(MP4)  # the other work has it
    assert w.note_of(SAM)["removed"] and "key" in w.note_of(SUE)
    w.on_day(67)
    report = w.on_day(70)
    assert sorted(report.removed) == sorted([w.subs[SUE].id, w.subs[PAT].id])
    assert w.on_disk() == [] and w.files.kept_by(SAM) == 0 and report.freed == len(MP4 + OTHER)


def test_a_file_no_work_names_is_left_alone(w):
    # an upload refused after its file was written; this job only removes what a work names
    w.files.keep(io.BytesIO(OTHER), owner=PAT, org_id=w.s.org_id, media_type="video/mp4")
    w.on_day(5000)
    assert len(w.on_disk()) == 1 and w.files.kept_by(PAT) == len(OTHER)


def test_with_the_kind_of_work_not_installed_nothing_is_removed(w):
    w.video()
    w.job = FileRemovalService(
        w.c._repo, w.rr._repo, w.review_repo, w.t._repo, w.users,
        ArtifactRegistry([TextArtifact(), PdfArtifact()]),  # no video plugin on this machine
        w.files, w.records, w.outbox, BASE, w.clock, RULE,
    )  # fmt: skip
    report = w.on_day(5000)
    assert (report.told, report.removed) == ([], []) and len(w.on_disk()) == 1


def test_a_dry_run_says_what_would_happen_and_changes_nothing(w):
    w.video()
    w.clock.now = w.start + 57 * DAY
    report = w.job.run(dry_run=True)
    assert report.told == [w.subs[SAM].id] and not w.outbox.sent
    assert w.records.get(w.subs[SAM].id) is None
    w.job.run()
    w.clock.now = w.start + 60 * DAY
    report = w.job.run(dry_run=True)
    assert report.removed == [w.subs[SAM].id] and report.freed == len(MP4)
    assert len(w.on_disk()) == 1 and "key" in w.note_of()


def test_a_new_video_on_a_work_whose_video_was_removed_gets_its_own_notice(w):
    w.video()
    w.on_day(57)
    w.on_day(60)
    w.clock.now = w.start + 61 * DAY
    w.video(content=OTHER)  # revision 3
    assert w.on_day(62).removed == [] and len(w.on_disk()) == 1
    assert w.on_day(61 + 57).told == [w.subs[SAM].id]
    assert "/revisions/3/raw?download=1" in w.outbox.sent[-1][2]
    assert "/revisions/2/" not in w.outbox.sent[-1][2]  # that one is gone already
    assert w.on_day(61 + 60).removed == [w.subs[SAM].id]


def test_a_site_with_no_folder_for_files_has_nothing_to_remove(w):
    w.video()
    w.job = w.job_with(RULE, files=None)
    report = w.on_day(500)
    assert (report.told, report.removed, report.kept) == ([], [], 0) and len(w.on_disk()) == 1
