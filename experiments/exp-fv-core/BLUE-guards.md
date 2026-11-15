# 蓝队防守书 · 内核形式化验证靶点（exp-fv-core，方案批）

> 本件回答红队十击的四个问题：**① pstack 怎么验同类机制（贴路径）；② 我们的 Lean 基建能复用多少；③ 建模工作量估计；④「Lean 只进 CI」边界下验证件住哪、CI 怎么跑、mutations 形态怎么接。**
> 本件是**方案件**，不含任何已跑过的工具输出。

## 一、我们的基建盘点（复用量从这里算）

| 基建 | 位置 | 现状 | 能不能接 |
|---|---|---|---|
| Lean 工具链 | `lean-toolchain` = `leanprover/lean4:v4.35.0` | 在位；`py/hooks/pre-commit:26-30` 找不到 `lean` 就拦提交（失败关闭） | ✔ 直接可用 |
| Lean 证明件（公理侧） | `core/law/axioms/*.lean`（7 件）＋ `AX-APPEND-CHECK.md` 等 7 件 CHECK 记录 | 首证 `AX-APPEND.lean` 四定理全过（记于 `AX-APPEND-CHECK.md`） | ✔ 形态可抄 |
| 证书制（四格） | `core/law/axioms/CERTIFICATE-SCHEMA.md` | `prover/proof/check/hash` 四格；升级四步；验货门四查 | ✔ 可抄，但**挂接面要新形**（见 §四） |
| 验货门（有证必绿） | `py/certificates.py` | 四查＝文件在／hash 对／文件名对／check 退出码 0 | ⚠ 硬编码 `AXIOMS = core/law/axioms` 且校验"文件名＝公理名换后缀"（`py/certificates.py:35, 51-60, 62-70`）——**代码属性不是公理，这两条要开新面** |
| 性质测试（证据档） | `py/prop_tests.py` | 自退出 0/1、末行单行 JSON 汇总；复用 `tide_poc` 的 canonical/tokenize/Parser，PoC 一字未改（`core/law/rulings/axiom-upgrade.md` 第二节） | ✔ 最省力的接入口 |
| 全量门禁 | `py/gates.py`（24 道） | 证书门（`certificates`）是其中一道 | ✔ 新证明件挂进去即可 |
| 快速门禁 | `py/hooks/pre-commit` | 核签红线＋Lean 骨架＋潮汐事务 | ⚠ 提交前**不应**跑重验证（见 §四） |
| CI 配置 | **无** `.github/workflows/`（实测 `ls` 为空） | "CI 面"实为 `py/gates.py` 全量面 ＋ 外部 CI 调度 | ⚠ 需跟外部 CI 的对接口径确认（偏差节） |
| TLA+ 基建 | **无**（本仓无 `tla/` 目录、无 TLC、无 matrix/mutations 约定） | pstack 侧 TLC 靠 mise 装（含 Java，约 305 MB，`research/pstack-claude/CHANGES.md:255`） | ✘ 从零起（天级） |
| Kani 基建 | **无**（`rust/sihankor-core/Cargo.toml` 无 kani 配置） | Kani 需 `cargo kani` 工具链 | ✘ 从零起（天级） |
| Rust 内核对表 | `py/ironbird/crosscheck.py`、`py/kernel_check.py` | 两面对表的执法面已在本仓 | ✔ 性质件可挂进同一张对表单 |

## 二、pstack 先例对照（逐击）

pstack 侧的原件在 `research/pstack-claude/`（只读）。三件核心形态：

- **`tla/PiScheduler.tla`**（18 KB）＋ `tla/PiScheduler.mutations`（4 KB）＋ `tla/PiScheduler.matrix`（4 KB）
- **`lean/Model/WatchPoll.lean`**（52 KB）＋ `lean/Model/WatchPoll.mutations`（4 KB）＋ `lean/Model/WatchPoll.statements`（158 KB）
- **`plugins/pstack/skills/create-formal-verification-skill/SKILL.md`**（四步闭环：选靶 → 选工具 → 生成技能 → **先证自己会红** → 交付）

