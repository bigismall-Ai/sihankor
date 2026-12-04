# W1 席交付：签收批准范围改「点名名单制」

分支 `law/ledger-cutover-w1-signscope`（基线 master `757ab31f`）。只改五件，见 §二。

## 一、为什么改（回炉背景）

用户 2026-12-03 只批准了**当时账本（截至第 260 行）live 未撤的机器代录人签 35 行**
（22 行 ZCode 直签 ＋ 13 行「moc（用户批准…」别名），记 `by=moc`、`via=ZCode`、
`legacy_basis="user_confirmed_2026-12-03"`。

但旧实现 `_attribute` 是按**行形状**判：凡是机器代录（ZCode/别名）且未撤的人签，一律记
`user_confirmed`。账本后来长出的第 268 行（`human_signed` signer=ZCode）因此被自动记成
「用户批准过」——**把没批过的算成批过的**。页是内容寻址、不可改，必须在迁移口径上先修。

修法一句话：**把批准范围从「形状」改成「点名名单」——判据住数据件，代码只查表。**

## 二、改了什么（文件清单）

| 文件 | 性质 | 说明 |
|---|---|---|
| `core/law/signoff-approval-scope.toml` | 新增（判据件） | 批准范围白名单：35 条 `ev:` 行指纹 ＋ 元数据（`schema`/`approved_at`/`approved_through_line`/`approved_basis`/`approved_count`/`ruling`）＋ 说明注释（范围外一律 `legacy_unverified`、扩范围须改本件走裁定）。 |
| `experiments/rigs/gen-signoff-approval-scope.py` | 新增（一次性生成器） | 从 `core/law/signoffs.ndjson` 机械生成上述 TOML；缺省截止第 260 行；确定性输出（两遍 md5 相同，见 §三）。硬断言 `approved_count==35`（ZCode 22＋别名 13），不符即拒写不落盘。 |
| `py/page_ledger/migrate_signoffs.py` | 改 | ①新增 `load_approval_scope()`（缺件/坏形/键闭集不符/计数不符 → `PageLedgerError`，**绝不退化成形状判**）；②新增 `_check_scope_against_ledger()`（名单 ↔ 账本自洽校验，fail-closed）；③`_attribute` 改为查表：人签只有「未撤且行指纹在名单内」才记 MARKER，名单外一律 unverified；④`migrate()` 装载名单并把 `approval_scope` 传进 verifier。 |
| `py/page_ledger/signoff_pages.py`（仅确需的深度防御） | 改 | `verify_signoff_pages` 新增可选 `approval_scope` 参数：带 `user_confirmed` 的页其来源行**必须在名单内**（单向安全校验，防「没批过的被算成批过的」）。不改既有判据口径。 |
| `runtime/tests/test_page_ledger_migrate_signoffs.py` | 改 | 见 §三：计数全部现算化 ＋ 两个永久考题（未来新行不获批准 / 名单缺件、坏形 fail-closed）。 |
| `runtime/tests/test_page_ledger_signoff_pages.py` | 改 | 去掉写死的 260/246 行数（改为账本现算）；新增 verifier 名单单向校验考题；夹具补名单件。 |

边界遵守：**未改** `py/gates.py`、`py/page_ledger/{writer,store,index,cli,checkpoint,policy}.py`、
`core/law/ledger-policy.toml`、`core/law/signoffs.ndjson`（旧账一字未动）、`py/signoff.py`、
`py/enforcement_registry.py`、`generated/`、master 分支。测试全用临时目录，未写 `~/.sih`。

## 三、读数（本分支账本 268 行）

生成器自查：`approved_count=35`（**ZCode 直签 22 ＋ 别名 13**），指纹无重复。
生成器确定性：连跑两遍 `md5 -q` 均 `1d6c17071e92fd6491ae4c603bb11c29`（同字节）。

迁移真账（268 行）读数与不变量：

| 项 | 读数 | 断言形式 |
|---|---|---|
| 迁移行数 / 导入页数 | 268 / 268（重复行 0） | 恒等式：`imported + duplicate_rows == rows`；`页数 == 唯一行数` |
| `user_confirmed` | **35** | 恒等：`== 名单 approved_count`，且只出现在 `signoff_human` 的 sign 页；`named sources == set(scope.rows)` |
| 名单外机器代录人签 | 全部 `legacy_unverified` | 逐页断言（含第 268 行——本分支里它就是「名单外」的活实例） |
| 被撤/驳回人签 | **43 行** unverified（5 驳回 ＋ 38 被撤代录人签） | 现算：`5 == 账本 signoff_rejected 行数`、`38 == 账本被撤 machine-recorded human 行数`；本人（moc）直签被撤 5 行**空 basis**（照旧） |
| 人签页 unverified 合计 | **44**（43 ＋ 第 268 行名单外未撤 1 行） | 恒等：`人签 unverified == 驳回(5) + 被撤代录人签(38) + 名单外活人签(1)` |
| 撤单行 | **43** 行 unverified | 现算：`== 账本 signoff_retracted 行数`，逐页断言 |
| moc 直签空 basis | **84** 行（79 活＋5 被撤） | 现算：`== 账本 signer=="moc" 的 human_signed 行数` |
| `delegated` | **21** 页 | 现算：`页数 == 账本 delegated 行数`；**每条**都能解析到账本已 granted、`[from,to]` 窗口含裁定日、`uses ≤ max_uses` 的授权状（现全部 `m:b52f906d5e9018e0`，max_uses=500，窗口 2026-12-02～2027-03-02，合法代签、非 user_confirmed） |
| 生效裁决数 | **141** | 现算：`== 账本未被撤的裁决行数` |
| 撤单生效数 | **43** | 现算：`== len(_row_retractions(账本))` |

