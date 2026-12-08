# User manual

**Status (4 December 2026):** describes peerview.it as it is built, and version 0.1 as planned where a part is not built yet. [What peerview.it does today](../features.md) lists what works now and what is still planned. A step marked M6 step 2, M7, M8 or M9, or "planned", is not built yet. Screens and labels may change.

## 1. What peerview.it does

People review each other's work. Reviewers comment directly on a text, a PDF, code or a video, or on a public web page, and score it against criteria. Individuals and groups can be on either side. An organizer sets the rules; peerview.it handles who reviews whom, deadlines and anonymity.

## 2. Words

peerview.it uses neutral words. The Education preset shows the course words.

| peerview.it | In a course | Meaning |
|---|---|---|
| Organization | University | The tenant that owns the data |
| Space | Course | Where members, groups and calls live |
| Organizer | Teacher | Sends the calls, sets up rounds, reads everything |
| Author | Author | Submits work to a call |
| Reviewer | Reviewer | Reviews the work of authors, on invitation |
| Call (for authors) | Assignment | The organizer's request for submissions, sent as a link |
| Call for reviewers | (none) | The organizer's request to review, sent as one personal invitation link per reviewer |
| Party | Student or group | Author of a submission or writer of a review |
| Rubric, criterion | Assessment criteria | What reviewers score |
| Round | Review round | A period in which reviews are written |

## 3. Three people, three processes

Everything in peerview.it is done by one of three people. You can be more than one. All you need is a verified email address, wherever you work or study. A reviewer needs even less: the invitation link.

| Process | Who | What happens | Milestone |
|---|---|---|---|
| **Organizing a call for authors** | Organizer, Author | The organizer sends a link; authors open it and submit | M2, protected calls MA |
| **Organizing peer review** | Organizer | Rubric, round, allocation, then a personal invitation link to each reviewer | M3, M4, MA |
| **Reviewing by invitation** | Reviewer | Open the link and review the work allocated to you; no account needed (join afterwards if you like) | M5, MA |

Calls travel as links. A call for authors is **public** (anyone with the plain link can submit) or **protected** (only the link with its token works; the organizer can revoke it or send a new one). An invitation to review is personal: it belongs to the email address it was sent to.

An auditor, who checks how reviews were done, is planned for later.

### The quickest start: Request a review

The home page offers two ways to start. Under **Get feedback on my work**, press **Request a review**. One page asks for three things. You can fill it in before you have an account: when you press **Send it out**, peerview.it keeps your request and asks you to log in or create an account, then shows it to you again, as you left it, to send. A file you chose is kept for one hour, then deleted. (ADR 0024)

1. **The work.** Choose a PDF, a text file (`.txt`, `.md`), code or a video, give the address of a web page, or paste the text. Code is one source file (`.py`, `.js`, `.c` and so on), or a zip or tar archive (`.zip`, `.tar`, `.tgz`) of up to 2,000 files; peerview.it keeps the files only, without a `.git` folder or the archive's dates and names (ADR 0035). A video is an MP4 (H.264) or a WebM of up to 95 MB, and you may keep 500 MB of video in all (ADR 0037). peerview.it converts nothing: an `.avi`, a `.mov`, an `.mkv` or an MP4 from a phone that records in HEVC is refused with a sentence saying what to export instead (MP4 with H.264; HandBrake and VLC do it). Tick **Reviewers may download the video** if they may; otherwise they can only watch it on the page. A file over 10 MB needs you to be signed in first. The title comes from the file name or the page's title if you leave it empty. Other kinds of file are not reviewed yet: save them as a PDF.
   - **A statement and a vote.** Tick **Ask each reviewer for a final statement and a vote** to end every review with a few sentences and one number. Set the range (−2 to +2 unless you change it) and what its lowest and highest vote mean. The box is ticked for you when the work is code. You see every vote, their total and their average; reviewers do not see each other's. (ADR 0036)

   A web page must be one anyone can open. peerview.it checks it can reach it while you type and shows its title; a page behind a login, or on a private network, is refused with the reason. peerview.it does not copy the page: reviewers open it from peerview.it, so they see it as it is when they look. (ADR 0022)
