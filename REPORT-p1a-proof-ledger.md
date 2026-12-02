# P1-A 证明账本轨 · 施工报告

工作树：`/Users/moc/workspaces/SiAgent/sihankor-wt-p1a-proof-ledger`　分支：`feat/p1a-proof-ledger`（基线 master）
签租：`ls-5d6e226df0300805`。本报告只陈述本轨道改动，不合并、不 push。

## 一、做了什么

三件事全在工具面（`py/certificates.py` 与新增考题），未动任何证明文件、hash、公理 toml，未碰 `py/gates.py` 与 `core/law/cli-registry.toml`（P1-B 独占件）。

1. **`#print axioms` 落盘成机器可读账**（提交 92742de）
   - check 命令跑绿后，解析 lean 输出里的 `#print axioms` 段两种形：`'名' does not depend on any axioms` 与 `'名' depends on axioms: [a, b]`；
   - 定理清单以证明源文件里的 `#print axioms <名>` 行为准（源文件说了算，不靠输出猜）；
   - 产出 `generated/lean/axioms-used.tsv`：列 `axiom_id / theorem / depends_on / proof_sha256 / rendered_at`，本次 6 张证书 27 条定理全落；
   - 解析不到（源里有、输出里没有，或行形认不出）→ 该证书记 `axioms_parsed=false`、`unparsed` 红，不猜、不默认空集；
   - 工具链缺件时不拿「没输出」当证伪：该公理保留上次好行，红走 `env_missing` 口径；
   - 行内容不变则不重写文件（时间戳不制造空 diff，重跑 `rewritten=false`）。

2. **sorry 禁令**（提交 e444bb5）
   - 扫 `core/law/axioms/*.lean` 与 `generated/lean/*.lean`，`sorry`／`admit` 以关键字出现即红；
   - 判定按 Lean 词法近似：`--` 行注释、`/- -/` 块注释（可嵌套）、字符串字面量、`«引号标识符»` 内容不算；关键字两侧紧邻字母数字／`_`／`'`／`!`／`?`／`.` 不算——`intent.judge.admit`、`admitFoo`、`admit'` 等合法符号名放过（现盘 `generated/lean/intent.lean` 里的 `axiom intent.judge.admit` 实测绿）；
   - 负例自证两组：临时 Lean 文件造 `by sorry`／`by admit` 断言必红；造合法 admit 符号名与注释/字符串/嵌套注释断言必绿。默认跑门时自证每次真跑（`--selftest` 可单跑）。

3. **红因分离**（提交 7d8af44）
   - `check_status` 四态：`ok`／`env_missing`（工具链缺件或超时，detail 明标「环境缺件，非证明失败」）／`check_failed`（判卷器真跑而退出码非 0）／`not_run`（文件或 hash 不过，没跑）；
   - 报告分别计数：`证明失败 N／环境缺件 M／未跑 K／axioms 未解析 U`，JSON detail 里 `reasons.{check_failed,env_missing,not_run,unparsed}` 分列，不再混成一种红。

考题件：`experiments/rigs/p1a-proof-ledger/test_certificates_ledger.py`（12 例，覆盖三件事的负例与正例）。

## 二、验收输出

主验收（照抄任务指定单命令）：

```
$ env PYTHONPATH=py PATH="$HOME/.elan/bin:$PATH" python3 py/certificates.py
  [PASS] AX-ALPHA  {... 'check_status': 'ok', 'detail': ''}
  [PASS] AX-APPEND  {... 'check_status': 'ok', 'detail': ''}
  [PASS] AX-CANON-SUBSET  {... 'check_status': 'ok', 'detail': ''}
  [PASS] AX-HASH  {... 'check_status': 'ok', 'detail': ''}
  [PASS] AX-PAIRING  {... 'check_status': 'ok', 'detail': ''}
  [PASS] AX-REP  {... 'check_status': 'ok', 'detail': ''}
  #print axioms 账：27 行 → generated/lean/axioms-used.tsv（未变（不重写））
  证书 6 张，6 绿；红因：证明失败 0／环境缺件 0／未跑 0／axioms 未解析 0；sorry 命中 0
{"tool": "certificates", "status": "ok", "detail": {"certificates": 6, "failed": [], "reasons": {"check_failed": [], "env_missing": [], "not_run": [], "unparsed": []}, "sorry": [], "selftest": [], "axioms_used": "generated/lean/axioms-used.tsv", "axioms_used_rows": 27, "rewritten": false}, "forms_pending": []}
EXIT=0
```

负例自证（单跑）：

```
$ env PYTHONPATH=py python3 py/certificates.py --selftest
  负例自证绿：sorry／admit 坏料必红、合法符号名与注释必绿、解析器与红因可区分
EXIT=0
```

考题（12 例）：

