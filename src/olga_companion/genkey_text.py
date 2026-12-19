"""Read GENKEY text without losing a character: statements, owners, keys, values and their spans.

Every span points into the text as written, so an edit can replace one value and leave the rest of
the file alone. What cannot be read exactly is marked (`readable`, `kind`), never guessed at and
never raised. Standard library only: the bundled toolkit scripts import this module too.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

_LINE = re.compile(r"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+")
_QUOTE_OR_COMMENT = re.compile(r'"[^"\r\n]*"|![^\r\n]*|"')
_KEYWORD = re.compile(r"\s*([A-Za-z_][A-Za-z0-9_-]*)")
_KEY = re.compile(r"([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*")
_GAP = re.compile(r"[\s,]*")
# A plain value runs to the next comma, or to a space and the next KEY=.
_PLAIN = re.compile(r'(?:(?!\s+[A-Za-z_][A-Za-z0-9_-]*\s*=)[^,()"=])*')
_LIST = re.compile(r'\(((?:"[^"]*"|[^()"])*)\)')
_ITEM = re.compile(r'(?:"[^"]*"|[^,"])+')
_NUMBER = re.compile(
    r"([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)(?:\s*(-|%|[A-Za-z][^\s]*)|\s+(1/[^\s]+))?"
)


class GenkeyTextError(ValueError):
    """The bytes are not text this app can write back unchanged."""


@dataclass(frozen=True, slots=True)
class Item:
    """One number or word of a value; `number` is None when it is not a plain finite number."""

    text: str
    start: int
    end: int
    number: float | None


@dataclass(frozen=True, slots=True)
class Value:
    """`kind` is number, list (all numbers), words (any other list), text (quoted) or word."""

    key: str
    kind: str
    start: int
    end: int
    items: tuple[Item, ...]
    unit: str | None = None


@dataclass(slots=True)
class Component:
    type: str = ""
    tag: str = ""
    label: str = ""


@dataclass(frozen=True, slots=True)
class Statement:
    keyword: str
    start: int
    end: int
    component: Component | None
    values: tuple[Value, ...]
    readable: bool

    def get(self, key: str) -> Value | None:
        """The value of `key`; None when it is missing, written twice or the statement is unclear."""
        found = [value for value in self.values if value.key == key.upper()]
        return found[0] if self.readable and len(found) == 1 else None

    def word(self, key: str) -> str:
        """The single word or quoted text of `key`, or an empty string."""
        value = self.get(key)
        return value.items[0].text if value is not None and len(value.items) == 1 else ""


@dataclass(frozen=True, slots=True)
class Document:
    text: str
    statements: tuple[Statement, ...]
    components: tuple[Component, ...] = field(default=())


def decode(content: bytes) -> tuple[str, str]:
    """(text, encoding) such that `text.encode(encoding)` is `content` again."""
    if b"\x00" in content:
        raise GenkeyTextError("The case file holds NUL bytes, so it is not plain GENKEY text.")
    for encoding in ("utf-8", "cp949"):
        try:
            text = content.decode(encoding)
            if text.encode(encoding) == content:
                return text, encoding
        except UnicodeError:
            continue
    raise GenkeyTextError("The case file is neither UTF-8 nor CP949 text, so it cannot be written back unchanged.")


def parse(text: str) -> Document:
    statements: list[Statement] = []
    components: list[Component] = []
    component: Component | None = None
    for start, end, masked, readable in _logical_lines(text):
        match = _KEYWORD.match(masked)
        if match is None:
            statements.append(Statement("", start, end, component, (), False))
            continue
        keyword = match.group(1).upper()
        values, complete = _values(masked, match.end(), start)
        if keyword == "NETWORKCOMPONENT":
            component = Component()
            components.append(component)
        statement = Statement(keyword, start, end, component, values, readable and complete)
        statements.append(statement)
        if component is not None and keyword == "NETWORKCOMPONENT":
            component.type, component.tag = statement.word("TYPE").upper(), statement.word("TAG")
        elif component is not None and keyword == "PARAMETERS":
            component.label = statement.word("LABEL")
        elif keyword == "ENDNETWORKCOMPONENT":
            component = None
        elif keyword == "ENDCASE":
            break
    return Document(text, tuple(statements), tuple(components))


def _logical_lines(text: str) -> list[tuple[int, int, str, bool]]:
    """(start, end, masked, readable) of each statement.

    `masked` has the length of the statement, with comments, line breaks and the continuation "\\"
    blanked, so an offset in it is an offset in the statement.
    """
    found: list[tuple[int, int, str, bool]] = []
    parts: list[str] = []
    start, readable = 0, True
    for line in _LINE.finditer(text):
        masked, closed = _mask(line.group())
        content = masked.rstrip()
        if not parts:
            if not content:
                continue
            start, readable = line.start(), True
        elif not content and line.group().strip():
            # A comment line inside a continued statement: whether OLGA reads on is not known.
            readable = False
            parts.append(masked)
            continue
        readable = readable and closed and bool(content)
        continued = content.endswith("\\")
        parts.append(content[:-1] + " " * (len(masked) - len(content) + 1) if continued else masked)
        if not continued:
            found.append((start, line.end(), "".join(parts), readable))
            parts = []
    if parts:
        found.append((start, len(text), "".join(parts), False))
    return found


def without_comment(line: str) -> str:
    """One line of a statement without its comment."""
    return _mask(line)[0]


def _mask(line: str) -> tuple[str, bool]:
    """The line with its comment, line break and byte order mark blanked; False for an open quote."""
    closed = True
    for match in _QUOTE_OR_COMMENT.finditer(line):
        if match.group() == '"':
            closed = False
            break
        if match.group().startswith("!"):
            line = line[:match.start()] + " " * (len(line) - match.start())
            break
    return line.replace("\ufeff", " ").replace("\r", " ").replace("\n", " "), closed


def _values(masked: str, position: int, offset: int) -> tuple[tuple[Value, ...], bool]:
    """The KEY=value pairs after the keyword; False when some of the text is not such a pair."""
    values: list[Value] = []
    while True:
        gap = _GAP.match(masked, position)
        position = gap.end() if gap else position
        if position >= len(masked):
            return tuple(values), True
        key = _KEY.match(masked, position)
        value = _value(masked, key, offset) if key else None
        if value is None:
            return tuple(values), False
        values.append(value)
        position = value.end - offset


def _value(masked: str, key: re.Match[str], offset: int) -> Value | None:
    name, start = key.group(1).upper(), key.end()
    if masked.startswith('"', start):
        end = masked.find('"', start + 1) + 1
        if not end:
            return None
        item = Item(masked[start + 1:end - 1], offset + start + 1, offset + end - 1, None)
        return Value(name, "text", offset + start, offset + end, (item,))
    listed = _LIST.match(masked, start)
    if listed is not None:
        items = tuple(_item(match, offset) for match in _ITEM.finditer(masked, listed.start(1), listed.end(1)))
        tail = _PLAIN.match(masked, listed.end())
        unit = tail.group().strip() if tail else ""
        end = listed.end() + len(tail.group().rstrip()) if tail and unit else listed.end()
        numeric = bool(items) and all(item.number is not None for item in items)
        return Value(name, "list" if numeric else "words", offset + start, offset + end, items, unit or None)
    plain = _PLAIN.match(masked, start)
    raw = plain.group().rstrip() if plain else ""
    if not raw:
        return None
    end = start + len(raw)
    number = _NUMBER.fullmatch(raw)
    if number is not None and math.isfinite(float(number.group(1))):
        item = Item(number.group(1), offset + start, offset + start + number.end(1), float(number.group(1)))
        return Value(name, "number", offset + start, offset + end, (item,), number.group(2) or number.group(3))
    return Value(name, "word", offset + start, offset + end, (Item(raw, offset + start, offset + end, None),))


def _item(match: re.Match[str], offset: int) -> Item:
    raw = match.group()
    text = raw.strip()
    start = offset + match.start() + len(raw) - len(raw.lstrip())
    if len(text) > 1 and text[0] == text[-1] == '"':
        return Item(text[1:-1], start + 1, start + len(text) - 1, None)
    number = _NUMBER.fullmatch(text)
    plain = number is not None and number.end(1) == len(text) and math.isfinite(float(text))
    return Item(text, start, start + len(text), float(text) if plain else None)
