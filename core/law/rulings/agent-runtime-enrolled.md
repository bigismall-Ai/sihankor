# 代理运行时法入册（正门）

`runtime/law/agent-runtime.toml` 是「先法后码」的草案：代码落地、自测全绿之后，草案的暂存使命结束。本件记它经正门入册：probe 先行、逐条处置、通道入册、人签收包，然后把 `runtime/law/` 撤掉，只留一行指针——**runtime 读法、不带法**。

## 一、范围与顺序

- 入册本：`core/mathematical-model/agent-runtime.toml`（第 8 本模型书），收 13 条。
- 顺序：probe 近邻 → 该撤的撤、该改的改 → intake 干跑全过 → `--write` 出包 → 逐条处置后人签 → 撤草案留指针 → 全门复核。
- 处置事务按现行政策（`sp:857985d970ac980d`，热集＝定排者前 k ∪ 提名）逐包跑；13 包全签，签核台账 39 条人签、13 条审计回放。

## 二、撤一条：AGT-09（验证者独立）

- 草案原文 `evidence(e, c) → producer(e) ≠ author(c)`，与 EVI-02「生产者不得自证」同断言：EVI-02 已立 `producer(e) ≠ owner(claim) ∧ producer(e) ≠ executor(claim)`，本条的谓词与论域都在其内。
- probe 首名即 EVI-02（sim 0.1959），人工复核确认是重述而非新事：**撤**，不入册；运行时的执行面直接引 EVI-02（`gateway.record_evidence` 拒自证）。编号留空，不重排（重排会动已出的考题与账）。
- 冷档记此，不进热面。

## 三、改的七处（入册前归一）

- AGT-01 代理必有章程：`start(a) → charter(a) ≠ ∅` 改 `start(a) → declared(charter(a))`——解析器无空集符号；「章程须声明」原意不变，且与 CTX-13／14 共用一元谓词 `declared`（一名一义）。
- AGT-02 工具必在铭牌：`invoked(a, d) → d ∈ plate` 改 `invoked(a, d) → declared(d)`——`plate` 当集合裸名会让「在册」隐式化；改用同一 `declared`，对象是设备。
- AGT-03 每步必入账：保留存在量词式，补 `derived_from = ["ONT-22"]`——代理的工具调用经网关落到设备执行，ONT-22 是上游义务。
- AGT-04 上下文钉版：`ctx(a, t) = ctx_version(asm(a, t))` 改 `turn(a, t) → declared(ctx_version(a, t))`——`ctx_version` 全册二元（CTX-04 定 `ctx_version(a,t) = hash(canonical(ctx(a,t)))`），不再另设 `asm`；本条只立「每轮版本须入账」的运行时义务，`derived_from = ["CTX-04"]`。
- AGT-10 副作用须人签：`signed(packet(a, d))` 改 `∃ s . signed(s, d)`——签核包是二元的，但「有人签过」用存在量词更贴本意，不新增 `packet` 函数。
- AGT-11 提交绑树：`commit(c) → tree(c) = signed_tree(packet(c))` 改 `committed(c) → tree(c) = signed_tree(c)`——`commit` 已是函数（一元），谓词另立 `committed`；`signed_tree` 直接表示「签字时那棵树」，不借 `packet`。
- AGT-12 不推远程：`¬∃ p . p ∈ plate ∧ p = push` 改 `¬∃ p . push_tool(p)`——`push` 当裸名会被当自由变量；改以一元谓词 `push_tool` 表示「推远程工具」这一类，断言「工具面里不存在这一类」。
- AGT-13／14 保留正式措辞（AGT-13 加「引用可解」、AGT-14 加分量等式），编号与标签与眼睛批冻结考题同名条款一致；考题里的表达式是自造草稿（只作探针输入，不作法源），已在两处注明。

## 四、符号与词册

- 新增符号 19 个（proposed）：`start／charter／invoked／rec／turn／delegate／tools／turns／max_turns／cancelled／child／author／signed／committed／tree／signed_tree／push_tool／ctx_recorded／responded_tokens`；`asm` 未入册（见 AGT-04 改法）。
- 新增词 5 条（proposed）：代理（agent）、章程（charter）、委派（delegation）、轮次（turn）、撤销（cancellation），各带公开锚点。
- 材料断言 13 条随 `--write` 入册（M-xxx），见证 39 夹具（每式三例：正、反、空转），合计 277/277 通过。

## 五、处置事务与工具面修正（本批发现）

- 首战即撞出一个真 bug：审计/收签的「确定眼双跑」把锚定眼（LLM）也现场重跑，两次提名不同即判「确定眼非确定」，且每次复核都会多出一套新提名逼处置。修法：**审计与收签的现场重算只开确定性眼（定排者＋deterministic 提名者），锚定眼一律按录音对表**（RUL eye-socket 原意）。修后 13 包热集可复现，审计 13/13 零红。
- 通道 `write_draft` 把 `assign` 的数组值写成字符串（与先前数字同类病）：AGT-03 的账本集合 `L` 因此被写成字符串，见证两例失败。修法：`assign` 按类型序列化（布尔／数字／数组／字符串）；AGT-03 在批内回滚后重入（未签未提交，首飞先例）。
- 冻结考题组把 AGT-13／14 当「新增」夹具，入册后编号已存在使夹具判成 D2；夹具改用未入册编号 AGT-91／AGT-92，考题文本不变。
- 处置：13 包共 62 条 distinct，逐条写区分点（对象、谓词、函数、粒度、派生关系），全文进签核台账。

## 六、撤草案与指针（runtime 读法、不带法）

- `runtime/law/` 整目录删除（草案与草稿裁定）；`runtime/README.md` 留一行指针：
  `法源：core/mathematical-model/agent-runtime.toml（runtime 读法、不带法；本目录不再存法）`。
- runtime 代码不改：它本就不读 `runtime/law/`，判据在代码侧只做执法（章程、工具在册、每步入账、预算、轮数、委派不扩权、取消传播、独立验收、人签、绑树、不推远程、上下文只记引用、花费复算）。
- 限度：本册是「多代理改代码」最小切片，不是完整代理理论；委派 `shared` 字段的执法仍随子代理批。

来源：2026-10-27 用户明令（runtime 法该走正门：probe 先行、该撤的撤、走通道入册、人签收包、撤 `runtime/law/` 留指针）。
