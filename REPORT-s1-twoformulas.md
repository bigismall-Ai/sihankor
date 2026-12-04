# REPORT-s1-twoformulas（S1 两条公式补条件：NPL-04／RT-05）

工作树：`sihankor-wt-s1-fix2`｜分支：`law/fix-npl04-rt05`（基底 master@88d4752b）
裁定：2026-12-04 用户裁定——**两条都按「补条件」改**（不是改结论，是把默认前提说全），走内容签。

## 一、为什么要改（前因后果）

这两条公式在公式级线上卡住，根子都不是「结论错」，而是「默认前提没写全」：

- **NPL-04 合法共存**：原式拿 `spec` 原文不等当条件。但 NPL-02 的判重按 `canon(spec)` 比，
  NPL-08 的可共存又是 `coexist ⟺ ¬dup`；三条放一起就打架——`' a'` 与 `'a'` 原文不同、
  规范形相同，按 NPL-02 是重复，按原 NPL-04 却该共存。
- **RT-05 新鲜**：原式写 `≠ cur(material)`，`material` 是自由变量；模型里只有把 `cur`
  写成常函数（把 material 参数擦掉）才能让全称式成立。那是「定义凑公式」，不是证明，
  所以 C-roundtrip 批已把 RT-05 撤出公式级、登记 assumed 待裁。

本批只做一件事：把这两处前提补进公式本体，再按定义式证成。

## 二、改了哪两句

### NPL-04（nameplate-registry）

- 旧：`sig(i) = sig(j) ∧ spec(i) ≠ spec(j) → coexist(i, j)`
- 新：`sig(i) = sig(j) ∧ canon(spec(i)) ≠ canon(spec(j)) → coexist(i, j)`
- 身份：`si:94e3063128467ba8` → `si:72fcdcdbb3c17940`
- 依据：与 NPL-02 判重、NPL-08 可共存对齐；规格身份按规范形比，不按原文逐字比。

证明：`core/law/axioms/NPL-04.lean`（定义式，由 `coexist := ¬dup` 与 `dup` 的
`canon` 条件直接展开）。链接件：`core/law/axioms/links/NPL-04.link.toml`（linked）。

### RT-05（roundtrip-closure）

- 旧：`stale.test(form) ⟺ prov(form) ≠ cur(material)`
- 新：`stale.test(form) ⟺ prov(form) ≠ cur(mat_of(form))`
- 新增符号：`mat_of : set claim -> content`（「这份公式对应哪份材料」），
  已入 `core/law/signature.toml`（kind=function，arity=1，role=primitive）。
- 身份：`si:15c6625bf745ffc6` → `si:f565f6fa5ad36a57`
- `stale.test` 元数不变（仍是 `set claim`），RT-06 不受影响。

模型落地（`core/law/axioms/models/roundtrip.lean`）——**没有再用常函数糊**：

- claim 增两类标签：`material`（词面＝这份公式认的材料）、`mint`（词面＝铸成时记下的指纹）。
- `mat_of` 从 `material` 标签投影材料内容；`prov` 从 `mint` 标签投影指纹；
  两者都随公式内容变，不是恒常。
- `cur` 取**内容寻址**读法（AX-HASH 单射的落地）：材料当前指纹即其内容，故 `cur m := m`。
  这不是常函数：材料不同则当前指纹不同。
- `stale.test` 定义成 `prov f ≠ cur (mat_of f)`，并在文件末给一真一假两例
  （`freshForm` / `staleForm`），机器核过，证明不空转。

证明：`core/law/axioms/RT-05.lean`（定义式 `Iff.rfl`）。
链接件：`core/law/axioms/links/RT-05.link.toml`（linked）。

## 三、验收读数（真实输出）

### 1. 两条定理都过、`#print axioms` 空

`python3 py/formula_link.py --check NPL-04`：

```
[PASS] NPL-04：定理类型＝同一棵 AST 渲染（F_NPL_04）
'F_NPL_04' does not depend on any axioms
```

`python3 py/formula_link.py --check RT-05`：

```
[PASS] RT-05：定理类型＝同一棵 AST 渲染（F_RT_05）
'F_RT_05' does not depend on any axioms
```

`python3 py/formula_link.py --all` 末段：

```
[PASS] RT-05：定理类型＝同一棵 AST 渲染（F_RT_05）
'F_RT_05' does not depend on any axioms
[PASS] RT-07：定理类型＝同一棵 AST 渲染（F_RT_07）
'F_RT_07' does not depend on any axioms
一态覆盖：37/37（linked 18｜assumed 19｜第三态 0）
语句链接：18/18 绿｜负例自证过
```

（NPL-17 的 `propext` 是既有条目，与本批无关；本批两条均零公理。）

### 2. 公式级 16 → 18

`python3 py/four_numbers.py --md`：

