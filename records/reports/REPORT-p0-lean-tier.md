# P0 立法轨（law/p0-lean-tier）收工报告

**一句话**：两件裁定已由 ruling 设备渲出并各自单独提交（lean-semantic-tier、falsify-first），ruling／header-claims／guide 三处验收全绿，全量门 26/27 绿（唯一红＝本机缺 tower_onnx 的环境预存红）；close 因「纯法源分支无 runtime 考题件」与「提交主题模板」3/5 红，属流程口径而非本批内容红。

## ① 做了什么

- 先读 `AGENTS.md` 全文与三件来源裁定：`core/law/rulings/lean-gate.md`、`axiom-upgrade.md`、`lean-auto.md`；另取 `ax-append-scope.md`、`semantic-gate-law.md` 等已签件对照形制。
- 按 ruling 设备的正规流程落件（非手写）：
  1. 在仓外临时目录写草稿 TOML（`slug`／`title`／`section`／`source`）；
  2. `python3 py/ruling.py render <draft.toml>` 由设备渲成 `core/law/rulings/<slug>.md`；
  3. 状态按用户 2026-12-02 已同意，草稿标 `已签发`，设备渲出即生效形（无「（待签）」后缀）。
- 新增两件裁定：
  - `core/law/rulings/lean-semantic-tier.md`——核心档（零依赖／秒级／覆盖全部在册公式骨架，签发时 254 条）与分析档（可引 Mathlib、只进 CI、只服务收敛／度量／ε／导数／积分／概率／稳定性七域）；取代 `lean-gate` §五「不引 Mathlib」绝对禁令，改为「按域引、按档隔离、核心档不受污染」；三条硬约束＝分析档不得被核心档 import（机械扫即红）、核心档构建红线 60 秒、两档分目录（`core/law/axioms/` 与 `core/law/axioms/analysis/`）分证书档位（proof 路径前缀即档位）。`lean-gate.md` 正文一字未改、旧裁定留痕不删。
  - `core/law/rulings/falsify-first.md`——条文入库前置三关：①每条公式至少一条 `expected=false` 见证；②每条 `derived_from` 边过有限模型反例搜索；③升格定理先试证伪字面读法、再证收窄陈述（先例＝`core/law/axioms/AX-APPEND.lean` 第 0 节）。豁免只认模型书显式 `tautology = true` 加理由，不认遗漏；存量不追改语句与身份，记录按覆盖账补、补不出且非恒真如实留红。
- 生成物随动：`AGENTS.md` 由 `python3 py/guide.py --agents` 重渲（裁定 80→82），非手改。
- 未改 `py/` 任何代码、未改任何其他法源件、未改模型书与证书 schema。
- 细粒度提交两笔（一件裁定一签）＋一笔台账清位＋本报告一笔；未 merge master。

## ② 验收命令与真实输出

### 单命令直跑验收（任务指定）

```
$ env PYTHONPATH=py python3 py/ruling.py check
  裁定 82 件，格式与引用全绿
{"tool": "ruling", "status": "ok", "detail": {"rulings": 82}, "forms_pending": []}
EXIT=0

$ env PYTHONPATH=py python3 py/header_claims.py --check
  [PASS] H-1 ← locator_derived_at_load（implemented）
  [PASS] H-2 ← registry_full_file_hash（implemented）
  [PASS] H-3 ← unknown_kind_at_entry（implemented）
  [PASS] H-4 ← verify_structural_only（declared-limit）
  [PASS] H-5 ← drop_summarize_is_plain_drop（declared-limit）
  [PASS] H-6 ← derived_derivation_shape_only（declared-limit）
  [PASS] H-7 ← reason_code_literals_in_closed_set（implemented）
  [PASS] H-8 ← spent_tokens_sums_ledger（implemented）
  8 条声明 × 8 个检查／3 条候办：绿（锚点在位、检查真跑、负例五型自证）
{"tool": "header-claims", "status": "ok", "detail": {"claims": 8, "checks": 8, "todos": 3, "failed": []}, "forms_pending": []}
EXIT=0
```

### 附带验收

```
$ env PYTHONPATH=py python3 py/guide.py --check
guide --check 绿：注册表对盘对表、usage 机械抄、AGENTS 新鲜度三查过；负例四型自证可杀。
{"tool": "guide", "status": "ok", "detail": "三查＋负例四型", "forms_pending": []}
EXIT=0
```