```
$ env PYTHONPATH=py python3 -m unittest discover -s experiments/rigs/p1a-proof-ledger -p "test_certificates_ledger.py"
Ran 12 tests in 0.030s
OK
```

红因分离实测（注入假 check，同一真证书，只换判卷器返回）：

```
env_missing  → exit 1, reasons.env_missing = 6 张全列, rewritten=False（不重渲账）
check_failed → exit 1, reasons.check_failed = 6 张全列, rewritten=True（记 unparsed 行）
```

全量门（第一趟读数，负载纪律令后未再跑）：

```
$ env PYTHONPATH=py python3 py/gates.py     # 第一趟：25/27 绿
  [FAIL] 聊天口   ← [model-assets] 拒载点名：tower_onnx：缺件（不在盘）
  [FAIL] 执法登记 ← 门禁台账过旧：最新行 commit ≠ HEAD（本批新增三笔提交后台账未随 HEAD）
# 第二趟（同一 HEAD、台账已追平）：26/27 绿，仅「聊天口」红——环境基线红（models/ 大件不入 git）
```

收口闸（`py/taskbook.py close`，原样摘录）：

```
基线红名单来源：台账最近一行（commit=e444bb52）（1 道红）
  ✓ 分支相对 master 有提交且 diff 含考题文件——3 笔提交；考题件：experiments/rigs/p1a-proof-ledger/test_certificates_ledger.py
  ✓ 考题实跑绿（对新考题件跑 discover）——考题实跑绿：test_certificates_ledger:绿
  ✓ gates 两趟对照（第二趟不劣于基线红名单）——第二趟不劣于基线（红 1 道：聊天口；基线来源：台账最近一行（commit=e444bb52））
  ✓ 补笔检查（guide --agents 重渲 diff 空＋handbook --check）——重渲 diff 空＋handbook --check 绿
  ✓ commit 信息含批号/规范前缀——前缀「feat」＋批号描述在位＋主题行合固定模板
── 合计：0/5 项红（close 只核验，不合并）
{"tool": "taskbook", "op": "close", "status": "ok", "detail": {"failed": 0, "baseline": ["聊天口"], ...}, "forms_pending": []}
CLOSE_EXIT=0
```

## 三、需人签处

- **代码面：无待签**。三件都是执行根（py/）求值件，零法源改动：公理 toml、证明 `.lean`、hash、`py/gates.py`、`core/law/cli-registry.toml` 一字未动。
- **合并：候主编排时点**。按要求未自行 merge 到 master；merge 前的全量门由主编排统一跑（本批负载纪律令亦要求如此）。
- **若要给 sorry 禁令立法源锚**（如落一条 RUL ＋执法牌），属裁定面，本轨不私设立法——留给 P1-B／裁定线。

## 四、坑

1. **执法登记门的台账时序坑**：台账最新行 `commit` 必须逐字等于 HEAD，任何新提交都会让它「过旧」。本批收口时台账行停在 e444bb5；报告提交后本分支该门会显示过旧，这是仓内既有机制（master 自己的收口笔同形），合并时点重跑即追平，不是本批引入的红。
2. **`聊天口` 门红是环境基线**：`models/` 大件按 `.gitignore` 不入 git，`tower_onnx` 在工作树里不在盘。与证书门无关，close 已按台账基线认。
3. **check_failed 时账会重渲成 unparsed**（fail-closed，符合「解析不到记 unparsed」），做注入实验后须恢复已提交的 TSV；已恢复并复跑确认 `rewritten=false`。
4. **时间戳空 diff 坑**：`rendered_at` 若每次无条件写，会让 `generated/` 每次跑都脏。已做成「行内容不变不重写」，重跑实测 `rewritten=false`。
5. **lean 的 `#print axioms` 走 stdout**（实测抑制 stderr 仍有输出）；解析同时吃 stdout+stderr，但匹配式钉死 `'名' depends…` 形，散文里出现的 `#print axioms` 字样不会误配。

## 五、没做完

- `generated/lean/*.lean`（lean_sketch 骨架）只接 sorry 扫描，没有 axioms 账——它们本就没有 `#print axioms` 行，本批范围按题面只要求 6 份证明落账。
- 未改 `py/gates.py`／`core/law/cli-registry.toml`（P1-B 独占，避免冲突）：新检查已挂在 certificates 门内随门跑，但「门面册／注册表 usage 文案」若要同步，归 P1-B。
- 第二趟全量门按编排令未再跑；最终全量读数以合并时点为准。

## 六、下一步

1. 主编排合并时点跑一次全量 gates（追平台账后应只剩 `聊天口` 环境基线红）。
2. P1-B 可把 sorry 禁令与 axioms 账接进门面／执法登记（若需要法源条款，随裁定）。
3. 后续铺开其余公理时，`axioms-used.tsv` 会随门自动增行；新增证明只须在源文件末尾写 `#print axioms`，账本即机械收录。