```
| 形状 | 262/262 条公式（15/15 本书绿） |
| 双向见证 | 262/262 条公式 |
| 推导边 | 198 条（红 0／已判定 198／判不了 0） |
| 公式级有定理 | 18/262 条公式 |
| 模型级定理 | 4/262 条公式 |
```

基线 16/262 → 本批 18/262（NPL-04、RT-05 各加一）。

### 3. 15 本仍 typed、降级 0

`python3 py/lean_sketch.py --all --semantic`：

```
语义档：开｜种类 18｜已定类型符号 602｜未定类型符号 9
共 15 本：绿 15、红 0｜总耗时 6.45s
```

逐本每行仍是 `降级 0｜语义 typed`（agent-runtime／anchor-algebra／blobstore／context／
evidence／evolution-control／intent／layer-boundary／lease／ledger／memory／
nameplate-registry／roundtrip-closure／session-convergence／tide-transaction）。

### 4. 语句链接负例：改一处必须红

把 RT-05 的公式临时从 `≠` 改成 `=`（只改一个字符），`python3 py/formula_link.py --check RT-05`：

```
[FAIL] RT-05：语句链接红——<stdin>:172:95: error: Type mismatch
  F_RT_05 form
has type
  stale.test form ↔ prov form ≠ cur (mat_of form)
but is expected to have type
  stale.test form ↔ prov form = cur (mat_of form)
```

随后用 `git checkout -- core/mathematical-model/roundtrip-closure.toml` 原样恢复。

### 5. 门禁 33/33

`python3 py/gates.py`（本 HEAD，干净树）：

```
33 道门：33/33 绿
{"tool": "gates", "status": "ok", "detail": {"failed": []}, "forms_pending": []}
```

说明：门禁台账默认写全局 SQLite（`~/.sih/sihankor/ledger.sqlite`），本机同时有其它
工作树在跑门，全局台账末行会被别的 HEAD 覆盖，导致「执法登记」误报「台账过旧」。
本次用设备自带的多库开关 `SIH_LEDGER_DB` 指到本工作树的隔离库，连跑两趟
（第一趟落本 HEAD 的行，第二趟判读）得到上面的 33/33；其余 32 道门两趟都是实跑绿。

## 四、身份变更申报（rebases）

- `core/law/rebases/s1-twoformulas-npl04.toml`：NPL-04 旧→新，理由「补 canon」。
- `core/law/rebases/s1-twoformulas-rt05.toml`：RT-05 旧→新，理由「补 mat_of 材料作用域」。
- `ASSUMED.toml` 已把 NPL-04／RT-05 从未证登记移除（两条均已证成）。
- 裁定叙事：`core/law/rulings/s1-twoformulas.md`（待签）。

## 五、内容签（E1 代签）

- 证据包：`generated/model/signoff-evidence-packets/s1-twoformulas.json`
- 包哈希：`ph:6feba9a5c0b96a0b`｜证据摘要：`ed:f28f30e9ecffc424`
- 七件全过、`missing` 空：见证双向（NPL-04／RT-05 正反例齐）／推导反例（波及 2 边、红 0）／
  语义档（降级 0）／身份波（两条均有 rebase 申报）／语义差（2 条公式＋1 个新符号逐条）／
  期望假（NP-06、RC-09）／潮汐闭合（本批无删除，不要求）。
- 命令：

```
python3 py/signoff.py sign ph:6feba9a5c0b96a0b \
  --delegate m:b52f906d5e9018e0 --actor d \
  --reason "S1 两条公式补条件：NPL-04 补 canon（与 NPL-02/08 对齐）、RT-05 补 mat_of 材料作用域（stale.test 元数不变，RT-06 不动）；两条均证成公式级，降级 0"
```

- 落账：`delegated_signed`，tier E1，用次 **22/500**；`signoff.py check` 151/151 绿；
  `lawcov` 27 笔法源提交全覆盖、`uncovered=0`。

## 六、提交

| 提交 | 内容 |
|---|---|
| `2d25825` | NPL-04 补 canon 条件＋证明＋链接件＋rebase＋裁定＋见证 |
| `16283ea` | RT-05 补 mat_of 材料作用域＋证明＋链接件＋rebase＋符号表＋见证 |
| `7bd0587` | 内容签代签落账＋内核对表／证书账随批重渲 |
| `6dd42cb` | 执法候选面随新证明件重渲 |
| 本报告提交 | 报告＋AGENTS 重渲 |

## 七、收口与遗留

- `python3 py/taskbook.py close --base master`：**5/7 绿、2/7 红**。两条红都是结构性的——
  本轨是法条/证明轨，没有 runtime 考题件，故「diff 含考题件」「考题实跑」两项无对象；
  其余五项（泄漏筛、gates 两趟对照、补笔检查、commit 模板、预测面对账）全绿。本轨不 merge。
- 未做：不改任何结论；不动 RT-06；不引新公理；不用 `sorry`／`axiom` 冒充。
- 后续：由主编排复核后按 `close --base master` 收口，决定是否 merge。
