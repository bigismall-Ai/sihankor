# S3 拆名第二波·中风险两条 施工报告

工作树：`/Users/moc/workspaces/SiAgent/sihankor-wt-s3-splitmid`
分支：`law/split-midrisk`（基底 master `e7f2a8c`）
租约：`ls-f1331afb8d45eb2f`

## 〇、结论先行

1. **两条都拆成**：`derived`、`rec` 各拆两义，一条不剩。
2. **三道验收全绿**：推导边 **195 条、红 0、判不了 0**；见证 **699 例、728/728 全绿**；
   语义档 **14 本绿、降级 40 → 39（只降不升）**。
3. **四本＋四本整册模型全部同步**：
   - `derived` 四本：anchor-algebra／evolution-control／roundtrip-closure／tide-transaction；
   - `rec` 四本：agent-runtime／context／lease／memory。
4. **一条一提交**（两条内容提交 ＋ 一笔生成面/核签提交），提交信息均带爆炸半径清单。
5. **收口闸 close 4/5 绿**：唯一红＝考题 `test_math_governance_b88` 的 discover 环境问题
   （本体实跑 14/14 OK，master 同款复现）；gates 第二趟只剩「聊天口」一道基线红。

## 一、逐条拆法（只换名字，不动语义）

| # | 原名 | 拆成 | 公式 | 读法 |
|---|---|---|---|---|
| 1 | `derived` | `derived` / `derived_value` | GRA-13 `derived(g, v) ⟺ g ≠ v`；THM-03 `stale.value = derived_value(gloss, version)` | 谓词 / 取值 |
| 2 | `rec` | `rec_pair` / `rec_triple` | AGT-03／AGT-15 `rec_pair(e) = (a, d)`；AGT-20 `rec_triple(e) = (b, c, output(b))` | 二元 / 三元 |

**命名理由**：
- `derived_value` 而不用 `derived_code`：该位就是 `stale.value = …` 的**取值位**，
  `_value` 直接对上公式里的 `.value`；`_code` 会暗示「编码后的码值」，而该函数只是
  「版本比较算出的陈旧值」，没有编码含义。
- `rec_pair` / `rec_triple` 而不用 `rec` / `rec3`：两读法没有哪一个是「基名」，
  留 `rec` 作二元会让三元看起来像补丁；`_pair` / `_triple` 把**返回元数**写在名字上，
  两边对称、一眼可判。

## 二、爆炸半径枚举（施工前 grep，原样记）

### `grep -rl "derived" core/mathematical-model py/witness` → 23 件

```
core/mathematical-model/_material/claims.toml
core/mathematical-model/agent-runtime.toml
core/mathematical-model/anchor-algebra.toml
core/mathematical-model/blobstore.toml
core/mathematical-model/context.toml
core/mathematical-model/evidence.toml
core/mathematical-model/evolution-control.toml
core/mathematical-model/intent.toml
core/mathematical-model/layer-boundary.toml
core/mathematical-model/lease.toml
core/mathematical-model/memory.toml
core/mathematical-model/nameplate-registry.toml
core/mathematical-model/roundtrip-closure.toml
core/mathematical-model/session-convergence.toml
core/mathematical-model/tide-transaction.toml
py/witness/RT-11.toml
py/witness/RT-12.toml
py/witness/book-model/anchor-algebra.toml
py/witness/book-model/evolution-control.toml
py/witness/book-model/roundtrip-closure.toml
py/witness/book-model/tide-transaction.toml
py/witness/comp.toml
py/witness/tide-transaction.toml
```

其中**真符号位**只在这些件：
- `core/mathematical-model/tide-transaction.toml`（THM-03 取值位；GRA-13 谓词位保留原名）
- `py/witness/tide-transaction.toml`（THM-03 两条夹具取值）
- `py/witness/book-model/tide-transaction.toml`（一条谓词、一条取值）
- `py/witness/book-model/roundtrip-closure.toml`（取值 `"sv1"`）
- `py/witness/book-model/anchor-algebra.toml`、`py/witness/book-model/evolution-control.toml`（谓词）
- `py/witness/comp.toml`（GRA-13 谓词夹具，未动）
- 其余模型书与 `_material/claims.toml` 的命中均为 **`derived_from` 溯源字段**；
  `RT-11`／`RT-12` 的 `disp.derived` 与类别值 `"derived"` 是别义，均未动。

### `grep -rlw "rec" core/mathematical-model py/witness`（施工前）→ 15 件

```
core/mathematical-model/agent-runtime.toml
core/mathematical-model/intent.toml
py/witness/AGT-03.toml
py/witness/AGT-15.toml
py/witness/AGT-20.toml
py/witness/INT-23.toml
py/witness/INT-24.toml
py/witness/INT-25.toml
py/witness/book-model/agent-runtime.toml
py/witness/book-model/context.toml
py/witness/book-model/intent.toml
py/witness/book-model/lease.toml
py/witness/book-model/memory.toml
```

其中**真符号位**：
- `agent-runtime.toml`（AGT-03／AGT-15 二元、AGT-20 三元）
- `AGT-03.toml`（3 处二元）／`AGT-15.toml`（2 处二元）／`AGT-20.toml`（5 处三元）
- `book-model/agent-runtime.toml`、`context.toml`、`lease.toml`（二元）；`memory.toml`（三元）
- `intent.toml` 与 `INT-23/24/25`／`book-model/intent.toml` 的 `intent.hyp.*.rec`
  是**带名前缀的另一符号**，未动。

## 三、同步面

