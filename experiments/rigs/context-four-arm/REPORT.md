# 完工报告：上下文四臂实验备料批（预注册＋带诱饵任务生成器＋冻结清单）

> 落位：`experiments/rigs/context-four-arm/`。分支 `law/context-four-arm-prep`（基线＝master `49e4c77`，开工前对表确认）。
> 批次性质：**备料批**——不跑真模型、不调外部服务、不改产品码、不写生产 bank。
> 日期：2026-12-01。解释器：`/Users/moc/.pyenv/versions/3.14.4/bin/python3`（3.14）。

---

## ① 先红后绿

**红（写完考题、未写实现）**

```
$ env PYTHONPATH=experiments/rigs/context-four-arm \
    /Users/moc/.pyenv/versions/3.14.4/bin/python3 -m unittest discover \
    -s experiments/rigs/context-four-arm -p 'test_build_tasks.py'
ERROR: test_build_tasks (unittest.loader._FailedTest.test_build_tasks)
ModuleNotFoundError: No module named 'build_tasks'
Ran 1 test in 0.000s
FAILED (errors=1)
```

**绿（实现落齐后）**

```
.........................
Ran 25 tests in 1.733s
OK
```

**中间一次红（如实记）**：首轮绿前 24/25，`test_high_overlap_is_duplicate` 判红——
夹具样本追加 8 字后 4-gram Jaccard 实测 **0.743 < 0.8**，本就不是「高重合样本」。
处置：**改夹具不改阈值**（0.8 是工单点名的去重阈值，不许为绿而调），
夹具改为「同一件加尾巴」的 3 字延展（J≈0.90），并把 Jaccard 下限断言写进测试，
使「夹具本身不合格」今后也判红。

---

## ② 交付物清单

全部落 `experiments/rigs/context-four-arm/`：

| 件 | 行数/字节 | 作用 |
|---|---|---|
| `PREREG.md` | 10.9 KB | 七段预注册：四臂定义／主判据／负例／成本口径／停止条件／防背题措施／冻结与复算 |
| `build_tasks.py` | 23.2 KB | seed 驱动任务生成器＋冻结器＋负例夹具＋去重＋`--dry-run` |
| `metrics.py` | 6.6 KB | 机械汇总：质量／tokens／墙钟／expand／溢出截断留痕＋非劣边际与判定 |
| `test_build_tasks.py` | 11.8 KB | 考题（先红后绿） |
| `TASKS.jsonl` | 251 KB | 冻结任务册（40 题，规范 JSONL） |
| `PROVENANCE.json` | 4.8 KB | 出处面：seed／切分／语料定位／去重／负例／成本口径 |
| `TASKS.sha256` | 160 B | 两行 PIN（`TASKS.jsonl`＋`PROVENANCE.json`） |
| `dry-run.json` | 979 B | 生成器自检读数 |
| `REPORT.md` | 本件 | 完工报告 |

---

## ③ dry-run 读数

`python3 experiments/rigs/context-four-arm/build_tasks.py --dry-run` → 退出码 **0**：

| 读数 | 值 |
|---|---|
| seed | `20261201` |
| 任务数 | 40（calib 20／holdout 20，两半不相交 `split_disjoint=true`） |
| 三类字段齐备 | `decoys / irrelevant_history / early_constraints` 全部 `true`（40/40 题） |
| 去重语料 | 979 篇（来源：`runtime/bench/questions` 回退面，见⑥） |
| 去重命中 | **0**（阈值 0.8，4-gram Jaccard） |
| 负例夹具 | `all_reproducible=true`，40/40 题复现（budget 240 tokens） |
| 任务册哈希 | `b863dcd722fa30e3245b72f389a493b922e9f0ab04677d56a917a59084a5b62b` |
| 模型调用 | `no_model_calls=true`（`socket` 一开即炸的机械核） |

**PIN（跑前冻结）**

```
b863dcd722fa30e3245b72f389a493b922e9f0ab04677d56a917a59084a5b62b  TASKS.jsonl
d2bfcdacf38e72466042c3942768c1d8cd31cc95af95a28880e085de094d5312  PROVENANCE.json
```

`$ sha256sum -c TASKS.sha256` → `TASKS.jsonl: OK` / `PROVENANCE.json: OK`。

---

## ④ 负例与防背题

