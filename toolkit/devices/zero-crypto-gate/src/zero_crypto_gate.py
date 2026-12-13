#!/usr/bin/env python3
"""Z7 typed-ref domains and five-layer zero-cryptography gate.

The module is deliberately independent of production packages.  It reads only
paths declared by a target manifest, a dependency list, and an optional frozen
artifact inventory, follows explicit local import edges, and emits
machine-readable results.  It never computes a digest and never treats an
opaque reference as proof of authenticity.
"""

from __future__ import annotations

import argparse
import ast
import base64
import binascii
import json
import re
import sqlite3
import sys
import tempfile
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Iterable, Mapping, Protocol, Sequence
import desk_wake as _wake

try:
    import tomllib
except ImportError:  # pragma: no cover - Python 3.11+ is required for TOML.
    tomllib = None  # type: ignore[assignment]


TOOL_NAME = "zero-crypto-gate"
LAYER_ORDER = (
    "imports",
    "digest_fields_and_calls",
    "secret_materials",
    "dynamic_imports",
    "ref_scope",
)
LAYER_OK_CODES = {
    "imports": "Z7_IMPORT_OK",
    "digest_fields_and_calls": "Z7_DIGEST_OK",
    "secret_materials": "Z7_SECRET_MATERIAL_OK",
    "dynamic_imports": "Z7_DYNAMIC_IMPORT_OK",
    "ref_scope": "Z7_REF_SCOPE_OK",
}


class RefKind(str, Enum):
    PACKAGE = "package_ref"
    INVENTORY = "inventory_ref"
    CHECKPOINT = "checkpoint_ref"


REF_SCOPES = {
    RefKind.PACKAGE: "single_reconcile_request",
    RefKind.INVENTORY: "single_reconcile_request",
    RefKind.CHECKPOINT: "single_i1_device_database",
}
DEFAULT_REF_POLICY: dict[str, Any] = {
    "package_ref": "single_reconcile_request",
    "inventory_ref": "single_reconcile_request",
    "checkpoint_ref": "single_i1_device_database",
    "digest_mode": "forbidden",
    "sha_mode": "forbidden",
    "global_ref_uniqueness": False,
    "opaque_ref_fields": ["kind", "copy", "source", "device"],
}

BANNED_MODULE_ROOTS = frozenset(
    {
        "_hashlib",
        "_hmac",
        "_ssl",
        "argon2",
        "bcrypt",
        "Crypto",
        "Cryptodome",
        "cryptography",
        "hashlib",
        "hmac",
        "jwcrypto",
        "jwt",
        "keyring",
        "nacl",
        "OpenSSL",
        "passlib",
        "secretstorage",
        "secrets",
        "ssl",
    }
)
BANNED_LOCAL_ROOTS = frozenset(
    {"guard", "ledgerdb", "model_snapshot", "page_ledger", "runtime", "sihruntime"}
)
BANNED_DISTRIBUTIONS = frozenset(
    {
        "argon2cffi",
        "bcrypt",
        "cryptography",
        "jwcrypto",
        "keyring",
        "nacl",
        "passlib",
        "pycryptodome",
        "pycryptodomex",
        "pyjwt",
        "pynacl",
        "pyopenssl",
        "secretstorage",
    }
)
BANNED_CALL_PREFIXES = (
    "Crypto.Cipher.",
    "Crypto.Hash.",
    "Crypto.PublicKey.",
    "Crypto.Signature.",
    "hashlib.new",
    "hmac.compare_digest",
    "hmac.new",
    "jwt.decode",
    "jwt.encode",
    "keyring.",
    "nacl.public.",
    "nacl.signing.",
    "ssl.SSLContext",
)
BANNED_CLI_RE = re.compile(
    r"(?:^|[\s;&|])(?:openssl|sha256sum|shasum|md5|gpg|age|sops|vault|certutil)(?:\s|$)",
    re.IGNORECASE,
)
SHA_VALUE_RE = re.compile(
    r"^(?:md2|md4|md5|sha1|sha224|sha256|sha384|sha512|sha512224|sha512256|"
    r"sha3224|sha3256|sha3384|sha3512|blake2b|blake2s)$",
    re.IGNORECASE,
)
PEM_RE = re.compile(r"-----BEGIN [A-Z0-9 ]*(?:PRIVATE KEY|CERTIFICATE)-----")
JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b")
SECRET_FIELD_NAMES = frozenset(
    {
        "certificate",
        "certificatechain",
        "certchain",
        "ciphertext",
        "credential",
        "encryptedpayload",
        "keyring",
        "nonce",
        "privatekey",
        "publickey",
        "secret",
        "signature",
        "signaturebytes",
        "signed",
        "signedassertion",
        "token",
    }
)
SHA_DEFAULT_KEYS = frozenset(
    {"algorithm", "default", "digestalgorithm", "hashalgorithm", "signaturealgorithm"}
)
REF_SCOPE_KEYS = {
    "packagerefscope": REF_SCOPES[RefKind.PACKAGE],
    "inventoryrefscope": REF_SCOPES[RefKind.INVENTORY],
    "checkpointrefscope": REF_SCOPES[RefKind.CHECKPOINT],
    "xpackagerefscope": REF_SCOPES[RefKind.PACKAGE],
    "xinventoryrefscope": REF_SCOPES[RefKind.INVENTORY],
    "xcheckpointrefscope": REF_SCOPES[RefKind.CHECKPOINT],
}
DIGEST_POLICY_KEYS = frozenset({"digestmode", "xdigestmode"})
KNOWN_REF_SCOPE_VALUES = frozenset(
    {
        "singlereconcilerequest",
        "singlei1devicedatabase",
        "global",
        "globalunique",
        "crossrestart",
        "crossreplica",
    }
)


def _normalise(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.lower())


def _nonempty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value)


def _module_root(module: str) -> str:
    return module.split(".", 1)[0]


def _banned_module(module: str) -> bool:
    return _module_root(module) in BANNED_MODULE_ROOTS


def _banned_distribution(name: str) -> bool:
    return _normalise(name) in BANNED_DISTRIBUTIONS


def _distribution_for_import(module: str) -> str:
    return {"PIL": "Pillow", "yaml": "PyYAML"}.get(module, module)


def _banned_digest_field(name: str) -> bool:
    normalised = _normalise(name)
    if "digest" in normalised or "checksum" in normalised:
        return True
    if normalised in {"hash", "hashvalue"} or normalised.endswith("hash"):
        return True
    if normalised.startswith("hashvalue"):
        return True
    return bool(SHA_VALUE_RE.fullmatch(normalised))


def _banned_secret_field(name: str) -> bool:
    return _normalise(name) in SECRET_FIELD_NAMES


def _sha_value(value: Any) -> bool:
    return isinstance(value, str) and bool(SHA_VALUE_RE.fullmatch(_normalise(value)))


