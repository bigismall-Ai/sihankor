# 意图模型首批入库

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、判定

- 在 core/mathematical-model/intent.toml 新建意图识别模型书；首批六条 INT-01～INT-06 全部经 py/intake.py 通道（草稿→干跑→--write）落盘，无手写条目。
- 法源为 research/INTENT-MODEL.md 的十原语＋三导出；本批只收解析器能表达的判据与包线，理论全量不入册。
- 每条都落三件：模型书公式、材料断言（claims.toml 的 M-xxx）、见证夹具（py/witness/INT-xx.toml）；覆盖门禁报「未覆盖新增 0」。
- 公理上下文一律指 AX-CANON-SUBSET：这六条都在解析器子集内；意图模型尚无专属公理，另立须走公理册，不在本批。
- 编号前缀 INT 已登入入库通道的书单；此后意图公式只能经通道入册。

## 二、命名避撞

- 符号一律加 intent. 前缀：点号解析器已支持，与既有论域记号 I（基础件集）、M（材料断言集）、T 及裸名 C／K／H 等完全隔开。
- 新增符号表 17 行：13 个套用符号（其中 4 个谓词：backtrack／ask／flag／equiv）＋4 个零元常量（N_max／C／kappa／eps）。
- 新增行全部 status=proposed、type 留空；元数照调用点实记，不编类型。
- intent.ask（INT-04）与 intent.equiv（INT-06）有左侧出现位，记 defined；其余记 primitive。
- 词册补六条：意图、承诺强度、回退、问策、知识覆盖、可识别；全 proposed，锚点写公开谱系（BDI、回溯、查询策略、可辨识性）或说明近似。

## 三、未入册的条目与原因

- B1（概率归一，⊥ 计入）：需要求和与概率测度，现有解析器只有一阶项与命题，写不了。
- B2（迁移只在合法图边上）：需要图关系与支撑概念，解析器无「支撑」算子。
- B6／C2 的输出分布一半：需要 Δ(I′×S) 这类分布记号；本批只入「弥散越阈即标记」一支（INT-05）。
- B8（一切迁移与 κ 变更入账可重放）：时序与账本事件，属运行时性质，不是一阶公式。
- M1（⊥ 质量与 Ev_mis 趋势告警）：跨时刻趋势比较，属属性监控，解析器无时序算子。
- Φ 与 Q 的滤波三行、Ev 两把尺的定义式：含条件分布、边缘化与求和，候分布／求和语法扩展。
- B4 入册为示意式（cov(K,d)=0 → state≠C），未写全 D_key 全称；关键维集是声明参数，候补全称版。
- 处理办法：以上一律候语法扩展（求和、时序、分布记号）后另批入册；本批不写近似式充数。

## 四、通道与门禁的实际操作

- intake 通道本轮暴露两处表达缺口，如实申报：夹具写不出量词域（INT-06 的 pi 有限域由落盘后补齐）；带点常量作自由变量时，未加引号的 TOML 键会被读成嵌套表，夹具逐处改为带引号键。公式文本与派生身份不受影响。
- 见证门原先只跑 py/witness/comp.toml，通道按公式新写的夹具不会被任何门执行；本批把默认面扩到整个 py/witness 目录，并加跨文件夹具 id 查重——是收紧，不是放宽。
- 自测的「每条期望取反必红」对本批 18 条夹具逐本跑过，期望值都承重。
- 总览视图的书单补入 intent 并重渲；自检的正脸随本次提交重渲后复核。
- 本轮十道门 10/10 绿（自检里的「正脸与已提交版一致」在提交后复核通过）。

## 五、后果与候办

- B3、B4、B5、B7、C1″ 与 C2 的一支自此有机器可查的公式、材料锚与见证；意图理论其余部分仍只活在材料件里。
- 候办：意图专属公理（若确要）；B4 全称版；B1／B2／B8／M1 与 Φ／Q／Ev 的语法扩展；入库通道补「夹具写域」与「带点键」两项。
- 语义身份由规范文本＋公理上下文派生：日后改这六条式子即换指纹，须走 rebase 申报。

## 附件 A · 首批六条

INT-01  包线 B5  历史投射基数上界  count(intent.hist.project(h, task)) ≤ intent.N_max  si:55dc100e9d8ce822
INT-02  包线 B4  覆盖缺失不确认  intent.cov(K, d) = 0 → intent.state(x) ≠ intent.C  si:c66d051f33f07d0f
INT-03  包线 B3  回退闸  intent.backtrack(s) → intent.ev_ret(s) ≥ intent.theta(intent.kappa)  si:69383c92a53c2b20
INT-04  包线 B7  问策划算  intent.ask(q) ⟺ intent.eig(q) > intent.cost(q)  si:2d6af243f2ca5a2e
INT-05  判据 C2  弥散标记  intent.entropy(o) > intent.eps → intent.flag(unknown)  si:357ae14f53243f46
INT-06  判据 C1″  轨迹等价  intent.equiv(i1, i2) ⟺ ∀ pi . intent.trace(pi, i1) = intent.trace(pi, i2)  si:b6519d33620c4026

来源：2026-10-22 用户裁定（意图模型首批入库，经 intake 通道）
