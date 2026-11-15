# 变异自证盘点表（exp-borrow-three · INVENTORY）

> 抄三样接入批的盘点面（施工图：experiments/exp-borrow-three-SPEC.md，2026-11-15）。
> 一句话结论：**验证面闭集 26 面（24 道 GATES 门＋判卷＋词典守卫）全数有变异自证**——
> 17 面门内自带（builtin），9 面本批补上（mutations 文件形态，全部实跑杀伤过）。
> 判据住 `core/law/mutation-policy.toml`；机械判读住 `runtime/tests/_mutation_kit.py`
> （跑 `python3 runtime/tests/_mutation_kit.py scan` 即复扫，缺即红）。

## 一、读法

- **验证面闭集**＝GATES 门名真身（py/gates.py 现抽）∪ {判卷, 词典守卫}。面册与闭集
  双向对表：多＝走私面、少＝缺面，双向都红（政策断言 A2）。
- **变异自证两形**：builtin（面内自带负例/变异对照，指针＝文件＋在场标记，装载即验）
  或 mutations（core/law/mutations/*.mutations，本批新形态：一行说明＋detects＋target
  ＋（可省）only 布景＋最小 diff）。
- **边界**：登记册 broken/无执法面条目（64 条）不归本批（并行会话接门批）；pure_law
  认输态（29 条）无验证面、不要求变异。本盘点只罩 enforced 80 条＋「先找全」的验证面。

## 二、A 表：登记册 enforced 条目 × 执法面 × 自证（80 行，机械渲）

| 法条 | 册 | 执法面（证据形） | 本批新增 |
|---|---|---|---|
| AGT-14 | agent-runtime.toml | 防漂（builtin） | — |
| CTX-01 | context.toml | 装配（builtin） | — |
| CTX-02 | context.toml | 装配（builtin） | — |
| CTX-03 | context.toml | 装配（builtin） | — |
| CTX-04 | context.toml | 装配（builtin） | — |
| CTX-05 | context.toml | 装配（builtin） | — |
| CTX-07 | context.toml | 装配（builtin） | — |
| CTX-09 | context.toml | 装配（builtin） | — |
| CTX-10 | context.toml | 装配（builtin） | — |
| CTX-12 | context.toml | 装配（builtin） | — |
| CTX-13 | context.toml | 装配（builtin） | — |
| CTX-15 | context.toml | 装配（builtin）＋防漂（builtin） | — |
| CTX-16 | context.toml | 装配（builtin） | — |
| CTX-20 | context.toml | 防漂（builtin） | — |
| EVI-01 | evidence.toml | 铁鸟（builtin） | — |
| EVI-02 | evidence.toml | 铁鸟（builtin） | — |
| EVI-03 | evidence.toml | 铁鸟（builtin） | — |
| EVI-04 | evidence.toml | 铁鸟（builtin） | — |
| INT-01 | intent.toml | 装配（builtin） | — |
| INT-09 | intent.toml | 意图链（builtin） | — |
| INT-10 | intent.toml | 意图链（builtin） | — |
| INT-11 | intent.toml | 意图链（builtin） | — |
| INT-12 | intent.toml | 意图链（builtin） | — |
| INT-21 | intent.toml | 意图链（builtin） | — |
| INT-23 | intent.toml | 意图链（builtin） | — |
| INT-24 | intent.toml | 意图链（builtin） | — |
| INT-25 | intent.toml | 意图链（builtin） | — |
| INT-26 | intent.toml | 意图链（builtin） | — |
| ONT-01 | layer-boundary.toml | 铁鸟（builtin） | — |
| ONT-04 | layer-boundary.toml | 铁鸟（builtin） | — |
| ONT-10 | layer-boundary.toml | 铁鸟（builtin） | — |
| ONT-15 | layer-boundary.toml | 铁鸟（builtin） | — |
| ONT-16 | layer-boundary.toml | 铁鸟（builtin） | — |
| ONT-17 | layer-boundary.toml | 铁鸟（builtin） | — |
| ONT-22 | layer-boundary.toml | 铁鸟（builtin） | — |
| ONT-23 | layer-boundary.toml | 铁鸟（builtin） | — |
| ONT-24 | layer-boundary.toml | 铁鸟（builtin） | — |
| NPL-01 | nameplate-registry.toml | 铁鸟（builtin）＋誊写（builtin） | — |
| NPL-02 | nameplate-registry.toml | 铁鸟（builtin） | — |
| NPL-11 | nameplate-registry.toml | 覆盖（builtin） | — |
| RT-02 | roundtrip-closure.toml | 合拢（builtin） | — |
| RT-03 | roundtrip-closure.toml | 合拢（builtin） | — |
| RT-04 | roundtrip-closure.toml | 合拢（builtin） | — |
| RT-05 | roundtrip-closure.toml | 合拢（builtin） | — |
| RT-06 | roundtrip-closure.toml | 合拢（builtin） | — |
| RT-09 | roundtrip-closure.toml | 合拢（builtin） | — |
| RT-10 | roundtrip-closure.toml | 合拢（builtin） | — |
| RT-11 | roundtrip-closure.toml | 誊写（builtin） | — |
| RT-12 | roundtrip-closure.toml | 誊写（builtin） | — |
| GRA-01 | tide-transaction.toml | 自检（builtin） | — |
| GRA-02 | tide-transaction.toml | 自检（builtin） | — |
| GRA-04 | tide-transaction.toml | 自检（builtin） | — |
| GRA-10 | tide-transaction.toml | 自检（builtin） | — |
| GRA-12 | tide-transaction.toml | 自检（builtin） | — |
| TID-01 | tide-transaction.toml | 自检（builtin） | — |
| TID-02 | tide-transaction.toml | 自检（builtin） | — |
| TID-03 | tide-transaction.toml | 自检（builtin） | — |
| TID-04 | tide-transaction.toml | 自检（builtin） | — |
| TID-05 | tide-transaction.toml | 自检（builtin） | — |
| TID-06 | tide-transaction.toml | 自检（builtin） | — |
| TID-07 | tide-transaction.toml | 自检（builtin） | — |
| TID-08 | tide-transaction.toml | 自检（builtin） | — |
| TID-09 | tide-transaction.toml | 自检（builtin） | — |
| TID-10 | tide-transaction.toml | 自检（builtin） | — |
| TID-11 | tide-transaction.toml | 自检（builtin） | — |
| TID-12 | tide-transaction.toml | 自检（builtin） | — |
| TID-14 | tide-transaction.toml | 自检（builtin） | — |
| THM-02 | tide-transaction.toml | 自检（builtin） | — |
| THM-03 | tide-transaction.toml | 自检（builtin） | — |
| AUD-01 | tide-transaction.toml | 自检（builtin） | — |
| AUD-02 | tide-transaction.toml | 自检（builtin） | — |
| AUD-03 | tide-transaction.toml | 自检（builtin） | — |
| AUD-04 | tide-transaction.toml | 自检（builtin） | — |
| AUD-05 | tide-transaction.toml | 覆盖（builtin） | — |
| AUD-06 | tide-transaction.toml | 自检（builtin） | — |
| AUD-07 | tide-transaction.toml | 自检（builtin） | — |
| AUD-08 | tide-transaction.toml | 自检（builtin） | — |
| AUD-10 | tide-transaction.toml | 自检（builtin） | — |
| GRA-13 | tide-transaction.toml | 自检（builtin） | — |
| GRA-14 | tide-transaction.toml | 提交门（mutations） | ✚ hookgate.mutations |

A 表聚合：自检 29｜铁鸟 15｜装配 13｜意图链 9｜合拢 7｜誊写 3（NPL-01 双钉计入铁鸟）｜
防漂 3｜覆盖 2｜提交门 1——enforced 80 条全落面、面面有证。

## 三、B 表：非登记册承重的验证面（「先找全」面）

| 面 | 自证 | 证据指针 | 本批动作 |
|---|---|---|---|
| 自检 | builtin | py/tide_poc.py:闸可杀（门内变异对照四处坏样本） | — |
| 裁定 | mutations ✚ | mutations/ruling.mutations | 补 |
| 证书 | mutations ✚ | mutations/certificates.mutations | 补 |
| 见证 | builtin | py/witness.py:取反（--selftest 期望翻转必红；另有 --model-dir 换册对照文档） | — |
| 覆盖 | builtin | py/coverage.py:负例夹具（孤儿负例＋platec 自检门内真跑） | — |
| 合拢 | builtin | py/rt_check.py:负例夹具（四坏料各证一次红） | — |
| 词册 | mutations ✚ | mutations/terms.mutations | 补 |
| 符号 | mutations ✚ | mutations/symbols.mutations | 补 |
| 核签 | builtin | py/signoff.py:负正都要（自检夹具负正两测） | — |
| 誊写 | builtin | py/transcriber.py:_selftest_fixtures（负例三型证闸可杀） | — |
| Lean | mutations ✚ | mutations/lean-sketch.mutations | 补 |
| 通道 | mutations ✚ | mutations/intake.mutations | 补 |
| 视图 | builtin | py/view.py:template_selftest（坏模板负例夹具） | — |
| 铁鸟 | builtin | py/ironbird/pcm.py:gateway_selfchecks（闸可杀·ONT-01/04/15/16/17 拒接反例随批真跑） | — |
| 真机对表 | mutations ✚ | mutations/crosscheck.mutations | 补 |
| 内核对表 | mutations ✚ | mutations/kernel-check.mutations | 补 |
| 提交门 | mutations ✚ | mutations/hookgate.mutations | 补 |
| 自报 | builtin | py/guide.py:负例（对齐查负例四型自证） | — |
| 装配 | builtin | py/context_assembler.py:六型负例 | — |
| 意图链 | builtin | py/intent_chain.py:负例须不等（夹具即单测） | — |
| 聊天口 | builtin | py/chat_entry.py:负例（自检负例组在位；该门本环境红＝模型件缺席，不碍证据判定） | — |
| 严酷 | builtin | py/severity.py:负例（负例七型自证） | — |
| 防漂 | builtin | py/header_claims.py:负例五型 | — |
| 执法登记 | builtin | runtime/tests/test_enforcement_registry.py:坏料（十问全坏料夹具） | — |
| 判卷 | builtin | runtime/bench/runner.py:selfcheck_one（金标三向：金标→过、无补丁→fail、错补丁→fail；test_bench_bank.py ②离线常驻） | — |
| 词典守卫 | builtin | py/guard.py:变异对照（判例回放＋双射＋删任一规则其判例必红） | — |

## 四、本批新增变异（9 条，全部实跑杀伤：基线绿→变异红）

| 变异件 | detects | 篡什么 | 杀伤读数（kit run 实录） |
|---|---|---|---|
| mutations/ruling.mutations | 裁定 | 裁定末行「来源：……」被抹掉 | 基线 0 → 变异 1 |
| mutations/certificates.mutations | 证书 | AX-APPEND 证书 hash 对不上证明文件 | 基线 0 → 变异 1（6 张证 5 绿） |
| mutations/terms.mutations | 词册 | 两个词条共用一个中文名 | 基线 0 → 变异 1 |
| mutations/symbols.mutations | 符号 | 谓词 accept 申报元数与调用点对不上 | 基线 0 → 变异 1 |
| mutations/lean-sketch.mutations | Lean | 谓词 Rep 报二元→Prop 位类型错（真红非降级） | 基线 0 → 变异 1（10 本红 1） |
| mutations/intake.mutations | 通道 | INT-01 承重句 ≤ 改 <（身份对不上钉面） | 基线 0 → 变异 1 |
| mutations/crosscheck.mutations | 真机对表 | 盘上 rust-ledger 篡一行（新鲜度红） | 基线 0 → 变异 1（cargo 布景） |
| mutations/kernel-check.mutations | 内核对表 | 盘上 rust-identities.tsv 篡一行身份 | 基线 0 → 变异 1（cargo 布景） |
| mutations/hookgate.mutations | 提交门 | pre-commit 钩子末行 exit 0→1（实跑红） | 基线 0 → 变异 1（git-clone 布景） |

注：symbols 与 lean-sketch 两条都动 signature.toml 元数面，互有交叉杀伤（符号门与
Lean 门都可能同时红）——detects 只记主面，交叉不碍「每面 ≥1 必红」的存在性断言。

## 五、候办（不本批）

1. **旧变异件迁移候办**：tide 门内变异对照、guard 删规则对照、witness 取反、bench
   金标三向——均以 builtin 形入册、行为零迁移（真仓原样自检绿，见考题⑤）；要不要
   抽成 .mutations 文件形态候用户裁定。
2. **提交门盲区注记（诚实记录）**：hookgate 只查「钩子在位且实跑过」——把钩子里的
   执法逻辑掏空（如 GRA-14 段整段绕过）它看不见（钩子照样 exit 0）。本批变异证的是
   「门能红」；「门能识破被阉割的钩子」是门本身的强度缺口，候接门批一并裁。
3. **聊天口环境红**：该门在本机红（模型件 tower_onnx 缺席，登记册 INT-19/20 等
   broken 行同因）——证据在位判定不受影响，门回绿需模型件就位。
4. **政策件裁定挂账**：mutation-policy.toml 未挂 ruling 指针（裁定须用户签发）——
   候补签后补指针（ruling 门只查「写了的指针指得到」，不查「必须有」）。
