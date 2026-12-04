"""The ledger of kept files (ADR 0037) and what the removal job remembers (ADR 0038), in
memory: for tests and development."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

from peerview.application.artifacts import KeptFile
from peerview.domain.calls import SubmissionId
from peerview.domain.identity import UserId
from peerview.domain.removal import RemovalRecord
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

    def forget(self, owner: UserId, key: str) -> None:
        self._sizes.pop((owner, key), None)

    def keepers(self, key: str) -> int:
        return sum(1 for _, kept in self._sizes if kept == key)


class InMemoryRemovalRepository:
    def __init__(self) -> None:
        self._records: dict[SubmissionId, RemovalRecord] = {}

    def get(self, submission_id: SubmissionId) -> RemovalRecord | None:
        return self._records.get(submission_id)

    def save(self, record: RemovalRecord) -> None:
        self._records[record.submission_id] = record

    def claim_notice(self, record: RemovalRecord) -> bool:
        old = self._records.get(record.submission_id)
        if old is not None and old.notified_at is not None:
            return False
        kept = old or record
        self._records[record.submission_id] = replace(
            kept, notified_at=record.notified_at, remove_on=record.remove_on
        )
        return True