### 全量门（提交后干净树跑；按编排令只保留本次读数，不再补跑）

```
$ env PYTHONPATH=py python3 py/gates.py
  …（前 20 道 PASS，略）
  [FAIL] 聊天口  ← [model-assets] 拒载点名：tower_onnx：缺件（缺件：不在盘）
  …（严酷/防漂/执法登记/模型覆盖/真机运行时/接门 PASS）
  27 道门：26/27 绿
{"tool": "gates", "status": "reject", "detail": {"failed": ["聊天口"]}, "forms_pending": []}
EXIT=1
```

唯一红为「聊天口」：本机缺本地模型件 `tower_onnx`（环境预存红，非本批引入；同仓既有裁定 semantic-gate-law 已记录本 worktree 无本机暗格导致的同类预存红）。第一趟曾因门禁台账未随新 HEAD 刷新而「执法登记」红，在干净树重跑一次后台账刷新、该门转绿；之后按编排令未再起全量门。

### taskbook close（原样）

```
$ env PYTHONPATH=py python3 py/taskbook.py close --worktree /Users/moc/workspaces/SiAgent/sihankor-wt-p0-lean-tier --branch law/p0-lean-tier --base master
收口闸 close：/Users/moc/workspaces/SiAgent/sihankor-wt-p0-lean-tier（分支 law/p0-lean-tier／基线 master）
基线红名单来源：台账最近一行（commit=2c3f75cd）（1 道红）
  ✗ 分支相对 master 有提交且 diff 含考题文件——diff 里没有考题件（找 ['runtime/tests/test_*.py', 'runtime/proofs/**', 'experiments/rigs/**/test_*.py']）
      复现：git log --oneline master..HEAD && git diff --name-only master...HEAD
  ✗ 考题实跑绿（对新考题件跑 discover）——没有可跑的考题件名（test_*.py）
      复现：cd runtime && python3 -m unittest discover -s tests -k <考题件名>
  ✓ gates 两趟对照（第二趟不劣于基线红名单）——第二趟不劣于基线（红 1 道：聊天口；基线来源：台账最近一行（commit=2c3f75cd））
  ✓ 补笔检查（guide --agents 重渲 diff 空＋handbook --check）——重渲 diff 空＋handbook --check 绿
  ✗ commit 信息含批号/规范前缀——末笔提交主题行不合固定模板（样例：feat: mr-shadow 影子批三件全落）：feat(law): 立 RUL falsify-first——条文入库前置三关，豁免只认声明
      复现：git log -1 --format=%s
── 合计：3/5 项红（close 只核验，不合并）
{"tool": "taskbook", "op": "close", "status": "reject", "detail": {"checks": [{"ok": false, "detail": "diff 里没有考题件（找 ['runtime/tests/test_*.py', 'runtime/proofs/**', 'experiments/rigs/**/test_*.py']）", "id": "commits", "label": "分支相对 master 有提交且 diff 含考题文件", "kind": "git_commits", "repro": "git log --oneline master..HEAD && git diff --name-only master...HEAD"}, {"ok": false, "detail": "没有可跑的考题件名（test_*.py）", "id": "exam_run", "label": "考题实跑绿（对新考题件跑 discover）", "kind": "unittest_discover", "repro": "cd runtime && python3 -m unittest discover -s tests -k <考题件名>"}, {"ok": true, "detail": "第二趟不劣于基线（红 1 道：聊天口；基线来源：台账最近一行（commit=2c3f75cd））", "second": ["聊天口"], "baseline": ["聊天口"], "id": "gates_compare", "label": "gates 两趟对照（第二趟不劣于基线红名单）", "kind": "gates_twice", "repro": "python3 py/gates.py && python3 py/gates.py"}, {"ok": true, "detail": "重渲 diff 空＋handbook --check 绿", "id": "supplement", "label": "补笔检查（guide --agents 重渲 diff 空＋handbook --check）", "kind": "supplement_check", "repro": "python3 py/guide.py --agents && git diff --exit-code -- AGENTS.md && python3 runtime/bin/sih handbook --check"}, {"ok": false, "detail": "末笔提交主题行不合固定模板（样例：feat: mr-shadow 影子批三件全落）：feat(law): 立 RUL falsify-first——条文入库前置三关，豁免只认声明", "id": "commit_prefix", "label": "commit 信息含批号/规范前缀", "kind": "commit_prefix", "repro": "git log -1 --format=%s"}], "failed": 3, "baseline": ["聊天口"], "baseline_source": "台账最近一行（commit=2c3f75cd）"}
卡在：本题材是纯法源（只增 md 裁定），不新增 runtime 考题件；close 的 commits／exam_run 两项按设计要求 diff 内的 test_*.py，因此必红。commit_prefix 另因 merge-review 模板不接受 `feat(law):` 作用域前缀（样例形为 `feat: …`）而红；内容本身无红。
EXIT=1
```

