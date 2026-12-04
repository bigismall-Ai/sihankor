# F3 补签收口（L2 完整泛型＋N1 agent-runtime＋page-ledger 政策笔）

> 分支：`chore/lawcov-backfill`（租约 `ls-083f7053b6e5bfd3`，holder=`d`，run_id=`orch-f3`，基底 `master` `3aabb2c9`）
> 性质：**补账，不是重做改动**。本报告单列 §六「补签的性质」，请先读那一节再读读数。

## 〇、前因后果（大白话版）

**为什么开始**：F1／F2 落地后，新门 `py/lawcov.py` 查出一笔旧账——L2（完整泛型）与 N1（agent-runtime 收口）当年是在分支工作树里提交、再整批 `git merge` 进主干的；本仓只有 `pre-commit`、没有 `pre-merge-commit`，所以签核门被整批绕过。外加另一窗口的 `37f47140`（page-ledger 政策修复）也动了法源面。F2 的门如实点名这 16 笔提交、49 项变更没有已签事件覆盖。

**本批做了什么**：不重改 L2／N1／page-ledger 的任何条文，只给这三段历史补证据包并签名：L2、N1 各一张 E1 证据包（七件现算），page-ledger 一张 D1 六件套包（政策面，按政策必须人签）。另修掉补账时撞出的 `lawcov` 盲点：人签事件按 schema 不记 `changes`，导致「必须人签」的政策类变更永远无法被门看见（详见 §五）。

**结果**：`lawcov check` **绿**（32 笔法源提交、0 项未覆盖）；`signoff check` **151/151**；`gates` **31/31**（本仓现有 31 道门，不是 30；含 F1 类型层负例与 F2 法源覆盖）。

**下一步**：本树不 merge；由主编排复核 §五 的 `lawcov` 修补后走 `taskbook close --base master`。

---

## 一、权威红名单（自己跑出来的，不抄发车数）

命令：

```
env PYTHONPATH=py python3 py/lawcov.py check
```

基线 `9b8b65c4`，HEAD `3aabb2c9`。实测 **16 笔提交、49 项变更**：

| 批次 | 提交 | 缺项 |
|---|---|---|
| L2 | `0a26e162` B2 | `symbols:count` |
| L2 | `6ea75949` B3a | `symbols:spec` |
| L2 | `af525129` B3b | `symbols:gate` |
| L2 | `52484e08` B3c | `symbols:prov` |
| L2 | `fe36543e` B4a | `symbols:invoked` |
| L2 | `3abad5c6` B4b | `symbols:impls` |
| L2 | `50e38db2` B4c | `symbols:object_state` |
| L2 | `1788ffe1` B4d | `symbols:resolvable` |
| L2 | `b789ac0b` B5b | `symbols:edge.all` |
| L2 | `2f14016d` merge | 上述 9 项 |
| N1 | `4425820c` | `symbols:invoked` |
| N1 | `e833c71d` | `symbols:declared_effect／declared_risk／plate_at／sess` |
| N1 | `2c2bd0f2` | `AGT-19[expression]`、`AGT-19／29／30／33／34／40`、`LSE-05／14[identity]` |
| N1 | `0e961523` | `symbols:impls` |
| N1 | `f6eb892e` merge | 上述 N1 全部 |
| 另一窗口 | `37f47140` | `policy:core/law/ledger-policy.toml[policy_changed]` |

已覆盖、未重签的：L1（`l1-minigen.json`）、M1、N2、F1（`f1-guard.json`）。

---

## 二、三张补签包

生成脚本：`experiments/rigs/lawcov-backfill/backfill.py`（快照用 `lawcov.snapshot`，按各提交自身 `py/` 读旧法；E1 走 `build_evidence_pack`，D1 走 `build_packet`）。

