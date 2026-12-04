"""The daily job that removes videos when their review is over (ADR 0038).

Run it once a day, as the service's user, with the site's configuration:

    python -m peerview.remove_files              tell authors, then remove what is due
    python -m peerview.remove_files --dry-run    say what it would do; change nothing
    python -m peerview.remove_files --keep WORK --until 2027-03-01
                                                 keep one work's video until that day

WORK is the work's address on the site, or the last part of it. The rule is in the
configuration file, section [storage]. It exits with 1 when something needs a person.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from datetime import UTC, date, datetime, time

from peerview.adapters.settings import ConfigError, Settings, load_settings
from peerview.application.file_removal import FileRemovalService, RemovalReport
from peerview.application.tenancy import NotFound
from peerview.domain.calls import SubmissionId


def megabytes(count: int) -> str:
    return f"{count / 1_000_000:.1f} MB"


def work_id(text: str) -> SubmissionId:
    """`https://peerview.it/submissions/abc123/feedback` or `abc123`: the work's id."""
    parts = [part for part in text.strip().split("?")[0].split("/") if part]
    if "submissions" in parts[:-1]:
        return SubmissionId(parts[parts.index("submissions") + 1])
    return SubmissionId(parts[-1] if parts else "")


def summary(report: RemovalReport, settings: Settings, *, dry_run: bool) -> list[str]:
    rule = settings.removal_rule
    would = "would be " if dry_run else ""
    lines = []
    if not rule.active:
        lines.append(
            "No day count is set in [storage] (remove_reviewed_after_days, "
            "remove_unreviewed_after_days): nothing is removed."
        )
    else:
        reviewed = (
            f"goes {rule.reviewed_days} days after its review is over"
            if rule.reviewed_days
            else "stays"
        )
        unreviewed = f"goes after {rule.unreviewed_days} days" if rule.unreviewed_days else "stays"
        lines.append(
            f"Rule: a reviewed video {reviewed}; one never sent to review {unreviewed}; "
            f"{rule.notice_days} days of notice."
        )
    lines.append(f"Works whose authors {would}told: {len(report.told)}")
    lines.append(
        f"Works whose video {would}removed: {len(report.removed)} ({megabytes(report.freed)})"
    )
    lines.append(f"Works that keep their video: {report.kept}")
    if report.untold:
        lines.append(
            f"Works that are due but stay, because no author has a confirmed email address: "
            f"{len(report.untold)}"
        )
    listed = (("told", report.told), ("removed", report.removed), ("stays", report.untold))
    for name, works in listed:
        lines += [f"  {name}: {settings.base_url}/submissions/{work}" for work in works]
    lines += [f"Problem: {problem}" for problem in report.problems]
    return lines


def main(
    argv: Sequence[str] | None = None,
    *,
    build=None,  # for tests: makes the job from the settings
    env=None,
    out=None,
) -> int:
    out = out or sys.stdout
    parser = argparse.ArgumentParser(
        prog="python -m peerview.remove_files",
        description="Remove videos whose review is over, after telling their authors.",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="say what would happen; change nothing"
    )
    parser.add_argument("--keep", metavar="WORK", help="a work's address or id: keep its video")
    parser.add_argument("--until", metavar="DATE", help="with --keep: the day, as 2027-03-01")
    args = parser.parse_args(argv)
    if bool(args.keep) != bool(args.until):
        parser.error("--keep and --until go together")
    try:
        settings = load_settings(os.environ if env is None else env)
    except (ConfigError, RuntimeError) as problem:
        print(f"Configuration: {problem}", file=out)
        return 2
    if build is None:
        from peerview.bootstrap import build_file_removal

        build = build_file_removal
    job: FileRemovalService = build(settings)

    if args.keep:
        try:
            until = datetime.combine(date.fromisoformat(args.until), time.max, UTC)
        except ValueError:
            parser.error("--until takes a day written as 2027-03-01")
        if until <= datetime.now(UTC):
            parser.error("--until must be a day still to come")
        try:
            job.keep(work_id(args.keep), until)
        except NotFound:
            print(f"There is no work {work_id(args.keep)} on this site.", file=out)
            return 1
        print(
            f"The video of {settings.base_url}/submissions/{work_id(args.keep)} stays until "
            f"{until.day} {until:%B %Y}. Its authors get an email "
            f"{settings.removal_rule.notice_days} days before.",
            file=out,
        )
        return 0

    report = job.run(dry_run=args.dry_run)
    for line in summary(report, settings, dry_run=args.dry_run):
        print(line, file=out)
    return 1 if report.problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
