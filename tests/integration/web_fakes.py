"""Test doubles and helpers for the login web tests."""

from __future__ import annotations

import re
import secrets
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import count
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import RedirectResponse, Response
from fastapi.testclient import TestClient
from starlette.requests import Request

from peerview.adapters.auth.base import AuthFailed, ExternalProvider
from peerview.adapters.auth.passwords import Argon2Hasher
from peerview.adapters.entitlements import KEPT_FILES_PER_PERSON, UnlimitedEntitlements
from peerview.adapters.files import DiskFileStore
from peerview.adapters.persistence.memory import (
    InMemoryEmailTokenRepository,
    InMemoryTenancyRepository,
    InMemoryUserRepository,
)
from peerview.adapters.persistence.memory_ai_reviews import InMemoryAiReviewRepository
from peerview.adapters.persistence.memory_calls import InMemoryCallRepository
from peerview.adapters.persistence.memory_credits import InMemoryCreditRepository
from peerview.adapters.persistence.memory_files import (
    InMemoryFileLedger,
    InMemoryRemovalRepository,
)
from peerview.adapters.persistence.memory_prepared import InMemoryPreparedRequestRepository
from peerview.adapters.persistence.memory_reviews import InMemoryReviewRepository
from peerview.adapters.persistence.memory_rounds import InMemoryRoundRepository
from peerview.adapters.persistence.memory_rubrics import InMemoryRubricRepository
from peerview.adapters.settings import Settings
from peerview.adapters.web.app import build_app
from peerview.application.ai_reviews import AiReviewsService
from peerview.application.allocation import StrategyRegistry
from peerview.application.artifacts import ArtifactRegistry, PluginServices
from peerview.application.auth import AuthService
from peerview.application.calls import CallsService
from peerview.application.credits import CreditsService
from peerview.application.criteria import CriterionRegistry
from peerview.application.feedback import FeedbackService
from peerview.application.file_removal import FileRemovalService
from peerview.application.invitations import InvitationsService
from peerview.application.keeping import KeepingService
from peerview.application.organize import OrganizeService
from peerview.application.ports import MailError
from peerview.application.prepared_requests import PreparedRequestsService
from peerview.application.quick_review import QuickReviewService
from peerview.application.reviews import ReviewsService
from peerview.application.rounds import RoundsService
from peerview.application.rubrics import RubricsService
from peerview.application.tenancy import TenancyService
from peerview.application.verification import VerificationService
from peerview.application.work_files import WorkFiles
from peerview.domain.credits import CreditPack
from peerview.domain.identity import Email, ExternalClaims, Provider, UserId
from peerview.domain.policy import DEFAULT_POLICY, VerificationPolicy
from peerview.domain.removal import KeepPrice, RemovalRule
from peerview.plugins.allocation import (
    AcrossGroupsStrategy,
    ManualStrategy,
    RandomStrategy,
    RoundRobinStrategy,
)
from peerview.plugins.code import CodeArtifact
from peerview.plugins.criteria import (
    LevelsCriterion,
    NumericCriterion,
    TextCriterion,
    VoteCriterion,
    YesNoCriterion,
)
from peerview.plugins.pdf import PdfArtifact
from peerview.plugins.text import TextArtifact
from peerview.plugins.video import VideoArtifact
from peerview.plugins.webpage import WebPageArtifact
from tests.unit.test_ai_models import CHEAP, LOCAL
from tests.unit.test_ai_reviews_service import (
    HOUSE,
    PRICING,
    SONNET,
    TINY,
    FakeCatalog,
    FakeWriter,
    Jobs,
)
from tests.unit.test_webpage_plugin import ESSAY, FakePageChecker

PADDLE_SECRET = "pdl_ntfset_test_secret"
SELLER = {
    "seller_legal_name": "Sam Seller",
    "seller_address": "Testikatu 1, 40100 Jyväskylä, Finland",
    "seller_email": "hello@example.org",
    "seller_phone": "+358 40 123 4567",
    "seller_processors": ("Mail Co SAS, France: sends our emails",),
}