pstack 0.9.79 的三个修复**全部来自模型**（`research/pstack-claude/CHANGES.md:435`）：

> "The three fixes above came from models of the code, which ship with them: `lean/Model/WatchPoll.lean` for the polling arithmetic, and `tla/PiScheduler.tla` and `tla/OrchStoreLock.tla` for the scheduler and the lock. **Two runs of each TLA+ model still fail by design and record narrower findings these fixes do not close.**"

三处修复各自的性质，正是我们的十击的原型：

| pstack 修复 | 性质 | 对我们的原型 |
|---|---|---|
| `watch-pr --interval` 上限 2147483.647 秒以上 → 定时器延迟被换成 1 ms（`CHANGES.md:431`） | **整数上限口径**（Lean 证的） | R-03、R-04、R-05、R-10 |
| `/loop` 在手工压缩期间把唤醒槽封死 → 每次唤醒都拒绝下一个 run（`CHANGES.md:433`） | **状态机次序**（TLA+ 证的） | R-01、R-09 |
| 锁的释放会删掉强制接管刚写下的锁（读→查→改三段分离，`CHANGES.md:435`） | **并发 TOCTOU**（TLA+ 证的） | R-02、R-06 |

> pstack 的 `watch-pr` 那个坑，本仓**已经防住了**：`runtime/sihruntime/devices.py:4194-4198` 把 shell 超时钳在 `[1, 300]`（`_clamp_timeout`）。所以 R-10 不是"又一个 2^31"，而是"跨语言复刻域的选择"——同族的另一件事。

### 逐击对照表

| 击 | pstack 同型先例（路径） | pstack 怎么验的 | 我们的类 | 建模工作量 |
|---|---|---|---|---|
| **R-01** | `tla/PiScheduler.tla` | 状态机＋单行安全不变量＋mutations（把 `sealed' = (sealed ∨ running)` 改成 `sealed' = TRUE` 就红） | 次序类 | **性质测试：小时级（4-6h）；TLA+：天级（2-3 天）** |
| **R-02** | `tla/OrchStoreLock.tla`（0.9.79 随修复进仓；后随 orch CLI 退役删除，`CHANGES.md:123`） | 锁的交错建模＋"拿不到就退" | 并发类 | **并发性质测试：小时级（4-8h）；TLA+：天级（2-3 天）** |
| **R-03** | `lean/Model/WatchPoll.lean` | 把语义**定义**成 Lean 函数（`queryBackoffSeconds`），证它等于 JS 口径 | 语义类 | **Lean：1-2 天**；性质测试：小时级 |
| **R-04** | `lean/Model/WatchPoll.lean`（同款：函数定义＋性质证明） | 证"渲染出的值＝从输入重算出的值" | 语义类 | **性质测试：2-4h**（只对表文案与账本） |
| **R-05** | `lean/Model/WatchPoll.lean` 的 `BackoffSpec`（声明一个 `Nat → Nat → Prop` 的规格，把"应该等于多少"写成定理） | 证"两套算法之差 ＝ 可解释的项" | 语义类 | **性质测试：4-6h**；Lean 分解定理：1-2 天 |
| **R-06** | `tla/OrchStoreLock.tla` ＋ `tla/PiScheduler.tla` 的 `TimersOwned`（"活着的定时器 ＝ 场里握着的那把"） | 交错＋所有权不变量 | 并发类 | **性质测试：4-6h**；TLA+：1-2 天 |
| **R-07** | pstack 无同型（pstack 没有"验收命令有副作用"这种面） | —— | 副作用类 | **不是验证缺口，是法源缺口**（见 §五） |
| **R-08** | `lean/Model/WatchPoll.lean`（把"应该怎么算"钉成定理，让实现去对表） | 规格＝定理，实现＝对表面 | 对表类 | **性质测试＋负例夹具：2-4h**；Lean 等价性：1 天 |
| **R-09** | `tla/PiScheduler.tla` 的 `TypeOK`（"状态必须落在合法集合"）＋ `PiScheduler.mutations` 末条（"上界没被强制 → TypeOK 红"） | 状态良构不变量 | 口径类 | **性质测试：2-4h** |
| **R-10** | `lean/Model/WatchPoll.lean`（把 JS 的 `Infinity`／`Nat` 截断语义**显式建模**并标注假设）＋ pstack 选型先例"逐输入类→代码验证器" | 全域性质 | 逐输入类 | **Kani：2-4 天**（含工具链）；性质测试：4-6h |

