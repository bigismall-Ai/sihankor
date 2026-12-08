"""循环模式调研批〇 考题件：六卡/两报告在位＋五条承重引文机械抽查（vendor 缺席 skip）＋负例自证。

这是什么：把本调研批原先靠人手做的「防编造抽查」升格成机械考题件。
原状：EXAMS.md 的考题①是人工 grep 抽查五条引文（结论写在叙述里，机器不管）；
现状：本件在 vendor 树上逐条真读——行号在界内、该行（或报告所引的窗口）含关键词才算命中。

判据面（本件自带，无新法条）：
  本批是调研批，产出件在 experiments/exp-loop-survey/ 下（不入 core/law/ 法源根），
  故本件不引法源条款；它的判据是本件内两张硬编码表：
    ① SIX_QUESTIONS —— 六问骨架的宽松关键词（每卡须各问标题字样在位）；
    ② LOAD_BEARING_CITATIONS —— 五条承重引文（仓内相对路径＋行号＋关键词＋报告落点）。
  承重引文表不许抄自本件自身的断言，须与报告里写的出处一致（故每条带 report_locator，
  落点真须在报告卡里出现）——否则表与报告各说各话，防编造就漏了。

考题（先红后绿，缺件即红）：
  ① 六卡在位且非空（opencode/zcode/mcode/pi-agent/raven/deepseek-harness）；
  ② 每卡含六问骨架（①-⑥ 各问标题字样在卡内，宽松关键词匹配）；
  ③ 两报告在位且含结构：ANCHORS.md 含「共识」「独门」「包袱」三节名；
     COMPARISON.md 含六仓名；
  ④ 引文抽查机械化（核心）：五条承重引文逐条对 vendor 树真读——
     行在界内＋（单行型）该行含关键词／（窗口型）报告所引窗口内含关键词，
     且报告卡里确实写着这处出处。覆盖仓数须 ≥4。
  ⑤ 负例自证（见过失败才算数）：校验器内置三条故意错的引文
     （文件不存在／行号越界／行在界内但关键词不在该行）——校验器对它必返回不命中；
     另以临时夹具证明校验器语义（不依赖 vendor，vendor 缺席时负例自证仍算数）。
  ⑥ EXAMS.md 在位。

诚实面（前置说明，不藏）：
  * vendor 树（/Users/moc/workspaces/SiAgent/research/vendor）是外部仓浅克隆，只读，
    不入 git。非本机（或树被清）时，第④⑤条整类 skip，理由写明——宁跳过不假绿。
  * 本件只读 vendor 树，不 install／不 build／不执行外部仓任何代码（照名册纪律）。
  * 窗口型引文：报告里以 `:293`–`:298` 形式给出的是一段窗口，按窗口核；
    单行型引文严格逐行核（该行必含关键词）。

跑法（与全量同）：
  `cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests -k test_loop_survey`
"""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
import sys
sys.path.insert(0, str(REPO / "py"))
import sys
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)
SURVEY = PATHS.get("experiments") / "exp-loop-survey"

#: 六张对表卡（仓名＝文件名去 .md）。
CARDS = ("opencode", "zcode", "mcode", "pi-agent", "raven", "deepseek-harness")

#: 六问骨架（宽松关键词匹配：标题字样在卡内即算在位）。
SIX_QUESTIONS = (
    ("①", "主循环骨架"),
    ("②", "打回"),
    ("③", "停机判据"),
    ("④", "失败信息"),
    ("⑤", "长程"),
    ("⑥", "上下文装配"),
)

#: 两份报告件。
REPORTS = ("ANCHORS.md", "COMPARISON.md", "EXAMS.md")

#: ANCHORS.md 的三清单节名（各须在某个标题行里）。
ANCHORS_SECTIONS = ("共识", "独门", "包袱")


