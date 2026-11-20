# 批⑲丙 完工报告：官方环境前置入卷（判卷环境 ≠ 官方环境，django 111/500 受影响）

日期：2026-11-20　｜　施工面：`bench/swebench/convert.py` ＋ `bench/judge.py` ＋ `bench/runner.py` ＋ `tests/test_swebench_env_prelude.py`

## 〇、病根（一句话）

官方 `eval_script` **不只有测试命令**，还有一段**环境前置**。django-10973 复演铁证：

```bash
sed -i '/en_US.UTF-8/s/^# //g' /etc/locale.gen && locale-gen
export LANG=en_US.UTF-8
export LANGUAGE=en_US:en
export LC_ALL=en_US.UTF-8
```

我们的判卷（批⑰ 起）**只跑测试命令、没复现前置** → 容器里 locale 是 ascii →
`UnicodeEncodeError: 'ascii' codec can't encode '\xf4'`——**非 ASCII 场景的 F2P 先天起不来**
（与补丁对错无关）。全量 500 道：`git status` 前带 locale 行的 **111/500（全部 django）**、
带 export 行的 **113/500**——全量都得补这层。

## 一、改动点

| 文件 | 改了什么 |
|---|---|
| `bench/swebench/convert.py` | ① 新增 `extract_env_prelude()`：从 `eval_script` 的「脚本开头 → 首条 `^git (status\|show\|diff)` 行**之前**」按**词形白名单**留行 → ` && ` 串成**一条**前置串；② `build_record()` 把它落进 `[material].judge_env_prelude`（**抽不到不带这个键**——fail-safe，运行时走现路逐字节不变）；③ 模块头补病根与口径说明。 |
| `bench/judge.py` | ① 新增 `JUDGE_ENV_PRELUDE_KEY` ＋ `env_prelude()`（卷面取前置；查找顺序 material → judge → env）；② `_container_official_cmd()` 增 `prelude` 形参：**带前置** → `<前置> && <命令原文>`（前置自带激活序与 cd，**不再另拼**激活段）；**没带** → 照现路（逐字节不变）；③ `_judge_docker_by_official_cmd()`／`judge_docker_nodes()`／`_docker_run_node()`／`_container_pytest_cmd()` 逐层带上前置；④ 判卷结果加 `env_prelude` 字段（记账）。 |
| `bench/runner.py` | ① 新增 `JUDGE_ENV_PRELUDE_KEY`；② `container_test_command()`：卷面带前置 → 工人缺省命令＝`<前置> && <命令>`（官方命令形与缺省逐节点 pytest 形**都带**）；`-k` 消毒逻辑（批⑲乙）**一字未动**；卷面没带 → 逐字节不变。 |
| `tests/test_swebench_env_prelude.py` | **新增 25 道考题**（三组，见 §三）。 |

**没动**：`bench/semantic_gate.py`、`sihruntime/providers.py`、`sihruntime/engine.py`、`bench/bank.py`
（`git diff --name-only` 只有三个 bench 文件 ＋ 一个新测试文件）。

## 二、口径（逐条）

### ① 抽取（convert）——**零题目知识，纯词形白名单**

- 取「脚本开头 → 首条 `^git (status|show|diff)` 行**之前**」的行（那行往后是 harness 的
  版本控制步，不再是环境前置）。
- 按**词形白名单**留行（只看行首词形，**不认任何仓名／实例名／题目内容**）：
  `^source .*activate` ／ `^conda activate ` ／ `^cd ` ／ `^sed .*locale` ／ `^locale-gen` ／
  `^export ` ／ `^git config .*safe.directory`。
- 注释行、空行、其余 harness 步（`pip install`／`git status`／`git checkout`／`git diff`…）
  **一律丢**。
- 留下的行用 ` && ` 串成**一条**前置串（行内字一个不改，只加连接符）。
- 一行都不留 → **空串** → 卷面**不带** `judge_env_prelude` 键（fail-safe：运行时走现路，
  **逐字节不变**）。

### ② 判卷（judge）

