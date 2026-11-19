# 锚校准批（黄牌清偿第一波）· 报告

> 分支：law/model-coverage（续作：法源通行证批三笔提交之上）｜日期：2026-11-19
> 任务书正本：experiments/exp-anchor-calibration-SPEC.md
> 前置批对表：**model-coverage 三态闸批未进 master**（master 现于 `8b9f9c2`，本批三笔提交
> `e58fdb1`／`fbda70c`／`fd35d07` 尚在 law/model-coverage 分支上）——按任务书「未进则从该分支起场」
> 口径，本批在 law/model-coverage 上续作（未新起分支、未碰 master、未 push）。

---

## ① 先红后绿摘录

| 阶段 | 证据 | 读数 |
|---|---|---|
| 红（改判据后未校准） | `python3 py/model_coverage.py` | `[FAIL] 模型覆盖 （升级清单漂移——机器维护段须跑校准器重渲）` ／ `升级清单缺件（现算 33 件待挂队——跑校准器）` |
| 绿（跑校准器后） | `python3 py/model_coverage.py` | `[PASS] 模型覆盖 绿(fact) 102／绿(ruling) 33／黄 69／红 0／升级清单 33` |
| 绿（幂等复跑） | `python3 py/model_coverage.py --calibrate`（第二趟） | `[PASS] 模型覆盖校准 升级清单 33 件（无改动（幂等））` |

先红证据＝新门禁面自身：锚校准改判据后，机器维护段与现算清单不一致即红（fail-closed，缺件即红不跳过）；
红不是靠改期望值换来的，是校准器跑完才转绿。

---

## ② 四态设计一段

模型覆盖册（`core/law/model-coverage.toml`）的 `modeled` 态按**锚型**拆二，加起来四态：
**绿(fact)**＝机关有法条锚（`fact_id` 锚到执法登记册 `core/law/enforcement-registry.toml` 在册法条）；
**绿(ruling)**＝机关有裁定锚（`ruling` 件名真实存在于 `core/law/rulings/`，且形制合格——末行「来源：」收尾）；
**黄**＝`provisional`（先码后法挂牌，过但报）；**红**＝未登记／幽灵登记（未经允许的代码写入，门禁拦）。
锚类型闭集声明在 `[schema].anchors = ["fact", "ruling"]`：越值拒载、锚靶不存在拒载、伪裁定拒载、
一锚一型（不得同挂 `fact_id` 与 `ruling`）。

**数模升级清单**（`[upgrade_queue]` 机器维护段）：凡 `anchor = "ruling"` 的机关**自动进队**
（机关名＋ruling 件名＋挂队日期＋签发状态）——依用户裁定「RUL 可当锚，但最终要有承载的数学模型，
升级义务机器持续盯着」。入队／出队**均由装载器现算**，不手维护：补齐 `fact` 锚换锚即自动出队；
件里的机器维护段由校准器（`py/model_coverage.py --calibrate`）重写，门禁逐条对表——**漂移即红**。
FB 侧同步接线：`sih feedback register` 的器械针可引 `core/law/model-coverage.toml:upgrade_queue/<机关名>`，
点名须真在清单里（不在册即拒，fail-closed）。

裁定锚的「已签发」口径（照任务书「文件在＋末行『来源：』收尾」形制法）：形制合格（`form_ok`）是硬门槛；
**签发状态另记并随读数披露**——首行带「（待签）」后缀者为待签草案，本批 33 件锚中 **12 件落在待签草案上**
（清单逐件标 `status`），读数行与清单均如实标出，不冒充已签发。

---

## ③ 校准前后对比表（重点交付物）

**读数（机器算，非手抄）**

| 口径 | 校准前（HEAD 版法源件） | 校准后（本批） | 变化 |
|---|---|---|---|
| 绿(fact) | 85 | **102** | **+17** |
| 绿(ruling) | 0 | **33** | **+33** |
| 绿合计 | 85 | 135 | +50 |
| 黄 | 119 | **69** | **−50** |
| 红 | 0 | 0 | 0（不劣化） |
| 数模升级清单 | 0 | **33** | +33（其中待签草案锚 12 件、已签发 21 件） |

> 校准前读数取自 `git show HEAD:core/law/model-coverage.toml`（前批件里 `modeled` 未写锚型＝事实锚，
> 兼容读法），用同一套现算代码算得。**总数守恒**：机关总数 204 不变（黄 119−50=69；绿 85+50=135）。

