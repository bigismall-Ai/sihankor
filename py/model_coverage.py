#!/usr/bin/env python3
"""模型覆盖门（model-coverage）——代码机关的「法源通行证」三态闸。

三态（判据住 core/law/model-coverage.toml，代码只求值）：
  modeled      绿＝机关有法条锚（fact_id 锚到执法登记册在册法条）
  provisional  黄＝无数学模型但挂了通行标记（先码后法的合法过渡态，报黄提醒补法）
  未登记        红＝未经允许的代码写入（门禁拦）

扫描面现算不手抄（扫描面本身闭集，声明在法源件 [scan] 段，新增机关源须先扩本门配置）：
  ①cli-registry 全部注册工具          → kind=tool
  ②core/law 政策件的判据段名           → kind=policy
  ③政策件/登记册已声明的引擎机关       → kind=engine

用法：
    python3 py/model_coverage.py              # 门面：扫描现算＋三态判定
    python3 py/model_coverage.py --inventory  # 存量盘点读数（JSON）
    python3 py/model_coverage.py --selftest   # 负例自证（内存坏料，不落盘）
退出码：0＝绿或黄（黄＝过但报）；1＝红／拒载；2＝用法错。
"""
from __future__ import annotations

import json
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAW_PATH = ROOT / "core" / "law" / "model-coverage.toml"
REGISTRY_PATH = ROOT / "core" / "law" / "enforcement-registry.toml"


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


