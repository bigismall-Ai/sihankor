"""模型端口（provider）——代理的「大脑」可替换。

统一接口：complete(request) → response
  request  = {"agent","charter","task","turn","history","tools"}
  response = {"action":"tool","tool","args","say","usage","unc"}
           | {"action":"final","text","verdict","usage","unc"}

本文件自带两个确定性的「剧本演员」（scripted-writer / scripted-verifier）：
不接网、不花钱、每次跑一样——用来演示和自测机制。
真模型走 openai-compatible 端口（OpenAI 兼容的 /chat/completions，DeepSeek／vLLM 都行）。

纪律：模型回复一律录进账本（model.responded 带 response_hash）。
所谓「重放」＝读录好的回复，不是重新问模型——LLM 本质不确定，别承诺做不到的事。
"""
from __future__ import annotations

import json
import re
import urllib.request

TOOL_SCHEMAS = {
    "read_file": {
        "description": "读工作目录里的文本文件；大文件请用 start/end 只读相关行（1 起始，end 含）",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "start": {"type": "integer", "description": "起始行（含）"},
                "end": {"type": "integer", "description": "结束行（含）"},
            },
            "required": ["path"],
        },
    },
    "search": {
        "description": "在工作目录里按字面找词",
        "parameters": {
            "type": "object",
            "properties": {
                "pattern": {"type": "string"},
                "glob": {"type": "string"},
            },
            "required": ["pattern"],
        },
    },
    "propose_patch": {
        "description": "生成补丁预览。优先用 old/new 做唯一片段替换（old 必须在文件里恰好出现一次）；也可以给 new_content 整文件重写。",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "old": {"type": "string", "description": "文件里原样的旧片段（必须唯一）"},
                "new": {"type": "string", "description": "替换成的新片段"},
                "new_content": {"type": "string", "description": "整文件新内容（与 old/new 二选一）"},
            },
            "required": ["path"],
        },
    },
    "run_tests": {
        "description": "在工作目录跑测试",
        "parameters": {"type": "object", "properties": {}},
    },
    "report_verdict": {
        "description": "验收员提交结构化判定（只许 pass/fail/unknown）",
        "parameters": {
            "type": "object",
            "properties": {
                "verdict": {"type": "string", "enum": ["pass", "fail", "unknown"]},
                "reason": {"type": "string"},
            },
            "required": ["verdict"],
        },
    },
}


class ProviderError(Exception):
    pass


def _tool(tool: str, args: dict, say: str = "", tokens: int = 120, unc: float = 0.1) -> dict:
    return {"action": "tool", "tool": tool, "args": args, "say": say,
            "usage": {"tokens": tokens}, "unc": unc}


def _final(text: str, verdict: str | None = None, tokens: int = 80, unc: float = 0.1) -> dict:
    response = {"action": "final", "text": text, "usage": {"tokens": tokens}, "unc": unc}
    if verdict is None:
        match = re.search(r"verdict\s*[=:：]\s*(pass|fail|unknown)", text or "", re.I)
        if match:
            verdict = match.group(1).lower()
    if verdict is not None:
        response["verdict"] = verdict
    return response


def _result_for_model(tool: str, result: dict) -> dict:
    """喂回模型的工具结果：该给原文的给原文，该省的省（比如补丁不回灌整文件）。"""
    if tool == "read_file":
        text = result.get("text") or ""
        clipped = len(text) > 20000
        return {"path": result.get("path"),
                "text": (text[:20000] + "\n…（已截断；用 start/end 读指定行）") if clipped else text,
                "sha": result.get("sha"),
                "total_lines": result.get("total_lines"),
                "ranged": result.get("ranged", False),
                "clipped": clipped}
    if tool == "propose_patch":
        return {k: result.get(k) for k in
                ("path", "kind", "changed", "old_sha", "new_sha", "diff")}
    if tool == "apply_patch":
        return {k: result.get(k) for k in ("path", "applied", "new_sha", "kind")}
    if tool == "run_tests":
        return {k: result.get(k) for k in ("passed", "returncode", "summary")}
    if tool == "report_verdict":
        return {k: result.get(k) for k in ("verdict", "reason")}
    if tool == "git_status":
        return result
    if tool == "git_diff":
        return {"diff": (result.get("diff") or "")[:8000], "empty": result.get("empty")}
    return result


