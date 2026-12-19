"""Atomic, source-bound planning for ordered CaseSpec edit transactions."""

from __future__ import annotations

import difflib
import hashlib
import json
import re
import secrets
import tempfile
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing_extensions import override
from pydantic import ValidationError

from . import genkey_text
from .case_changes import ChangeProofError, ValueChange, changed_values, listed_changes
from .case_linked_values import carry_positions, same_as_written, with_written_intervals
from .case_companion import CompanionVerificationError, verify_pvt_companion
from .case_compiler import CaseCompileError, compile_case_spec, render_case_spec
from .case_compiler_toolkit import validator_count, validator_errors, validator_warnings
from .case_spec import CaseSpec, normalize_case_spec
from .case_spec_recovery import UnsupportedSourceError, recover_case_spec
from .case_spec_validation import JsonValue
from .case_transaction_apply import UnknownTargetError, UnsupportedEditError, apply_operation
from .case_transaction_models import (
    SetCaseValue,
    SetIntegration,
    SetPipeElevation,
    SetPipeGeometry,
    SetPipeLength,
    SetPipeRoughness,
    SetPipeSections,
    BackupReceipt,
    RollbackReceipt,
    SemanticDiff,
    Snapshot,
    TransactionFailure,
    TransactionIssue,
    TransactionPlan,
    TransactionResult,
    ValidationReceipt,
    parse_operation,
)
from .owner_edit_proof import prove_owner_edit
from .owner_case_values import apply_owner_case_value
from .owner_end_time import apply_owner_end_time
from .owner_pipe_length import OwnerEditError, apply_owner_pipe_length
from .owner_pipe_elevation import apply_owner_pipe_elevation
from .owner_pipe_values import apply_owner_pipe_value
from .case_transaction_store import PublishTransaction, load_transaction, persist_transaction

_HASH = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True, slots=True)
class StaleSourceError(RuntimeError):
    expected: str
    actual: str

    @override
    def __str__(self) -> str:
        return "The source hash is stale; refresh the case before editing."


@dataclass(frozen=True, slots=True)
class UnsafeSourceError(RuntimeError):
    reason: str

    @override
    def __str__(self) -> str:
        return self.reason


def _canonical_bytes(spec: CaseSpec) -> bytes:
    # An absent initial_conditions, or no PID loops, stays out so specs written before the field keep their hash.
    exclude = {name for name, empty in (("initial_conditions", spec.initial_conditions is None),
                                        ("controllers", not spec.controllers)) if empty}
    return spec.model_dump_json(by_alias=True, exclude=exclude or None).encode("utf-8")


def case_spec_hash(raw: Mapping[str, JsonValue] | CaseSpec) -> str:
    """Return the canonical content identity used for source-free builds."""
    spec = raw if isinstance(raw, CaseSpec) else normalize_case_spec(raw)
    return hashlib.sha256(_canonical_bytes(spec)).hexdigest()


def _safe_source(source: Path, workspace_root: Path) -> Path:
    root_input = workspace_root.expanduser()
    source_input = source.expanduser()
    if root_input.is_symlink() or source_input.is_symlink():
        raise UnsafeSourceError("Transaction source paths cannot be symlinks.")
    root = root_input.resolve()
    candidate = source_input.resolve()
    try:
        _ = candidate.relative_to(root)
    except ValueError as exc:
        raise UnsafeSourceError("Transaction source leaves the workspace.") from exc
    if candidate.suffix.casefold() != ".genkey" or not candidate.is_file():
        raise UnsafeSourceError("Transaction source must be a contained regular GENKEY.")
    return candidate


def _snapshot(spec: CaseSpec, index: int, previous: str | None) -> Snapshot:
    return Snapshot(index=index, spec_hash=case_spec_hash(spec), previous_hash=previous)


_FIELD = re.compile(r"[a-z][a-z0-9_]{0,40}")


