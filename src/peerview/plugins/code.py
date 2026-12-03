"""Built-in artifact type: source code, given as one file or as a zip or tar archive, and
browsed one file at a time (ADR 0035).

peerview.it never unpacks an archive onto its disk. It reads the files in memory and keeps
its own zip of them: the files in name order with one fixed date, so nothing of the
uploader's archive (history, dates, owner names) is kept. Pygments colours the code on the
server.
"""

from __future__ import annotations

import io
import posixpath
import tarfile
import threading
import zipfile
from collections import OrderedDict
from collections.abc import Iterator, Mapping
from html import escape
from typing import Literal
from urllib.parse import quote

from pygments import highlight
from pygments.formatters import HtmlFormatter  # pyright: ignore[reportUnknownVariableType]
from pygments.lexer import Lexer
from pygments.lexers import find_lexer_class_for_filename
from pygments.lexers.special import TextLexer
from pygments.util import ClassNotFound

from peerview.application.artifacts import ArtifactError, Part, Upload
from peerview.domain.calls import Artifact

MAX_FILES = 2_000
MAX_UNPACKED = 40_000_000  # bytes of files an archive may unpack to
MAX_ENTRIES = 50_000  # entries read from an archive, kept or left out, before giving up
MAX_PASSED_OVER = 200_000_000  # bytes of left-out files a tar may make peerview.it read past
MAX_SHOWN = 1_000_000  # a larger file is listed, not shown
MAX_COLOURED = 200_000  # a larger file is shown without colours
MAX_PATH = 255
MAX_QUOTE = 1_000  # characters of the lines kept with a comment
OPEN_FOLDERS_UP_TO = 100  # with more files, only the folder of the open file starts open

ARCHIVE_ENDINGS = (".zip", ".tar", ".tgz", ".tar.gz", ".tbz2", ".tar.bz2", ".txz", ".tar.xz")
# A single file with one of these endings is prose, reviewed as text, not as code.
PROSE_ENDINGS = (".txt", ".text", ".md", ".markdown", ".rst", ".tex", ".rtf", ".adoc", ".org")
# Left out of what is kept: version-control folders and system clutter.
LEFT_OUT_FOLDERS = frozenset({".git", ".hg", ".svn", "__MACOSX"})
LEFT_OUT_FILES = frozenset({".DS_Store", "Thumbs.db"})
_EPOCH = (1980, 1, 1, 0, 0, 0)
_UNREADABLE_ZIP = (
    zipfile.BadZipFile,
    zipfile.LargeZipFile,
    NotImplementedError,  # a way of packing this Python cannot read
    RuntimeError,
    OSError,
    EOFError,
    ValueError,
    KeyError,
)
_NOT_READ = "peerview.it could not read that archive. Make a new zip or tar and try again."
_PAGE = "text/html; charset=utf-8"


def _text_of(data: bytes) -> str | None:
    """The file as text with plain line ends, or None when it is not text (UTF-8)."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None
    if any(c < " " and c not in "\t\n\r\f" for c in text):
        return None
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _lines(text: str) -> list[str]:
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def _clean_path(name: str) -> str | None:
    """A path inside the archive, with `/` between folders; None for what is left out."""
    parts = [p for p in name.replace("\\", "/").split("/") if p not in ("", ".")]
    if not parts:
        return None
    if ".." in parts:
        raise ArtifactError("That archive has paths that point outside it.")
    if LEFT_OUT_FOLDERS.intersection(parts) or parts[-1] in LEFT_OUT_FILES:
        return None
    if parts[-1].startswith("._") and len(parts) > 1 and parts[0] == "__MACOSX":
        return None
    path = "/".join(parts)
    try:
        path.encode("utf-8")
    except UnicodeEncodeError:
        raise ArtifactError("A file name in that archive cannot be read.") from None
    if len(path) > MAX_PATH or any(c < " " or c == "\x7f" for c in path):
        raise ArtifactError("A file name in that archive is too long or cannot be shown.")
    return path


def _size(count: int) -> str:
    if count >= 1_000_000:
        return f"{count / 1_000_000:.1f} MB"
    return f"{max(count // 1000, 1)} kB"


class _Folder:
    """A folder of the list of files: the folders in it, and its files by name."""

    def __init__(self) -> None:
        self.folders: dict[str, _Folder] = {}
        self.files: dict[str, str] = {}  # name -> whole path


class _Collected:
    """The files read from an upload, within the limits."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.total = 0

    def room(self, declared: int) -> None:
        if self.total + declared > MAX_UNPACKED:
            raise ArtifactError(
                f"That archive unpacks to more than {MAX_UNPACKED // 1_000_000} MB. "
                "Leave out data, builds and downloaded packages."
            )

    def add(self, path: str, data: bytes) -> None:
        self.room(len(data))
        if path not in self.files and len(self.files) >= MAX_FILES:
            raise ArtifactError(
                f"That archive has more than {MAX_FILES:,} files. Leave out builds and "
                "downloaded packages (folders such as node_modules)."
            )
        self.total += len(data) - len(self.files.get(path, b""))
        self.files[path] = data


