"""Taking in work, and serving it, when its file is kept outside the database (ADR 0037).

Most kinds of work live in the database whole. A kind that keeps its file (`KeepsFile`: a
video) is checked first, then its file is kept in the file store and the work only names
it. How much a person may keep is asked of the Entitlements port.
"""

from __future__ import annotations

from dataclasses import dataclass

from peerview.application.artifacts import (
    ArtifactError,
    ArtifactRegistry,
    KeepsFile,
    UnknownArtifactType,
    Upload,
)
from peerview.application.ports import Entitlements, FileStore
from peerview.domain.calls import Artifact
from peerview.domain.identity import UserId
from peerview.domain.tenancy import OrgId


def megabytes(count: int) -> str:
    return f"{max(round(count / 1_000_000), 1)} MB" if count else "0 MB"


@dataclass(frozen=True)
class ServedFile:
    """A kept file, for the web server to send with byte ranges."""

    path: str
    media_type: str
    size: int
    download: bool  # the author lets reviewers download it


class WorkFiles:
    def __init__(
        self, artifacts: ArtifactRegistry, entitlements: Entitlements, files: FileStore | None
    ) -> None:
        self._artifacts = artifacts
        self._entitlements = entitlements
        self._files = files

    def kept_by(self, owner: UserId) -> int:
        return self._files.kept_by(owner) if self._files is not None else 0

    def check(self, actor: UserId, type_key: str, upload: Upload) -> Artifact:
        """Everything that can refuse this work, before anything is made or kept: the kind's
        own checks and the person's allowance. Returns the work, without its file if the
        kind keeps one. Raises ArtifactError."""
        kind = self._artifacts.get(type_key)
        if not isinstance(kind, KeepsFile):
            if upload.content is None and upload.file is not None:
                raise ArtifactError(
                    f"That file is too large ({megabytes(upload.size)}; "
                    f"limit: {megabytes(kind.max_bytes)})."
                )
            return kind.ingest(upload)
        artifact = kind.ingest(upload)
        if self._files is None:
            raise ArtifactError(
                f"This site cannot keep a {kind.label.lower()} yet: it has no folder for files."
            )
        kept, allowance = self._files.kept_by(actor), self._entitlements.file_allowance(actor)
        if kept + upload.length > allowance:
            raise ArtifactError(
                f"You keep {megabytes(kept)} of files here and the limit is "
                f"{megabytes(allowance)} for each person: this one ({megabytes(upload.length)}) "
                "does not fit. Make it smaller: a lower resolution or a shorter cut."
            )
        return artifact

    def take(self, actor: UserId, org_id: OrgId, type_key: str, upload: Upload) -> Artifact:
        """The work an upload becomes; its file kept, if the kind keeps files."""
        artifact = self.check(actor, type_key, upload)
        kind = self._artifacts.get(type_key)
        if not isinstance(kind, KeepsFile) or self._files is None:
            return artifact
        kept = self._files.keep(
            upload.open(), owner=actor, org_id=org_id, media_type=artifact.media_type
        )
        return kind.with_file(artifact, kept)

    def gone(self, artifact: Artifact) -> bool:
        """Whether this work is of a kind that keeps its file and the file is no longer
        here: removed when its review was over (ADR 0038), or lost."""
        try:
            kind = self._artifacts.get(artifact.type_key)
        except UnknownArtifactType:
            return False
        return isinstance(kind, KeepsFile) and self.served(artifact) is None

    def served(self, artifact: Artifact) -> ServedFile | None:
        """The kept file of a work; None for work that lives in the database."""
        if self._files is None:
            return None
        try:
            kind = self._artifacts.get(artifact.type_key)
        except UnknownArtifactType:
            return None
        if not isinstance(kind, KeepsFile):
            return None
        kept = kind.file_of(artifact)
        path = self._files.path(kept.key) if kept is not None else None
        if kept is None or path is None:
            return None
        return ServedFile(path, artifact.media_type, kept.size, kind.offers_download(artifact))
