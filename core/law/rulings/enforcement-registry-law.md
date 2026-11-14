# 执法登记立法（enforcement-registry-law）（待签）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、判定

- 立「执法登记册」为一等公民：core/law/enforcement-registry.toml（判据件：三态闭集／一期钉型闭集／upgrade_when 谓词闭集／错误码借用甄别规则／第 24 道门红条件闭集全住本件，代码零闭集字面量）。每条 [[entry]] 一张执法牌：fact_id／book／enforcers（file:symbol 或 plate:<id> 引用形——有牌借牌）／tests（一期钉型闭集 {claim-check, gate-selftest}＋runned_by∈GATES 门名，指空即红）／watchers／status 三态 enforced|pure_law|broken／note（来历一句）／upgrade_when／deadline／ruling。
- 不变量照覆盖门同款双向覆盖：**每条模型书公式恰一行登记**（三态任一），一行不少一行不多；条数以扫描器渲现为准（py/enforcement_registry.py scan → generated/model/enforcement-candidates.tsv，生成物手改即红）。扫描器＝定性排序器不是覆盖守门人（R2-3）：种子集（只模型书条目）召回降为观察项，漏任一记报告不红——覆盖由逐条登记兜底。
- enforced 三查（潮汐闭合形，缺一即红）：①执法点在场（platec 同款 AST 存在性，file:symbol 逐个解析）②语义钉在门禁台账最近行真绿（runned_by 指的门）③登记面与法源册对表无差。语义钉纪律：unittest／witness／bench-case 不是一期合法钉型（R2-1：没有一道门跑 unittest、witness 钉公式真值不钉行为——名义合法机械不可见的型一律不收）。
- 门禁台账（R2-2 锚树）：core/law/gate-ledger.ndjson 只追加，gates.py 每跑落一行 {ts, commit, dirty, gates, gates_sha}；dirty 只看已跟踪件（worktree 未跟踪在制件不入判读）。台账缺席／最新行 commit≠HEAD 或 dirty=true → 第 24 道门红；台账自身冲突（并行分支）＝末行追加、读方并集去重（逐字节相同行去重，冲突行全保留）。
- 第 24 道门（执法登记）进 GATES 表每批必跑，红条件闭集（住数据件 [gate]）：①某公式无登记行②status 谎报（enforced 三查任一败）③裸 broken（无 note/deadline）④pure_law 无 upgrade_when⑤runned_by 指空⑥台账缺席/过旧⑦schema 越闭集。broken-with-note+deadline 与 pure_law 挂钟＝不红（已认债、每批可见于 stats——防门红疲劳）。钉所指门全绿的对表不计自门列（执法登记自己写台账，计入即循环自锁）。
- 双面校验照 platec 全套（R2-11）：pre-commit 钩子增执法登记快面（--staged 只判 schema，坏即拒＋单行 revert 指引）；第 24 道门对 HEAD 判 authority——status/enforcers/tests 相对上一签核快照变更的 entry 必挂已签裁定（「改登记必挂裁定」＝platec 改牌同款），出生批（快照不存在）豁免。--no-verify 绕得过钩子，绕不过全量门。
- 错误码借用甄别（R2-7）：法 ID 出现在 Reject(...)／"rule": 字面量＝引用非执法的候选信号；最终甄别面＝borrow_exemplars（AGT-05/08，红队 E13 全仓 grep 双证实：真执法点缺位、仅错误路径借用）∪ 命中全为借用形的 ID。AGT-05（委派不扩权）/AGT-08（取消必传播）登记 broken-with-note＋候办（截止批号＝码面清理批）——它们是登记制价值的第一批演示。
- AGT-14 登记 enforced-with-note＋第 8 检 spent_tokens_sums_ledger（claim_checks 第 8 检：合成 mini 账本经 subprocess 调 runtime 网关 _spent_tokens 同口径复算，py 不 import runtime——零 import 家规照第 7 检先例）＋upgrade_when=ruling-issued 挂钟候口径批重定性（R2-13）。**对 VERDICT-r2 §二 T2「出生红」的修正如实申报**：C1 自己查明法源两处口径并存（context-ledger.md §四输入估算器口径合法）——把 AGT-14 钉成出生红＝谎报现行实现逐条相加这一事实；诚实态＝钉绿＋挂钟候口径批重定性。「出生红」的演示由 AGT-05/08 broken-with-note 承担（真断链：法书语义执法点不存在）。本修正随批报主编排复核。
- C1 冻结夹具：py/witness/AGT-14.toml 增预算案两例（C1-AGT-14-spend-sum／C1-AGT-14-self-report-excluded，token 数取自真跑账量级样本、主体脱敏；行号级法条引用随夹具注释冻结），先于登记册提交；重签钟＝AGT-14 行 upgrade_when=ruling-issued，口径批裁定落日重签或追加翻案行；口径批验收条目须含机械项：全书 grep「实付」核对脚注已清（R2-13）。
- upgrade_when 谓词真时**转人重定性**不自动升格（R2-12）；谓词闭集四值 {plate-impl-present, test-appears, ruling-issued, structural-acknowledged}——structural-acknowledged＝结构/数学法条认输态（计数报告、不参与强制升格）。
- CTX-23-full（证伪才许逐出完整语义）立独立 pure_law 条目 upgrade_when=test-appears 挂钟（R2-4：热面分拣实现＋考题现身即转人重定性）；CTX-23／CTX-24 登记 broken-with-note＋deadline=接门批（数据件面装载即验在门内，行为钉在 runtime tests 门表外——如实登记不拔高）。
- 钉只挂聊天口门的条目（ANC-02/05/10、INT-19/20）如实登记 broken-with-note＋deadline=接门批：聊天口门在本施工环境红（LLM 端点缺席，7 项缺席回退面）——三查②机械不可满足，不冒充绿。

