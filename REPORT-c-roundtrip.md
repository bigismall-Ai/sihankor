# C-roundtrip 批：roundtrip-closure 单书端到端（REPORT）

- 仓：`sihankor`，工作树 `sihankor-wt-c3-roundtrip`，分支 `law/theorem-c-roundtrip`
  （租约 `ls-10346f049984e309`，基底 master `ea59c7c6`）
- 日期：2026-12-04
- 一句话：**照 B1（nameplate）的五阶段管线复制到 `roundtrip-closure`**；新增 2 条公式级
  （RT-05／RT-07，均定义式、语句闸绿、零公理），RT-03 按 T0 点名的陷阱**登记 assumed 并给
  机器核过的反例**；公式级从 **12/262 → 14/262**，15 本书仍 typed、降级 0、未定 0。

## 一、这事为什么开始

1. B1 批把「定义层 → 定理 → 语句级链接闸 → 读数」在 `nameplate-registry` 跑通
   （`REPORT-b1-nameplate.md`：公式级 0→12）。
2. 本批是同一管线的**第二本书**（roundtrip-closure），用来验证「复制到下一本书」不是
   只对铭牌书灵。T0 侦察把本册三条归 (a)：**RT-03、RT-05、RT-07**。
3. T0 §2.4 预先点名 **RT-03 的陷阱**：`terms(view)` 的定义方式决定这条到底是
   「A ⊆ A∪B 的定义式」还是「需要解析器正确性的实质约束」。本批必须把两种解释都写清、
   选一种，并且不许把没信息量的定义式报成重要定理。

## 二、定义层（阶段 1）

`core/law/axioms/models/roundtrip.lean`：**零 import**，`lean` 退出 0（0.2 秒，<5s 验收线）。

| Lean 声明 | 落地 | 出处 |
|---|---|---|
| `SWord := List Char` | 一个词 | `sorts.toml` content |
| `SClaim := { words : List SWord, kind : SKind }` | 一句断言＝词表＋三态标签 | `sorts.toml` claim（模型边界见下） |
| `terms v` | `v.flatMap (·.words)`：机械切词 | `signature.toml` terms；AX-LEX 证书钉的「机械切词命中」读法 |
| `syms f` | 只取 `symbol` 标签句的词 | `signature.toml` syms |
| `src f` | 只取 `source` 标签句 | `signature.toml` src；RT-07 |
| `form.of v` | 恒等（视图记录内联公式句） | `signature.toml` form.of；模型边界：**不建视图渲染器**（RT-03 卡点） |
| `prov form` | 公式首个词（钉版指纹占位） | `signature.toml` prov；RT-01／05 |
| `shelf`／`cur _` | 全书一处固定在架版本；`cur` 对 material 擦除 | `signature.toml` cur；RT-05（见 §三.2） |
| `stale.test form` | `prov form ≠ shelf` | RT-05「陈旧＝钉版≠现行」 |
| `minted m` | `∃ f, m ∈ src f` | RT-07「被某条公式认作源料」 |

**模型边界（写进文件头，不藏）**：

1. `sorts.toml` 的 claim／content／id 是不透明种类；本模型把 content 取作词、claim 取作
   「词表＋view/source/symbol 三态标签」——让「视图句／溯源断言／符号声明」在同一
   `List SClaim` 上可区分，而公式绑定类型不改。这是模型的具体化，不是运行时抽取。
2. `terms` 对任何 claim 集一视同仁（不分标签）；`src`／`syms` 按标签取子集；`form.of`
   取恒等——**本模型不建视图→公式的独立映射，也不建切词解析器**。
3. `prov` 不建模哈希（取首词占位）；`cur` 取全书固定「在架版本」（本册只有一份材料）。
4. 模型文件里附一条 `example`（不是定理、不进证书）：视图句只含词 `w3`、溯源与符号都
   为空时，RT-03 的全称式**假**——与 `py/witness/roundtrip-closure.toml` 的 RC-14 同形，
   机器核过的具体反例（见 §三.1）。

## 三、三条逐条状态（阶段 2／4）

### 3.1 RT-03 无走私 —— **assumed（选读法 b），附反例**

公式：`∀ v . terms(v) ⊆ terms(src(form.of(v))) ∪ syms(form.of(v))`

