"""题库跑批器 CLI（sih bench）——题库总览／备靶场／金标自验／语义闸／干跑／成绩账／日报。

用法：
    sih bench list                      题库总览：题数／出处／类别／环境态
    sih bench prepare <id> [--force]    按环境形备靶场（local-venv 真 clone 装；remote-docker 只读验镜像）
    sih bench selfcheck [--id <id>…]    判卷器金标自验（金标→过、无补丁→fail、错补丁→fail）
    sih bench gate <id>                 语义闸：单题过闸（结构完备 fail-closed＋本地模型语义读数）
    sih bench run <id>                  干跑档（不调模型）：管线接到「模型缺席如实回退」即算通
    sih bench run <id> --provider X     真模型档：前置过闸（hold＝拒跑），过＝真跑（推进到底＋独立判卷＋成绩落账）
    sih bench scorecard [--replay]      成绩账（append-only；重放算分）
    sih bench scorecard --timeline [--root <账目录>]
                                        版本化时间线投影（只读）：正式层每题最后终局
                                        ＋engine_version×日期聚合（2026-12 裁定批）
    sih bench report [--root <账目录>]  日报投影：两本账并排计数（当天真正跑了什么）

末行输出单行 JSON（tool/status/detail/forms_pending）。退出码：0＝ok；1＝红；2＝用法错。
"""
from __future__ import annotations

import argparse
import json
import sys

# 树锚前言（R143.1）：自本件位置上行找引导件 py/boot.py（唯一名锚），把总台的搜索路径喂上；找不到即停。
import sys as _sys
from pathlib import Path as _Path

for _cand in _Path(__file__).resolve().parents:
    if (_cand / "py" / "boot.py").is_file():
        if str(_cand / "py") not in _sys.path:
            _sys.path.insert(0, str(_cand / "py"))
        break
else:
    raise SystemExit("boot_not_found：上行找不到 py/boot.py")

import boot  # 唯一引导件（R143.1 树锚形＋登记形）：根与逻辑路径的唯一通道。  # noqa: E402
from pathlib import Path

import boot  # 唯一引导件（R143.1 树锚形＋登记形）：根与逻辑路径的唯一通道。  # noqa: E402
_PATHS = boot.paths()
RUNTIME = _PATHS.get("engine_runtime")
if str(RUNTIME) not in sys.path:
    sys.path.insert(0, str(RUNTIME))

from bench import bank as bankmod      # noqa: E402
from bench import runner as runnermod  # noqa: E402
from bench import supplychain as supplychainmod  # noqa: E402  P0-6 判卷供应链身份

TOOL = "bench"


def _emit(out, status: str, detail: dict) -> None:
    out(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                    "forms_pending": []}, ensure_ascii=False))


