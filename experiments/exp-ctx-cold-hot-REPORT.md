# 冷热面一期批（law/ctx-cold-hot）交付报告

- 分支／工作区：`law/ctx-cold-hot` @ `/Users/moc/workspaces/SiAgent/sihankor-wt-coldhot`（基线 `074ee0f`；主检出 `sihankor` 未碰）
- 三个提交：
  - `195365a` feat: 冷热面一期——凡逐出必标类＋冷面回读检查点＋reason 七值闭集前置件（圆桌终稿 VERDICT-r2）
  - `1b2068d` chore: 冷热面一批补笔——AGENTS 重渲（仓根地图入 experiments/；HANDBOOK 重渲零 diff）
  - `7fd1a23` fix: 冷热面一批补刀——CTX-24 元数对齐本仓 turn 二元惯例＋指纹变更申报＋派生生成物重渲（语义不变）
- 宿主闸挡下的唯一可跑法：`uv run --no-project --python-preference only-system python3`；跑测试带 `SIH_MODELS_ROOT=/Users/moc/workspaces/SiAgent/sihankor`

---

## ① 先红后绿摘录（逐字为实跑输出）

前阶段（施工图落地期，克隆内对照实验）：

| # | 造的红 | 实跑输出 | 处置 |
|---|---|---|---|
| 1 | 基线 `074ee0f` 克隆内跑新考题 | `ImportError: cannot import name 'coldface'` | 补 `runtime/sihruntime/coldface.py` 后绿 |
| 2 | 克隆内只放新 `context.toml`，不放材料锚/见证 | 覆盖门红：`新增公式缺材料或见证：CTX-23、CTX-23-full、CTX-24` | 补 `claims.toml` 三条材料锚＋两个见证夹具 → 173/173 绿 |
| 3 | 克隆内删掉 `squeeze_why` | `FAIL: test_over_share_cold_summary_is_dropped_with_its_own_why` | 逐类 `squeeze_why` 补回法源件后绿 |
| 4 | 克隆内闭集混入「摸鱼」 | `FAIL: test_closed_set_is_seven_values_from_law_file` | 闭集退回数据件七值后绿 |
| 5 | 克隆＝当前实现 | `Ran 29 tests ... OK` | —— |

本阶段（补刀期，门禁自证）：

| # | 造的红 | 实跑输出 | 处置 |
|---|---|---|---|
| 6 | 改了 CTX-24 表达式但没走申报 | 潮汐门：`[FAIL] 指纹漂移均有申报（旧→新逐字对上） ← 源=git HEAD 未申报=['CTX-24']`、`[FAIL] 身份表对回账本（每条对回登记／申报） ← CTX-24 身份对不上账本事件链（表 si:d348b3b，账 si:26e7368）` | 补 `core/law/rebases/coldhot-ctx24-turn-arity.toml`（old=`si:d348b3b307bbae7a`→new=`si:26e7368efa367593`）→ 两项转 PASS |
| 7 | 生成物未随法源更新 | 潮汐门：`[FAIL] 正脸与已提交版一致（不自我比对） ← 正脸未随模型更新（需重渲并提交 generated/）` | 重渲 `identities.tsv`／`model-index.md`／`symbols.tsv`／`context.lean`／`kernel-vectors.json`／`rust-identities.tsv`／`selftest/*`／`view/index.html` 并提交 → 潮汐门 58/58 绿 |
| 8 | Rust 侧向量过期 | 内核对表门：`[RED] cargo test（向量逐条断言含 tests/kernel_parity.rs） 红`、`[RED] kernel-vectors.json 不新鲜或缺件` | 重产 `generated/model/kernel-vectors.json` → `cargo test` 7+2 全绿，内核对表门绿 |
| 9 | 视图未重渲 | 视图门：`视图与重渲不一致（需重渲）`（selftest 8/8 本绿，红的是一致性那 1 项） | `py/view.py` 重渲 → `视图与重渲一致`，9/9 绿 |

