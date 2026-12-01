# 0-of-131-judge-coverage：首考 0/131——126 份判卷没发生，却被当模型失败记进分母

读数：影响面 131 题／受影响 126 题／真判 0 题／旧口径得分 0.0／新口径 score=null（score_status=insufficient_judge_coverage）

## ② 一句话

2026-12-01 首考 131 题，判卷器把「环境起不来、测试一条没跑」与「测试跑了没过」记成同一类
`not_found`，于是 126 份没发生的判卷全被当模型败局记进分母，出分 0.0——那批分数里
**没有一道读数是「模型没做对」的**，整批作废；治法＝失败分类册＋判卷覆盖率闸，
覆盖率不达阈值不出分（`score=null`）。

## ③ 时间线

- 2026-11-25　SWE-rebench 首考实锤（批㉗病根）：126 份判卷里 99 份因 `EnvironmentNameNotFound`
  测试一条没跑，全被当普通败局记进分母——「判卷没发生」与「题没做对」混成一类。
- 2026-11-25　批㉛追加机器故障类（`machine`）＝docker 没执行成／容器死了／节点被杀；
  批㉝补安静模式与前置步失败两处出带标签的成绩行。分类面成形，但**分母口径未变**——
  环境类仍以「没通过」的样子进分母。
- 2026-12-01　首考 0/131 实锤（批㉞病根）：126 份判卷环境起不来、测试一条没跑，
  却被当模型失败记进分母，那批分数**作废**。
- 2026-12-01 14:47　治法落盘（提交 `d09f9ee`「feat: judge-coverage 覆盖率不足不出分
  （覆盖率闸）」，5 件：`runtime/bench/failure-class.toml`＋`judge.py`＋`runner.py`＋
  `runtime/tests/test_bench_bank.py`＋`runtime/tests/test_judge_coverage_gate.py`）。
- 2026-12-01　回归绿：九组考题（`runtime/tests/test_judge_coverage_gate.py`，+460 行）。

## ④ 根因链

1. 现象：131 题出分 0.0，失败面整齐得像「模型全错」。
2. 因为：判卷结果只有一个 `not_found` 出口——环境名不在（`EnvironmentNameNotFound`）、
   装包失败、收集崩、容器被杀，真判与「没跑起来」都落进同一个类。
3. 因为：**失败分类册**（`runtime/bench/failure-class.toml`）在那时还没有「算不算验收节点
   没过」这一列（`counts_as_failed`）——没有机械判据说清「这一格是不是模型的锅」。
4. 因为：成绩账只有成绩行，没有**覆盖行**——事后无法机械复算「131 题里到底几题真跑了测试」，
   分数一旦出错的分母就无从证伪。
5. 因为：**没有覆盖率闸**——出分不检查覆盖率，判卷没发生照样出分。
6. 根因（判据缺件）：判卷面缺两张纸——**分类册缺 `counts_as_failed` 列**（分母口径无判据）、
   **覆盖账与覆盖率闸不存在**（出分前无「跑到了没有」的机械读数）。

## ⑤ 判据落点

- 分类册（判据）：`runtime/bench/failure-class.toml`
  - `[classes].names`＝`env｜collect｜judged｜not_found｜machine`（闭集，现读）；
  - `[classes].counts_as_failed`＝`env=false｜collect=false｜machine=false｜judged=true｜not_found=true`
    ——「判卷没发生」不计「验收节点没过」；
  - `[classes].ran`＝`judged`（节点真跑到＝真判）；`[classes].catch_all`＝`not_found`；
  - `[pattern]` 段＝形制判据（按输出形状判，不靠 reason 文本反推；结构优先）。
- 覆盖闸（判据）：`runtime/bench/failure-class.toml` 的 `[coverage]` 段
  - `min_ratio = 1.0`（官方成绩必须全覆盖；阈值现读，码里零字面量）；
  - `names`＝`judged｜empty_patch｜patch_error｜environment_error｜machine_error｜not_run｜unknown`；
  - `counts_as_judged`＝只有 `judged=true`（分子＝真判）；
  - `from_failure_class`／`structural`＝失败分类与结构化前置事实→覆盖类别的映射（现读）。
