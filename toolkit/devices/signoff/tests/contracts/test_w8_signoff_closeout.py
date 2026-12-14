"""R40-W8-signoff：核签设备切换后三处收尾的回归面（临时页根／隔离 HOME／临时目录）。

钉三组「改前红、改后绿」：
  一 **资产面读页账**：签落页之后资产面报 signed；签后又改件报 drift。
     （改前：`_check_from_pages` 强制 `page_face=False`，永远读封存旧账。）
  二 **「最新人签」定序**：页库迭代序＝页文件名哈希序，不是时间序；同一资产多张签时
     须按页 ts 取最晚（同 ts 按 page_id 降序），被撤页不计。
  三 **旧面红线四封存点**：旧面只审封存时点已在包仓的包——切换后新建/重产的包
     无旧账事件不红；封存点已在的包无签仍红；定不出封存点＝行为同改前。
     页账体检面（`_check_from_pages`）不适用此豁免。

全用临时目录；不写生产页根、不写生产台账、不联网、不调真模型、不签字。
"""
from __future__ import annotations
import desk_wake as _wake
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock
import signoff
from page_ledger import policy as page_policy
from page_ledger import writer as page_writer
from page_ledger.store import PageStore
TS = '2026-12-14T00:00:00Z'
ENV_KEYS = ('SIH_LEDGER_MODE_SESSION', 'SIH_LEDGER_HOME', 'SIH_LEDGER_DB')

def _session(read_mode: str, write_mode: str) -> str:
    payload = {'read_mode': read_mode, 'write_mode': write_mode, 'ticket': 'w8-signoff-test', 'by': 'test', 'at': TS}
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)

def _seed_genesis(root: Path, policy: dict) -> dict:
    """空页根先种 genesis（签收页发射要求账非空）。"""
    ar = 'ar:' + '0' * 64
    return page_writer.emit(root=root, kind='genesis', entity_key=ar, semantic_key={'archive_root': ar}, decision={'archive_root': ar, 'archive_page_count': 0}, payload={'archive_root': ar, 'archive_page_count': 0, 'ledger_version': 'page-v1', 'created_at': TS}, parents=[], refs=[f'archive:{ar}'], by='moc', via='w8-signoff-test', batch_id='batch:control', ts=TS, policy=policy)

def _fixture(root: Path, *, aid: str='A1', tokens=32000) -> tuple[Path, Path]:
    root.mkdir(parents=True, exist_ok=True)
    (root / 'data.toml').write_text(f'[profile.p]\ntokens = {tokens}\nlabel = "x"\n', encoding='utf-8')
    decl = root / 'assets.toml'
    _decl(decl, aid=aid, tokens=tokens)
    return (root, decl)

def _decl(path: Path, *, aid: str='A1', tokens=32000) -> Path:
    text = f'[[asset]]\nid = "{aid}"\npath = "data.toml"\npointer = "profile.p.tokens"\nvalue = {json.dumps(tokens)}\nbasis = "夹具：临时读数"\nnote = "临时夹具"\n'
    path.write_text(text, encoding='utf-8')
    return path

class _EnvCase(unittest.TestCase):
    """环境隔离壳：本件用到的三键原值保存／还原。"""

    def setUp(self) -> None:
        self._old_env = {k: os.environ.get(k) for k in ENV_KEYS}
        self._tmp = tempfile.TemporaryDirectory(prefix='w8-signoff-')
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        for key, old in self._old_env.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old

    def page_env(self, page_root: Path) -> None:
        os.environ['SIH_LEDGER_HOME'] = str(page_root)
        os.environ['SIH_LEDGER_DB'] = str(self.tmp / 'ledger.sqlite')
        os.environ[page_policy.SESSION_MODE_ENV] = _session('page_ledger', 'page_ledger_only')

    def legacy_env(self) -> None:
        for key in ('SIH_LEDGER_HOME', 'SIH_LEDGER_DB'):
            os.environ.pop(key, None)
        os.environ[page_policy.SESSION_MODE_ENV] = _session('legacy', 'legacy_only')

