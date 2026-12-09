"""挂枝：只许挂到父节点声明的承接面；同面唯一；跨面拒（BR2／BR4 等价实现）。

判据是**数据**（`ATTACH_RULES` 规则表），不是散落在 if 里的私设：
  BR2  承接面归属：子卡的 `face` 必须落在父节点声明的 `faces` 里；
  BR4  同面唯一：同一个承接面只许挂一条子卡（重复即拒）；
  BR4x 跨面拒绝：子卡的 `face` 属于别的节点（不是本父声明）→ 拒。

挂完收口跑树不变量（`Tree.validate` → `contract.check_tree`）：根唯一、无环、
`children` 与 `leaf` 互斥。**没有规则表里没写的隐性挂法**——挂不上就拒，
不猜、不兜底、不事后改拓扑。
"""
from __future__ import annotations

from .tree import Tree, TreeError

RULE_FACE = "BR2"
RULE_UNIQUE = "BR4"
RULE_CROSS = "BR4x"

ATTACH_RULES = (
    {"id": RULE_FACE, "name": "承接面归属",
     "rule": "子卡 face 必须 ∈ 父节点声明的 faces", "verdict": "reject-unclaimed-face"},
    {"id": RULE_UNIQUE, "name": "同面唯一",
     "rule": "同一承接面只许挂一条子卡", "verdict": "reject-duplicate-face"},
    {"id": RULE_CROSS, "name": "跨面拒绝",
     "rule": "子卡 face 属于别的节点 → 不挂", "verdict": "reject-cross-face"},
)


def face_owners(tree: Tree) -> dict[str, str]:
    """承接面 id → 声明它的节点 id（一面对一主）。"""
    owners: dict[str, str] = {}
    for node in tree.nodes.values():
        for face in node.faces:
            owners.setdefault(face, node.id)
    return owners


def _face_taken_by(tree: Tree, parent_id: str, face: str) -> str | None:
    for child_id in tree.children_of(parent_id):
        if tree.nodes[child_id].face == face:
            return child_id
    return None


def attach_children(tree: Tree, parent_id: str, children) -> dict:
    """按规则表把一组子卡挂到 `parent_id`；返回收表回执。

    `children` 每项：`{"id", "title", "face", "leaf"?: True}`。逐条判：
    任何一条不合只拒那一条（树不变），其余照挂；最后统一跑一次不变量。
    """
    accepted: list[str] = []
    rejected: list[dict] = []
    if parent_id not in tree.nodes:
        raise TreeError("structure_invalid", f"没有父节点 {parent_id}")
    owners = face_owners(tree)
    parent_faces = set(tree.faces_of(parent_id))
    if tree.nodes[parent_id].leaf:
        # 叶子不能长枝：一条都不挂（children 与 leaf 互斥）。
        return {"ok": False, "accepted": [], "invariant_ok": False,
                "invariant_why": f"父节点 {parent_id} 是叶子，不能长枝",
                "tree_sha": tree.tree_sha(),
                "rejected": [{"child_id": "", "rule": RULE_FACE,
                              "why": f"父节点 {parent_id} 是叶子，不能长枝"}]}

    for i, row in enumerate(children):
        if not isinstance(row, dict) or "id" not in row or "face" not in row:
            rejected.append({"child_id": "", "rule": RULE_FACE,
                             "why": f"children[{i}] 须带 id/face"})
            continue
        child_id = str(row["id"] or "").strip()
        face = str(row["face"] or "").strip()
        title = str(row.get("title") or "").strip()
        if not child_id or not face or not title:
            rejected.append({"child_id": child_id, "rule": RULE_FACE,
                             "why": "子卡的 id／title／face 都得是非空字符串"})
            continue
        if child_id in tree.nodes:
            rejected.append({"child_id": child_id, "rule": RULE_FACE,
                             "why": f"节点 id 已存在: {child_id}"})
            continue
        if face not in parent_faces:
            owner = owners.get(face)
            rule = RULE_CROSS if owner and owner != parent_id else RULE_FACE
            why = (f"承接面 {face} 属于节点 {owner}" if owner
                   else f"父节点 {parent_id} 没声明承接面 {face}")
            rejected.append({"child_id": child_id, "rule": rule, "why": why})
            continue
        taken = _face_taken_by(tree, parent_id, face)
        if taken is not None:
            rejected.append({"child_id": child_id, "rule": RULE_UNIQUE,
                             "why": f"承接面 {face} 已挂 {taken}（同面唯一）"})
            continue
        try:
            tree.add_node(child_id, title, bool(row.get("leaf", True)),
                          face=face, card_id=str(row.get("card_id") or ""))
            tree.add_edge(parent_id, child_id)
        except TreeError as exc:
            rejected.append({"child_id": child_id, "rule": RULE_FACE,
                             "why": exc.detail})
            continue
        accepted.append(child_id)

    try:
        tree.validate()
        invariant_ok, invariant_why = True, ""
    except TreeError as exc:
        invariant_ok, invariant_why = False, exc.detail

    return {
        "ok": not rejected and invariant_ok,
        "accepted": accepted,
        "rejected": rejected,
        "invariant_ok": invariant_ok,
        "invariant_why": invariant_why,
        "tree_sha": tree.tree_sha() if tree.nodes else "",
    }
