# 首飞前三螺丝（不确定度传播律＋证据族执法面＋D1 收签流）

本件是裁定叙事的冷档；法源件只留裁定指针。本件已签发。

## 一、螺丝一·不确定度传播律（立法＋双实现执法）

- 缺口来历：RUL iron-bird-env §五如实记了「不确定度只入账不参与传播（无误差传播律法源——发现此缺口，候办不在代码里补）」。本裁定收口该缺口：先立法、后执法，代码零私设规则。
- 立法（经 intake 通道入册，M-1xx 材料断言＋见证三条）：ONT-24 纯设备不缩小不确定度——`pure(d) → unc(out(d)) ≥ unc(consumed(d))`（锚 AX-REP，派生自 THM-04）。措辞按解析器子集与符号表现状调：`in(d)` 不在符号表，入口一侧落成 `consumed(d)`（ONT-22 同款）；`unc` 扩册为本原函数（一元；元语言数值，逐键包络后可比大小，词册挂不确定度一词，锚 GUM／VIM 的 measurement uncertainty）。gloss＝「纯设备只搬信息，出口不确定度不小于进口。」
- 保守传播口径与限度：**只立「不缩小」这条下界，不立传播公式**。RSS（方和根）等真实传播公式候真实不确定度数据（现夹具只有 clock_pair 双源两个数）再修法——届时走改法通道，不动本条下界。
- 执法（铁鸟 Python 与 Rust 双侧同步，第十五道门对表通过才准落）：
  - 值槽：`Val` 增 `unc` 槽随流传播（None＝零不确定度起步；float＝单值；dict{字段: float}＝多字段各自——clock_pair 双源读数的不确定度从数据面搬进 unc 槽）。canon_val 恒含 `unc` 一键（None 记 null）——不确定度进哈希面，全部 in/out 哈希随之换新（生成物随渲重出）。
  - 设备侧出口不确定度＝「进口不确定度的包络（逐值取最大）」＝满足 ONT-24 的**最小选择**：不缩小、不加码；零包络记 None。效应件读世界所得入槽（clock_pair 双源 dict）；参数照 ONT-16 精确值零不确定度；边取字段时不确定度随流切传（field_unc）。
  - 网关执法：每条 dev.record 前断言 `unc_envelope(out.unc) ≥ max(unc_envelope(v.unc) for v in consumed)`（效应件空输入包络为 0，天然过），违者**拒记**并带法源编号（GateReject/CoreError rule＝"ONT-24"）。
  - PCM：夹具钟（本地 ±0.05／原子 ±0.001）的传播链入自证面——diff_time 出口包络 max(0.05, 0.001)＝0.05、threshold_gate 判定随流携带 0.05，均断言 ≥ 进口；闸可杀自证加一例真跑负例（diff_time 吞掉进口不确定度→网关拒记带 ONT-24）。预测侧同口径机械推出（效应步读世界不确定度、纯件步走进口包络），不跑设备代码。

## 二、螺丝二·证据族执法面（EVI-01～03 的消费者）

