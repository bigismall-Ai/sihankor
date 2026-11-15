# 圆桌裁决表 · 内核形式化验证靶点（exp-fv-core，方案批）

> 本件是**圆桌裁决**，等用户终裁后才立施工批。本批**不改一行引擎代码、不跑任何证明器**。
> 基线 `c95910e`，分支 `fv/roundtable`。上游两件：`RED-guards.md`（十击）、`BLUE-guards.md`（先例与成本）。
> 终稿施工图草案在 `SPEC.md`（一期首证靶的施工图，等终裁）。

## 一、三态定义（闭集，照 `core/law/rulings/roundtable-law.md` 的收口口径）

| 态 | 含义 | 进入条件 | 本批处置 |
|---|---|---|---|
| **立首证** | 进一期，作为首证靶（1-2 个） | 最险 × 建模最轻 × pstack 有同型先例可抄，三条同时成立 | 出施工图草案（`SPEC.md`），等终裁 |
| **候分期** | 立项，排在后续期 | 有一两条成立，但另两条不成立（太重／无同型／现实暴露面待测） | 进 backlog，不出施工图 |
| **不立项** | 本轮不做 | 根因不在代码，在法源／立法面；或建模成本远超收益 | 转别的件（立法／工具） |

## 二、逐击裁决（十击）

| 击 | 一句话 | 三态 | 理由（一句） |
|---|---|---|---|
| **R-01** | 工单验收包线「一条过一条挂」→ 本单照样收工为绿 | **立首证（一期·主）** | 最险（fail-closed 红线正面破）＋ 状态空间极小（判卷行集合 × 重试档）＋ pstack `tla/PiScheduler.tla` 同型可抄（状态机＋单行不变量＋mutants） |
| **R-02** | 只追加账本哈希链并发写时算错 `prev`/`t` → 整本会话不可读 | **立首证（一期·次）** | 最险（丢账）＋ 模型只有两个动作（算／写）＋ pstack `tla/OrchStoreLock.tla` 有**真同型先例**（它抓到过真 bug，见 `CHANGES.md:435`） |
| **R-03** | 打回计数注释/通知说「连续 fail N 次」，代码算「累计含 fail 的批次数」 | **候分期（二期）** | 属真口径漂移，但今天靠"pass 即收工"的巧合不显形；先立 Q1 裁定（§五）再动，否则改哪边都是拍脑袋 |
| **R-04** | 终局 reason「×N（命令逐条）」的 N 与列出的命令条数对不上 | **候分期（二期）** | 纯文案×账本对表，性质测试两小时能验；但它是 R-01 的下游（reason 在默认路径上根本落不下来），**先修 R-01，R-04 的面会自己变** |
| **R-05** | 账上 `task.completed.tokens`（估+实）与预算判死（只吃实付）不是同一个数 | **候分期（二期）** | 属"实付制"裁定的尾巴（`law/budget-actuals`，2026-11-15）——**这是立法口径要补，不是代码能单方定的**；且现有测试 `test_ctx_batch32_usage.py:310` 把 140 钉成"正确值"，动它要先有裁定 |
| **R-06** | 铭牌锁表读-改-写丢更新＋同名 tmp 互踩＋解析失败静默清空整表 | **候分期（二期）** | 机理与 R-02 同族（读-改-写分离），**先把 R-02 的建模手法建起来再套用**；且锁表被清空属"静默丢账"，应与 R-02 一起进同一批 |
| **R-07** | 包线内验收命令每轮「逐条原样重跑」→ 副作用执行 N 次 | **不立项（转立法）** | 根因是**封口 schema 没声明命令纯度**——不是代码写错，是包线契约缺一条；解法是裁定（命令纯度字段）＋ 一条小性质测试，不是形式化模型 |
| **R-08** | 账本链验口径三本不一：`t` 字段两本不查、一本查 | **候分期（二期）** | 补一条 `t` 篡改负例 ＋ 三本对齐是"小时级"的事；但要先裁定"链验的规范语义含不含 `t`"（Q2），否则三本往哪边对齐是猜的 |
| **R-09** | 验收命令表里的非 dict 行被静默跳过 → 包线内命令少跑且账上无痕 | **候分期（二期）** | 与 R-01 同族（验收闸放宽），但触发面窄（包线文件写错形状）＋ 现实暴露面未测；**建议与 R-01 同一个性质件里顺手带上**（成本≈0） |
| **R-10** | Rust 浮点复刻域外硬报错 → 真机对面拒绝合法 Python 账本 | **候分期（三期）** | 要 Kani 工具链（从零起，2-4 天）＋ 要先定"域外是报错还是降级"的立法口径（Q3）；且本仓暂无域外浮点的实际暴露面 |

