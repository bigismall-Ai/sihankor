# C-ledger 批：活页账簿（ledger）端到端（REPORT）

- 仓：`sihankor`，分支 `law/theorem-c-ledger`，基底 master `ea59c7c6`
- 日期：2026-12-04
- 一句话：**PGL-04 由模型级升级为公式级成功；另新增 PGL-09／14 两条公式级。
  公式级 12/262 → 15/262，模型级 5/262 → 4/262。PGL-03 按 T0 预告确认为
  「公式缺 `acyclic(Pg)` 前提」，本批不自行改公式，登记 assumed 并用具体反例坐实；
  PGL-01／06／13 分别因 AX-HASH 假设、脱敏制度、批账运行时不变式登记 assumed。
  没有发现 T0 未点名的新假公式。**

## 一、这事为什么开始

1. B1 批（`REPORT-b1-nameplate.md`）已把「定义层 → 定理 → 语句链接闸」在
   `nameplate-registry` 一本小书上跑通，公式级从 0 到 12；本批照抄这条管线到
   第 15 本模型书 `ledger`（活页账 PGL-01..14）。
2. T0 侦察（`experiments/rigs/theorem-line/T0-scout.md`）把 ledger 的 7 条公式
   分在 (a)/(b)/(c)，并点名两个要害：
   - `PGL-04` 当时只有模型级定理 `PageLedger.pgl04_union_idem`，要升级；
   - `PGL-03` 的 `¬ancestor(p,p)` 在传递闭包定义下**缺 `acyclic(Pg)` 前提**，
     不补前提证不出来——补前提＝改公式，属方向类，施工代理不得自裁。
3. 本批还要回答：ledger 里还有哪些公式「定义清楚」、能按 B1 的工艺真正过语句闸。

## 二、定义层（阶段 1）

`core/law/axioms/models/ledger.lean`：零 import，`~/.elan/bin/lean` 退出 0
（约 0.2 秒，<5s 验收线）。每个 `def` 头部注出处（模型书条文号／`signature.toml`／
`py/page_ledger` 落点）。

| Lean 声明 | 落地 | 出处 |
|---|---|---|
| `structure Page` ＋ `abbrev SId` | 一页＝记录（语义身份／决定哈希／三个检查点标志） | `sorts.toml` id；`py/page_ledger/page.py` |
| `opaque Pg` | 账的页集合（不透明常量） | `signature.toml` Pg : set id；PGL-01/03/14 |
| `sid p`／`dh p` | 语义身份／决定哈希；返回 `id` 种类 | `signature.toml`；PGL-09 |
| `opaque ancestor`／`opaque adjudged` | 页图与裁决页**不透明关系** | `dag.py:92 ancestors`；`conflict.py:278 _resolves_entry` |
| `ckhead`／`ckpt`／`control_page` | 三个布尔标志的谓词读法 | `signature.toml`；`checkpoint.py` |
| `checkpoint_red Pg` | 分叉检查点头 ∨ 非控制页未被任一检查点头祖先覆盖 | PGL-14；`checkpoint.py:102/:110` |
| `unresolved a b` | 同身份 ∧ 决定不同 ∧ 互不为祖先 ∧ 无裁决 | PGL-09；`conflict.py:293` |
| `nodup`／`memB`／`union` | 无重复谓词；按页号查重并集 | PGL-04；`dag.py:241 union` |
| `memB_sound`／`union_drop_all`／`union_self` | 三条辅理（归纳证明） | 承原 `PageLedger` 证明思路 |

**模型边界（写进文件头，不藏）**：

1. `Pg` 与页图取不透明常量／关系——本批不建具体账体；`PGL-09／14` 的定理
   只证「定义式与公式逐字对上」，不证祖先闭包算法。
2. `union` 取「同号去重」正命题面；「同号异字节即抛」是执法面错误路径，
   不在定理取值面内（照 TID-06／B1 PGL-04 先例）。
3. `checkpoint_red` 是 `verify_monotonic`＋`uncovered` 两条现算的并集，
   逐字对应公式原文，不另加判据。

## 三、逐条状态（阶段 2／4）

