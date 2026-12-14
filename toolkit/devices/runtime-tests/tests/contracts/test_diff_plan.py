"""按改动挑测试（--for-diff）的契约：四条规则逐条对表，结果不落生成面（七例）。

为什么要这件：`--for-diff` 把「改了什么 → 该跑哪几件」从人手清单变成机械推导；
它一旦悄悄改写生成面清单或把夹具当测试件塞进清单，整套读数的口径就被偷换了。
本件只钉这四条规则与两处隔离，钉不住的红一律如实红（不放宽断言）。

取样一律**从归属表现算**（件行、夹具行、owner 列），不在本件里写位置字面量：
规则是拿表判的，件就由表给，免得又多一处布局锚。

覆盖（6 例）：
  ① 空 diff：没有改动就没有件苗；真跑 `HEAD..HEAD` 也回 count 0；
  ② 精确 owner：源件的 `owner` 精确行全取到；无精确行时退最近祖先目录的 owner 行；
  ③ 夹具反查：夹具被 AST 现算反查到**测试件**（件内独立再验：取到的件确实 import 它）；
  ④ 设备兜底：既无 owner 也无 import 关系的件，落该设备名下在册件；
  ⑤ 结果不落生成面：`--out` 只写调用方给的路径，`MANIFEST` 常量与盘上清单件分毫不动；
  ⑥ 清单里没有夹具：夹具只经反查换成它的测试件，自己绝不进 `files[]`；
  ⑦ 辅助件单列：下划线开头／不带 test 前缀的件不进 `files[]`，只进 `helpers` 如实报。

跑法：经 runtime-tests 设备的 runner（逐件一进程、导入环境按键给）。
"""
from __future__ import annotations
import ast
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
import desk_wake as _wake
import runtime_tests as rt

def _rows() -> list[dict]:
    rows, why = rt._table_rows(rt.owner_table_path())
    if rows is None:
        raise AssertionError(f'归属表读不出（判不了即红）：{why}')
    return rows

def _plan(changed: list[str]) -> dict[str, tuple[str, list[str]]]:
    return {rel: (rule, picked) for rel, rule, picked in rt.plan_for(changed, _rows())}

def _run(argv: list[str]) -> tuple[int, dict]:
    """跑入口，取 stdout 末行单行 JSON 与退出码（stdout 里另有逐件说明行）。"""
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = rt.main(argv)
    lines = [ln for ln in buf.getvalue().splitlines() if ln.strip()]
    return (code, json.loads(lines[-1]))

def _stat_of(path: Path) -> tuple[int, int]:
    try:
        st = path.stat()
    except OSError:
        return (-1, -1)
    return (st.st_mtime_ns, st.st_size)