> 关于「44／43」口径：任务书写「被撤/驳回恰 43 行 unverified」。实测**被撤或驳回的
> 人签页 43 行**（5 驳回 ＋ 38 被撤代录人签），另有第 268 行（名单外、未撤）也记
> unverified，故 `signoff_human` 上 unverified **合计 44**。旧测试写 `(5, 38)` 对应
> 260 行快照；260→268 期间账本未增被撤人签，38 未变。本席按账本现算写断言，不改账。

## 四、测试末 5 行

### 迁移套（24 项）
```
Ran 24 tests in 28.330s
OK
```

### 页套（31 项）
```
Ran 31 tests in 20.576s
OK
```

### 全量活页账套 `test_page_ledger_*.py`
见 §六「全量套结果」。已知非本席红：门数 33 vs 30（`test_page_ledger_gate`）、10k 基准
超 10ms（`test_page_ledger_v2_write`）、候选面过期——**这三件不属本席，未动**。

## 五、合并兼容性（主仓已前进到 269 行）

主仓 master 已由 `757ab31f` 前进到 `363867c1`，`core/law/signoffs.ndjson` 增至 **269 行**
（新增第 269 行 `delegated_signed`，actor=d，挂同一张授权状 `m:b52f906d5e9018e0`）。
本席**未 rebase、未改账本**；分支读数按本分支 268 行账本。

**断言分三类（合并到 269 行后不假红）：**

1. **恒等式**（与行数无关）：`imported + duplicate_rows == rows`、`页数 == 唯一行数`、
   `attribution 合计 == 唯一行数`。
2. **现算**（跟着账本长）：delegated 页数、撤单页数、被撤/驳回人签数、moc 直签数、
   生效裁决数、process 页数——一律 `== 账本对应行数`。
3. **依赖 ≤260 的批准范围**：`user_confirmed 恰 35`、`named sources == set(scope.rows)`——
   这两条只依赖**名单件**（不含新行），账本再长也不变。

**已实测合并不假红（两条真证）：**
- 把主仓 269 行账本 + master 的包仓导出到临时树，装本席代码与测试，跑两个套件：
  `Ran 24 tests … OK`、`Ran 30 tests … OK`（在真实 269 行树上零假红）。
- 直接迁 269 行账本：`rows 269 / imported 269 / reds 0`，confirmed **35**、
  human unverified 44、retract unverified 43、plain human 84、delegated **22**、
  生效裁决 **142**、撤单 **43**。
- 另在测试里固化「**未来新行不许自动获批准**」钉子：把真实账本临时追加一行新
  `human_signed(signer=ZCode)` → 该行 `legacy_unverified`、`user_confirmed` 仍 35
  （`test_ledger_prefix_copy_invariants_hold`）。

**合并到 269 行后的预期读数：** 行数 269、页 269、confirmed 35、human unverified 44
（不变，新行是 delegated 不是人签）、retract unverified 43、plain human 84、
**delegated 22**、生效裁决 **142**、撤单 43、reds 0。

## 六、偏差与待裁点

1. **「43／44」口径**（被撤/驳回人签）：被撤或驳回的人签页恰 43 行（5 驳回＋38 被撤
   代录人签），另第 268 行（名单外未撤）也 unverified，故 `signoff_human` 上 unverified
   合计 44。按账本现算写断言，见 §三注。非改账、非改判据。
2. **verifier 只做单向安全校验**：完整双向（名单每条都恰对上一张页）由迁移面按集合相等
   断言；verifier 也可被部分账调用，故只校验「带 MARKER 的页必须在名单内」。
3. **`_check_scope_against_ledger` 的严格度**：名单行若在账本 `approved_through_line`
   之后或账本找不到，一律 fail-closed 拒迁（防名单被手改／账本被换）。
4. **第 268 行（本分支）／第 269 行（主仓）需用户补裁**：第 268 行是一条 ZCode 直签
   `human_signed`，**不在批准范围**，现记 `legacy_unverified`；要变 `user_confirmed`
   必须用户补批（改名单件走裁定），本席**未替用户批**。主仓第 269 行是 delegated
   （合法代签，不是人签），无需补批。

## 七、需用户补批清单

- **含第 268 行（`human_signed`, signer=ZCode）**：需用户明示是否补批。不补批即永久
  `legacy_unverified`（当前状态）；补批须改 `core/law/signoff-approval-scope.toml`
  （或走扩范围裁定后重跑生成器），并把 `approved_count` 改 36——**须用户裁定，本席不代批**。