| 包 | 档 | 算法源窗口 | `packet_hash` | 证据摘要 | 签名 |
|---|---|---|---|---|---|
| `l2-fullgen-backfill.json` | E1 | `0a26e162^ → 2f14016d` | `ph:32b1eaea93f2b8e0` | `ed:5aa7fb76e29639f1` | `delegated_signed`（d，用次 20/500） |
| `n1-agentrt-backfill.json` | E1 | `4425820c^ → f6eb892e` | `ph:39455cbdb215fb46` | `ed:6636a5107a94e7af` | `delegated_signed`（d，用次 21/500） |
| `page-ledger-policy-backfill.json` | D1 | `37f47140^ → 37f47140` | `ph:434b75de26d201c4` | 六件套 | `human_signed`（moc） |

- L2 包的 `changes`：`symbols:count／declared／edge.all／gate／impls／invoked／object_state／prov／resolvable／spec`（含净差 `declared`）。
- N1 包的 `changes`：`AGT-19／29／30／33／34／40`、`LSE-05／14`、`symbols:declared_effect／declared_risk／impls／invoked／kind_of／plate_at／sess`（含净差 `kind_of`）。
- page-ledger 包的 `changes`：`policy:core/law/ledger-policy.toml[policy_changed]`。

> **D1 为什么没有代签**：`policy_changed` 在政策件里属 D1 方向类，政策明文「方向类仍人签」，授权状 `m:b52f906d5e9018e0` 的 `scope` 只有 `E1/E2`、`signals` 也不含 `policy_changed`。本批没有扩授权、没有越界代签，改用 principal `moc` 人签。这一点是补账时发现的真边界（见 §五）。

---

## 三、E1 七件逐项真读数（现算，非占位）

### L2（`ph:32b1eaea93f2b8e0`）

| # | 件 | 读数 |
|---|---|---|
| 1 | `witness_bidirectional` | `ok=true`；受影响 50 条公式逐一有正有反、实跑全过，`missing=[]` |
| 2 | `derive_counterexample` | `ok=true`；扫本批波及边 73／全库 198，`red=[]` |
| 3 | `lean_semantic` | `ok=true`；15 本全 typed、`degrade=0`、`fallback_books=[]`（`baseline=null`：台账上一条内容包是 `delegated_signed`，现行 `_last_evidence_baseline` 只读 `evidence_signed`，故记「首次」） |
| 4 | `identity_wave` | `ok=true`；`changed=[]`、`missing=[]` |
| 5 | `semantic_diff` | `ok=true`；10 行（10 个符号 type 的 from→to） |
| 6 | `expected_false` | `ok=true`；64 条反例逐条列档，`missing_added=[]` |
| 7 | `tide_closure` | `ok=true`、`required=false`（本批无删除，不要求） |

### N1（`ph:39455cbdb215fb46`）

| # | 件 | 读数 |
|---|---|---|
| 1 | `witness_bidirectional` | `ok=true`；19 条受影响公式全过，`missing=[]` |
| 2 | `derive_counterexample` | `ok=true`；扫本批波及边 26／全库 198，`red=[]` |
| 3 | `lean_semantic` | `ok=true`；15 本全 typed、`degrade=0`、`fallback_books=[]` |
| 4 | `identity_wave` | `ok=true`；`changed=[AGT-19, AGT-29, AGT-30, AGT-33, AGT-34, AGT-40, LSE-05, LSE-14]`，8 条均有 rebase 申报，`missing=[]` |
| 5 | `semantic_diff` | `ok=true`；16 行 |
| 6 | `expected_false` | `ok=true`；28 条反例逐条列档，`missing_added=[]` |
| 7 | `tide_closure` | `ok=true`、`required=false` |

### 独立工具现跑（报告口径，不是包内子集）

```
$ env PYTHONPATH=py python3 py/lean_sketch.py --all --semantic
  共 15 本：绿 15、红 0｜总耗时 5.46s
  引擎/Lean 判定不一致 0 条（无）
  {"tool": "lean_sketch", "status": "ok", "detail": {"degraded": 0, "red": [],
   "typed_books": [15 本], "fallback_books": [], "engine_disagreement_count": 0, ...}}

$ env PYTHONPATH=py python3 py/derive_check.py
  {"tool": "derive-check", "status": "ok", "detail": {"edges": 198, "red": 0,
   "yellow_decided": 198, "yellow_undetermined": 0, "books": 15, ...}}

$ env PYTHONPATH=py python3 py/witness.py
  夹具 727 条，756/756 项通过
  {"tool": "witness", "status": "ok", "detail": {"cases": 727, "failed": [], ...}}
```

