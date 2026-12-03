# S2 拆名第一波·低风险三条 施工报告

工作树：`/Users/moc/workspaces/SiAgent/sihankor-wt-s2-splitlow`
分支：`law/split-lowrisk`（基底 master `500c912`）
租约：`ls-cbcfbb6f6c77d131`

## 〇、结论先行

1. **三条都拆成**：`recompute` / `turn` / `plate` 各拆两义，一条不剩。
2. **三道验收全绿**：推导边 **195 条、红 0、判不了 0**；见证 **699 例、728/728 全绿**；
   语义档 **14 本绿、降级 42 → 40（只降不升）**。
3. **一条一提交**（三条内容提交 ＋ 一笔生成面/核签提交），提交信息均带爆炸半径清单。
4. **门禁 26/28 绿**，红的两道＝**聊天口**（模型件 `tower_onnx` 不在盘，基线红）、
   **执法登记**（门禁台账旧行未随施工提交，下一趟门自愈，基线红）。与基线红名单一致。
5. **代签已入账**：证据包 E1 七件全过，`ph:f567594ae5b7d5e8`，授权 `m:b52f906d5e9018e0`，
   代签者 `d`（用次 5/500），`signoff.py check` 141/141 绿。

---

## 一、逐条拆法（只换名字，不动语义）

| # | 原名 | 拆成 | 公式 | 读法 |
|---|---|---|---|---|
| 1 | `recompute` | `recompute_count` / `recompute_trace` | THM-01 `recompute_count(u) ≤ 1`；TID-12 `hash(recompute_trace(u))` | 序数 / 内容 |
| 2 | `turn` | `turn_at` / `turn_no` | AGT-04 `turn_at(a,t) → …`；CTX-24 `divisible(turn_no(a,t), N)` | 命题 / 计数 |
| 3 | `plate` | `plate_of` / `plate`（谓词留原名） | NPL-01 `plate_of(i) = (sig,spec,prov)`；ONT-27 `plate(k) → impl(k)` | 取值 / 命题 |

## 二、爆炸半径枚举（每条施工前 grep，写进提交信息）

```
grep -rl "recompute" core/mathematical-model py/witness
  → tide-transaction · comp · book-model/{anchor-algebra,evolution-control,tide-transaction}

grep -rlw "turn" core/mathematical-model py/witness
  → context · agent-runtime · AGT-04 · CTX-24 · book-model/{context,agent-runtime}
  （AGT-14 的 "turn-7" 是字符串值，不是符号；未动）

grep -rlw "plate" core/mathematical-model py/witness
  → nameplate-registry · layer-boundary · nameplate-registry(夹具) ·
    book-model/{nameplate-registry,layer-boundary} · ONT-27
  （layer-boundary/ONT-27/book-model(layer-boundary) 用谓词 plate，原名保留）
```

**跨书命中已覆盖**：`recompute` 不只主书 tide-transaction，还波及 anchor-algebra 与
evolution-control 的整册模型（TID-12 是跨书父公式）。三个整册模型解释表均已同步改名。

## 三、同步面

- `core/mathematical-model/*.toml`：tide-transaction（TID-12/THM-01）、agent-runtime（AGT-04）、
  context（CTX-24）、nameplate-registry（NPL-01）。ONT-27 未改（谓词 plate 保留）。
- `core/law/signature.toml`：删 `recompute`/`turn` 两行，新增 `recompute_count`/`recompute_trace`/
  `turn_at`/`turn_no`/`plate_of` 五行；`plate` 行改 defined_in/role/note（谓词名不动）。
- `core/law/terms.toml`：新增 `recompute-count`/`recompute-trace`/`turn-at`/`turn-no`/`plate-of` 五条。
- `core/law/rebases/`：`s2-splitlow-recompute.toml`（6 条）、`s2-splitlow-turn.toml`（2 条）、
  `s2-splitlow-plate.toml`（5 条，含 NPL-02/07/08/09 上游波及）——旧→新逐字申报。
- `py/witness/*.toml` 与 `py/witness/book-model/*.toml`：解释表/赋值随名改（含三个整册模型）。
- 生成面随工具重渲（零手写）：identities / model-index / symbols / kernel-vectors / rust-identities /
  enforcement-candidates / lean（--all 口径）/ view / selftest / HANDBOOK / axioms-used。

## 四、每条验收（拆完即跑）

| 条目 | derive-check | witness | lean --semantic |
|---|---|---|---|
| 基线 | 195 边／红 0／判不了 0 | 699 例 728/728 | 14 本绿、降级 **42** |
| 拆 `recompute` | 同上 | 同上 | 降级 **42** |
| 拆 `turn` | 同上 | 同上 | 降级 **41** |
| 拆 `plate` | 同上 | 同上 | 降级 **40** |

