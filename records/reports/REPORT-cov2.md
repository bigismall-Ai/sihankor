# 类型覆盖率分片 2 施工报告

工作树：`/Users/moc/workspaces/SiAgent/sihankor-wt-cov2`
分支：`law/types-cov2`（已建，租约 `ls-086fbfcbc7061dbc`；基底 master `f96a334`）
范围：清单 `experiments/rigs/types-coverage/slice2.txt` 的 **65 个符号**，一个不多一个不少。

## 〇、结论先行

1. **65 个里填了 62 个**（type＋term 齐、status 提 stable）；**3 个判不出，留 proposed 并点名**（§三）。
2. **降级 39 → 39，不上升**；14 本绿、红 0。
3. **无 arity 冲突**（`symbols` 的 `arity_conflict=0`、`missing_in_table=[]`）。
4. 三道验收全绿；推导边 **195 条、红 0、判不了 0**。
5. 词册 **199 条**（本批新增 54 条，另 8 个符号复用既有词条）；`terms` 门绿。
6. 只改 `signature.toml`／`terms.toml`（外加签核台账与证据包）；模型书、工具、`sorts.toml`、`py/witness/` 一字未动。

## 一、真实读数（本笔内容上的实跑）

```
$ python3 py/lean_sketch.py --all --semantic
  语义档：开｜种类 18｜已定类型符号 393｜未定类型符号 190
  [PASS] agent-runtime｜公式 43｜降级 16｜语义 fallback
  [PASS] anchor-algebra｜公式 9｜降级 0｜语义 typed
  [PASS] blobstore｜公式 5｜降级 0｜语义 typed
  [PASS] context｜公式 29｜降级 15｜语义 fallback
  [PASS] evidence｜公式 5｜降级 0｜语义 typed
  [PASS] evolution-control｜公式 8｜降级 0｜语义 typed
  [PASS] intent｜公式 27｜降级 0｜语义 typed
  [PASS] layer-boundary｜公式 25｜降级 0｜语义 typed
  [PASS] lease｜公式 14｜降级 0｜语义 typed
  [PASS] memory｜公式 15｜降级 0｜语义 typed
  [PASS] nameplate-registry｜公式 18｜降级 1｜语义 fallback
  [PASS] roundtrip-closure｜公式 12｜降级 0｜语义 typed
  [PASS] session-convergence｜公式 7｜降级 0｜语义 typed
  [PASS] tide-transaction｜公式 38｜降级 7｜语义 fallback
  共 14 本：绿 14、红 0
  总降级 = 16+15+1+7 = 39（基线 39，不上升）

$ python3 py/symbols.py
  status ok；arity_conflict 0；missing_in_table []；yellows 16（基线 18）

$ python3 py/derive_check.py
  status ok；edges 195；red 0；yellow_undetermined 0；14 本同书一致
```

四本仍是 fallback，是**分片未合齐**（每本还剩别的分片的未类型符号），不是本片填错：
本片符号在“已被类型覆盖的公式”上逐条现算全部通过（见 §四）。

## 二、怎么填的（口径）

- 类型串只取 `core/law/sorts.toml` 的 18 种类；函数写“参数…→返回”，谓词只写参数（返回恒为命题）。
- 优先取**已定类型邻位的机械约束**，例如：
  - `ctx_tokens : set content → count` 逼出 `ctx : id → id → set content`；
  - `registered : content → Prop` 逼出 `ctx_version : id → id → content`；
  - `check : content → claim` 逼出 `decidable／llm_judge : claim`、`requirement : content`；
  - `canon : content → content` 逼出 `epoch／plate_table : … → content`；
  - `object_state : content → state` 逼出 `agt.idle／agt.running : state`、`mentioned : content`。
- 无机械约束的，按“同类符号在家谱里的惯例”取最保守读法（代理/会话/批次/决策走 `id`，计数走 `count`，内容走 `content`，时间走 `time`），并把低置信项列进 §五候复核。
- **不做跨义硬套**：一名两义而给任何一边都会判死另一边的，留 proposed（§三）。

## 三、判不出的 3 个（留 proposed，点名原因）

| 符号 | 原因 | 原文证据 |
|---|---|---|
| `audit_ok` | **0 元谓词，工具口径不许填 type**：`parse_sig_type` 对 0 元谓词规定 type 必须留空，而 `symbols` 规定 stable 必须 type 非空——两条门禁互斥。不改工具（本轨禁改）就只能是 proposed。 | `AUD-05 audit_ok ⟺ …` |
| `auto` | **一名两义**：`NPL-12 auto(s) ⟺ parseable(s) ∧ gate(s) ≠ none` 逼 `s : claim`（`gate : claim → claim`）；`NPL-05 ¬auto(spec(i))` 又逼 `s : content`（`spec : claim → content`）。二者不可合一。 | NPL-05／NPL-12 |
| `invoked` | **一名两义**：`AGT-02 invoked(a,d) → registered(d)` 逼 `d : content`（`registered : content → Prop`）；`AGT-10 effect(d) ∧ invoked(a,d)` 逼 `d : id`（`effect : id → Prop`）。二者不可合一。 | AGT-02／AGT-10 |