| fact_id | 标签 | 状态 | 证明性质 | `#print axioms` | 链接件 |
|---|---|---|---|---|---|
| PGL-04 | 并集幂等 | **linked（升级成功）** | 结构归纳（`union_drop_all` 一般化，非平铺） | `propext` | `links/PGL-04.link.toml`（2 桥） |
| PGL-09 | 决定唯一 | **linked（新增）** | 定义式（`Iff.rfl`） | 空 | `links/PGL-09.link.toml`（5 桥） |
| PGL-14 | 检查点单调 | **linked（新增）** | 定义式（`Iff.rfl`） | 空 | `links/PGL-14.link.toml`（5 桥） |
| PGL-01 | 内容寻址 | assumed（c） | 依赖 AX-HASH 理想化假设 | — | — |
| PGL-03 | 因果闭合 | assumed（b） | **原式缺 `acyclic(Pg)` 前提，自然读法下为假** | — | — |
| PGL-06 | 脱敏边界 | assumed（c） | 业务制度选择 | — | — |
| PGL-13 | 批清单完整 | assumed（b） | 批账运行时不变式 | — | — |

一态覆盖：**7/7（linked 3｜assumed 4｜第三态 0）**；全书入线后
`formula_link --all` 的一态覆盖读数为 **25/25（linked 15｜assumed 10｜第三态 0）**
（含 nameplate 18 条）。

### 3.1 每条退出码与 `#print axioms`（真实输出）

```
$ python3 py/formula_link.py --check PGL-04
  [PASS] PGL-04：定理类型＝同一棵 AST 渲染（F_PGL_04）
  'F_PGL_04' depends on axioms: [propext]
{"tool": "formula-link", "status": "ok", ...}
EXIT=0

$ python3 py/formula_link.py --check PGL-09
  [PASS] PGL-09：定理类型＝同一棵 AST 渲染（F_PGL_09）
  'F_PGL_09' does not depend on any axioms
{"tool": "formula-link", "status": "ok", ...}
EXIT=0

$ python3 py/formula_link.py --check PGL-14
  [PASS] PGL-14：定理类型＝同一棵 AST 渲染（F_PGL_14）
  'F_PGL_14' does not depend on any axioms
{"tool": "formula-link", "status": "ok", ...}
EXIT=0
```

定义层与反例件：

```
$ ~/.elan/bin/lean core/law/axioms/models/ledger.lean
EXIT=0
$ ~/.elan/bin/lean core/law/axioms/PGL-03.counterexample.lean
'self_loop_is_self_ancestor' depends on axioms: [propext]
'pgl03_counterexample' depends on axioms: [propext]
'pgl03_irreflexivity_not_free' depends on axioms: [propext]
EXIT=0
```

三条定理均**无 `sorry`、无 `axiom` 冒充**：PGL-04 只依赖类型论内置 `propext`；
PGL-09／14 零公理依赖。

## 四、PGL-03：缺前提的确认与反例（本批最重要的诚实点）

T0 §2.4 点名：`¬ancestor(p,p)` 若 `ancestor` 取 `parents` 边的传递闭包，
**无环是必要前提**，公式没写 `acyclic(Pg)`。本批没有偷偷把无环性塞进定义或
假设，而是给了一个具体反例（`core/law/axioms/PGL-03.counterexample.lean`）：

- 取一页 p＝0，`parents(0)＝[0]`（自己是自己的父）；
- 按一步可达定义，`ancestor(0,0)` 成立，于是 `¬ancestor(0,0)` 为假；
- PGL-03 的第三个合取因此为假，整个蕴含式在 `p∈Pg` 时失败。

这不是「找不到证明」，是**公式在自然读法下为假**。本批不动公式：
PGL-03 登记 `class = "b"`，reason 明写「缺 `acyclic(Pg)` 前提」，
revisit 写「若方向裁定补前提（人签）再按条件版重估」。另两个合取
（`count(parents(p))=0 ⟺ genesis(p)`、`parents(p) ⊆ Pg`）分别是
genesis 的定义与账本闭合不变式，也不是定义后果，已在 reason 里一并写明。

## 五、其余 assumed 的理由（不硬凑）