def _dotted_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _dotted_name(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    return ""


def _static_string(node: ast.AST | None) -> str | None:
    """Resolve constant strings and constant concatenation without executing code."""

    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _static_string(node.left)
        right = _static_string(node.right)
        if left is not None and right is not None:
            return left + right
    if isinstance(node, ast.JoinedStr):
        parts: list[str] = []
        for value in node.values:
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                parts.append(value.value)
            elif isinstance(value, ast.FormattedValue):
                return None
            else:
                return None
        return "".join(parts)
    return None


def _target_names(node: ast.AST) -> Iterable[str]:
    if isinstance(node, ast.Name):
        yield node.id
    elif isinstance(node, ast.Attribute):
        yield node.attr
    elif isinstance(node, (ast.Tuple, ast.List)):
        for item in node.elts:
            yield from _target_names(item)


def _call_argument(node: ast.Call, index: int, keyword_names: Sequence[str]) -> ast.AST | None:
    if len(node.args) > index:
        return node.args[index]
    for keyword in node.keywords:
        if keyword.arg in keyword_names:
            return keyword.value
    return None


class RefInputError(ValueError):
    def __init__(self, reason_code: str, detail: str):
        super().__init__(detail)
        self.reason_code = reason_code
        self.detail = detail


class GateConfigError(ValueError):
    def __init__(self, detail: str, reason_code: str = "Z7_MANIFEST_INVALID"):
        super().__init__(detail)
        self.reason_code = reason_code


@dataclass(frozen=True)
class OpaqueRef:
    """Typed ordinary reference; never an authenticity or integrity proof."""

    kind: RefKind
    copy: str
    source: str
    device: str | None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, RefKind):
            try:
                object.__setattr__(self, "kind", RefKind(self.kind))
            except (TypeError, ValueError) as exc:
                raise RefInputError("INVALID_REF_KIND", "kind must be a declared RefKind") from exc
        if not _nonempty_string(self.copy):
            raise RefInputError("INVALID_OPAQUE_REF", "copy must be a non-empty string")
        if not _nonempty_string(self.source):
            raise RefInputError("INVALID_OPAQUE_REF", "source must be a non-empty string")
        if self.kind is RefKind.CHECKPOINT and not _nonempty_string(self.device):
            raise RefInputError("REF_DEVICE_REQUIRED", "checkpoint_ref requires an explicit device")
        if self.device is not None and not _nonempty_string(self.device):
            raise RefInputError("INVALID_OPAQUE_REF", "device must be null or a non-empty string")

    @property
    def scope(self) -> str:
        return REF_SCOPES[self.kind]

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind.value,
            "copy": self.copy,
            "source": self.source,
            "device": self.device,
        }

    def canonical_bytes(self) -> bytes:
        return json.dumps(
            self.to_dict(),
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "OpaqueRef":
        if not isinstance(value, Mapping):
            raise RefInputError("INVALID_OPAQUE_REF", "ref must be an object")
        expected = {"kind", "copy", "source", "device"}
        actual = set(value)
        if actual != expected:
            missing = sorted(expected - actual)
            unknown = sorted(actual - expected)
            raise RefInputError(
                "INVALID_OPAQUE_REF",
                f"ref fields mismatch; missing={missing}, unknown={unknown}",
            )
        return cls(
            kind=value["kind"],
            copy=value["copy"],
            source=value["source"],
            device=value["device"],
        )


@dataclass(frozen=True)
class RefObservation:
    ref: OpaqueRef
    content_bytes: bytes

    def __post_init__(self) -> None:
        if not isinstance(self.ref, OpaqueRef):
            raise RefInputError("INVALID_OPAQUE_REF", "ref must be an OpaqueRef")
        if not isinstance(self.content_bytes, bytes):
            raise RefInputError("INVALID_REF_CONTENT", "content_bytes must be immutable bytes")


@dataclass(frozen=True)
class CheckpointResult:
    accepted: bool
    created: bool
    reason_code: str
    detail: str


class CheckpointStore(Protocol):
    """Persistent authority for one device database's checkpoint refs."""

    def checkpoint(self, ref: OpaqueRef, content_bytes: bytes) -> CheckpointResult:
        ...


class SqliteCheckpointStore:
    """Small stdlib-only persistent store used by the gate and contract tests."""

    def __init__(self, path: Path):
        self.path = Path(path)

    def checkpoint(self, ref: OpaqueRef, content_bytes: bytes) -> CheckpointResult:
        if ref.kind is not RefKind.CHECKPOINT:
            raise RefInputError("REF_SCOPE_VIOLATION", "only checkpoint_ref may use the checkpoint store")
        if not isinstance(content_bytes, bytes):
            raise RefInputError("INVALID_REF_CONTENT", "content_bytes must be immutable bytes")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path)
        try:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS checkpoint_refs ("
                "device_id TEXT NOT NULL, "
                "ref_bytes BLOB NOT NULL, "
                "content_bytes BLOB NOT NULL, "
                "PRIMARY KEY (device_id, ref_bytes))"
            )
            connection.commit()
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT content_bytes FROM checkpoint_refs WHERE device_id=? AND ref_bytes=?",
                (ref.device, ref.canonical_bytes()),
            ).fetchone()
            if row is None:
                connection.execute(
                    "INSERT INTO checkpoint_refs (device_id, ref_bytes, content_bytes) VALUES (?, ?, ?)",
                    (ref.device, ref.canonical_bytes(), content_bytes),
                )
                connection.commit()
                return CheckpointResult(True, True, "CHECKPOINT_CREATED", "checkpoint ref persisted")
            if bytes(row[0]) == content_bytes:
                connection.commit()
                return CheckpointResult(
                    True,
                    False,
                    "CHECKPOINT_REPLAY_IDEMPOTENT",
                    "same checkpoint ref and bytes; first record retained",
                )
            connection.commit()
            return CheckpointResult(
                False,
                False,
                "REF_CONTENT_CONFLICT",
                "same checkpoint ref has different bytes in this device database",
            )
        except sqlite3.Error as exc:
            connection.rollback()
            raise RefInputError("CHECKPOINT_STORE_ERROR", f"checkpoint store failed: {exc}") from exc
        finally:
            connection.close()


@dataclass(frozen=True)
class RefFinding:
    reason_code: str
    ref_kind: RefKind
    ref: OpaqueRef
    scope: str
    observation_indexes: tuple[int, ...]
    detail: str


@dataclass(frozen=True)
class RefConflictResult:
    ok: bool
    reason_code: str
    state: str
    freeze_required: bool
    clean_report_allowed: bool
    findings: tuple[RefFinding, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool": TOOL_NAME,
            "operation": "ref-conflicts",
            "status": "ok" if self.ok else "conflict",
            "ok": self.ok,
            "reason_code": self.reason_code,
            "state": self.state,
            "freeze_required": self.freeze_required,
            "clean_report_allowed": self.clean_report_allowed,
            "ref_scope": "typed_ref_domains",
            "ref_scopes": {kind.value: scope for kind, scope in REF_SCOPES.items()},
            "ref_identity": "opaque_kind_copy_source_device",
            "ref_is_authenticity_proof": False,
            "digest_mode": "forbidden",
            "findings": [
                {
                    "reason_code": item.reason_code,
                    "ref_kind": item.ref_kind.value,
                    "ref": item.ref.to_dict(),
                    "scope": item.scope,
                    "observation_indexes": list(item.observation_indexes),
                    "detail": item.detail,
                }
                for item in self.findings
            ],
        }