2. **The reviewers.** Type or paste email addresses, separated by commas, spaces or new lines. peerview.it checks them as you type and points at any that do not look right. Or import a list from a `.txt`, `.csv`, `.json` or `.xml` file: peerview.it picks out the addresses. **See a sample** shows each format and lets you download it.
3. **AI models too (optional).** Press **Yes, suggest AI models** and peerview.it suggests three AI models that can read your whole work: a free one that runs on peerview.it's own server, one of the strongest, and a good-value one. **See more models** lists up to 20. A flag shows the country where each model runs. Each shows what one review costs: with your own key, in US dollars (you pay the model's service directly, and peerview.it never stores the key), and without a key, in euros from your credit (ADR 0026). Tick up to three and paste your key for the paid ones. Nothing goes to any model before you send. (ADR 0025)
4. **Send it.** Add a few words for the reviewers and a due date if you like (two weeks otherwise). Reviews are due at 16:00 in your time zone unless you choose another time. Leave **Email the invitations for me** ticked and peerview.it mails each person their own link in your name (confirm your own email address first). Untick it and you get the links to send yourself.

peerview.it makes the review space, the call, the round and one personal invitation per reviewer. The last page lists each reviewer with their link, shown once, and takes you to the round to follow progress.

AI reviews arrive within minutes on your work's page, under **AI reviews**, and peerview.it emails you. Only you and the organizers of the review space see them; your reviewers never do. You can ask more models there later. AI models make mistakes: weigh their review as one reader's view.

Organizing a peer review of work that other people will submit? Follow **Start here** at the top of the page, or see the next section.

### For a group: Organize a review

Under **Run a review for a group** on the home page, press **Organize a review** (ADR 0034). You sign up or log in first. One page asks:

1. **What you ask for.** A title the authors will see, instructions if you like, the kind of work (text, PDF, web page, code or video), whether every review ends with a statement and a vote (ADR 0036), and, if you want one, the time the call closes.
2. **Who may submit.** *Only people with my link* gives a link with a token, which you can withdraw and replace. *Anyone who has the address* gives a plain address that is easy to post. Neither is listed anywhere.
3. **Who it is for,** the first time only: any group, or a class at a school. This sets the words on your pages.

Press **Create the call for authors**. peerview.it makes the review space and the call, and shows the link to send. A link with a token is shown once: copy it. Then:

- authors open the link, create an account and submit their work;
- you open a review round on the call's page (section 5): the authors review each other, or you invite reviewers by email;
- authors read their reviews when the round releases them.

If you already hold the works yourself, request a review for each one for now.

### From your AI assistant

Your AI assistant can prepare the request for you. Connect it to peerview.it's MCP service (the address and the command are on the page *For AI assistants*, linked at the bottom of every page). When you ask the assistant for feedback, it can suggest peerview.it and prepare the request: the work, the reviewers, a few words, a due date and whether to hide your name from the reviewers. It gives you a link. Open it, sign in, check the filled-in form and press **Send it out**. The assistant never sends anything itself, and a prepared request waits 7 days at most. (ADR 0023)

### Two ways to start

| Way | For | Milestone |
|---|---|---|
| **Request a review** | You want feedback on a file from a few people, now | MQ |
| **Organize a review** | Several people submit work through your link, then it is reviewed | MQ |
| **Share a link** | One person wants feedback on one piece of work | M2 |
| **Organize a round** | Many people review each other, with rules | M1 to M6 |

Use the hosted site. Sign-up asks for the minimum. Students and reviewers never pay.

## 4. Share a link (M2)

1. Upload your text or PDF.
2. Copy the link and send it.
3. Reviewers open the link, sign up with the minimum, and review.
4. Read the feedback when it arrives.

## 5. Organizer

