# 铁鸟先立法（组件层缺口两条＋证据族三条＋设备铭牌预登）

本件是裁定叙事的冷档；法源件只留裁定指针。本件已签发。

## 一、铁鸟立法盘点（已有法照用，缺口只补两条）

- 已有法清单（够用即不重复立）——设备按铭牌注册：NPL-01（铭牌三格）／NPL-02（机械判重）／NPL-04（合法共存）＋ONT-01（基础件带口）＋ONT-12（无输入即效应）；组件按法源装配：ONT-02（设备不认兄弟）／ONT-03（总台独拼）／ONT-04（口对不上不接）／ONT-10（组件三件齐）／ONT-11（内部只搬信息）／ONT-15（计划排的都是设备）／ONT-16（参数即规格非空）／ONT-17（验收即挂门）；纯性传播：THM-04（组件纯 ⟺ 每台设备纯，传播律已立、pure 正式定义仍候办）；事件照账本：GRA-02（血缘出自账本）／GRA-03（不存倒表）／TID-03／TID-04（涨落各记账）。
- 缺口一（网关执行必入账）：GRA-02 只立「血缘从账本折出」，未立「调用必入账」之约；TID-03 只盖潮汐步且只记出口值。补 ONT-22 执行必入账（M-098）：exec(c) → ∀ d . d ∈ plan.of(c) → dev.record(d, hash(consumed(d)), hash(out(d))) ∈ L（锚 AX-PAIRING／AX-HASH，派生自 ONT-03）——总台每跑一次组件，计划内每台设备的调用各记一条、进出口哈希齐。
- 缺口二（验收不过不通过）：ONT-17 只立「挂门」，未立「门判不过之果」。补 ONT-23 验收不过不通过（M-099）：passed(c) → verdict(gate(c)) = pass（锚 AX-CANON-SUBSET，派生自 ONT-17）——判值口径同证据三值常量，fail 与 unknown 皆不得通过。

## 二、证据族搬家（自预研件 §2.6，参考件非法源）

- 来历与红线：来历件为工作区预研件 agent-framework/ARCHITECTURE_AXIOMS.md §2.6（未随本仓入 git）——只作来历与参照，不作法源、不抄文本；判据改写成解析器子集口径，全部经 py/intake.py 通道入册（草稿→干跑→--write），一条一 claim 一见证。
- 新建模型书 core/mathematical-model/evidence.toml（[model] name = "evidence"＋符号约定：pass／fail／unknown＝三值常量、以裸名出现；ev(x, claim)＝证据 x 对断言 claim 的判值；refs(x)＝x 持有的引用集）；编号前缀 EVI 登入 intake BOOK——此后证据公式只能经通道入册。
- EVI-01 证据三值（M-095）：ev(x, claim) = pass ∨ ev(x, claim) = fail ∨ ev(x, claim) = unknown——集合记号 {…} 不在解析器子集内，落成三值判定式；锚 AX-PAIRING／AX-HASH。
- EVI-02 生产者不得自证（M-096）：producer(e) ≠ owner(claim) ∧ producer(e) ≠ executor(claim)——∉ 集合记号照子集改写成两支不等式；锚同上。
- EVI-03 状态只存引用（M-097）：evidence(state(x)) ⊆ refs(x)——证据不在状态正文里，只存引用；锚同上。
- 词册盘点：证据、见证原皆不在册，补两条（evidence＝公开术语证据；witness＝形式验证里的见证／证书锚）；符号表新增 10 行——证据族 6（ev／producer／owner／executor／evidence／refs）＋铁鸟运行时 4（exec／dev.record／passed／verdict），全 proposed、type 留空。
- 视图模板 core/law/view-template.toml 加书节 book-evidence「证据族（怎么判、谁来出、存什么）」——模板改动走本裁定、不走改码，加载即验照旧失败关闭。

## 三、铁鸟设备铭牌预登（NPL-01 三格，七件）

- 照阶段一 transcriber 的登记格式，铁鸟最小设备族预登 core/law/device-plates.toml，prov 一律指本件：open_file（效应：按路径把文件打开成可读字节源）、read_bytes（效应：从字节源读原始字节）、normalize_text（归一：原始字节归一成规范文本，照 ONT-20 幂等）、search_keyword（计算：文本里找关键词）、clock_pair（效应：一次读本地钟与原子钟并归一对齐）、diff_time（计算：两次钟读数求差）、threshold_gate（计算：数值过不过阈值，判值口径同证据三值常量）。
- find_card 不入铭牌：组件级东西不走铭牌登记门（铭牌只收设备与基础件），find_card 作为组件按 ONT-10 三件齐装配——「组件不入铭牌」自此成例。
- NPL-02 判重口径照旧：同口同规格登记即拒；七件 sig 互异、与 transcriber 铭牌互异，机械可查。

## 四、通道、门禁与限度

- 五条新法（EVI-01～03、ONT-22～23）全部经通道入册，各带材料断言（M-095～M-099）与见证夹具；签核包自动产出（档 D1、处置 packet，五件套各一）。通道写夹具只支持标量值，量词域与集合值照 INT 批先例落盘后补（ONT-22 补 d 域与设备表／账本清单，EVI-03 补引用集数组）。
- 本批两笔提交：前笔＝证据族三条＋建书＋BOOK＋词册＋符号表＋视图书节；本笔＝缺口两条＋铭牌预登＋本件＋ROADMAP／BACKLOG 对表。两笔各自重渲正脸、门禁十三道全绿（正脸一致性项以提交后复核为准）。
- 存量公式零指纹漂移：identities.tsv 只新增五行（EVI 三行＋ONT 两行），replay 全量对上（公式 87→92 条，只新增）。
- 限度如实报：本批只立法不造器——铁鸟环境（设备实现、网关执行、事件照潮汐入账的地面联试）候下一批；verdict 的判值内部逻辑与 dev.record 的账本写入面都在式子语言外，运行时不变量候铁鸟实测对表；pure(x) 正式定义仍候办（THM-04 传播律先行，铁鸟够用）。

来源：2026-10-24 阶段三第 1 条（ROADMAP §阶段三；来历件＝预研件 §2.6 非法源；签发人与日期见提交信息）。
