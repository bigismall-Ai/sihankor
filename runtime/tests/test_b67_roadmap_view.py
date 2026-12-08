# 路线现算视图考题（批67）——防腐三铁律（确定／不回流／不编造）是验收核心。
#
# 病灶：ROADMAP.md 类「预测未来的快照」必然腐烂（人忘了更、账变了它没变）。
# 治法：视图不是文档——py/roadmap_view.py 每次渲染从三层活账（候办账哈希链／
#       批件史工单目录／事实层台账登记册）现算，账变视图变、账不动视图不动；
#       域分组判据住数据件 py/roadmap-domains.toml（渲染器零内容性字符串）。
# 考题清单（工单 WORKORDER-b67 ①..⑤＋红线自检）：
#   ① 确定：同账态两渲字节同（mock 账目录夹具，子进程两跑逐字节比对）；
#   ② 不回流：渲染前后三账 mtime/行数/链头不变（夹具亲验，含 --out 落盘路径）；
#   ③ 不编造：删掉 mock 账里的某节（工单目录/台账/REPORT/债记号项）→该节标缺/标无，不造数；
#   ④ 链验不过：篡改 mock 候办账一行 →腐烂哨红、整页 fail-closed 拒读（页内零账面内容）；
#   ⑤ 真账冒烟：真三账渲出一页（证据不在场则跳过——不造数）；
#   ⑥ 红线·零预测：渲染器源码与 mock 渲页无「预计/计划/下一步将/将于/即将」措辞；
#   ⑦ 红线·零内容性字符串：渲染器 AST 字符串常量里无任何域名/种子词/债记号（判据住数据件）；
#   ⑧ 红线·确定律面：渲染器不 import datetime/time/random（无渲染时刻无随机）；
#   ⑨ 册盘对表：cli-registry 的 usage 与头注首行逐字同（自报门合并零意外）；
#   ⑩ stats 接口确定性：同登记册两调回执全等。
# 跑法：cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests -p "test_b67_roadmap_view.py" -v

import json
import os
import shutil
import sys
import tempfile
import tomllib
import unittest
import ast
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))
import roadmap_view as rv  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

RENDERER = PATHS.path("file_py_roadmap_view_py")
DOMAINS = PATHS.path("roadmap_domains")
REAL_WS = rv.find_workspace(REPO)

BANNED_WORDS = ("预计", "计划", "下一步将", "将于", "即将")


# ── mock 世界搭建（一切读写只进 tempfile，真仓零写入） ──────────────────────