- **模型书 expression**：`tide-transaction.toml`（THM-03）；`agent-runtime.toml`（AGT-03／AGT-15／AGT-20）。
- **`core/law/signature.toml`**：`derived` 改 `kind=predicate`（谓词读法）；新增 `derived_value`；
  删 `rec`；新增 `rec_pair`／`rec_triple`。
- **`core/law/terms.toml`**：新增 `derived-value`／`rec-pair`／`rec-triple` 三条词。
- **`core/law/rebases/`**：
  - `s3-splitmid-derived.toml`：2 条（THM-03 直改；RT-05 上游波及）。
  - `s3-splitmid-rec.toml`：14 条（AGT-03／AGT-15／AGT-20 直改；CTX-21、LSE-05、LSE-14、
    MEM-02/05/07/10/12/13/14/15 上游波及）。
- **`py/witness/*.toml`**：`tide-transaction`、`comp`（未动）、`AGT-03/15/20`、`RT-11/12`（未动）。
- **`py/witness/book-model/*.toml`**：上述四本＋四本，逐条核对：
  - anchor-algebra：`derived`（谓词）1；
  - evolution-control：`derived`（谓词）1；
  - roundtrip-closure：`derived_value` 1（另有 `disp.derived` 未动）；
  - tide-transaction：`derived` 1 ＋ `derived_value` 1；
  - agent-runtime／context／lease：`rec_pair` 各 1；
  - memory：`rec_triple` 1。
- **生成面随工具重渲（零手写）**：identities／model-index／symbols／kernel-vectors／
  rust-identities／lean（`--all` 口径）／view／selftest／HANDBOOK。

## 四、每条验收（拆完即跑）

| 节点 | derive-check | witness | lean `--all --semantic` |
|---|---|---|---|
| 基线 | 195 边／红 0／判不了 0 | 699 例 728/728 | 14 本绿、降级 **40** |
| 拆 `derived` | 同上 | 同上 | 降级 **39** |
| 拆 `rec` | 同上 | 同上 | 降级 **39** |

最终施工末笔 `f057873` 复跑：derive 195／红 0／判不了 0；witness 728/728 绿；
Lean 14 本绿、降级 39。

## 五、签核（内容类 E1 代签）

- 证据包：`generated/model/signoff-evidence-packets/s3-splitmid.json`，包哈希 `ph:6763559369a0df43`。
- 七件全过、missing 空：witness 双向／推导反例（16 条波及边、红 0）／语义档（降级 39 ≤ 40）／
  身份波（16 条旧→新全申报）／语义差／期望假／潮汐闭合。
- 命令（原样）：
  ```
  env PYTHONPATH=py python3 py/signoff.py sign ph:6763559369a0df43 \
    --delegate m:b52f906d5e9018e0 --actor d \
    --reason "S3 拆名：derived/rec；derive 195 边红0／witness 绿／降级不升"
  ```
- 落账 `delegated_signed`（tier E1，used 6/500）；`signoff.py check` **141/141 绿**。

## 六、门禁与收口闸

`py/gates.py` 单跑（HEAD 干净树）：

```
28 道门：26/28 绿
{"tool": "gates", "status": "reject", "detail": {"failed": ["聊天口", "执法登记"]}}
```

| 红门 | 基线 | 本批 | 说明 |
|---|---|---|---|
| 聊天口 | 红 | 红 | `tower_onnx` 模型件不在本机（环境红，与法源无关） |
| 执法登记 | 红 | 红 | 台账最新行锚在上一提交 ≠ HEAD；下一趟门自愈（既有口径） |

收口闸 `close --base master`（只核验，不合并）：

```
✓ 分支相对 master 有提交且 diff 含考题文件——3 笔提交
✗ 考题实跑绿——test_math_governance_b88 实跑红（Ran 18 | FAILED errors=4）
✓ gates 两趟对照——第二趟红 1 道（聊天口），不劣于基线（基线 2 道）
✓ 补笔检查——重渲 diff 空＋handbook --check 绿
✓ commit 信息含规范前缀＋主题行合固定模板
—— 合计：1/5 项红
```

考题红是既有环境问题：`-k` 发现式会把 `test_page_ledger_*` 一并载入，在 discover 语境下
`ModuleNotFoundError`（4 个 import error）。本考题本体
`python3 -m unittest discover -s runtime/tests -p test_math_governance_b88.py` 实跑 **14/14 OK**。
第二趟 gates 只剩「聊天口」一道基线红，优于基线。

施工中「证书」门曾因本工作树缺 mathlib 而 `env_missing` 红；已用仓内
`experiments/rigs/mathlib_cache/setup_shared_cache.sh` 装配共享缓存并 `lake build`，
证书恢复 **12/12 绿**——这是环境修复，非代码改动（`.lake` 不入 git）。

## 七、必须点名的越界件

`runtime/tests/test_math_governance_b88.py`：该考题把 `agent-runtime.toml` 在 AGT-40 标记前的
前缀 sha256 钉死；AGT-03／AGT-15／AGT-20 改名必换前缀，故只更新钉值（不改编据）。
S2／P5-E 同款先例。

未改 `py/*.py` 工具代码、未改 `sorts.toml`、未改任何证明文件；未 merge。

## 八、提交清单

- `2b9872f` feat(law): S3 拆名第 1 条——derived 拆 derived／derived_value
- `ae46538` feat(law): S3 拆名第 2 条——rec 拆 rec_pair／rec_triple
- `f057873` chore: S3 拆名两条生成面重渲＋核签入账

本报告随一笔 `docs:` 提交入仓（只加报告，不改施工内容）。
