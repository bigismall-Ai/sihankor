# 铁鸟环境（设备实现＋网关装配＋PCM 常驻监测＋回炉五步制）

本件是裁定叙事的冷档；法源件只留裁定指针。本件已签发。

## 一、环境构成（阶段三第 2 条：地面联试不接真活）

- 铁鸟＝执法面，不是立法面：代码零私设规则——全部行为对得上已立法的法源编号（发现法不够用即停下报缺口，不在代码里补）。设备按铭牌注册（core/law/device-plates.toml 七件，RUL iron-bird-laws §三预登）、组件按法源装配、网关照总台法执行（ONT-03 唯一组合点）、事件照潮汐入账（TID-03/04）。
- 设备实现 py/ironbird/devices.py：七件各带 run（口型与行为照铭牌 sig／spec）与自证 attest（给定夹具输入断言输出＝铭牌 spec 所言——AX-REP 三律〔归一幂等 ONT-20 为本批机械断言面〕与 NPL-01/02 判重口径的最小执行面）。效应件三件（open_file／read_bytes／clock_pair）按记录不重算：读到的原始值连同不确定度一并入值、由网关照 ONT-22 入账。
- 组件装配册 py/ironbird/plans.toml（数据件）：两件组件按 ONT-10 三件齐声明——find_card_hits＝open_file→read_bytes→normalize_text→search_keyword（验收门 hits_carry_file_and_pos：命中清单非空且每条含文件与位置）；clock_age_check＝clock_pair→diff_time→threshold_gate（验收门 age_below_threshold：age<阈值判 pass）。口的「名」逐字取自铭牌 sig；口的「型」与接线是装配声明（效应件出口 Raw 是元语言记号，具体形由装配声明给出）；参数照 ONT-16 非空（关键词「铁鸟」、阈值 60.0）。
- 网关 py/ironbird/gateway.py：装配加载即验（ONT-10 三件齐、ONT-15 设备在册、ONT-16 参数非空、ONT-17 挂门、ONT-04 每条边两端类型字面相等才接、口名对铭牌逐字）；执行逐台入账（ONT-22 每台一条 dev.record：in_hash／out_hash 齐）、息消配对（TID-03 每步每边一息、TID-04 消费完一消、consumed 对得上息发出之值）、验收挂门（ONT-17 声明式口径：非空／字段齐／等值；ONT-23 passed⟺verdict=pass，fail 与 unknown 皆不得通过）。拒接一律带法源编号（GateReject.rule）。
- 账本 generated/ironbird/ledger.ndjson：独立一本铁鸟账，哈希链复用 tide_poc 机制（append_event／sha16／链验），属生成物随渲提交；事件种类闭集五型（batch／dev.record／flow／ebb／gate），无时间戳无随机，重跑字节确定。血缘出自账本、不存倒表（GRA-02／GRA-03：反查现算）。
- 回炉账 generated/ironbird/rework-log.ndjson：append-only 哈希链，回炉轮全留痕（见 §四）。

## 二、PCM 任务集与两侧口径（阶段三第 3 条）

- 标准任务集＝固定夹具目录 py/ironbird/fixtures/：三张卡（card-a 跨大小写多空白命中 ×2、card-b 换行全角空白命中 ×1、card-c 首末双命中 ×2——末位命中即漂移捕网）＋一份时钟双源数据（本地 1042.75±0.05、原子 1000.00±0.001、对齐偏差 42.75）。任务集派法机械：组件 world 对夹具种类、逐件全跑（本批 4 任务＝find_card_hits×3＋clock_age_check×1）。
- 夹具双面：世界面（card.raw／clock 读数——效应件读的「地面世界」）＋期望面（expect：normalized／hits／age／verdict——造夹具时由法源口径机械算出并独立核验后记录在案）。
- 预测侧＝由法源与夹具机械推出期望事件流，不跑任何设备代码：设备序列取装配声明；效应件读夹具世界面记录值（记录不重算）；纯件读夹具期望面记录定值（可由法源口径机械算出）。每步 predict 口径是装配声明的数据字段（world:file/raw/clock｜expect:normalized/hits/age/verdict，闭集）。
- 实测侧＝铁鸟真跑：网关照装配执行七件设备，事件照潮汐入账。
- 对照四查：步骤序列、每步进出口哈希、息消配对闭合、验收判值（含 ONT-23 一致性）。