1. **Create a space** and invite members by link. Tick the roles the link gives: organizer, author, reviewer (a participant is usually author and reviewer). Change a member's roles later on the space page. Form groups if groups submit or review. (M1)
2. **Call for authors:** title, instructions, accepted type (text, PDF, web page, code or video), deadline, and who may submit: public or protected. Publish, copy the link and send it. For a protected call, create a link with a token for each group you invite; you can revoke it and send a new one. Anyone who opens the link and verifies their email becomes an author in the space, so give a large public call a space of its own. (M2, MA)
3. **Build a rubric:** criteria with a scale (numeric, levels with descriptions, yes/no, free text) and optional weights. Rubrics are reusable. (M3)
4. **Configure the round:** opening and closing time, anonymity, reviews per submission, allocation (random, round-robin or manual), and when authors see the reviews (**Authors see the reviews**). (M4, ADR 0028) If you pay reviewers, give the **Fee per review** in euros and the **Payment terms**; reviewers see them before they start. You pay them yourself: peerview.it does not handle the money. (ADR 0030)
5. **Allocate.** peerview.it never allocates a party its own work or its own group's work, and balances the load. In a call where groups submit together, the round asks **who reviews other groups' work**: **Each member alone** (the default), where you say how many works each member reviews, or **Each group together, one shared review**. With members alone, choose **Spread across groups, no swaps**: each member reviews works of other groups only, a work's reviewers come from several groups, and two groups do not review each other where that can be avoided (ADR 0040). Tick **Each member also reviews each colleague in their group** for colleague reviews: every member answers questions about every other member of their group, the ready-made **contribution, communication, reliability** and a comment, or a rubric of your own. Members read them as "Colleague A", "Colleague B" unless you tick **Members see which colleague wrote what**; in a group of two that cannot be hidden. For colleague reviews only, set the number of works of other groups to 0. After allocating, **Colleague reviews: scores per member** shows each member's averages, the lowest and highest a colleague gave, and who wrote what. No mark is computed (ADR 0041). Adjust by hand if needed. Reviewers you added by hand or invited stay when you allocate, and count toward each work's number of reviews, so you can invite outside reviewers before or after allocating. (M4, ADR 0031)
6. **Call for reviewers:** on the round page, choose **Invite a reviewer by email**, tick the work they should review (optional) and create the invitation. peerview.it then shows the personal link (shown once) and asks whether it should email it. If you say yes, write a short cover letter that goes above the link; the mail is sent in your name, so your own email must be verified, and each invitation is mailed once. Or copy the link and send it yourself. Reviewers may be members of the space or outsiders. You can revoke a link until it is used. Each invitation counts toward your sharing limit. (MA)
7. **Follow progress:** who has submitted, who has reviewed. In a paid round, press **Mark paid** on a review once it is handed in and you have paid; the reviewer sees the mark. (M5, ADR 0030)
8. **Release feedback.** By default authors see a work's reviews when every review is in, or at the due time, whichever comes first. You can choose *as each review is handed in* or *when an organizer releases them* instead, and press **Show authors the reviews now** on the round page at any time. Released feedback stays released, and each author gets one email per round. On a work's **Reviews received** page you see every review handed in, with reviewers' names, before authors do. (ADR 0028)
9. **Further rounds:** authors revise; the next round targets the new revision, and reviewers see the earlier reviews and the author's response. (M6)
10. **Export scores** as CSV, for example for the Moodle gradebook. (M7)
11. **Keep a video longer.** When a video has a day on which it leaves the server (section 6), its work's page shows that day under **How long this video stays**. As an organizer you also see **Keep 30 more days for €…**: press it and the price is taken from your credit and the day moves 30 days on, counted from the day it would have gone. The price goes by size: €0.10 for every started 10 MB on peerview.it, so a full 95 MB video costs €1.00 for 30 days. Press it again later for 30 more; the authors get their email three days before each new day. With too little credit nothing is taken and the page offers **Buy credit**. Only organizers see a price. If you asked for the review yourself with Request a review, you are the organizer of your own review space. (ADR 0039)

In Moodle, paste the space or call link into the course. Launch from Moodle with grades returned arrives with LTI 1.3 (M9).

## 6. Author (M2, M6)