def _vendor_root() -> Path:
    """外部仓 vendor 树定位。

    环境变量 SIH_LOOP_SURVEY_VENDOR 是**硬覆盖**（设了就只认它，设了但不在场即整类 skip
    ——不许悄悄回落到别处，那会拿另一棵树冒充）；未设则按「仓邻目录 → 本机绝对路径」
    取首个在场者，全不在场则落到最后一个候选（→ skip）。
    """
    env = os.environ.get("SIH_LOOP_SURVEY_VENDOR")
    if env:
        return Path(env)
    cands = [REPO.parent / "research" / "vendor",
             Path("/Users/moc/workspaces/SiAgent/research/vendor")]
    for c in cands:
        if c.is_dir():
            return c
    return cands[-1]


VENDOR = _vendor_root()
VENDOR_PRESENT = VENDOR.is_dir()

#: 五条承重引文（硬编码）。每条＝
#:   repo    vendor 树下的仓目录名
#:   path    仓内相对路径
#:   line    行号（1 起）
#:   span    窗口行数（1＝单行型，逐行核；>1＝报告所引的 `:a`–`:b` 窗口）
#:   keyword 该行/窗口内必含的关键词
#:   card    报告里须真写着这处出处的卡件
#:   locator 报告里须真出现的出处字样
LOAD_BEARING_CITATIONS = (
    {
        "repo": "pi-agent",
        "path": "packages/coding-agent/src/core/agent-session.ts",
        "line": 1336,
        "span": 1,
        "keyword": "appendContextEdit",
        "card": "pi-agent.md",
        "locator": "agent-session.ts:1336",
    },
    {
        "repo": "raven",
        "path": "raven/agent/loop/no_progress.py",
        "line": 22,
        "span": 1,
        "keyword": "ladder",
        "card": "raven.md",
        "locator": "no_progress.py:22",
    },
    {
        "repo": "opencode",
        "path": "packages/core/src/session/runner/llm.ts",
        "line": 261,
        "span": 1,
        "keyword": "stepLimitReached",
        "card": "opencode.md",
        "locator": "llm.ts:261",
    },
    {
        "repo": "mcode",
        "path": "packages/agent-modules/goal/src/types.ts",
        "line": 22,
        "span": 1,
        "keyword": "budget_limited",
        "card": "mcode.md",
        "locator": "types.ts:22",
    },
    {
        "repo": "zcode",
        "path": "apps/zcode-cli/packages/contracts/src/tools/target.ts",
        "line": 293,
        "span": 6,          # 报告写的是 `:293`–`:298`（fail-open 块）
        "keyword": "fail-open",
        "card": "zcode.md",
        "locator": "target.ts:293",
    },
)

#: 三条故意错的引文（负例自证用）：文件不存在／行号越界／行在界内但关键词不在。
BROKEN_CITATIONS = (
    {
        "repo": "pi-agent",
        "path": "packages/coding-agent/src/core/no-such-file-9d3f.ts",
        "line": 10,
        "span": 1,
        "keyword": "appendContextEdit",
        "card": "pi-agent.md",
        "locator": "agent-session.ts:1336",
    },
    {
        "repo": "raven",
        "path": "raven/agent/loop/no_progress.py",
        "line": 999999,      # 越界（该文件只有三百多行）
        "span": 1,
        "keyword": "ladder",
        "card": "raven.md",
        "locator": "no_progress.py:22",
    },
    {
        "repo": "opencode",
        "path": "packages/core/src/session/runner/llm.ts",
        "line": 260,         # 行在界内，但该行不含 keyword
        "span": 1,
        "keyword": "appendContextEdit",
        "card": "opencode.md",
        "locator": "llm.ts:261",
    },
)