预存红（与本批无关，本批未碰相关件）：

- `runtime/tests/test_seat_parity.py::test_live_access_matches_providers` → `AssertionError: Lists differ: ["'minimax' 钥匙环境变量名两本账不同名"] != []`
- 聊天口门 → `[model-assets] 拒载点名：tower_onnx：缺件（缺件：不在盘）`（`core/law/model-assets.toml` 本批零改动，属盘上模型件缺失）

---

## ② 改动清单（`074ee0f..HEAD` 共 33 件，3064 insertions / 1098 deletions）

### 法源侧（判据住数据件）

| 文件 | 改动 |
|---|---|
| `core/law/context-kinds.toml` | `schema`→`context-kinds@6`、`revision=coldhot-r2`；新增第 17 种 `cold-summary`（derived/trusted/.02/count_cap 12/单元 800/预览 200/`squeeze_why="cold-summary-over-share"`）；新增 `[reason_codes]`（七值闭集＋`default="judge"`＋`rule_map` 18 条）、`[dropped_why]`（六值）、`[cold_face]`（`checkpoint_period=3`／`entry_cap=12`／`source_whys`／`basis=untested`）；份额约束句；`memory .02→.01`、`intent-history .05→.04` |
| `core/mathematical-model/context.toml` | 新增 CTX-23（`dropped(s, t) → labeled(s) ∧ why(s) ∈ W`）、CTX-23-full（pure_law，附法源注记「pure_law·候 A 批挂钟登记」）、CTX-24（`size(cold_face(a, t)) > 0 ∧ divisible(turn(a, t), N) → checkpoint(a, t)`，gloss 含履行三句） |
| `core/mathematical-model/_material/claims.toml` | 新增 M-180／M-181／M-182（用词全部在册） |
| `core/law/signature.toml` | 追加 7 符号（checkpoint/cold_face/divisible/falsified/labeled/size/why），全部 `status=proposed`、`role=primitive` |
| `core/law/header-claims.toml` | 新增 H-7（anchor＝各发射点写**代码字面量**，闭集住 `[reason_codes]`） |
| `core/law/assets.toml` | A5 声明值更新为新 sha256 `be55c9a6…`（声明已更新，签核包与签名待人重产重签） |
| `core/law/rebases/coldhot-ctx24-turn-arity.toml` | 新增（CTX-24 指纹变更申报，old→new 逐字对上） |

### 执法/运行侧（代码只求值，零闭集字面量）

| 文件 | 改动 |
|---|---|
| `py/context_assembler.py` | 认 `squeeze_why`；`_load_reason_codes/_load_dropped_why/_load_cold_face`（装载即验，缺段/越界即拒载）；被挤时用该类 `squeeze_why`；`_check_dropped_whys`（缺 why／越闭集即拒装）；`_write_registry` 改写为写三段 |
| `py/claim_checks.py` | 新增第 7 检 `reason_code_literals_in_closed_set`（grep 全部发射点，验字面量 ∈ 闭集＋拒点 rule ∈ rule_map＋越界负例自证） |
| `runtime/sihruntime/coldface.py`（新） | 冷面账折叠纯函数（三源；条目三件 tried/death/ledger；unknown 不进；entry_cap 留最近 N；config_version 影响字节） |
| `runtime/sihruntime/reading.py`（新） | 两分复读判定（forced/optional；`inline_ids`／`classify_rereads`／`tally`） |
| `runtime/sihruntime/context.py` | `COLD_KIND`／`COLD_SQUEEZE_WHY`；`cold_face_fold`／`reason_code_for`／`cold_checkpoint_plan`（节律 N 从成功注入起算、被挤重注、同哈希 skip 如实记）；`build_sections` 增 `cold` 参数；`assemble_for_turn` 增 `cold` 参数并回传 `cold_face` 状态 |
| `runtime/sihruntime/engine.py` | ctx 路径算 `cold_plan` 并传入装配；`context.assembled` 载荷增 `cold_face` 键；12 处 `task.failed` 补 `reason_code`；引擎自抛 Reject 补码 |
| `runtime/sihruntime/gateway.py` | `Reject` 增可选 `reason_code`；22 处拒点补码；AGT-05 按**异常型别**现判 network/timeout/env；`gate.evaluated` fail→real、unknown→judge、pass 不带码 |
| `runtime/agents/render_policy.toml` | 新增 `cold-summary`→system/order 50 槽位（**触到人签资产 A5**） |

