# 账本写者包装（ledger-writer）用法 · 一页

- 件：`tools/ledger_writer.sh`（bash，仓内）
- 自检：`runtime/tests/test_ledger_writer_wrapper.py`（subprocess 真跑本件，8 tests）
- 授权面：`docs/runbooks/ledger-cutover-authorization-20261207.md`（窗口／范围／白名单）

## 一句话

包装**只装模式旗**（`SIH_PAGE_LEDGER=1`＋`SIH_LEDGER_HOME=<活页根>`），**绝不装授权旗**；
授权旗由请求方对**单条命令**前缀给出。不用包装＝直接跑原命令即回旧行为（一字不变）。

## 先看它装了什么（零执行）

```
tools/ledger_writer.sh --plan
# 输出三行，退 0，不跑任何子命令（页根与库都从政策件 [page.production] 现读）：
# SIH_PAGE_LEDGER=1
# SIH_LEDGER_HOME=/Users/moc/workspaces/SiAgent/sihankor/ledger
# SIH_LEDGER_DB(expected)=/Users/moc/.sih/sihankor/ledger.sqlite
```

## 四条写者命令怎么跑

| 流 | 命令 | 说明 |
|---|---|---|
| gate | `tools/ledger_writer.sh python3 py/gates.py` | 跑总门禁并落门禁行＋双写 gate_run 页 |
| lease | `tools/ledger_writer.sh python3 py/lease.py <子命令…>` | 租约现势／续约／取消／扫场 |
| taskbook-runs | `tools/ledger_writer.sh python3 py/taskbook.py dispatch\|collect\|close …` | 派工与收稿 |
| signoffs | `tools/ledger_writer.sh python3 py/signoff.py sign\|retract …` | 核签 |

参数**原样透传**（含带空格的参数），退出码原样保留，stdout／stderr 不混流。

## 只想落一行账（不跑门、不派工）

「用户第一条真实写入」以及日常留痕，用 `tools/ledger_first_write.py` 这一条：

```
SIH_LEDGER_WRITE_AUTHORIZED=1 env -u SIH_LEDGER_DB -u SIH_LEDGER_HOME \
  tools/ledger_writer.sh python3 tools/ledger_first_write.py
```

- **别用 `python3 -c 'import enforcement_registry …'`**：`-c` 的导入路径第一位是当前目录，
  从仓根照抄会 `ModuleNotFoundError`。本入口把导入路径绑到**它自己的位置**，cwd 无关。
- **别绕过包装**：不经 `tools/ledger_writer.sh` 直接跑本入口，它退 2、一行不落——因为双写开关
  （`SIH_PAGE_LEDGER`）没开时只会写库、不发页，留下「库有行、页没有」的半截。
- 它只落 1 行 + 3 页（gate_run／批清单／检查点）；`py/gates.py` 会跑满 33 门、其中「真机运行时」
  门真派工，多落 4 张 `work_dispatch` 页——**想留痕就用本入口，想跑门才用 gates**。

## 授权旗怎么给（逐条，不长期 export）

```
SIH_LEDGER_WRITE_AUTHORIZED=1 tools/ledger_writer.sh python3 py/gates.py
```

- 只有**这一条命令**带旗；下一条命令默认又回到「被写闸拒」的状态。
- **不要**写进 `~/.zshrc`／`~/.profile`／常驻 env，也不要 `export` 到会话级：那等于把红停闸
  长期失效。纪律来源见授权单 §一（窗口与范围）与 `docs/runbooks/ledger-cutover-authorization-draft.md` §二。
- 切换动作里另有一枚独立授权旗（`SIH_LEDGER_CUTOVER_AUTHORIZED=1`，给 `page_ledger retire-old`／
  `migrate`／`freeze`／`repair-batch --execute`），同样逐条前缀，不长期 export。

## repair-batch（双写补偿）怎么跑

`page-ledger repair-batch` 按旧库的行补页并收口（库行已落、页发射失败时用）。**缺省只报告**：
不带 `--execute` 时它只算出「该补几张、要不要收口」并把计划打成 JSON，**零写盘、不查授权旗、
不做配对判定**——先看计划再放行，是它的正常用法。

写盘要两件齐备（缺一即拒，退出码 1）：

```
# 演练：库与页根都在演练根内的一对
SIH_LEDGER_CUTOVER_AUTHORIZED=1 python3 -m page_ledger.cli repair-batch \
  --root <演练根>/workspaces/SiAgent/sihankor/ledger \
  --db   <演练根>/home/.sih/sihankor/ledger.sqlite \
  --batch batch:gate:<ts>-<sha8>-<行指纹8> --execute

# 生产页根上唯一的合法写径（须在授权单白名单内单列，见 §窗口与白名单）
SIH_LEDGER_CUTOVER_AUTHORIZED=1 python3 -m page_ledger.cli repair-batch \
  --root /Users/moc/workspaces/SiAgent/sihankor/ledger \
  --db   ~/.sih/sihankor/ledger.sqlite --batch <批号> --execute
```

两道闸的顺序与口径：

- **配对**（`page_ledger.pairing`，判据住 `[page.production]`）：库与页根必须同属一对；
  副本库＋生产页根＝拒（点名两条路径），这就是 2026-12-07T10:22Z 事故的形态。