- 立法（经 intake 通道入册）：EVI-04 验收吃证据——`passed(c) → ev(refs(gate(c)), gate(c)) = pass`（锚 AX-PAIRING／AX-HASH，派生自 ONT-23＋EVI-01；零新符号——passed／ev／refs／gate 全在册）。gloss＝「组件要过，门引用的证据必须判过；没有证据同样不得过。」ONT-23（门判不过不通过）之上叠证据条件：**passed ⟺ 门判 pass ∧ 独立证据判 pass**——无证据或证据非 pass 皆不得过。
- 新设备 py/ironbird/evidence.py＋铭牌登记（[[plate]] id=independent_verifier，ruling=preflight-screws，NPL-01 三格；铁鸟七件过滤器不含它——铭牌册另立出处，NPL-02 判重照旧全册扫）。
- **独立复算与独立性边界**：verify(组件, 任务) 只读两样东西——装配声明（plans.toml 的计划与验收门）＋夹具期望面（expect:*），零调用被验组件、零调用设备登记表（不跑任何设备 run）；产出三值判定（EVI-01）：pass＝期望面定值满足门判据、fail＝不满足、unknown＝末台非期望面（效应件收尾）或期望面缺判据。期望面读法（expect_face_value）与预测侧（pcm.predict_step_value）共用 devices.py 一处实现——两侧都独立于实测面（都不跑设备代码），一处口径防两侧漂移；与实测侧共用的只有「门声明小 DSL 的求值器」（同一门声明是共享的法，不是共享的证）。
- 入账（EVI-03 引用形态）：账本事件闭集五型→**六型**（＋evidence）：只存证据 id＋判定＋生产者，不存复算正文；证据 id＝`ev:sha16(canonical{组件,门,夹具,生产者,判定})`——无时间戳无随机，重放字节确定（双侧逐字节同式）。gate 事件增 `evidence`／`evidence_verdict` 两键（验收判定的证据引用随事件可查）。
- 网关执法（EVI-01/02 断言，违者拒接带法源编号）：证据判值必须落在三值闭集；证据生产者不得是担断言者（组件名）或执行者（"gateway"）——**生产者不得自证**。PCM 报告加证据节（§五：逐任务证据 id＋判定＋producer＋门吃证据结论；负例双证入 §四）。
- 负例（闸可杀，Python PCM 自证面＋Rust 单测各证一路）：组件自证（producer＝担断言者）→ exec 拒带 EVI-02；gate 证据指空（引用的 id 不在账上证据事件里）→ 现算对表红（EVI-03 引用完整性）。
- 限度：独立复算只验「期望面满足门判据」，不重跑组件——组件本值（产量、哈希）的对表仍靠 PCM 偏差四分类；证据的独立性是对「执行面」独立，不是对「夹具造法」独立（期望面自身的独立核验是造夹具时的既有双保险，RUL iron-bird-env §五）。

## 三、螺丝三·D1 收签流（人点头入台账）

- 政策件修订（本件即裁定，照 RUL signoff-d0 §四「政策修订必须再走裁定」）：core/law/signoff-policy.toml 的 event_kinds 闭集扩两员——`human_signed`／`signoff_rejected`。修订时台账尚无任何事件（auto_signed 从未落过生产账），零版本对不上之红。
- 机器面（py/signoff.py）：新子命令 `sign <packet_hash> --by <签名人> --reason <理由>`（reject 同形，理由必填）——D1 档（处置＝packet，按政策件求值）包产出后的「人签」动作，向 core/law/signoffs.ndjson 追加一行：{kind, policy{id,version}, packet_hash, signer, reason, prev}——带政策引用与 prev 链（签前账本头），**无时间戳无随机**，同一动作重放字节确定。拒签一律零落账：包不在仓／包四查红／档位处置非 packet（auto 机器自签、ruling 走裁定，不对口）／同包已有签/驳事件（**一包一决**）／缺签名人／（驳）缺理由。
- 红线三→五（前两条照旧）：红线四＝packet 档（现行 D1）包无签/驳事件**且非本批新建**→红；红线五＝签/驳事件引用的 packet_hash 不在包仓（指空）或事件体不合人签 schema→红。auto_signed 的事件体重算（packet_hash 对事件体五件）只对 auto_signed——人签事件的包体红查住包仓四查＋指空红，不重算它没有的字段。
- 「非本批新建」的机械判据：git HEAD 已收录（`git ls-tree HEAD -- <包路径>` 非空＝老包；HEAD 无此文件＝本批新建，豁免红线四——提交前的新包允许待签）；git 不可用按老包从重（fail-closed）。
- **双账口径（与 transcriber --sign 对齐，同构不同账）**：材料侧 core/law/material-events.ndjson 的 `logged` 事件（RT-11／RT-12 设备面执法）记「断言处置转移」（pending→derived，人签转正一条材料断言）；签核侧 core/law/signoffs.ndjson 的 `human_signed`／`signoff_rejected` 记「包裁决」（一个 D1 签核包的人点头/驳回）。两侧同构处＝append-only、无时间戳无随机、prev 链、人签必留名；不同账处＝一记断言、一记包，各自独立成链，互不代签、互不引用——判据各住各的政策（RT-12 住 roundtrip-closure.toml，收签流住 signoff-policy.toml）。
- 补签：收签流建立前已入册的七个 D1 包（EVI-01～03／ONT-22／ONT-23／RT-11／RT-12，RUL signoff-d0～rust-core-v0 各批产物）本批由签发人补签（human_signed 各一条，理由注明补签）；本批新法两包（ONT-24／EVI-04）同批签讫。九包全签、五红线零红。

