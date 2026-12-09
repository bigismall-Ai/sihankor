"""判卷容器网络政策（netpolicy）——容器走现有代理通道＋国内 pypi 镜像。

**出处**（用户裁定，2026-12-04）：直接上方案 2（判卷容器走现有代理通道）＋
方案 3（国内 pypi 镜像）——不改基准题面、不抽回归；pip 网络属基建。

**病根**（netdiag 实锤）：siinfer 上代理只配给 Docker daemon
（`HTTPS_PROXY=http://127.0.0.1:7898`；7898＝sshd 反向隧道＝Mac Clash 7897，
**只绑 127.0.0.1**）——判卷容器无 proxy env，直连国外 pypi 5–18KB/s、间歇破
15s 超时（marshmallow-1359／2271 两题实锤）。治法两层：

  * **主机侧**：socat 桥（`socat-proxy-bridge.service`）把 127.0.0.1:7898
    复听在 docker0 网桥地址上——容器可达，Mac 隧道绑定不动（runbook）；
  * **代码侧**（本件）：判卷/会话容器创建点统一注入 proxy＋pip 镜像 env——
    判据**住数据件** `bench/judge-network.toml`（**代码零字面量**——改网络
    路＝改本件，不走改码）。

**注入面（只对容器生效）**：
  * 判卷容器：`judge.judge_docker_nodes` 的 `docker run`（官方命令路的装包
    步——SWE-rebench 首考 99/126 环境类判卷的病根之一）；
  * 会话活容器：`runner.ensure_session_workspace`（抽取容器留作活容器）与
    `runner.ensure_session_container`（补建容器）的 `docker create`——工人
    在会话内跑测也可能触发装包。
  `docker exec` 继承容器 env——跑测命令零改动（不改题面、不改跑测命令）；
  宿主进程与模型 API 链路零接触（两处缝都在容器创建 argv 上）。

**fail-closed**：装载即验，缺件／缺段／坏形即抛 `NetPolicyError`——不默认、
不猜（同 failure-class.toml 口径）。

**角色开关**：`[policy.roles]` 按容器角色布尔开关——关掉的角色**不注入**
（不需要联网的容器面一刀不切）；`network_route` 如实照报（mode=direct）。

**账面投影**：`network_route()` 出只读投影（proxy/mirror/direct 与 index
host），随判卷明细走、落成绩行 `network_route` 列——只记路，不改判卷语义。
"""
from __future__ import annotations

import tomllib
from pathlib import Path

import desk_wake as _wake

#: 政策数据件（与 failure-class.toml 同位同口径——判据住数据件，码零字面量）。
POLICY_PATH = _wake.path("bench_config") / "judge-network.toml"   # B-047：政策件按键 bench_config 取

#: 容器角色闭集（超出＝坏形拒载——码里认不出的角色不能瞎注入）。
ROLES = ("judge", "session")

#: network_route 的 mode 闭集（账面投影的取值域；越集＝投影造错了，先红在这）。
ROUTE_MODES = ("proxy_mirror", "direct")

_POLICY_CACHE: dict[str, dict] = {}


class NetPolicyError(Exception):
    """网络政策缺件／缺段／坏形（fail-closed）——不默认、不猜。"""


def _need(cond, where: str, why: str) -> None:
    if not cond:
        raise NetPolicyError(f"网络政策 {where}：{why}")


def _validate(doc, where: str) -> dict:
    """装载即验（缺段／坏形即抛——不默认、不猜）。"""
    _need(isinstance(doc, dict), where, "顶层不是表")
    _need(doc.get("schema") == 1, where, "schema 缺或不是 1")

    policy = doc.get("policy")
    _need(isinstance(policy, dict), where, "缺 [policy] 段")
    _need(isinstance(policy.get("enabled"), bool), where,
          "[policy].enabled 缺或不是布尔（总开关不许猜）")
    roles = policy.get("roles")
    _need(isinstance(roles, dict) and roles, where, "缺 [policy.roles] 段")
    for key, value in roles.items():
        _need(key in ROLES, where, f"角色 {key!r} 不在闭集 {ROLES} 内")
        _need(isinstance(value, bool), where,
              f"[policy.roles].{key} 不是布尔（角色开关不许猜）")

    proxy = doc.get("proxy")
    _need(isinstance(proxy, dict), where, "缺 [proxy] 段")
    url = str(proxy.get("url") or "")
    _need(url.startswith(("http://", "https://")) and "://" in url and
          len(url) > len("http://"), where,
          f"[proxy].url 不是 http(s) 形：{url!r}")
    no_proxy = proxy.get("no_proxy")
    _need(isinstance(no_proxy, list) and no_proxy, where,
          "[proxy].no_proxy 缺或不是非空清单（直连名单不许猜）")
    for entry in no_proxy:
        _need(isinstance(entry, str) and entry.strip(), where,
              "[proxy].no_proxy 有空项或非字符串项")

    pip = doc.get("pip")
    _need(isinstance(pip, dict), where, "缺 [pip] 段")
    for key in ("index_url", "extra_index_url"):
        value = str(pip.get(key) or "")
        _need(value.startswith("https://"), where,
              f"[pip].{key} 不是 https 形：{value!r}")
    _need(isinstance(pip.get("default_timeout"), int)
          and not isinstance(pip.get("default_timeout"), bool)
          and pip["default_timeout"] > 0, where,
          "[pip].default_timeout 缺或不是正整数")
    _need(isinstance(pip.get("retries"), int)
          and not isinstance(pip.get("retries"), bool)
          and pip["retries"] >= 0, where,
          "[pip].retries 缺或不是非负整数")

    build = doc.get("build")
    _need(isinstance(build, dict), where, "缺 [build] 段")
    _need(isinstance(build.get("source_date_epoch"), int)
          and not isinstance(build.get("source_date_epoch"), bool)
          and build["source_date_epoch"] > 0, where,
          "[build].source_date_epoch 缺或不是正整数（构建时间戳锚不许猜）")
    return doc


