"""Small, deterministic guard for secret material crossing the core boundary.

This is intentionally not a secret scanner and never parses cryptographic
material.  It rejects forbidden field names, common credential-bearing URL
parameters, and well-known PEM/JWT/bearer shapes before an adapter result can
enter the governance core.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import fields, is_dataclass
from datetime import datetime
from enum import Enum
import re
from typing import Any


class SecretMaterialError(ValueError):
    """A payload attempted to carry key, secret, token, or signature material."""


_FORBIDDEN_KEY_PARTS = (
    "private_key",
    "privatekey",
    "api_key",
    "apikey",
    "access_key",
    "accesskey",
    "secret",
    "password",
    "passwd",
    "token",
    "signature",
    "signed_assertion",
    "keyring",
    "nonce",
    "seed",
    "certificate",
    "cert_chain",
    "public_key",
    "publickey",
    "credential",
    "auth_header",
    "authorization_header",
    "cookie",
)
_FORBIDDEN_EXACT_KEYS = {"key", "headers", "authorization", "auth"}

_PEM_MARKERS = (
    "-----BEGIN PRIVATE KEY-----",
    "-----BEGIN RSA PRIVATE KEY-----",
    "-----BEGIN EC PRIVATE KEY-----",
    "-----BEGIN OPENSSH PRIVATE KEY-----",
    "-----BEGIN ENCRYPTED PRIVATE KEY-----",
    "-----BEGIN PGP SIGNATURE-----",
    "-----BEGIN CERTIFICATE-----",
    "-----BEGIN PUBLIC KEY-----",
)
_BEARER_RE = re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]+", re.IGNORECASE)
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b")
_CREDENTIAL_QUERY_RE = re.compile(
    r"(?i)(?:[?&;]|\b)['\"]?(?:access_token|refresh_token|id_token|token|api[_-]?key|"
    r"client_secret|secret|password|passwd|signature|sig|credential)['\"]?\s*[:=]"
)


def _normalized_key(key: str) -> str:
    return key.strip().lower().replace("-", "_").replace(" ", "_")


def _key_is_forbidden(key: str) -> bool:
    normalized = _normalized_key(key)
    return normalized in _FORBIDDEN_EXACT_KEYS or any(
        part in normalized for part in _FORBIDDEN_KEY_PARTS
    )


def _check_string(value: str) -> None:
    upper = value.upper()
    if any(marker in upper for marker in _PEM_MARKERS):
        raise SecretMaterialError("PEM key, signature, or certificate material is forbidden")
    if _BEARER_RE.search(value) or _JWT_RE.search(value) or _CREDENTIAL_QUERY_RE.search(value):
        raise SecretMaterialError("token or credential-bearing material is forbidden")


def assert_no_secret_material(value: Any) -> None:
    """Raise :class:`SecretMaterialError` when obvious secret material is present.

    Dataclass instances are inspected through their declared fields and their
    instance dictionary, so an illegally attached ``token``/``signature``
    attribute is rejected even when the dataclass is frozen.  Containers are
    cycle-safe and callbacks are ignored; the guard never invokes user code.
    """

    seen: set[int] = set()

    def visit(item: Any) -> None:
        if item is None or isinstance(item, (bool, int, float, datetime, Enum)):
            return
        if isinstance(item, str):
            _check_string(item)
            return
        if isinstance(item, (bytes, bytearray, memoryview)):
            raise SecretMaterialError("binary credential material is forbidden")
        if callable(item):
            return

        identity = id(item)
        if identity in seen:
            return
        seen.add(identity)

        if isinstance(item, Mapping):
            for key, child in item.items():
                if not isinstance(key, str):
                    raise SecretMaterialError("core mapping keys must be strings")
                if _key_is_forbidden(key):
                    raise SecretMaterialError(f"forbidden secret/signature field: {key}")
                visit(child)
            return

        if is_dataclass(item) and not isinstance(item, type):
            for field in fields(item):
                if _key_is_forbidden(field.name):
                    raise SecretMaterialError(
                        f"forbidden secret/signature field: {field.name}"
                    )
                visit(getattr(item, field.name))
            # Frozen dataclasses still have an instance dictionary.  Inspect it
            # to catch attributes attached after construction.
            instance_vars = getattr(item, "__dict__", None)
            if isinstance(instance_vars, Mapping):
                for key, child in instance_vars.items():
                    if not isinstance(key, str):
                        raise SecretMaterialError("core attribute names must be strings")
                    if _key_is_forbidden(key):
                        raise SecretMaterialError(
                            f"forbidden secret/signature field: {key}"
                        )
                    visit(child)
            return

        if isinstance(item, (list, tuple, set, frozenset)):
            for child in item:
                visit(child)
            return

        # Unknown objects are not part of the I3 core payload shape.  Refuse
        # them rather than allowing an opaque object to hide material.
        raise SecretMaterialError(f"unsupported core payload type: {type(item).__name__}")

    visit(value)
