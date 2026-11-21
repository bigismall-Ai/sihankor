# 健康指标面立法（health-law）（待签）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、裁定对象

立「健康指标面」为进化引擎轮 2：core/law/health-policy.toml（判据件：指标闭集五项／源口径／基线段／重冻纪律／漂移阈）＋ core/law/health-refreeze.ndjson（重冻记录，只追加）＋ py/health.py（执法面）。

## 二、要点

- 指标闭集五项全部现算零手抄：yellow_count＝模型覆盖册 provisional 黄牌现数／broken_count＝执法登记册 broken 断链现数／lesion_open＝病灶台账人报行 open 现数／gate_red_drift＝门禁红名单相对基线差集现数／ruling_backlog＝数模升级清单现数。
- 基线锚法源侧：基线值＋源文件 sha256 指纹——源文件变→指纹失配→报「基线过期须重冻」，不当漂移误报（辩论 v2 修订：基线锚法源侧）。
- 漂移只报劣化（≥ warn_delta 即报，改善方向不报）；报警出口＝病灶候选（只产候选件＋人确认命令，人跑确认命令才经病灶台账人报口入账成 open——闸①纪律：机器判断不得扩大闸①；auto_write=false）。
- 重冻两段式：dry-run 产待签件→人签 signed_by/signed_at→--signed 校验→落段＋记重冻记录旧值；**机器永不自冻**（第五闸并入）。

## 三、人签面

- 待签。授权链：用户裁定令（2026-11-20「派多轮 mcode cli 进行优化推进」）＋辩论裁决 v2（基线锚法源侧＋重冻人签两条反方修正采纳）。

来源：进化引擎五轮施工链轮 2（tb-…087e90f7）＋辩论裁决 VERDICT v2＋health-policy.toml 来历注（2026-11-20）。
