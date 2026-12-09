#!/usr/bin/env python3
"""Consumption-time gate for the v009 IMMUTABLE manifest.

Reopens the manifest through the shared single-fd identity reader, recomputes
all measured identities and the unified governance SHA, and compares them with
the external post-apply receipt before allowing consumption.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from post_apply_identity_receipt import ROOT, verify_receipt


def verify_consumption(root: Path, bindings_path: Path, registrar_path: Path, receipt_path: Path):
    return verify_receipt(root, bindings_path, registrar_path, receipt_path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--bindings", type=Path, required=True)
    parser.add_argument("--registrar-record", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args(argv)
    result, exit_code = verify_consumption(args.root, args.bindings, args.registrar_record, args.receipt)
    print(json.dumps({
        "tool": "consumption_gate",
        "status": result["status"],
        "error_count": len(result["errors"]),
        "checks": result["checks"],
        "errors": result["errors"],
    }, sort_keys=True))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
