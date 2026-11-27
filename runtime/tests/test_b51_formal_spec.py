"""批51 丁路线试点：TLA+ 有界棋规 ↔ 收口闸代码**机器对表**（spec↔码对表闸）。

形制照仓内对表闸先例（AST／结构断言）：**改 spec 或改码任一侧 → 红**。
棋规件住 `core/formal/closure-gate.tla`（＋两臂 cfg）；码侧住
`runtime/sihruntime/engine.py`（模型轮边界的交卷钩子）与
`runtime/bench/runner.py`（墙钟到点强制交卷 LIV-05 口径）。

闸**自带负例自证**（闸可杀，不自证）：改 spec／改码各造一份坏料，闸必须点名红。

跑法：
  cd runtime && env PYTHONPATH=.. python3 -m pytest tests/test_b51_formal_spec.py -q

⚠️ 如实口径：**spec 未经 TLC 验证**（本批 rig 无 Java Runtime）——本闸只管
「spec 与码对得上」，**不管**「棋规有没有牙」；后者需 Java 环境另跑 TLC。
"""
from __future__ import annotations

import ast
import re
import sys
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
for _p in (str(RUNTIME), str(RUNTIME.parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

#: 棋规件（法源根的 formal 面）。
SPEC = REPO / "core" / "formal" / "closure-gate.tla"
CFG_TEETH = REPO / "core" / "formal" / "closure-gate-prefix.cfg"
CFG_SAFE = REPO / "core" / "formal" / "closure-gate-postfix.cfg"
#: 码侧（执行根）。
ENGINE = RUNTIME / "sihruntime" / "engine.py"
RUNNER = RUNTIME / "bench" / "runner.py"

#: 棋规侧必须出现的结构件（少了＝spec 改了形状）。
SPEC_TOKENS = ("VARIABLES", "Init", "Next", "Spec", "TypeOK", "Safety",
               "RuleMatchesTerminal", "ForcedSubmitCarriesSubmit",
               "CheckAtRoundBoundary", "ModelRound", "CheckAtStep",
               "EndStep", "StallGate", "NonconvGate")


# ---------------------------------------------------------------------------
# 机械抽法（只认形状，不猜语义）
# ---------------------------------------------------------------------------
def _class(tree: ast.AST, name: str) -> ast.ClassDef | None:
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == name:
            return node
    return None


def _method(cls: ast.ClassDef | None, name: str) -> ast.FunctionDef | None:
    if cls is None:
        return None
    for node in cls.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name == name:
            return node
    return None


def _func(tree: ast.AST, name: str) -> ast.FunctionDef | None:
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name == name:
            return node
    return None


def _calls(node: ast.AST | None, attr: str) -> bool:
    """该函数体里**有没有**调 `attr`（`self.attr()` 形态）。"""
    if node is None:
        return False
    for item in ast.walk(node):
        if isinstance(item, ast.Call):
            func = item.func
            name = getattr(func, "attr", "") or getattr(func, "id", "")
            if name == attr:
                return True
    return False


def _refs(node: ast.AST | None, name: str) -> bool:
    """该函数体里**有没有**引用 `name`（形如 `round_guard=_wall_submit_request`）。"""
    if node is None:
        return False
    for item in ast.walk(node):
        if isinstance(item, ast.Name) and item.id == name \
                and isinstance(item.ctx, ast.Load):
            return True
    return False


def _appends_type(node: ast.AST | None, type_name: str) -> bool:
    """该函数体里有没有 `ledger.append(<type_name>, …)`。"""
    if node is None:
        return False
    for item in ast.walk(node):
        if not isinstance(item, ast.Call):
            continue
        func = item.func
        if getattr(func, "attr", "") != "append":
            continue
        if item.args and isinstance(item.args[0], ast.Constant) \
                and item.args[0].value == type_name:
            return True
    return False


def _const_value(tree: ast.AST, name: str) -> str | None:
    """模块级常量赋的**字符串**值（读不出＝None——不猜）。"""
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id == name:
                if isinstance(node.value, ast.Constant) \
                        and isinstance(node.value.value, str):
                    return node.value.value
    return None


def _cfg_const(text: str, name: str) -> str | None:
    """cfg 里 `NAME = VALUE` 的字符串值（读不出＝None）。"""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("\\*") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        if key.strip() != name:
            continue
        value = value.strip()
        if value.startswith('"') and value.endswith('"'):
            return value[1:-1]
        return value
    return None


# ---------------------------------------------------------------------------
# 对表闸本体
# ---------------------------------------------------------------------------
def check_spec_vs_code(spec_text: str, cfg_texts: dict[str, str],
                       engine_text: str, runner_text: str) -> list[str]:
    """spec↔码对表（返回红单清单；空表＝绿）。**只验不改。**"""
    reds: list[str] = []

    # ---- 码侧：引擎（模型轮边界的交卷钩子）----
    try:
        etree = ast.parse(engine_text)
    except SyntaxError as exc:
        return [f"引擎件解析不了（fail-closed）：{exc}"]
    eng = _class(etree, "Engine")
    init = _method(eng, "__init__")
    if init is None:
        reds.append("引擎侧没有 Engine.__init__（码面形状变了）")
    else:
        params = [a.arg for a in init.args.args] + [a.arg for a in init.args.kwonlyargs]
        if "round_guard" not in params:
            reds.append("引擎侧 Engine.__init__ 没有 round_guard 钩子参数"
                         "（模型轮边界无处问「要不要交卷」）")
    run_agent = _method(eng, "_run_agent")
    if run_agent is None:
        reds.append("引擎侧没有 Engine._run_agent（模型轮循环没了）")
    elif not _calls(run_agent, "_round_guard_request"):
        reds.append("引擎侧 _run_agent 里**没有**问交卷钩子"
                     "（墙钟检查又只住宏步边界＝饿死复发）")
    abort = _method(eng, "_abort_submitted")
    if abort is None:
        reds.append("引擎侧没有 Engine._abort_submitted（交卷请求无处落终局）")
    elif not _appends_type(abort, "task.failed"):
        reds.append("引擎侧 _abort_submitted 没有落 task.failed（终局语义变了）")

    # ---- 码侧：跑批层（墙钟到点强制交卷口径）----
    try:
        rtree = ast.parse(runner_text)
    except SyntaxError as exc:
        return reds + [f"跑批件解析不了（fail-closed）：{exc}"]
    rule_force = _const_value(rtree, "WALL_FORCE_RULE")
    if rule_force != "LIV-05":
        reds.append(f"跑批侧 WALL_FORCE_RULE 不再是 LIV-05（现值 {rule_force!r}）")
    if _const_value(rtree, "GREEN_STALL_RULE") != "LIV-04":
        reds.append("跑批侧 GREEN_STALL_RULE 不再是 LIV-04")
    if _func(rtree, "session_forced_submit") is None:
        reds.append("跑批侧没有 session_forced_submit（宏步骤内部那枚落账读不回来）")
    inner = _func(rtree, "_run_real_inner")
    if inner is None:
        reds.append("跑批侧没有 _run_real_inner")
    elif not (_calls(inner, "_wall_submit_request")
              or _refs(inner, "_wall_submit_request")):
        reds.append("跑批侧 _run_real_inner 没有装墙钟交卷钩子"
                     "（宏步骤内部没人问墙钟）")

    # ---- 棋规侧（结构断言）----
    for token in SPEC_TOKENS:
        if token not in spec_text:
            reds.append(f"棋规件缺结构件 {token}（spec 形状变了）")
    flat = spec_text.replace(" ", "")
    m = re.search(r"Safety==(\[\]\([^)]*\))", flat)
    if not m:
        reds.append("棋规件没有 Safety 性质（核心性质没了）")
    else:
        body = m.group(1)
        if "clock>=Deadline" not in body or 'terminal#"none"' not in body:
            reds.append("Safety 性质的内容不是「墙钟到点 ⇒ 必有终态」"
                        "（核心性质被改弱——饿死反例就摆不出来了）")

    # ---- 跨侧：rule 码两侧同名同值 ----
    for cfg_name, cfg_text in cfg_texts.items():
        spec_force = _cfg_const(cfg_text, "ForcedSubmitRule")
        if spec_force != rule_force:
            reds.append(f"{cfg_name} 的 ForcedSubmitRule={spec_force!r} 与码侧 "
                         f"WALL_FORCE_RULE={rule_force!r} 对不上")
        spec_stall = _cfg_const(cfg_text, "StallRule")
        if spec_stall != "LIV-04":
            reds.append(f"{cfg_name} 的 StallRule={spec_stall!r} 不是 LIV-04")
        spec_nonconv = _cfg_const(cfg_text, "NonconvRule")
        if spec_nonconv != "LIV-02":
            reds.append(f"{cfg_name} 的 NonconvRule={spec_nonconv!r} 不是 LIV-02")

    # ---- 跨侧：两臂必须是「差一个常量」----
    teeth = _cfg_const(cfg_texts.get("teeth", ""), "CheckAtRoundBoundary")
    safe = _cfg_const(cfg_texts.get("safe", ""), "CheckAtRoundBoundary")
    if teeth != "FALSE":
        reds.append(f"有牙臂常量不是 FALSE（现值 {teeth!r}）——摆不出饿死反例")
    if safe != "TRUE":
        reds.append(f"保险臂常量不是 TRUE（现值 {safe!r}）——不是修复后行为")
    return reds


def _real_inputs() -> tuple[str, dict[str, str], str, str]:
    return (SPEC.read_text(encoding="utf-8"),
            {"teeth": CFG_TEETH.read_text(encoding="utf-8"),
             "safe": CFG_SAFE.read_text(encoding="utf-8")},
            ENGINE.read_text(encoding="utf-8"),
            RUNNER.read_text(encoding="utf-8"))


class TestSpecCodeTable(unittest.TestCase):
    """spec↔码对表闸。"""

    def test_spec_code_in_sync(self):
        """绿：spec 与码对得上（任一侧改了即红）。"""
        reds = check_spec_vs_code(*_real_inputs())
        self.assertEqual(reds, [], "；".join(reds))

    def test_artifacts_exist(self):
        """棋规三件在盘（缺件即红——fail-closed）。"""
        for path in (SPEC, CFG_TEETH, CFG_SAFE):
            self.assertTrue(path.is_file(), path)

    # ---- 负例自证（闸可杀，不自证）----
    def test_red_when_spec_changes(self):
        """改 spec → 红：把 Safety 性质改掉。"""
        spec, cfgs, engine, runner = _real_inputs()
        broken = re.sub(r"Safety == .*", "Safety == [] (TRUE)", spec)
        self.assertNotEqual(broken, spec, "负例夹具没改到东西")
        reds = check_spec_vs_code(broken, cfgs, engine, runner)
        self.assertTrue(reds, "改 spec 竟然没红（闸没牙）")

    def test_red_when_spec_drops_a_struct(self):
        """改 spec → 红：把模型轮边界那处检查删掉。"""
        spec, cfgs, engine, runner = _real_inputs()
        broken = spec.replace("CheckAtRoundBoundary", "CheckAtMacroStepOnly")
        self.assertNotEqual(broken, spec, "负例夹具没改到东西")
        reds = check_spec_vs_code(broken, cfgs, engine, runner)
        self.assertTrue(reds, "改 spec 竟然没红（闸没牙）")

    def test_red_when_code_drops_round_guard_call(self):
        """改码 → 红：模型轮边界不再问交卷钩子（饿死复发）。"""
        spec, cfgs, engine, runner = _real_inputs()
        broken = engine.replace("submit_request = self._round_guard_request()",
                                "submit_request = None")
        self.assertNotEqual(broken, engine, "负例夹具没改到东西")
        reds = check_spec_vs_code(spec, cfgs, broken, runner)
        self.assertTrue(reds, "改码竟然没红（闸没牙）")

    def test_red_when_code_changes_rule_code(self):
        """改码 → 红：rule 码与棋规对不上（跨侧锚断）。"""
        spec, cfgs, engine, runner = _real_inputs()
        broken = runner.replace('WALL_FORCE_RULE = "LIV-05"',
                                'WALL_FORCE_RULE = "LIV-09"')
        self.assertNotEqual(broken, runner, "负例夹具没改到东西")
        reds = check_spec_vs_code(spec, cfgs, engine, broken)
        self.assertTrue(reds, "改码竟然没红（闸没牙）")

    def test_red_when_code_drops_session_reader(self):
        """改码 → 红：宏步骤内部那枚落账读不回来（交卷口径断了）。"""
        spec, cfgs, engine, runner = _real_inputs()
        broken = runner.replace("def session_forced_submit(", "def _gone_reader(")
        self.assertNotEqual(broken, runner, "负例夹具没改到东西")
        reds = check_spec_vs_code(spec, cfgs, engine, broken)
        self.assertTrue(reds, "改码竟然没红（闸没牙）")


class TestHonestScope(unittest.TestCase):
    """如实口径：spec **未经 TLC 验证**（本批 rig 无 Java）——不许冒充已验证。"""

    def test_readme_states_tlc_not_run(self):
        """棋规目录的 README 必须写明「未经 TLC 验证」与缺 Java 的实情。"""
        readme = (REPO / "core" / "formal" / "README.md").read_text(encoding="utf-8")
        self.assertIn("未经 TLC 验证", readme)
        self.assertIn("Java", readme)

    def test_no_tlc_result_claimed(self):
        """目录里**不得**有冒充 TLC 产出的反例轨迹件（没跑过就没有）。"""
        for path in (REPO / "core" / "formal").iterdir():
            self.assertNotRegex(path.name, r"(counterexample|trace|tlc-out|result)",
                                "目录里出现了疑似 TLC 产出件——本批没跑 TLC")

    def test_java_presence_matches_claims(self):
        """环境与口径**对得上**：没 Java ＝ 必须如实声称「未经 TLC 验证」。

        有 Java 的话就不许再声称没验过——（本批无 Java，故此处走前一支）。
        """
        import shutil
        import subprocess
        java = shutil.which("java")
        available = False
        if java is not None:
            proc = subprocess.run([java, "-version"], capture_output=True, text=True)
            available = proc.returncode == 0
        readme = (REPO / "core" / "formal" / "README.md").read_text(encoding="utf-8")
        if available:
            self.assertNotIn("未经 TLC 验证", readme,
                             "本机已有 Java——两臂该跑了，不许继续声称未验")
        else:
            self.assertIn("未经 TLC 验证", readme,
                          "本机无 Java Runtime——必须如实声称 spec 未经 TLC 验证")


if __name__ == "__main__":
    unittest.main()
