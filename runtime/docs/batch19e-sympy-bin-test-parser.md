# 批⑲戊 完工报告：判卷解析器补第三种官方输出形（`bin/test --verbose`）

日期：2026-11-20　｜　施工面：`bench/judge.py` ＋ `tests/test_judge_sympy_bin_test.py`
（**没动** runner／convert／providers／engine）

## 〇、病根（一句话）

官方跑测命令有**四种输出格式**，批⑰ 只写了两个解析器。第三种——`bin/test --verbose`
逐测试行——**两个解析器一个都不认** → F2P 全判 `not_found`（真机铁证：节点在容器里
实际 PASSED，判卷器却报 not_found）。

## 一、四种输出格式与解析器归属

| 形 | 逐测试行长什么样 | 解析器 | 归属 |
|---|---|---|---|
| pytest `-rA` | `PASSED path::test_a`（可能带 ANSI 色码——批⑲乙已剥） | ① | 批⑰ |
| unittest verbose | `test_a (pkg.mod.Class) ... ok` | ② | 批⑰ |
| **`bin/test --verbose`** | `test_point E`／`test_point3D ok`／`test_x [FAIL]`，行尾可带 `(N seconds)` | ③ | **本批补** |

第三种形**无括号模块名、无前置状态词**：

* ① pytest 形按**裸状态词在前**匹配 → `test_point E` 的首词是 `test_point`，不是状态词 → 不认；
* ② unittest 形要求 `名字 (模块) ... 结果`（带括号与 `...`）→ 不认；
* 于是这类行**整个被漏掉** → F2P 全 `not_found` → 判卷器报 fail，而节点在容器里实际 PASSED
  （2026-11-20 烟考 20e 实锤；批⑯前逐节点路只看退出码，所以从没现形）。

真容出处：官方镜像容器内实跑
`PYTHONWARNINGS='…' bin/test -C --verbose sympy/geometry/tests/test_point.py`。

## 二、改动点（逐条）

| 文件 | 改了什么 |
|---|---|
| `bench/judge.py` | ① 模块级加 `_SYMPY_TEST_LINE_RE`（行形正则）与 `_SYMPY_STATUS_MAP`（状态词表）；② `parse_test_results` 循环里、**pytest 分支之前**插 sympy 分支 → 命中记 `{"kind": "sympy", "name", "module": "", "nodeid": "", "status", "line"}`；③ 注释/文档串补第三种形的说明（口径可见）。**其余两解析器与 `match_node` 匹配逻辑一字未动。** |
| `tests/test_judge_sympy_bin_test.py` | **新增 26 道考题**（四组＋护栏，见 §三）。 |

### 行形正则（与考场机热修版逐字一致）

```python
_SYMPY_TEST_LINE_RE = re.compile(r"^(?P<name>test_[A-Za-z0-9_]+)\s+(?P<status>ok|E|\[FAIL\])(?:\s+\(\d+[^)]*\))?$")
_SYMPY_STATUS_MAP = {"ok": "passed", "e": "error", "[fail]": "failed"}
```

* **行形最窄**：裸用例名（`test_` 起）＋ 三态词（`ok`／`E`／`[FAIL]`）＋ 可选耗时尾巴
  （` (0.05 seconds)`）→ 先判它**不会误吃**别人的行；
* 状态词查表前统一**小写**（真容里 `E`／`[FAIL]` 是大写，表键是小写）；
* 耗时尾巴由正则的**可选组**一并吃掉 → 判定的是**真状态**（尾巴纯属装饰）；
* `line` 字段留**行原文**（含尾巴）——失败段回读用。

### 分支位置

`parse_test_results` 循环里：**unittest 分支 → sympy 分支 → pytest 分支**。

* sympy 形与 unittest 形**互斥**（unittest 形带括号与 `...`，sympy 形不带）；
* sympy 形与 pytest 形**互斥**（pytest 形的首词是状态词 `PASSED`／`FAILED`／…，
  不以 `test_` 起；其尾词是状态词，`ok`／`E`／`[FAIL]` 都不在 pytest 表里）；
* 放在 pytest 分支**之前**＝工单指定位置（pytest 形状态词表更宽，先判窄形不吃宽形）。

### 匹配口径（`match_node` 一字未动）

sympy 行的 `name` 就是**用例名**（无模块名）→ 走既有 name 匹配路：

* 卷面 F2P 常是**裸名**（`test_xxx`）：`_split_node` → （模块空, 用例名）→ 既有
  「模块空」那一档命中；
* 路径形节点（`a/b/test_x.py::test_y`）同样命中（sympy 行 `module` 空 → 宽松档）；
* 输出里**没有**的节点 → 如实 `not_found` → 判 fail（不猜）。

## 三、考题（`tests/test_judge_sympy_bin_test.py`：**26 道**，四组）

1. **三态行**（①，`ok`／`E`／`[FAIL]`）：各态判定正确（passed／error／failed）；
   命中行形状（`kind=sympy`／`module` 空／`nodeid` 空／`line` 行原文）；
   分支顺序（sympy 在 pytest **之前**）；逐节点判定行（真节点判出真状态，不是 not_found）。
2. **行尾耗时尾巴**（②，`ok (0.05 seconds)`）：尾巴剥掉后判定正确；带尾巴与不带尾巴
   **读数完全一致**；`line` 留行原文；**多词行**（`test_x ok extra`）不匹配。
