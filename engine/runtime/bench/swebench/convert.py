"""转换器（convert）——SWE-bench Verified parquet 一行 → 一张考卷 TOML。

产物：`bench/questions/swebench-verified/<instance_id 小写化>.toml`（500 件）。

**零题目知识**：本件只搬字段、做格式适配与两条写死的规则（出处注明）：
  * `pass_to_pass` 只取**字母序头 30 条**（工单裁定：全量几百条节点会把判卷
    拖死；截断事实随卷落账——`pass_to_pass_total` ／ `pass_to_pass_truncated`）。
  * 镜像名按官方规则（见 `image_map.official_image`），本件只调用，不重写。

卷面文字**全量入卷**：`problem_statement` 一字不截（真题的题面就是工人的全部
情报）；`hints_text` 默认**不进题面**（官方 SWE-bench 协议只给 problem_statement，
混进 hints 会让成绩与公开榜单不可比），但**逐字落进 `[material].hints_text`**，
信息不丢；`--include-hints` 可把 hints 作尾注附在题面后。

金标面纪律：`[material].gold_patch` ／ `[material].test_patch` 是**逐字全文**，
是判卷与对账的凭据。装载器只把「题面＋判据参数」编译给引擎（`bench/runner.py`
的 `engine_material`），`[material]` 不进引擎材料——金标不泄漏给被考方。

**官方跑测命令入卷（批⑰；批⑲ 修标记解析）**：官方每个实例的 `eval_script` 里自带
**精确的官方跑测命令**（各家不同：django＝`./tests/runtests.py …`、sympy＝`bin/test …`、
其余多家＝`pytest -rA <文件>`）。本件把「`>>>>> Start Test Output` 与
`>>>>> End Test Output` 之间」那段命令**原文抽出来**，落进 `[material].judge_test_cmd`
——判卷器与工人跑测（`bench/judge.py`／`bench/runner.py`）都按它走，不再一律裸
pytest（对 django 类仓库裸 pytest 先天起不来，对 sympy 是跑错道）。**抽不到就不带
这个键**（如实，不猜）。

**批⑲（2026-11-20 真基准烟考 20c 逐步验实）**：官方标记词**前面带壳**
（`echo '>>>>> Start Test Output'`／`: '>>>>> Start Test Output'`——后者是数据集
真容）。批⑰ 按**标记文本位置**切片，壳的收引号被切进命令 → 卷面落**废命令**
（`' && pytest … && : '`）→ 工人 run_tests 每次 rc=127 全程盲飞、判卷器逐节点全
`not_found`（**全 500 卷 500/500 污染**，20c 烟考整轮作废停考）。本件改为
**整行定位标记**（壳随标记行整行排除）＋ **命令形校验**（防呆二：不像命令＝抽不到），
详见 `extract_judge_test_cmd` 上方的口径块。

**批⑲丙（2026-11-20 真机烟考 20e 复演实锤）**：官方 `eval_script` **不只有测试
命令**，还有一段**环境前置**（django 形：`sed -i … locale.gen && locale-gen` ＋
`export LANG/LANGUAGE/LC_ALL`）。判卷只跑测试命令 → 容器 locale 是 ascii →
非 ASCII 场景的 F2P **先天起不来**（`UnicodeEncodeError: 'ascii' codec can't
encode '\xf4'`——与补丁对错无关）。本件按**词形白名单**（零实例知识）把前置抽出来，
落进 `[material].judge_env_prelude`；抽不到**不带这个键**（fail-safe：运行时走
现路，逐字节不变）。

用法（在 runtime/ 下）：
    python3 -m bench.swebench.convert --parquet ../bench/swebench_verified.parquet
    python3 -m bench.swebench.convert --dry-run
"""
from __future__ import annotations

import desk_wake as _wake  # 唤醒面：位置按键取（R197）
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

BENCH_DIR = Path(__file__).resolve().parents[1]
RUNTIME = BENCH_DIR.parent
if str(RUNTIME) not in sys.path:
    sys.path.insert(0, str(RUNTIME))

from bench.swebench import image_map  # noqa: E402

#: 题册落盘根（与 self／swe-lite 卷同面：`bench/questions/<考场>/<id>.toml`）。
QUESTIONS_DIR = _wake.path('bench_data') / 'questions' / 'swebench-verified'

#: 出处前缀（`bank.py` 的 `venue` 按 origin 前缀归考场）。
ORIGIN_PREFIX = "swe-bench-verified"

#: 考卷 id 前缀。
ID_PREFIX = "swebench-verified"

#: 许可（SWE-bench 数据集许可；照 `bank.toml [selection].license` 的口径）。
LICENSE = "MIT"

