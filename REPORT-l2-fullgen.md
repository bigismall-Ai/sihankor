# L2 完整泛型施工报告（law/full-generic）

> 为什么开始：G1 设计书（`SPEC-generic-types.md`）把「签名窄、用途宽」定为类型层顽固缺口的根因，用户 2026-12-03 拍板「最小泛型（L1）完成后自动推进做完整泛型」。本批是类型层收官批之一。
> 干了什么：按 G1 §九 B0–B6 顺序，先改引擎（零行为）再改数据（一符号一批），把 `count`／`spec`／`gate`／`prov`／`declared`／`edge.all`／`invoked`／`impls`／`object_state`／`resolvable` 从窄签名升格为显式 `∀ α ∈ {…}`。
> 结果如何：15 册全绿、引擎/Lean 不一致 0；**12 本 typed**（tide-transaction 翻绿）、3 本 fallback；降级 **28→18**、未定公式 **13→5**；11 本原 typed 书（ledger 在内）**逐字节不变**。N1–N7 自证全按预期（坏式红、N6 多态、N7 residual）。
> 下一步：剩下 5 条都不是泛型缺口——AGT-15／AGT-19 数据裁定、AGT-21 的 `d` 种类、CTX-16 第一层 `kind_of` 种类对齐、NPL-06 的 `reg` 钉法（本批停点，未自行选）。

---

## 一、基线 → 收口（真实读数）

| 读数 | 基线 `6d4ca233` | 本批收口 | 说明 |
|---|---|---|---|
| 模型书 | 15 | 15 | — |
| `typed` | 11 | **12** | + tide-transaction |
| `typed_skolem` | 0 | 0 | agent-runtime 整册 fallback，skolem 只在混合片段 |
| `fallback` | 4 | **3** | agent-runtime／context／nameplate-registry |
| 降级 | 28 | **18** | 只降不升 |
| 语义档未定公式 | 13 | **5** | 只降不升 |
| 引擎/Lean 判定不一致 | 0 | **0** | — |

未定 5 条逐条：AGT-15（`declared_effect` 无类型/字段语义）、AGT-19（`ev` 的 claim vs set evidence）、AGT-21（`?4 未落定`，invoked 设备位残余，见 §四）、CTX-16（`kind_of` 种类对齐）、NPL-06（`reg` 钉法停点）。

## 二、逐批「清／暴露」表（按符号分步实跑，读数标 confounded）

> 归因纪律：多符号同批（同一分支）落地，任何一本书翻绿都记 **confounded**。下表只记「该符号单独翻时对错误集合的增量」，不是把书的功劳记到符号头上。

| 批 | 符号 / 签名 | 清 | 暴露 / 变化 |
|---|---|---|---|
| B0 | 引擎（`∀`／`∈`／`{}`／希腊变量／合一／特化／skolem） | — | 15/15 生成物**逐字节不变**（哈希闸） |
| B1 | `active_leases : set claim`（`[[freevar]]` 预登记） | 防 LSE-06 | 生成物不变（仍是公式参数，不是常量公理） |
| B2 | `count : ∀ α. set α -> count` | 0（L1 的 `set *` 已吸收元素种类冲突） | 无新残余；intent／lease／memory／ledger 仍 typed 逐字节同 |
| B3a | `spec : ∀ α ∈ {claim, id}. α -> content` | 4：NPL-02/04/05/13 | 1：NPL-01 前移到 prov 的 `id vs set(claim)` |
| B3b | `gate : ∀ α ∈ {claim, content, set claim}. α -> claim` | 1：NPL-12 | **1：NPL-06 `reg` 悬空（停点）** |
| B3c | `prov : ∀ α ∈ {id, set claim}. α -> content` | 1：NPL-01 | 无；roundtrip 仍 typed 逐字节同（RT-01/05 保住） |
| B4a | `invoked : ∀ α ∈ {id, content}. id -> α` | 0 | 无（AGT-21 的根在 object_state，不在代理位） |
| B4b | `impls : ∀ β ∈ {claim, id}. id -> set β` | 0（AGT-27/28 已被 count 泛型吸收） | **第一个 skolem**：AGT-27 两次调用 → `S_sk_1`／`S_sk_2` |
| B4c | `object_state : ∀ α ∈ {id, content}. α -> state` | 0（被 B4a 的末尾残余挡住；实测单独翻可清 AGT-21） | AGT-21 从 sort_clash 变 **residual `?4`**（`∀ d` 无域量词，d 种类无人定） |
| B4d | `resolvable : ∀ α ∈ {set claim, ref}` | 1：AGT-13（并清 CTX-16 第二层） | 无 |
| B5a | `declared : ∀ α ∈ {count, content, set content, set claim, id, claim}. α` | 1：CTX-14 | 无；memory 仍 typed 逐字节同 |
| B5b | `edge.all : ∀ α ∈ {id, set id}. α -> set id` | 1：THM-01（与 count 合打） | **tide-transaction 翻 typed**（首次多态发射） |