- 卷面带前置 → 容器内整条＝`bash -lc "<前置> && <judge_test_cmd>"`（**前置自带激活序与 cd，
  不再另拼** `_container_official_cmd` 的激活段——不重复激活、不重复 `cd`）。
- 卷面**没带** → 照现路：`source … && conda activate testbed && cd /testbed && <命令>`
  （**逐字节不变**）。
- 逐节点路（卷面没官方命令时）**也带前置**——locale 病根不分路径（超工单最小面的补齐，
  无前置时逐字节不变）。

### ③ 工人跑测（runner）

- 卷面带前置 → 缺省命令＝`<前置> && <命令>`（容器内执行形仍是 `bash -lc "<…>"`）。
  官方命令形与缺省逐节点 pytest 形**都带**。
- `-k` 选择器消毒（批⑲乙）**一字未动**：pytest 形追加 `-k <用例名>`、非 pytest 形忽略选择器。
- 卷面**没带** → 逐字节不变。

## 三、考题（`tests/test_swebench_env_prelude.py`：**25 道**，三组）

1. **抽取**（14 道）：django 形（带 locale 前置）→ 抽出 export＋locale-gen＋激活序**合形串**
   （一字不差）＋ locale/export 都在＋ 激活序顺序照官方＋ 串成一条；astropy 形（无 locale）
   → **只剩激活序**（无 locale 行、无 export LANG——不猜）；前置里混 harness 行
   （`pip install`／`git status`／`git diff`）→ **不进前置串**；`git status` **之后**的行
   不算前置；白名单**只看词形**（任意 `export X=…` 都留、任意 `pip install` 都不留）；
   抽不到 → 卷面**不带键**；`eval_script` 缺席 → 空串 → 不带键；落卷端到端（TOML 有该键
   ＋ 装载器读回 ＋ 判卷读得到）；前置**不进引擎材料**（金标隔离纪律不变）。
2. **判卷**（6 道）：带前置 → argv 断言 `bash -lc "<前置> && <命令>"`；前置自带激活序与 cd
   → **不再另拼**激活段（激活/cd 各只出现一次）；无前置 → **逐字节不变**；结果里记
   `env_prelude`；带前置不影响 verdict／节点态；逐节点路也带前置。
3. **跑测**（5 道）：带前置 → 缺省命令＝`<前置> && <命令>`；无前置 → **逐字节不变**；
   带前置 → `-k` 消毒逻辑不动（选择器仍是**用例名**）；只有前置没有官方命令 → 缺省式也带前置；
   材料段的前置工人跑测读得到。

## 四、家族结果（本机实测）

| 家族 | 结果 |
|---|---|
| `tests/test_swebench_env_prelude.py`（**新增**） | **25 绿** |
| `tests/test_swebench_convert.py` | **22 绿** |
| `tests/test_judge*.py` | **47 绿**（1 跳过＝夹具缺件） |
| `tests/test_runner_swebench.py` | **66 绿**（1 跳过＝入册脚本组要生成的题册目录不在场） |
| `tests/test_swebench_official_cmd.py`（批⑰⑲回归） | **43 绿** |
| 整墙 `python3 -m unittest discover -s tests -p "test_*.py"` | 见 §六（基线对照如实报） |

## 五、考场机待验清单（本工位无真容器，交主编排在考场机执行）

1. **django-10973 真容器**（工单点名的验证题）：带前置后 `test_accent` 是否**真过**
   （批⑲丙 的全部意义所在——此前是 `UnicodeEncodeError: 'ascii' codec can't encode '\xf4'`，
   F2P 先天起不来）。命令形应为：
   `bash -lc "<前置> && ./tests/runtests.py --verbosity 2 --settings=test_sqlite --parallel 1 dbshell.test_postgresql"`。
2. **全量 500 卷重生成**（`python3 -m bench.swebench.convert --parquet …`）→ 抽查：
   * 带 locale 前置的卷：`[material].judge_env_prelude` 与官方 eval_script 原文**逐字相同**；
   * 抽不到前置的卷：**没有**这个键（fail-safe）。
   * 预期规模：**111 道**带 locale 行、**113 道**带 export 行（与工单扫描口径一致）。