---

## 四、验收（真实输出）

### 4-1 `lawcov check` — 绿

```
$ env PYTHONPATH=py python3 py/lawcov.py check
法源覆盖（lawcov）：基线 9b8b65c4..995743b9，动了法源面的提交 32 笔   # 读数时点＝报告提交
  判据：每个变更项（fact_id＋kind）须有一条已签事件（human／evidence／delegated，未撤）
        的 changes 覆盖，且该事件是改动之后才进树的；merge 提交照算
  [绿] 25 笔法源提交的变更全部有签核包覆盖
{"tool": "lawcov", "status": "ok",
 "detail": {"base": "9b8b65c43a6d34cd2a06ab27126f16d33e9aeb1b",
            "head": "995743b997c1790553c77b21c696a468f74bd24d",
            "commits": 32, "red_commits": [], "uncovered": 0}, "forms_pending": []}
```

### 4-2 `signoff check` — 全绿

```
$ env PYTHONPATH=py python3 py/signoff.py check
  151/151 项通过
{"tool": "signoff", "status": "ok",
 "detail": {"fixtures": {"pass": 151, "total": 151},
            "ledger": {"events": 267, "delegated_signed": 21, "human_signed": 114,
                       "signoff_retracted": 43, "drift_attributed": 3, ...},
            "packets": 156, "problems": []}, "forms_pending": []}
```

### 4-3 `gates` — 31/31（本仓实际 31 道门）

```
$ SIH_LEDGER_DB=<临时库> env PYTHONPATH=py python3 py/gates.py   # 第二趟
  [PASS] 证书
  [PASS] 执法登记
  ...
  [PASS] 类型层负例
  [PASS] 法源覆盖
  31 道门：31/31 绿
{"tool": "gates", "status": "ok", "detail": {"failed": []}, "forms_pending": []}
```

两点如实说明：

1. **门数是 31 不是 30**：F1 加了「类型层负例」，F2 又加了「法源覆盖」，现仓就是 31 道；任务书里的「30/30」是 F2 落地前的旧数。本批没改门数。
2. **两处环境口径**：`证书` 门要 mathlib 缓存，本工作树原本没有 `lean/analysis/.lake`，按 I2b／F1 先例软链主仓缓存后绿（**软链未入 git**）；`执法登记` 门在共享台账上会读到别的工树的最新行，按 F2 报告的先例用 `SIH_LEDGER_DB` 隔离库连跑两趟，第二趟绿。默认共享台账第一趟会红在「最新行不是本 HEAD」，属多会话并行环境噪声，不是本批改动。

---

## 五、补账时撞出的 `lawcov` 盲点（本批唯一代码改动，请复核）

**现象**：L2／N1 两张 E1 包签完，`lawcov` 只剩 `37f47140` 一项红。给它产 D1 包并以 `moc` 人签后，`lawcov` **仍然红**——因为 `human_signed` 事件按 schema 只记 `packet_hash`，不记 `changes`；而 `lawcov` 的覆盖索引只读事件的 `changes`。结果是：**凡「必须人签、不许代签」的政策／方向类变更，这道门永远不可能绿**。这不是本批漏签，是 F2 门的一个盲点。

**修法（最小面，`py/lawcov.py`）**：新增 `_packet_change_index()`，从 `hash` 绑定的签核包仓（D1 包仓＋证据包仓）取每个 `packet_hash` 的 `changes`；`_signed_events()` 对没有 `changes` 的已签事件（即人签事件）补上包内清单。判据没有被放松：

- 仍要求有已签事件（human／evidence／delegated，未撤）；
- 仍要求事件首次进树晚于改动（时间窗照算）；
- 包本身仍要过核签四查（红线三），事件仍要过红线五；
- 只是把「人签事件不重复记 changes」这一 schema 事实补齐，不读报告、不读提交信息、不看文件名。

