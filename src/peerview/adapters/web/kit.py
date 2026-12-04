"""Small helpers shared by the route modules: rendering, CSRF-checked forms."""

from __future__ import annotations

import mimetypes
import re
from contextvars import ContextVar
from dataclasses import dataclass
from html import escape

from fastapi.responses import FileResponse, HTMLResponse
from fastapi.templating import Jinja2Templates
from loguru import logger
from starlette.datastructures import FormData, UploadFile
from starlette.requests import Request
from starlette.responses import Response

from peerview.adapters.settings import Settings
from peerview.adapters.web.session import (
    FormRefusal,
    csrf_refusal,
    csrf_token_for,
    set_csrf_cookie,
)
from peerview.application.artifacts import Part, Upload
from peerview.application.work_files import ServedFile
from peerview.domain.rubrics import DEFAULT_VOTE, VoteScale

# Larger bodies are refused before they are read. A reverse proxy should enforce the same
# limits for requests that do not announce their size. Someone signed in may send a video
# (ADR 0037); a visitor's file is kept in the database while they sign in, so it stays small.
MAX_BODY_BYTES = 12_000_000
MAX_SIGNED_IN_BODY_BYTES = 100_000_000
IN_MEMORY_BYTES = 10_000_000  # a larger file is left where the upload put it
_OPTION = re.compile(r"opt_([a-z_]{1,30})")

# Why this request's form was refused, so forbidden() can say it (one value per request task).
_refusal: ContextVar[FormRefusal | None] = ContextVar("form_refusal", default=None)


@dataclass
class VoteFields:
    """The fields of "A statement and a vote" as typed; the drafts of the pages that offer it
    carry them, so the form shows them again when something needs fixing."""

    vote: bool = False
    vote_low: str = DEFAULT_VOTE.low
    vote_high: str = DEFAULT_VOTE.high
    vote_low_label: str = DEFAULT_VOTE.low_label
    vote_high_label: str = DEFAULT_VOTE.high_label

    @property
    def scale(self) -> VoteScale | None:
        """The range to ask for, or None when the box is not ticked."""
        if not self.vote:
            return None
        return VoteScale(self.vote_low, self.vote_high, self.vote_low_label, self.vote_high_label)