| fact_id | 为什么证不动 |
|---|---|
| PGL-01 | 内容寻址＝「页号由页体内容算出」的建模选择＋AX-HASH 理想化假设（公式 `axiom_context` 已显式挂 AX-HASH）。按 `pid := content_hash(body)` 并引 AX-HASH 单射可证，但那是**带假设的定理**，本批零假设口径不计入公式级；不加 AX-HASH 的自然读法下有「同 pid 异 body」反例。 |
| PGL-06 | `fields(p)=openf(p) ∧ ¬carries(p)` 是「页只收公开字段＋引用、敏感原文不进账」的制度选择与写入路径执法后果，不是三个谓词定义之间的数学桥。 |
| PGL-13 | 「实批恰一份清单、`mset(m)=batch(bt)`、批内页页被清单祖先覆盖」是批写入路径的运行时不变式，不是 `manifest／mset／batch` 定义之间的数学后果；本册未建批写入状态机。 |

## 六、语句闸负例（真杀）

把 `PGL-09.lean` 定理语句里的**一个** `∧` 改成 `∨` 后实跑（随后已还原）：

```
$ python3 py/formula_link.py --check PGL-09
  [FAIL] PGL-09：语句链接红——<stdin>:166:29: error: Type mismatch
  ...
    F_PGL_09
  has type
    ∀ (a b : SId), unresolved a b ↔ (((sid a = sid b ∨ dh a ≠ dh b) ∧ ...))
  but is expected to have type
    ∀ (a b : SId), unresolved a b ↔ (((sid a = sid b ∧ dh a ≠ dh b) ∧ ...))
{"tool": "formula-link", "status": "reject", ...}
EXIT=1
$ （还原后）
  [PASS] PGL-09：定理类型＝同一棵 AST 渲染（F_PGL_09）
EXIT=0
```

`formula_link --all` 常驻负例（`∧→∨`、证成 `True` 两型）与一态覆盖负例均通过：
`语句链接：15/15 绿｜负例自证过`。

## 七、数字与门（阶段 5）

### 7.1 `python3 py/four_numbers.py --md`（原文）

```
## 四数报账

| 数 | 读数 | 口径 |
|---|---|---|
| 形状 | 262/262 条公式（15/15 本书绿） | lean_sketch 骨架类型检查 |
| 双向见证 | 262/262 条公式 | py/witness/*.toml 正反夹具 |
| 推导边 | 198 条（红 0／已判定 198／判不了 0） | derive_check 现算 |
| 公式级有定理 | 15/262 条公式 | 证书带可验链接件（定理语句与公式逐字对上） |
| 模型级定理 | 4/262 条公式 | 只有定理名＋证明，只证某模型实例（不进公式级） |
```

> 15 ＝ B1 的 12 条 + 本批 PGL-04／09／14；4 ＝ BLOB-01／CONV-01／CONV-07／TID-06。
> **两行分列，不相加。**

### 7.2 `python3 py/lean_sketch.py --all --semantic`

```
  [PASS] ledger｜公式 7｜降级 0｜语义 typed｜81 行｜0.17s｜exit 0
  [PASS] nameplate-registry｜公式 18｜降级 0｜语义 typed｜137 行｜0.17s｜exit 0
  共 15 本：绿 15、红 0｜总耗时 5.25s
  引擎/Lean 判定不一致 0 条（无）
```

其余 13 本同形；`typed_books` 15 本、`fallback_books: []`、`degraded: 0`。
**证定理没有把类型面弄坏**：15/15 typed、降级 0、未定 0。

### 7.3 证书与总门

```
$ python3 py/certificates.py
  证书 27 张（公理 8＋公式级 19），27 绿；红因：证明失败 0／环境缺件 0／未跑 0／
  axioms 未解析 0；sorry 命中 0
```

（新 worktree 初跑时 CONV-01／CONV-07 报 `env_missing`；跑
`experiments/rigs/mathlib_cache/setup_shared_cache.sh --worktree <本树> --verify`
装配共享 mathlib 缓存后 27 绿。这是工作树缓存问题，不是证明失败。）

```
$ python3 py/gates.py
  ...
  [PASS] 语句链接
  33 道门：33/33 绿
{"tool": "gates", "status": "ok", "detail": {"failed": []}, "forms_pending": []}

$ python3 py/lawcov.py check
  [绿] 25 笔法源提交的变更全部有签核包覆盖
{"tool": "lawcov", "status": "ok", ...}
```

