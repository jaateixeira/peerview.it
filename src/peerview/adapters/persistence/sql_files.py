"""The ledger of kept files (ADR 0037), in the database."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Engine, func, insert, select
from sqlalchemy.exc import IntegrityError

from peerview.adapters.persistence.tables import kept_files
from peerview.application.artifacts import KeptFile
from peerview.domain.identity import UserId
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
