"""eye-llm-judge——提名者·锚定（nominator, anchored）：openai-compatible 端点借眼提名。

role=nominator／determinism=anchored／cost=premium；落点 py/eyes/llm.py。
端点与预算住政策件 core/law/eye-policy.toml（[llm] 段，默认端点 127.0.0.1:8220/v1
——同 runtime providers 的 openai-compatible 接法：/chat/completions、temperature 0、
x-opencode-session 头带会话名）。模型调用入账：每次调用的原始响应落录音面
generated/model/eye-recordings/（文件名＝响应哈希；fixture 录音＝剧本演员代跑证），
提名进包时带 response_hash——审计回放读录音对表（漂移即红）。

缺席降级（probe 永不因借眼而瘫）：端点不可达／端点报错／预算越限＝EyeAbsent，
提名者自动缺席并如实报「缺席」；响应不合形＝EyeRejected（该眼提名全数弃用）。
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import urllib.error
import urllib.request

from . import EyeAbsent, EyeRejected, canon, query_hash, response_hash, write_recording

SESSION_HEADER = "eye-llm-judge"


def _http_json(url: str, headers: dict, payload: dict, timeout: int) -> dict:
    """同 runtime providers._http_json 接法（经网关的 HTTP 面，模型调用入账见录音面）。"""
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"User-Agent": "sih-eyes/1", **headers}
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _default_transport(url: str, headers: dict, payload: dict, timeout: int) -> dict:
    try:
        return _http_json(url, headers, payload, timeout)
    except urllib.error.HTTPError as e:
        raise EyeAbsent("端点报错") from e
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        raise EyeAbsent("端点不可达") from e


PROMPT_HEAD = (
    "你是公式册的提名者。给定一条新公式草稿与在册公式清单，找出与草稿「同构跨域」的"
    "近邻——换了领域但结构相同的条目（例：草稿「上下文只记引用」与在册「状态只存引用」"
    "同构：引用换域、只存不存正文的结构不变）。字面相近的近邻由字符相似度器负责，"
    "你只提结构同构的。只回答 JSON，形如 "
    '{"nominations": [{"fid": "…", "why": "一句话"}]}，没有同构的就 {"nominations": []}。'
)


class LlmJudge:
    id = "eye-llm-judge"
    role = "nominator"
    determinism = "anchored"
    cost = "premium"
    spec = "llm:openai-compatible/chat/completions:temp=0:anchored-recording"

    def __init__(self, policy: dict | None = None, transport=None):
        """政策给出端点/模型/预算；transport 可注入（剧本演员代跑通路，离线自测用）。"""
        if policy is None:
            from . import load_policy
            policy = load_policy()
        self.llm = policy["llm"]
        # 端点来源（RUL eye-endpoint）：先借 runtime 自己的配置约定
        # （SIH_BASE_URL/SIH_MODEL/SIH_API_KEY——run_arm 喂真模型的同一套），
        # 没设才退回本政策件的 endpoint/model。一处配置、两家共用。
        import tomllib as _tomllib
        if os.environ.get("SIH_EYE_OFFLINE") == "1":
            # 隔离开关（D21 附）：夹具/自检套此环境——网络眼（env 与暗格）一律缺席，
            # 测试不烧真钱、不依赖机器私货；缺席闭集兜底，probe 不瘫。
            env_base = env_model = loc_base = loc_model = ""
            env_key = loc_key = ""
        else:
            env_base = os.environ.get("SIH_BASE_URL", "").rstrip("/")
            env_model = os.environ.get("SIH_MODEL", "").strip()
            env_key = os.environ.get("SIH_API_KEY", "")
            loc = Path(__file__).resolve().parent.parent.parent / "eye-secret.local.toml"
            loc_base = loc_model = loc_key = ""
            if loc.is_file():
                try:
                    d = _tomllib.loads(loc.read_text(encoding="utf-8")).get("llm", {})
                    loc_base = str(d.get("base_url", "")).strip().rstrip("/")
                    loc_model = str(d.get("model", "")).strip()
                    loc_key = str(d.get("api_key", "")).strip()
                except Exception:
                    loc_base = loc_model = loc_key = ""
        pol_base = str(self.llm.get("endpoint", "")).strip().rstrip("/")
        pol_model = str(self.llm.get("model", "")).strip()
        self.api_key = ""
        if transport is not None:
            # 注入 transport＝夹具/剧本代跑：不要真端点（录音标 fixture）
            self.base, self.model, self.source = "fixture://scripted", "fixture-actor", "fixture"
        elif env_base and env_model:
            self.base, self.model, self.api_key, self.source = env_base, env_model, env_key, "runtime-env"
        elif loc_base and loc_model:
            self.base, self.model, self.api_key, self.source = loc_base, loc_model, loc_key, "local-file"
        elif pol_base and pol_model:
            self.base, self.model, self.source = pol_base, pol_model, "policy"
        else:
            # 默认无端点（私货端口不入仓）：nominate 时按闭集理由缺席
            self.base, self.model, self.source = "", "", "unconfigured"
        self.calls = 0
        self.tokens = 0
        self.transport = transport or _default_transport

    def _messages(self, query: dict, corpus: list[dict]) -> list[dict]:
        lines = [f"{c['fid']}｜{(c['text'] or '')[:80]}" for c in corpus]
        body = "·".join(x for x in (query.get("label", ""), query.get("gloss", ""),
                                    query.get("claim", "")) if x) or query.get("text", "")
        return [
            {"role": "system", "content": PROMPT_HEAD},
            {"role": "user", "content": f"草稿：{body}\n在册：\n" + "\n".join(lines)},
        ]

    def nominate(self, query: dict, corpus: list[dict]) -> list[dict]:
        cfg = self.llm
        if not self.base:
            raise EyeAbsent("端点未配置")
        if self.calls >= int(cfg["budget_calls"]) or self.tokens >= int(cfg["budget_tokens"]):
            raise EyeAbsent("预算上限")
        raw_response = self.transport(
            f"{self.base}/chat/completions",
            {"Content-Type": "application/json",
             "Authorization": f"Bearer {self.api_key}".rstrip(),
             "x-opencode-session": SESSION_HEADER},
            {"model": self.model, "messages": self._messages(query, corpus),
             "temperature": 0},
            int(cfg["timeout_seconds"]))
        try:
            message = raw_response["choices"][0]["message"]
            raw = message.get("content") or ""
            tokens = int(raw_response.get("usage", {}).get("total_tokens", 0))
        except (KeyError, IndexError, TypeError, ValueError) as e:
            raise EyeRejected("响应不合形") from e
        self.calls += 1
        self.tokens += tokens
        # 模型调用入账：原始响应落录音面（fixture 录音＝剧本演员代跑证，live 录音＝锚）
        rh = response_hash(query_hash(query), raw)
        if query.get("recordings_dir") is not None:
            write_recording({"eye": self.id, "response_hash": rh,
                             "query_hash": query_hash(query),
                             "endpoint": self.base, "model": self.model,
                             "endpoint_source": self.source,
                             "raw": raw, "usage_tokens": tokens,
                             "fixture": self.transport is not _default_transport},
                            query["recordings_dir"])
        noms = self._parse(raw)
        return [{"fid": n["fid"], "score": 1.0, "why": n["why"],
                 "response_hash": rh} for n in noms]

    @staticmethod
    def _parse(raw: str) -> list[dict]:
        """从模型回复里抠 JSON 提名（容许前后杂文）；抠不出 JSON＝拒用。"""
        m = re.search(r"\{.*\}", raw, re.S)
        if not m:
            raise EyeRejected("响应不合形")
        try:
            doc = json.loads(m.group(0))
        except json.JSONDecodeError as e:
            raise EyeRejected("响应不合形") from e
        out = []
        for n in doc.get("nominations", []) if isinstance(doc, dict) else []:
            if isinstance(n, dict) and n.get("fid"):
                out.append({"fid": str(n["fid"]), "why": str(n.get("why", ""))})
        return out
