# B1 方案 B：铭牌书单书端到端（REPORT）

- 仓：`sihankor`，分支 `law/theorem-b-nameplate`，基底 master `cfba865`
- 日期：2026-12-04
- 一句话：**「公式级有定理」从 0/262 变成 12/262**；同一本铭牌书里 12 条定理的类型
  由「同一棵 AST」重渲后与公式定义等价（新语句闸），5 条旧证书仍如实计模型级；
  15 本书的 Lean 类型面零降级、零未定。

## 一、这事为什么开始

1. C1 批（`REPORT-c1-certlink.md`）把「公式级」与「模型级」分开计数：缺链接件的证书
   只算模型级。当时读数 **公式级 0/262、模型级 5/262**——没有任何一条公式被真正证成。
2. T0 侦察（`experiments/rigs/theorem-line/T0-scout.md`）指出更深的缝：证书门只核
   「定理名在证明文件里有声明」，链接件（C1）只核「公式原文／定理语句／符号桥三处文字
   对得上」，**都不核「定理的类型真的等于公式」**。
3. 方案 B 的选书：`nameplate-registry`（18 条公式：7 条纯结构、8 条建模后可证、3 条业务
   约束），定义简单、core-only，适合把「定义层 → 定理 → 语句闸 → 读数」整条管线跑通，
   再复制到下一本书。

## 二、定义层（阶段 1）

`core/law/axioms/models/nameplate.lean`：**零 import**，`~/.elan/bin/lean` 退出 0、
用时 0.23 秒（<5s 验收线）。

| Lean 声明 | 落地 | 出处 |
|---|---|---|
| `SContent := List Char` | 内容＝字符表 | `sorts.toml` content「一段可存可取的内容」 |
| `SClaim := List Char` | 断言＝文本 | `sorts.toml` claim |
| `inductive SVerdict` | deny／ask／allow 三构造子 | `sorts.toml` verdict「三档之一」 |
| `structure Plate` | 铭牌记录（sigPair／spec／prov／verdict） | NPL-01「口、规格、出处」＋ NPL-17 判值 |
| `SId := Plate` | 名字即铭牌（模型边界，见下） | `sorts.toml` id（记录为不透明名） |
| `sig i` | `i.sigPair` | `signature.toml` sig : id→prod content content；ONT-01 |
| `spec i` / `prov i` | 记录字段投影 | NPL-01 第二、三格 |
| `plate_of i` | `(i.sigPair, (i.spec, i.prov))` | NPL-01（元组右嵌套） |
| `nil` / `ltrim` / `canon` | 空串；去首尾空白 | AX-CANON-SUBSET；`py/chat_entry.py:552` 最小读法 |
| `parseable s` | `canon s ≠ nil` | NPL-11 |
| `gate x` / `none` | 非空执法标记／空判读件 | `signature.toml` gate : ∀α…；none : claim |
| `auto s` | `parseable s ∧ gate s ≠ none` | NPL-12 |
| `needs_human i` | `¬parseable (spec i) ∨ gate (spec i) = none` | NPL-13 gloss「自动判不了的，交人」＋NPL-12 两条件 |
| `human i j` | `needs_human i ∨ needs_human j` | NPL-10 |
| `dup i j` | `sig i = sig j ∧ canon (spec i) = canon (spec j)` | NPL-02 |
| `coexist` / `merge` / `suspect` | `¬dup`／`dup`／`sig=sig ∧ ¬dup` | NPL-08／09／07 |
| `Registry` / `stored r` | 固定表；`r ∈ Registry` | `signature.toml` Registry : set id；NPL-14 |
| `deny/ask/allow`、`perm_verdict`、`stricter_of`、`perm_conflict`、`decided_by` | 三档常量／铭牌判值／取严函数／判值不同即冲突／取严 | NPL-17 附注「禁止＞询问＞允许」 |

**模型边界（写进文件头，不藏）**：

1. `sorts.toml` 把 id 记成不透明名；本模型把「一条铭牌」实现为记录，三格即字段——
   证的正是「铭牌投影自己的字段」，不是运行时登记表抽取。
2. `canon` 取「去首尾空白」的最小读法（规范形公理只要求规范形，未钉算法）。
3. `gate` 的模型是「凡挂上门即出非空执法标记」；具体门表是运行时状态。

## 三、11 条逐条状态（阶段 2／4）