def check_ref_conflicts(
    observations: Iterable[RefObservation],
    checkpoint_store: CheckpointStore | None = None,
) -> RefConflictResult:
    """Check package/inventory per request and checkpoints through persistent storage."""

    items = tuple(observations)
    if any(item.ref.kind is RefKind.CHECKPOINT for item in items) and checkpoint_store is None:
        raise RefInputError(
            "CHECKPOINT_STORE_REQUIRED",
            "checkpoint_ref conflicts require the persistent device store interface",
        )

    findings: list[RefFinding] = []
    duplicate_seen = False
    request_groups: dict[tuple[RefKind, bytes], list[tuple[int, RefObservation]]] = {}
    for index, item in enumerate(items):
        if item.ref.kind is RefKind.CHECKPOINT:
            assert checkpoint_store is not None
            result = checkpoint_store.checkpoint(item.ref, item.content_bytes)
            if not result.accepted:
                findings.append(
                    RefFinding(
                        reason_code="REF_CONTENT_CONFLICT",
                        ref_kind=item.ref.kind,
                        ref=item.ref,
                        scope=item.ref.scope,
                        observation_indexes=(index,),
                        detail=result.detail,
                    )
                )
            elif not result.created:
                duplicate_seen = True
            continue
        request_groups.setdefault((item.ref.kind, item.ref.canonical_bytes()), []).append((index, item))

    for (kind, _ref_bytes), entries in request_groups.items():
        first_index, first = entries[0]
        different = [entry for entry in entries[1:] if entry[1].content_bytes != first.content_bytes]
        if different:
            findings.append(
                RefFinding(
                    reason_code="REF_CONTENT_CONFLICT",
                    ref_kind=kind,
                    ref=first.ref,
                    scope=first.ref.scope,
                    observation_indexes=tuple([first_index] + [entry[0] for entry in different]),
                    detail="same opaque ref has different actual content bytes in this request",
                )
            )
        elif len(entries) > 1:
            duplicate_seen = True

    if findings:
        return RefConflictResult(False, "REF_CONTENT_CONFLICT", "INCOMPLETE_PACKAGE", True, False, tuple(findings))
    return RefConflictResult(
        True,
        "DUPLICATE_REFERENCE" if duplicate_seen else "REF_SCOPE_OK",
        "REQUEST_LOCAL_RESULT",
        False,
        True,
        (),
    )


def validate_ref_policy(policy: Mapping[str, Any]) -> None:
    if not isinstance(policy, Mapping):
        raise RefInputError("REF_SCOPE_VIOLATION", "ref policy must be an object")
    if set(policy) != set(DEFAULT_REF_POLICY):
        raise RefInputError("REF_SCOPE_VIOLATION", "ref policy fields do not match the frozen Z7 policy")
    for key in ("package_ref", "inventory_ref", "checkpoint_ref"):
        if policy[key] != DEFAULT_REF_POLICY[key]:
            raise RefInputError("REF_SCOPE_VIOLATION", f"{key} scope is mixed or incorrect")
    for key in ("digest_mode", "sha_mode"):
        if policy[key] != "forbidden":
            raise RefInputError("Z7_SHA_UNAUTHORIZED", f"{key} must remain forbidden")
    if policy["global_ref_uniqueness"] is not False:
        raise RefInputError("REF_SCOPE_VIOLATION", "global ref uniqueness is not promised")
    fields = policy["opaque_ref_fields"]
    if not isinstance(fields, (list, tuple)) or list(fields) != DEFAULT_REF_POLICY["opaque_ref_fields"]:
        raise RefInputError("REF_SCOPE_VIOLATION", "opaque ref fields must be kind/copy/source/device")


@dataclass(frozen=True)
class GateFinding:
    reason_code: str
    path: str
    line: int | None
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "reason_code": self.reason_code,
            "path": self.path,
            "line": self.line,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class TargetSpec:
    id: str
    path: str


@dataclass(frozen=True)
class GateConfig:
    repo_root: Path
    targets: tuple[TargetSpec, ...]
    dependency_roots: tuple[Path, ...] = ()
    dependency_manifests: tuple[Path, ...] = ()
    schema_files: tuple[Path, ...] = ()
    golden_files: tuple[Path, ...] = ()
    allowed_local_edges: tuple[tuple[str, str], ...] = ()
    distributions: tuple[str, ...] = ()
    stdlib_only: bool = True
    ref_policy: Mapping[str, Any] = field(default_factory=lambda: dict(DEFAULT_REF_POLICY))
    secret_guard_data_files: tuple[Path, ...] = ()

    def __post_init__(self) -> None:
        if not self.targets:
            raise GateConfigError("at least one target is required", "Z7_MANIFEST_INCOMPLETE")
        for edge in self.allowed_local_edges:
            if len(edge) != 2 or not all(edge):
                raise GateConfigError("allowed local edges must be (from, to) pairs")


@dataclass(frozen=True)
class LayerResult:
    name: str
    ok: bool
    reason_code: str
    findings: tuple[GateFinding, ...]
    counts: dict[str, int]

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "status": "ok" if self.ok else "violation",
            "ok": self.ok,
            "reason_code": self.reason_code,
            "counts": self.counts,
            "findings": [item.to_dict() for item in self.findings],
        }


@dataclass(frozen=True)
class LayeredGateResult:
    layers: tuple[LayerResult, ...]
    counts: dict[str, int]

    @property
    def ok(self) -> bool:
        return all(layer.ok for layer in self.layers)

    @property
    def reason_code(self) -> str:
        for layer in self.layers:
            if not layer.ok:
                return layer.reason_code
        return "Z7_GATE_OK"

    @property
    def findings(self) -> tuple[GateFinding, ...]:
        return tuple(finding for layer in self.layers for finding in layer.findings)

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool": "run-zero-crypto-gate",
            "schema_version": "z7-gate-result/v1",
            "status": "ok" if self.ok else "violation",
            "ok": self.ok,
            "reason_code": self.reason_code,
            "sha_mode": "forbidden",
            "digest_mode": "forbidden",
            "layer_order": list(LAYER_ORDER),
            "layers": [layer.to_dict() for layer in self.layers],
            "counts": self.counts,
            "findings": [finding.to_dict() for finding in self.findings],
        }


@dataclass(frozen=True)
class SourceUnit:
    path: Path
    label: str
    tree: ast.Module
    text: str


@dataclass
class ScanContext:
    local_edges: set[tuple[str, str]] = field(default_factory=set)
    external_imports: set[str] = field(default_factory=set)
    imports_checked: int = 0
    declared_distributions: set[str] = field(default_factory=set)


