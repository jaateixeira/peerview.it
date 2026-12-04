"""The review workspace: the artifact beside the rubric form, autosave, pinned comments."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import FormData
from starlette.responses import Response

from peerview.adapters.web.kit import WebKit
from peerview.adapters.web.tenancy_routes import current_user
from peerview.application.reviews import AnswerErrors, ReviewsService, Workspace
from peerview.application.work_files import ServedFile
from peerview.domain.calls import Artifact
from peerview.domain.identity import User
from peerview.domain.reviews import AnnotationId, EditConflict, InvalidReview
from peerview.domain.rounds import TaskId

FIELD_PREFIX = "criterion-"


def answers_of(form: FormData) -> dict[str, str]:
    """The rubric answers in a submitted form: fields named `criterion-<id>`."""
    found: dict[str, str] = {}
    for key, value in form.multi_items():
        if key.startswith(FIELD_PREFIX) and isinstance(value, str):
            found[key[len(FIELD_PREFIX) :]] = value
    return found


def version_of(form: FormData) -> int:
    try:
        return int(str(form.get("version", "0")))
    except ValueError:
        return -1  # never matches a stored version, so it is reported as a conflict


def build_reviews_router(
    *,
    reviews: ReviewsService,
    kit: WebKit,
    kept_file: Callable[[Artifact], ServedFile | None] = lambda artifact: None,
    file_gone: Callable[[Artifact], bool] = lambda artifact: False,
) -> APIRouter:
    router = APIRouter()
    run = run_in_threadpool

    def reviewed(ws: Workspace) -> bool:
        """Done enough to invite a guest to join (ADR 0020): the review is submitted, or,
        when there is no rubric to submit, the guest has commented on the work."""
        if ws.questions:
            return ws.review is not None and ws.review.submitted
        return bool(ws.annotations)

    def page(
        request: Request,
        user: User,
        task_id: str,
        *,
        draft: Mapping[str, str] | None = None,
        errors: Mapping[str, str] | None = None,
        error: str | None = None,
        notice: str | None = None,
        status: int = 200,
    ) -> Response:
        part = request.query_params.get("part", "")[:1000]
        ws = reviews.workspace(user.id, TaskId(task_id), draft=draft, errors=errors, part=part)
        return kit.render(
            request,
            "workspace.html",
            {
                "page_title": f"Review: {ws.submission.title}",
                "ws": ws,
                "error": error,
                "notice": notice,
                "invite_to_join": user.is_guest and reviewed(ws),
            },
            status,
        )

    @router.get("/tasks/{task_id}", response_class=HTMLResponse)
    async def workspace(request: Request, task_id: str) -> Response:
        notice = "Saved." if request.query_params.get("saved") else None
        if request.query_params.get("submitted"):
            notice = "Review submitted. You can still change it until the round closes."
        return await run(page, request, current_user(request), task_id, notice=notice)

    @router.get("/tasks/{task_id}/raw")
    async def raw(request: Request, task_id: str) -> Response:
        user = current_user(request)
        part = request.query_params.get("part")
        if part is not None:  # one part of the work (a file of code), as a piece of the page
            piece = await run(reviews.raw_part, user.id, TaskId(task_id), part[:1000])
            return kit.part_response(piece)
        revision = await run(reviews.raw, user.id, TaskId(task_id))
        artifact = revision.artifact
        kept = kept_file(artifact)
        if kept is not None:  # a video: sent in the byte ranges the player asks for
            download = "download" in request.query_params
            if download and not kept.download:
                return HTMLResponse("The author keeps this file for watching here.", 403)
            # never the author's file name: the reviewer may not know who wrote the work
            return kit.file_response(kept, kit.work_name(artifact.media_type), attachment=download)
        if file_gone(artifact):
            return kit.gone()
        return Response(
            artifact.content,
            media_type=artifact.media_type,
            headers={
                "X-Content-Type-Options": "nosniff",
                # never the author's file name: the reviewer may not know who wrote the work
                "Content-Disposition": f'inline; filename="{kit.work_name(artifact.media_type)}"',
                "Cache-Control": "private, no-store",
            },
        )

    @router.post("/tasks/{task_id}")
    async def save(request: Request, task_id: str) -> Response:
        form = await kit.checked_form(request)
        if form is None:
            return kit.forbidden()
        user = current_user(request)
        answers = answers_of(form)
        submit = kit.text(form, "intent") == "submit"
        try:
            await run(
                reviews.save, user.id, TaskId(task_id), answers, version_of(form), submit=submit
            )
        except AnswerErrors as e:
            return await run(
                page, request, user, task_id, draft=answers, errors=e.problems, status=400,
                error="Some answers need fixing.",
            )  # fmt: skip
        except InvalidReview as e:
            return await run(page, request, user, task_id, draft=answers, error=str(e), status=400)
        except EditConflict:
            message = (
                "Someone else saved this review while you were editing. Your answers are shown "
                "below; check them and save again to replace theirs."
            )
            return await run(page, request, user, task_id, draft=answers, error=message, status=409)
        suffix = "submitted=1" if submit else "saved=1"
        return RedirectResponse(f"/tasks/{task_id}?{suffix}", status_code=303)

    @router.post("/tasks/{task_id}/autosave", response_class=HTMLResponse)
    async def autosave(request: Request, task_id: str) -> Response:
        """Called by the page as the reviewer types. Always answers 200 with a small status
        fragment (and the new version number), so the page can show what happened."""
        form = await kit.checked_form(request)
        if form is None:
            return kit.forbidden()
        user = current_user(request)
        try:
            review = await run(
                reviews.save, user.id, TaskId(task_id), answers_of(form), version_of(form)
            )
        except AnswerErrors as e:
            return _status(request, "Not saved yet: " + " ".join(e.problems.values()), None, True)
        except InvalidReview as e:
            return _status(request, f"Not saved yet: {e}", None, True)
        except EditConflict:
            return _status(
                request,
                "Not saved: someone changed this review. Reload the page to see their changes.",
                None,
                True,
            )
        return _status(request, "Saved", review.version, False)

    def _status(request: Request, message: str, version: int | None, problem: bool) -> Response:
        return kit.render(
            request,
            "_autosave_status.html",
            {"message": message, "version": version, "problem": problem},
        )

    @router.post("/tasks/{task_id}/annotations")
    async def add_annotation(request: Request, task_id: str) -> Response:
        form = await kit.checked_form(request)
        if form is None:
            return kit.forbidden()
        user = current_user(request)
        # Where the comment is pinned: whatever the work's type sends (a quote and its place in
        # a text, an area of a PDF page); the type's plugin checks it and keeps what it needs.
        selector = {
            k: v[:1000]
            for k, v in list(form.items())[:20]
            if k not in ("csrf", "body") and isinstance(v, str)
        }
        try:
            made = await run(
                reviews.add_annotation, user.id, TaskId(task_id), selector, kit.text(form, "body")
            )
        except InvalidReview as e:
            return await run(page, request, user, task_id, error=str(e), status=400)
        # Back to where the comment is, when the work has parts (a line of a file of code)
        back = await run(reviews.place_href, user.id, TaskId(task_id), made.selector)
        return RedirectResponse(f"/tasks/{task_id}{back or '#comments'}", status_code=303)

    @router.post("/tasks/{task_id}/annotations/{annotation_id}/delete")
    async def delete_annotation(request: Request, task_id: str, annotation_id: str) -> Response:
        form = await kit.checked_form(request)
        if form is None:
            return kit.forbidden()
        user = current_user(request)
        await run(reviews.delete_annotation, user.id, TaskId(task_id), AnnotationId(annotation_id))
        return RedirectResponse(f"/tasks/{task_id}#comments", status_code=303)

    return router