class WebKit:
    def __init__(self, templates: Jinja2Templates, settings: Settings) -> None:
        self.templates = templates
        self.settings = settings

    def render(
        self, request: Request, name: str, context: dict[str, object], status: int = 200
    ) -> Response:
        token, new = csrf_token_for(request)
        response = self.templates.TemplateResponse(
            request, name, {"csrf_token": token, **context}, status_code=status
        )
        if new:
            set_csrf_cookie(response, token, secure=self.settings.https)
        # The page carries this browser's form token: no shared cache may keep it for others.
        response.headers.setdefault("Cache-Control", "private, no-cache")
        return response

    async def checked_form(self, request: Request) -> FormData | None:
        form = await request.form()
        submitted = form.get("csrf")
        refusal = csrf_refusal(
            request, submitted if isinstance(submitted, str) else None, self.settings.origin
        )
        _refusal.set(refusal)
        if refusal is None:
            return form
        logger.warning("Form refused on {}: {}", request.url.path, refusal.log)
        return None

    def forbidden(self) -> Response:
        """The page for a refused form: what went wrong, in words, and what to do."""
        origin = escape(self.settings.origin)
        refusal = _refusal.get()
        if refusal is None or refusal.kind == "stale_page":
            message = (
                "This page was out of date: it was opened before your browser's form cookie "
                "was renewed. Reload the page and send it again."
            )
        elif refusal.kind == "no_cookie":
            secure = " and that you opened it with https://" if self.settings.https else ""
            message = (
                "Your browser did not send peerview.it's form cookie, so the form could not be "
                "checked. Reload the page and send it again. If it happens again, check that "
                f"cookies are allowed for {escape(self.settings.host)}{secure}."
            )
        else:
            message = (
                f"This page was opened at {escape(refusal.opened_at)}, but peerview.it's address "
                f"is {origin}. Forms only work there: open it at that address and try again."
            )
        return HTMLResponse(
            f"<!doctype html><title>Form refused</title><p>{message}</p>"
            f'<p><a href="{origin}/">Open peerview.it at {origin}</a></p>',
            403,
        )

    @staticmethod
    def vote_fields(form: FormData) -> VoteFields:
        """What the person set under "A statement and a vote" (ADR 0036)."""
        usual = VoteFields()
        return VoteFields(
            form.get("vote") == "on",
            WebKit.text(form, "vote_low").strip() or usual.vote_low,
            WebKit.text(form, "vote_high").strip() or usual.vote_high,
            WebKit.text(form, "vote_low_label").strip()[:200],
            WebKit.text(form, "vote_high_label").strip()[:200],
        )

    @staticmethod
    def part_response(piece: Part) -> Response:
        """One part of a work (a file of code, ADR 0035), made by its plugin as a piece of a
        page for the browser to put into the page that asked."""
        return Response(
            piece.content,
            media_type=piece.media_type,
            headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"},
        )

    @staticmethod
    def too_big(request: Request, *, signed_in: bool) -> bool:
        """Whether the request announces a body over the limit: refused before it is read."""
        limit = MAX_SIGNED_IN_BODY_BYTES if signed_in else MAX_BODY_BYTES
        try:
            return int(request.headers.get("content-length", "0")) > limit
        except ValueError:
            return True

    @staticmethod
    def upload_options(form: FormData) -> dict[str, str]:
        """What the person ticked among a kind of work's own choices (`opt_<name>` fields)."""
        found: dict[str, str] = {}
        for key, value in list(form.items())[:60]:
            named = _OPTION.fullmatch(key)
            if named and isinstance(value, str) and value:
                found[named.group(1)] = value[:100]
        return found

    @staticmethod
    async def file_upload(
        form: FormData, key: str, *, keep_whole: bool, read_limit: int = IN_MEMORY_BYTES + 1
    ) -> Upload | None:
        """The file sent under `key`. A file over 10 MB stays where the upload put it when
        `keep_whole` (a video, ADR 0037); otherwise only `read_limit` bytes are read, enough
        for the kind of work to say it is too large."""
        value = form.get(key)
        if not isinstance(value, UploadFile) or not value.filename:
            return None
        options = WebKit.upload_options(form)
        size = value.size
        if size is None:
            size = value.file.seek(0, 2)
        await value.seek(0)
        if keep_whole and size > IN_MEMORY_BYTES:
            return Upload(file=value.file, size=size, filename=value.filename, options=options)
        content = await value.read(read_limit)
        return Upload(content=content, filename=value.filename, options=options)

    @staticmethod
    def file_response(served: ServedFile, name: str, *, attachment: bool = False) -> Response:
        """A kept file (a video, ADR 0037), sent in pieces: the browser asks for the byte
        ranges it plays. Private, and never taken for another kind of file."""
        return FileResponse(
            served.path,
            media_type=served.media_type,
            filename=name,
            content_disposition_type="attachment" if attachment else "inline",
            headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=600"},
        )

    @staticmethod
    def gone() -> Response:
        """A kept file that has left the server (ADR 0038): never its note in its place."""
        return HTMLResponse("This file is no longer on peerview.it.", 410)

    @staticmethod
    def work_name(media_type: str) -> str:
        """The name a reviewer's download gets: `work`, with the ending of its kind of file."""
        ending = mimetypes.guess_extension(media_type.split(";")[0].strip()) or ""
        return f"work{ending}"

    @staticmethod
    def text(form: FormData, key: str) -> str:
        value = form.get(key)
        return value if isinstance(value, str) else ""

    @staticmethod
    def texts(form: FormData, key: str) -> list[str]:
        """Every text value sent under one name (a group of checkboxes)."""
        return [v for v in form.getlist(key) if isinstance(v, str)]
