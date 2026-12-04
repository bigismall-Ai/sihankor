# F1 类型真值守卫修复（纠错批）

> 分支：`fix/type-truth-guard`（租约 `ls-f3a9c4727164f0b6`，基底 `master` f6eb892e）
> 工单：审计 A1（`experiments/rigs/audit-round/A1-engine.md`）与 A2（`A2-law.md`）两路独立指出同一批假绿入口；本批只修，不新增功能，验收标准是「更严」。

## 〇、前因后果（一句话版）

**为什么开始**：上一轮 L2 完整泛型把 L1 的「返回位 `*` 装载即拒」守卫连同自证负例一起删了——HEAD 上 `set * -> set *` 能装载、能发射成 typed；同时 `declared` 的有限域比全仓真实用法宽出 `claim`／`set claim` 两项（零调用点却能放行无依据式子），`set *` 糖还带一套只按内部变量名 `_star` 开关的「默认落 claim」策略。两路审计都判这是假绿入口。

**本批做了什么**：恢复守卫并加严为「`*` 全废」；删糖与特权默认；收紧 `declared` 域；把类型层负例接成第 30 道门。

**结果**：15 本仍全 typed、降级 0、未定 0、分歧 0，`generated/lean` 逐字节未变；新门实测可杀（变异引擎下 exit 1）。`py/gates.py` **29/30 绿**，唯一红＝基线既有「证书」mathlib 环境缺件（在 master 上同形复现，非本批引入）。

---

## 一、四处修复（口径按工单，未自行改口径）

### ① 返回位 `*` 装载即拒（恢复被删的守卫，并加严）

- `py/lean_sketch.py` 的 `TypeParser.parse_type`：记号 `*` 直接 `SortError`，消息明写「`*` 不再受理……参数位与返回位都不许写 `*`」。
- 删掉 L2 遗留的「参数位糖」路径：`expand_stars` 方法整体移除，`parse_sig_type` 不再化归星星。
- 实测（真跑装载器）：

```
set * -> set * -> REJECT SortError: 类型串 `set * -> set *`：`*` 不再受理（`set *` 曾是 L1 的历史语法，
                 已被 `∀ α` 取代；参数位与返回位都不许写 `*`）
set * -> count -> REJECT SortError: 类型串 `set * -> count`：`*` 不再受理（……）
```

### ② 去掉 `set *` 糖与 `_star` 特权默认

- 删除：`WILD` 常量、`TypeParser.expand_stars`、`Inferencer.star_vars` 收集、`vname == "_star"` 分支、`infer_formula` 里「推完未定默认落 claim」的循环、`SortTable.lean`／`_collect_opaque` 里的 WILD 防御分支。
- 结果只剩一条泛型路径：`∀ α`；未落定仍走 `Residual` 硬错（N7 自证照旧）。
- `core/law/sorts.toml` 头注重写：明确「**曾用、已废**，已被 `∀ α` 取代，`*` 不再受理」，并保留废因（两套未落定策略按内部变量名开关）。历史未删，改成演进说明。
- `∀ α` 主路径行为未动：`count : ∀ α. set α -> count`、`declared : ∀ α ∈ {...}. α` 装载与发射照旧。

### ③ 收紧 `declared` 的域

- `core/law/signature.toml`：`∀ α ∈ {count, content, set content, set claim, id, claim}. α`
  → `∀ α ∈ {count, content, set content, id}. α`。
- **全仓 `declared(` 调用点逐一核对**（15 本模型书 + 规则/报告）：
  - `content`：AGT-15 的 `declared(declared_effect(e))` / `declared(declared_risk(e))`（两符都是 `content -> content`）——保留。
  - `set content`：CTX-13 `declared(shared(a,b))`、MEM-10 `declared(forms)`——保留。
  - `count`：CTX-14 `declared(budget(a))`——保留。
  - `id`：CTX-15/22 `declared(kind_of(s))`（`kind_of : content -> id`）——保留。
  - `claim`／`set claim`：**15 本书 0 调用点**（A2 同结论）；删除。
- 收紧后实测（`declared(单值)` 如实报）：

