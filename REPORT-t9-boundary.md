# T9 产品／预研边界 —— 施工报告

一句话结论：**裁定已落盘（待签，未自签）；机械执法挂在防漂门（header-claims）第 H-9 条；负例真红（`import briefing` 被抓、正常件放行）；全门 25/28 绿，红的三道与开工基线逐道同形，零新增红。**

## 一、这事为什么开始（前因）

多会话并行背景下，预研件（sia-harness）与产品（sihankor）长期同处一个工作区。风险不是「今天有没有 import」，而是**没有机器在盯**：产品仓里谁写一句跨仓 import、谁调一次预研仓命令，门照绿，边界随时间腐掉。

用户 2026-12-03 裁定（本批立法依据，口径不改）：

> sihankor 是产品，sia-harness 是预研件。预研件可以验证模型、做实验、出结论；sihankor 不 import 它、不调用它、也不把它当运行时依赖。预研阶段验证过的判同模型，落地时要在 sihkor 内用 sihkor 自己的 terms／probe／intent_chain／decision_registry 重新实现，并经过 sihkor 自己的门。

## 二、干了什么

1. **裁定落盘**：`core/law/rulings/product-lab-boundary.md`（**待签**）。按原话三句展开成三节：
   - 一、边界：预研可验模型／做实验／出结论；产品不 import／不调用／不作运行时依赖。
   - 二、落地：预研结论要在 sihankor 内用自有件（terms／probe／intent_chain／decision_registry）重实现，并过 sihankor 自己的门；预研件跑绿不作本仓证据。
   - 三、判断权：预研结论进冷档；产品要不要照做是产品自己的判断，不自动继承。
   - 末行：`来源：2026-12-03 用户裁定（……）`。正文由 `py/ruling.py render` 渲染，非手写。
2. **一道机械执法（不新增门）**：挂进现有「防漂」门（header-claims，第廿四道）：
   - 判据面：`core/law/header-claims.toml` 新增 **H-9**，锚句＝裁定正文「产品不 import 预研件、不调用预研件、也不把预研件当运行时依赖」（逐字锚，改裁定即红）。
   - 检查实现：`py/claim_checks.py` 新增 `foreign_dependency_free`，每次跑门真执行。
   - 判红口径（依赖形／调用形）：
     - Python `import／from` 语句指向预研三模块（briefing／nomenclator／voyage）；
     - 任何代码件里出现预研仓名或预研仓命令路径（`bin/sia`、`bin/components`）——含 subprocess 参数等字符串常量；
     - 数据件的 `path = …` 依赖声明（Cargo／pyproject 同形）。
     - 叙述性提及与数据件分类标签**不**判红（裁定管的是依赖，不是文字）。现存唯一裸词在 `py/roadmap-domains.toml` 的路线域路径标签里，是死标签、非依赖，本批未动数据件。
3. **对应夹具**：`runtime/tests/test_product_lab_boundary.py`（8 例全绿），另检查器内置三型负例探针（每次跑门自证）。
4. **生成面随批重渲**：`generated/model/enforcement-candidates.tsv`（新增检查改动代码面行号）、`AGENTS.md`（裁定数 85→86），均由工具重渲，非手改。

## 三、结果（读数）

- `python3 py/ruling.py check` → **86 件裁定，格式与引用全绿**。
- `python3 py/header_claims.py --check` → **9 条声明 × 9 个检查全绿，H-9 PASS**。
- 考题实跑：`cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests -k product_lab_boundary` → **8/8 OK**。
- 负例自证（真实临时文件，现场跑）：

```
RED  含 import briefing : ['py/fake.py:1:import briefing']
GREEN 正常文件        : []
真树 py/、rust/       : 0 处
```

- `python3 py/gates.py` → **25/28 绿**；红三道＝证书／聊天口／执法登记。**开工基线（本批任何改动之前，HEAD 01c6742 干净树）同一次读数为同一组三红**，零新增红：
  - 证书：AX-GLOSS／AX-LEX 证据欠账 43 天（人签条目证据不足，世界面红，非本批引入）；
  - 聊天口：本机无模型端点（tower_onnx 缺件，环境形态红）；
  - 执法登记：台账要求「HEAD∧干净树」；跑门本身会重渲 `generated/lean/axioms-used.tsv`（时间戳），故本机上恒报 dirty——同基线。
- 收口闸：`python3 py/taskbook.py close --base master`。台账基线口径首跑 4/5——唯一红是「证书」被旧台账行（d57bb96b）判成新增（那一行时证据欠账还没到 43 天，属基线漂移非本批引入）；以**本批开工基线件**（三红：证书／聊天口／执法登记，证据见上行）复跑 → **5/5 全绿（只核验，不合并）**。

## 四、要您拍板的事（方向类，本代理不代签）

裁定 `core/law/rulings/product-lab-boundary.md` 现为**待签**。签发：

```
python3 py/ruling.py sign core/law/rulings/product-lab-boundary.md --by <您的签名>
```

签发只改首行「（待签）」后缀，正文一字不动。**未签期间门已按本裁定执法**（H-9 锚句在正文里）；若您改口径，请连锚句同批改，否则防漂门会红——这是设计，不是故障。

## 五、边界与已知限度（如实）

- 只动了：裁定件、一处门检查（claim_checks＋header-claims 判据面）、一个考题件；外加生成物重渲。**未改模型书、符号表、任何政策件**；未 merge、未 push、未签名。
- 按名动态 import（如 `importlib.import_module("briefing")`）不在扫面；静态 import 语句与仓名／命令路径字符串都抓。要封死动态形可另开小批。
- 数据件只判 `path =` 依赖形；纯文字标签不判红（理由见 §二.2）。

## 六、文件清单

| 件 | 动作 |
|---|---|
| `core/law/rulings/product-lab-boundary.md` | 新增（待签） |
| `core/law/header-claims.toml` | 新增 H-9（＋meta 注更新） |
| `py/claim_checks.py` | 新增 `foreign_dependency_free` 及扫描器 |
| `runtime/tests/test_product_lab_boundary.py` | 新增考题（8 例） |
| `generated/model/enforcement-candidates.tsv`、`AGENTS.md` | 生成物随批重渲 |

提交（本分支三笔，均在 `law/prod-lab-boundary` 上、未合并）：

- `8d1e1d1 feat: t9 产品与预研边界裁定（待签）＋防漂门 H-9 机械执法`
- `fc24663 docs: t9 产品与预研边界施工报告`
- `87cd706 chore: t9 报告入仓后 AGENTS 重渲`（报告入仓改变仓根件清单，生成物随批重渲）

本报告自身的补读数提交见 `git log -1`。

## 七、下一步

1. 您签裁定（或改口径后重渲）。
2. 后续预研结论若要落地：照裁定第三节——先走本仓立法／词册，再用自有件重实现，过本仓门；预研件那边的绿不作本仓证据。