#: 远端靶场主机别名（`[question.env].host`；remote-docker 形必带 host／image）。
DOCKER_HOST = "siinfer"

#: 判据类别（`bank.toml [schema].categories` 闭集内）。
CATEGORY = "bugfix_nodes"

#: 判据名（`bank.toml [schema].gate_params`：nodes_pass 必带 fail_to_pass）。
GATE = "nodes_pass"

#: `pass_to_pass` 截断上限（工单裁定：全量几百条节点会把判卷拖死；按字母序取头）。
PASS_TO_PASS_LIMIT = 30

#: 截断口径标签（随卷落账，让人一眼看出这条是截过的）。
PASS_TO_PASS_TRUNCATION = "alphabetical-head-30"


def sha256_hex(data: str) -> str:
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def fingerprint(instance_id: str, base_commit: str) -> str:
    """出处指纹：sha256(instance_id + base_commit)（照 self 卷先例的 `sha256:` 前缀）。"""
    return "sha256:" + sha256_hex(f"{instance_id}{base_commit}")


def parse_node_list(value) -> list[str]:
    """节点清单：parquet 里是 **JSON 字符串**（如 `["a::b", ...]`），须 parse。

    已是 list 就原样取；是字符串则 json.loads；坏 JSON / 非 list → 空表（如实，不猜）。
    """
    if isinstance(value, list):
        return [str(v) for v in value]
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            return []
        if isinstance(parsed, list):
            return [str(v) for v in parsed]
    return []


def truncate_nodes(nodes: list[str], limit: int = PASS_TO_PASS_LIMIT) -> tuple[list[str], int]:
    """按**字母序**取头 N 条；返回（截断后清单, 全量条数）。"""
    ordered = sorted(nodes)
    return ordered[:limit], len(ordered)


# ══════════════════════════════════════════════════════════════════════
# 官方跑测命令抽取（批⑰；批⑲ 修标记解析）——eval_script → judge_test_cmd
# ══════════════════════════════════════════════════════════════════════
#
# 官方 `eval_script` 的形状（上游数据集自带，零题目知识）：
#
#     …环境激活／checkout 若干行…
#     >>>>> Start Test Output
#     pytest -rA astropy/cosmology/tests/test_thing.py
#     >>>>> End Test Output
#
# 两个标记**之间**那段就是官方测试命令原文（各家不同）：
#   * django  ：`./tests/runtests.py --verbosity 2 --settings=test_sqlite --parallel 1 dbshell.test_postgresql`
#   * sympy   ：`bin/test -C --verbose sympy/geometry/tests/test_point.py`
#   * 其余多家：`pytest -rA <文件>`
#
# ── 批⑲ 病根（2026-11-20 真基准烟考 20c 逐步验实，全 500 卷 500/500 污染）──
#
# 官方标记**不止一种写法**，标记词**前面**还带着壳：
#
#     echo '>>>>> Start Test Output'      ← 带壳（echo 打印标记）
#     : '>>>>> Start Test Output'         ← 带壳（冒号空命令 ＋ 引号包标记）★数据集真容
#
# 批⑰ 的抽法是**按标记文本位置切片**（`text.find(标记)` 之后取区间）——带壳形态下，
# 切片把**首行残余的收引号 `'`** 与**尾行的 `: '`** 一起切了进来；多行再 ` && ` 串，
# 卷面就落了**废命令**：
#
#     ' && pytest -rA astropy/io/fits/tests/test_connect.py && : '
#
# 后果链（真机验实）：工人 run_tests 每次 rc=127（`bash: line 1: ' && pytest …`）
# → 全程盲飞；判卷器逐节点全 `not_found`；20c 烟考整轮作废停考。
#
# ── 批⑲ 修法（本件）──
#
#   ① **整行定位标记**：逐行扫，找**含**标记的**行**（start_idx）与之后首个含
#      结束标记的**行**（end_idx），取两标记行**之间**的行——`echo '…'` 与 `: '…'`
#      两形标记都被**整行**排除（壳随标记行一起走，不进命令）；
#   ② 纯引号/冒号残渣行（`strip("'\": ")` 后为空）**丢掉**；
#   ③ **防呆一**（批⑰ 既有，保留）：区间首词是 pytest 摘要状态词
#      （PASSED/FAILED/ERROR…）→ 空串（区间里是**测试输出**，不是命令）；
#   ④ **防呆二**（批⑲ 新增）：拼出的命令**必须形如命令**——剥前导环境变量赋值词
#      （`VAR=value` 形，值可含引号）后取真正的命令首词，首词须匹配
#      `^[A-Za-z0-9_./][A-Za-z0-9_./=:+-]*$`；命令串首/尾不得是孤立引号；
#      不含 `&& :` 这类残渣；区间行尾是**续行符**（`\`）的也不合形（` && ` 串会拼坏）；
#      不合形 → **空串**（调用方不带 `judge_test_cmd` 键，运行时回退逐节点路——
#      **fail-safe 语义不变**）。
#
# 抽取口径（**逐字**）：
#   * 标记缺失／区间为空 → 抽不到（返回空串；卷面**不带**这个键——如实，不猜）；
#   * 区间里的每一行**原样**取出（只去行首尾空白）；多行时用 ` && ` 串成一条
#     命令（每行的字一个不改，只加连接符——命令本身一字不改）。

