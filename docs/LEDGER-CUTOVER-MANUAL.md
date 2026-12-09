# 账本切换手册（一页）——生产读写切活页账（R98.7）

适用：分支 `arch/ledger-stage3-zc` 上的代码线（R130.3 七笔：`6c9b6cc6` 覆盖判据
live 只认树内事件／`345f0f17` lawcov 页根经注入件／`1fdf89e6` 页账读面传账本政策件／
`4888f76f` 手册同步／`b4b25879` 页形态撤单收执／`45a38f23` 按内容覆盖扩到全部变更项／
`763c25c8`＋`0329e737` E1 证据签按内容认得住，法源缺省仍是 `legacy`／`legacy_only`）；
生产值笔独立成支 **`law/ledger-cutover-values`**
（＝代码线终尖＋恰好 1 笔，只动 `core/law/ledger-policy.toml` 两行）。
切＝并代码线 → 并值支 → 造包 → **签字** → **提交包文件** → 主检出切到主干尖（次序照 §2，演练实证；**先签后提交包**，原因见 §2 步骤 4）；**不靠环境变量**（模式只从法源 `[page.mode]` 段来）。
回滚＝revert 值支那一笔（两个值翻回 `legacy`／`legacy_only`）。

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

## 2. 切的动作（次序照 R130／R145 带钩子演练机械读数定死；每步应得读数照列）
1. `git merge arch/ledger-stage3-zc`（并代码线；不含生产值——R123 撤出）。
   **应得读数**：post-merge 法源覆盖门**红 6 笔**（6 笔欠账）＋红标记 `lawcov-post-merge-red`——预期，不是故障。
2. `git merge law/ledger-cutover-values`（并生产值支——这两行翻成页账值，生产形态生效）。
   **应得读数**：post-merge 门**红 7 笔**（6 欠账＋值支笔）；`grep -A2 '^\[page.mode\]' core/law/ledger-policy.toml`
   ⇒ `page_ledger`／`page_ledger_only`。
3. **造包＋签字**——**按页账形态正常签**（页根经注入件给、写授权旗逐命令显式给）：已签事件落**页账**，
   法源覆盖门走**页账读面**＋**按内容覆盖**判（R130.2／R130.3：live 判只认树内事件，
   页账事件只按内容——包的变更项须带每一笔的内容摘要）⇒ 门绿。
   （**不许**把签收写面钉回旧路签——那等于切完还留着旧路写签收，与「老路直接要关闭」相悖。）
   造包三条确切命令（公开面，R130.3(8)；可复现、不预签）：
   ① 取逐笔变更项：`python3 py/lawcov.py window <起点提交> <并完值支的尖>`；
   ② 造包入仓：`python3 -c` 调 `signoff.build_window_packet(before, after, 每笔变更项, 政策)`
      ＋ `signoff.check_packet_file`（四查须无红）＋ `signoff.write_packet_file(…)`；
   ③ 签：`python3 py/signoff.py sign <包哈希> --by moc --reason "…"`（页根经注入件给、写授权旗显式给）。
   四查逐项对齐条的边界（如实写明）：changes 与 change_detail **一起整体替换**、
   其余各节照旧的包，四查是过得去的——防线不在四查，而在**造包只走公开函数面**
   （build_packet／build_window_packet 同一条装配路径，各节与清单同源现算）＋签名人
   看到的逐笔摘要来自**同一个包文件**（从包文件机械导出，不手抄）。
4. **提交包文件**（`git add <包仓路径>/…json && git commit`——包进仓，签核包才有权威原件）。
   **次序＝先签、后提交包（R145 实测定死）**：签**前**提交这一笔本身能过七道闸
   （彼时包未决且未入 HEAD，红线四不触发），但**下一笔提交**会被 GRA-14 拦——
   包已在 HEAD 里却无签/驳页（红线四页账等价：`包无签/驳页` 红；R145 带钩子演练实测
   第二笔 exit 1）；**签后提交则干净**（包已决，exit 0）。两序各实测一遍，读数如上。
   **应得读数**：提交 exit 0，钩子七闸逐道绿（handbook 续鲜随本笔走）。