def _imported_names(path: Path) -> set[str]:
    """件内 import 到的名字集（本件独立现算，不借设备侧的解析）。"""
    tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out |= {alias.name.split('.', 1)[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                out.add(node.module.split('.', 1)[0])
            out |= {alias.name for alias in node.names}
    return out

def _kind(rows: list[dict], rel: str) -> str:
    return {(r.get('kind') or '').strip() for r in rows if r['path'] == rel}.pop()

class ForDiffPlan(unittest.TestCase):

    def setUp(self):
        self.rows = _rows()

    def test_empty_diff_schedules_nothing(self):
        """① 空 diff：plan_for 空表；真跑 `HEAD..HEAD` 回 count 0、unmapped 空。"""
        self.assertEqual(rt.plan_for([], self.rows), [])
        code, last = _run(['--for-diff', 'HEAD..HEAD'])
        self.assertEqual(code, 0)
        detail = last['detail']['for_diff']
        self.assertEqual(detail['changed'], 0)
        self.assertEqual(detail['count'], 0)
        self.assertEqual(detail['unmapped'], [])

    def test_exact_owner_rows(self):
        """② 源件的 owner 精确行全取；没有精确行就取最近祖先目录的 owner 行。"""
        owners = [(r.get('owner') or '').strip() for r in self.rows]
        files = [o for o in owners if o.endswith('.py')]
        self.assertGreater(len(files), 0, '归属表里没有一个件型 owner（R2 判不了即红）')
        source = sorted(set(files))[0]
        expected = sorted({r['path'] for r in self.rows if (r.get('owner') or '').strip() == source})
        rule, picked = _plan([source])[source]
        self.assertEqual(rule, 'R2')
        self.assertEqual(sorted(picked), expected)
        # 祖先目录退让：紧贴既有目录型 owner 之下造一个相对位，必须落到那批在册件上。
        dirs = sorted({o for o in owners if o and not o.endswith('.py')})
        self.assertGreater(len(dirs), 0, '归属表里没有一个目录型 owner（退让分支判不了即红）')
        probe = '/'.join([dirs[0], '__no_such_source__.py'])
        rule, picked = _plan([probe])[probe]
        self.assertEqual(rule, 'R2')
        self.assertEqual(sorted(picked), sorted({r['path'] for r in self.rows
                                                 if (r.get('owner') or '').strip() == dirs[0]}))

    def test_fixture_reverse_lookup(self):
        """③ 夹具经 AST 反查落到 import 它的测试件（夹具自己不许被当成件）。"""
        fixtures = sorted({r['path'] for r in self.rows if (r.get('kind') or '').strip() == 'fixture'})
        self.assertGreater(len(fixtures), 0, '归属表里没有夹具行（R3 判不了即红）')
        chosen = importer = None
        for fixture in fixtures:
            rule, picked = _plan([fixture])[fixture]
            if picked:
                chosen, importer = fixture, picked
                break
        self.assertIsNotNone(chosen, '没有一个夹具被任何测试件 import（R3 判不了即红）')
        stem = Path(chosen).stem
        rule, picked = _plan([chosen])[chosen]
        self.assertEqual(rule, 'R3')
        self.assertNotIn(chosen, picked)
        # 件内独立再验：取到的件确实 import 了这个夹具（不借设备侧的解析）。
        for rel in picked:
            self.assertNotEqual(_kind(self.rows, rel), 'fixture', f'{rel} 是夹具行，不许进件表')
            target = _wake.resolve_declared(rel)
            self.assertTrue(target.is_file(), f'反查到的件不在盘：{rel}')
            self.assertIn(stem, _imported_names(target), f'{rel} 并未 import {stem}（反查判歪）')

    def test_device_fallback(self):
        """④ 无 owner、无 import 关系的件：落该设备名下在册件。"""
        pools: dict[str, list[str]] = {}
        for r in self.rows:
            if (r.get('kind') or '').strip() == 'fixture':
                continue
            pools.setdefault('/'.join(r['path'].split('/')[:3]), []).append(r['path'])
        self.assertGreater(len(pools), 0, '归属表没有可归组的件行（R4 判不了即红）')
        chosen = probe = None
        for prefix in sorted(pools, key=lambda p: (-len(pools[p]), p)):
            cand = '/'.join([prefix, '__no_such_shell__.sh'])
            if not rt._owners_of(cand, self.rows):
                chosen, probe = prefix, cand
                break
        self.assertIsNotNone(chosen, '没有一个件组在 owner 面落空（R4 判不了即红）')
        rule, picked = _plan([probe])[probe]
        self.assertEqual(rule, 'R4')
        self.assertGreater(len(picked), 0, '设备兜底一件都没兜到')
        self.assertEqual(sorted(picked), sorted(pools[chosen]))
        for rel in picked:
            self.assertEqual('/'.join(rel.split('/')[:3]), chosen, f'{rel} 不在同一设备名下')
            self.assertNotEqual(_kind(self.rows, rel), 'fixture', f'{rel} 是夹具行，不许进件表')

    def test_plan_does_not_write_generated_face(self):
        """⑤ `--out` 只写调用方给的路径；`MANIFEST` 常量与盘上清单件分毫不动。"""
        manifest = Path(rt.MANIFEST)
        before = _stat_of(manifest)
        out_dir = Path(tempfile.mkdtemp(prefix='diff-plan-'))
        target = out_dir / 'plan.json'
        code, last = _run(['--for-diff', 'HEAD..HEAD', '--out', str(target)])
        self.assertEqual(code, 0)
        self.assertEqual(last['status'], 'ok')
        self.assertEqual(_stat_of(manifest), before, '生成面清单件被写了（--for-diff 不许落生成面）')
        self.assertTrue(target.is_file(), '--out 没落调用方给的路径')
        self.assertEqual(sorted(out_dir.iterdir()), [target], '调用方给的目录里多了别的件')
        doc = json.loads(target.read_text(encoding='utf-8'))
        self.assertEqual(doc['schema'], rt.MANIFEST_SCHEMA)
        self.assertEqual(doc['files'], [])
        self.assertEqual(doc['generated_by'], 'runtime-tests --for-diff')

    def test_manifest_holds_no_fixture(self):
        """⑥ 夹具只经反查换成测试件：`files` 里一个夹具行都不许有。"""
        fixtures = {r['path'] for r in self.rows if (r.get('kind') or '').strip() == 'fixture'}
        self.assertGreater(len(fixtures), 0, '归属表里没有夹具行（本判据判不了即红）')
        rel0 = sorted(r['path'] for r in self.rows if (r.get('kind') or '').strip() != 'fixture')[0]
        probe = '/'.join([*rel0.split('/')[:3], '__no_such_shell__.sh'])
        for rel, (rule, picked) in _plan([*sorted(fixtures)[:3], probe]).items():
            for item in picked:
                self.assertNotIn(item, fixtures, f'{rel} 挑出的 {item} 是夹具行（清单里不许有夹具）')
                self.assertNotEqual(_kind(self.rows, item), 'fixture', f'{item} 在表里标着 fixture')

    def test_helper_files_go_to_helpers(self):
        """⑦ 辅助件（下划线开头／不带 test 前缀）不进要跑清单，单列进 ``helpers`` 如实报。

        钉的正是那次红：改源件走 R2 祖先 owner，表里那一位是辅助模块（``_`` 开头的辅助件），
        于是它被当测试件塞进 `files[]`、跑不出用例，读数变 FAIL。表里取件，不写位置字面量。
        """
        rows = _rows()
        helpers = sorted(r['path'] for r in rows if rt._is_helper(r['path']))
        tests = sorted(r['path'] for r in rows if not rt._is_helper(r['path']))
        self.assertGreater(len(helpers), 0, '归属表里没有一个辅助件（判不了即红）')
        self.assertGreater(len(tests), 0, '归属表里没有一个跑得起来的测试件（判不了即红）')
        plan, got = rt._partition([*helpers[:3], *tests[:2], *helpers[:3]])
        self.assertEqual(plan, tests[:2])            # 测试件进要跑清单
        self.assertEqual(got, helpers[:3])           # 辅助件单列（去重保序），不进要跑清单
        target = Path(tempfile.mkdtemp(prefix='diff-helper-')) / 'plan.json'
        code, last = _run(['--for-diff', 'HEAD..HEAD', '--out', str(target)])
        self.assertEqual(code, 0)
        self.assertIn('helpers', last['detail']['for_diff'])
        self.assertEqual(last['detail']['for_diff']['helpers'], [])
        doc = json.loads(target.read_text(encoding='utf-8'))
        self.assertEqual(doc['helpers'], [])

    def test_helper_picked_by_owner_dir_never_runs(self):
        """⑦b 真范围：R2 祖先 owner 行是辅助件时，它只进 helpers、绝不进 files[]。

        取本批那个范围（`3a70564c..2668f2d7`：第五波八支并入集成支）——改 runtime-tests
        设备 src 时 R2 落到「祖先目录 owner」行，而表里那一行恰是辅助模块：
        修前它被当测试件收进 files[]（跑不出用例即 FAIL），修后只进 helpers。
        """
        target = Path(tempfile.mkdtemp(prefix='diff-helper-range-')) / 'plan.json'
        code, last = _run(['--for-diff', '3a70564c..2668f2d7', '--out', str(target)])
        self.assertEqual(code, 0, last.get('detail'))
        self.assertGreater(last['detail']['for_diff']['changed'], 0)
        doc = json.loads(target.read_text(encoding='utf-8'))
        fixtures = {r['path'] for r in _rows() if (r.get('kind') or '').strip() == 'fixture'}
        self.assertEqual(len(doc['helpers']), 1, f'该范围应恰有一个辅助件被单列：{doc["helpers"]}')
        self.assertIn(doc['helpers'][0], fixtures, '单列的辅助件不是表里的夹具／辅助件行')
        self.assertEqual(len(doc['files']), doc['count'])
        self.assertEqual(set(doc['files']) & set(doc['helpers']), set(), '辅助件同时进了件表')
        self.assertEqual(sorted(doc['files']), sorted(set(doc['files'])), '件表有重复件')
        for rel in doc['helpers']:
            self.assertTrue(rt._is_helper(rel), f'{rel} 不是辅助件却被单列进 helpers')


if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