## 二、实测

- 考题先写后码：runtime/tests/test_enforcement_registry.py 先落、跑出红（ModuleNotFoundError 收集即断），实现后转绿（33 例：不变量删行点名／status 谎报／runned_by 指空／裸 broken 双型／pure_law 挂钟三态／第 8 检正例＋自报篡改负例／台账三态红＋干净行不红＋并集去重考题钉／甄别正反例／双面 staged＋HEAD authority／candidates 手改自证＋种子漏一观察项）。
- 存量回溯全书逐条定性：登记行 173（=模型书公式现数，扫描器渲现）——enforced 80／pure_law 29（16.8%）／broken 64；每行 note 一句机械依据（自检负例真跑／扫描命中／AST 符号在位），定性依据抽样见批交付报告。定性以机械证据列为准：装配门自检负例（CTX-15/16/03/04/05/09/10/12/07/13＋INT-01）、防漂门 claim-check 七检、铁鸟门网关拒接与真跑负例（ONT 族＋EVI 族）、合拢门四检（RT-02/03/04/05）、誊写门负例（RT-11/12）、意图链门夹具即单测与 intent_events 自检（INT-09..12/21/23/24/25/26）、自检门潮汐负例组（TID/THM/GRA/AUD 族）、提交门（GRA-14）。
- 前置件实测：gates.py 每跑落台账一行（只追加）；第 24 道门进门表后 cli-registry 对齐查绿；pre-commit 快面 bad schema 拒＋单行 revert 指引。
- 防漂门 H-8 真跑：第 8 检合成账本逐条相加＝62、网关 _spent_tokens＝62、自报面 99999 不入账——正例绿；py 侧口径镜与自报面可分辨（负例有牙）。
- C1 夹具 witness 真跑绿：AGT-14 五例（含 C1 两例）34/34 项通过。
- scan 实跑：候选面 173 行全渲（有命中 173——语料含公式级见证面）、借用甄别集 2（AGT-05/08）、种子召回零漏；stats 实跑三态计数如上。

## 三、限度

- 本批不修回溯发现的断链（AGT-05/08 真执法点、CTX-06 摘要卡、CTX-08/INT-02..05/22 无机械面、NPL 判重双钩、RT-01/08 材料侧对表——全部列候办带截止批号，见登记册各 broken 行）。
- runtime-tests 接门表是候办不在本批：全部「执法点在场、钉在门表外」的条目（AGT 族主体／CTX-14/17/18/19/21/22/23/24／BLOB 族等）因此登记 broken-with-note＋deadline=接门批——如实登记，不拔高。
- 聊天口门本环境红（LLM 端点缺席）系环境红非违法红：换有端点环境门可绿，届时对应条目可凭台账重定性升 enforced（改登记必挂裁定）。
- 第 24 道门的「逐门绿」对表只对钉所指的门（数据件 freshness 句）：不要求台账整行全绿——聊天口预存红存在时整行全绿不可达，若按整行全绿判则登记制在本环境永久自锁。
- 台账锚树面在补笔提交（AGENTS/HANDBOOK 重渲）后会暂态过旧一次：下批首跑门红一次、再跑收敛——机械现实的如实申报。
- 本件为待签草稿：签发前，上述口径只在本仓执法登记面生效。

来源：圆桌两轮攻击书与裁决（RED-r1/BLUE-r1/VERDICT-r1 十六击全数吸收 → RED-r2 十四击十三认一降 → VERDICT-r2 终稿）＋用户终裁四件（两批都上、施工序 B→A→口径→预算册、T2 钉时点随 A 批、出冷一期删除与份额双供者）＋施工图 exp-enforce-registry-SPEC.md（含对 T2 的诚实修正申报）＋A 批必修八件清单（蓝队）。
