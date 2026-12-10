"""eye-scripted-judge——提名者·剧本演员（nominator）：按「同构跨域」规则提名。

role=nominator／determinism=deterministic／cost=free；落点 py/eyes/scripted.py。
规则住数据件 tests/fixtures/eyes/scripted-rules.toml（键 file_py_eyes_scripted_rules_toml，
按键取、不按 __file__ 同级拼——正则 pattern 命中查询文本
→ 提名 fid＋why），代码零私设规则；提名的 fid 必须在册（越册＝该眼拒用，插座执法）。
剧本演员＝确定性替身：演示与自测「提名通路」的机制，不装聪明（同 runtime
providers 的 scripted-writer 口径）。
"""
from __future__ import annotations

import re
import tomllib
from pathlib import Path

import desk_wake as _wake

RULES_PATH = _wake.path('file_py_eyes_scripted_rules_toml')


def load_rules(path: Path = RULES_PATH) -> list[dict]:
    """读剧本规则（数据件）：pattern 须可编译、fid 须非空；坏规则＝拒载。"""
    if not path.is_file():
        return []
    doc = tomllib.loads(path.read_text(encoding="utf-8"))
    rules = []
    for r in doc.get("rule", []):
        if not str(r.get("pattern", "")).strip() or not str(r.get("fid", "")).strip():
            raise ValueError(f"剧本规则缺 pattern/fid：{r}")
        rules.append({"pattern": re.compile(r["pattern"]), "fid": str(r["fid"]),
                      "why": str(r.get("why", ""))})
    return rules


class ScriptedJudge:
    id = "eye-scripted-judge"
    role = "nominator"
    determinism = "deterministic"
    cost = "free"
    spec = "scripted:rules=fixtures/scripted-rules.toml:regex→fid"

    def __init__(self, rules: list[dict] | None = None):
        self.rules = load_rules() if rules is None else rules

    def nominate(self, query: dict, corpus: list[dict]) -> list[dict]:
        """按剧本规则提名：pattern 命中查询文本（label＋gloss＋claim 拼串）→ 提名 fid。"""
        text = "·".join(x for x in (query.get("label", ""), query.get("gloss", ""),
                                    query.get("claim", ""), query.get("text", "")) if x)
        out: list[dict] = []
        seen: set[str] = set()
        for r in self.rules:
            if r["fid"] in seen or not r["pattern"].search(text):
                continue
            seen.add(r["fid"])
            out.append({"fid": r["fid"], "score": 1.0, "why": r["why"]})
        return out
