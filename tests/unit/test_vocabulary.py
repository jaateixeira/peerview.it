"""The vocabulary rules of docs/glossary.md, enforced.

The core is domain-neutral (CLAUDE.md): education words belong to presets, and we say
"anonymous", never "blind". Only the preset files may name them.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src" / "previewit"

# Files that define preset content: education words are their job.
PRESET_FILES = {"domain/tenancy.py", "domain/rubrics.py"}

FORBIDDEN = {
    "course": r"\bcourses?\b",
    "student": r"\bstudents?\b",
    "teacher": r"\bteachers?\b",
    "assignment": r"\bassignments?\b",  # Education's word for a Call; reviewers are *allocated*
    "blind": r"\bblind\w*|_blind\b",  # say anonymous
}


def _core_files() -> list[Path]:
    files: list[Path] = []
    for folder in ("domain", "application", "plugins"):
        files += sorted((SRC / folder).rglob("*.py"))
    files += sorted((SRC / "adapters" / "web" / "templates").rglob("*.html"))
    return [f for f in files if f.relative_to(SRC).as_posix() not in PRESET_FILES]


@pytest.mark.parametrize("word", sorted(FORBIDDEN))
def test_core_does_not_use_preset_or_banned_words(word: str) -> None:
    pattern = re.compile(FORBIDDEN[word], re.IGNORECASE)
    hits = [
        f"{f.relative_to(SRC)}:{n}: {line.strip()}"
        for f in _core_files()
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1)
        if pattern.search(line)
    ]
    assert not hits, f"'{word}' is banned outside presets (docs/glossary.md):\n" + "\n".join(hits)


def test_glossary_exists_and_is_linked_from_claude_md() -> None:
    root = SRC.parents[1]
    assert (root / "docs" / "glossary.md").is_file()
    assert "docs/glossary.md" in (root / "CLAUDE.md").read_text(encoding="utf-8")


# --- the name (ADR 0020) --------------------------------------------------------------------

ROOT = SRC.parents[1]
BRAND = "peerview.it"
# Spelled in pieces so that this file passes its own test.
OLD_NAMES = ("Preview" + "it", "peere" + "view.it", "prre" + "view.example")
TEXT_SUFFIXES = {".md", ".py", ".html", ".css", ".js", ".toml", ".sh", ".yml", ".txt"}
NAME_FOLDERS = ("docs", "src", "tests", "utils", ".github")


def _project_text_files() -> list[Path]:
    files = [f for f in ROOT.iterdir() if f.is_file()]
    for folder in NAME_FOLDERS:
        files += [f for f in (ROOT / folder).rglob("*") if f.is_file()]
    return sorted(
        f
        for f in files
        if f.suffix in TEXT_SUFFIXES and f.name != "TODO.txt" and ".min." not in f.name
    )


@pytest.mark.parametrize("old", OLD_NAMES)
def test_the_old_names_are_gone(old: str) -> None:
    # The product is peerview.it. Only the code identifier `previewit` (package, settings
    # prefix, config file) keeps the old spelling, in lower case, until it is renamed.
    hits = [
        f"{f.relative_to(ROOT)}:{n}: {line.strip()[:120]}"
        for f in _project_text_files()
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1)
        if old in line
    ]
    assert not hits, f"say {BRAND} (ADR 0020), not {old}:\n" + "\n".join(hits)


def test_the_main_documents_use_the_name() -> None:
    for name in ("README.md", "CLAUDE.md", "docs/PLAN.md", "docs/glossary.md"):
        assert BRAND in (ROOT / name).read_text(encoding="utf-8"), name