def check_citation(root: Path, spec: dict) -> tuple[bool, str]:
    """机械核验一条引文：返回 (命中?, 说明)。

    命中条件（两条都要满足）：
      ① 文件在 root/<repo>/<path> 存在；
      ② 行号在界内（1 ≤ line ≤ 文件行数）；
      ③ 该行（span=1）或所引窗口（span>1）内含 keyword。
    任何一条不满足即不命中——校验器只认事实，不认报告的自我声明。
    """
    path = root / spec["repo"] / spec["path"]
    if not path.is_file():
        return False, f"文件不在场：{path}"
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:                     # 读不动＝不命中（fail-closed）
        return False, f"文件读不动：{path}（{exc}）"
    if not lines:
        return False, f"文件为空：{path}"
    start = int(spec["line"])
    span = max(1, int(spec.get("span", 1)))
    if start < 1 or start > len(lines):
        return False, f"行号越界：{path}:{start}（文件共 {len(lines)} 行）"
    window = lines[start - 1:start - 1 + span]
    if not window:
        return False, f"窗口为空：{path}:{start}"
    kw = spec["keyword"]
    hit_lines = [start + i for i, ln in enumerate(window) if kw in ln]
    if not hit_lines:
        shown = " / ".join(ln.strip() for ln in window)
        return False, (f"关键词未命中：{path}:{start}"
                       f"{'+' + str(span - 1) if span > 1 else ''} 无「{kw}」"
                       f"（该处内容：{shown[:160]}）")
    return True, (f"命中：{path}:{hit_lines[0]} 含「{kw}」"
                  f"（文件共 {len(lines)} 行）")


# ---------------------------------------------------------------------------
# 考题①②③⑥：产出件在位与结构
# ---------------------------------------------------------------------------
class SurveyArtifactsPresence(unittest.TestCase):
    """①六卡在位且非空 ③两报告在位 ⑥EXAMS.md 在位。"""

    def test_six_cards_exist_and_non_empty(self):
        for name in CARDS:
            with self.subTest(card=name):
                path = SURVEY / f"{name}.md"
                self.assertTrue(path.is_file(), f"卡件缺位：{path}")
                text = path.read_text(encoding="utf-8")
                self.assertGreater(len(text.strip()), 200,
                                   f"卡件近乎空：{path}（{len(text.strip())} 字符）")

    def test_reports_exist_and_non_empty(self):
        for name in REPORTS:
            with self.subTest(report=name):
                path = SURVEY / name
                self.assertTrue(path.is_file(), f"报告件缺位：{path}")
                self.assertGreater(len(path.read_text(encoding="utf-8").strip()), 200,
                                   f"报告件近乎空：{path}")


class SixQuestionSkeleton(unittest.TestCase):
    """②每卡含六问骨架（①-⑥ 各问标题字样在卡内，宽松匹配）。"""

    def test_each_card_carries_all_six_questions(self):
        for name in CARDS:
            path = SURVEY / f"{name}.md"
            self.assertTrue(path.is_file(), f"卡件缺位：{path}")
            text = path.read_text(encoding="utf-8")
            for circled, keyword in SIX_QUESTIONS:
                with self.subTest(card=name, question=circled):
                    self.assertIn(keyword, text,
                                  f"{name}.md 缺第 {circled} 问（关键词「{keyword}」）")
                    self.assertTrue(
                        any(ln.startswith(f"## {circled}") for ln in text.splitlines()),
                        f"{name}.md 缺第 {circled} 问的标题行（## {circled} …）")


class ReportStructure(unittest.TestCase):
    """③ANCHORS.md 三清单节名在位；COMPARISON.md 六仓名在位。"""

    def test_anchors_has_three_list_sections(self):
        path = PATHS.get("experiments") / "exp-loop-survey" / "ANCHORS.md"
        self.assertTrue(path.is_file(), f"报告件缺位：{path}")
        headings = [ln for ln in path.read_text(encoding="utf-8").splitlines()
                    if ln.startswith("#")]
        for name in ANCHORS_SECTIONS:
            with self.subTest(section=name):
                self.assertTrue(
                    any(name in h for h in headings),
                    f"ANCHORS.md 缺「{name}」节（标题行里没有）")

    def test_comparison_names_all_six_repos(self):
        path = PATHS.get("experiments") / "exp-loop-survey" / "COMPARISON.md"
        self.assertTrue(path.is_file(), f"报告件缺位：{path}")
        text = path.read_text(encoding="utf-8")
        for name in CARDS:
            with self.subTest(repo=name):
                self.assertIn(name, text, f"COMPARISON.md 未点名仓「{name}」")


