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
# 输出两行，退 0，不跑任何子命令：
# SIH_PAGE_LEDGER=1
# SIH_LEDGER_HOME=/Users/moc/workspaces/SiAgent/sihankor/ledger
```

## 四条写者命令怎么跑

| 流 | 命令 | 说明 |
|---|---|---|
| gate | `tools/ledger_writer.sh python3 py/gates.py` | 跑总门禁并落门禁行＋双写 gate_run 页 |
| lease | `tools/ledger_writer.sh python3 py/lease.py <子命令…>` | 租约现势／续约／取消／扫场 |
| taskbook-runs | `tools/ledger_writer.sh python3 py/taskbook.py dispatch\|collect\|close …` | 派工与收稿 |
| signoffs | `tools/ledger_writer.sh python3 py/signoff.py sign\|retract …` | 核签 |

参数**原样透传**（含带空格的参数），退出码原样保留，stdout／stderr 不混流。

## 授权旗怎么给（逐条，不长期 export）

```
SIH_LEDGER_WRITE_AUTHORIZED=1 tools/ledger_writer.sh python3 py/gates.py
```

- 只有**这一条命令**带旗；下一条命令默认又回到「被写闸拒」的状态。
- **不要**写进 `~/.zshrc`／`~/.profile`／常驻 env，也不要 `export` 到会话级：那等于把红停闸
  长期失效。纪律来源见授权单 §一（窗口与范围）与 `docs/runbooks/ledger-cutover-authorization-draft.md` §二。
- 切换动作里另有一枚独立授权旗（`SIH_LEDGER_CUTOVER_AUTHORIZED=1`，只给 `page_ledger retire-old`），
  同样逐条前缀，不长期 export。

## 被写闸拒了怎么办（包装给的人话提示）

子命令失败、且失败原因命中写闸原文（`生产库红停未授权写`／`缺 SIH_LEDGER_WRITE_AUTHORIZED`）、
且本次**没带**授权旗时，包装会在 stderr 末尾补一段说明：告诉你怎么补旗、为什么不能长期 export、
指向授权单 §窗口。**流式输出与退出码都不改写**——包装不吞错、不改判。

已带授权旗时（`=1`）提示**不出现**：不是「挡住你」的场景，没必要再教一遍怎么放行。

## 演练与测试禁令（必读）

**本包装只用于 2b 之后的生产写**。页根是硬编码生产页根
（`SIH_LEDGER_HOME=/Users/moc/workspaces/SiAgent/sihankor/ledger`）——这是刻意的「不可误指」，
但反过来说：**拿本包装在演练／单测里跑真写者，双写会直接落进生产页根**。

- 演练／单测**禁止**用本包装跑真 `py/gates.py`／`py/lease.py`／`py/taskbook.py`／`py/signoff.py`；
  一律走**等价 env 前缀＋自己的演练页根／演练库**，或用假子命令。
- **库路／页根双护栏（包装自带，fail-closed，退 2）**：
  - `SIH_LEDGER_DB`：未设／空＝放行（正常态，走政策件缺省库＝生产库）；等于
    `/Users/moc/.sih/sihankor/ledger.sqlite`＝放行；**指向别的库即退 2**。
  - `SIH_LEDGER_HOME`：未设／空＝放行；等于生产页根＝放行；**指向别处即退 2**。
  为什么两枚都要挡：页根是生产页根而库是副本（或反过来）时，结果是「行写进副本、页双写落进
    生产页根」——生产页账被污染，库本身看不出任何异常，事后对账也难还原。这是污染，不是演练。
  **实锤**：2026-12-07T10:22Z B 线演练经旧版包装跑写者，包装的 `export SIH_LEDGER_HOME`
    静默覆盖了调用方的副本页根，**26 页写进了生产活页根**（290→316），生产库未被写。
    这就是本护栏要挡的那件事，负例已进单测。
- 被拦时的两条正确做法：
  - 演练：别用包装，直接 `SIH_PAGE_LEDGER=1 SIH_LEDGER_HOME=<演练页根> SIH_LEDGER_DB=<演练库> <命令…>`；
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