**黄→绿明细（50 件）**

- **裁定锚 33 件**（机关级）：ruling／certificates／witness／terms／signoff／lean-sketch／intake／view／
  pcm／crosscheck／kernel-check／guide／severity／header-claims／enforcement-registry／gates／
  kernel-vectors／prop-tests／scaffold／probe／sih／runtime／bench／bench-report／chat-web／
  chat-tower-runner／chat-fill-runner／chat-judge-runner／guard／seats／models／redblue／feedback
- **事实锚 17 件**（段级）：`budget-policy/scene`→AGT-06；`lease-policy/states`→LSE-01、
  `params`→LSE-06、`sweep`→LSE-04、`wiring`→LSE-05、`ledger`→LSE-02；`taskbook-policy/collect`→LSE-05；
  `roundtable-policy/modes`→AGT-16；`workorder-policy/workorder`→AGT-17、`events`→AGT-18；
  `chat-memory/params`→INT-08；`intent-chain-params/prior`→INT-13、`emit`→INT-10、
  `kernel_t`→INT-09、`kernel_u`→INT-12、`projection`→INT-01、`hypothesis`→INT-23

**锚的依据（禁造禁凑的取证口径）**：裁定锚取「该机关自身声明的法律依据链」——工具码头/法律源件明写的
`RUL xxx`，或裁定正文点名了该机关的脚本/设备（如 `rust-core-v1` 点名 `py/kernel_vectors.py`、
`model-assets-law` 点名「chat_entry 三桥＋三 runner 守卫」与「`sih models` CLI」）；段级事实锚取
「法源件自己写的法条号」与「登记册执法点＝该段同名执法函数」双重对表（如 `LSE-04` 执法点
`py/lease.py:sweep` ＝ `lease-policy/sweep` 段；`LSE-05` 执法点 `py/taskbook.py:collect` ＝
`taskbook-policy/collect` 段）。对不上的保持黄（见⑦遗留）。

**数模升级清单全点名（33 件）**

| # | 机关 | 裁定件 | 签发状态 |
|---|---|---|---|
| 1 | bench | bench-law | 待签 |
| 2 | bench-report | bench-law | 待签 |
| 3 | certificates | axiom-upgrade | 已签发 |
| 4 | chat-fill-runner | model-assets-law | 待签 |
| 5 | chat-judge-runner | model-assets-law | 待签 |
| 6 | chat-tower-runner | model-assets-law | 待签 |
| 7 | chat-web | chat-entry-mvp1 | 已签发 |
| 8 | crosscheck | rust-core-v0 | 已签发 |
| 9 | enforcement-registry | enforcement-registry-law | 待签 |
| 10 | feedback | feedback-law | 待签 |
| 11 | gates | cli-registry | 已签发 |
| 12 | guard | guard-law | 待签 |
| 13 | guide | cli-registry | 已签发 |
| 14 | header-claims | header-claims | 待签 |
| 15 | intake | intent-entry | 已签发 |
| 16 | kernel-check | rust-core-v1 | 已签发 |
| 17 | kernel-vectors | rust-core-v1 | 已签发 |
| 18 | lean-sketch | lean-auto | 已签发 |
| 19 | models | model-assets-law | 待签 |
| 20 | pcm | iron-bird-env | 已签发 |
| 21 | probe | probe-layers | 已签发 |
| 22 | prop-tests | axiom-upgrade | 已签发 |
| 23 | redblue | redblue-tool-law | 待签 |
| 24 | ruling | ruling-normalizer | 已签发 |
| 25 | runtime | agent-runtime-enrolled | 已签发 |
| 26 | scaffold | scaffold-device | 已签发 |
| 27 | seats | model-seats-law | 待签 |
| 28 | severity | severe-testing | 已签发 |
| 29 | signoff | signoff-d0 | 已签发 |
| 30 | sih | cli-registry | 已签发 |
| 31 | terms | structure-and-rt | 已签发 |
| 32 | view | view-template | 已签发 |
| 33 | witness | witness-eval | 已签发 |

---

## ④ 七考题实录（新件 `runtime/tests/test_anchor_calibration.py`）

