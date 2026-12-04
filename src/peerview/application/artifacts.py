"""The ArtifactType plugin API: how the core learns about kinds of content under review.

A plugin turns an upload into an immutable Artifact and knows how to show it. The core never
branches on a type key; it asks the registry for the plugin and calls it.
"""

from __future__ import annotations

import io
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from typing import BinaryIO, Literal, Protocol, runtime_checkable

from peerview.application.web_pages import PageChecker, PageReader
from peerview.domain.calls import Artifact


class ArtifactError(ValueError):
    """The upload is not acceptable for this artifact type; the message is shown to the user."""


@dataclass(frozen=True)
class Upload:
    text: str | None = None  # from a text box
    content: bytes | None = None  # from a file
    filename: str | None = None
    url: str | None = None  # the address of a web page (ADR 0022)
    # A file too large to read into memory, where the upload put it (ADR 0037). Only a kind
    # of work that keeps its file (`KeepsFile`) takes one; `size` is its length in bytes.
    file: BinaryIO | None = None
    size: int = 0
    # What the person ticked among the kind's own choices (`HasUploadOptions`), by name
    options: Mapping[str, str] = field(default_factory=dict[str, str])

    @property
    def length(self) -> int:
        """Bytes of the uploaded file, wherever it is."""
        return len(self.content) if self.content is not None else self.size

    def open(self) -> BinaryIO:
        """The uploaded file from its start, from memory or from where the upload put it."""
        if self.file is not None:
            self.file.seek(0)
            return self.file
        return io.BytesIO(self.content or b"")

    def head(self, count: int = 64) -> bytes:
        """The first bytes of the uploaded file: enough to tell what it is."""
        if self.content is not None:
            return self.content[:count]
        if self.file is None:
            return b""
        self.file.seek(0)
        return self.file.read(count)


@runtime_checkable
class ArtifactType(Protocol):
    key: str
    label: str
    input_kind: Literal["text", "file", "url"]  # which input the submission form shows
    accept: str  # hint for the file picker, e.g. ".pdf"
    max_bytes: int
    annotation_kind: str  # "" when reviewers cannot pin comments to this type of content

    def ingest(self, upload: Upload) -> Artifact:
        """Validate and normalise. Raise ArtifactError with a user-readable reason."""
        ...

    def render_html(self, artifact: Artifact, raw_url: str) -> str:
        """Safe HTML that displays the artifact. `raw_url` serves its bytes."""
        ...

    def check_selector(self, artifact: Artifact, selector: Mapping[str, str]) -> dict[str, str]:
        """Validate where a comment is pinned (the selector the page sent) against this
        artifact and return it normalised. Raise ArtifactError if it does not fit."""
        ...


@runtime_checkable
class NamesPlaces(Protocol):
    """An artifact type whose pinned comments have a place to name, such as a page of a PDF
    (ADR 0032). Pages that show comments say where each one is, and may draw the work with
    its pins."""

    pinned_view: str  # what opens that drawing: "Show the comments on the pages"

    def place_of(self, selector: Mapping[str, str]) -> str:
        """Where a comment is pinned, in a few words ("Page 3, marked area"); "" for a comment
        on the whole work."""
        ...


@dataclass(frozen=True)
class KeptFile:
    """A file kept outside the database: its key (the SHA-256 of its bytes) and its size."""

    key: str
    size: int


@runtime_checkable
class KeepsFile(Protocol):
    """An artifact type whose work is a large file kept outside the database, such as a video
    (ADR 0037). `ingest` checks the upload and returns the work without its file; the core
    then keeps the file and hands the work back through `with_file`. The addresses that
    serve a work's file serve the kept file, with byte ranges."""

    def with_file(self, artifact: Artifact, kept: KeptFile) -> Artifact:
        """The work, now naming its kept file."""
        ...

    def file_of(self, artifact: Artifact) -> KeptFile | None:
        """The kept file of a work; None if it names none."""
        ...

    def offers_download(self, artifact: Artifact) -> bool:
        """Whether the author lets reviewers download the file."""
        ...

    def without_file(self, artifact: Artifact, removed_on: date) -> Artifact:
        """The work once its file has left the server (ADR 0038): it names no file and
        says when the file was removed. What comments are pinned to must stay."""
        ...


@dataclass(frozen=True)
class UploadOption:
    """A choice the author ticks when handing in work of one kind."""

    name: str  # the form sends it as `opt_<name>`
    label: str


