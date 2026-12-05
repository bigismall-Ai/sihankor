#!/usr/bin/env python3
"""Z7 zero-cryptography gate and request-local opaque-ref conflict checker.

The gate is deliberately independent of production packages.  It only reads the
paths supplied by the caller and emits one JSON object on stdout.  References
are locators, never authenticity proofs; conflict state is never persisted
between calls.
"""

from __future__ import annotations

import argparse
import ast
import base64
import binascii
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

try:
    import tomllib
except ImportError:  # pragma: no cover - Python 3.11+ is required for TOML input.
    tomllib = None  # type: ignore[assignment]


TOOL_NAME = "zero-crypto-gate"
REF_KINDS = frozenset({"package", "inventory", "checkpoint"})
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
DEPENDENCY_KEYS = frozenset(
    {"dependencies", "dependency", "optionaldependencies", "requirements", "requires"}
)
SHA_DEFAULT_KEYS = frozenset(
    {"algorithm", "default", "digestalgorithm", "hashalgorithm", "signaturealgorithm"}
)


def _normalise(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.lower())


def _nonempty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value)


def _banned_field(name: str) -> bool:
    normalised = _normalise(name)
    if normalised in {
        "ciphertext",
        "credential",
        "digest",
        "digestvalue",
        "encryptedpayload",
        "hash",
        "hashvalue",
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
    }:
        return True
    if "digest" in normalised or "checksum" in normalised:
        return True
    if normalised.endswith("hash") or normalised.startswith("hashvalue"):
        return True
    if "keyring" in normalised:
        return True
    if normalised == "nonce" or normalised.endswith("nonce") or normalised.startswith("nonce"):
        return True
    if "certificatechain" in normalised or "certchain" in normalised:
        return True
    if normalised.startswith("sha") and SHA_VALUE_RE.fullmatch(normalised):
        return True
    if normalised in {"md5", "md5value", "sha1value", "sha256value"}:
        return True
    return False


def _sha_value(value: Any) -> bool:
    return isinstance(value, str) and bool(SHA_VALUE_RE.fullmatch(_normalise(value)))


