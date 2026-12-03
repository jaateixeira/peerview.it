"""Writes static/css/code.css: the colours of code under review (ADR 0035), from two Pygments
styles whose every colour has a contrast of at least 4.5 to 1 on the page's surface: `xcode`
in light, `lightbulb` in dark. Run it again after changing a style or updating Pygments:

    uv run python scripts/make_code_css.py
"""

from pathlib import Path

from pygments.formatters import HtmlFormatter

LIGHT, DARK = "xcode", "lightbulb"
OUT = Path(__file__).parent.parent / "src/peerview/adapters/web/static/css/code.css"


def rules(style: str) -> list[str]:
    """The colour of each kind of word; not the style's own background or base colour."""
    lines = HtmlFormatter(style=style).get_style_defs(".hl").splitlines()
    return [line for line in lines if line.startswith(".hl .") and not line.startswith(".hl .hll")]


def main() -> None:
    dark = "\n".join("  " + line for line in rules(DARK))
    OUT.write_text(
        "/* Colours of code under review. Made by scripts/make_code_css.py from the Pygments\n"
        f"   styles {LIGHT} (light) and {DARK} (dark): do not edit by hand. */\n"
        + "\n".join(rules(LIGHT))
        + "\n@media (prefers-color-scheme: dark) {\n"
        # a colour the light style sets and the dark one does not must not shine through
        + "  .hl span { color: inherit; font-weight: inherit; font-style: inherit; }\n"
        + dark
        + "\n}\n",
        encoding="utf-8",
    )
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