| # | 考题 | 结果 |
|---|---|---|
| ① | ruling 锚指向不存在件 → 拒载点名 | OK（点名「不在册」＋件名） |
| ② | ruling 锚指向未签发伪裁定（末行无「来源：」的夹具）→ 拒载 | OK（点名「形制不合格」） |
| ③ | ruling 锚装载 → 绿＋升级清单自动点名该机关 | OK（绿(ruling)=1，清单点名，挂队日期落账） |
| ④ | 同机关补 fact_id 换锚 → 出队（清单不再点名） | OK（换锚前在队、换锚后清单空） |
| ⑤ | 四态计数读数（夹具册四态各一 → 1/1/1/红1＋清单1） | OK |
| ⑥ | 锚类型越闭集值拒载 | OK（点名「越闭集」） |
| ⑦ | 校准幂等：重跑校准器结果不变（已转绿的不再动） | OK（第二趟 changed=False、逐字节相同） |

七考题命令：`cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests -p "test_anchor_calibration.py" -v`
（8 例＝七考题＋门自带负例自证九型，全绿）

---

## ⑤ 验收（照抄）

**先红后绿双阶段**

- 红：改判据后首跑新门 → `[FAIL] 模型覆盖 （升级清单漂移——机器维护段须跑校准器重渲）`；
  新考题件首跑亦红（`test_four_state_reading_counts` 红于「红 2≠1」——夹具仓的政策段未登记，
  改夹具排除项后转绿；红在机理不在期望值）。
- 绿：跑校准器 → 新门 PASS；七考题 8 例全绿。

**考题实跑**

| 套件 | 命令 | 读数 |
|---|---|---|
| 新考题（锚校准七型＋负例自证） | `cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests -p "test_anchor_calibration.py"` | **8 例全绿** |
| 旧考题（模型覆盖八型，随判据演进补 `anchor="fact"` 夹具） | 同上 `-p "test_model_coverage.py"` | **9 例全绿** |
| FB 套件（升级清单引用接线回归） | 同上 `-p "test_feedback.py"` | **23 例全绿** |

**仓根全量门 `python3 py/gates.py` 两趟对照**

| 趟 | 读数 | 红名单 |
|---|---|---|
| G1（改判据后、重渲前） | `25 道门：18/25 绿` | 自检／裁定／核签／提交门／**自报**／聊天口／执法登记 |
| G2（AGENTS 重渲后） | `25 道门：19/25 绿` | 自检／裁定／核签／提交门／聊天口／执法登记 |

**零劣化**：G2 红名单是基线（法源通行证批报告所记 7 红）的**真子集**——「自报」在 AGENTS 重渲后转绿，
其余六红逐条同基线（签包漂移／台账／环境端点缺席），本批未新增任何红。
**新门「模型覆盖」两趟皆 PASS**：G1／G2 同读数 `绿(fact) 102／绿(ruling) 33／黄 69／红 0／升级清单 33`。

**台账随跑落盘**：G1～G4 各在 `core/law/gate-ledger.ndjson` 落行（随跑写，不手改行）。
**G3／G4（AGENTS 重渲提交之后的干净树复跑）**：两趟皆 `25 道门：19/25 绿`，红名单与 G2 同。
G3 时「执法登记」额外报「门禁台账过旧：最新行 commit a02ba1c ≠ HEAD ab8666e」——台账行记的是**跑批当时**
的提交，重渲提交后 HEAD 前移即陈旧；G4 在 HEAD=ab8666e 的干净树上复跑（`dirty=false`），该陈旧 complaint
自愈消失，剩余「执法登记」红因转为**基线级联**（「语义钉所指门『提交门』『自检』在台账最新行为 reject
——钉面不真绿」）——自检／提交门本就是基线既有红（签包 `f999a7b` 失效），与本批无关。
**AGENTS 重渲补笔**：最终提交之后跑 `python3 py/guide.py --agents` → 差一行
（`model-coverage（门）…「法源通行证」三态闸。` → `…四态闸。`；叙述与版面住
`core/law/agents-template.toml`，数字随渲现抽），随本补笔提交。

**全墙（runtime 考题墙）**：主检出实跑 `cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests`
→ **1763 例，7 红，7 跳过**（独跑 607s）。

- **红例归属（部分已证）**：`test_selfhost_bridge` 三例（`test_default_face_unchanged`／
  `test_face_session_skips_exactly_four_with_banner`／`test_red_gate_still_rejects_whole_face`，
  断言 `21 != 20`）在**基线提交 fd35d07 同款复现**——前批加第廿五道门「模型覆盖」后，会话面选门数
  由 24−4=20 变 25−4=21，考题期望未同步 ⇒ **前批遗留，非本批引入**。