def load_law(path: Path | None = None, facts: dict[str, str] | None = None) -> \
        tuple[dict, list[str]]:
    """装载法源件（失败关闭）：闭集越值／缺锚／缺理由一律拒载并点名。

    facts 为执法登记册在册法条映射；给出时 modelled 单元的 fact_id 必须在册。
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
    if not isinstance(coverages, list) or not coverages:
        problems.append("[schema].coverages 须是非空数组")
        coverages = []
    if not isinstance(kinds, list) or not kinds:
        problems.append("[schema].kinds 须是非空数组")
        kinds = []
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
            fid = unit.get("fact_id")
            if not fid:
                problems.append(f"{label}：modeled 缺 fact_id（法条锚）")
            elif facts is not None and fid not in facts:
                problems.append(f"{label}：法条锚 {fid} 不在执法登记册在册法条（不造锚）")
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
             today: date | None = None) -> dict:
    """三态判定：绿＝modeled；黄＝provisional（过但报）；红＝未登记／幽灵登记。"""
    today = today or date.today()
    registered: dict[tuple[str, str], dict] = {}
    for unit in doc.get("unit", []):
        key = (str(unit.get("kind")), str(unit.get("name")))
        registered[key] = unit
    surface_set = set(surface)

    green: list[dict] = []
    yellow: list[dict] = []
    red: list[dict] = []

    for kind, name in surface:
        unit = registered.get((kind, name))
        if unit is None:
            red.append({"name": name, "kind": kind,
                        "reason": "未经允许的代码写入：不在法源通行证册"})
            continue
        if unit.get("coverage") == "modeled":
            fid = unit.get("fact_id")
            green.append({"name": name, "kind": kind, "fact_id": fid,
                          "anchor_status": facts.get(fid, "")})
        else:
            yellow.append({"name": name, "kind": kind, "reason": unit.get("reason", ""),
                           "since": unit.get("since", ""),
                           "days": _days_since(unit.get("since"), today),
                           "site": unit.get("site", "")})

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

    return {"green": green, "yellow": yellow, "red": red}


def inventory(doc: dict, surface: list[tuple[str, str]], facts: dict[str, str],
              today: date | None = None) -> dict:
    """存量盘点读数（照抄用）：绿／黄／红＋锚状态分布＋自报机关件数。"""
    result = evaluate(doc, surface, facts, today)
    anchors: dict[str, int] = {}
    for item in result["green"]:
        anchors[item["anchor_status"] or "unknown"] = \
            anchors.get(item["anchor_status"] or "unknown", 0) + 1
    self_declared = [u for u in doc.get("unit", []) if u.get("site")]
    return {"green": len(result["green"]), "yellow": len(result["yellow"]),
            "red": len(result["red"]), "anchor_status": anchors,
            "self_declared": len(self_declared),
            "surface": len(surface), "units": len(doc.get("unit", []))}


def _selftest() -> list[str]:
    """负例自证（内存坏料，不落盘）：五型坏料本门必须抓得到。"""
    problems: list[str] = []
    base = {
        "schema": {"coverages": ["modeled", "provisional"], "kinds": ["tool", "policy", "engine"]},
        "scan": {"cli_registry": "core/law/cli-registry.toml", "policy_files": [],
                 "engine_registry": "core/law/enforcement-registry.toml"},
        "unit": [{"name": "x", "kind": "tool", "coverage": "modeled", "fact_id": "AGT-01"}],
    }
    facts = {"AGT-01": "enforced"}

    _, probs = load_law(_tmp_toml(base), facts=facts)
    if probs:
        problems.append(f"负例型零（正料）被误抓：{probs}")

    bad_value = json.loads(json.dumps(base))
    bad_value["unit"][0]["coverage"] = "gray"
    _, probs = load_law(_tmp_toml(bad_value), facts=facts)
    if not probs:
        problems.append("负例型一未抓到：coverage 越闭集未拒载")

    bad_anchor = json.loads(json.dumps(base))
    bad_anchor["unit"][0]["fact_id"] = "NO-SUCH-FACT"
    _, probs = load_law(_tmp_toml(bad_anchor), facts=facts)
    if not probs:
        problems.append("负例型二未抓到：假锚未拒载")

    bad_reason = json.loads(json.dumps(base))
    bad_reason["unit"] = [{"name": "x", "kind": "tool", "coverage": "provisional"}]
    _, probs = load_law(_tmp_toml(bad_reason), facts=facts)
    if not probs:
        problems.append("负例型三未抓到：provisional 缺 reason/since 未拒载")

    doc = json.loads(json.dumps(base))
    surface = [("tool", "x"), ("tool", "ghost")]
    result = evaluate(doc, surface, facts)
    if not any("未经允许的代码写入" in r["reason"] for r in result["red"]):
        problems.append("负例型四未抓到：未登记机关未点名红")

    doc2 = json.loads(json.dumps(base))
    doc2["unit"].append({"name": "ghost", "kind": "tool", "coverage": "modeled",
                         "fact_id": "AGT-01"})
    result2 = evaluate(doc2, [("tool", "x")], facts)
    if not any("幽灵登记" in r["reason"] for r in result2["red"]):
        problems.append("负例型五未抓到：幽灵登记未点名红")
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
        print("  [PASS] 模型覆盖自证（负例五型全抓到）")
        print(json.dumps({"tool": "model-coverage", "status": "ok",
                          "detail": {"selftest": "五型全抓到"}, "forms_pending": []},
                         ensure_ascii=False))
        return 0

    if argv == ["--inventory"]:
        facts, fp = load_facts()
        doc, problems = load_law(LAW_PATH, facts=facts)
        if fp or problems:
            print(json.dumps({"tool": "model-coverage", "status": "reject",
                              "detail": {"facts": fp, "law": problems},
                              "forms_pending": []}, ensure_ascii=False))
            return 1
        surface, sp = scan_surface(doc)
        if sp:
            print(json.dumps({"tool": "model-coverage", "status": "reject",
                              "detail": {"scan": sp}, "forms_pending": []},
                             ensure_ascii=False))
            return 1
        print(json.dumps({"tool": "model-coverage", "status": "ok",
                          "detail": inventory(doc, surface, facts),
                          "forms_pending": []}, ensure_ascii=False))
        return 0

    if argv:
        print(json.dumps({"tool": "model-coverage", "status": "usage",
                          "detail": "model_coverage.py", "forms_pending": []},
                         ensure_ascii=False))
        return 2

    facts, fact_problems = load_facts()
    doc, law_problems = load_law(LAW_PATH, facts=facts)
    problems = fact_problems + law_problems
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

    result = evaluate(doc, surface, facts)
    counts = {"green": len(result["green"]), "yellow": len(result["yellow"]),
              "red": len(result["red"])}
    if result["yellow"]:
        print(f"    [待补法清单] 黄牌 {counts['yellow']} 件（过但报——先码后法候补数学模型）")
        for item in result["yellow"]:
            days = item["days"]
            day_text = f"挂牌 {days} 天" if days is not None else "挂牌日不详"
            print(f"      - {item['name']}：{item['reason']}（{day_text}）")
    if result["red"]:
        print(f"  [FAIL] 模型覆盖  （红 {counts['red']} 件）")
        for item in result["red"]:
            print(f"    - {item['reason']}：〈{item['name']}〉")
        print(json.dumps({"tool": "model-coverage", "status": "reject",
                          "detail": {"counts": counts, "red": result["red"]},
                          "forms_pending": []}, ensure_ascii=False))
        return 1

    print(f"  [PASS] 模型覆盖  绿 {counts['green']}／黄 {counts['yellow']}／红 0")
    print(json.dumps({"tool": "model-coverage", "status": "ok",
                      "detail": {"counts": counts,
                                 "pending": [{"name": i["name"], "reason": i["reason"],
                                              "since": i["since"], "days": i["days"]}
                                             for i in result["yellow"]]},
                      "forms_pending": []}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
