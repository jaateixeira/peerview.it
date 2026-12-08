"""The job that removes kept files (videos) when their review is over (ADR 0038).

Run once a day, outside the web service. For every work that still names a kept file it
works out the day the rule lets the file go. Within the days of notice it emails the
work's authors, once; on the promised day it removes the file and leaves the work, its
reviews and its comments. It removes only what a work names.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime

from loguru import logger

from peerview.application.artifacts import ArtifactRegistry, KeepsFile, KeptFile
from peerview.application.ports import (
    CallRepository,
    FileStore,
    Mailer,
    MailError,
    RemovalRepository,
    ReviewRepository,
    RoundRepository,
    TenancyRepository,
    UserRepository,
)
from peerview.application.tenancy import NotFound
from peerview.domain.calls import Revision, Submission, SubmissionId
from peerview.domain.credits import euros
from peerview.domain.identity import UserId
from peerview.domain.invitations import Invitation
from peerview.domain.party import Party, UserParty
from peerview.domain.removal import (
    KEEP_DAYS,
    KeepPrice,
    RemovalRecord,
    RemovalRule,
    RoundStanding,
    review_over_at,
)
from peerview.domain.reviews import Review
from peerview.domain.rounds import ReviewTask, RoundId
from peerview.domain.tenancy import GroupId

# What a run has read about each round, so a call with many works is read once
_Memo = dict[RoundId, tuple[list[ReviewTask], list[Review], list[Invitation]]]


def day(moment: datetime) -> str:
    """A day as people read it in an email: 8 December 2026."""
    return f"{moment.day} {moment:%B %Y}"


@dataclass
class RemovalReport:
    """What one run did, or with `dry_run` would do."""

    told: list[SubmissionId] = field(default_factory=list[SubmissionId])
    removed: list[SubmissionId] = field(default_factory=list[SubmissionId])
    freed: int = 0  # bytes that left the disk
    kept: int = 0  # works that still have their files after this run
    # due, but no author has a confirmed address: nothing goes while nobody can be told
    untold: list[SubmissionId] = field(default_factory=list[SubmissionId])
    problems: list[str] = field(default_factory=list[str])


@dataclass(frozen=True)
class WorkStanding:
    """Where one work's kept files stand (ADR 0039): how much they weigh and when they go."""

    submission: Submission
    size: int  # bytes of the files the work still has; a file two revisions share counts once
    revisions: tuple[int, ...]  # the revisions that still have their file
    due: datetime | None  # the day the rule lets them go; None while they stay
    promised: datetime | None  # the day an email to the authors promised, if one was sent

    @property
    def stays_until(self) -> datetime | None:
        return self.promised or self.due


@dataclass(frozen=True)
class _Kept:
    """A revision that names a kept file."""

    revision: Revision
    file: KeptFile
    kind: KeepsFile


@dataclass(frozen=True)
class _Due:
    on: datetime
    why: str  # the reason, as the email gives it


