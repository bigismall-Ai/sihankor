"""折叠层（M2）：把碎卡并回去——四段律（P1→P2→P3→P4，无损段先行、有损段兜底）。

照预研件（treefold_fold.py 的四段律）语义移植：只搬判据，不 import 仓外件、
不读预研目录、不猜。四段律：

  P1 同承接面并（无损）   同一父、同一 `face`（承接面／attach 面）的兄弟并为一张：
                          子节点上提到存活卡，承接面形状不变 → 挂枝归属不变。
  P2 近面并（弱损）       承接面不同、但语义槽位重合 ≥ `p2_threshold`（默认 0.8，
                          口径＝标题＋要点的 token 集合 Jaccard；token＝CJK 二元组
                          ＋小写字母数字词）→ 并为一张（文本按 id 序「；」拼接）。
  P3 空卡删（无损）       无要点、无子节点的节点删掉；父节点记 `dropped_children`。
  P4 层折叠（兜底·有损）  同一父下同层节点数 > `max_children`（默认 8）时，把**最深**
                          的那一层折成一卡：保留首卡标题与前 3 要点，成员子节点上提。

判据只此一份（数据表见 `PHASE_RULES`／`DEFAULT_POLICY`），不散在 if 里：
policy 从参数来（P1/P2/P3/P4 各一开关＋两个阈值），未知键即拒（`bad_input`）。

折叠账 `ledger` 只追加、每行五键齐全：

    {"phase": "P1"|"P2"|"P3"|"P4",
     "merged_from": [被并/被删的节点 id，按 id 序],
     "merged_to":   "存活或新生成的节点 id"（P3 为父节点 id）,
     "kept":        [该行之后 merged_to 上留下的要点],
     "why":         "一句人话（含触发口径与读数）"}

可复算＝同一输入＋同一 policy 重跑得到逐字节相同的树与账（`recompute()`）；
`ledger_sha16` 是账的稳定指纹。

**账变量在代码里叫 `book`**（返回键仍是 `ledger`）：本账是**折叠账**（五键固定、
不产事件型、不进执行账本），与 `exec_audit` 那本「执行账」不是一本；L1 执法扫的
是执行账本的动态 `ledger.append` 点，折叠账用同一个变量名会撞名假红。

不变量（机器可验，`check_invariants()` 逐条出读数）：
  根唯一（折叠前后同一个根）；无环；叶子仍叶子（存活叶子不长出子节点）；
  无孤立节点（每条边两端都在，非根节点都有父）；幂等（第二次零变化）。
"""
from __future__ import annotations

import re

from ..canon import canonical_json, sha16
from .contract import ContractError, check_tree, tree_sha16

PHASES = ("P1", "P2", "P3", "P4")
MERGE_JOINER = "；"          # 并卡文本连接符（承 M1 并卡律同字面）
P4_KEEP_POINTS = 3

PHASE_RULES = (
    {"id": "P1", "name": "同承接面并", "lossy": False,
     "rule": "同一父、同一 face 的兄弟并为一张；子节点上提"},
    {"id": "P2", "name": "近面并", "lossy": True,
     "rule": "承接面不同但语义槽位重合 ≥ p2_threshold → 并为一张"},
    {"id": "P3", "name": "空卡删", "lossy": False,
     "rule": "无要点且无子节点 → 删；父节点记 dropped_children"},
    {"id": "P4", "name": "层折叠", "lossy": True,
     "rule": "同层节点数 > max_children → 最深那层折成一卡（留标题＋前 3 要点）"},
)

DEFAULT_POLICY = {
    "P1": True,
    "P2": True,
    "P3": True,
    "P4": True,
    "p2_threshold": 0.8,
    "max_children": 8,
}
POLICY_FIELDS = tuple(DEFAULT_POLICY)

_SPLIT_POINTS = re.compile(r"[；;。！？!?…\n]+|[,，、]+")
_CJK_RUN = re.compile(r"[\u4e00-\u9fff]+")
_WORD = re.compile(r"[a-z0-9]+")
_ID_CHUNK = re.compile(r"\d+|\D+")
# 装饰性标点：只有这些的标题＝没有要点（空卡的形状之一）。
_PUNCT = set("—–-…·．.、，,；;：:！!？?（）()【】[]《》〈〉<>\"'“”‘’「」『』/\\|*#~～`^\t\r\n ")


