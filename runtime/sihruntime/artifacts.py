"""内容寻址物件库（artifact store）。

账本只记引用（EVI-03 口径：状态只存引用），大块内容（文件原文、补丁、测试输出）
按 sha16(规范 JSON) 命名落在本会话的 artifacts/ 下。取件时重算哈希，对不上即红。
"""
from __future__ import annotations

import json
from pathlib import Path

from .canon import canonical_json, sha16


class ArtifactError(Exception):
    pass


class Artifacts:
    def __init__(self, root: Path):
        self.root = Path(root)

    def put(self, obj) -> str:
        body = canonical_json(obj)
        digest = sha16(body)
        path = self.root / f"{digest}.json"
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8")
        return digest

    def get(self, digest: str):
        path = self.root / f"{digest}.json"
        if not path.exists():
            raise ArtifactError(f"物件不存在：{digest}")
        obj = json.loads(path.read_text(encoding="utf-8"))
        if sha16(canonical_json(obj)) != digest:
            raise ArtifactError(f"物件哈希不符：{digest}")
        return obj