## 三、分期方案

### 一期（首证靶 1-2 个）

**选题标准**（照任务书）：最险 × 建模最轻 × pstack 有同型先例可抄。

| 靶 | 最险？ | 建模最轻？ | pstack 同型？ | 裁定 |
|---|---|---|---|---|
| R-01 | ★★★★★ 假绿 | ★★★★★ 判卷行集合 × 重试档 | ★★★★☆ `tla/PiScheduler.tla` 状态机＋不变量＋mutations | **主靶** |
| R-02 | ★★★★★ 丢账 | ★★★★☆ 两动作（算／写） | ★★★★★ `tla/OrchStoreLock.tla`（抓到过真 bug） | **次靶** |
| R-05 | ★★★★☆ 数字说谎 | ★★★★☆ 纯函数对表 | ★★★☆☆ `lean/Model/WatchPoll.lean` 的规格范式 | 候二期（**但要先有 Q1 裁定**） |

**一期交付形态（建议）**：

1. **R-01 性质测试件（证据档）**——对着**真 Python 引擎**跑，穷举判卷行组合 × `accept_retry_max` × sealed 开关，性质＝"本轮判卷含 fail ⇒ 收口出口不是 `task.completed`"。
2. **R-02 并发性质测试件（证据档）**——两个进程各写 N 条到同一账本，性质＝"链仍良构（`t` 严格递增、`prev` 严格递增）"。
3. 两件都带 **mutants（闸可杀）**：R-01 的变异体＝`any`→`all`；R-02 的变异体＝"锁只护写不护算"（即现状）。**每个件必须先红过一次才算数**（pstack `SKILL.md`："A formal verification skill that was never run is a draft."）。
4. **证书册新形**（`runtime/proofs/MANIFEST.toml`）＋ `py/certificates.py` 扩展（认新册、第五查 `covers`）。

**一期明确不做**：TLA+ 模型（要装 TLC/Java，违反"一条命令、秒级、下一个代理每次都跑"）、Lean 证明（R-01/R-02 的模型是 Python 语义，Lean 证的是模型不是这份代码，先用性质测试验真实现更实）、Kani。

**R-09 搭车**：R-01 的性质件里顺手加一条"封口包线声明的验收命令条数 ＝ 实际执行条数 ＝ 账上 `batch.judged` 行数"，成本≈0。

### 二期

R-05、R-08、R-03、R-04、R-06、R-09（独立部分）——以性质测试为主，Lean 证明为升级档。
R-01／R-02 的 **TLA+ 版**若要"次序类→模型检查"的完整形态，在此期启动（同时要建 `tla/` 目录约定＋matrix＋mutations 三件套＋CI 装 Java）。

### 三期

R-10（Kani 全域性质）——前提是 Q3 有裁定。

### 转立法（不占验证批次）

R-07 → 工单包线 schema 增"命令纯度/幂等"字段的裁定。

## 四、与旧裁定「Lean 只进 CI，不进运行时」的关系申明

**申明：新建的面全部同属 CI 面，不新增任何运行时义务，也不改旧裁定的边界。**

逐条对照 `core/law/rulings/axiom-upgrade.md` 第三节与 `core/law/axioms/CERTIFICATE-SCHEMA.md`「执法边界」原文：

