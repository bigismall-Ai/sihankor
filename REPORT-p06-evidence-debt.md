# P0.6 公理证据欠账（evidence-debt）交付报告

> 轨道：P0.6 公理证据欠账　｜　工作树：`sihankor-wt-p06-evidencedebt`　｜　分支：`feat/p06-evidence-debt`
> 基底：`integ/p0-p6`　｜　席位：D 席（opencode / DeepSeek）　｜　日期：2026-12-02

## 〇、一句话结论

**8 条公理现算：6 条有 Lean 证明（proof）、2 条无任何证据（none：AX-GLOSS、AX-LEX）；欠账 2 条，证书门每次正常跑都在最后一行挂黄提醒，guide 自报面同一句；退出码仍是 0（改动前也是 0），28 道门里 26 绿、2 红与基线红名单一致（聊天口、执法登记），欠账没有把任何门弄红。**

## 一、这事为什么开始

用户 2026-12-02 裁定原话：**「人定公理的方向是对的，但是人定的东西一定要有实验证据，可以递延，不报红阻塞，但是挂黄，每次都必须提醒公理不够鲁棒。」**

即：人签的公理（选择，不是推导）必须有实验证据；证据可以后补，**不许拿红门/退出码阻塞在制批**，但也不许装作没这回事——每次跑证书门都必须把「哪几条公理证据不够、欠了多久」亮在明面上。本批就是把这条裁定落成一张现算的「证据欠账面」。

## 二、做了什么

### 2.1 档位现算（不手维护）

`py/certificates.py` 新增证据档位面，扫 `core/law/axioms/*.toml` 按固定次序定档、只升不降：

| 档位 | 判据 |
|---|---|
| `proof` | 有 certificate 且 `prover == "lean4"` |
| `property` | 有 certificate 且 prover 是性质测试类（property／prop-tests／hypothesis／quickcheck 等识别词） |
| `counterexample` | 无证书，但反例搜索台账记「扫过且未找到反例」（有限模型，不等于证明） |
| `none` | 无任何证据（证书在但验书记名认不出也记 none——不猜档） |

- **欠账＝档位低于 `proof` 的公理。**
- **欠账年龄**：签发日优先（裁定档已去日期，拿不到）→ 仓内 git 首见提交日（文件名 glob 跨历史搬家）→ 退 mtime 并标注来源。今日 8 条全部取到「首见提交 2026-10-21」。
- **经手笔数**：git 全史触碰该公理件的提交数（取不到就不写，绝不瞎编批次号）。
- **反例搜索台账缺省为空**：`py/derive_check.py` 现扫公式推导边、不扫公理语句，故今日公理面无此档来源（缺件即未扫，fail-closed，不默认绿）；将来 derive-check 出公理级台账，经 `scans` 参数接入即可，档位逻辑不用改。

### 2.2 每次提醒（不藏 detail、不要额外参数）

- `py/certificates.py` 正常跑门时，**stdout 最后一行**固定是黄提醒（JSON 行在它上一行；退出码不变）。
- `py/guide.py` 自报面（无参 stdout 摘要，非 AGENTS 渲染面——避免每日年龄变化把生成物新鲜度门弄红）追加**同一句**。
- 代码注释与文件头注明写：**欠账不改变退出码、不阻塞任何门、不改变 status 红绿判定**，防后人「顺手」改成红。

### 2.3 负例自证

- 工具内 `--selftest`（随门常跑）新增证据面四档＋欠账过滤＋提醒行自证：proof 不进欠账、none 进欠账且点名、counterexample 记档且仍算欠账。
- 实验考卷 `experiments/rigs/p06_evidence_debt/test_evidence_debt.py`（五题）：现算基线 8/6/2、proof 不进欠账、none 进欠账、counterexample 仍欠账、真跑门退出码 0 且末行提醒、guide 自报面同句在场。

## 三、现算档位表（8 条逐条，2026-12-02 现跑）

| 公理 | 档位 | prover | 欠账起点（来源） | 欠账天数 | 经手提交 |
|---|---|---|---|---|---|
| AX-ALPHA | proof | lean4 | 2026-10-21（首见提交） | 42 | 4 |
| AX-APPEND | proof | lean4 | 2026-10-21（首见提交） | 42 | 6 |
| AX-CANON-SUBSET | proof | lean4 | 2026-10-21（首见提交） | 42 | 4 |
| **AX-GLOSS** | **none** | — | 2026-10-21（首见提交） | **42** | 3 |
| AX-HASH | proof | lean4 | 2026-10-21（首见提交） | 42 | 5 |
| **AX-LEX** | **none** | — | 2026-10-21（首见提交） | **42** | 4 |
| AX-PAIRING | proof | lean4 | 2026-10-21（首见提交） | 42 | 4 |
| AX-REP | proof | lean4 | 2026-10-21（首见提交） | 42 | 4 |

