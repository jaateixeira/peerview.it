"""Organize a review (ADR 0034): one page that makes the review space and its call for
authors, then shows the link to send them."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool
from starlette.responses import Response

from peerview.adapters.web.calls_routes import parse_access, parse_deadline
from peerview.adapters.web.kit import VoteFields, WebKit
from peerview.adapters.web.local_time import viewer_zone
from peerview.adapters.web.tenancy_routes import current_user
from peerview.application.calls import CallsService
from peerview.application.organize import InvalidPlan, OrganizeService, ReviewPlan
from peerview.domain.calls import CallAccess, InvalidCall
from peerview.domain.identity import User
from peerview.domain.tenancy import PRESETS

PAGE = "/organize"

# Which words the pages use, said for someone who has not met the word "preset".
WORDS = {
    "general": "Any group: a team, a workshop, a reading circle",
    "education": "A class at a school or university (the pages use school words)",
}


@dataclass
class Draft(VoteFields):
    """What the person has typed so far; shown again when something needs fixing."""

    title: str = ""
    description: str = ""
    artifact_type: str = ""
    closes_at: str = ""
    access: str = CallAccess.PROTECTED.value
    preset: str = "general"


def build_organize_router(
    *, organize: OrganizeService, calls: CallsService, kit: WebKit
) -> APIRouter:
    router = APIRouter()
    run = run_in_threadpool

    def page(
        request: Request, user: User, draft: Draft, error: str | None = None, status: int = 200
    ) -> Response:
        return kit.render(
            request,
            "organize.html",
            {
                "page_title": "Organize a review",
                "draft": draft,
                "types": calls.artifact_types(),
                "words": [(key, WORDS.get(key, p.label)) for key, p in PRESETS.items()]
                if organize.needs_words(user.id)
                else [],
                "error": error,
            },
            status,
        )

    @router.get(PAGE, response_class=HTMLResponse)
    async def organize_page(request: Request) -> Response:
        if request.state.user is None:  # most people who come here from the home page are new
            return RedirectResponse("/signup?next=%2Forganize", status_code=303)
        return await run(page, request, current_user(request), Draft())

    @router.post(PAGE)
    async def organize_review(request: Request) -> Response:
        form = await kit.checked_form(request)
        if form is None:
            return kit.forbidden()
        user = current_user(request)
        draft = Draft(
            title=kit.text(form, "title"),
            description=kit.text(form, "description"),
            artifact_type=kit.text(form, "artifact_type"),
            closes_at=kit.text(form, "closes_at"),
            access=kit.text(form, "access") or CallAccess.PROTECTED.value,
            preset=kit.text(form, "preset") or "general",
            **asdict(kit.vote_fields(form)),
        )
        try:
            plan = ReviewPlan(
                title=draft.title,
                description=draft.description,
                artifact_type=draft.artifact_type,
                access=parse_access(draft.access),
                closes_at=parse_deadline(draft.closes_at, viewer_zone(request)),
                preset_key=draft.preset,
                vote=draft.scale,
            )
            done = await run(organize.organize, user.id, plan)
        except (InvalidPlan, InvalidCall) as problem:
            return await run(page, request, user, draft, str(problem), 400)

        origin = kit.settings.origin
        if done.access is CallAccess.PUBLIC:
            link = f"{origin}/c/{done.call_id}"
        else:
            link = f"{origin}/s/{done.token}" if done.token else None
        return kit.render(
            request,
            "organize_done.html",
            {"page_title": "Call for authors ready", "done": done, "link": link},
        )

    return router