#: 官方 eval_script 里「测试输出开始」标记。
TEST_OUTPUT_START = ">>>>> Start Test Output"

#: 官方 eval_script 里「测试输出结束」标记。
TEST_OUTPUT_END = ">>>>> End Test Output"

#: pytest `-rA` 摘要行的状态词——**测试输出**长这样；拿来当命令跑＝跑错道。
_OUTPUT_STATUS_WORDS = ("PASSED", "FAILED", "ERROR", "SKIPPED", "XFAIL", "XPASS")

#: 批⑲：环境变量赋值词（`VAR=value` 形）——**前导**这种词不算命令首词
#: （值可含引号：`PYTHONWARNINGS='ignore::UserWarning,…' bin/test …` 不许误杀）。
_ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")

#: 批⑲：真正的命令首词必须长这样（可执行文件名／路径／带参相对路径）。
_CMD_FIRST_WORD_RE = re.compile(r"^[A-Za-z0-9_./][A-Za-z0-9_./=:+-]*$")


def _find_marker_line(lines: list[str], marker: str, start: int = 0) -> int:
    """找**含**该标记的行号（批⑲：**整行**定位；找不到＝-1）。

    标记词**前面带壳**也认（`echo '…'`／`: '…'`）——壳在哪行，标记就在哪行，
    **整行**排除（批⑰ 的按文本位置切片正是栽在这里）。
    """
    for i in range(start, len(lines)):
        if marker in lines[i]:
            return i
    return -1


def _split_cmd_tokens(text: str) -> list[str]:
    """按 shell 词法切词（**引号内的空白不算分隔符**）。"""
    tokens: list[str] = []
    cur: list[str] = []
    quote = ""
    for ch in text:
        if quote:
            cur.append(ch)
            if ch == quote:
                quote = ""
            continue
        if ch in ("'", '"'):
            quote = ch
            cur.append(ch)
            continue
        if ch.isspace():
            if cur:
                tokens.append("".join(cur))
                cur = []
            continue
        cur.append(ch)
    if cur:
        tokens.append("".join(cur))
    return tokens


def _looks_like_command(cmd: str) -> bool:
    """批⑲ 防呆二：这条**像不像一条命令**（像才放行，不像＝当抽不到）。

    三道关：
      ① 命令串首/尾**不得是孤立引号**（`echo '…'`／`: '…'` 标记被切开的残渣）；
      ② `&&` 每一段都得**有内容**（`&& :`／`&& '` 这种残渣段＝废命令）；
      ③ 剥掉**前导环境变量赋值词**后，真正的命令首词须匹配
         `^[A-Za-z0-9_./][A-Za-z0-9_./=:+-]*$`（值可含引号的环境变量**不许误杀**）。
    """
    text = str(cmd or "").strip()
    if not text:
        return False
    if text[0] in "'\"" or text[-1] in "'\"":
        return False                            # 首/尾是孤立引号＝残渣
    for seg in text.split("&&"):
        if not seg.strip().strip("'\": "):
            return False                        # `&& :`／`&& '` 残渣段
    tokens = _split_cmd_tokens(text)
    idx = 0
    while idx < len(tokens) and _ENV_ASSIGN_RE.match(tokens[idx]):
        idx += 1                                # 剥前导环境变量赋值词
    if idx >= len(tokens):
        return False                            # 全是环境变量赋值＝没有命令
    return bool(_CMD_FIRST_WORD_RE.match(tokens[idx]))