读数与基线一致：**8 条公理＝6 proof＋2 none，欠账恰为 AX-GLOSS、AX-LEX**；未改任何公理件凑数。

## 四、提醒真实样例（原样粘贴）

证书门末行：

```
⚠ 公理证据欠账 2 条（AX-GLOSS 无证据·欠 42 天·首见提交 2026-10-21·经手 3 笔提交；AX-LEX 无证据·欠 42 天·首见提交 2026-10-21·经手 4 笔提交）——公理证据不足，鲁棒性未验证
```

guide 自报面末行（红线指针之后）：

```
⚠ 公理证据欠账 2 条（AX-GLOSS 无证据·欠 42 天·首见提交 2026-10-21·经手 3 笔提交；AX-LEX 无证据·欠 42 天·首见提交 2026-10-21·经手 4 笔提交）——公理证据不足，鲁棒性未验证
```

## 五、验收输出

### 5.1 证书门（退出码与改动前相同＝0，末行提醒）

```
$ env PYTHONPATH=py PATH="$HOME/.elan/bin:$PATH" python3 py/certificates.py
  ...
  证书 6 张，6 绿；红因：证明失败 0／环境缺件 0／未跑 0／axioms 未解析 0；sorry 命中 0
{"tool": "certificates", "status": "ok", ... "evidence_debt": 2}, "forms_pending": []}
⚠ 公理证据欠账 2 条（AX-GLOSS 无证据·欠 42 天·首见提交 2026-10-21·经手 3 笔提交；AX-LEX 无证据·欠 42 天·首见提交 2026-10-21·经手 4 笔提交）——公理证据不足，鲁棒性未验证
退出码 0（改动前同为 0）
```

### 5.2 负例自证

```
$ env PYTHONPATH=py python3 py/certificates.py --selftest
  负例自证绿：sorry／admit 坏料必红、合法符号名与注释必绿、解析器与红因可区分；证据档位四档与欠账提醒可杀
{"tool": "certificates", "status": "ok", "detail": {"selftest": "green"}, "forms_pending": []}
退出码 0

$ python3 -m unittest discover -s experiments/rigs/p06_evidence_debt -p 'test_*.py'
test_baseline_computed_not_hand_maintained ... ok
test_counterexample_scan_is_tier_but_still_debt ... ok
test_gate_last_line_reminder_and_exit_unchanged ... ok
test_no_evidence_axiom_in_debt_and_reminded ... ok
test_proof_axiom_not_in_debt ... ok
Ran 5 tests ... OK
```

### 5.3 guide --check 与 --agents

```
$ env PYTHONPATH=py python3 py/guide.py --check
guide --check 绿：注册表对盘对表、usage 机械抄、AGENTS 新鲜度三查过；负例四型自证可杀。
退出码 0

$ env PYTHONPATH=py python3 py/guide.py --agents
已渲 AGENTS.md（生成物·勿手改；新鲜度归 --check 执法）
（重渲后 git diff 为零——本批未改叙述面）
```

### 5.4 gates（跑一次，红门对照基线）

```
$ env PYTHONPATH=py PATH="$HOME/.elan/bin:$HOME/.cargo/bin:$PATH" python3 py/gates.py
  [PASS] 证书
  [PASS] 自报
  [FAIL] 聊天口  ← [model-assets] 拒载点名：tower_onnx：缺件（缺件：不在盘）
  [FAIL] 执法登记  ← ["门禁台账过旧：最新行 commit 08ee4296ee9c ≠ HEAD b09202dd0547——在 HEAD 干净树上重跑 py/gates.py", …]
  28 道门：26/28 绿
{"tool": "gates", "status": "reject", "detail": {"failed": ["聊天口", "执法登记"]}, "forms_pending": []}
退出码 1
```

**基线对照**：台账最近一行（commit `08ee429`，本轨起跑前）红名单同为 **聊天口、执法登记** 两道。本批跑完红名单一字未增：证书门、自报门均 PASS；**欠账没有把任何门弄红**（欠账只改 stdout 黄提醒与 JSON detail 的只读字段，不碰退出码与 status）。执法登记的「台账过旧」是起跑前台账未更新到本 HEAD 的时序现象，本趟跑门已落 HEAD 行（见下条），非本批引入。