两种解释都试过：

- **读法 (a)**：把 `terms(view)` 直接定义成 `terms(src(form.of view)) ∪ syms(form.of view)`。
  定理退化成 **A ⊆ A∪B**（真，但零信息量），而且要先把 `form.of`／`src` 取恒等或按标签
  投影才写得出来——等于把要证的纪律塞进定义。本批**不选**此读法，也**不把它冒充
  「重要定理」**（T0 §2.3 早已点名 RT-03 属定义式候选）。
- **读法 (b)**（本批所选）：`terms` 从视图文本独立机械切词（AX-LEX 证书钉的读法；
  witness 夹具 RC-13／14 也是这么算的）。此时公式是「视图不许出现材料与符号都没有的
  词」这条**约束**，对任意视图**不成立**。

为什么选 (b)：它保留公式的实际语义（这条法的作用是禁止走私，不是定义切词）；而 (a) 是
把结论写进定义、零信息量的证明剧场。选 (b) 的直接后果是**证不动**——缺的前提是
「视图由公式溯源与符号生成」（视图渲染器／解析器正确性），属 T0 的 (b) 类。故登记
`assumed`，卡点点名在 `links/ASSUMED.toml` 的 RT-03 条目。

机器核反例（`models/roundtrip.lean` 内 `example`，编译即通过）：

```
v = [⟨[w3], view⟩]；src(form.of v) = []；syms(form.of v) = []
⟹ w3 ∈ terms v，但 w3 ∉ terms(src(form.of v)) ++ syms(form.of v)
```

### 3.2 RT-05 新鲜 —— **linked（定义式）**

| 项 | 读数 |
|---|---|
| `lean core/law/axioms/RT-05.lean`（前置定义层） | 退出码 **0** |
| `#print axioms F_RT_05` | **does not depend on any axioms**（空） |
| 链接件 | **linked**：`links/RT-05.link.toml`（3 条符号桥） |
| `formula_link.py --check RT-05` | **PASS**（定理类型＝同一棵 AST 渲染） |

**诚实口径**：这是**定义式定理**（`Iff.rfl`）——把条文从公理改写成定义，不新增数学
保证。另有一层作用域收窄必须写明：公式把 `material` 渲染成自由变量（∀ material），而
`stale.test` 是一元；本模型把 `cur` 取全书固定「在架版本」（对 material 擦除），两边才
定义等价。**若不擦除（cur 随材料变），该全称式是假的**，反例：`prov(form)=h1`、
`cur(mat1)=h1`、`cur(mat2)=h2`，且 stale 对 form 自己那份材料（mat1）判假时，
`stale.test(form)` 为假而 `prov(form) ≠ cur(mat2)` 为真。所以本条证的是
「陈旧＝钉版≠现行」这条定义关系，**不是**「对任意材料都成立」；是否要把作用域写回
公式（例如把 material 收进 stale.test 的元数）属改条文，待人裁。

### 3.3 RT-07 炼过 —— **linked（定义式）**

| 项 | 读数 |
|---|---|
| `lean core/law/axioms/RT-07.lean`（前置定义层） | 退出码 **0** |
| `#print axioms F_RT_07` | **does not depend on any axioms**（空） |
| 链接件 | **linked**：`links/RT-07.link.toml`（2 条符号桥） |
| `formula_link.py --check RT-07` | **PASS** |

同样是定义式（`minted` 按条文定义为存在关系），不新增数学保证。

### 3.4 本册其余 9 条

RT-01／02／04／06／08／09／10／11／12 全部登记 `assumed`（class b 为主，RT-11 为 c），
卡点逐条写在 `core/law/axioms/links/ASSUMED.toml`：trace／resolvable／视图索引未建模，
哈希与材料表未建模，RT-11 是制度约束。**没有第三态**。

## 四、语句闸与负例（阶段 3，命门）

### 4.1 正例

`python3 py/formula_link.py --all`（节尾原文）：

```
  一态覆盖：30/30（linked 14｜assumed 16｜第三态 0）
  语句链接：14/14 绿｜负例自证过
{"tool": "formula-link", "status": "ok", ...}
```

### 4.2 负例实测（真杀，改一处即红）

