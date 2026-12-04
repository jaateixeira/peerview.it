"""Built-in artifact type: a video, played in the browser, with comments at moments
(ADR 0037).

peerview.it converts nothing, so it takes what every browser plays: an MP4 whose picture is
H.264, or a WebM. It reads the file's own structure, never its name, and refuses the rest in
words that say what to export instead. The file is kept outside the database (`KeepsFile`);
the work's content is a small note about it.
"""

from __future__ import annotations

import json
import math
import struct
from collections.abc import Iterator, Mapping
from datetime import date
from html import escape
from typing import Any, BinaryIO, Literal

from peerview.application.artifacts import ArtifactError, KeptFile, Part, Upload, UploadOption
from peerview.domain.calls import Artifact

MAX_MOOV = 30_000_000  # bytes of an MP4's index read to learn what is in it
MAX_BOXES = 1_000  # boxes looked at in one file before giving up
A_DAY = 86_400.0  # seconds: the latest moment taken when a video's length is not known
SLACK = 0.5  # seconds a moment may lie past the length read from the file

VIDEO_ENDINGS = (".mp4", ".m4v", ".webm", ".avi", ".mov", ".mkv", ".wmv", ".flv", ".mpg", ".mpeg")
H264 = frozenset({b"avc1", b"avc3"})
HEVC = frozenset({b"hvc1", b"hev1", b"dvh1", b"dvhe"})
CONTAINERS = frozenset({b"moov", b"trak", b"mdia", b"minf", b"stbl"})
_TAKES = "peerview.it plays MP4 videos (H.264) and WebM videos."
_EXPORT = "Export or convert it to MP4 (H.264), for example with HandBrake or VLC, and upload that."
_CUT_SHORT = f"peerview.it could not read that video: it may be cut short. {_TAKES}"


def clock(seconds: float) -> str:
    """A moment as people read it: 1:23, or 1:02:03 from an hour on."""
    whole = int(seconds)
    hours, minutes, rest = whole // 3600, (whole % 3600) // 60, whole % 60
    return f"{hours}:{minutes:02d}:{rest:02d}" if hours else f"{minutes}:{rest:02d}"


def _megabytes(count: int) -> str:
    if count < 1_000_000:
        return f"{max(round(count / 1000), 1)} kB"
    return f"{round(count / 1_000_000)} MB"


def _seconds(text: str) -> float:
    """A moment typed as seconds (`83.4`) or as a clock (`1:23`, `1:02:03.5`)."""
    parts = text.strip().split(":")
    if not 1 <= len(parts) <= 3 or not all(parts):
        raise ValueError(text)
    numbers = [float(part) for part in parts]
    if not all(math.isfinite(n) and n >= 0 for n in numbers):
        raise ValueError(text)
    if any(n >= 60 for n in numbers[1:]):  # 1:75 is not a time
        raise ValueError(text)
    total = 0.0
    for number in numbers:
        total = total * 60 + number
    return total


def _boxes(data: bytes, start: int, end: int) -> Iterator[tuple[bytes, int, int]]:
    """The boxes of an MP4 between two places in memory: (kind, where its content starts,
    where it ends). Stops at the first box that does not fit."""
    at = start
    for _ in range(MAX_BOXES):
        if at + 8 > end:
            return
        size, kind = struct.unpack_from(">I4s", data, at)
        body = at + 8
        if size == 1:
            if at + 16 > end:
                return
            size = struct.unpack_from(">Q", data, at + 8)[0]
            body = at + 16
        elif size == 0:
            size = end - at
        if size < body - at or at + size > end:
            return
        yield kind, body, at + size
        at += size


def _moov(source: BinaryIO, length: int) -> bytes:
    """The index of an MP4 (its `moov` box), wherever in the file it is."""
    at = 0
    for _ in range(MAX_BOXES):
        source.seek(at)
        header = source.read(16)
        if len(header) < 8:
            break
        size, kind = struct.unpack_from(">I4s", header)
        head = 8
        if size == 1 and len(header) == 16:
            size, head = struct.unpack_from(">Q", header, 8)[0], 16
        elif size == 0:
            size = length - at
        if size < head or at + size > length:
            break
        if kind == b"moov":
            if size > MAX_MOOV:
                break
            source.seek(at + head)
            return source.read(size - head)
        at += size
    raise ArtifactError(_CUT_SHORT)


