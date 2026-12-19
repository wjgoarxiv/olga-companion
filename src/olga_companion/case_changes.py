"""What really changed between two GENKEY texts, read from the texts and not from the edit code.

`changed_values` is the strict form for a copy of an owner's case: everything except the values
themselves must be the same, character by character. `replaced_values` also lets a value change its
form or unit. `listed_changes` is the form for a case the app compiles again, where whole lines may
come and go.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import genkey_text


class ChangeProofError(ValueError):
    """The two texts differ in more than values."""


@dataclass(frozen=True, slots=True)
class ValueChange:
    """One value as written before and after. A whole line that is new or gone has an empty `key`,
    with None on the side where it does not exist."""

    target: str
    key: str
    before: str | None
    after: str | None

    @property
    def path(self) -> str:
        return f"{self.target}/{self.key}"


@dataclass(frozen=True, slots=True)
class StatementChange:
    """A changed value with the place of its statement, for the check against what was asked."""

    index: int
    statement: genkey_text.Statement
    change: ValueChange


def written(value: genkey_text.Value) -> str:
    """The value on one line, without the line breaks and comments inside it."""
    if value.kind == "text":
        return f'"{value.items[0].text}"'
    inner = ", ".join(item.text for item in value.items)
    if value.kind in ("list", "words"):
        inner = f"({inner})"
    return f"{inner} {value.unit}" if value.unit else inner


def _gaps(text: str, document: genkey_text.Document) -> list[str]:
    """The text between the values, in order."""
    gaps: list[str] = []
    position = 0
    for statement in document.statements:
        for value in statement.values:
            gaps.append(text[position:value.start])
            position = value.end
    return [*gaps, text[position:]]


def _inner_gaps(text: str, value: genkey_text.Value) -> list[str]:
    """The brackets, commas, line breaks, comments and unit around the items of one value."""
    gaps: list[str] = []
    position = value.start
    for item in value.items:
        gaps.append(text[position:item.start])
        position = item.end
    return [*gaps, text[position:value.end]]


def statement_changes(before: str, after: str, *, same_form: bool = True) -> list[StatementChange]:
    old, new = genkey_text.parse(before), genkey_text.parse(after)
    same_shape = [(s.keyword, s.readable, [v.key for v in s.values]) for s in old.statements] == [
        (s.keyword, s.readable, [v.key for v in s.values]) for s in new.statements
    ]
    if not same_shape or _gaps(before, old) != _gaps(after, new):
        raise ChangeProofError("The edited copy differs from the source in more than its values.")
    unnamed: dict[tuple[int, str], int] = {}
    found: list[StatementChange] = []
    for index, (a, b) in enumerate(zip(old.statements, new.statements)):
        name = a.word("LABEL")
        place = (id(a.component), a.keyword)
        unnamed[place] = unnamed.get(place, 0) + 1
        if not name and unnamed[place] > 1:
            name = f"#{unnamed[place]}"
        owner = f"{a.component.tag}/" if a.component is not None and a.keyword != "NETWORKCOMPONENT" else ""
        for x, y in zip(a.values, b.values):
            if before[x.start:x.end] == after[y.start:y.end]:
                continue
            if same_form and (x.kind != y.kind or _inner_gaps(before, x) != _inner_gaps(after, y)):
                raise ChangeProofError(f"{a.keyword} {x.key} changed its form or unit, not only its number.")
            target = f"{owner}{a.keyword} {name}".strip()
            found.append(StatementChange(index, a, ValueChange(target, x.key, written(x), written(y))))
    return found


def changed_values(before: str, after: str) -> tuple[ValueChange, ...]:
    return tuple(found.change for found in statement_changes(before, after))


def replaced_values(before: str, after: str) -> tuple[ValueChange, ...]:
    return tuple(found.change for found in statement_changes(before, after, same_form=False))


def listed_changes(before: str, after: str) -> tuple[ValueChange, ...]:
    # Imported here: case_diff reaches genkey_mutations, which needs this module.
    from . import case_diff

    # No row limit: this is the list the user approves.
    diff = case_diff.diff_texts(before, after, limit=None)

    def target(row: dict[str, object]) -> str:
        owner = f"{row['component']}/" if row["component"] else ""
        return f"{owner}{row['keyword']} {row['label']}".removesuffix(" #1")

    return (
        *(ValueChange(target(row), str(row["key"]), row["before"], row["after"]) for row in diff["changed"]),
        *(ValueChange(target(row), "", "", None) for row in diff["removed"]),
        *(ValueChange(target(row), "", None, "") for row in diff["added"]),
    )