def extract_judge_test_cmd(eval_script: str) -> str:
    """eval_script → **官方跑测命令**（抽不到＝空串）。

    口径（批⑲ 修法：整行定位标记 ＋ 命令形校验）：
      ① **整行**定位 `>>>>> Start Test Output`／`>>>>> End Test Output`
         （带壳形态——`echo '…'`／`: '…'`——的标记行**整行**排除）；
      ② 区间内的行逐行原样取出（去行首尾空白），空行与**纯引号/冒号残渣行**丢掉；
      ③ 多行用 ` && ` 串成一条命令（单行原样返回）；
      ④ 防呆一：区间首词是 pytest 摘要状态词 → 空串；
      ⑤ 防呆二：拼出的命令**不像命令** → 空串（含行尾**续行符**的区间——` && `
         串必然拼坏，同样按抽不到处理）。

    标记不全／区间为空 → 空串（调用方据此**不带** `judge_test_cmd` 键，运行时
    回退逐节点路——**fail-safe 语义不变**）。
    """
    text = str(eval_script or "")
    if not text.strip():
        return ""
    lines = text.splitlines()
    start_idx = _find_marker_line(lines, TEST_OUTPUT_START)
    if start_idx < 0:
        return ""
    end_idx = _find_marker_line(lines, TEST_OUTPUT_END, start_idx + 1)
    if end_idx < 0:
        return ""
    region = [ln.strip() for ln in lines[start_idx + 1:end_idx]]
    region = [ln for ln in region if ln]
    region = [ln for ln in region if ln.strip("'\": ")]     # 纯引号/冒号残渣行丢掉
    if not region:
        return ""
    if region[0].split(None, 1)[0] in _OUTPUT_STATUS_WORDS:
        return ""            # 区间里是**测试输出**，不是命令（如实：抽不到）
    if any(ln.endswith("\\") for ln in region):
        # 行尾是**续行符**（shell 语义：下一行是本行的延续）——这种区间用 ` && `
        # 串必然拼出坏命令 → 不合形（如实：抽不到，回退逐节点路；fail-safe 方向）。
        return ""
    cmd = " && ".join(region)
    if not _looks_like_command(cmd):
        return ""            # 防呆二：不像命令＝废命令（如实：抽不到）
    return cmd


# ══════════════════════════════════════════════════════════════════════
# 环境前置抽取（批⑲丙）——eval_script → judge_env_prelude
# ══════════════════════════════════════════════════════════════════════
#
# 病根（2026-11-20 真机烟考 20e 复演实锤）：官方 `eval_script` **不只有测试命令**，
# 还有一段**环境前置**。django-10973 官方前置形如：
#
#     sed -i '/en_US.UTF-8/s/^# //g' /etc/locale.gen && locale-gen
#     export LANG=en_US.UTF-8
#     export LANGUAGE=en_US:en
#     export LC_ALL=en_US.UTF-8
#
# 我们的判卷（批⑰ 起）**只跑测试命令、没复现前置** → 容器里 locale 是 ascii →
# `UnicodeEncodeError: 'ascii' codec can't encode '\xf4'`——**非 ASCII 场景的 F2P
# 先天起不来**（与补丁对错无关）。全量 500 道里 **111 道（全部 django）**的官方
# 前置带 locale 行、**113 道**带 export 行——全量都得补这层。
#
# 抽取口径（**零题目知识**：只看**词形**，不认任何仓名／实例名／题目内容）：
#   ① 取「脚本开头 → 首条 `^git (status|show|diff)` 行**之前**」的行
#      （那行往后是 harness 的版本控制步，不再是环境前置）；
#   ② 按**词形白名单**留行：
#        `^source .*activate` ／ `^conda activate ` ／ `^cd `
#        `^sed .*locale` ／ `^locale-gen`
#        `^export `
#        `^git config .*safe.directory`
#      注释行、空行、其余 harness 步（`pip install`／`git status`／`git checkout`…）
#      **一律丢**；
#   ②b `conda activate <名>` 行归一成 `conda activate testbed`（镜像实况环境名，
#      2026-12-04 swe-rebench 卷面对齐批——数据集安装配置名照抄即
#      EnvironmentNameNotFound）；
#   ③ 留下的行用 ` && ` 串成**一条**前置串（每行的字一个不改，只加连接符）；
#   ④ 一行都不留 → **空串** → 调用方**不带** `judge_env_prelude` 键
#      （fail-safe：运行时走现路，**逐字节不变**）。

#: 环境前置段的**上界**标记：首条 `git status`／`git show`／`git diff` 行之前。
_ENV_PRELUDE_CUT_RE = re.compile(r"^git (status|show|diff)\b")

#: 环境前置的**词形白名单**（零实例知识：只认行首词形，不认任何仓名／实例名）。
_ENV_PRELUDE_PATTERNS = (
    re.compile(r"^source .*activate"),
    re.compile(r"^conda activate "),
    re.compile(r"^cd "),
    re.compile(r"^sed .*locale"),
    re.compile(r"^locale-gen"),
    re.compile(r"^export "),
    re.compile(r"^git config .*safe.directory"),
)

