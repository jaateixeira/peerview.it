"""Colleague reviews (ADR 0041) on SQL storage, plus what only the database can promise: one
review per pair of colleagues in a round."""

import pytest

from peerview.adapters.persistence.sql import SqlTenancyRepository, SqlUserRepository
from peerview.adapters.persistence.sql_calls import SqlCallRepository
from peerview.adapters.persistence.sql_reviews import SqlReviewRepository
from peerview.adapters.persistence.sql_rounds import SqlRoundRepository
from peerview.adapters.persistence.sql_rubrics import SqlRubricRepository
from peerview.application.ports import DuplicateTask
from peerview.domain.rounds import ReviewTask, TaskId
from tests.integration.test_tenancy_sql import engine as engine  # fixture
from tests.unit import test_colleague_reviews as base
from tests.unit.test_calls_service import SAM, SUE, TINA
from tests.unit.test_colleague_reviews import ColleagueWorld


@pytest.fixture
def w(engine) -> ColleagueWorld:
    return ColleagueWorld(
        users=SqlUserRepository(engine),
        repo=SqlTenancyRepository(engine),
        calls_repo=SqlCallRepository(engine),
        rounds_repo=SqlRoundRepository(engine),
        reviews_repo=SqlReviewRepository(engine),
        rubrics_repo=SqlRubricRepository(engine),
    )


for _name in dir(base):
    if _name.startswith("test_"):
        globals()[_name] = getattr(base, _name)


def test_the_same_colleague_review_cannot_be_stored_twice(w: ColleagueWorld):
    r = w.colleague_round(per_member=0)
    w.rr.allocate(TINA, r.id, seed=1)
    task = w.task_about(r.id, SAM, SUE)
    again = ReviewTask(
        TaskId("again"), task.org_id, task.space_id, task.round_id, task.reviewer,
        task.submission_id, task.revision_number, True, subject=SUE,
    )  # fmt: skip
    with pytest.raises(DuplicateTask):
        w.rr._repo.add_tasks([again])
    other = ReviewTask(
        TaskId("work"), task.org_id, task.space_id, task.round_id, task.reviewer,
        task.submission_id, task.revision_number, True,
    )  # fmt: skip
    w.rr._repo.add_tasks([other])  # the same reviewer and work, about the work itself: fine
    stored = w.rr._repo.get_task(TaskId("work"))
    assert stored is not None and stored.subject is None
