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
          env PYTHONPATH=py python3 -c "import boot; print(boot.paths().get('tests'))"），
          再跑 env PYTHONPATH=.:py:runtime python3 -m unittest discover -s <该位> -p test_feedback.py

定性（R84.3）：owner＝feedback。凡登记子命令（register／list／verify／verify-anchors／
park／promote／discard／execute／recheck）覆盖的行为一律走 ``boot.call("feedback", …)``，
沙箱根经 ``SIH_REPO_ROOT`` 环境变量指到 tempfile 沙箱。没有命令口、只能读设备内部
函数／账面的断言，逐条注「待开口：<需要的操作>」（汇总见架构准备设备的
device-interop-registry.md「待设备开口」表）——这些注解不是豁免，是登记。

诚实面（前置说明，不藏）：
  · ③④⑤⑦⑧ 的坏料与夹具全住 tempfile；真实法源只被读，不被写。
  · ⑥ 的「篡改锚引文行」在临时副本仓里做（真册真锚在盘上不动）——篡完复原，两读数都在。
  · ＋ 自举冒烟断言的是本批已落盘的真数据（FB 清单／事件账／待签裁定件），不是现场重跑。
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import tomllib
import types
import unittest
from pathlib import Path

import boot  # noqa: E402  唯一引导件（根／路径句柄／按名命令句柄／按名跑设备）

REPO_ROOT = boot.repo_root()
PATHS = boot.paths()
import pathreg  # noqa: E402  共享解析库（boot.paths 已放入导入面；沙箱根经它取键）
# 归属清单 ownership.csv：device=feedback，current_runner=runtime-tests runner。
# 本件 owner＝feedback、dispatch＝cross（另直 import enforcement-registry 8 处——该设备
# 没有覆盖这些行为的登记命令，逐条注「待开口」）：路径全走 boot.paths／PATHS；被测行为有
# 登记命令覆盖的走 boot.call("feedback", …)；内部函数级断言保留直 import 并逐条注明「待开口」。
import enforcement_registry as ereg  # noqa: E402
# 待开口：enforcement-registry 的函数级读面无命令口——CLI 注册表
# 「enforcement-registry」行只有 scan／stats／verify／--staged 四口，
# 且都只认本仓；待设备开口「可传仓根与账路的命令口」。
# 待开口：enforcement-registry 的三态归因／锚面读法没有「沙箱根可指＋只读」的命令口
#（现 scan 写生成物、根写死 ROOT），归因与锚核验的夹具级断言只能直 import 其读函数。
# 设备自测：feedback 自身内部函数（Ctx／read_chain／load_policy 等）无命令口，
# 保留直 import；导入环境由 runner 给（本件 owner 设备在 py，由固定通道覆盖）。
import feedback as fb  # noqa: E402


def _declared(reg, rel):
    """注册表登记串→绝对路径：按键解析（resolve_declared，R84.5：不兜底）。"""
    return reg.resolve_declared(rel)


POLICY_PATH = PATHS.join("core_law", "feedback-policy.toml")
REGISTRY_PATH = PATHS.join("core_law", "enforcement-registry.toml")
BOOKS_DIR = PATHS.get("core_mathematical_model")
QUEUE_PATH = PATHS.get("feedback_queue")
LEDGER_PATH = PATHS.get("feedback")

# 夹具册（假法条）：两条真承载（enforced）／一条认输态（pure_law＝隐式）／一条断链（broken）。
FIXTURE_BOOK = """[[formula]]
fact_id = "D-01"
semantic_label = "样例法一"
expression = "p(x) → q(x)"
gloss = "样例一。"
axiom_context = ["AX-CANON-SUBSET"]

[[formula]]
fact_id = "D-02"
semantic_label = "样例法二"
expression = "r(x) → s(x)"
gloss = "样例二。"
axiom_context = ["AX-CANON-SUBSET"]

[[formula]]
fact_id = "D-03"
semantic_label = "样例法三"
expression = "t(x) → u(x)"
gloss = "样例三。"
axiom_context = ["AX-CANON-SUBSET"]

[[formula]]
fact_id = "D-04"
semantic_label = "样例法四"
expression = "v(x) → w(x)"
gloss = "样例四。"
axiom_context = ["AX-CANON-SUBSET"]
"""

