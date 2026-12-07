#!/usr/bin/env python3
"""Production write-recovery precheck exams (test_production_write_recovery_policy).

Nine conditions, all true -> ``RESTORE_PRODUCTION_WRITES``.  Any single false
condition -> ``HALTED`` with that exact item as the first failure.  The check is
pure: no production access, no crypto (no digest/signature/key/nonce/cert).

Exams (T1..T9): one negative per condition (flip a single bool from all-true);
T10: all-true -> RESTORE; T11: declaration order is the report order; T12: the
contract is zero crypto (source scan); T13: ``SECOND_HUMAN_APPROVAL_REQUIRED``
is false and shared with readiness; T14: bad input fails closed.

Run::

    cd runtime && env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=.:../py python3 -B -m unittest \
      tests.test_production_write_recovery_policy -v

Chain: docs/production-write-recovery.md §3 (contract naming
``py/governance_integration/recovery_policy.py``) -> this file.
"""
from __future__ import annotations

import ast
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import governance_integration as gi  # noqa: E402
from governance_integration import readiness  # noqa: E402
from governance_integration import recovery_policy as rp  # noqa: E402

ALL = {name: True for name in rp.CONDITION_NAMES}

_CRYPTO_IMPORT_ROOTS = {
    "_hmac", "_ssl", "argon2", "bcrypt", "Crypto", "Cryptodome", "cryptography",
    "hashlib", "hmac", "jwcrypto", "jwt", "keyring", "nacl", "OpenSSL",
    "passlib", "secretstorage", "secrets", "ssl",
}


def _dotted(node: ast.AST) -> str:
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


class RecoveryPolicyTests(unittest.TestCase):
    def _one_false(self, name: str) -> rp.RecoveryVerdict:
        payload = dict(ALL)
        payload[name] = False
        return rp.ProductionWriteRecoveryPrecheck.from_mapping(payload).evaluate()

    # ── T1..T9: per-condition negative, reason names exactly that item ──
    def test_T1_through_T9_each_false_halts_with_its_own_name(self) -> None:
        for name in rp.CONDITION_NAMES:
            with self.subTest(condition=name):
                verdict = self._one_false(name)
                self.assertEqual(verdict.decision, rp.HALTED)
                self.assertEqual(verdict.first_failure, name)
                self.assertEqual(verdict.reason, dict(rp.CONDITIONS)[name])
                self.assertEqual(verdict.failed_conditions, (name,))

    # ── T10: all nine true -> RESTORE ──
    def test_T10_all_true_restores(self) -> None:
        precheck = rp.ProductionWriteRecoveryPrecheck(**ALL)
        verdict = precheck.evaluate()
        self.assertEqual(verdict.decision, rp.RESTORE_PRODUCTION_WRITES)
        self.assertIsNone(verdict.first_failure)
        self.assertIsNone(verdict.reason)
        self.assertEqual(verdict.failed_conditions, ())

    # ── T11: report order is declaration order (deterministic, first wins) ──
    def test_T11_order_is_declaration_order(self) -> None:
        payload = dict(ALL)
        for name in ("master_precheck", "writer_lock", "production_sentinel"):
            payload[name] = False
        verdict = rp.ProductionWriteRecoveryPrecheck.from_mapping(payload).evaluate()
        self.assertEqual(verdict.first_failure, "production_sentinel")
        self.assertEqual(
            verdict.failed_conditions,
            ("production_sentinel", "writer_lock", "master_precheck"),
        )
        again = rp.ProductionWriteRecoveryPrecheck.from_mapping(payload).evaluate()
        self.assertEqual(again.to_dict(), verdict.to_dict())

    # ── T12: zero crypto in the policy module and its shared-constant source ──
    def test_T12_zero_crypto_in_policy(self) -> None:
        banned_calls = ("hashlib", "hmac", "secrets", "ssl", "cryptography",
                        "bcrypt", "nacl", "Crypto", "jwt", "keyring")
        for path in (REPO / "py" / "governance_integration" / "recovery_policy.py",
                     REPO / "py" / "governance_integration" / "readiness.py"):
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        root = alias.name.split(".")[0]
                        self.assertNotIn(root, _CRYPTO_IMPORT_ROOTS,
                                         f"{path} imports {root}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    root = node.module.split(".")[0]
                    self.assertNotIn(root, _CRYPTO_IMPORT_ROOTS,
                                     f"{path} imports from {root}")
                elif isinstance(node, ast.Call):
                    name = _dotted(node.func)
                    self.assertFalse(
                        name.startswith(banned_calls) or name in (
                            "os.urandom", "getrandom.getrandom"),
                        f"{path}:{node.lineno} calls {name}",
                    )
            # No digest/token/random identifiers anywhere in the module body.
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute):
                    self.assertNotIn(
                        node.attr,
                        {"token_hex", "token_bytes", "token_urlsafe", "urandom",
                         "sha256", "sha1", "md5", "new", "digest", "hexdigest"},
                        f"{path}:{node.lineno} touches attribute {node.attr}",
                    )

    # ── T13: second human approval stays false and is the same object ──
    def test_T13_second_human_approval_not_required(self) -> None:
        self.assertIs(rp.SECOND_HUMAN_APPROVAL_REQUIRED,
                      readiness.SECOND_HUMAN_APPROVAL_REQUIRED)
        self.assertFalse(rp.SECOND_HUMAN_APPROVAL_REQUIRED)
        self.assertFalse(gi.SECOND_HUMAN_APPROVAL_REQUIRED)
        self.assertFalse(
            rp.ProductionWriteRecoveryPrecheck(**ALL).to_dict()[
                "second_human_approval_required"]
        )

    # ── T14: bad input fails closed (no guessing) ──
    def test_T14_bad_input_fails_closed(self) -> None:
        with self.assertRaises(rp.RecoveryPolicyError):
            rp.ProductionWriteRecoveryPrecheck.from_mapping(
                {**ALL, "extra_condition": True})  # type: ignore[arg-type]
        partial = dict(ALL)
        del partial["page_ledger"]
        with self.assertRaises(rp.RecoveryPolicyError):
            rp.ProductionWriteRecoveryPrecheck.from_mapping(partial)  # type: ignore[arg-type]
        with self.assertRaises(rp.RecoveryPolicyError):
            rp.ProductionWriteRecoveryPrecheck(independent_acceptance=1)  # type: ignore[arg-type]

    # ── T15: exports are on the package face (per __init__ export style) ──
    def test_T15_exports_on_package_face(self) -> None:
        for name in ("ProductionWriteRecoveryPrecheck", "RecoveryVerdict",
                     "RecoveryPolicyError", "RESTORE_PRODUCTION_WRITES", "HALTED",
                     "SECOND_HUMAN_APPROVAL_REQUIRED", "CONDITION_NAMES"):
            self.assertIn(name, gi.__all__, f"{name} missing from package __all__")
            self.assertTrue(hasattr(gi, name), f"{name} missing from package")


if __name__ == "__main__":
    unittest.main()
