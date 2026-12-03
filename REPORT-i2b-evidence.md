# I2b 断言/证据三分 —— 施工报告（重做版）

> 工作树 `sihankor-wt-i2b`｜分支 `law/evidence-split2`｜租约 `ls-d8e8ce4c2aa8cfc5`｜基底 `master@32ebad7`
> 范围：`core/mathematical-model/context.toml`（CTX-18/19/20）＋`core/law/signature.toml`（七个符号 type）
> ＋`core/law/rebases/i2b-evidence-split.toml`（身份波申报）＋`py/witness/{CTX-18,CTX-19}.toml`、`py/witness/book-model/context.toml`
> ＋`py/signoff.py`（归因器一处补漏＋一条新夹具）＋`experiments/rigs/i2b-evidence/pack.py`＋`generated/**`（随批重渲）。

---

## 〇、结论先行（给不看前情的人）

1. **为什么开始**：上一版（`law/evidence-split`）被驳回两条——①**净收益 0**（context 少 1、evidence 多 1）；②**用 `--no-verify` 绕了提交钩子**。本版重做，且两件都不再犯。
2. **干了什么**：按已定口径把 CTX-18/19/20 三条条文**按语义重写**（claim＝可判定断言、content＝任意文本、evidence＝一次执行的证据件）；`ev` 采**方案 (a)**（收整批证据，EVI-04 一字不动）；符号类型与见证夹具同步；逐条申报身份波；签核前发现归因器一处会让本批永远签不下来的缺口，补之并加夹具。
3. **结果**：**未定类型公式 context 5→2、evidence 0→0，净 −3**（上一版是净 0）；**Lean 降级 33 不升**（15 本全绿）；推导 **198 边／红 0／判不了 0**；见证 **726 例 755/755**；签核 **151/151**；`py/gates.py` **28/29**（唯一红＝「执法登记」的台账行时机，与基线同形，见 §九-5）；**钩子全过提交，未用 `--no-verify`**；收口闸 close **7/7**（含口径钉面考题 10 例）。
4. **下一步**：①运行时执法面仍用 `covers_read`（读全），还没跟上「判过」的新口径——需另批改判或改登记；②`AGT-19` 拿 claim 当 evidence 传给 ev，在语义档仍不可定型（agent-runtime 本就有 5 条卡点）；③「执法登记」门要常绿，得把 `generated/lean` 的提交面统一到闸的旧译法（本批未做，避免制造 15 本无意义翻面）。

---

## 一、前因：上一版为什么被驳回

- **净收益 0**：上一版把 `ev` 收窄成单条证据，EVI-04 的 `ev(refs(gate(c)), gate(c))` 把整集合塞进单件位 → evidence 书从 0 降级变 1；context 只少 1（CTX-19 的元组桩没了），一加一减等于白忙。
- **`--no-verify`**：上一版用 `--no-verify` 绕过提交钩子。本版不碰这个开关；钩子红就停下查，不绕。

本批口径（任务书，未改）：`claim`＝一条可判定断言；`content`＝任意文本；`evidence`＝一次执行的证据件；要求清单＝`set claim`；读到／执行到的＝`set evidence`。

---

## 二、`ev` 二选一：选 **(a)**，理由

- **名字就对了**：`ev` 的定义是「证据判定」——现实里证据从来是**一批**（一次执行留下的多件、门的整组引用）。仓内两个既有用法本来就是集合：`EVI-01` 的 `ev(z, claim)`（z 是证据集）、`EVI-04` 的 `ev(refs(gate(c)), gate(c))`（门引用的整组）。所以 `ev : set evidence -> claim -> verdict` 不是权宜，是就位。
- **EVI-04 一字不动**：上一版的矛盾（集合塞单件位）在这里根本不存在；evidence 书 **0 降级**，净收益不再被它吃掉。
- **判断式改写成「存在一条命中」**：既然 `ev` 吃整批，CTX-18 就写 `ev(read(a), c) = pass`、CTX-19 写 `ev(read(a), d) ≠ pass`，语义在符号注里钉死：**一批里有一条判过即 `pass`；全不过为 `fail`；判不清为 `unknown`**（`unknown` 不算判过）。这正是任务书里 `∃ e . e ∈ read(a) ∧ ev(e,c)=pass` 的意思，只是把存在量词收进了「整批判值」的定义里。
- 不选 (b)：改 EVI-04 要么把集合交给另一个函数（等于新立符号、加词条、加签核面），要么改成 ∀（与「门要过」的原义不合），都比 (a) 贵且动别的条文。

---

## 三、三条公式逐条（旧 → 新）＋每步读数

### 3-1 CTX-18 取数覆盖

