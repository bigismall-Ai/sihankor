# U2 context 批报告：上下文册四条入公式级

- 仓：`sihankor`｜分支 `law/thm-context`｜租约 `ls-998de942b0733ba5`｜基底 `master`
- 日期：2026-12-04
- 一句话：**context 书从「零条公式级」变成 4 条 linked**（CTX-06／07／23／28），
  四条定理类型都经同一棵 AST 的语句闸验过；`#print axioms` 全为 `[propext]`，
  零 `sorry`、零 `axiom` 冒充；15 本书仍全 typed、降级 0。

## 一、这事为什么开始

1. B1 批（`REPORT-b1-nameplate.md`）把「定义层 → 定理 → 语句闸 → 读数」整条管线在
   **nameplate** 书上跑通（12/262 公式级）；C-ledger 与 C-roundtrip 两批照抄到
   **ledger**、**roundtrip-closure** 两本。
2. T0 侦察（`experiments/rigs/theorem-line/T0-scout.md` §2.3）把 262 条公式分四档：
   (a) 纯结构恒等 33 条／(b) 建模后可证 122 条／(c) 业务约束 85 条／(d) 需 mathlib 22 条。
   context 书被点名归 (a) 的四条是 **CTX-06、CTX-07、CTX-23、CTX-28**；其中
   CTX-06／07 是 T0 明说「真有信息量的少数条目」之一（§2.3「真正有信息量的结构定理
   约 9–10 条」里 context 只占这两条），CTX-23／28 被 T0 归入「定义式／枚举闭集」那一刀。
3. 本批（U2 context 轨）＝把同一套管线照抄到 context 书，按 T0 点名的四条落地；
   同批的 ledger／nameplate／roundtrip 已由 B1／C 批覆盖，所以本批不改 `py/` 一行。

## 二、定义层（`core/law/axioms/models/context.lean`）

零 import（核心档），`~/.elan/bin/lean` 退出 0。符号落地与出处：

| Lean 声明 | 落地 | 出处 |
|---|---|---|
| `inductive Content` | 原文 `raw`（名字标签＋引用集＋槽位）／摘要 `digest`（标签＋原文＋引用掩码＋槽位） | `sorts.toml` content「一段可存可取的内容」；`signature.toml` content 种类 |
| `maskFilter` | 按掩码从原列挑子列（短截断、长忽略） | CTX-06「摘要只能引用原文已有的内容」的构造读法 |
| `ctx.refs` | `Content.refs`：raw 取自身；digest 取 `src.refs` 的掩码子列 | `signature.toml` `ctx.refs : content -> set content` |
| `original` / `summary` | 摘要的原文投影／digest 谓词（raw 恒假） | 同上 `original`／`summary` |
| `SId := Nat` | 代理标识（只用于区分代理） | `sorts.toml` id |
| `structure Handoff` | 一轮交接：父／子／时刻／父上下文／明借清单／子上下文／裁留掩码＋构造方程 `built`＋父子不同代理 `ne` | CTX-07；`signature.toml` handoff／ctx／shared |
| `theHandoff`（opaque） | 世界里那一轮交接（值不在模型内展开；定理对任意 `Handoff` 成立） | 照 PGL-03 `opaque ledgerModel` 先例 |
| `ctx` / `shared` / `handoff` | 由同一个 `theHandoff` 投影 | CTX-07 三个符号 |
| `dropWhyTags` / `dropWhys` / `W` | 逐出 why 闭集：逐字取 `core/law/context-kinds.toml [dropped_why].closed` 六值（context-kinds@10 面） | CTX-23 的 `W`；数据件改闭集即改此处 |
| `Eviction` / `evictOK` / `evictionsFrom` | 逐出申请＋闸（why 标签须在闭集内）＋过闸登记 | CTX-23；`py/context_assembler.py` 越闭集即拒装 |
| `dropped` / `labeled` / `why` | 过闸登记上的投影（含 foldr 规格 `why_spec`） | CTX-23 三个符号 |
| `Candidate` / `admitOK` / `admitted` / `selected` | 入选申请＋闸（`declared_slot` ∧ `slot_of ∈ slots`）＋过闸登记 | CTX-28；`py/context_assembler.py` 装配入口 |
| `slots` | 本轮槽位闭集：`opaque theSlotBook` 的投影（外部输入，模型不发明数值） | CTX-28 的 `slots`；任务书 skeleton.slots |
| `hasNat` / `hasNat_sound` | 槽位闭集布尔查表＋「查表在则真在」桥（自证版，避开库里带 Quot.sound 的 Decidable 成员实例） | CTX-28 闸的落地 |