| fact_id | 标签 | 状态 | 证明性质 | `#print axioms` |
|---|---|---|---|---|
| NPL-01 | 铭牌三格 | **linked** | 定义展开（rfl） | 空 |
| NPL-02 | 机械判重 | **linked** | 定义式（Iff.rfl） | 空 |
| NPL-07 | 疑似 | **linked** | 定义式（Iff.rfl） | 空 |
| NPL-08 | 可共存 | **linked** | 定义式（Iff.rfl） | 空 |
| NPL-09 | 合并即判重 | **linked** | 定义式（Iff.rfl） | 空 |
| NPL-10 | 人裁 | **linked** | 定义式（Iff.rfl） | 空 |
| NPL-11 | 可解析 | **linked** | 定义式（Iff.rfl） | 空 |
| NPL-12 | 可自动 | **linked** | 定义式（Iff.rfl） | 空 |
| NPL-13 | 退人 | **linked** | 德摩根式分支推理（needs_human 是析取、¬auto 是合取否定；按 canon／gate 可判定等值分支，无经典公理） | 空 |
| NPL-14 | 存下来的 | **linked** | 定义式（Iff.rfl） | 空 |
| NPL-17 | 权限判定序闭集 | **linked** | 第一合取＝三构造子穷举（真证明）；第二合取＝取严定义展开 | `propext` |

**11 条全部 linked，无一 assumed**。每条检查命令（`formula_link.py --check <FACT>`，
内部跑「定义层＋证明＋语句链接断言」）**退出码全 0**；`#print axioms` 见上表（11 条空、
NPL-17 仅 `propext`）。

阶段 2 先跑的三条：**NPL-02／NPL-12／NPL-13**。选它们的理由：NPL-02 是最短定义链
（dup＝本条公式），NPL-12 把 `auto` 与 `gate/none` 接起来，NPL-13 是这三条里唯一
**不是定义平铺**的一条（needs_human 写成析取、定理要合取否定）——先用它证明闸与
证明器真在干活，而不是只吃 `rfl`。

另有一条**令外白捡**：

| NPL-05 | 三硬规则 | **linked** | 由 `needs_human`／`auto` 的分定义推一步（非定义式平铺） | 空 |

为让「一态覆盖」闭合（同一本书里不许有第三种含糊态），其余 6 条登记
`core/law/axioms/links/ASSUMED.toml`：

| fact_id | 类 | 为什么证不动 |
|---|---|---|
| NPL-03 | c | 疑似退人是制度选择（suspect／human／merge 之间无定义桥），硬证只能把结论写进前提 |
| NPL-04 | b | **本模型下不成立**：`spec i ≠ spec j` 推不出 `canon(spec i) ≠ canon(spec j)`（canon 非单射，`[' a']` 与 `['a']` 是反例）；要证须补 canon 单射假设——加公理属方向类，待人签 |
| NPL-06 | b | dedup／登记册／审计跑批／潮汐进程是运行时状态，本册定义层未建模 |
| NPL-15 | c | `in_catalog → parseable` 是目录准入的制度闸，不是数学后果 |
| NPL-16 | c | 目录只读＋带版本是制度选择，三条独立运行时谓词 |
| NPL-18 | c | 走不通就停下上报、不许自动改路径是制度选择 |

覆盖读数：**18/18（linked 12｜assumed 6｜第三态 0）**。

## 四、语句闸（阶段 3，命门）

### 4.1 机制

`py/formula_link.py`：

1. 复用 `py/lean_sketch.py` 的语义档解析器／翻译器——**同一棵 AST** 重渲公式类型
   （不是手抄一份语句）；
2. 把定义层（链接件 `prelude` 字段）前置到证明文件，再追加一行机械生成的断言：
   `example <渲染绑定> : <渲染类型> := <定理> <绑定变量>`；
3. 只有定理类型与该渲染类型**定义等价**（defeq）时 Lean 才收——比文字比对强：
   改一个符号、把 `∧` 写成 `∨`、把定理证成 `True` 都编译不过，并点名 fact_id；
4. 链接件 `symbol_map` 里映射到定义层常量的符号（NPL-17 的 deny／ask／allow）不再当
   自由变量绑定——它们由定义层提供，这就是符号桥的含义。

### 4.2 负例实测（真杀）