class ScriptedWriter:
    """剧本写手：读两个文件 → 找到 a - b → 提补丁 → 收工。

    它真的看了文件内容才动手（不是背台词），但没有语言理解能力——
    演示的是「机制」，不是「聪明」。
    """

    name = "scripted-writer@1"

    def complete(self, request: dict) -> dict:
        history = request.get("history", [])
        reads = [h for h in history if h["tool"] == "read_file"]
        paths = [h["args"].get("path") for h in reads]

        if "calc.py" not in paths:
            return _tool("read_file", {"path": "calc.py"}, "先看实现")
        if "test_calc.py" not in paths:
            return _tool("read_file", {"path": "test_calc.py"}, "再看测试")

        calc = next(h["result"] for h in reads if h["args"].get("path") == "calc.py")
        text = calc.get("text", "")
        if "return a - b" not in text:
            return _final("没找到已知的 a - b 写法，交回人工。")
        new_content = re.sub(r"return a - b.*", "return a + b", text, count=1)
        if not any(h["tool"] == "propose_patch" for h in history):
            return _tool("propose_patch", {"path": "calc.py", "new_content": new_content},
                         "补丁写好了，请审批")
        return _final("已提出补丁：把减法改成加法。")


class ScriptedVerifier:
    """剧本验收员：只跑测试，按返回码给三值判定（pass/fail）。"""

    name = "scripted-verifier@1"

    def complete(self, request: dict) -> dict:
        history = request.get("history", [])
        runs = [h for h in history if h["tool"] == "run_tests"]
        if not runs:
            return _tool("run_tests", {}, "先跑测试")
        result = runs[-1]["result"]
        if result.get("passed"):
            return _final("测试全过。", verdict="pass", tokens=60)
        return _final("测试没过。", verdict="fail", tokens=60)


class ScriptedSelf:
    """B 臂专用：同一个代理既写又验（自证不拦，用来量「没有独立验收」的代价）。"""

    name = "scripted-self@1"

    def complete(self, request: dict) -> dict:
        history = request.get("history", [])
        step = request.get("step", "")
        if step == "verify":
            runs = [h for h in history if h["tool"] == "run_tests"]
            if not runs:
                return _tool("run_tests", {}, "自己跑一下测试")
            passed = runs[-1]["result"].get("passed")
            return _final("自己验过了。", verdict="pass" if passed else "fail", tokens=60)

        reads = [h for h in history if h["tool"] == "read_file"]
        paths = [h["args"].get("path") for h in reads]
        if "calc.py" not in paths:
            return _tool("read_file", {"path": "calc.py"}, "先看实现")
        if "test_calc.py" not in paths:
            return _tool("read_file", {"path": "test_calc.py"}, "再看测试")
        calc = next(h["result"] for h in reads if h["args"].get("path") == "calc.py")
        text = calc.get("text", "")
        if "return a - b" not in text:
            return _final("没找到已知写法，交回人工。")
        new_content = re.sub(r"return a - b.*", "return a + b", text, count=1)
        if not any(h["tool"] == "propose_patch" for h in history):
            return _tool("propose_patch", {"path": "calc.py", "new_content": new_content},
                         "补丁写好了")
        return _final("已提出补丁。")


# ---------------------------------------------------------------------------
# 真模型端口：OpenAI 兼容 /chat/completions（DeepSeek、vLLM、OpenAI 都通）
# ---------------------------------------------------------------------------
def _http_json(url: str, headers: dict, payload: dict, timeout: int = 120) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"User-Agent": "sih-runtime/0.2", **headers}
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


