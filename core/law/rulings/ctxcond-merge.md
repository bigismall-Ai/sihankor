# ctxcond 合流三裁定：四元归上位分组、ctx_version 定于 CTX-04、仪器钉归铭牌

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、案情

- 预研件 agent-framework（只读仓）的 ctxcond 面与本仓上下文面有一处已知最大同域冲突，详表＝已迁入本仓的对表报告 docs/AGENTFW-COVERAGE.md §三（迁移第 0 号证据件，随本批收编入 git 册）。
- 冲突三件：①kind 分类学两套正交——预研件 ContextCard.kind ∈ {C,T,H,K} 四元（出自条件位 P(I|U,C,T,H,K)）vs 本仓 14 工程种类（context-kinds@2）；②ctx_version 定义分叉——预研件 cv1＝仪器钉∥消费卡集哈希（SPEC-CTX-VERSION §二）vs 本仓 CTX-04＝装配后上下文规范形哈希；③仪器身份 InstrumentPin 四字段在 ctx 侧无对应、眼窝侧有同构零件（铭牌哈希）。
- 对表报告把这三件列为「待用户拍板」；用户已裁（moc，本批照录，ZCode 编排代录），一次裁齐。

## 二、三件裁定（照录）

- 裁定一（kind 分类学合流）：预研件 C/T/H/K 四元不另立分类学，作为本仓 14 工程种类的上位分组；立映射数据件承接（见第三节）；context-kinds.toml 本体一行不动（context-kinds@2 修订链纪律不扰）。
- 裁定二（ctx_version 定义）：以本仓 CTX-04（装配后上下文规范形哈希）为唯一权威；预研件 cv1 的消费面哈希（仪器钉∥消费卡集）降为派生读数，不立新式——派生指标可后续按需加，不动 CTX-04 定义。
- 裁定三（InstrumentPin 承接）：用眼窝铭牌机制（device-plates）承接，不另立平行机制——具体仪器将来按 device-plates 规矩逐件立铭牌，本裁定只定归属。

## 三、数据件指针

- core/law/context-kind-groups.toml：四组各辖哪些 kind、逐 kind 一行归组；来源指针指向预研件 SPEC（agent-framework/ctxcond/SPEC-CTX-VERSION.md §2.1，只读件）与本仓 context-kinds；授权链＝法源 ruling 键指本裁定；单一生效源＝该件（预研件侧不再作为分类学生效源）。
- 归组口径（14 种类全覆盖，每组一轴）：C＝环境既成事实（repo-map、tool-def、snippet）；T＝任务目标（task、intent）；H＝过程记录新旧两端（tool-result、history、intent-history、progress-doc）；K＝共同知识（charter、project-rule、skill、memory、handoff-shared）。
- 对表报告粗映射点名的九件照录（T↔task+intent；H↔history+intent-history+progress-doc；K↔memory+charter+project-rule；C 无直配、repo-map 最近）；其余五件（tool-def、snippet 归 C；tool-result 归 H；skill、handoff-shared 归 K）按上述语义轴由本裁定一次定齐。
- 该件是映射数据件，不是执法面：装配器仍照 context-kinds.toml 求值（py/context_assembler.py 不读它），预算／装载／信任等执法键一切如旧。

## 四、不动的面

- core/law/context-kinds.toml 一行不动；core/mathematical-model/context.toml 的 CTX-04 一行不动；本批不立新公式（零新式入册、公式身份数不变、不跑 intake）。
- agent-framework 仓只读不碰；预研件 SPEC 仍在其仓内作设计件，不在本仓法源目录冒名生效；其 V1–V8 执法条款未随本批迁移（去向随对表报告 §四增量盘点另批）。
- 三份在逃文档随本批迁入 git 册：docs/ANCHOR-GAP-ANALYSIS.md、docs/ANCHOR-DESIGN.md、docs/AGENTFW-COVERAGE.md（锚点两批的立法依据与迁移第 0 号证据件）；件内「待用户确认·非定稿」标注保留不动——定稿与否是另一回事，先保存在案。

来源：docs/AGENTFW-COVERAGE.md（§三同域冲突详表，迁移第 0 号证据件，随本批迁入）＋ agent-framework/ctxcond/SPEC-CTX-VERSION.md（预研件 cv1 定义与 V1–V8，只读件）＋ core/mathematical-model/context.toml（CTX-04）＋ core/law/context-kinds.toml（context-kinds@2，14 工程种类）＋ core/law/device-plates.toml（铭牌体系）＋ 2026-10-24 用户裁定（moc 照录，ZCode 编排代录）