### 考题/实验/生成物

- 新增 `runtime/tests/test_ctx_cold_hot.py`（十题 29 例）、`py/witness/CTX-23.toml`、`py/witness/CTX-24.toml`、`experiments/exp-coldhot-gold-protocol.md`（三锁＋口径指纹＋X 未填如实记录）
- 重渲：`generated/model/identities.tsv`、`model-index.md`、`symbols.tsv`、`kernel-vectors.json`、`rust-identities.tsv`、`generated/lean/context.lean`、`generated/selftest/*`、`generated/view/index.html`、`docs/HANDBOOK.md`、`AGENTS.md`
- 三处金面因本批合法改事实面而**重抓并留注释**（非掩盖漂移）：`test_accept_retry_loop`（GOLDEN_FAILED 增 `reason_code=real`）、`test_budget_zero`（BASELINE_DIGEST→`772005daef4196813d1155a9b53b35ca90ba1e6c9c7a9f8bec269891c4150cc5`）、`test_ctx_batch29_toolspecs`（GOLDEN_RENDERER_VERSION→`7bab2151ed2f00cd`）

### 三值份额复核（本轮实算，非抄写）

```
逐 kind 份额（注册表默认面，17 kind）合计 = 1.0
memory           0.01   loading=search  trust=trusted
intent-history  0.04   loading=search  trust=trusted
cold-summary    0.02   loading=derived trust=trusted
三值合计 = 0.07
覆盖表（ctx-profiles.long_horizon_bugfix.shares）6 键：tool-result .45 / repo-map .02 / snippet .02 / skill .02 / tool-def .05 / progress-doc .04 = 0.60
覆盖后合计 = 1.0（覆盖表零重算成立）
```

装配门实跑：`108/108 项通过｜装配器自检`，`{"kinds": 17, "registry": "ck:efa91662fa04cdd9"}`。

---

## ③ 十考题实跑

题面（`runtime/tests/test_ctx_cold_hot.py` 头注释，十题）：

1. reason_code：七值闭集正例＋越闭集拒（数据件负例）＋发射点字面量检查（真红/绿两态）
2. dropped 必标类：每条逐出都带闭集内 why；负例＝无 why／越闭集即红
3. 冷面折叠三源（gate fail／task.failed real／duplicate-identical）各造夹具→条目三件规格齐
4. unknown 不进冷面
5. 重放确定性：同账两次逐字节同＋换配置版本逐字节可异但「无 reason_code 不进 real 类」不变
6. 检查点节律：冷面非空时第 N 轮恰一次检查点；同哈希 skip 如实记
7. 被挤重注：冷面摘要超份额→dropped why=cold-summary-over-share＋次轮重注入
8. 份额落位：装载后 17 kind 每键∈(0,1] 且合计=1.00；负例＝某键为 0→整册拒载
9. 两分复读判定：E5 同款病灶账面（22 次复读）逐格对
10. cold-summary kind 经装配器装载（正例＋超份额负例）

本轮实跑（本轮提交后的工作区）：

```
$ cd runtime && env PYTHONPATH=.. SIH_MODELS_ROOT=/Users/moc/workspaces/SiAgent/sihankor \
    uv run --no-project --python-preference only-system python3 \
    -m unittest discover -s tests -p "test_ctx_cold_hot.py" -v
Ran 29 tests in 0.051s
OK
```