### 选型纪律（照 `create-formal-verification-skill/SKILL.md` 的原文）

> "Whether events can happen in a bad order usually suits a model checker over a small model of the design, and TLA+ is the default for that in any language. Whether the code itself behaves for every input, as with memory safety, overflow, or a data-structure invariant, usually suits a verifier that runs on the code. ... A property that must hold at every size, where a bound is not enough, can need a proof."

对照我们的实际：**本仓没有 TLA+ 基建**（无 `tla/` 目录、无 TLC、无 matrix/mutations 约定、TLC 还要 mise 装 Java 约 305 MB）。而 pstack 选型的默认是"次序类→TLA+"——**但那条默认的前提是仓库里已经有 TLA+**。我们没有。

**所以蓝队的核心结论是：一期不走 TLA+，走"性质测试（证据档）＋ Lean（证明档）"，TLA+ 留作二期。** 理由三条：

1. **复用面最大**：本仓现成的 `py/prop_tests.py` 形态（自退出 0/1、末行单行 JSON 汇总、复用现成加载器）＋ `py/certificates.py` 的四格证书制 ＋ `py/gates.py` 的门位，都是现成的；TLA+ 要从零建目录约定＋装 TLC＋建 matrix/mutations 两套文件形制＋接 CI。
2. ** Lean 已有首证先例**：`core/law/axioms/AX-APPEND.lean` 四定理全过（`AX-APPEND-CHECK.md`），工具链 `v4.35.0` 在位，`py/hooks/pre-commit:26-30` 已经把"找不到 lean ＝ 拦提交"钉成失败关闭。**接一条新证明文件进去，边际成本最低。**
3. **pstack 的选型逻辑本身允许**：R-01/R-02/R-06 虽是次序类，但**它们的状态空间极小**（判卷行集合 × 重试档；账本追加的两动作；锁表的读-算-写-rename）。pstack `WatchPoll.lean` 证明的正是"小状态空间上的全域性质"——**用 Lean 证小状态空间的不变式，是 pstack 自己用过的形态**，不违背选型纪律。

### 蓝队能给红队的一个坏消息

R-05、R-08、R-10 三击，**现有测试把错误行为钉成了"正确值"**：

- `runtime/tests/test_ctx_batch32_usage.py:310` 断言 `spend_total(session) == 140`（估算 100 ＋ 实付 40）；
- `rust/sihankor-core/src/canon.rs:210-211` 断言 `py_float_repr(1e16).is_err()`；
- `py/ironbird/pcm.py:321-326` 的负例夹具只篡 payload，不篡 `t`。

**这意味着：一期开工的第一件事不是写新检查，是先决定"这些断言哪个是对的"——这本身是一个需要人裁的立法问题**（见 `VERDICT.md` 未决项 Q1）。pstack 的纪律在这里适用：**"Findings stay findings. ... Do not weaken the property or the model until it passes, and do not change product code unless the user asks."**——但反过来也不能**先把红改成绿**再宣布通过。

## 三、Lean 基建能复用多少（逐件）