- 执法面：`runtime/bench/runner.py`
  - 写成绩行时**同时**写一条覆盖行（`judge-coverage.ndjson`，只追加，结构化写类别）；
  - `judge_coverage()`＝按 `score_ref`（成绩行内容寻址）把成绩行与覆盖行对表，算
    `total/judged/ratio/by_class/threshold/valid`；
  - `replay_score()`＝覆盖率不达阈值 ⇒ `score=null`＋`score_status="insufficient_judge_coverage"`
    （保留 `total/passed/failed` 供诊断）。
- 失败关闭：覆盖账缺失／坏 JSON／重复 `score_ref`／越闭集 ⇒ 覆盖率无效 ⇒ 不准出分
  （不许静默回退旧口径）。

## ⑥ 回归考题

考题件：`runtime/tests/test_judge_coverage_gate.py`（九组，460 行，零真模型调用）。
跑法：`cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests -p 'test_judge_coverage_gate.py'`

1. 全 judged：ratio=1.0、valid=true、score 正常出分（正例可绿）。
2. 环境错误／机器故障／收集崩：valid=false、score=null，分类计数正确（负例红得起来）。
3. 空补丁／补丁抽不出／补丁打不上：不得计 judged。
4. 旧成绩无覆盖账：覆盖率 unknown、score=null（旧臂安全收紧）。
5. 混合行：judged/total 机械可复算，阈值现读法源。
6. 坏覆盖账／重复冲突 `score_ref`／越闭集：失败关闭。
7. 生产路径：真造一次判卷结果并落成绩＋覆盖账，重放读数一致。
8. 不覆盖生产 `bank.toml`／679 登记册；旧字段不变。
9. 阈值现读法源：改册子即改行为（码里零阈值字面量）。

## ⑦ 复现

不可复现（原样重跑旧口径已不可得——那批分数已作废，旧臂不重放）。**机械复现路径**（现法，
反着走一遍即可见闸在位）：

```bash
cd runtime
# ① 造一行「真判」的覆盖行 ＋ 一行成绩行 ⇒ 覆盖率 1.0 → 出分
# ② 把覆盖行改成 environment_error ⇒ 覆盖率 0.0 → score=null、score_status=insufficient_judge_coverage
# ③ 删覆盖账（留成绩行）⇒ 覆盖率 unknown → 旧臂也不出分（安全收紧）
PYTHONPATH=.. python3 -m unittest discover -s tests -p 'test_judge_coverage_gate.py' -v
```

预期读数（现法）：九组全绿；覆盖率不足时 `score` 为 `null` 而不是 `0.0`——**`0.0` 与
`null` 的区别就是这次事故的全部要害**：`0.0` 说「模型全错」，`null` 说「这次没测成」。

## ⑧ 遗留

- 覆盖账按 `score_ref` 内容寻址对表：同一份内容重复写两行成绩会撞 `score_ref`（失败关闭，
  不静默取其一）——属有意设计，非遗留。
- 旧目录（无覆盖账的历史成绩）一律不出分（有意安全收紧）：旧分数要出，须补覆盖行或重跑。
- `min_ratio = 1.0` 意味着 Partial 实验也不出正式分；分档阈值待实况校准（沿用分类册
  「未校准 v1」的纪律，值住册子不改码）。

## ⑨ 禁止复发

- **判卷覆盖率闸**（`runtime/bench/runner.py` 的 `judge_coverage()`＋`replay_score()`）：
  覆盖率不达阈值 ⇒ `score=null`，不许出「0.0」这种读数。
- **失败分类册**（`runtime/bench/failure-class.toml`）：`env/collect/machine` 三类
  `counts_as_failed=false`——「判卷没发生」不许记成「验收节点没过」。
- **覆盖账**（`judge-coverage.ndjson`，只追加）：每次写成绩行必须同时写覆盖行，
  类别结构化现写，不靠 reason 文本反推。
- **门**：考题件九组（`runtime/tests/test_judge_coverage_gate.py`）随批跑；分类册与覆盖闸
  的越集／坏行一律失败关闭，不静默兜底。