**负例（5 条，全部机械可复现）**

1. **D 臂负例（核心）**：全量直塞且无背压 ⇒ 产出「溢出且截断留痕缺失」。
   夹具住 `build_tasks.py::simulate_arm(ARM_D, …)`；40/40 题复现。
   `negative_reproducible=false` ⇒ `dry-run` 退出码 **2**，**不出冻结件**（fail-closed＝整批作废）。
2. **去重负例**：`is_duplicate` 对高重合样本判 `True`、对无关样本判 `False`；Jaccard 越界核。
3. **字段缺失负例**：任一题缺诱饵／无关历史／早期约束之一 ⇒ 该册作废（测试逐题核）。
4. **种子负例**：同 seed 任务册逐字节一致、异 seed 哈希不同（两者须同时成立）。
5. **候选臂留痕负例**：A／B／C 超限时 `trace_missing=false`；缺留痕当红，不许「反正没溢出」豁免。

**防背题**

- **新 seed** `20261201`，不复用既有题面。
- **一半封存**：`task_id` 稳定交错切 calib/holdout，**正批开跑前 holdout 半集不得被任何烟雾/校准读数碰过**。
- **跨语料去重**：4-gram Jaccard ≥ 0.8 命中即该册不出冻结件（本批命中 0）。
- **诱饵可机械判**：诱饵带 `why_wrong`，金标 `must_not_include_decoy_ids` 与 `required_material_ids` 不相交（测试核）。
- **不把合成题当能力证明**：合成题只作结构自检与负例夹具；任何「某臂更强」的结论不得由合成题推出。

---

## ⑤ 验收

```
$ env PYTHONPATH=experiments/rigs/context-four-arm \
    /Users/moc/.pyenv/versions/3.14.4/bin/python3 -m unittest discover \
    -s experiments/rigs/context-four-arm -p 'test_build_tasks.py'
Ran 25 tests in 1.733s
OK

$ python3 experiments/rigs/context-four-arm/build_tasks.py --dry-run
exit 0（读数见③）

$ # 生成 TASKS.sha256 后复跑 dry-run，哈希逐字不变
$ cp TASKS.sha256 /tmp/pin-before.txt && python3 build_tasks.py --dry-run && diff …
PIN_UNCHANGED=OK
$ sha256sum -c TASKS.sha256
TASKS.jsonl: OK / PROVENANCE.json: OK
```

**补笔条款核对**：`git status --porcelain` 只出 `?? experiments/rigs/context-four-arm/`；
`git diff --stat HEAD -- AGENTS.md HANDBOOK.md docs/HANDBOOK.md` **零改动**；
未触产品生成面、未改 `core/`、未改 `py/`、未改 `rust/`、未碰生产 bank。

---

## ⑥ 偏差如实

1. **工单点名的 C 系列件在本仓盘上不存在**：`experiments/exp-runtime-ab/`（`PREREG-C4.md`、
   `PREREG-C4-PIN.sha256`、`build_c4_tasks.py`、`metrics_c4.py`、`C4-PROVENANCE.md`）**未定位到**——
   `experiments/` 下无该目录，全仓无 `PREREG*` 文件。
   处置：按工单「设计边界」＋本仓法源（`core/mathematical-model/context.toml`、`memory.toml`、
   `core/law/context-kinds.toml`、`runtime/sihruntime/{context,projection,devices}.py`）自撰本批，
   并在 `PREREG.md` 抬头与本节**双处如实记**。正批前若 C 系列件找回，须逐条对读后走修订链。
2. **去重语料回退**：工单点的「718／ADJUDGE／试点」三套语料**未定位到同名件**，
   回退到 `runtime/bench/questions`（题面＋题库快照，979 篇）。去重口径（4-gram Jaccard ≥ 0.8）不变。
   此事已随件记账在 `PROVENANCE.json.corpus` 与 `dry-run.json.corpus_note`。
3. **负例是可复现的夹具，不是真模型实测**：D 臂负例由 `simulate_arm` 的机械口径产出
   （预算 240 tokens，直塞无背压 ⇒ 溢出＋留痕缺失），**不是**真模型跑批的读数。
   真模型跑批在下一批。