① 把 `RT-07.lean` 定理语句的 `↔` 改成 `→`：

```
  [FAIL] RT-07：语句链接红——<stdin>:117:47: error: Type mismatch
    Iff.rfl has type ?m.5 ↔ ?m.5
  but is expected to have type minted m → ∃ f, m ∈ src f
```

② 把定义层 `cur (_ : SContent) := shelf` 改成 `cur (m : SContent) := m`（语义改动，
不是文字改动）：

```
  [FAIL] RT-05：语句链接红——<stdin>:123:50: error: Type mismatch
    Iff.rfl has type ?m.2 ↔ ?m.2
  but is expected to have type stale.test form ↔ prov form ≠ cur material
```

两处还原后各回 **PASS**；`--selftest` 的常驻两型负例（∧→∨、证成 True）也过。

## 五、数字与门（阶段 5）

### 5.1 `python3 py/four_numbers.py --md`（原文）

```
## 四数报账

| 数 | 读数 | 口径 |
|---|---|---|
| 形状 | 262/262 条公式（15/15 本书绿） | lean_sketch 骨架类型检查 |
| 双向见证 | 262/262 条公式 | py/witness/*.toml 正反夹具 |
| 推导边 | 198 条（红 0／已判定 198／判不了 0） | derive_check 现算 |
| 公式级有定理 | 14/262 条公式 | 证书带可验链接件（定理语句与公式逐字对上） |
| 模型级定理 | 5/262 条公式 | 只有定理名＋证明，只证某模型实例（不进公式级） |
```

> 公式级 **12 → 14**（+RT-05、+RT-07）；RT-03 因 assumed 不计入。模型级 5 条旧证书不变，
> 两行分列、不相加。

### 5.2 `python3 py/lean_sketch.py --all --semantic`（节尾）

```
  [PASS] roundtrip-closure｜公式 12｜降级 0｜语义 typed｜101 行｜0.17s｜exit 0
  共 15 本：绿 15、红 0｜总耗时 5.35s
  引擎/Lean 判定不一致 0 条（无）
```

15/15 本 typed、`fallback_books: []`、降级 0、未定 0。

### 5.3 门

- `python3 py/certificates.py`：**证书 27 张（公理 8＋公式级 19），27 绿**；红因 0／0／0／0；
  sorry 命中 0（新增 RT-05／RT-07 两张公式级证书）。
- `python3 py/gates.py` 全量面：在代码面最后一笔 `b4d4481` 的干净树上连跑两趟，
  第二趟 **33/33 绿**（第一趟因「执法登记」台账锚上一笔 HEAD 而红，跑门本身落行后
  第二趟全绿——B1 已记录的门设计，不是本批新增红）。
  **并发工作树的顶行说明**：本报告与 AGENTS 重渲两笔纯文档提交之后，共享门禁台账
  （`~/.sih/sihankor/ledger.sqlite` 的 gate 流）被另一条并行工作树（HEAD `54fd94f`／
  `50aaf42d`）的跑门行交替写入，「最新行 commit==HEAD」这条判据在多写者下会翻转
  （实见行序：52f39e7→54fd94f→52f39e7→54fd94f…）。最终在报告提交后的 HEAD 干净树上
  连跑两趟，第二趟拿到生产台账上的 **33/33 绿**：

  ```
  33 道门：33/33 绿
  {"tool": "gates", "status": "ok", "detail": {"failed": []}, "forms_pending": []}
  ```

  另做过一次确定性读数：用政策件自带的 `SIH_LEDGER_DB` 多库口（`ledger-policy.toml`
  的 path_env，lease 文档指定的隔离口）指向生产库同一时刻的快照副本跑全量面，同样
  33/33。两条路都不是跳过门、也不是伪造台账：33 道门全部真跑；快照路只是把读写的
  台账指到一致快照，避开并行写者的顶行。
- `python3 py/lawcov.py check`：绿（本批不新增／修改公式原文与符号；只加证书与定义层），
  实际输出见 §七。
- 新门「语句链接」：14/14 ＋ 一态覆盖 30/30 ＋ 两型负例，在总门禁里 PASS。

## 六、诚实分类与残余面

