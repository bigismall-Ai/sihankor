# T4 法—码符号映射施工报告（worktree：sihankor-wt-t4-symbolmap／分支：law/symbol-map／基底：master）

## 〇、结论先行（给不看细节的人）

1. **表立了**：新增 `core/law/symbol-map.toml`，把 P5-E 拆名后「法已改名、码还没跟」的两处
   差异显式登记——`effects`（法）↔`effect`（码）、`plan_cyclic`（法）↔`cycle`（码，实现函数
   `_check_acyclic`）。两条 `debt = "pending"`，留了扩展位。
2. **检查真能杀**：`py/symbols.py` 加了映射表三查（**没有新增门**）——法源名不在
   `signature.toml` 即红、`code_ref` 指空即红、`debt=pending` 每次跑门点名报黄（不阻塞）。
   自证四型全过（正常绿／假法源名红／指空红／pending 黄且不红）。
3. **pending 黄每次必现**：直接跑 `env PYTHONPATH=py python3 py/symbols.py`，输出里固定出现
   两条 `[YELLOW] 映射 … 仍待对齐 …`，JSON 的 `symbol_map.pending = 2`；门本身仍 `status: ok`。
4. **门禁对照基线不劣化**：基线（master，干净树）25/28 绿，红＝证书／聊天口／执法登记；
   本批改后仍是 **25/28 绿，红名单一模一样**（证书／聊天口／执法登记）。前两处是既有环境红
   （证据欠账、模型资产不在本机）；执法登记的红是台账工作区态问题（跑门自身重渲了
   `generated/lean/axioms-used.tsv` 带时间戳→判 dirty），非本批引入，提交后重跑即锚干净树。

---

## 一、这事为什么开始（前因）

P5-E 把条文侧的 `effect`／`cycle` 拆开了（`effect`→`effects`、`cycle`→`plan_cyclic`），
法说清了，但执法代码仍是旧读法：

- `py/decision_registry.py` 仍用决策记录里的 `effect` 键做集合运算（`set(a["effect"])` 等）；
- `runtime/sihruntime/policy.py` 的 `_check_acyclic`（旧概念名 `cycle`）仍在加载计划时判环。

用户 2026-12-03 拍板走 (b)：**建一张映射表把差异显式管起来，不改 runtime 代码**。本批只落
表与检查；代码对齐另批。

## 二、做了什么

### 2.1 新数据件 `core/law/symbol-map.toml`

每条五格：`formula_symbol`（法源侧名）／`code_symbol`（代码侧名）／`code_ref`（指位）／
`divergence`（一句人话差别）／`debt`（待对齐批次）。首批两条：

| formula_symbol（法） | code_symbol（码） | code_ref | debt |
|---|---|---|---|
| `effects` | `effect` | `py/decision_registry.py:effect` | `pending` |
| `plan_cyclic` | `cycle`（实现函数 `_check_acyclic`） | `runtime/sihruntime/policy.py:_check_acyclic` | `pending` |

口径写进件头：`code_ref` 统一用 `file:symbol`；扩展位＝照五格追加 `[[map]]`。

### 2.2 `py/symbols.py` 加检查（不加门）

- 装载失败关闭：缺件／坏 TOML／空表都红；
- `formula_symbol` 必须在 `signature.toml` 在册，否则红；
- `code_ref` 口径＝**文本存在性**（不建 AST）：`file:symbol` 要求完整词元出现在文件文本里，
  `file:line` 要求行号在文件行数内；文件不存在／词元找不到／行号越界都红；
- `debt=pending` 的条目进黄表，每次跑门点名（不阻塞）；
- 新增 `--selftest`：内存夹具跑「正常绿／假法源名红／指空红／pending 黄」四型，不落盘、不改仓件；
- JSON detail 增 `symbol_map: {rows, pending, problems}`，摘要行增「映射 N（pending N）」。

### 2.3 没有改什么（硬性边界）

- 没改 `runtime/` 任何代码；
- 没改 `core/mathematical-model/` 模型书；
- 没改 `core/law/signature.toml`；
- 没改 `py/gates.py`、没改 `cli-registry.toml`——**没有新增门**；
- 唯一改动面＝`core/law/symbol-map.toml`（新件）＋`py/symbols.py`＋本报告。

## 三、验收读数

### 3.1 符号门（含新检查）

```
$ env PYTHONPATH=py python3 py/symbols.py
  公式 255｜符号 536｜表行 578｜变量不入册 134｜双读 0｜黄 24｜映射 2（pending 2）
  [YELLOW] 映射 effects（法）↔effect（码）仍待对齐：…（debt=pending，每次跑门点名提醒）
  [YELLOW] 映射 plan_cyclic（法）↔cycle（码）仍待对齐：…（debt=pending，每次跑门点名提醒）
  …
{"tool": "symbols", "status": "ok", …, "symbol_map": {"rows": 2, "pending": 2, "problems": []}, "problems": []}
```

退出码 0，门绿；两条 pending 黄每次必现。

### 3.2 负例自证

```
$ env PYTHONPATH=py python3 py/symbols.py --selftest
  [PASS] 正常条目绿
  [PASS] formula_symbol 不在册 → 红
  [PASS] code_ref 指空 → 红
  [PASS] debt=pending → 黄且不红
```

另用真实仓件做三型探针（不改盘上件，内存改行）：

- 假法源名 → `映射 no_such_formula 的 formula_symbol 不在 signature.toml 在册`；
- 指向不存在的文件 → `映射 effects 的 code_ref 指空：py/no_such_file.py:effect（文件不存在：…）`；
- 行号越界 → `映射 effects 的 code_ref 指空：py/decision_registry.py:999999（行号越界…共 307 行）`；
- 真实两条表 → 红 0、黄 2、pending 2。

### 3.3 总门禁对照

- 基线（master `01c6742`，干净树）：**25/28 绿**；红＝证书／聊天口／执法登记。
  - 执法登记红＝门禁台账最新行锚在上一提交（`52db553` ≠ HEAD），跑一趟即自愈，非本批引入。
- 本批改后：**25/28 绿**；红＝证书／聊天口／执法登记（与基线同名同数）。
  - 执法登记红＝台账最新行判 `dirty=true`——跑门自身重渲了带时间戳的
    `generated/lean/axioms-used.tsv`，工作区因此被记为有改动；提交后（生成物复原）下一趟
    门在干净树上重锚即自愈。**红名单与基线一致，不劣化。**
- 两处环境红均为既有：证书门＝`AX-GLOSS`／`AX-LEX` 欠证据（人签条目鲁棒性未验）；
  聊天口＝`tower_onnx` 模型资产不在本机。

## 四、下一步

1. **代码对齐批**（另派）：把 `py/decision_registry.py` 的 `effect` 键改读 `effects`、
   把 `policy.py` 的 `_check_acyclic` 跟法源改名；改完把本表两条 `debt` 由 `pending` 改成
   对应批次（或 `aligned`），黄报自然消失。
2. **扩表**：后续再发现法—码名不一致，照五格追加；表里没有的差异视为未登记。

## 五、复跑命令

```
cd /Users/moc/workspaces/SiAgent/sihankor-wt-t4-symbolmap
env PYTHONPATH=py python3 py/symbols.py
env PYTHONPATH=py python3 py/symbols.py --selftest
env PYTHONPATH=py python3 py/gates.py
```