def _chain_write(path: Path, events: list[dict]) -> None:
    """按候办账链口径落盘：行 prev＝上一行落盘字节（含尾换行）sha256，首行 64 个 0。"""
    prev = rv.CHAIN_GENESIS
    lines = []
    seq = 0
    for ev in events:
        seq += 1
        rec = dict(ev)
        rec["schema"] = "backlog/event@1"
        rec["seq"] = seq
        rec["prev"] = prev
        raw = (json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
        lines.append(raw)
        prev = rv._line_digest(raw[:-1])
    path.write_bytes(b"".join(lines))


def _mock_events(n_open: int = 3, debt_titles: bool = True) -> list[dict]:
    """mock 活项事件：n_open 条 added（含一条带债记号）＋1 条 closed（另号）。"""
    at = "2026-11-28T09:00:00+08:00"
    evs = []
    seeds = [
        ("P-101", "mock 引擎题：判卷器基底取法候修", ["runtime/bench/runner.py"], ""),
        ("P-102", "mock 评测题：考卷留出覆盖复测", ["experiments/exp-x/REPORT.md"], ""),
        ("P-103", "mock 治理题：词册正名一批", ["docs/rulings/r-x.md"], ""),
    ]
    for iid, title, refs, note in seeds[:n_open]:
        evs.append({"at": at, "id": iid, "type": "item.added",
                    "title": title, "note": note, "refs": refs})
    if debt_titles and n_open >= 3:
        evs.append({"at": at, "id": "P-104", "type": "item.added",
                    "title": "mock 债题：摘录钉源存量债 9 件待还（候签）",
                    "note": "", "refs": []})
        evs.append({"at": at, "id": "P-105", "type": "item.added",
                    "title": "mock 反哺题：语料扩容取件",
                    "note": "", "refs": ["research/r.md"]})
    evs.append({"at": at, "id": "P-099", "type": "item.added",
                "title": "mock 已结题", "note": "", "refs": []})
    evs.append({"at": at, "id": "P-099", "type": "item.closed", "outcome": "done"})
    return evs


def _make_world(setup: dict) -> dict:
    """搭一套 mock 世界：候办账＋批件史＋rigs＋事实层仓（tempfile，随测清理）。"""
    root = Path(tempfile.mkdtemp(prefix="b67mock-"))
    ws = root / "ws"
    (ws / ".backlog").mkdir(parents=True)
    if setup.get("backlog", True):
        _chain_write(ws / ".backlog" / "events.ndjson", _mock_events())
    rigs = ws / "experiments" / "rigs"
    if setup.get("workorders", True):
        (rigs / "WORKORDERS").mkdir(parents=True)
        (rigs / "WORKORDERS" / "WORKORDER-b90.md").write_text("# b90 工单\n", encoding="utf-8")
        (rigs / "WORKORDERS" / "WORKORDER-b91.md").write_text("# b91 工单\n", encoding="utf-8")
        (rigs / "WORKORDERS" / "WORKORDER-b92.md").write_text("# b92 工单\n", encoding="utf-8")
        (rigs / "WORKORDERS" / "WORKORDER-b2fix.md").write_text("# b2fix 工单\n", encoding="utf-8")
        (rigs / "WORKORDERS" / "WORKORDER-par.md").write_text("# par 工单\n", encoding="utf-8")
        (rigs / "DONE-B90.txt").write_text("done\n", encoding="utf-8")
        (rigs / "out-b91.md").write_text("# b91 报告\n", encoding="utf-8")
        (rigs / "mcode-rig-b92" / "out-b92.md").parent.mkdir(parents=True, exist_ok=True)
        (rigs / "mcode-rig-b92" / "out-b92.md").write_text("# b92 报告（rig 内）\n", encoding="utf-8")
    if setup.get("reports", True):
        (ws / "experiments" / "exp1").mkdir(parents=True)
        (ws / "experiments" / "exp1" / "REPORT-A.md").write_text("# REPORT-A 首行\n正文\n", encoding="utf-8")
        (ws / "experiments" / "REPORT-B.md").write_text("# REPORT-B 首行\n", encoding="utf-8")
    repo = root / "mockrepo"
    (repo / "core" / "law").mkdir(parents=True)
    if setup.get("gate_ledger", True):
        rows = [
            {"ts": "2026-11-28T08:00:00Z", "commit": None, "dirty": True,
             "gates": {"自检": "ok", "核签": "reject"}, "gates_sha": "a" * 16},
            {"ts": "2026-11-28T08:05:00Z", "commit": "f" * 40, "dirty": False,
             "gates": {"自检": "ok", "核签": "ok"}, "gates_sha": "b" * 16},
        ]
        (repo / "core" / "law" / "gate-ledger.ndjson").write_text(
            "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows),
            encoding="utf-8")
    if setup.get("registry", True):
        shutil.copyfile(REPO / "core" / "law" / "enforcement-registry.toml",
                        repo / "core" / "law" / "enforcement-registry.toml")
    return {"root": root, "ws": ws, "repo": repo,
            "backlog": ws / ".backlog" / "events.ndjson",
            "workorders": rigs / "WORKORDERS", "rigs": rigs}


def subprocess_run(world: dict | None = None, extra: list[str] | None = None):
    """起子进程渲 mock 世界（隔离、可取退出码与 stdout 字节）。"""
    import subprocess
    if world is None:
        argv = [sys.executable, str(RENDERER)]
    else:
        argv = [sys.executable, str(RENDERER),
                "--repo", str(world["repo"]),
                "--workspace", str(world["ws"])]
    proc = subprocess.run(argv + (extra or []), capture_output=True)
    return proc


def _face_of(path: Path) -> tuple:
    """三账只读面读数：mtime/bytes/行数/链头（mock 夹具与真账同一把尺）。"""
    st = os.stat(path)
    data = path.read_bytes()
    lines = data.split(b"\n")
    if lines and lines[-1] == b"":
        lines.pop()
    head = rv._line_digest(lines[-1]) if lines else ""
    return (int(st.st_mtime), st.st_size, len(lines), head)


def _dir_face(path: Path) -> tuple:
    agg = 0
    newest = 0
    for p in sorted(path.rglob("*")):
        if p.is_file():
            st = os.stat(p)
            agg ^= int.from_bytes(hashlib_file_digest(p), "big")
            newest = max(newest, int(st.st_mtime))
    return (agg, newest)


def hashlib_file_digest(p: Path) -> bytes:
    import hashlib
    return hashlib.sha256(p.read_bytes()).digest()


class TestB67RoadmapView(unittest.TestCase):
    def setUp(self):
        self._worlds = []

    def tearDown(self):
        for w in self._worlds:
            shutil.rmtree(w["root"], ignore_errors=True)

    def world(self, setup: dict | None = None) -> dict:
        w = _make_world(setup or {})
        self._worlds.append(w)
        return w

    # ① 确定：同账态两渲字节同
    def test_01_two_renders_byte_identical(self):
        w = self.world()
        p1 = subprocess_run(w)
        p2 = subprocess_run(w)
        self.assertEqual(p1.returncode, 0, p1.stderr.decode("utf-8", "replace"))
        self.assertEqual(p1.stdout, p2.stdout, "两渲必须逐字节同（确定律）")
        o1 = w["root"] / "p1.md"
        o2 = w["root"] / "p2.md"
        r1 = subprocess_run(w, ["--out", str(o1)])
        r2 = subprocess_run(w, ["--out", str(o2)])
        self.assertEqual(r1.returncode, 0)
        self.assertEqual(o1.read_bytes(), o2.read_bytes(), "--out 两渲落盘逐字节同")

    # ② 不回流：渲染前后三账 mtime/行数/链头不变
    def test_02_no_write_back_three_ledgers_untouched(self):
        w = self.world()
        before_backlog = _face_of(w["backlog"])
        before_wo = _dir_face(w["workorders"])
        before_gl = _face_of(w["repo"] / "core" / "law" / "gate-ledger.ndjson")
        before_reg = _face_of(w["repo"] / "core" / "law" / "enforcement-registry.toml")
        before_tree = _dir_face(w["ws"] / ".backlog")
        out = w["root"] / "page.md"
        r1 = subprocess_run(w, ["--out", str(out)])
        r2 = subprocess_run(w)
        self.assertEqual(r1.returncode, 0)
        self.assertEqual(r2.returncode, 0)
        self.assertEqual(_face_of(w["backlog"]), before_backlog, "候办账被写回流＝红")
        self.assertEqual(_dir_face(w["workorders"]), before_wo, "批件史被写回流＝红")
        self.assertEqual(_face_of(w["repo"] / "core" / "law" / "gate-ledger.ndjson"),
                         before_gl, "门禁台账被写回流＝红")
        self.assertEqual(_face_of(w["repo"] / "core" / "law" / "enforcement-registry.toml"),
                         before_reg, "登记册被写回流＝红")
        self.assertEqual(_dir_face(w["ws"] / ".backlog"), before_tree,
                         "候办账目录有新增件（旁挂写）＝红")

    # ③ 不编造：删掉某节 → 标缺/标无，不造数
    def test_03_missing_sources_marked_not_fabricated(self):
        w = self.world({"workorders": False, "reports": False,
                        "gate_ledger": False, "registry": False})
        proc = subprocess_run(w)
        self.assertEqual(proc.returncode, 0)
        page = proc.stdout.decode("utf-8")
        self.assertIn("## 二、在跑", page)
        self.assertIn(rv.DOT, page.split("## 二、在跑")[1].split("## 三、")[0],
                      "批件史缺席必须标缺")
        self.assertNotIn("b90", page.split("## 二、在跑")[1].split("## 三、")[0],
                         "无工单目录不得编出批号")
        self.assertIn("未见 REPORT-*.md", page, "REPORT 缺席必须如实标缺")
        self.assertIn("门禁台账末行：" + rv.DOT, page, "台账缺席必须标缺")
        self.assertNotIn("stats 只读接口回执", page, "登记册缺席不得编 stats 回执")
        # 债节：无带债记号活项 → 如实标「无」而非编造
        w2 = self.world()
        evs = _mock_events(debt_titles=False)
        _chain_write(w2["backlog"], evs)
        proc2 = subprocess_run(w2)
        self.assertEqual(proc2.returncode, 0)
        debt_sec = proc2.stdout.decode("utf-8").split("## 四、")[1].split("## 五、")[0]
        self.assertIn("无带债记号者", debt_sec)
        self.assertNotIn("P-104", debt_sec, "债项已删不得再列")

    # ④ 链验不过 → 腐烂哨红、整页拒读（fail-closed）
    def test_04_tampered_chain_fail_closed(self):
        w = self.world()
        good = subprocess_run(w)
        self.assertEqual(good.returncode, 0)
        data = w["backlog"].read_bytes()
        lines = data.split(b"\n")
        victim = None
        for i, raw in enumerate(lines):
            if b"P-102" in raw:
                victim = i
                break
        self.assertIsNotNone(victim)
        lines[victim] = lines[victim].replace(b"mock", b"torn", 1)
        w["backlog"].write_bytes(b"\n".join(lines))
        bad = subprocess_run(w)
        self.assertEqual(bad.returncode, 1, "链验不过必须拒读（退出码 1）")
        page = bad.stdout.decode("utf-8")
        self.assertIn("fail-closed", page)
        self.assertIn("链验不过", page)
        self.assertNotIn("P-102", page, "拒读页不得漏出被篡改账的任何项")
        self.assertNotIn("评测题", page, "拒读页不得漏出账面标题")
        receipt = json.loads(page.strip().splitlines()[-1])
        self.assertEqual(receipt["status"], "fail-closed")
        self.assertNotIn("open_items", receipt.get("detail", {}), "拒读回执不得带账面读数")

    # ⑤ 真账冒烟：真三账渲出一页（证据不在场则跳过——不造数）
    def test_05_real_ledger_smoke(self):
        if REAL_WS is None:
            self.skipTest("真工作区不在场（无候办账）——常态缺证设计跳过")
        proc = subprocess_run(None, ["--repo", str(REPO)])  # 真仓真账，缺省推导工作区
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        page = proc.stdout.decode("utf-8")
        for sec in ("## 一、现在在哪", "## 二、在跑", "## 三、候选下一步",
                    "## 四、未还债", "## 五、腐烂哨"):
            self.assertIn(sec, page, "真账冒烟缺分节：" + sec)
        self.assertIn("链验 过", page, "真账链必须验过")
        self.assertIn("活项 ", page)

    # ⑥ 红线·零预测措辞（渲染器源码＋mock 渲页）
    def test_06_no_prediction_wording(self):
        src = RENDERER.read_text(encoding="utf-8")
        for word in BANNED_WORDS:
            self.assertNotIn(word, src, "渲染器源码含预测措辞：" + word)
        w = self.world()
        proc = subprocess_run(w)
        page = proc.stdout.decode("utf-8")
        for word in BANNED_WORDS:
            self.assertNotIn(word, page, "渲染页含预测措辞：" + word)

    # ⑦ 红线·零内容性字符串（AST 面取字符串常量全量比对判据件）
    def test_07_zero_content_strings_in_renderer(self):
        doc = tomllib.loads(DOMAINS.read_text(encoding="utf-8"))
        content: set[str] = set()
        for d in doc.get("domain", []):
            content.add(d["name"])
            content.update(d.get("seed_any") or [])
            content.update(d.get("refs_prefix") or [])
            content.update(d.get("title_any") or [])
        content.update(doc.get("debt", {}).get("markers") or [])
        tree = ast.parse(RENDERER.read_text(encoding="utf-8"))
        consts: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                consts.add(node.value)
        clash = sorted(c for c in content if c in consts)
        self.assertEqual(clash, [], "渲染器字符串常量含判据内容（应住数据件）：" + repr(clash))

    # ⑧ 红线·确定律面：无渲染时刻无随机
    def test_08_no_time_or_random_imports(self):
        tree = ast.parse(RENDERER.read_text(encoding="utf-8"))
        banned = {"datetime", "time", "random", "uuid"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    self.assertNotIn(a.name.split(".")[0], banned,
                                     "渲染器禁用非确定源：" + a.name)
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn(node.module.split(".")[0], banned,
                                 "渲染器禁用非确定源：" + node.module)

    # ⑨ 册盘对表：cli-registry 行与头注首行逐字同（自报门合并零意外）
    def test_09_registry_row_matches_docstring(self):
        doc = tomllib.loads((REPO / "core" / "law" / "cli-registry.toml").read_text(encoding="utf-8"))
        rows = [r for r in doc.get("cli", []) if r.get("name") == "roadmap-view"]
        self.assertEqual(len(rows), 1, "注册表 roadmap-view 行必须恰一条")
        row = rows[0]
        self.assertEqual(row["path"], "py/roadmap_view.py")
        self.assertFalse(row["in_gates"], "只读视图不进门")
        first = rv.__doc__.strip().splitlines()[0].strip()
        self.assertEqual(row["usage"], first, "usage 必须与头注首行逐字同（自报门对表）")

    # ⑪ 负例（R84.5 键缺即红）：mock 仓没有 enforcement_registry_src 这个登记键
    #     可取的位置 → stats 面必须如实报「键缺即红」，不许拿别的路径或 None 兜底。
    def test_11_missing_registry_key_is_red_not_fallback(self):
        w = self.world()
        proc = subprocess_run(w)
        page = proc.stdout.decode("utf-8")
        self.assertIn("键缺即红", page, "登记键取不到必须报红（键缺即红，不兜底）")
        self.assertNotIn("mock 根缺 toolkit_devices 模块目录", page,
                         "不许留旧的兜底措辞（那是为 mock 仓放宽的写法）")

    # ⑩ stats 接口确定性：同登记册两调回执全等
    def test_10_registry_stats_deterministic(self):
        r1 = rv.read_registry(REPO)
        r2 = rv.read_registry(REPO)
        self.assertEqual(r1["stats"], r2["stats"], "stats 回执必须两调全等")
        self.assertIsNotNone(r1["stats"], "真仓 stats 接口应可得")

    # ⑪ 法源通行证在册：模型覆盖册有 roadmap-view 行（缺行＝「未经允许的代码写入」红）
    def test_11_model_coverage_passbook_row(self):
        doc = tomllib.loads((REPO / "core" / "law" / "model-coverage.toml").read_text(encoding="utf-8"))
        units = [u for u in doc.get("unit", []) if u.get("name") == "roadmap-view"]
        self.assertEqual(len(units), 1, "模型覆盖册 roadmap-view 行必须恰一条")
        self.assertEqual(units[0]["kind"], "tool")
        self.assertIn(units[0]["coverage"], doc.get("schema", {}).get("coverages", []))


if __name__ == "__main__":
    unittest.main()