1. Open the call link you were sent (public or protected), verify your email, press **Join and submit**, and submit your text, PDF, code (a source file, or a zip or tar of them), video (MP4 or WebM, up to 95 MB) or the address of your web page. In a group, one member submits for all.
2. When feedback is released, peerview.it emails you. Open **Feedback received** on the space page (or **Reviews received** on your work) to read each review: the answers per criterion and the comments with the passage they are about. For a PDF, each comment says its page; press **Show the comments on the pages** to see them numbered on your PDF (ADR 0032). When reviewers voted, the round shows every vote, their total and their average above the reviews (ADR 0036). For code, each comment says its file and lines and quotes them; press **Show the comments in the code** to read them under their lines (ADR 0035). For a video, each comment says its moment (*1:23*) or its stretch (*1:23 to 1:40*); press **Show the comments on the video** to see them as numbered marks on a line under the video, and press a mark to go there (ADR 0037). Reviewers appear as "Reviewer A", "Reviewer B" unless the round shows their names. Drafts never reach you. (ADR 0028)
3. Write a response to each review. If there is another round, submit a revision. (M6 step 2)
4. **A video does not stay for ever.** A site can remove video files some days after their review is over, or some days after they were handed in if they were never sent to review; its **Privacy** page says how many. peerview.it emails you at least three days before, with the day and a link that downloads your video: keep your own copy. Only the video file goes. Your work's page, the reviews and the comments with their moments stay, and the page says when the video was removed. Your work's page shows the day under **How long this video stays**, with the download. If the video should stay on peerview.it longer, an organizer of the review space can keep it there (section 5); you are never asked to pay. A video stays while a round that reviews it is open, has no due time, or has reviews the organizer has not released. (ADR 0038)
5. **What your colleagues wrote about you.** In group work your colleagues may review your part. On your group work's review page, **What your colleagues wrote about you** shows their answers all at once after the reviews are due, or when the organizer shows them; never one by one. You see "Colleague A" unless the round names them, and nobody else in the group reads what was said about you (ADR 0041).

## 7. Reviewer (M5)

1. Open your invitation link, type your name if you like and press **Start reviewing**. You need no account. If the address already has a peerview.it account, log in with it instead. Open the same link again to come back to your reviews. (MA, ADR 0020) Each task is a card with its deadline.
2. The work is on the left, criteria on the right. A review **about a colleague** shows no work: it names the colleague and asks the round's questions about their part in the group's work (ADR 0041).
3. Select text to pin a comment to it, or write a comment about the whole work. On a PDF, drag a box over part of a page, or press **Comment on page N** for the whole page; each comment gets a number, shown on the page. **Open the PDF** shows it in your browser's own viewer instead. A web page opens in a new tab; comment on it as a whole. (ADR 0032)
   - **A video** plays in the page. Under it are **Back 5 s**, **Play** or **Pause** and **Forward 5 s**, and a line for the whole video; press the line to go to a moment. Press **Comment at 1:23** to pin a comment to where the video is: it pauses, and you write. For a stretch, play on to where it ends and press **Now** beside **To**, or type the time (`1:40`). Each pinned comment is a numbered mark on the line; press a mark, or the time in the list of comments, to go back to it. A comment written without **Comment at** is about the whole video. **Download the video** is there only if the author offers it. (ADR 0037)
   - **Code** shows a list of files and one file at a time, coloured by language. Press a line's number to comment on that line; for several lines, press the first number, then the last with Shift held, or set **Through line** in the form. **Comment on this file** is about a whole file. Your comments show under their lines, and the list of files counts them. **Download the code** gives you a zip to run on your own computer. (ADR 0035)
4. Score each criterion; descriptions of the levels are shown beside it.
5. Everything saves automatically. Submit when done. If the review asks for a **Statement** and a **Vote**, write a few sentences and press one of the numbers; both are needed, and the line under the numbers says what the lowest and the highest mean. (ADR 0036) If the work has no rubric, your comments are your review: write at least one, then press **Submit review**. (ADR 0031) If you reviewed without an account, peerview.it then offers **Join peerview.it**: choose a password to keep your reviews and to ask for reviews of your own work. It is free for reviewers.
6. In a reviewing group, all members edit one shared review; each edit is recorded.

