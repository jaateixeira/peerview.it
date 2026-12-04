"""Entitlements. Until the hosted plans exist (M8) nothing is limited, except the free AI
reviews, which run on one small server (ADR 0025), and the files a person keeps on the
server's disk (videos, ADR 0037)."""

from __future__ import annotations

from peerview.domain.identity import UserId

FREE_AI_REVIEWS_PER_DAY = 10
KEPT_FILES_PER_PERSON = 500_000_000  # bytes, during the pilot


class UnlimitedEntitlements:
    def file_allowance(self, user_id: UserId) -> int:
        return KEPT_FILES_PER_PERSON

    def may_create_share(self, user_id: UserId, shares_so_far: int) -> bool:
        return True

    def may_request_free_ai_review(self, user_id: UserId, free_today: int) -> bool:
        return free_today < FREE_AI_REVIEWS_PER_DAY