5. 签完/提交完验门：`python3 py/lawcov.py check`——**直接起即可**，页根经注入件取（R130.3(2)）。
   **应得读数**：**0 红**（签完转绿；并值支后那 7 笔由此一笔清零）。
4. 主检出 `git checkout <主干尖>`。
5. 验法源生效：`grep -A2 '^\[page.mode\]' core/law/ledger-policy.toml`——
   应见 `read_mode = "page_ledger"`、`write_mode = "page_ledger_only"`。
   应得读数：正门起任一只读命令（如 `python3 py/ledger_launch.py --ticket <单号> -- enforcement-registry stats`）
   退出码 0、无「未接线」字样。

## 3. 切之后验什么
| 验 | 命令 | 应得读数 |
|---|---|---|
| 读面四条流读数＝切前旧库读数 | 切前先记旧库三流行数（`ledgerdb count_events` 逐流）与签收台账行数；切后 `PY py/page_ledger/cli.py verify --root <生产页根> --require-checkpoint` ＋ reconcile（对账只核到退役序号，R⑤） | 0（零差）；读面各流行数＝档案行＋页行总数与切前读数一致 |
| 四条流各写一笔：页多、旧库 sha 不变 | 沙箱对（R108.1：生产页根写须 `SIH_LEDGER_WRITE_AUTHORIZED=1`；演练用副本页根不触旗）分别走 gate／lease／taskbook／signoff 写入口一笔；写前写后 `shasum -a 256 <生产库>` | 页数各 +1；生产库 sha 前后相同（只写页形态不开旧库） |
| 打开旧库次数 0 | 常设探针：`python3 -m unittest runtime.tests.test_ledger_page_mode_probe`（全场景＝读页＋只写页，含取消判定与签收读面） | 5 例全过（含「打开旧库 0 次」与「缺席明报红」） |
| 旧路面自检 | `PYTHONPATH=py python3 py/signoff.py check` | `status: ok`（夹具钉 legacy，151 例照跑）。**切后注意**：页账形态下**不带页根裸跑**这条命令按设计必红（R122.2：体检面无页根可审…不回退旧面；R145 实测 rc 1）——须经钩子语境（注入件给页根）或显式设页根，不是故障 |
| **钩子原样跑一遍（带页根的语境）** | `sh py/hooks/pre-commit`（页根按 §3.6 经注入件给） | 退出码 **0**；七道闸逐道绿（`signoff check` 151/151／lean 在位／`lean_sketch --all --semantic` 绿／`tide_poc --hook` 58/58 绿／`platec --staged` 绿／`enforcement_registry --staged` 绿／`handbook --check` 绿）——读数见 §3.6 |
| 生成物新鲜 | `PYTHONPATH=py python3 py/enforcement_registry.py scan` 后 `git status` | 无未提交候选面差（切前重渲过即零差） |

## 3.5 读数差异（切后 check 的注意点）
- check_assets 页账签线的 `event_line` 报**页序**（拓扑序）非旧台账行号——读数口径变了，数值不可与切前行号对表（R115.2／R122.1）。
- `signoff check` 的资产漂移归因会读**一次**封存旧台账（R115.2／R122.1 豁免）——旧库文件必须留在位（封存、只读）。
- 页账形态下页根缺席（`SIH_LEDGER_HOME` 未设）→ `signoff check` **明报红**（R122.2）——提交钩子在无页根的语境里会拦提交；设 `SIH_LEDGER_HOME` 或改法源回 legacy 才可提交。

## 3.6 切后页根从哪来（R122.3 口径：页根由法源注入，不靠个人 shell 配置）