class FileRemovalService:
    def __init__(
        self,
        calls: CallRepository,
        rounds: RoundRepository,
        reviews: ReviewRepository,
        tenancy_repo: TenancyRepository,
        users: UserRepository,
        artifacts: ArtifactRegistry,
        files: FileStore | None,
        records: RemovalRepository,
        mailer: Mailer,
        base_url: str,
        now: Callable[[], datetime],
        rule: RemovalRule,
        keep_price: KeepPrice | None = None,
    ) -> None:
        self._calls = calls
        self._rounds = rounds
        self._reviews = reviews
        self._tenancy_repo = tenancy_repo
        self._users = users
        self._artifacts = artifacts
        self._files = files
        self._records = records
        self._mailer = mailer
        self._base_url = base_url
        self._now = now
        self._rule = rule
        # What an organizer pays to keep a work longer, if this site sells it (ADR 0039)
        self._keep_price = keep_price if keep_price and keep_price.selling else None

    # -- asked by the site's operator ---------------------------------------------------------

    def keep(self, submission_id: SubmissionId, until: datetime) -> RemovalRecord:
        """Do not remove this work's files before `until`, whatever the rule says. A notice
        already sent is withdrawn: a fresh email goes out before the new day."""
        submission = self._calls.get_submission(submission_id)
        if submission is None:
            raise NotFound
        old = self._records.get(submission_id) or RemovalRecord(submission_id, submission.org_id)
        record = replace(old, keep_until=until, notified_at=None, remove_on=None)
        self._records.save(record)
        return record

    def standing(self, submission_id: SubmissionId) -> WorkStanding | None:
        """Where this work's kept files stand; None if it has none on this site."""
        if self._files is None:
            return None
        submission = self._calls.get_submission(submission_id)
        kept = self._works(submission_id).get(submission_id)
        if submission is None or not kept:
            return None
        record = self._records.get(submission_id)
        due = self._due(submission, kept, record, self._now(), {})
        told = record is not None and record.notified_at is not None
        promised = record.remove_on if record and told else None
        if due is None or (promised is not None and due.on > promised):
            promised = None  # the job will withdraw that notice on its next run
        return WorkStanding(
            submission,
            sum({k.file.key: k.file.size for k in kept}.values()),
            tuple(k.revision.number for k in kept),
            due.on if due else None,
            promised,
        )

    # -- the daily run ------------------------------------------------------------------------

    def run(self, *, dry_run: bool = False) -> RemovalReport:
        report = RemovalReport()
        if self._files is None:
            return report  # this site keeps no files
        now = self._now()
        works = self._works()
        memo: _Memo = {}
        going: dict[SubmissionId, list[_Kept]] = {}
        for submission_id, kept in works.items():
            submission = self._calls.get_submission(submission_id)
            if submission is None:
                continue
            record = self._records.get(submission_id)
            due = self._due(submission, kept, record, now, memo)
            told = record is not None and record.notified_at is not None
            if due is None or (told and record and record.remove_on and due.on > record.remove_on):
                # It stays after all (a new round, or asked to be kept): withdraw the notice
                if told and record and not dry_run:
                    self._records.save(replace(record, notified_at=None, remove_on=None))
                told = False
            if due is None:
                continue
            if not told:
                if now >= self._rule.notice_from(due.on):
                    self._tell(submission, kept, due, now, report, dry_run=dry_run)
            elif record and record.remove_on and now >= record.remove_on:
                going[submission_id] = kept
        # A file two works share stays while one of them stays
        staying = [k for other, ks in works.items() if other not in going for k in ks]
        counted: set[str] = set()
        for submission_id, kept in going.items():
            self._remove(submission_id, kept, staying, counted, now, report, dry_run=dry_run)
        report.kept = len(works) - len(report.removed)
        return report

    # -- helpers ------------------------------------------------------------------------------

    def _works(self, only: SubmissionId | None = None) -> dict[SubmissionId, list[_Kept]]:
        """Every work that still names a kept file, with those revisions; or only one work."""
        kinds: Mapping[str, KeepsFile] = {
            kind.key: kind for kind in self._artifacts.all() if isinstance(kind, KeepsFile)
        }
        works: dict[SubmissionId, list[_Kept]] = defaultdict(list)
        for revision in self._calls.revisions_of_kinds(list(kinds), only):
            kind = kinds[revision.artifact.type_key]
            file = kind.file_of(revision.artifact)
            if file is not None:
                works[revision.submission_id].append(_Kept(revision, file, kind))
        return dict(works)

    def _due(
        self,
        submission: Submission,
        kept: list[_Kept],
        record: RemovalRecord | None,
        now: datetime,
        memo: _Memo,
    ) -> _Due | None:
        standings = self._standings(submission, now, memo)
        over_at = review_over_at(standings, now)
        handed_in_at = max(k.revision.created_at for k in kept)
        keep_until = record.keep_until if record else None
        on = self._rule.due(
            handed_in_at=handed_in_at,
            reviewed=bool(standings),
            over_at=over_at,
            keep_until=keep_until,
        )
        if on is None:
            return None
        if keep_until is not None and on == keep_until:
            why = f"it was kept until {day(keep_until)}, as asked"
        elif over_at is not None:
            why = f"its review is over (since {day(over_at)})"
        else:
            why = f"it was handed in on {day(handed_in_at)} and has not been sent to review"
        return _Due(on, why)

    def _standings(
        self,
        submission: Submission,
        now: datetime,
        memo: _Memo,
    ) -> list[RoundStanding]:
        """The rounds that review this work, as the rule sees them."""
        found: list[RoundStanding] = []
        for round_ in self._rounds.rounds_of_call(submission.call_id):
            if round_.id not in memo:
                memo[round_.id] = (
                    self._rounds.tasks_of_round(round_.id),
                    self._reviews.reviews_in_round(round_.id),
                    self._rounds.invitations_of_round(round_.id),
                )
            tasks, reviews, invitations = memo[round_.id]
            # reviews of colleagues are about people, not the video (ADR 0041)
            mine = {t.id for t in tasks if t.submission_id == submission.id and t.about_work}
            # A reviewer invited to this work who has not opened the link yet has no task
            invited = any(not i.revoked and submission.id in i.submission_ids for i in invitations)
            if not mine and not invited:
                continue
            handed_in = sum(1 for rv in reviews if rv.task_id in mine and rv.submitted)
            recorded = self._rounds.releases_of_round(round_.id).get(submission.id)
            released = recorded is not None or round_.feedback_released(
                now, handed_in=handed_in, expected=len(mine)
            )
            found.append(RoundStanding(round_.closes_at, round_.released_at, handed_in, released))
        return found

    def _tell(
        self,
        submission: Submission,
        kept: list[_Kept],
        due: _Due,
        now: datetime,
        report: RemovalReport,
        *,
        dry_run: bool,
    ) -> None:
        """Email the work's authors, once, and note the day the email promises."""
        remove_on = self._rule.remove_on(due.on, notified_at=now)
        people = [
            user
            for user in self._users.get_many(self._author_people(submission.author)).values()
            if user.email is not None and user.email_verified  # never an unconfirmed address
        ]
        if not people:
            report.untold.append(submission.id)  # it stays until someone can be told
            return
        if dry_run:
            report.told.append(submission.id)
            return
        old = self._records.get(submission.id) or RemovalRecord(submission.id, submission.org_id)
        notice = replace(old, notified_at=now, remove_on=remove_on)
        if not self._records.claim_notice(notice):
            return  # another run of the job is telling them
        sent = 0
        for user in people:
            assert user.email is not None
            try:
                self._mailer.send(
                    user.email.value,
                    f'Your video "{submission.title}" leaves peerview.it on {day(remove_on)}',
                    self._email(user.display_name, submission, kept, remove_on, due.why),
                )
                sent += 1
            except MailError:
                logger.exception("Could not tell an author that a video is about to be removed")
        if not sent:
            # Nobody was told: the notice does not count, and the next run tries again
            self._records.save(replace(notice, notified_at=None, remove_on=None))
            report.problems.append(
                f'No email could be sent about "{submission.title}" ({submission.id}); '
                "nothing is removed until one is."
            )
            return
        report.told.append(submission.id)

    def _email(
        self,
        name: str,
        submission: Submission,
        kept: list[_Kept],
        remove_on: datetime,
        why: str,
    ) -> str:
        work = f"{self._base_url}/submissions/{submission.id}"
        links = "\n".join(f"{work}/revisions/{k.revision.number}/raw?download=1" for k in kept)
        days = self._rule.notice_days
        return (
            f"Hello {name},\n\n"
            f'Your video "{submission.title}" stays on peerview.it until {day(remove_on)} '
            f"(UTC). On that day the video file is removed from our server, because {why}. "
            "The reviews and the comments stay on the work's page:\n"
            f"{work}\n\n"
            f"If you want to keep the video, download it before then. You have at least "
            f"{days} day{'' if days == 1 else 's'}:\n"
            f"{links}\n\n"
            f"{self._longer(kept)}\n\n"
            "You received this because you are an author of this work on peerview.it.\n"
        )

    def _longer(self, kept: list[_Kept]) -> str:
        """How the video can stay longer: by paying, where this site sells that (ADR 0039),
        or by asking. Only an organizer can; an author is never asked to pay."""
        if self._keep_price is None:
            return (
                "Should it stay on peerview.it longer? Then an organizer of the review space "
                f"can ask us, before that day:\n{self._base_url}/contact"
            )
        size = sum({k.file.key: k.file.size for k in kept}.values())
        return (
            "Should it stay on peerview.it longer? Then an organizer of the review space can "
            f"keep it for {KEEP_DAYS} more days, for {euros(self._keep_price.cents(size))} "
            "from their credit, on the work's page (the first link above), before that day."
        )

    def _remove(
        self,
        submission_id: SubmissionId,
        kept: list[_Kept],
        staying: list[_Kept],
        counted: set[str],
        now: datetime,
        report: RemovalReport,
        *,
        dry_run: bool,
    ) -> None:
        """Remove a work's files: first the work stops naming them, then each file is let
        go by whoever handed it in, unless another of their works still names it. `counted`:
        the files a dry run has already counted as leaving the disk."""
        assert self._files is not None
        still_named = {(k.revision.created_by, k.file.key) for k in staying}
        letting_go: dict[tuple[UserId, str], int] = {}
        for k in kept:
            pair = (k.revision.created_by, k.file.key)
            if pair not in still_named:
                letting_go[pair] = k.file.size
        if dry_run:
            on_disk_after = {key for _, key in still_named}
            for (_, key), size in letting_go.items():
                if key not in on_disk_after and key not in counted:
                    counted.add(key)
                    report.freed += size
            report.removed.append(submission_id)
            return
        for k in kept:
            gone = k.kind.without_file(k.revision.artifact, now.date())
            self._calls.forget_file(submission_id, k.revision.number, gone)
        for owner, key in letting_go:
            report.freed += self._files.release(owner, key)
        record = self._records.get(submission_id)
        if record is not None:
            self._records.save(replace(record, notified_at=None, remove_on=None, removed_at=now))
        report.removed.append(submission_id)
        logger.info("Removed the kept files of {} ({} revisions)", submission_id, len(kept))

    def _author_people(self, author: Party) -> list[UserId]:
        if isinstance(author, UserParty):
            return [UserId(author.user_id)]
        group = self._tenancy_repo.get_group(GroupId(author.group_id))
        return sorted(group.members) if group else []