3. **judge 侧实跑**：真容器内 `docker exec <容器> bash -lc "<前置> && <命令>"` 的 argv 与
   本工位断言逐字一致；容器内 `locale` 应为 `en_US.UTF-8`（`locale | head` 抽查）。
4. **runner 侧实跑**：工人 `run_tests` 的实际执行串带前置；`-k` 消毒（批⑲乙）行为不变。
5. **locale-gen 缺失镜像的兜底**：前置里 `locale-gen` 失败会短路 `&&` 链（官方 eval_script
   用 `set -uxo pipefail`，**不带 `-e`**，失败不中断）——若某些镜像没有 `locale-gen`，
   前置链会断在那一行（pytest 跑不起来）。**请在考场机确认全量镜像都有 `locale-gen`**；
   若有缺失，需主编裁定是否把前置改成 `;` 连接（口径变更，另开批）。
6. **自验金标双向**（`sih bench selfcheck` 容器形）：带前置的卷金标→pass、无补丁→fail。

## 六、整墙结果（本机实测 ＋ HEAD 基线对照）

本工位在**改动树**（`/private/tmp/mcode-rig-b19`）与 **HEAD 基线 worktree**
（`git worktree add /tmp/mcode-baseline HEAD`，无本批改动）上跑**同一条命令**对照：

| 对照项 | 基线（HEAD） | 改动后 | 结论 |
|---|---|---|---|
| `test_bench*.py` 家族（110 件） | **12 红** ＋ 2 跳过 | **12 红** ＋ 2 跳过 | **逐条相同**（失败件名逐字一致：全是 `test_bench_real`／`test_bench_runner_transport` 的既有红，病因＝本工位缺 `core/law/memory-policy.toml` 等运行时件，**与本批无关**——即工单说的「法线接门批 6–7 红」） |
| 整墙 `python3 -m unittest discover -s tests -p "test_*.py"` | 跑到**同一位置**（进度 698 行、尾部逐字相同）即卡在一个既有慢测上（两树**同点**卡住 → 与本批无关） | 同上 | 整墙**未跑完**：本机既有慢测卡住（改动前后同点）；整墙最终结论**以考场机复跑为准** |
| 逐文件对照（`test_*.py` 逐个跑，两树各一遍） | 见下 | 见下 | **全部 144 个测试文件逐条相同**（唯一实质差异＝基线树**没有**本批新增的 `test_swebench_env_prelude.py`——属预期） |

逐文件对照口径：`for f in tests/test_*.py; do python3 -m unittest discover -s tests -p "<f>"`，
两棵树各跑一遍（单文件 120s／60s 超时护栏，防既有慢测卡死整轮），比对每个文件的
`Ran N tests … OK/FAILED` 摘要行——**144/144 文件全覆盖，实质差异 0 处**
（差异行只有耗时小数点）。

整墙既红清单（改动前后**逐条相同**，不在此重复列名——见上表）：
`test_bench_real`（9 件）、`test_bench_runner_transport`（3 件）。


## 七、口径遗留（交主编裁定）

1. **前置的连接符是 ` && `**（工单明文）。官方 eval_script 的失败语义是「失败不中断」
   （`set -uxo pipefail`，无 `-e`）；我们的 ` && ` 链是「失败即断」。绝大多数镜像里
   `locale-gen` 存在（官方脚本本身就调它），但**语义不完全等价**——考场机第 5 条要确认。
2. **超最小面的两处补齐**（如实报备，非工单明文）：
   * judge 的**逐节点路**（卷面没官方命令时）也带前置；
   * runner 的**缺省逐节点 pytest 形**（卷面没官方命令时）也带前置。
   理由：locale 病根不分路径；两者在**无前置时逐字节不变**，不影响任何既有回归。
3. **前置不进引擎材料**：工人**看不到**官方前置（与批⑰ 的 `judge_test_cmd` 同款纪律）。
   要不要把前置当公开情报喂给工人——主编裁。