def _grammar_message(exc: ValidationError) -> str:
    """Why an operation was refused, naming only fields of the grammar, never caller text."""
    first = exc.errors()[0]
    if first["type"] == "extra_forbidden":
        reason = "unknown field"
    elif first["type"] == "union_tag_invalid":
        reason = "unknown op"
    elif first["type"] == "union_tag_not_found":
        reason = "missing op"
    else:
        fields = [str(part) for part in first["loc"][1:] if _FIELD.fullmatch(str(part))]
        reason = f"{'.'.join(fields) or 'value'}: {first['msg'][:80]}"
    return f"Operation is outside the closed edit grammar: {reason}."


def _failure(
    transaction_id: str, source_hash: str, snapshots: list[Snapshot], step: int,
    code: str, message: str, evidence: str,
) -> TransactionFailure:
    return TransactionFailure(
        transaction_id, source_hash, tuple(snapshots), step,
        (TransactionIssue(code, message, evidence[:160]),),
    )


def _compiles_to(spec: CaseSpec, content: bytes) -> bool:
    """True when the compiled bytes, read again, hold the reviewed values and nothing else."""
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "compiled.genkey"
        path.write_bytes(content)
        try:
            return same_as_written(recover_case_spec(path), spec)
        except UnsupportedSourceError:
            return False


