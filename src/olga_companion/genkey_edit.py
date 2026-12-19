"""Replace one written value of a GENKEY text, or say why that cannot be done exactly.

Standard library only: the bundled toolkit writer runs on this module too, in its own process.
"""

from __future__ import annotations

from . import genkey_text
from .genkey_text import Statement, Value

# Units of one quantity, in lower case. A unit that is not listed can only be replaced by itself.
_FAMILIES = (
    {"ms", "s", "sec", "min", "h", "d"},
    {"m", "km", "cm", "mm", "ft", "in"},
    {"pa", "kpa", "mpa", "bar", "bara", "barg", "psi", "psia", "psig", "atm"},
    {"c", "k", "f", "r"},
    {"kg/s", "kg/h", "kg/d", "t/h", "lb/s", "lb/h"},
    {"sm3/s", "sm3/h", "sm3/d", "mmscf/d", "scf/d", "stb/d"},
    {"-", "%"},
    {"w/m2-c", "w/m2-k"},
    {"w/m-c", "w/m-k"},
    {"j/kg-c", "j/kg-k"},
)
# Two flows OLGA keeps for one feed: changing one alone leaves the case contradicting itself.
_PAIRED = {"MASSFLOW": "FEEDMASSFLOW", "FEEDMASSFLOW": "MASSFLOW"}
_SHOWN = 10


class GenkeyEditError(ValueError):
    """The value cannot be replaced exactly; the text says what to do instead."""


class GenkeyTargetMissing(GenkeyEditError):
    """No statement of the case writes this value."""


def place_of(statement: Statement) -> str:
    """`FLOWPATH_1/PIPE Pipe-14`: the owner, the keyword and the name of one statement."""
    owner = f"{statement.component.tag}/" if statement.component and statement.keyword != "NETWORKCOMPONENT" else ""
    return f"{owner}{statement.keyword} {statement.word('LABEL')}".strip()


def _may_be_named(statement: Statement, label: str) -> bool:
    """True when the statement has this LABEL, or cannot be read well enough to say that it has not."""
    if statement.readable:
        return statement.word("LABEL").casefold() == label
    names = [value.items[0].text.casefold() for value in statement.values if value.key == "LABEL" and value.items]
    return not names or label in names


def find_value(
    document: genkey_text.Document, keyword: str, key: str, label: str | None = None, component: str | None = None
) -> tuple[Statement, Value]:
    """The one statement and value that are named, or GenkeyEditError with the choices."""
    keyword, key = keyword.strip().upper(), key.strip().upper()
    written = []
    for statement in document.statements:
        owner = statement.component
        if statement.keyword != keyword or (
            label and not _may_be_named(statement, label.strip().casefold())
        ):
            continue
        if component and (owner is None or component.strip().casefold() not in (owner.tag.casefold(), owner.label.casefold())):
            continue
        if any(value.key == key for value in statement.values):
            written.append(statement)
    name = " ".join(part for part in (component, keyword, label) if part)
    if not written:
        raise GenkeyTargetMissing(f"{name} KEY={key} not found.")
    if len(written) > 1:
        places = ", ".join(place_of(statement) for statement in written[:_SHOWN])
        more = f" and {len(written) - _SHOWN} more" if len(written) > _SHOWN else ""
        raise GenkeyEditError(
            f"{name} {key} is written in {len(written)} places: {places}{more}. "
            "Name one with its label and its flowpath or node."
        )
    value = written[0].get(key)
    if value is None:
        raise GenkeyEditError(f"{place_of(written[0])} cannot be read exactly, so {key} is not changed.")
    return written[0], value


def written_value(text: str, value: Value) -> str:
    """The value as one line, the way the file writes it."""
    lines = (genkey_text.without_comment(line) for line in text[value.start:value.end].splitlines())
    return " ".join(" ".join(lines).replace("\\", " ").split())


def _parsed(key: str, raw: str) -> Value | None:
    """`raw` read as the value of `key`, when it is one whole value and nothing else."""
    text = f"X {key}={raw}"
    statements = genkey_text.parse(text).statements
    if len(statements) != 1 or not statements[0].readable or len(statements[0].values) != 1:
        return None
    value = statements[0].values[0]
    return value if text[value.start:value.end] == raw else None


def _replacement(text: str, place: str, old: Value, raw: str) -> str:
    raw = raw.strip()
    if not raw or any(character in raw for character in "\r\n!\0"):
        raise GenkeyEditError("The new value must be one line without '!'.")
    new = _parsed(old.key, raw)
    numeric = ("number", "list")
    if old.kind == "text" and (new is None or new.kind != "text") or new is None or (
        new.kind == "word" and " " in raw
    ):
        raw = f'"{raw}"'
        new = None if '"' in raw[1:-1] else _parsed(old.key, raw)
    if new is None:
        raise GenkeyEditError(f"The new value of {place} {old.key} is not one GENKEY value.")
    shown = written_value(text, old)
    if old.kind in numeric and new.kind not in numeric:
        raise GenkeyEditError(f"{place} {old.key} is the number {shown}; the new value is not a number.")
    if old.kind == "number" and new.kind != "number":
        raise GenkeyEditError(f"{place} {old.key} is the single number {shown}; the new value is a list.")
    if old.kind in ("list", "words") and new.kind not in ("list", "words"):
        raise GenkeyEditError(f"{place} {old.key} is the list {shown}; give the whole new list.")
    if old.unit == "-" and new.unit is None:
        return f"{raw} -"
    if old.unit and new.unit is None:
        raise GenkeyEditError(
            f"{place} {old.key} is written with a unit ({shown}); give the new value with its unit, "
            f'for example "{raw} {old.unit}".'
        )
    if old.unit and new.unit:
        units = {old.unit.lower(), new.unit.lower()}
        if len(units) > 1 and not any(units <= family for family in _FAMILIES):
            raise GenkeyEditError(
                f"{place} {old.key} is written in {old.unit}; {new.unit} is another quantity or is not known here."
            )
    return raw


def refuse_lone_flow(text: str, statement: Statement, value: Value) -> None:
    """Raise when `value` is one of two flows that the statement writes for one feed."""
    pair = statement.get(_PAIRED.get(value.key, ""))
    if pair is not None:
        raise GenkeyEditError(
            f"{place_of(statement)} writes both {value.key}={written_value(text, value)} and "
            f"{pair.key}={written_value(text, pair)}; changing {value.key} alone would leave them "
            "contradicting each other."
        )


def set_value(
    text: str, keyword: str, key: str, value: str, label: str | None = None, component: str | None = None
) -> str:
    """The text with exactly one value replaced; everything outside that value stays as it is."""
    statement, old = find_value(genkey_text.parse(text), keyword, key, label, component)
    refuse_lone_flow(text, statement, old)
    return text[:old.start] + _replacement(text, place_of(statement), old, value) + text[old.end:]
