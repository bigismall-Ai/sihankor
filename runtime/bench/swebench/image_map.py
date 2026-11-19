"""镜像名映射器（image_map）——instance_id → 官方镜像名 → **实测存在性** → 覆盖清单。

官方规则（出处：SWE-bench 官方源码 `swebench/image_builder/image_spec.py` 的
`ImageSpec.name`，逐字照抄其变换）：

    key = f"sweb.eval.{arch}.{instance_id}:{tag}"          # arch=x86_64, tag=latest
    if is_remote_image:                                    # 发布到 Docker Hub 的
        key = f"{namespace}/{key}".replace("__", "_1776_")  # 双下划线换成 _1776_
    return key.lower()

即远端发布镜像名＝`swebench/sweb.eval.x86_64.<iid 把 __ 换成 _1776_>:latest`。
（Docker 仓库名不接受 `__` 双下划线——官方源码注释原话："docker hub doesn't
allow dunders in image names, so we replace them with _1776_"。）

**实测存在性**走 Docker Hub v2 API（工单指定）：
    https://hub.docker.com/v2/repositories/swebench/tags?page_size=100&name=<前缀>
网络走**环境变量代理**（考场机 `http_proxy=127.0.0.1:7898`；urllib 默认读
`http_proxy`／`https_proxy` 环境变量，无需代码里写死）。

另备一条**注册表镜像**后端（`--backend registry` ＋ `--mirror <url>`）：走 registry
v2 的 `tags/list`（一次拉全量 tag 集再本地判定），供本机直连 hub.docker.com 不通
时用（例如 `https://mirror.gcr.io`）。端点与实测结果都写进 coverage.json——
**测不出来的题如实记「未实测」，绝不谎报「无镜像」**。

产出 `bench/swebench/coverage.json`：
    {有镜像: [...], 无镜像: [...], 映射歧义: [...], 未实测: [...],
     总数: 500, 可考数: N, ...}

用法（在 runtime/ 下）：
    python3 -m bench.swebench.image_map --parquet ../bench/swebench_verified.parquet
    python3 -m bench.swebench.image_map --backend registry --mirror https://mirror.gcr.io
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

BENCH_DIR = Path(__file__).resolve().parents[1]
RUNTIME = BENCH_DIR.parent
if str(RUNTIME) not in sys.path:
    sys.path.insert(0, str(RUNTIME))

#: Docker Hub 上的发布组织（官方命名空间）。
NAMESPACE = "swebench"

#: 架构段（官方：amd64 镜像的 tag 段历来写作 x86_64，见 ImageSpec.name 注释）。
ARCH = "x86_64"

#: 默认 tag（官方发布即 :latest）。
TAG = "latest"

#: Docker Hub v2 API 根（工单指定；可用环境变量覆盖到镜像端点）。
API_BASE = os.environ.get("SWEBENCH_DOCKERHUB_API",
                           "https://hub.docker.com").rstrip("/")

#: 候选拼写变体：(名字, 变换函数)。按官方规则排首位——命中它就取它。
VARIANTS = (
    ("official", lambda iid: iid.replace("__", "_1776_")),
    ("underscore", lambda iid: iid.replace("__", "_")),
    ("dunder", lambda iid: iid),
)


def official_tag(instance_id: str) -> str:
    """官方镜像的 tag 段：`sweb.eval.x86_64.<iid 把 __ 换成 _1776_>:latest`。"""
    stem = str(instance_id).strip().lower().replace("__", "_1776_")
    return f"sweb.eval.{ARCH}.{stem}:{TAG}"


def official_image(instance_id: str) -> str:
    """官方镜像全名：`swebench/sweb.eval.x86_64.<...>:latest`。"""
    return f"{NAMESPACE}/{official_tag(instance_id)}"


def candidate_tags(instance_id: str) -> list[tuple[str, str]]:
    """候选拼写 [(变体名, tag)]——官方拼写首位，另带两种历史/工单拼写供歧义判别。"""
    out = []
    for name, fn in VARIANTS:
        stem = str(instance_id).strip().lower()
        stem = fn(stem)
        stem = stem.replace(":", "_").replace("/", "_").replace(".", "_")
        out.append((name, f"sweb.eval.{ARCH}.{stem}:{TAG}"))
    # 去重（变体可能撞成同一个 tag）
    seen: set[str] = set()
    uniq = []
    for name, tag in out:
        if tag not in seen:
            seen.add(tag)
            uniq.append((name, tag))
    return uniq


# ══════════════════════════════════════════════════════════════════════
# 探测器：两种后端，同一套判定口径
# ══════════════════════════════════════════════════════════════════════

class ProbeError(RuntimeError):
    """探测不可达（网络/端点问题）——如实上报，不当成「无镜像」。"""


class HubApiProber:
    """Docker Hub v2 API（工单指定）：按 name 前缀查 tag 是否存在。

    端点：`{API_BASE}/v2/repositories/{NAMESPACE}/tags?page_size=100&name=<前缀>`
    网络：走环境变量代理（urllib 默认读 http_proxy/https_proxy）。
    """

    def __init__(self, api_base: str = API_BASE, timeout: float = 30.0):
        self.api_base = api_base.rstrip("/")
        self.timeout = timeout
        self._cache: dict[str, bool] = {}

    def endpoint(self) -> str:
        return f"{self.api_base}/v2/repositories/{NAMESPACE}/tags"

    def _query(self, name: str) -> list[str]:
        url = (f"{self.endpoint()}?page_size=100&name="
               + urllib.parse.quote(name))
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        return [str(r.get("name") or "") for r in (payload.get("results") or [])]

    def exists(self, tag: str) -> bool:
        stem = tag.split(":", 1)[0]
        if stem not in self._cache:
            names = self._query(stem)
            self._cache[stem] = tag in names
        return self._cache[stem]


class RegistryListProber:
    """registry v2 的 `tags/list`（镜像后端）：一次拉全量 tag 集，本地判定。

    兼容两种回包：标准 registry 的 `{"tags": [...]}`；GCR 镜像的
    `{"child": [...]}`（tag 名不带 `:latest`）。
    """

    def __init__(self, mirror: str, timeout: float = 60.0):
        self.mirror = mirror.rstrip("/")
        self.timeout = timeout
        self._tags: set[str] | None = None

    def endpoint(self) -> str:
        return f"{self.mirror}/v2/{NAMESPACE}/tags/list"

    def _load(self) -> set[str]:
        if self._tags is None:
            req = urllib.request.Request(self.endpoint(),
                                         headers={"Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            names = set()
            for key in ("tags", "child"):
                for name in (payload.get(key) or []):
                    names.add(str(name))
                    if ":" not in str(name):
                        names.add(f"{name}:latest")
            self._tags = names
        return self._tags

    def exists(self, tag: str) -> bool:
        return tag in self._load()


def build_prober(backend: str, mirror: str | None = None, api_base: str = API_BASE):
    if backend == "registry":
        if not mirror:
            raise SystemExit("registry 后端要 --mirror <registry 镜像地址>")
        return RegistryListProber(mirror)
    return HubApiProber(api_base)


# ══════════════════════════════════════════════════════════════════════
# 覆盖清单
# ══════════════════════════════════════════════════════════════════════

def build_coverage(rows: list[dict], prober, *, probe: bool = True) -> dict:
    """逐题实测 → 三张清单（有镜像／无镜像／映射歧义）＋总数＋可考数。

    * 命中**一个**候选拼写 → 有镜像（记下取的 tag）；
    * 命中**多个**候选拼写 → 映射歧义（镜像在，但拼写有歧义——两种都能拉）；
    * 一个都没命中 → 无镜像；
    * 探测不可达 → 未实测（**不谎报无镜像**）。
    """
    have: list[str] = []
    missing: list[str] = []
    ambiguous: list[str] = []
    unverified: list[str] = []
    mapping: dict[str, dict] = {}
    probe_error = ""

    for row in rows:
        iid = str(row.get("instance_id") or "").strip()
        if not iid:
            continue
        candidates = candidate_tags(iid)
        hits: list[dict] = []
        error = ""
        if probe:
            for variant, tag in candidates:
                try:
                    if prober.exists(tag):
                        hits.append({"variant": variant, "tag": tag,
                                     "image": f"{NAMESPACE}/{tag}"})
                except Exception as exc:              # 网络/端点问题：如实记
                    error = f"{type(exc).__name__}: {exc}"
                    break
        else:
            error = "未探测（dry-run）"

        entry = {"candidates": [{"variant": v, "tag": t,
                                 "image": f"{NAMESPACE}/{t}"} for v, t in candidates]}
        if error:
            unverified.append(iid)
            entry["status"] = "未实测"
            entry["error"] = error
            probe_error = probe_error or error
        elif not hits:
            missing.append(iid)
            entry["status"] = "无镜像"
        elif len(hits) > 1:
            ambiguous.append(iid)
            entry["status"] = "映射歧义"
            entry["hits"] = hits
        else:
            have.append(iid)
            entry["status"] = "有镜像"
            entry["image"] = hits[0]["image"]
            entry["tag"] = hits[0]["tag"]
        mapping[iid] = entry

    total = len(mapping)
    return {
        "有镜像": sorted(have),
        "无镜像": sorted(missing),
        "映射歧义": sorted(ambiguous),
        "未实测": sorted(unverified),
        "总数": total,
        "可考数": len(have) + len(ambiguous),
        "探测端点": getattr(prober, "endpoint", lambda: "")(),
        "探测后端": type(prober).__name__,
        "探测错误": probe_error,
        "命名规则": ("SWE-bench 官方 swebench/image_builder/image_spec.py 的 "
                     "ImageSpec.name：__ → _1776_，全小写"),
        "镜像映射": mapping,
    }


def load_rows(parquet_path: Path) -> list[dict]:
    import pyarrow.parquet as pq
    return pq.read_table(str(parquet_path)).to_pylist()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SWE-bench Verified 镜像名映射器")
    parser.add_argument("--parquet",
                        default=str(BENCH_DIR / "swebench_verified.parquet"))
    parser.add_argument("--out", default=str(BENCH_DIR / "swebench" / "coverage.json"))
    parser.add_argument("--backend", default="hub", choices=["hub", "registry"],
                        help="hub＝Docker Hub v2 API（工单指定）；registry＝registry v2 tags/list 镜像")
    parser.add_argument("--mirror", default=os.environ.get("SWEBENCH_REGISTRY_MIRROR"),
                        help="registry 后端的镜像地址（如 https://mirror.gcr.io）")
    parser.add_argument("--api-base", default=API_BASE)
    parser.add_argument("--no-probe", action="store_true", help="只算名字不实测")
    args = parser.parse_args(argv)

    rows = load_rows(Path(args.parquet))
    prober = build_prober(args.backend, args.mirror, args.api_base)
    coverage = build_coverage(rows, prober, probe=not args.no_probe)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(coverage, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    print(json.dumps({"tool": "swebench-image-map", "status": "ok",
                      "detail": {"总数": coverage["总数"],
                                 "有镜像": len(coverage["有镜像"]),
                                 "无镜像": len(coverage["无镜像"]),
                                 "映射歧义": len(coverage["映射歧义"]),
                                 "未实测": len(coverage["未实测"]),
                                 "可考数": coverage["可考数"],
                                 "探测端点": coverage["探测端点"],
                                 "探测错误": coverage["探测错误"][:120]}},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
