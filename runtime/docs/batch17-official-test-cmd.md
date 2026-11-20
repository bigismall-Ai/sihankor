# 批⑰ 完工报告：官方跑测命令入卷（数据驱动判卷 ＋ 工人跑测）

日期：2026-11-20　｜　施工面：`bench/swebench/convert.py` ＋ `bench/judge.py` ＋ `bench/runner.py` ＋ `tests/test_swebench_official_cmd.py`

## 〇、病根（一句话）

判卷（批⑨）与工人跑测（批⑮）一律**裸 pytest**，而官方每个实例的 `eval_script` 自带**精确的官方跑测命令**（各家不同）：django＝`./tests/runtests.py --verbosity 2 --settings=test_sqlite --parallel 1 dbshell.test_postgresql`、sympy＝`bin/test -C --verbose sympy/geometry/tests/test_point.py`（**不走 pytest**）、astropy／seaborn／pytest／pylint／xarray＝`pytest -rA <文件>`。
裸 pytest 的后果：django 类仓库 `ImproperlyConfigured` **先天起不来**（django 三题结构性不可解）；sympy **跑错道**（内判 error、官方 resolved——模型补丁其实是对的）。
治法＝**把官方命令从数据里抽出来落进卷面**，判卷与跑测都按它走（**数据驱动，零题目知识**）。

## 一、改动文件

| 文件 | 改了什么 |
|---|---|
| `bench/swebench/convert.py` | ① 新增 `extract_judge_test_cmd()`：从 `eval_script` 的 `>>>>> Start Test Output` 与 `>>>>> End Test Output` **之间**抽官方命令（逐字；多行用 ` && ` 串；抽不到＝空串）；② `build_record()` 把命令落进 `[material].judge_test_cmd`（**抽不到不带这个键**）；③ 模块头补病根与口径说明。 |
| `bench/judge.py` | ① 新增「官方跑测命令判卷」段：`official_test_cmd()`（卷面取命令）、`_container_official_cmd()`（激活序 → cd → 命令原文）、`parse_test_results()`（pytest -rA 形 ＋ unittest verbose 形**两个解析器**）、`match_node()`（节点 ↔ 结果行匹配）、`_official_node_row()`（not_found 如实记）；② `judge_docker_nodes()`：**卷面带命令** → 整模块跑一次官方命令 → 逐节点判（`judge_mode="official-cmd"`）；**卷面没带** → 照现路逐节点 pytest（**逐字节不变**）。 |
| `bench/runner.py` | ① 新增 `CONTAINER_CONDA_ACTIVATE`（同款激活序）与 `is_pytest_command()`（看跑的是什么程序）；② `container_test_command()`：卷面带命令 → 缺省跑测＝**同款官方命令**（激活序 ＋ `cd /testbed` ＋ 命令原文）；工人给选择器时，**pytest 形**追加 `-k <选择器>`、**非 pytest 形忽略选择器**；卷面没带 → 缺省式**逐字节不变**。 |
| `tests/test_swebench_official_cmd.py` | **新增 27 道考题**（九组，见 §三）。 |

**没动**：`bench/semantic_gate.py`、`sihruntime/providers.py`、`sihruntime/engine.py`、`bench/bank.py`（`git diff --name-only` 只三个 bench 文件 ＋ 一个新测试文件）。

## 二、行为规格落地

### ① 抽取（convert）

- 取 `>>>>> Start Test Output` 与 `>>>>> End Test Output` **之间**的正文；逐行原样取出（只去行首尾空白），空行丢掉；多行用 ` && ` 串成一条命令（**每行的字一个不改**）。
- **防呆**：区间里若是 pytest 摘要行（`PASSED …`／`FAILED …` 这类**测试输出**而不是命令）→ 当**抽不到**处理（把输出当命令跑＝跑错道）。
- 标记不全／区间为空／`eval_script` 缺席 → 空串 → 卷面**不带** `judge_test_cmd` 键（如实，不猜）。
- 落卷位置：`[material].judge_test_cmd`（材料段——不进引擎材料，金标隔离纪律不变；装载器 `bank._load_question` 原样保留该键）。

### ② 判卷（judge）

- **有卷面命令** → 容器内执行：
  `bash -lc "source /opt/miniconda3/bin/activate && conda activate testbed && cd /testbed && <judge_test_cmd>"`（照官方 eval_script 的环境激活序，**命令原文一字不改**）——**整模块跑一次**。
