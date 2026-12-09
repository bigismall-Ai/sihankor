"""Production write-recovery precheck exams (test_production_write_recovery_policy).

Nine conditions, all true -> ``RESTORE_PRODUCTION_WRITES``.  Any single false
condition -> ``HALTED`` with that exact item as the first failure.  The check is
pure: no production access, no crypto (no digest/signature/key/nonce/cert).

Exams (T1..T9): one negative per condition (flip a single bool from all-true);
T10: all-true -> RESTORE; T11: declaration order is the report order; T12: the
contract is zero crypto (source scan); T13: ``SECOND_HUMAN_APPROVAL_REQUIRED``
is false and shared with readiness; T14: bad input fails closed.

Run::

    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）


Chain: docs/production-write-recovery.md §3 (contract naming
``py/governance_integration/recovery_policy.py``) -> this file.
"""
from __future__ import annotations
import desk_wake as _wake
import ast
import sys
import unittest
from pathlib import Path
import governance_integration as gi
from governance_integration import readiness
from governance_integration import recovery_policy as rp
REPO = _wake.project_dir(Path(__file__))
ALL = {name: True for name in rp.CONDITION_NAMES}
_CRYPTO_IMPORT_ROOTS = {'_hmac', '_ssl', 'argon2', 'bcrypt', 'Crypto', 'Cryptodome', 'cryptography', 'hashlib', 'hmac', 'jwcrypto', 'jwt', 'keyring', 'nacl', 'OpenSSL', 'passlib', 'secretstorage', 'secrets', 'ssl'}

def _dotted(node: ast.AST) -> str:
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return '.'.join(reversed(parts))

class RecoveryPolicyTests(unittest.TestCase):

    def _one_false(self, name: str) -> rp.RecoveryVerdict:
        payload = dict(ALL)
        payload[name] = False
        return rp.ProductionWriteRecoveryPrecheck.from_mapping(payload).evaluate()

    def test_T1_through_T9_each_false_halts_with_its_own_name(self) -> None:
        for name in rp.CONDITION_NAMES:
            with self.subTest(condition=name):
                verdict = self._one_false(name)
                self.assertEqual(verdict.decision, rp.HALTED)
                self.assertEqual(verdict.first_failure, name)
                self.assertEqual(verdict.reason, dict(rp.CONDITIONS)[name])
                self.assertEqual(verdict.failed_conditions, (name,))

    def test_T10_all_true_restores(self) -> None:
        precheck = rp.ProductionWriteRecoveryPrecheck(**ALL)
        verdict = precheck.evaluate()
        self.assertEqual(verdict.decision, rp.RESTORE_PRODUCTION_WRITES)
        self.assertIsNone(verdict.first_failure)
        self.assertIsNone(verdict.reason)
        self.assertEqual(verdict.failed_conditions, ())

    def test_T11_order_is_declaration_order(self) -> None:
        payload = dict(ALL)
        for name in ('master_precheck', 'writer_lock', 'production_sentinel'):
            payload[name] = False
        verdict = rp.ProductionWriteRecoveryPrecheck.from_mapping(payload).evaluate()
        self.assertEqual(verdict.first_failure, 'production_sentinel')
        self.assertEqual(verdict.failed_conditions, ('production_sentinel', 'writer_lock', 'master_precheck'))
        again = rp.ProductionWriteRecoveryPrecheck.from_mapping(payload).evaluate()
        self.assertEqual(again.to_dict(), verdict.to_dict())

    def test_T12_zero_crypto_in_policy(self) -> None:
        banned_calls = ('hashlib', 'hmac', 'secrets', 'ssl', 'cryptography', 'bcrypt', 'nacl', 'Crypto', 'jwt', 'keyring')
        for path in (REPO / 'py' / 'governance_integration' / 'recovery_policy.py', REPO / 'py' / 'governance_integration' / 'readiness.py'):
            source = path.read_text(encoding='utf-8')
            tree = ast.parse(source, filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        root = alias.name.split('.')[0]
                        self.assertNotIn(root, _CRYPTO_IMPORT_ROOTS, f'{path} imports {root}')
                elif isinstance(node, ast.ImportFrom) and node.module:
                    root = node.module.split('.')[0]
                    self.assertNotIn(root, _CRYPTO_IMPORT_ROOTS, f'{path} imports from {root}')
                elif isinstance(node, ast.Call):
                    name = _dotted(node.func)
                    self.assertFalse(name.startswith(banned_calls) or name in ('os.urandom', 'getrandom.getrandom'), f'{path}:{node.lineno} calls {name}')
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute):
                    self.assertNotIn(node.attr, {'token_hex', 'token_bytes', 'token_urlsafe', 'urandom', 'sha256', 'sha1', 'md5', 'new', 'digest', 'hexdigest'}, f'{path}:{node.lineno} touches attribute {node.attr}')

    def test_T13_second_human_approval_not_required(self) -> None:
        self.assertIs(rp.SECOND_HUMAN_APPROVAL_REQUIRED, readiness.SECOND_HUMAN_APPROVAL_REQUIRED)
        self.assertFalse(rp.SECOND_HUMAN_APPROVAL_REQUIRED)
        self.assertFalse(gi.SECOND_HUMAN_APPROVAL_REQUIRED)
        self.assertFalse(rp.ProductionWriteRecoveryPrecheck(**ALL).to_dict()['second_human_approval_required'])

    def test_T14_bad_input_fails_closed(self) -> None:
        with self.assertRaises(rp.RecoveryPolicyError):
            rp.ProductionWriteRecoveryPrecheck.from_mapping({**ALL, 'extra_condition': True})
        partial = dict(ALL)
        del partial['page_ledger']
        with self.assertRaises(rp.RecoveryPolicyError):
            rp.ProductionWriteRecoveryPrecheck.from_mapping(partial)
        with self.assertRaises(rp.RecoveryPolicyError):
            rp.ProductionWriteRecoveryPrecheck(independent_acceptance=1)

    def test_T15_exports_on_package_face(self) -> None:
        for name in ('ProductionWriteRecoveryPrecheck', 'RecoveryVerdict', 'RecoveryPolicyError', 'RESTORE_PRODUCTION_WRITES', 'HALTED', 'SECOND_HUMAN_APPROVAL_REQUIRED', 'CONDITION_NAMES'):
            self.assertIn(name, gi.__all__, f'{name} missing from package __all__')
            self.assertTrue(hasattr(gi, name), f'{name} missing from package')
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'target': 'toolkit/devices/governance-integration/tests/unit/test_production_write_recovery_policy.py', 'env': {}, 'ledger': 'sandbox'}