def plan_case_edits(
    base_spec: Mapping[str, JsonValue] | CaseSpec,
    operations: Sequence[Mapping[str, JsonValue]],
    *,
    expected_hash: str,
    owner_source: Path | None = None,
    workspace_root: Path | None = None,
    context_generation: int = 0,
    pending_companion: str | None = None,
) -> TransactionResult:
    """Apply ordered typed edits, validate once at the end, and persist success.

    ``pending_companion`` names the .tab that an approved plan step will create; see
    ``verify_pvt_companion``. Publishing checks the table again.
    """
    if len(operations) > 20:
        raise UnsafeSourceError("A transaction accepts at most 20 operations.")
    base = base_spec if isinstance(base_spec, CaseSpec) else normalize_case_spec(base_spec)
    source = None
    owner_probe: Path | None = None
    backup_bytes = _canonical_bytes(base)
    actual_hash = case_spec_hash(base)
    if owner_source is not None:
        if workspace_root is None:
            raise UnsafeSourceError("Owner-backed transactions require a workspace root.")
        source = _safe_source(owner_source, workspace_root)
        backup_bytes = source.read_bytes()
        actual_hash = hashlib.sha256(backup_bytes).hexdigest()
    else:
        if workspace_root is None or workspace_root.is_symlink():
            raise UnsafeSourceError(
                "Source-free transactions require a non-symlink workspace root."
            )
        root = workspace_root.expanduser().resolve()
        if not root.is_dir():
            raise UnsafeSourceError("Transaction workspace root does not exist.")
        owner_probe = root / ".casespec-owner.genkey"
        try:
            # Existence and containment only; the fluid label is checked against the
            # final spec below, because edits may change it.
            _ = verify_pvt_companion(owner_probe, base.pvt_reference, pending=pending_companion)
        except CompanionVerificationError as exc:
            raise UnsafeSourceError(str(exc)) from exc
    if _HASH.fullmatch(expected_hash) is None or expected_hash != actual_hash:
        raise StaleSourceError(expected_hash, actual_hash)
    transaction_id = secrets.token_hex(16)
    snapshots = [
        Snapshot(0, actual_hash, None)
        if source is not None
        else _snapshot(base, 0, None)
    ]
    semantic_diff: list[SemanticDiff] = []
    # An existing file states its output intervals; a draft may still let them follow the end time.
    working = with_written_intervals(base) if source is not None else base
    for index, raw in enumerate(operations):
        try:
            operation = parse_operation(dict(raw))
        except ValidationError as exc:
            evidence = json.dumps(raw, ensure_ascii=False, sort_keys=True)
            return _failure(transaction_id, actual_hash, snapshots, index, "unsupported_operation", _grammar_message(exc), evidence)
        try:
            previous = working
            working, change = apply_operation(previous, operation)
            linked: tuple[SemanticDiff, ...] = ()
            if isinstance(operation, SetPipeSections):
                working, linked = carry_positions(previous, working, operation)
        except UnknownTargetError as exc:
            return _failure(transaction_id, actual_hash, snapshots, index, "unknown_target", str(exc), operation.model_dump_json())
        except UnsupportedEditError as exc:
            return _failure(transaction_id, actual_hash, snapshots, index, "unsupported_operation", str(exc), operation.model_dump_json())
        semantic_diff += [change, *linked]
        snapshots.append(_snapshot(working, index + 1, snapshots[-1].spec_hash))
    try:
        final = normalize_case_spec(working.model_dump(mode="json", by_alias=True))
        if owner_probe is not None:
            _ = verify_pvt_companion(
                owner_probe, final.pvt_reference, final.fluid_label, pending=pending_companion
            )
        compiled = compile_case_spec(final, owner_source=source, pending_companion=pending_companion)
    except ValidationError as exc:
        details = exc.errors()
        kind = str(details[0].get("type", "")) if details else ""
        evidence = f"{kind}: {exc}" if kind else str(exc)
        return _failure(transaction_id, actual_hash, snapshots, len(operations), "final_validation_failed", "The complete edit set is not a valid CaseSpec.", evidence)
    except (CaseCompileError, CompanionVerificationError) as exc:
        return _failure(transaction_id, actual_hash, snapshots, len(operations), "compile_validation_failed", str(exc), type(exc).__name__)
    if source is not None and hashlib.sha256(source.read_bytes()).hexdigest() != actual_hash:
        raise StaleSourceError(actual_hash, hashlib.sha256(source.read_bytes()).hexdigest())
    if source is not None and not _compiles_to(final, compiled.compiled_bytes):
        return _failure(
            transaction_id, actual_hash, snapshots, len(operations), "unproven_change",
            "The compiled case does not read back as the reviewed values.", "",
        )
    base_text = render_case_spec(base).decode("utf-8")
    before_text = base_text.splitlines()
    after_text = compiled.text.splitlines()
    text_diff = tuple(difflib.unified_diff(before_text, after_text, fromfile="source", tofile="working", lineterm=""))
    working_hash = case_spec_hash(final)
    transaction_payload = json.dumps({
        "source_hash": actual_hash,
        "working_hash": working_hash,
        "compiled_hash": compiled.sha256,
        "operations": [dict(operation) for operation in operations],
    }, sort_keys=True, separators=(",", ":")).encode("utf-8")
    validation = ValidationReceipt(
        compiled.validation.clean, compiled.validation.parser_clean,
        compiled.validation.validator_clean, compiled.validation.diagnostics,
        compiled.validation.warnings, compiled.validation.warning_count,
    )
    backup_hash = hashlib.sha256(backup_bytes).hexdigest()
    plan = TransactionPlan(
        transaction_id, hashlib.sha256(transaction_payload).hexdigest(), actual_hash,
        working_hash, compiled.sha256, compiled.compiled_bytes, tuple(snapshots),
        tuple(semantic_diff), text_diff, BackupReceipt(True, backup_hash), validation,
        RollbackReceipt(True, backup_hash, True),
        changes=listed_changes(base_text, compiled.text) if source is not None else (),
    )
    _ = persist_transaction(
        plan, source=source, backup_bytes=backup_bytes,
        context_generation=context_generation,
        # A loop setpoint is a pressure or a flow by what the loop measures, as the edit table shows it.
        # A grouped loop change (".values") carries the same unit for its setpoint field.
        change_units={
            f"controllers.{loop.label}.{part}": "Pa" if loop.measure.variable == "PT" else "kg/s"
            for loop in final.controllers
            for part in ("setpoint", "values")
        },
    )
    return plan


def reviewed_changes(stored: PublishTransaction) -> tuple[ValueChange, ...]:
    """Every value that differs between the reviewed source and the copy, read from the two stored
    files; a new case has no source and so no changes."""
    if stored.source is None:
        return ()
    before, after = (genkey_text.decode(path.read_bytes())[0] for path in (stored.backup, stored.compiled))
    try:
        return changed_values(before, after)
    except ChangeProofError:
        return listed_changes(before, after)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass(frozen=True, slots=True)