def build_parser() -> argparse.ArgumentParser:
    """构造解析器（子命令面：list／prepare／selfcheck／run／scorecard）。"""
    parser = argparse.ArgumentParser(prog="sih bench", description=__doc__)
    parser.add_argument("--bank", default=str(bankmod.DEFAULT_BANK),
                        help="题库册路径（缺省 runtime/bench/bank.toml）")
    sub = parser.add_subparsers(dest="op", required=True)

    sub.add_parser("list", help="题库总览：题数／出处／类别／环境态")

    sp = sub.add_parser("prepare", help="按环境形备靶场")
    sp.add_argument("id", help="题号")
    sp.add_argument("--force", action="store_true", help="重建（先删旧靶场）")

    ss = sub.add_parser("selfcheck", help="判卷器金标自验（双向）")
    ss.add_argument("--id", action="append", default=[], help="只自验这几题（可重复）")

    sg = sub.add_parser("gate", help="语义闸：单题过闸（结构完备＋本地模型语义读数；判据住 core/law/semantic-gate.toml）")
    sg.add_argument("id", help="题号")

    sr = sub.add_parser("run", help="跑批：不给 provider 走干跑档（零模型）；给了 provider 走真模型档（前置过闸）")
    sr.add_argument("id", help="题号")
    sr.add_argument("--provider", default="",
                    help="供应商名（缺省＝缺席，如实回退＝干跑档；给了＝真模型档）")
    sr.add_argument("--max-tokens", type=int, default=None,
                    help="真模型档的 token 账（缺省取册子 [run].max_tokens＝0＝不限制；"
                         "给正数＝越线即中止。0 是显式值：显式给 0 ＝不限）")
    sr.add_argument("--max-rounds", type=int, default=None,
                    help="真模型档的轮数护栏（缺省取册子 [run].max_rounds；0＝该档不设"
                         "——批㉚ 2026-11-25 用户裁定撤除轮数上限）")
    sr.add_argument("--wall-budget", type=int, default=None,
                    help="每题墙钟预算（秒）：缺省取册子 [run].wall_budget_s（0＝**不设**"
                         "——缺省无值＝走旧路径）；给正数＝到点**强制交卷**（收当前补丁、"
                         "走判卷、出 judged 终态），**不是 abort**（批㊻ 第②件）")
    sr.add_argument("--outer-wall-budget", type=int, default=None,
                    help="**外层**墙钟预算（秒）：外层 `timeout` 的秒数（例 8100）——"
                         "缺省取册子 [run].outer_wall_budget_s（0＝**不设**＝跑批层"
                         "不知道外层剩余，旧路径逐字节不变）；给了＝每次开新局前把"
                         "**外层剩余**（预算−已耗）与声明 wall_budget **取小**作为该局"
                         "实际生效墙钟（批83：外层 timeout 不知道局数 ⇒ 残局被掐成空账）")
    sr.add_argument("--judge-retry", type=int, default=None,
                    help="迭代档：判卷 fail 的额外打回次数（缺省取册子 [run].judge_retry_max，"
                         "0＝关＝单发逐字节不变；>0＝fail 后上局补丁累积进靶场、失败节点清单"
                         "注入下局任务文重跑）")
    sr.add_argument("--freeze-split", action="store_true", default=None,
                    help="冻笔自动拆批：首局空补丁即按验收节点机械拆微任务流水"
                         "（缺省取册子 [run].freeze_split，false＝关）")
    sr.add_argument("--unit-nodes", type=int, default=None,
                    help="拆批档：每个微任务组的节点上限（缺省取册子 [run].freeze_split_unit_nodes）")
    sr.add_argument("--max-units", type=int, default=None,
                    help="拆批档：微任务组数上限（缺省取册子 [run].freeze_split_max_units）")
    sr.add_argument("--intent-seat", default=None,
                    help="意图循环：拆解席指针（provider 名；缺省取册子 [run].intent_loop_seat，"
                         "空＝缺席——语义门走缺席卡，机械判卷说了算）")
    sr.add_argument("--gate-rounds", type=int, default=None,
                    help="意图循环：每叶语义打回上限（缺省取册子 [run].intent_loop_gate_rounds）")
    sr.add_argument("--plan", default=None,
                    help="批84 选路：显式单次运行声明（计划名，须在 agents/plan.toml 在册）。"
                         "缺省＝不声明——走题目声明／类别声明／任务类别缺省（缺省零变化）；"
                         "声明了但计划不在册＝拒跑，不回退缺省计划")

    sc = sub.add_parser("scorecard", help="成绩账：重放算分；--timeline 出版本化时间线投影")
    sc.add_argument("--replay", action="store_true", help="重放算分（默认同）")
    sc.add_argument("--timeline", action="store_true",
                    help="版本化时间线成绩数据集投影（只读）：正式层每题最后终局"
                         "＋engine_version×日期聚合（题数／官方过红／覆盖／tokens"
                         "／耗时／原始尝试数／血缘）；不改成绩账")
    sc.add_argument("--root", default="",
                    help="账目录（--timeline 用；缺省仓根相对 generated/bench/）")

    sr2 = sub.add_parser("report", help="日报投影：两本账并排计数（当天真正跑了什么）")
    sr2.add_argument("--root", default="",
                     help="账目录（缺省仓根相对 generated/bench/）")
    return parser


def _cmd_list(args, out) -> int:
    bank = bankmod.load_bank(Path(args.bank))
    view = runnermod.overview(bank)
    out(f"题库总览（{bank.path.name}）")
    out(f"  题数：{view['total']}（在册开关开着的 {view['enabled']}）")
    out(f"  考场：{view['by_venue']}")
    out(f"  类别：{view['by_category']}")
    out(f"  环境形：{view['by_env']}")
    out(f"  出处族：{view['by_origin']}")
    out("  题目清单：")
    for row in view["questions"]:
        out(f"    {row['id']:<44} {row['venue']:<14} {row['category']:<13}"
            f" {row['gate']:<11} {row['env']:<13} {row['origin']}")
    _emit(out, "ok", view)
    return 0