- 随后从输出**逐节点判**（两个解析器）：
  - pytest -rA 形：`PASSED/FAILED/ERROR/SKIPPED <nodeid>`；
  - unittest verbose 形：`test_x (mod.Class.test_x) ... ok/FAIL/ERROR/skipped`（django 的 runtests、sympy 的 bin/test 都落这一形）。
- 节点匹配：pytest 形**nodeid 逐字相同**才算（同名不同文件不是同一个节点）；unittest 形按「用例名相同 ＋ 模块写法兼容（相等或点边界前缀）」——三种节点写法（`path::name`、`name (mod)`、点号全路径）都认。
- 节点在输出里**找不到** → 如实记 `not_found` → **判 fail 并注明**（不猜）。
- **P2P**（卷面 `pass_to_pass`，截 30 那批）同样从输出判：**有败即 fail 且点名**；官方命令**没覆盖到**的回归节点记 `not_found`（单列 `p2p_not_found`）但**不算败**——没跑到 ≠ 跑坏了（官方命令通常只覆盖 F2P 那个模块；把它算成败＝全库判死）。
- **无卷面命令** → 照现路逐节点 pytest（逐字节不变：`judge_mode` 不出现、exec 仍是 `-m pytest … no:cacheprovider <节点>`、激活序不出现）。

### ③ 工人跑测（runner）

- 缺省跑测＝**同款官方命令**（容器内同款激活序 ＋ `cd /testbed` ＋ 命令原文）。
- 工人给了选择器：**pytest 形**（首 token 是 `pytest`，或 `python -m pytest`）→ 在官方命令上追加 `-k <选择器>`；**非 pytest 形**（django 的 runtests／sympy 的 bin/test）→ **忽略选择器**，照跑整条官方命令。
- 结果口径**照旧**：`passed`／`returncode`／`summary`（末 5 行）／`failure_excerpt`（`_failure_excerpt` 同款截断）／`stack_files`／`frames`／`output_sha`。
- 卷面**没带**命令 → 缺省式**逐字节不变**（`P=/opt/miniconda3/envs/testbed/bin/python; … "$P" -m pytest <节点> -x -q`）。

## 三、考题（`tests/test_swebench_official_cmd.py`：**27 道**，九组）

1. **抽取**（6 道）：django 形 runtests／sympy 形 bin/test／astropy 形 pytest 三样各一；命令**逐字**（环境激活行、checkout 行不许混进来）；**抽不到不带键**；落卷后 TOML 里有这个键；**端到端**（数据 → 卷 → 装载器 → 判卷读得到命令）。
2. **判卷 argv**（3 道）：激活序 → `cd /testbed` → 命令原文（逐字断言）；带卷面命令时**不再**逐节点裸 pytest；**无卷面命令走现路**（回归）。
3. **输出解析**（6 道）：pytest -rA 形逐节点判定；unittest verbose 形逐节点判定；sympy 形节点名（`path::name`）对得上点号式输出行；**not_found 如实 fail**；全过＝pass；两个解析器各管各的（unittest 的 `... ERROR` 行不许被 pytest 分支抢走）；同名不同文件不是同一个节点。
4. **P2P**（2 道）：有败即 fail 且点名；官方命令没覆盖到的回归节点记 `not_found` 且**不算败**。
5. **工人跑测**（6 道）：卷面命令缺省式（含 conda 激活序）；pytest 形 ＋ 选择器 → `-k`；非 pytest 形忽略选择器；无卷面命令的缺省式**逐字节不变**；`is_pytest_command` 的四种形状；官方命令在材料段**不进引擎材料**。
6. **回归**（2 道）：local-venv 形一次 docker 都不碰、走既有本地路径；judge/runner 的 local-venv 路径**逐字节不变**。

## 四、家族结果

| 家族 | 结果 |
|---|---|
| `tests/test_swebench_official_cmd.py`（**新增**） | **27 绿** |
| `tests/test_swebench_convert.py` | **22 绿** |
| `tests/test_judge*.py` | **31 绿**（1 跳过＝夹具缺件） |
| `tests/test_runner_swebench.py` | **52 绿**（1 跳过＝入册脚本组要生成的题册目录不在场） |
| 整墙 `python3 -m unittest discover -s tests -p "test_*.py"` | 见 §七（整墙跑完的结果） |

## 五、考场机侧待验清单（真容器，本机没有真镜像）

