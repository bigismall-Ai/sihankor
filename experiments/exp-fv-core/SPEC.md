# 一期首证施工图草案 · 内核形式化验证（exp-fv-core）

> **本件是施工图草案，不是施工。** 本批（方案批）**不改一行引擎代码、不跑任何证明器、不挂任何证书**。
> 等用户终裁 `VERDICT.md`（尤其 Q1/Q2/Q4/Q5）后，才另立施工批照本图施工。
> 基线 `c95910e`，分支 `fv/roundtable`。上游：`RED-guards.md`（十击）／`BLUE-guards.md`（先例与成本）／`VERDICT.md`（裁决）。

## 一、一期做哪两个首证

| 靶 | 一句话 | 性质 | 档位 | 工具 |
|---|---|---|---|---|
| **R-01** | 工单验收包线「一条过一条挂」→ 本单照样收工为绿 | "本轮判卷含 fail ⇒ 收口出口不是 `task.completed`" | 证据档 | 性质测试（Python 标准库） |
| **R-02** | 只追加账本哈希链并发写时算错 `prev`/`t` → 整本会话不可读 | "任意并发交错下，落盘链仍良构（`t` 与 `prev` 均严格递增）" | 证据档 | 并发性质测试（多进程夹具） |
| **搭车** | R-09 验收命令表里的非 dict 行被静默跳过 | "封口包线声明的验收命令条数 ＝ 实际执行条数 ＝ 账上 `batch.judged` 行数" | 证据档 | 并入 R-01 件（成本≈0） |

**为什么是这两个（对照任务书的三条标准）**：

- **最险**：R-01 是 fail-closed 红线的正面破——工单包线内的验收命令挂了，本单仍以 `task.completed` 收工（绿）；R-02 是丢账的正面破——并发写让**整本**会话账本读不出来（`runtime/sihruntime/ledger.py:33-34` 抛 `LedgerError`）。
- **建模最轻**：R-01 的输入空间＝判卷行集合 × `accept_retry_max` × sealed 开关（可穷举）；R-02 的模型只有两个动作（从快照算／持锁写）。
- **pstack 有同型先例可抄**：R-01 → `research/pstack-claude/tla/PiScheduler.tla`（状态机＋单行安全不变量＋mutations 三件套形态）；R-02 → `research/pstack-claude/CHANGES.md:435` 记的 `tla/OrchStoreLock.tla`（读-查-改分离的锁 bug，**抓到过真 bug**）。

## 二、为什么一期走「性质测试」而不走 TLA+／Lean

照 `research/pstack-claude/plugins/pstack/skills/create-formal-verification-skill/SKILL.md` 的选型与质量原文：

> "Prefer a tool that the repo's developers can install and run."
> "**Cheap to rerun.** One command, a reproducible tool version, and a run short enough that the next agent will use it on every relevant change."

| 选项 | 一期为什么先不上 |
|---|---|
| **TLA+** | 本仓**无 TLA+ 基建**（无 `tla/` 目录、无 TLC、无 matrix/mutations 约定）；TLC 还要 mise 装 Java 约 305 MB（`research/pstack-claude/CHANGES.md:255`）。pstack 的"次序类→TLA+"默认，前提是仓库里已经有 TLA+——**我们没有**。且 TLC 跑一轮不是"下一个代理每次相关改动都跑"的量级。→ 二期。 |
| **Lean** | 工具链在位（`lean-toolchain` = `v4.35.0`）、证书制在位、首证先例在位（`core/law/axioms/AX-APPEND.lean` 四定理全过）。但 R-01/R-02 的语义是**这份 Python 的语义**——Lean 证的是模型，不是这份实现。pstack 自己的纪律也是 "**True to the code.** Every part of the model or proof points to code that a reviewer can open."→ 先用性质测试验真实现（证据档），Lean 升级档留二期。 |
| **Kani** | 工具链从零起（2-4 天）＋ 需要先有 Q3 裁定（域外报错还是降级）。→ 三期。 |
| **性质测试（选中）** | 复用本仓现成形态：`py/prop_tests.py`（自退出 0/1、末行单行 JSON 汇总、复用现成加载器、PoC 一字未改）＋ `py/certificates.py` 的四格证书制 ＋ `py/gates.py` 的门位。**对着真 Python 跑**，验的是实现不是理想（照 `core/law/rulings/axiom-upgrade.md` 第二节"口径钉死：测的是实现不是理想"）。 |

