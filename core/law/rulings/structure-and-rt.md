# 法源库重构与回溯闭合入册（待签）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、两根并立：数学模型与法源治理

- `core/mathematical-model/`＝**系统根基**：只住模型书（*.toml 平级，推导体）与其附件分区 `_material/`。它是数学模型驱动框架的本体，保留原名。
- `core/law/`＝**法源治理**（与 mathematical-model 平级）：住立法与核签的一切——`axioms/`（公理，立法根，一件一文件；证明证书与公理同居同名换后缀）、`rulings/`（裁定冷档，自 docs/rulings/ 迁入）、`rebases/`（指纹变更申报，自 core/rebases/ 迁入）；将来的签核政策件、检查面亦居此。
- 分界的尺子：**人签的立法与治理归 law，机器推的模型与其材料归 mathematical-model**。公理是选择不是推导，故归 law；材料是模型的对账对象，故留 mathematical-model。
- `_` 前缀语义（限 mathematical-model 内）：特殊分区、非普通成员；准入规矩——只有新的种类（消费方不同）才准开新分区，能并入既有分区的不开。law/ 内成员皆治理件，不用前缀。
- 指针口径：公理 provenance.source 指 `core/law/rulings/…`；公理版本＝sha16(规范语句)，不吃路径、不吃 provenance——两次搬家（先入 `_` 分区、再迁 law/）均零指纹变化，实测坐实。
- docs/ 撤空移除；用户口述不入库，归一化后的结构性材料是 mathematical-model 的附件。

## 二、回溯闭合入册

- roundtrip-closure.toml 入册（RT-01～06）；公开锚点＝回译检验（round-trip translation）＋血缘锚定；定位＝AUD-05 与 TID-05 在翻译边界（材料—公式—人话）上的实例化。
- AX-LEX 入册立法：封闭词表纪律（凡入册文本，词条只能出自词册）。这是立法选择，不是推导结论；无机械验法，验法面只验「公理被引用、文本未漂」。
- 命名避撞：闭包谓词用 aligned（不占用潮汐的 closed）；炼成谓词用 minted（不占用 THM-03 的 derived 二元函数）。

## 三、账目

- 法源 42 条＝原 36＋新增 6（RT-01～06）；删除 0；旧指纹变化 0。
- 指纹不变的依据（实测口径）：公理 version＝sha16(规范语句)，不吃文件路径、不吃 provenance；公理拆分搬家、指针改写均不触语句。
- 跨模型证据口径改为动态：「改公理须波及每一本声明依赖它的模型书」（不再硬编码三本名单）。

## 四、执法范围与候办

- RT 执法候材料册誊写：存量 36 条无材料锚，推荐补誊（拿裁定档与会话记录当原料），不设永久豁免清单——豁免清单是第二个说了算的地方的苗头。
- 渲染器加回指列（RT-02/03/04 的输入）、合拢检查器进加载器与签核包，均候办，见仓库根 BACKLOG.md。

## 附件 A · 本批新增原文

RT-01  src(F) ⊆ M ∧ prov(F) = hash(canon(material))
RT-02  ∀ m . minted(m) → ∃ v . m ∈ trace(v)
RT-03  ∀ v . terms(v) ⊆ terms(src(F(v))) ∪ syms(F(v))
RT-04  ∀ v . resolvable(trace(v))
RT-05  stale(F) ⟺ prov(F) ≠ cur(material)
RT-06  aligned(F) ⟺ covered(src(F)) ∧ ¬smuggle(view(F)) ∧ ¬stale(F)
AX-LEX ∀ x . registered(x) → terms(x) ⊆ W

来源：2026-10-21 会话共同推导（用户裁定：口述须归一化为结构性文本方可落盘；材料属 mathematical-model 附件；人视图派生须能回溯材料）。