def _dotted_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _dotted_name(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    return ""


def _constant_string(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _target_names(node: ast.AST) -> Iterable[str]:
    if isinstance(node, ast.Name):
        yield node.id
    elif isinstance(node, ast.Attribute):
        yield node.attr
    elif isinstance(node, (ast.Tuple, ast.List)):
        for item in node.elts:
            yield from _target_names(item)


def _module_root(module: str) -> str:
    return module.split(".", 1)[0]


def _banned_module(module: str) -> bool:
    return _module_root(module) in BANNED_MODULE_ROOTS


def _requirement_name(requirement: str) -> str:
    match = re.match(r"\s*([A-Za-z0-9_.-]+)", requirement)
    return match.group(1) if match else ""


def _banned_distribution(name: str) -> bool:
    return _normalise(name) in BANNED_DISTRIBUTIONS


def _distribution_for_import(module: str) -> str:
    return {
        "yaml": "PyYAML",
        "PIL": "Pillow",
    }.get(module, module)


class RefInputError(ValueError):
    def __init__(self, reason_code: str, detail: str):
        super().__init__(detail)
        self.reason_code = reason_code
        self.detail = detail


@dataclass(frozen=True)
class OpaqueRef:
    """Ordinary copy/source/local identity; never evidence of authenticity."""

    copy_id: str
    source_id: str
    local_id: str

    def __post_init__(self) -> None:
        for field_name in ("copy_id", "source_id", "local_id"):
            value = getattr(self, field_name)
            if not _nonempty_string(value):
                raise RefInputError(
                    "INVALID_OPAQUE_REF",
                    f"{field_name} must be a non-empty string",
                )

    @property
    def identity(self) -> tuple[str, str]:
        return (self.copy_id, self.source_id)

    def canonical_bytes(self) -> bytes:
        return json.dumps(
            {
                "copy_id": self.copy_id,
                "source_id": self.source_id,
                "local_id": self.local_id,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "OpaqueRef":
        if not isinstance(value, Mapping):
            raise RefInputError("INVALID_OPAQUE_REF", "ref must be an object")
        expected = {"copy_id", "source_id", "local_id"}
        actual = set(value)
        if actual != expected:
            missing = sorted(expected - actual)
            unknown = sorted(actual - expected)
            raise RefInputError(
                "INVALID_OPAQUE_REF",
                f"ref fields mismatch; missing={missing}, unknown={unknown}",
            )
        return cls(
            copy_id=value["copy_id"],
            source_id=value["source_id"],
            local_id=value["local_id"],
        )


@dataclass(frozen=True)
class RefObservation:
    kind: str
    ref: OpaqueRef
    content_bytes: bytes

    def __post_init__(self) -> None:
        if self.kind not in REF_KINDS:
            raise RefInputError("INVALID_REF_KIND", "kind must be package, inventory, or checkpoint")
        if not isinstance(self.ref, OpaqueRef):
            raise RefInputError("INVALID_OPAQUE_REF", "ref must be an OpaqueRef")
        if not isinstance(self.content_bytes, bytes):
            raise RefInputError("INVALID_REF_CONTENT", "content_bytes must be immutable bytes")


@dataclass(frozen=True)
class RefFinding:
    reason_code: str
    ref_kind: str
    ref: OpaqueRef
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
            "ref_scope": "single_reconcile_request",
            "ref_identity": "opaque_copy_source_local",
            "ref_is_authenticity_proof": False,
            "digest_mode": "forbidden",
            "findings": [
                {
                    "reason_code": item.reason_code,
                    "ref_kind": item.ref_kind,
                    "ref": {
                        "copy_id": item.ref.copy_id,
                        "source_id": item.ref.source_id,
                        "local_id": item.ref.local_id,
                    },
                    "observation_indexes": list(item.observation_indexes),
                    "detail": item.detail,
                }
                for item in self.findings
            ],
        }


def check_ref_conflicts(observations: Iterable[RefObservation]) -> RefConflictResult:
    """Compare actual bytes within one request only.

    There is no module-level registry, cache, or persisted state.  Calling this
    function again starts a new request and therefore cannot inherit a conflict.
    """

    items = tuple(observations)
    groups: dict[tuple[str, bytes], list[tuple[int, RefObservation]]] = {}
    for index, item in enumerate(items):
        key = (item.kind, item.ref.canonical_bytes())
        groups.setdefault(key, []).append((index, item))

    findings: list[RefFinding] = []
    duplicate_seen = False
    for (kind, _ref_bytes), entries in groups.items():
        first_index, first = entries[0]
        different = [entry for entry in entries[1:] if entry[1].content_bytes != first.content_bytes]
        if different:
            indexes = tuple([first_index] + [entry[0] for entry in different])
            findings.append(
                RefFinding(
                    reason_code="REF_CONTENT_CONFLICT",
                    ref_kind=kind,
                    ref=first.ref,
                    observation_indexes=indexes,
                    detail="same opaque ref has different actual content bytes in this request",
                )
            )
        elif len(entries) > 1:
            duplicate_seen = True

    if findings:
        return RefConflictResult(
            ok=False,
            reason_code="REF_CONTENT_CONFLICT",
            state="INCOMPLETE_PACKAGE",
            freeze_required=True,
            clean_report_allowed=False,
            findings=tuple(findings),
        )
    return RefConflictResult(
        ok=True,
        reason_code="DUPLICATE_REFERENCE" if duplicate_seen else "REF_SCOPE_OK",
        state="REQUEST_LOCAL_RESULT",
        freeze_required=False,
        clean_report_allowed=True,
        findings=(),
    )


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
class GateConfig:
    repo_root: Path
    targets: tuple[Path, ...]
    dependency_roots: tuple[Path, ...] = ()
    dependency_manifests: tuple[Path, ...] = ()
    schema_files: tuple[Path, ...] = ()
    golden_files: tuple[Path, ...] = ()
    allowed_local_edges: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if not self.targets:
            raise ValueError("at least one target is required")
        for edge in self.allowed_local_edges:
            if len(edge) != 2 or not all(edge):
                raise ValueError("allowed local edges must be (from, to) pairs")


@dataclass(frozen=True)
class GateResult:
    ok: bool
    reason_code: str
    findings: tuple[GateFinding, ...]
    counts: dict[str, int]

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool": TOOL_NAME,
            "operation": "gate",
            "status": "ok" if self.ok else "violation",
            "ok": self.ok,
            "reason_code": self.reason_code,
            "sha_mode": "forbidden",
            "digest_mode": "forbidden",
            "counts": self.counts,
            "findings": [item.to_dict() for item in self.findings],
        }


class GateConfigError(ValueError):
    pass


def _resolve_path(repo_root: Path, value: str | Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else repo_root / path


def _string_list(value: Any, field_name: str) -> tuple[str, ...]:
    if not isinstance(value, list) or any(not isinstance(item, str) or not item for item in value):
        raise GateConfigError(f"{field_name} must be a list of non-empty strings")
    return tuple(value)


def load_gate_config(path: Path) -> GateConfig:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise GateConfigError(f"cannot read gate config: {exc}") from exc
    if not isinstance(raw, dict):
        raise GateConfigError("gate config must be a JSON object")
    allowed_keys = {
        "targets",
        "dependency_roots",
        "dependency_manifests",
        "schema_files",
        "golden_files",
        "allowed_local_edges",
    }
    unknown = set(raw) - allowed_keys
    if unknown:
        raise GateConfigError(f"unknown gate config fields: {sorted(unknown)}")
    if "targets" not in raw:
        raise GateConfigError("targets is required")
    repo_root = path.resolve().parent
    edges_raw = raw.get("allowed_local_edges", [])
    if not isinstance(edges_raw, list):
        raise GateConfigError("allowed_local_edges must be a list")
    edges: list[tuple[str, str]] = []
    for item in edges_raw:
        if not isinstance(item, str) or item.count(":") != 1:
            raise GateConfigError("each allowed local edge must be 'from:to'")
        left, right = item.split(":", 1)
        if not left or not right:
            raise GateConfigError("each allowed local edge must be 'from:to'")
        edges.append((left, right))
    return GateConfig(
        repo_root=repo_root,
        targets=tuple(_resolve_path(repo_root, item) for item in _string_list(raw["targets"], "targets")),
        dependency_roots=tuple(
            _resolve_path(repo_root, item)
            for item in _string_list(raw.get("dependency_roots", []), "dependency_roots")
        ),
        dependency_manifests=tuple(
            _resolve_path(repo_root, item)
            for item in _string_list(raw.get("dependency_manifests", []), "dependency_manifests")
        ),
        schema_files=tuple(
            _resolve_path(repo_root, item)
            for item in _string_list(raw.get("schema_files", []), "schema_files")
        ),
        golden_files=tuple(
            _resolve_path(repo_root, item)
            for item in _string_list(raw.get("golden_files", []), "golden_files")
        ),
        allowed_local_edges=tuple(edges),
    )


def _python_files(target: Path) -> list[Path]:
    if target.is_file():
        return [target] if target.suffix == ".py" else []
    if not target.is_dir():
        raise GateConfigError(f"target does not exist: {target}")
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


def _resolve_local_module(
    module: str,
    dependency_roots: Sequence[Path],
) -> tuple[str, Path] | None:
    top = _module_root(module)
    for root in dependency_roots:
        for candidate in (root / f"{top}.py", root / top / "__init__.py", root / top):
            if candidate.is_file() or candidate.is_dir():
                return top, candidate
    return None


def _dependency_names_from_toml(value: Any) -> set[str]:
    names: set[str] = set()
    if isinstance(value, dict):
        for key, item in value.items():
            if _normalise(str(key)) in DEPENDENCY_KEYS:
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
            raise GateConfigError("TOML dependency manifests require Python 3.11+")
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


def _scan_json_fields(
    value: Any,
    path: Path,
    pointer: str,
    findings: list[GateFinding],
    seen: set[tuple[str, str, int | None, str]],
) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            key_text = str(key)
            child_pointer = f"{pointer}/{key_text}"
            if _banned_field(key_text):
                findings.append(
                    GateFinding(
                        "Z7_CRYPTO_FIELD",
                        str(path),
                        None,
                        f"forbidden field {key_text!r} at {child_pointer}",
                    )
                )
            if _normalise(key_text) in SHA_DEFAULT_KEYS and _sha_value(item):
                findings.append(
                    GateFinding(
                        "Z7_SHA_UNAUTHORIZED",
                        str(path),
                        None,
                        f"unauthorized digest default {item!r} at {child_pointer}",
                    )
                )
            _scan_json_fields(item, path, child_pointer, findings, seen)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _scan_json_fields(item, path, f"{pointer}/{index}", findings, seen)


def run_gate(config: GateConfig) -> GateResult:
    findings: list[GateFinding] = []
    seen: set[tuple[str, str, int | None, str]] = set()

    def add(reason_code: str, path: Path, line: int | None, detail: str) -> None:
        key = (reason_code, str(path), line, detail)
        if key not in seen:
            seen.add(key)
            findings.append(GateFinding(reason_code, str(path), line, detail))

    repo_root = config.repo_root.resolve()
    if not repo_root.is_dir():
        raise GateConfigError(f"repo root does not exist: {repo_root}")
    targets = tuple(_resolve_path(repo_root, path).resolve() for path in config.targets)
    dependency_roots = tuple(
        _resolve_path(repo_root, path).resolve() for path in config.dependency_roots
    )
    dependency_manifests = tuple(
        _resolve_path(repo_root, path).resolve() for path in config.dependency_manifests
    )
    schema_files = tuple(_resolve_path(repo_root, path).resolve() for path in config.schema_files)
    golden_files = tuple(_resolve_path(repo_root, path).resolve() for path in config.golden_files)
    if not dependency_roots:
        candidate = repo_root / "py"
        dependency_roots = (candidate.resolve(),) if candidate.is_dir() else (repo_root,)

    for manifest_path in dependency_manifests:
        path = manifest_path
        if not path.is_file():
            raise GateConfigError(f"dependency manifest does not exist: {path}")
        try:
            names = _read_dependency_manifest(path)
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            raise GateConfigError(f"cannot parse dependency manifest {path}: {exc}") from exc
        for name in sorted(names):
            if _banned_distribution(name):
                add("Z7_CRYPTO_DEPENDENCY", path, None, f"forbidden dependency {name!r}")

    for json_path in (*schema_files, *golden_files):
        path = json_path
        if not path.is_file():
            raise GateConfigError(f"schema/golden file does not exist: {path}")
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise GateConfigError(f"cannot parse schema/golden {path}: {exc}") from exc
        _scan_json_fields(raw, path, "", findings, seen)

    queue: list[tuple[str, Path]] = []
    queued: set[Path] = set()
    for target in targets:
        path = target
        files = _python_files(path)
        if not files:
            raise GateConfigError(f"target contains no Python files: {path}")
        label = _label_for_path(path, dependency_roots)
        if label in BANNED_LOCAL_ROOTS:
            add("Z7_CRYPTO_DEPENDENCY", path, None, f"target enters forbidden local facility {label!r}")
        queue.append((label, path))
        queued.add(path)

    scanned_files: set[Path] = set()
    imports_checked = 0
    local_edges: set[tuple[str, str]] = set()
    external_imports: set[str] = set()
    while queue:
        current_label, current_path = queue.pop(0)
        files = _python_files(current_path)
        for path in files:
            resolved_path = path.resolve()
            if resolved_path in scanned_files:
                continue
            scanned_files.add(resolved_path)
            try:
                tree = ast.parse(resolved_path.read_text(encoding="utf-8"), filename=str(resolved_path))
            except (OSError, SyntaxError) as exc:
                raise GateConfigError(f"cannot parse Python target {resolved_path}: {exc}") from exc

            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        imports_checked += 1
                        module = alias.name
                        if _banned_module(module):
                            add("Z7_CRYPTO_IMPORT", resolved_path, node.lineno, f"forbidden import {module!r}")
                        else:
                            local = _resolve_local_module(module, dependency_roots)
                            if local is None:
                                top = _module_root(module)
                                if top not in sys.stdlib_module_names:
                                    external_imports.add(top)
                            else:
                                top, local_path = local
                                local_edges.add((current_label, top))
                                if top in BANNED_LOCAL_ROOTS:
                                    add(
                                        "Z7_CRYPTO_DEPENDENCY",
                                        resolved_path,
                                        node.lineno,
                                        f"import reaches forbidden local facility {top!r}",
                                    )
                                elif (
                                    top != current_label
                                    and (current_label, top) not in config.allowed_local_edges
                                ):
                                    add(
                                        "Z7_DEPENDENCY_EDGE_UNAUTHORIZED",
                                        resolved_path,
                                        node.lineno,
                                        f"unauthorized local dependency edge {current_label!r} -> {top!r}",
                                    )
                                if local_path.resolve() not in queued:
                                    queued.add(local_path.resolve())
                                    queue.append((top, local_path))
                elif isinstance(node, ast.ImportFrom):
                    if node.level:
                        continue
                    module = node.module or ""
                    imports_checked += 1
                    if _banned_module(module):
                        add("Z7_CRYPTO_IMPORT", resolved_path, node.lineno, f"forbidden import {module!r}")
                    else:
                        local = _resolve_local_module(module, dependency_roots)
                        if local is None:
                            top = _module_root(module)
                            if top and top not in sys.stdlib_module_names:
                                external_imports.add(top)
                        else:
                            top, local_path = local
                            local_edges.add((current_label, top))
                            if top in BANNED_LOCAL_ROOTS:
                                add(
                                    "Z7_CRYPTO_DEPENDENCY",
                                    resolved_path,
                                    node.lineno,
                                    f"import reaches forbidden local facility {top!r}",
                                )
                            elif (
                                top != current_label
                                and (current_label, top) not in config.allowed_local_edges
                            ):
                                add(
                                    "Z7_DEPENDENCY_EDGE_UNAUTHORIZED",
                                    resolved_path,
                                    node.lineno,
                                    f"unauthorized local dependency edge {current_label!r} -> {top!r}",
                                )
                            if local_path.resolve() not in queued:
                                queued.add(local_path.resolve())
                                queue.append((top, local_path))
                elif isinstance(node, ast.Call):
                    dotted = _dotted_name(node.func)
                    if dotted in {"__import__", "importlib.import_module"}:
                        target = _constant_string(node.args[0]) if node.args else None
                        if target is None:
                            add(
                                "Z7_CRYPTO_IMPORT",
                                resolved_path,
                                node.lineno,
                                "unresolved dynamic import is forbidden",
                            )
                        elif _banned_module(target):
                            add(
                                "Z7_CRYPTO_IMPORT",
                                resolved_path,
                                node.lineno,
                                f"forbidden dynamic import {target!r}",
                            )
                    elif dotted == "importlib.util.spec_from_file_location":
                        add(
                            "Z7_CRYPTO_IMPORT",
                            resolved_path,
                            node.lineno,
                            "dynamic file-location module loading is forbidden",
                        )
                    if dotted in {"digest", "hexdigest"} or dotted.endswith(".digest") or dotted.endswith(".hexdigest"):
                        add("Z7_CRYPTO_CALL", resolved_path, node.lineno, f"forbidden digest call {dotted!r}")
                    elif any(dotted == prefix or dotted.startswith(prefix) for prefix in BANNED_CALL_PREFIXES):
                        add("Z7_CRYPTO_CALL", resolved_path, node.lineno, f"forbidden cryptography call {dotted!r}")
                    elif dotted.startswith("secrets.token_"):
                        add("Z7_CRYPTO_CALL", resolved_path, node.lineno, f"forbidden random/nonce call {dotted!r}")
                    elif dotted == "getattr" and len(node.args) >= 2:
                        attribute = _constant_string(node.args[1])
                        if attribute and _normalise(attribute) in {"digest", "hexdigest", "md5", "sha1", "sha256"}:
                            add(
                                "Z7_CRYPTO_CALL",
                                resolved_path,
                                node.lineno,
                                f"forbidden dynamic cryptography attribute {attribute!r}",
                            )
                    if dotted.startswith("subprocess.") or dotted in {
                        "os.execv",
                        "os.execve",
                        "os.execvp",
                        "os.execvpe",
                        "os.popen",
                        "os.system",
                    }:
                        if any(
                            isinstance(item, ast.Constant)
                            and isinstance(item.value, str)
                            and BANNED_CLI_RE.search(item.value)
                            for item in ast.walk(node)
                        ):
                            add(
                                "Z7_CRYPTO_CALL",
                                resolved_path,
                                node.lineno,
                                "forbidden cryptography command-line invocation",
                            )
                if isinstance(node, ast.AnnAssign):
                    for name in _target_names(node.target):
                        if _banned_field(name):
                            add("Z7_CRYPTO_FIELD", resolved_path, node.lineno, f"forbidden field {name!r}")
                    if node.value is not None and _sha_value(_constant_string(node.value)):
                        add(
                            "Z7_SHA_UNAUTHORIZED",
                            resolved_path,
                            node.lineno,
                            f"unauthorized digest default {_constant_string(node.value)!r}",
                        )
                elif isinstance(node, ast.Assign):
                    for target in node.targets:
                        for name in _target_names(target):
                            if _banned_field(name):
                                add("Z7_CRYPTO_FIELD", resolved_path, node.lineno, f"forbidden field {name!r}")
                    if _sha_value(_constant_string(node.value)):
                        add(
                            "Z7_SHA_UNAUTHORIZED",
                            resolved_path,
                            node.lineno,
                            f"unauthorized digest default {_constant_string(node.value)!r}",
                        )
                elif isinstance(node, ast.arguments):
                    for default in [*node.defaults, *node.kw_defaults]:
                        if default is not None and _sha_value(_constant_string(default)):
                            add(
                                "Z7_SHA_UNAUTHORIZED",
                                resolved_path,
                                default.lineno,
                                f"unauthorized digest default {_constant_string(default)!r}",
                            )
                elif isinstance(node, ast.arg) and _banned_field(node.arg):
                    add("Z7_CRYPTO_FIELD", resolved_path, node.lineno, f"forbidden parameter {node.arg!r}")
                elif isinstance(node, ast.keyword):
                    if node.arg and _banned_field(node.arg):
                        add("Z7_CRYPTO_FIELD", resolved_path, node.lineno, f"forbidden keyword field {node.arg!r}")
                    if _sha_value(_constant_string(node.value)):
                        add(
                            "Z7_SHA_UNAUTHORIZED",
                            resolved_path,
                            node.lineno,
                            f"unauthorized digest value {_constant_string(node.value)!r}",
                        )
                elif isinstance(node, ast.Dict):
                    for key, value in zip(node.keys, node.values):
                        key_text = _constant_string(key) if key is not None else None
                        if key_text and _banned_field(key_text):
                            add("Z7_CRYPTO_FIELD", resolved_path, node.lineno, f"forbidden field {key_text!r}")
                        if _sha_value(_constant_string(value)):
                            add(
                                "Z7_SHA_UNAUTHORIZED",
                                resolved_path,
                                node.lineno,
                                f"unauthorized digest value {_constant_string(value)!r}",
                            )

    declared: set[str] = set()
    for manifest_path in dependency_manifests:
        declared.update(_read_dependency_manifest(manifest_path))
    if external_imports:
        if not dependency_manifests:
            for module in sorted(external_imports):
                add(
                    "Z7_DEPENDENCY_GRAPH_INCOMPLETE",
                    repo_root,
                    None,
                    f"external import {module!r} has no dependency manifest",
                )
        else:
            declared_normalised = {_normalise(_distribution_for_import(name)) for name in declared}
            for module in sorted(external_imports):
                if _normalise(_distribution_for_import(module)) not in declared_normalised:
                    add(
                        "Z7_DEPENDENCY_GRAPH_INCOMPLETE",
                        repo_root,
                        None,
                        f"external import {module!r} is not declared by supplied manifests",
                    )

    reason_code = findings[0].reason_code if findings else "Z7_GATE_OK"
    return GateResult(
        ok=not findings,
        reason_code=reason_code,
        findings=tuple(findings),
        counts={
            "files_scanned": len(scanned_files),
            "imports_checked": imports_checked,
            "local_edges": len(local_edges),
            "external_imports": len(external_imports),
            "dependency_manifests": len(dependency_manifests),
            "schema_files": len(schema_files),
            "golden_files": len(golden_files),
        },
    )


def _observations_from_payload(raw: Any) -> tuple[RefObservation, ...]:
    if not isinstance(raw, dict) or set(raw) - {"observations", "scope"}:
        raise RefInputError("INVALID_REF_REQUEST", "request must contain only observations and optional scope")
    if raw.get("scope", "single_reconcile_request") != "single_reconcile_request":
        raise RefInputError("REF_SCOPE_VIOLATION", "only single_reconcile_request scope is supported")
    values = raw.get("observations")
    if not isinstance(values, list):
        raise RefInputError("INVALID_REF_REQUEST", "observations must be a list")
    observations: list[RefObservation] = []
    for index, value in enumerate(values):
        if not isinstance(value, dict) or set(value) != {"kind", "ref", "content_b64"}:
            raise RefInputError(
                "INVALID_REF_REQUEST",
                f"observation {index} must contain exactly kind, ref, and content_b64",
            )
        try:
            ref = OpaqueRef.from_mapping(value["ref"])
            content = base64.b64decode(value["content_b64"], validate=True)
        except (binascii.Error, ValueError, TypeError) as exc:
            if isinstance(exc, RefInputError):
                raise
            raise RefInputError("INVALID_REF_CONTENT", f"observation {index} has invalid base64 content") from exc
        observations.append(RefObservation(kind=value["kind"], ref=ref, content_bytes=content))
    return tuple(observations)


def _print_json(payload: Mapping[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    gate_parser = subparsers.add_parser("gate", help="scan targets and their dependency graph")
    gate_parser.add_argument("--config", type=Path)
    gate_parser.add_argument("--repo", type=Path, default=Path("."))
    gate_parser.add_argument("--target", action="append", default=[])
    gate_parser.add_argument("--dependency-root", action="append", default=[])
    gate_parser.add_argument("--dependency-manifest", action="append", default=[])
    gate_parser.add_argument("--schema", action="append", default=[])
    gate_parser.add_argument("--golden", action="append", default=[])
    gate_parser.add_argument("--allow-edge", action="append", default=[])

    ref_parser = subparsers.add_parser("ref-conflicts", help="check one request's opaque-ref byte conflicts")
    ref_parser.add_argument("--input", type=Path)

    args = parser.parse_args(argv)
    try:
        if args.command == "gate":
            if args.config:
                if any(
                    (
                        args.target,
                        args.dependency_root,
                        args.dependency_manifest,
                        args.schema,
                        args.golden,
                        args.allow_edge,
                    )
                ):
                    raise GateConfigError("use either --config or individual gate flags, not both")
                config = load_gate_config(args.config)
            else:
                if not args.target:
                    raise GateConfigError("at least one --target is required")
                repo_root = args.repo.resolve()
                edges: list[tuple[str, str]] = []
                for edge in args.allow_edge:
                    if edge.count(":") != 1:
                        raise GateConfigError("each --allow-edge must be 'from:to'")
                    left, right = edge.split(":", 1)
                    if not left or not right:
                        raise GateConfigError("each --allow-edge must be 'from:to'")
                    edges.append((left, right))
                config = GateConfig(
                    repo_root=repo_root,
                    targets=tuple(_resolve_path(repo_root, item) for item in args.target),
                    dependency_roots=tuple(
                        _resolve_path(repo_root, item) for item in args.dependency_root
                    ),
                    dependency_manifests=tuple(
                        _resolve_path(repo_root, item) for item in args.dependency_manifest
                    ),
                    schema_files=tuple(_resolve_path(repo_root, item) for item in args.schema),
                    golden_files=tuple(_resolve_path(repo_root, item) for item in args.golden),
                    allowed_local_edges=tuple(edges),
                )
            result = run_gate(config)
            _print_json(result.to_dict())
            return 0 if result.ok else 1

        if args.input:
            raw_text = args.input.read_text(encoding="utf-8")
        else:
            raw_text = sys.stdin.read()
        try:
            raw = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise RefInputError("INVALID_REF_REQUEST", f"invalid JSON: {exc}") from exc
        result = check_ref_conflicts(_observations_from_payload(raw))
        _print_json(result.to_dict())
        return 0 if result.ok else 1
    except (GateConfigError, RefInputError) as exc:
        reason_code = getattr(exc, "reason_code", "INVALID_GATE_CONFIG")
        _print_json(
            {
                "tool": TOOL_NAME,
                "operation": args.command,
                "status": "error",
                "ok": False,
                "reason_code": reason_code,
                "detail": str(exc),
            }
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