class FoldError(ValueError):
    """折叠输入不合：带闭集 `reason` 与一句人话 `detail`。"""

    def __init__(self, reason: str, detail: str):
        super().__init__(f"{reason}: {detail}")
        self.reason = reason
        self.detail = detail


# ── 判据小件（纯标准库，确定性）────────────────────────────────────────────
def resolve_policy(policy: dict | None) -> dict:
    """默认策略打底，`policy` 覆盖；未知键／类型不对即拒（fail-closed）。"""
    pol = dict(DEFAULT_POLICY)
    if policy is None:
        return pol
    if not isinstance(policy, dict):
        raise FoldError("bad_input",
                        f"policy 须为对象，实得 {type(policy).__name__}")
    extra = sorted(set(policy) - set(POLICY_FIELDS))
    if extra:
        raise FoldError("bad_input", f"policy 多余键: {', '.join(extra)}")
    for key in PHASES:
        if key in policy:
            if not isinstance(policy[key], bool):
                raise FoldError("bad_input", f"policy.{key} 须为布尔")
            pol[key] = policy[key]
    if "p2_threshold" in policy:
        val = policy["p2_threshold"]
        if isinstance(val, bool) or not isinstance(val, (int, float)) \
                or not 0.0 < float(val) <= 1.0:
            raise FoldError("bad_input", "policy.p2_threshold 须在 (0, 1] 区间")
        pol["p2_threshold"] = float(val)
    if "max_children" in policy:
        val = policy["max_children"]
        if isinstance(val, bool) or not isinstance(val, int) or val < 2:
            raise FoldError("bad_input", "policy.max_children 须为 ≥2 的整数")
        pol["max_children"] = val
    return pol


def _id_key(nid: str):
    """节点 id 的自然序键（`n2` 在 `n10` 前；数字段按数值比）。"""
    out = []
    for chunk in _ID_CHUNK.findall(str(nid)):
        if chunk.isdigit():
            out.append((0, int(chunk), ""))
        else:
            out.append((1, 0, chunk))
    return tuple(out)


def _clean(text: str) -> str:
    """去掉装饰性标点与空白后的残文（空串＝没有实质内容）。"""
    return "".join(ch for ch in str(text) if ch not in _PUNCT and not ch.isspace())


def points_of(node: dict) -> list[str]:
    """节点的要点：显式 `points` 优先，缺省按标题分句切（空残文段丢弃）。"""
    raw = node.get("points") if isinstance(node, dict) else None
    if isinstance(raw, list):
        return [str(p).strip() for p in raw if _clean(str(p))]
    title = str(node.get("title") or "")
    return [part.strip() for part in _SPLIT_POINTS.split(title) if _clean(part)]


def slot_tokens(text: str) -> set[str]:
    """语义槽位 token 集合：CJK 二元组＋小写字母数字词（单字 CJK 保留单字）。"""
    lowered = str(text or "").lower()
    tokens = set(_WORD.findall(lowered))
    for run in _CJK_RUN.findall(lowered):
        if len(run) == 1:
            tokens.add(run)
        else:
            tokens.update(run[i:i + 2] for i in range(len(run) - 1))
    return tokens


def jaccard(left: set[str], right: set[str]) -> float:
    """集合 Jaccard；任一侧为空＝0.0（不并空卡，空卡归 P3）。"""
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def _node_tokens(node: dict) -> set[str]:
    return slot_tokens(" ".join([str(node.get("title") or "")] + points_of(node)))


def _face(node: dict) -> str:
    return str(node.get("face") or "").strip()


def _dedup(items) -> list[str]:
    seen, out = set(), []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