| 要复用的 | pstack 侧形态 | 本仓侧对应 | 复用度 | 要补的 |
|---|---|---|---|---|
| 证明文件骨架 | `lean/Model/WatchPoll.lean` 头部：来源逐条 `file:line` ＋ 编号假设（`(!)` 标出"代码不保证的"）＋ 逐函数 doc 引用源码行 | `core/law/axioms/AX-APPEND.lean` 已是这个形态（公理侧） | **高**（直接抄骨架） | 假设清单要按引擎重写 |
| 假设标注 | `WatchPoll.lean` 的 `(!)` 约定："The code does not guarantee the ones marked (!)" | 本仓公理证明里无此约定（公理侧不需要） | 中 | 新约定：**每个假设必须标明"代码不保证"还是"宿主保证"** |
| 变异体清单 | `lean/Model/WatchPoll.mutations`：纯文本，`- ` 行必须**恰好出现一次**，`+ ` 行替换；每条声明"哪个性质必须因此红" | 本仓无 mutations 形态 | **需新建** | 见 §四 |
| 漂移指纹 | `lean/Model/WatchPoll.statements`：JSON，记每个声明的 `name/kind/type/typeHash/valueHash` | 本仓有 `generated/model/identities.tsv` 的同款纪律（零指纹漂移） | **高**（形态可抄，且与本仓纪律同源） | 把"模型声明指纹"接进 `generated/` 面 |
| 证明器指纹 | `lean/lean-toolchain` = `v4.34.1`（pstack） | 本仓 `lean-toolchain` = `v4.35.0` | ✔ | 模型须在 `v4.35.0` 下重跑（本仓版本比 pstack 新） |
| 门位 | pstack 靠 CI workflow（`.github/workflows/ci.yml` 内含 tlc/lean/statechart） | 本仓靠 `py/gates.py`（24 道）＋ `py/certificates.py` | 中 | 见 §四的 CI 口径 |
| "先证自己会红" | `SKILL.md`："Prove it before you hand off — ... on a scratch change that breaks the property in the real code. It must catch the break." | 本仓红线"每检查有反例（闸可杀，不自证）" | **高**（纪律同源，措辞可直抄） | 每一张新证书必须配一条 mutants 清单 |

**Lean 侧的一个硬约束（本仓比 pstack 严）**：`core/law/axioms/CERTIFICATE-SCHEMA.md` 与 `core/law/rulings/axiom-upgrade.md` 第三节明写"**Lean 只进 CI，不进运行时**——运行时任何位置出现对 lean/lake 的调用即红"。所以**引擎代码里不许出现任何 lean 调用**；证明件只能挂在 CI 面（`py/gates.py` / `py/certificates.py`），由外部调度执行 `check` 命令。

## 四、「Lean 只进 CI」边界下，验证件住哪、CI 怎么跑、mutations 怎么接

### 4.1 验证件住哪（三条候选，红蓝两队的推荐在 §4.5）

| 候选 | 目录 | 优点 | 缺点 |
|---|---|---|---|
| A. 并入公理册 | `core/law/axioms/` | 复用现成证书制零改动 | **违反法源侧纪律**：`core/law/axioms/` 装的是"公理"，代码属性不是公理；且 `py/certificates.py:35,51-60` 硬编码 `AXIOMS` 目录＋"文件名＝公理名换后缀"校验 |
| B. 执行根新分区 | `runtime/proofs/` ＋ `rust/sihankor-core/proofs/` | **附件离本体最近才不漂**（`CERTIFICATE-SCHEMA.md` 同款理由）；证明与被证代码同目录，改一处就看得见 | 要新立一份 manifest ＋ 扩展验货门 |
| C. 法源侧新分区 | `core/law/proofs/` | 门禁统一在法源侧 | 执行根的代码与证明分居两处，漂移风险上升 |

**蓝队推荐 B**（执行根新分区），理由三条：

