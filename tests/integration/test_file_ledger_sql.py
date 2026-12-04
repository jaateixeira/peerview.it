"""The ledger of kept files (ADR 0037) in the database, and the folder a site keeps them in."""

from datetime import UTC, datetime

from sqlalchemy import insert

from peerview.adapters.persistence.sql_files import SqlFileLedger
from peerview.adapters.persistence.tables import organizations, users
from peerview.adapters.settings import Settings
from peerview.application.artifacts import KeptFile
from peerview.bootstrap import build_file_store
from peerview.domain.calls import Artifact
from peerview.domain.identity import UserId
from peerview.domain.tenancy import OrgId
from tests.integration.test_calls_sql import w as w  # fixture
from tests.integration.test_tenancy_sql import engine as engine  # fixture

NOW = datetime(2026, 12, 4, tzinfo=UTC)
SAM, SUE, ORG = UserId("sam"), UserId("sue"), OrgId("o1")
FILM, OTHER = KeptFile("ab" * 32, 60_000_000), KeptFile("cd" * 32, 3_000_000_000)


def people(engine) -> None:
    with engine.begin() as conn:
        for uid in (SAM, SUE):
            conn.execute(
                insert(users).values(
                    id=uid, display_name=uid.title(), email=f"{uid}@x.fi", email_verified=True
                )
            )
        conn.execute(insert(organizations).values(id=ORG, name="School", preset_key="education"))


def test_the_ledger_adds_up_what_each_person_keeps(engine):
    people(engine)
    ledger = SqlFileLedger(engine)
    assert ledger.kept_by(SAM) == 0
    ledger.record("k1", ORG, SAM, FILM, "video/mp4", NOW)
    ledger.record("k2", ORG, SAM, FILM, "video/mp4", NOW)  # the same file again: counted once
    ledger.record("k3", ORG, SAM, OTHER, "video/webm", NOW)  # over 2 GB adds up too
    ledger.record("k4", ORG, SUE, FILM, "video/mp4", NOW)
    assert ledger.kept_by(SAM) == 3_060_000_000 and ledger.kept_by(SUE) == 60_000_000


def test_a_site_keeps_files_in_the_folder_its_settings_name(engine, tmp_path):
    people(engine)
    folder = tmp_path / "var" / "files"
    store = build_file_store(Settings(secret_key="s", files_dir=str(folder)), engine)
    assert store is not None and folder.is_dir()
    with open(__file__, "rb") as film:
        kept = store.keep(film, owner=SAM, org_id=ORG, media_type="video/mp4")
    assert store.path(kept.key) is not None and store.kept_by(SAM) == kept.size


def test_a_site_whose_folder_cannot_be_written_starts_without_keeping_files(engine, tmp_path):
    blocked = tmp_path / "a-file"
    blocked.write_text("not a folder")
    assert build_file_store(Settings(secret_key="s", files_dir=str(blocked / "x")), engine) is None


def test_a_work_whose_file_is_kept_reads_back_with_the_weight_of_its_file(w):
    note = b'{"seconds": 12.0, "download": false, "key": "' + b"ab" * 32 + b'", "size": 60000000}'
    kept = Artifact("video", "video/mp4", note, "talk.mp4", 60_000_000)
    essay = w.essay()
    w.c._repo.add_revision(essay.id, kept, essay.author.user_id, w.clock())
    again = w.c._repo.get_revision(essay.id, 2)
    assert again is not None and again.artifact == kept and again.artifact.size == 60_000_000
    assert [info.size for info in w.c._repo.revision_infos(essay.id)] == [5, 60_000_000]
    first = w.c._repo.get_revision(essay.id, 1)
    assert first is not None and first.artifact.weight is None