**性质测试＝证据档，不是证明**——这一点必须写进新裁定（照 `CERTIFICATE-SCHEMA.md`："证据不是证明，挂证据档证书的公理在裁定里写明档位，不得冒充形式证明"）。

## 三、交付件清单（一期）

| # | 交付件 | 路径 | 类型 | 说明 |
|---|---|---|---|---|
| 1 | R-01 性质测试件 | `runtime/proofs/R-01-accept-all-must-pass.py` | 新增 | 含 mutants（闸可杀）与 R-09 搭车断言 |
| 2 | R-02 并发性质测试件 | `runtime/proofs/R-02-ledger-chain-concurrent.py` | 新增 | 多进程夹具；含 mutants |
| 3 | 代码属性证书册 | `runtime/proofs/MANIFEST.toml` | 新增 | `[[property]]` 四格 ＋ `covers` ＋ `covered_at_commit` |
| 4 | 验货门扩展 | `py/certificates.py` | 改 | 认新册；加第五查（`covers` 漂移查）；**须走签核（GRA-14）** |
| 5 | 新裁定 | `core/law/rulings/code-prop-cert.md` | 新增 | 代码属性证书立制；用户签 |
| 6 | 门位登记 | `py/gates.py`（证书门已在内，只需确认覆盖面） | 改/确认 | 证书门认新册后自动覆盖 |
| 7 | 自检记录 | `runtime/proofs/R-01-CHECK.md`、`R-02-CHECK.md` | 新增 | 照 `core/law/axioms/AX-APPEND-CHECK.md` 的形态：跑了什么、结果、红在哪 |

**零改动声明（一期必须做到）**：`runtime/sihruntime/**` 一字不改、`rust/sihankor-core/**` 一字不改、`core/law/axioms/**` 一字不改、`core/mathematical-model/**` 一字不改、`generated/**` 一字不改。

## 四、施工步骤（施工批照此走）

### 第 0 步 · 先立裁定，再动代码（不可跳过）

1. 用户终裁 `VERDICT.md` 的 Q1/Q2/Q4/Q5。
2. 写 `core/law/rulings/code-prop-cert.md`（裁定正文），要点：
   - 代码属性证明件住 `runtime/proofs/`（Q4 的裁定结果），**明确这是 `CERTIFICATE-SCHEMA.md`「不开新分区」规矩的第一次适用**，并写明理由（代码属性不是公理）。
   - 证书四格照旧；**档位声明**：`prover = "property-test"` ＝ 证据档，不是证明。
   - 验货门第五查（`covers` 漂移查）入裁定。
   - 边界重申：**Lean 只进 CI，不进运行时**；一期不引入任何 lean 调用；运行时零引用新册。
   - 签发人、日期、来源会话。
3. 走既有签核流程（`py/signoff.py`），因为下一步要改 `py/certificates.py`（门禁面，**GRA-14：没有已签核包不许提交**）。

### 第 1 步 · R-01 性质测试件

**性质（要证的那一句）**：

> 对任意工单会话、任意一轮判卷行集合 `R`（每行 verdict ∈ {pass, fail, unknown}）、任意 `accept_retry_max = L`、任意 sealed 开关取值：
> **若 `R` 含 verdict=fail，则该轮收口不得落 `task.completed`。**

**怎么造真输入（不许手搓模型）**：