| 旧裁定条款 | 本批的落点 | 是否新增运行时义务 |
|---|---|---|
| "证明器只在 CI 里被调用：跑 check 命令、核 hash" | 一期以**性质测试**为 check（不是证明器，更轻）；Lean 升级档仍是 CI 跑 | ✘ 无 |
| "运行时（加载器、潮汐、审计、性质测试）一律不得调用证明器，只读 provenance 里的证书指针与 hash" | 代码属性证书册 `runtime/proofs/MANIFEST.toml` **只被 CI 面的 `py/certificates.py` 读**；引擎、潮汐、审计、性质测试**零引用** | ✘ 无 |
| "任何运行时代码出现对 lean/lake 的调用即红" | 一期不引入任何 lean 调用；二期 Lean 件只挂 CI 面 | ✘ 无 |
| "不开新分区：证明文件与公理同居 `_axioms/`" | **本批提出新分区 `runtime/proofs/`，是这条规矩的第一次适用**——理由：代码属性**不是公理**，公理册装不下（`py/certificates.py:35,51-60` 硬编码 `AXIOMS` 目录且校验"文件名＝公理名换后缀"）。**这条要请用户明确豁免或另裁**（Q4） | ✘ 无（分区是仓结构，不是运行时义务） |
| "证书不得静默摘除：摘除须裁定（不留豁免清单）" | 一期两件证书一旦挂册，摘除同样须裁定 | ✘ 无 |
| "在册证书零；首证 `AX-APPEND.lean` 已就位" | 本批**不新增公理证书**；代码属性证书是新册，与公理册并列 | ✘ 无 |

**另申明两条继承**：

1. **零指纹漂移**：一期交付件**不改任何法源正文**（公理件、模型书、`generated/` 一字不动）。代码属性证书的指纹落在**新目录**里，不进 `generated/model/identities.tsv`。
2. **本仓红线"每法有消费者、每检查有反例（闸可杀，不自证）"**：一期两件性质测试**都带 mutants**，且**要先红过一次**才允许挂证书——这是 pstack `SKILL.md`「Able to fail」＋本仓红线的合流。

## 五、产出形态草案（模型件／mutations／证书挂接）

### 5.1 三类件

| 类 | 形态 | 住哪 | 谁跑 | 档位 |
|---|---|---|---|---|
| **模型件**（性质测试） | 一件一个 Python 脚本：`main` 自退出 0/1、末行单行 JSON 汇总（照 `py/prop_tests.py` 形态） | `runtime/proofs/<PROP-ID>.py` | CI 面的 `py/certificates.py` 原样执行 `check` 命令 | **证据档**（证据不是证明，`axiom-upgrade.md` 第二节明写） |
| **mutations** | **不另立目录**（蓝队 §4.4-C）：负例函数写在性质件**内部**，每个负例声明"哪条性质必须因此红" | 同模型件 | 同上 | —— |
| **证书指针** | `runtime/proofs/MANIFEST.toml`：`[[property]]` 四格 ＋ `covers` ＋ `covered_at_commit` | `runtime/proofs/` | `py/certificates.py` | —— |
| **模型件（Lean，二期起）** | `runtime/proofs/<PROP-ID>.lean`（公理侧同款骨架：来源逐条 `file:line` ＋ 编号假设，`(!)` 标"代码不保证的"） | `runtime/proofs/` | CI 跑 `lean <file>`（`v4.35.0`） | 证明档 |
| **模型指纹（可选，二期）** | 抄 `lean/Model/WatchPoll.statements` 的形态：记每个声明的 `name/kind/type/typeHash/valueHash` | `runtime/proofs/<PROP-ID>.statements.json` | CI | —— |

### 5.2 证书四格（照 `CERTIFICATE-SCHEMA.md`，只换册子位置）

```toml
# runtime/proofs/MANIFEST.toml
[[property]]
property_id  = "R-01-accept-all-must-pass"
prover       = "property-test"     # property-test ＝ 证据档；lean4 ＝ 证明档
proof        = "runtime/proofs/R-01-accept-all-must-pass.py"
check        = "PYTHONPATH=runtime python3 runtime/proofs/R-01-accept-all-must-pass.py"
hash         = "sha256:<证明件内容哈希>"
covers       = ["runtime/sihruntime/engine.py:3196-3236",
                "runtime/sihruntime/engine.py:3417-3430"]
covered_at_commit = "<commit>"
```

### 5.3 与公理证书的差异（三处，必须写进新裁定）