class PageAssetFaceTest(_EnvCase):
    """组一：资产面读页账签线（`_check_from_pages` 不再强制 `page_face=False`）。"""

    def setUp(self) -> None:
        super().setUp()
        self.page_root = self.tmp / 'pages'
        self.page_root.mkdir()
        self.asset_root, self.decl = _fixture(self.tmp / 'assets')
        self.store = self.tmp / 'packets'
        self.ledger = self.tmp / 'signoffs.ndjson'
        self.page_env(self.page_root)
        self.page_pol = page_policy.load_policy()
        _seed_genesis(self.page_root, self.page_pol)
        self.pol = signoff.load_policy()

    def _produce(self) -> dict:
        packet, _path = signoff.write_asset_packet('A1', self.decl, self.pol, root=self.asset_root, store=self.store)
        return packet

    def _sign(self, packet: dict) -> dict:
        result = signoff.sign_packet(packet['packet_hash'], 'moc', '夹具：页账资产签核', policy=self.pol, ledger_path=self.ledger, packet_dir=self.store)
        self.assertEqual(result['decision'], 'SIGNED', result)
        return result

    def _check(self):
        return signoff.check(policy=self.pol, packet_dir=self.store, is_committed=lambda _rel: False, assets_path=self.decl, asset_root=self.asset_root)

    def test_sign_lands_page_and_asset_face_reports_signed(self):
        packet = self._produce()
        self._sign(packet)
        kinds = [page['kind'] for page in PageStore(self.page_root, policy=self.page_pol).iter_pages()]
        self.assertIn('signoff_human', kinds)
        problems, stats = self._check()
        row = stats['assets']['rows'][0]
        self.assertEqual(row['status'], 'signed', (row, problems))
        self.assertEqual(stats['assets']['signed'], 1, stats['assets'])
        self.assertFalse([p for p in problems if '资产漂移' in p], problems)

    def test_change_after_sign_reports_drift(self):
        packet = self._produce()
        self._sign(packet)
        (self.asset_root / 'data.toml').write_text('[profile.p]\ntokens = 64000\nlabel = "x"\n', encoding='utf-8')
        _decl(self.decl, tokens=64000)
        problems, stats = self._check()
        row = stats['assets']['rows'][0]
        self.assertEqual(row['status'], 'drift', (row, problems))
        self.assertTrue(any(('资产漂移' in p and '签后目标已变' in p for p in problems)), problems)

class LatestByPageTsTest(_EnvCase):
    """组二：最新人签按页 ts（同 ts 按 page_id 降序），不按页库迭代序（文件名哈希序）。"""

    def setUp(self) -> None:
        super().setUp()
        self.asset_root, self.decl = _fixture(self.tmp / 'assets', tokens=32000)
        self.store = self.tmp / 'packets'
        self.pol = signoff.load_policy()
        self.p_early = signoff.build_asset_packet('A1', self.decl, self.pol, root=self.asset_root)
        signoff.write_packet_file(self.p_early, 'w8-A1-early', self.pol, store=self.store)
        (self.asset_root / 'data.toml').write_text('[profile.p]\ntokens = 64000\nlabel = "x"\n', encoding='utf-8')
        _decl(self.decl, tokens=64000)
        self.p_late = signoff.build_asset_packet('A1', self.decl, self.pol, root=self.asset_root)
        signoff.write_packet_file(self.p_late, 'w8-A1-late', self.pol, store=self.store)
        self.packets = dict(signoff._scan_packets(self.store))

    def test_selector_orders_by_ts_then_page_id_not_iteration(self):
        """探针：页 ID 哈希序与时间序相反（晚签 ID 小、早签 ID 大）——旧法取迭代末＝早签。"""
        late = {'kind': 'human_signed', 'packet_hash': self.p_late['packet_hash'], 'page_id': 'pg:' + '0' * 64, 'ts': '2026-12-14T00:00:02Z'}
        early = {'kind': 'human_signed', 'packet_hash': self.p_early['packet_hash'], 'page_id': 'pg:' + 'f' * 64, 'ts': '2026-12-14T00:00:01Z'}
        self.assertEqual(sorted([late, early], key=lambda ev: ev['page_id'])[-1]['ts'], early['ts'])
        latest = signoff._latest_asset_signatures([late, early], self.packets, set(), page_mode=True)
        self.assertEqual(latest, {'A1': 0})
        latest_retracted = signoff._latest_asset_signatures([late, early], self.packets, {0}, page_mode=True)
        self.assertEqual(latest_retracted, {'A1': 1})

    def test_asset_face_reads_late_page(self):
        """资产面取时间晚的那张：页迭代序末位是早签，仍须报 signed（不是 drift）。"""
        late = {'kind': 'signoff_human', 'page_id': 'pg:' + '0' * 64, 'ts': '2026-12-14T00:00:02Z', 'public': {'decision': 'sign', 'packet_hash': self.p_late['packet_hash']}}
        early = {'kind': 'signoff_human', 'page_id': 'pg:' + 'f' * 64, 'ts': '2026-12-14T00:00:01Z', 'public': {'decision': 'sign', 'packet_hash': self.p_early['packet_hash']}}
        page_root = self.tmp / 'pages'
        page_root.mkdir()
        self.page_env(page_root)
        with mock.patch.object(signoff, '_page_signoff_pages', lambda root, pol=None: [late, early]):
            problems, rows = signoff.check_assets(declaration_path=self.decl, packet_dir=self.store, policy=self.pol, root=self.asset_root)
        self.assertEqual(rows[0]['status'], 'signed', (rows[0], problems))
        self.assertEqual(rows[0]['packet_hash'], self.p_late['packet_hash'])