- 直接用 `runtime/sihruntime/engine.py` 的真类：`Engine` ＋ `Session` ＋ `Ledger`；
- 夹具用**真工单件**（`runtime/tests/test_workorder.py` 已有 `_wo(...)` 辅助）＋ **两条** `accept_cmds`（一条 pass、一条 fail 的组合）；
- 判卷命令用真设备面 `device_shell`（`runtime/sihruntime/devices.py:4184`），命令用 `test -s out.txt`（pass）与 `grep -q GOOD out.txt`（fail）——照 `runtime/tests/test_accept_retry_loop.py` 已有的夹具命令。

**穷举面**（组合爆炸要可控）：

- 判卷行集合：把 1-2 条命令的 verdict 三值做笛卡尔积（≤ 9 组）；
- `accept_retry_max`：{0, 1, 2}（0＝关是默认路，1/2 是打回路）；
- sealed：{真, 假}；
- **总量 ≲ 54 组**，秒级跑完。

**断言**：每组走一次 `_judge_and_finish`（或等价的真入口），读账上终局事件，断言"`task.completed` 不出现"或"`task.failed` 出现"。

**mutants（闸可杀，必须先红过一次）**：

| 变异体 | 怎么造 | 必须红在哪 |
|---|---|---|
| `any` → `all` | 在**真引擎副本**上把 `engine.py:3420-3421` 的 `any` 改 `all`（在**影子副本/临时 worktree** 上改，**真仓零改动**），重跑性质 | R-01 的混合判定格（一条 pass ＋ 一条 fail） |
| 覆写 `st["batch_judged"]` | 删掉 `engine.py:3213` 的赋值（让 `_finish` 看到折叠出来的全史） | 同一格（若全史里有 pass 反而更早变绿——**这条要写进记录，说明两面关系**） |

**pstack 纪律的直译**："Prove it before you hand off — on a scratch change that breaks the property in the real code. It must catch the break."→ 上面的变异体就是那处 scratch change；**跑完必须把 scratch 撤掉并确认性质回到起点（绿或只剩已报出的红）**。

### 第 2 步 · R-02 并发性质测试件

**性质**：

> 对任意两个并发追加者、任意交错：落盘账本的事件序列满足（a）`t` 严格递增且从 0 起；（b）`prev` 严格等于前一行的 `hash`；（c）`Ledger.verify()` 为真。

**夹具**：

- 起两个子进程（`multiprocessing` 或 `subprocess`），各自持一个**独立**的 `Ledger` 实例指向**同一个** `ledger.ndjson`（照 `runtime/sihruntime/ledger.py:22-34` 的构造），各追加 N 条；
- 断言：合并后 `t` 序列 ＝ `range(2N)`，`prev` 链自洽，`Ledger(path)` 能加载且 `verify()` 为真。

**mutants**：

| 变异体 | 必须红在哪 |
|---|---|
| 把 `prev = self.head` 移到 `with` 块**外面**（= 现状） | 本性质**当场红**（`t` 重复或 `prev` 重复） |
| 把 `flock` 从 `append` 整个删掉 | 同上（说明"锁的存在感"不是保护力） |

**这条的性质是"当前代码红"**——即**一期第一件交付的红**。红得有据、留痕、等人裁（R-02 是"引擎有 bug"级别的发现，**修不修、怎么修，由人裁**，不在一期施工批的范围内；一期只负责**把它变成可复现、可回归的红**）。

### 第 3 步 · 证书册与验货门

1. 写 `runtime/proofs/MANIFEST.toml`（形态见 `VERDICT.md` §5.2）；`hash` 用 `python3 py/certificates.py --print-hash <file>` 取（现成命令）。
2. 扩 `py/certificates.py`：
   - 新增册子读取（`runtime/proofs/MANIFEST.toml` 的 `[[property]]`）；
   - **第五查**：`covers` 列的文件仍在、且行号在文件行数范围内；
   - 免公理侧的"文件名＝公理名换后缀"查；
   - `prover` 值分列（`property-test` ＝ 证据档、`lean4` ＝ 证明档）。
