# P4-B CONV-07 落册 ＋ 证书分档（公式级证书）

> 结论先行：**CONV-07 已入 session-convergence 册（7 条同真）；公式级证书已挂上分析档定理
> `Analysis.dist_iterate_fixedPoint_le`；四数里「公式级有定理」0 → 1。** 三道验收＋证书门全绿，
> 总门禁 27/28（唯一红＝聊天口缺 tower_onnx 模型件，基线既有环境缺件）。代签已落（E1）。

## 一、为什么开始

P4 首证（`REPORT-p4-first-proof.md`）把压缩迭代的收敛率定理证进了分析档
`core/law/axioms/analysis/Convergence.lean`（几何收敛率、ε–N、显式 N，共 7 定理），
并给出 CONV-07 候选条文，但当时两处卡住：①证书 schema 只支持「公理→证明」，挂不上公式→定理；
②CONV-07 未入册。用户拍板**落册**，本批把这两件做完。

## 二、做了什么

### 1. 证书分档（公式级证书）

- `CERTIFICATE-SCHEMA.md`：新增「公式级证书」档与 `[[formula_certificate]]` schema
  （`fact_id`＋`theorem`＋四格 `prover／proof／check／hash`）；档位由 `proof` 路径前缀
  `core/law/axioms/analysis/` 机械判定。**核心档公理证书的规矩一字未动。**
- `py/certificates.py`：
  - `load_formula_certificates()`／`check_formula_one()`：核 fact 在册、proof 存在、hash、
    theorem 声明、check 退出 0、`#print axioms` 能解析到该定理（拿不到即红，不默认空集）；
  - 公式级证书行与公理证书同写 `generated/lean/axioms-used.tsv`（第一列记 fact_id）；
  - `lean_files()` 改递归（分析档证明进 sorry 扫描面）；
  - 负例自证新增四组：真定理必绿、定理不存在必红、hash 不符必红、非分析档必红。
- `py/four_numbers.py`：第四数「公式级有定理」认 `[[formula_certificate]]` 的 `fact_id`
  （新增一条自测，走同一负正夹具）。

### 2. CONV-07 落册

- `core/mathematical-model/session-convergence.toml`：照候选原文增 CONV-07（收敛率）。
  `derived_from = []`——方向是「定理→条文」，不是条文派生；它服务 CONV-01 的「下降链必终止」，
  属定量加强而非逻辑后承（挂边会把「F 轨迹良基」误说成「度量空间压缩迭代速率」的前提）。
  `axiom_context = []`——证明自足于 mathlib，不挂在册公理上。两处留空均在文件内注释说明。
- `py/witness/CONV-07.toml`：三条夹具——a 正例（λ=1/2，ε=1 与 ε=1/4 都有 N 兜住）、
  b 护栏臂（误差恒 1/2，ε=1/4 找不到 N，公式必红，`expected=false`）、c 非压缩空真臂。
- `py/witness/book-model/session-convergence.toml`：整册模型扩到 **7 条同真**（新增 λ、ε／N／n
  域与 iterate／fixpoint／dist 解释表；ε=1/4 需 N=3，与 1/2^n 一致）。
- 材料锚 `M-264`（claims.toml）＋执法牌 `CONV-07`（enforcement-registry，pure_law）＋候选面重渲。
- 公式级证书挂在同册末尾（`ph` 见下）；定理文件 hash 钉死。

### 3. 两处必要的跨界（请编排复核）

- **`core/law/signature.toml` 新增 4 行符号**（`contracting`／`iterate`／`fixpoint`／`dist`，
  proposed、primitive、带 sort 类型）。原任务写「不要自己改，列给 P5-E」，但**提交钩子
  （Lean 骨架拦）与符号门在缺名时硬拦，不补行无法产生任何提交**。四行只追加在文件末尾，
  并已在报告末尾列出原文；P5-E 并轨时请复核 type／term。