def _from_zip(content: bytes) -> dict[str, bytes]:
    found = _Collected()
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            infos = [i for i in archive.infolist() if not i.is_dir()]
            if len(infos) > MAX_ENTRIES:
                found.room(MAX_UNPACKED + 1)
            names = {i.filename for i in infos}
            if "[Content_Types].xml" in names or (
                "mimetype" in names and archive.read("mimetype")[:12] == b"application/"
            ):
                raise ArtifactError(
                    "That looks like an office document, not code. Upload source files, a zip "
                    "or a tar; for a document, upload a PDF."
                )
            for info in infos:
                if (info.external_attr >> 16) & 0o170000 == 0o120000:  # a symbolic link
                    continue
                path = _clean_path(info.filename)
                if path is None:
                    continue
                if info.flag_bits & 0x1:
                    raise ArtifactError(
                        "That zip is protected with a password. Upload one without a password."
                    )
                found.room(info.file_size)
                with archive.open(info) as member:
                    data = member.read(MAX_UNPACKED - found.total + 1)
                found.add(path, data)
    except ArtifactError:
        raise
    except _UNREADABLE_ZIP:
        raise ArtifactError(_NOT_READ) from None
    return found.files


def _from_tar(content: bytes) -> dict[str, bytes]:
    found = _Collected()
    try:
        with tarfile.open(fileobj=io.BytesIO(content), mode="r:*") as archive:
            entries = passed_over = 0
            for member in archive:
                entries += 1
                if not member.isfile():  # links, devices and folders are left out
                    continue
                path = _clean_path(member.name)
                if path is None:
                    # A tar is read from start to end: what is left out is still unpacked.
                    passed_over += member.size
                if entries > MAX_ENTRIES or passed_over > MAX_PASSED_OVER:
                    found.room(MAX_UNPACKED + 1)
                if path is None:
                    continue
                found.room(member.size)
                reader = archive.extractfile(member)
                if reader is None:
                    continue
                found.add(path, reader.read(MAX_UNPACKED - found.total + 1))
    except ArtifactError:
        raise
    except (tarfile.TarError, OSError, EOFError, ValueError, KeyError):
        raise ArtifactError(_NOT_READ) from None
    return found.files


def _without_top_folder(files: dict[str, bytes]) -> dict[str, bytes]:
    """`kale-main/src/app.py` becomes `src/app.py` when one folder holds everything."""
    tops = {path.split("/", 1)[0] for path in files}
    if len(tops) != 1 or any("/" not in path for path in files):
        return files
    return {path.split("/", 1)[1]: data for path, data in files.items()}


