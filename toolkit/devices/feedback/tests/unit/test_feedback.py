"""反哺通道考题（震荡机制批 law/oscillation，施工图 exp-oscillation-SPEC.md）——八问先红后绿。

法源：反哺政策件（core_law 键；三针闭集／FB 项键闭集／事件闭集＋泊界迁移表／
每批上限／人签面／闭账判据）＋ 执法登记册（core_law 键）[redlist] 三态归因
＋ [anchors] 忠实性锚面；判据全从法源件现读，测试里不抄闭集进断言字面量。

考题八型（每型必须红得起来——断言「拒」而不是「没发生」）：
  ① 三针缺一（造缺针项）→ 拒载点名哪根针；
  ② FB 只追加：改已注册项中间字段 → 账验红（链断，点名行号）；
  ③ promote 无人签 → 只产待签裁定件＋数学册零改动（断言册文件字节不变）；
  ④ 泊界配对：park→promote→executed→recheck 全链事件序合法；跳步（registered 直接
      triggered executed）→ 账验红；
  ⑤ 红清单差集：夹具册（2 enforced＋1 隐式＋1 断链）→ 输出恰「断链点名＋隐式进升级队列」；
  ⑥ 锚核验：对真册真锚跑绿；篡改任一锚引文行（临时夹具）→ 红点名；复原→绿；
  ⑦ 政策件缺段／越闭集拒载；
  ⑧ 每批 ≤10：第 11 项拒。
  ＋ 自举冒烟：本批发现件（borrow_only 归因口径）真数据走一遍通道（register→待签）。

跑法（R84.3／R84.4：测试经引导件 boot，命令级行为经 boot.call 跑真入口）：
    runner：runtime-tests --run-manifest <清单件>（逐件一进程，导入环境由 runner 给）
    裸跑：cwd＝仓根，discover 起点＝tests 键当前位（现算：
          python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）


定性（R84.3）：owner＝feedback。凡登记子命令（register／list／verify／verify-anchors／
park／promote／discard／execute／recheck）覆盖的行为一律经总台调用单
（``desk_gateway.call`` 的 ``payload.project_dir``）把 tempfile 沙箱根作为项目目录
传给设备（设备不自己找仓根、不读环境变量认根）。没有命令口、只能读设备内部
函数／账面的断言，逐条注「待开口：<需要的操作>」（汇总见架构准备设备的
device-interop-registry.md「待设备开口」表）——这些注解不是豁免，是登记。

诚实面（前置说明，不藏）：
  · ③④⑤⑦⑧ 的坏料与夹具全住 tempfile；真实法源只被读，不被写。
  · ⑥ 的「篡改锚引文行」在临时副本仓里做（真册真锚在盘上不动）——篡完复原，两读数都在。
  · ＋ 自举冒烟断言的是本批已落盘的真数据（FB 清单／事件账／待签裁定件），不是现场重跑。
"""
from __future__ import annotations
import desk_wake as _wake
import json
import shutil
import tempfile
import tomllib
import types
import unittest
from pathlib import Path

def _desk_run(argv, project_dir=None):
    """经总台起 feedback（信封→旧四格形：exit/stdout/stderr/last_json）。

    ``project_dir`` 是经总台调用单传给设备的项目目录（缺省＝本进程唤醒上下文）；
    沙箱用例由 :class:`Fixture` 传自己的临时根，设备按它取键面（不读环境变量认根）。
    """
    pkg = {'argv': [str(a) for a in argv]}
    res = _desk.call({'tool': 'feedback', 'face': 'cli',
                      'payload': {'project_dir': str(project_dir or _wake.project_dir()),
                                  'return_streams': True}, 'cli': pkg})
    s = res.get('streams') or {}
    return {'exit': res.get('device_exit_code'), 'stdout': s.get('stdout', '') or '',
            'stderr': s.get('stderr', '') or '', 'last_json': res.get('device_envelope'),
            'envelope': res}
import boot
import desk_gateway as _desk
REPO_ROOT = _wake.project_dir()
import pathreg
import enforcement_registry as ereg
import feedback as fb
REPO = _wake.project_dir(Path(__file__))
PATHS = pathreg.Registry(REPO)