def _mp4_facts(moov: bytes) -> tuple[float | None, list[bytes]]:
    """How long the video lasts (None if the file does not say) and the kinds of picture in
    it, one for each track of pictures."""
    seconds: float | None = None
    pictures: list[bytes] = []

    def walk(start: int, end: int, depth: int) -> Iterator[tuple[bytes, int, int]]:
        for kind, body, stop in _boxes(moov, start, end):
            yield kind, body, stop
            if kind in CONTAINERS and depth < 6:
                yield from walk(body, stop, depth + 1)

    for kind, body, stop in _boxes(moov, 0, len(moov)):
        if kind == b"mvhd" and stop - body >= 20:
            if moov[body] == 1 and stop - body >= 32:
                scale, units = struct.unpack_from(">IQ", moov, body + 20)
            else:
                scale, units = struct.unpack_from(">II", moov, body + 12)
            if scale and units and units not in (0xFFFFFFFF, 0xFFFFFFFFFFFFFFFF):
                seconds = round(units / scale, 1)
        elif kind == b"trak":
            handler, coded = b"", b""
            for inner, start, end in walk(body, stop, 0):
                if inner == b"hdlr" and end - start >= 12:
                    handler = moov[start + 8 : start + 12]
                elif inner == b"stsd" and end - start >= 16:
                    coded = moov[start + 12 : start + 16]
            if handler == b"vide":
                pictures.append(coded)
    return seconds, pictures