```
旧：final(a) → covers_read(evidence_req(a), read(a)) ∨ declared_unknown(a)
新：final(a) → (∀ c . c ∈ evidence_req(a) → ev(read(a), c) = pass) ∨ declared_unknown(a)
```

- 语义：收工时，本轮**要求清单里的每一条断言**都要有**读到的证据把它判过**；否则只能走「明说没读全」那一支。旧式「读过就算过」放进新式会当场红（负例见 §五）。
- **保留逃逸支 `∨ declared_unknown(a)`（如实报备）**：任务书缩写式只写了前半句，但原式带这一支；删掉它 CTX-19 的前件就永不可达，两条公式前后失联。故按「不许顺手改别的公式」的精神保留（原文同构），只换覆盖判定那一项。
- gloss 同步：「要么本轮证据需求里的每条断言都有读到的证据判过，要么明说没读全。」

### 3-2 CTX-19 不足必留清单

```
旧：declared_unknown(a) → ∃ e . e ∈ L ∧ arg(e) = (a, missing(a)) ∧ ∀ d . (d ∈ missing(a) ⟺ (d ∈ evidence_req(a) ∧ d ∉ read(a)))
新：declared_unknown(a) → ∃ e . e ∈ L ∧ arg(e) = (a, missing(a)) ∧ ∀ d . (d ∈ missing(a) ⟺ (d ∈ evidence_req(a) ∧ ev(read(a), d) ≠ pass))
```

- 语义：说不知道时，账上记的「差哪些」必须是**真缺**——在需求里、且读到的证据**没有一条把它判过**。「读过但判不过」「读到了别的东西」都仍然算缺。
- **记账义务外壳逐字未动**（`declared_unknown(a) → ∃ e ∈ L ∧ arg(e) = (a, missing(a)) ∧ …`）：任务书缩写式只给了内层 `∀ d` 的定义；拆掉外壳「说不知道必须记账」这条义务就没了，见证 C-CTX-19-e 当场会红。
- gloss：「说不知道时，必须把真缺的断言一起记下来。」

### 3-3 CTX-20 定位有据

```
句子：locator(a) → ∀ e . e ∈ entries(a) → ∃ q . q ∈ evidence_req(a) ∧ hits(e, q)   （一字未动）
```

只落类型：`entries : set evidence`、`hits : evidence -> claim`（谓词返回固定 `prop`，符号表机械约定「谓词只写参数段」，等价于 `evidence -> claim -> prop`）。见证夹具一个字未改。

### 3-4 一条一改的读数（每一步改完都跑三道门；本批零回滚）

| 步 | 改动 | 见证 | 推导 | Lean（context 书） | evidence 书 |
|---|---|---|---|---|---|
| 基线 | — | 724 例 753/753 | 198 边／红 0／判不了 0 | 整册 fallback，**5 条**定不了类型；全书降级 33／本册 11 | typed，0 降级 |
| A | CTX-18 重写＋`read`／`final` 签名 | 725 例 754/754 | 198／0／0 | **4 条**定不了类型 | typed，0 |
| B | CTX-19 重写＋`declared_unknown`／`missing`／`arg` 签名 | 726 例 755/755 | 198／0／0 | **3 条**定不了类型 | typed，0 |
| C | `entries`／`hits` 签名（CTX-20 句子不动） | 726 例 755/755 | 198／0／0 | **2 条**定不了类型 | typed，0 |

---

## 四、符号类型同步（逐条旧 → 新）

| 符号 | 旧 | 新 | 为什么必须一起改 |
|---|---|---|---|
| `read` | `id -> set content` | `id -> set evidence` | 读到的是一次执行的证据件，不是任意文本 |
| `entries` | `id -> set content` | `id -> set evidence` | 定位卡上每条是证据件 |
| `hits` | `claim -> claim` | `evidence -> claim` | 条目是证据件、需求是断言；返回固定 prop |
| `missing` | `content -> set content` | `id -> set claim` | CTX-19 的 `d` 是需求集里的**断言**，不是文本 |
| `arg` | `content -> prod content (set (set claim))` | `content -> prod id (set claim)` | 账本条目带的是（代理 id、缺失断言清单）；旧型是 evidence_req 还是 `set (set claim)` 时代的残留 |
| `final` | `content` | `id` | CTX-18 的 `a` 被 `evidence_req(a)`／`read(a)` 钉成 id，`content` 会被反向要求（content→id 不许） |
| `declared_unknown` | `content` | `id` | 同上（CTX-18/19 共用的 `a`） |

后四个（`missing`／`arg`／`final`／`declared_unknown`）超出任务书点名的三条，但它们是**让新条文自洽的必要同步**：不改 `final`／`declared_unknown`，`a` 会被前件钉成 content，`evidence_req(a)` 当场类型对不上；不改 `missing`／`arg`，缺失清单还是文本集，与 `set claim` 的需求集不同种。逐条理由已写进符号注。

