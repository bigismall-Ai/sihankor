"""意图树模型：节点／边＋不变量（根唯一、无环、`children` 与 `leaf` 互斥）。

本件只管**结构**，不管语义（语义判据在 `cards`／`validate`）。形状与
`contract.check_tree` 是同一套（`nodes`／`edges`／`root`），差别是这里把校验
拆成**可增量维护**的加法：`add_edge` 当场拒绝坏边（自环、多父、叶子长枝、成环），
收口时 `validate()` 仍跑一遍契约校验——**判据只有一份**，本件不另立。

节点可选元数据（契约只验必填三键，允许多余键）：
    faces     本节点声明的承接面 id（子卡可挂的槽位；`attach` 的唯一锚）
    face      本节点占用的承接面 id（它挂在父节点哪个槽位上）
    card_id   产出该节点的卡 id（追溯用）
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .contract import ContractError, check_tree, tree_sha16


class TreeError(ValueError):
    """树不合法：带契约闭集里的 `reason` 与一句人话 `detail`。"""

    def __init__(self, reason: str, detail: str):
        super().__init__(f"{reason}: {detail}")
        self.reason = reason
        self.detail = detail


@dataclass
class Node:
    id: str
    title: str
    leaf: bool
    faces: tuple[str, ...] = ()
    face: str = ""
    card_id: str = ""

    def to_dict(self) -> dict:
        row = {"id": self.id, "title": self.title, "leaf": self.leaf}
        if self.faces:
            row["faces"] = list(self.faces)
        if self.face:
            row["face"] = self.face
        if self.card_id:
            row["card_id"] = self.card_id
        return row


def _nonempty(value, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise TreeError("structure_invalid", f"{name} 须为非空字符串")
    return value.strip()


@dataclass
class Tree:
    """一棵意图树；根 id 缺省 `root`（唯一根在 `validate()` 里核）。"""

    root_id: str = "root"
    nodes: dict[str, Node] = field(default_factory=dict)
    edges: list[tuple[str, str]] = field(default_factory=list)
    _parent: dict[str, str] = field(default_factory=dict, repr=False)
    _children: dict[str, list[str]] = field(default_factory=dict, repr=False)

    # ── 加法（当场拒绝坏形状） ────────────────────────────────────────────
    def add_node(self, node_id, title, leaf, *, faces=(), face="",
                 card_id="") -> Node:
        nid = _nonempty(node_id, "节点 id")
        if nid in self.nodes:
            raise TreeError("structure_invalid", f"节点 id 重复: {nid}")
        if not isinstance(leaf, bool):
            raise TreeError("structure_invalid", f"节点 {nid} 的 leaf 须为布尔")
        faces = tuple(_nonempty(f, f"节点 {nid} 的承接面") for f in faces)
        if len(set(faces)) != len(faces):
            raise TreeError("structure_invalid",
                            f"节点 {nid} 的承接面重复: {'/'.join(faces)}")
        if face:
            face = _nonempty(face, f"节点 {nid} 的 face")
        node = Node(id=nid, title=_nonempty(title, f"节点 {nid} 的 title"),
                    leaf=leaf, faces=faces, face=face, card_id=card_id)
        self.nodes[nid] = node
        self._children[nid] = []
        return node

    def add_edge(self, parent: str, child: str) -> None:
        for nid in (parent, child):
            if nid not in self.nodes:
                raise TreeError("structure_invalid", f"边引用不存在的节点: {nid}")
        if parent == child:
            raise TreeError("structure_invalid", f"自环: {parent}")
        if child in self._parent:
            raise TreeError(
                "structure_invalid",
                f"节点 {child} 已挂在 {self._parent[child]} 下（不许一条以上入边）")
        if self.nodes[parent].leaf:
            raise TreeError("structure_invalid",
                            f"叶子 {parent} 不能长枝（children 与 leaf 互斥）")
        if child in self._ancestors(parent):
            raise TreeError("structure_invalid",
                            f"成环：{parent} 已是 {child} 的后代")
        self.edges.append((parent, child))
        self._parent[child] = parent
        self._children[parent].append(child)

    # ── 读面 ──────────────────────────────────────────────────────────────
    def children_of(self, node_id: str) -> list[str]:
        return list(self._children.get(node_id, ()))

    def parent_of(self, node_id: str) -> str | None:
        return self._parent.get(node_id)

    def _ancestors(self, node_id: str) -> set[str]:
        out: set[str] = set()
        cur = self._parent.get(node_id)
        while cur is not None:
            out.add(cur)
            cur = self._parent.get(cur)
        return out

    def ancestors_of(self, node_id: str) -> list[str]:
        """从近到远（父、祖父、…）。"""
        out, cur = [], self._parent.get(node_id)
        while cur is not None:
            out.append(cur)
            cur = self._parent.get(cur)
        return out

    def set_title(self, node_id: str, title: str) -> None:
        if node_id not in self.nodes:
            raise TreeError("structure_invalid", f"没有节点 {node_id}")
        self.nodes[node_id].title = _nonempty(title, f"节点 {node_id} 的 title")

    def set_faces(self, node_id: str, faces) -> None:
        if node_id not in self.nodes:
            raise TreeError("structure_invalid", f"没有节点 {node_id}")
        seq = tuple(_nonempty(f, "承接面") for f in faces)
        if len(set(seq)) != len(seq):
            raise TreeError("structure_invalid", "承接面重复")
        self.nodes[node_id].faces = seq

    def faces_of(self, node_id: str) -> tuple[str, ...]:
        return tuple(self.nodes[node_id].faces) if node_id in self.nodes else ()

    # ── 收口校验（判据复用 contract.check_tree） ───────────────────────────
    def validate(self) -> dict:
        if not self.nodes:
            raise TreeError("structure_invalid", "树为空（nodes 须非空）")
        try:
            return check_tree(self.to_dict())
        except ContractError as exc:
            raise TreeError(exc.reason, exc.detail) from exc

    # ── 序列化 ────────────────────────────────────────────────────────────
    def to_dict(self) -> dict:
        return {
            "nodes": [node.to_dict() for node in self.nodes.values()],
            "edges": [{"from": src, "to": dst} for src, dst in self.edges],
            "root": self.root_id,
        }

    @classmethod
    def from_dict(cls, tree: dict) -> "Tree":
        if not isinstance(tree, dict):
            raise TreeError("structure_invalid",
                            f"树须为对象，实得 {type(tree).__name__}")
        nodes = tree.get("nodes")
        edges = tree.get("edges")
        if not isinstance(nodes, list) or not isinstance(edges, list):
            raise TreeError("structure_invalid", "树须带 nodes/edges 列表")
        root = tree.get("root")
        if root is not None and not isinstance(root, str):
            raise TreeError("structure_invalid", "tree.root 须为字符串")
        hint = root if isinstance(root, str) and root.strip() else ""
        tree_obj = cls(root_id=hint or "root")
        for i, row in enumerate(nodes):
            if not isinstance(row, dict):
                raise TreeError("structure_invalid", f"nodes[{i}] 须为对象")
            for key in ("id", "title", "leaf"):
                if key not in row:
                    raise TreeError("structure_invalid",
                                    f"nodes[{i}] 缺字段 {key}")
            tree_obj.add_node(row["id"], row["title"], row["leaf"],
                              faces=row.get("faces") or (),
                              face=row.get("face") or "",
                              card_id=row.get("card_id") or "")
        for i, edge in enumerate(edges):
            if not isinstance(edge, dict) or "from" not in edge or "to" not in edge:
                raise TreeError("structure_invalid",
                                f"edges[{i}] 须为 {{from,to}}")
            tree_obj.add_edge(edge["from"], edge["to"])
        # 契约推出来的根：有提示就核一致，没提示就以实际根为准。
        parents = set(tree_obj._parent)
        roots = [nid for nid in tree_obj.nodes if nid not in parents]
        if len(roots) == 1:
            if hint and hint != roots[0]:
                raise TreeError(
                    "structure_invalid",
                    f"tree.root={hint!r} 与入边推出的根 {roots[0]!r} 不一致")
            tree_obj.root_id = roots[0]
        tree_obj.validate()
        return tree_obj

    def tree_sha(self) -> str:
        return tree_sha16(self.to_dict())

    def __len__(self) -> int:
        return len(self.nodes)
