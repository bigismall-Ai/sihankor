"""真 SWE-bench Verified 入册脚本（批⑩）——题册 → **册子索引追加段**。

批⑧把 500 张考卷（题册 TOML）生成出来了，批⑨把容器判卷通了；这一件补上
**入册面**：题册要进册子（`runtime/bench/bank.toml` 的 `[[question]]` 索引）
才能被 `sih bench list` 看见、被 `sih bench run` 跑到。

**本脚本不改仓里的 bank.toml**：追加段只**输出到 stdout 或指定文件**，什么时候
合进册子由主编排决定（合入＝往册子里插一段；插完要过装载面验口径——装载即验、
失败关闭，见 `bench/bank.py`）。

生成段的样子（照既有 20 条 swe-lite 条目的形状，加两把索引级开关）：

    [[question]]
    id = "swebench-verified/astropy__astropy-12907"
    book = "questions/swebench-verified/astropy__astropy-12907.toml"
    enabled = true
    category = "bugfix_nodes"
    source = "swe-bench-verified:astropy__astropy-12907"

* `id`／`book`——题号与题目册指针（**必带**，装载面要）；
* `enabled`——**册子索引级的在册开关**（带了就以它为准：「在册不跑、list 可见」
  靠它表达；缺省＝题目册自带的 enabled）；
* `category`／`source`——指针（带了就得跟题目册对得上——对不上＝装载即拒）。

**选用哪几条**（`--only`）：
  * `all`（缺省）——全量 500 条，enabled=true（开考全量）；
  * `smoke20`——读 `bench/swebench/smoke20.json`：冒烟 20 条 enabled=true，
    **其余 480 条 enabled=false**（在册不跑，list 可见）。

用法（在 runtime/ 下）：
    python3 -m bench.swebench.ingest_bank                      # 全量段 → stdout
    python3 -m bench.swebench.ingest_bank --only smoke20       # 冒烟段 → stdout
    python3 -m bench.swebench.ingest_bank --only smoke20 --out /tmp/segment.toml

零题目知识：本件只认「题册在哪、题册里写了什么」——题面／判据／镜像名一概
不碰（那些住题册里）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tomllib
from pathlib import Path

BENCH_DIR = Path(__file__).resolve().parents[1]

#: 真 SWE-bench Verified 题册目录（批⑧的转换器产出）。
QUESTIONS_DIR = BENCH_DIR / "questions" / "swebench-verified"

#: 冒烟名单（批⑧出）：20 题（仓库跨度优先 ＋ 难度三档齐）。
SMOKE_FILE = BENCH_DIR / "swebench" / "smoke20.json"

#: 仓里的册子本体——**本脚本不改它**（合入与否由主编排决定）。
BANK_PATH = BENCH_DIR / "bank.toml"

#: 索引行的题号前缀（题册 id 前缀；也是 venue 归类的出处名前缀）。
ID_PREFIX = "swebench-verified"

#: 追加段的起止标记（跟 swe-lite 段的机械重渲标记同款：合入时好认边界）。
MARK_BEGIN = ("# ── SWE-BENCH-VERIFIED-BEGIN ──"
              "（本段由 bench/swebench/ingest_bank.py 机械重渲，勿手改）")
MARK_END = "# ── SWE-BENCH-VERIFIED-END ──"


class IngestError(RuntimeError):
    """入册面出错（题册读不了／形态不对）——如实报错，不糊。"""


def _read_toml(path: Path) -> dict:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise IngestError(f"题册不在场：{path}") from exc
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise IngestError(f"题册读不了：{path}：{exc}") from exc


def scan_questions(questions_dir: Path | None = None) -> list[dict]:
    """扫题册目录 → 索引行素材（id／book／category／source／enabled）。

    一切以**题册里的**内容为准（id／类别／出处指针都从题册读，不猜）——
    文件名只作交叉核对（对不上即报错，不糊）。
    """
    directory = Path(questions_dir or QUESTIONS_DIR)
    if not directory.is_dir():
        raise IngestError(f"题册目录不在场：{directory}")
    rows: list[dict] = []
    for path in sorted(directory.glob("*.toml")):
        doc = _read_toml(path)
        raw = doc.get("question")
        if not isinstance(raw, dict):
            raise IngestError(f"题册 {path.name} 缺 [question] 段")
        qid = str(raw.get("id") or "").strip()
        if not qid:
            raise IngestError(f"题册 {path.name} 缺 id")
        if not qid.startswith(ID_PREFIX + "/"):
            raise IngestError(f"题册 {path.name} 的 id 不合前缀：{qid!r}"
                              f"（应当是 {ID_PREFIX}/…）")
        if qid.split("/", 1)[1] != path.stem:
            raise IngestError(f"题册 {path.name} 的 id 与文件名对不上：{qid!r}")
        source = raw.get("source")
        if not isinstance(source, dict):
            raise IngestError(f"题册 {qid} 缺 source 段（出处三元组缺一即拒）")
        origin = str(source.get("origin") or "").strip()
        if not origin:
            raise IngestError(f"题册 {qid} 缺 source.origin")
        category = str(raw.get("category") or "").strip()
        if not category:
            raise IngestError(f"题册 {qid} 缺 category")
        enabled = raw.get("enabled")
        if not isinstance(enabled, bool):
            raise IngestError(f"题册 {qid} 的 enabled 不是真布尔")
        rows.append({
            "id": qid,
            "book": os.path.relpath(path, BENCH_DIR),
            "category": category,
            "source": origin,
            "book_enabled": enabled,
        })
    if not rows:
        raise IngestError(f"题册目录空：{directory}")
    return rows


def smoke_ids(smoke_file: Path | None = None) -> set[str]:
    """冒烟名单（读批⑧的 smoke20.json）→ 题号集合。

    名单里记的是官方 instance_id（`astropy__astropy-14309`）；题号是
    `swebench-verified/<instance_id>`——两头对得上才算数（对不上即报错）。
    """
    path = Path(smoke_file or SMOKE_FILE)
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise IngestError(f"冒烟名单不在场：{path}") from exc
    except (OSError, ValueError) as exc:
        raise IngestError(f"冒烟名单读不了：{path}：{exc}") from exc
    items = doc.get("题目") if isinstance(doc, dict) else None
    if not isinstance(items, list) or not items:
        raise IngestError(f"冒烟名单 {path.name} 缺「题目」清单")
    out: set[str] = set()
    for item in items:
        iid = str((item or {}).get("instance_id") or "").strip()
        if not iid:
            raise IngestError(f"冒烟名单 {path.name} 有条目缺 instance_id")
        out.add(f"{ID_PREFIX}/{iid}")
    return out


def _toml_str(text: str) -> str:
    """TOML 基本字符串（转义反斜杠与双引号）。"""
    return '"' + str(text).replace("\\", "\\\\").replace('"', '\\"') + '"'


def render_rows(rows: list[dict], enabled_ids: set[str] | None = None) -> str:
    """渲染追加段（`[[question]]` 行）。

    `enabled_ids`＝启用的题号集合；给了就只给它开（其余在册不跑，list 可见）；
    缺省＝全开。
    """
    lines: list[str] = []
    for row in rows:
        enabled = True if enabled_ids is None else (row["id"] in enabled_ids)
        lines.append("[[question]]")
        lines.append(f"id = {_toml_str(row['id'])}")
        lines.append(f"book = {_toml_str(row['book'])}")
        lines.append(f"enabled = {'true' if enabled else 'false'}")
        lines.append(f"category = {_toml_str(row['category'])}")
        lines.append(f"source = {_toml_str(row['source'])}")
        lines.append("")
    return "\n".join(lines)


def render_segment(rows: list[dict], enabled_ids: set[str] | None = None,
                   *, note: str = "") -> str:
    """渲染完整追加段（带起止标记与说明行——合入时好认边界）。"""
    total = len(rows)
    on = total if enabled_ids is None else sum(1 for r in rows if r["id"] in enabled_ids)
    head = [MARK_BEGIN]
    if note:
        head.append(f"# {note}")
    head.append(f"# 在册 {total} 题；启用 {on} 题（在册不跑的也在册——list 可见）。")
    head.append("")
    body = render_rows(rows, enabled_ids)
    return "\n".join(head) + "\n" + body + MARK_END + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SWE-bench Verified 入册段生成器")
    parser.add_argument("--only", default="all", choices=("all", "smoke20"),
                        help="all＝全量 500 条（缺省）；smoke20＝只开冒烟 20 条")
    parser.add_argument("--out", default="",
                        help="写到指定文件（缺省＝stdout）")
    parser.add_argument("--questions-dir", default=str(QUESTIONS_DIR),
                        help="题册目录（缺省＝仓内真 SWE-bench Verified 题册）")
    parser.add_argument("--smoke", default=str(SMOKE_FILE),
                        help="冒烟名单（缺省＝仓内 smoke20.json）")
    parser.add_argument("--force", action="store_true",
                        help="允许往册子本体**追加**这段（缺省拒绝——本脚本不改册子本体；"
                             "追加不覆盖，册子的 [schema]／[run] 段不受影响）")
    args = parser.parse_args(argv)

    rows = scan_questions(Path(args.questions_dir))
    enabled_ids: set[str] | None = None
    note = "生成：python3 -m bench.swebench.ingest_bank"
    if args.only == "smoke20":
        enabled_ids = smoke_ids(Path(args.smoke))
        known = {r["id"] for r in rows}
        missing = sorted(enabled_ids - known)
        if missing:
            raise IngestError("冒烟名单里有题册不在场的题："
                              + "、".join(missing[:5])
                              + ("…" if len(missing) > 5 else ""))
        note += " --only smoke20（冒烟 20 条开跑；其余 480 条在册不跑）"

    segment = render_segment(rows, enabled_ids, note=note)

    out = Path(args.out) if args.out else None
    if out is not None:
        try:
            same = out.resolve() == BANK_PATH.resolve()
        except OSError:
            same = False
        if same and not args.force:
            # 册子本体的合入是主编排的事——本脚本不越权改册子。
            print(json.dumps({"tool": "swebench-ingest-bank", "status": "error",
                              "detail": {"error": "本脚本不改册子本体"
                                                 "（runtime/bench/bank.toml）——"
                                                 "合入由主编排决定；"
                                                 "要写请另择文件或加 --force"}},
                            ensure_ascii=False), file=sys.stderr)
            return 2
        if same:
            # --force：**追加**（不覆盖——覆盖会把册子的 [schema]／[run] 段冲掉）；
            # 题号已经在册里就不追加（重复 id 装载面会拒）。
            existing = out.read_text(encoding="utf-8") if out.is_file() else ""
            dup = [r["id"] for r in rows if f'id = "{r["id"]}"' in existing]
            if dup:
                print(json.dumps({"tool": "swebench-ingest-bank", "status": "error",
                                  "detail": {"error": "册子里已经有这些题了"
                                                     f"（{len(dup)} 条，如 {dup[0]}）"}},
                                 ensure_ascii=False), file=sys.stderr)
                return 2
            with out.open("a", encoding="utf-8") as handle:
                handle.write("\n" + segment)
        else:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(segment, encoding="utf-8")
    else:
        sys.stdout.write(segment)

    on = len(rows) if enabled_ids is None else sum(
        1 for r in rows if r["id"] in enabled_ids)
    print(json.dumps({"tool": "swebench-ingest-bank", "status": "ok",
                      "detail": {"在册": len(rows), "启用": on,
                                 "only": args.only,
                                 "out": str(out) if out else "stdout"}},
                     ensure_ascii=False), file=sys.stderr)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except IngestError as exc:
        print(json.dumps({"tool": "swebench-ingest-bank", "status": "error",
                          "detail": {"error": str(exc)}}, ensure_ascii=False),
              file=sys.stderr)
        sys.exit(2)