## ③ 哪几处需要人签（packet hash）

- **本批无签核包（packet）**：`env PYTHONPATH=py python3 py/signoff.py check` 在施工前后均 98/98 全绿（237 事件／143 包），本批只新增两份裁定 md，未触碰模型书、记录、资产声明，未产生新包，故无 packet hash。
- 两份裁定按用户 2026-12-02 已同意，由 ruling 设备渲为「已签发」形；末行均为 `来源：2026-12-02 用户裁定（…）`。若治理口径要求「立法必须另留人签痕迹」，请主编排在合并时按授权链补记；本代理未伪造签名人。
- 需要人拍板的只有一件：**close 的 3/5 红是否为纯法源批的合法基线**（见 ④⑤），以及合并主题按模板改为 `feat: …` 形。

## ④ 发现的坑

1. **AGENTS 数字随裁定数漂**：新增两件后 `guide --check` 立即红（80≠82）。必须跑 `python3 py/guide.py --agents` 重渲，不能手改；已随第二笔提交。
2. **门禁台账自陈旧**：`core/law/gate-ledger.ndjson` 的最新行 commit 永远只能等于「跑门时的 HEAD」，任何提交后都会 stale 一次，须在干净树重跑一次 gates 才转绿；首趟「执法登记」红即此因，不是接线坏。
3. **close 的考题硬门槛不适配纯法源批**：`exam_globs` 只收 `runtime/tests/test_*.py` 等，纯裁定分支没有考题件时 commits／exam_run 必红；要么补一条法源考题（如裁定格式／取代关系的机检），要么给纯法源批开 close 口径。
4. **merge-review 提交模板与「作用域前缀」冲突**：`feat(law): …` 过不了 `lint_commit_msg`，样例要求 `feat: …`；施工时按任务「写清为什么」用了作用域前缀，close 因此红一条。合并前可改题或扩模板。
5. **聊天口环境红**：`tower_onnx` 缺件（不在盘），与 `semantic-gate-law` 记录的同类本机缺件一致；非本批引入。
6. **编排令下的节奏**：close 内部已跑两趟全量 gates；收到「不要再跑第二趟」令后未再起任何全量门，也未为令改代码。

## ⑤ 没做完的

- 两件裁定只立判据，**机械执法未实现**：分析档 import 扫描、核心档 60 秒计时、目录／证书档位机核、`expected=false` 逐条覆盖、`derived_from` 有限模型反例搜索、`tautology` 声明机核，全部候接门批；裁定正文已如实写「未实现前人工核」。
- `core/law/axioms/analysis/` 目录未创建（当前无分析档证明，空目录无意义）。
- 存量 254 条公式的 `expected=false` 见证未补；按裁定存量不追改身份、按覆盖账补，本批不动数据。
- close 未全绿（3/5），未 merge master（按令由主编排统一合并）。

## ⑥ 下一步建议

1. 主编排合并本分支后，统一跑一次干净树全量门，让门禁台账落一行新 HEAD、把「执法登记」稳定在绿；「聊天口」按环境已知红入基线。
2. 接门批落机械执法：先做最便宜的两件——核心档 import 黑名单扫描＋核心档构建 60 秒计时；再做 `expected=false` 覆盖门与 `derived_from` 有限模型反例搜索；`tautology` 声明先做 schema 收编。
3. 为纯法源批补一条裁定考题（如 ruling 形制＋取代关系可解析），让 close 的 commits／exam_run 有合法落点；同时把 merge-review 主题模板与「作用域前缀」二选一统一。
4. 分析档首份证明落地时，按 `lean-semantic-tier` §二③ 建 `core/law/axioms/analysis/` 并验证 proof 路径即档位。