def _cmd_prepare(args, out) -> int:
    bank = bankmod.load_bank(Path(args.bank))
    try:
        result = runnermod.prepare(bank, args.id, force=bool(args.force))
    except bankmod.BankError as exc:
        out(f"出错：{exc}")
        _emit(out, "reject", {"error": str(exc)})
        return 2
    for step in result.get("steps") or []:
        out(f"  步骤 {step.get('step')}：{step.get('status') or step.get('returncode')}"
            + (f"｜{step.get('why')}" if step.get("why") else ""))
        if step.get("error"):
            out(f"    {step['error']}")
    out(f"prepare {args.id}：{result.get('status')}"
        + (f"（靶场 {result.get('range')}）" if result.get("range") else ""))
    if result.get("status") != "ok":
        out(f"  原因：{result.get('error')}")
    _emit(out, result.get("status", "error"), result)
    return 0 if result.get("status") == "ok" else 1


def _cmd_selfcheck(args, out) -> int:
    bank = bankmod.load_bank(Path(args.bank))
    ids = list(args.id or [])
    result = runnermod.selfcheck(bank, ids=ids or None)
    for row in result["rows"]:
        out(f"  {row['id']:<44} {row['verdict']:<10}"
            + (f"｜金标过={row.get('gold_pass')} 无补丁红={row.get('nopatch_fail')}"
               f" 错补丁红={row.get('wrongpatch_fail')}"
               if row["verdict"] in ("pass", "fail") else
               f"｜{row.get('reason') or row.get('error') or ''}"))
    out(f"selfcheck：{result['passed']}/{result['total']} 双向全绿"
        f"（红 {result['failed']}／跳过 {result['skipped']}）")
    # P0-6：自验读数落金标端到端账（只追加；成绩行 gold_e2e 列的读数源——
    # 复用本 selfcheck，不另造第二套判卷）。落账失败不吞（fail-closed）。
    gold_path = supplychainmod.append_gold_results(result)
    out(f"  自验账：{gold_path}")
    _emit(out, "ok" if result["failed"] == 0 else "reject", result)
    return 0 if result["failed"] == 0 else 1


def _cmd_gate(args, out) -> int:
    """语义闸：单题过闸——结构完备 fail-closed 判定＋本地模型语义读数（observe 只读数）。

    人面逐项报：结构四项（名从法源件现读）／两项读数（或缺席原因）／动作；
    过＝直通盖章（LLM 拆解席暂退），缺件＝hold 点名候人。末行 JSON（tool=bench）。
    """
    from bench import semantic_gate as semgate
    bank = bankmod.load_bank(Path(args.bank))
    try:
        row = semgate.gate_one(bank, args.id)
    except semgate.GatePolicyError as exc:
        out(f"闸拒载（fail-closed）：{exc}")
        _emit(out, "reject", {"error": str(exc), "id": args.id})
        return 2
    except bankmod.BankError as exc:
        out(f"出错：{exc}")
        _emit(out, "reject", {"error": str(exc)})
        return 2
    structure = row["structure"]
    total = len(structure["items"])
    if structure["missing"]:
        out(f"gate {row['id']}：结构 {structure['verdict']}"
            f"（{total} 项里缺 {len(structure['missing'])} 项："
            f"{'、'.join(structure['missing'])}）")
    else:
        out(f"gate {row['id']}：结构 {structure['verdict']}（{total} 项全在）")
    for name, verdict in structure["items"].items():
        out(f"  结构[{name}]：{verdict}")
    for name, face in row["semantic"].items():
        if face.get("status") == "ok":
            body = {k: v for k, v in face.items() if k != "status"}
            out(f"  读数[{name}]：{json.dumps(body, ensure_ascii=False)}")
        else:
            out(f"  读数[{name}]：缺席（{face.get('reason')}）——不冒充")
    standdown = "（LLM 拆解席暂退——直通盖章）" if row.get("llm_standdown") \
        else "（结构缺件候人——fail-closed）"
    out(f"  动作：{row['action']}{standdown}")
    _emit(out, "ok" if row.get("llm_standdown") else "reject", row)
    return 0 if row.get("llm_standdown") else 1


def _cmd_run(args, out) -> int:
    bank = bankmod.load_bank(Path(args.bank))
    if str(args.provider or "").strip():
        return _cmd_run_real(bank, args, out)
    try:
        result = runnermod.run_dry(bank, args.id, provider=str(args.provider or ""),
                                  plan=getattr(args, "plan", None))
    except bankmod.BankError as exc:
        out(f"出错：{exc}")
        _emit(out, "reject", {"error": str(exc)})
        return 2
    out(f"run {args.id}（干跑档·零模型）：{result.get('status')}")
    out(f"  任务类别：{result.get('task_class')}｜判据：{result.get('gate')}")
    out(f"  节点选择器：{result.get('selector') or '—'}")
    out(f"  模型调用：{result.get('model_calls')}｜tokens：{result.get('tokens')}")
    out(f"  缺席/回退：{result.get('reason') or '—'}")
    _emit(out, "ok" if result.get("status") in ("model_absent", "completed") else "reject",
          result)
    return 0