3. **无色回归**（③）：pytest `-rA` 形／unittest verbose 形**逐字节照旧**（既有考题全绿）；
   两形**不被** sympy 分支抢走；同名不同文件仍不是同一节点。
4. **混合输出**（④）：只挑出 sympy 行（无关日志行一条都不进结果表）；多词行**不误吃**；
   逐节点判定读出真状态。

外加护栏：模块级常量在册 ＋ 状态表逐字相符；裸名节点匹配／路径形节点匹配／
未知裸名如实 `not_found`；端到端（官方命令路）三态 verdict（全过→pass／有 E→fail 且点名／
缺节点→not_found 判 fail）。

跑法：`cd <repo> && python3 -m unittest discover -s tests -p "test_judge*.py" -v`

## 四、家族结果（本机实测）

| 家族 | 结果 |
|---|---|
| `tests/test_judge_sympy_bin_test.py`（**新增**） | **26 绿** |
| `tests/test_judge_docker.py` | **27 绿** |
| `tests/test_judge_ansi.py` | **16 绿** |
| `tests/test_judge_copy_symlink.py` | **4 绿**（1 跳过＝夹具缺件） |
| `tests/test_swebench_official_cmd.py` | **43 绿** |
| `tests/test_swebench_env_prelude.py` | **25 绿** |
| `tests/test_swebench_convert.py` | **22 绿** |
| `tests/test_runner_swebench.py` | **66 绿**（1 跳过＝入册脚本组要生成的题册目录不在场） |

## 五、考场机待验清单（本工位无真容器，交主编排在考场机执行）

1. **真容器实跑**：官方镜像里跑 `PYTHONWARNINGS='…' bin/test -C --verbose <测试文件>`，
   核对容器输出里逐测试行确为 `test_xxx ok`／`test_xxx E`／`test_xxx [FAIL]` 形态
   （含／不含耗时尾巴两种）——本批正则按 20e 真容写成，**若真容另有形态需按真容改正则**
   （改的是**行形**，不是仓库名）。
2. **端到端判卷**：带 `judge_test_cmd` 的 sympy 卷在真容器里判卷 → F2P 不再全
   `not_found`；金标→pass、无补丁→fail（`sih bench selfcheck` 容器形）。
3. **批量重判**：20e 烟考那批 sympy 卷重判一遍，比对改前／改后 F2P 读数。

## 六、整墙逐模块对照（HEAD 基线 worktree）

口径：改动树 `/private/tmp/mcode-rig-b19` vs **HEAD 基线 worktree**
（`git worktree add /tmp/mcode-baseline-19e HEAD`，无本批改动）——**同一条命令**
逐文件跑（`python3 -m unittest discover -s tests -p "<文件名>"`），比对每个文件的
摘要行（`Ran N tests` ＋ `OK`／`FAILED`／跳过数）；两树**并行**跑，单文件 60s 超时护栏
（超时的文件在两树同样出现 → 口径一致，不影响差异判定）。

| 对照项 | 基线（HEAD） | 改动后 | 结论 |
|---|---|---|---|
| 改动树测试文件数 | 144 | **145**（新增本批考题文件 1） | 预期差异 1 处（基线树无该文件） |
| 逐文件对照 | — | **143 个文件逐条相同** | **实质差异 0 处** |
| 实质差异文件数 | — | **0** | ✅ 行为零差异 |
| 新增文件 | — | `test_judge_sympy_bin_test.py` → **26 OK** | 本批新增（预期） |
| 跳过 | `test_event_closure.py` | `test_event_closure.py` | 已知挂起（照工单跳过） |
| 慢文件（护栏内超时，两树同点） | `test_intent_hypothesis_e2e.py` | `test_intent_hypothesis_e2e.py` | 两树同样 `TIMEOUT(>60s)` → 同点，与本批无关 |

既红清单（改动前后**逐条相同**，不在此重复列名——共 64 个文件级既有红，病因＝本工位缺
`core/law/memory-policy.toml` 等运行时件，**与本批无关**）：`test_bench_real`、
`test_bench_runner_transport`、`test_mvp`、`test_taskbook`、`test_workorder`、
`test_ctx_*` 一族等（详见对照日志口径）。**判卷/官方命令/转换器一族（`test_judge*.py`、
`test_swebench*.py`、`test_runner_swebench.py`）全绿，两树同绿。**


## 七、口径遗留（如实报备）

1. **`E` 判 error 而非 failed**（工单口径）：`ok`→passed／`E`→error／`[FAIL]`→failed。
   与 pytest 形一致（`ERROR`→error、`FAILED`→failed）——判卷器口径不变：**error 与 failed
   都算没过**（F2P 只要不是 passed 就 fail），两者区别只在 `errored`／`failed` 计数与
   自验面「题没做对 vs 环境坏了」的分辨。
2. **裸名节点的宽松档**：sympy 行 `module` 空 → 路径形节点（`a/b/test_x.py::test_y`）
   与裸名节点**都**命中同一行（既有「模块空 → 宽松」那一档，未放宽也未收紧）。
   同名不同模块的 sympy 用例在输出里本来就不带模块名 → **无法区分**（真容固有信息缺失，
   如实记账，不猜）。
3. **只认 `test_` 开头的用例名**：真容里另有的非 `test_` 用例行（如 `setup_module` 之类）
   不在本形口径内 → 不进结果表（不猜、不误吃）。