#: `conda activate <名>` 行的**归一**：镜像真实环境名一律 `testbed`
#: （SWE-bench 家镜像惯例——`sweb.eval.*` 与 `swerebench/sweb.eval.*` 全系
#: 只带 `testbed` 一个 conda 环境，运行时缺省激活序
#: `runner.CONTAINER_CONDA_ACTIVATE`／`judge.DOCKER_CONDA_ACTIVATE` 同此口径）。
#: 数据集 eval_script 里的环境名是**官方安装配置**的名字，与镜像实况可能不一
#: 致（2026-12-04 实锤：SWE-rebench 数据集写仓名 marshmallow/sqlfluff/sphinx/
#: matplotlib，镜像实况全 `testbed`——照抄即 `EnvironmentNameNotFound`，金标
#: 预检全拦）。抽取时**按词形认行、按镜像实况归一名**——仍零实例知识。
_IMAGE_ENV_NAME = "testbed"
_CONDA_ACTIVATE_RE = re.compile(r"^conda activate \S")


def extract_env_prelude(eval_script: str) -> str:
    """eval_script → **环境前置串**（抽不到＝空串；零实例知识，纯词形白名单）。

    口径（批⑲丙）：
      ① 取「脚本开头 → 首条 `^git (status|show|diff)` 行**之前**」的行；
      ② 按词形白名单留行（激活序／cd／locale 前置／export／safe.directory）；
         注释行、空行、其余 harness 步（pip install／git status…）**一律丢**；
      ②b `conda activate <名>` 行**归一**成 `conda activate testbed`（镜像实况
         环境名——数据集安装配置名与镜像实况可能不一致，照抄即起不来）；
      ③ 留下的行用 ` && ` 串成**一条**前置串（其余行内字一个不改）；
      ④ 一行都不留 → 空串（调用方据此**不带** `judge_env_prelude` 键——fail-safe：
         运行时走现路，**逐字节不变**）。
    """
    text = str(eval_script or "")
    if not text.strip():
        return ""
    kept: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if _ENV_PRELUDE_CUT_RE.match(line):
            break                       # 到 harness 的版本控制步为止——前置段结束
        if not line or line.startswith("#"):
            continue                    # 空行／注释行丢掉
        if any(pat.match(line) for pat in _ENV_PRELUDE_PATTERNS):
            if _CONDA_ACTIVATE_RE.match(line):
                line = f"conda activate {_IMAGE_ENV_NAME}"   # 归一到镜像实况
            kept.append(line)
    return " && ".join(kept)


def question_id(instance_id: str) -> str:
    return f"{ID_PREFIX}/{instance_id.strip().lower()}"


def book_filename(instance_id: str) -> str:
    """卷面文件名：instance_id 小写化（**不做镜像名的 `__`→`_1776_` 变换**）。"""
    return f"{instance_id.strip().lower()}.toml"


def _toml_escape(text) -> str:
    """标量 → TOML 基本字符串（照 bench/build.py 的 `_toml_escape` 同款）。"""
    return json.dumps(str(text), ensure_ascii=False)


def _toml_body(text: str) -> str:
    """把原文编码成 TOML 多行基本字符串的**内容段**（逐字性靠它守住）。

    三件事：
      ① 反斜杠加倍（`\\`→`\\\\`）——内容里的 `\\n`／`\\d` 之类不是转义；
      ② **CR 显式转义成 `\\r`**——TOML 规范要求解析器把 CRLF 归一成 LF，不显式
         转义就会把题面里的 CRLF 悄悄改成 LF（逐字性就破了）；LF 保持字面量，
         所以卷面照样好读；
      ③ 三引号转义——内容里的三引号不能提前截断字符串。
    """
    body = str(text).replace("\\", "\\\\")
    body = body.replace("\r", "\\r")
    return body.replace('"""', '\\"\\"\\"')


def _toml_multiline(text: str) -> list[str]:
    """多行文本 → TOML 三引号基本字符串（原文一字不改，只是 TOML 编码）。

    收尾三引号**紧贴内容**（不另起行）：TOML 多行基本字符串里「收尾定界符前那个换行
    属于内容」——另起行等于给内容白加一个尾换行，逐字性就破了。
    """
    body = _toml_body(text)
    # 开定界符后紧跟的那个换行会被 TOML 裁掉（规范明文），所以补回去＝原样。
    return ['text = """\n' + body + '"""']