> B1 的必要性实测：不登记 `active_leases` 直接翻 `count`，lease 掉出 typed（4 条降级、LSE-06 `?1 未落定`）；B1 后恢复逐字节同。

## 三、逐本翻绿与否（不许把「做了泛型」报成「书翻绿」）

| 书 | 基线 | 收口 | 翻绿原因 | 归属 |
|---|---|---|---|---|
| tide-transaction | fallback／7 降级 | **typed／0 降级** | THM-01 清（`count`＋`edge.all` 同批） | **confounded**（两符号合打） |
| ledger | typed | typed | 保持不变（逐字节） | 与泛型无关，M1 已补型 |
| intent／lease／memory | typed | typed | 保持不变（逐字节；lease 由 B1 保） | — |
| anchor-algebra／blobstore／evidence／evolution-control／layer-boundary／roundtrip-closure／session-convergence | typed | typed | 保持不变（逐字节） | — |
| agent-runtime | fallback | fallback | 清 AGT-13／27／28，仍剩 AGT-15／19／21 | 泛型只清 3 条，不翻绿 |
| context | fallback | fallback | 清 CTX-14；CTX-16 第一层是 `kind_of` 种类对齐 | 不翻绿 |
| nameplate-registry | fallback | fallback | 清 NPL-01/02/04/05/12/13；剩 NPL-06 `reg` | 不翻绿 |

**一句话**：泛型本批让 **1 本（tide-transaction）**翻绿，且是 count＋edge.all 合打；其余三本仍 fallback，剩余错误不是泛型能清的。

## 四、skolem 清单（D6：只许返回位 existential）

| 书 | 公式 | skolem | 来源 | 处理 |
|---|---|---|---|---|
| agent-runtime | AGT-27 | `S_sk_1`、`S_sk_2` | `impls(w)` 的 β 只在返回位且无约束；同一式两次调用各实例化一次 | 落 `axiom S_sk_n : Type` + 显式 `(@Coerced.impls S_sk_n w)`；本册整册 fallback，`typed` 桶不计 skolem |

`typed_skolem` 桶：**0 本**（没有任何整册 typed 的书带 skolem）。

## 五、bound 审计与残余登记

- 每个符号翻前都做「换全泛型签名→重渲→新残余列出」；本批新残余只有两条，均落 `core/law/expr-gap.toml` 的 `[[residual]]`：
  1. **NPL-06 / `reg`**：`gate` 泛型后 `reg` 悬空（`?2 未落定`）。**停点**：三条路（加符号行／公式加约束／引擎预登记面）须先裁定；本批不选、不改公式、不用无界 `∀α` 混过。
  2. **AGT-21 / `invoked`**：`∀ d . ¬invoked(a, d)` 的 `d` 无域量词；`invoked` 设备位泛型后 `d` 的种类（id 或 content）无处落定（`?4`）。按 D6 记 residual，**不 skolem**。实测若 `invoked` 保持 `id -> id`，`object_state` 泛型即可清 AGT-21；两符号同批属 confounded。
- `bound_violation`：本批真实册子 0 条；自证 N3 必红（见 §六）。
- bound 未写宽：所有有限域都是 `expr-gap` 记录的两读/三读集合；`count` 是唯一无界（纯计数，G1 明确允许）。

## 六、负例 N1–N7（B0 命门，真跑真红）

`selftest_type_layer()` 每次跑都执行，结果 `[]`（全过）：

| # | 输入 | 期望 | 实测 |
|---|---|---|---|
| N1 | `st_cnt(a) ⊆ st_set(b)` | 判不了 | 红（fallback） |
| N2 | `st_prop(a) = st_cnt(b)` | 判不了 | 红（fallback） |
| N3 | 有界泛型吃域外实参 `st_bound(st_contentv)` | `bound_violation` | 红，且进 `bound_errors` |
| N4 | `∀ α. α -> α` | 载入即拒 | `SortError`（返回位裸变量） |
| N5 | `set γ -> count` | 载入即拒 | `SortError`（未绑定变量） |
| N6 | 同册 `st_countg(st_set(a))` 与 `st_countg(st_ids2)` | 多态发射 | 生成 `{α : Type}`，不出现 `axiom st_countg : List` |
| N7 | `st_countg(a) ≥ 0`（元素种类无人定） | `residual` 硬错 | 红，且进 `residual_errors`（不 skolem） |