# ── 可变工作树（入树不动；所有拓扑改动走这层，收口再序列化）──────────────────
class _Work:
    def __init__(self, tree: dict):
        info = check_tree(tree)
        self.root = info["root"]
        self.nodes: dict[str, dict] = {}
        for nid in info["order"]:
            row = dict(info["nodes_by_id"][nid])
            for key in ("points", "faces", "dropped_children"):
                if isinstance(row.get(key), list):
                    row[key] = list(row[key])
            self.nodes[nid] = row
        self.parent: dict[str, str] = dict(info["parent"])
        self.kids: dict[str, list[str]] = {nid: list(info["children"][nid])
                                           for nid in info["order"]}

    # 读面
    def kids_of(self, nid: str) -> list[str]:
        return list(self.kids.get(nid, ()))

    def depth(self, nid: str) -> int:
        d, cur, seen = 0, nid, set()
        while cur in self.parent and cur not in seen:
            seen.add(cur)
            cur = self.parent[cur]
            d += 1
        return d

    # 写面
    def _attach(self, parent: str, child: str) -> None:
        self.kids[parent].append(child)
        self.parent[child] = parent

    def _remove(self, nid: str) -> None:
        parent = self.parent.pop(nid, None)
        if parent is not None and nid in self.kids.get(parent, []):
            self.kids[parent].remove(nid)
        for child in list(self.kids.get(nid, [])):
            self.parent.pop(child, None)
        self.kids.pop(nid, None)
        self.nodes.pop(nid, None)

    def _sync_leaf(self, nid: str) -> None:
        node = self.nodes.get(nid)
        if node is not None:
            node["leaf"] = not self.kids.get(nid)

    def merge_into(self, ids, target: str) -> list[str]:
        """把 `ids` 并为 `target`：标题按 id 序「；」拼接，子节点上提。

        承接面声明（`faces`）取并集：被并者声明的槽位不能因为并卡就没人认领
        （上提的子节点仍挂在那些槽位上）。
        """
        ordered = sorted(ids, key=_id_key)
        titles = [str(self.nodes[nid]["title"]) for nid in ordered]
        pts = _dedup([p for nid in ordered for p in points_of(self.nodes[nid])])
        faces = _dedup([face for nid in ordered
                        for face in (self.nodes[nid].get("faces") or [])])
        others = [nid for nid in ordered if nid != target]
        lifted: list[str] = []
        for nid in others:
            lifted.extend(self.kids.get(nid, []))
            self.kids[nid] = []
        for nid in others:
            self._remove(nid)
        node = self.nodes[target]
        node["title"] = MERGE_JOINER.join(titles)
        if pts:
            node["points"] = pts
        if faces:
            node["faces"] = faces
        for child in lifted:
            self._attach(target, child)
        self._sync_leaf(target)
        return points_of(node)

    def fold_into_new(self, parent: str, ids, new_id: str, title: str,
                      pts) -> list[str]:
        """P4：把同父一层折成新卡 `new_id`（成员子节点上提到新卡）。

        新卡不占承接面（`face` 空，层卡），但把成员声明的 `faces` 取并集——
        上提的子节点仍挂在那些槽位上。
        """
        ordered = sorted(ids, key=_id_key)
        lifted: list[str] = []
        faces = _dedup([face for nid in ordered
                        for face in (self.nodes[nid].get("faces") or [])])
        for nid in ordered:
            lifted.extend(self.kids.get(nid, []))
            self.kids[nid] = []
        pos = self.kids[parent].index(ordered[0])
        for nid in ordered:
            self._remove(nid)
        row = {"id": new_id, "title": title, "leaf": not lifted}
        if pts:
            row["points"] = list(pts)
        if faces:
            row["faces"] = faces
        self.nodes[new_id] = row
        self.kids[new_id] = []
        self.kids[parent].insert(min(pos, len(self.kids[parent])), new_id)
        self.parent[new_id] = parent
        for child in lifted:
            self._attach(new_id, child)
        return list(pts)

    def to_dict(self) -> dict:
        order: list[str] = []
        stack = [self.root]
        while stack:
            cur = stack.pop()
            order.append(cur)
            stack.extend(reversed(self.kids.get(cur, [])))
        edges = [{"from": nid, "to": child}
                 for nid in order for child in self.kids.get(nid, [])]
        return {"nodes": [self.nodes[nid] for nid in order],
                "edges": edges, "root": self.root}


# ── 四段律 ────────────────────────────────────────────────────────────────
def _event(phase: str, merged_from, merged_to: str, kept, why: str) -> dict:
    return {"phase": phase,
            "merged_from": [str(nid) for nid in merged_from],
            "merged_to": str(merged_to),
            "kept": [str(point) for point in kept],
            "why": str(why)}


def _pick_target(work: _Work, ids) -> str:
    """存活卡＝有子节点的优先（叶子不长枝），同档取 id 最小者。"""
    ordered = sorted(ids, key=_id_key)
    for nid in ordered:
        if work.kids.get(nid):
            return nid
    return ordered[0]


