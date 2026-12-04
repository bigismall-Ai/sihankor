#!/usr/bin/env python3
"""Z1 上下文闭集批证据包现算（内容类 E1）。

用法：
  python3 experiments/rigs/z1-ctxslots/pack.py snapshot <out.json> --root <基线检出>
  python3 experiments/rigs/z1-ctxslots/pack.py build <before.json> <包名>

签名仍走 py/signoff.py sign；本脚本只读模型与法源，不改法源件。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
MAIN_ROOT = HERE.parents[3]


def load_device(root: Path):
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
                print("usage: snapshot <out.json> --root <dir>")
                return 2
            root = Path(argv[3]).resolve()
        signoff = load_device(root)
        snap = signoff.repo_snapshot()
        snap["terms"] = sorted(snap["terms"])
        Path(argv[1]).write_text(json.dumps(snap, ensure_ascii=False, sort_keys=True),
                                 encoding="utf-8")
        print(json.dumps({"root": str(root), "facts": len(snap["facts"])},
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
                          "changes": [c["fact_id"] for c in packet["changes"]],
                          "path": str(path)}, ensure_ascii=False, indent=2))
        return 0
    print("usage: pack.py snapshot <out.json> --root <dir> | pack.py build <before.json> <name>")
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