把 `NPL-02.lean` 定理语句里的 `∧` 改成 `∨` 后实跑：

```
$ python3 py/formula_link.py --check NPL-02
  [FAIL] NPL-02：语句链接红——<stdin>:132:65: error: Type mismatch
  ...
    F_NPL_02 i j
  has type
    dup i j ↔ sig i = sig j ∨ canon (spec i) = canon (spec j)
  but is expected to have type
    dup i j ↔ sig i = sig j ∧ canon (spec i) = canon (spec j)
{"tool": "formula-link", "status": "reject", ...}
EXIT=1
$ （C1 文字面同时）
C1 链接件状态: broken ｜ 链接件声明的定理语句与证明文件里的定理语句不一致
$ （还原后）
  [PASS] NPL-02：定理类型＝同一棵 AST 渲染（F_NPL_02）
```

`python3 py/formula_link.py --selftest` 常驻两型负例：①定理语句 ∧→∨；②定理证成
`True`（「只有名字对、语句不对」）。两型都必须红且点名，正例必须绿。实跑：

```
  负例自证：过（正例 1＋坏料 2）
```

### 4.3 一态覆盖（防第三种含糊态）

`--all` 同时核：进入公式级线的书（`ASSUMED.toml` 的 `[scope].books`）每条公式必须
**linked 或 assumed**；assumed 条目若同时挂链接件证书也红（一态不许两写）。负例自证：
拿掉一条已链公式后覆盖闸必须点名。

## 五、数字与门（阶段 5）

### 5.1 `python3 py/four_numbers.py --md`（原文）

```
## 四数报账

| 数 | 读数 | 口径 |
|---|---|---|
| 形状 | 262/262 条公式（15/15 本书绿） | lean_sketch 骨架类型检查 |
| 双向见证 | 262/262 条公式 | py/witness/*.toml 正反夹具 |
| 推导边 | 198 条（红 0／已判定 198／判不了 0） | derive_check 现算 |
| 公式级有定理 | 12/262 条公式 | 证书带可验链接件（定理语句与公式逐字对上） |
| 模型级定理 | 5/262 条公式 | 只有定理名＋证明，只证某模型实例（不进公式级） |
```

> 12 ＝ 11 条按令全链 + NPL-05 白捡；5 条旧证书（BLOB-01／CONV-01／CONV-07／PGL-04／
> TID-06）没有链接件，仍如实计模型级。**两行分列，不相加**。

### 5.2 `python3 py/lean_sketch.py --all --semantic`（真实输出，节尾）

```
  Lean：Lean (version 4.35.0, arm64-apple-darwin24.6.0, ...)
  lean：/Users/moc/.elan/bin/lean｜符号表 610 行｜书 15 本
  语义档：开｜种类 18｜已定类型符号 601｜未定类型符号 9
  [SELFTEST] 通过：坏式 9 条＋装载负例 8 条全被杀 ... 好式 ... Lean 真接受
  [PASS] nameplate-registry｜公式 18｜降级 0｜语义 typed｜137 行｜0.19s｜exit 0
  （其余 14 本同形：每本 降级 0｜语义 typed｜exit 0）
  共 15 本：绿 15、红 0｜总耗时 5.8s
  引擎/Lean 判定不一致 0 条（无）
```

**证定理没有把类型面弄坏**：15/15 本仍 typed、降级 0、未定 0（`fallback_books: []`）。

### 5.3 门

- `python3 py/certificates.py`：**证书 25 张（公理 8＋公式级 17），25 绿**；红因 0／0／0／0；
  sorry 命中 0（含 12 张 NPL 公式级证书）。
- `python3 py/gates.py` 全量面（在**本报告所在提交**的干净树上**连跑两趟**，第二趟原文）：

```
  [PASS] 证书
  [PASS] Lean
  [PASS] 自报
  [PASS] 执法登记
  [PASS] 模型覆盖
  [PASS] 真机运行时
  [PASS] 法源覆盖
  [PASS] 语句链接
  33 道门：33/33 绿
{"tool": "gates", "status": "ok", "detail": {"failed": []}, "forms_pending": []}
```

  说明：第一趟 32/33——唯一红是「执法登记」的台账行还指着上一笔 HEAD（门要求
  「最新行 commit==HEAD∧干净树」，跑门本身才落行，故必跑两趟）；第二趟 33/33。