```
declared(tv_id)          -> ACCEPT        # id 是合法读法：kind_of 返回 id，CTX-15/22 真用
declared(tv_content)     -> ACCEPT        # content 是合法读法：AGT-15 真用，删除会误杀
declared(tv_set_content) -> ACCEPT        # CTX-13/MEM-10 真用
declared(tv_count)       -> ACCEPT        # CTX-14 真用
declared(tn_claim)       -> REJECT BoundViolation（域 {content、count、id、set(content)}，实得 claim）
declared(tn_set_claim)   -> REJECT BoundViolation（实得 set(claim)）
```

> 说明：工单验收第 2 条要求「若 `id` 仍是合法读法就说明理由」——理由同上（CTX-15/22 经 `kind_of` 真用）。`content` 同理真用，不是放宽；被删的两项才是零使用且能造绿的口子。收紧**没有**导致任何一本掉绿（见 §三）。

### ④ 负例真红并接进闸

- `experiments/rigs/l1-minigen/negatives.py`：不再自带一份探针，改为薄壳转调仓内唯一执法面 `py/type_negatives.py`，避免 rig 与门漂成两本账。实跑 **exit 0**。
- `selftest_type_layer` 装载负例补回并加严：
  - 返回位 `set * -> set *`（恢复的守卫）；
  - 参数位 `set * -> count`（糖已废，同罪）；
  - 裸用 `*`、`prod * content`、`set (set *)`；
  - 返回位裸变量、未绑定变量；
  - 正例从「参数位 `set *`」改为 `∀ α. set α -> count`。
- **新增第 30 道门「类型层负例」**：
  - `py/type_negatives.py`（新 CLI，入 `core/law/cli-registry.toml`，`in_gates=true`）；
  - `py/gates.py` GATES 追加 `("类型层负例", "type-negatives", [])`；
  - 跑装载负例 7 条＋合一负例 4 条＋正例 5 条，任一「该红不红」即 exit 1、门红。
- 门可杀实测（把引擎与 `declared` 域变异回审计前形态的临时副本上跑同一探针）：

```
[BAD ] 返回位写 *：set * -> set * —— 装载通过（应拒）
[BAD ] 参数位写 *：set * -> count —— 装载通过（应拒）
[BAD ] 裸用 *：* -> count —— 装载通过（应拒）
[BAD ] prod 里写 *：prod * content -> count —— 装载通过（应拒）
[BAD ] 嵌在更深层 set 里：set (set *) -> count —— 装载通过（应拒）
[BAD ] claim 越出 declared 域：declared(tn_claim) —— 仍然通过（应红）
[BAD ] set claim 越出 declared 域：declared(tn_set_claim) —— 仍然通过（应红）
MUTANT_EXIT=1
```

---

## 二、验收读数（真实输出）

### 1）装载拒（工单验收 1）

见 §一①：`set * -> set *` 与 `count : set * -> count` 两条均 `SortError`。

### 2）`declared` 单值读法（工单验收 2）

见 §一③：`content`／`id` 合法且各有真实调用点；`claim`／`set claim` 已拒。

### 3）`lean_sketch --all --semantic`

```
$ env PYTHONPATH=py python3 py/lean_sketch.py --all --semantic
  [SELFTEST] 通过：坏式 9 条＋装载负例 8 条全被杀……
  [PASS] agent-runtime｜公式 43｜降级 0｜语义 typed｜334 行
  ……（15 本逐本 PASS，降级均 0）
  共 15 本：绿 15、红 0｜总耗时 5.76s
  引擎/Lean 判定不一致 0 条（无）
EXIT=0
```

- typed 15/15；fallback 0；**降级 0**；**未定公式 0**（全册 typed）；**engine_disagreement 0**。

### 4）`py/gates.py`

```
$ env PYTHONPATH=py python3 py/gates.py
  …… 30 道门：29/30 绿
  [PASS] 类型层负例
  [FAIL] 证书  ← CONV-07／CONV-01：mathlib 包未装配（env_missing，非证明失败）
EXIT=1
```

- 唯一红是**基线既有**「证书」mathlib 环境缺件。已在 `master`（f6eb892e）的独立检出上复跑证书门，读数同形：`failed=["CONV-07","CONV-01"]`、`env_missing`。非本批引入，未用 `--no-verify`、未放宽。

### 5）生成物逐字节

```
$ git diff --stat master..HEAD -- generated/lean
（空）
$ git diff --name-only master..HEAD -- generated/lean | wc -l
0
```

