# 潮汐账本本体与「跑过」

签发人：moc（用户 2026-12-13 回复「都行」点头，ZCode 代跑）。

## 一、判定

三件事分开说，各有一条结论：

1. **账本本体**：`L` 与 `ledger` 模型书（PGL-01…15）**不是同一本账的两种形**，是两本不同层的账——`L` 是「事件序列集合」（涨潮步／落潮回执／设备调用记录的落点），`ledger` 是「活页页集合」（页体结构：页号、父页、字段、检查点）。法源里**没有一条公式把两者连起来**（证据见 §二）。所以「设备层纳入潮汐」要补的是 `L` 的本体建模，不是复用 `ledger`。
2. **「跑过」**：法条认**涨潮**（AUD-10 写在 `flow.record` 上），代码只认**落潮**（`tide_poc.py:784` 只取 `ebb`）。方向定为**代码向法条对齐**（法条不动、代码改），并**另立**一个认 `dev.record` 的设备层谓词，不塞进 `witnessed`。这一条的**身份口径**不在本件：设备是谁、两张卡算不算同一台，一律按新甲《设备身份按挂载判》的 `id_of` ——本件只管「这台设备在账上有没有一条调用记录」。
3. **设备调用账**：今天只有进程内存面＋一个不在盘的派生件，**无可读账面**；本件只写「最小持久口径」的方向，不设计任何对生产库或生产页根的写入。

**与旧稿的差别（本批已建成、已验过）**：旧稿说「设备身份算不出、口型没有挂载面」——那是当时实况。本批设备卡线已落地：84 台设备 84 张卡、43（本批乙后 44）台进册、同身份 0 对、判重门已挂提交闸第八道（新甲 §四／§五）。所以本件里凡是「设备是谁」的指认，今天**有读数面可查**；但「设备在潮汐账上跑没跑过」这一条**仍然只有内存面**，两件事必须分开说，不许拿设备判重门的绿去当「跑过」的证。

## 二、账本本体：`L` 与 `ledger` 是什么关系（带证据）

| 项 | 证据 | 是什么 |
|---|---|---|
| `L` | `core/law/signature.toml:119-127`：`kind="meta"`、`type="set content"` | 一个**内容集合**——账上每一条记录是一段 content |
| `L` 的用法 | `tide-transaction.toml:100`（TID-03）、`:107`（TID-04）、`:230`（AUD-03）、`:237`（AUD-04）、`:274`（AUD-10）、`layer-boundary.toml:157`（ONT-22 `dev.record(…) ∈ L`） | 全是**成员关系**（某条记录在不在账上） |
| `ledger` 册 | `ledger.toml:1`、`:18`（`Pg`＝页集合）、`:30`（PGL-01） | 论域是 **`Pg`＝页集合**；公式讲页号内容寻址、父页闭合、检查点单调 |
| 定义层 | `core/law/axioms/models/ledger.lean:1-20` | 建的是**页账**，`L` 不在其中 |
| 两册互指 | `grep -rn "Pg" tide-transaction.toml` 无命中；`ledger.toml` 全文不出现 `∈ L` | **没有一条公式把 `Pg` 与 `L` 连起来** |

结论与代价：二者**层不同、无桥**。`Pg` 是「页怎么组织」（结构法面），`L` 是「事件有没有发生」（记录法面）。要说「页账是事件账的物化」，得新立一条桥（本件不立，只记缺口）。`ledger` 在公式级线内（`ASSUMED.toml:16` 的 `[scope].books` 含 `ledger`）**不代表 `L` 已建模**。`L` 的本体建模是新册或新节，不能靠扩 `ledger.lean` 完成——扩它会把「页」与「事件」两种记录混成一个结构。

## 三、哪些「假定」条目因此解锁（逐条：还差什么）

范围先钉：`[scope].books` 九本（`ASSUMED.toml:16`），`layer-boundary` **不在册**（见 §六）。

