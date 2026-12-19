"""set_case_value on an owner GENKEY: one listed number that the file already writes, in its own unit.

Only the keywords and keys in `_ALLOWED` are offered and accepted. A list, a table, a key the file
does not write, a unit that is not known here and a name that fits several statements are refused.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

from . import genkey_text
from .case_transaction_models import SemanticDiff, SetCaseValue
from .genkey_edit import GenkeyEditError, find_value, place_of, refuse_lone_flow
from .owner_pipe_length import OwnerEditError, apply_edits, render_number

# Units by quantity: (factor, offset) to the SI value. Gauge pressure is never turned into absolute
# pressure, because the case does not state the air pressure it was measured against.
_TIME = {"ms": (1e-3, 0.0), "s": (1.0, 0.0), "min": (60.0, 0.0), "h": (3600.0, 0.0), "d": (86400.0, 0.0)}
_PRESSURE = {"pa": (1.0, 0.0), "kpa": (1e3, 0.0), "mpa": (1e6, 0.0), "bar": (1e5, 0.0), "bara": (1e5, 0.0),
             "psi": (6894.757293168, 0.0), "psia": (6894.757293168, 0.0), "atm": (101325.0, 0.0)}
_GAUGE = {"barg": (1e5, 101325.0), "psig": (6894.757293168, 101325.0)}
_TEMPERATURE = {"c": (1.0, 273.15), "k": (1.0, 0.0), "f": (5 / 9, 459.67 * 5 / 9), "r": (5 / 9, 0.0)}
_MASSFLOW = {"kg/s": (1.0, 0.0), "kg/h": (1 / 3600, 0.0), "kg/d": (1 / 86400, 0.0), "t/h": (1000 / 3600, 0.0),
             "lb/s": (0.45359237, 0.0), "lb/h": (0.45359237 / 3600, 0.0)}
_LENGTH = {"m": (1.0, 0.0), "cm": (1e-2, 0.0), "mm": (1e-3, 0.0), "in": (0.0254, 0.0), "ft": (0.3048, 0.0)}
_FRACTION = {"": (1.0, 0.0), "-": (1.0, 0.0), "%": (0.01, 0.0)}
_HEAT_TRANSFER = {"w/m2-c": (1.0, 0.0), "w/m2-k": (1.0, 0.0)}
_NO_UNIT = {"": (1.0, 0.0), "-": (1.0, 0.0)}

Units = dict[str, tuple[float, float]]


@dataclass(frozen=True, slots=True)
class _Kind:
    """The unit families one key may be written in, and the SI values it may take."""

    families: tuple[Units, ...]
    allows: Callable[[float], bool]
    limits: str


_SECONDS = _Kind((_TIME,), lambda v: 0 < v <= 31_536_000, "above 0 s and at most one year")
_PRESSURES = _Kind((_PRESSURE, _GAUGE), lambda v: 0 < v <= 1e9, "above vacuum and at most 10000 bara")
_TEMPERATURES = _Kind((_TEMPERATURE,), lambda v: 0 < v <= 1773.15, "above -273.15 C and at most 1500 C")
_FLOWS = _Kind((_MASSFLOW,), lambda v: 0 <= v <= 1e6, "0 to 1000000 kg/s")
_DIAMETERS = _Kind((_LENGTH,), lambda v: 0 < v <= 10, "above 0 and at most 10 m")
_OPENINGS = _Kind((_FRACTION,), lambda v: 0 <= v <= 1, "0 to 1 (0 to 100 %)")
_COEFFICIENTS = _Kind((_HEAT_TRANSFER,), lambda v: 0 < v <= 1e5, "above 0 and at most 100000 W/m2-C")
_SETPOINTS = _Kind((_PRESSURE, _GAUGE, _TEMPERATURE, _MASSFLOW, _NO_UNIT), lambda v: abs(v) <= 1e9, "-1e9 to 1e9")
_GAINS = _Kind((_NO_UNIT,), lambda v: v != 0 and abs(v) <= 1e6, "not 0, and -1000000 to 1000000")
_INTEGRALS = _Kind((_TIME,), lambda v: 1e-9 < v <= 1e10, "above 0 and at most 1e10 s")
_DERIVATIVES = _Kind((_TIME,), lambda v: 0 <= v <= 1e10, "0 to 1e10 s")

_ALLOWED: dict[str, dict[str, _Kind]] = {
    "INTEGRATION": dict.fromkeys(("ENDTIME", "MAXDT", "MINDT", "DTSTART"), _SECONDS),
    "TREND": {"DTPLOT": _SECONDS},
    "PROFILE": {"DTPLOT": _SECONDS},
    "OUTPUT": {"DTOUT": _SECONDS},
    "PARAMETERS": {
        "PRESSURE": _PRESSURES, "TEMPERATURE": _TEMPERATURES, "SETPOINT": _SETPOINTS, "AMPLIFICATION": _GAINS,
        "INTEGRALCONST": _INTEGRALS, "DERIVATIVECONST": _DERIVATIVES,
    },
    "SOURCE": {"MASSFLOW": _FLOWS, "TEMPERATURE": _TEMPERATURES},
    "VALVE": {"OPENING": _OPENINGS, "DIAMETER": _DIAMETERS},
    "INITIALCONDITIONS": {
        **dict.fromkeys(("PRESSURE", "INPRESSURE", "OUTPRESSURE"), _PRESSURES),
        **dict.fromkeys(("TEMPERATURE", "INTEMPERATURE", "OUTTEMPERATURE"), _TEMPERATURES),
    },
    "RESERVOIRCONTACT": {"PRESSURE": _PRESSURES, "TEMPERATURE": _TEMPERATURES},
    "HEATTRANSFER": {"TAMBIENT": _TEMPERATURES, "HAMBIENT": _COEFFICIENTS},
}
_ENDTIME = ("INTEGRATION", "ENDTIME")


@dataclass(frozen=True, slots=True)
class OwnerCaseValue:
    """One value the edit can change; `value` and `unit` are the file's own."""

    component: str
    keyword: str
    name: str
    key: str
    value: float
    unit: str
    target: str