- **没有一本生成书变化**（15 本全部逐字节同 master）。原因：`set *` 糖在现行签名里已无使用者；`declared` 域删的两项零调用点。唯一被重渲的生成物是 `generated/model/enforcement-candidates.tsv`（候选面扫描到新门文件里的法条示例字面量，命中计数 4 行变化，随批重渲入仓）。

### 6）收口考题

```
$ env PYTHONPATH=py python3 -m unittest discover -s experiments/rigs/l1-minigen -p test_l1_minigen.py
Ran 4 tests … OK
$ env PYTHONPATH=py python3 experiments/rigs/l1-minigen/negatives.py
OK：装载负例 7 条全拒、合一负例 4 条全红、合一正例 5 条全过
EXIT=0
```

---

## 三、动了哪些文件

| 文件 | 改动 |
|---|---|
| `py/lean_sketch.py` | `*` 全拒；删 `WILD`／`expand_stars`／`_star` 默认；`selftest_type_layer` 负例补回并加严；自证件去 `set *`、改用 `∀ α` |
| `core/law/sorts.toml` | `set *` 段改写为「曾用已废、由 `∀ α` 取代、`*` 不再受理」（保留演进与废因） |
| `core/law/signature.toml` | `declared` 域删 `claim`／`set claim`（六读→四读），note 记收紧依据 |
| `py/type_negatives.py`（新） | 类型层负例执法面（装载＋合一，正负例） |
| `py/gates.py` | 新门「类型层负例」（第 30 道），门数 29→30 |
| `core/law/cli-registry.toml` | 注册 `type-negatives`（`in_gates=true`）；门数文案 29→30 |
| `experiments/rigs/l1-minigen/negatives.py` | 转薄壳，复用 `py/type_negatives.py` |
| `experiments/rigs/l1-minigen/test_l1_minigen.py` | 口径更新：`∀ α` 主路径＋`*` 全拒＋`declared` 四读域 |
| `core/law/model-coverage.toml` | 新工具挂 `provisional`（有理由、有挂牌日） |
| `generated/model/enforcement-candidates.tsv` | `scan` 重渲（新门文件里的法条示例字面量） |
| `AGENTS.md` | `guide --agents` 重渲（py 69→70 件） |
| `runtime/tests/test_page_ledger_gate.py` | 门数断言 29→30 |
| `runtime/tests/test_evolution_math.py` | 黄牌基线 94→95（新 provisional 单位有登记理由，照本件既有「上调一格」先例） |
| `core/law/signoffs.ndjson` + `generated/model/signoff-evidence-packets/f1-guard.json` | E1 证据包 `ph:deab3e7780313715`，代签落账 |

**如实记的偏差两处**：

1. `declared` 收紧后 `content`／`id` 单值仍合法——这是真实读法（AGT-15、CTX-15/22），不是没收到位；被删的 `claim`／`set claim` 才是零使用口子。
2. 新工具使 `model-coverage` 黄牌 93→94，`test_evolution_math` 的黄牌阈值随新登记单位上调一格（94→95）。这是该考题本件注释里既有的程序（「新单位有登记理由，上调一格，语义不弱化」），不是为本批读数放宽检查。

---

## 四、提交与签核

```
b6fb7c71 fix(type): F1 类型真值守卫修复——恢复返回位 * 装载即拒、废 set * 糖、收紧 declared 域、负例接门
52f9f413 chore(type): F1 收口——AGENTS 重渲（新门入册 py 70 件）＋黄牌基线随新登记单位上调一格
32dec7a7 chore(type): 候选面随新门文件重渲（…）
```

- 签核：E1 证据包 `ph:deab3e7780313715`（七件全过，`missing=[]`），代签 `m:b52f906d5e9018e0` / `--actor d`，用次 19/500。
- 未 merge；关闭走 `taskbook close --base master`（见下）。

---

## 五、边界

- 未动 `∀ α` 主路径行为；未改任何书的公式；未放宽任何既有检查。
- 「证书」门红是环境缺件（mathlib 未装配），与本批无关，也未试图绕过。
- 收敛后仍不确定的就两条（`content`／`id` 合法性、黄牌阈值），理由已如实写在 §三「偏差」。