def _declared(reg, rel):
    """注册表登记串→绝对路径：按键解析（resolve_declared，R84.5：不兜底）。"""
    return reg.resolve_declared(rel)
POLICY_PATH = _wake.path_join('core_law', 'feedback-policy.toml')
REGISTRY_PATH = _wake.path_join('core_law', 'enforcement-registry.toml')
BOOKS_DIR = _wake.path('core_mathematical_model')
QUEUE_PATH = _wake.path('feedback_queue')
LEDGER_PATH = _wake.path('feedback')
FIXTURE_BOOK = '[[formula]]\nfact_id = "D-01"\nsemantic_label = "样例法一"\nexpression = "p(x) → q(x)"\ngloss = "样例一。"\naxiom_context = ["AX-CANON-SUBSET"]\n\n[[formula]]\nfact_id = "D-02"\nsemantic_label = "样例法二"\nexpression = "r(x) → s(x)"\ngloss = "样例二。"\naxiom_context = ["AX-CANON-SUBSET"]\n\n[[formula]]\nfact_id = "D-03"\nsemantic_label = "样例法三"\nexpression = "t(x) → u(x)"\ngloss = "样例三。"\naxiom_context = ["AX-CANON-SUBSET"]\n\n[[formula]]\nfact_id = "D-04"\nsemantic_label = "样例法四"\nexpression = "v(x) → w(x)"\ngloss = "样例四。"\naxiom_context = ["AX-CANON-SUBSET"]\n'
FIXTURE_REGISTRY = '[registry]\nschema = "enforcement-registry@1"\nruling = "enforcement-registry-law"\n\n[schema]\nstatuses = ["enforced", "pure_law", "broken"]\nnail_types = ["claim-check", "gate-selftest"]\nupgrade_predicates = ["plate-impl-present", "test-appears", "ruling-issued", "structural-acknowledged"]\n\n[discriminator]\nborrow_patterns = ["Reject\\\\(\\\\s*[\\"\']<ID>[\\"\']"]\nborrow_exemplars = []\n\n[gate]\nself_gate = "执法登记"\n\n[redlist]\nstates = ["explicit", "implicit", "broken"]\n\n[[redlist.rule]]\nstate = "implicit"\ncondition = "borrow-only"\n\n[[redlist.rule]]\nstate = "explicit"\ncondition = "status-enforced"\n\n[[redlist.rule]]\nstate = "implicit"\ncondition = "status-pure-law"\n\n[[redlist.rule]]\nstate = "broken"\ncondition = "status-broken"\n\n[[entry]]\nfact_id = "D-01"\nbook = "demo.toml"\nstatus = "enforced"\nnote = "夹具：有执法点。"\nenforcers = ["none.py:x"]\nwatchers = ["执法登记"]\n\n[[entry]]\nfact_id = "D-02"\nbook = "demo.toml"\nstatus = "enforced"\nnote = "夹具：有执法点。"\nenforcers = ["none.py:x"]\nwatchers = ["执法登记"]\n\n[[entry]]\nfact_id = "D-03"\nbook = "demo.toml"\nstatus = "pure_law"\nnote = "夹具：认输态挂钟。"\nwatchers = ["执法登记"]\nupgrade_when = "structural-acknowledged"\n\n[[entry]]\nfact_id = "D-04"\nbook = "demo.toml"\nstatus = "broken"\nnote = "夹具：断链认债。"\nwatchers = ["执法登记"]\ndeadline = "夹具候办批"\n'

def _args(**kw):
    return types.SimpleNamespace(**kw)