**模型边界（写进文件头，不藏）**：

1. `sorts.toml` 把 content 记作不透明种类；本模型把「一条内容」实现为归纳类型
   `Content`（raw／digest）。证的正是这套构造上的算术，不是运行时 `py/` 实现的
   refinement——「装配器逐行符合模型门」没有证（照既有先例如实声明）。
2. 内容名以 tag（String）为主键；「同一条内容」的判定取 tag 相等（`sorts.toml` 的
   content 没有可判等，照 ledger 先例声明）。
3. CTX-07 只建**一轮一次交接**（父 a → 子 b、时刻 t）；其他代理／其他时刻上下文取空
   （不在本条公式取值面）。交接要求父子不同代理（`ne`）是「交接」一词的模型边界。
4. CTX-28 的槽位闭集是每轮外部输入，`opaque` 承接、模型不发明数值。

## 三、四条逐条状态

| fact_id | 标签 | 状态 | 证明性质 | `#print axioms` |
|---|---|---|---|---|
| CTX-06 | 摘要保引用 | **linked** | 内容分两支：原文前件假（空真）；摘要用 `mem_maskFilter` 把掩码子列成员拉回原列（真证明，非 rfl） | `[propext]` |
| CTX-07 | 交接不扩权 | **linked** | 交接构造方程 ⟹ 子上下文＝父上下文掩码子列++明借；子列⊆父列，故整体⊆父∪明借（真证明，非 rfl） | `[propext]` |
| CTX-23 | 凡逐出必标类 | **linked** | 过闸登记投影：`labeled` 由映射成员接出；`why` 由 `foldr_why_spec` 拉到某条命中条目，其 why 标签过闸即∈闭集，再经 `mem_dropWhys_of_tag` 拉成「内容∈W」 | `[propext]` |
| CTX-28 | 注入槽位声明 | **linked** | 过闸条目拆开 Bool 合取得两条条件；槽位成员由 `hasNat_sound` 接出 | `[propext]` |

**四条全部 linked，无一 assumed**。链接件状态（C1 三处文字对表）：

```
CTX-06 linked | 链接件齐全：core/law/axioms/links/CTX-06.link.toml（3 条符号桥）
CTX-07 linked | 链接件齐全：core/law/axioms/links/CTX-07.link.toml（3 条符号桥）
CTX-23 linked | 链接件齐全：core/law/axioms/links/CTX-23.link.toml（4 条符号桥）
CTX-28 linked | 链接件齐全：core/law/axioms/links/CTX-28.link.toml（4 条符号桥）
```

## 四、诚实边界（先读这一节）

1. **CTX-06／07 是真结构定理，不是定义式平铺**。CTX-06 的模型是「摘要按掩码从原文
   引用里挑」，包含关系是构造的后果；把摘要的 refs 改成 `keep ++ src.refs`（允许新增）
   定理立刻假——这条模型没有把结论写进定义。CTX-07 的 `Handoff.built` 是**构造方程**
   （子＝父掩码子列++明借），不是包含关系本身；证明用 `mem_maskFilter` 与
   `List.mem_append` 推出来。两处都不含常函数、不丢分支。
2. **CTX-23／28 是「闸正确性」定理（T0 归定义式那一刀）**。这两条的模型把「逐出／入选」
   落成**申请过闸才落账**的登记路径：闸是运行时的检查程序（why 须在闭集内／须声明槽位
   且在闭集内），定理说「过闸登记里只会有满足条件的条目」。它们**不增加新的数学保证**
   （T0 §2.3 已点名 CTX-23／28 属定义式／枚举闭集），保证的是「条文与执法闸对得上」。
3. **`W`／`slots` 是符号桥，不是自由变量**——这条要用户知情：
   - 公式原文 `why(s) ∈ W`、`slot_of(s) ∈ slots` 里的 `W`／`slots`，在 Lean 渲染面
     会被当成**自由变量 universally 绑定**。若照字面读「任意 W／任意 slots」，两条公式
     **是假的**——具体反例：`W = []` 且 `dropped s t` 成立时 `why s ∉ W`；`slots = []`
     且 `selected s t` 成立时 `slot_of s ∉ slots`（witness 夹具 `C-CTX-23-a3`／
     `C-CTX-28-c` 正是这类越界反例的有限赋值版）。
   - 本批按 NPL-17 的**符号桥先例**（deny／ask／allow 也是公式里的常量标记，链接件把它
     们指到定义层常量）把 `W` 指到「数据件声明的闭集」、`slots` 指到「本轮任务书声明的
     槽位闭集」。于是证的是「相对声明闭集的闸正确性」，与 gloss「why ∈ 数据件闭集」
     「槽位在闭集内」一致。
   - **如果用户的意图是字面「任意 W／slots」**，这两条必须退回 assumed（公式为假，
     反例如上），不能算 linked。这一条请用户裁定；本批按数据件口径落 linked，并在此
     显式留痕，不藏在定义里。