- **未证部分（如实）**：其余 4 红未取得逐条同款基线对照——基线对照跑在临时 worktree（`fd35d07`），
  该 worktree 缺 `generated/` 等生成物，全墙得 28 红（环境态污染），**不可直接对表**；基线全墙在
  主检出同树状态下的对照在本批交付时点未完成。
- **本批改动面自证**：本批只动 `py/model_coverage.py`、`py/feedback.py`、法源件与两个考题件；
  涉及其一的三个套件（`test_model_coverage.py` 9／`test_anchor_calibration.py` 8／`test_feedback.py` 23）
  **全绿**；本批未动 `py/gates.py` 的 GATES 表、`core/law/gate-faces.toml`、`core/law/mutation-policy.toml`。

**预存红如实注明**（基线既有，本批未引入）：自检 57/58；裁定 violations 1；核签 fixtures 96/98＋台账；
提交门（签包 `f999a7b` 失效，须重产重签）；聊天口（环境端点缺席——`[model-assets] 拒载点名：tower_onnx：缺件`）；
执法登记（语义钉所指门在台账最新行为 reject＋「门禁台账过旧：最新行 commit ≠ HEAD」——台账行随跑落盘、
落盘于跑批时的提交，重渲提交后须在干净树再跑一趟对表）；全墙 7 红（3 红已证前批遗留，余 4 红归因未毕）。

---

## ⑥ 偏差如实

1. **待签草案当锚（12/33）**：任务书给的装载即验口径是「文件在＋末行『来源：』收尾」——仓内 71 件裁定
   全部形制合格（含 15 件首行带「（待签）」的草案）。本批按该口径全部可用，但**逐件标出签发状态**，
   读数行与清单都披露「待签草案锚 12 件」，不冒充已签发。若裁定收紧为「须首行不带（待签）」，
   改 `[schema]` 一处装载条件即可（当前实现已按状态分列，改动面为一处条件）。
2. **旧考题件随判据演进改了夹具**：`runtime/tests/test_model_coverage.py` 的 `modeled` 夹具补了
   `anchor = "fact"`（锚型显式化），断言一条未放松、八型原样。
3. **`model-coverage.toml` 的 `[registry].ruling = "model-coverage-law"` 仍是悬空指针**（前批遗留）——
   `core/law/rulings/model-coverage-law.md` 不存在。本批**不造裁定**，故原样留挂，并把
   `model-coverage` 与 `symbols` 两个机关**保持黄牌**（见⑦）。
4. **未新增 CLI**：校准器做成既有「模型覆盖」门的子模式（`--calibrate`），CLI 注册表与扫描面
   （202 件机关）零变动——AGENTS/CLI 计数不因本批漂移。

---

## ⑦ 遗留（第三波清单）

**真欠数模的段级（保持黄牌，册里确无对应法条——不硬凑）**

- `lease-policy/events`（事件闭集与漂移派生无单一法条承载；LSE-03 跨 `[params]`＋`[states]`）
- `eye-policy/{policy,llm,c7}`、`feedback-policy/*`（八段）、`guard-policy/{batch,event}`、
  `merge-review-policy/*`（六段）、`mutation-policy/format`、`plate-policy/plate`、
  `seat-policy/*`（六段）、`signoff-policy/*`（五段）、`taskbook-policy/{skeleton,types,close,dispatch,runs}`、
  `workorder-policy/policy`、`intent-pipeline-law/policy`、`semantic-gate/*`（七段）、
  `severe-testing/{policy,state_rules}`、`model-assets/faces`、`intent-chain-params/{chain,decision,arithmetic}`、
  `redblue-tool/*`（八段）、`chat-memory/chat-models`

**真欠裁定的机关（保持黄牌）**

- `model-coverage`（模型覆盖门自身——四态制的授权裁定 `model-coverage-law` 未立，本批不造裁定）
- `symbols`（符号表门禁——无裁定件点名该门；`signature.toml` 自身仍是「机器起草，待用户裁」）

**自报机关两件（保持黄牌）**

- `accept-retry`（runtime/sihruntime/engine.py——AGT-21~24 候立，尚无模型册法条）
- `memory-retention`（runtime/sihruntime/domainpacks.py——留存公式族尚无模型册法条）

**升级清单待签草案 12 件**：待签裁定转正后锚强度升一档；补数模换 fact 锚后即出队（机器持续盯）。