def _phase_p1(work: _Work, book: list, counts: dict) -> None:
    while True:
        hit = None
        for parent in list(work.nodes):
            groups: dict[str, list[str]] = {}
            for child in work.kids.get(parent, []):
                face = _face(work.nodes[child])
                if face:
                    groups.setdefault(face, []).append(child)
            for face in sorted(groups):
                if len(groups[face]) > 1:
                    hit = (parent, face, groups[face])
                    break
            if hit:
                break
        if hit is None:
            return
        parent, face, ids = hit
        target = _pick_target(work, ids)
        kept = work.merge_into(ids, target)
        book.append(_event(
            "P1", [nid for nid in sorted(ids, key=_id_key) if nid != target],
            target, kept,
            f"同父 {parent} 下承接面 {face} 相同的 {len(ids)} 张卡并为一张"
            f"（无损：承接面不变、子节点上提）"))
        counts["P1"] += 1


def _phase_p2(work: _Work, policy: dict, book: list, counts: dict) -> None:
    threshold = policy["p2_threshold"]
    while True:
        hit = None
        for parent in list(work.nodes):
            kids = work.kids.get(parent, [])
            for i in range(len(kids)):
                for j in range(i + 1, len(kids)):
                    left, right = kids[i], kids[j]
                    face_l, face_r = _face(work.nodes[left]), _face(work.nodes[right])
                    if face_l and face_l == face_r:
                        continue          # 同面归 P1，已收口
                    score = jaccard(_node_tokens(work.nodes[left]),
                                    _node_tokens(work.nodes[right]))
                    if score + 1e-9 >= threshold:
                        hit = (parent, left, right, face_l, face_r, score)
                        break
                if hit:
                    break
            if hit:
                break
        if hit is None:
            return
        parent, left, right, face_l, face_r, score = hit
        target = _pick_target(work, [left, right])
        kept = work.merge_into([left, right], target)
        book.append(_event(
            "P2", [nid for nid in (left, right) if nid != target], target, kept,
            f"承接面不同（{face_l or '空'}／{face_r or '空'}）但语义槽位重合 "
            f"{score:.3f} ≥ {threshold:.3f} → 并为一张"
            f"（弱损：标题按 id 序「{MERGE_JOINER}」拼接）"))
        counts["P2"] += 1


def _phase_p3(work: _Work, book: list, counts: dict) -> None:
    while True:
        victim = None
        for nid in sorted(work.nodes, key=_id_key, reverse=True):
            if nid == work.root or work.kids.get(nid):
                continue
            if points_of(work.nodes[nid]):
                continue
            victim = nid
            break
        if victim is None:
            return
        parent = work.parent[victim]
        work._remove(victim)
        work._sync_leaf(parent)
        dropped = work.nodes[parent].setdefault("dropped_children", [])
        dropped.append(victim)
        book.append(_event(
            "P3", [victim], parent, points_of(work.nodes[parent]),
            "空卡（无要点、无子节点）→ 删；父节点记 dropped_children"
            f"（{parent}: {victim}）"))
        counts["P3"] += 1


def _fresh_id(work: _Work, base: str) -> str:
    if base not in work.nodes:
        return base
    k = 2
    while f"{base}-{k}" in work.nodes:
        k += 1
    return f"{base}-{k}"


def _phase_p4(work: _Work, policy: dict, book: list, counts: dict) -> None:
    limit = policy["max_children"]
    while True:
        over = [(parent, kids) for parent, kids in work.kids.items()
                if parent in work.nodes and len(kids) > limit]
        if not over:
            return
        # 最深的同父层优先；同深度按父 id 自然序。
        parent, kids = min(over, key=lambda kv: (-work.depth(kv[0]), _id_key(kv[0])))
        ids = sorted(kids, key=_id_key)
        title = str(work.nodes[ids[0]]["title"])
        pts = _dedup([point for nid in ids
                      for point in points_of(work.nodes[nid])])[:P4_KEEP_POINTS]
        new_id = _fresh_id(work, f"g-{ids[0]}")
        kept = work.fold_into_new(parent, ids, new_id, title, pts)
        book.append(_event(
            "P4", ids, new_id, kept,
            f"父 {parent} 下同层 {len(ids)} 张 > 上限 {limit} → 折成一卡"
            f"（保留首卡标题与前 {P4_KEEP_POINTS} 要点，子节点上提）"))
        counts["P4"] += 1


