"""Large files kept outside the database (videos, ADR 0037): a folder of files named by the
SHA-256 of their bytes, and a ledger of who keeps which, for each person's allowance.

A file is copied in pieces into a temporary name and moved to its place when whole, so a
half-written file never has a key. The same bytes are kept once, however many people hand
them in."""

from __future__ import annotations

import contextlib
import os
import re
import tempfile
from collections.abc import Callable
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from typing import BinaryIO, Protocol

from peerview.application.artifacts import KeptFile
from peerview.domain.identity import UserId
from peerview.domain.tenancy import OrgId

PIECE = 1024 * 1024
_KEY = re.compile(r"[0-9a-f]{64}")


class FileLedger(Protocol):
    """Who keeps which file. Rows carry org_id."""

    def record(
        self, entry_id: str, org_id: OrgId, owner: UserId, kept: KeptFile, media_type: str,
        at: datetime,
    ) -> None:  # fmt: skip
        """Note that `owner` keeps this file; once for each person and file."""
        ...

    def kept_by(self, owner: UserId) -> int:
        """Bytes of the files this person keeps."""
        ...

    def forget(self, owner: UserId, key: str) -> None:
        """`owner` no longer keeps this file."""
        ...

    def keepers(self, key: str) -> int:
        """How many people keep this file."""
        ...


class DiskFileStore:
    def __init__(
        self,
        directory: Path,
        ledger: FileLedger,
        new_id: Callable[[], str],
        now: Callable[[], datetime],
    ) -> None:
        self._directory = directory
        self._ledger = ledger
        self._new_id = new_id
        self._now = now

    def _place(self, key: str) -> Path:
        return self._directory / key[:2] / key

    def keep(self, source: BinaryIO, *, owner: UserId, org_id: OrgId, media_type: str) -> KeptFile:
        self._directory.mkdir(parents=True, exist_ok=True)
        digest, size = sha256(), 0
        handle, name = tempfile.mkstemp(dir=self._directory, suffix=".part")
        try:
            with os.fdopen(handle, "wb") as target:
                while piece := source.read(PIECE):
                    digest.update(piece)
                    size += len(piece)
                    target.write(piece)
                target.flush()
                os.fsync(target.fileno())
            kept = KeptFile(digest.hexdigest(), size)
            place = self._place(kept.key)
            place.parent.mkdir(exist_ok=True)
            os.chmod(name, 0o640)
            os.replace(name, place)  # the same bytes again land on the same file
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(name)
            raise
        self._ledger.record(self._new_id(), org_id, owner, kept, media_type, self._now())
        return kept

    def path(self, key: str) -> str | None:
        if not _KEY.fullmatch(key):
            return None
        place = self._place(key)
        return str(place) if place.is_file() else None

    def kept_by(self, owner: UserId) -> int:
        return self._ledger.kept_by(owner)

    def release(self, owner: UserId, key: str) -> int:
        """The ledger first, then the disk: a file nobody keeps may be left behind by a
        crash, but a file someone keeps is never deleted."""
        if not _KEY.fullmatch(key):
            return 0
        self._ledger.forget(owner, key)
        if self._ledger.keepers(key):
            return 0
        place = self._place(key)
        try:
            size = place.stat().st_size
            place.unlink()
        except FileNotFoundError:
            return 0
        with contextlib.suppress(OSError):
            place.parent.rmdir()  # the folder of its first two letters, if now empty
        return size
