# 誊写员 v1（口述→草稿→人签落册；处置状态机入册＋材料册规格升格搬家）

本件是裁定叙事的冷档；法源件只留裁定指针。本件已签发。

## 一、立法先行（公式经通道、规格搬法源侧）

- 处置状态机两条经入库通道（intake）入册 roundtrip-closure：RT-11 未签不得炼 `disp.pending(m) ∧ ¬disp.signed(m) → ¬disp.derived(m)`（措辞按解析器子集与符号表点名调整，disp. 前缀避撞 GRA-13 的二元 derived）；RT-12 转移留痕 `disp.move(m, p, d) → logged(disp.record(m, p, d))`（move 记谓词、disp.record 记事件对象，防一符两读）。各带材料断言（M-090／M-091，出处引材料册规格）、见证夹具（RT11/RT12 各三例，正负都要）与词册词条（处置／人签／誊写）。
- 材料册规格升格搬家：原 core/mathematical-model/_material/SCHEMA.md 迁 core/law/material-schema.md（法源侧承重配方：断言 schema、四条硬规矩、处置状态机、消费方、执法范围——执法范围段随迁订正为「存量全有锚、不设永久豁免」）；旧址留一行指针注释，claims.toml 头注同步改指。

## 二、设备契约（铭牌 core/law/device-plates.toml，第一台走铭牌登记门）

- 铭牌按 NPL-01 三格造册：sig（口＝子命令面）、spec（规格＝纯机械誊写）、prov（出处＝本件）；仓内原无设备铭牌载体，本批立最小铭牌件 core/law/device-plates.toml，NPL-02 机械判重口径同口同规格即拒。
- py/transcriber.py 纯机械、不接 LLM：draft 按句切块（。！？；与换行）、编号预填、处置一律预填 pending、terms 对词册（terms.toml）机械切词——长词优先命中记 terms，切不出的残留片段记 unresolved 标待补；草稿逐条带格式 lint（一句一断言）。
- 人点头两步：草稿逐条 resolved = false 出厂，人审改后翻 true，--commit 只收 resolved 条目、落册一律 pending（RT-11 设备面执法：commit 面不产 derived）；转 derived 只走 --sign（必带 --by 签名人、只收 pending→derived、落点公式必须在册）。
- RT-12 设备面执法：每次 --sign 向 core/law/material-events.ndjson 追加 logged 事件（kind 闭集、字段闭集、append-only 哈希链、无时间戳无随机——同一转移在相同账本头下重放字节确定）。

## 三、执法与负例（--check，进 gates 誊写门）

- 铭牌三查：在场、有 transcriber 行、三格齐（NPL-01）。
- 事件链三查：字段闭集／kind 闭集／签名人非空（RT-11）＋prev/hash 逐条重算。
- 账图对账：重放事件对回 claims.toml 现态——经事件转 derived 的断言处置必须与册一致（处置被改而无事件即红）、derived 必有在册落点（RT-12 留痕可重放）。
- 负例夹具三型（内存坏料）：事件体被改一字（hash 重算不符）、无签名人的事件、处置被改而无事件——各证一次红，闸可杀不是自证。

## 四、限度（如实报，不夸口）

- 誊写员执法范围＝经它落册的断言（事件账内可证）；誊写员建成前在册的存量断言（M-001～M-089）不在事件账内，处置改动的检出依赖合拢门（RT-02 derived 必有落点）与覆盖门，不冒称全账可证。
- 切词是机械匹配不是语义分词：命中＝在册词在句中出现（长词优先），残留即待补；判断是人审的事（材料册规格 §四硬规矩之二）。
- rejected 态与 nomenclator 切词器接线候后续批；词册增词走词册门（terms.py）照旧。

来源：2026-10-24 阶段一批 C（ROADMAP §阶段一 C；授权链＝材料册规格（core/law/material-schema.md）＋NPL-01 铭牌制＋本件；签发人与日期见提交信息）。