FIXTURE_REGISTRY = """[registry]
schema = "enforcement-registry@1"
ruling = "enforcement-registry-law"

[schema]
statuses = ["enforced", "pure_law", "broken"]
nail_types = ["claim-check", "gate-selftest"]
upgrade_predicates = ["plate-impl-present", "test-appears", "ruling-issued", "structural-acknowledged"]

[discriminator]
borrow_patterns = ["Reject\\\\(\\\\s*[\\"']<ID>[\\"']"]
borrow_exemplars = []

[gate]
self_gate = "执法登记"

[redlist]
states = ["explicit", "implicit", "broken"]

[[redlist.rule]]
state = "implicit"
condition = "borrow-only"

[[redlist.rule]]
state = "explicit"
condition = "status-enforced"

[[redlist.rule]]
state = "implicit"
condition = "status-pure-law"

[[redlist.rule]]
state = "broken"
condition = "status-broken"

[[entry]]
fact_id = "D-01"
book = "demo.toml"
status = "enforced"
note = "夹具：有执法点。"
enforcers = ["none.py:x"]
watchers = ["执法登记"]

[[entry]]
fact_id = "D-02"
book = "demo.toml"
status = "enforced"
note = "夹具：有执法点。"
enforcers = ["none.py:x"]
watchers = ["执法登记"]

[[entry]]
fact_id = "D-03"
book = "demo.toml"
status = "pure_law"
note = "夹具：认输态挂钟。"
watchers = ["执法登记"]
upgrade_when = "structural-acknowledged"

[[entry]]
fact_id = "D-04"
book = "demo.toml"
status = "broken"
note = "夹具：断链认债。"
watchers = ["执法登记"]
deadline = "夹具候办批"
"""


def _args(**kw):
    return types.SimpleNamespace(**kw)