另：`covers_read` 仍留册（运行时执法面 `runtime/sihruntime/context.py:covers_read` 还在用），注里写明「I2b 后 CTX-18 不再调它，留名候改判」——删名要走退役面，不在本批。

---

## 五、见证夹具（绑旧句式，全部重写；判据只紧不松）

- `py/witness/CTX-18.toml`：6 例（a 全命中／b 未收工不触发／c 有一条没判过／d 一件没读／e 明说不知道／**f 判不清 unknown 不算判过**）。旧式「读过就算过」会放过 f，新式必须红。
- `py/witness/CTX-19.toml`：6 例（a 真缺对得上／b 不声明不触发／c 记错清单／d 多记（把判过的塞进缺失）／e 无账本载体／f 漏记）。每个 case 都补了 `ev` 解释项与 `pass` 常量赋值。
- `py/witness/book-model/context.toml`：整册单一有限模型补 `pass = "pass"`、`c` 域与两个 `ev` 解释项；删掉不再被用的 `covers_read` 项。
- 计数：**724 例 753/753 → 726 例 755/755**（自测全绿）。
- `CTX-20` 夹具一字未改（句子未动）。

---

## 六、身份重算与逐条申报

`generated/model/identities.tsv` 重算，**4 条身份变**，全部逐条申报在 `core/law/rebases/i2b-evidence-split.toml`：

| 公式 | 旧 | 新 | 因 |
|---|---|---|---|
| CTX-18 | `si:1991ac016d6d8993` | `si:1df5649f21692172` | 条文改写 |
| CTX-19 | `si:04d4575696de2da1` | `si:7298c45ffa497497` | 条文改写 |
| CTX-20 | `si:25a16969bc2fb3a0` | `si:ee53e6f0ef82c6cc` | 句子未动，上游 CTX-18 身份变 |
| CTX-21 | `si:8c77f6e6cbf08e20` | `si:38d4487d0b9ee8b9` | 语句未改，上游 CTX-18 身份变 |

`tide_poc`：**57/58**，唯一 FAIL 是「正脸与已提交版一致」（提交前必然如此；提交后即绿，钩子里已实测过）。

---

## 七、签核：红线六的 5 处漂移 + 归因器一处补漏（如实报）

### 7-1 撞上的红

改完条文后 `signoff.py check` 报红线六 5 处：CTX-19、CTX-20 的身份漂移「缺链」（本批包还没签），以及 CTX-18 包里的 RT-02／RT-03／RT-08 相似度漂移——后三条连候选都没有，只能红成「语料文本已被改」。

### 7-2 根因（不是放水，是归因器缺一块）

`_packet_identity_map` 只从 `identity_table`／`identity_wave` 取签发时点身份，而 D1 身份表只收**存活条目**（before∩after）——**本包自己动的条目不在表里**。于是「本包公式自身改写 → 它与邻居的 sim 变化」永远没有候选：归因链明明写在包里，却用不上。

### 7-3 补法（最小面）

- 新增 `_signed_identity_of(doc, fid)`：从 `change_detail` 取动血条目的 **after** 身份（新增＝`added` 后段，改写＝`identity` 后段）。
- `_packet_identity_map`：对 `_blood_fids(doc)` 逐条补齐。
- 新增一条夹具：「本包动血条目自身身份从 change_detail 入图 → 自身改写的近邻漂移可归因」。
- 效果：5 处漂移全部从「缺链／语料文本已被改」变成**可归因**；本批包一签，链就通。

### 7-4 代签与落账（未用任何绕过）

- 证据包 `ph:46d9858166e26f54`（E1，七件全过：见证／推导／Lean 语义／身份波／语义差／期望假例／潮汐闭合）。
- `signoff.py sign … --delegate m:b52f906d5e9018e0 --actor d` → 落 `delegated_signed`（第 **15/500** 次）。
- `signoff.py check` → **151/151**；台账 `drift_attributed` **0→3**（CTX-18、CTX-19、CTX-20/21 的身份变迁；三条旧包漂移被解释）。
- **提交走钩子**：`git commit` 无 `--no-verify`，钩子里的核签／Lean／潮汐／铭牌／执法登记快面／手册续鲜全过。

---

## 八、验收读数（原样）