**一句**：切后页根只有一个出处——法源 `core/law/ledger-policy.toml` 的 `[page.production].page_root`
（按 `[page.production].home` 展开）；钩子与命令入口经**同一个注入件**取它，不各自读环境里碰巧有的值。

| 阶段 | 页根从哪来 | 谁给 |
|---|---|---|
| 现在（切前·旧路形态） | 环境里碰巧有的 `SIH_LEDGER_HOME`（个人 shell 配置——R95.3 不许靠它）；双写路径另有 `tools/ledger_writer.sh` 从法源读生产对做配对核对（两处出处，靠配对护栏兜） | 人／包装器 |
| **切后（页账形态）** | **注入件**（**已落地**）：`py/ledger_page_root.py`（**唯一实现**，读法＝`page_ledger.pairing.production_pair`：按**声明的 home** 展开 `~`，绝不读进程 HOME）；stdout 一行页根；**退出码 0＝有页根（stdout 空＝旧路形态静默）／2＝取不到（明报红）／3＝环境值与法源不一致（明报红）** → 注入 `SIH_LEDGER_HOME` 给命令入口（正门 `py/ledger_launch.py`；法源覆盖门 `py/lawcov.py check` 亦经注入件取——R130.3(2)，直接起即可）。**取页根经总台**（`python3 sih <命令名> …`，页根由法源件给）；**总台尚无「只取页根」的独立命令入口——入口待登记**（H-01：随附 sh 壳已删，解析只剩上面这一个实现） | **总台（法源）** |
| 拿不到页根 | 页账形态下**明报红**（R122.2：`signoff check` 单行 JSON reject「页账形态下体检面无页根可审」；钩子据此拦提交）——**不退旧面** | 门 |

**旧配置怎么退场**：用户 shell 里导出过的 `SIH_LEDGER_HOME` **删掉**（切后不再需要它；
留着而与法源页根不一致时由配对护栏红停——两处都不许「碰巧」）。

**迁移步骤**（四步；第 1–2 步**已落地**，第 3 步由用户自己决定、第 4 步是切换本身）：
1. ~~仓内加注入件（sh 壳 ＋ `py/ledger_page_root.py`）~~ —— **已落**（只读解析器，零写面）；**H-01 补记：随附 sh 壳已删**（收编第一批·拆；壳的唯一代码调用方是已退役的钩子），解析只剩 `py/ledger_page_root.py` 这一个实现；
2. ~~`py/hooks/pre-commit` 与正门 `py/ledger_launch.py` 改成**经注入件**取页根~~ —— **已落**
   （正门：页账形态下
   由法源解析后写进子进程 env；环境里另有一个不一致的 `SIH_LEDGER_HOME` ⇒ 明报红退 2）；
3. 用户 shell 里删掉 `SIH_LEDGER_HOME` 的导出（**切后可删**；不删也不影响——不一致时按 R126.1(c) 明报红）；
4. 切值支 → 自证（下三行读数）。

**自证读数（副本演练，2026-12-08T19:57Z–20:05Z；值支形态＝`1bf17c1f`，前一代代码线上的实录——
现行代码线的同口径终验见签核包第五节次序读数）**：
- **注入页根后**，钩子 `py/hooks/pre-commit` 在页账形态原样跑：退出码 **0**，七道闸逐道绿
  （`signoff check` 151/151 且 `status: ok`／lean 4.35.0 在位／`lean_sketch --all --semantic` 绿／
  `tide_poc --hook` 58/58 绿／`platec --staged` 绿／`enforcement_registry --staged` 绿／
  `handbook --check` 绿）；
- **抽掉页根**后同一条钩子：退出码 **1**，第一道闸红「页账形态下体检面无页根可审（SIH_LEDGER_HOME 未设）
  ——read_mode=page_ledger 时 check 只审页账（R102.1：不回退旧库）」⇒ 明报红、不退旧面；
- `tools/ledger_writer.sh --plan`（只读）自证注入件读法：页根＝`/Users/moc/workspaces/SiAgent/sihankor/ledger`
  （法源 `[page.production]` 展开所得）。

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