If the round's reviews are paid, the invitation and your card in **My reviews** show the fee and the terms, and later when the organizer marked your review paid. The organizer pays you directly. (ADR 0030)

The review page says who wrote the work, or "By Anonymous author" when the round hides authors. If the work is a PDF, peerview.it gives you a copy without the names in its properties and comments. (ADR 0028)

## 8. Anonymity (ADR 0028)

Each round has a policy with independent directions.

| Preset | Reviewer sees author | Author sees reviewer | Reviewers see each other |
|---|---|---|---|
| Open | Yes | Yes | Yes |
| Reviewers hidden (default) | Yes | No | Yes |
| Authors hidden | No | Yes | Yes |
| Double-anonymous | No | No | No |

- The organizer always sees everyone.
- Names can be revealed never, when the round closes, or at a decision.
- Hidden parties appear under pseudonyms that stay the same within a round: "Anonymous author", "Reviewer A", "Reviewer B". A reviewing group is one reviewer.
- Reviewers never get the uploaded file name. When authors are hidden, a PDF reaches reviewers without the names in its document properties and comments. Code reaches reviewers as the files only: no version history, no archive dates or owner names. A video reaches reviewers as it is: the people and voices in it, and what the file says about the device that made it, stay (ADR 0037). Authors must still keep names out of the content itself, and out of the names of files.
- Names show only on pages that the policy allows: the review page, the Reviews received page and the round page (organizers only). The email that feedback is ready never names reviewers.
- **When you ask for reviews yourself** (Request a review), choose under *Names*: *Reviewers see my name*, or *Hide my name from the reviewers too* (double-anonymous). Either way you will not see which reviewer wrote which review. If you hide your name, the invitation says "An author invited you" and your name and organization appear nowhere a reviewer looks. Keep your name out of the work and the few words to reviewers. (ADR 0029)
- **Your own work:** an organizer who is also an author of a work sees its reviews as its author does, released and under pseudonyms, never earlier. (ADR 0029)
- In a space with a round that hides authors, or hides reviewers from each other, members who do not manage the space see no member list and no organization name. (ADR 0029)

## 9. Free use and limits (M8)

| | Free | Above the limit |
|---|---|---|
| Storage | Under 50 MB | The organizer pays |
| Video | 95 MB a video and 500 MB a person, during the pilot. The file is removed some days after its review is over, with an email at least three days before (ADR 0038) | An organizer pays from credit to keep it longer: €0.10 for every started 10 MB, for 30 days at a time (ADR 0039) |
| Shares | Up to 100 per user | The organizer pays |
| AI reviews by peerview.it's own models | 10 a day | Use your own key |
| AI reviews by other models | With your own key, paid to the model's service | From your credit |
| Students and reviewers | Always free | Always free |

Usage is shown in your account, with a warning before a limit is reached.

### Credit (ADR 0026)

Credit pays for AI reviews when you give no key of your own, and for keeping a video on peerview.it after its review is over (section 5, step 11; ADR 0039). Buy it on **Account → Credit** in packs of €5, €10 or €25; Paddle.com, peerview.it's reseller, takes the payment and adds VAT where it applies. It is a one-time payment: nothing renews, and credit does not expire. Before you ask a model, the form shows what the review takes from your credit. While it is written, peerview.it holds the most it may cost and gives back the rest; a review that fails costs nothing. The Credit page lists every purchase, hold and refund.

You can get a full refund within 30 days of buying, for any reason, at paddle.net or by writing to peerview.it. The credit that purchase added is then removed. See **Pricing**, **Terms**, **Refunds** and **Privacy** at the bottom of every page.

## 10. Your data

- You can export or delete your data. (planned; milestone not set)
- Organizations set how long data is kept. (planned)
- Video files are removed by the site's own rule, after an email to their authors; see section 6 and the **Privacy** page. (ADR 0038)
- peerview.it is open source (AGPL-3.0-or-later); every page links to the source code.
- Report security or anonymity problems privately; see `SECURITY.md`.