| 条目 | 原文式子 | 假定登记 | 模型化 `L` 之后还差什么 |
|---|---|---|---|
| TID-03 | `tide-transaction.toml:100` `flow.record(p,u,out(p)) ∈ L` | `ASSUMED.toml:200-204` c | ①`L` 本体 ②`flow.record` 写入关系 ③`out` 取值定义 ④只追加不变式 |
| TID-04 | `:107` | `:206-210` c | 同上；另加 `consumed`／`accept` 两谓词的桥 |
| AUD-03 | `:230` `dead(e) ⟺ e ∈ G_orch ∧ ¬witnessed(e)` | `:302-306` a | ①`witnessed` 定义 ②`G_orch` 的节点/边集（`models/tide.lean` 只把 G 取作三族并，`G_orch` 自身 opaque） |
| AUD-04 | `:237` | `:308-312` a | ①`L` ②`ebb.check`（只有签名）③`G` 已有 |
| AUD-10 | `:274` | `:332-336` a | ①`L` ②`flow.record` ③`out`；另有一处口径冲突须先裁（§四） |
| GRA-02 | `:26` `G_prov = fold(L, invocation)` | `:152-156` b | ①`L` ②`fold` 的定义 ③`invocation` **根本不在册**（符号门扫 320 条公式抽 792 个符号，无它——它出现在项位当变量实参，取词口径不入册） |
| THM-01 | `:184` | `:266-270` b | ①`flow.all`／`ebb.all`／`edge.all` 三集合模型 ②`count` 语义 ③`recompute_count` 上界 |

同卡点一并列的还有 AUD-05／AUD-06／AUD-08／TID-07／TID-10／TID-11／TID-12／THM-03 八条，**同挂 `L`**，`L` 一立即可整批重估；本件不逐条另写。

## 四、「跑过」：法条留、代码改、设备层另立

- **法条**：AUD-10（`tide-transaction.toml:272-276`）把 `witnessed(x)` 定义在 **`flow.record`**（涨潮步）上。**原样不动**。
- **代码现状**：`tide_poc.py:784` `witnessed = {… for ev in LEDGER if ev['type'] == 'ebb'}`——**只认 `ebb`，完全不认 `flow`，也不读 `dev.record`**。
- **差别（写清）**：
  - **闭合的潮**：`tide()` 在闭合分支写 `flow`→`ebb`→`tide_committed`（`:654-658`），两读**结果相同**。
  - **回滚／异常的潮**：铁鸟网关先写 `flow`（`gateway.py:184`）再跑设备、再写 `dev.record`（`:189`）、再写 `ebb`（`:194`）。中途抛错（设备报错、验收拒、证据判值越集）就出现「**有 flow 无 ebb**」：按法条算**跑过**，按代码算**没跑过**——它决定设备层「死边」清单在失败批上的读数（把真跑过的边报成死边）。
- **代码对齐方向（不写实现）**：把 `witnessed` 的取数从 `ebb` 改到 `flow`（法条口径），`ebb` 另作「落潮回执」读数；两读数各自成表，不互相顶替。
- **设备层另立的谓词（只列不加）**：

```
witnessed_dev(d) ⟺ ∃ e . e ∈ L ∧ ekind(e) = dev_record ∧ rec_dev(e) = d
```

  名字查册：`witnessed_dev`＝0、`ekind`＝0、`rec_dev`＝0、`dev_record`＝0；`rec_pair`＝1 但语义是「(代理, 设备)」对（`signature.toml:3351-3359`），**不能拿来当 `dev.record` 的投影**。须新立四枚：

| name | kind | arity | type | note |
|---|---|---|---|---|
| `witnessed_dev` | predicate | 1 | `id` | 设备 d 在账上有一条 `dev.record` |
| `ekind` | function | 1 | `content -> content` | 取一条账记录的事件型名（取值＝`EVENT_TYPES` 子集，`tide_poc.py:350`） |
| `rec_dev` | function | 1 | `content -> id` | 取一条账记录里的设备位 |
| `dev_record` | function? | 0 | `content` | 事件型名常量「dev.record」——**法上今天没有事件型名符号**，`EVENT_TYPES` 只是代码里的字符串闭集，这是法—码之间的一处真缺口 |

  另注：`flow.record`（三元写动词）与事件型名 `'flow'` 同名不同物；若立事件型名符号，须把 `flow`／`ebb`／`dev.record` 三者的「事件型读法」与「写动词读法」分开写明。

## 五、设备调用账落在哪：现状与最小持久口径（只写方向）

**现状（如实）**：