- **授权围栏**（`page_ledger.fence`，与 `migrate`／`freeze` 同口径）：repair 的页根几乎
  恒为非空，所以它事实上要求**每次写盘**都显式带 `SIH_LEDGER_CUTOVER_AUTHORIZED=1`。
- 直接 Python API 同口径：`repair_batch(..., execute=False)` 缺省只报告；`execute=True`
  先过同样两闸——没有「调 API 就绕过去」的洞。

## 被写闸拒了怎么办（包装给的人话提示）

子命令失败、且失败原因命中写闸原文（`生产库红停未授权写`／`缺 SIH_LEDGER_WRITE_AUTHORIZED`）、
且本次**没带**授权旗时，包装会在 stderr 末尾补一段说明：告诉你怎么补旗、为什么不能长期 export、
指向授权单 §窗口。**流式输出与退出码都不改写**——包装不吞错、不改判。

已带授权旗时（`=1`）提示**不出现**：不是「挡住你」的场景，没必要再教一遍怎么放行。

## 演练与测试禁令（必读）

**先记一句话：演练一律走开关（`SIH_LEDGER_WRITER_REHEARSAL=1`），开关关着就是生产口径。**

生产对的唯一出处是政策件 `core/law/ledger-policy.toml`（`[page.production]`＋`[db].default_path`）；
包装**不再自带**生产页根／生产库常量（从前那两份就是「两个真相」，2c 批收掉）。

- **关（缺省，含任何非 `1` 的值）：生产口径，行为与 2c 之前一字不变**——只认生产那一对，
  调方给的库／页根与生产错配即退 2。所以 `tools/ledger_writer.sh python3 py/gates.py`
  （不带任何演练变量）与从前完全一样。
- **开（`SIH_LEDGER_WRITER_REHEARSAL=1`）：演练口径**——
  - 必须**同时**给 `SIH_LEDGER_DB` 与 `SIH_LEDGER_HOME`，缺一个即退 2（不执行）；
  - 两者**解析符号链接后的物理路径**都必须落在演练根
    `/Users/moc/workspaces/SiAgent/experiments/rigs/ledger-migration-rehearsal/` 之下，否则退 2；
    软链指到生产库／生产页根**解析后必然在演练根外**，同样退 2——护栏绕不过一条 `ln -s`；
  - **尊重调用方**：包装不改写你给的库与页根（不再 export 生产页根）；
  - 预检之后的执行段与生产**同一段代码**（同一个 exec 尾段）：写者行为、写闸、授权旗判定
    全不变——演练证明的就是「同一条路」，不是另造一条。

```
# 演练：库与页根都在演练根下（照 mkrig.sh 的三件套摆法）
SIH_LEDGER_WRITER_REHEARSAL=1 \
SIH_LEDGER_DB=<演练根>/home/.sih/sihankor/ledger.sqlite \
SIH_LEDGER_HOME=<演练根>/workspaces/SiAgent/sihankor/ledger \
tools/ledger_writer.sh python3 py/gates.py

# 走生产（授权旗照旧逐条前缀，见上一节）
SIH_LEDGER_WRITE_AUTHORIZED=1 tools/ledger_writer.sh python3 py/gates.py
```

- **关着时被拦的负例（2c 之前的老口径，行为不变）**：调方设副本库／副本页根、不开开关
  → 退 2。这就是 2026-12-07T10:22Z 那次做法的重放。
- **为什么要握这两枚**：页根是生产页根而库是副本（或反过来）时，结果是「行写进副本、页双写
    落进生产页根」——生产页账被污染，库本身看不出任何异常，事后对账也难还原。
  **实锤**：2026-12-07T10:22Z B 线演练经旧版包装跑写者，包装的 `export SIH_LEDGER_HOME`
    静默覆盖了调用方的副本页根，**26 页写进了生产活页根**（290→316），生产库未被写。
  2c 批三层一起挡这件事：包装的演练开关（本件）＋写者的配对护栏（`page_ledger.pairing`，
    判据住 `[page.production]`）＋政策件装载即验（生产对两处同路径）。
- 被拦时的正确做法：
  - 演练：加开关并按上面那行把库与页根都放进演练根（或绕开包装直接用等价 env 前缀）；
  - 确要走生产：先清残留再跑 `env -u SIH_LEDGER_DB tools/ledger_writer.sh <命令…>`
    （页根同理：`env -u SIH_LEDGER_HOME tools/ledger_writer.sh <命令…>`）。

## 回滚

- 不用包装＝**直接跑原命令**即回旧行为（旧路一字不变，页不增长）。
- 想核「包装没注入授权旗」：`grep -n AUTHORIZED tools/ledger_writer.sh` 只应看到两处——
  变量拼名（`printf 'SIH_LEDGER_%s_AUTHORIZED' WRITE`）与写闸原文匹配式；**没有**任何赋值。

## 零整名纪律（为什么 grep 能当证据）

本件源码里**不出现**授权旗的完整名字——名字由 `printf 'SIH_LEDGER_%s_AUTHORIZED' WRITE`
拼出。这样「grep 脚本不含授权旗」是一条**真不变量**（独立核验线机械 grep 时不会撞到提示文本
里的举例），而不是靠人工看「这处只是说明不是赋值」。