class FakeProvider:
    """Behaves like an OIDC provider: round trip through the flow session, then claims."""

    def __init__(self, provider: Provider = Provider.GOOGLE) -> None:
        self.provider = provider
        self.claims = ExternalClaims(provider, "sub-1", Email("ann@x.fi"), True, "Ann")

    async def begin(self, request: Request, redirect_uri: str) -> Response:
        state = secrets.token_urlsafe(8)
        request.session["fake_state"] = state
        return RedirectResponse(f"{redirect_uri}?state={state}", status_code=303)

    async def complete(self, request: Request) -> ExternalClaims:
        expected = request.session.pop("fake_state", None)
        if expected is None or request.query_params.get("state") != expected:
            raise AuthFailed("state mismatch")
        return self.claims


class Outbox:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []
        self.failing = False  # a test sets this to make the mail server "go down"

    def send(self, to: str, subject: str, body: str) -> None:
        if self.failing:
            raise MailError("smtp is down")
        self.sent.append((to, subject, body))

    def last_link(self) -> str:
        match = re.search(r"https?://\S+/verify\?token=\S+", self.sent[-1][2])
        assert match
        return match.group(0)


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 11, 12, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


class Allowance(UnlimitedEntitlements):
    """Entitlements whose room for kept files (videos, ADR 0037) a test can make smaller."""

    def __init__(self) -> None:
        self.files = KEPT_FILES_PER_PERSON

    def file_allowance(self, user_id: UserId) -> int:
        return self.files


@dataclass
class Harness:
    client: TestClient
    auth: AuthService
    outbox: Outbox
    clock: Clock
    app: FastAPI
    base_url: str
    pages: FakePageChecker
    prepared_repo: InMemoryPreparedRequestRepository
    ai_writer: FakeWriter
    ai_jobs: Jobs
    ai_repo: InMemoryAiReviewRepository
    credits: CreditsService
    feedback: FeedbackService
    entitlements: Allowance
    files_dir: Path  # where videos are kept: a folder of this harness alone
    # The job that removes videos (ADR 0038), on this harness's stores, with a given rule
    removal: Callable[[RemovalRule], FileRemovalService]

    def new_client(self) -> TestClient:
        """Another browser: same app, its own cookies."""
        return TestClient(self.app, base_url=self.base_url, follow_redirects=False)