def build_record(row: dict, *, include_hints: bool = False) -> dict:
    """parquet 一行 → 考卷记录（一个 dict；字段名对齐题目册各段）。"""
    iid = str(row.get("instance_id") or "").strip()
    base_commit = str(row.get("base_commit") or "").strip()
    version = str(row.get("version") or "").strip()
    difficulty = str(row.get("difficulty") or "").strip()
    repo = str(row.get("repo") or "").strip()

    f2p = parse_node_list(row.get("FAIL_TO_PASS"))
    p2p_all = parse_node_list(row.get("PASS_TO_PASS"))
    p2p_kept, p2p_total = truncate_nodes(p2p_all)

    problem = str(row.get("problem_statement") or "")
    hints = str(row.get("hints_text") or "")
    text = problem
    if include_hints and hints:
        text = problem + "\n\n---\n\n" + hints

    note = (f"base_commit={base_commit}; version={version}; difficulty={difficulty}; "
            f"repo={repo}; created_at={str(row.get('created_at') or '').strip()}; "
            f"environment_setup_commit="
            f"{str(row.get('environment_setup_commit') or '').strip()}")

    material = {"gold_patch": str(row.get("patch") or ""),
                "test_patch": str(row.get("test_patch") or ""),
                "hints_text": hints,
                "gold_path": f"gold/swebench-verified/{iid}.patch",
                "test_patch_path":
                    f"materials/swebench-verified/{iid}.test.patch"}
    # 批⑰：官方跑测命令入卷（**抽不到就不带这个键**——如实，不猜）。
    judge_test_cmd = extract_judge_test_cmd(str(row.get("eval_script") or ""))
    if judge_test_cmd:
        material["judge_test_cmd"] = judge_test_cmd
    # 批⑲丙：官方**环境前置**入卷（**抽不到就不带这个键**——fail-safe，运行时
    # 走现路，逐字节不变）。前置自带激活序与 cd——判卷与工人跑测都按它走。
    env_prelude = extract_env_prelude(str(row.get("eval_script") or ""))
    if env_prelude:
        material["judge_env_prelude"] = env_prelude

    return {
        "id": question_id(iid),
        "source": {"origin": f"{ORIGIN_PREFIX}:{iid}",
                   "license": LICENSE,
                   "fingerprint": fingerprint(iid, base_commit)},
        "category": CATEGORY,
        "enabled": True,
        "note": note,
        "judge": {"gate": GATE,
                  "fail_to_pass": f2p,
                  "pass_to_pass": p2p_kept,
                  "pass_to_pass_total": p2p_total,
                  "pass_to_pass_truncated": p2p_total > len(p2p_kept),
                  "pass_to_pass_truncation": PASS_TO_PASS_TRUNCATION},
        "env": {"form": "remote-docker",
                "host": DOCKER_HOST,
                "image": image_map.official_image(iid),
                "repo": repo,
                "base_commit": base_commit,
                "version": version},
        "task_text": text,
        "material": material,
    }


