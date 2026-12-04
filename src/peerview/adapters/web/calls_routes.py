"""Calls, submissions, revisions and review by link."""

from __future__ import annotations

import re
from datetime import UTC, datetime, tzinfo
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import FormData
from starlette.responses import Response

from peerview.adapters.web.kit import WebKit
from peerview.adapters.web.local_time import BadTime, parse_local, viewer_zone
from peerview.adapters.web.tenancy_routes import current_user
from peerview.application.artifacts import (
    ArtifactError,
    ArtifactType,
    KeepsFile,
    UnknownArtifactType,
    Upload,
    render_work,
)
from peerview.application.calls import (
    AlreadySubmitted,
    CallClosed,
    CallHasSubmissions,
    CallsService,
    InvalidShare,
    ShareLimitReached,
)
from peerview.application.credits import NotEnoughCredit
from peerview.application.keeping import DayMoved, KeepingService, NothingToKeep, NotSelling
from peerview.application.rubrics import RubricsService
from peerview.application.tenancy import NotFound
from peerview.domain.calls import CallAccess, CallId, InvalidCall, ShareTarget, SubmissionId
from peerview.domain.credits import euros
from peerview.domain.identity import User
from peerview.domain.tenancy import GroupId, SpaceId


def parse_deadline(value: str, zone: tzinfo = UTC) -> datetime | None:
    """`datetime-local` input in the viewer's zone, as UTC."""
    try:
        return parse_local(value, zone)
    except BadTime as e:
        raise InvalidCall(str(e)) from None


def parse_access(value: str) -> CallAccess:
    try:
        return CallAccess(value or CallAccess.PROTECTED)
    except ValueError:
        raise InvalidCall("Choose who may submit: protected or public.") from None


def _safe_filename(name: str | None) -> str:
    return re.sub(r"[^\w.\- ]", "_", name or "file")[:120] or "file"


async def read_upload(form: FormData, artifact_type: ArtifactType) -> Upload:
    """Turn the submitted form into an Upload for the plugin, whatever the plugin's input kind."""
    if artifact_type.input_kind == "text":
        value = form.get("text")
        return Upload(text=value if isinstance(value, str) else "")
    if artifact_type.input_kind == "url":
        value = form.get("web_address")
        return Upload(url=value if isinstance(value, str) else "")
    # A kind that keeps its file (a video, ADR 0037) reads it from where the upload put it
    found = await WebKit.file_upload(
        form,
        "file",
        keep_whole=isinstance(artifact_type, KeepsFile),
        read_limit=artifact_type.max_bytes + 1,
    )
    return found or Upload()