1. `CERTIFICATE-SCHEMA.md` 的立制理由原文就是"**证书是公理的附件，附件离本体最近才不漂**"——同一个道理搬过来：**证明是代码的附件**。`runtime/proofs/` 贴着 `runtime/sihruntime/`；`rust/sihankor-core/proofs/` 贴着 `rust/sihankor-core/`。
2. `core/law/` 是法源根，**判据住数据件、代码零私设**（`AGENTS.md` 五条红线第 1 条）。把"引擎代码的性质证明"放进法源根，等于让法源侧开始描述执行根的实现细节——方向反了。
3. `core/law/rulings/axiom-upgrade.md` 附表 A 已经把 AX-PAIRING 判成"**候定**——息消配对是运行时账本性质，需运行时不变量（**候组件层运行时**）"。**"组件层"就是执行根**——这条挂起的公理，未来的落点正是 `runtime/proofs/`，与 B 方案同位。

### 4.2 挂接面（新形，但四格与验货门照旧）

**证书四格照抄**（`CERTIFICATE-SCHEMA.md`）：

```toml
# runtime/proofs/MANIFEST.toml —— 代码属性证书册（新形：公理 → 代码属性）
[[property]]
property_id = "R-01-accept-all-must-pass"
prover = "property-test"          # 或 "lean4"
proof = "runtime/proofs/R-01-accept-all-must-pass.py"
check = "PYTHONPATH=runtime python3 runtime/proofs/R-01-accept-all-must-pass.py"
hash = "sha256:<证明件内容哈希>"
covers = ["runtime/sihruntime/engine.py:3196-3236",
           "runtime/sihruntime/engine.py:3417-3430"]
covered_at_commit = "<commit>"     # 照 pstack SKILL.md 的"coverage record + sync commit"
```

**与公理证书的差异（三处，都要明写）**：

| 维度 | 公理证书（现制） | 代码属性证书（新形） |
|---|---|---|
| 册子位置 | `core/law/axioms/*.toml` 的 `provenance.certificate` | `runtime/proofs/MANIFEST.toml` 的 `[[property]]` |
| 文件名校验 | proof 名＝公理名换后缀（`py/certificates.py:65`） | 免此查（代码属性名不等于文件名）；改查 **`covers` 指向的行仍存在**（漂移检测） |
| 档位 | 证明（Lean）／证据（性质测试） | 同（`prover` 字段声明；`property-test` ＝ **证据档，不是证明**） |

**验货门扩展点**（`py/certificates.py`）：现有四查是"文件在／hash 对／文件名对／check 退出码 0"（`py/certificates.py:62-70`）。代码属性证书的第五查建议加：**`covers` 里列的文件行号仍在**（用 `git blame`/行数比对，防止证明件描述的代码已经变了却还在绿）。这条正是 pstack `SKILL.md` 的 "Kept in step with the code" 与 `maintain-formal-verification-skill` 的职责。

### 4.3 CI 怎么跑（本仓没有 workflow 的现实）

本仓 `.github/workflows/` **不存在**（实测 `ls` 为空）；"CI 面"实为：

1. **`py/gates.py`** —— 24 道门的全量面，证书门（`certificates`）是其中一道（`AGENTS.md` 命令面第 3 位）；
2. **`py/hooks/pre-commit`** —— 快速面（核签红线＋Lean 骨架＋潮汐事务），**故意不含重验证**；
3. 外部 CI 调度 `py/gates.py`。

**所以一期验证件的 CI 落点建议是**：

- 证明件本身 → `runtime/proofs/`（或 `rust/sihankor-core/proofs/`），**不进 `py/hooks/pre-commit`**（提交前跑 Lean 太慢，且本仓纪律是"快速面"与"全量面"分开）；
- 证书指针 → `runtime/proofs/MANIFEST.toml`；
- 执行面 → 扩展 `py/certificates.py`，让它同时认公理册与代码属性册（新形），并把"证据档"与"证明档"分列；
- 门位 → 仍在 `py/gates.py` 的证书门里（全量面跑），**不进快速面**。

**Lean 只进 CI 的边界重申**：扩展 `py/certificates.py` 时，**不得**让运行时（加载器、潮汐、审计、性质测试）调用 lean/lake。证书门本身就是 CI 面，不违反边界；但**不得**把 `check` 命令塞进任何运行时代码路径。