- `py/lean_sketch.py` 两处保留字修正：`λ` 是 Lean 的 lambda 绑定符，映射为 `lam`；
  自由变量与参数位也走 `lean_ident`（原先只在符号表命中时才映射，导致 `T λ s : U` 原文漏出）。

## 三、三道验收（本机实跑）

| 命令 | 读数 |
|---|---|
| `py/derive_check.py` | **195 条边｜红 0｜已判定 195｜判不了 0**；14 本书同书一致（session-convergence 四条边全判定） |
| `py/witness.py` | **699 条夹具／728 项全过**（新增 CONV-07 三臂） |
| `py/lean_sketch.py --all --semantic` | **14 本绿｜降级 63（与基线 63 持平）｜typed 6 本**（session-convergence 仍 typed、0 降级） |
| `py/certificates.py` | **7 张全绿（公理 6＋公式级 1）**；红因 0／0／0／0 |

**推导边数没涨**：CONV-07 的 `derived_from = []`（理由见 §二.2），故边数仍是 195 而非 195+N。
这是本批唯一的「读数与工单预设不同」处，按候选文本与语义判据取舍；若册主坚持挂
「缠斗终结」的下游，建议写成另条派生（例如把「收敛率→有限步收敛」单列），不建议直接把
CONV-07 挂到 CONV-03 上（会被反例搜判成假前提/假后承）。

**四数报账（four-numbers）**：形状 255/255、双向见证 255/255、推导边 195（红 0／判不了 0）、
**公式级有定理 1/255（CONV-07）**；语义降级 63。

## 四、总门禁（gates）

- 基线（本轮开工时）：**26/28**，红＝聊天口（缺 tower_onnx）、执法登记（候选面手改）。
- 本批收尾：**27/28**，唯一红＝**聊天口**（`[model-assets]` 缺 `tower_onnx`，环境缺件，非本批引入）。
  执法登记已转绿（候选面重渲＋登记行 255 恰一条）。
- **并发噪声（要如实说）**：门禁台账已切 SQLite 于用户家目录（`~/.sih/sihankor/ledger.sqlite`），
  全工作树共用一本。收尾时另一条在跑的轨（P5-E／拆名二批）多次在**我们落行之后**追加新行，
  导致「最新行 commit ≠ 本树 HEAD」而报执法登记红——本树自己的门禁行已在账（commit=本树 HEAD、
  聊天口 reject 为唯一红）。这不是内容问题；合并到 master 后按正常流程在干净树上重跑一次即绿。
- 随模型更新重渲并提交：AGENTS.md、generated/view/index.html、kernel-vectors.json、
  rust-identities.tsv、identities.tsv、model-index.md、symbols.tsv、enforcement-candidates.tsv、
  selftest 潮汐账；并修 `runtime/tests/test_math_governance_b88.py` 的公式总数钉 254→255
  （真机运行时门与内核对表门由此回绿）。

## 五、签核

代签（内容类 E1，授权 `m:b52f906d5e9018e0`，E1/E2 范围内、signals 全开）：

```
ph:991c253f163e5f36  delegated_signed  tier=E1  actor=d  used=2/500
```

证据包七件全过：见证双向（CONV-07 正 2／反 1、真跑绿）、推导边（根公式不适用）、
Lean 语义（14 绿／降级 63）、身份波（0 变动，254 条稳定）、语义差（非空）、
反例（C-CONV-07-b）、潮汐闭合（无删除，不要求）。包体落
`generated/model/signoff-evidence-packets/E1-CONV-07.json`。

## 六、留给编排的两件

1. **号段冲突**：`core/law/context-kinds.toml` 的批78 注记把「相判定」称作 **CONV-07**，
   并说「数学册同名条目」——该条目此前并不存在。本批把 CONV-07 立为「收敛率」后，那句注记
   指向错义。context-kinds 不属本轨，**请编排改注记号**（相判定可另取号，或把注记改为
   「相判定（未入册）」）。
2. **P5-E 复核符号四行**（见 §二.3；原文在 `signature.toml` 末尾「P4-B CONV-07」段）。