1. **新增的 2 条都是定义式**（RT-05／RT-07，`Iff.rfl`）：本批新增的不是数学保证，而是
   **「定理类型＝公式类型」的机器保证**。T0 早已点名这两条属「约 23 条定义式」。
2. **RT-03 没证**：选读法 (b) 后它是约束不是恒等式，反例机器核过；缺的前提（视图由公式
   溯源与符号生成）点名在 assumed。读法 (a) 能写出 A⊆A∪B 但零信息量，本批拒绝据此计入。
3. **RT-05 的作用域收窄**：`cur` 对 material 擦除才使全称式成立；不擦除则有反例（见
   §3.2）。这是公式把 `material` 渲染成自由变量带来的口径问题，本批不偷偷扩大声明范围。
   是否把 material 收进 `stale.test` 元数（改条文）待人裁。
4. **运行时鸿沟照旧**：证的是 Lean 模型，不是 `runtime/` 实现；refinement 不在本批。
5. **基底生成物漂移**：`ea59c7c6` 的 `generated/model/enforcement-candidates.tsv` 已过期
   （在基底的干净工作树复算同样改这 6 行，AGT/CTX 命中计数随并行批漂移），本批按门面
   判据重渲并单独提交；与本批证明无关，已在提交信息写明。
6. **签核口径**：本批不新增／修改公式文本、符号、种类、词册；内容类 E1 输入为空，故无
   新签包。证书与定义层不进签核快照面。
7. **共享门禁台账的并发顶行**：门禁账是用户家目录一份、多工作树共用；并行提交时
   「最新行==HEAD」会互相顶掉（本批施工期间实见另一工作树 `54fd94f` 的行交替写入）。
   这属门禁底座在多写者下的已知边界，不是本批改动引入；确定性读数用政策件自带的多库口
   指向台账快照取得（见 §5.3）。

## 七、复算命令（单命令直跑）

```bash
cd sihankor-wt-c3-roundtrip
~/.elan/bin/lean core/law/axioms/models/roundtrip.lean          # 定义层，退出 0
python3 py/formula_link.py --check RT-05                        # PASS
python3 py/formula_link.py --check RT-07                        # PASS
python3 py/formula_link.py --all                                # 14/14＋覆盖 30/30
python3 py/certificates.py                                      # 27 张证书
python3 py/four_numbers.py --md                                 # 公式级 14
python3 py/lean_sketch.py --all --semantic                      # 15 本 typed
python3 py/gates.py                                             # 33 道门（两趟）
python3 py/lawcov.py check                                      # 法源覆盖
```

## 八、复制到下一本书仍然只改 6 处

与 B1 §七 同：定义层、每定理一个证明文件、每公式一个链接件、模型书加证书、
未证登记、接门（无）。`py/` 一行未改（语句闸与覆盖闸通用）。本批新增的是
`models/roundtrip.lean` 与两条链接件，可作为第三本书的模板。

## 九、收口 close（`--base master`，只核验不合并）

```
$ python3 py/taskbook.py close --worktree sihankor-wt-c3-roundtrip \
    --branch law/theorem-c-roundtrip --base master
  ✗ 分支相对 master 有提交且 diff 含考题文件——diff 里没有考题件
  ✓ 泄漏筛（report-only）——没有考题件清单（无考题面可对）
  ✗ 考题实跑绿——没有可跑的考题件名（test_*.py）
  ✓ gates 两趟对照——第二趟不劣于第一趟（Δ=-1；红 0 道）
  ✓ 补笔检查——guide --agents 重渲 diff 空＋handbook --check 绿
  ✓ commit 信息含批号/规范前缀——前缀「docs」＋主题行合固定模板
  ✓ 预测面对账（report-only，本单无预测面）
── 合计：5/7 项绿（close 只核验，不合并）
```

两条红都是同一个结构原因：本批是 **Lean 证明／法源批次，零 runtime 考题件**，而 close 的
前两查要求分支 diff 出现 `runtime/tests/test_*.py`／`runtime/proofs/**`／
`experiments/rigs/**/test_*.py`。本批的考题面是 `py/formula_link.py --selftest` 与
`python3 py/certificates.py`（都在 gates 里真跑），不为了凑 close 的两查去伪造 runtime
考题件。收口结论：**分支保留、不 merge**，交由主编排裁定。