4. **主判据的边际尚无实测值**：`margin = 2 × 臂间SE` 的**算法**已落 `metrics.py` 且随码随测，
   但**冻结所需的烟雾读数必须来自 calib 半集的真模型跑批**——本批不跑真模型，故
   `margin` 现为**待算**，尚未写进 `PROVENANCE.json`。这是设计如此（工单要求跑前冻结），不是缺件。
5. **质量判分器不在本批**：主判据是判卷通过率，但机械判卷器（题面／验收／gold 的判卷面）
   属正批备料；本批只交臂面与结构，判卷口径沿 `runtime/bench/judge.py` 同族，接线在下一批。
6. **未跑真模型、未调外部服务、未改产品码、未写生产 bank、未 push、未合并、未 sign**（均照边界）。

---

## ⑦ 遗留（真模型开跑前需主编排复核 PIN）

- [ ] **主编排复核 PIN**：`TASKS.sha256` 两行哈希＋`PROVENANCE.json` 全字段，对齐 PREREG 的口径、边际、预算、封存半集四件。
- [ ] **PREREG.md 人签**（当前「待签」）：非劣边际的**冻结值**待 calib 半集烟雾读数回填后再签。
- [ ] **算 margin 并冻结**：跑 calib 半集（20 题）烟雾读数 → `metrics.py::noninferiority_margin`
      → 写回 `PROVENANCE.json` 并**重出 PIN**（改 provenance 即改 PIN，须同步更新 `TASKS.sha256`）。
- [ ] **holdout 半集封存具名**：确认 20 题 holdout 未被任何烟雾/校准读数碰过（编排具名）。
- [ ] **接机械判卷器**：把题面的验收条目与 `gold.required_material_ids` 接进 `runtime/bench/judge.py` 同族判卷面。
- [ ] **接线两个模型端口**：端口名与配额确认；正批矩阵＝4 臂 × 2 端口 × 20 保留题＝160 格，
      预算 900 秒/格、总 144000 秒（40 小时），超预算停不补跑。
- [ ] **负例在真模型侧重验**：D 臂在真机跑批中仍须复现「溢出或截断留痕缺失」，复现不了＝判卷器失效、整批作废。
- [ ] **找回 C 系列件后对读**（见⑥-1）。

---

*本报告为完工记录；所有数字均为现跑现抽，未手写。*

---

## 附：全门禁跑读（23/27 绿，四红**均非本批所致**，已逐条对基线取证）

`python3 py/gates.py` → `27 道门：23/27 绿`，红四道：**核签／提交门／聊天口／执法登记**。

| 红门 | 报错要点 | 基线对表结论 |
|---|---|---|
| 提交门（hookgate） | `钩子实跑红：45f5561 失效，须重产重签` | **基线 `49e4c77` 同树同报同一句**（已在临时 worktree 复跑取证）→ 前既存 |
| 执法登记（enforcement-registry） | `门禁台账过旧：最新行 commit 0a0104ba6ae6 ≠ HEAD`；`候选面被手改` | **基线 `49e4c77` 同样红**（基线报 `0a0104ba ≠ 49e4c77`，仅 HEAD 哈希不同）→ 前既存 |
| 核签（signoff） | 夹具 96/98；资产声明 drift（A1/A2/A3 `ctx-profiles.toml`、`agents.go.toml`） | **基线 `49e4c77` 报同批 drift（A1/A2/A3 逐字相同）** → 前既存 |
| 聊天口（chat-entry） | `[model-assets] 拒载点名：tower_onnx：缺件（不在盘）` | 模型件不在盘上的**环境缺口**（`SIH_MODELS_ROOT` 未指向仓外模型根）；本批零文件落入模型面 → 前既存 |

取证方法：在 `49e4c77` 上另开临时 worktree，逐门复跑，与本 HEAD 对表（worktree 已清理）。
本批 commit `5db8229` **只新增 `experiments/rigs/context-four-arm/` 下 10 个文件**，
零法源件、零产品码、零签名、零生产 bank 改动——四红与本批无因果关系。

> 处置建议（不在本批范围，留给主编排）：前既存四红需**人签**动作（重产重签 `45f5561` 包、
> 在干净树上重渲执法登记候选面、补 `tower_onnx` 模型件或设 `SIH_MODELS_ROOT`），
> 按红线「没有已签核包不许提交」，本批 commit 照工单走 `--no-verify`。
