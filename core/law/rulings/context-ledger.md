# 上下文入账（账本只记引用）

上下文管理与运行时的接点只有一处：**每一轮模型调用前，先落一条 `context.assembled`**，账上只留版本、引用与逐节账，正文进物件库。本件定事件形状、五道复核、旧会话豁免与 token 取数口径，作为 runtime 法 AGT-13／14 与 CTX-04／10／15 的对应说明。

## 一、事件形状（每轮一条，模型调用之前）

- 种类：`context.assembled`；位置：紧挨 `model.requested` 之前；粒度：一次模型调用一条（工具来回多轮则多条）。
- 字段（闭集）：
  - `actor／turn／step`：谁、第几轮、哪一步；
  - `ctx_version`：装配器规范形指纹 `ctx:<16hex>`（CTX-04）；
  - `ctx_ref`：物件库哈希（正文所在），账本只存这个引用；
  - `kinds_version`：种类注册表指纹 `ck:<16hex>`（CTX-15，换注册表即可追溯）；
  - `estimator`：token 估算器铭牌（`est:chars4@1` 或 provider 真值口径）；
  - `tokens／budget`：输入 token 与这轮上下文预算（CTX-02）；
  - `sections`：逐节 `{id, kind, mode, tokens, version, trust}`，**不含正文**；`mode ∈ {inline, pointer}`；
  - `dropped`：逐条 `{id, kind, tokens, why, policy}`（CTX-03：丢要留痕）；
  - `stale`：判旧的小节 id（CTX-12）。
- `model.requested` 带 `ctx_version／ctx_ref／input_tokens／token_source`；`model.responded` 带 `output_tokens`。**花费＝输入＋输出，逐条相加，不许自报**（AGT-14／CTX-10）。

## 二、正文去哪（账本只记引用）

- 装配结果整块存物件库（`Artifacts.put`，内容寻址、取件重算哈希）；账本只留 `ctx_ref`。
- 指针卡（超单元预算的小节）在上下文里只有 `ref／size_tokens／preview／trust／version`；原文同样在物件库，展开受同一单元预算。
- 复核引用指空即红（AGT-13）；台账不因正文膨胀，隐私面也不整份落账。

## 三、五道复核（`sih verify`／replay 执法）

只对 `session.opened` 里声明 `ctx_schema = "ctx@1"` 的会话执法；旧会话原样豁免（append-only，不追改历史账）。

1. 每条 `model.requested` 必有一条与之配对的 `context.assembled`（同 actor／turn／step），缺即红；
2. `ctx_ref` 可取、物件哈希对得上；物件里的 `ctx_version` 与事件所记相等；
3. 每节 `kind` 在 `core/law/context-kinds.toml` 已声明（CTX-15）；
4. 候选小节里没进上下文的，必须在 `dropped` 有痕（CTX-03）；
5. 花费重算：逐轮 `input_tokens + output_tokens` 相加＝会话计数；任一轮输入超 `budget` 或累计超代理 token 预算即红（CTX-02／AGT-06）。

## 四、token 取数口径

- 两个都记：`tokens`（本轮判卷用的数）＋ `token_source`（`provider` 或 `est:chars4@1`）。
- 判卷（C3）只用固定估算器口径，provider 报的 `prompt_tokens` 作旁证——换模型不可比，估算器可复算。
- 输出侧仍用 provider 的 `usage.tokens`；没有则回落到估算器，`token_source` 如实记 `estimate`。

## 五、会话与交接

- 新会话在 `session.opened` 记 `ctx_schema`；新旧分界即此，不按日期、不按文件。
- 交接明借的落点定在计划数据件：`plan.toml` 的 step 预留 `shared = [...]`；子步上下文 ＝ 父上下文子集 ∪ 明借（CTX-07／13），暗借即红。**本批只定字段位置与口径**——运行时当前是顺序步骤、没有委派步骤，`shared` 的执法随子代理批（与 AGT-05 委派）一起落，不拿空字段假装已执法。
- 子代理的工具面不扩父代理（AGT-05）；其上下文预算按自己的工牌，不继承父余额（CTX-02）。

## 六、限度与候办

- 本件只定账本接法，不改上下文法源；`ctx_recorded`／`responded_tokens` 是 runtime 草案名，入册时随符号表归一。
- 机械过滤 v1：工具结果只保留标量与短文本，长文本以“已存物件库”占位并以 `filtered_from` 回指；语义过滤（PTC／摘要）候后续批。
- 估算器换装（真分词）＝换 `estimator` 铭牌，旧账按其铭牌口径读，不回溯重算。
- 旧臂不动：C3 只在新会话／新臂启用 `ctx@1`，保证与历史对照干净。
- 上下文正文属会话隐私，物件库本机、不入仓、不随包外发。

来源：2026-10-27 用户批准（先法后码、账本只记引用、token 双记、旧会话豁免、交接明借住计划）。