def _is_archive(content: bytes) -> Literal["zip", "tar", ""]:
    if content[:4] in (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08"):
        return "zip"
    compressed = (
        content[:2] == b"\x1f\x8b" or content[:3] == b"BZh" or content[:6] == b"\xfd7zXZ\x00"
    )
    if compressed or content[257:262] == b"ustar":
        return "tar"
    return ""


def _stem(filename: str) -> str:
    name = posixpath.basename(filename.replace("\\", "/")) or "code"
    lower = name.lower()
    for ending in sorted(ARCHIVE_ENDINGS, key=len, reverse=True):
        if lower.endswith(ending):
            return name[: -len(ending)] or "code"
    return name.rsplit(".", 1)[0] or "code"


def _lexer_for(path: str) -> Lexer | None:
    """The language of a file, by its name; None for one Pygments does not know."""
    try:
        found = find_lexer_class_for_filename(posixpath.basename(path))
    except (ClassNotFound, ValueError):
        return None
    if found is None or found is TextLexer:
        return None
    return found(stripnl=False, stripall=False, ensurenl=False)


class CodeArtifact:
    key = "code"
    label = "Code"
    input_kind: Literal["text", "file", "url"] = "file"
    accept = ""  # source files have any ending
    max_bytes = 10_000_000
    annotation_kind = "code_lines"  # a file and, in it, a first and a last line
    pinned_view = "Show the comments in the code"

    def __init__(self) -> None:
        # files as shown, kept for a while: colouring a long file takes time
        self._shown: OrderedDict[tuple[str, str, str], str] = OrderedDict()
        self._lock = threading.Lock()

    # -- what peerview.it takes --------------------------------------------------------------

    def claims(self, upload: Upload) -> bool:
        """An archive is code. A single file is code when its name is a programming language's;
        `.txt`, `.md` and the like stay text."""
        if upload.content is None or not upload.filename:
            return False
        name = upload.filename.lower()
        if name.endswith(ARCHIVE_ENDINGS):
            return True
        if name.endswith(PROSE_ENDINGS):
            return False
        return _lexer_for(upload.filename) is not None

    def ingest(self, upload: Upload) -> Artifact:
        content = upload.content or b""
        if not content:
            raise ArtifactError("That file is empty.")
        if len(content) > self.max_bytes:
            raise ArtifactError("That file is too large (limit: 10 MB).")
        filename = upload.filename or "code.txt"
        archive = _is_archive(content)
        if archive:
            read = _from_zip(content) if archive == "zip" else _from_tar(content)
            files = _without_top_folder(read)
            if not files:
                raise ArtifactError("There are no files in that archive.")
        else:
            if _text_of(content) is None:
                raise ArtifactError(
                    "peerview.it shows code as text, and that file is not text. Upload source "
                    "files, or several of them in a zip or a tar."
                )
            name = _clean_path(posixpath.basename(filename.replace("\\", "/"))) or "code.txt"
            files = {name: content}
        folders = {path.rsplit("/", i)[0] for path in files for i in range(1, path.count("/") + 1)}
        if folders.intersection(files):
            raise ArtifactError("That archive has a file and a folder with the same name.")
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as kept:
            for path in sorted(files):
                info = zipfile.ZipInfo(path, _EPOCH)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 3
                info.external_attr = 0o644 << 16
                kept.writestr(info, files[path])
        data = buffer.getvalue()
        if len(data) > 2 * self.max_bytes:
            raise ArtifactError("That archive is too large once unpacked (limit: 20 MB).")
        return Artifact(self.key, "application/zip", data, f"{_stem(filename)}.zip")

    # -- showing one file at a time ----------------------------------------------------------

    def render_html(self, artifact: Artifact, raw_url: str) -> str:
        return self.render_html_at(artifact, raw_url, "")

    def render_html_at(self, artifact: Artifact, raw_url: str, part: str) -> str:
        with self._open(artifact) as kept:
            paths = kept.namelist()
            current = part if part in paths else ("" if part else self._first(kept, paths))
            pane = self._file_html(artifact, kept, current, raw_url) if current else ""
        if part and not current:
            pane = '<p class="error" role="alert">That file is not in this code.</p>'
        url = escape(raw_url, quote=True)
        count = f"{len(paths)} file{'' if len(paths) == 1 else 's'}"
        return (
            # hx-boost off: the file links are plain links, opened in place by code-review.js
            f'<div class="code-browser" hx-boost="false" data-code="{url}" '
            f'data-part="{escape(current, quote=True)}">'
            f'<details class="code-files" open><summary>Files <small>({len(paths)})</small>'
            "</summary>"
            f"{self._tree_html(paths, current)}"
            f'<p class="code-download"><a href="{url}" download>Download the code</a> '
            f"<small>(zip, {count})</small></p></details>"
            f'<div class="code-pane">{pane}</div></div>'
        )

    def part(self, artifact: Artifact, name: str, raw_url: str) -> Part | None:
        with self._open(artifact) as kept:
            if name not in kept.namelist():
                return None
            return Part(self._file_html(artifact, kept, name, raw_url).encode("utf-8"), _PAGE)

    def part_of(self, selector: Mapping[str, str]) -> str:
        path = selector.get("file", "")
        if not path:
            return ""
        line = selector.get("start", "")
        return f"?part={quote(path, safe='/')}" + (f"#L{line}" if line else "")

    @staticmethod
    def _open(artifact: Artifact) -> zipfile.ZipFile:
        try:
            return zipfile.ZipFile(io.BytesIO(artifact.content))
        except zipfile.BadZipFile:
            raise ArtifactError("peerview.it could not read this code.") from None

    @staticmethod
    def _first(kept: zipfile.ZipFile, paths: list[str]) -> str:
        """The README at the top if there is one, else the first file that is text."""
        tops = [p for p in paths if "/" not in p]
        readmes = [p for p in tops if p.lower().startswith("readme")]
        for path in [*readmes, *paths][:50]:
            info = kept.getinfo(path)
            if info.file_size <= MAX_SHOWN and _text_of(kept.read(path)) is not None:
                return path
        return paths[0] if paths else ""

    @staticmethod
    def _tree_html(paths: list[str], current: str) -> str:
        top = _Folder()
        for path in paths:
            folder = top
            *folders, name = path.split("/")
            for each in folders:
                folder = folder.folders.setdefault(each, _Folder())
            folder.files[name] = path
        open_all = len(paths) <= OPEN_FOLDERS_UP_TO

        def walk(folder: _Folder, prefix: str) -> Iterator[str]:
            yield '<ul class="code-tree">'
            for name in sorted(folder.folders, key=str.lower):
                inside = f"{prefix}{name}/"
                is_open = " open" if open_all or current.startswith(inside) else ""
                yield f"<li><details{is_open}><summary>{escape(name)}</summary>"
                yield from walk(folder.folders[name], inside)
                yield "</details></li>"
            for name in sorted(folder.files, key=str.lower):
                path = folder.files[name]
                here = ' aria-current="true"' if path == current else ""
                yield (
                    f'<li><a href="?part={quote(path, safe="/")}" '
                    f'data-part="{escape(path, quote=True)}"{here}>{escape(name)}</a></li>'
                )
            yield "</ul>"

        return "".join(walk(top, ""))

    def _file_html(self, artifact: Artifact, kept: zipfile.ZipFile, path: str, raw_url: str) -> str:
        key = (artifact.digest, path, raw_url)
        with self._lock:
            body = self._shown.get(key, "")
            if body:
                self._shown.move_to_end(key)
        if not body:
            body = self._file_body(kept, path, raw_url)
            with self._lock:
                self._shown[key] = body
                while len(self._shown) > 64:
                    self._shown.popitem(last=False)
        return body

    @staticmethod
    def _file_body(kept: zipfile.ZipFile, path: str, raw_url: str) -> str:
        """One file as a piece of a page."""
        shown = escape(path, quote=True)
        head = f'<div class="code-file" data-part="{shown}"'
        title = f'<p class="code-path"><strong>{shown}</strong>'
        url = escape(raw_url, quote=True)
        download = f'<a href="{url}" download>Download the code</a> to open it.'
        size = kept.getinfo(path).file_size
        if size > MAX_SHOWN:
            return (
                f"{head}>{title} <small>{_size(size)}</small></p>"
                f'<p class="notice">This file is too large to show here. {download}</p></div>'
            )
        text = _text_of(kept.read(path))
        if text is None:
            return (
                f"{head}>{title} <small>{_size(size)}</small></p>"
                f'<p class="notice">This file is not text, so it is not shown here. {download}'
                "</p></div>"
            )
        lines = _lines(text)
        lexer = _lexer_for(path) if size <= MAX_COLOURED else None
        rows: list[str] | None = None
        if lexer is not None:
            try:
                coloured = highlight("\n".join(lines), lexer, HtmlFormatter(nowrap=True))
                rows = coloured.split("\n")
            except Exception:
                rows = None
            if rows is not None and rows and rows[-1] == "" and len(rows) == len(lines) + 1:
                rows.pop()
            if rows is not None and len(rows) != len(lines):
                rows = None  # the colours would not line up: show the file plain
        if rows is None:
            rows = [escape(line) for line in lines]
        language = f"{escape(lexer.name)} · " if lexer is not None else ""
        about = f"{language}{len(lines)} line{'' if len(lines) == 1 else 's'}"
        table = "".join(
            f'<tr id="L{n}" data-line="{n}"><th scope="row"><a href="#L{n}">{n}</a></th>'
            f"<td><code>{row}</code></td></tr>"
            for n, row in enumerate(rows, 1)
        )
        body = (
            f'<div class="code-scroll"><table class="code-lines hl"><tbody>{table}</tbody>'
            "</table></div>"
            if lines
            else '<p class="notice">This file is empty.</p>'
        )
        return f'{head} data-lines="{len(lines)}">{title} <small>{about}</small></p>{body}</div>'

    # -- comments pinned to lines ------------------------------------------------------------

    def check_selector(self, artifact: Artifact, selector: Mapping[str, str]) -> dict[str, str]:
        """A file, and in it a first and a last line; or the file alone, for a comment on the
        whole file. The lines' own text is kept with the comment (`quote`)."""
        path = selector.get("file", "").strip()
        first, last = selector.get("start", "").strip(), selector.get("end", "").strip()
        with self._open(artifact) as kept:
            if not path or path not in kept.namelist():
                raise ArtifactError("Choose a line of a file first.")
            if not first and not last:
                return {"file": path}
            try:
                start, end = sorted((int(first), int(last)))
            except ValueError:
                raise ArtifactError("Choose a line of a file first.") from None
            if kept.getinfo(path).file_size > MAX_SHOWN:
                raise ArtifactError("Comments on lines need a file that is shown.")
            text = _text_of(kept.read(path))
        if text is None:
            raise ArtifactError("Comments on lines need a file that is text.")
        lines = _lines(text)
        if not 1 <= start <= end <= len(lines):
            raise ArtifactError("Those lines are not in this file.")
        quoted = "\n".join(lines[start - 1 : end])[:MAX_QUOTE]
        return {"file": path, "start": str(start), "end": str(end), "quote": quoted}

    def place_of(self, selector: Mapping[str, str]) -> str:
        path = selector.get("file", "")
        start, end = selector.get("start", ""), selector.get("end", "")
        if not path or not start:
            return path
        return f"{path}, line {start}" if start == end else f"{path}, lines {start} to {end}"