- `python3 py/lawcov.py check`：`[绿] 25 笔法源提交的变更全部有签核包覆盖`（本批 18 笔
  提交都在其中；本批不新增／修改公式文本与符号，快照面信号为空，故无需新签包）。
- 新门「语句链接」= `python3 py/formula_link.py --all`：**12/12 绿 + 一态覆盖 18/18 +
  负例两型被杀**，并在总门禁里 PASS。

## 六、诚实分类与残余面

1. **12 条里 9 条是定义式定理**（NPL-01 用 `rfl`，NPL-02/07/08/09/10/11/12/14 用
   `Iff.rfl`）：把条文从公理改写成了定义，定理为定义展开。侦察早已点名（§2.3「约 23
   条是定义式」）。本批新增的不是数学保证，而是 **「定理类型＝公式类型」的机器保证**
   ——此前连这一层都没有。
2. 3 条带实际推理：NPL-13（德摩根分支）、NPL-17（三构造子穷举）、NPL-05（由分定义
   推一步）。
3. **NPL-04 在模型下不成立**（canon 非单射），已登记 assumed 并点名反例；不补假设
   （加公理属方向类，人签）。
4. **运行时鸿沟照旧**：证的是 Lean 模型，不是 `runtime/` 实现。要声称「运行时符合公式」
   需 refinement／抽取，本批不做。
5. **gates 两趟才有 33/33**：「执法登记」门要求台账最新行锚 HEAD∧干净树；跑门本身
   才落行，所以第一趟必红在它、第二趟才绿（这是门的设计，不是本批新增的红）。
6. **签核口径**：本批不新增／修改任何公式文本、符号、种类、词册——签核快照面的信号为
   空，按 `signoff-policy` 无包可签；`lawcov` 实跑绿（25 笔法源提交的变更全部有既有
   签核包覆盖，本批未制造无覆盖变更）。内容类 E1 的输入是公式／符号变更；本批是证明
   与证书，两者都不进快照面。若要把「证明证书」纳入签核面，须改政策（人签方向类）。
7. **新增一件 provisional 登记**：`formula-link` 在 `model-coverage.toml` 记 provisional
   （先码后法候补，无独立在册法条锚），故演化黄牌基线照 F1／F2 先例上调一格（96→97）。

## 七、复制到下一本书要改哪几处

只需要 6 处，`py/` 一行不用改（语句闸与覆盖闸都是通用的）：

1. **写定义层** `core/law/axioms/models/<书>.lean`：为本书公式符号写 `def`，每个头部注
   出处（模型书条文号／`signature.toml`／`py/` 落点），头注写清模型边界；零 import。
2. **每条定理一个证明文件** `core/law/axioms/<FACT>.lean`：只写 `theorem F_<FACT> : …`
   与 `#print axioms`，不重复定义（定义层由检查命令前置）。
3. **每条一个链接件** `core/law/axioms/links/<FACT>.link.toml`：六格＋`prelude`，
   `statement` 用**证明文件里名字后到第一个 `:=` 的原文**（含绑定），`symbol_map`
   把公式符号指到定义层 Lean 名。
4. **模型书加证书** `[[formula_certificate]]`：`check = "python3 py/formula_link.py --check <FACT>"`
   （同一条命令既证定理又证语句链接），`hash` 用 `python3 py/certificates.py --print-hash`。
5. **未证的登记** `core/law/axioms/links/ASSUMED.toml`：`[scope].books` 加书名，
   每条写 `class`（a/b/c/d）、为什么证不动、什么条件重估。
6. **接门**：无（门是通用的）。若新书语义档未定型（`render_book_semantic` 报 fallback），
   先修类型面——语句闸 fail-closed，不拿旧骨架凑。

## 八、复算命令（单命令直跑）

```bash
cd sihankor-wt-b1-nameplate
~/.elan/bin/lean core/law/axioms/models/nameplate.lean          # 定义层，退出 0
python3 py/formula_link.py --all                                # 语句闸＋覆盖，12/12
python3 py/formula_link.py --selftest                           # 负例两型
python3 py/certificates.py                                      # 25 张证书
python3 py/four_numbers.py --md                                 # 公式级 12／模型级 5
python3 py/lean_sketch.py --all --semantic                      # 15 本 typed
python3 py/gates.py                                             # 33 道门
python3 py/lawcov.py check                                      # 法源覆盖
```
