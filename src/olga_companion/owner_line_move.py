"""Move the rest of a drawn network when one pipe's end point moves.

The later pipes of the flowpath, the node on its outlet and every flowpath that starts there move by
the same offset, so nothing that was drawn joined comes apart. Where that cannot be done the edit is
refused with the name of what would be left behind.
"""

from __future__ import annotations

import math

from . import genkey_text
from .owner_pipe_length import (
    _EPS, Edit, OwnerEditError, OwnerFlowpath, Point, check_shift, point_axes, point_of,
)

_TOUCH_M = 1e-6
Terminal = tuple[OwnerFlowpath, str]


def _refuse(message: str) -> OwnerEditError:
    return OwnerEditError("unsupported_operation", message)


class LineMover:
    """The connections of one case, read once and asked for every pipe."""

    def __init__(self, document: genkey_text.Document, flowpaths: list[OwnerFlowpath]) -> None:
        self._document = document
        self._by_tag = {path.component.tag.casefold(): path for path in flowpaths if path.component.tag}
        self._at: dict[str, list[Terminal]] = {}
        self._joints: dict[tuple[int, str], set[str]] = {}
        self._unclear = False
        for number, statement in enumerate(document.statements):
            if statement.keyword != "CONNECTION":
                continue
            terminals = statement.get("TERMINALS")
            items = [item.text.casefold().split() for item in terminals.items] if terminals is not None else []
            if items and all(len(item) == 2 for item in items):
                self._connect(number, items)
            else:
                self._unclear = True
        self._known: dict[tuple[int, tuple[bool, ...]], list[OwnerFlowpath] | OwnerEditError] = {}

    def _connect(self, number: int, items: list[list[str]]) -> None:
        pairs = [(item[0], item[1]) for item in items]
        nodes = [tag for tag, _ in pairs if tag not in self._by_tag] or [f"connection {number}"]
        for tag, side in pairs:
            path = self._by_tag.get(tag)
            if path is not None and side in ("inlet", "outlet"):
                for node in nodes:
                    self._at.setdefault(node, []).append((path, side))
                    self._joints.setdefault((id(path), side), set()).add(node)

    def check(self, path: OwnerFlowpath, index: int, shift: Point) -> None:
        """Refuse a move that some pipe or flowpath drawn from there on cannot follow."""
        check_shift(path, index, shift)
        axes = tuple(abs(delta) > _EPS for delta in shift)
        key = (id(path), axes)
        if key not in self._known:
            try:
                self._known[key] = self._followers(path, shift)
            except OwnerEditError as exc:
                self._known[key] = exc
        found = self._known[key]
        if isinstance(found, OwnerEditError):
            raise OwnerEditError(found.code, str(found))

    def edits(self, path: OwnerFlowpath, index: int, shift: Point) -> list[Edit]:
        moved = [pipe.ends for pipe in path.pipes[index:] if pipe.drawn]
        followers = self._followers(path, shift)
        for follower in followers:
            moved += [follower.start_axes, *(pipe.ends for pipe in follower.pipes if pipe.drawn)]
        for line in (path, *followers):
            moved += self._outlet_nodes(line)
        return sorted({
            axes[axis].moved(delta)
            for axes in moved for axis, delta in zip("XYZ", shift) if axis in axes and abs(delta) > _EPS
        })

    def _followers(self, path: OwnerFlowpath, shift: Point) -> list[OwnerFlowpath]:
        """Every flowpath that starts, directly or through another one, where `path` ends."""
        if not any(abs(delta) > _EPS for delta in shift):
            return []
        if self._unclear:
            raise _refuse("A CONNECTION line cannot be read exactly, so what is joined to this line is not known.")
        found: list[OwnerFlowpath] = []
        reached: list[tuple[str, Point]] = []
        pending = [path]
        while pending:
            line = pending.pop()
            end = line.pipes[-1].end if line.pipes else None
            if end is None:
                continue
            for node in self._joints.get((id(line), "outlet"), ()):
                reached.append((node, end))
                for other, side in self._at[node]:
                    if side != "inlet" or not other.is_drawn or any(other is seen for seen in found):
                        continue
                    if other.start is None:
                        raise _refuse(f"The start point of {other.component.tag} cannot be read, so it cannot follow.")
                    if math.dist(other.start, end) > _TOUCH_M:
                        continue
                    if other is path:
                        raise _refuse(f"{path.component.tag} is part of a loop, so its end cannot move.")
                    for axis, delta in zip("XYZ", shift):
                        if abs(delta) > _EPS and axis not in other.start_axes:
                            raise _refuse(f"{other.component.tag} has no {axis}START to move.")
                    check_shift(other, 0, shift)
                    found.append(other)
                    pending.append(other)
        for node, point in reached:
            self._require_clear_node(node)
            for other, side in self._at[node]:
                end = other.pipes[-1].end if side == "outlet" and other.pipes and other.is_drawn else None
                if end is None or math.dist(end, point) > _TOUCH_M:
                    continue
                if other is not path and all(other is not line for line in found):
                    raise _refuse(
                        f"{other.component.tag} ends at the same point and would be left behind by this change."
                    )
        return found

    def _require_clear_node(self, node: str) -> None:
        for statement in self._document.statements:
            owner = statement.component
            if statement.keyword == "PARAMETERS" and owner is not None and owner.tag.casefold() == node:
                if not point_axes(statement, "")[2]:
                    raise _refuse(f"The place of {owner.tag} cannot be read exactly, so it cannot follow.")

    def _outlet_nodes(self, path: OwnerFlowpath) -> list[dict]:
        """X, Y and Z of the nodes drawn exactly on the old end of `path`."""
        end = path.pipes[-1].end if path.pipes else None
        nodes = self._joints.get((id(path), "outlet"), set())
        found = []
        for statement in self._document.statements if end is not None and nodes else ():
            node = statement.component
            if statement.keyword != "PARAMETERS" or node is None or node.tag.casefold() not in nodes:
                continue
            axes, _, clear = point_axes(statement, "")
            point = point_of(axes)
            if point is not None and clear and math.dist(point, end) <= _TOUCH_M:
                found.append(axes)
        return found