class OpenAICompatible:
    """最小适配器：请求/响应映射可注入 transport，便于离线自测。"""

    name = "openai-compatible@1"

    def __init__(self, base_url: str, api_key: str, model: str, transport=None,
                 session: str = "sih"):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.session = session
        self.transport = transport or _http_json

    def _tool_specs(self, allowed: list[str]) -> list[dict]:
        specs = []
        for name in allowed:
            schema = TOOL_SCHEMAS.get(name)
            if schema is None:
                continue
            specs.append({
                "type": "function",
                "function": {"name": name, **schema},
            })
        return specs

    def complete(self, request: dict) -> dict:
        history = request.get("history", [])
        messages = [
            {"role": "system", "content": request.get("charter", "")},
            {"role": "user", "content": request.get("task", "")},
        ]
        # 把工具调用历史按 OpenAI 的工具消息形喂回去——模型必须看见真实结果，
        # 不能只给它哈希（否则它会反复读同一个文件）。
        for idx, item in enumerate(history[-20:]):
            call_id = f"call_{idx}"
            messages.append({
                "role": "assistant",
                "content": "",
                "tool_calls": [{
                    "id": call_id,
                    "type": "function",
                    "function": {
                        "name": item["tool"],
                        "arguments": json.dumps(item.get("args", {}), ensure_ascii=False),
                    },
                }],
            })
            messages.append({
                "role": "tool",
                "tool_call_id": call_id,
                "content": json.dumps(_result_for_model(item["tool"], item.get("result", {})),
                                      ensure_ascii=False),
            })
        if (request.get("agent") in ("verifier", "writer_self") and history
                and history[-1]["tool"] == "run_tests"):
            messages.append({
                "role": "user",
                "content": "测试已经跑完。现在必须调用 report_verdict(verdict=\"pass\" 或 "
                           "\"fail\", reason=\"...\")，不要再读文件。",
            })
        # 分阶段钉死行为：B 臂的同一个人既写又验，最容易在「调查阶段」抢跑去跑测试，
        # 结果把「补丁还没落盘」的失败当成验收失败，越查越乱。
        step = request.get("step", "")
        if step == "investigate":
            messages.append({
                "role": "user",
                "content": "【阶段】现在只做调查与提补丁：不要跑测试、不要落盘；"
                           "propose_patch 之后立即 final。",
            })
        elif step == "verify":
            messages.append({
                "role": "user",
                "content": "【阶段】现在是验收：跑 run_tests，然后必须调用 report_verdict；"
                           "不要改文件、不要再提补丁。",
            })
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
        }
        specs = self._tool_specs(request.get("tools", []))
        if specs:
            payload["tools"] = specs
            payload["tool_choice"] = "auto"
        raw = self.transport(
            f"{self.base_url}/chat/completions",
            {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
                "x-opencode-session": request.get("session") or self.session,
            },
            payload,
        )
        try:
            message = raw["choices"][0]["message"]
        except (KeyError, IndexError) as exc:
            raise ProviderError(f"模型回复形状不对：{raw}") from exc
        usage = {"tokens": int(raw.get("usage", {}).get("total_tokens", 0))}
        calls = message.get("tool_calls") or []
        if calls:
            fn = calls[0]["function"]
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError as exc:
                raise ProviderError(f"工具参数不是 JSON：{fn.get('arguments')}") from exc
            return _tool(fn["name"], args, say=message.get("content") or "",
                         tokens=usage["tokens"], unc=0.2)
        return _final(message.get("content") or "", tokens=usage["tokens"], unc=0.2)


PROVIDERS = {
    "scripted-writer": ScriptedWriter,
    "scripted-verifier": ScriptedVerifier,
    "scripted-self": ScriptedSelf,
}


def make_provider(name: str, **options):
    if name in PROVIDERS:
        return PROVIDERS[name]()
    if name == "openai-compatible":
        return OpenAICompatible(**options)
    raise ProviderError(f"未知模型端口：{name}")