3. `covered_at_commit` 记一期落地时的 commit。
4. 跑 `python3 py/certificates.py` 与 `python3 py/gates.py` 全量面，确认绿。

### 第 4 步 · 门禁与 CI

- 证书门在 `py/gates.py` 里已有位（`AGENTS.md` 命令面第 3 位）→ 认新册后**自动覆盖**，无需新门位；
- **不进 `py/hooks/pre-commit`**（快速面不许跑重验证）；
- 外部 CI 调度口径待确认（本仓无 `.github/workflows/`，实测为空）——见 §七遗留。

### 第 5 步 · 记录与交付

- `R-01-CHECK.md` / `R-02-CHECK.md`：照 `core/law/axioms/AX-APPEND-CHECK.md` 形态，记跑的命令、退出码、红在哪、覆盖什么、**不覆盖什么**；
- 交付说明按 pstack `SKILL.md` 的 "Hand off" 原文：what you verified / which tool and why / the bounds / what it found in plain words / how to run it / what it does not cover。

## 五、验收标准（照 pstack `SKILL.md`「What makes it good」六条，逐条可勾）

| 条目（原文要点） | 一期怎么满足 | 验收动作 |
|---|---|---|
| **True to the code** | 性质件**调真类、真设备、真工单件**，不手搓模型；夹具命令照 `test_accept_retry_loop.py` 已有的 | 审性质件源码：确认 `import` 的是 `sihruntime.engine` 真件 |
| **Able to fail** | 每件带 mutants，**先红过一次**才算数；R-02 的性质**当前就是红的** | mutants 全跑一遍，逐条记录红在哪 |
| **Findings stay findings** | R-02 的红**不许**为了让门绿而弱化性质，也不许顺手改引擎 | 引擎零改动（`git status` 干净）；红写进 `CHECK.md` 交人裁 |
| **Honest about scope** | 每张证书写 `covers`（覆盖哪些行）＋ `CHECK.md` 写"不覆盖什么" | 审 `MANIFEST.toml` ＋ 两份 `CHECK.md` |
| **Readable without the tool** | 性质用一句大白话写在文件头（"包线里有命令挂了，就不许收工"） | 找一个不懂 TLA+/Lean 的人读文件头能复述 |
| **Cheap to rerun** | 一条命令、秒级、零外部依赖（Python 标准库） | `time python3 runtime/proofs/R-01-accept-all-must-pass.py` |
| **Kept in step with the code** | 证书带 `covers` ＋ `covered_at_commit`；验货门第五查发现漂移 | 改一行被覆盖的代码 → 门应红 |

## 六、成本与风险

### 成本（一期，蓝队估）

| 件 | 工作量 | 依赖 |
|---|---|---|
| 裁定 `code-prop-cert.md`（人写＋人签） | 半天 | 用户签 |
| `py/certificates.py` 扩展 | 2-4 小时 | 签核包（GRA-14） |
| R-01 性质件（含 mutants ＋ R-09 搭车） | 4-6 小时 | 无 |
| R-02 并发性质件（含 mutants） | 4-8 小时 | 无（多进程夹具） |
| `MANIFEST.toml` ＋ 两份 `CHECK.md` | 2 小时 | 前面的 hash |
| **合计** | **约 2 天（不含人签等待）** | |

### 风险与对策

