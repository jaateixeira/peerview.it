"""Built-in artifact type: PDF files."""

from __future__ import annotations

import io
import logging
import math
import re
from collections.abc import Mapping
from html import escape
from typing import Literal

from pypdf import PdfReader, PdfWriter
from pypdf.errors import PyPdfError
from pypdf.generic import DictionaryObject, NameObject

from peerview.application.artifacts import ArtifactError, Upload
from peerview.domain.calls import Artifact

MAX_PAGES = 1_000  # pages read for an AI review
MIN_SIDE = 0.005  # the smallest marked area: half a percent of the page, each way
_UNITS = 10_000  # pinned areas are kept to four decimals of the page's width and height


class PdfArtifact:
    key = "pdf"
    label = "PDF"
    input_kind: Literal["text", "file", "url"] = "file"
    accept = ".pdf,application/pdf"
    max_bytes = 10_000_000
    annotation_kind = "pdf_area"  # comments are pinned to areas of pages (ADR 0032)
    pinned_view = "Show the comments on the pages"

    def ingest(self, upload: Upload) -> Artifact:
        data = upload.content or b""
        if not data:
            raise ArtifactError("Choose a PDF file first.")
        if len(data) > self.max_bytes:
            raise ArtifactError("That file is too large (limit: 10 MB).")
        if not data.startswith(b"%PDF-"):
            raise ArtifactError("That file is not a PDF.")
        return Artifact(self.key, "application/pdf", data, _safe_name(upload.filename))

    def text_of(self, artifact: Artifact) -> str:
        """The text of every page, in order (ADR 0025). A scanned PDF has none."""
        logging.getLogger("pypdf").setLevel(logging.ERROR)  # odd PDFs are common; no noise
        try:
            reader = PdfReader(io.BytesIO(artifact.content))
            pages = [(page.extract_text() or "").strip() for page in reader.pages[:MAX_PAGES]]
        except (PyPdfError, ValueError, KeyError, TypeError, OSError):
            raise ArtifactError("peerview.it could not read the text of this PDF.") from None
        text = "\n\n".join(page for page in pages if page)
        if not text.strip():
            raise ArtifactError(
                "This PDF has no text to read: it may be scanned pages. Save it with its text "
                "(or run text recognition on it) and try again."
            )
        return text

    def without_names(self, artifact: Artifact) -> Artifact:
        """Drop the document properties, the XMP metadata and the names on comments, which
        word processors fill with the author's name (ADR 0028)."""
        logging.getLogger("pypdf").setLevel(logging.ERROR)
        try:
            writer = PdfWriter(clone_from=PdfReader(io.BytesIO(artifact.content)))
            writer.metadata = None
            writer.root_object.pop(NameObject("/Metadata"), None)
            for page in writer.pages:
                page.pop(NameObject("/Metadata"), None)
                for ref in page.get("/Annots") or []:
                    note = ref.get_object()
                    if isinstance(note, DictionaryObject):
                        for key in ("/T", "/Popup", "/RC"):
                            note.pop(NameObject(key), None)
            out = io.BytesIO()
            writer.write(out)
        except (PyPdfError, ValueError, KeyError, TypeError, OSError, AttributeError):
            raise ArtifactError("peerview.it could not remove the names from this PDF.") from None
        return Artifact(self.key, artifact.media_type, out.getvalue(), None)

    def render_html(self, artifact: Artifact, raw_url: str) -> str:
        """The pages, drawn by PDF.js where the browser runs it (static/js/pdf-pages.js), and
        always a link to open the file itself (ADR 0032)."""
        url = escape(raw_url, quote=True)
        return (
            f'<div class="pdf-pages" data-pdf="{url}"></div>'
            f'<p class="pdf-open"><a href="{url}" target="_blank" rel="noopener">Open the PDF'
            "</a> <small>in your browser's own viewer</small></p>"
        )

    def check_selector(self, artifact: Artifact, selector: Mapping[str, str]) -> dict[str, str]:
        """An area of a page: the page number, then the area's left, top, width and height as
        fractions of the page's width and height from its top-left corner. The whole page is
        0, 0, 1, 1. Kept to four decimals, and always on the page."""
        try:
            page = int(selector.get("page", ""))
            x, y, w, h = (float(selector.get(key, "")) for key in "xywh")
        except ValueError:
            raise ArtifactError("Mark an area on a page first.") from None
        if not all(math.isfinite(v) for v in (x, y, w, h)) or not (
            0 <= x < 1 and 0 <= y < 1 and w > 0 and h > 0 and x + w <= 1.0001 and y + h <= 1.0001
        ):
            raise ArtifactError("Mark an area on a page first.")
        left, top = math.floor(x * _UNITS), math.floor(y * _UNITS)
        width = min(round(w * _UNITS), _UNITS - left)
        height = min(round(h * _UNITS), _UNITS - top)
        if width < MIN_SIDE * _UNITS or height < MIN_SIDE * _UNITS:
            raise ArtifactError("Mark a larger area, or comment on the whole page.")
        if not 1 <= page <= self._pages(artifact):
            raise ArtifactError("That page is not in this PDF.")
        area = (left, top, width, height)
        return {
            "page": str(page),
            **{k: f"{v / _UNITS:.4f}" for k, v in zip("xywh", area, strict=True)},
        }

    def place_of(self, selector: Mapping[str, str]) -> str:
        page = selector.get("page", "")
        if not page:
            return ""
        whole = [selector.get(k) for k in "xywh"] == ["0.0000", "0.0000", "1.0000", "1.0000"]
        return f"Page {page}" if whole else f"Page {page}, marked area"

    @staticmethod
    def _pages(artifact: Artifact) -> int:
        logging.getLogger("pypdf").setLevel(logging.ERROR)
        try:
            return len(PdfReader(io.BytesIO(artifact.content)).pages)
        except (PyPdfError, ValueError, KeyError, TypeError, OSError, AttributeError):
            raise ArtifactError("peerview.it could not read the pages of this PDF.") from None


def _safe_name(name: str | None) -> str | None:
    if not name:
        return None
    base = re.split(r"[\\/]", name)[-1]
    base = re.sub(r"[^\w.\- ]", "_", base).strip(" .")
    return base[:120] or None