全量 runtime 测试（本轮）：

```
$ cd runtime && env PYTHONPATH=.. SIH_MODELS_ROOT=... uv run --no-project \
    --python-preference only-system python3 -m unittest discover -s tests
Ran 1211 tests in 205.964s
FAILED (failures=1, skipped=6)
```

唯一失败＝预存红 `test_seat_parity.SeatParityTest.test_live_access_matches_providers`（`"'minimax' 钥匙环境变量名两本账不同名"`），本批未碰 seat/keys 相关件。

---

## ④ 验收照抄（含补笔证明）

### 4.1 全量门禁（本轮，提交 `7fd1a23` 之后）

```
$ export PATH="$HOME/.elan/bin:$HOME/.cargo/bin:$PATH"
$ env PYTHONPATH=src uv run --no-project --python-preference only-system python3 py/gates.py
  [PASS] 自检
  [PASS] 裁定
  [PASS] 证书
  [PASS] 见证
  [PASS] 覆盖
  [PASS] 合拢
  [PASS] 词册
  [PASS] 符号
  [FAIL] 核签  ← {"tool": "signoff", "status": "reject", "detail": {"fixtures": {"pass": 96, "total": 98}, ...
  [PASS] 誊写
  [PASS] Lean
  [PASS] 通道
  [PASS] 视图
  [PASS] 铁鸟
  [PASS] 真机对表
  [PASS] 内核对表
  [FAIL] 提交门  ← {"tool": "hookgate", "status": "reject", "detail": ["钩子实跑红：1e1df41 失效，须重产重签）"], ...
  [PASS] 自报
  [PASS] 装配
  [PASS] 意图链
  [FAIL] 聊天口  ← [model-assets] 拒载点名：tower_onnx：缺件（缺件：不在盘）
  [PASS] 严酷
  [PASS] 防漂
  23 道门：20/23 绿
{"tool": "gates", "status": "reject", "detail": {"failed": ["核签", "提交门", "聊天口"]}, "forms_pending": []}
```

两红（核签、提交门）**同一根因**，逐字证据：

```
$ env PYTHONPATH=src uv run --no-project --python-preference only-system python3 py/signoff.py check
    [drift] A5 runtime/agents/render_policy.toml::<whole-file> = 'sha256:be55c9a6fabaeae43757e34075719918d7ce390d8da35514f7424d8d06340fac'（drift）
  [FAIL] 签核台账与包仓五红线（core/law/signoffs.ndjson 97 事件；包仓 89 包）   ← 资产漂移：A5 签后目标已变（字段值 签 'sha256:cdc746fa14b0a650c70bb381e0d0e99c67c729f842f6166cc19f86a250bd2495' → 现 'sha256:be55c9a6fabaeae43757e34075719918d7ce390d8da35514f7424d8d06340fac'；文件 sha 签 cdc746fa14b0… → 现 be55c9a6faba…；包 ph:42e7527651e1df41 失效，须重产重签）
  [FAIL] 资产声明 vs 现盘（5 条；已签 4／漂移 1／未签 0／缺失 0）   ← 同上
  96/98 项通过
```

提交门红即 pre-commit 钩子第一道（`py/signoff.py check`）被这条漂移拦下（钩子全文见 `py/hooks/pre-commit`）。

### 4.2 门内细项（本轮亲见）

| 门 | 输出 |
|---|---|
| 潮汐（自检） | 提交后 PASS（58/58；提交前 57/58，唯一红＝正脸未随模型更新，已由提交消） |
| 裁定 | `裁定 62 件，格式与引用全绿` |
| 装配 | `108/108 项通过｜装配器自检`，`kinds: 17`，`registry: ck:efa91662fa04cdd9` |
| 视图 | `视图与重渲一致`，`{"fresh": true, "selftest": {"pass": 9, "total": 9}}` |
| 内核对表 | `内核对表：173 条身份逐行一致=True｜cargo test 全绿=True｜新鲜度=True`；`cargo test` 明细：`kernel_parity` 7 passed、`parity` 2 passed |
| 自报（防漂/新鲜度） | `guide --check 绿：注册表对盘对表、usage 机械抄、AGENTS 新鲜度三查过；负例四型自证可杀` |