附带：`set *` 负例（裸用／`prod *`／`set (set *)`／返回位裸变量）装载即拒；正例 `set *` 装载成 `∀ α. set α`。

## 七、验收命令与真实输出

```
env PYTHONPATH=py python3 py/lean_sketch.py --all --semantic
  共 15 本：绿 15、红 0｜总耗时 5.8s
  引擎/Lean 判定不一致 0 条（无）
  typed_books: 12（… tide-transaction）
  fallback_books: agent-runtime, context, nameplate-registry
  degraded: 18

env PYTHONPATH=py python3 py/derive_check.py
  edges 198｜red 0｜yellow_undetermined 0

env PYTHONPATH=py python3 py/witness.py
  夹具 726 条，755/755 项通过

env PYTHONPATH=py python3 py/signoff.py check
  151/151 项通过

env PYTHONPATH=py python3 py/symbols.py
  status ok（唯一提示为既有双读/映射黄）
```

生成物哈希对表（对 `6d4ca233`）：

```
SAME anchor-algebra / blobstore / evidence / evolution-control / intent /
     layer-boundary / lease / ledger / memory / roundtrip-closure / session-convergence
CHANGED agent-runtime / context / nameplate-registry / tide-transaction
```

即：**11 本原 typed 书逐字节不变（ledger 在内）**；4 本 fallback 生成物随泛型改写（允许），其中 tide 升级为 typed。

**双基线对表（G2 基线与 L1 合并点）**：
- G2 老基线（`sihankor-wt-g2-baseline/experiments/rigs/generic-baseline`，钉于 `master 5397990`）14 件：先剥掉后来新增的「引擎/Lean 判定不一致」头注行后，**9/14 body 相同**；5 件不同＝agent-runtime／context／layer-boundary／nameplate-registry／tide-transaction。再做 **6d4ca23（L1 合并点）vs G2 基线** 的同法对比，不同的仍是这 5 件——说明这些差异**在 L2 之前已存在**（layer-boundary 是 ONT-02 公式改写，其余是 fallback 册），不是本批引入。L2 的硬证据以 L1 合并点基线为准：11 本 typed 全同。
- 需要说明：G2 README 里「L1 后两本因 `set *` 已变」与本次实测不完全一致（实测 G2→L1 有 5 件差异）；按工单「L1 合并点重取」口径，以 6d4ca23 基线为权威。

`py/gates.py`：本机已知红为「证书」的两张 analysis 证书（`CONV-01/CONV-07`：`lean/analysis/.lake/packages/mathlib` 未装配，`env_missing`，非证明失败，L1 报告同款基线红）；本批未引入新红（提交后复跑见下）。

## 八、提交与纪律

- 细粒度提交：12 笔施工（B0 引擎、B1 预登记、B2 count、B3a/b/c、B4a/b/c/d、B5a/b）＋3 笔收口（B6 文档、AGENTS 重渲、报告补读数）；均走 pre-commit 钩子，**未用 `--no-verify`、未 `2>/dev/null`**。
- `render_book`／`Translator`（旧译法）一行未碰；`sorts.toml` 一字未改。
- `set *` 已降为 `∀ α. set α` 的糖（解析层化归），保留 `sorts.toml` 立下的默认 claim；显式 `∀ α` 的残余是硬错。无两套语义并存。
- 归因：本批跨符号同批，所有「书翻绿」读数标 **confounded**；未把后续种类对齐的功劳记到泛型头上。
- `py/gates.py` 两趟：29 道门 **28/29 绿**，唯一红＝「证书」的 `CONV-01/CONV-07`（mathlib 未装配，`env_missing`，非证明失败；L1 报告同款基线红）。
- `py/taskbook.py close --base master`：**3/7 项红**（只核验、不合并）——①分支 diff 无 `runtime/tests/test_*.py` 考题件；②无可跑考题件；③gates 对照的基线来自台账旧行 `d57bb96b`（红名单 聊天口／执法登记），与本 HEAD 的「证书」不同名，判「多红」但 `delta=0`。本轨是 rig 工单、非 taskbook 派单，故无考题面；其余四项（泄漏筛、补笔、commit 前缀、预测面对账）通过。未 merge。

## 九、`reg` 停点（抄工单口径）

NPL-06：`dedup = gate(reg) ∧ audit.run(tide.process)`。`reg` 是公式里的自由变量，原先靠 `gate : claim -> claim` 的窄签名副作用钉成 claim。`gate` 泛型后它悬空（`?2 未落定`）。三条路——①给 `reg` 加符号行／②公式加约束（`reg ⊆ Registry` 等）／③引擎预登记面——**都改变命题或需要机制裁定**，本批**停在这一条、如实报**，不自行选、不改公式。