`runtime/tests/test_page_ledger_laws_b.py`（活页账七条考题面）16 例全绿；
`generated/model/enforcement-candidates.tsv` 已按 `enforcement_registry.py scan`
重渲，与机械重渲逐字节一致。

## 八、诚实分类与残余面

1. **新增的 3 条里 2 条是定义式定理**（PGL-09／14 用 `Iff.rfl`）：把条文从公理
   改写成本书定义层里的定义，定理为定义展开；新增的不是数学保证，而是
   「定理类型＝公式类型」的机器保证（T0 §2.3 早已点名这批 classify）。
   PGL-04 不是定义平铺：经 `union_drop_all` 一般化＋结构归纳，虽仍依赖
   「并集按页号查重」的定义，但有两步非平凡推理。
2. **PGL-03 是公式为假，不是证明失败**：反例已坐实；补前提属方向类，本批不自行改。
3. **PGL-01 依赖 AX-HASH 密码学假设**：不是假公式，但也不该混进零假设口径；
   已登记 assumed 并写明「若裁定允许把 AX-HASH 计入公式级证书，可重估」。
4. **运行时鸿沟照旧**：证的是 Lean 模型，不是 `py/page_ledger` 实现；
   要声称「运行时符合公式」需 refinement／抽取，本批不做。
5. **`ancestor`／`adjudged` 是不透明关系**：PGL-09／14 只钉定义式，不证页图
   语义；这是本批模型边界，已写进定义层头注与报告。
6. **签核口径**：本批未新增／修改公式文本、符号、种类、词册；证书与证明不进
   签核快照面，`signoff check` 与 `lawcov check` 均绿，无新签包。
7. **没有发现 T0 未点名的新假公式**。PGL-03 的假是 T0 已预告的陷阱；本批把它
   从「可疑」升级为「有具体反例的确认」。

## 九、复算命令（单命令直跑）

```bash
cd sihankor-wt-c2-ledger
~/.elan/bin/lean core/law/axioms/models/ledger.lean
~/.elan/bin/lean core/law/axioms/PGL-03.counterexample.lean
python3 py/formula_link.py --check PGL-04
python3 py/formula_link.py --check PGL-09
python3 py/formula_link.py --check PGL-14
python3 py/formula_link.py --all
python3 py/formula_link.py --selftest
python3 py/certificates.py
python3 py/four_numbers.py --md
python3 py/lean_sketch.py --all --semantic
python3 py/gates.py
python3 py/lawcov.py check
cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests -p test_page_ledger_laws_b.py
```

## 十、本批提交（每条一条提交）

| 提交 | 内容 |
|---|---|
| `108141c9` | PGL-04 升级：定义层＋`F_PGL_04`＋链接件＋证书（模型级→公式级） |
| `488ab5ed` | PGL-09 决定唯一：`F_PGL_09`＋链接件＋证书 |
| `44d31f73` | PGL-14 检查点单调：`F_PGL_14`＋链接件＋证书 |
| `aa3f1fd6` | ledger 入线：四条 assumed 登记＋PGL-03 缺前提反例＋文档／生成面 |

（工作树根 `REPORT-c-ledger.md` 为本报告；AGENTS 随报告入盘后重渲。）

## 十一、收口闸 `python3 py/taskbook.py close --base master`（只核验，不合并）

实跑 **5/7**，两红均为「本批是证明批、没有新增考题件」的结构性项：

```
  ✗ 分支相对 master 有提交且 diff 含考题文件——diff 里没有考题件
  ✓ 泄漏筛（report-only）：没有考题件清单（无考题面可对）
  ✗ 考题实跑绿（对新考题件跑 discover）——没有可跑的考题件名
  ✓ gates 两趟对照（第二趟不劣于基线红名单）——Δ=0 ≤ 带值 1
  ✓ 补笔检查（guide --agents 重渲 diff 空＋handbook --check）
  ✓ commit 信息含批号/规范前缀
  ✓ 预测面对账（本单无预测面——施工单路径不在场）
── 合计：2/7 项红（close 只核验，不合并）
```

这两红与 B1 批同形：本批产物是 Lean 定义层／定理／链接件，不是 `test_*.py`。
活页账既有的 `runtime/tests/test_page_ledger_laws_b.py` 16 例已全绿（含 PGL-04
证书与编译），本批未改运行时行为，故未另造考题件。**未 merge。**