def make_harness(
    providers: Mapping[Provider, ExternalProvider] | None = None,
    *,
    base_url: str = "http://testserver",
    policy: VerificationPolicy = DEFAULT_POLICY,
    aliases: tuple[str, ...] = (),
    with_ai: bool = True,
    removal_rule: RemovalRule | None = None,
    keep_price: KeepPrice | None = None,
) -> Harness:
    ids = count(1)
    prepared_repo = InMemoryPreparedRequestRepository()
    pages = FakePageChecker({ESSAY.address: ESSAY}, texts={ESSAY.address: "On testing and trust."})
    web = WebPageArtifact()
    web.connect(PluginServices(pages=pages, reader=pages))
    users = InMemoryUserRepository()
    auth = AuthService(
        users,
        Argon2Hasher(time_cost=1, memory_cost=8, parallelism=1),
        lambda: f"u{next(ids)}",
    )
    outbox, clock = Outbox(), Clock()
    verification = VerificationService(
        users, InMemoryEmailTokenRepository(), outbox, base_url, clock
    )
    tenancy_repo = InMemoryTenancyRepository()
    tenancy = TenancyService(tenancy_repo, users, lambda: f"t{next(ids)}", clock, policy=policy)
    call_repo = InMemoryCallRepository()
    kinds = ArtifactRegistry([TextArtifact(), PdfArtifact(), web, CodeArtifact(), VideoArtifact()])
    entitlements = Allowance()
    files_dir = Path(tempfile.mkdtemp(prefix="peerview-test-files-"))
    file_store = DiskFileStore(files_dir, InMemoryFileLedger(), lambda: f"k{next(ids)}", clock)
    calls = CallsService(
        call_repo,
        tenancy,
        tenancy_repo,
        users,
        kinds,
        entitlements,
        lambda: f"c{next(ids)}",
        clock,
        policy=policy,
        files=WorkFiles(kinds, entitlements, file_store),
    )
    rubric_repo = InMemoryRubricRepository()
    criteria = CriterionRegistry(
        [NumericCriterion(), LevelsCriterion(), YesNoCriterion(), TextCriterion(), VoteCriterion()]
    )
    artifacts = kinds
    round_repo, review_repo = InMemoryRoundRepository(), InMemoryReviewRepository()
    rubrics = RubricsService(
        rubric_repo,
        call_repo,
        tenancy,
        criteria,
        lambda: f"r{next(ids)}",
        rounds_repo=round_repo,
    )
    rounds = RoundsService(
        round_repo,
        review_repo,
        call_repo,
        tenancy,
        tenancy_repo,
        users,
        StrategyRegistry(
            [RandomStrategy(), RoundRobinStrategy(), AcrossGroupsStrategy(), ManualStrategy()]
        ),
        lambda: f"q{next(ids)}",
        clock,
        rubrics=rubrics,
    )
    invitations = InvitationsService(
        round_repo,
        call_repo,
        tenancy,
        tenancy_repo,
        users,
        UnlimitedEntitlements(),
        lambda: f"i{next(ids)}",
        clock,
        mailer=outbox,
        base_url=base_url,
        policy=policy,
    )
    reviews = ReviewsService(
        review_repo,
        round_repo,
        call_repo,
        rubric_repo,
        tenancy,
        tenancy_repo,
        users,
        criteria,
        artifacts,
        lambda: f"v{next(ids)}",
        clock,
    )
    feedback = FeedbackService(
        round_repo, review_repo, call_repo, rubric_repo, tenancy, tenancy_repo, users, criteria,
        outbox, base_url, clock, artifacts=artifacts,
    )  # fmt: skip
    reviews.when_handed_in(feedback.handed_in)
    quick = QuickReviewService(
        tenancy, calls, rounds, invitations, artifacts, users, clock, rubrics
    )
    ai_repo, ai_writer, ai_jobs = InMemoryAiReviewRepository(), FakeWriter(), Jobs()
    credits = CreditsService(
        InMemoryCreditRepository(), users, [CreditPack("pri_5", 5), CreditPack("pri_10", 10)],
        ids=lambda: f"cr{next(ids)}", now=clock,
    )  # fmt: skip
    ai = AiReviewsService(
        ai_repo, FakeCatalog([LOCAL, SONNET, CHEAP, TINY]), ai_writer, ai_jobs, calls, artifacts,
        users, UnlimitedEntitlements(), outbox, base_url=base_url, ids=lambda: f"a{next(ids)}",
        now=clock, pricing=PRICING, credits=credits, house_keys={"anthropic": HOUSE},
    )  # fmt: skip
    ai_jobs.service = ai
    settings = Settings(
        secret_key="test-secret", base_url=base_url, verification_policy=policy, aliases=aliases,
        paddle_client_token="test_client_token", paddle_webhook_secret=PADDLE_SECRET,
        paddle_packs=(("pri_5", 5), ("pri_10", 10)),
        removal_rule=removal_rule or RemovalRule(),
        keep_price=keep_price or KeepPrice(), **SELLER,  # type: ignore[arg-type]
    )  # fmt: skip
    removal_records = InMemoryRemovalRepository()

    def removal(rule: RemovalRule) -> FileRemovalService:
        return FileRemovalService(
            call_repo, round_repo, review_repo, tenancy_repo, users, kinds, file_store,
            removal_records, outbox, base_url, clock, rule, keep_price=settings.keep_price,
        )  # fmt: skip

    keeping = KeepingService(
        removal(settings.removal_rule), calls, credits, settings.keep_price, clock
    )

    app = build_app(
        settings, auth, verification, tenancy, calls, rubrics, rounds, reviews, invitations, quick,
        dict(providers or {}), pages=pages,
        prepared=PreparedRequestsService(
            prepared_repo, lambda: secrets.token_urlsafe(32), clock
        ),
        organize=OrganizeService(tenancy, calls, users, clock, rubrics),
        ai=ai if with_ai else None,
        credits=credits,
        feedback=feedback,
        keeping=keeping,
    )  # fmt: skip
    client = TestClient(app, base_url=base_url, follow_redirects=False)
    return Harness(
        client, auth, outbox, clock, app, base_url, pages, prepared_repo, ai_writer, ai_jobs,
        ai_repo, credits, feedback, entitlements, files_dir, removal,
    )  # fmt: skip


def make_client(
    providers: Mapping[Provider, ExternalProvider] | None = None,
    *,
    base_url: str = "http://testserver",
) -> tuple[TestClient, AuthService]:
    harness = make_harness(providers, base_url=base_url)
    return harness.client, harness.auth


def csrf_token(client: TestClient, path: str) -> str:
    html = client.get(path).text
    match = re.search(r'name="csrf" value="([^"]+)"', html)
    assert match, f"no csrf field on {path}"
    return match.group(1)