1. **册子**：公理证书在 `core/law/axioms/*.toml` 的 `provenance.certificate`；代码属性证书在 `runtime/proofs/MANIFEST.toml` 的 `[[property]]`。
2. **第二查（文件名对）改**：公理侧查"proof 名＝公理名换后缀"（`py/certificates.py:65`）；代码属性侧免此查，改查**`covers` 指向的文件行仍存在**（漂移检测，对应 pstack `SKILL.md` 的 "Kept in step with the code"）。
3. **档位声明**：`prover = "property-test"` 必须在裁定里明写"**证据档，不是证明**"——照 `axiom-upgrade.md` 第二节"性质测试算证据档——证据不是证明，挂证据档证书的公理在裁定里写明档位，不得冒充形式证明"。

### 5.4 执行面

- `py/certificates.py` 扩展：同时认公理册与代码属性册；四查 → 五查（加 `covers` 漂移查）。
- 门位：仍在 `py/gates.py` 的证书门（全量面）；**不进 `py/hooks/pre-commit`**（快速面不许跑重验证）。
- **边界自查**：扩展 `py/certificates.py` 时，**不得**让运行时任何位置引用 lean/lake 或读 `MANIFEST.toml` 的证明件内容——只读指针与 hash。

## 六、未决问题（须用户终裁，本批不代裁）

| # | 问题 | 影响 | 蓝队倾向 |
|---|---|---|---|
| **Q1** | **账上 `task.completed.tokens` 与预算判死口径，哪个是对的那个？** 现有测试 `runtime/tests/test_ctx_batch32_usage.py:310` 把 140（估算 100 ＋ 实付 40）钉成"正确值"；预算裁定（2026-11-15）已把**判死面**钉成实付。**账面跟不跟？** | 决定 R-05 立不立项、先红还是先改；也决定 R-01 的性质件能不能断言"两口径一致" | 跟：账上落实付，估算另立字段（与 `law/budget-actuals` 同口径） |
| **Q2** | **账本链验的规范语义含不含 `t`？** 三本里两本不查、一本查（`runtime/sihruntime/ledger.py:39` vs `py/tide_poc.py:419-426`、`py/ironbird/gateway.py:246-255`、`rust/sihankor-core/src/ledger.rs:103-112`） | 决定 R-08 三本往哪边对齐 | 含：`t` 是物理序号，不查它就证不了"没丢条/没插条" |
| **Q3** | **Rust 复刻域外（\|x\|≥1e16 或 <1e-4）是"报错"还是"照 Python 指数记法渲染"？** 现状是硬报错（`rust/sihankor-core/src/canon.rs:117-121`），域外测试把 Err 钉成正确（`canon.rs:210-211`） | 决定 R-10 是 Kani 证"报错"还是证"降级" | 降级：域外照 Python 渲染或显式标记，别让整份账本读不进来 |
| **Q4** | **代码属性证明件住 `runtime/proofs/`（执行根新分区）还是 `core/law/proofs/`（法源根）？** `CERTIFICATE-SCHEMA.md` 写"不开新分区"，但代码属性不是公理，并进 `core/law/axioms/` 违结构 | 决定一期所有文件的落点与 `py/certificates.py` 的改法 | 执行根 `runtime/proofs/`（附件离本体最近才不漂；且 AX-PAIRING 挂起的"组件层运行时"正是这个落点） |
| **Q5** | **`py/certificates.py` 改动要不要走签核（GRA-14）？** 门禁文件在改动面里 | 决定一期的工序长度 | 要走：门禁改动属签核面 |

## 七、裁决表的一句话总结

**十击里，立首证 2 个（R-01 假绿、R-02 丢账），候分期 7 个，转立法 1 个（R-07）。**

**理由压成一句**：R-01 与 R-02 同时满足"坏了最疼""测试够不着""pstack 有同型先例可抄"三条——R-01 是 fail-closed 红线的正面破（包线内命令挂了却收工为绿），R-02 是丢账的正面破（并发写让整本账本读不出来）；其余八击要么根因在法源（R-07）、要么要先有人裁口径才能动（R-03/R-05/R-08/R-10）、要么是 R-01 的下游或同族（面会自己变）。
