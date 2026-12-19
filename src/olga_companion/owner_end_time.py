"""set_integration on an owner GENKEY: rewrite only the ENDTIME number, in the unit the file wrote."""

from __future__ import annotations

import re

from . import genkey_text
from .case_transaction_models import SemanticDiff, SetIntegration
from .owner_pipe_length import OwnerEditError, apply_edits, render_number

_TO_S = {
    **dict.fromkeys(("s", "sec", "secs", "second", "seconds"), 1.0),
    **dict.fromkeys(("min", "mins", "minute", "minutes"), 60.0),
    **dict.fromkeys(("h", "hr", "hrs", "hour", "hours"), 3600.0),
    **dict.fromkeys(("d", "day", "days"), 86400.0),
}


def _end_time(document: genkey_text.Document) -> tuple[genkey_text.Item, float]:
    """The one ENDTIME number of the case and the seconds in its unit."""
    statements = [s for s in document.statements if s.keyword == "INTEGRATION"]
    written = [value for s in statements for value in s.values if value.key == "ENDTIME"]
    if len(written) != 1 or written[0].kind != "number" or not all(s.readable for s in statements):
        raise OwnerEditError("unknown_target", "Edit target does not exist: INTEGRATION.ENDTIME")
    factor = _TO_S.get((written[0].unit or "s").casefold())
    if factor is None:
        raise OwnerEditError("unit_unchanged", "ENDTIME unit is not s, min, h or d; the number was not converted.")
    return written[0].items[0], factor


def owner_end_time(document: genkey_text.Document) -> float | None:
    """The end time in seconds, or None when `apply_owner_end_time` cannot change it."""
    try:
        item, factor = _end_time(document)
    except OwnerEditError:
        return None
    return float(item.text) * factor


def _render(original: str, value: float) -> str:
    """Keep the shape of the number as written when that shape holds the exact value."""
    matched = re.fullmatch(r"\d+\.(\d+)", original.lstrip("+-"))
    if matched is not None:
        shaped = f"{value:.{len(matched.group(1))}f}"
        if float(shaped) == value:
            return shaped
    return str(int(value)) if value.is_integer() else repr(value)


def apply_owner_end_time(text: str, operation: SetIntegration) -> tuple[str, SemanticDiff]:
    item, factor = _end_time(genkey_text.parse(text))
    wanted = operation.end_time_s
    # Seconds are kept exactly; a converted number drops the noise of the division.
    rendered = _render(item.text, wanted if factor == 1.0 else float(render_number(wanted / factor)))
    revised = apply_edits(text, [(item.start, item.end, rendered)])
    if factor == 1.0:
        return revised, SemanticDiff("integration.end_time_s", item.text, rendered)
    # The path is in seconds, so a case written in hours or days shows seconds on both sides.
    before = render_number(float(item.text) * factor)
    return revised, SemanticDiff("integration.end_time_s", before, render_number(wanted))