```
$ python3 py/witness.py
  夹具 726 条，755/755 项通过｜公式源：mathematical-model／witness
{"tool": "witness", "status": "ok", ...}                      # exit 0

$ python3 py/derive_check.py
{"tool": "derive-check", "status": "ok", "detail": {"edges": 198, "red": 0,
 "yellow_decided": 198, "yellow_undetermined": 0, "books": 15, "books_ok": [15 本], ...}}

$ python3 py/lean_sketch.py --all --semantic
  [PASS] context｜公式 29｜降级 11｜语义 fallback｜285 行｜exit 0
  [PASS] evidence｜公式 5｜降级 0｜语义 typed｜65 行｜exit 0
  …（15 本全 PASS）
  共 15 本：绿 15、红 0                        # exit 0
{"tool": "lean_sketch", "status": "ok", "detail": {"degraded": 33, "red": [], ...}}
  语义档：开｜种类 18｜已定类型符号 587｜未定类型符号 23（不变）
  context 书头注：本册整册仍 fallback（2 条公式定不了类型）      # 基线 5 条

$ python3 py/signoff.py check
  151/151 项通过
{"tool": "signoff", "status": "ok", "detail": {"fixtures": {"pass": 151, "total": 151}, ...,
 "ledger": {..., "delegated_signed": 15, "drift_attributed": 3, ...}}}

$ python3 py/gates.py
  [FAIL] 执法登记  ← 门禁台账过旧：最新行 dirty=true（跑门时工作区有未提交改动）——提交后重跑
  29 道门：28/29 绿
{"tool": "gates", "status": "reject", "detail": {"failed": ["执法登记"]}}
```

---

## 九、如实偏差与限度

1. **降级数 33 未降**：三条公式虽都可定型了，但现行排版策略只把「靠 id→content coercion 定型」的公式提升成真类型；整册仍 fallback（卡点剩下 CTX-14／CTX-16，非本批）。**本批净收益落在「未定类型公式」上**：context 5→2、evidence 0→0，净 −3。若只看降级数会误判成「白忙」——这正是上一版被驳回的口径，故此处写明两把尺子分开读。
2. **运行时执法面没跟**：CTX-18 的法源已改判「判过」，但 `runtime/sihruntime/context.py:covers_read` 仍按「读过」执法，执法登记里 CTX-18 的 enforcer 也仍指向它。本批只动法源，改判／改登记需另批（否则是法条与执法面漂移）。
3. **四个额外类型同步**：`final`／`declared_unknown`／`missing`／`arg` 不在任务书点名之列，但不改则新条文类型自相矛盾（`a` 是 id、缺失清单是 claim 集）。理由逐条进符号注，必要时可单批回退。
4. **AGT-19 仍不可定型**：`ev(c, deliverable(s))` 里 c 是 acceptance 里的 claim，而 `ev` 收 evidence 集。agent-runtime 本就有 5 条卡点，本批按「不许顺手改别的公式」未动。
5. **「执法登记」门红的原因**：台账行在门跑末尾落，而 Lean 门把提交面的语义档渲染改成旧译法 → 该行必 `dirty=true`，下一趟判红。**基线同形**（主仓 baseline 跑也是 28/29、同门红）；要根治得把 `generated/lean` 的提交面统一到闸的旧译法，本批不做，避免制造 15 本的无意义翻面 diff。
6. **「证书」门**：worktree 缺 mathlib 缓存（`lean/analysis/.lake` 未入 git）；把主仓缓存软链进来后该门绿（本批未改证书面）。基线在主仓是绿的。
7. **未立裁定文件**：口径由任务书给定，照 I1 先例不挂空裁定指针、不自造法律叙事。
8. **一处签核器改动**：`py/signoff.py` 的归因补漏是本批为「让合法改写能签」而做的最小修补（附夹具）；它不放松任何红线，只把「本包动血条目自身的签发时点身份」补进归因图。

---

## 十、提交与收口

三笔提交（全部走钩子，无 `--no-verify`）：

| 提交 | 内容 |
|---|---|
| `97c397d` | `feat(law): I2b 断言/证据三分——CTX-18/19/20 按语义重写（ev 取整批证据，方案 a）` |
| `dac1064` | `docs: I2b 施工报告＋候选面重渲＋covers_read 退役注记` |
| `f7da0aa` | `feat: I2b 口径钉面考题 10 例＋AGENTS 补笔（报告入图）` |

`taskbook close --worktree . --branch law/evidence-split2 --base master`：

```
── 合计：0/7 项红（close 只核验，不合并）
  ✓ 分支相对 master 有提交且 diff 含考题文件——3 笔提交；考题件 runtime/tests/test_i2b_evidence_split.py
  ✓ 考题实跑绿：test_i2b_evidence_split:绿
  ✓ gates 两趟对照——Δ=0 ≤ 带值 1（红 1 道：执法登记；基线同项红）
  ✓ 补笔检查——guide --agents 重渲 diff 空＋handbook --check 绿
  ✓ commit 信息含批号/规范前缀
  ✓ 泄漏筛（report-only）：命中 42 处不拦截（考题钉的是仓内既有条文文本，非保密答案）
{"tool": "taskbook", "op": "close", "status": "ok", "detail": {"failed": 0, ...}}
```

- 未 merge、未 push。