## 四、门禁与双实现对表

- 第十四道门（铁鸟）：PCM 报告扩证据节、批源指纹增 evidence.py、限度条目随本裁定修订（「只入账不传播」改为「随流传播＋ONT-24 保守下界执法」）。回炉演练复验：新法面下重注 search_keyword 漂移件仍被抓（1 偏差）五步归零（回炉账第 2 轮，append-only 如实留痕）。
- 第十五道门（真机对表）：Rust 侧同步改——devices（Val.unc／canon／包络与字段切传／七件出口不确定度）、gateway（ONT-24 断言＋evidence 事件＋gate 吃证据）、新模块 evidence.rs（独立复算件，证据 id 与 Python 逐字节同式）、pcm（批源指纹增 evidence.py）。首跑对表：Python 56 事件 × Rust 56 事件、逐事件偏差 0、**整本逐字节一致**、双源账本头同（0926f25a…）；cargo test 19＋2 例全绿（向量全部由 Python 侧实跑重出）。
- gates 门 9（核签）描述随红线扩更新；本批全幅验收＝十五道门全绿（提交前唯一预期红＝自检门「正脸与已提交版一致」——正脸随模型重渲、待提交后自洽，属既有口径）。

## 五、限度（如实报，不夸口）

- ONT-24 只立下界不立传播公式；设备侧包络（max）是满足律的最小选择，不是物理正确的传播——候真实不确定度数据再修法。RUL iron-bird-env §五与 RUL rust-core-v0 §五中「不确定度只入账不传播」条目自本裁定修订为「随流传播＋保守下界执法」。
- 证据的独立性边界见 §二：验「期望面满足门判据」，不重跑组件；组件本值对表仍靠 PCM 哈希对照。
- D1 人签不验签名者身份（台账可证范围同 RUL signoff-d0 §四：事件自洽性＋政策对表＋包仓对表；凭空捏造的合法签名在台账内不可证，兜底＝sign/reject 是唯一合法写入口＋一包一决＋指空红）。「本批新建」判据依赖 git HEAD（无 git 环境按老包从重）。
- 本批新法两条（ONT-24／EVI-04）经 intake 通道入册（草稿→干跑→--write，带 claim＋terms＋见证）；存量公式零指纹漂移（94/94 对上，identities.tsv 只新增两行）；裁定不带待签标记，签发人见提交信息。

来源：2026-10-24 首飞前地勤批（铁鸟与总汇报挂账三缺口：RUL iron-bird-env §四两条限度里的不确定度传播缺口与证据族消费者缺口、RUL signoff-d0 §四的 D1 收签流候办；法源链＝layer-boundary.toml（ONT-24）＋evidence.toml（EVI-04）＋THM-04＋EVI-01～03＋ONT-22／23＋AX-REP／AX-PAIRING／AX-HASH＋signoff-policy.toml（event_kinds 扩员）＋RUL iron-bird-env／rust-core-v0／signoff-d0／signoff-packet（限度与红线修订）；签发人与日期见提交信息）。