4. **运行时鸿沟照旧**：证的是 Lean 模型，不是 `py/context_assembler.py`。装配器的
   `check_dropped_why`／`check_handoff`／摘要 refs 校验与模型门（`evictOK`／`admitOK`／
   `Handoff.built`）逐行一致没有证；要声称「运行时符合公式」需 refinement／抽取，本批不做。
5. **CTX-23 的闭集是 context-kinds@10 面**（六值）。数据件修订闭集时，本模型
   `dropWhyTags` 与证明须同批重跑——这是「闭集住数据件」的必然代价，已在文件头与
   链接件注明。

## 五、验收输出（真实，逐条可复算）

### 5.1 定义层与逐条 Lean 退出码／`#print axioms`

证明文件按 B1 约定只写 theorem（定义层由检查命令前置），故「逐条 lean」按
`定义层＋证明` 拼接跑（与 `py/formula_link.py` 组装同形）：

```
=== 定义层 models/context.lean
exit=0
=== CTX-06（定义层前置＋证明）
'F_CTX_06' depends on axioms: [propext]
exit=0
=== CTX-07（定义层前置＋证明）
'F_CTX_07' depends on axioms: [propext]
exit=0
=== CTX-23（定义层前置＋证明）
'F_CTX_23' depends on axioms: [propext]
exit=0
=== CTX-28（定义层前置＋证明）
'F_CTX_28' depends on axioms: [propext]
exit=0
```

### 5.2 语句链接（同一棵 AST 渲染 + 负例）

```
$ python3 py/formula_link.py --check CTX-06
  [PASS] CTX-06：定理类型＝同一棵 AST 渲染（F_CTX_06）
$ python3 py/formula_link.py --check CTX-07
  [PASS] CTX-07：定理类型＝同一棵 AST 渲染（F_CTX_07）
$ python3 py/formula_link.py --check CTX-23
  [PASS] CTX-23：定理类型＝同一棵 AST 渲染（F_CTX_23）
$ python3 py/formula_link.py --check CTX-28
  [PASS] CTX-28：定理类型＝同一棵 AST 渲染（F_CTX_28）

$ python3 py/formula_link.py --selftest
  负例自证：过（正例 1＋坏料 2）
{"tool": "formula-link", "status": "ok", ...}
```

**本批自加负例**（在内存里改证明正文，不落盘）：把 CTX-06 定理结论里的包含方向
反过来（`ctx.refs x → ... ctx.refs (original x)` 换成反向）后实跑：

```
mutated_ok= False
CTX-06：语句链接红——<stdin>:360:6: error: 'show' tactic failed, pattern
["<stdin>:360:6: error: 'show' tactic failed, pattern", '<stdin>:369:120: error: Type mismatch']
```

→ 改一个方向即红且点名 CTX-06（闸真杀，不是自证）。

`python3 py/formula_link.py --all`：

```
  一态覆盖：66/66（linked 23｜assumed 43｜第三态 0）
  语句链接：23/23 绿｜负例自证过
{"tool": "formula-link", "status": "ok", ...}
```

（本批新增 linked 4 条：CTX-06／07／23／28；context 书入线后其余 25 条如实登记
`core/law/axioms/links/ASSUMED.toml`，逐条写 class／reason／revisit。）

### 5.3 `four_numbers`

```
## 四数报账

| 数 | 读数 | 口径 |
|---|---|---|
| 形状 | 262/262 条公式（15/15 本书绿） | lean_sketch 骨架类型检查 |
| 双向见证 | 262/262 条公式 | py/witness/*.toml 正反夹具 |
| 推导边 | 198 条（红 0／已判定 198／判不了 0） | derive_check 现算 |
| 公式级有定理 | 23/262 条公式 | 证书带可验链接件（定理语句与公式逐字对上） |
| 模型级定理 | 4/262 条公式 | 只有定理名＋证明，只证某模型实例（不进公式级） |
```

