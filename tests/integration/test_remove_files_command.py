"""The command cron runs (ADR 0038), against a real database and folder: it reads the rule
from the configuration, tells authors, removes the file, and the site then says the video
was removed. Also the job's records and the two repository methods on SQL."""

from __future__ import annotations

import io
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import insert

from peerview import bootstrap, remove_files
from peerview.adapters.persistence.sql_files import SqlFileLedger, SqlRemovalRepository
from peerview.adapters.persistence.tables import organizations, users
from peerview.application.artifacts import KeptFile
from peerview.domain.calls import Artifact, SubmissionId
from peerview.domain.identity import UserId
from peerview.domain.removal import RemovalRecord, RemovalRule
from peerview.domain.tenancy import OrgId
from tests.integration.test_calls_sql import w as w  # fixture
from tests.integration.test_quick_review_web import confirm_email
from tests.integration.test_tenancy_sql import engine as engine  # fixture
from tests.integration.test_video_review_web import MP4, WEBM, VideoReview
from tests.integration.web_fakes import make_harness
from tests.unit.test_calls_service import SAM
from tests.unit.test_file_removal_service import VIDEO

NOW = datetime(2026, 12, 4, 12, tzinfo=UTC)
DAY = timedelta(days=1)


# --- on SQL ------------------------------------------------------------------------------------


def test_the_jobs_record_of_a_work_is_kept_and_a_notice_is_claimed_once(w, engine):
    essay = w.essay()
    records = SqlRemovalRepository(engine)
    assert records.get(essay.id) is None
    notice = RemovalRecord(essay.id, essay.org_id, NOW, NOW + 3 * DAY)
    assert records.claim_notice(notice) is True
    late = RemovalRecord(essay.id, essay.org_id, NOW + DAY, NOW + 9 * DAY)
    assert records.claim_notice(late) is False
    assert records.get(essay.id) == notice
    kept = RemovalRecord(essay.id, essay.org_id, None, None, NOW + 90 * DAY, NOW)
    records.save(kept)
    assert records.get(essay.id) == kept
    again = RemovalRecord(essay.id, essay.org_id, NOW + 80 * DAY, NOW + 90 * DAY)
    assert records.claim_notice(again) is True  # a withdrawn notice can be given again
    found = records.get(essay.id)
    assert found is not None and found.keep_until == NOW + 90 * DAY  # and what was asked stays
    assert found.notified_at == NOW + 80 * DAY and found.removed_at == NOW
    other = RemovalRecord(SubmissionId("nope"), essay.org_id, NOW, NOW)
    with pytest.raises(Exception):  # noqa: B017  a record names a work that exists
        records.save(other)


def test_revisions_of_a_kind_are_found_and_a_removed_file_is_forgotten(w):
    note = VIDEO.with_file(
        Artifact("video", "video/mp4", b'{"seconds": 12.0, "download": true}', "t.mp4"),
        KeptFile("ab" * 32, 60_000_000),
    )
    essay = w.essay()
    repo = w.c._repo
    repo.add_revision(essay.id, note, SAM, w.clock())
    assert repo.revisions_of_kinds([]) == [] and repo.revisions_of_kinds(["pdf"]) == []
    (found,) = repo.revisions_of_kinds(["video", "pdf"])
    assert (found.submission_id, found.number, found.artifact) == (essay.id, 2, note)
    assert found.created_by == SAM
    repo.forget_file(essay.id, 2, VIDEO.without_file(note, NOW.date()))
    gone = repo.get_revision(essay.id, 2)
    assert gone is not None and gone.artifact.size == 0 and VIDEO.file_of(gone.artifact) is None
    assert b'"removed": "2026-12-04"' in gone.artifact.content
    assert [info.size for info in repo.revision_infos(essay.id)] == [5, 0]
    first = repo.get_revision(essay.id, 1)
    assert first is not None and first.artifact.content == b"Hello"


