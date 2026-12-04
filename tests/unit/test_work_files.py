"""Taking in work whose file is kept outside the database (ADR 0037): the allowance is asked
of the Entitlements port, the file is kept once the kind of work has checked it, and a
kind that keeps no file never gets a large one."""

import io
from datetime import UTC, datetime
from itertools import count
from pathlib import Path

import pytest

from peerview.adapters.entitlements import KEPT_FILES_PER_PERSON, UnlimitedEntitlements
from peerview.adapters.files import DiskFileStore
from peerview.adapters.persistence.memory_files import InMemoryFileLedger
from peerview.application.artifacts import ArtifactError, ArtifactRegistry, Upload
from peerview.application.work_files import WorkFiles
from peerview.domain.identity import UserId
from peerview.domain.tenancy import OrgId
from peerview.plugins.pdf import PdfArtifact
from peerview.plugins.text import TextArtifact
from peerview.plugins.video import VideoArtifact

SAM, ORG = UserId("sam"), OrgId("o1")
MP4 = (Path(__file__).parent.parent / "fixtures" / "clip.mp4").read_bytes()
KINDS = ArtifactRegistry([TextArtifact(), PdfArtifact(), VideoArtifact()])


class Room(UnlimitedEntitlements):
    def __init__(self, allowance: int) -> None:
        self.allowance = allowance

    def file_allowance(self, user_id: UserId) -> int:
        return self.allowance


def work_files(tmp_path, allowance=KEPT_FILES_PER_PERSON, *, store=True) -> WorkFiles:
    ids = count(1)
    files = DiskFileStore(
        tmp_path / "files", InMemoryFileLedger(), lambda: f"k{next(ids)}",
        lambda: datetime(2026, 12, 4, tzinfo=UTC),
    )  # fmt: skip
    return WorkFiles(KINDS, Room(allowance), files if store else None)


def video(**options: str) -> Upload:
    return Upload(file=io.BytesIO(MP4), size=len(MP4), filename="talk.mp4", options=options)


def test_each_person_may_keep_500_mb_during_the_pilot():
    assert UnlimitedEntitlements().file_allowance(SAM) == 500_000_000


def test_a_video_is_kept_as_a_file_and_the_work_names_it(tmp_path):
    files = work_files(tmp_path)
    artifact = files.take(SAM, ORG, "video", video(download="on"))
    assert artifact.size == len(MP4) and len(artifact.content) < 300  # a note, not the film
    served = files.served(artifact)
    assert served is not None and Path(served.path).read_bytes() == MP4
    assert (served.media_type, served.download, served.size) == ("video/mp4", True, len(MP4))
    private = files.served(files.take(SAM, ORG, "video", video()))
    assert private is not None and private.download is False
    assert files.kept_by(SAM) == len(MP4)  # the same film twice is kept once


def test_work_of_another_kind_stays_in_the_database(tmp_path):
    files = work_files(tmp_path)
    artifact = files.take(SAM, ORG, "text", Upload(text="Hello"))
    assert artifact.content == b"Hello" and files.served(artifact) is None
    assert files.kept_by(SAM) == 0


def test_a_video_that_does_not_fit_the_allowance_is_refused_and_nothing_is_kept(tmp_path):
    files = work_files(tmp_path, allowance=len(MP4) - 1)
    with pytest.raises(ArtifactError, match="does not fit"):
        files.take(SAM, ORG, "video", video())
    assert files.kept_by(SAM) == 0 and not list((tmp_path / "files").rglob("*.*"))
    with pytest.raises(ArtifactError, match="does not fit"):
        files.check(SAM, "video", video())  # asked before anything else is made


def test_what_a_person_already_keeps_counts(tmp_path):
    files = work_files(tmp_path, allowance=len(MP4) + 10)
    files.take(SAM, ORG, "video", video())
    other = MP4 + b"\x00" * 8  # another film: free space after the last box
    with pytest.raises(ArtifactError, match=r"You keep .* limit"):
        files.take(SAM, ORG, "video", Upload(content=other, filename="two.mp4"))
    files.take(UserId("sue"), ORG, "video", Upload(content=other, filename="two.mp4"))


def test_a_file_that_is_not_a_playable_video_is_refused_before_it_is_kept(tmp_path):
    files = work_files(tmp_path)
    avi = b"RIFF\x00\x00\x00\x00AVI LIST" + b"\x00" * 100
    with pytest.raises(ArtifactError, match=r"\.avi"):
        files.take(SAM, ORG, "video", Upload(content=avi, filename="talk.avi"))
    assert not (tmp_path / "files").exists()


def test_a_large_file_for_a_kind_that_keeps_none_is_too_large(tmp_path):
    files = work_files(tmp_path)
    huge = Upload(file=io.BytesIO(b"%PDF-1.7"), size=30_000_000, filename="thesis.pdf")
    with pytest.raises(ArtifactError, match=r"too large.*10 MB"):
        files.take(SAM, ORG, "pdf", huge)


def test_a_site_with_no_folder_for_files_says_so(tmp_path):
    files = work_files(tmp_path, store=False)
    with pytest.raises(ArtifactError, match="cannot keep"):
        files.take(SAM, ORG, "video", video())
    assert files.kept_by(SAM) == 0
