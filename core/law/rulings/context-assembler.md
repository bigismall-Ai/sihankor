# 上下文装配器开立（铭牌先于代码）

法在册之后才许写码：本件给上下文装配器登记铭牌、定六型负例、把种类注册表的失败关闭校验与装配面一起落地。代码只按 `core/law/context-kinds.toml` 求值，判据不进口。

## 一、范围与顺序

- 名：`context-assembler`（上下文装配器）；位：`py/context_assembler.py`。
- 顺序：法（CTX-01～16）→ 铭牌（本件＋`core/law/device-plates.toml`）→ 代码 → 门。**铭牌先于代码，负例先于验收。**
- 本批只做「一轮装配」这一件事：选料、单元预算与转指针、份额装箱与丢弃留痕、规范形指纹、陈旧、交接；不做真实分词（token 数由调用方给，本器不猜）、不接 LLM、不写网关。

## 二、铭牌三格（NPL-01）

- 口（sig）：装配单＋物件库 → 一轮上下文（ctx_version／sections／dropped／by_kind）；`--check` 走自检。
- 规格（spec）：按种类注册表装载，失败关闭；search／lazy 须检索命中，summary 须带可解 refs，filtered 须带可解原文指针；单节超 unit_budget_tokens 转指针卡（原文留库，卡带 ref／size_tokens／preview／trust／version）；按 budget_share 装箱，超份额按 drop 策略丢弃并逐条留痕；卡片按（种类序、id）固定排序，ctx_version＝规范形哈希；`stale` 判旧、`check_handoff` 验子集。
- 出处（prov）：本裁定＋`core/law/context-kinds.toml`（取值面）＋`core/law/rulings/context-probe-1.md`（种类法入册）。

## 三、六型负例（自检全部实跑）

1. 未声明 kind → 拒装（CTX-15）；
2. 份额总和 > 1（注册表面）＋超份额且 drop=never（装配面）→ 拒载／拒装；
3. 按需小节未检索命中（match≠hit）就装 → 拒装（CTX-05）；
4. 单节超单元预算却要求强内联 → 拒装（CTX-16：超限必须转指针）；
5. 超限转指针但 ref 缺／取不到原文 → 拒装（指针指空）；
6. 指针卡带上游版本：上游版本一变即判旧（CTX-12，别让指针成死快照）。

另加注册表失败关闭五型：kind 缺字段、份额和越界、单元预算不大于预览、untrusted 却 verify=none、id=locator 却非 derived——一律整册拒载。正例面：同入同出（两跑字节同）、规范序、超份额丢弃留痕、摘要引用取不到即拒、交接越权即拒、交接子集不拒。

## 四、注册表失败关闭具体口径

- 键闭集：`id／source／loading／trust／budget_share／drop／verify／unit_budget_tokens／pointer_preview_tokens／expand_tool／note`，多一键或少一键即拒（防拼写走私）。
- 取值闭集：`loading ∈ {resident, lazy, search, filtered, summary, derived}`、`trust ∈ {trusted, trusted-schema, untrusted}`、`drop ∈ {never, lowest, summarize}`、`verify ∈ {guide, intent, schema, independent, spec, symbols, source, summary-refs, refs, declared, none}`；代码与数据双面绑，改值必须换注册表并走修订链。
- 结构约束：id 唯一、`0 < budget_share ≤ 1`、份额和 ≤ 1、`unit_budget_tokens ≥ 1`、`pointer_preview_tokens ≥ 1` 且 `< unit_budget_tokens`、untrusted 的 verify 不得为 none、`id == "locator"` 的 loading 必须为 `derived`。
- 注册表指纹＝整份文件字节哈希（`ck:` 前缀，机器派生；注释与空白同算——改一字即换指纹）；装配结果带回 `kinds_version`，换了注册表即可追溯。
- 两个时点：**加载即验**只验注册表本体（上列各条）；**未声明 kind** 不在加载面（加载时手上没有小节），在装配入口第一条拒（CTX-15）。声明与执法对表见 RUL header-claims 与 `core/law/header-claims.toml`。
- 限度（如实声明，不做假承诺）：`verify` 现值只作结构检查，按值执行的复核未实现；`drop="summarize"` 当前与 `lowest` 同效（直接丢，不生成摘要）；CTX-20 只验 `derivation` 形，locator 条目是否命中本轮 `evidence_req` 未在运行时校验。三条列候办，见 RUL header-claims。

## 五、取舍与限度

- token 数由调用方给：本器不做分词，不猜；C3 对照时由计量面给真值。
- 预览按「一 token 约四字符」粗估并受 `pointer_preview_tokens` 上限约束；粗估只影响指针卡大小，不影响原文。
- 物件库默认 `generated/context-artifacts/`（可由 `--artifacts` 换）；ref 只许库内相对路径，绝对路径与 `..` 一律拒。
- 份额与单元预算仍是**未校准 v1**：本器只保证结构（声明、不越、超限转指针、丢弃留痕、指纹稳定），松紧由真会话数据走修订链再校。
- 交接只验「子集＋明借」，不做跨代理实际传递；网关衔接候运行时批。
- 摘要类只验「带 refs 且可解」，不验摘要语义忠实（那属人审／后续见证面）。

## 六、门与候办

- 新立第十九道门「装配」：`context-assembler --check`（注册表拒载面＋六型负例＋正例＋确定性）；铭牌值守面写 `gate:装配`，与覆盖门「铭牌必有考卷」对齐。
- 候办：真分词与计量面接 C3；`ctx_version` 与运行时账本打通；摘要忠实见证；指针展开超预算的二级裁剪（expand 出的片再超限时的降级规则）。
- 本批不动运行时（runtime/ 另仓件），不动 CTX 公式；只加设备与门。

来源：2026-10-26 用户开工令（铭牌先于代码、五型负例加第六型「指针带版本上游变即判旧」、注册表失败关闭随本批落地）与 RUL context-probe-1／probe-trigger-relative。