def test_the_ledger_forgets_one_persons_file_and_counts_who_still_keeps_it(engine):
    with engine.begin() as conn:
        for uid in ("sam", "sue"):
            conn.execute(
                insert(users).values(
                    id=uid, display_name=uid, email=f"{uid}@x.fi", email_verified=True
                )
            )
        conn.execute(insert(organizations).values(id="o1", name="School", preset_key="education"))
    ledger = SqlFileLedger(engine)
    film = KeptFile("ab" * 32, 60_000_000)
    ledger.record("k1", OrgId("o1"), UserId("sam"), film, "video/mp4", NOW)
    ledger.record("k2", OrgId("o1"), UserId("sue"), film, "video/mp4", NOW)
    assert ledger.keepers(film.key) == 2
    ledger.forget(UserId("sam"), film.key)
    ledger.forget(UserId("sam"), film.key)  # twice is fine
    assert ledger.keepers(film.key) == 1 and ledger.kept_by(UserId("sam")) == 0
    assert ledger.kept_by(UserId("sue")) == 60_000_000


# --- the command -------------------------------------------------------------------------------


class Site:
    """A site with Sam's video, as the web tests make it, and the command run against it."""

    def __init__(self, **storage: str) -> None:
        self.s = VideoReview()
        confirm_email(self.s.c.h, self.s.sue, "sue@x.fi")  # only a confirmed address is told
        self.env = {f"PEERVIEW_{name.upper()}": value for name, value in storage.items()}
        self.env["PEERVIEW_BASE_URL"] = self.s.c.h.base_url
        self.out = io.StringIO()

    def job(self, settings):
        """The job on the test site's own stores, with the rule the settings carry."""
        return self.s.c.h.removal(settings.removal_rule)

    def run(self, *argv: str) -> tuple[int, str]:
        self.out = io.StringIO()
        code = remove_files.main(list(argv), build=self.job, env=self.env, out=self.out)
        return code, self.out.getvalue()

    def later(self, days: float) -> None:
        self.s.c.h.clock.now += days * DAY

    def mails(self) -> list[tuple[str, str, str]]:
        return [m for m in self.s.c.h.outbox.sent if "leaves peerview.it" in m[1]]


def test_with_no_days_set_the_command_says_so_and_removes_nothing():
    site = Site()
    site.later(5000)
    code, said = site.run()
    assert code == 0 and "nothing is removed" in said and "keep their video: 1" in said
    assert len(site.s.kept()) == 1 and not site.mails()


def test_the_command_tells_the_author_then_removes_the_video_and_the_site_says_so():
    site = Site(remove_reviewed_after_days="30", remove_unreviewed_after_days="60")
    s = site.s  # Sam's talk is under review in a round with no due time: it stays
    r = s.hand_in(WEBM, "sue-talk.webm", client=s.sue)  # Sue's is never sent to review
    work = r.headers["location"]
    assert "<video" in s.sue.get(work).text and len(s.kept()) == 2
    site.later(56)
    assert site.run()[1].count("told: 0") == 1 and not site.mails()

    site.later(1)  # day 57: three days before
    code, said = site.run("--dry-run")
    assert code == 0 and "would be told: 1" in said and not site.mails()
    code, said = site.run()
    assert code == 0 and "Rule: a reviewed video goes 30 days after its review is over" in said
    assert "one never sent to review goes after 60 days; 3 days of notice." in said
    assert "told: 1" in said and f"told: http://testserver{work}" in said
    ((to, subject, body),) = site.mails()
    assert to == "sue@x.fi" and 'Your video "My talk" leaves peerview.it on' in subject
    link = f"http://testserver{work}/revisions/1/raw?download=1"
    assert link in body
    got = s.sue.get(link.removeprefix("http://testserver"))  # the link in the email works
    assert got.status_code == 200 and got.content == WEBM
    assert got.headers["content-disposition"].startswith("attachment")

    site.later(2.9)
    assert "removed: 0" in site.run()[1] and len(s.kept()) == 2
    site.later(0.1)  # day 60
    code, said = site.run()
    assert code == 0 and "removed: 1 (0.0 MB)" in said and "keep their video: 1" in said
    assert [p.read_bytes() for p in s.kept()] == [MP4]  # Sam's stays

    page = s.sue.get(work).text
    assert "<video" not in page and "This video was removed from peerview.it on" in page
    assert "The reviews and the comments stay." in page and ", 0 bytes" in page
    gone = s.sue.get(f"{work}/revisions/1/raw")
    assert gone.status_code == 410 and "no longer on peerview.it" in gone.text
    assert b"seconds" not in gone.content  # never the note in the video's place
    assert "<video" in s.sam.get(s.work).text and s.sue.get(f"{s.task}/raw").content == MP4
    assert site.run()[1].count("removed: 0") == 1  # nothing left to do


