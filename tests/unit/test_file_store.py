"""Files kept outside the database (ADR 0037): a folder of files named by their SHA-256, and a
ledger of who keeps which, for the allowance."""

import io
from datetime import UTC, datetime
from hashlib import sha256
from itertools import count
from pathlib import Path

import pytest

from peerview.adapters.files import DiskFileStore
from peerview.adapters.persistence.memory_files import InMemoryFileLedger
from peerview.application.artifacts import KeptFile
from peerview.application.ports import FileStore
from peerview.domain.identity import UserId
from peerview.domain.tenancy import OrgId

SAM, SUE, ORG = UserId("sam"), UserId("sue"), OrgId("o1")
FILM = b"moving pictures " * 5000  # 80 kB: more than one piece when copied


def a_store(tmp_path: Path) -> DiskFileStore:
    ids = count(1)
    return DiskFileStore(
        tmp_path / "files",
        InMemoryFileLedger(),
        lambda: f"k{next(ids)}",
        lambda: datetime(2026, 12, 4, tzinfo=UTC),
    )


def keep(store, content=FILM, owner=SAM) -> KeptFile:
    return store.keep(io.BytesIO(content), owner=owner, org_id=ORG, media_type="video/mp4")


def test_a_kept_file_is_named_by_what_it_contains(tmp_path):
    store = a_store(tmp_path)
    assert isinstance(store, FileStore)
    kept = keep(store)
    assert kept == KeptFile(sha256(FILM).hexdigest(), len(FILM))
    path = store.path(kept.key)
    assert path is not None and Path(path).read_bytes() == FILM
    assert Path(path).is_relative_to(tmp_path / "files")
    assert not list((tmp_path / "files").rglob("*.part"))  # nothing half-written is left


def test_the_ledger_adds_up_what_each_person_keeps(tmp_path):
    store = a_store(tmp_path)
    assert store.kept_by(SAM) == 0
    keep(store)
    keep(store, b"another film")
    assert store.kept_by(SAM) == len(FILM) + len(b"another film")
    keep(store)  # the same file again: kept once, counted once
    assert store.kept_by(SAM) == len(FILM) + len(b"another film")
    keep(store, owner=SUE)  # someone else's copy counts for them too
    assert store.kept_by(SUE) == len(FILM)
    assert len([p for p in (tmp_path / "files").rglob("*") if p.is_file()]) == 2


def test_only_a_key_of_a_kept_file_leads_to_a_file(tmp_path):
    store = a_store(tmp_path)
    kept = keep(store)
    (tmp_path / "secret.txt").write_text("not for anyone")
    for key in ("", "nope", "../secret.txt", kept.key[:-1], kept.key.upper(), "0" * 64):
        assert store.path(key) is None


def test_a_copy_that_fails_leaves_nothing_behind(tmp_path):
    store = a_store(tmp_path)

    class Broken(io.BytesIO):
        def read(self, size: int | None = -1) -> bytes:
            if self.tell() > 10_000:
                raise OSError("the upload went away")
            return super().read(size)

    with pytest.raises(OSError, match="went away"):
        store.keep(Broken(FILM), owner=SAM, org_id=ORG, media_type="video/mp4")
    assert store.kept_by(SAM) == 0
    assert not [p for p in (tmp_path / "files").rglob("*") if p.is_file()]