### 4.4 mutations 形态怎么接（三选一，蓝队推荐 C）

**A. 抄 pstack 的纯文本形态**（`tla/PiScheduler.mutations` / `lean/Model/WatchPoll.mutations`）：

```
# Mutations for mutate.py. Each one swaps a piece of <件> for a plausible bug.
# The text after `- ` must occur exactly once in the model; `+ ` lines replace it.

mutation <一句话说清这个变异代表哪个 plausible bug>
detects <哪条性质必须因此红>
only <主机/档位条件，可省>
- <原文行>
+ <变异行>
```

- 优点：**pstack 原生形态**，一眼可抄；`- ` 行"恰好出现一次"的自查规则自带约束力。
- 缺点：pstack 的 `mutate.py` **不在本仓调研原件里**（`research/pstack-claude/` 下只有 `.tla/.mutations/.matrix` 与 `.lean/.mutations/.statements`，没有 `mutate.py` 也没找到 `tlc-matrix.sh`）——**执行器要自己写**。

**B. 抄 pstack 的 matrix 形态**（`tla/PiScheduler.matrix`）—— 一张表声明"哪些性质在哪些主机/边界下查、哪些 run **预期失败**"。pstack 明写"**Two runs of each TLA+ model still fail by design**"（`CHANGES.md:435`）——**预期失败的 run 是记录，不是 bug**。这条纪律本仓可以直接接。

**C. 蓝队推荐：把 mutations 做成"性质测试件自带的负例"，不另立目录。**

理由：

1. 本仓已有"闸可杀"的同款纪律（`AGENTS.md` 红线第 4 条"每检查有反例（闸可杀，不自证）"）——**负例不必另立文件形制，塞进性质测试件即可**；
2. 免掉"写一个通用 mutate.py"的前置工程（pstack 侧的 `mutate.py` 本仓没有原件，要自己写是 1-2 天）；
3. 负例紧贴性质，读的人一眼能验"这个性质真的会红"。

具体形态（示意，非施工）：

```python
# runtime/proofs/R-01-accept-all-must-pass.py
# ... 性质：任意判卷行组合下，收口出口与行集合一致 ...

def test_mutant_any_instead_of_all_red():
    """闸可杀：把引擎里的 any 改成 all，性质必须红。"""
    ...
```

**三选一的取舍一句话**：若一期要做 **TLA+**（二期），必须走 A ＋ B（pstack 原生两件套）；若一期走**性质测试 ＋ Lean**（蓝队推荐），走 C 即可，**省掉一整套通用变异执行器**。

### 4.5 蓝队的分期建议（与 `VERDICT.md` 对齐）

- **一期（首证）**：`R-01` —— 最险（假绿）＋ 建模最轻（判卷行集合 × 重试档，状态空间极小）＋ pstack 有同型先例可抄（`tla/PiScheduler.tla` 的状态机＋单行不变量形态）。**建议先做性质测试（证据档，4-6 小时），因为它对着真 Python 跑、且能立刻把现有测试"钉死错误行为"的问题暴露出来**；Lean 证明（证明档）作为二期升级。
- **一期（第二靶，可选）**：`R-02` —— 最险（丢账）＋ pstack 有**真同型先例**（`tla/OrchStoreLock.tla`，且它抓到过真 bug）＋ 模型极小（两动作）。
- **二期**：`R-05`、`R-08`、`R-03`、`R-04`、`R-09`（性质测试为主）；`R-06`（并发性质测试）；`R-10`（Kani，从零起工具链）；`R-01`/`R-02` 的 TLA+ 版。
- **不立验证项**：`R-07` —— 它是**法源缺口**（包线 schema 该不该声明命令纯度），不是验证缺口；解法是立法（裁定）＋ 一条性质测试，不是模型。

## 五、pstack 那四步闭环，怎么搬（`create-formal-verification-skill/SKILL.md`）

pstack 的技能本体把"生成一个形式化验证件"拆成可搬的四步。逐条对照我们的做法：

