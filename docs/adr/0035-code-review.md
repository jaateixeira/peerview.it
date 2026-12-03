# 0035. Code review: code as a kind of work, browsed file by file

Status: accepted (2026-12-03). Changes the year-1 scope (ADR 0005, PLAN.md).

## Context
The founder wants peerview.it to carry reviews of source code by people: an author or an organizer gives a file, an archive or a git repository; reviewers browse it with coloured code, comment on lines, and end with a statement and a vote on a range the author or organizer sets. It should be easier than Gerrit or GitHub. Code review was planned for year 2, and CLAUDE.md ruled it out of year 1.

Gerrit and GitHub review one change: the lines that differ from a base. That needs a repository, a base and a tool on the author's side. A course, or a person who asks "please look at my project", has neither: they have the code as it stands.

The founder chose, question by question (2026-12-03):
- Reviewers look at **the whole code of one version** first. Changes between two versions come later.
- A git repository must be **public**; peerview.it copies the files of one commit. Private code is uploaded.
- A review ends with **a statement and a vote on a number range**, suggested as -2 to +2, offered for every kind of work and ticked by default for code.
- The reviewer sees **one file at a time**, with a list of files to pick from, and comments under their lines.
- Reviewers may **download the code** as a zip that peerview.it makes.
- The work comes in **small steps**, each tested by the founder.

## Decision
- **Code review joins the year-1 scope.** Academic-venue features and extra plugins stay out.
- **Code is a kind of work**, a plugin like text and PDF (`peerview.plugins.code`, key `code`). Nothing in the core asks whether work is code.
- **What an author gives.** One source file, or a zip or tar archive (`.zip`, `.tar`, `.tgz`, `.tar.gz`, and the other compressions `tar` reads), up to 10 MB. peerview.it never unpacks an archive onto its disk: it reads the files in memory and keeps its own zip of them.
  - Up to 2,000 files and 40 MB unpacked. Links, devices and encrypted entries are left out; a path that climbs out of the archive is refused.
  - Version-control folders (`.git`, `.hg`, `.svn`) and system clutter (`__MACOSX`, `.DS_Store`, `Thumbs.db`) are left out. A single top folder that holds everything is removed from the paths.
  - The kept zip has the files in name order with one fixed date: no history, no uploader's dates, no owner names.
- **What reviewers see.** A list of the files in their folders, and one file at a time with its lines numbered and coloured by language. Pygments colours it on the server, so no JavaScript library is added. A file that is not text, or is over 1 MB, is listed and not shown; a file over 200 kB is shown without colours. **Download the code** gives the kept zip.
- **Comments are pinned to lines.** A reviewer presses a line number, or the first and last of several, and writes; **Comment on this file** is about a whole file. The selector is the file's path and its first and last line; the plugin checks them against the kept files and keeps the lines' text with the comment. Comments show under their lines, on the review page and, numbered, on Reviews received. Comments about the whole work stay as they are.
- **Parts.** A kind of work shown one part at a time offers its parts through a new optional protocol, `HasParts`: the addresses that serve a work's file also serve one part (`?part=`), and the pages open at a part. A plugin may also say that a file is its kind (`ClaimsFiles`), so Request a review recognises code by its file.
- **Request a review** takes code where it took a PDF or a text file. An archive is code. A single file is code when its name is a programming language's (`.py`, `.js`, `.c`, and so on); `.txt` and `.md` stay text.

## Planned next, in this order
1. **A statement and a vote** at the end of a review, on a range the author or organizer sets, for every kind of work. Done: ADR 0036.
2. **A public git repository** as the source: peerview.it copies the files of one commit.
3. **Changes between two versions** of the same work.

## Consequences
- **Names.** peerview.it removes what an archive says about its author, but not what the files say: a name in a comment, a licence or a file name stays. The pages that offer to hide the author say so.
- **Storage.** The kept zip counts toward the author's storage like any other work.
- **Weight.** Each view of a file reads the kept zip from the database (up to 10 MB). Coloured files are remembered for a short while.
- **Files from strangers.** An archive is read with limits on every side: its size, the number of entries, what it unpacks to, and what a tar makes peerview.it read past. Colouring runs Pygments on a stranger's file, so it is limited to files of 200 kB; a slow file holds one request, not the site.
- **Dependencies.** Pygments (BSD-2-Clause) becomes a direct dependency; it was already installed with `rich`.
- AI reviews of code, and showing images, are not part of this step.