def _remains_hook(provider: str, phase: str) -> None:
    """M Plan 余额查询接线（批75）：开跑前／收卷后各查一次，落 bench 根 remains.ndjson。

    只在 provider 是 minimax 时查；接入件没有 remains_url 行＝不查。两种情形都
    **现状逐字节不变**（不落行、不改输出）。查余额是 best-effort：网络失败／回包
    形态不合＝一行不落（读数面返回 None），跑批不受阻。
    """
    try:
        for _d in boot.import_surface_dirs():
            if _d not in sys.path:
                sys.path.insert(0, _d)
        import plan_remains
        if str(provider) != plan_remains.PROVIDER:
            return                                  # 非 minimax provider＝零行为变化
        reading = plan_remains.query_remains(provider=str(provider))
        if reading is None:
            return                                  # 没查到＝一行不落（不造数）
        plan_remains.append_remains(runnermod.bench_root(), phase, reading)
    except Exception:  # noqa: BLE001 — 余额面坏了不炸跑批（best-effort）
        return


def _cmd_run_real(bank, args, out) -> int:
    """真模型档：给 provider 就真跑——推进到底、独立判卷、成绩落账。

    迭代档（打回循环批 2026-11-17）：--judge-retry >0（或册子 judge_retry_max>0）
    时走 run_real_iterative——judge fail 后上局补丁累积进靶场仓、失败节点清单注入
    下局任务文重跑；0＝单发（run_real 逐字节等价）。
    冻笔拆批档（exp-freeze-split）：--freeze-split（或册子 freeze_split=true）时走
    run_real_freeze_split——首局空补丁即按验收节点机械拆微任务流水；关时与迭代档
    逐字节等价。"""
    retry = int(getattr(args, "judge_retry", 0) or 0)
    if retry == 0:
        # 缺省取册子 [run].judge_retry_max（CLI 未显式给时）
        try:
            retry = int((getattr(bank, "run", {}) or {}).get("judge_retry_max", 0) or 0)
        except Exception:
            retry = 0
    # 冻笔自动拆批三值：CLI 显式给优先、缺省取册子 [run] 对应键（读数包 try/except 兜缺省，照 retry 同款）
    split = getattr(args, "freeze_split", None)
    if split is None:
        try:
            split = bool((getattr(bank, "run", {}) or {}).get("freeze_split", False))
        except Exception:
            split = False
    unit_nodes = getattr(args, "unit_nodes", None)
    if unit_nodes is None:
        try:
            unit_nodes = int((getattr(bank, "run", {}) or {}).get("freeze_split_unit_nodes", 3) or 3)
        except Exception:
            unit_nodes = 3
    max_units = getattr(args, "max_units", None)
    if max_units is None:
        try:
            max_units = int((getattr(bank, "run", {}) or {}).get("freeze_split_max_units", 6) or 6)
        except Exception:
            max_units = 6
    # 批75：开跑前查一次余额（开跑前 pre-query）——provider 非 minimax＝不查。
    _remains_hook(str(args.provider), "pre")
    try:
        if split:
            result = runnermod.run_real_freeze_split(bank, args.id, provider=str(args.provider),
                              max_tokens=args.max_tokens, max_rounds=args.max_rounds,
                              judge_retry_max=retry, split=True,
                              unit_max_nodes=unit_nodes, max_units=max_units,
                              gate_rounds=(args.gate_rounds if args.gate_rounds is not None
                                           else int((getattr(bank, "run", {}) or {}).get(
                                               "intent_loop_gate_rounds", 1) or 1)),
                              intent_seat_name=(args.intent_seat if args.intent_seat is not None
                                                else str((getattr(bank, "run", {}) or {}).get(
                                                    "intent_loop_seat", "") or "")),
                              plan=getattr(args, "plan", None))
        else:
            result = runnermod.run_real_iterative(bank, args.id, provider=str(args.provider),
                           max_tokens=args.max_tokens, max_rounds=args.max_rounds,
                           judge_retry_max=retry,
                           wall_budget_s=getattr(args, "wall_budget", None),
                           outer_wall_budget_s=getattr(args, "outer_wall_budget", None),
                           plan=getattr(args, "plan", None))
    except bankmod.BankError as exc:
        out(f"出错：{exc}")
        _emit(out, "reject", {"error": str(exc)})
        return 2
    # 批75：收卷后查一次余额（post-query）——与开跑前那行同账（remains.ndjson）。
    _remains_hook(str(args.provider), "post")
    mode = "真模型档·冻笔拆批档" if split else "真模型档"
    out(f"run {result.get('id')}（{mode}·provider={result.get('provider')}）："
        f"{result.get('status')}")
    if result.get("status") == "gate_hold":
        out(f"  闸：{result.get('gate_action')}（缺件："
            f"{'、'.join(result.get('gate_missing') or [])}）——拒跑，闸行已落闸账")
    out(f"  终态：{result.get('terminal') or '—'}｜轮数：{result.get('rounds')}"
        f"｜token 入/出：{result.get('tokens_in')}/{result.get('tokens_out')}"
        f"｜墙钟：{float(result.get('wall_seconds') or 0):.1f}s")
    out(f"  会话：{result.get('session') or '—'}（{result.get('session_dir') or '—'}）")
    out(f"  补丁：{result.get('diff') or '—（无改动）'}")
    out(f"  判卷：{result.get('verdict') or '—'}｜{result.get('reason') or '—'}")
    # 护栏读数：token 账 0＝不限制（2026-11-25 裁定）——如实写「不限」，不写 0 上限。
    limit_tokens = int(result.get("limit_tokens") or 0)
    token_readout = (f"token {result.get('tokens')}/不限"
                     if not limit_tokens
                     else f"token {result.get('tokens')}/{limit_tokens}")
    # 轮数护栏 0＝该档不设（批㉚，2026-11-25 用户裁定）——回执照实说「不设上限」，
    # 不印成「跑了 N 轮／上限 0」（那看着像越线）。
    _limit_rounds = int(result.get("limit_rounds") or 0)
    _rounds_txt = (f"{result.get('rounds')}（不设上限）" if _limit_rounds == 0
                   else f"{result.get('rounds')}/{_limit_rounds}")
    out(f"  护栏：轮数 {_rounds_txt}"
        f"｜{token_readout}")
    card = result.get("scorecard") or {}
    out(f"  成绩账：{card.get('total', 0)} 条｜过 {card.get('passed', 0)}"
        f"｜红 {card.get('failed', 0)}｜中止 {card.get('aborted', 0)}"
        f"｜拒 {card.get('rejected', 0)}"
        f"｜得分 {_score_text(card.get('score'), card.get('score_status', ''))}")
    status = result.get("status")
    _emit(out, "ok" if status == "completed" else "reject", result)
    return 0 if status == "completed" else 1