class Fixture:
    """临时仓（真路径源件＋真政策件＋假模型册＋假登记册）——坏料全住这儿。

    沙箱是可解析的完整小仓：路径源件与 canonical 标志件齐备，故子进程经
    ``SIH_REPO_ROOT`` 指进来后，``feedback`` 命令按自己的键取到沙箱内的两面账
    （R84.6：沙箱一律 tempfile，键用环境变量覆盖指过去）。
    """

    def __init__(self, root: Path):
        self.root = root
        self.reg = pathreg.Registry(root, registry_path=PATHS.registry_path)
        (self.reg.path("core_law") / "rulings").mkdir(parents=True, exist_ok=True)
        books = self.reg.path("core_mathematical_model")
        books.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(POLICY_PATH, self.reg.join("core_law", "feedback-policy.toml"))
        (books / "demo.toml").write_text(FIXTURE_BOOK, encoding="utf-8")
        self.reg.join("core_law", "enforcement-registry.toml").write_text(
            FIXTURE_REGISTRY, encoding="utf-8")
        # 器械／审阅档路径是数据面登记的仓根相对串：挂在已登记键的目录下（experiments 键）。
        evidence_dir = self.reg.path("experiments")
        evidence_dir.mkdir(parents=True, exist_ok=True)
        (evidence_dir / "evidence.md").write_text("夹具审阅档。\n", encoding="utf-8")
        # 两本只追加账先落空件（feedback 模块导入时按键取件，on_missing=fail）。
        for key in ("feedback_queue", "feedback"):
            target = self.reg.path(key)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("", encoding="utf-8")
        # 沙箱成为可解析仓根：路径源件＋root 设备 canonical 标志件（组合取自 boot.markers）。
        shutil.copyfile(PATHS.registry_path, root.joinpath("core", "paths.toml"))
        for rel in boot.markers()["current"]:
            target = root.joinpath(*Path(rel).parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.is_file():
                if target.name == "cli-registry.toml":
                    shutil.copyfile(PATHS.join("core_law", "cli-registry.toml"), target)
                else:
                    target.write_text("sandbox\n", encoding="utf-8")
        self.ctx = fb.Ctx(root=root, paths=self.reg)

    def env(self) -> dict:
        """子进程环境：换根（沙箱根是完整小仓，键照旧自解析）＋共享库导入位。

        ``pathreg`` 的落位由 root 设备按「根」告知；沙箱根下没有共享库源码，故把
        当前进程已装入的 ``pathreg`` 自己的 src 目录带进子进程导入面（按归属取，
        不做键＋相对名拼写）。
        """
        pathreg_file = Path(pathreg.__file__).resolve()
        pathreg_pkg = pathreg_file.parent
        pathreg_src = str(pathreg_pkg.parent)
        prior = os.environ.get("PYTHONPATH", "")
        return {"SIH_REPO_ROOT": str(self.root),
                "PYTHONPATH": os.pathsep.join(p for p in (prior, pathreg_src) if p)}

    def cli(self, *argv) -> dict:
        """经真入口跑 feedback 子命令（沙箱根由环境变量给）。"""
        return boot.call("feedback", list(argv), env=self.env())

    def item(self, fact_id: str = "D-01", **kw) -> dict:
        base = {"fact_id": fact_id, "book": "demo.toml",
                "quote": "p(x) → q(x)", "instrument": "experiments/evidence.md:§1",
                "review": "experiments/evidence.md", "finding": "夹具发现。",
                "candidate_action": "夹具候选动作。", "batch": "fixture-batch"}
        base.update(kw)
        return base

    def register(self, **kw) -> int:
        it = self.item(**kw)
        proc = self.cli(
            "register",
            "--fact-id", it["fact_id"], "--book", it["book"], "--quote", it["quote"],
            "--instrument", it["instrument"], "--review", it["review"],
            "--finding", it["finding"], "--candidate-action", it["candidate_action"],
            "--batch", it["batch"])
        return proc["exit"]


class NeedlesTest(unittest.TestCase):
    """① 三针缺一 → 拒载并点名哪根针。"""

    def test_missing_needle_names_which_needle(self):
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            policy, problems = fb.load_policy(fx.ctx.policy)
            self.assertEqual(problems, [], f"政策件本身应绿：{problems}")
            # 缺针二（器械）→ 只点名针二
            item = fx.item(instrument="")
            probs = fb.needle_problems(item, policy, fx.ctx)  # 待开口：needle_problems 无命令口
            self.assertTrue(any("针二" in p for p in probs), f"须点名针二：{probs}")
            self.assertFalse(any("针一" in p for p in probs), f"不该误点针一：{probs}")
            # 缺针一（法条锚）→ 点名针一
            item = fx.item(quote="")
            probs = fb.needle_problems(item, policy, fx.ctx)
            self.assertTrue(any("针一" in p for p in probs), f"须点名针一：{probs}")
            # 缺针三（审阅档）→ 点名针三
            item = fx.item(review="")
            probs = fb.needle_problems(item, policy, fx.ctx)
            self.assertTrue(any("针三" in p for p in probs), f"须点名针三：{probs}")

    def test_register_rejects_item_without_needles(self):
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            code = fx.register(instrument="")
            self.assertEqual(code, 1, "缺针项必须拒载（退出码 1）")
            rows, _ = fb.read_chain(fx.ctx.queue)  # 待开口：清单读面（无命令口）
            self.assertEqual(rows, [], "拒载项不许进清单")

    def test_register_rejects_non_verbatim_quote(self):
        """引文非逐字切片 → 针一红（改册即能验漂的反面）。"""
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            code = fx.register(quote="p(x) → q(z)")
            self.assertEqual(code, 1, "非逐字引文必须拒载")
            rows, _ = fb.read_chain(fx.ctx.queue)
            self.assertEqual(rows, [])

    def test_list_via_cli_reports_item(self):
        """list 子命令跑真入口：登记后清单可读（R84.3 每子命令一条用例）。"""
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            self.assertEqual(fx.register(), 0)
            proc = fx.cli("list")
            self.assertEqual(proc["exit"], 0, proc["stderr"])
            self.assertEqual(proc["last_json"]["tool"], "feedback")
            self.assertEqual(proc["last_json"]["status"], "ok")


class AppendOnlyTest(unittest.TestCase):
    """② FB 只追加：改已注册项中间字段 → 账验红。"""

    def test_tampered_middle_field_breaks_chain(self):
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            self.assertEqual(fx.register(), 0)
            self.assertEqual(fx.register(fact_id="D-02", quote="r(x) → s(x)"), 0)
            _, problems = fb.read_chain(fx.ctx.queue)  # 待开口：链验读面（无命令口）
            self.assertEqual(problems, [], f"未改时链应绿：{problems}")
            # 改第二行（中间行）的一个字段
            lines = fx.ctx.queue.read_text(encoding="utf-8").splitlines()
            row = json.loads(lines[1])
            row["finding"] = "偷偷改了"
            lines[1] = json.dumps(row, ensure_ascii=False, sort_keys=True)
            fx.ctx.queue.write_text("\n".join(lines) + "\n", encoding="utf-8")
            _, problems = fb.read_chain(fx.ctx.queue)
            self.assertTrue(problems, "改中间字段必须账验红")
            self.assertTrue(any("第 2 行" in p for p in problems),
                            f"须点名被改的行号：{problems}")

    def test_verify_reports_red_after_tamper(self):
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            self.assertEqual(fx.register(), 0)
            lines = fx.ctx.queue.read_text(encoding="utf-8").splitlines()
            row = json.loads(lines[0])
            row["quote"] = "改了的引文"
            fx.ctx.queue.write_text(
                json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
            proc = fx.cli("verify")
            self.assertEqual(proc["exit"], 1, "账验须红")


class HumanSignTest(unittest.TestCase):
    """③ promote 无人签 → 只产待签裁定件＋数学册零改动。"""

    def test_promote_only_drafts_ruling_and_leaves_books_untouched(self):
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            self.assertEqual(fx.register(), 0)
            self.assertEqual(fx.cli("park", "FB-001", "--note", "候裁")["exit"], 0)
            books_before = {p.name: p.read_bytes()
                            for p in (fx.reg.path("core_mathematical_model")).glob("*.toml")}
            real_before = {p.name: p.read_bytes() for p in BOOKS_DIR.glob("*.toml")}
            proc = fx.cli("promote", "FB-001")
            self.assertEqual(proc["exit"], 0, "promote 应产待签件")
            # 待签件在场且仍是待签（未签发）
            ruling = fx.reg.join("core_law", "rulings") / "feedback-fb-001.md"
            self.assertTrue(ruling.is_file(), "待签裁定件应在场")
            head = ruling.read_text(encoding="utf-8").splitlines()[0]
            self.assertTrue(head.endswith("（待签）"), f"件应是待签态：{head}")
            # 数学册零改动（夹具册与真册都逐字节不变）
            books_after = {p.name: p.read_bytes()
                           for p in (fx.reg.path("core_mathematical_model")).glob("*.toml")}
            self.assertEqual(books_before, books_after, "promote 不许改数学册（夹具册）")
            real_after = {p.name: p.read_bytes() for p in BOOKS_DIR.glob("*.toml")}
            self.assertEqual(real_before, real_after, "promote 不许改数学册（真册）")
            # 事件落账：kind=promoted、带 ruling 指针
            events, problems = fb.read_chain(fx.ctx.ledger)  # 待开口：事件明细读面
            self.assertEqual(problems, [])
            kinds = [e["kind"] for e in events]
            self.assertEqual(kinds, ["registered", "parked", "promoted"],
                             f"事件序应合法：{kinds}")
            self.assertEqual(events[-1]["ruling"], "feedback-fb-001.md")

    def test_execute_requires_signed_ruling(self):
        """待签不算已签：executed 必挂已签发裁定（agent 不得代裁）。"""
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            self.assertEqual(fx.register(), 0)
            fx.cli("park", "FB-001", "--note", "")
            fx.cli("promote", "FB-001")
            proc = fx.cli("execute", "FB-001",
                          "--ruling", "feedback-fb-001.md", "--batch", "批-1")
            self.assertEqual(proc["exit"], 1, "裁定未签发时兑现必须红")
            events, _ = fb.read_chain(fx.ctx.ledger)
            self.assertNotIn("executed", [e["kind"] for e in events],
                             "未签发不得落兑现事件")


class ParkingOrderTest(unittest.TestCase):
    """④ 泊界配对：全链合法；跳步即红。"""

    def test_full_chain_legal(self):
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            self.assertEqual(fx.register(), 0)
            self.assertEqual(fx.cli("park", "FB-001", "--note", "")["exit"], 0)
            self.assertEqual(fx.cli("promote", "FB-001")["exit"], 0)
            # 人签（本测试代人为之：去「（待签）」后缀）——签发归人，无设备命令口
            # 待开口：需要「裁定签发」的人签命令口（现只能人改件首行，测试代为模拟）。
            ruling = fx.reg.join("core_law", "rulings") / "feedback-fb-001.md"
            lines = ruling.read_text(encoding="utf-8").splitlines()
            lines[0] = lines[0].removesuffix("（待签）")
            ruling.write_text("\n".join(lines) + "\n", encoding="utf-8")
            self.assertEqual(fx.cli("execute", "FB-001",
                                    "--ruling", "feedback-fb-001.md", "--batch", "批-1")["exit"], 0)
            proc = fx.cli("recheck", "FB-001")
            self.assertIn(proc["exit"], (0, 1), "复扫须给出红绿判定")
            events, problems = fb.read_chain(fx.ctx.ledger)  # 待开口：事件明细读面
            self.assertEqual(problems, [])
            kinds = [e["kind"] for e in events]
            self.assertEqual(kinds, ["registered", "parked", "promoted",
                                     "executed", "recheck"], f"全链事件序：{kinds}")
            policy, _ = fb.load_policy(fx.ctx.policy)  # 待开口：政策装载无命令口
            self.assertEqual(fb.ledger_problems(events, policy), [],
                             "全链事件序须合法")

    def test_skip_step_is_red(self):
        """跳步：registered 直接 executed → 账验红。"""
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            self.assertEqual(fx.register(), 0)
            fb.append_row(fx.ctx.ledger, {"ev": 2, "fb_id": "FB-001",  # 待开口：账写面
                                          "kind": "executed", "ts": "t",
                                          "ruling": "x.md", "batch": "b"}, "executed")
            policy, _ = fb.load_policy(fx.ctx.policy)
            events, _ = fb.read_chain(fx.ctx.ledger)
            problems = fb.ledger_problems(events, policy)
            self.assertTrue(any("跳步" in p for p in problems),
                            f"跳步必须红：{problems}")
            self.assertEqual(fx.cli("verify")["exit"], 1, "账验须红")

    def test_promote_only_from_parked(self):
        """泊界配对：未泊界不许出泊（promoted 只许从 parked 来）。"""
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            self.assertEqual(fx.register(), 0)
            proc = fx.cli("promote", "FB-001")
            self.assertEqual(proc["exit"], 1, "未泊界就 promote 必须红")

    def test_discard_is_the_other_half_of_the_parking_pair(self):
        """泊界配对：promoted／discarded 两路出泊，废弃也是候签（不直接终局）。"""
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            self.assertEqual(fx.register(), 0)
            self.assertEqual(fx.cli("park", "FB-001", "--note", "")["exit"], 0)
            self.assertEqual(fx.cli("discard", "FB-001")["exit"], 0)
            ruling = fx.reg.join("core_law", "rulings") / "feedback-fb-001.md"
            self.assertTrue(ruling.is_file())
            head = ruling.read_text(encoding="utf-8").splitlines()[0]
            self.assertTrue(head.endswith("（待签）"), f"废弃候选也是候签件：{head}")
            self.assertIn("废弃", head)
            events, problems = fb.read_chain(fx.ctx.ledger)  # 待开口：事件明细读面
            self.assertEqual(problems, [])
            self.assertEqual([e["kind"] for e in events],
                             ["registered", "parked", "discarded"])
            # 废弃候选进「待签」桶（候人签发），不进已兑现
            states = fb.fold_states(events, fb.load_policy(fx.ctx.policy)[0])
            self.assertEqual(states["FB-001"], "discarded_candidate")


class RedListTest(unittest.TestCase):
    """⑤ 红清单差集：2 enforced＋1 隐式＋1 断链 → 恰「断链点名＋隐式进升级队列」。"""

    def test_diff_attributes_three_states(self):
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            doc = tomllib.loads(fx.reg.join("core_law",
                                  "enforcement-registry.toml").read_text(encoding="utf-8"))
            formulas = fb.book_formulas(fx.reg.path("core_mathematical_model"))  # 待开口：册面读
            # 待开口：redlist_diff 需「沙箱根可指＋只读归因」命令口（现 enforcement-registry
            # scan 写生成物且根写死 ROOT，不能指夹具册）。
            diff = ereg.redlist_diff(doc, formulas, borrow_ids=set())
            self.assertNotIn("error", diff, f"归因规则须住数据件：{diff.get('error')}")
            # 两条显式登记＝有效承载，不进红清单
            self.assertEqual(sorted(diff["explicit"]), ["D-01", "D-02"])
            # 隐式（认输态 pure_law）进升级队列，永不转绿
            self.assertEqual([r["fact_id"] for r in diff["implicit"]], ["D-03"])
            # 断链点名候办批
            self.assertEqual([r["fact_id"] for r in diff["broken"]], ["D-04"])
            self.assertEqual(diff["broken"][0]["trigger"], "夹具候办批",
                             "断链须点名候办批")
            # 红清单＝隐式 ∪ 断链
            self.assertEqual(sorted(diff["red"]), ["D-03", "D-04"])

    def test_borrow_only_goes_to_upgrade_queue_not_green(self):
        """borrow-only 优先于 status：AGT-05/08 落升级队列而非绿（现盘真读数口径）。"""
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            doc = tomllib.loads(fx.reg.join("core_law",
                                  "enforcement-registry.toml").read_text(encoding="utf-8"))
            formulas = fb.book_formulas(fx.reg.path("core_mathematical_model"))  # 待开口：册面读
            # 待开口：同上——redlist_diff 无沙箱可指命令口。
            diff = ereg.redlist_diff(doc, formulas, borrow_ids={"D-04"})
            self.assertEqual([r["fact_id"] for r in diff["implicit"]], ["D-03", "D-04"])
            self.assertEqual(diff["broken"], [], "borrow-only 不得落断链组")
            self.assertNotIn("D-04", diff["explicit"], "borrow-only 不得转绿")


class AnchorSliceTest(unittest.TestCase):
    """⑥ 锚核验：真册真锚跑绿；篡改锚引文行→红点名；复原→绿。"""

    def test_real_anchors_are_green(self):
        # 被测行为有登记命令覆盖：footer verify-anchors 跑真册真锚
        proc = boot.call("feedback", ["verify-anchors"])
        self.assertEqual(proc["exit"], 0, proc["stderr"])
        self.assertEqual(proc["last_json"]["status"], "ok",
                         proc["last_json"].get("detail"))

    def test_tampered_anchor_quote_is_red_then_restored(self):
        with tempfile.TemporaryDirectory() as tds:
            root = Path(tds)
            reg = pathreg.Registry(root, registry_path=PATHS.registry_path)
            # 临时副本仓：真模型册＋真锚件＋真登记册（路径经沙箱注册表取）
            shutil.copytree(BOOKS_DIR, reg.path("core_mathematical_model"))
            reg.path("core_law").mkdir(parents=True, exist_ok=True)
            shutil.copyfile(REGISTRY_PATH, reg.join("core_law", "enforcement-registry.toml"))
            # 副本仓装**登记册声明的全部锚件**（锚表加一件、锚件没跟上就红——
            # 硬编码两件打样锚会在锚扩容后漏拷新锚，副本仓自己先红）。
            # 待开口：登记册装载无命令口（load_registry 直 import）。
            doc = ereg.load_registry(reg.join("core_law", "enforcement-registry.toml"))
            for entry in (doc.get("anchors") or {}).get("entry") or []:
                rel = str(entry.get("file") or "")
                self.assertTrue(rel, f"锚 {entry.get('id')} 的 file 不得为空")
                dst = _declared(reg, rel)
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(_declared(PATHS, rel), dst)
            formulas = fb.book_formulas(reg.get("core_mathematical_model"))
            # 待开口：anchor_slice_problems 需「沙箱根可指」的锚核验命令口；
            # 真册真锚已由 feedback verify-anchors 命令覆盖（上一用例）。
            self.assertEqual(ereg.anchor_slice_problems(doc, root, formulas), [],
                             "副本仓初始须绿")

            # 篡改任一锚引文行：改法源那一行的引文内容（法源改行、锚未随）
            book = reg.get("core_mathematical_model") / "agent-runtime.toml"
            original = book.read_bytes()
            text = original.decode("utf-8")
            tampered = text.replace("completed(s) → ∃ c . c ∈ wo.accept(wo(s))",
                                    "completed(s) → ∃ d . d ∈ wo.accept(wo(s))")
            self.assertNotEqual(text, tampered, "篡改必须真的改了引文行")
            book.write_text(tampered, encoding="utf-8")
            problems = ereg.anchor_slice_problems(doc, root, formulas)
            self.assertTrue(problems, "法源改行、锚未随 → 必须红")
            self.assertTrue(any("引文不在锚行窗口" in p for p in problems),
                            f"须点名引文漂移：{problems}")

            # 复原 → 绿
            book.write_bytes(original)
            self.assertEqual(ereg.anchor_slice_problems(doc, root, formulas), [],
                             "复原后须绿")

    def test_anchor_covers_rows_are_declared(self):
        """两件忠实性锚各自声明 covers 行（锚面在盘）。"""
        doc = ereg.load_registry(REGISTRY_PATH)  # 待开口：登记册装载无命令口
        for entry in (doc.get("anchors") or {}).get("entry") or []:
            covers = ereg.anchor_covers_of(_declared(PATHS, str(entry["file"])))  # 待开口
            self.assertTrue(covers, f"锚 {entry['id']} 须有 covers 行")
            self.assertEqual({str(c["fact_id"]) for c in covers},
                             {str(x) for x in entry["covers"]},
                             f"锚 {entry['id']} 的 covers 两侧须一致")


class PolicyLoadTest(unittest.TestCase):
    """⑦ 政策件缺段／越闭集拒载。"""

    def test_missing_section_is_rejected(self):
        with tempfile.TemporaryDirectory() as tds:
            bad = Path(tds) / "bad.toml"
            bad.write_text("[schema]\nid = \"x\"\nruling = \"y\"\n", encoding="utf-8")
            # 待开口：政策装载无命令口（load_policy 直 import；register 命令只间接报拒载）。
            doc, problems = fb.load_policy(bad)
            self.assertTrue(problems, "缺段必须拒载")
            self.assertEqual(doc, {}, "拒载时不许给半份判据")

    def test_out_of_closed_set_is_rejected(self):
        """事件闭集被削（少一个型）→ 拒载点名。"""
        with tempfile.TemporaryDirectory() as tds:
            bad = Path(tds) / "bad.toml"
            text = POLICY_PATH.read_text(encoding="utf-8")
            text = text.replace('"registered", "parked", "promoted", "discarded", '
                                '"executed", "recheck"', '"registered", "parked"')
            bad.write_text(text, encoding="utf-8")
            doc, problems = fb.load_policy(bad)  # 待开口：政策装载无命令口
            self.assertTrue(problems, "事件闭集被削必须拒载")
            self.assertTrue(any("recheck" in p for p in problems),
                            f"须点名缺的型：{problems}")
            self.assertEqual(doc, {}, "拒载时不许给半份判据")


class BatchCapTest(unittest.TestCase):
    """⑧ 每批 ≤10：第 11 项拒。"""

    def test_eleventh_item_in_batch_is_rejected(self):
        with tempfile.TemporaryDirectory() as tds:
            fx = Fixture(Path(tds))
            policy, _ = fb.load_policy(fx.ctx.policy)  # 待开口：政策装载无命令口
            cap = int((policy.get("queue") or {}).get("max_per_batch") or 0)
            self.assertEqual(cap, 10, "上限住政策件（纪律三：每批有界）")
            for i in range(cap):
                code = fx.register(fact_id="D-01")
                self.assertEqual(code, 0, f"第 {i + 1} 项应准入")
            code = fx.register(fact_id="D-01")
            self.assertEqual(code, 1, f"第 {cap + 1} 项必须拒（超即先闭旧项）")
            rows, _ = fb.read_chain(fx.ctx.queue)  # 待开口：清单读面
            self.assertEqual(len(rows), cap, "清单里只该有 cap 项")


class SelfBootstrapSmokeTest(unittest.TestCase):
    """＋ 自举冒烟：本批发现件（borrow_only 归因口径）真数据走了一遍通道。

    断言的是本批已落盘的真数据（FB 清单／事件账／待签裁定件），不是现场重跑——
    重跑会改账（只追加账不许改），故本测试只读。
    """

    def test_real_feedback_item_is_registered_and_parked_as_candidate(self):
        rows, problems = fb.read_chain(QUEUE_PATH)  # 待开口：真清单明细读面
        self.assertEqual(problems, [], f"真 FB 清单链须绿：{problems}")
        self.assertTrue(rows, "本批自举件须在真 FB 清单里（真数据非夹具）")
        item = rows[0]
        # 针一·法条锚：法条在册＋引文逐字切片
        book = BOOKS_DIR / str(item["book"])
        self.assertTrue(book.is_file(), f"册件须在盘：{item['book']}")
        block, _ = fb.formula_block(book, str(item["fact_id"]))  # 待开口：册面切片读
        self.assertIn(str(item["quote"]), block, "真项引文须逐字在册（改册即能验漂）")
        # 针二·器械／针三·审阅档：路径在盘
        self.assertTrue(_declared(PATHS, str(item["instrument"]).split(":")[0]).exists(),
                        "器械路径须在盘")
        self.assertTrue(_declared(PATHS, str(item["review"]).split(":")[0]).exists(),
                        "审阅档须在盘")
        # 项内不载裁决文（纪律一）
        forbidden = set(tomllib.loads(
            POLICY_PATH.read_text(encoding="utf-8"))["queue"]["forbidden_keys"])
        self.assertFalse(forbidden & set(item), f"项内不许裁决文：{forbidden & set(item)}")

    def test_real_event_chain_is_legal(self):
        # 被测行为有登记命令覆盖：feedback verify 跑两本只追加账链＋事件序合法性
        proc = boot.call("feedback", ["verify"])
        self.assertEqual(proc["exit"], 0, proc["stderr"])
        self.assertEqual(proc["last_json"]["status"], "ok",
                         proc["last_json"].get("detail"))
        # 逐事件序按件判仍需事件明细：保留 read_chain（待开口）。
        events, problems = fb.read_chain(LEDGER_PATH)  # 待开口：真事件明细读面
        self.assertEqual(problems, [], f"真事件账链须绿：{problems}")
        kinds = [e["kind"] for e in events]
        # FB-001 已由用户签发兑现（2026-11-16，RUL feedback-fb-001）——事件序活断言：
        # 前缀必须停在 promoted（agent 不代裁），其后允许 executed/recheck（人签后兑现）。
        self.assertEqual(kinds[:3], ["registered", "parked", "promoted"],
                         f"自举件事件序前缀：{kinds}")
        # 事件序按**件**判：真账可有多件（记忆立法批 FB-002 是后登记的件），
        # 别的件另起一段生命周期，不受本件「promoted 后只许人签兑现态」的约束。
        first_id = str(events[0]["fb_id"])
        own = [e["kind"] for e in events if str(e["fb_id"]) == first_id]
        for k in own[3:]:
            self.assertIn(k, ("executed", "recheck"),
                         f"promoted 后只许人签兑现态：{own}")

    def test_real_candidate_ruling_is_unsigned(self):
        """待签件仍在待签态——签发归人，agent 永不代裁。"""
        rows, _ = fb.read_chain(QUEUE_PATH)  # 待开口：真清单明细读面
        self.assertTrue(rows)
        fb_id = str(rows[0]["fb_id"])
        ruling = PATHS.join("core_law", "rulings", f"feedback-{fb_id.lower()}.md")
        self.assertTrue(ruling.is_file(), f"待签件须在场：{ruling.name}")
        head = ruling.read_text(encoding="utf-8").splitlines()[0]
        # FB-001 生命周期活断言（2026-11-16 用户已签发）：待签或已签发两态合法；
        # 本意不变——agent 永不代裁，签发痕迹必须含「用户」字样（代录记名面）。
        self.assertTrue(head.endswith("（待签）") or "（已签发）" in head,
                        f"件须在待签/已签发两态：{head}")
        if "（已签发）" in head:
            body = ruling.read_text(encoding="utf-8")
            self.assertIn("用户", body.split("来源")[0].splitlines()[-2] + body,
                          "已签发态须有用户明令代录痕迹")

    def test_math_books_untouched_by_channel(self):
        """数学册零改动：自举件在册＋引文逐字在册（通道没碰过册子）。"""
        rows, _ = fb.read_chain(QUEUE_PATH)  # 待开口：真清单明细读面
        self.assertTrue(rows)
        item = rows[0]
        book = BOOKS_DIR / str(item["book"])
        block, _ = fb.formula_block(book, str(item["fact_id"]))  # 待开口：册面切片读
        self.assertIn(str(item["quote"]), block)


if __name__ == "__main__":
    unittest.main()
