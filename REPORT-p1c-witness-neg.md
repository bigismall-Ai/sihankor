# P1-C 反向见证报告（feat/p1c-witness-neg）

**一句话结论：点名的 32 条公式全部补上了真能违反它们的 `expected=false` 赋值（32/32），没有一条判为「疑似恒真」；三条硬性验收命令全绿，见证夹具从 664 条增到 696 条。`taskbook close` 为 3/5 红——三红均由「只改 `py/witness/` 下的 toml」这条范围限定直接导致（无考题件×2、视图投影待合并时点重渲），不是夹具内容错，逐条见 §六。**

## 一、这事为什么开始

司衡仓有 254 条公式，见证设备（`py/witness.py`）拿有限赋值把它们算一遍、跟夹具的期望对表。其中 32 条公式的夹具**只有 `expected=true`**——只证明过「它对的时候算对」，从没证明过「它错的时候能算错」。这样的公式在有限模型里可能是一句恒真废话（永远不可能被违反），闸等于没牙。本轨的任务就是给这 32 条各补一条反向见证，让它们两头都承重。

## 二、做了什么

- **勘察**：32 条公式的既有夹具**全部住在同一本** `py/witness/comp.toml`（ONT／NPL／RT／GRA／TID／AUD 六族都有，但都不是各自一本）。因此只改这一本，未新建夹具文件。
- **新增 32 条 case**，命名 `B5-01` … `B5-32`（既有 `B1`–`B4` 之后续号，全局唯一），全部 `expected=false`，每条 `note` 写人话说明「这条赋值为什么违反它」。
- **做法**：优先复用同文件已有的域与解释表口径（`i/j/e/u/x/G…` 单字母变量、`In/Out/after/canon/closure/hash…` 既有函数名），不凭空造大域；违反手法是让「左谓词声明为真、右侧条件为假」（唯一例外 GRA-13 是左假右真，因为它的式子就是 `derived(g,v) ⟺ g ≠ v`）。
- **未改模型书、未删任何既有 case、未碰 `py/witness/` 与本报以外的任何文件。**

| 批次 | 提交 | 公式（case） | 违反手法 |
|---|---|---|---|
| 一 | `34bcdfb` | ONT-12/16/17/18/19/20/21、NPL-07（B5-01–08） | 效应件却有输入口／参数真而规格空／验收真而没门／换形真却同口／投影真而不幂等／归一真而输出非规范形／桥真而域内只有反向换形件／疑似真而签名不同 |
| 二 | `be9a81f` | NPL-08/09/10/11/12/13/14、RT-07（B5-09–16） | 并存真而判重／合并真而没判重／人裁真而无人需裁／可解析真而算不出规范形／可自动真而读不懂且没门／退人真而规格可自动／存下真而不在册／炼过真而无配方认它 |
| 三 | `0c574ab` | RT-08/10、GRA-06/07/08/10/12/13（B5-17–24） | 覆盖真而漏一件炼过的／走私真而词全在符号表／有环真而走不回来／无环真而有环／DAG 真而一族有环／派生真而不在上游闭包／判退真而潮未落 rollback／版本不等却记不陈旧 |
| 四 | `662dcbe` | TID-09/11/12/14、AUD-06/07/08/10（B5-25–32） | 收下真而收发指纹不等／边上全收真而一条没收／重算全过真而一处指纹不符／跑潮落点与结论不等／只看不改真而那片变了／幂等真而两遍不一样／审过真而只齐一件／跑过真而账上没那步 |

改动量：`py/witness/comp.toml` 一行未删，新增 752 行（32 条 case × 约 23 行）。

## 三、验收输出（单命令直跑，未用 `2>/dev/null`）

① 见证门本体：

```
$ env PYTHONPATH=py python3 py/witness.py
  夹具 696 条，725/725 项通过｜公式源：mathematical-model／witness
{"tool": "witness", "status": "ok", "detail": {"cases": 696, "failed": [], "selftest": false}, "forms_pending": []}
退出码 0
```

② 自证闸（每条期望取反后必须全红——`--selftest` 的 PASS 行即「32 条取反后都红」）：

```
$ env PYTHONPATH=py python3 py/witness.py --selftest
  夹具 696 条，726/726 项通过｜公式源：mathematical-model／witness
{"tool": "witness", "status": "ok", "detail": {"cases": 696, "failed": [], "selftest": true}, "forms_pending": []}
退出码 0
```

③ 覆盖门：

```
$ env PYTHONPATH=py python3 py/coverage.py
{"tool": "coverage", "status": "ok", "detail": {"formulas": 254, "covered": 254, "legacy": 0, "plates": 18, "plates_referenced": 7, "sealed": [], "device_orphans": [], "problems": []}, "forms_pending": []}
退出码 0
```

额外自核（不是门，是给审核者的一行证据）：全册扫描 254 条公式，**既无「只有 true」也无「只有 false」的公式**（`targets 32 missing false: []`）；32 条新 case 全部 `expected=False`。

## 四、疑似恒真：0 条

逐条核对过，**这 32 条在有限模型里全部可违反**，没有一条需要硬造：

- 它们的形状都是 `谓词(…)+ ⟺ 右侧条件`（TID-14 是裸等式 `tide.run(x) = Tide(x)`），右侧条件由解释表（`fn`）逐项给值——夹具把解释表当自由模型，右侧要真给真、要假给假；
- 没有一条是 `x = x` 型自等，也没有一条的前提不可满足（每条的域都至少一个元素，量词体可被打倒）；
- 最像「恒真」的 TID-14 也能用两个不同常量直接违反（`tide.run=commit`、`Tide=rollback`）。

