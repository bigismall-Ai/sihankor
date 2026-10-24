# 签核包五件套立制（波及闭包／查重比对／人话 lint／RT 四检入包）

本件是裁定叙事的冷档；法源件只留裁定指针。本件已签发。

## 一、立制（判据住政策件，代码只求值）

- 政策件 core/law/signoff-policy.toml 加 [packet] 段：五件套章节闭集（changes／blast_closure／dedup_scan／gloss_lint／rt_four_check）、包文件字段闭集（五件章节＋policy／tier／disposition／basis／change_detail／identity_table／signals＋双哈希）、basis 摘要键闭集（identities／closure／dedup／lint／rt 五摘要）、包仓路径 store——全部与代码（py/signoff.py 的 PACKET_SECTIONS／PACKET_FIELDS／BASIS_DIGEST_KEYS）双面绑，恰等才肯载，对不上即拒载：改判据必须换政策件，换政策必须再走裁定。
- build_packet 扩成五件套：五件之一·变更清单（原有）；之二·波及闭包——根集＝本批动了「血」的条目（表达式／公理上下文／派生边／身份／公理语句／增删／退档），边集从两份快照声明面拼出，经 tide_poc.affect 求正向消费者传递闭包，纯 gloss／label 改动震不到下游、闭包如实为空；之三·查重比对——对 before 在册面跑双规范形，身份同＝判重、canon 不同而 canon_free 同＝自由变量换名等价疑似（判据同 RUL dedup-and-replace 的两道闸，此处是备签报告不是执法闸）；之四·人话 lint 逐条——对新增／改人话的条目跑 gloss_lint 三前哨；之五·RT 四检——调 rt_check 四检面（RT-02 覆盖／RT-03 无走私／RT-04 回指可解／RT-05 新鲜）对入库后状态出快照。
- intake --write 落盘成功即自动生成该批签核包：写盘前照 before 快照、写盘后照 after 快照，classify 定档（新增条目＝D1，处置 packet＝机器备签、人点头）后落包仓（政策 [packet].store，现行 generated/model/signoff-packets/<fact_id>.json；JSON 排键确定，字节可重放）。

## 二、红线三扩面（包文件四查）

- 包文件自洽四查进核签门：一查字段闭集（多一键少一键即红）；二查五摘要逐项重算（identity_table→identities_digest、波及闭包→closure_digest、查重比对→dedup_digest、人话 lint→lint_digest、RT 四检→rt_digest，另核 identities_stable 与身份对比表）；三查 packet_hash 事件体式重算（policy／tier／disposition／basis／changes 五件）；四查 content_hash 全包重算——篡改包内任一字段，四查必红其一。
- 台账事件 basis 同步扩五摘要键（闭集）；事件体 schema 检查随之收口。事件侧 packet_hash 仍只绑事件体五件（最小事件面），包侧 content_hash 绑全包——事件轻、包重，各有各的哈希。

## 三、限度（如实报，不夸口）

- 包内 RT 四检是「入库后状态」的四检快照，不替代合拢门（rt_check 对已发布索引面执法）。
- D1 packet 收签流（人点头动作的留痕与台账事件）候后续批；本批只落「机器备签」面。
- 查重比对只对 before 在册面报疑似与判重结论；真正的拦截闸仍在 tide_poc.register 两道闸与 intake 干跑（双面拦），包是证据不是闸。

来源：2026-10-24 阶段一批 A（ROADMAP §阶段一 A；授权链＝RUL signoff-d0 起步、本件补全；签发人与日期见提交信息）。