def _number(value: genkey_text.Value) -> genkey_text.Item | None:
    """The single number of a value; controllers write theirs as a list of one, `SETPOINT=(4) bara`."""
    if value.kind not in ("number", "list") or len(value.items) != 1 or value.items[0].number is None:
        return None
    return value.items[0]


def _family(kind: _Kind, unit: str) -> Units | None:
    return next((family for family in kind.families if unit.casefold() in family), None)


def _si(family: Units, unit: str, number: float) -> float:
    factor, offset = family[unit.casefold()]
    return number * factor + offset


def owner_case_values(document: genkey_text.Document) -> list[OwnerCaseValue]:
    """Every listed value the edit can change. ENDTIME is left out: it has its own row."""
    places: list[tuple[genkey_text.Statement, str, str]] = []
    count: Counter[tuple[str, str, str, str]] = Counter()
    # Beside a statement that cannot be read, no name of its kind is known to be the only one.
    unclear: set[tuple[str, str]] = set()
    for statement in document.statements:
        allowed = _ALLOWED.get(statement.keyword)
        if allowed is None:
            continue
        component = statement.component.tag if statement.component else ""
        name = statement.word("LABEL")
        places.append((statement, component, name))
        if not statement.readable:
            unclear.add((component.casefold(), statement.keyword))
        # A statement without a name is found by its place alone, so it competes with every sibling.
        for key in {value.key for value in statement.values} & allowed.keys():
            count[(component.casefold(), statement.keyword, name.casefold(), key)] += 1
            if name:
                count[(component.casefold(), statement.keyword, "", key)] += 1
    found: list[OwnerCaseValue] = []
    for statement, component, name in places:
        if (component.casefold(), statement.keyword) in unclear:
            continue
        for key, kind in _ALLOWED[statement.keyword].items():
            value = statement.get(key) if (statement.keyword, key) != _ENDTIME else None
            item = _number(value) if value is not None else None
            if value is None or item is None or item.number is None:
                continue
            unit = value.unit or ""
            family = _family(kind, unit)
            if (
                family is None or not kind.allows(_si(family, unit, item.number))
                or count[(component.casefold(), statement.keyword, name.casefold(), key)] != 1
                or _lone_flow(statement, value)
            ):
                continue
            found.append(OwnerCaseValue(component, statement.keyword, name, key, item.number, unit, place_of(statement)))
    return found


def _lone_flow(statement: genkey_text.Statement, value: genkey_text.Value) -> bool:
    try:
        refuse_lone_flow("", statement, value)
    except GenkeyEditError:
        return True
    return False


def find_case_value(
    text: str, document: genkey_text.Document, operation: SetCaseValue
) -> tuple[genkey_text.Statement, genkey_text.Value, float]:
    """(the statement, the value, the asked number in the unit the file writes)."""
    kind = _ALLOWED.get(operation.keyword.upper(), {}).get(operation.key.upper())
    if kind is None:
        raise OwnerEditError(
            "unsupported_operation", f"{operation.keyword}.{operation.key} is not a value this edit may change."
        )
    try:
        statement, value = find_value(document, operation.keyword, operation.key, operation.name, operation.component)
        refuse_lone_flow(text, statement, value)
    except GenkeyEditError as exc:
        raise OwnerEditError("unknown_target", str(exc)) from exc
    place = f"{place_of(statement)} {value.key}"
    if _number(value) is None:
        raise OwnerEditError("unsupported_operation", f"{place} is not a single number, so it is not changed here.")
    unit, asked = value.unit or "", operation.unit or ""
    family = _family(kind, unit)
    if family is None:
        raise OwnerEditError("unit_unchanged", f"{place} is written in {unit or 'no unit'}, which is not converted here.")
    if asked.casefold() not in family:
        raise OwnerEditError(
            "unit_unchanged", f"{place} is written in {unit or 'no unit'}; {asked or 'a number without a unit'} does not fit."
        )
    wanted = _si(family, asked, operation.value)
    if not kind.allows(wanted):
        raise OwnerEditError("out_of_range", f"{place} must be {kind.limits}.")
    factor, offset = family[unit.casefold()]
    same_scale = family[asked.casefold()] == (factor, offset)
    return statement, value, operation.value if same_scale else (wanted - offset) / factor


def apply_owner_case_value(text: str, operation: SetCaseValue) -> tuple[str, SemanticDiff]:
    statement, value, wanted = find_case_value(text, genkey_text.parse(text), operation)
    item, rendered = value.items[0], render_number(wanted)
    unit = f" {value.unit}" if value.unit else ""
    return apply_edits(text, [(item.start, item.end, rendered)]), SemanticDiff(
        f"values.{place_of(statement)}.{value.key}", f"{item.text}{unit}", f"{rendered}{unit}"
    )


def holds_case_value(text: str, operation: SetCaseValue) -> bool:
    """True when the text holds the asked value, read back from its own number and unit."""
    _, value, _ = find_case_value(text, genkey_text.parse(text), operation)
    item = _number(value)
    kind = _ALLOWED[operation.keyword.upper()][operation.key.upper()]
    family = _family(kind, value.unit or "")
    assert item is not None and item.number is not None and family is not None
    held = _si(family, value.unit or "", item.number)
    return math.isclose(held, _si(family, operation.unit or "", operation.value), rel_tol=1e-9, abs_tol=1e-12)