class VideoArtifact:
    key = "video"
    label = "Video"
    input_kind: Literal["text", "file", "url"] = "file"
    accept = ".mp4,.m4v,.webm,video/mp4,video/webm"
    max_bytes = 95_000_000  # one upload must fit under the 100 MB a proxy in front may allow
    annotation_kind = "video_time"  # a moment, or a stretch from one moment to another
    pinned_view = "Show the comments on the video"
    upload_options = (UploadOption("download", "Reviewers may download the video"),)

    # -- what peerview.it takes --------------------------------------------------------------

    def claims(self, upload: Upload) -> bool:
        """A file that is a video by what it is, or that is named like one: then a refusal
        can say what to do about that video."""
        if upload.content is None and upload.file is None:
            return False
        if (upload.filename or "").lower().endswith(VIDEO_ENDINGS):
            return True
        head = upload.head(16)
        return head[4:8] == b"ftyp" or head[:4] == b"\x1a\x45\xdf\xa3" or self._is_avi(head)

    @staticmethod
    def _is_avi(head: bytes) -> bool:
        return head[:4] == b"RIFF" and head[8:12] == b"AVI "

    def ingest(self, upload: Upload) -> Artifact:
        """Check the file and describe the work, without its file: the core keeps the file
        and gives the work its name through `with_file`."""
        length = upload.length
        if not length:
            raise ArtifactError("That file is empty.")
        if length > self.max_bytes:
            raise ArtifactError(
                f"That video is too large ({_megabytes(length)}; limit: 95 MB). Export it "
                "smaller: a lower resolution or a shorter cut."
            )
        head = upload.head(4096)
        if self._is_avi(head):
            raise ArtifactError(f"That is an .avi video, which web browsers cannot play. {_EXPORT}")
        if head[:4] == b"\x1a\x45\xdf\xa3":
            if b"webm" not in head[:64]:
                raise ArtifactError(
                    f"That is a Matroska (.mkv) video, which web browsers do not play. {_EXPORT}"
                )
            media_type, seconds = "video/webm", None  # the player finds out how long it is
        elif head[4:8] == b"ftyp":
            if head[8:12] == b"qt  ":
                raise ArtifactError(
                    f"That is a QuickTime (.mov) video, which not every browser plays. {_EXPORT}"
                )
            try:
                seconds, pictures = _mp4_facts(_moov(upload.open(), length))
            except (struct.error, OSError, ValueError):
                raise ArtifactError(_CUT_SHORT) from None
            if not pictures:
                raise ArtifactError(f"There is no picture in that file, only sound. {_TAKES}")
            if not H264.intersection(pictures):
                if HEVC.intersection(pictures):
                    raise ArtifactError(
                        "That video uses HEVC (H.265), which not every browser plays. Export "
                        'it as H.264 (on an iPhone: Settings, Camera, Formats, "Most '
                        'Compatible"), or convert it, for example with HandBrake.'
                    )
                raise ArtifactError(
                    f"That MP4 uses a kind of video that not every browser plays. {_TAKES} "
                    f"{_EXPORT}"
                )
            media_type = "video/mp4"
        else:
            raise ArtifactError(f"{_TAKES} {_EXPORT}")
        facts = {"seconds": seconds, "download": bool(upload.options.get("download"))}
        return Artifact(self.key, media_type, json.dumps(facts).encode(), upload.filename)

    # -- the note kept in place of the file --------------------------------------------------

    @staticmethod
    def _note(artifact: Artifact) -> dict[str, Any]:
        try:
            found = json.loads(artifact.content)
        except ValueError:
            return {}
        return found if isinstance(found, dict) else {}

    def with_file(self, artifact: Artifact, kept: KeptFile) -> Artifact:
        note = {**self._note(artifact), "key": kept.key, "size": kept.size}
        return Artifact(
            self.key, artifact.media_type, json.dumps(note).encode(), artifact.filename, kept.size
        )

    def file_of(self, artifact: Artifact) -> KeptFile | None:
        note = self._note(artifact)
        key, size = note.get("key"), note.get("size")
        if isinstance(key, str) and isinstance(size, int):
            return KeptFile(key, size)
        return None

    def offers_download(self, artifact: Artifact) -> bool:
        note = self._note(artifact)
        return note.get("download") is True and "key" in note

    def without_file(self, artifact: Artifact, removed_on: date) -> Artifact:
        """The work once its video has left the server (ADR 0038): the note keeps how long
        the video was, so comments at moments stay checked, and says when it was removed."""
        old = self._note(artifact)
        note = {
            "seconds": old.get("seconds"),
            "download": old.get("download") is True,
            "removed": removed_on.isoformat(),
        }
        return Artifact(
            self.key, artifact.media_type, json.dumps(note).encode(), artifact.filename, 0
        )

    def _removed_on(self, artifact: Artifact) -> date | None:
        try:
            return date.fromisoformat(str(self._note(artifact).get("removed", "")))
        except ValueError:
            return None

    def _length(self, artifact: Artifact) -> float | None:
        seconds = self._note(artifact).get("seconds")
        return float(seconds) if isinstance(seconds, int | float) else None

    # -- playing -----------------------------------------------------------------------------

    def render_html(self, artifact: Artifact, raw_url: str) -> str:
        """The browser's own player. static/js/video-review.js adds the steps back and
        forward, the marks of the comments and, for a reviewer, "Comment at"."""
        removed = self._removed_on(artifact)
        if removed is not None:
            return (
                '<div class="video-review video-gone"><p class="notice">This video was removed '
                f"from peerview.it on {removed.day} {removed:%B %Y}. The reviews and the "
                "comments stay.</p></div>"
            )
        url = escape(raw_url, quote=True)
        length = self._length(artifact)
        about = f' data-seconds="{length}"' if length is not None else ""
        kept = self.file_of(artifact)
        download = self.offers_download(artifact)
        offered = (
            f'<p class="video-download"><a href="{url}?download=1" download>Download the video'
            f"</a>{f' <small>({_megabytes(kept.size)})</small>' if kept else ''}</p>"
            if download
            else ""
        )
        return (
            f'<div class="video-review" data-video{about}>'
            f'<video controls preload="metadata" playsinline src="{url}"'
            f"{'' if download else ' controlslist="nodownload"'}>"
            "Your browser cannot play this video here.</video>"
            f"{offered}</div>"
        )

    def render_html_at(self, artifact: Artifact, raw_url: str, part: str) -> str:
        return self.render_html(artifact, raw_url)  # a video has no parts, only moments

    def part(self, artifact: Artifact, name: str, raw_url: str) -> Part | None:
        return None

    def part_of(self, selector: Mapping[str, str]) -> str:
        """`#t=83.4`: the page opens with the video at that moment."""
        at = selector.get("at", "")
        return f"#t={at}" if at else ""

    # -- comments at moments -----------------------------------------------------------------

    def check_selector(self, artifact: Artifact, selector: Mapping[str, str]) -> dict[str, str]:
        """A moment (`at`) and, for a stretch, where it ends (`to`): seconds with one decimal.
        A stretch typed backwards is turned round; one that ends where it starts is a moment."""
        first, second = selector.get("at", "").strip(), selector.get("to", "").strip()
        try:
            moments = sorted(round(_seconds(text), 1) for text in (first, second) if text)
        except ValueError:
            moments = []
        if not first or not moments:
            raise ArtifactError("Choose a moment of the video first.")
        length = self._length(artifact)
        if moments[-1] > (length + SLACK if length is not None else A_DAY):
            raise ArtifactError("That moment is after the end of the video.")
        if len(moments) == 2 and moments[1] > moments[0]:
            return {"at": f"{moments[0]:.1f}", "to": f"{moments[1]:.1f}"}
        return {"at": f"{moments[0]:.1f}"}

    def place_of(self, selector: Mapping[str, str]) -> str:
        try:
            at = float(selector.get("at", ""))
            to = float(selector["to"]) if selector.get("to") else None
        except ValueError:
            return ""
        return clock(at) if to is None else f"{clock(at)} to {clock(to)}"
