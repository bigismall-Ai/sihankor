#!/usr/bin/env python3
"""I2b 批证据包现算 + 代签尝试（内容类 E1）。

用法：
  1) 取基线快照（任意 git 检出，缺省＝本仓根）：
        python3 experiments/rigs/i2b-evidence/pack.py snapshot <out.json> [--root <基线工作树>]
  2) 在**施工工作树**（本批已提交的 HEAD）现算证据包并落包仓：
        python3 experiments/rigs/i2b-evidence/pack.py build <before.json> <name>

  签名仍走设备本体：py/signoff.py sign <ph> --delegate … --actor …。

注意：快照与模型身份由被取眼的那个工作树的 py/ 现算（`ROOT` 由模块文件位置定），
所以 snapshot 的 --root 必须指向基线检出（不带本批改动），否则 before==after、变更面为空。
本脚本只读模型与法源，不写任何法源件。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
MAIN_ROOT = HERE.parents[3]


def load_device(root: Path):
    """按 root 的 py/ 装载 signoff（模块内 ROOT 由其文件位置定，换 root 即换世界）。"""
    sys.path.insert(0, str(root / "py"))
    for mod in ("signoff", "tide_poc", "probe", "eyes"):
        sys.modules.pop(mod, None)
    import signoff  # noqa: PLC0415
    return signoff


def main(argv: list[str]) -> int:
    if argv[:1] == ["snapshot"] and len(argv) in (2, 4):
        root = MAIN_ROOT
        if len(argv) == 4:
            if argv[2] != "--root":
                print("usage: snapshot <out.json> [--root <dir>]")
                return 2
            root = Path(argv[3]).resolve()
        signoff = load_device(root)
        snap = signoff.repo_snapshot()
        snap["terms"] = sorted(snap["terms"])
        Path(argv[1]).write_text(json.dumps(snap, ensure_ascii=False, sort_keys=True),
                                 encoding="utf-8")
        print(json.dumps({"root": str(root), "facts": len(snap["facts"]),
                          "CTX-19": snap["facts"]["CTX-19"]["identity"]},
                         ensure_ascii=False))
        return 0
    if argv[:1] == ["build"] and len(argv) == 3:
        signoff = load_device(MAIN_ROOT)
        before = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
        before["terms"] = set(before.get("terms") or [])
        after = signoff.repo_snapshot()
        pol = signoff.load_policy()
        cls = signoff.classify(before, after, pol)
        packet = signoff.build_evidence_pack(before, after, cls, pol,
                                             rebases=signoff._load_rebases())
        ph = signoff._evidence_hash(packet["policy"], packet["tier"],
                                    packet["disposition"], packet["basis"],
                                    packet["changes"], packet["evidence"]["digest"])
        packet["packet_hash"] = ph
        path = signoff.write_evidence_packet(packet, argv[2], pol)
        print(json.dumps({"tier": packet["tier"],
                          "disposition": packet["disposition"],
                          "packet_hash": ph,
                          "digest": packet["evidence"]["digest"],
                          "missing": packet["evidence"]["missing"],
                          "items": {k: bool(v.get("ok")) for k, v in
                                    packet["evidence"]["items"].items()},
                          "changes": [c["fact_id"] for c in packet["changes"]][:24],
                          "path": str(path)}, ensure_ascii=False, indent=2))
        return 0
    print("usage: pack.py snapshot <out.json> [--root <dir>] | pack.py build <before.json> <name>")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
