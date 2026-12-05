"""Members reviewing other groups' work alone (ADR 0040), on SQL storage."""

import pytest

from peerview.adapters.persistence.sql import SqlTenancyRepository, SqlUserRepository
from peerview.adapters.persistence.sql_calls import SqlCallRepository
from peerview.adapters.persistence.sql_reviews import SqlReviewRepository
from peerview.adapters.persistence.sql_rounds import SqlRoundRepository
from tests.integration.test_tenancy_sql import engine as engine  # fixture
from tests.unit import test_members_review_groups as base
from tests.unit.test_members_review_groups import GroupsWorld


@pytest.fixture
def w(engine) -> GroupsWorld:
    return GroupsWorld(
        users=SqlUserRepository(engine),
        repo=SqlTenancyRepository(engine),
        calls_repo=SqlCallRepository(engine),
        rounds_repo=SqlRoundRepository(engine),
        reviews_repo=SqlReviewRepository(engine),
    )


for _name in dir(base):
    if _name.startswith("test_"):
        globals()[_name] = getattr(base, _name)