# ---------------------------------------------------------------------------
# 考题⑤上半：校验器语义自证（临时夹具，不依赖 vendor）
# ---------------------------------------------------------------------------
class CitationCheckerSelfProof(unittest.TestCase):
    """⑤校验器本身能被证明会红（不依赖 vendor：vendor 缺席时本类仍跑）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="loop-survey-checker-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        pkg = self.tmp / "fake-repo" / "pkg"
        pkg.mkdir(parents=True)
        (pkg / "a.py").write_text(
            "alpha\n"
            "needle here\n"
            "omega\n",
            encoding="utf-8")
        self.good = {"repo": "fake-repo", "path": "pkg/a.py",
                     "line": 2, "span": 1, "keyword": "needle"}
        self.bad_line = dict(self.good, line=99)
        self.bad_kw = dict(self.good, line=2, keyword="missing-word")
        self.bad_file = dict(self.good, path="pkg/nope.py")

    def test_checker_hits_a_true_citation(self):
        hit, why = check_citation(self.tmp, self.good)
        self.assertTrue(hit, f"真引文竟不命中：{why}")

    def test_checker_misses_broken_citations(self):
        for spec in (self.bad_line, self.bad_kw, self.bad_file):
            with self.subTest(spec=spec):
                hit, why = check_citation(self.tmp, spec)
                self.assertFalse(hit, f"错引文竟命中（校验器不会红）：{why}")


# ---------------------------------------------------------------------------
# 考题④⑤下半：五条承重引文真读 vendor 树（树不在场则整类 skip）
# ---------------------------------------------------------------------------
@unittest.skipIf(
    not VENDOR_PRESENT,
    f"vendor 树不在场（{VENDOR}）——外部仓浅克隆只读、不入 git；"
    "非本机无树可查，本类整类跳过（宁跳过不假绿）")
class LoadBearingCitations(unittest.TestCase):
    """④五条承重引文逐条真读 ⑤负例自证（对真树）。"""

    def test_five_citations_hit_vendor(self):
        self.assertEqual(len(LOAD_BEARING_CITATIONS), 5,
                         f"承重引文应为 5 条，实为 {len(LOAD_BEARING_CITATIONS)}")
        for spec in LOAD_BEARING_CITATIONS:
            with self.subTest(repo=spec["repo"], path=spec["path"],
                              line=spec["line"]):
                hit, why = check_citation(VENDOR, spec)
                self.assertTrue(hit, f"承重引文不命中：{why}")

    def test_citations_cover_at_least_four_repos(self):
        repos = {s["repo"] for s in LOAD_BEARING_CITATIONS}
        self.assertGreaterEqual(len(repos), 4,
                                f"承重引文只覆盖 {len(repos)} 仓（须 ≥4）：{sorted(repos)}")

    def test_reports_actually_cite_these_locations(self):
        """引文表与报告不许各说各话：报告卡里必须真写着这处出处。"""
        for spec in LOAD_BEARING_CITATIONS:
            with self.subTest(repo=spec["repo"], locator=spec["locator"]):
                card = SURVEY / spec["card"]
                self.assertTrue(card.is_file(), f"卡件缺位：{card}")
                text = card.read_text(encoding="utf-8")
                self.assertIn(spec["locator"], text,
                              f"{spec['card']} 未写出处「{spec['locator']}」"
                              f"（引文表与报告脱钩）")

    def test_broken_citations_miss(self):
        """负例自证：三条故意错的引文，校验器必返回不命中。"""
        for spec in BROKEN_CITATIONS:
            with self.subTest(spec=spec["repo"] + "/" + spec["path"],
                              line=spec["line"]):
                hit, why = check_citation(VENDOR, spec)
                self.assertFalse(hit,
                                 f"错引文竟命中（校验器不会红）：{why}")


if __name__ == "__main__":
    unittest.main()
