# F2 法源变更签核闸（lawcov）施工报告

分支：`law/law-change-gate`（基底 master `f6eb892e`）
工树：`sihankor-wt-f2-lawgate`
日期：2026-12-04

## 0. 一句话

补上总审计 A3 第 5 项指出的结构性绕过：`git merge` 不触发 pre-commit，于是「分支里提交、再合并」可以整批跳过签核。本批新增第 30 道门 `lawcov`，**不认提交信息里的「签」字**，只把每个改过法源面的提交的变更集机械对表到签核台账的已签事件 `changes`；**合并提交照算**。另挂 `post-merge` 自检，让每次合并后立刻留下红标记。本批不做补签，因此门在 master 上**预期是红的**（L2／N1 欠包）。

## 1. 法源面清单与理由（`py/lawcov.py` 的 `LAW_FACE` 常量）

| 路径 | 为什么算法源面 |
|---|---|
| `core/mathematical-model`（含 `_material`） | 公式本体与材料锚：fact 的唯一定义面。 |
| `core/law/signature.toml` | 符号表：`type／term／status` 变即公式解释面变（政策 `symbols_changed`）。 |
| `core/law/sorts.toml` | 种类册：Lean 语义域与参数序（`sorts_changed`）。 |
| `core/law/terms.toml` | 词册：公式人话 gloss 的用词面（`terms_changed`）。 |
| `core/law/expr-gap.toml` | 类型缺口台账：未定型公式的挂账面（N1 收口对象）。 |
| `core/law/axioms` | 公理册：`axiom_context` 指纹来源（`axioms_changed`）。 |
| `core/law/rebases` | 身份变更申报：改既有公式必须留一张，改它即改追溯链。 |
| `core/law/rulings` | 裁定：签发即生效／待签即草稿，机制所依法源依据。 |
| `core/law/signoff-policy.toml` | 核签判据自身（档位／容许变更种类）。 |
| `core/law/gate-wiring.toml` | 门与验收口径接线（政策政策面）。 |
| `core/law/*-policy.toml` | 其余政策件：判据住数据件，改判据即改法源。 |

基线是常量 `DEFAULT_BASE = 9b8b65c4…`（总审计 A3 的固定起点），可用 `--base`／`LAWCOV_BASE` 改；改基线须在报告或裁定里写明理由。`python3 py/lawcov.py list-face` 可机械列出本清单。

## 2. 判据

1. 取 `base..HEAD` 中**动过任一法源面路径**的提交（`git log --full-history`；默认路径历史简化会把「与第二父同树」的 merge 省掉，L2 的 `2f14016d` 正是这种，已用 `--full-history` 修掉）。
2. 对每笔提交 C 与第一父 P，**在临时树里用该提交自己的 `py/` 代码**算两份法源快照（`signoff.repo_snapshot()`），再用 `signoff.compute_signals(before, after)` 得变更集。用旧代码算旧法，避免「新判据读旧法」漂移。
3. 每个变更项 `(fact_id, kind)` 必须被一条**已签事件**的 `changes` 覆盖：`kind ∈ {human_signed, evidence_signed, delegated_signed}`，且未被 `signoff_retracted` 撤掉。
4. 时间窗：该事件的「首次进树提交」必须**不是 P 的祖先**（即改动前树里还没有这个包）。事件进树点从**基线时点的台账**起算——基线前已有的旧包一律算陈旧，不许冒充覆盖（合成实验第一版实锤：不设这一步，撤掉覆盖包反而变绿）。
5. 纯 `label／gloss`（D0 残差）不要求覆盖；其余公式身份／符号／种类／词册／政策变更都进门面。
6. 找不到覆盖 → 红，点名提交、改过的法源件、缺哪个 `fact_id[kind]`；有同键旧包时另注明「只在改动前已进树，不能覆盖本次」。合并提交与普通提交同判。

**可伪造性**：判据只读 git 树与 `core/law/signoffs.ndjson` 的事件/`changes`，不读提交信息、不读报告、不看文件名里的「签」。`--no-verify` 能跳过 pre-commit，但跳不过本门对已入库提交的机械对表。

**如实声明的边界**：事件台账只存 `fact_id＋kinds`，不存字段级 before/after；本门绑到 `fact_id＋kind＋时间窗`。「同一符号后来又被另一张包签过」这类字段级冒充仍属审计残余面，扩 schema 须另立批。

## 3. 已知漏签样本实测（干净 HEAD）

命令：`env PYTHONPATH=py python3 py/lawcov.py check`（定稿前 HEAD `1dea36d`；本报告提交只改文档、不碰法源面，读数不变）

```
法源覆盖（lawcov）：基线 9b8b65c4..1dea36d8，动了法源面的提交 29 笔
  [红] 2f14016d merge: L2 入库——完整泛型 ∀ α 有界枚举（降级 28→18，tide 翻绿）
       改过的法源件：core/law/expr-gap.toml, core/law/signature.toml
       缺包：symbols:count[symbols_changed] —— 无已签事件的 changes 覆盖
       缺包：symbols:declared[symbols_changed] —— 无已签事件的 changes 覆盖
       缺包：symbols:edge.all[symbols_changed] —— 无已签事件的 changes 覆盖
       缺包：symbols:gate[symbols_changed] … impls … invoked … object_state …
              prov … resolvable … spec（共 10 项）
  [红] f6eb892e merge: N1 入库（AGENTS 重渲）
       改过的法源件：core/law/expr-gap.toml, core/law/rebases/n1-agt19-evidence-source.toml,
                     core/law/signature.toml, core/mathematical-model/agent-runtime.toml
       缺包：AGT-19[expression]／AGT-19[identity]／AGT-29/30/33/34/40[identity]／
              LSE-05/14[identity]／symbols:declared_effect/declared_risk/impls/
              invoked/plate_at/sess[symbols_changed]
  法源覆盖 红：17 笔提交、51 项变更无签核包覆盖
{"tool": "lawcov", "status": "reject", ...}
```

