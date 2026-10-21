# 公理升格批：分诊账、性质测试与证书立制（待签）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、公理分诊账

- 九条公理分四档：可升格（AX-APPEND、AX-GLOSS、AX-ORPHAN-DEMO）／半升格（AX-ALPHA、AX-CANON-SUBSET、AX-REP）／候定（AX-PAIRING、AX-LEX）／不升格（AX-HASH）；逐条依据见附件 A，账面落仓库根 BACKLOG.md「公理升格」节。
- 升格＝换锚：公理 provenance 的 ruling 指针从立法裁定锚换成证明证书锚；语句一字不动则版本不变（版本＝sha16(规范语句)，不吃 provenance），零指纹波。
- 半升格口径＝性质可证、选择永留：α-归一的 q0,q1 记法、解析器子集边界、Rep 闭包半句，都是立法选择，证明只证律、永不下场替选择背书。
- AX-ORPHAN-DEMO 另注：演示孤儿，退役候裁定——升格与否不预判退役，两件事分头裁。
- AX-HASH 不升格：抗碰撞是密码学假设不是定理，证明锚永远给不出。

## 二、性质测试入位（py/prop_tests.py）

- 新增独立脚本 py/prop_tests.py：import tide_poc 复用 canonical/tokenize/Parser，PoC 一字未改；脚本自退出 0/1，末行单行 JSON 汇总。
- AX-ALPHA 面：四本模型书全部 42 条公式逐条做约束变量换名（tokenizer 逐 token 替换＋绑定作用域跟踪＋避撞防捕获），断言 canonical(原文)＝canonical(换名文)；实测 10 条可测全过、32 条无约束变量可换记 skipped。
- 口径钉死：测的是实现不是理想——被测对象是 Python PoC 的 tokenizer/parser/α-归一渲染这一具体实现，理想 α-律的形式化候 Lean 化。
- 自由变量不换名：canonical 对自由变量保名，换名得不同规范形属词法身份，不属 α-律。
- AX-REP 面：脚本内建微型样本（样本居脚本，不进法源）——convert 族（hex 编码、suc、大端整数码）验左逆（撤销键，ONT-06 口径），project/normalize 族（取小写、NFC 归一、空白折叠）验幂等（ONT-07 口径），另有两对 convert 组合仍可逆，共 32 检全过。
- convert 拼 project 只记录不断言（实测两例一律不保）：闭包半句是立法（AX-REP，layer-split 裁定既明有反例），测试只测律、不测立法。

## 三、证书立制（_axioms/CERTIFICATE-SCHEMA.md）

- 不开新分区：证明文件**与公理同居 `_axioms/`**，同名换后缀（AX-APPEND.toml ↔ .lean ↔ -CHECK.md）——证书是公理的附件，附件离本体最近才不漂；`_` 分区准入规矩（新种类才准开，能并入不开）随本裁定钉死。
- 公理件 provenance 增可选 certificate 字段，四格：prover（验书记名，性质测试算证据档）、proof（证明文件，与公理同名换后缀）、check（一条命令，**CI 原样执行**）、hash（证明文件内容 sha256）。
- **执法边界（用户裁定）：Lean 只进 CI，不进运行时**——证明器只在 CI 跑 check 与核 hash；加载器、潮汐、审计、性质测试一律零调用证明器，只读指针与 hash。运行时任何位置出现对 lean/lake 的调用即红。
- 升格流程四步：裁定换锚 → 证书指针 → rebase 申报（语句动了才要，走既有 core/rebases/ 规矩与潮汐）→ CI 校验。
- 验货门（有证必绿）：check 退出码 0、证明文件在、hash 对得上、axiom_id 在册，四查任一红即整门红；证书不得静默摘除，摘除须裁定。
- 当前在册证书：零（指针挂接候本裁定签发）；首证 `AX-APPEND.lean` 已就位并本机 Lean 4.35.0 校验通过（四定理全过，记录见 `_axioms/AX-APPEND-CHECK.md`）。

## 四、AX-APPEND 试金石计划

- 试金石＝AX-APPEND 的 Lean 证明文件，另一代理并行制作中；本批不落证明文件、不挂任何证书。
- 试金石落地后按 schema 四步挂首证（prover=lean4）；首证绿则证书立制转执法，再铺开其余可升格公理；半升格三条随后挂性质测试证书（证据档，档位在裁定里声明）。

## 五、账目与零指纹

- 本批不改任何法源正文：九件公理 toml、四本模型书 toml、py/tide_poc.py、generated/ 一字未动；零指纹变化、零 rebase 申报。
- 产出全为新增：py/prop_tests.py、core/mathematical-model/_axioms/CERTIFICATE-SCHEMA.md、本件；外加仓库根 BACKLOG.md 追加「公理升格」一节。
- 验法：tide_poc.py 全绿（法源未动应原样绿）＋ prop_tests.py 42 检全过（10 α＋32 律，另 32 条跳过、2 条记录）。

## 附件 A · 九条公理分诊表

AX-APPEND  可升格  追加不可逆（¬∃ d . d(append(L, e)) = L）是结构归纳可证题；试金石首选
AX-GLOSS  可升格  hash(pair(Phi, G)) = hash(Phi) 在理想哈希模型内可证
AX-ORPHAN-DEMO  可升格  见证／孤儿二分可证；另注：演示孤儿，退役候裁定
AX-ALPHA  半升格  α-不变性性质可证（实现面已由 prop_tests 测）；约束变量记法选择永留
AX-CANON-SUBSET  半升格  可解析性对子集封闭性质可证；解析器子集边界是选择永留
AX-REP  半升格  可逆／幂等两律可测可证；闭包半句永留立法
AX-PAIRING  候定  息消配对是运行时账本性质，需运行时不变量（候组件层运行时）
AX-LEX  候定  封闭词表执法需运行时切词对照 nomenclator（候接线）
AX-HASH  不升格  抗碰撞是密码学假设，不是定理

来源：2026-10-21 会话共同推导（公理升格批；AX-APPEND Lean 试金石由另一代理并行承担）。