def _score_text(score, status: str = "") -> str:
    """得分人面文案（None 安全——冒烟 2026-12-03 实锤：score=None 时
    `%.4f` 直接 TypeError 崩了回放）。None＝未出分：不出有效分数就说未出分，
    不拿 0.0000 冒充读数；JSON 里 score 仍如实 null。"""
    if score is None:
        why = "（覆盖不足——不出有效分数）" if status != "scored" else ""
        return f"未出分{why}"
    return f"{float(score):.4f}"


def _cmd_scorecard_timeline(args, out, bank) -> int:
    """版本化时间线成绩数据集投影（2026-12 裁定批）——**只读**，不改成绩账。

    人读面＝两层：engine_version×日期分组（题数／官方过红／覆盖／tokens／耗时
    ／原始尝试数／血缘）＋正式层逐题官方结果；JSON 末行含同构数据
    （groups／question_results／questions／attempts）。旧行缺新列＝null 如实
    可见（不猜、不回填、不炸）。
    """
    root = Path(args.root) if str(getattr(args, "root", "") or "").strip() else None
    try:
        timeline = runnermod.score_timeline(root, bank)
    except bankmod.BankError as exc:
        out(f"出错：{exc}")
        _emit(out, "reject", {"error": str(exc)})
        return 2
    for line in runnermod.render_timeline(timeline):
        out(line)
    out(f"  账根：{root if root is not None else runnermod.bench_root()}"
        f"｜只读投影——成绩账一字未改")
    _emit(out, "ok", timeline)
    return 0