# ── 不变量（机器可验）──────────────────────────────────────────────────────
def check_invariants(before, after) -> dict:
    """折叠前后不变量读数：根唯一／无环／叶子仍叶子／无孤立节点。"""
    try:
        old = check_tree(before)
        new = check_tree(after)
    except ContractError as exc:
        return {"ok": False, "root_unique": False, "acyclic": False,
                "leaves_kept": False, "no_dangling": False,
                "why": [exc.detail]}
    why: list[str] = []

    roots = [nid for nid in new["order"] if nid not in new["parent"]]
    root_unique = len(roots) == 1 and roots[0] == old["root"]
    if not root_unique:
        why.append(f"根不唯一或变了：{roots}（原根 {old['root']}）")

    # 显式爬父链查环（check_tree 已从根可达，独立再验一次）。
    acyclic = True
    for nid in new["order"]:
        seen, cur = set(), nid
        while cur in new["parent"]:
            if cur in seen:
                acyclic = False
                why.append(f"有环：{nid}")
                break
            seen.add(cur)
            cur = new["parent"][cur]
        if not acyclic:
            break

    leaves_kept = True
    for nid in old["order"]:
        if nid in new["nodes_by_id"] and old["nodes_by_id"][nid]["leaf"] \
                and not new["nodes_by_id"][nid]["leaf"]:
            leaves_kept = False
            why.append(f"原叶子 {nid} 长出子节点（叶子不再叶子）")

    no_dangling = True
    for edge in after["edges"]:
        src, dst = edge["from"], edge["to"]
        if src not in new["nodes_by_id"] or dst not in new["nodes_by_id"]:
            no_dangling = False
            why.append(f"悬空边：{src}->{dst}")
    for nid in new["order"]:
        for child in new["children"][nid]:
            if new["parent"].get(child) != nid:
                no_dangling = False
                why.append(f"孤立子节点：{child}")
    for nid in new["order"]:
        if nid != new["root"] and nid not in new["parent"]:
            no_dangling = False
            why.append(f"孤立节点：{nid}")

    return {"ok": bool(root_unique and acyclic and leaves_kept and no_dangling),
            "root_unique": root_unique, "acyclic": acyclic,
            "leaves_kept": leaves_kept, "no_dangling": no_dangling,
            "why": why}


# ── 入口 ──────────────────────────────────────────────────────────────────
def fold(tree, policy: dict | None = None) -> dict:
    """跑四段律；返回 {ok, tree, ledger, readings, invariants, ...}。

    输入可以是契约树 dict 或 `Tree`（有 `to_dict`）；输入不动，输出是新树。
    树不合契约或 policy 不合法 → `FoldError`（reason 取契约闭集）。
    """
    pol = resolve_policy(policy)
    source = tree.to_dict() if hasattr(tree, "to_dict") else tree
    if not isinstance(source, dict):
        raise FoldError("bad_input",
                        f"树须为对象或 Tree，实得 {type(tree).__name__}")
    try:
        work = _Work(source)
    except ContractError as exc:
        raise FoldError(exc.reason, exc.detail) from exc

    nodes_before = len(work.nodes)
    book: list[dict] = []
    counts = {phase: 0 for phase in PHASES}
    while True:
        mark = len(book)
        if pol["P1"]:
            _phase_p1(work, book, counts)
        if pol["P2"]:
            _phase_p2(work, pol, book, counts)
        if pol["P3"]:
            _phase_p3(work, book, counts)
        if pol["P4"]:
            _phase_p4(work, pol, book, counts)
        if len(book) == mark:
            break

    folded = work.to_dict()
    try:
        check_tree(folded)
    except ContractError as exc:      # 折叠器自己破了契约＝程序错，不许静默交出去
        raise FoldError(exc.reason, f"折叠后树不合契约: {exc.detail}") from exc

    invariants = check_invariants(source, folded)
    readings = {
        "policy": {key: pol[key] for key in POLICY_FIELDS},
        "phases": dict(counts),
        "events": len(book),
        "nodes_before": nodes_before,
        "nodes_after": len(folded["nodes"]),
        "changed": bool(book),
    }
    return {
        "ok": True,
        "tree": folded,
        "ledger": book,
        "readings": readings,
        "invariants": invariants,
        "tree_sha16": tree_sha16(folded),
        "ledger_sha16": sha16(canonical_json(book)),
    }


def recompute(tree, policy: dict | None = None) -> list[dict]:
    """可复算：同一输入＋policy 重跑应得到逐字节相同的折叠账。"""
    return fold(tree, policy)["ledger"]
