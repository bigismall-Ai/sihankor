# 批⑮ 完工报告：run_tests 进容器（remote-docker 形——把工人的眼睛还回去）

日期：2026-11-19　｜　施工面：`bench/runner.py` ＋ `tests/test_runner_swebench.py`

## 一、改动文件

| 文件 | 改了什么 |
|---|---|
| `bench/runner.py` | ① 会话工作区段：抽工作区那个 `docker create` 出来的容器**不再立刻拆**（改为 `create → cp → start`，留作本会话活测试环境）；② 新增「会话活容器 ＋ 容器内 run_tests」段（容器名 ＋ 建容器 ＋ 拆容器 ＋ 跑测命令 ＋ 同步工人改动 ＋ 容器内 run_tests ＋ 设备换绑）；③ 真模型档接线段：开局建活容器（会话 id 到了改名）、会话期间把 run_tests 设备换成容器形、**会话终局拆活容器**（正常／异常／预算尽都拆）。 |
| `tests/test_runner_swebench.py` | StubDocker 扩面（`--name create`／`start`／`rename`／`exec` 剧本：绿／红／容器死／容器内超时）；批⑩ 的「判后即拆」老考题**改写并注明出处**；新增批⑮ 考题四组（活容器／run_tests 走 exec ＋ 返回口径 ＋ 安全带／设备换绑／会话终局拆容器 ＋ local-venv 回归）。 |

**没动**：`bench/judge.py`、`sihruntime/providers.py`、`sihruntime/engine.py`、`bench/semantic_gate.py`（`git diff --name-only` 只两个文件）。

## 二、行为规格落地

### ① 会话活容器（remote-docker 形开局建、会话收尾拆）

- 抽取流程：`docker rm --force <开场名>`（同名先拆，可重入）→ `docker create --name <开场名> <image>` → `docker cp <容器>:/testbed <ranges/<id>/repo>` → `docker start <开场名>`。**不再 rm**（抽坏了／起不来的异常路径仍拆，不留野容器）。
- 名字：`sih-session-<题号>-<会话 id>`（`session_container_name`，照批⑨判卷容器的确定性口径）。会话 id 拿到后 `docker rename` 收编（会话没开成时，开场容器由收尾路径拆掉）。
- 收尾：`run_real` 外壳的 `finally` → `docker rm --force`（正常／异常／预算尽都拆；判卷容器照旧独立、判后即拆，两者不共用）。
- **职责分离**（写进注释）：判卷容器＝「基底＋补丁＋测试补丁」的干净态（判后即拆）；会话容器＝「工人折腾过的态」（会话收尾才拆）。

### ② run_tests 进容器

- 形态：`docker exec <活容器> bash -lc "cd /testbed && <跑测命令>"`。
- **跑测命令选了哪条**：**缺省式**——`python -m pytest <worker 选择器> -x -q`；worker 没给选择器时跑**卷面 fail_to_pass 节点清单**。代码仍**优先读卷面给的** `[question.judge].judge_test_cmd`（其次 `env.judge_test_cmd`／`env.test_cmd`），将来 swebench-verified 卷补上该键即自动生效。
  - 为什么现役卷面走缺省式：仓内字段闭集是「**必带参数**」闭集（多余键不拒载），但 swebench-verified 卷由 `bench/swebench/convert.py` 生成、本批不改生成器 ⇒ 卷面没有该键。
  - python 路径按批⑨官方 harness 口径解析：官方 sweb.eval 镜像的 conda 环境（`/opt/miniconda3/envs/testbed/bin/python`）在就用它，不在退回 PATH 上的 python。
- 返回口径**照旧**：`passed`／`returncode`／`summary`（末 5 行）／`failure_excerpt`（照 `_failure_excerpt` 同款截断）／`stack_files`／`frames`／`output_sha`——上层无感知。
- **同步面**：跑测前把会话工作区相对基线提交的改动逐文件 `docker cp` 进容器（删除的 `rm -f`）——容器看到的是「工人折腾过的态」（否则工人跑测验的是没改过的旧码＝假绿）。测试补丁（题目自带考题件，非金标）在建容器时打进 `/testbed`（F2P 考题文件不在场，工人只会拿到「file or directory not found」）。
- **local-venv 形逐字节不变**：不碰 docker、回执不多一键。