def _cmd_scorecard(args, out) -> int:
    bank = bankmod.load_bank(Path(args.bank))
    if getattr(args, "timeline", False):
        return _cmd_scorecard_timeline(args, out, bank)
    result = runnermod.replay_score(None, bank)
    out(f"成绩账：{result['total']} 条｜过 {result['passed']}｜红 {result['failed']}"
        f"｜中止 {result.get('aborted', 0)}｜拒 {result.get('rejected', 0)}"
        f"｜得分 {_score_text(result.get('score'), result.get('score_status', ''))}"
        f"｜tokens {result['tokens']}"
        f"（入 {result.get('tokens_in', 0)}／出 {result.get('tokens_out', 0)}）")
    for spec in bankmod.count_axes(bank):
        name = bankmod.AXIS_OUTPUT_KEYS.get(str(spec["axis"]), str(spec["axis"]))
        for key, count in (result.get(name) or {}).items():
            out(f"  {name}[{key}]：{count}")
    for qid, entry in sorted(result["by_question"].items()):
        out(f"  {qid:<44} {entry['passed']}/{entry['total']}")
    # P0-6 供应链身份读数（成绩单可复算环境身份）：对每行复算 digest／bank 哈希
    # ／gold 状态——缺身份或 bank 变化＝invalid（不出有效分，不静默）。
    supply = supplychainmod.supply_readout(bank, bankmod.load_rows(
        bank, runnermod.scorecard_path(None)))
    out(f"  供应链身份：bank_sha256={supply['bank_sha256'][:19]}…"
        f"｜缺 digest {supply['digest_missing']}"
        f"｜缺 bank 哈希 {supply['bank_missing']}"
        f"｜bank 变化 {supply['bank_mismatch']}"
        f"｜gold unknown {supply['gold_unknown']}/{supply['total']}"
        f"｜身份 {'有效' if supply['valid'] else 'INVALID（不出有效分）'}")
    for problem in supply["problems"]:
        out(f"  ⚑ {problem}")
    # bench 引擎修复批（P2.7 返工随件，2026-12-04）：gold_e2e 读数只读展示——
    # 分桶（unknown 单列）＋逐行对表（行内记录 vs 自验账最近一条；双 unknown＝
    # 自验账没跑过，如实并列，不算不一致）。
    gold = result.get("gold_e2e") or {}
    if gold:
        out("  gold_e2e 桶：" + "｜".join(f"{k}={v}"
                                          for k, v in sorted(gold.items())))
    binding = runnermod.gold_e2e_binding(None, bank)
    off = [b for b in binding if not b["bound"]]
    out(f"  gold 对表：{len(binding)} 行｜一致 {len(binding) - len(off)}"
        f"｜不一致 {len(off)}")
    for row in off[:5]:
        out(f"  ⚑ gold 未对齐：{row['question']}"
            f"（行内 {row['recorded']}／自验账 {row['ledger']}）")
    _emit(out, "ok" if supply["valid"] else "reject",
          {**result, "supply": supply})
    return 0 if supply["valid"] else 1


def _cmd_report(args, out) -> int:
    """日报投影：两本账（成绩账＋闸账）并排计数——当天真正跑了什么。

    纯投影：只读两本账，零外部源；闭集现读册子与法源件（投影件零字面量）。
    """
    from bench import report as reportmod
    try:
        result = reportmod.build_report(Path(args.root) if args.root else None)
    except Exception as exc:                          # noqa: BLE001——红要说清
        out(f"出错：{type(exc).__name__}: {exc}")
        _emit(out, "reject", {"error": f"{type(exc).__name__}: {exc}"})
        return 2
    for line in reportmod.render_text(result):
        out(line)
    _emit(out, "ok", result)
    return 0


HANDLERS = {
    "list": _cmd_list,
    "prepare": _cmd_prepare,
    "selfcheck": _cmd_selfcheck,
    "gate": _cmd_gate,
    "run": _cmd_run,
    "scorecard": _cmd_scorecard,
    "report": _cmd_report,
}


def main(argv: list[str] | None = None, out=None) -> int:
    """跑批器入口（out 可注入——测试与脚本都能接住输出）。"""
    writer = out if out is not None else (lambda line: print(line))
    parser = build_parser()
    args = parser.parse_args(argv)
    handler = HANDLERS.get(args.op)
    if handler is None:
        parser.print_help(writer)
        return 2
    try:
        return handler(args, writer)
    except Exception as exc:                          # noqa: BLE001——红要说清
        writer(f"出错：{type(exc).__name__}: {exc}")
        _emit(writer, "error", {"error": f"{type(exc).__name__}: {exc}"})
        return 2


if __name__ == "__main__":
    sys.exit(main())