def test_a_reviewer_of_a_removed_video_is_told_it_is_gone():
    s = VideoReview()
    job = s.c.h.removal(RemovalRule())
    (revision,) = job._calls.revisions_of_kinds(["video"])
    job._calls.forget_file(
        revision.submission_id, 1, VIDEO.without_file(revision.artifact, NOW.date())
    )
    assert s.sue.get(f"{s.task}/raw").status_code == 410
    page = s.sue.get(s.task).text
    assert "This video was removed from peerview.it on 4 December 2026." in page
    assert "<video" not in page


def test_the_operator_keeps_one_works_video_longer_by_its_address():
    site = Site(remove_unreviewed_after_days="60")
    s = site.s
    work = s.hand_in(WEBM, "sue-talk.webm", client=s.sue).headers["location"]
    site.later(57)
    assert "told: 1" in site.run()[1]
    address = f"https://peerview.it{work}/feedback"
    code, said = site.run("--keep", address, "--until", "2027-06-01")
    assert code == 0 and "stays until 1 June 2027" in said and "3 days before" in said
    site.later(30)
    assert "removed: 0" in site.run()[1] and len(s.kept()) == 2
    code, said = site.run("--keep", "nope", "--until", "2027-06-01")
    assert code == 1 and "There is no work nope" in said
    for bad in (["--keep", "x"], ["--until", "2027-06-01"], ["--keep", "x", "--until", "soon"],
                ["--keep", "x", "--until", "2020-01-01"]):  # fmt: skip
        with pytest.raises(SystemExit):
            site.run(*bad)


def test_a_rule_that_makes_no_sense_stops_the_command_before_it_does_anything():
    site = Site(remove_unreviewed_after_days="60", notice_days="0")
    code, said = site.run()
    assert code == 2 and "notice_days must be at least 1" in said


def test_when_mail_is_down_the_command_says_so_and_asks_for_a_person(monkeypatch):
    site = Site(remove_unreviewed_after_days="60")
    site.s.hand_in(WEBM, "sue-talk.webm", client=site.s.sue)
    site.later(57)
    site.s.c.h.outbox.failing = True
    code, said = site.run()
    assert code == 1 and "Problem: No email could be sent" in said and len(site.s.kept()) == 2


def test_the_real_wiring_reads_the_sites_database_folder_and_rule(tmp_path, monkeypatch):
    from peerview.adapters.persistence.migrate import upgrade
    from peerview.adapters.settings import load_settings

    env = {
        "PEERVIEW_DATABASE_URL": f"sqlite:///{tmp_path / 'site.db'}",
        "PEERVIEW_FILES_DIR": str(tmp_path / "files"),
        "PEERVIEW_REMOVE_REVIEWED_AFTER_DAYS": "30",
    }
    upgrade(env["PEERVIEW_DATABASE_URL"])
    job = bootstrap.build_file_removal(load_settings(env, search=[]))
    report = job.run()
    assert (report.told, report.removed, report.kept, report.problems) == ([], [], 0, [])
    out = io.StringIO()
    assert remove_files.main([], env=env, out=out) == 0
    assert (
        "a reviewed video goes 30 days after its review is over; one never sent to review stays"
        in out.getvalue()
    )


def test_the_privacy_page_says_when_videos_are_removed_in_the_sites_own_numbers():
    def kept(rule: RemovalRule | None) -> str:
        page = make_harness(removal_rule=rule).client.get("/privacy").text
        return " ".join(page.split())

    assert "Videos:" not in kept(None)  # a site that removes nothing promises nothing
    both = kept(RemovalRule(reviewed_days=30, unreviewed_days=60))
    assert (
        "Videos: the video file is removed from our server 30 days after its review is over, "
        "or 60 days after it was handed in if it was never sent to review. We email its "
        "authors at least 3 days before, so they can download it." in both
    )
    one = kept(RemovalRule(reviewed_days=1, notice_days=1))
    assert "from our server 1 day after its review is over. We email" in one
    assert "at least 1 day before" in one and "handed in" not in one
    never_reviewed = kept(RemovalRule(unreviewed_days=90))
    assert "from our server 90 days after it was handed in if it was never" in never_reviewed