（公式级 19 → 23，本批 4 条；模型级 4 条不变。）

### 5.4 `lean_sketch --all --semantic`

```
  [PASS] context｜公式 29｜降级 0｜语义 typed｜228 行｜0.57s｜exit 0
  ...（其余 14 本同形）
  共 15 本：绿 15、红 0｜总耗时 14.52s
  引擎/Lean 判定不一致 0 条（无）
  fallback_books: []
```

**证定理没有把类型面弄坏**：15/15 仍 typed、降级 0、未定 0。

### 5.5 证书门与总门禁

```
$ python3 py/certificates.py
  证书 35 张（公理 8＋公式级 27），35 绿；红因：证明失败 0／环境缺件 0／未跑 0／axioms 未解析 0；sorry 命中 0

$ python3 py/gates.py        # 在报告提交的干净 HEAD 上
  ...
  33 道门：33/33 绿
{"tool": "gates", "status": "ok", "detail": {"failed": []}, "forms_pending": []}
```

（说明：门禁台账是本机共享 SQLite（`~/.sih/sihankor/ledger.sqlite`），同机并行
worktree 也在写；台账要求「最新行 commit==HEAD∧干净树」，跑门在末行落行、落行前读的
是上一趟的行，故需在干净 HEAD 上**多跑一趟**才轮到自己这一行——这是门的设计，不是本批
新增的红。上一趟 32/33，唯一红就是「执法登记」台账行还锚着上一笔；本趟 33/33。）

### 5.6 法源覆盖

```
$ python3 py/lawcov.py check
  [绿] 28 笔法源提交的变更全部有签核包覆盖
{"tool": "lawcov", "status": "ok", "detail": {"base": "9b8b65c4...", "head": "dd894096...", "commits": 75, "red_commits": [], "uncovered": 0}, ...}
```

本批不新增／修改公式文本与符号（只加证书、定义层、证明、链接件与 assumed 登记），
签核快照面信号为空，按 `signoff-policy` 无新包可签；lawcov 实跑绿。

## 六、残余面与下一步

1. **context 书 25 条仍 assumed**（CTX-01～05、08～22、23-full、24～27）：逐条写好
   class／reason／revisit 在 `ASSUMED.toml`，没有第三态。其中 CTX-01／02／12／16／17／22
   等属 (b)「需建模后可证」（分节／预算／哈希／渲染），CTX-09／13／15／18／19／20／21／
   23-full 属 (c) 业务约束。
2. **CTX-06／07 的「真结构」只在模型内**：摘要器的掩码选择、交接的裁留谓词都是模型参数；
   运行时装配器的实际裁留／摘要行为是否落在模型允许的形状内，需要 refinement 才能声称。
3. **CTX-23／28 的 W／slots 读法**（§四.3）请用户裁定：若坚持「任意 W／slots」的字面读法，
   两条退回 assumed；本批按数据件口径 linked，反例已留痕。
4. 本批不动 `py/`；语句闸与覆盖闸都是通用件。

## 七、复算命令（单命令直跑）

```bash
cd sihankor-wt-u2-ctx
~/.elan/bin/lean core/law/axioms/models/context.lean          # 定义层，exit 0
python3 py/formula_link.py --check CTX-06                      # 四条逐条
python3 py/formula_link.py --check CTX-07
python3 py/formula_link.py --check CTX-23
python3 py/formula_link.py --check CTX-28
python3 py/formula_link.py --all                               # 23/23 绿＋一态覆盖 66/66
python3 py/formula_link.py --selftest                          # 负例两型
python3 py/certificates.py                                     # 35 张证书
python3 py/four_numbers.py --md                                # 公式级 23／模型级 4
python3 py/lean_sketch.py --all --semantic                     # 15 本 typed
python3 py/gates.py                                            # 33 道门
python3 py/lawcov.py check                                     # 法源覆盖
```

## 八、提交清单

| 提交 | 内容 |
|---|---|
| `4391362` | 定义层 `models/context.lean`＋context 入线（scope＋25 条 assumed）＋CTX-06 |
| `f434cac` | CTX-07 交接不扩权 |
| `ada52841` | CTX-23 凡逐出必标类 |
| `988e5333` | CTX-28 注入槽位声明 |
| `dd894096` | 证明账 `generated/lean/axioms-used.tsv` 重渲（54 行） |
| 本报告 | `REPORT-u2-context.md`＋AGENTS 重渲 |