收尾（HEAD `4d14b24`）复跑：derive 195／红 0／判不了 0；witness 699 例 728/728 绿；
Lean 14 本绿、降级 40。

## 五、签核（内容类 E1 代签）

- 证据包：`generated/model/signoff-evidence-packets/s2-splitlow.json`，包哈希 `ph:f567594ae5b7d5e8`。
- 七件全过、missing 空：witness 双向／推导反例（13 条波及边、红 0）／语义档（降级 40）／
  身份波（13 条旧→新全申报）／语义差／期望假／潮汐闭合。
- 命令（原样）：
  ```
  env PYTHONPATH=py python3 py/signoff.py sign ph:f567594ae5b7d5e8 \
    --delegate m:b52f906d5e9018e0 --actor d \
    --reason "S2 拆名三条：recompute/turn/plate；derive 195 边红0／witness 绿／降级不升"
  ```
- 落账 `delegated_signed`（tier E1，used 5/500）；`signoff.py check` 141/141 绿。

## 六、门禁对照（`py/gates.py` 最终 HEAD 跑一次）

```
28 道门：26/28 绿
{"tool": "gates", "status": "reject", "detail": {"failed": ["聊天口", "执法登记"]}}
```

| 红门 | 基线 | 本批 | 说明 |
|---|---|---|---|
| 聊天口 | 红 | 红 | `tower_onnx` 模型件不在本机（环境红，与法源无关） |
| 执法登记 | 红 | 红 | 门禁台账最新行锚在别的提交 ≠ HEAD，下一趟门自愈（既有口径） |

施工中「证书」曾因本工作树缺 mathlib（`.lake` 不在 git 里）而 env_missing 红；
已用仓内 `experiments/rigs/mathlib_cache/setup_shared_cache.sh` 装配共享缓存并
`lake build`，证书恢复 **12/12 绿**——这是环境修复，非代码改动（`.lake` 不入 git）。

## 七、必须点名的越界件

1. `runtime/tests/test_math_governance_b88.py`：该考题把 `agent-runtime.toml` 在 AGT-40 标记前的
   前缀 sha256 钉死；AGT-04 改名必换前缀，故只更新钉值（不改编据）。P5-E 同款先例。
2. `core/law/axioms/AX-PAIRING.lean` 注释里引用了 `recompute(u) ≤ 1`——按「不许改证明文件」
   纪律**未动**，留作冷档口径（证明本体不依赖公式文本）。
3. `py/witness/AGT-14.toml` 的 `"turn-7"` 是值不是符号，未动；`core/law/context-kinds.toml`
   散文里的 "turn" 未动。

## 八、提交清单

- `35b3240` feat(law): S2 拆名第 1 条——recompute 拆 recompute_count／recompute_trace
- `3394277` feat(law): S2 拆名第 2 条——turn 拆 turn_at／turn_no
- `af1bcbb` feat(law): S2 拆名第 3 条——plate 拆 plate_of／plate（谓词留原名）
- `4d14b24` chore(law): S2 拆名三条生成面重渲＋核签入账

## 九、收口闸 close（`--base master`，原样贴要点）

```
收口闸 close：/Users/moc/workspaces/SiAgent/sihankor-wt-s2-splitlow
基线红名单来源：台账最近一行（commit=d57bb96b）（2 道红）
  ✓ 分支相对 master 有提交且 diff 含考题文件——6 笔提交
  ✗ 考题实跑绿——test_math_governance_b88 实跑红（Ran 18 tests | FAILED (errors=4)）
  ✓ gates 两趟对照——第二趟不劣于基线（红 1 道：聊天口）
  ✓ 补笔检查——重渲 diff 空＋handbook --check 绿
  ✓ commit 信息含批号/规范前缀
—— 合计：1/5 项红（close 只核验，不合并）
```

**考题红是既有环境问题，不是本批回归**：`-k` 发现式会把 `test_page_ledger_*` 一并载入，
它们 `from tests.test_page_ledger_dag import …` 在 discover 语境下 `ModuleNotFoundError`（4 个
import error）。同一命令在 master 主工作树原样复现（Ran 18 / FAILED errors=4）；本考题本体
`python3 -m unittest discover -s tests -p test_math_governance_b88.py` 实跑 **14/14 OK**。
gates 两趟第二趟只剩「聊天口」一道红（基线 2 道：聊天口＋执法登记），不劣于基线。