## 五、需人签处（越界未做，请合并方处置）

1. **视图投影会陈旧（门「视图」变红，需合并时点重渲）**：`py/view.py:142 load_witness` 会把见证夹具渲进 `generated/view/index.html`。本批增了 case，投影必然陈旧；本轨按「只改 `py/witness/` 下的 toml」的硬纪律**没有碰 `generated/`**。我已在基线提交 `77d2736` 的干净树副本上验证过视图当时是新鲜的（`视图与重渲一致`），所以这道红是本批新增 case 的必然结果，不是环境问题。处置：`env PYTHONPATH=py python3 py/view.py`（写面）后随批提交。
2. **`generated/assay-support/report.md` 的 witness 计数陈旧**（非门禁项；读面仍写 664 例/旧负例数）。处置：`env PYTHONPATH=py python3 py/assay_support.py` 重渲。
3. **制度缺口（建议另立轨，须裁定）**：见证门只对「已写的夹具」对表，覆盖门只查「公式有见证」而**不查极性**——所以「只有 true 臂」的公式能长期存在而门全绿。建议在 coverage 或 witness 加一条机械判据：每条公式至少一条 `expected=true` 与一条 `expected=false`。这属改判据，本轨不越界。
4. **本报告本身随第五笔提交入仓**（close 跑在第四笔 `662dcbe` 的干净树上，见 §六）。

## 六、taskbook close 结果（跑在代码末笔 `662dcbe` 的干净树；本报告随后的 `docs:` 提交只加文本）

```
$ env PYTHONPATH=py python3 py/taskbook.py close --worktree /Users/moc/workspaces/SiAgent/sihankor-wt-p1c-witness-neg --branch feat/p1c-witness-neg --base master
收口闸 close：/Users/moc/workspaces/SiAgent/sihankor-wt-p1c-witness-neg（分支 feat/p1c-witness-neg／基线 master）
基线红名单来源：台账最近一行（commit=494db245）（3 道红）
  ✗ 分支相对 master 有提交且 diff 含考题文件——diff 里没有考题件（找 ['runtime/tests/test_*.py', 'runtime/proofs/**', 'experiments/rigs/**/test_*.py']）
      复现：git log --oneline master..HEAD && git diff --name-only master...HEAD
  ✗ 考题实跑绿（对新考题件跑 discover）——没有可跑的考题件名（test_*.py）
      复现：cd runtime && python3 -m unittest discover -s tests -k <考题件名>
  ✗ gates 两趟对照（第二趟不劣于基线红名单）——第二趟比基线多红：视图（基线来源：台账最近一行（commit=494db245））
      复现：python3 py/gates.py && python3 py/gates.py
  ✓ 补笔检查（guide --agents 重渲 diff 空＋handbook --check）——重渲 diff 空＋handbook --check 绿
  ✓ commit 信息含批号/规范前缀——前缀「fix」＋批号描述在位＋主题行合固定模板
── 合计：3/5 项红（close 只核验，不合并）
退出码 1
```

三道红的成因（都不是夹具内容错，全部与「只改 `py/witness/` 下的 toml」这条硬纪律直接相关）：

1. **diff 无考题件／无考题可跑**：考题面只认 `runtime/tests/test_*.py`、`runtime/proofs/**`、`experiments/rigs/**/test_*.py`。本轨按令只动 `py/witness/comp.toml`，没有、也不许新增考题件——所以这两项必然红。若要绿，须由合并方另派一轨补一条见证考题（建议直接对 `py/witness.py` 全量跑＋对 32 条点名公式断言「两臂齐全」）。
2. **gates 比基线多红「视图」**：`py/view.py:142 load_witness` 把见证夹具渲进 `generated/view/index.html`，新增 32 条 case 使该投影陈旧；已在基线 `77d2736` 干净树副本上验证当时视图是新鲜的，故此为本次新增 case 的必然结果。处置见 §五第 1 条（合并时点重渲）。
3. 另两道门（聊天口：`.sih/keys.toml` 声明的 tower_onnx 模型件不在盘；执法登记：台账对 HEAD／干净树有要求）与基线同族，属环境／时点红，本批未加剧（基线名单 3 道红：聊天口、执法登记、真机运行时）。

> 注：close 自身会把这两趟门禁读数追加进 `core/law/gate-ledger.ndjson`。该行是本轨范围外的生成物，我已把它恢复到 HEAD（未提交），台账落盘留给合并时点的统一跑。

## 七、坑

- 32 条公式全部挤在 `comp.toml` 一本里，既有 case 分散在「批一～批四」四段；追加时靠段尾定位，编辑器的唯一匹配约束会因同名 `fn` 条目（如 `dup(false)`、`suspect(true)` 在 B4-01 与 B5-08 重复）而报多匹配——处理办法是带 `note` 行一起做锚点。
- 求值器**不做短路**（`∧` 两侧都求值），所以每条 case 的 `fn` 表要把会走到的项**全给齐**，缺一项就是 `解释表缺项` 红——这也是本批每条 case 都写全 `fn` 的原因。
- `--selftest` 的口径是「取反后必须全红」，所以 PASS 行恰恰是「每条期望都承重」的证明；它不是「一键变红」的开关。

## 八、没做完 / 下一步

- **没做完**：未 merge（按令）；两处派生投影未重渲（越界，见 §五）。
- **下一步**：合并评审时先重渲两处投影（视图、assay-support）再跑全量面 `py/gates.py`；随后决定是否为「每条公式两臂齐全」立判据。