## 六、收口（close）

```
$ env PYTHONPATH=py python3 py/taskbook.py close --worktree /Users/moc/workspaces/SiAgent/sihankor-wt-p06-evidencedebt \
    --branch feat/p06-evidence-debt --base integ/p0-p6
  ✓ 分支相对 master 有提交且 diff 含考题文件——5 笔提交；考题件：experiments/rigs/p06_evidence_debt/test_evidence_debt.py
  ✓ 考题实跑绿（对新考题件跑 discover）——考题实跑绿：test_evidence_debt:绿
  ✓ gates 两趟对照（第二趟不劣于基线红名单）——第二趟不劣于基线（红 2 道：聊天口、执法登记）
  ✓ 补笔检查（guide --agents 重渲 diff 空＋handbook --check）——重渲 diff 空＋handbook --check 绿
  ✓ commit 信息含批号/规范前缀——前缀「docs」＋批号描述在位＋主题行合固定模板
── 合计：0/5 项红（close 只核验，不合并）
{"tool": "taskbook", "op": "close", "status": "ok", ..., "failed": 0}
```

## 七、提交

1. `cbeab07 feat: 公理证据档位现算——proof/property/counterexample/none 只升不降，欠账年龄与经手笔数现抽`
2. `015d2bb feat: 欠账黄提醒接线——证书门末行恒挂提醒，guide 自报面同句；不改退出码不阻塞门`
3. `b09202d test: 证据欠账负例自证——四档可杀＋真跑门末行提醒＋实验考卷五题`
4. `43c7ab0 docs: P0.6 证据欠账报告与门禁台账落盘（8 条档位表、提醒样例、gates 基线对照）`
5. `5c6bca2 docs: 补笔——报告入根目录后 AGENTS 重渲（地图根文件行）与收口门禁台账落行`
6. 收口门禁台账行随最后一笔 docs 落盘。

## 八、坑

- **报告落根目录会让 AGENTS 地图行过期**：`guide` 的根文件清单是 git 跟踪事实现抽，新增 `REPORT-p06-evidence-debt.md` 后必须重渲 AGENTS 并提交，否则 close 的补笔检查红（首趟 close 就红在这里，第二趟修好）。

- **裁定档没有日期**（`裁定去掉日期与序号` 批把日期拿掉了），签发日取不到，只能退回 git 首见提交日——报告与提醒里逐条标注了来源。
- **公理件搬过家**：按当前路径 `git log` 只能看到搬家那一笔（AX-GLOSS 只数到 1 笔）；改用文件名 glob `*AX-XXX.toml` 跨历史路径，才拿回真实首见（2026-10-21）与经手笔数。
- **提醒放最后一行与「stdout 末行 JSON」惯例冲突**：裁定要求「最后一行必须是提醒」，本件让提醒压 JSON 一行；仓库内无消费者解析末行 JSON（gates 只看退出码），已实测不影响任何门。若将来出现末行 JSON 解析器，须先改消费方再动本约定。
- **guide 提醒放在 stdout 摘要而非 AGENTS 渲染面**：AGENTS 是新鲜度门执法的生成物，欠账天数每天变，放进去会天天判「AGENTS 陈旧」——选改动最小且不制造假红的落点。
- **反例搜索档今日无数据源**：derive-check 扫推导边、不扫公理语句；本批按「缺件即未扫」处理（none），没有假装它扫过。档位逻辑已支持台账接入。
- **gates 首趟执法登记红是台账时序**：该门要求台账最新行 commit＝＝HEAD，跑门落行发生在门检查之后，所以在旧 HEAD 上首跑必红一次；本趟已把 HEAD 行落盘。基线红名单里本来就有它，不新增红。

## 九、下一步

1. **补 AX-GLOSS／AX-LEX 证据**：优先给 AX-LEX（封闭词表纪律）挂性质测试证书（`prop-tests` 类验书记名，证据档，不冒充证明）；AX-GLOSS 需要先把语句口径对到可求值形式，再接有限模型反例搜索或 Lean。
2. **derive-check 出公理级台账**：给 `--axioms` 形参数产「公理→扫过/反例/未判定」台账，`certificates.evidence_rows(scans=…)` 即可接上 counterexample 档。
3. **提醒随证据递减自动降噪**：补一条证据档位升一档，欠账条数与天数现算自然回落，无需改代码。
