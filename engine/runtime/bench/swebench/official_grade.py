"""官方判卷桥（批⑬）——**引擎产补丁、官方 swebench 包出分**。

双轨制（2026-11-19 裁定）：
  * 生成轨＝我们引擎全流程（工作区／多轮／打回）——本件站在这一侧，**只产补丁**；
  * 判卷轨＝**官方 swebench 包原样判**——本件站在这一侧，**只搬数据、只读官方数**。

**零判卷语义复刻**（铁律）：本件不写一行「怎么算过」——过没过由官方包说了算，
成绩与全球榜单直接对表。内判（批⑨，bench/judge.py）只服务打回决策，不进这里。

本件三件套（都在 `bench/swebench/` 下）：

  * `make_predictions(source, out_path)`  成绩册／会话目录 → 官方 predictions JSONL
    （官方公开协议：`{"instance_id","model_patch","model_name_or_path"}` 每行一件）。
  * `run_official(predictions_path, …)`  subprocess 调官方判卷器
    `python -m swebench.harness.run_evaluation …`（官方 harness 公开调用面）。
  * `read_report(run_id, instances)`      回读官方产出的报告 JSON
    （`logs/evaluation/<run_id>/results.json`（当前官方 main）／
    `logs/run_evaluation/<run_id>/…/report.json`（老版））——**只读官方的数，不重算**。

网络两条路（都写成参数，考场机实测哪条通走哪条）：
  * `--local-dataset P`：把本地 parquet／目录当 `--dataset_name` 交给官方 harness
    ——**官方吃得下**：官方 `swebench/harness/utils.py` 的 `load_swebench_dataset`
    对 `.json`／`.jsonl`／`.parquet` 结尾的名字走本地读（`load_dataset("parquet",
    data_files=…)`），别的名字才走 HF。故本地 parquet 可直接当 `--dataset_name`
    （跑通与否仍由考场机实测——本件不替官方断言运行时行为）；
  * `HF_ENDPOINT=https://hf-mirror.com`：走镜像端点（环境变量代理）。

官方出处（本件只抄**调用面**，不抄判卷语义）：
  * `swebench/harness/run_evaluation.py` —— 命令行面：`--predictions_path`／
    `--dataset_name`／`--run_id`／`--max_workers`／`--instance_ids`；
    报告落 `logs/evaluation/<run_id>/results.json`（当前官方 main；老版落
    `logs/run_evaluation/<run_id>/…/report.json`——两条本件都找）。
  * `swebench/harness/constants.py` —— `RUN_EVALUATION_LOG_DIR`（日志根）、
    `LOG_REPORT = "report.json"`（逐题报告文件名）。
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import desk_wake as _wake

#: 题库数据根（登记键 ``bench_data``）与项目目录（总台唤醒时给）。
BENCH_DIR = _wake.path('bench_data')
REPO = _wake.project_dir(Path(__file__))

#: 官方数据集名（缺省；官方 harness 的 `--dataset_name` 形）。
DEFAULT_DATASET = "princeton-nlp/SWE-bench_Verified"

#: 官方 harness 的模块入口（官方公开调用面——不是我们发明的命令）。
HARNESS_MODULE = "swebench.harness.run_evaluation"

#: 官方日志根（官方 `swebench/harness/constants.py` 的 `RUN_EVALUATION_LOG_DIR`）——
#: 老版是 `logs/run_evaluation`，当前官方 main 是 `logs/evaluation`。两条都找。
LOG_SUBDIRS = (Path("logs") / "run_evaluation", Path("logs") / "evaluation")

#: 官方汇总报告的文件名（当前官方 main＝`results.json`；老版＝`report.json`）。
SUMMARY_NAMES = ("results.json", "report.json")

#: 默认工作目录（官方 harness 进程的 cwd；官方日志相对它落）。
DEFAULT_WORK_DIR = Path("/tmp")

#: 官方包缺席时的安装命令（**只报不装**——装是考场机 ops 活，走 `--install`）。
INSTALL_COMMAND = "pip install swebench"

#: 镜像端点（网络路二：HF_ENDPOINT 环境变量）。
DEFAULT_HF_ENDPOINT = "https://hf-mirror.com"

#: 冒烟名单（批⑧出；`--only smoke20` 用它圈题）。
SMOKE_FILE = BENCH_DIR / "swebench" / "smoke20.json"


class OfficialGradeError(RuntimeError):
    """官方判卷桥出错（依赖缺席／输入读不了／报告不在场）——如实报错，不糊。"""


# ══════════════════════════════════════════════════════════════════════
# 小工具：版本号／instance_id／依赖探针
# ══════════════════════════════════════════════════════════════════════

def engine_version() -> str:
    """引擎版本号（`model_name_or_path` 用它——认得出是哪套引擎交的卷）。"""
    try:
        from sihruntime import __version__
        return str(__version__)
    except Exception:                                # noqa: BLE001——引擎面缺席即 unknown
        return "unknown"


def default_model_name() -> str:
    """默认 `model_name_or_path`＝引擎版本号（官方榜单上认得出我们）。"""
    return f"sih-runtime-{engine_version()}"


def official_instance_id(question_id: str) -> str:
    """卷面 id → 官方 instance_id（**去考场前缀**）。

    卷面 id 形如 `swebench-verified/astropy__astropy-12907`；官方 instance_id
    形如 `astropy__astropy-12907`——即去掉第一个 `/` 之前的段。本函数只做
    前缀剥离，不认题、不改题。
    """
    text = str(question_id or "").strip()
    if not text:
        return ""
    return text.rsplit("/", 1)[-1]


def swebench_installed() -> bool:
    """官方 swebench 包在不在场（探针——不安装、不联网）。"""
    try:
        return importlib.util.find_spec("swebench") is not None
    except (ImportError, ValueError):
        return False


def require_swebench() -> None:
    """官方包不在场即红——报错文案带安装命令（**不代装**）。"""
    if not swebench_installed():
        raise OfficialGradeError(
            "官方 swebench 包不在场——判卷轨要官方包原样判（本桥不代装）。"
            f"考场机装：{INSTALL_COMMAND}（或 python3 -m pip install swebench）；"
            "也可走 `sih grade --install`（真装）")


def install_swebench(*, python: str | None = None, index_url: str | None = None) -> dict:
    """**真装**官方包（考场机 ops 面；`sih grade --install` 走这里）。

    装不上就如实报（退出码／输出），不糊。
    """
    argv = [python or sys.executable, "-m", "pip", "install", "swebench"]
    if index_url:
        argv += ["--index-url", str(index_url)]
    proc = subprocess.run(argv, capture_output=True, text=True)
    return {"argv": argv, "returncode": int(proc.returncode),
            "output": ((proc.stdout or "") + (proc.stderr or ""))[-4000:],
            "installed": int(proc.returncode) == 0}


# ══════════════════════════════════════════════════════════════════════
# 件一：make_predictions —— 成绩册／会话目录 → 官方 predictions JSONL
# ══════════════════════════════════════════════════════════════════════

def _read_ndjson(path: Path) -> list[dict]:
    """读 NDJSON（坏行跳过——不糊，但也不因一行坏账停整批）。"""
    rows: list[dict] = []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise OfficialGradeError(f"成绩账读不了：{path}：{exc}") from exc
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _diff_text(value: str) -> tuple[str, str]:
    """成绩账里的 `diff` 值 → (补丁全文, 说明)。

    两种形态都吃：文件路径（本仓的常态）或补丁全文（内联）。空＝没交补丁。
    """
    text = str(value or "")
    if not text.strip():
        return "", "空补丁"
    if "\n" in text or text.startswith("diff --git"):
        return text, ""
    path = Path(text)
    if not path.is_absolute():
        path = Path.cwd() / path
    if not path.is_file():
        return "", f"diff 文件不在场：{path}"
    try:
        body = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return "", f"diff 读不了：{path}：{exc}"
    if not body.strip():
        return "", "空补丁"
    return body, ""


def _slug(question_id: str) -> str:
    """题号 → 仓内路径名（与 bench/runner.py 的 slug 同款——补丁面命名一致）。"""
    return str(question_id).replace("/", "__").replace(" ", "_")


def _session_question_id(session_dir: Path) -> str:
    """会话目录 → 题号（**从账本现读**：工单封口事件的 `source_hyp` 形如
    `bench:<题号>`）。读不出＝空串（不猜）。"""
    ledger = session_dir / "ledger.ndjson"
    if not ledger.is_file():
        return ""
    try:
        text = ledger.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        payload = event.get("payload") if isinstance(event, dict) else None
        if not isinstance(payload, dict):
            continue
        hyp = str(payload.get("source_hyp") or "")
        if hyp.startswith("bench:") and len(hyp) > len("bench:"):
            return hyp[len("bench:"):].strip()
    return ""


def _session_work_patch(session_dir: Path) -> tuple[str, str]:
    """会话工作区 → 补丁全文（**引擎侧同一抽法**：bench/runner.py 的
    `_session_patch`——git diff 起点＋未跟踪文件带进）。抽不出＝空串。"""
    work = session_dir / "work"
    if not work.is_dir():
        return "", ""
    try:
        from bench import runner as runnermod
        text, _err = runnermod._session_patch(work, "")
        return str(text or ""), ""
    except Exception:                                # noqa: BLE001——退回裸 git diff
        proc = subprocess.run(["git", "-C", str(work), "diff", "HEAD"],
                              capture_output=True, text=True)
        return (proc.stdout or ""), ""


def _collect_from_scorecard(path: Path, instance_ids: list[str] | None) -> tuple[list[dict], list[dict]]:
    """成绩册 → (补丁行, 跳过行)。

    **终局口径**：同一题的多轮行（append-only 成绩账）取**最后一行**为终局——
    终局那行没补丁＝这题没交卷（官方口径：没交补丁＝自动 fail，不占 predictions 行）。
    """
    rows = _read_ndjson(path)
    latest: dict[str, dict] = {}
    for row in rows:
        qid = str(row.get("question") or "").strip()
        if not qid:
            continue
        latest[qid] = row                      # 后写覆盖先写＝终局
    out: list[dict] = []
    skipped: list[dict] = []
    for qid in sorted(latest):
        row = latest[qid]
        iid = official_instance_id(qid)
        if instance_ids and iid not in instance_ids:
            skipped.append({"instance_id": iid, "question": qid, "reason": "不在本轮题单"})
            continue
        patch, why = _diff_text(row.get("diff"))
        if not patch.strip():
            skipped.append({"instance_id": iid, "question": qid, "reason": why or "空补丁"})
            continue
        out.append({"instance_id": iid, "question": qid, "model_patch": patch})
    return out, skipped


def _collect_from_sessions(root: Path, instance_ids: list[str] | None) -> tuple[list[dict], list[dict]]:
    """会话目录 → (补丁行, 跳过行)。

    题号从每个会话的账本现读（`source_hyp`）；补丁按三找（都找不到＝没交卷）：
      ① 同级成绩账里该会话的行（`session_id` → `diff` 路径）；
      ② 同级补丁面 `patches/<slug(题号)>.diff`；
      ③ 会话工作区自己抽（引擎侧同款 git diff）。
    """
    out: list[dict] = []
    skipped: list[dict] = []
    # ① 同级成绩账：会话 id → 终局 diff 路径
    by_session: dict[str, str] = {}
    card = root.parent / "scorecard.ndjson"
    if card.is_file():
        for row in _read_ndjson(card):
            sid = str(row.get("session_id") or "").strip()
            if sid:
                by_session[sid] = str(row.get("diff") or "")
    patches_dir = root.parent / "patches"
    best: dict[str, tuple[float, dict]] = {}
    for child in sorted(root.iterdir() if root.is_dir() else []):
        if not child.is_dir() or not (child / "ledger.ndjson").is_file():
            continue
        qid = _session_question_id(child)
        if not qid:
            skipped.append({"instance_id": "", "question": "",
                            "reason": f"会话 {child.name}：账本里读不出题号（source_hyp 缺）"})
            continue
        iid = official_instance_id(qid)
        if instance_ids and iid not in instance_ids:
            skipped.append({"instance_id": iid, "question": qid, "reason": "不在本轮题单"})
            continue
        patch, why = "", ""
        hit = by_session.get(child.name, "")
        if hit:
            patch, why = _diff_text(hit)
        if not patch.strip():
            candidate = patches_dir / f"{_slug(qid)}.diff"
            if candidate.is_file():
                patch, why = _diff_text(str(candidate))
        if not patch.strip():
            patch, why = _session_work_patch(child)
            why = why or "会话里抽不出补丁"
        if not patch.strip():
            skipped.append({"instance_id": iid, "question": qid,
                            "reason": why or "空补丁（没交卷）"})
            continue
        try:
            mtime = child.stat().st_mtime
        except OSError:
            mtime = 0.0
        item = {"instance_id": iid, "question": qid, "model_patch": patch}
        prior = best.get(qid)
        if prior is None or mtime >= prior[0]:
            best[qid] = (mtime, item)
    out = [item for _mtime, item in sorted(best.values(), key=lambda kv: kv[1]["instance_id"])]
    return out, skipped


def make_predictions(scorecard_or_sessions, out_path, *, model_name: str | None = None,
                     instance_ids: list[str] | None = None) -> dict:
    """成绩册／会话目录 → 官方 predictions JSONL。

    官方公开协议（每行一件）：
        {"instance_id": "astropy__astropy-12907",
         "model_patch": "<统一 diff 全文>",
         "model_name_or_path": "sih-runtime-0.2.1"}

    * `instance_id`＝官方原 id（卷面 id 去考场前缀）；
    * `model_name_or_path`＝引擎版本号；
    * **空补丁／缺 diff 的题跳过不写行**（官方口径：没交补丁＝自动 fail，不占行）。

    行序按 instance_id 升序——**可重入**（同输入同输出，逐字节可比）。
    """
    src = Path(scorecard_or_sessions)
    if not src.exists():
        raise OfficialGradeError(f"成绩册／会话目录不在场：{src}")
    want = sorted({str(i) for i in (instance_ids or []) if str(i).strip()})
    if src.is_dir():
        mode = "sessions"
        picked, skipped = _collect_from_sessions(src, want or None)
    else:
        mode = "scorecard"
        picked, skipped = _collect_from_scorecard(src, want or None)
    name = str(model_name or default_model_name())
    rows = [{"instance_id": item["instance_id"],
             "model_patch": item["model_patch"],
             "model_name_or_path": name}
            for item in sorted(picked, key=lambda r: r["instance_id"])]
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return {"out_path": str(out), "source": mode, "model_name_or_path": name,
            "written": len(rows), "skipped": skipped, "rows": rows,
            "instance_ids": [r["instance_id"] for r in rows]}


# ══════════════════════════════════════════════════════════════════════
# 件二：run_official —— subprocess 调官方判卷器
# ══════════════════════════════════════════════════════════════════════

def build_harness_argv(predictions_path, dataset_name=DEFAULT_DATASET, run_id="",
                       max_workers: int = 4, instance_ids: list[str] | None = None,
                       *, python: str | None = None) -> list[str]:
    """官方 harness 的 argv（**逐项照官方命令行面拼**——不发明参数）。"""
    argv = [python or sys.executable, "-m", HARNESS_MODULE,
            "--predictions_path", str(predictions_path),
            "--dataset_name", str(dataset_name),
            "--run_id", str(run_id),
            "--max_workers", str(int(max_workers))]
    if instance_ids:
        argv.append("--instance_ids")
        argv.extend(str(i) for i in instance_ids)
    return argv


def report_candidates(run_id: str, bases: list[Path]) -> tuple[list[Path], list[Path]]:
    """官方报告的候选路径 → (汇总报告候选, 逐题报告候选)。

    官方两版布局都吃（**只找，不造**）：

      * 当前官方 main（`swebench/harness/constants.py` 的
        `RUN_EVALUATION_LOG_DIR = Path("logs/evaluation")`；汇总件
        `swebench/harness/reporting.py` 的 `make_run_report`）：
            `logs/evaluation/<run_id>/results.json`          ← 汇总
            `logs/evaluation/<run_id>/<model>/<iid>/report.json` ← 逐题
      * 老版（工单写的形；`logs/run_evaluation`）：
            `logs/run_evaluation/<run_id>/report.json`        ← 汇总
            `logs/run_evaluation/<run_id>/<model>/report.json` ← 汇总（按模型分目录）
    """
    summaries: list[Path] = []
    per_instance: list[Path] = []
    for base in bases:
        base = Path(base)
        run_dir = base / str(run_id)
        for name in SUMMARY_NAMES:
            summaries.append(run_dir / name)
        if run_dir.is_dir():
            for model_dir in sorted(p for p in run_dir.glob("*/") if p.is_dir()):
                summaries.append(model_dir / "report.json")
                for inst in sorted(model_dir.glob("*/report.json")):
                    per_instance.append(inst)

    def _dedupe(paths: list[Path]) -> list[Path]:
        out: list[Path] = []
        for path in paths:
            if path not in out:
                out.append(path)
        return out

    return _dedupe(summaries), _dedupe(per_instance)


def _report_roots(work_dir: Path, log_dir: str | Path | None) -> list[Path]:
    roots: list[Path] = []
    if log_dir:
        base = Path(log_dir)
        roots.append(base)
        for sub in LOG_SUBDIRS:
            roots.append(base / sub.name)
    for sub in LOG_SUBDIRS:
        roots.append(Path(work_dir) / sub)
    roots.append(Path(work_dir) / "logs")
    roots.append(Path(work_dir))
    for sub in LOG_SUBDIRS:
        roots.append(Path.cwd() / sub)
    roots.append(Path.cwd())
    out: list[Path] = []
    for path in roots:
        if path not in out:
            out.append(path)
    return out


def run_official(predictions_path, dataset_name: str = DEFAULT_DATASET, run_id: str = "",
                 max_workers: int = 4, instance_ids: list[str] | None = None, *,
                 work_dir: str | Path = DEFAULT_WORK_DIR, log_dir: str | Path | None = None,
                 local_dataset: str | Path | None = None, hf_endpoint: str | None = None,
                 python: str | None = None, timeout: float | None = None,
                 check_install: bool = True) -> dict:
    """调官方判卷器（`python -m swebench.harness.run_evaluation …`）。

    * 依赖检查：官方 `swebench` 包不在场即红（报错带 `pip install swebench`），
      **不代装**（装走 `install_swebench`／`sih grade --install`）。
    * 网络两条路都落参数：`local_dataset` → 把本地路径当 `--dataset_name` 交官方；
      `hf_endpoint` → 设 `HF_ENDPOINT` 环境变量走镜像。哪条通由考场机实测——
      本件只如实回报走了哪条（`network_route`）。
    """
    if check_install:
        require_swebench()
    # 官方 `get_predictions_from_file` 只吃 .json／.jsonl 的 predictions 文件
    # （官方源码原话："Predictions path must be .json or .jsonl"）——不合即红，
    # 不替官方猜（官方 harness 自己也只认这两个后缀）。
    if not str(predictions_path).endswith((".json", ".jsonl")):
        raise OfficialGradeError(
            f"predictions 文件后缀不合：{predictions_path}"
            "（官方 harness 只吃 .json／.jsonl）")
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    dataset_arg = str(local_dataset) if local_dataset else str(dataset_name)
    argv = build_harness_argv(predictions_path, dataset_arg, run_id, max_workers,
                              instance_ids, python=python)
    env = dict(os.environ)
    if hf_endpoint:
        env["HF_ENDPOINT"] = str(hf_endpoint)
    if local_dataset:
        route = "local-dataset"
    elif hf_endpoint:
        route = "hf-endpoint"
    else:
        route = "default"
    try:
        proc = subprocess.run(argv, cwd=str(work), capture_output=True, text=True,
                              env=env, timeout=timeout)
        returncode = int(proc.returncode)
        output = (proc.stdout or "") + (proc.stderr or "")
    except subprocess.TimeoutExpired as exc:
        returncode = -1
        output = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
        output += f"\n[超时] 超过 {timeout}s"
    except OSError as exc:
        raise OfficialGradeError(f"官方判卷器跑不起来：{exc}") from exc
    roots = _report_roots(work, log_dir)
    summaries, per_instance = report_candidates(run_id, roots)
    found = next((p for p in summaries if p.is_file()), None)
    return {"argv": argv, "returncode": returncode, "output": output[-8000:],
            "work_dir": str(work), "dataset_name": dataset_arg,
            "run_id": str(run_id), "max_workers": int(max_workers),
            "instance_ids": list(instance_ids or []), "network_route": route,
            "hf_endpoint": str(hf_endpoint) if hf_endpoint else "",
            "report_path": str(found) if found else "",
            "report_candidates": [str(p) for p in summaries + per_instance]}


# ══════════════════════════════════════════════════════════════════════
# 件三：read_report —— 回读官方报告（只读官方的数，不重算）
# ══════════════════════════════════════════════════════════════════════

def read_report(run_id: str, instances: list[str] | None = None, *,
                work_dir: str | Path = DEFAULT_WORK_DIR,
                log_dir: str | Path | None = None,
                model_name: str | None = None) -> dict:
    """读官方报告 → {instance_id: resolved(bool)} ＋ 未判清单。

    **只读官方的数**：`resolved`／`unresolved` 等清单一律照官方报告原样读，
    本件不重算任何通过与否。

    * 汇总报告（官方 `make_run_report` 的产物）里取官方清单；
    * 汇总不在场时，逐题官方报告（`<model>/<iid>/report.json`，官方
      `run_instance` 的产物）作**兜底汇总**——仍然只读官方写的 `resolved` 字段。

    未判＝我们点名的题在官方报告里**根本没有出现**（没交卷／没跑到／官方没记）。
    """
    roots = _report_roots(Path(work_dir), log_dir)
    summaries, per_instance = report_candidates(run_id, roots)
    wanted = [str(i) for i in (instances or [])]
    path = next((p for p in summaries if p.is_file()), None)
    if path is not None:
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise OfficialGradeError(f"官方报告读不了：{path}：{exc}") from exc
        if not isinstance(report, dict):
            raise OfficialGradeError(f"官方报告形状不对（不是 JSON 对象）：{path}")

        def _ids(key: str) -> list[str]:
            value = report.get(key)
            if not isinstance(value, list):
                return []
            return [str(v) for v in value]

        resolved_ids = _ids("resolved_ids")
        unresolved_ids = _ids("unresolved_ids")
        error_ids = _ids("error_ids")
        empty_ids = _ids("empty_patch_ids")
        unstopped_ids = _ids("unstopped_ids")
        completed_ids = _ids("completed_ids")
        incomplete_ids = _ids("incomplete_ids")
        judged = set(resolved_ids) | set(unresolved_ids) | set(error_ids) \
            | set(empty_ids) | set(unstopped_ids) | set(completed_ids)
        resolved_map: dict[str, bool] = {}
        unjudged: list[str] = []
        for iid in wanted:
            if iid in judged:
                resolved_map[iid] = iid in resolved_ids
            else:
                unjudged.append(iid)
        resolved_count = sum(1 for v in resolved_map.values() if v)
        return {"resolved": resolved_map, "unjudged": unjudged,
                "resolved_count": resolved_count, "total": len(wanted),
                "report_path": str(path), "report": report, "source": "summary",
                "official": {"resolved_ids": resolved_ids,
                             "unresolved_ids": unresolved_ids,
                             "error_ids": error_ids,
                             "empty_patch_ids": empty_ids,
                             "unstopped_ids": unstopped_ids,
                             "completed_ids": completed_ids,
                             "incomplete_ids": incomplete_ids,
                             "total_instances": report.get("total_instances"),
                             "submitted_instances": report.get("submitted_instances"),
                             "completed_instances": report.get("completed_instances"),
                             "resolved_instances": report.get("resolved_instances"),
                             "model_name_or_path": report.get("model_name_or_path")}}

    # 兜底：逐题官方报告汇总（官方 `run_instance` 的 report.json——形如
    # {"<iid>": {"resolved": true, …}}）。仍然只读官方写的字段。
    resolved_map = {}
    for item in per_instance:
        if not item.is_file():
            continue
        try:
            doc = json.loads(item.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(doc, dict):
            continue
        for iid, body in doc.items():
            if isinstance(body, dict) and "resolved" in body:
                resolved_map[str(iid)] = bool(body.get("resolved"))
    if not resolved_map:
        raise OfficialGradeError(
            "官方报告不在场：" + str(run_id) + "（查过：" +
            "、".join(str(p) for p in summaries + per_instance) + "）")
    unjudged = [iid for iid in wanted if iid not in resolved_map]
    resolved_count = sum(1 for v in resolved_map.values() if v)
    return {"resolved": {iid: resolved_map[iid] for iid in wanted if iid in resolved_map},
            "unjudged": unjudged, "resolved_count": resolved_count,
            "total": len(wanted), "report_path": "", "report": {},
            "source": "per-instance",
            "official": {"resolved_ids": sorted(k for k, v in resolved_map.items() if v),
                         "unresolved_ids": sorted(k for k, v in resolved_map.items()
                                                  if not v),
                         "error_ids": [], "empty_patch_ids": [],
                         "unstopped_ids": [], "completed_ids": sorted(resolved_map),
                         "incomplete_ids": [], "total_instances": len(resolved_map),
                         "submitted_instances": len(resolved_map),
                         "completed_instances": len(resolved_map),
                         "resolved_instances": resolved_count,
                         "model_name_or_path": model_name or ""}}



# ══════════════════════════════════════════════════════════════════════
# 题单（--only smoke20）
# ══════════════════════════════════════════════════════════════════════

def smoke_instance_ids(smoke_file: str | Path = SMOKE_FILE) -> list[str]:
    """冒烟 20 题的 instance_id（读 `bench/swebench/smoke20.json` 的「题目」段）。"""
    path = Path(smoke_file)
    if not path.is_file():
        raise OfficialGradeError(f"冒烟名单不在场：{path}")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise OfficialGradeError(f"冒烟名单读不了：{path}：{exc}") from exc
    rows = doc.get("题目") if isinstance(doc, dict) else None
    if not isinstance(rows, list):
        raise OfficialGradeError(f"冒烟名单形状不对（缺「题目」段）：{path}")
    out = [str(r.get("instance_id") or "") for r in rows if isinstance(r, dict)]
    return [i for i in out if i]


def resolve_instance_filter(only: str | None) -> list[str] | None:
    """`--only` → instance_id 清单（`smoke20` 走冒烟名单；逗号分隔＝逐个点名；
    空／all＝不限）。"""
    text = str(only or "").strip()
    if not text or text.lower() == "all":
        return None
    if text.lower() == "smoke20":
        return smoke_instance_ids()
    return [part.strip() for part in text.split(",") if part.strip()]


def main(argv: list[str] | None = None) -> int:
    """件内命令行面（`python3 -m bench.swebench.official_grade …`）——薄壳，
    真命令面住 `sih grade`（runtime/sihruntime/cli.py）。"""
    import argparse

    parser = argparse.ArgumentParser(prog="official_grade", description=__doc__)
    parser.add_argument("source", nargs="?", help="成绩册（ndjson）或会话目录")
    parser.add_argument("--run-id", default="", help="官方 run_id")
    parser.add_argument("--only", default="", help="题单：smoke20 或逗号分隔 instance_id")
    parser.add_argument("--install", action="store_true", help="真装官方 swebench 包")
    parser.add_argument("--local-dataset", default="", help="本地数据集路径（当 --dataset_name 交官方）")
    parser.add_argument("--hf-endpoint", default="", help="HF 镜像端点（HF_ENDPOINT 环境变量）")
    parser.add_argument("--max-workers", type=int, default=4)
    parser.add_argument("--work-dir", default=str(DEFAULT_WORK_DIR))
    parser.add_argument("--predictions", default="")
    args = parser.parse_args(argv)

    if args.install:
        result = install_swebench()
        print(f"装官方包：{'成' if result['installed'] else '败'}"
              f"（{' '.join(result['argv'])}）")
        print(result["output"][-2000:])
        return 0 if result["installed"] else 1
    if not args.source:
        parser.print_help()
        return 2
    want = resolve_instance_filter(args.only)
    preds = Path(args.predictions) if args.predictions else \
        Path(args.work_dir) / f"{args.run_id or 'run'}.predictions.jsonl"
    made = make_predictions(args.source, preds, instance_ids=want)
    print(f"predictions：{made['out_path']}｜写入 {made['written']} 件"
          f"｜跳过 {len(made['skipped'])} 件（没交补丁＝官方自动 fail）")
    run = run_official(preds, run_id=args.run_id, max_workers=args.max_workers,
                       instance_ids=want, work_dir=args.work_dir,
                       local_dataset=args.local_dataset or None,
                       hf_endpoint=args.hf_endpoint or None)
    print(f"官方判卷：exit {run['returncode']}｜网络路 {run['network_route']}")
    if run["returncode"] != 0:
        print(run["output"][-4000:])
        return 1
    rep = read_report(args.run_id, made["instance_ids"], work_dir=args.work_dir)
    print(f"官方口径成绩单：resolved {rep['resolved_count']}/{rep['total']}")
    for iid in sorted(rep["resolved"]):
        print(f"  {iid:<40} {'resolved' if rep['resolved'][iid] else 'unresolved'}")
    if rep["unjudged"]:
        print(f"未判清单：{'、'.join(rep['unjudged'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
