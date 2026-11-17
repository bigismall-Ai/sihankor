# 冻笔自动拆批循环（exp-freeze-split）施工任务书

## 落位头

落位：worktree 由派工器从 master 最新建；本批在 rig 内施工，收口提交含批号 freeze-split。微批三局：①机械拆分器＋判据面 ②冻笔拆批循环壳 ③CLI 接线＋渲染＋收口。

## 一句话目标＋裁定原话

一句话：大批判给引擎遇冻笔（空补丁）不再直接停——自动按验收节点拆成微任务流水（机械拆分器零 LLM），逐局施工补丁累积，收官按全节点判卷，判红照旧走既有打回循环。
用户裁定 2026-11-17 原话意旨：「大批的话还是会冻笔，能不能做成自动的循环」＋「同意」；拆分器机械零 LLM 为用户认可方案（验收节点驱动＝仓内「每任务必带验收命令」规矩的自然延伸，非 benchmark 特装）。

## 先读清单

- runtime/bench/runner.py（run_real／run_real_iterative 现役实现——循环壳长在它旁边）
- runtime/bench/bank.toml（册子 [run]——judge_retry_max 先例）
- runtime/bench/cli.py（--judge-retry 先例）
- runtime/tests/test_bench_real.py／test_bench_bank.py（夹具族同源复用）

## 设计（定死，别另起）

1. 判据住册子 bank.toml [run] 三键（缺省＝关，失败关闭）：freeze_split（bool，缺省 false）／freeze_split_unit_nodes（正整数，缺省 3——每微局最多验收节点数）／freeze_split_max_units（正整数，缺省 6——微局数上限）。
2. 机械拆分器 `runtime/bench/splitter.py`：`split_units(nodes, unit_max_nodes, max_units) -> list[list[str]]`——按 unit_max_nodes 顺序切块；块数超 max_units 时把尾差并进末块（块数＝min(ceil(N/unit_max), max_units)）；节点顺序保持；输入空表回空表。纯函数，零 LLM、零私设数字（两参数全由调用方传）。
3. 循环壳 `runtime/bench/runner.py`：`run_real_freeze_split(bank, qid, *, provider, max_tokens, max_rounds, ctx, gate_bridges, judge_retry_max, unit_max_nodes, max_units) -> dict`：
   - 首局＝整批试跑（同 run_real_iterative 首局）；
   - 首局空补丁（冻笔触发）且册子 freeze_split 开 → 机械拆分 fail_to_pass 节点为微任务组，逐局跑 run_real（extra_task 注入分组点名：「【拆批局 i/N】本局只做以下验收节点：…；其余节点由其他拆批局负责，不要越界」），judge 只判本组节点（run_real 加 judge_nodes 形参，None＝全节点照旧——不传时逐字节不变）；
   - 微局补丁非空即 apply 累积进靶场仓（照 iterative 的 apply/--3way/commit 同款机器）；微局空补丁＝本局如实记零产，继续下一局（不中断整条流水）；
   - 全部微局跑完 → 按全节点终判一行（真正的成绩行）；终判 fail → 接既有 judge-retry 尾（失败节点注入重跑，语义与 iterative 全同）；
   - 冻笔未触发（首局有产出或 pass）→ 行为与 run_real_iterative 逐字节等价；
   - 成绩账如实：每个微局一行（带拆批局序号）＋终判一行，append-only 照旧。
4. CLI（runtime/bench/cli.py）：--freeze-split（开关键，缺省取册子）＋--unit-nodes／--max-units（覆盖册子）；照 --judge-retry 同款接法。
5. 判据全住数据件；代码零私设规则；模型书/签名件/法源签核不碰；判卷零 LLM 不涉。

## 考题（先红后绿；骨架布景先行——runtime/tests/test_bench_split.py 已布景全红）

①拆分切块：7 节点 unit=3 → [3,3,1] 三块；顺序保持；空表回空表。
②拆分上限：块数超 max_units → 尾差并进末块（块数＝上限）。
③冻笔触发拆批：首局空补丁 → 微局按序派工、extra_task 带分组点名。
④微局空补丁不中断：某微局零产 → 记零产、继续下局。
⑤累积：微局补丁逐局 apply 进靶场仓（base 逐局增长）。
⑥终判：全节点终判一行落账（微局行不计为最终成绩）。
⑦非冻笔等价：首局 pass 或有产出 → 行为与 iterative 逐字节等价（零拆批）。
⑧失败关闭：册子键缺省/坏形 → 拆批关（不投）。
⑨判据面：bank.toml 三键现读（缺省值如设计）。

## 验收（照抄进报告）

先红后绿摘录（考题文件:行）；`cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests` 全量对照；`env PYTHONPATH=src python3 py/gates.py --face session`（预存红名单如实点名）；AGENTS/HANDBOOK 重渲补笔（最终提交后跑，diff 空校验）。

## 边界

三不：不 push、不合并、不 sign。不碰判卷零 LLM（拆分器机械）；不改 run_real_iterative 既有语义（⑥逐字节等价）；不碰模型书与签名件。commit（--no-verify）按各微局任务书给的说明形。

## 执行受阻协议

你是盲写席：宿主闸挡解释器时绕行 `uv run --no-project --python-preference only-system python3` 优先；不许编造输出；个别命令被挡如实记录改走等效路径。

## 报告格式

①先红后绿摘录（考题文件:行）②改动清单（含数据件）③考题实跑读数 ④验收照抄（含重渲补笔证明）⑤偏差如实 ⑥遗留