def _resolve_path(base: Path, value: str | Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else base / path


def _load_json_object(path: Path, label: str) -> dict[str, Any]:
    if not path.is_file():
        raise GateConfigError(f"{label} does not exist: {path}", f"Z7_{label.upper().replace(' ', '_')}_MISSING")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise GateConfigError(f"cannot read {label}: {exc}") from exc
    if not isinstance(raw, dict):
        raise GateConfigError(f"{label} must be a JSON object")
    return raw


def _require_fields(raw: Mapping[str, Any], required: set[str], label: str) -> None:
    missing = sorted(required - set(raw))
    if missing:
        raise GateConfigError(f"{label} missing fields: {missing}", "Z7_MANIFEST_INCOMPLETE")


def _reject_unknown(raw: Mapping[str, Any], allowed: set[str], label: str) -> None:
    unknown = sorted(set(raw) - allowed)
    if unknown:
        raise GateConfigError(f"{label} has unknown fields: {unknown}")


def _string_list(value: Any, field_name: str) -> tuple[str, ...]:
    if not isinstance(value, list) or any(not _nonempty_string(item) for item in value):
        raise GateConfigError(f"{field_name} must be a list of non-empty strings", "Z7_MANIFEST_INVALID")
    return tuple(value)


def _resolved_path_list(repo_root: Path, values: tuple[str, ...], field_name: str) -> tuple[Path, ...]:
    paths = tuple(_resolve_path(repo_root, item).resolve() for item in values)
    if len(paths) != len(set(paths)):
        raise GateConfigError(f"{field_name} contains duplicate paths", "Z7_MANIFEST_INVALID")
    return paths


def _validate_artifact_inventory(config: GateConfig, inventory_path: Path) -> None:
    raw = _load_json_object(Path(inventory_path), "artifact inventory")
    required = {"schema_version", "schema_files", "golden_files"}
    _require_fields(raw, required, "artifact inventory")
    _reject_unknown(raw, required, "artifact inventory")
    if raw["schema_version"] != "z7-artifact-inventory/v1":
        raise GateConfigError("unsupported artifact inventory schema_version")

    expected_schema = set(
        _resolved_path_list(
            config.repo_root,
            _string_list(raw["schema_files"], "artifact inventory schema_files"),
            "artifact inventory schema_files",
        )
    )
    expected_golden = set(
        _resolved_path_list(
            config.repo_root,
            _string_list(raw["golden_files"], "artifact inventory golden_files"),
            "artifact inventory golden_files",
        )
    )
    actual_schema = set(config.schema_files)
    actual_golden = set(config.golden_files)
    missing = sorted(str(path) for path in (expected_schema - actual_schema) | (expected_golden - actual_golden))
    unexpected = sorted(str(path) for path in (actual_schema - expected_schema) | (actual_golden - expected_golden))
    if missing or unexpected:
        raise GateConfigError(
            f"schema/golden coverage differs from frozen inventory; missing={missing}, unexpected={unexpected}",
            "Z7_ARTIFACT_COVERAGE_INCOMPLETE",
        )


def load_gate_config(
    target_manifest_path: Path,
    dependency_list_path: Path,
    artifact_inventory_path: Path | None = None,
) -> GateConfig:
    target_path = Path(target_manifest_path).resolve()
    dependency_path = Path(dependency_list_path).resolve()
    target_raw = _load_json_object(target_path, "target manifest")
    dependency_raw = _load_json_object(dependency_path, "dependency list")

    target_allowed = {
        "schema_version",
        "repo_root",
        "targets",
        "schema_files",
        "golden_files",
        "allowed_local_edges",
        "ref_policy",
        "secret_guard_data_files",
    }
    target_required = {"schema_version", "repo_root", "targets", "allowed_local_edges", "ref_policy"}
    _require_fields(target_raw, target_required, "target manifest")
    _reject_unknown(target_raw, target_allowed, "target manifest")
    if target_raw["schema_version"] != "z7-target-manifest/v1":
        raise GateConfigError("unsupported target manifest schema_version")

    dependency_allowed = {
        "schema_version",
        "repo_root",
        "dependency_roots",
        "dependency_manifests",
        "distributions",
        "stdlib_only",
    }
    dependency_required = set(dependency_allowed)
    _require_fields(dependency_raw, dependency_required, "dependency list")
    _reject_unknown(dependency_raw, dependency_allowed, "dependency list")
    if dependency_raw["schema_version"] != "z7-dependency-list/v1":
        raise GateConfigError("unsupported dependency list schema_version")

    if not _nonempty_string(target_raw["repo_root"]) or not _nonempty_string(dependency_raw["repo_root"]):
        raise GateConfigError("repo_root must be a non-empty string")
    repo_root = (target_path.parent / target_raw["repo_root"]).resolve()
    dependency_root = (dependency_path.parent / dependency_raw["repo_root"]).resolve()
    if repo_root != dependency_root:
        raise GateConfigError("target manifest and dependency list disagree on repo_root")
    if not repo_root.is_dir():
        raise GateConfigError(f"repo_root does not exist: {repo_root}", "Z7_TARGET_MISSING")

    targets_raw = target_raw["targets"]
    if not isinstance(targets_raw, list) or not targets_raw:
        raise GateConfigError("targets must be a non-empty list", "Z7_MANIFEST_INCOMPLETE")
    targets: list[TargetSpec] = []
    seen_ids: set[str] = set()
    seen_paths: set[Path] = set()
    for index, item in enumerate(targets_raw):
        if not isinstance(item, dict) or set(item) != {"id", "path"}:
            raise GateConfigError(f"target {index} must contain exactly id and path")
        if not _nonempty_string(item["id"]) or not _nonempty_string(item["path"]):
            raise GateConfigError(f"target {index} id/path must be non-empty strings")
        if item["id"] in seen_ids:
            raise GateConfigError(f"duplicate target id: {item['id']}")
        resolved = _resolve_path(repo_root, item["path"]).resolve()
        if resolved in seen_paths:
            raise GateConfigError(f"duplicate target path: {item['path']}")
        seen_ids.add(item["id"])
        seen_paths.add(resolved)
        targets.append(TargetSpec(item["id"], item["path"]))

    edges_raw = target_raw["allowed_local_edges"]
    if not isinstance(edges_raw, list):
        raise GateConfigError("allowed_local_edges must be a list")
    edges: list[tuple[str, str]] = []
    for item in edges_raw:
        if not isinstance(item, list) or len(item) != 2 or any(not _nonempty_string(part) for part in item):
            raise GateConfigError("each allowed local edge must be [from, to]")
        edges.append((item[0], item[1]))

    if not isinstance(target_raw["ref_policy"], dict):
        raise GateConfigError("ref_policy must be an object", "Z7_MANIFEST_INCOMPLETE")
    if not isinstance(dependency_raw["stdlib_only"], bool):
        raise GateConfigError("stdlib_only must be a boolean")

    config = GateConfig(
        repo_root=repo_root,
        targets=tuple(targets),
        dependency_roots=tuple(
            _resolve_path(repo_root, item)
            for item in _string_list(dependency_raw["dependency_roots"], "dependency_roots")
        ),
        dependency_manifests=tuple(
            _resolve_path(repo_root, item)
            for item in _string_list(dependency_raw["dependency_manifests"], "dependency_manifests")
        ),
        schema_files=_resolved_path_list(
            repo_root,
            _string_list(target_raw.get("schema_files", []), "schema_files"),
            "schema_files",
        ),
        golden_files=_resolved_path_list(
            repo_root,
            _string_list(target_raw.get("golden_files", []), "golden_files"),
            "golden_files",
        ),
        allowed_local_edges=tuple(edges),
        distributions=_string_list(dependency_raw["distributions"], "distributions"),
        stdlib_only=dependency_raw["stdlib_only"],
        ref_policy=dict(target_raw["ref_policy"]),
        secret_guard_data_files=tuple(
            _resolve_path(repo_root, item)
            for item in _string_list(target_raw.get("secret_guard_data_files", []), "secret_guard_data_files")
        ),
    )
    if artifact_inventory_path is not None:
        _validate_artifact_inventory(config, Path(artifact_inventory_path))
    return config


def _python_files(target: Path) -> list[Path]:
    if target.is_file():
        return [target] if target.suffix == ".py" else []
    if not target.is_dir():
        raise GateConfigError(f"target does not exist: {target}", "Z7_TARGET_MISSING")
    return sorted(path for path in target.rglob("*.py") if path.is_file())


def _label_for_path(path: Path, dependency_roots: Sequence[Path]) -> str:
    for root in dependency_roots:
        try:
            relative = path.resolve().relative_to(root.resolve())
        except ValueError:
            continue
        if relative.parts:
            return relative.parts[0].removesuffix(".py")
    return path.stem if path.is_file() else path.name


def _resolve_local_module(module: str, dependency_roots: Sequence[Path]) -> tuple[str, Path] | None:
    top = _module_root(module)
    for root in dependency_roots:
        for candidate in (root / f"{top}.py", root / top / "__init__.py", root / top):
            if candidate.is_file() or candidate.is_dir():
                return top, candidate
    return None


def _effective_dependency_roots(config: GateConfig) -> tuple[Path, ...]:
    roots = tuple(_resolve_path(config.repo_root, root).resolve() for root in config.dependency_roots)
    if roots:
        return roots
    candidate = (config.repo_root.joinpath(_wake.rel("py_face"))).resolve()
    return (candidate,) if candidate.is_dir() else (config.repo_root.resolve(),)


def _requirement_name(requirement: str) -> str:
    match = re.match(r"\s*([A-Za-z0-9_.-]+)", requirement)
    return match.group(1) if match else ""


def _dependency_names_from_toml(value: Any) -> set[str]:
    names: set[str] = set()
    if isinstance(value, dict):
        for key, item in value.items():
            if _normalise(str(key)) in {"dependencies", "dependency", "optionaldependencies", "requirements", "requires"}:
                if isinstance(item, list):
                    for requirement in item:
                        if isinstance(requirement, str):
                            name = _requirement_name(requirement)
                            if name:
                                names.add(name)
                elif isinstance(item, dict):
                    names.update(str(name) for name in item)
            else:
                names.update(_dependency_names_from_toml(item))
    elif isinstance(value, list):
        for item in value:
            names.update(_dependency_names_from_toml(item))
    return names


def _read_dependency_manifest(path: Path) -> set[str]:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".toml":
        if tomllib is None:
            raise GateConfigError("TOML dependency manifests require Python 3.11+", "Z7_DEPENDENCY_LIST_INVALID")
        return _dependency_names_from_toml(tomllib.loads(text))
    if path.suffix == ".json":
        raw = json.loads(text)
        names: set[str] = set()
        if isinstance(raw, dict):
            packages = raw.get("packages", [])
            if isinstance(packages, list):
                for item in packages:
                    if isinstance(item, dict) and isinstance(item.get("name"), str):
                        names.add(item["name"])
        names.update(_dependency_names_from_toml(raw))
        return names
    names = set()
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name = _requirement_name(line)
        if name:
            names.add(name)
    return names


def _static_import_module(node: ast.AST) -> str | None:
    if isinstance(node, ast.Import):
        return node.names[0].name if len(node.names) == 1 else None
    if isinstance(node, ast.ImportFrom) and not node.level:
        return node.module
    return None


def _dynamic_import_target(node: ast.Call) -> str | None:
    dotted = _dotted_name(node.func)
    if dotted in {"__import__", "builtins.__import__", "importlib.import_module"}:
        return _static_string(_call_argument(node, 0, ("name",)))
    return None


def _collect_source_units(config: GateConfig) -> tuple[tuple[SourceUnit, ...], ScanContext]:
    repo_root = config.repo_root.resolve()
    if not repo_root.is_dir():
        raise GateConfigError(f"repo_root does not exist: {repo_root}", "Z7_TARGET_MISSING")
    dependency_roots = _effective_dependency_roots(config)

    queue: list[tuple[str, Path]] = []
    queued: set[Path] = set()
    for target in config.targets:
        path = _resolve_path(repo_root, target.path).resolve()
        if not path.exists():
            raise GateConfigError(
                f"target {target.id!r} is missing at {path}",
                "Z7_TARGET_MISSING",
            )
        if path not in queued:
            queued.add(path)
            queue.append((_label_for_path(path, dependency_roots), path))

    units: list[SourceUnit] = []
    scanned: set[Path] = set()
    context = ScanContext()
    cursor = 0
    while cursor < len(queue):
        current_label, current_path = queue[cursor]
        cursor += 1
        files = _python_files(current_path)
        if not files:
            raise GateConfigError(
                f"target contains no Python files: {current_path}",
                "Z7_TARGET_EMPTY",
            )
        for path in files:
            resolved = path.resolve()
            if resolved in scanned:
                continue
            scanned.add(resolved)
            try:
                text = resolved.read_text(encoding="utf-8")
                tree = ast.parse(text, filename=str(resolved))
            except (OSError, SyntaxError) as exc:
                raise GateConfigError(f"cannot parse Python target {resolved}: {exc}", "Z7_TARGET_PARSE_ERROR") from exc
            units.append(SourceUnit(resolved, current_label, tree, text))

            for node in ast.walk(tree):
                modules: list[str] = []
                if isinstance(node, ast.Import):
                    context.imports_checked += len(node.names)
                    modules.extend(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and not node.level:
                    context.imports_checked += 1
                    if node.module:
                        modules.append(node.module)
                elif isinstance(node, ast.Call):
                    target = _dynamic_import_target(node)
                    if target is not None:
                        modules.append(target)
                for module in modules:
                    local = _resolve_local_module(module, dependency_roots)
                    if local is None:
                        top = _module_root(module)
                        if top and top not in sys.stdlib_module_names:
                            context.external_imports.add(top)
                        continue
                    top, local_path = local
                    context.local_edges.add((current_label, top))
                    if top in BANNED_LOCAL_ROOTS:
                        continue
                    resolved_local = local_path.resolve()
                    if resolved_local not in queued:
                        queued.add(resolved_local)
                        queue.append((top, resolved_local))
    return tuple(units), context


def _json_findings(
    value: Any,
    path: Path,
    pointer: str,
    predicate: Any,
    reason_code: str,
    findings: list[GateFinding],
) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            key_text = str(key)
            child = f"{pointer}/{key_text}"
            if predicate(key_text):
                findings.append(GateFinding(reason_code, str(path), None, f"forbidden field {key_text!r} at {child}"))
            _json_findings(item, path, child, predicate, reason_code, findings)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _json_findings(item, path, f"{pointer}/{index}", predicate, reason_code, findings)


def _scan_imports(config: GateConfig, units: tuple[SourceUnit, ...], context: ScanContext) -> tuple[list[GateFinding], dict[str, int]]:
    findings: list[GateFinding] = []
    declared = {_normalise(name) for name in config.distributions}
    for name in config.distributions:
        if _banned_distribution(name):
            findings.append(
                GateFinding(
                    "Z7_CRYPTO_DEPENDENCY",
                    str(config.repo_root),
                    None,
                    f"forbidden dependency {name!r} in dependency list",
                )
            )
        if config.stdlib_only:
            findings.append(
                GateFinding(
                    "Z7_DEPENDENCY_GRAPH_INCOMPLETE",
                    str(config.repo_root),
                    None,
                    f"dependency list declares {name!r} while stdlib_only=true",
                )
            )
    for manifest in config.dependency_manifests:
        path = _resolve_path(config.repo_root, manifest).resolve()
        if not path.is_file():
            raise GateConfigError(f"dependency manifest does not exist: {path}", "Z7_DEPENDENCY_MANIFEST_MISSING")
        try:
            names = _read_dependency_manifest(path)
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            raise GateConfigError(f"cannot parse dependency manifest {path}: {exc}", "Z7_DEPENDENCY_LIST_INVALID") from exc
        for name in sorted(names):
            if _banned_distribution(name):
                findings.append(GateFinding("Z7_CRYPTO_DEPENDENCY", str(path), None, f"forbidden dependency {name!r}"))
            if _normalise(name) not in declared:
                findings.append(
                    GateFinding(
                        "Z7_DEPENDENCY_GRAPH_INCOMPLETE",
                        str(path),
                        None,
                        f"dependency {name!r} is absent from the dependency list",
                    )
                )
        declared.update(_normalise(name) for name in names)

    for unit in units:
        for node in ast.walk(unit.tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
                modules.append(node.module)
            for module in modules:
                if _banned_module(module):
                    findings.append(GateFinding("Z7_CRYPTO_IMPORT", str(unit.path), node.lineno, f"forbidden import {module!r}"))
                    continue
                local = _resolve_local_module(module, _effective_dependency_roots(config))
                if local is None:
                    continue
                top, _local_path = local
                if top in BANNED_LOCAL_ROOTS:
                    findings.append(
                        GateFinding(
                            "Z7_CRYPTO_DEPENDENCY",
                            str(unit.path),
                            node.lineno,
                            f"import reaches forbidden local facility {top!r}",
                        )
                    )
                elif top != unit.label and (unit.label, top) not in config.allowed_local_edges:
                    findings.append(
                        GateFinding(
                            "Z7_DEPENDENCY_EDGE_UNAUTHORIZED",
                            str(unit.path),
                            node.lineno,
                            f"unauthorized local dependency edge {unit.label!r} -> {top!r}",
                        )
                    )

    for module in sorted(context.external_imports):
        if config.stdlib_only or _normalise(_distribution_for_import(module)) not in declared:
            findings.append(
                GateFinding(
                    "Z7_DEPENDENCY_GRAPH_INCOMPLETE",
                    str(config.repo_root),
                    None,
                    f"external import {module!r} is not declared by the dependency list",
                )
            )
    context.declared_distributions = declared
    return findings, {
        "imports_checked": context.imports_checked,
        "local_edges": len(context.local_edges),
        "external_imports": len(context.external_imports),
        "dependency_manifests": len(config.dependency_manifests),
    }


def _scan_digest(config: GateConfig, units: tuple[SourceUnit, ...]) -> tuple[list[GateFinding], dict[str, int]]:
    findings: list[GateFinding] = []
    fields_checked = 0
    calls_checked = 0
    for unit in units:
        for node in ast.walk(unit.tree):
            if isinstance(node, ast.AnnAssign):
                for name in _target_names(node.target):
                    fields_checked += 1
                    if _banned_digest_field(name):
                        findings.append(GateFinding("Z7_CRYPTO_FIELD", str(unit.path), node.lineno, f"forbidden digest field {name!r}"))
                if node.value is not None and _sha_value(_static_string(node.value)):
                    findings.append(GateFinding("Z7_SHA_UNAUTHORIZED", str(unit.path), node.lineno, "unauthorized digest default"))
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    for name in _target_names(target):
                        fields_checked += 1
                        if _banned_digest_field(name):
                            findings.append(GateFinding("Z7_CRYPTO_FIELD", str(unit.path), node.lineno, f"forbidden digest field {name!r}"))
                if _sha_value(_static_string(node.value)):
                    findings.append(GateFinding("Z7_SHA_UNAUTHORIZED", str(unit.path), node.lineno, "unauthorized digest value"))
            elif isinstance(node, ast.arg):
                fields_checked += 1
                if _banned_digest_field(node.arg):
                    findings.append(GateFinding("Z7_CRYPTO_FIELD", str(unit.path), node.lineno, f"forbidden digest parameter {node.arg!r}"))
            elif isinstance(node, ast.arguments):
                for default in [*node.defaults, *node.kw_defaults]:
                    if default is not None and _sha_value(_static_string(default)):
                        findings.append(GateFinding("Z7_SHA_UNAUTHORIZED", str(unit.path), default.lineno, "unauthorized digest default"))
            elif isinstance(node, ast.keyword):
                if node.arg:
                    fields_checked += 1
                    if _banned_digest_field(node.arg):
                        findings.append(GateFinding("Z7_CRYPTO_FIELD", str(unit.path), node.lineno, f"forbidden digest keyword {node.arg!r}"))
                if _sha_value(_static_string(node.value)):
                    findings.append(GateFinding("Z7_SHA_UNAUTHORIZED", str(unit.path), node.lineno, "unauthorized digest value"))
            elif isinstance(node, ast.Dict):
                for key, value in zip(node.keys, node.values):
                    key_text = _static_string(key) if key is not None else None
                    if key_text:
                        fields_checked += 1
                        if _banned_digest_field(key_text):
                            findings.append(GateFinding("Z7_CRYPTO_FIELD", str(unit.path), node.lineno, f"forbidden digest field {key_text!r}"))
                    if _sha_value(_static_string(value)):
                        findings.append(GateFinding("Z7_SHA_UNAUTHORIZED", str(unit.path), node.lineno, "unauthorized digest value"))
            elif isinstance(node, ast.Call):
                calls_checked += 1
                dotted = _dotted_name(node.func)
                if dotted in {"digest", "hexdigest", "hash"} or dotted.endswith(".digest") or dotted.endswith(".hexdigest"):
                    findings.append(GateFinding("Z7_CRYPTO_CALL", str(unit.path), node.lineno, f"forbidden digest call {dotted!r}"))
                elif any(dotted == prefix or dotted.startswith(prefix) for prefix in BANNED_CALL_PREFIXES):
                    findings.append(GateFinding("Z7_CRYPTO_CALL", str(unit.path), node.lineno, f"forbidden cryptography call {dotted!r}"))
                elif dotted.startswith("secrets.token_"):
                    findings.append(GateFinding("Z7_CRYPTO_CALL", str(unit.path), node.lineno, f"forbidden random/nonce call {dotted!r}"))
                elif dotted == "getattr" and len(node.args) >= 2:
                    attribute = _static_string(node.args[1])
                    if attribute and _normalise(attribute) in {"digest", "hexdigest", "md5", "sha1", "sha256"}:
                        findings.append(GateFinding("Z7_CRYPTO_CALL", str(unit.path), node.lineno, f"forbidden dynamic digest attribute {attribute!r}"))
                if dotted.startswith("subprocess.") or dotted in {
                    "os.execv", "os.execve", "os.execvp", "os.execvpe", "os.popen", "os.system",
                }:
                    if any(
                        isinstance(item, ast.Constant)
                        and isinstance(item.value, str)
                        and BANNED_CLI_RE.search(item.value)
                        for item in ast.walk(node)
                    ):
                        findings.append(GateFinding("Z7_CRYPTO_CALL", str(unit.path), node.lineno, "forbidden cryptography CLI invocation"))

    for path in (*config.schema_files, *config.golden_files):
        resolved = _resolve_path(config.repo_root, path).resolve()
        if not resolved.is_file():
            raise GateConfigError(f"schema/golden file does not exist: {resolved}", "Z7_MANIFEST_INCOMPLETE")
        try:
            raw = json.loads(resolved.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise GateConfigError(f"cannot parse schema/golden {resolved}: {exc}") from exc
        def forbidden_digest_field(name: str) -> bool:
            return _normalise(name) not in DIGEST_POLICY_KEYS and _banned_digest_field(name)

        _json_findings(raw, resolved, "", forbidden_digest_field, "Z7_CRYPTO_FIELD", findings)
        def check_sha(value: Any, pointer: str = "") -> None:
            if isinstance(value, dict):
                for key, item in value.items():
                    child = f"{pointer}/{key}"
                    normalised = _normalise(str(key))
                    if normalised in DIGEST_POLICY_KEYS and item != "forbidden":
                        findings.append(GateFinding("Z7_SHA_UNAUTHORIZED", str(resolved), None, f"digest policy must be forbidden at {child}"))
                    elif normalised in SHA_DEFAULT_KEYS and _sha_value(item):
                        findings.append(GateFinding("Z7_SHA_UNAUTHORIZED", str(resolved), None, f"unauthorized digest default at {child}"))
                    check_sha(item, child)
            elif isinstance(value, list):
                for index, item in enumerate(value):
                    check_sha(item, f"{pointer}/{index}")
        check_sha(raw)
    return findings, {
        "digest_fields_checked": fields_checked,
        "calls_checked": calls_checked,
        "schema_files_scanned": len(config.schema_files),
        "golden_files_scanned": len(config.golden_files),
    }


def _docstring_nodes(tree: ast.AST) -> set[int]:
    result: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.body and isinstance(node.body[0], ast.Expr):
                value = node.body[0].value
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    result.add(id(value))
    return result


def _scan_secret(config: GateConfig, units: tuple[SourceUnit, ...]) -> tuple[list[GateFinding], dict[str, int]]:
    findings: list[GateFinding] = []
    fields_checked = 0
    literals_checked = 0
    guard_files = {_resolve_path(config.repo_root, path).resolve() for path in config.secret_guard_data_files}
    for unit in units:
        docstrings = _docstring_nodes(unit.tree)
        for node in ast.walk(unit.tree):
            if isinstance(node, ast.AnnAssign):
                for name in _target_names(node.target):
                    fields_checked += 1
                    if _banned_secret_field(name):
                        findings.append(GateFinding("Z7_SECRET_MATERIAL", str(unit.path), node.lineno, f"forbidden secret field {name!r}"))
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    for name in _target_names(target):
                        fields_checked += 1
                        if _banned_secret_field(name):
                            findings.append(GateFinding("Z7_SECRET_MATERIAL", str(unit.path), node.lineno, f"forbidden secret field {name!r}"))
            elif isinstance(node, ast.arg):
                fields_checked += 1
                if _banned_secret_field(node.arg):
                    findings.append(GateFinding("Z7_SECRET_MATERIAL", str(unit.path), node.lineno, f"forbidden secret parameter {node.arg!r}"))
            elif isinstance(node, ast.keyword) and node.arg:
                fields_checked += 1
                if _banned_secret_field(node.arg):
                    findings.append(GateFinding("Z7_SECRET_MATERIAL", str(unit.path), node.lineno, f"forbidden secret keyword {node.arg!r}"))
            elif isinstance(node, ast.Dict):
                for key in node.keys:
                    key_text = _static_string(key) if key is not None else None
                    if key_text:
                        fields_checked += 1
                        if _banned_secret_field(key_text):
                            findings.append(GateFinding("Z7_SECRET_MATERIAL", str(unit.path), node.lineno, f"forbidden secret field {key_text!r}"))
            elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
                literals_checked += 1
                if unit.path not in guard_files and (PEM_RE.search(node.value) or JWT_RE.search(node.value)):
                    findings.append(GateFinding("Z7_SECRET_MATERIAL", str(unit.path), node.lineno, "secret key/certificate/token material literal"))

    for path in (*config.schema_files, *config.golden_files):
        resolved = _resolve_path(config.repo_root, path).resolve()
        raw = json.loads(resolved.read_text(encoding="utf-8"))
        if resolved in guard_files:
            continue
        def walk(value: Any, pointer: str = "") -> None:
            nonlocal literals_checked
            if isinstance(value, dict):
                for key, item in value.items():
                    child = f"{pointer}/{key}"
                    if _banned_secret_field(str(key)):
                        findings.append(GateFinding("Z7_SECRET_MATERIAL", str(resolved), None, f"forbidden secret field {key!r} at {child}"))
                    walk(item, child)
            elif isinstance(value, list):
                for index, item in enumerate(value):
                    walk(item, f"{pointer}/{index}")
            elif isinstance(value, str):
                literals_checked += 1
                if PEM_RE.search(value) or JWT_RE.search(value):
                    findings.append(GateFinding("Z7_SECRET_MATERIAL", str(resolved), None, f"secret material literal at {pointer}"))
        walk(raw)
    return findings, {"secret_fields_checked": fields_checked, "secret_literals_checked": literals_checked}


def _scan_dynamic_imports(config: GateConfig, units: tuple[SourceUnit, ...], context: ScanContext) -> tuple[list[GateFinding], dict[str, int]]:
    findings: list[GateFinding] = []
    checked = 0
    roots = _effective_dependency_roots(config)
    for unit in units:
        for node in ast.walk(unit.tree):
            if not isinstance(node, ast.Call):
                continue
            dotted = _dotted_name(node.func)
            if dotted in {"__import__", "builtins.__import__", "importlib.import_module"}:
                checked += 1
                target = _dynamic_import_target(node)
                if target is None:
                    findings.append(GateFinding("Z7_DYNAMIC_IMPORT_UNRESOLVED", str(unit.path), node.lineno, "dynamic import target is not statically resolvable"))
                elif _banned_module(target):
                    findings.append(GateFinding("Z7_CRYPTO_IMPORT", str(unit.path), node.lineno, f"forbidden dynamic import {target!r}"))
                else:
                    local = _resolve_local_module(target, roots)
                    if local is None:
                        top = _module_root(target)
                        if top and top not in sys.stdlib_module_names and _normalise(_distribution_for_import(top)) not in context.declared_distributions:
                            findings.append(GateFinding("Z7_DEPENDENCY_GRAPH_INCOMPLETE", str(unit.path), node.lineno, f"dynamic import {top!r} is not declared"))
            elif dotted == "importlib.util.spec_from_file_location":
                checked += 1
                findings.append(GateFinding("Z7_DYNAMIC_IMPORT_FORBIDDEN", str(unit.path), node.lineno, "dynamic file-location module loading is forbidden"))
            elif dotted in {"exec", "eval"}:
                checked += 1
                value = _static_string(_call_argument(node, 0, ()))
                if value is not None and any(_banned_module(module) for module in re.findall(r"[A-Za-z_][A-Za-z0-9_.]*", value)):
                    findings.append(GateFinding("Z7_CRYPTO_IMPORT", str(unit.path), node.lineno, "dynamic code references a forbidden module"))
                else:
                    findings.append(GateFinding("Z7_DYNAMIC_IMPORT_UNRESOLVED", str(unit.path), node.lineno, "dynamic code execution is not statically resolvable"))
            elif isinstance(node.func, ast.Call):
                inner = _dotted_name(node.func.func)
                attribute = _static_string(_call_argument(node.func, 0, ())) if inner == "getattr" else None
                if inner == "getattr" and len(node.func.args) >= 2:
                    attribute = _static_string(node.func.args[1])
                if attribute in {"__import__", "import_module", "spec_from_file_location"}:
                    checked += 1
                    findings.append(GateFinding("Z7_DYNAMIC_IMPORT_UNRESOLVED", str(unit.path), node.lineno, "dynamic import hidden behind getattr"))
    return findings, {"dynamic_calls_checked": checked}


def _run_ref_scope_probes() -> int:
    try:
        with tempfile.TemporaryDirectory(prefix="z7-ref-probe-") as temporary:
            database = Path(temporary) / "checkpoints.sqlite"
            package_ref = OpaqueRef(RefKind.PACKAGE, "copy-A", "source-A", None)
            first_request = check_ref_conflicts([RefObservation(package_ref, b"package-before")])
            second_request = check_ref_conflicts([RefObservation(package_ref, b"package-after")])
            if not first_request.ok or not second_request.ok:
                raise RefInputError("REF_SCOPE_PROBE_FAILED", "package refs leaked across requests")

            checkpoint_ref = OpaqueRef(RefKind.CHECKPOINT, "copy-A", "source-A", "device-A")
            first = SqliteCheckpointStore(database).checkpoint(checkpoint_ref, b"checkpoint")
            reopened = SqliteCheckpointStore(database)
            replay = reopened.checkpoint(checkpoint_ref, b"checkpoint")
            conflict = reopened.checkpoint(checkpoint_ref, b"different")
            if not first.accepted or not first.created:
                raise RefInputError("REF_SCOPE_PROBE_FAILED", "checkpoint create probe failed")
            if not replay.accepted or replay.created or replay.reason_code != "CHECKPOINT_REPLAY_IDEMPOTENT":
                raise RefInputError("REF_SCOPE_PROBE_FAILED", "checkpoint restart replay probe failed")
            if conflict.accepted or conflict.reason_code != "REF_CONTENT_CONFLICT":
                raise RefInputError("REF_SCOPE_PROBE_FAILED", "checkpoint restart conflict probe failed")

            inventory_ref = OpaqueRef(RefKind.INVENTORY, "copy-A", "source-A", None)
            mixed = check_ref_conflicts(
                [RefObservation(package_ref, b"same"), RefObservation(inventory_ref, b"same")],
                SqliteCheckpointStore(database),
            )
            if not mixed.ok:
                raise RefInputError("REF_SCOPE_PROBE_FAILED", "ref kinds collided across domains")
        return 4
    except RefInputError:
        raise
    except Exception as exc:  # fail closed, including temporary filesystem failures
        raise RefInputError("REF_SCOPE_PROBE_FAILED", f"ref scope probe failed: {exc}") from exc


def _scan_ref_scope(config: GateConfig, units: tuple[SourceUnit, ...]) -> tuple[list[GateFinding], dict[str, int]]:
    findings: list[GateFinding] = []
    try:
        validate_ref_policy(config.ref_policy)
    except RefInputError as exc:
        findings.append(GateFinding(exc.reason_code, str(config.repo_root), None, exc.detail))

    for unit in units:
        for node in ast.walk(unit.tree):
            pairs: list[tuple[str, ast.AST | None]] = []
            if isinstance(node, ast.AnnAssign):
                pairs.extend((name, node.value) for name in _target_names(node.target))
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    pairs.extend((name, node.value) for name in _target_names(target))
            elif isinstance(node, ast.Dict):
                for key, value in zip(node.keys, node.values):
                    key_text = _static_string(key) if key is not None else None
                    if key_text:
                        pairs.append((key_text, value))
            for key, value in pairs:
                normalised = _normalise(key)
                if normalised == "globalrefuniqueness" and isinstance(value, ast.Constant) and value.value is True:
                    findings.append(GateFinding("REF_SCOPE_VIOLATION", str(unit.path), node.lineno, "global ref uniqueness is forbidden"))
                elif normalised in REF_SCOPE_KEYS:
                    actual = _static_string(value)
                    if actual != REF_SCOPE_KEYS[normalised]:
                        findings.append(GateFinding("REF_SCOPE_VIOLATION", str(unit.path), node.lineno, f"{key} has mixed scope {actual!r}"))

    for path in (*config.schema_files, *config.golden_files):
        resolved = _resolve_path(config.repo_root, path).resolve()
        raw = json.loads(resolved.read_text(encoding="utf-8"))
        def walk(value: Any, pointer: str = "") -> None:
            if isinstance(value, dict):
                for key, item in value.items():
                    child = f"{pointer}/{key}"
                    normalised = _normalise(str(key))
                    if normalised == "globalrefuniqueness" and item is True:
                        findings.append(GateFinding("REF_SCOPE_VIOLATION", str(resolved), None, f"global ref uniqueness at {child}"))
                    elif normalised in REF_SCOPE_KEYS and item != REF_SCOPE_KEYS[normalised]:
                        if not isinstance(item, str) or _normalise(item) in KNOWN_REF_SCOPE_VALUES:
                            findings.append(GateFinding("REF_SCOPE_VIOLATION", str(resolved), None, f"mixed ref scope at {child}"))
                    walk(item, child)
            elif isinstance(value, list):
                for index, item in enumerate(value):
                    walk(item, f"{pointer}/{index}")
        walk(raw)

    probes = 0
    try:
        probes = _run_ref_scope_probes()
    except RefInputError as exc:
        findings.append(GateFinding(exc.reason_code, str(config.repo_root), None, exc.detail))
    return findings, {"ref_scope_probes": probes}


def run_layered_gate(config: GateConfig) -> LayeredGateResult:
    units, context = _collect_source_units(config)
    scanners = {
        "imports": lambda: _scan_imports(config, units, context),
        "digest_fields_and_calls": lambda: _scan_digest(config, units),
        "secret_materials": lambda: _scan_secret(config, units),
        "dynamic_imports": lambda: _scan_dynamic_imports(config, units, context),
        "ref_scope": lambda: _scan_ref_scope(config, units),
    }
    layers: list[LayerResult] = []
    combined_counts: dict[str, int] = {"files_scanned": len(units)}
    for name in LAYER_ORDER:
        findings, counts = scanners[name]()
        combined_counts.update(counts)
        layers.append(
            LayerResult(
                name=name,
                ok=not findings,
                reason_code=findings[0].reason_code if findings else LAYER_OK_CODES[name],
                findings=tuple(findings),
                counts=counts,
            )
        )
    return LayeredGateResult(tuple(layers), combined_counts)


def run_gate(config: GateConfig) -> LayeredGateResult:
    return run_layered_gate(config)


def _observations_from_payload(raw: Any) -> tuple[RefObservation, ...]:
    if not isinstance(raw, dict) or set(raw) - {"observations", "scope"}:
        raise RefInputError("INVALID_REF_REQUEST", "request must contain only observations and optional scope")
    if raw.get("scope", "typed_ref_domains") != "typed_ref_domains":
        raise RefInputError("REF_SCOPE_VIOLATION", "scope must be typed_ref_domains")
    values = raw.get("observations")
    if not isinstance(values, list):
        raise RefInputError("INVALID_REF_REQUEST", "observations must be a list")
    observations: list[RefObservation] = []
    for index, value in enumerate(values):
        if not isinstance(value, dict) or set(value) != {"ref", "content_b64"}:
            raise RefInputError("INVALID_REF_REQUEST", f"observation {index} must contain exactly ref and content_b64")
        try:
            ref = OpaqueRef.from_mapping(value["ref"])
            content = base64.b64decode(value["content_b64"], validate=True)
        except (binascii.Error, ValueError, TypeError) as exc:
            if isinstance(exc, RefInputError):
                raise
            raise RefInputError("INVALID_REF_CONTENT", f"observation {index} has invalid base64 content") from exc
        observations.append(RefObservation(ref, content))
    return tuple(observations)


def _print_json(payload: Mapping[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    ref_parser = subparsers.add_parser("ref-conflicts", help="check typed ref domains")
    ref_parser.add_argument("--input", type=Path)
    ref_parser.add_argument("--checkpoint-db", type=Path)
    gate_parser = subparsers.add_parser("gate", help="run the five-layer gate from manifests")
    gate_parser.add_argument("--target-manifest", type=Path, required=True)
    gate_parser.add_argument("--dependency-list", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "gate":
            result = run_layered_gate(load_gate_config(args.target_manifest, args.dependency_list))
            _print_json(result.to_dict())
            return 0 if result.ok else 1
        raw_text = args.input.read_text(encoding="utf-8") if args.input else sys.stdin.read()
        try:
            raw = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise RefInputError("INVALID_REF_REQUEST", f"invalid JSON: {exc}") from exc
        store = SqliteCheckpointStore(args.checkpoint_db) if args.checkpoint_db else None
        result = check_ref_conflicts(_observations_from_payload(raw), store)
        _print_json(result.to_dict())
        return 0 if result.ok else 1
    except (GateConfigError, RefInputError) as exc:
        _print_json(
            {
                "tool": TOOL_NAME,
                "operation": args.command,
                "status": "error",
                "ok": False,
                "reason_code": getattr(exc, "reason_code", "Z7_MANIFEST_INVALID"),
                "detail": str(exc),
            }
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
