"""The ledger of kept files (ADR 0037) and what the removal job remembers (ADR 0038), in
the database."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Engine, delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError

from peerview.adapters.persistence.tables import file_removals, kept_files
from peerview.application.artifacts import KeptFile
from peerview.domain.calls import SubmissionId
from peerview.domain.identity import UserId
from peerview.domain.removal import RemovalRecord
from peerview.domain.tenancy import OrgId


class SqlFileLedger:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def record(
        self, entry_id: str, org_id: OrgId, owner: UserId, kept: KeptFile, media_type: str,
        at: datetime,
    ) -> None:  # fmt: skip
        try:
            with self._engine.begin() as conn:
                conn.execute(
                    insert(kept_files).values(
                        id=entry_id,
                        org_id=org_id,
                        owner_id=owner,
                        key=kept.key,
                        size=kept.size,
                        media_type=media_type,
                        created_at=at,
                    )
                )
        except IntegrityError:
            pass  # this person already keeps this file: counted once

    def kept_by(self, owner: UserId) -> int:
        with self._engine.connect() as conn:
            total = conn.execute(
                select(func.coalesce(func.sum(kept_files.c.size), 0)).where(
                    kept_files.c.owner_id == owner
                )
            ).scalar_one()
        return int(total)

    def forget(self, owner: UserId, key: str) -> None:
        with self._engine.begin() as conn:
            conn.execute(
                delete(kept_files).where(kept_files.c.owner_id == owner, kept_files.c.key == key)
            )

    def keepers(self, key: str) -> int:
        with self._engine.connect() as conn:
            found = conn.execute(
                select(func.count()).select_from(kept_files).where(kept_files.c.key == key)
            ).scalar_one()
        return int(found)


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value  # SQLite drops the zone


class SqlRemovalRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def get(self, submission_id: SubmissionId) -> RemovalRecord | None:
        with self._engine.connect() as conn:
            row = conn.execute(
                select(file_removals).where(file_removals.c.submission_id == submission_id)
            ).first()
        if row is None:
            return None
        return RemovalRecord(
            SubmissionId(row.submission_id),
            OrgId(row.org_id),
            _utc(row.notified_at),
            _utc(row.remove_on),
            _utc(row.keep_until),
            _utc(row.removed_at),
        )

    def save(self, record: RemovalRecord) -> None:
        values = {
            "org_id": record.org_id,
            "notified_at": record.notified_at,
            "remove_on": record.remove_on,
            "keep_until": record.keep_until,
            "removed_at": record.removed_at,
        }
        with self._engine.begin() as conn:
            changed = conn.execute(
                update(file_removals)
                .where(file_removals.c.submission_id == record.submission_id)
                .values(**values)
            ).rowcount
            if not changed:
                conn.execute(
                    insert(file_removals).values(submission_id=record.submission_id, **values)
                )

    def claim_notice(self, record: RemovalRecord) -> bool:
        notice = {"notified_at": record.notified_at, "remove_on": record.remove_on}
        try:
            with self._engine.begin() as conn:
                claimed = conn.execute(
                    update(file_removals)
                    .where(
                        file_removals.c.submission_id == record.submission_id,
                        file_removals.c.notified_at.is_(None),
                    )
                    .values(**notice)
                ).rowcount
                if claimed:
                    return True
                exists = conn.execute(
                    select(file_removals.c.submission_id).where(
                        file_removals.c.submission_id == record.submission_id
                    )
                ).first()
                if exists is not None:
                    return False  # another run already told them
                conn.execute(
                    insert(file_removals).values(
                        submission_id=record.submission_id,
                        org_id=record.org_id,
                        keep_until=record.keep_until,
                        **notice,
                    )
                )
                return True
        except IntegrityError:
            return False  # another run added the row at the same moment