class ValidatorFindings:
    """What the validator says about one case. `errors` are whole `[RULE] message` lines."""

    errors: tuple[str, ...]
    warnings: tuple[str, ...]
    warning_count: int
    locations: tuple[str, ...] = ()
    finished: bool = True

    def added_to(self, before: ValidatorFindings) -> tuple[str, ...]:
        """The errors `before` does not have, compared by rule, location and count."""
        known = Counter(key for key, _ in before._keyed())
        added: list[str] = []
        for key, line in self._keyed():
            if known[key]:
                known[key] -= 1
            else:
                added.append(line)
        return tuple(added)

    def _keyed(self) -> list[tuple[tuple[str, str], str]]:
        locations = self.locations or ("",) * len(self.errors)
        return [((line.split("]", 1)[0], place), line) for line, place in zip(self.errors, locations, strict=True)]


def _validator_findings(content: bytes) -> ValidatorFindings:
    from . import genkey_static

    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "reviewed.genkey"
        path.write_bytes(content)
        result = genkey_static.run_tool("validator", [str(path)])
    errors = validator_errors(result.stdout)
    # Exit 0 without errors or exit 1 with them; anything else means the check itself did not finish.
    finished = result.exit_code == (1 if errors else 0)
    return ValidatorFindings(
        tuple(line for line, _ in errors), validator_warnings(result.stdout),
        validator_count(result.stdout, "WARNINGS"), tuple(place for _, place in errors), finished,
    )