退出码 1。L2、N1 两笔 merge 都被点名；改法源面但无包的 B1–B6、N1 各施工笔也逐笔点名。M1／L1／N2 的包在时间窗内，未被误杀。

## 4. 假绿对照实验（克隆内做，不动本分支）

在 `/tmp` 克隆中检出 L2 merge（`2f14016d`），基线取 `81014285`（L2 的第一父）：

1. **补一张覆盖包前**：`红：11 笔提交、20 项变更无签核包覆盖`（含 `2f14016d`）。
2. 追加一张合成 `delegated_signed` 事件，`changes` 覆盖 L2 的 10 个缺项并提交：`[绿] 11 笔法源提交的变更全部有签核包覆盖`，退出码 0。
3. 再追加 `signoff_retracted` 撤掉该包并提交：又回到 `红：11 笔提交、20 项变更无签核包覆盖`，退出码 1。

这三次读数是同一判据的同一批提交，只改「覆盖包在不在」。

## 5. 合并后自检（post-merge）

选 **post-merge 钩子**，不选 `bin/merge` 包装器：本仓 `core.hooksPath=py/hooks` 已是版本化配置，任何人用 `git merge`／`git pull` 合并都会自动跑本钩子；包装器只要有人直接 `git merge` 就整条失效。post-merge 拦不住已完成的合并（git 不允许钩子回滚），但会当场打印红、写标记 `<git-dir>/lawcov-post-merge-red`，把原来的静默绕过变成可见；真正的拦截面是第 30 道门在全量 gates／合并时点跑。

真实演练（在 `/tmp/merge-drill` 克隆内，遵守「本工作树不 merge」）：

```
$ git merge --no-ff drill -m "drill merge: 法源改动入库"
Merge made by the 'ort' strategy.
...
[F2 法源覆盖自检·红] 本次合并后法源覆盖门红：有法源改动的提交没有被已签事件覆盖。
  [红] 37f47140 …（旧欠账）
  [红] 0a26e162 …（旧欠账）
红标记：.git/lawcov-post-merge-red

$ cat .git/lawcov-post-merge-red
LAWCOV-POST-MERGE-RED da8b2a89
...

$ env PYTHONPATH=py python3 py/lawcov.py check --base HEAD^1
  [红] 9ee3c1aa drill: 法源改动（合并自检演练）
       缺包：symbols:drill_symbol[symbols_changed] —— 无已签事件的 changes 覆盖
  [红] da8b2a89 drill merge: 法源改动入库
       缺包：symbols:drill_symbol[symbols_changed] —— 无已签事件的 changes 覆盖
```

钩子确实在 merge 之后触发，并点到了「这次合并带进来的」那笔法源改动。

## 6. 全量门读对照

用隔离门禁库（`SIH_LEDGER_DB=/tmp/lawcov-ledger/ledger.sqlite`，避免多会话共享 `~/.sih` 台账造成「最新行 commit 是别的工树」的假红），连跑两趟 `py/gates.py` 后第二趟：

```
  [PASS] 自检 / 裁定 / 见证 / 推导 / 覆盖 / 合拢 / 词册 / 符号 / 核签 / 誊写 /
         Lean / 通道 / 视图 / 铁鸟 / 真机对表 / 内核对表 / 提交门 / 自报 /
         装配 / 意图链 / 聊天口 / 严酷 / 防漂 / 台账 / 执法登记 / 模型覆盖 /
         真机运行时 / 接门
  [FAIL] 证书      ← mathlib 未装配（CONV-01／CONV-07 env_missing）
  [FAIL] 法源覆盖  ← 本门，预期红（L2／N1 未补签）
  30 道门：28/30 绿
```

其余 28 道门读数不变。证书红是**环境性、先于本批存在**：在基底 `f6eb892e` 的独立 worktree 跑 `py/certificates.py` 同样 `status=reject`、`env_missing: [CONV-07, CONV-01]`。模型覆盖、真机运行时在补登记／调基线后均回绿（lawcov 挂 provisional 黄牌，`runtime/tests/test_evolution_math.py` 的既有阈值按仓内既定「新单位有登记理由可上调一格」口径从 `<94` 调到 `<95`，注释写明原因）。

## 7. 本门在 master 上为何预期红

本批明确**不做补签**（补签要等 F1 收紧批落地，避免包描述的法源状态与最终态不符）。master 上 L2（`2f14016d`）与 N1（`f6eb892e`）整批没有 E1 证据包，B1–B6 等施工笔也没有；门如实点名这些欠账。为让它变绿而放宽判据（例如只认提交信息、只认 fact_id 不看时间窗、把 merge 排除）都属失败，本批没有做。

## 8. 改动清单

- `py/lawcov.py`（新）：法源面常量、快照对表、覆盖判据、`check／list-face` 命令。
- `py/hooks/post-merge`（新，可执行）：合并后自检＋红标记。
- `py/gates.py`、`core/law/cli-registry.toml`：注册第 30 道门「法源覆盖」。
- `core/law/model-coverage.toml`：lawcov 挂 provisional 黄牌（先码后法，待 F1 裁定换锚）。
- `runtime/tests/test_evolution_math.py`：黄牌阈值按既有口径上调一格并注理由。
- `AGENTS.md`：机械重渲。

无补签、无新增签核事件、未用 `--no-verify`、本工作树未执行 merge。
