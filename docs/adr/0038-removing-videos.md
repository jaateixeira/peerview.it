# 0038. Removing videos when their review is over, with three days' notice

Status: accepted (2026-12-04). Builds on ADR 0037. Paying to keep a video longer followed in ADR 0039, which also puts the day on the work's page.

## Context
Videos are large and stay on the server's disk (ADR 0037). Nothing removed them. The founder wants a job, run by cron, that reads a configuration file and removes videos by their state in the database, and that first emails people to back up their material within three days. Those who want a video kept on peerview.it should be able to pay for that.

The founder chose, question by question (2026-12-04):
- A video is removed **when its review is over**: a number of days after the last round on it closed and its reviews were released. A video never sent to review goes a number of days after it was handed in.
- **Only the video file goes.** The work's page, the reviews and the comments at moments stay.
- **Paying is the next step.** In this step the email says an organizer can ask for the video to be kept longer. Students and reviewers are never asked to pay (ADR 0005).

## Decision
- **The rule is in the configuration file**, in `[storage]`:
  - `remove_reviewed_after_days`: days a video stays after its review is over;
  - `remove_unreviewed_after_days`: days a video stays that was never sent to review;
  - `notice_days`: days between the email and the removal, 3 unless changed, never under 1.

  Both day counts are 0 unless set, and 0 means never: a site removes nothing until its file says so.
- **When a review is over.** Every round that reviews the work has passed its due time, and where reviews were handed in the authors can read them. The moment is the latest of those due times and release times. A round with no due time, or one whose organizer has not released its reviews, is not over, so its videos stay. A work counts as sent to review as soon as a reviewer is allocated or invited to it, even before the reviewer opens the link.
- **The job** is a command, `python -m peerview.remove_files`, run once a day by cron or a systemd timer. It is not part of the web service: one process, so no email is sent twice by two workers. `--dry-run` says what it would do and changes nothing.
- **First the email, then at least three days.** When a work's videos come within `notice_days` of their day, each author with a confirmed address gets one email: which work, the day the video goes, a link to download it, why now, and that an organizer of the review space can ask for it to be kept longer. The day promised in the email is kept even if the job did not run for a while: a video is never removed sooner than `notice_days` after its email. If no email could be sent, or no author has a confirmed address, the notice does not count: the video stays, the job says so, and it tries again the next day.
- **If things change, the notice is withdrawn.** A new round on the work, or a later day to keep it until, cancels the notice; a fresh email goes out before the new day.
- **Removal.** The file's ledger entry goes, so the room counts for the person again, and the file leaves the disk once nobody keeps it. The work's note about its file is replaced by one that says when the video was removed (`KeepsFile.without_file`); the page shows that sentence in place of the player, and the addresses that served the file answer 410, gone. This is the one place a revision's content is edited: what comments are pinned to, the moments, does not change.
- **Keeping a video longer.** `python -m peerview.remove_files --keep WORK --until DATE` records a day before which the work's videos are not removed. The site's operator runs it when an organizer asks. The paid step will write the same record.
- **The privacy page says it.** When a site has set a day count, "How long we keep it" on the Privacy page states the rule in the site's own numbers (ADR 0026: the legal pages stay true).
- **State** is one row per work in a new table, `file_removals` (migration 0020): when its authors were told, the promised day, a day to keep it until, and when its files were last removed.

## Consequences
- **A site must turn it on**, with the two day counts and a daily cron line; until then every video stays, within each person's 500 MB.
- **Mail must work.** A site on https does not start without a mail server, so its notices are real emails. In development mail is written to the log, and the job counts that as told.
- **The job removes only what a work names.** If the video plugin is not installed where the job runs, it finds no videos and removes nothing. A file left by an upload that was refused after its file was written stays; cleaning those up needs its own, careful step.
- **Authors of a round with no due time keep their videos.** That is a way to keep videos for ever within the allowance; the paid step should close it.
- **Reviews of a removed video still name moments** (*1:23*), but nobody can watch them any more. The email says the reviews stay.
- **Backups still hold removed videos** until they are rotated. The privacy page does not promise otherwise.
- **Not in this step:** paying to keep a video longer; a notice on the work's page; one summary email to organizers; removing other kinds of work.