## 5. 切前后防线对等表（R145-F：旧路做的每项检查，页账形态下照做／等价／明写替代）

主线＝GRA-14 体检（`py/signoff.py check`）；行号指本支现尖。判读：**照做**＝同一函数两态共用；
**等价做法**＝语义同、机制随账本形态变；**明写替代**＝页账形态下没有逐项重放，替代与依据如下（不许默认为不要）。

| 检查项 | 旧路形态 | 页账形态 | 判定 |
|---|---|---|---|
| 红线三 包仓逐包四查 | `check_packets`（:4700 一带） | 同一函数（`_check_from_pages`，R145-A） | 照做 |
| 证据包四查 | 逐件 `check_evidence_packet_file`（:4335） | 同一函数（R145-A） | 照做 |
| 授权状包四查 | `check_mandate_packet`（:4332） | 同一函数（R145-A） | 照做 |
| 红线五 指空（packet_hash 在包仓池） | 事件面三仓池（:4612-4616） | 页面 verifier 第六项，**同三仓池**（签收＋证据＋授权状；R145-A 首轮实抓委托页指证据仓的假红后改三仓） | 等价做法 |
| 人签页 packet_hash 重算相符 | 事件 ph＝包仓键 | 包仓键＝包内自记 hash＋四查重算相符（R145-A） | 照做（经包仓） |
| 红线四 packet 档未决且已提交 | :4619-4628 | 页账等价（决定面＝生效集人签/驳页＋escalated 豁免；`is_committed` 同源穿入；R145-A；带钩子演练实测「包在 HEAD 未签 ⇒ 下一笔提交被拦」） | 等价做法 |
| 撤单生效集 | `_resolve_retractions` 四负例 | `effective_retractions` 同语义四负例 | 等价做法 |
| prev 物理链 | 逐行 prev＝上行 hash | 页账 DAG（emit 定父／缺父拒写／多头拒写） | 等价做法 |
| 红线一 政策引用对盘 | 逐事件对 schema/修订链 | 页不带政策引用；页模型按**现行账本政策件**判；事件原文（含政策引用）在页根本机索引 ops 逐键可回放（R115.4a） | 明写替代 |
| 红线二 auto 档/变更种类越档/事件体 schema | 逐事件重算 | 签发闸 fail-closed（`sign_d0` 档位判据缺一拒签）；页模型闭集卡页形状；ops 原文可回放 | 明写替代 |
| 证据面七件/降级不增 | 逐事件重算 | 签发闸 fail-closed（`sign_evidence` 六件缺一不签、lean 降级不增——R145 演练实测拒签形状）；ops 原文可回放 | 明写替代 |
| 红线六 热集对表（审计回放） | 现版包已签事件重算对表（:4685） | 页面不带近邻；ops 原文保留可回放；旧路审计回放面对工作副本可跑（R115.2 豁免）——逐项重放不在页 verifier，**残余面如实记** | 明写替代 |
| 资产漂移 | `check_assets` | 同一函数（读封存旧台账一次，R115.2 豁免） | 照做 |
| 授权状账本/页态 | `load_mandates`＋页态 | `_page_mandate_rows`（页态现算；legacy 迁移授权状宁拒不超授） | 等价做法 |
| D0 硬条件（旧台账行 vs 页） | —— | verifier 五之二（R108.3：旧台账有行、页无对应页 ⇒ 红） | 页账独有（正向补强） |

`py/lawcov.py`：形态分叉＝**读面**（旧台账／页账生效集）与**覆盖判据**（树内 live／按内容）——设计如此
（R130.2／R130.3(1)(5)：页形态更严，签收内容进哈希绑定）；包清单四查（R145-A②）两形态同严。
提交钩子七闸：页根注入与 GRA-14 按形态分叉（本表即其执法面）；lean／潮汐／铭牌／执法登记／手册五闸形态无关。
