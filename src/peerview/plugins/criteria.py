"""Built-in criterion types: numeric scale, vote, named levels, yes/no, free text."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from html import escape
from typing import Any

from peerview.application.criteria import CriterionError, Field

MAX_LEVELS = 8
MAX_SCALE = 100
MAX_VOTE_STEPS = 21  # numbers to choose from: -10 to +10 at most
MAX_VOTE_LABEL = 60


def _int(raw: Mapping[str, str], name: str, label: str) -> int:
    try:
        return int((raw.get(name) or "").strip())
    except ValueError:
        raise CriterionError(f"{label} must be a whole number.") from None


class NumericCriterion:
    key = "numeric"
    label = "Number scale"
    fields = (
        Field("min", "Lowest value", "int", "1"),
        Field("max", "Highest value", "int", "5"),
    )

    def parse_config(self, raw: Mapping[str, str]) -> dict[str, Any]:
        low, high = _int(raw, "min", "The lowest value"), _int(raw, "max", "The highest value")
        if low < 0 or high <= low:
            raise CriterionError("The highest value must be larger than the lowest, from 0 up.")
        if high - low + 1 > MAX_SCALE:
            raise CriterionError(f"A scale may have at most {MAX_SCALE} steps.")
        return {"min": low, "max": high}

    def to_form(self, config: Mapping[str, Any]) -> dict[str, str]:
        return {"min": str(config["min"]), "max": str(config["max"])}

    def max_score(self, config: Mapping[str, Any]) -> int | None:
        return int(config["max"])

    def describe(self, config: Mapping[str, Any]) -> str:
        return f"{config['min']} to {config['max']}"

    def render_html(self, config: Mapping[str, Any], name: str, value: str = "") -> str:
        shown = f' value="{escape(value, quote=True)}"' if value else ""
        return (
            f'<input type="number" name="{escape(name, quote=True)}" '
            f'min="{int(config["min"])}" max="{int(config["max"])}" step="1"{shown}>'
        )

    def check_answer(self, config: Mapping[str, Any], raw: str) -> str:
        raw = raw.strip()
        if not raw:
            return ""
        try:
            number = int(raw)
        except ValueError:
            raise CriterionError("Answer with a whole number.") from None
        if not int(config["min"]) <= number <= int(config["max"]):
            raise CriterionError(f"Answer between {config['min']} and {config['max']}.")
        return str(number)

    def score(self, config: Mapping[str, Any], value: str) -> int | None:
        return int(value)

    def answer_text(self, config: Mapping[str, Any], value: str) -> str:
        return f"{value} ({config['min']} to {config['max']})"


class LevelsCriterion:
    key = "levels"
    label = "Levels with descriptions"
    fields = (
        Field(
            "levels",
            "Levels, lowest first",
            "lines",
            "Low | What low looks like\nHigh | What high looks like",
            "One level per line: name | description. 2 to 8 levels.",
        ),
    )

    def parse_config(self, raw: Mapping[str, str]) -> dict[str, Any]:
        levels: list[dict[str, str]] = []
        for line in (raw.get("levels") or "").replace("\r\n", "\n").split("\n"):
            if not line.strip():
                continue
            label, _, descriptor = line.partition("|")
            label, descriptor = " ".join(label.split()), " ".join(descriptor.split())
            if not label or len(label) > 60 or len(descriptor) > 300:
                raise CriterionError("Each level needs a short name, then | and a description.")
            levels.append({"label": label, "descriptor": descriptor})
        if not 2 <= len(levels) <= MAX_LEVELS:
            raise CriterionError(f"Give between 2 and {MAX_LEVELS} levels.")
        return {"levels": levels}

    def to_form(self, config: Mapping[str, Any]) -> dict[str, str]:
        lines = (f"{lv['label']} | {lv['descriptor']}" for lv in config["levels"])
        return {"levels": "\n".join(lines)}

    def max_score(self, config: Mapping[str, Any]) -> int | None:
        return len(config["levels"])

    def describe(self, config: Mapping[str, Any]) -> str:
        return " / ".join(level["label"] for level in config["levels"])

    def render_html(self, config: Mapping[str, Any], name: str, value: str = "") -> str:
        field = escape(name, quote=True)
        items = []
        for i, level in enumerate(config["levels"], start=1):
            checked = " checked" if value == str(i) else ""
            items.append(
                f'<label class="level"><input type="radio" name="{field}" value="{i}"{checked}> '
                f"<strong>{escape(level['label'])}</strong> "
                f"<small>{escape(level['descriptor'])}</small></label>"
            )
        return '<div class="levels">' + "".join(items) + "</div>"

    def check_answer(self, config: Mapping[str, Any], raw: str) -> str:
        raw = raw.strip()
        if not raw:
            return ""
        if not raw.isdigit() or not 1 <= int(raw) <= len(config["levels"]):
            raise CriterionError("Choose one of the levels.")
        return str(int(raw))

    def score(self, config: Mapping[str, Any], value: str) -> int | None:
        return int(value)

    def answer_text(self, config: Mapping[str, Any], value: str) -> str:
        levels = config["levels"]
        if value.isdigit() and 1 <= int(value) <= len(levels):
            level = levels[int(value) - 1]
            label, descriptor = level["label"], level["descriptor"]
            return f"{label}: {descriptor}" if descriptor else label
        return value


def _signed(number: float, signs: bool) -> str:
    """A number as a person reads it: with its sign on a range that goes below zero, and one
    decimal only when it has one."""
    if number == 0:
        return "0"
    size = f"{abs(number):.1f}".removesuffix(".0")
    if number < 0:
        return f"\u2212{size}"
    return f"+{size}" if signs else size


class VoteCriterion:
    """One number on a range the person asking sets, which may go below zero (-2 to +2), with
    words for what its two ends mean (ADR 0036). The reviewer presses one of the numbers."""

    key = "vote"
    label = "Vote"
    fields = (
        Field("min", "Lowest value", "int", "-2"),
        Field("max", "Highest value", "int", "2"),
        Field("low_label", "What the lowest value means", "text", "", "Optional."),
        Field("high_label", "What the highest value means", "text", "", "Optional."),
    )

    def parse_config(self, raw: Mapping[str, str]) -> dict[str, Any]:
        settings = dict(raw)
        if not (settings.get("min") or "").strip() and not (settings.get("max") or "").strip():
            settings.update({"min": "-2", "max": "2"})  # nothing chosen: the usual range
        low = _int(settings, "min", "The lowest vote")
        high = _int(settings, "max", "The highest vote")
        if high <= low:
            raise CriterionError("The highest vote must be larger than the lowest.")
        if low < -MAX_SCALE or high > MAX_SCALE:
            raise CriterionError(f"Votes go from -{MAX_SCALE} to {MAX_SCALE} at most.")
        if high - low + 1 > MAX_VOTE_STEPS:
            raise CriterionError(f"A vote may have at most {MAX_VOTE_STEPS} values to choose from.")
        labels = {name: (raw.get(name) or "").strip() for name in ("low_label", "high_label")}
        if any(len(text) > MAX_VOTE_LABEL for text in labels.values()):
            raise CriterionError(f"What a vote means can have up to {MAX_VOTE_LABEL} characters.")
        return {"min": low, "max": high, **labels}

    def to_form(self, config: Mapping[str, Any]) -> dict[str, str]:
        return {
            name: str(config.get(name, "")) for name in ("min", "max", "low_label", "high_label")
        }

    def max_score(self, config: Mapping[str, Any]) -> int | None:
        return int(config["max"])

    @staticmethod
    def _signs(config: Mapping[str, Any]) -> bool:
        return int(config["min"]) < 0

    def describe(self, config: Mapping[str, Any]) -> str:
        signs = self._signs(config)
        return f"{_signed(int(config['min']), signs)} to {_signed(int(config['max']), signs)}"

    def render_html(self, config: Mapping[str, Any], name: str, value: str = "") -> str:
        field, signs = escape(name, quote=True), self._signs(config)
        steps = "".join(
            f'<label class="vote-step"><input type="radio" name="{field}" value="{n}"'
            f"{' checked' if value == str(n) else ''}> <span>{_signed(n, signs)}</span></label>"
            for n in range(int(config["min"]), int(config["max"]) + 1)
        )
        ends = " · ".join(
            f"{_signed(int(config[end]), signs)} = {escape(str(config.get(label, '')))}"
            for end, label in (("min", "low_label"), ("max", "high_label"))
            if config.get(label)
        )
        meaning = f'<p class="vote-ends"><small>{ends}</small></p>' if ends else ""
        return f'<div class="vote">{steps}</div>{meaning}'

    def check_answer(self, config: Mapping[str, Any], raw: str) -> str:
        raw = raw.strip().replace("\u2212", "-")
        if not raw:
            return ""
        try:
            number = int(raw)
        except ValueError:
            raise CriterionError("Choose one of the numbers.") from None
        if not int(config["min"]) <= number <= int(config["max"]):
            raise CriterionError(f"Vote between {self.describe(config)}.".replace(" to ", " and "))
        return str(number)

    def score(self, config: Mapping[str, Any], value: str) -> int | None:
        return int(value)

    def answer_text(self, config: Mapping[str, Any], value: str) -> str:
        try:
            number = int(value)
        except ValueError:
            return value
        label = ""
        if number == int(config["min"]):
            label = str(config.get("low_label", ""))
        elif number == int(config["max"]):
            label = str(config.get("high_label", ""))
        said = _signed(number, self._signs(config))
        return f"{said}{': ' + label if label else ''} ({self.describe(config)})"

    def tally(self, config: Mapping[str, Any], values: Sequence[str]) -> str:
        """Each vote, then their total and their average: `+2, -1, +1 · total +2 · average +0.7`."""
        votes: list[int] = []
        for value in values:
            try:
                votes.append(int(value))
            except ValueError:
                continue
        signs = self._signs(config)
        listed = ", ".join(_signed(v, signs) for v in votes)
        if len(votes) < 2:
            return listed
        average = round(sum(votes) / len(votes), 1)
        return f"{listed} · total {_signed(sum(votes), signs)} · average {_signed(average, signs)}"


class YesNoCriterion:
    key = "yes_no"
    label = "Yes or no"
    fields = ()

    def parse_config(self, raw: Mapping[str, str]) -> dict[str, Any]:
        return {}

    def to_form(self, config: Mapping[str, Any]) -> dict[str, str]:
        return {}

    def max_score(self, config: Mapping[str, Any]) -> int | None:
        return 1

    def describe(self, config: Mapping[str, Any]) -> str:
        return "yes / no"

    def render_html(self, config: Mapping[str, Any], name: str, value: str = "") -> str:
        field = escape(name, quote=True)
        yes, no = (" checked" if value == "1" else ""), (" checked" if value == "0" else "")
        return (
            f'<label><input type="radio" name="{field}" value="1"{yes}> Yes</label> '
            f'<label><input type="radio" name="{field}" value="0"{no}> No</label>'
        )

    def check_answer(self, config: Mapping[str, Any], raw: str) -> str:
        raw = raw.strip()
        if raw not in ("", "0", "1"):
            raise CriterionError("Answer yes or no.")
        return raw

    def score(self, config: Mapping[str, Any], value: str) -> int | None:
        return int(value)

    def answer_text(self, config: Mapping[str, Any], value: str) -> str:
        return {"1": "Yes", "0": "No"}.get(value, value)


class TextCriterion:
    key = "text"
    label = "Free text"
    fields = (Field("max_length", "Longest answer (characters)", "int", "2000"),)

    def parse_config(self, raw: Mapping[str, str]) -> dict[str, Any]:
        value = (raw.get("max_length") or "2000").strip()
        try:
            length = int(value)
        except ValueError:
            raise CriterionError("The longest answer must be a whole number.") from None
        if not 1 <= length <= 10_000:
            raise CriterionError("The longest answer must be between 1 and 10000 characters.")
        return {"max_length": length}

    def to_form(self, config: Mapping[str, Any]) -> dict[str, str]:
        return {"max_length": str(config["max_length"])}

    def max_score(self, config: Mapping[str, Any]) -> int | None:
        return None

    def describe(self, config: Mapping[str, Any]) -> str:
        return f"up to {config['max_length']} characters"

    def render_html(self, config: Mapping[str, Any], name: str, value: str = "") -> str:
        return (
            f'<textarea name="{escape(name, quote=True)}" rows="4" '
            f'maxlength="{int(config["max_length"])}">{escape(value)}</textarea>'
        )

    def check_answer(self, config: Mapping[str, Any], raw: str) -> str:
        text = raw.replace("\r\n", "\n").strip()
        if len(text) > int(config["max_length"]):
            raise CriterionError(f"Keep the answer under {config['max_length']} characters.")
        return text

    def score(self, config: Mapping[str, Any], value: str) -> int | None:
        return None

    def answer_text(self, config: Mapping[str, Any], value: str) -> str:
        return value
