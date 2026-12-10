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

#: 规则件的登记键（位置一律按键取；本件不存位置串）。
RULES_KEY = 'file_py_eyes_scripted_rules_toml'


class ScriptedRulesError(RuntimeError):
    """剧本规则件不在盘／读不了（失败关闭）。

    为什么不许静默当空：缺件当空 ⇒ 提名面全空，而「没提名」与「没规则」在读数上分不开，
    测试照过（本线出过实锤：搬家后键位没跟上）。缺件必须红，空规则才是空。
    """


def load_rules(path=None) -> list[dict]:
    """读剧本规则（数据件）：pattern 须可编译、fid 须非空；坏规则＝拒载。

    规则件**不在盘或读不了 ⇒ 明拒**（抛 :class:`ScriptedRulesError`；提示只说登记键，
    不写位置串——位置只经键表取）。件在盘但确实没有规则 ⇒ 照旧返回空。
    """
    target = _wake.path(RULES_KEY) if path is None else Path(path)
    try:
        text = target.read_text(encoding="utf-8")
    except OSError as exc:
        raise ScriptedRulesError(
            f"剧本规则件读不了（登记键 {RULES_KEY}）：{exc.strerror or exc}"
            "——缺件不许静默当空（提名面会变全空而看着没事）") from exc
    except UnicodeDecodeError as exc:
        raise ScriptedRulesError(
            f"剧本规则件不是 UTF-8 文本（登记键 {RULES_KEY}）：{exc}") from exc
    try:
        doc = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ScriptedRulesError(
            f"剧本规则件不是合法 TOML（登记键 {RULES_KEY}）：{exc}") from exc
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
