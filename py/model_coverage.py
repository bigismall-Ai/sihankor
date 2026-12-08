#!/usr/bin/env python3
"""模型覆盖门（model-coverage）——代码机关的「法源通行证」四态闸。

四态（判据住 model-coverage.toml（core_law 键），代码只求值）：
  绿(fact)     绿＝机关有法条锚（fact_id 锚到执法登记册在册法条）
  绿(ruling)   绿＝机关有裁定锚（ruling 件真实存在于 rulings 目录（core_law 键下）且形制合格）
  黄           provisional＝无数学模型但挂了通行标记（先码后法的合法过渡态，报黄提醒补法）
  红           未登记＝未经允许的代码写入（门禁拦）／幽灵登记

锚类型闭集（[schema].anchors）：modeled 拆二型——
  anchor = "fact"    必填 fact_id（执法登记册在册法条）
  anchor = "ruling"  必填 ruling（裁定件名；文件在＋末行「来源：」收尾＝形制合格）

数模升级清单（[upgrade_queue] 机器维护段）：凡 anchor=ruling 的机关自动进队
（机关名＋ruling 件名＋挂队日期）——RUL 可当锚，但最终要有承载的数学模型，
升级义务由机器持续盯着；fact 补齐换锚后自动出队（出入队均由装载器现算，不手维护）。

扫描面现算不手抄（扫描面本身闭集，声明在法源件 [scan] 段，新增机关源须先扩本门配置）：
  ①cli-registry 全部注册工具 ②core_law 政策件的判据段名 ③登记册已声明的引擎机关。

用法：
    python3 model_coverage.py              # 门面：扫描现算＋四态判定
    python3 model_coverage.py --inventory  # 存量盘点读数（JSON）
    python3 model_coverage.py --calibrate  # 校准器：现算并重写升级清单（幂等）
    python3 model_coverage.py --selftest   # 负例自证（内存坏料，不落盘）
退出码：0＝绿或黄（黄＝过但报）；1＝红／拒载；2＝用法错。
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
#: 仓根锚＝向路径源要（注册表自带的仓根锚；模块级 ROOT 变量不参与路径拼装）。
REPO_ANCHOR = PATHS.root
LAW_PATH = PATHS.join("core_law", "model-coverage.toml")
REGISTRY_PATH = PATHS.join("core_law", "enforcement-registry.toml")
RULINGS_DIR = PATHS.join("core_law", "rulings")

QUEUE_BEGIN = "# ===== 数模升级清单（机器维护段）· 起 ====="
QUEUE_END = "# ===== 数模升级清单（机器维护段）· 止 ====="
RULING_NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
PENDING_SUFFIX = "（待签）"


def _read_toml(path: Path) -> tuple[dict | None, list[str]]:
    try:
        import tomllib
    except ImportError:  # pragma: no cover — 仓定 Python ≥3.11
        return None, ["tomllib 不可用（须 Python ≥3.11）"]
    try:
        return tomllib.loads(path.read_text(encoding="utf-8")), []
    except (OSError, ValueError) as exc:
        return None, [f"法源件读不了：{path}：{exc}"]


def load_facts(path: Path | None = None) -> tuple[dict[str, str], list[str]]:
    """执法登记册在册法条 → {fact_id: status}（锚只认在册，不造锚）。"""
    path = path or REGISTRY_PATH
    doc, problems = _read_toml(path)
    if doc is None:
        return {}, problems
    facts: dict[str, str] = {}
    for entry in doc.get("entry", []):
        fid = entry.get("fact_id")
        if not fid:
            problems.append(f"登记册有一行无 fact_id：{entry!r}")
            continue
        facts[fid] = entry.get("status", "")
    if not facts:
        problems.append("登记册在册法条为空（锚无处可挂）")
    return facts, problems


def load_rulings(rulings_dir: Path | None = None) -> tuple[dict[str, dict], list[str]]:
    """裁定件目录 → {slug: {status, form_ok}}（锚只认真件，不造裁定）。

    形制合格（form_ok）＝末行「来源：」收尾（裁定件形制法）；签发状态另记：
    已签发＝首行不带「（待签）」后缀；待签＝草案（形制合格但人签未落）。
    """
    rulings_dir = rulings_dir or RULINGS_DIR
    out: dict[str, dict] = {}
    problems: list[str] = []
    if not rulings_dir.is_dir():
        return {}, [f"裁定件目录不在场：{rulings_dir}"]
    for path in sorted(rulings_dir.glob("*.md")):
        slug = path.stem
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            problems.append(f"裁定件读不了：{path.name}：{exc}")
            continue
        tail = [ln for ln in lines if ln.strip()]
        form_ok = bool(tail) and tail[-1].startswith("来源：")
        head = lines[0] if lines else ""
        title = head[2:].strip() if head.startswith("# ") else ""
        status = "待签" if title.endswith(PENDING_SUFFIX) else "已签发"
        out[slug] = {"status": status, "form_ok": form_ok}
    if not out:
        problems.append("裁定件目录为空（裁定锚无处可挂）")
    return out, problems


def load_law(path: Path | None = None, facts: dict[str, str] | None = None,
             rulings: dict[str, dict] | None = None) -> tuple[dict, list[str]]:
    """装载法源件（失败关闭）：闭集越值／缺锚／缺理由／伪裁定一律拒载并点名。

    facts 为执法登记册在册法条映射；rulings 为裁定件目录读数。给出时
    modeled 单元的锚必须在册——fact 锚查在册法条，ruling 锚查真件＋形制合格。
    """
    path = path or LAW_PATH
    doc, problems = _read_toml(path)
    if doc is None:
        return {}, problems

    schema = doc.get("schema")
    if not isinstance(schema, dict):
        return doc, problems + ["法源件缺 [schema] 段（闭集声明不在册）"]
    coverages = schema.get("coverages")
    kinds = schema.get("kinds")
    anchors = schema.get("anchors")
    if not isinstance(coverages, list) or not coverages:
        problems.append("[schema].coverages 须是非空数组")
        coverages = []
    if not isinstance(kinds, list) or not kinds:
        problems.append("[schema].kinds 须是非空数组")
        kinds = []
    if not isinstance(anchors, list) or not anchors:
        problems.append("[schema].anchors 须是非空数组（锚类型闭集不在册）")
        anchors = []
    if not isinstance(doc.get("scan"), dict):
        problems.append("法源件缺 [scan] 段（扫描面闭集不在册）")

    units = doc.get("unit")
    if not isinstance(units, list):
        problems.append("法源件缺 [[unit]] 数组（机关登记册为空）")
        return doc, problems

    seen: set[tuple[str, str]] = set()
    for unit in units:
        name = unit.get("name")
        kind = unit.get("kind")
        coverage = unit.get("coverage")
        label = f"机关〈{name}〉" if name else "机关〈无名〉"
        if not name or not kind:
            problems.append(f"{label}：缺 name/kind")
            continue
        key = (str(kind), str(name))
        if key in seen:
            problems.append(f"{label}：重复登记（同名同型两行）")
            continue
        seen.add(key)
        if kind not in kinds:
            problems.append(f"{label}：kind={kind!r} 越闭集 {kinds}")
        if coverage not in coverages:
            problems.append(f"{label}：coverage={coverage!r} 越闭集 {coverages}"
                            "（第三态不在闭集——未登记即红由缺席表达，不许写第三值）")
            continue
        if coverage == "modeled":
            anchor = unit.get("anchor")
            if anchor not in anchors:
                problems.append(f"{label}：anchor={anchor!r} 越闭集 {anchors}"
                                "（modeled 拆二型：fact／ruling，不许写第三型）")
                continue
            if anchor == "fact":
                fid = unit.get("fact_id")
                if not fid:
                    problems.append(f"{label}：fact 锚缺 fact_id（法条锚）")
                elif facts is not None and fid not in facts:
                    problems.append(f"{label}：法条锚 {fid} 不在执法登记册在册法条（不造锚）")
            elif anchor == "ruling":
                slug = unit.get("ruling")
                if not slug:
                    problems.append(f"{label}：ruling 锚缺 ruling 件名（裁定锚）")
                elif rulings is not None:
                    info = rulings.get(str(slug))
                    if info is None:
                        problems.append(f"{label}：裁定锚 {slug} 不在册"
                                        f"（rulings 目录（core_law 键下）无此件——不造裁定）")
                    elif not info.get("form_ok"):
                        problems.append(f"{label}：裁定锚 {slug} 形制不合格"
                                        "（末行缺「来源：」收尾——伪裁定拒载）")
            if unit.get("fact_id") and anchor == "ruling":
                problems.append(f"{label}：ruling 锚不得同挂 fact_id（一锚一型）")
            if unit.get("ruling") and anchor == "fact":
                problems.append(f"{label}：fact 锚不得同挂 ruling（一锚一型）")
        elif coverage == "provisional":
            if not unit.get("reason"):
                problems.append(f"{label}：provisional 缺 reason（先码后法理由）")
            if not unit.get("since"):
                problems.append(f"{label}：provisional 缺 since（挂牌日期）")
    return doc, problems


def scan_surface(doc: dict, root: Path | None = None) -> tuple[list[tuple[str, str]], list[str]]:
    """扫描面现算：返回 [(kind, name)]；面本身闭集（声明在 [scan] 段）。

    ①cli-registry 全部注册工具 ②政策件判据段名 ③登记册已声明的引擎机关。
    """
    root = root or ROOT
    problems: list[str] = []
    scan = doc.get("scan")
    if not isinstance(scan, dict):
        return [], ["法源件缺 [scan] 段（扫描面闭集不在册）"]

    surface: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def add(kind: str, name: str) -> None:
        key = (kind, name)
        if key in seen:
            return
        seen.add(key)
        surface.append(key)

    # ①cli-registry 全部注册工具
    cli_rel = scan.get("cli_registry")
    if not cli_rel:
        problems.append("[scan] 缺 cli_registry（工具源不在册）")
    else:
        cli_doc, cli_problems = _read_toml(root / cli_rel)
        if cli_doc is None:
            problems.extend(cli_problems)
        else:
            rows = cli_doc.get("cli")
            if not isinstance(rows, list) or not rows:
                problems.append(f"{cli_rel} 无注册工具行")
            else:
                for row in rows:
                    name = row.get("name")
                    if not name:
                        problems.append(f"{cli_rel} 有一行无 name")
                        continue
                    add("tool", str(name))

    # ②政策件判据段名
    policy_files = scan.get("policy_files")
    exclude = set(scan.get("policy_exclude", []))
    if not isinstance(policy_files, list) or not policy_files:
        problems.append("[scan] 缺 policy_files（政策源不在册）")
    else:
        for rel in policy_files:
            pol_doc, pol_problems = _read_toml(root / rel)
            if pol_doc is None:
                problems.extend(pol_problems)
                continue
            stem = Path(rel).stem
            sections = [k for k, v in pol_doc.items() if isinstance(v, dict)]
            for section in sections:
                if section in exclude:
                    continue
                add("policy", f"{stem}/{section}")

    # ③登记册已声明的引擎机关（enforcers 面）
    engine_rel = scan.get("engine_registry")
    engine_field = scan.get("engine_field", "enforcers")
    if not engine_rel:
        problems.append("[scan] 缺 engine_registry（引擎源不在册）")
    else:
        eng_doc, eng_problems = _read_toml(root / engine_rel)
        if eng_doc is None:
            problems.extend(eng_problems)
        else:
            for entry in eng_doc.get("entry", []):
                for enforcer in entry.get(engine_field, []) or []:
                    add("engine", str(enforcer))
    return surface, problems


def _days_since(since: str | None, today: date) -> int | None:
    if not since:
        return None
    try:
        stamp = datetime.strptime(str(since), "%Y-%m-%d").date()
    except ValueError:
        return None
    return (today - stamp).days


def evaluate(doc: dict, surface: list[tuple[str, str]], facts: dict[str, str],
             rulings: dict[str, dict] | None = None,
             today: date | None = None) -> dict:
    """四态判定：绿(fact)／绿(ruling)／黄／红。"""
    today = today or date.today()
    rulings = rulings or {}
    registered: dict[tuple[str, str], dict] = {}
    for unit in doc.get("unit", []):
        key = (str(unit.get("kind")), str(unit.get("name")))
        registered[key] = unit
    surface_set = set(surface)

    green_fact: list[dict] = []
    green_ruling: list[dict] = []
    yellow: list[dict] = []
    red: list[dict] = []

    def place(unit: dict, kind: str, name: str) -> None:
        if unit.get("coverage") == "modeled" and unit.get("anchor") == "ruling":
            slug = str(unit.get("ruling") or "")
            info = rulings.get(slug, {})
            green_ruling.append({"name": name, "kind": kind, "ruling": slug,
                                 "ruling_status": info.get("status", "未知"),
                                 "since": unit.get("since", "")})
        elif unit.get("coverage") == "modeled":
            fid = unit.get("fact_id")
            green_fact.append({"name": name, "kind": kind, "fact_id": fid,
                               "anchor_status": facts.get(fid, "")})
        else:
            yellow.append({"name": name, "kind": kind, "reason": unit.get("reason", ""),
                           "since": unit.get("since", ""),
                           "days": _days_since(unit.get("since"), today),
                           "site": unit.get("site", "")})

    for kind, name in surface:
        unit = registered.get((kind, name))
        if unit is None:
            red.append({"name": name, "kind": kind,
                        "reason": "未经允许的代码写入：不在法源通行证册"})
            continue
        place(unit, kind, name)

    for (kind, name), unit in registered.items():
        if (kind, name) in surface_set:
            continue
        if unit.get("site"):
            # 自报机关（机器扫描面照不到，人先挂牌）：黄牌照挂（待补法），
            # 现场缺位记缺席不冒充红（runtime 作用域他窗在制，本树常缺）。
            if unit.get("coverage") == "provisional":
                yellow.append({"name": name, "kind": kind,
                               "reason": unit.get("reason", ""),
                               "since": unit.get("since", ""),
                               "days": _days_since(unit.get("since"), today),
                               "site": unit.get("site", "")})
            continue
        red.append({"name": name, "kind": kind,
                    "reason": "幽灵登记：通行证册有、扫描面无（登记与现盘脱钩）"})

    return {"green_fact": green_fact, "green_ruling": green_ruling,
            "yellow": yellow, "red": red,
            "green": green_fact + green_ruling}


def upgrade_queue(doc: dict, rulings: dict[str, dict] | None = None,
                   today: date | None = None) -> list[dict]:
    """数模升级清单（现算）：凡 anchor=ruling 的机关自动进队；fact 补齐换锚后出队。

    挂队日期优先取件里已写的 since（入队日），无则取单元挂牌日，无则今天。
    """
    rulings = rulings or {}
    today = today or date.today()
    queue: list[dict] = []
    for entry in doc.get("upgrade_queue", []) or []:
        if isinstance(entry, dict) and entry.get("name"):
            queue.append(dict(entry))
    by_name = {q["name"]: q for q in queue}
    out: list[dict] = []
    for unit in doc.get("unit", []):
        if unit.get("coverage") != "modeled" or unit.get("anchor") != "ruling":
            continue
        name = str(unit.get("name"))
        slug = str(unit.get("ruling") or "")
        info = rulings.get(slug, {})
        prev = by_name.get(name, {})
        since = prev.get("since") or unit.get("since") or today.isoformat()
        out.append({"name": name, "ruling": slug, "since": str(since),
                    "status": info.get("status", "未知")})
    out.sort(key=lambda row: (row["name"], row["ruling"]))
    return out


def queue_drift(doc: dict, computed: list[dict]) -> list[str]:
    """升级清单漂移查：件里写的机器维护段与现算不一致即点名（零漂移）。"""
    written = doc.get("upgrade_queue", []) or []
    problems: list[str] = []
    if not written:
        if computed:
            problems.append(f"升级清单缺件（现算 {len(computed)} 件待挂队——跑校准器）")
        return problems
    norm_written = [{"name": str(e.get("name")), "ruling": str(e.get("ruling")),
                     "since": str(e.get("since") or "")}
                    for e in written if isinstance(e, dict)]
    norm_computed = [{"name": e["name"], "ruling": e["ruling"], "since": e["since"]}
                     for e in computed]
    if norm_written != norm_computed:
        w = {e["name"]: e for e in norm_written}
        c = {e["name"]: e for e in norm_computed}
        for name in sorted(set(w) | set(c)):
            if w.get(name) != c.get(name):
                problems.append(
                    f"升级清单漂移：〈{name}〉件里={w.get(name)}／现算={c.get(name)}")
    return problems


def _render_queue_segment(queue: list[dict]) -> str:
    lines = [
        QUEUE_BEGIN,
        "# 机器维护段——校准器现算重写（模型覆盖门 --calibrate），手改即漂移即红。",
        "# 入队＝anchor=ruling 的机关（RUL 可当锚，但最终要有承载的数学模型）；",
        "# 出队＝该机关补齐 fact 锚换锚（fact 补齐即出队，不手维护）。",
    ]
    for row in queue:
        lines.append("")
        lines.append("[[upgrade_queue]]")
        lines.append(f'name = "{row["name"]}"')
        lines.append(f'ruling = "{row["ruling"]}"')
        lines.append(f'since = "{row["since"]}"')
        lines.append(f'status = "{row["status"]}"')
    lines.append("")
    lines.append(QUEUE_END)
    return "\n".join(lines)


def calibrate(path: Path | None = None, rulings: dict[str, dict] | None = None,
              today: date | None = None) -> tuple[bool, list[dict], list[str]]:
    """校准器（幂等）：现算升级清单并重写机器维护段；已转绿的不再动。

    返回 (是否改动, 清单, 问题)。重复跑结果逐字节相同（挂队日期沿用件里已写的）。
    """
    path = path or LAW_PATH
    today = today or date.today()
    facts, fact_problems = load_facts()
    rulings = rulings if rulings is not None else load_rulings()[0]
    doc, law_problems = load_law(path, facts=facts, rulings=rulings)
    problems = fact_problems + law_problems
    if problems:
        return False, [], problems
    queue = upgrade_queue(doc, rulings, today)
    text = path.read_text(encoding="utf-8")
    segment = _render_queue_segment(queue)
    if QUEUE_BEGIN in text and QUEUE_END in text:
        head = text.split(QUEUE_BEGIN)[0].rstrip("\n")
        tail = text.split(QUEUE_END, 1)[1].lstrip("\n")
        new_text = f"{head}\n\n{segment}\n{tail}" if tail else f"{head}\n\n{segment}\n"
    else:
        new_text = text.rstrip("\n") + "\n\n" + segment + "\n"
    changed = new_text != text
    if changed:
        path.write_text(new_text, encoding="utf-8")
    return changed, queue, problems


def inventory(doc: dict, surface: list[tuple[str, str]], facts: dict[str, str],
              rulings: dict[str, dict] | None = None,
              today: date | None = None) -> dict:
    """存量盘点读数（照抄用）：四态计数＋锚状态分布＋自报机关件数。"""
    result = evaluate(doc, surface, facts, rulings, today)
    anchors: dict[str, int] = {}
    for item in result["green_fact"]:
        anchors[item["anchor_status"] or "unknown"] = \
            anchors.get(item["anchor_status"] or "unknown", 0) + 1
    self_declared = [u for u in doc.get("unit", []) if u.get("site")]
    queue = upgrade_queue(doc, rulings, today)
    return {"green_fact": len(result["green_fact"]),
            "green_ruling": len(result["green_ruling"]),
            "green": len(result["green"]),
            "yellow": len(result["yellow"]), "red": len(result["red"]),
            "anchor_status": anchors, "self_declared": len(self_declared),
            "surface": len(surface), "units": len(doc.get("unit", [])),
            "upgrade_queue": len(queue),
            "queue_pending": sum(1 for q in queue if q["status"] != "已签发")}


def _selftest() -> list[str]:
    """负例自证（内存坏料，不落盘）：坏料本门必须抓得到。"""
    problems: list[str] = []
    base = {
        "schema": {"coverages": ["modeled", "provisional"], "kinds": ["tool", "policy", "engine"],
                   "anchors": ["fact", "ruling"]},
        "scan": {"cli_registry": PATHS.rel("core_law", "cli-registry.toml"), "policy_files": [],
                 "engine_registry": PATHS.rel("core_law", "enforcement-registry.toml")},
        "unit": [{"name": "x", "kind": "tool", "coverage": "modeled",
                  "anchor": "fact", "fact_id": "AGT-01"}],
    }
    facts = {"AGT-01": "enforced"}
    rulings = {"ruling-normalizer": {"status": "已签发", "form_ok": True}}

    _, probs = load_law(_tmp_toml(base), facts=facts, rulings=rulings)
    if probs:
        problems.append(f"负例型零（正料）被误抓：{probs}")

    bad_value = json.loads(json.dumps(base))
    bad_value["unit"][0]["coverage"] = "gray"
    _, probs = load_law(_tmp_toml(bad_value), facts=facts, rulings=rulings)
    if not probs:
        problems.append("负例型一未抓到：coverage 越闭集未拒载")

    bad_anchor = json.loads(json.dumps(base))
    bad_anchor["unit"][0]["fact_id"] = "NO-SUCH-FACT"
    _, probs = load_law(_tmp_toml(bad_anchor), facts=facts, rulings=rulings)
    if not probs:
        problems.append("负例型二未抓到：假锚未拒载")

    bad_reason = json.loads(json.dumps(base))
    bad_reason["unit"] = [{"name": "x", "kind": "tool", "coverage": "provisional"}]
    _, probs = load_law(_tmp_toml(bad_reason), facts=facts, rulings=rulings)
    if not probs:
        problems.append("负例型三未抓到：provisional 缺 reason/since 未拒载")

    doc = json.loads(json.dumps(base))
    surface = [("tool", "x"), ("tool", "ghost")]
    result = evaluate(doc, surface, facts, rulings)
    if not any("未经允许的代码写入" in r["reason"] for r in result["red"]):
        problems.append("负例型四未抓到：未登记机关未点名红")

    doc2 = json.loads(json.dumps(base))
    doc2["unit"].append({"name": "ghost", "kind": "tool", "coverage": "modeled",
                         "anchor": "fact", "fact_id": "AGT-01"})
    result2 = evaluate(doc2, [("tool", "x")], facts, rulings)
    if not any("幽灵登记" in r["reason"] for r in result2["red"]):
        problems.append("负例型五未抓到：幽灵登记未点名红")

    bad_anchor_type = json.loads(json.dumps(base))
    bad_anchor_type["unit"][0]["anchor"] = "gray"
    _, probs = load_law(_tmp_toml(bad_anchor_type), facts=facts, rulings=rulings)
    if not probs:
        problems.append("负例型六未抓到：锚类型越闭集未拒载")

    bad_ruling = json.loads(json.dumps(base))
    bad_ruling["unit"][0] = {"name": "x", "kind": "tool", "coverage": "modeled",
                             "anchor": "ruling", "ruling": "no-such-ruling"}
    _, probs = load_law(_tmp_toml(bad_ruling), facts=facts, rulings=rulings)
    if not probs:
        problems.append("负例型七未抓到：不存在的裁定件未拒载")

    bad_pseudo = json.loads(json.dumps(base))
    bad_pseudo["unit"][0] = {"name": "x", "kind": "tool", "coverage": "modeled",
                             "anchor": "ruling", "ruling": "pseudo-ruling"}
    _, probs = load_law(_tmp_toml(bad_pseudo), facts=facts,
                        rulings={"pseudo-ruling": {"status": "已签发", "form_ok": False}})
    if not probs:
        problems.append("负例型八未抓到：伪裁定（末行无「来源：」）未拒载")

    bad_both = json.loads(json.dumps(base))
    bad_both["unit"][0]["ruling"] = "ruling-normalizer"
    _, probs = load_law(_tmp_toml(bad_both), facts=facts, rulings=rulings)
    if not probs:
        problems.append("负例型九未抓到：一锚两型未拒载")
    return problems


def _tmp_toml(doc: dict) -> Path:
    import tempfile
    fd, name = tempfile.mkstemp(suffix=".toml")
    with open(fd, "w", encoding="utf-8") as fh:
        fh.write(_render_toml(doc))
    return Path(name)


def _render_toml(doc: dict) -> str:
    lines: list[str] = []

    def fmt(value) -> str:
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, (int, float)):
            return str(value)
        if isinstance(value, list):
            return "[" + ", ".join(fmt(v) for v in value) + "]"
        return json.dumps(str(value), ensure_ascii=False)

    for table, value in doc.items():
        if table == "unit":
            continue
        if isinstance(value, dict):
            lines.append(f"[{table}]")
            for key, val in value.items():
                lines.append(f"{key} = {fmt(val)}")
            lines.append("")
        else:
            lines.append(f"{table} = {fmt(value)}")
    for unit in doc.get("unit", []):
        lines.append("[[unit]]")
        for key, val in unit.items():
            lines.append(f"{key} = {fmt(val)}")
        lines.append("")
    return "\n".join(lines)


def _four_state_reading(result: dict, queue: list[dict]) -> dict:
    return {"green_fact": len(result["green_fact"]), "green_ruling": len(result["green_ruling"]),
            "yellow": len(result["yellow"]), "red": len(result["red"]),
            "upgrade_queue": len(queue)}


def main(argv: list[str]) -> int:
    if argv == ["--selftest"]:
        problems = _selftest()
        if problems:
            print("  [FAIL] 模型覆盖自证")
            for p in problems:
                print(f"    - {p}")
            print(json.dumps({"tool": "model-coverage", "status": "reject",
                              "detail": {"selftest": problems}, "forms_pending": []},
                             ensure_ascii=False))
            return 1
        print("  [PASS] 模型覆盖自证（负例九型全抓到）")
        print(json.dumps({"tool": "model-coverage", "status": "ok",
                          "detail": {"selftest": "九型全抓到"}, "forms_pending": []},
                         ensure_ascii=False))
        return 0

    if argv == ["--inventory"]:
        facts, fp = load_facts()
        rulings, rp = load_rulings()
        doc, problems = load_law(LAW_PATH, facts=facts, rulings=rulings)
        if fp or rp or problems:
            print(json.dumps({"tool": "model-coverage", "status": "reject",
                              "detail": {"facts": fp, "rulings": rp, "law": problems},
                              "forms_pending": []}, ensure_ascii=False))
            return 1
        surface, sp = scan_surface(doc)
        if sp:
            print(json.dumps({"tool": "model-coverage", "status": "reject",
                              "detail": {"scan": sp}, "forms_pending": []},
                             ensure_ascii=False))
            return 1
        print(json.dumps({"tool": "model-coverage", "status": "ok",
                          "detail": inventory(doc, surface, facts, rulings),
                          "forms_pending": []}, ensure_ascii=False))
        return 0

    if argv == ["--calibrate"]:
        changed, queue, problems = calibrate()
        if problems:
            print("  [FAIL] 模型覆盖校准  （装载即验失败关闭）")
            for p in problems:
                print(f"    - {p}")
            print(json.dumps({"tool": "model-coverage", "status": "reject",
                              "detail": {"calibrate": problems}, "forms_pending": []},
                             ensure_ascii=False))
            return 1
        state = "已改写" if changed else "无改动（幂等）"
        print(f"  [PASS] 模型覆盖校准  升级清单 {len(queue)} 件（{state}）")
        for row in queue:
            print(f"      - {row['name']}：RUL {row['ruling']}（{row['status']}，挂队 {row['since']}）")
        print(json.dumps({"tool": "model-coverage", "status": "ok",
                          "detail": {"changed": changed, "queue": queue},
                          "forms_pending": []}, ensure_ascii=False))
        return 0

    if argv:
        print(json.dumps({"tool": "model-coverage", "status": "usage",
                          "detail": "model_coverage.py", "forms_pending": []},
                         ensure_ascii=False))
        return 2

    facts, fact_problems = load_facts()
    rulings, ruling_problems = load_rulings()
    doc, law_problems = load_law(LAW_PATH, facts=facts, rulings=rulings)
    problems = fact_problems + ruling_problems + law_problems
    if problems:
        print("  [FAIL] 模型覆盖  （法源件装载即验，失败关闭）")
        for p in problems:
            print(f"    - {p}")
        print(json.dumps({"tool": "model-coverage", "status": "reject",
                          "detail": {"load": problems}, "forms_pending": []},
                         ensure_ascii=False))
        return 1

    surface, scan_problems = scan_surface(doc)
    if scan_problems:
        print("  [FAIL] 模型覆盖  （扫描面装载失败关闭）")
        for p in scan_problems:
            print(f"    - {p}")
        print(json.dumps({"tool": "model-coverage", "status": "reject",
                          "detail": {"scan": scan_problems}, "forms_pending": []},
                         ensure_ascii=False))
        return 1

    result = evaluate(doc, surface, facts, rulings)
    queue = upgrade_queue(doc, rulings)
    drift = queue_drift(doc, queue)
    counts = _four_state_reading(result, queue)
    if result["yellow"]:
        print(f"    [待补法清单] 黄牌 {counts['yellow']} 件（过但报——先码后法候补数学模型）")
        for item in result["yellow"]:
            days = item["days"]
            day_text = f"挂牌 {days} 天" if days is not None else "挂牌日不详"
            print(f"      - {item['name']}：{item['reason']}（{day_text}）")
    if queue:
        pending = sum(1 for q in queue if q["status"] != "已签发")
        extra = f"（其中待签草案锚 {pending} 件）" if pending else ""
        print(f"    [数模升级清单] {counts['upgrade_queue']} 件{extra}"
              "——RUL 可当锚，最终要有承载的数学模型")
        for row in queue:
            print(f"      - {row['name']}：RUL {row['ruling']}（{row['status']}，挂队 {row['since']}）")
    if drift:
        print("  [FAIL] 模型覆盖  （升级清单漂移——机器维护段须跑校准器重渲）")
        for p in drift:
            print(f"    - {p}")
        print(json.dumps({"tool": "model-coverage", "status": "reject",
                          "detail": {"drift": drift}, "forms_pending": []},
                         ensure_ascii=False))
        return 1
    if result["red"]:
        print(f"  [FAIL] 模型覆盖  （红 {counts['red']} 件）")
        for item in result["red"]:
            print(f"    - {item['reason']}：〈{item['name']}〉")
        print(json.dumps({"tool": "model-coverage", "status": "reject",
                          "detail": {"counts": counts, "red": result["red"]},
                          "forms_pending": []}, ensure_ascii=False))
        return 1

    print(f"  [PASS] 模型覆盖  绿(fact) {counts['green_fact']}／绿(ruling) {counts['green_ruling']}"
          f"／黄 {counts['yellow']}／红 0／升级清单 {counts['upgrade_queue']}")
    print(json.dumps({"tool": "model-coverage", "status": "ok",
                      "detail": {"counts": counts,
                                 "pending": [{"name": i["name"], "reason": i["reason"],
                                              "since": i["since"], "days": i["days"]}
                                             for i in result["yellow"]],
                                 "upgrade_queue": queue},
                      "forms_pending": []}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
