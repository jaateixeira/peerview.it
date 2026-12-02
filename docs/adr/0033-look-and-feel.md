# 0033. Look and feel: paper, ink and one highlighter

Status: accepted (2026-12-01)

## Context
The first look and feel (PLAN section 4, ADR 0002) was a cream page, an indigo accent, large rounded cards with soft shadows and the system font stack. It worked, but it looked like every generated web app, and nothing in it said *peer review*. The product owner asked for a look that is still modern and is our own, reached by changing fonts and CSS only.

## Decision
- **One idea: an editor's desk.** Neutral paper, near-black ink and a single highlighter yellow. The highlighter is the brand: the wordmark is a highlighted word, the home page headline has a highlighted phrase, drawn slightly tilted with uneven ends like a real stroke, a link or button is highlighted under the pointer, a note is a pale-yellow strip, and selected text is yellow, which is also how a reviewer picks a passage to comment on.
- **Buttons are ink at rest** and turn yellow under the pointer. Yellow always carries dark ink, in light and in dark, so contrast holds in both.
- **Hairlines in place of shadows.** Cards have a one-pixel border and small corners (6 to 14 px). Sections of a page are parted by rules; lists and tables by row lines.
- **Three typefaces, served from this site** (`static/fonts`, SIL Open Font License 1.1, licence texts beside the files):
  - **Newsreader** for headings, quotes and the work under review, which is set like a manuscript.
  - **Atkinson Hyperlegible Next** for everything else. It was drawn for the Braille Institute so that similar characters are easy to tell apart, which fits the WCAG 2.2 AA goal. Its zero has a slash.
  - **Atkinson Hyperlegible Mono** for code, links to copy, tags and table headings.
- **Fonts are variable `woff2` files in Latin and Latin Extended subsets** with `unicode-range` and `font-display: swap`: a page downloads only the files it uses (about 110 kB on a typical page, 276 kB for all seven) and text shows at once in the fallback font. No page asks another site for anything (PLAN section 7); a test checks that the stylesheets name no outside address and that every font they name is served.
- **Templates and markup are unchanged.** `tokens.css` holds every raw colour, size and typeface, including the `@font-face` rules, so there is no new stylesheet or `<link>`. `app.css` uses the tokens only.
- **Light and dark** both come from the tokens, with `color-scheme` set so that browser controls (date pickers, file buttons) follow.
- **Small fixes that came with the work,** all in CSS: the review workspace uses the full page width and the work stays in view while the form scrolls; rubric choices (yes or no, levels) are boxes that show the chosen one; tables, folding sections, file pickers and select boxes are styled; text typed in a field is no longer bold; buttons in a form are as wide as their words, not the form.

This replaces "system font stack" in ADR 0002. The rest of ADR 0002 stands.

## Consequences
- The repository grows by 276 kB of font files. Updating a typeface means replacing its files and licence text; the files come unchanged from the Fontsource builds of the upstream projects (Newsreader 1.003, Atkinson Hyperlegible Next and Mono 2.001).
- Characters outside Latin and Latin Extended (Greek, Cyrillic, CJK) fall back to the reader's system fonts. Add subsets when a preset or a translation needs them.
- The selectors `:has()` and `:not()` with a list are used for the workspace width and the chosen rubric answer. Browsers from 2023 on support them; older ones lose those two refinements and nothing else.
- Yellow on the light page is decoration only: it never carries meaning by itself and never sits behind light text. Borders that matter (fields, the keyboard focus ring) are ink or grey with at least 3:1 contrast.
- Not done here, because they need markup: marking the current page in the navigation, a loading state for fragments, and icons.
