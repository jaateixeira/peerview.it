# 0032. Comments pinned to areas of PDF pages, drawn with PDF.js

Status: accepted (completes M5; follows ADR 0015)

## Context
Reviewers could pin comments to passages of text, but not to PDFs: the review page showed a PDF in the browser's own viewer, and peerview.it cannot see or draw on that viewer. A PDF is the year-1 format reviewers meet most often (theses, papers, reports), and a comment like "this figure" or "this paragraph" loses most of its value without its place. PLAN.md already allows PDF.js, loaded only on PDF pages, outside the 50 KB JavaScript budget.

The project has no Node toolchain and no build step (PLAN.md, assumption 8). The founder asked whether to write the new code in TypeScript; that would bring Node and a compile step into `make install` and CI for a few hundred lines of code.

## Decision
- **PDF.js draws the pages.** peerview.it ships the prebuilt PDF.js library (`pdfjs-dist` 6.5.438, Apache-2.0) under `static/vendor/pdfjs/`: the library, its worker, and the character maps, standard fonts, ICC profile and image decoders it loads when a PDF needs them. `scripts/vendor_pdfjs.sh` fetches a pinned version from the npm registry with `curl`, checks its SHA-512 and copies those files; no Node is needed. The PDF scripting sandbox, the XFA forms engine and the full PDF.js viewer are not shipped: peerview.it shows pages and runs no script a PDF carries.
- **Plain JavaScript, no build.** One small module, `static/js/pdf-pages.js`, loads PDF.js only when a page has a PDF to show (`[data-pdf]`), and draws each page when it scrolls into view. TypeScript is not used; see Context.
- **A comment is pinned to an area of a page.** The reviewer drags a box over a page, or presses **Comment on page N** (the keyboard way, and for the whole page). The selector is the page number and the area as fractions of the page's width and height from its top-left corner (`page`, `x`, `y`, `w`, `h`; the whole page is 0, 0, 1, 1). The PDF plugin checks the page exists and the area lies on it, and rounds to four decimals. Fractions keep a pin in place at any zoom and screen size. There is no text layer in this step: an area works for scanned pages and figures too.
- **Where the comment is** reads *Page 3* (the whole page) or *Page 3, marked area*, on the review page and on Reviews received. A plugin that pins comments to places it can name offers `place_of(selector)` (an optional protocol, `NamesPlaces`).
- **Authors and organizers see the pins.** On Reviews received, a round whose comments are pinned to PDF pages offers **Show the comments on the pages**: the reviewed revision, drawn the same way, with numbered boxes matching the numbered comments. Pins carry numbers only, never names, so the IdentityMask is unaffected.
- **Without JavaScript**, or if PDF.js cannot read the file, the page keeps the link to open the PDF, and comments are about the whole work.

## Consequences
- The repository grows by about 5 MB of vendored files; each page view of a PDF downloads about 510 KB of gzipped JavaScript (library and worker), cached afterwards. Other pages are unaffected.
- Updating PDF.js is a change of version and checksum in `scripts/vendor_pdfjs.sh`, a run of the script, and the acceptance tests. Security fixes in PDF.js should be taken promptly, since it reads files from strangers.
- Selecting text inside a PDF to quote it is a later step (a text layer). So is pinning comments to a web page (ADR 0022).