### 4.3 补笔证明（AGENTS/HANDBOOK 随批重渲，有 diff 即补笔提交）

```
$ git log --oneline -3
7fd1a23 fix: 冷热面一批补刀——CTX-24 元数对齐本仓 turn 二元惯例＋指纹变更申报＋派生生成物重渲（语义不变）
1b2068d chore: 冷热面一批补笔——AGENTS 重渲（仓根地图入 experiments/；HANDBOOK 重渲零 diff）
195365a feat: 冷热面一期——凡逐出必标类＋冷面回读检查点＋reason 七值闭集前置件（圆桌终稿 VERDICT-r2）
```

- `195365a` 落地后重渲 → `AGENTS.md` 有 diff（仓根地图入 `experiments/`）→ 补笔提交 `1b2068d`。
- `1b2068d` 后重渲 → `AGENTS.md` **零 diff**；`docs/HANDBOOK.md` 仅输入指纹行变化（`inputs_sha: bfdc4c61…` → `e682ec9f…`）→ 随 `7fd1a23` 一并提交。
- 本轮再重渲 → 工作区零 diff（`git status --short` 空输出），`py/guide.py --check` 绿。

---

## ⑤ 偏差如实

1. **圆桌终稿裁决表原文未读。** `experiments/exp-roundtable-enforce/VERDICT-r2.md` 位于仓外（`/Users/moc/workspaces/SiAgent/experiments`），宿主闸挡对工作区外文件的内容读取一律拒绝（read/cat/grep/python/cp 均报 `HOST_CAPABILITY_UNAVAILABLE`），仅目录列举可用。本批据**施工图内嵌的 R2 修正**执行（R2-3/B3、R2-4、R2-5 蓝选③、R2-6、R2-8 蓝案、R2-9/10、「与实际发射值零重合是死穴」）。裁决表原文与施工图若有出入，以我未读到的原文为准——这是本批最需要人复核的一处。
2. **核签门、提交门红（2/23）。** 根因单一：`runtime/agents/render_policy.toml` 新增 `cold-summary` 槽位＝整件 sha256 变（`cdc746fa…`→`be55c9a6…`），该件是人签资产 A5（整件签），已签包 `ph:42e7527651e1df41` 失效。`core/law/assets.toml` 的 A5 **声明值已随新文件更新**，但签核包与签名属人签动作，**本批不 sign**。人侧处置（两条命令即可转绿）：
   ```
   python3 py/signoff.py asset A5        # 产新包（机器动作），回显新 packet_hash
   python3 py/signoff.py sign <packet_hash> --by <人> --reason <理由>
   ```
   签毕核签门与提交门应同时转绿（提交门第一道即 signoff check）。我**没有**代跑 `asset A5`：它会覆盖包仓里的 `assert-A5.json`，使台账 event_line 97 所指旧包文件消失，把「资产漂移」换成「包缺失」，反而更难对账——这一步留给人。
   替代方案评估过并否决：不新增 kind／不投递模型（与施工图「第 17 种 cold-summary／进 sections 才算履行」冲突）；改走 notices 或 history 通道（冷面摘要要进模型视野，且 kind 语义不符）。
