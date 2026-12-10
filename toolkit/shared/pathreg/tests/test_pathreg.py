"""pathreg 补例：沙箱注册表由夹具自声明，不找真仓根、不数层级。

夹具用假名（``alpha/beta``、``gamma.txt``）作键 current，证明「键表 → 路径」语义；
真仓键表可读性属 root 设备自测（那边有仓根），本件不碰真盘。

跑法（导入环境由命令给，测试件零 sys.path）::

    env PYTHONPATH=<本库 src> python3 -m unittest discover -s <本库 tests>
"""
import os
import tempfile
import unittest
from pathlib import Path
import pathreg
FIXTURE_TOML = '\nschema = "test/minimal-paths@1"\n\n[[paths]]\nid = "alpha_dir"\nkind = "directory"\ncurrent = "alpha/beta"\nenv = "SIH_ALPHA_DIR"\non_missing = "fail"\n\n[[paths]]\nid = "gamma"\nkind = "file"\ncurrent = "alpha/beta/gamma.txt"\nenv = "SIH_GAMMA"\non_missing = "fail"\n\n[[paths]]\nid = "absent"\nkind = "directory"\ncurrent = "missing/leaf"\nenv = "SIH_ABSENT"\non_missing = "fail"\n'

class SandboxRegistryTest(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        registry = self.root / 'paths.toml'
        registry.write_text(FIXTURE_TOML, encoding='utf-8')
        (self.root / 'alpha' / 'beta').mkdir(parents=True)
        (self.root / 'alpha' / 'beta' / 'gamma.txt').write_text('x\n', encoding='utf-8')
        self.reg = pathreg.Registry(self.root, registry_path=registry)

    def tearDown(self):
        self._tmp.cleanup()

    def test_key_path_equals_fixture_declared_value(self):
        self.assertEqual(self.reg.path('alpha_dir'), self.reg.root / 'alpha' / 'beta')

    def test_file_key_and_join_rel(self):
        gamma = self.reg.join('alpha_dir', 'gamma.txt')
        self.assertEqual(gamma, self.reg.root / 'alpha' / 'beta' / 'gamma.txt')
        self.assertEqual(gamma, self.reg.path('gamma'))
        self.assertEqual(self.reg.rel('alpha_dir', 'gamma.txt'), 'alpha/beta/gamma.txt')

    def test_path_does_not_require_existence_but_get_does(self):
        self.assertFalse(self.reg.path('absent').exists())
        with self.assertRaises(pathreg.PathregError) as ctx:
            self.reg.get('absent')
        self.assertEqual(ctx.exception.code, 'missing_path')

    def test_env_override_applies(self):
        os.environ['SIH_ALPHA_DIR'] = 'other/place'
        try:
            self.assertEqual(self.reg.path('alpha_dir'), self.reg.root / 'other' / 'place')
        finally:
            os.environ.pop('SIH_ALPHA_DIR', None)

    def test_resolve_declared_hits_file_and_dir_and_fails_unknown(self):
        self.assertEqual(self.reg.resolve_declared('alpha/beta/gamma.txt'), self.reg.path('gamma'))
        self.assertEqual(self.reg.resolve_declared('alpha/beta/extra.toml'), self.reg.path('alpha_dir') / 'extra.toml')
        with self.assertRaises(pathreg.PathregError) as ctx:
            self.reg.resolve_declared('unknown/place.txt')
        self.assertEqual(ctx.exception.code, 'declared_unregistered')

    def test_file_key_resolves_without_requiring_existence(self):
        missing_reg = tempfile.NamedTemporaryFile('w', suffix='.toml', delete=False)
        try:
            missing_reg.write('[[paths]]\nid = "late"\nkind = "file"\ncurrent = "late/file.txt"\nenv = "SIH_LATE"\non_missing = "fail"\n')
            missing_reg.close()
            reg = pathreg.Registry(self.root, registry_path=missing_reg.name)
            resolved = reg.resolve_declared('late/file.txt')
            self.assertEqual(resolved, (self.root / 'late' / 'file.txt').resolve())
            self.assertFalse(resolved.exists())
        finally:
            os.unlink(missing_reg.name)

    def test_ambiguous_directory_keys_fail_closed(self):
        amb = self.root / 'ambiguous.toml'
        amb.write_text('[[paths]]\nid = "one"\nkind = "directory"\ncurrent = "shared/dir"\n[[paths]]\nid = "two"\nkind = "directory"\ncurrent = "shared/dir"\n', encoding='utf-8')
        reg = pathreg.Registry(self.root, registry_path=amb)
        with self.assertRaises(pathreg.PathregError) as ctx:
            reg.resolve_declared('shared/dir/file.txt')
        self.assertEqual(ctx.exception.code, 'declared_ambiguous')
        self.assertEqual(ctx.exception.extra.get('keys'), ['one', 'two'])

    def test_unknown_key_fails_closed(self):
        with self.assertRaises(pathreg.PathregError) as ctx:
            self.reg.path('no_such_key')
        self.assertEqual(ctx.exception.code, 'unknown_key')

    def test_key_without_env_column_does_not_read_environment(self):
        """负例（R96.1⑥）：没登记 ``env`` 栏的键不许读环境变量。

        夹具键 ``no_env_dir`` **不登记** ``env`` 栏——即便进程里摆着同名环境变量
        （旧口径会由键名派生 ``SIH_<键名>`` 读它），本键也只按登记的 ``current`` 解析。
        """
        no_env = self.root / 'no_env.toml'
        no_env.write_text('[[paths]]\nid = "no_env_dir"\nkind = "directory"\ncurrent = "alpha/beta/noenv"\n[[paths]]\nid = "with_env_dir"\nkind = "directory"\ncurrent = "alpha/beta/withenv"\nenv = "SIH_WITH_ENV_DIR"\n', encoding='utf-8')
        os.environ['SIH_NO_ENV_DIR'] = 'alpha/beta/elsewhere'
        os.environ['SIH_WITH_ENV_DIR'] = 'alpha/beta/elsewhere'
        reg = pathreg.Registry(self.root, registry_path=no_env)
        try:
            self.assertEqual(reg.path('no_env_dir'), reg.root / 'alpha' / 'beta' / 'noenv')
            self.assertEqual(reg.path('with_env_dir'), reg.root / 'alpha' / 'beta' / 'elsewhere')
        finally:
            os.environ.pop('SIH_NO_ENV_DIR', None)
            os.environ.pop('SIH_WITH_ENV_DIR', None)
EXCEPTION_FIXTURE_TOML = '\nschema = "test/minimal-paths@1"\n\n[[paths]]\nid = "alpha_dir"\nkind = "directory"\ncurrent = "alpha/beta"\nenv = "SIH_ALPHA_DIR"\non_missing = "fail"\n\n[[declared_exception]]\npattern = "alpha/beta/*.toml"\nkind = "glob"\nreason = "通配式：不是单一位置名"\nowner = "core/law"\n\n[[declared_exception]]\npattern = "external/ledger"\nkind = "external"\nreason = "仓外机器本地接入段"\nowner = "state/config"\n'

class ExceptionTableTest(unittest.TestCase):
    """例外表（声明面）：声明了但不作位置键的串。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        registry = self.root / 'paths.toml'
        registry.write_text(EXCEPTION_FIXTURE_TOML, encoding='utf-8')
        (self.root / 'alpha' / 'beta').mkdir(parents=True)
        self.reg = pathreg.Registry(self.root, registry_path=registry)

    def tearDown(self):
        self._tmp.cleanup()

    def test_exception_table_is_read(self):
        table = self.reg.exceptions()
        self.assertEqual(sorted(table), ['alpha/beta/*.toml', 'external/ledger'])
        self.assertEqual(table['external/ledger']['kind'], 'external')

    def test_exception_hit_is_reported(self):
        self.assertTrue(self.reg.is_exception('alpha/beta/*.toml'))
        self.assertTrue(self.reg.is_exception('external/ledger'))
        self.assertEqual(self.reg.exception_of('external/ledger')['owner'], 'state/config')

    def test_trailing_slash_is_normalized_before_lookup(self):
        self.assertTrue(self.reg.is_exception('external/ledger/'))
        self.assertTrue(self.reg.is_exception('alpha/beta/*.toml/'))

    def test_non_exception_string_is_not_declared(self):
        self.assertFalse(self.reg.is_exception('alpha/beta'))
        self.assertIsNone(self.reg.exception_of('alpha/beta'))

    def test_exception_table_does_not_resolve_paths(self):
        with self.assertRaises(pathreg.PathregError) as ctx:
            self.reg.resolve_declared('external/ledger')
        self.assertEqual(ctx.exception.code, 'declared_unregistered')

    def test_missing_required_key_fails_closed(self):
        bad = self.root / 'bad.toml'
        bad.write_text('[[paths]]\nid = "a"\nkind = "directory"\ncurrent = "a"\n[[declared_exception]]\npattern = "x"\nkind = "glob"\n', encoding='utf-8')
        with self.assertRaises(pathreg.PathregError) as ctx:
            pathreg.Registry(self.root, registry_path=bad)
        self.assertEqual(ctx.exception.code, 'registry_read')

    def test_unknown_exception_kind_fails_closed(self):
        bad = self.root / 'bad_kind.toml'
        bad.write_text('[[paths]]\nid = "a"\nkind = "directory"\ncurrent = "a"\n[[declared_exception]]\npattern = "x"\nkind = "unknown_kind"\nreason = "r"\nowner = "o"\n', encoding='utf-8')
        with self.assertRaises(pathreg.PathregError) as ctx:
            pathreg.Registry(self.root, registry_path=bad)
        self.assertEqual(ctx.exception.code, 'registry_read')

    def test_registry_without_exception_table_is_fine(self):
        plain = self.root / 'plain.toml'
        plain.write_text('[[paths]]\nid = "a"\nkind = "directory"\ncurrent = "a"\nenv = "SIH_A"\non_missing = "fail"\n', encoding='utf-8')
        reg = pathreg.Registry(self.root, registry_path=plain)
        self.assertEqual(reg.exceptions(), {})
        self.assertFalse(reg.is_exception('a'))

    def test_duplicate_exception_pattern_fails_closed(self):
        """负例：例外表同一 pattern 出现两次即红（后一条不许悄悄盖掉前一条）。"""
        dup = self.root / 'dup.toml'
        dup.write_text('[[paths]]\nid = "a"\nkind = "directory"\ncurrent = "a"\nenv = "SIH_A"\non_missing = "fail"\n[[declared_exception]]\npattern = "x/y"\nkind = "glob"\nreason = "r1"\nowner = "o1"\n[[declared_exception]]\npattern = "x/y"\nkind = "glob"\nreason = "r2"\nowner = "o2"\n', encoding='utf-8')
        with self.assertRaises(pathreg.PathregError) as ctx:
            pathreg.Registry(self.root, registry_path=dup)
        self.assertEqual(ctx.exception.code, 'registry_read')
        self.assertIn('pattern 重复', str(ctx.exception))
LEGACY_FIXTURE_TOML = ('[[paths]]\nid = "new_dir"\nkind = "directory"\ncurrent = "new/place/dir"\nenv = "SIH_NEW_DIR"\non_missing = "fail"\n\n'
                       '[[paths]]\nid = "new_file"\nkind = "file"\ncurrent = "new/place/dir/file.txt"\nenv = "SIH_NEW_FILE"\non_missing = "fail"\n\n'
                       '[[paths]]\nid = "sealed_dir"\nkind = "directory"\ncurrent = "sealed/place"\nstatus = "blocked"\nnotes = "退役键（封存）"\n\n'
                       '[[legacy_name]]\nold = "old/place/dir"\nkey = "new_dir"\n\n'
                       '[[legacy_name]]\nold = "old/place/file.txt"\nkey = "new_file"\n\n'
                       '[[legacy_name]]\nold = "old/sealed"\nkey = "sealed_dir"\n')
PLAIN_FIXTURE_TOML = ('[[paths]]\nid = "plain_dir"\nkind = "directory"\ncurrent = "new/place/dir"\nenv = "SIH_PLAIN_DIR"\non_missing = "fail"\n\n'
                      '[[paths]]\nid = "plain_file"\nkind = "file"\ncurrent = "new/place/dir/file.txt"\nenv = "SIH_PLAIN_FILE"\non_missing = "fail"\n')

class LegacyNameTableTest(unittest.TestCase):
    """老名对照表（R332）：老位 → 现位，装载期五闸，无该段时行为不变。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.registry = self.root / 'paths.toml'
        self.registry.write_text(LEGACY_FIXTURE_TOML, encoding='utf-8')
        (self.root / 'new' / 'place' / 'dir').mkdir(parents=True)
        (self.root / 'new' / 'place' / 'dir' / 'file.txt').write_text('x\n', encoding='utf-8')
        self.reg = pathreg.Registry(self.root, registry_path=self.registry)

    def tearDown(self):
        self._tmp.cleanup()

    def _load_with(self, text):
        reg = self.root / 'other.toml'
        reg.write_text(text, encoding='utf-8')
        return pathreg.Registry(self.root, registry_path=reg)

    def _assert_load_error(self, text, needle=None):
        with self.assertRaises(pathreg.PathregError) as ctx:
            self._load_with(text)
        self.assertEqual(ctx.exception.code, 'registry_read')
        if needle is not None:
            self.assertIn(needle, str(ctx.exception))
        return str(ctx.exception)

    def test_legacy_name_hits_file_key(self):
        resolved = self.reg.resolve_declared('old/place/file.txt')
        self.assertEqual(resolved, self.reg.path('new_file'))
        self.assertEqual(resolved, (self.root / 'new' / 'place' / 'dir' / 'file.txt').resolve())

    def test_legacy_name_hits_directory_key_with_remainder(self):
        resolved = self.reg.resolve_declared('old/place/dir/sub/x.toml')
        self.assertEqual(resolved, self.reg.path('new_dir') / 'sub' / 'x.toml')

    def test_unknown_legacy_name_still_declared_unregistered(self):
        with self.assertRaises(pathreg.PathregError) as ctx:
            self.reg.resolve_declared('old/nope/file.txt')
        self.assertEqual(ctx.exception.code, 'declared_unregistered')

    def test_duplicate_old_name_fails_closed_at_load(self):
        text = (LEGACY_FIXTURE_TOML + '\n\n[[legacy_name]]\nold = "old/place/dir"\nkey = "new_file"\n')
        self._assert_load_error(text, '重复')

    def test_old_name_colliding_with_current_fails_closed_at_load(self):
        text = (LEGACY_FIXTURE_TOML + '\n\n[[legacy_name]]\nold = "new/place/dir"\nkey = "new_dir"\n')
        self._assert_load_error(text, '撞现名')

    def test_legacy_name_to_blocked_key_raises_blocked_key(self):
        for old in ('old/sealed', 'old/sealed/sub/dir'):
            with self.assertRaises(pathreg.PathregError) as ctx:
                self.reg.resolve_declared(old)
            self.assertEqual(ctx.exception.code, 'blocked_key')

    def test_legacy_load_rejects_unknown_field_and_noncanonical_old(self):
        self._assert_load_error(LEGACY_FIXTURE_TOML + '\n\n[[legacy_name]]\nold = "old/x"\nkey = "new_dir"\nnotes = "n"\n', '未知字段')
        for old in ('../escape', '/abs/path', 'back\\slash', '', 'old//dbl', 'old/x/'):
            self._assert_load_error(LEGACY_FIXTURE_TOML + f'\n\n[[legacy_name]]\nold = {old!r}\nkey = "new_dir"\n')

    def test_registry_without_legacy_section_resolves_as_before(self):
        """硬条件：无 ``[[legacy_name]]`` 段时，全部键 current 的解析与旧实现逐名相同。"""
        reg = self._load_with(PLAIN_FIXTURE_TOML)
        self.assertFalse(getattr(reg, '_legacy_names'))
        for key in ('plain_dir', 'plain_file'):
            self.assertEqual(reg.resolve_declared(reg.rel(key)), reg.path(key))
        self.assertEqual(reg.resolve_declared('new/place/dir/extra.toml'), reg.path('plain_dir') / 'extra.toml')
        with self.assertRaises(pathreg.PathregError) as ctx:
            reg.resolve_declared('unknown/place.txt')
        self.assertEqual(ctx.exception.code, 'declared_unregistered')

LIVE_PREFIX_FIXTURE_TOML = ('[[paths]]\nid = "live_dir"\nkind = "directory"\ncurrent = "zeta/live/long"\nenv = "SIH_LIVE_DIR"\non_missing = "fail"\n\n'
                            '[[paths]]\nid = "elsewhere"\nkind = "directory"\ncurrent = "yankee/place"\nenv = "SIH_ELSEWHERE"\non_missing = "fail"\n\n'
                            '[[legacy_name]]\nold = "zeta/live"\nkey = "elsewhere"\n')

class LegacyLivePrefixTest(unittest.TestCase):
    """活键现名比老名更长时按活键：别名是兜底，不许顶掉还活着的现名。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        Path(self.root, 'zeta', 'live', 'long').mkdir(parents=True)
        Path(self.root, 'yankee', 'place').mkdir(parents=True)
        self.reg = pathreg.Registry(self.root, registry_path=self._write_temp(LIVE_PREFIX_FIXTURE_TOML))

    def _write_temp(self, text):
        path = self.root / 'paths.toml'
        path.write_text(text, encoding='utf-8')
        return path

    def tearDown(self):
        self._tmp.cleanup()

    def test_live_current_beats_shorter_legacy_prefix(self):
        self.assertEqual(self.reg.resolve_declared('zeta/live/long/x.toml'),
                         self.reg.path('live_dir').joinpath('x.toml'))
        self.assertEqual(self.reg.resolve_declared('zeta/live/other'), self.reg.path('elsewhere').joinpath('other'))
        self.assertEqual(self.reg.resolve_declared('zeta/live'), self.reg.path('elsewhere'))

if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
