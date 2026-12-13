"""guard 自测：件指纹、TOML 装载即验、秘密词典装载校验、长度档解读。

跑法（以设备卡 acceptance_cmd 为准，cwd＝仓根）：
    python3 -m unittest discover -s toolkit/devices/guard/tests

只测纯函数／内存判据面：不装载真词典、不扫真文本、不写锁表。
"""
from __future__ import annotations

import _wake_stub

_wake_stub.ensure()

import tempfile  # noqa: E402
import unittest  # noqa: E402
from pathlib import Path  # noqa: E402

import guard  # noqa: E402


def _secrets_doc(**overrides):
    schema = {
        'id': 'guard-secrets@t',
        'ruling': 't',
        'len_buckets': ['1-8', '9-'],
        'placeholder': '<{rule}>',
        'surface': [{'tool': 't', 'field': 'f', 'out': 'o', 'kinds': ['pattern']}],
        'kind_scope': {'pattern': ['body'], 'seat-path': ['path']},
    }
    doc = {'schema': schema,
           'rule': [{'id': 'S1', 'kind': 'pattern', 'regex': 'abc'}]}
    for key, value in overrides.items():
        if key == 'schema':
            doc['schema'].update(value)
        elif key == 'rule':
            doc['rule'] = value
        else:
            doc['schema'][key] = value
    return doc


class CanonFingerprintTest(unittest.TestCase):
    """规范串与件指纹：键序固定、前缀由件自报、缺前缀即拒。"""

    def test_canon_sorts_keys(self):
        self.assertEqual(guard.canon({'b': 1, 'a': 2}), '{"a":2,"b":1}')

    def test_sha16_is_stable_and_discriminating(self):
        self.assertEqual(guard.sha16('a'), guard.sha16('a'))
        self.assertNotEqual(guard.sha16('a'), guard.sha16('b'))
        self.assertEqual(len(guard.sha16('a')), 16)

    def test_doc_version_uses_declared_prefix(self):
        doc = {'schema': {'fingerprint_prefix': 'g1-'}}
        self.assertEqual(guard.doc_version(doc, 'x'), 'g1-' + guard.sha16('x'))
        with self.assertRaises(guard.GuardError):
            guard.doc_version({'schema': {}}, 'x')


class LoadTomlTest(unittest.TestCase):
    """TOML 读面：好坏两径（坏件／缺件＝拒载，不降级）。"""

    def setUp(self):
        self.td = tempfile.mkdtemp()

    def test_reads_doc_and_text(self):
        path = Path(self.td) / 'a.toml'
        path.write_text('a = 1\n', encoding='utf-8')
        doc, text = guard.load_toml(path)
        self.assertEqual(doc, {'a': 1})
        self.assertEqual(text, 'a = 1\n')

    def test_missing_file_rejected(self):
        with self.assertRaises(guard.GuardError):
            guard.load_toml(Path(self.td) / 'nope.toml')

    def test_broken_toml_rejected(self):
        path = Path(self.td) / 'bad.toml'
        path.write_text('a =\n', encoding='utf-8')
        with self.assertRaises(guard.GuardError):
            guard.load_toml(path)


class ValidateSecretsTest(unittest.TestCase):
    """秘密词典装载即验：合规空单；缺段／越界／坏正则／重 id 各自点名。"""

    def test_well_formed_doc_has_no_problem(self):
        self.assertEqual(guard.validate_secrets(_secrets_doc()), [])

    def test_missing_schema_section(self):
        self.assertEqual(guard.validate_secrets({'rule': []}), ['[schema] 段缺'])

    def test_missing_required_schema_key_raises(self):
        doc = _secrets_doc()
        doc['schema'].pop('ruling')
        with self.assertRaises(guard.GuardError):
            guard.validate_secrets(doc)

    def test_kind_outside_scope(self):
        doc = _secrets_doc(rule=[{'id': 'S1', 'kind': 'nope', 'regex': 'x'}])
        problems = guard.validate_secrets(doc)
        self.assertTrue(any('不在 kind_scope 闭集' in p for p in problems), problems)

    def test_broken_regex(self):
        doc = _secrets_doc(rule=[{'id': 'S1', 'kind': 'pattern', 'regex': '('}])
        problems = guard.validate_secrets(doc)
        self.assertTrue(any('regex 编不过' in p for p in problems), problems)

    def test_duplicate_rule_id(self):
        doc = _secrets_doc(rule=[{'id': 'S1', 'kind': 'pattern', 'regex': 'a'},
                                 {'id': 'S1', 'kind': 'pattern', 'regex': 'b'}])
        problems = guard.validate_secrets(doc)
        self.assertTrue(any('id 重复' in p for p in problems), problems)

    def test_source_kind_needs_source(self):
        doc = _secrets_doc(rule=[{'id': 'S1', 'kind': 'seat-path'}])
        problems = guard.validate_secrets(doc)
        self.assertTrue(any('缺 source' in p for p in problems), problems)

    def test_surface_entry_missing_out(self):
        doc = _secrets_doc(schema={'surface': [{'tool': 't', 'field': 'f', 'kinds': []}]})
        problems = guard.validate_secrets(doc)
        self.assertTrue(any('缺 out' in p for p in problems), problems)


class BucketLabelTest(unittest.TestCase):
    """长度档标签解读：下界／上界两端，开区间上界为空。"""

    def test_low_bound(self):
        self.assertEqual(guard._bucket_low('10-20'), 10)
        self.assertIsNone(guard._bucket_low('wide'))

    def test_high_bound(self):
        self.assertEqual(guard._bucket_high('10-20'), 20)
        self.assertIsNone(guard._bucket_high('10-'))


if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'none'}