3. **聊天口门红（3/23），预存红。** `[model-assets] 拒载点名：tower_onnx：缺件（缺件：不在盘）`——盘上缺模型件，`core/law/model-assets.toml` 本批零改动。
4. **dropped why 闭集为六值，非施工图文字所列三值。** 施工图正文只列三值，而现役发射值实为四值（`over-share`／`over-count`／`over-total`／`duplicate-identical`）；按 R2「与实际发射值零重合是死穴」取**实际全集**四值＋本批新增 `cold-evidence`（冷面第三源）与 `cold-summary-over-share`＝六值。
5. **`gate.evaluated` 只在非 pass 时带 `reason_code`**（fail→`real`、unknown→`judge`，pass 不带）。七值闭集只收「失败/判不了」类；pass 无失败语义，硬塞会污染闭集。此为设计决定，如与裁决表口径不符请点名。
6. **AGT-05（模型调用失败）在网关按异常型别现判** network/timeout/env，`rule_map` 只兜底 `AGT-05→network`；按 R2「禁迁移映射」要求，自由文本 `reason` 永不反推闭集值，`rule` 原值保留不删。
7. **CTX-23-full 只落法源声明位＋法源注记**（注记「pure_law·候 A 批挂钟登记」），未造 A 批登记册件、未造挂钟件。因覆盖门规矩 2 要求材料锚＋见证，仍配了见证夹具（夹具只见证语义，不代替执法面）。
8. **施工图写的两个入口在实仓不存在**：`--selftest`（实为 `--check`）与 `claim_checks.py --check`（实跑入口是 `py/header_claims.py --check`）。按实仓入口执行。
9. **N=3 为 `uniform-v0`、`basis=untested`**——无真会话实测撑腰，校准走本件修订链（不动公式）。
10. **一期无出冷**：出冷工件级指针未做。
11. **金标实跑未做**：`experiments/exp-coldhot-gold-protocol.md` 已冻结三锁与口径指纹，判读词 X 未填（如实留空），实跑待二期。
12. **三处金面重抓**：`test_accept_retry_loop`／`test_budget_zero`／`test_ctx_batch29_toolspecs` 因本批合法改事实面而重抓并留注释——属事实面更新，非掩盖漂移。
13. **CTX-24 表达式在补刀期改过一次**（`turn(t)`→`turn(a,t)`、`checkpoint(t)`→`checkpoint(a,t)`，对齐本仓 `turn` 二元惯例与新登记 `checkpoint` 二元；语义不变），按制度补了指纹变更申报 `core/law/rebases/coldhot-ctx24-turn-arity.toml`。该申报**未挂仓内裁定指针**：本批依据在仓外 VERDICT-r2（读不到原文，见偏差 1），挂空指针会触发裁定门「引用不存在的裁定」红、误挂他人裁定则是错指，故留空并在 reason 中写明依据来源。

---

## ⑥ 遗留清单（二期／他人接手）

| # | 遗留 | 归属 | 备注 |
|---|---|---|---|
| 1 | A5 资产重产重签（`signoff.py asset A5` → `sign`） | 人（主编排） | 解红核签＋提交门；本批不 sign |
| 2 | 裁决表 VERDICT-r2 原文复核（对照施工图内嵌 R2 修正逐条核） | 人 | 本批未读原文（偏差 1） |
| 3 | 出冷工件级指针 | 二期 | 一期只做「冷面回读」方向，无出冷 |
| 4 | 热面证伪逐出（CTX-23-full 升格钟登记） | A 批 | 本批只落 pure_law 声明位＋注记 |
| 5 | 金标实跑（判读词 X 填词＋跑批＋判读） | 二期 | 协议已冻结（三锁＋口径指纹） |
| 6 | N=3 校准（`basis=untested` → 真会话 PCM 实测） | 二期 | 校准走 `[cold_face]` 修订链，不动公式 |
| 7 | `gate.evaluated` pass 路是否也带码 | 待裁 | 本批定为不带（闭集只收失败/判不了类） |
| 8 | `tower_onnx` 模型件补齐 | 环境 | 聊天口门红，与本批无关 |
| 9 | `test_seat_parity` 两本账钥匙环境变量名同名 | 预存 | 与本批无关 |
