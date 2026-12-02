# 0020. The name is peerview.it

Status: accepted (2026-12-02)

## Context
The product had several working names: the code and the pages said one, the business documents used a second as the domain, and the repository carries a third. The business documents listed the name and the domain as an open question. The product owner has now decided.

## Decision
- **The product is peerview.it, and so is its domain.** One word for both: the name is the address people type and share, which fits a product that travels as links.
- **Always lower case,** also at the start of a sentence and in headings, like the address.
- **Everywhere a person reads the name:** the wordmark, the browser tab, mails, messages, the start-up summary, every document and ADR, comments and tests. Earlier ADRs were updated in place; their decisions did not change.
- **The earlier names are abandoned.** `tests/unit/test_vocabulary.py` fails if one comes back in a document, a template or the code.
- **The code identifier stays `previewit` for now:** the Python package, the `previewit.plugins` entry-point group, the `PREVIEWIT_*` settings, `previewit.toml` and the database file name. These are not the name; they are spelled in lower case and shown as code. Renaming them touches every import and breaks existing configuration, so it is a separate change.
- **Example addresses** in documents and tests use `peerview.example`.

## Consequences
- In a mail sender the name must be quoted, because it has a dot: `"peerview.it" <no-reply@your-domain>`. The example configuration and the set-up guide show this form.
- The source link in the page footer still points at the repository under its old name (`prreview.it`). Change `SOURCE_URL` when the repository is renamed.
- Open: rename the package, the settings prefix and the config file, with a period in which the old settings names still work.