@runtime_checkable
class HasUploadOptions(Protocol):
    """An artifact type with choices of its own on the form that hands work in. What the
    author ticked reaches `ingest` in `Upload.options`."""

    upload_options: tuple[UploadOption, ...]


@dataclass(frozen=True)
class Part:
    """One part of a work, as the addresses that serve the work's file hand it out."""

    content: bytes
    media_type: str


@runtime_checkable
class HasParts(Protocol):
    """An artifact type whose work is shown one part at a time, such as the files of code
    (ADR 0035). The addresses that serve a work's file also serve one part of it (`?part=`),
    and the pages that show the work open at a part."""

    def part(self, artifact: Artifact, name: str, raw_url: str) -> Part | None:
        """The part called `name`, as a piece of a page; None if the work has no such part."""
        ...

    def render_html_at(self, artifact: Artifact, raw_url: str, part: str) -> str:
        """Like `render_html`, opened at the part called `part`."""
        ...

    def part_of(self, selector: Mapping[str, str]) -> str:
        """What to add to a page's address to open it where a comment is pinned
        ("?part=src/app.py#L3"); "" for a comment on the whole work."""
        ...


def render_work(artifact_type: ArtifactType, artifact: Artifact, raw_url: str, part: str) -> str:
    """The work as a page shows it, opened at `part` when its type has parts and one is asked."""
    if part and isinstance(artifact_type, HasParts):
        return artifact_type.render_html_at(artifact, raw_url, part)
    return artifact_type.render_html(artifact, raw_url)


@runtime_checkable
class ClaimsFiles(Protocol):
    """An artifact type that can tell from a file that the file is its kind, so a person
    who hands over a file need not say what it is (Request a review, ADR 0018)."""

    def claims(self, upload: Upload) -> bool: ...


@runtime_checkable
class NamesItself(Protocol):
    """An artifact type whose content has a name to offer as a title (a web page's title)."""

    def title_of(self, artifact: Artifact) -> str: ...


@runtime_checkable
class ReadsText(Protocol):
    """An artifact type whose content an AI model can read as plain text (ADR 0025)."""

    def text_of(self, artifact: Artifact) -> str:
        """The words of the work. Raise ArtifactError, in words for the person, if they cannot
        be read (a scanned PDF, a page that is gone)."""
        ...


@runtime_checkable
class HidesAuthors(Protocol):
    """An artifact type whose files can carry their authors' names outside the work itself
    (a PDF's document properties and comment authors), for anonymous review (ADR 0028)."""

    def without_names(self, artifact: Artifact) -> Artifact:
        """The same work without those names. Raise ArtifactError if that cannot be done:
        the file is then not shown, rather than shown with the names."""
        ...


def anonymous_copy(artifact_type: ArtifactType, artifact: Artifact) -> Artifact:
    """What a reviewer gets when the author is hidden: no file name, no names in metadata."""
    copy = replace(artifact, filename=None)
    if isinstance(artifact_type, HidesAuthors):
        copy = replace(artifact_type.without_names(copy), filename=None)
    return copy


@dataclass(frozen=True)
class PluginServices:
    """What the core lends to plugins that need the world outside: given at startup by the
    composition root, so a plugin never imports an adapter."""

    pages: PageChecker
    reader: PageReader | None = None  # reads a page's text for AI reviews (ADR 0025)


@runtime_checkable
class UsesServices(Protocol):
    def connect(self, services: PluginServices) -> None: ...


def connect_plugins(plugins: Iterable[object], services: PluginServices) -> None:
    for plugin in plugins:
        if isinstance(plugin, UsesServices):
            plugin.connect(services)


class UnknownArtifactType(KeyError):
    pass


class ArtifactRegistry:
    def __init__(self, types: Iterable[ArtifactType] = ()) -> None:
        self._types: dict[str, ArtifactType] = {}
        for t in types:
            self.register(t)

    def register(self, artifact_type: ArtifactType) -> None:
        if artifact_type.key in self._types:
            raise ValueError(f"artifact type {artifact_type.key!r} is registered twice")
        self._types[artifact_type.key] = artifact_type

    def get(self, key: str) -> ArtifactType:
        try:
            return self._types[key]
        except KeyError:
            raise UnknownArtifactType(key) from None

    def all(self) -> list[ArtifactType]:
        return list(self._types.values())

    def for_input(self, input_kind: str) -> ArtifactType | None:
        """The first type that takes this kind of input ("url" for a web address)."""
        return next((t for t in self._types.values() if t.input_kind == input_kind), None)