def load_network_policy(path: Path | str | None = None) -> dict:
    """装载网络政策件（**fail-closed**：缺件／坏件即抛——不默认、不猜）。"""
    target = Path(path) if path is not None else POLICY_PATH
    key = str(target)
    cached = _POLICY_CACHE.get(key)
    if cached is not None:
        return cached
    if not target.is_file():
        raise NetPolicyError(f"网络政策件不在场：{target}（容器网络路住数据件，"
                             "缺件即红——不默认、不猜）")
    try:
        with target.open("rb") as handle:
            doc = tomllib.load(handle)
    except Exception as exc:                       # noqa: BLE001——坏件即红
        raise NetPolicyError(f"网络政策件读不出来：{target}：{exc}") from exc
    _validate(doc, str(target))
    _POLICY_CACHE[key] = doc
    return doc


def clear_network_policy_cache() -> None:
    """清政策缓存（换政策件／测试隔断用）。"""
    _POLICY_CACHE.clear()


def _no_proxy_text(proxy: dict) -> str:
    """NO_PROXY 清单 → 逗号拼的 env 值（strip 过的原文，不添不删）。"""
    return ",".join(str(entry).strip() for entry in proxy["no_proxy"])


def container_env(role: str, policy: dict | None = None) -> dict[str, str]:
    """该角色的容器 env 注入面（关＝空表——不注入，面一刀不切）。

    大小写双轨（小写给 requests/pip 一族，大写给只认大写的工具——两份同值，
    不赌工具读哪一份）。PIP_* 用 env 注入＝容器内 pip 不改任何命令就换源。
    """
    doc = policy if policy is not None else load_network_policy()
    enabled = bool(doc["policy"]["enabled"])
    role_on = bool(doc["policy"]["roles"].get(role, False))
    if not enabled or not role_on:
        return {}
    url = str(doc["proxy"]["url"])
    no_proxy = _no_proxy_text(doc["proxy"])
    pip = doc["pip"]
    pairs = {
        "HTTP_PROXY": url, "http_proxy": url,
        "HTTPS_PROXY": url, "https_proxy": url,
        "ALL_PROXY": url, "all_proxy": url,
        "NO_PROXY": no_proxy, "no_proxy": no_proxy,
        "PIP_INDEX_URL": str(pip["index_url"]),
        "PIP_EXTRA_INDEX_URL": str(pip["extra_index_url"]),
        "PIP_DEFAULT_TIMEOUT": str(pip["default_timeout"]),
        "PIP_RETRIES": str(pip["retries"]),
        # 构建步时间戳锚（reproducible-builds 标准；flit_core 容不得
        # 1980 前的 mtime——镜像带 epoch-0 文件时 wheel 构建直接炸）。
        "SOURCE_DATE_EPOCH": str(doc["build"]["source_date_epoch"]),
    }
    return {k: v for k, v in sorted(pairs.items())}


def docker_run_env_args(role: str, policy: dict | None = None) -> list[str]:
    """`docker run`／`docker create` 的 env 注入 argv 段（关＝空表）。

    形＝`["-e", "K=V", ...]`——调用点展开在子命令之后、镜像名之前（docker
    对旗标位置不挑，合成 argv 断言按本函数的形来）。
    """
    env = container_env(role, policy)
    args: list[str] = []
    for key, value in env.items():
        args.extend(["-e", f"{key}={value}"])
    return args


def network_route(role: str, policy: dict | None = None) -> dict:
    """network_route 投影（只读——判卷语义零接触，账面溯源用）。

    开的角色＝proxy_mirror（代理兜底＋镜像直连）；关的角色＝direct（直连
    现状，如实记——不冒充走了代理）。
    """
    doc = policy if policy is not None else load_network_policy()
    enabled = bool(doc["policy"]["enabled"])
    role_on = bool(doc["policy"]["roles"].get(role, False))
    injected = enabled and role_on
    route: dict = {
        "mode": "proxy_mirror" if injected else "direct",
        "injected_env": injected,
        "proxy": str(doc["proxy"]["url"]) if injected else "",
        "pip_index": str(doc["pip"]["index_url"]),
        "pip_extra_index": str(doc["pip"]["extra_index_url"]),
        "index_host": _host_of(str(doc["pip"]["index_url"])),
        "no_proxy": [str(e).strip() for e in doc["proxy"]["no_proxy"]],
    }
    if route["mode"] not in ROUTE_MODES:           # 投影自检（造错了先红在这）
        raise NetPolicyError(f"network_route mode 越闭集：{route['mode']!r}")
    return route


def _host_of(url: str) -> str:
    """index URL → host（去掉 scheme 与路径；不带 scheme 的原样返回）。"""
    body = url.split("://", 1)[-1]
    return body.split("/", 1)[0]