- 写点：`gateway.py:189` 每台设备每次调用写一条 `dev.record`（`task／component／step／device／in_hash／out_hash／uncertainty`），全部走 `tp.append_event(...)`，落**同一个进程内 `tp.LEDGER`**（`tide_poc.py:349`；`reset_state()` 清空）。
- 唯一落盘点：`pcm.py:296` 写 `generated/ironbird/ledger.ndjson`；该件**盘上不存在**（`generated/ironbird/` 只有 `crosscheck.md／report.md／rust-report.md`），**git 不跟踪**。
- ⇒ `dev.record` 现在**没有可读存量账**，只有跑批时可读。**「无账」不等于「没跑过」**——今天对设备层「跑过没有」只能记「无账可判」。
- **本批补一句设备层读数实况**：设备判重门（`python3 sih plate-map --cards`）今天能给的是**设备是谁／重不重**（84／84／44／40、同身份 0 对、同口族 3 族），**不是**「这台设备在账上跑过没有」；`dev.record` 仍只有内存面。两个读数面别混用——判重门绿不等于有设备调用账。

**最小持久口径（方向）**：

1. **落哪本账**：落 `L`（事件账），不落 `Pg`（页账）。
2. **只追加**：`append_only(L)` 即够，不必先建哈希链（哈希链是 `append_event` 的实现细节，可留可不用）。
3. **何种形**：一行一事件、键序固定、值面自带 `in_hash`／`out_hash`／`uncertainty` 三件的 ndjson。**不设计**页账那种父页/检查点结构。
4. **写点唯一**：只在总台这一层写，设备自己不记账。
5. **不碰生产**：不写生产页根、不写生产库。

## 六、设备层的「声明集」：缺口与方向

- **法上一句话**：设备之间无边（ONT-02，`layer-boundary.toml:24`）。所以声明集不能写成设备—设备边，只能是**计划里的设备位**与**显式接缝**（经计划槽位相邻的两步）。
- **现状**：`toolkit/devices/ironbird/src/ironbird/plans.toml` 两组组件、**七个设备位**（`find_card_hits`：`open_file`／`read_bytes`／`normalize_text`／`search_keyword`；`clock_age_check`：`clock_pair`／`diff_time`／`threshold_gate`）。这是唯一的成形计划声明面。
- **缺口一**：总台 `py/desk_gateway.py` 全文**零次**出现 `plan`——总台没有可读的计划声明；读 `plans.toml` 的只有铁鸟侧与覆盖门。
- **缺口二（本批收敛，指新甲／新乙）**：旧稿说「口里出现的名字算不算类型，今天没有挂载面可读」——这一维本批已有落点：设备卡（`architecture-prep/device-card@2`，闭键集）＋契约类型表（`core/law/contract-types.toml`，11 型，装载即验），判重门按卡算身份。但**法源牌（18 张）与设备卡（84 张）是两本册，今天没对齐**：牌不能直接喂设备层声明，声明集的「口型维」仍要等两本册对齐（新乙 §六）。
- **方向（不写实现）**：把「计划声明面」立成数据件（按 ONT-10 三件齐），由总台在读计划时取同一件；「接缝」显式写成「经计划槽位」的二元关系，不写成 `edge(d1,d2)`。另记两处陈旧：`gateway.py:20` 与 `pcm.py:11` 头注仍写旧位，实际已搬 `toolkit/devices/ironbird/src/ironbird/plans.toml`。

## 附件 A · layer-boundary 入线分类清单（25 条）

先复核条数：`grep -c '^fact_id' core/mathematical-model/layer-boundary.toml` ＝ **25**（ONT-01…12、15…27，缺 13／14）。上一单报 26 是错的，差 1 条，本件按 25 计。其中 ONT-04（口对不上不接）的「口型闭集」在本批改指**设备卡与契约类型表**（新乙），不再指词册。

来源：用户 2026-12-12 方向一／二／五；ZCode 裁 R541／R546；承接 `r37tide8-prep/ruling-c-tide-ledger.md`（只改指向新甲／新乙的段落，并加一句设备层读数实况）；只读核对＝`core/law/signature.toml`（`L`／`rec_pair`／`fold`）／`core/mathematical-model/tide-transaction.toml`（TID／AUD／THM）／`ledger.toml`（PGL）／`layer-boundary.toml`（ONT／25 条）／`core/law/axioms/models/ledger.lean`／`core/law/axioms/links/ASSUMED.toml`／`toolkit/devices/tide-poc/src/tide_poc.py`／`toolkit/devices/ironbird/src/ironbird/gateway.py`、`pcm.py`、`plans.toml`／`python3 sih plate-map --cards` 读数（84／84／44／40）。

