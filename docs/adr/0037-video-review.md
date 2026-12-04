# 0037. Video review: video as a kind of work, kept as a file, with comments at moments

Status: accepted (2026-12-04). Changes the year-1 scope (ADR 0005, PLAN.md).

## Context
The founder wants people to review videos: a reviewer plays and pauses, goes back and forward, and writes comments about the whole video and comments tied to a time. He named `.mp4` and `.avi` files.

Three facts shape what is possible:
- **No web browser plays `.avi`.** Many `.mp4` files from phones use HEVC (H.265), which not every browser plays either. Playing them would mean converting every upload on the server with ffmpeg.
- **Videos are large.** peerview.it took files of up to 10 MB and kept them in the database. Cloudflare, in front of the hosted site, refuses a single upload over 100 MB on its free plan.
- **Storage was not limited in the code.** The plan's 50 MB of free storage per person was written down but not enforced.

The founder chose, question by question (2026-12-04):
- One video of **up to 95 MB**; each person may keep **500 MB of video** during the pilot. Paying for more comes later.
- **No conversion.** peerview.it takes MP4 (H.264) and WebM; an `.avi` is refused with words on what to do. No ffmpeg on the server.
- A comment is pinned to **a moment or a stretch** of the video (from, and optionally to).
- **The author decides** whether reviewers are offered a download.

## Decision
- **Video joins the year-1 scope** as a kind of work, the plugin `peerview.plugins.video` (key `video`). The core never asks whether work is a video.
- **What is taken.** An MP4 whose picture is H.264, or a WebM, up to 95 MB. The plugin reads the file's own structure, not its name: an `.avi`, a QuickTime `.mov`, a Matroska `.mkv` and an MP4 with HEVC are each refused with a sentence saying what to export instead. For an MP4 it also reads how long the video is.
- **Large files live on disk.** A kind of work may keep its file outside the database (`KeepsFile`, a new optional protocol). The work's content in the database is then a small note: the file's key (its SHA-256), its size, its length and the author's choice about downloads. The file itself is in the folder `files_dir`, named by its key. A table, `kept_files`, records who keeps which file, for the allowance.
- **The allowance goes through `Entitlements`** (`file_allowance`): 500 MB of kept files per person for now. An upload that would pass it is refused before anything is made. The same file handed in twice by one person is kept and counted once.
- **Uploads.** A signed-in person may send up to 100 MB in one request; a visitor still 12 MB, because a visitor's file waits in the database while they sign in. A larger request is refused before it is read. A file over 10 MB is left where the upload put it and read from there, never into memory, and only a kind that keeps files may take it. A visitor with a file over 10 MB is asked to sign in first.
- **Playing.** The addresses that serve a work's file serve the video with byte ranges, so the browser's own player can seek. The review page shows that player, with **Back 5 s**, **Play** or **Pause**, and **Forward 5 s** under it. Without JavaScript the video still plays and comments are about the whole video.
- **Comments at moments.** **Comment at 1:23** pauses the video and pins the comment to that moment; **To** adds an end, typed or taken from the player (**Now**), for a stretch. The selector is `at` and, for a stretch, `to`, in seconds with one decimal; the plugin checks them against the video's length when it knows it. Comments show as numbered marks on a line under the video; pressing a mark or a comment's time moves the video there. Comments about the whole video stay as they are.
- **The author's view.** Reviews received lists each comment with its time, and **Show the comments on the video** opens the video with the marks.
- **Downloads.** When handing in a video the author may tick **Reviewers may download the video**. Otherwise no download is offered to reviewers and the player's own download entry is switched off. The author and the organizers can always download it. This is about what is offered: whoever can watch a video can save it.

## Consequences
- **Names and faces.** peerview.it removes nothing from a video: not the people and voices in it, and not what the file says about its maker (device, place, date). The page that offers to hide the author says so.
- **The server needs the folder.** `[storage] files_dir` (`PEERVIEW_FILES_DIR`) must be writable by the service's user, be backed up with the database, and have room. A site whose folder cannot be written still starts, says so in its log, and refuses videos in words. A proxy in front must allow 100 MB uploads. A new table, `kept_files` (migration 0019).
- **Nothing deletes kept files yet**, because nothing deletes submitted work yet. When that arrives, it must also forget the file.
- **Not in this step:** `.avi` and other formats (conversion), videos over 95 MB (uploads in pieces), a link to a video elsewhere, AI reviews of video, and paying for more storage.