def plan_owner_byte_edits(
    source: Path,
    operations: Sequence[Mapping[str, JsonValue]],
    *,
    expected_hash: str,
    workspace_root: Path,
    context_generation: int = 0,
) -> TransactionResult:
    """Apply closed edits to one owner GENKEY copy without recovering CaseSpec."""
    if len(operations) > 20:
        raise UnsafeSourceError("A transaction accepts at most 20 operations.")
    if not operations:
        contained = _safe_source(source, workspace_root)
        before_hash = _sha256_file(contained)
        if expected_hash != before_hash:
            raise StaleSourceError(expected_hash, before_hash)
        return _failure(
            secrets.token_hex(16), before_hash, [Snapshot(0, before_hash, None)], 0,
            "unsupported_operation", "A reviewed copy needs one closed edit.", "[]",
        )
    contained = _safe_source(source, workspace_root)
    before_hash = _sha256_file(contained)
    original = contained.read_bytes()
    if _sha256_file(contained) != before_hash or _HASH.fullmatch(expected_hash) is None:
        raise StaleSourceError(expected_hash, before_hash)
    if expected_hash != before_hash:
        raise StaleSourceError(expected_hash, before_hash)
    try:
        text, encoding = genkey_text.decode(original)
    except genkey_text.GenkeyTextError as exc:
        raise UnsafeSourceError(str(exc)) from exc
    before_text = text
    transaction_id = secrets.token_hex(16)
    snapshots = [Snapshot(0, before_hash, None)]
    semantic_diff: list[SemanticDiff] = []
    for index, raw in enumerate(operations):
        try:
            operation = parse_operation(dict(raw))
        except ValidationError as exc:
            evidence = json.dumps(raw, ensure_ascii=False, sort_keys=True)
            return _failure(
                transaction_id, before_hash, snapshots, index, "unsupported_operation",
                _grammar_message(exc), evidence,
            )
        previous = text
        try:
            if isinstance(operation, SetPipeLength):
                text, change = apply_owner_pipe_length(text, operation)
            elif isinstance(operation, SetPipeElevation):
                text, change = apply_owner_pipe_elevation(text, operation)
            elif isinstance(operation, (SetPipeGeometry, SetPipeRoughness)):
                text, change = apply_owner_pipe_value(text, operation)
            elif isinstance(operation, SetIntegration):
                text, change = apply_owner_end_time(text, operation)
            elif isinstance(operation, SetCaseValue):
                text, change = apply_owner_case_value(text, operation)
            else:
                raise OwnerEditError(
                    "unknown_target",
                    "Edit target does not exist on this owner GENKEY. Use set_case_value for a value the file writes.",
                )
            prove_owner_edit(previous, text, operation)
        except OwnerEditError as exc:
            return _failure(
                transaction_id, before_hash, snapshots, index, exc.code, str(exc), operation.model_dump_json(),
            )
        semantic_diff.append(change)
        revised_hash = hashlib.sha256(text.encode(encoding)).hexdigest()
        snapshots.append(Snapshot(index + 1, revised_hash, snapshots[-1].spec_hash))
    if _sha256_file(contained) != before_hash:
        raise StaleSourceError(before_hash, _sha256_file(contained))
    reviewed = text.encode(encoding)
    findings = _validator_findings(reviewed)
    source_findings = _validator_findings(original) if findings.errors else findings
    if not (findings.finished and source_findings.finished):
        return _failure(
            transaction_id, before_hash, snapshots, len(operations), "compile_validation_failed",
            "The case check did not finish, so the edited copy could not be judged.", "",
        )
    added = findings.added_to(source_findings)
    if added:
        more = f" (+{len(added) - 3} more)" if len(added) > 3 else ""
        return _failure(
            transaction_id, before_hash, snapshots, len(operations), "compile_validation_failed",
            f"The edit adds errors to the case: {' '.join(line[:128] for line in added[:3])}{more}",
            " ".join(line.split("]", 1)[0] + "]" for line in added),
        )
    compiled_hash = hashlib.sha256(reviewed).hexdigest()
    text_diff = tuple(difflib.unified_diff(
        before_text.splitlines(), text.splitlines(),
        fromfile="source", tofile="working", lineterm="",
    ))
    transaction_payload = json.dumps({
        "source_hash": before_hash,
        "working_hash": compiled_hash,
        "compiled_hash": compiled_hash,
        "operations": [dict(operation) for operation in operations],
    }, sort_keys=True, separators=(",", ":")).encode("utf-8")
    # Errors the source already had do not stop the edit; the receipt still names every one.
    validation = ValidationReceipt(
        True, True, not findings.errors, (), findings.warnings, findings.warning_count, findings.errors,
    )
    plan = TransactionPlan(
        transaction_id, hashlib.sha256(transaction_payload).hexdigest(), before_hash,
        compiled_hash, compiled_hash, reviewed, tuple(snapshots), tuple(semantic_diff),
        text_diff, BackupReceipt(True, before_hash), validation,
        RollbackReceipt(True, before_hash, True), changes=changed_values(before_text, text),
    )
    try:
        _ = contained.relative_to(workspace_root.expanduser().resolve())
    except ValueError as exc:
        raise UnsafeSourceError("Transaction source leaves the workspace.") from exc
    _ = persist_transaction(
        plan, source=contained, backup_bytes=original, context_generation=context_generation,
    )
    return plan


def plan_case_edits_from_source(
    source: Path,
    operations: Sequence[Mapping[str, JsonValue]],
    *,
    expected_hash: str,
    workspace_root: Path,
    context_generation: int = 0,
) -> TransactionResult:
    """Recover a trusted compiler artifact, then plan without model-resupplied state."""
    contained = _safe_source(source, workspace_root)
    try:
        base_spec = recover_case_spec(contained)
    except UnsupportedSourceError as exc:
        if exc.rebuild:
            raise
        # Not made by the app, or made by it and changed by hand since: its own text is edited.
        return plan_owner_byte_edits(
            contained,
            operations,
            expected_hash=expected_hash,
            workspace_root=workspace_root,
            context_generation=context_generation,
        )
    return plan_case_edits(
        base_spec,
        operations,
        expected_hash=expected_hash,
        owner_source=contained,
        workspace_root=workspace_root,
        context_generation=context_generation,
    )


__all__ = [
    "PublishTransaction", "StaleSourceError", "TransactionResult",
    "UnsupportedSourceError", "UnsafeSourceError", "case_spec_hash",
    "load_transaction", "plan_case_edits", "plan_case_edits_from_source",
]