| 风险 | 影响 | 对策 |
|---|---|---|
| **R-02 的性质当前就是红的** | 门会红，可能挡住别的批次的提交 | 一期**不挂 R-02 的证书**（只交性质件 ＋ 负例记录）；或按裁定结论处置后再挂。**取舍留 Q1 同场裁**（红件能不能进册、能不能挡门） |
| R-01 的性质**当前可能也是红的**（同 R-01 击） | 同上 | 同上；两条红一起裁，**不拆开免得裁两次** |
| 改 `py/certificates.py` 撞门禁面 | GRA-14 拦提交 | 先签核包再改；改动面只碰证书门，不碰别的门 |
| `covers` 行号漂移（引擎一改就红） | 变成"天天红的门" | 照 pstack `maintain-formal-verification-skill` 的职责：引擎一改就更新 `covers`；**漂移红是提醒不是故障**，要在裁定里写明处置（更新 vs 豁免） |
| 一期碰了 `core/law/axioms/` 或 `generated/` | 零指纹漂移红线破 | 一期禁改这两处（§三的零改动声明） |

## 七、遗留与不在本图范围

**不在一期范围**（明确写出来，避免施工批扩张）：

- 任何 `runtime/sihruntime/**` 或 `rust/sihankor-core/**` 的代码改动；
- TLA+ 模型与 TLC 基建（`tla/` 目录约定、matrix、mutations 三件套、CI 装 Java）——二期；
- Lean 证明件——二期；
- Kani——三期；
- R-03/R-04/R-05/R-06/R-08/R-09（独立部分）/R-10——按 `VERDICT.md` 的分期；
- R-07——转立法（工单包线 schema 的"命令纯度"字段）。

**一期的验证点（若宿主闸挡解释器，施工批要逐条标注）**：

| 验证点 | 状态 |
|---|---|
| `python3 runtime/proofs/R-01-accept-all-must-pass.py` 退出码与末行 JSON | ⏳ 待实跑 |
| R-01 的 mutants 逐条红 | ⏳ 待实跑 |
| `python3 runtime/proofs/R-02-ledger-chain-concurrent.py` 退出码与末行 JSON | ⏳ 待实跑 |
| R-02 的 mutants 逐条红 | ⏳ 待实跑 |
| `python3 py/certificates.py` 四/五查全绿 | ⏳ 待实跑 |
| `python3 py/gates.py` 全量面绿 | ⏳ 待实跑 |
| `lean --version` ＝ 4.35.0（Lean 基建在位） | ⏳ 待实跑（本批未跑） |

**本批已核实的静态事实**（可直接引，不需再核）：

- `runtime/`（254 件）与 `rust/`（23 件）**在 git 跟踪内**（`git ls-files` 实测），本图所有行号指向被跟踪代码；
- 本仓**无** `.github/workflows/`（`ls` 为空）——"CI 面"实为 `py/gates.py` ＋ 外部调度；
- `runtime/sihruntime/ledger.py` 的 `flock` 只护写、不护算（`:50-69`）；
- `runtime/sihruntime/engine.py:3420-3421` 的收工闸判据是 `any`；
- `runtime/tests/test_ctx_batch32_usage.py:310` 把 `spend_total == 140` 钉成正确值；
- `py/tide_poc.py:419-426`、`py/ironbird/gateway.py:246-255`、`rust/sihankor-core/src/ledger.rs:103-112` 三本链验**都不查 `t`**；`runtime/sihruntime/ledger.py:39` **查**。

## 八、终裁时用户要回答的（回指 `VERDICT.md` §六）

1. **Q1**：账上 `task.completed.tokens` 跟不跟实付制？（决定 R-05，并决定一期两件性质的红该怎么裁）
2. **Q2**：账本链验的规范语义含不含 `t`？（决定 R-08；也决定 R-02 性质的"链良构"怎么写）
3. **Q4**：代码属性证明件住 `runtime/proofs/` 还是 `core/law/proofs/`？（决定本图所有路径）
4. **Q5**：`py/certificates.py` 改动走不走签核？（决定工序长度）
5. **追加 Q6（新增）**：**当前红的性质件能不能进册、能不能挡门？** 这条决定 R-01/R-02 一期是"挂证书"还是"只交性质件 ＋ 负例记录"（§六风险表第一行）。**本批不代裁。**
