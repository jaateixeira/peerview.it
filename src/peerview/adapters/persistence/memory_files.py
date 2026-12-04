"""The ledger of kept files (ADR 0037), in memory: for tests and development."""

from __future__ import annotations

from datetime import datetime

from peerview.application.artifacts import KeptFile
from peerview.domain.identity import UserId
from peerview.domain.tenancy import OrgId


class InMemoryFileLedger:
    def __init__(self) -> None:
        self._sizes: dict[tuple[UserId, str], int] = {}

    def record(
        self, entry_id: str, org_id: OrgId, owner: UserId, kept: KeptFile, media_type: str,
        at: datetime,
    ) -> None:  # fmt: skip
        self._sizes.setdefault((owner, kept.key), kept.size)

    def kept_by(self, owner: UserId) -> int:
        return sum(size for (who, _), size in self._sizes.items() if who == owner)