class OldFaceSealPointTest(_EnvCase):
    """组三：旧面红线四只审封存时点已在包仓的包；定不出封存点＝改前行为。"""

    def setUp(self) -> None:
        super().setUp()
        self.asset_root, self.decl = _fixture(self.tmp / 'assets')
        self.store = self.tmp / 'packets'
        self.ledger = self.tmp / 'signoffs.ndjson'
        self.pol = signoff.load_policy()
        self.packet, _ = signoff.write_asset_packet('A1', self.decl, self.pol, root=self.asset_root, store=self.store)
        self.legacy_env()

    def _check(self, **kw):
        return signoff.check(ledger_path=self.ledger, policy=self.pol, packet_dir=self.store, is_committed=lambda _rel: True, assets_path=self.decl, asset_root=self.asset_root, **kw)

    @staticmethod
    def _redline(problems) -> list[str]:
        return [p for p in problems if '包无签/驳事件' in p]

    def test_post_seal_packet_not_red(self):
        problems, _stats = self._check(is_packet_sealed=lambda _rel, _ph: False)
        self.assertEqual(self._redline(problems), [], problems)

    def test_seal_point_packet_still_red(self):
        problems, _stats = self._check(is_packet_sealed=lambda _rel, _ph: True)
        self.assertTrue(any('assert-A1' in p for p in self._redline(problems)), problems)

    def test_no_seal_point_behaves_old(self):
        with mock.patch.object(signoff, '_seal_commit', lambda: None):
            problems, _stats = self._check(seal_face=True)
        self.assertTrue(self._redline(problems), problems)

    def test_real_seal_predicate_distinguishes_reproduced_packet(self):
        """真实封存面：A4 重产包（同路径换了身份）＝切换后新建；A6 包＝封存点已在。"""
        commit = signoff._seal_commit()
        self.assertTrue(commit)
        store = _wake.path('file_generated_model_signoff_packets')
        for aid, want in (('A4', False), ('A6', True)):
            tag = f'assert-{aid}'
            packets = signoff.scan_packets(store)
            found = [(ph, doc) for ph, (t, doc) in packets.items() if t == tag]
            self.assertEqual(len(found), 1, (aid, tag))
            ph, doc = found[0]
            rel = signoff._packet_rel(store, tag)
            self.assertEqual(signoff._packet_sealed(rel, ph, seal_commit=commit), want, (aid, tag, ph))
        self.assertTrue(signoff._packet_sealed('x.json', 'ph:' + '0' * 16, seal_commit=''))

if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