## 三、偏差分类与量化口径

- 四类闭集：序列偏差（计划设备序列对不上）、哈希偏差（某步 in_hash／out_hash 对不上）、闭合偏差（息消不配对／consumed 对不上／accept 假）、验收偏差（判值与夹具期望不符或 passed 与 verdict 不一致）。计数口径＝逐任务逐位逐条，一处置一条。
- 报告 generated/ironbird/report.md（生成物随渲提交）：逐任务对照（序列／哈希表／息消／验收）、偏差量化与逐条归因、设备自证、网关拒接自证（闸可杀：每道执法给反例——ONT-01/04/15/16/17 拒接、ONT-23 fail 真跑不得过、账链篡改检出、ONT-22 血缘现算对表）、回炉记录、限度。零偏差显式写零（D 三规矩：两渲字节同、不回流、不编造）；报告带源哈希（铭牌／计划／设备／网关／夹具）与账本 head。

## 四、回炉五步制（首轮＝实现漂移型，全程留痕）

- 五步闭集：注入（启用漂移变体，变体只许出自 devices.DRIFT_VARIANTS 且永不入正式批）→抓到（PCM 演练跑批收偏差与自证红，不落盘）→归因（定性＋涉法源＋证据）→处置→复验（干净注册表复跑全任务集）。五步入回炉账（append-only），缺步即红；复验未归零即「未处置偏差」。
- 定性与通道：实现漂移型（设备实现与铭牌 spec 不符）→处置＝修设备实现，法源／装配册／夹具零改动，走「修设备」正门；法源错型→才走誊写→公式→潮汐改法通道（本轮不涉；演练口径候办另记）。首轮实录：注入 search_keyword 漂移件（扫描上界少一）→T4（card-c）步 3 out_hash 偏差 1 条（期望 2 命中〔位 0、14〕、实测 1 命中〔位 0〕）＋自证红（完整性：命中数≠count）→定性设备实现与铭牌 spec 不符→恢复全区间扫描→复验偏差 0。
- 第十四道门（gates 门 14「铁鸟」）三查：PCM 全跑绿（零偏差＋自证绿＋拒接自证绿）、报告新鲜度（重跑重渲对盘上报告与账本，diff 零）、零未处置偏差（当前批零偏差＋回炉账每轮五步齐且复验归零＋两本账链自洽）。

## 五、限度（如实报，不夸口）

- 铁鸟是 PoC 级模拟：地面联试不接真活。效应件读夹具非真 IO——open_file／read_bytes 读夹具数据件（payload 即字节源），不是真文件系统读；clock_pair 读夹具双源数据，不是真钟。
- 不确定度只入账不参与传播（无误差传播律法源——发现此缺口，候办不在代码里补）。
- 预测侧的纯件定值来自夹具记录，独立性靠「造夹具时独立核验＋自证面切片回验」双保险，不是第二套设备实现。
- pure(x) 正式定义候办（THM-04 传播律先行；自证以「纯件同输入两跑输出逐字同」最小口径执行）。验收门声明式口径（非空／字段齐／等值）是闭集小 DSL，住装配册数据、网关只求值。
- 组件内部连线只搬信息（ONT-11）与设备不认兄弟（ONT-02）以结构面执法（devices.py 零互相调用、零 import 彼此；组合只在网关），静态扫描候办。

来源：2026-10-24 阶段三第 2/3 条（ROADMAP §阶段三；法源链＝layer-boundary.toml（ONT-01/02/03/04/08/10/12/15/16/17/20/22/23）、evidence.toml（EVI-01）、tide-transaction.toml（TID-03/04、GRA-02/03）、nameplate-registry.toml（NPL-01/02）、THM-04、AX-REP＋铭牌 RUL iron-bird-laws；签发人与日期见提交信息）。