| pstack 步骤（原文要点） | 我们的对应 | 本批状态 |
|---|---|---|
| ① "Choose the target from the code ... A good target is a promise the code makes, where a break harms users and tests rarely reach the case that breaks it." | 红队十击的选靶标准（`RED-guards.md` §二） | ✔ 本批完成 |
| ② "Let the question choose the tool ... Prefer a tool that the repo's developers can install and run." | 蓝队选型（性质测试／Lean 优先，TLA+ 因无基建降级，Kani 从零起） | ✔ 本批完成 |
| ③ "What makes it good" 六条（True to the code / Able to fail / Findings stay findings / Honest about scope / Readable without the tool / Cheap to rerun / Kept in step with the code） | 写入 `SPEC.md` 的验收标准（每条都要能勾上） | ⏳ 施工批 |
| ④ "Prove it before you hand off — ... on a scratch change that breaks the property in the real code. It must catch the break. ... A formal verification skill that was never run is a draft." | 每个新证书必须配 mutants（§4.4-C），且**要先红过一次**才算数 | ⏳ 施工批 |
| 交付："Tell the user what you verified, which tool you used and why, the bounds, what the check found in plain words, how to run it, and what it does not cover." | 报告格式七段（`VERDICT.md` ＋ 本轮终报） | ✔ 形态已定 |

**两条要直抄的原文**：

- "**Cheap to rerun.** One command, a reproducible tool version, and a run short enough that the next agent will use it on every relevant change." → 我们的性质测试必须**一条命令、秒级**（pstack 的 `SKILL.md` 要求"下一个代理会每次相关改动都跑"）。这直接否掉了"一期就上 TLA+（要 Java、TLC、数分钟）"的方案。
- "**Honest about scope.** Say what is verified, under which bounds and assumptions, and what is left out. A pass covers the model or the bound, not the whole system." → 我们的每张证书必须在 manifest 里写清 `covers`（覆盖哪些行）与**不覆盖什么**。pstack `WatchPoll.lean` 的编号假设表（尤其 `(!)` 标注"代码不保证的"）是现成范式。

## 六、蓝队的成本总表（一期）

| 交付件 | 工具 | 工作量 | 依赖 | 风险 |
|---|---|---|---|---|
| `runtime/proofs/R-01-accept-all-must-pass.py`（性质测试＋mutants） | Python 标准库 | **4-6 小时** | 需先裁定 Q1（现有断言哪个对） | 低——不碰引擎代码，只读真引擎 |
| `runtime/proofs/MANIFEST.toml`（证书册新形） | TOML | 1 小时 | 要 `py/certificates.py` 扩展设计 | 低 |
| `py/certificates.py` 扩展（认新册＋第五查 `covers`） | Python | 2-4 小时 | 要动门禁文件 → **须走签核**（GRA-14） | 中（门禁改动要签） |
| `core/law/rulings/` 新裁定（代码属性证书立制） | — | 半天（人写） | 人签 | 中（要用户签） |
| **合计（一期）** | | **约 2 天** | | |
| R-02 并发性质测试 | Python ＋ 多进程 | 4-8 小时 | | 中（要起子进程夹具） |
| R-01/R-02 的 TLA+ 版 | TLC（Java） | 2-3 天 ＋ TLC 安装（305 MB） | 外部 CI 要装 Java/TLC | 高（一期不建议） |
| R-10 的 Kani 版 | `cargo kani` | 2-4 天 ＋ 工具链 | Rust 侧 | 高（工具链从零） |

**蓝队的一句话结论**：**我们不缺验证工具，我们缺的是"证明件挂哪、证书挂哪、谁在 CI 跑"这三个口径的立法。** 一期最省的路是：**性质测试（证据档）＋ Lean（证明档）双轨复用现成门位，TLA+/Kani 留二期**，而**第一笔投入应该花在裁定"现有测试钉死的那些数字哪个对"上**（Q1）——因为 R-05、R-08、R-10 三击的修复动作，取决于那个裁定。