这三个都不是“不会填”，是模型条文本身一词多义；按纪律不硬套。
（`auto`／`invoked` 的消解须改模型书或拆名，超出本轨“只改签名表与词册”的授权。）

## 四、局部自证：本片符号不制造新矛盾

把本片 62 条类型代入后，凡“公式用到的符号已全部有类型”的公式逐条现算，**全部通过**；
没有一条因本片类型而新失败。典型通过项：
`AGT-07／22／29／32／33／34／39／45、NPL-11、TID-02／09` 等。
本片 65 个符号不出现在任何已 typed 书（10 本）里，故不可能拉红已绿书。

## 五、低置信候复核（已填但建议合片后复看）

无机械约束、按语义惯例取值，合片后若与兄弟分片撞型，优先复核这几个：
`fold（set content→content→set id）`、`hits（claim→claim）`、`catalog（id→set claim）`、
`summed（content→content）`、`catalog_immutable（id）`、`perm_conflict（id→id）`。

## 六、提交与签核

内容四笔（每笔 15～16 个符号，按清单顺序）：

```
6d83910 types(cov2): 分片2 补类型 1/4（累计 16/62：G_imp … ctx）
30cd916 types(cov2): 分片2 补类型 2/4（累计 32/62：ctx_version … max_turns）
35c83d0 types(cov2): 分片2 补类型 3/4（累计 47/62：mentioned … sign_policy）
b308df3 types(cov2): 分片2 补类型 4/4（累计 62/62：slice … wo.provenance）
76aaa2e signoff(cov2): E1 代签（包 ph:f77197c90c79b849）
```

- 证据包：`generated/model/signoff-evidence-packets/cov2-types.json`，包哈希 `ph:f77197c90c79b849`。
- 七件全过、missing 空：witness 双向／推导反例（110 边扫、红 0）／语义档（降级 39）／
  身份波（无公式改动、changed 空）／语义差（62 符号＋54 词条逐条列）／期望假（104 条）／
  潮汐闭合（本批无删除，不要求）。
- 命令原样：
  ```
  env PYTHONPATH=py python3 py/signoff.py sign ph:f77197c90c79b849 \
    --delegate m:b52f906d5e9018e0 --actor d \
    --reason "分片2 补类型：降级 39→39（不升）"
  ```
- 落账 `delegated_signed`（tier E1，used 7/500）；`signoff.py check` **141/141 绿**。

## 七、总门禁（`py/gates.py` 单跑）

```
28 道门：25/28 绿
红 3 道均与本批无关：
- 证书：CONV-01／CONV-07 环境缺 mathlib 包未装配（env_missing，非证明失败）；
- 自报：AGENTS.md 陈旧（本工作树基底既有，非本批改动面）；
- 执法登记：门禁台账最新行锚 f057873 ≠ HEAD f96a334／且工作树非干净（会话工作树天然红）。
```

## 八、收口闸（`--base master`）

```
env PYTHONPATH=py python3 py/taskbook.py close \
  --worktree …/sihankor-wt-cov2 --branch law/types-cov2 --base master
→ 合计：3/5 项红（close 只核验，不合并）
```

绿 2：补笔（AGENTS.md 重渲后 diff 空＋handbook 一致）、commit 前缀合模板。
红 3（均非本片代码问题）：

- 「分支 diff 含考题文件」／「考题实跑绿」：本批是**类型补填**，分支不带 `test_*.py`；
  该两道按代码批模板要求，对类型批天然不适用（实测分支 diff 只有
  `signature.toml`／`terms.toml`／报告／签核台账与证据包，外加自动重渲的 AGENTS.md／HANDBOOK.md）。
- 「gates 两趟对照」：仅**证书**一道比基线多红，原因是本机未装 mathlib
  （`CONV-01／CONV-07` 报 `env_missing`，非证明失败）。

未 merge。

## 九、自动重渲件（不在授权改动面，随提交带入）

- `AGENTS.md`：`py/guide.py --agents` 重渲（close 补笔第 2 步要求）；
- `docs/HANDBOOK.md`：post-commit 钩子自动续鲜。
两件均为生成物，内容差异各 1 行；模型书、工具、`sorts.toml`、`py/witness/` 未动。