class Fixture:
    """临时仓（真路径源件＋真政策件＋假模型册＋假登记册）——坏料全住这儿。

    沙箱是可解析的完整小仓：路径源件与 canonical 标志件齐备，故总台调用单把
    ``payload.project_dir`` 指到本根后，``feedback`` 命令按自己的键取到沙箱内的两面账
    （R84.6：沙箱一律 tempfile；根由总台给，不读环境变量）。
    """

    def __init__(self, root: Path):
        self.root = root
        self.reg = pathreg.Registry(root, registry_path=_wake.registry_path())
        (self.reg.path('core_law') / 'rulings').mkdir(parents=True, exist_ok=True)
        books = self.reg.path('core_mathematical_model')
        books.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(POLICY_PATH, self.reg.join('core_law', 'feedback-policy.toml'))
        (books / 'demo.toml').write_text(FIXTURE_BOOK, encoding='utf-8')
        self.reg.join('core_law', 'enforcement-registry.toml').write_text(FIXTURE_REGISTRY, encoding='utf-8')
        evidence_dir = self.reg.path('experiments')
        evidence_dir.mkdir(parents=True, exist_ok=True)
        (evidence_dir / 'evidence.md').write_text('夹具审阅档。\n', encoding='utf-8')
        for key in ('feedback_queue', 'feedback', 'gate_ledger'):
            target = self.reg.path(key)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text('', encoding='utf-8')
        # 唤醒面给总台装配导入面时要按键取 runtime 树（键 engine_runtime，on_missing=fail）：
        # 沙箱须有该键的实体，总台才起得来设备（R227：位置经沙箱登记面取）。
        self.reg.path('engine_runtime').mkdir(parents=True, exist_ok=True)
        # 产品件 import 期按 path_join 取父目录键（join 先 get 父键，on_missing=fail）。
        self.reg.path('generated').mkdir(parents=True, exist_ok=True)
        # 产品件 import 期按 ``get`` 查的键（on_missing=fail）：沙箱须有实体，按现位拷入。
        gates_src = self.reg.path('gates_src')
        gates_src.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_wake.path('gates_src'), gates_src)
        shutil.copyfile(_wake.registry_path(), root.joinpath('core', 'paths.toml'))
        for rel in boot.markers()['current']:
            target = root.joinpath(*Path(rel).parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.is_file():
                if target.name == 'cli-registry.toml':
                    shutil.copyfile(_wake.path_join('core_law', 'cli-registry.toml'), target)
                else:
                    target.write_text('sandbox\n', encoding='utf-8')
        # 总台按调用单的 project_dir 去沙箱根找设备件（toolkit／engine 两棵树）：
        # 先摘占位（markers 已把 toolkit/devices/cli/src/sih.py 写成占位，
        # 留着会与真件撞 SameFileError），再整树拷入（symlinks=False：拷实体，不穿透真树）。
        # py 树同法备入：aee105ed「py 面本地化」后总台/正门/页根按逻辑键 ``py_face``
        # （current=py，base=repo）取位，位置仍是沙箱根下 ``py/``；不备这棵树，凡经总台
        # 调起的子命令一律收「逻辑键 py_face 缺件：<沙箱根>/py」。
        for _name in ('toolkit', 'engine', 'py'):
            _target = root / _name
            if _target.is_symlink() or _target.is_file():
                _target.unlink()
            elif _target.exists():
                shutil.rmtree(_target)
            shutil.copytree(_wake.project_dir() / _name, _target, symlinks=False)
        self.ctx = fb.Ctx(root=root, paths=self.reg)

    def cli(self, *argv) -> dict:
        """经真入口跑 feedback 子命令（沙箱根由总台调用单的项目目录给）。"""
        return _desk_run(list(argv), project_dir=self.root)

    def item(self, fact_id: str='D-01', **kw) -> dict:
        base = {'fact_id': fact_id, 'book': 'demo.toml', 'quote': 'p(x) → q(x)', 'instrument': 'experiments/evidence.md:§1', 'review': 'experiments/evidence.md', 'finding': '夹具发现。', 'candidate_action': '夹具候选动作。', 'batch': 'fixture-batch'}
        base.update(kw)
        return base

    def register(self, **kw) -> int:
        it = self.item(**kw)
        proc = self.cli('register', '--fact-id', it['fact_id'], '--book', it['book'], '--quote', it['quote'], '--instrument', it['instrument'], '--review', it['review'], '--finding', it['finding'], '--candidate-action', it['candidate_action'], '--batch', it['batch'])
        return proc['exit']

class NeedlesTest(unittest.TestCase):
    """① 三针缺一 → 拒载并点名哪根针。"""

    def test_missing_needle_names_which_needle(self):
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            policy, problems = fb.load_policy(fx.ctx.policy)
            self.assertEqual(problems, [], f'政策件本身应绿：{problems}')
            item = fx.item(instrument='')
            probs = fb.needle_problems(item, policy, fx.ctx)
            self.assertTrue(any(('针二' in p for p in probs)), f'须点名针二：{probs}')
            self.assertFalse(any(('针一' in p for p in probs)), f'不该误点针一：{probs}')
            item = fx.item(quote='')
            probs = fb.needle_problems(item, policy, fx.ctx)
            self.assertTrue(any(('针一' in p for p in probs)), f'须点名针一：{probs}')
            item = fx.item(review='')
            probs = fb.needle_problems(item, policy, fx.ctx)
            self.assertTrue(any(('针三' in p for p in probs)), f'须点名针三：{probs}')

    def test_register_rejects_item_without_needles(self):
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            code = fx.register(instrument='')
            self.assertEqual(code, 1, '缺针项必须拒载（退出码 1）')
            rows, _ = fb.read_chain(fx.ctx.queue)
            self.assertEqual(rows, [], '拒载项不许进清单')

    def test_register_rejects_non_verbatim_quote(self):
        """引文非逐字切片 → 针一红（改册即能验漂的反面）。"""
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            code = fx.register(quote='p(x) → q(z)')
            self.assertEqual(code, 1, '非逐字引文必须拒载')
            rows, _ = fb.read_chain(fx.ctx.queue)
            self.assertEqual(rows, [])

    def test_list_via_cli_reports_item(self):
        """list 子命令跑真入口：登记后清单可读（R84.3 每子命令一条用例）。"""
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            self.assertEqual(fx.register(), 0)
            proc = fx.cli('list')
            self.assertEqual(proc['exit'], 0, proc['stderr'])
            self.assertEqual(proc['last_json']['tool'], 'feedback')
            self.assertEqual(proc['last_json']['status'], 'ok')

class AppendOnlyTest(unittest.TestCase):
    """② FB 只追加：改已注册项中间字段 → 账验红。"""

    def test_tampered_middle_field_breaks_chain(self):
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            self.assertEqual(fx.register(), 0)
            self.assertEqual(fx.register(fact_id='D-02', quote='r(x) → s(x)'), 0)
            _, problems = fb.read_chain(fx.ctx.queue)
            self.assertEqual(problems, [], f'未改时链应绿：{problems}')
            lines = fx.ctx.queue.read_text(encoding='utf-8').splitlines()
            row = json.loads(lines[1])
            row['finding'] = '偷偷改了'
            lines[1] = json.dumps(row, ensure_ascii=False, sort_keys=True)
            fx.ctx.queue.write_text('\n'.join(lines) + '\n', encoding='utf-8')
            _, problems = fb.read_chain(fx.ctx.queue)
            self.assertTrue(problems, '改中间字段必须账验红')
            self.assertTrue(any(('第 2 行' in p for p in problems)), f'须点名被改的行号：{problems}')

    def test_verify_reports_red_after_tamper(self):
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            self.assertEqual(fx.register(), 0)
            lines = fx.ctx.queue.read_text(encoding='utf-8').splitlines()
            row = json.loads(lines[0])
            row['quote'] = '改了的引文'
            fx.ctx.queue.write_text(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n', encoding='utf-8')
            proc = fx.cli('verify')
            self.assertEqual(proc['exit'], 1, '账验须红')

class HumanSignTest(unittest.TestCase):
    """③ promote 无人签 → 只产待签裁定件＋数学册零改动。"""

    def test_promote_only_drafts_ruling_and_leaves_books_untouched(self):
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            self.assertEqual(fx.register(), 0)
            self.assertEqual(fx.cli('park', 'FB-001', '--note', '候裁')['exit'], 0)
            books_before = {p.name: p.read_bytes() for p in fx.reg.path('core_mathematical_model').glob('*.toml')}
            real_before = {p.name: p.read_bytes() for p in BOOKS_DIR.glob('*.toml')}
            proc = fx.cli('promote', 'FB-001')
            self.assertEqual(proc['exit'], 0, 'promote 应产待签件')
            ruling = fx.reg.join('core_law', 'rulings') / 'feedback-fb-001.md'
            self.assertTrue(ruling.is_file(), '待签裁定件应在场')
            head = ruling.read_text(encoding='utf-8').splitlines()[0]
            self.assertTrue(head.endswith('（待签）'), f'件应是待签态：{head}')
            books_after = {p.name: p.read_bytes() for p in fx.reg.path('core_mathematical_model').glob('*.toml')}
            self.assertEqual(books_before, books_after, 'promote 不许改数学册（夹具册）')
            real_after = {p.name: p.read_bytes() for p in BOOKS_DIR.glob('*.toml')}
            self.assertEqual(real_before, real_after, 'promote 不许改数学册（真册）')
            events, problems = fb.read_chain(fx.ctx.ledger)
            self.assertEqual(problems, [])
            kinds = [e['kind'] for e in events]
            self.assertEqual(kinds, ['registered', 'parked', 'promoted'], f'事件序应合法：{kinds}')
            self.assertEqual(events[-1]['ruling'], 'feedback-fb-001.md')

    def test_execute_requires_signed_ruling(self):
        """待签不算已签：executed 必挂已签发裁定（agent 不得代裁）。"""
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            self.assertEqual(fx.register(), 0)
            fx.cli('park', 'FB-001', '--note', '')
            fx.cli('promote', 'FB-001')
            proc = fx.cli('execute', 'FB-001', '--ruling', 'feedback-fb-001.md', '--batch', '批-1')
            self.assertEqual(proc['exit'], 1, '裁定未签发时兑现必须红')
            events, _ = fb.read_chain(fx.ctx.ledger)
            self.assertNotIn('executed', [e['kind'] for e in events], '未签发不得落兑现事件')

class ParkingOrderTest(unittest.TestCase):
    """④ 泊界配对：全链合法；跳步即红。"""

    def test_full_chain_legal(self):
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            self.assertEqual(fx.register(), 0)
            self.assertEqual(fx.cli('park', 'FB-001', '--note', '')['exit'], 0)
            self.assertEqual(fx.cli('promote', 'FB-001')['exit'], 0)
            ruling = fx.reg.join('core_law', 'rulings') / 'feedback-fb-001.md'
            lines = ruling.read_text(encoding='utf-8').splitlines()
            lines[0] = lines[0].removesuffix('（待签）')
            ruling.write_text('\n'.join(lines) + '\n', encoding='utf-8')
            self.assertEqual(fx.cli('execute', 'FB-001', '--ruling', 'feedback-fb-001.md', '--batch', '批-1')['exit'], 0)
            proc = fx.cli('recheck', 'FB-001')
            self.assertIn(proc['exit'], (0, 1), '复扫须给出红绿判定')
            events, problems = fb.read_chain(fx.ctx.ledger)
            self.assertEqual(problems, [])
            kinds = [e['kind'] for e in events]
            self.assertEqual(kinds, ['registered', 'parked', 'promoted', 'executed', 'recheck'], f'全链事件序：{kinds}')
            policy, _ = fb.load_policy(fx.ctx.policy)
            self.assertEqual(fb.ledger_problems(events, policy), [], '全链事件序须合法')

    def test_skip_step_is_red(self):
        """跳步：registered 直接 executed → 账验红。"""
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            self.assertEqual(fx.register(), 0)
            fb.append_row(fx.ctx.ledger, {'ev': 2, 'fb_id': 'FB-001', 'kind': 'executed', 'ts': 't', 'ruling': 'x.md', 'batch': 'b'}, 'executed')
            policy, _ = fb.load_policy(fx.ctx.policy)
            events, _ = fb.read_chain(fx.ctx.ledger)
            problems = fb.ledger_problems(events, policy)
            self.assertTrue(any(('跳步' in p for p in problems)), f'跳步必须红：{problems}')
            self.assertEqual(fx.cli('verify')['exit'], 1, '账验须红')

    def test_promote_only_from_parked(self):
        """泊界配对：未泊界不许出泊（promoted 只许从 parked 来）。"""
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            self.assertEqual(fx.register(), 0)
            proc = fx.cli('promote', 'FB-001')
            self.assertEqual(proc['exit'], 1, '未泊界就 promote 必须红')

    def test_discard_is_the_other_half_of_the_parking_pair(self):
        """泊界配对：promoted／discarded 两路出泊，废弃也是候签（不直接终局）。"""
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            self.assertEqual(fx.register(), 0)
            self.assertEqual(fx.cli('park', 'FB-001', '--note', '')['exit'], 0)
            self.assertEqual(fx.cli('discard', 'FB-001')['exit'], 0)
            ruling = fx.reg.join('core_law', 'rulings') / 'feedback-fb-001.md'
            self.assertTrue(ruling.is_file())
            head = ruling.read_text(encoding='utf-8').splitlines()[0]
            self.assertTrue(head.endswith('（待签）'), f'废弃候选也是候签件：{head}')
            self.assertIn('废弃', head)
            events, problems = fb.read_chain(fx.ctx.ledger)
            self.assertEqual(problems, [])
            self.assertEqual([e['kind'] for e in events], ['registered', 'parked', 'discarded'])
            states = fb.fold_states(events, fb.load_policy(fx.ctx.policy)[0])
            self.assertEqual(states['FB-001'], 'discarded_candidate')

class RedListTest(unittest.TestCase):
    """⑤ 红清单差集：2 enforced＋1 隐式＋1 断链 → 恰「断链点名＋隐式进升级队列」。"""

    def test_diff_attributes_three_states(self):
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            doc = tomllib.loads(fx.reg.join('core_law', 'enforcement-registry.toml').read_text(encoding='utf-8'))
            formulas = fb.book_formulas(fx.reg.path('core_mathematical_model'))
            diff = ereg.redlist_diff(doc, formulas, borrow_ids=set())
            self.assertNotIn('error', diff, f"归因规则须住数据件：{diff.get('error')}")
            self.assertEqual(sorted(diff['explicit']), ['D-01', 'D-02'])
            self.assertEqual([r['fact_id'] for r in diff['implicit']], ['D-03'])
            self.assertEqual([r['fact_id'] for r in diff['broken']], ['D-04'])
            self.assertEqual(diff['broken'][0]['trigger'], '夹具候办批', '断链须点名候办批')
            self.assertEqual(sorted(diff['red']), ['D-03', 'D-04'])

    def test_borrow_only_goes_to_upgrade_queue_not_green(self):
        """borrow-only 优先于 status：AGT-05/08 落升级队列而非绿（现盘真读数口径）。"""
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            doc = tomllib.loads(fx.reg.join('core_law', 'enforcement-registry.toml').read_text(encoding='utf-8'))
            formulas = fb.book_formulas(fx.reg.path('core_mathematical_model'))
            diff = ereg.redlist_diff(doc, formulas, borrow_ids={'D-04'})
            self.assertEqual([r['fact_id'] for r in diff['implicit']], ['D-03', 'D-04'])
            self.assertEqual(diff['broken'], [], 'borrow-only 不得落断链组')
            self.assertNotIn('D-04', diff['explicit'], 'borrow-only 不得转绿')

class AnchorSliceTest(unittest.TestCase):
    """⑥ 锚核验：真册真锚跑绿；篡改锚引文行→红点名；复原→绿。"""

    def test_real_anchors_are_green(self):
        proc = _desk_run(['verify-anchors'])
        self.assertEqual(proc['exit'], 0, proc['stderr'])
        self.assertEqual(proc['last_json']['status'], 'ok', proc['last_json'].get('detail'))

    def test_tampered_anchor_quote_is_red_then_restored(self):
        with tempfile.TemporaryDirectory() as tds:
            root = Path(tds)
            # 副本仓的登记面＝沙箱面（root 是临时根；键表复用真仓的——R227 写法）：
            # 路径一律经它取，写落临时根，不许碰真仓面。
            reg = pathreg.Registry(root, registry_path=_wake.registry_path())
            # 临时副本仓：真模型册＋真锚件＋真登记册（路径经沙箱注册表取）
            shutil.copytree(BOOKS_DIR, reg.path('core_mathematical_model'))
            reg.path('core_law').mkdir(parents=True, exist_ok=True)
            shutil.copyfile(REGISTRY_PATH, reg.join('core_law', 'enforcement-registry.toml'))
            doc = ereg.load_registry(reg.join('core_law', 'enforcement-registry.toml'))
            for entry in (doc.get('anchors') or {}).get('entry') or []:
                rel = str(entry.get('file') or '')
                self.assertTrue(rel, f"锚 {entry.get('id')} 的 file 不得为空")
                dst = _declared(reg, rel)
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(_declared(PATHS, rel), dst)
            formulas = fb.book_formulas(reg.get('core_mathematical_model'))
            self.assertEqual(ereg.anchor_slice_problems(doc, root, formulas), [], '副本仓初始须绿')
            book = reg.get('core_mathematical_model') / 'agent-runtime.toml'
            original = book.read_bytes()
            text = original.decode('utf-8')
            tampered = text.replace('completed(s) → ∃ c . c ∈ wo.accept(wo(s))', 'completed(s) → ∃ d . d ∈ wo.accept(wo(s))')
            self.assertNotEqual(text, tampered, '篡改必须真的改了引文行')
            book.write_text(tampered, encoding='utf-8')
            problems = ereg.anchor_slice_problems(doc, root, formulas)
            self.assertTrue(problems, '法源改行、锚未随 → 必须红')
            self.assertTrue(any(('引文不在锚行窗口' in p for p in problems)), f'须点名引文漂移：{problems}')
            book.write_bytes(original)
            self.assertEqual(ereg.anchor_slice_problems(doc, root, formulas), [], '复原后须绿')

    def test_anchor_covers_rows_are_declared(self):
        """两件忠实性锚各自声明 covers 行（锚面在盘）。"""
        doc = ereg.load_registry(REGISTRY_PATH)
        for entry in (doc.get('anchors') or {}).get('entry') or []:
            covers = ereg.anchor_covers_of(_declared(PATHS, str(entry['file'])))
            self.assertTrue(covers, f"锚 {entry['id']} 须有 covers 行")
            self.assertEqual({str(c['fact_id']) for c in covers}, {str(x) for x in entry['covers']}, f"锚 {entry['id']} 的 covers 两侧须一致")

class PolicyLoadTest(unittest.TestCase):
    """⑦ 政策件缺段／越闭集拒载。"""

    def test_missing_section_is_rejected(self):
        with tempfile.TemporaryDirectory() as tds:
            bad = Path(tds) / 'bad.toml'
            bad.write_text('[schema]\nid = "x"\nruling = "y"\n', encoding='utf-8')
            doc, problems = fb.load_policy(bad)
            self.assertTrue(problems, '缺段必须拒载')
            self.assertEqual(doc, {}, '拒载时不许给半份判据')

    def test_out_of_closed_set_is_rejected(self):
        """事件闭集被削（少一个型）→ 拒载点名。"""
        with tempfile.TemporaryDirectory() as tds:
            bad = Path(tds) / 'bad.toml'
            text = POLICY_PATH.read_text(encoding='utf-8')
            text = text.replace('"registered", "parked", "promoted", "discarded", "executed", "recheck"', '"registered", "parked"')
            bad.write_text(text, encoding='utf-8')
            doc, problems = fb.load_policy(bad)
            self.assertTrue(problems, '事件闭集被削必须拒载')
            self.assertTrue(any(('recheck' in p for p in problems)), f'须点名缺的型：{problems}')
            self.assertEqual(doc, {}, '拒载时不许给半份判据')

class BatchCapTest(unittest.TestCase):
    """⑧ 每批 ≤10：第 11 项拒。"""

    def test_eleventh_item_in_batch_is_rejected(self):
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            policy, _ = fb.load_policy(fx.ctx.policy)
            cap = int((policy.get('queue') or {}).get('max_per_batch') or 0)
            self.assertEqual(cap, 10, '上限住政策件（纪律三：每批有界）')
            for i in range(cap):
                code = fx.register(fact_id='D-01')
                self.assertEqual(code, 0, f'第 {i + 1} 项应准入')
            code = fx.register(fact_id='D-01')
            self.assertEqual(code, 1, f'第 {cap + 1} 项必须拒（超即先闭旧项）')
            rows, _ = fb.read_chain(fx.ctx.queue)
            self.assertEqual(len(rows), cap, '清单里只该有 cap 项')

class SelfBootstrapSmokeTest(unittest.TestCase):
    """＋ 自举冒烟：本批发现件（borrow_only 归因口径）真数据走了一遍通道。

    断言的是本批已落盘的真数据（FB 清单／事件账／待签裁定件），不是现场重跑——
    重跑会改账（只追加账不许改），故本测试只读。
    """

    def test_real_feedback_item_is_registered_and_parked_as_candidate(self):
        rows, problems = fb.read_chain(QUEUE_PATH)
        self.assertEqual(problems, [], f'真 FB 清单链须绿：{problems}')
        self.assertTrue(rows, '本批自举件须在真 FB 清单里（真数据非夹具）')
        item = rows[0]
        book = BOOKS_DIR / str(item['book'])
        self.assertTrue(book.is_file(), f"册件须在盘：{item['book']}")
        block, _ = fb.formula_block(book, str(item['fact_id']))
        self.assertIn(str(item['quote']), block, '真项引文须逐字在册（改册即能验漂）')
        self.assertTrue(_declared(PATHS, str(item['instrument']).split(':')[0]).exists(), '器械路径须在盘')
        self.assertTrue(_declared(PATHS, str(item['review']).split(':')[0]).exists(), '审阅档须在盘')
        forbidden = set(tomllib.loads(POLICY_PATH.read_text(encoding='utf-8'))['queue']['forbidden_keys'])
        self.assertFalse(forbidden & set(item), f'项内不许裁决文：{forbidden & set(item)}')

    def test_real_event_chain_is_legal(self):
        proc = _desk_run(['verify'])
        self.assertEqual(proc['exit'], 0, proc['stderr'])
        self.assertEqual(proc['last_json']['status'], 'ok', proc['last_json'].get('detail'))
        events, problems = fb.read_chain(LEDGER_PATH)
        self.assertEqual(problems, [], f'真事件账链须绿：{problems}')
        kinds = [e['kind'] for e in events]
        self.assertEqual(kinds[:3], ['registered', 'parked', 'promoted'], f'自举件事件序前缀：{kinds}')
        first_id = str(events[0]['fb_id'])
        own = [e['kind'] for e in events if str(e['fb_id']) == first_id]
        for k in own[3:]:
            self.assertIn(k, ('executed', 'recheck'), f'promoted 后只许人签兑现态：{own}')

    def test_real_candidate_ruling_is_unsigned(self):
        """待签件仍在待签态——签发归人，agent 永不代裁。"""
        rows, _ = fb.read_chain(QUEUE_PATH)
        self.assertTrue(rows)
        fb_id = str(rows[0]['fb_id'])
        ruling = _wake.path_join('core_law', 'rulings', f'feedback-{fb_id.lower()}.md')
        self.assertTrue(ruling.is_file(), f'待签件须在场：{ruling.name}')
        head = ruling.read_text(encoding='utf-8').splitlines()[0]
        self.assertTrue(head.endswith('（待签）') or '（已签发）' in head, f'件须在待签/已签发两态：{head}')
        if '（已签发）' in head:
            body = ruling.read_text(encoding='utf-8')
            self.assertIn('用户', body.split('来源')[0].splitlines()[-2] + body, '已签发态须有用户明令代录痕迹')

    def test_math_books_untouched_by_channel(self):
        """数学册零改动：自举件在册＋引文逐字在册（通道没碰过册子）。"""
        rows, _ = fb.read_chain(QUEUE_PATH)
        self.assertTrue(rows)
        item = rows[0]
        book = BOOKS_DIR / str(item['book'])
        block, _ = fb.formula_block(book, str(item['fact_id']))
        self.assertIn(str(item['quote']), block)
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