def build_calls_router(
    *,
    calls: CallsService,
    rubrics: RubricsService,
    kit: WebKit,
    keeping: KeepingService | None = None,
) -> APIRouter:
    router = APIRouter()
    run = run_in_threadpool

    def words(view: Any) -> Any:
        preset = view.preset
        return preset.word if preset else (lambda concept: concept)

    def call_page(
        request: Request,
        user: User,
        call_id: str,
        *,
        error: str | None = None,
        new_link: str | None = None,
        status: int = 200,
    ) -> Response:
        view = calls.call_view(user.id, CallId(call_id))
        manage = "calls.manage" in {p.value for p in view.permissions}
        shares = calls.shares(user.id, ShareTarget.CALL, call_id) if manage else []
        can_rubrics = "rubrics.manage" in {p.value for p in view.permissions}
        choices = rubrics.rubrics(user.id, view.call.space_id) if manage and can_rubrics else None
        return kit.render(
            request,
            "call.html",
            {
                "page_title": view.call.title,
                "view": view,
                "word": words(view),
                "manage": manage,
                "shares": shares,
                "types": calls.artifact_types(),
                "rubric_view": rubrics.rubric_for_call(user.id, CallId(call_id)),
                "rubric_choices": choices,
                "error": error,
                "new_link": new_link,
                "public_url": f"{kit.settings.origin}/c/{call_id}"
                if view.call.access is CallAccess.PUBLIC and view.call.published
                else None,
            },
            status,
        )

    def submission_page(
        request: Request,
        user: User,
        submission_id: str,
        *,
        rev: int | None = None,
        error: str | None = None,
        new_link: str | None = None,
        status: int = 200,
    ) -> Response:
        sid = SubmissionId(submission_id)
        view = calls.submission_view(user.id, sid)
        # The day a kept file (a video) leaves the server, for its author and organizers
        keep = None
        if keeping is not None and isinstance(view.artifact_type, KeepsFile):
            keep = keeping.offer(user.id, sid)
        shown = view.latest if rev is None else calls.revision(user.id, sid, rev)
        shares = (
            calls.shares(user.id, ShareTarget.SUBMISSION, submission_id) if view.can_share else []
        )
        raw = f"/submissions/{submission_id}/revisions/{shown.number}/raw"
        return kit.render(
            request,
            "submission.html",
            {
                "page_title": view.submission.title,
                "view": view,
                "shown": shown,
                "body": render_work(
                    view.artifact_type,
                    shown.artifact,
                    raw,
                    request.query_params.get("part", "")[:1000],
                ),
                "raw_url": raw,
                "shares": shares,
                "error": error,
                "new_link": new_link,
                "keep": keep,
                "kept": "kept" in request.query_params,
            },
            status,
        )

    def too_big(request: Request) -> bool:
        return kit.too_big(request, signed_in=request.state.user is not None)

    def too_big_response() -> Response:
        return HTMLResponse(
            "That upload is too large: a video can be up to 95 MB, other files up to 10 MB.", 413
        )

    # -- calls ---------------------------------------------------------------------------------

    def calls_page(
        request: Request, user: User, space_id: str, error: str | None = None, status: int = 200
    ) -> Response:
        info = calls.space_calls(user.id, SpaceId(space_id))
        return kit.render(
            request,
            "calls.html",
            {
                "page_title": info.preset.word("calls").capitalize(),
                "space": info.space,
                "calls": info.calls,
                "manage": info.can_manage,
                "word": info.preset.word,
                "types": calls.artifact_types(),
                "error": error,
            },
            status,
        )

    @router.get("/spaces/{space_id}/calls", response_class=HTMLResponse)
    async def call_list(request: Request, space_id: str) -> Response:
        return await run(calls_page, request, current_user(request), space_id)

    @router.post("/spaces/{space_id}/calls")
    async def create_call(request: Request, space_id: str) -> Response:
        form = await kit.checked_form(request)
        if form is None:
            return kit.forbidden()
        user = current_user(request)
        try:
            call = await run(
                lambda: calls.create_call(
                    user.id,
                    SpaceId(space_id),
                    title=kit.text(form, "title"),
                    description=kit.text(form, "description"),
                    artifact_type=kit.text(form, "artifact_type"),
                    group_work=kit.text(form, "group_work") == "on",
                    closes_at=parse_deadline(kit.text(form, "closes_at"), viewer_zone(request)),
                    published=kit.text(form, "published") == "on",
                    access=parse_access(kit.text(form, "access")),
                )
            )
        except (InvalidCall, UnknownArtifactType) as e:
            message = str(e) if isinstance(e, InvalidCall) else "Choose a kind of work."
            return await run(calls_page, request, user, space_id, message, 400)
        return RedirectResponse(f"/calls/{call.id}", status_code=303)

    @router.get("/c/{call_id}", response_class=HTMLResponse)
    async def public_call(request: Request, call_id: str) -> Response:
        preview = await run(calls.public_preview, CallId(call_id))
        if preview is None:
            raise NotFound
        return kit.render(
            request,
            "call_public.html",
            {"page_title": preview.title, "preview": preview, "call_id": call_id},
        )

    @router.post("/c/{call_id}")
    async def open_public_call(request: Request, call_id: str) -> Response:
        form = await kit.checked_form(request)
        if form is None:
            return kit.forbidden()
        user = current_user(request)
        item = await run(calls.open_public, user.id, CallId(call_id))
        return RedirectResponse(f"/calls/{item.target_id}", status_code=303)

    @router.get("/calls/{call_id}", response_class=HTMLResponse)
    async def call_detail(request: Request, call_id: str) -> Response:
        return await run(call_page, request, current_user(request), call_id)

    @router.post("/calls/{call_id}/edit")
    async def edit_call(request: Request, call_id: str) -> Response:
        form = await kit.checked_form(request)
        if form is None:
            return kit.forbidden()
        user = current_user(request)
        try:
            await run(
                lambda: calls.update_call(
                    user.id,
                    CallId(call_id),
                    title=kit.text(form, "title"),
                    description=kit.text(form, "description"),
                    closes_at=parse_deadline(kit.text(form, "closes_at"), viewer_zone(request)),
                    published=kit.text(form, "published") == "on",
                    access=parse_access(kit.text(form, "access"))
                    if kit.text(form, "access")
                    else None,
                )
            )
        except InvalidCall as e:
            message = str(e)
            return await run(lambda: call_page(request, user, call_id, error=message, status=400))
        return RedirectResponse(f"/calls/{call_id}", status_code=303)

    @router.post("/calls/{call_id}/delete")
    async def delete_call(request: Request, call_id: str) -> Response:
        form = await kit.checked_form(request)
        if form is None:
            return kit.forbidden()
        user = current_user(request)
        space_id = (await run(calls.call_view, user.id, CallId(call_id))).call.space_id
        try:
            await run(calls.delete_call, user.id, CallId(call_id))
        except CallHasSubmissions:
            message = "This call has submissions, so it cannot be deleted. Unpublish it instead."
            return await run(lambda: call_page(request, user, call_id, error=message, status=400))
        return RedirectResponse(f"/spaces/{space_id}/calls", status_code=303)

    # -- submissions ---------------------------------------------------------------------------

    @router.post("/calls/{call_id}/submissions")
    async def submit(request: Request, call_id: str) -> Response:
        if too_big(request):
            return too_big_response()
        form = await kit.checked_form(request)
        if form is None:
            return kit.forbidden()
        user = current_user(request)
        view = await run(calls.call_view, user.id, CallId(call_id))
        try:
            upload = await read_upload(form, view.artifact_type)
            group = kit.text(form, "group_id")
            submission = await run(
                lambda: calls.submit(
                    user.id,
                    CallId(call_id),
                    title=kit.text(form, "title"),
                    upload=upload,
                    group_id=GroupId(group) if group else None,
                )
            )
        except (InvalidCall, ArtifactError) as e:
            message = str(e)
            return await run(lambda: call_page(request, user, call_id, error=message, status=400))
        except AlreadySubmitted:
            message = "That has already been submitted. Open it and add a new revision."
            return await run(lambda: call_page(request, user, call_id, error=message, status=400))
        except CallClosed:
            message = "This call is not accepting work."
            return await run(lambda: call_page(request, user, call_id, error=message, status=403))
        return RedirectResponse(f"/submissions/{submission.id}", status_code=303)

    @router.get("/submissions/{submission_id}", response_class=HTMLResponse)
    async def submission_detail(request: Request, submission_id: str, rev: int | None = None):
        user = current_user(request)
        return await run(lambda: submission_page(request, user, submission_id, rev=rev))

    @router.post("/submissions/{submission_id}/revisions")
    async def add_revision(request: Request, submission_id: str) -> Response:
        if too_big(request):
            return too_big_response()
        form = await kit.checked_form(request)
        if form is None:
            return kit.forbidden()
        user = current_user(request)
        sid = SubmissionId(submission_id)
        view = await run(calls.submission_view, user.id, sid)
        try:
            upload = await read_upload(form, view.artifact_type)
            await run(calls.revise, user.id, sid, upload)
        except ArtifactError as e:
            message = str(e)
            return await run(
                lambda: submission_page(request, user, submission_id, error=message, status=400)
            )
        except CallClosed:
            message = "This call is not accepting work any more."
            return await run(
                lambda: submission_page(request, user, submission_id, error=message, status=403)
            )
        return RedirectResponse(f"/submissions/{submission_id}", status_code=303)

    @router.get("/submissions/{submission_id}/revisions/{number}/raw")
    async def raw_revision(request: Request, submission_id: str, number: int) -> Response:
        user = current_user(request)
        part = request.query_params.get("part")
        if part is not None:  # one part of the work (a file of code), as a piece of the page
            raw = f"/submissions/{submission_id}/revisions/{number}/raw"
            sid = SubmissionId(submission_id)
            piece = await run(calls.revision_part, user.id, sid, number, part[:1000], raw)
            return kit.part_response(piece)
        revision = await run(calls.revision, user.id, SubmissionId(submission_id), number)
        artifact = revision.artifact
        name = _safe_filename(artifact.filename or f"{artifact.type_key}-{number}")
        kept = calls.kept_file(artifact)
        if kept is not None:  # a video: sent in the byte ranges the player asks for
            download = "download" in request.query_params
            if download and not kept.download:  # the author's own choice does not bind them
                view = await run(calls.submission_view, user.id, SubmissionId(submission_id))
                if not view.can_share:
                    return HTMLResponse("The author keeps this file for watching here.", 403)
            return kit.file_response(kept, name, attachment=download)
        if calls.file_gone(artifact):
            return kit.gone()
        return Response(
            artifact.content,
            media_type=artifact.media_type,
            headers={
                "X-Content-Type-Options": "nosniff",
                "Content-Disposition": f'inline; filename="{name}"',
                "Cache-Control": "private, no-store",
            },
        )

    @router.post("/submissions/{submission_id}/keep")
    async def keep_longer(request: Request, submission_id: str) -> Response:
        """An organizer pays, from credit, to keep the work's video 30 more days (ADR 0039)."""
        form = await kit.checked_form(request)
        if form is None:
            return kit.forbidden()
        user = current_user(request)
        if keeping is None:
            raise NotFound
        sid = SubmissionId(submission_id)
        try:
            await run(keeping.pay, user.id, sid, kit.text(form, "until")[:10])
        except NotSelling:
            raise NotFound from None
        except NotEnoughCredit as short:
            message = (
                f"You have {euros(short.balance)} of credit and this costs "
                f"{euros(short.needed)}. Buy credit first; nothing was taken."
            )
            return await run(
                lambda: submission_page(request, user, submission_id, error=message, status=400)
            )
        except DayMoved:
            message = (
                "The day changed since this page was shown, so nothing was taken. Check the "
                "day below and press again if you still want more."
            )
            return await run(
                lambda: submission_page(request, user, submission_id, error=message, status=409)
            )
        except NothingToKeep:
            message = "This video is not due to leave peerview.it: there is nothing to pay for."
            return await run(
                lambda: submission_page(request, user, submission_id, error=message, status=400)
            )
        return RedirectResponse(f"/submissions/{submission_id}?kept=1#keep", status_code=303)

    # -- review by link ----------------------------------------------------------------------

    async def create_share(request: Request, target: ShareTarget, target_id: str, page) -> Response:
        form = await kit.checked_form(request)
        if form is None:
            return kit.forbidden()
        user = current_user(request)
        try:
            _, token = await run(calls.create_share, user.id, target, target_id)
        except ShareLimitReached:
            message = "You have reached the sharing limit of your plan."
            return await run(lambda: page(request, user, target_id, error=message, status=403))
        link = f"{kit.settings.origin}/s/{token}"
        return await run(lambda: page(request, user, target_id, new_link=link))

    @router.post("/calls/{call_id}/shares")
    async def share_call(request: Request, call_id: str) -> Response:
        return await create_share(request, ShareTarget.CALL, call_id, call_page)

    @router.post("/submissions/{submission_id}/shares")
    async def share_submission(request: Request, submission_id: str) -> Response:
        return await create_share(request, ShareTarget.SUBMISSION, submission_id, submission_page)

    async def revoke(request: Request, target: ShareTarget, target_id: str, link_id: str, back):
        form = await kit.checked_form(request)
        if form is None:
            return kit.forbidden()
        user = current_user(request)
        await run(calls.revoke_share, user.id, target, target_id, link_id)
        return RedirectResponse(back, status_code=303)

    @router.post("/calls/{call_id}/shares/{link_id}/revoke")
    async def revoke_call_share(request: Request, call_id: str, link_id: str) -> Response:
        return await revoke(request, ShareTarget.CALL, call_id, link_id, f"/calls/{call_id}")

    @router.post("/submissions/{submission_id}/shares/{link_id}/revoke")
    async def revoke_submission_share(
        request: Request, submission_id: str, link_id: str
    ) -> Response:
        return await revoke(
            request, ShareTarget.SUBMISSION, submission_id, link_id, f"/submissions/{submission_id}"
        )

    @router.get("/s/{token}", response_class=HTMLResponse)
    async def share_page(request: Request, token: str) -> Response:
        preview = await run(calls.preview_share, token)
        if preview is None:
            raise InvalidShare
        return kit.render(
            request,
            "share.html",
            {"page_title": preview.title, "preview": preview, "token": token},
        )

    @router.post("/s/{token}")
    async def open_share(request: Request, token: str) -> Response:
        form = await kit.checked_form(request)
        if form is None:
            return kit.forbidden()
        user = current_user(request)
        item = await run(calls.accept_share, user.id, token)
        prefix = "calls" if item.target is ShareTarget.CALL else "submissions"
        return RedirectResponse(f"/{prefix}/{item.target_id}", status_code=303)

    @router.get("/shared", response_class=HTMLResponse)
    async def shared_with_me(request: Request) -> Response:
        user = current_user(request)
        items = await run(calls.shared_with_me, user.id)
        return kit.render(request, "shared.html", {"page_title": "Shared with you", "items": items})

    return router
