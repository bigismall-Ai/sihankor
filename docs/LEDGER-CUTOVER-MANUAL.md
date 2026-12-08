# 账本切换手册（一页）——生产读写切活页账（R98.7）

适用：分支 `arch/ledger-stage2-zc` 上的生产值笔（`read_mode = "page_ledger"`／
`write_mode = "page_ledger_only"`，尖笔见 `git log --oneline -- core/law/ledger-policy.toml`
里「待签：生产切换值」那笔；本手册撰写时＝`5e06c9d0`）。切＝并主干＋主检出切到该笔；
**不靠环境变量**（模式只从法源 `[page.mode]` 段来）。回滚＝revert 该笔（两个值翻回
`legacy`／`legacy_only`）。

## 0. 形态说明（两句）
- **双写形态的人签取 prev 会读旧台账**：`read_mode=page_ledger`＋`write_mode=dual_write`
  的过渡形态下，签收新事件的旧台账链头（prev）来自旧台账链——这是向旧台账**追加**的
  写面必需（与 gate 双写开库同类）；切后生产形态（页-only）没有这个开法。
- **演练「切后形态」用 `law/ledger-cutover-values` 支或会话级覆盖造（R123）**——报明用的哪种；
- **D0 事件页补齐由对账硬条件把关**：`sign_d0` 双写径不发页（legacy 形只落旧台账）——
  「旧台账有 D0 行、页账无对应页」由对账硬条件机械报差
  （`verify_signoff_pages` 五之二「R108.3 硬条件」），切页-only 前必须补齐，不许靠人记。

## 1. 切之前查什么（全绿才切）
| 查 | 命令 | 应得读数 |
|---|---|---|
| 副本对账零差 | `PY py/page_ledger/cli.py reconcile --root <副本页根> --db <副本库>` | 退出码 0，`status: ok`，三流 `problems: []` |
| 页数与索引 | `PY py/page_ledger/cli.py verify --root <副本页根> --require-checkpoint` | 退出码 0；`index.state: ok` |
| 索引与旧库 sha 留档 | `shasum -a 256 <副本库> <副本页根>/index.sqlite` | 记下两行 sha（回滚后对表用） |
| 退役标记在 | `cat <副本库>.retired` | `"retired": true`（含 watermark；三流 max_seq 即退役序号） |
| 无写者进程 | `pgrep -fl "ledger_writer|enforcement_registry|lease.py|taskbook.py|signoff.py"` | 空（无任何账本写者在场） |

## 2. 切的动作
1. `git merge arch/ledger-stage2-zc`（并代码线；不含生产值——R123 撤出）。
2. **（签字后）** `git merge law/ledger-cutover-values`（并生产值支——这两行翻成页账值）。
3. 主检出 `git checkout <主干尖>`。
3. 验法源生效：`grep -A2 '^\[page.mode\]' core/law/ledger-policy.toml`——
   应见 `read_mode = "page_ledger"`、`write_mode = "page_ledger_only"`。
   应得读数：正门起任一只读命令（如 `python3 py/ledger_launch.py --ticket <单号> -- enforcement-registry stats`）
   退出码 0、无「未接线」字样。

## 3. 切之后验什么
| 验 | 命令 | 应得读数 |
|---|---|---|
| 读面四条流读数＝切前旧库读数 | 切前先记旧库三流行数（`ledgerdb count_events` 逐流）与签收台账行数；切后 `PY py/page_ledger/cli.py verify --root <生产页根> --require-checkpoint` ＋ reconcile（对账只核到退役序号，R⑤） | 0（零差）；读面各流行数＝档案行＋页行总数与切前读数一致 |
| 四条流各写一笔：页多、旧库 sha 不变 | 沙箱对（R108.1：生产页根写须 `SIH_LEDGER_WRITE_AUTHORIZED=1`；演练用副本页根不触旗）分别走 gate／lease／taskbook／signoff 写入口一笔；写前写后 `shasum -a 256 <生产库>` | 页数各 +1；生产库 sha 前后相同（只写页形态不开旧库） |
| 打开旧库次数 0 | 常设探针：`python3 -m unittest runtime.tests.test_ledger_page_mode_probe`（全场景＝读页＋只写页，含取消判定与签收读面） | 5 例全过（含「打开旧库 0 次」与「缺席明报红」） |
| 旧路面自检 | `PYTHONPATH=py python3 py/signoff.py check` | `status: ok`（夹具钉 legacy，151 例照跑） |
| 生成物新鲜 | `PYTHONPATH=py python3 py/enforcement_registry.py scan` 后 `git status` | 无未提交候选面差（切前重渲过即零差） |

## 3.5 读数差异（切后 check 的注意点）
- check_assets 页账签线的 `event_line` 报**页序**（拓扑序）非旧台账行号——读数口径变了，数值不可与切前行号对表（R115.2／R122.1）。
- `signoff check` 的资产漂移归因会读**一次**封存旧台账（R115.2／R122.1 豁免）——旧库文件必须留在位（封存、只读）。
- 页账形态下页根缺席（`SIH_LEDGER_HOME` 未设）→ `signoff check` **明报红**（R122.2）——提交钩子在无页根的语境里会拦提交；设 `SIH_LEDGER_HOME` 或改法源回 legacy 才可提交。

## 4. 一步回滚
`git revert <law/ledger-cutover-values 的合并笔>`（只翻回两个值；页账与档案一字不动）。回滚后验：
1. `grep -A2 '^\[page.mode\]' core/law/ledger-policy.toml` —— 两个值回到
   `legacy`／`legacy_only`；
2. 读面回旧路：`PY python3 -m unittest runtime.tests.test_ledger_mode_dispatch`
   （17 例，值无关断言）全过；`test_gate_ledger_db`／`test_lease_ledger_db`／
   `test_taskbook_runs_db`（旧路面考题，显式钉 legacy）全过；
3. 回滚前后旧库与索引 sha（第 1 节留档）逐件对上——页账与旧库各自完整，
   无「库多一行、页没有」或反来的半截形态；
4. 页账保留：`verify --root <生产页根>` 照绿（回滚只翻读/写判据，不销页）。