def write_question(path: Path, record: dict) -> None:
    """写一件题目册（TOML；多行字符串用三引号）。段序照 self／swe-lite 卷先例。"""
    lines = ["[question]",
             f"id = {_toml_escape(record['id'])}",
             "source = { origin = %s, license = %s, fingerprint = %s }" % (
                 _toml_escape(record["source"]["origin"]),
                 _toml_escape(record["source"]["license"]),
                 _toml_escape(record["source"]["fingerprint"])),
             f"category = {_toml_escape(record['category'])}",
             f"enabled = {'true' if record['enabled'] else 'false'}",
             f"note = {_toml_escape(record.get('note') or '')}",
             "",
             "[question.judge]",
             f"gate = {_toml_escape(record['judge']['gate'])}"]
    for key in ("fail_to_pass", "pass_to_pass"):
        nodes = record["judge"].get(key) or []
        lines.append(f"{key} = [")
        for node in nodes:
            lines.append(f"  {_toml_escape(node)},")
        lines.append("]")
    for key in ("pass_to_pass_total", "pass_to_pass_truncated",
                "pass_to_pass_truncation"):
        if key in record["judge"]:
            value = record["judge"][key]
            if isinstance(value, bool):
                lines.append(f"{key} = {'true' if value else 'false'}")
            elif isinstance(value, int):
                lines.append(f"{key} = {value}")     # 整数写裸数字（不是字符串）
            else:
                lines.append(f"{key} = {_toml_escape(value)}")
    lines.append("")
    lines.append("[question.env]")
    for key, value in record["env"].items():
        lines.append(f"{key} = {_toml_escape(value)}")
    lines.append("")
    lines.append("[task]")
    lines.extend(_toml_multiline(record["task_text"]))
    lines.append("")
    lines.append("[material]")
    for key, value in record["material"].items():
        if key in ("gold_patch", "test_patch", "hints_text"):
            lines.append(f"{key} = \"\"\"\n{_toml_body(value)}\"\"\"")
        else:
            lines.append(f"{key} = {_toml_escape(value)}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def load_rows(parquet_path: Path) -> list[dict]:
    """读 parquet（pyarrow；本机没装就 pip install pyarrow，不写进依赖）。"""
    import pyarrow.parquet as pq
    return pq.read_table(str(parquet_path)).to_pylist()


def _output_base(out_dir: Path) -> Path:
    """换算**输出根**——金标面与测试材料落在哪。

    题面落在题库数据根（键 ``bench_data``）之下 ⇒ 输出根＝该键的现位（与搬前同形：
    题目册在 ``<根>/questions`` 下、金标在 ``<根>/gold``、材料在 ``<根>/materials``）；
    调用方自带题面树（``out_dir`` 不在数据根之下）⇒ 输出根＝该树的父目录——输出根
    **跟着调用方给的参数走**，金标与材料不落进真仓。
    """
    data_root = _wake.path('bench_data')
    if out_dir == data_root or data_root in out_dir.parents:
        return data_root
    return out_dir.parent


def convert(rows: list[dict], out_dir: Path = QUESTIONS_DIR, *,
            include_hints: bool = False, dry_run: bool = False) -> dict:
    """全量转换：parquet 行 → 题目册（＋金标面／测试材料落盘，供对账）。"""
    out_dir = Path(out_dir)
    base = _output_base(out_dir)
    gold_dir = base / 'gold' / 'swebench-verified'
    mat_dir = base / 'materials' / 'swebench-verified'
    written = 0
    for row in rows:
        record = build_record(row, include_hints=include_hints)
        iid = str(row.get("instance_id") or "").strip()
        if not dry_run:
            gold_dir.mkdir(parents=True, exist_ok=True)
            mat_dir.mkdir(parents=True, exist_ok=True)
            (gold_dir / f"{iid}.patch").write_text(
                str(row.get("patch") or ""), encoding="utf-8")
            (mat_dir / f"{iid}.test.patch").write_text(
                str(row.get("test_patch") or ""), encoding="utf-8")
            write_question(out_dir / book_filename(iid), record)
        written += 1
    return {"written": written, "out_dir": str(out_dir)}


# ══════════════════════════════════════════════════════════════════════
# 冒烟单（20 题）：仓库跨度优先 ＋ 难度三档齐
# ══════════════════════════════════════════════════════════════════════

#: 冒烟单硬约束（工单裁定）。
SMOKE_SIZE = 20
SMOKE_MIN_REPOS = 12          # 12 个仓各有至少 1 题
SMOKE_DJANGO_CAP = 8          # django 不超过 8 题

#: 难度三档（工单口径 easy<medium<hard）。
#: 实测：官方 Verified 的 `difficulty` 字段不是 easy/medium/hard，而是**工时标签**
#: （`<15 min fix` 194／`15 min - 1 hour` 261／`1-4 hours` 42／`>4 hours` 3），
#: 故按工时折成三档（>4 hours 并入 hard）——**映射写死在此，注明出处**。
DIFFICULTY_TIERS = {
    "<15 min fix": "easy",
    "15 min - 1 hour": "medium",
    "1-4 hours": "hard",
    ">4 hours": "hard",
}
SMOKE_DIFFS = ("easy", "medium", "hard")   # 三档都要有


def difficulty_tier(value: str) -> str:
    """难度标签 → 三档（工时标签折档；未知标签如实归 `unknown`）。"""
    return DIFFICULTY_TIERS.get(str(value or "").strip(), "unknown")


def select_smoke(rows: list[dict], have_images: list[str], *,
                 size: int = SMOKE_SIZE, min_repos: int = SMOKE_MIN_REPOS,
                 django_cap: int = SMOKE_DJANGO_CAP) -> dict:
    """选 20 题冒烟单：仓库跨度优先（≥min_repos 个仓）＋ django ≤ cap ＋ 难度三档齐。

    选法（确定性，无随机）：
      ① 只在**有镜像实测存在**且**考卷已生成**的题里挑；
      ② 难度三档保底：easy／medium／hard 各保底 1 题（优先挑不同的仓）；
      ③ 余下名额**按仓轮转**（每轮每仓各出 1 题，仓内按 instance_id 字母序），
         跨度最匀——不是把余量全堆到某一仓；
      ④ django 题数不超过 django_cap。
    """
    have = {str(i) for i in have_images}
    pool = []
    for row in rows:
        iid = str(row.get("instance_id") or "").strip()
        if iid not in have:
            continue
        pool.append({"instance_id": iid,
                     "repo": str(row.get("repo") or "").strip(),
                     "difficulty": str(row.get("difficulty") or "").strip(),
                     "tier": difficulty_tier(row.get("difficulty")),
                     "version": str(row.get("version") or "").strip()})
    pool.sort(key=lambda r: r["instance_id"])

    picked: list[dict] = []
    used: set[str] = set()
    per_repo: dict[str, int] = {}

    def take(entry: dict) -> None:
        picked.append(entry)
        used.add(entry["instance_id"])
        per_repo[entry["repo"]] = per_repo.get(entry["repo"], 0) + 1

    def capped(entry: dict) -> bool:
        return (entry["repo"] == "django/django"
                and per_repo.get(entry["repo"], 0) >= django_cap)

    # ② 难度三档保底（每档挑一题；优先挑**还没进过的仓**，避免三档全落在同一仓）
    for tier in SMOKE_DIFFS:
        cands = [e for e in pool if e["tier"] == tier
                 and e["instance_id"] not in used and not capped(e)]
        if not cands:
            continue
        fresh = [e for e in cands if e["repo"] not in per_repo]
        take(fresh[0] if fresh else cands[0])

    # ③ 按仓轮转补齐：每轮每仓各出 1 题（仓内字母序），跨度最匀
    by_repo: dict[str, list[dict]] = {}
    for entry in pool:
        by_repo.setdefault(entry["repo"], []).append(entry)
    repos_sorted = sorted(by_repo)
    cursor: dict[str, int] = {r: 0 for r in repos_sorted}
    while len(picked) < size:
        progressed = False
        for repo in repos_sorted:
            if len(picked) >= size:
                break
            entries = by_repo[repo]
            idx = cursor[repo]
            while idx < len(entries) and entries[idx]["instance_id"] in used:
                idx += 1
            cursor[repo] = idx
            if idx >= len(entries):
                continue
            entry = entries[idx]
            if capped(entry):
                continue
            take(entry)
            progressed = True
        if not progressed:
            break

    return {"picked": picked, "repos": sorted(per_repo),
            "per_repo": per_repo,
            "diffs": sorted({e["tier"] for e in picked})}


def build_smoke(rows: list[dict], coverage: dict, out_path: Path,
                *, size: int = SMOKE_SIZE) -> dict:
    """出冒烟单 JSON（覆盖清单＋明细）＋ 拉取器用的 ids 文件。"""
    have = list(coverage.get("有镜像") or [])
    sel = select_smoke(rows, have, size=size)
    payload = {
        "size": len(sel["picked"]),
        "约束": {"仓库跨度下限": SMOKE_MIN_REPOS, "django 上限": SMOKE_DJANGO_CAP,
                 "难度档": list(SMOKE_DIFFS),
                 "难度折档": DIFFICULTY_TIERS,
                 "选池": "有镜像实测存在 ＋ 考卷已生成"},
        "仓库数": len(sel["repos"]),
        "仓库": sel["repos"],
        "各仓题数": sel["per_repo"],
        "难度档覆盖": sel["diffs"],
        "题目": sel["picked"],
    }
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
    # 拉取器只吃「一行一个 instance_id」的清单（先拉这 20 张验通路）
    ids_path = out_path.parent / "smoke20_ids.txt"
    ids_path.write_text("\n".join(e["instance_id"] for e in sel["picked"]) + "\n",
                        encoding="utf-8")
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SWE-bench Verified 转换器")
    parser.add_argument("--parquet",
                        default=str(BENCH_DIR / "swebench_verified.parquet"),
                        help="官方 Verified 数据集 parquet（默认 bench/swebench_verified.parquet）")
    parser.add_argument("--out-dir", default=str(QUESTIONS_DIR))
    parser.add_argument("--coverage", default=str(BENCH_DIR / "swebench" / "coverage.json"),
                        help="镜像覆盖清单（选冒烟单用；缺文件则只出卷）")
    parser.add_argument("--smoke-out", default=str(BENCH_DIR / "swebench" / "smoke20.json"))
    parser.add_argument("--include-hints", action="store_true",
                        help="把 hints_text 作尾注附在题面后（默认不进题面：官方协议只给 problem_statement）")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    rows = load_rows(Path(args.parquet))
    result = convert(rows, Path(args.out_dir), include_hints=bool(args.include_hints),
                     dry_run=bool(args.dry_run))
    summary = {"tool": "swebench-convert", "status": "ok",
               "detail": {"rows": len(rows), "written": result["written"],
                          "out_dir": result["out_dir"],
                          "include_hints": bool(args.include_hints)}}
    if not args.dry_run:
        coverage_path = Path(args.coverage)
        if coverage_path.is_file():
            coverage = json.loads(coverage_path.read_text(encoding="utf-8"))
            smoke = build_smoke(rows, coverage, Path(args.smoke_out))
            summary["detail"]["smoke"] = {"size": smoke["size"],
                                          "repos": smoke["仓库数"]}
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