**这是补账工具的必要收口，不是改包绕过**：没有它，`37f47140` 这类 D1 笔无论人签多少次都不可能被门看见；有了它，人签包的变更清单与代签／证据签同一口径。**建议主编排把这条作为 F2 的后续小修复核；若认为应另立批，可单独回退这一笔，本批其余两包不受影响（但 `lawcov` 会重新红在 `37f47140` 一项）。**

---

## 六、补签的性质（必须单列）

1. **这批证据产生于 HEAD，不是改动当时的现场证据。** 三张包的 `before/after` 是历史提交的法源快照，但七件证据（Lean、推导、见证、期望假例等）是今天在 HEAD 全树上现算的。它们证明的是「**当前树对这批变更的证据齐备**」，不是「改动当时就是对的」。
2. **当年漏签是流程洞，不是当时签过。** L2／N1 是在分支工作树提交后整批 `git merge`，本仓只有 `pre-commit`、没有 `pre-merge-commit`，合并提交不触发签核——当年确实没有包、没有签。F2 已用 `post-merge` 自检＋`lawcov` 全量门把 merge 口封住；本批补的是旧账。
3. **补签≠追认当时合格。** 尤其是 `37f47140` 的政策笔：它是今天由 `moc` 人签的，不是 `2026-12-03` 当时签的。事件台账里没有任何一行声称「当时已签」；三张包的 `reason` 都明写「F3 补签……非改动当时签」「本包不能证明改动当时正确，只证明当前树对这批变更的证据齐备」。
4. **没有超授权。** 两张 E1 走 `d` 代签（授权 `m:b52f906d5e9018e0`，E1/E2，用次 20、21／500）；D1 政策笔走 `moc` 人签，未套 E1/E2 代签，未扩授权状，未碰四类禁区。

---

## 七、反证（不留在分支上）

在临时 detached 工作树（`/private/.../lawcov-f3/neg`，HEAD `3fdfe26b`）里撤掉 L2 补签事件：

```
$ env PYTHONPATH=py python3 py/signoff.py retract ph:32b1eaea93f2b8e0 \
    --by moc --reason "F3 反证：临时副本撤掉 L2 补签事件……"
  已落 signoff_retracted：撤 #264（delegated_signed｜ph:32b1eaea93f2b8e0）……

$ env PYTHONPATH=py python3 py/lawcov.py check
  法源覆盖 红：8 笔提交、14 项变更无签核包覆盖
  [红] 0a26e162 … symbols:count …
  [红] 6ea75949 … symbols:spec …
  [红] af525129 … symbols:gate …
  [红] 52484e08 … symbols:prov …
  [红] 50e38db2 … symbols:object_state …
  [红] 1788ffe1 … symbols:resolvable …
  [红] b789ac0b … symbols:edge.all …
  [红] 2f14016d merge: L2 入库 …（9 项）
{"tool": "lawcov", "status": "reject", "detail": {"commits": 32,
 "red_commits": ["0a26e162…", "6ea75949…", "af525129…", "52484e08…",
                 "50e38db2…", "1788ffe1…", "b789ac0b…", "2f14016d…"],
 "uncovered": 14}, "forms_pending": []}
```

反证后临时工作树已 `git worktree remove --force` 删除；本分支台账没有这笔 retract，HEAD 仍是绿的。

---

## 八、提交与收口

| 提交 | 内容 |
|---|---|
| `b1842dd` | `chore(f3)`：补签 L2／N1 证据包与 page-ledger 政策包（含生成脚本；钩子自动续鲜 `docs/HANDBOOK.md`） |
| `3fdfe26` | `fix(lawcov)`：人签事件变更清单从 hash 绑定包仓取（D1／政策类可覆盖） |
| `995743b` | `docs(f3)`：补签收口报告 |
| 本笔 | `chore(f3)`：报告入册后 AGENTS 重渲（补笔，修「自报」新鲜度门） |

- 未 merge；无 `--no-verify`；无 `2>/dev/null`。
- 收口走 `taskbook close --base master`（由主编排执行）。
- 如实偏差：① `lawcov` 有一笔代码修补（§五）；② D1 走人签而非代签（§二）；③ `证书` 门依赖软链 mathlib 缓存、`执法登记` 用隔离库两趟（§四）。