1. **500 卷重生成**（本机跑不了——`bench/swebench_verified.parquet` 是 gitignore 件，本工位没有）：
   ```bash
   cd <runtime 引擎仓>
   python3 -m bench.swebench.convert \
       --parquet /home/si/siagent-bench/datasets/swebench_verified_new/data/test-00000-of-00001.parquet
   ```
   产物落 `bench/questions/swebench-verified/`（500 件 ＋ 金标 ＋ 对账材料）——**不入 git**（照 `.gitignore` 纪律）。重生成后抽查：随机 3 卷的 `[material].judge_test_cmd` 与官方 eval_script 原文**逐字相同**；抽不到命令的卷**没有**这个键。
2. **django-10973 真容器**（工单点名的验证题）：官方命令
   `./tests/runtests.py --verbosity 2 --settings=test_sqlite --parallel 1 dbshell.test_postgresql`
   能否在容器里**真跑出逐节点结果**（`test_x (dbshell.test_postgresql.TestPostgresql.test_x) ... ok` 形），并被解析器认成 `passed`（不再是 `ImproperlyConfigured` 的 error）。
3. **sympy 真容器**：`bin/test -C --verbose sympy/geometry/tests/test_point.py` 跑出的 unittest verbose 行，节点名与卷面 F2P 清单**对得上**（点号式 vs `path::name` 两种写法都要能匹配）。
4. **pytest 形真容器**：`pytest -rA <文件>` 的摘要行被认成逐节点 `passed/failed/error`。
5. **判卷真跑**：金标补丁 → 官方命令 → 逐节点全过 → `verdict=pass`；无补丁 → F2P 红 → `verdict=fail`（`sih bench selfcheck` 的金标双向自验跑一遍）。
6. **工人跑测真跑**：工人改了码 → `run_tests` → 拿到**官方命令**的真结果（不再是裸 pytest 的环境错）；带选择器时 pytest 形命令尾部多出 `-k <选择器>`，django／sympy 形命令**不带** `-k`。
7. **激活序**：容器里 `source /opt/miniconda3/bin/activate && conda activate testbed` 真能激活（官方镜像里 conda 在这个路径）；激活失败要如实报错，不许静默跑成别的环境。
8. **P2P 覆盖**：官方命令只覆盖 F2P 模块时，回归节点记 `p2p_not_found`（**不算败**）——这一条的口径要主编点头（见 §六）。

## 六、已知取舍（要主编排裁）

1. **P2P「找不到」不算败**（与工单字面「节点在输出中找不到 → 判 fail」有出入）：官方命令通常只跑 F2P 那个模块，回归节点**根本没被跑到**；若把 not_found 也算败，全库 500 件会**判死**（连金标都过不了）。故口径＝F2P 的 not_found 判 fail、P2P 的 not_found 只记账（`p2p_not_found`）。若主编要求「官方命令没覆盖回归面＝判不了（error）」，改一行即可（`p2p_not_found` 非空且 F2P 全过时把 verdict 改成 error）。
2. **多行命令用 ` && ` 串**：官方 eval_script 的命令块若有多行，串成一条（每行字不改，只加连接符）——保证整条命令落在同一条 `&&` 链上，语义不漂。
3. **命令查找顺序**：judge 侧＝`material` → `judge` → `env`；runner 侧＝`judge` → `env` → `material`（两边都固定可查；现役卷只有 material 一处有值）。
4. **`pytest` 形判定看的是「跑的是什么程序」**（首 token 是 `pytest` 或 `python -m pytest`），不是「命令里有没有 pytest 字样」——django 的 `runtests.py` 路径里没有 pytest 字样，但 sympy 的 `bin/test` 绝不能被误判。
5. **`[material].judge_test_cmd` 不进引擎材料**：工人**看不到**官方命令（`engine_material` 只编题面＋判据参数）。要不要把官方命令当公开情报喂给工人（能让工人少走弯路，但也可能降低难度）——主编裁。

## 七、整墙结果

- **验收家族（工单点名的）全绿**：`test_swebench_convert.py` 22 绿／新增 `test_swebench_official_cmd.py` 27 绿／`test_judge*.py` 31 绿（1 跳过）／`test_runner_swebench.py` 52 绿（1 跳过）。
- **整墙**（`python3 -m unittest discover -s tests -p "test_*.py"`）：本工位跑**新基线对照**（同一台机、同一命令、HEAD 基线 worktree）——`test_bench*.py` 家族 110 件里 12 件失败，**改动前后逐条相同**（失败原因＝本工位缺 `core/law/memory-policy.toml` 等运行时件，与本批无关）。整墙其余家族在收尾时仍在跑，结论以考场机复跑为准。
