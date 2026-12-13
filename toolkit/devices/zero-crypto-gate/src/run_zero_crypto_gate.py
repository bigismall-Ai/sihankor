#!/usr/bin/env python3
"""Run the Z7 five-layer zero-cryptography gate from frozen manifests and artifact inventory.

本件＝「零密码学闸」设备（zero-crypto-gate）的**跑批入口**；判据实现在同设备的
``zero_crypto_gate``（**包内模块**——同设备内互相 import 不算设备间引用）。
三份冻结清单随设备走在本件旁边（键表里各有键：目标清单／依赖清单／产物清单）。
"""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from pathlib import Path
from typing import Any, Sequence
import desk_wake as _wake

from zero_crypto_gate import (
    GateConfigError,
    LAYER_ORDER,
    load_gate_config,
    run_layered_gate,
)

#: 本设备的 src 目录（三份冻结清单随件走，键表里另有三个件级键）。
SRC_DIR = _wake.path_join('zero_crypto_gate_src')


def _print_json(payload: Any) -> None:
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--target-manifest",
        type=Path,
        default=SRC_DIR / "zero_crypto_targets.json",
        help="explicit Z7 target manifest (default: the frozen target list shipped with this device)",
    )
    parser.add_argument(
        "--dependency-list",
        type=Path,
        default=SRC_DIR / "zero_crypto_dependencies.json",
        help="explicit Z7 dependency list (default: the frozen dependency list shipped with this device)",
    )
    parser.add_argument(
        "--artifact-inventory",
        type=Path,
        default=None,
        help="frozen schema/golden inventory (default with the default target manifest: the frozen inventory shipped with this device)",
    )
    parser.add_argument(
        "--target-id",
        action="append",
        default=[],
        help="run only this declared target id; may be repeated",
    )
    args = parser.parse_args(argv)
    try:
        artifact_inventory = args.artifact_inventory
        if artifact_inventory is None and args.target_manifest.resolve() == (SRC_DIR / "zero_crypto_targets.json").resolve():
            artifact_inventory = SRC_DIR / "zero_crypto_artifact_inventory.json"
        config = load_gate_config(
            args.target_manifest,
            args.dependency_list,
            artifact_inventory,
        )
        if args.target_id:
            known = {target.id for target in config.targets}
            unknown = sorted(set(args.target_id) - known)
            if unknown:
                raise GateConfigError(f"unknown target ids: {unknown}", "Z7_MANIFEST_INVALID")
            selected = set(args.target_id)
            config = replace(
                config,
                targets=tuple(target for target in config.targets if target.id in selected),
            )
        result = run_layered_gate(config)
    except GateConfigError as exc:
        _print_json(
            {
                "tool": "run-zero-crypto-gate",
                "schema_version": "z7-gate-result/v1",
                "status": "error",
                "ok": False,
                "reason_code": exc.reason_code,
                "sha_mode": "forbidden",
                "digest_mode": "forbidden",
                "layer_order": list(LAYER_ORDER),
                "layers": [],
                "counts": {},
                "findings": [],
                "detail": str(exc),
            }
        )
        return 2
    _print_json(result.to_dict())
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