### ③ 安全带

- 容器内执行超时（单次 600s 缺省）＝该次 run_tests **如实败**（`returncode=-1`，summary 注明「容器内超时」）。
- 活容器意外死亡＝**如实报错**（`passed=false`，summary 带原始 stderr），**不静默重建**（重建是开局的事）。

## 三、考题

`tests/test_runner_swebench.py`：**38 道**（原 22 ＋ 新 16），随批扩的批⑮ 四组：

1. `LiveContainerTest`（4 道）：抽完容器仍活（改写自批⑩「判后即拆」，注明出处）／活容器 `start`／容器名确定性含会话 id／开场容器改名成会话名。
2. `ContainerRunTestsTest`（6 道）：`docker exec` argv 断言（容器名／`bash -lc`／`cd /testbed`／跑测命令）／返回口径同款字段／绿＝passed／容器内超时如实败／容器死如实报错且不重建／工人改动同步进容器。
3. `DeviceOverrideTest`（2 道）：会话期间设备换成容器形、退出即还原（runtime 面零改动）／换绑后真的走容器。
4. `SessionTeardownTest`（4 道）：正常收尾拆容器／异常收尾拆容器／会话没开成也拆开场容器／local-venv 一次 docker 都不碰（回归）。

## 四、家族结果

| 家族 | 结果 |
|---|---|
| `test_runner_swebench.py` | **38 绿**（1 跳过＝入册脚本组要生成的题册目录不在场，照批④惯例） |
| `test_judge*.py` | **31 绿**（1 跳过） |
| `test_bench*.py`（bench 邻族） | **110 绿**（2 跳过） |

## 五、考场机侧待验清单（真容器，本机没有真镜像）

1. **真容器跑测**：官方 sweb.eval 镜像（烟单镜像已齐）起会话活容器 → 工人改码 → `run_tests` 走 `docker exec` → 拿到**真测试结果**（不再是 `No module named numpy`／`toml`／`_pytest._py`／`file or directory not found`）。
2. **测试补丁进容器**：F2P 考题文件在 `/testbed` 落地（`git apply` 成功），工人跑选择器不报「file not found」。
3. **同步正确性**：工人改的文件在容器里确实变了（跑测前 `docker cp` 落地），不出现「假绿」。
4. **收尾无残留**：会话正常／异常／预算尽三种终局后 `docker ps -a` 里**没有** `sih-session-*` 活容器。
5. **判卷不共用**：判卷容器（批⑨ `sih-judge-*`）独立起、判完即拆，与会话容器互不干扰。
6. **闸面同口径**：`nodes_pass` 闸面判据的 `run_tests`（引擎侧）也走容器形（换绑 `engine.device_run_tests`），闸不再拿本地噪声判红。
7. **改名路径**：会话 id 到达后 `docker rename` 成功；改名失败时沿用旧名仍能 `exec`（回退路径验）。
8. **超时档**：容器内跑测逾 600s → 如实败（summary 含「容器内超时」），不冒充跑过。

## 六、已知取舍（要主编排裁）

- **设备换绑在 bench 面做**（`container_run_tests_device`：会话期间把 `devices.IMPL["run_tests"]` 与 `engine.device_run_tests` 换成容器形，退出即还原）——runtime 仓**零文件改动**，代价是运行时换绑（仓内已有同类先例：`tests/test_gateway_diff.py` 就这么换 `IMPL["run_tests"]`）。
- **开场容器 → 会话容器靠改名**：抽取发生在开会话之前，那时还没有会话 id；故先起「开场名」容器，拿到会话 id 后 `docker rename` 成 `sih-session-<题号>-<会话 id>`（批⑨口径）。
- **每局一个活容器**：工作区早备好的重跑局不重复抽镜像（零 `cp`），但会另起一个会话容器（会话要它）。
