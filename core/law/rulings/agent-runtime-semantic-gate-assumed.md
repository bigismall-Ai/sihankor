# 语义闸七条公式补登未证（agent-runtime-semantic-gate-assumed）

签发人：moc（用户 2026-12-13「后面都是你代签就好了」授权 ZCode 代签，ZCode 代跑）。

本件裁 `core/law/axioms/links/ASSUMED.toml` 新登 agent-runtime 七条 assumed（AGT-47…AGT-53）的依据、类别与升级条件。照 `core/law/rulings/orphan-axiom-retirement-addendum.md` 的惯例另开件，不回改任何已签正文。

## 一、为什么登未证

- 公式链接门的判据：入线书（`[scope].books` 点名的书）每条公式必须「有带链接件的证书（linked）」或「在本件登记为未证（assumed）」，第三态不许存在。
- AGT-47…53 是提交 3eb01c03（2026-12-12，R36-Y 语义闸七条并入 agent-runtime）带进 `core/mathematical-model/agent-runtime.toml`（第 466–518 行）的；并入时既没建链接件证书、也没登未证，`formula-link --all` 自那时起报第三态 7 条、退码 1（一态覆盖 178/185）。
- 七条的执法面都还没接门（执法登记册第 2584–2645 行，状态 pure_law、升级条件 test-appears），只有设备行为钉；公式级证明眼下不具独立语义。所以补登未证、不建证书——这是把账登实，不是放宽：门照旧要求每条公式二选一，登后一态覆盖 185/185、退码 0。

## 二、七条的类别

类别闭集承 ASSUMED.toml 头注（a 纯结构恒等／b 建模后可证／c 业务约束／d 需 mathlib）。

- AGT-47（c）闸段名与缺席口径——装载状态与缺席口径是语义闸运行面的制度选择。
- AGT-48（a）结构完备即过、缺件即拦——complete／holds／absent 三条是定义平铺。
- AGT-49（c）读数闭集、翻旗未接线即拒载——装载口径。
- AGT-50（a）动作闭集双出口——动作闭集包含是定义平铺。
- AGT-51（c）桥在盘才起、缺席如实——探盘缺席是运行时制度。
- AGT-52（c）chat 腿影子读数不改席——运行时制度。
- AGT-53（b）闸账键集即字段闭集——闸账行模型未建，建模后可证。

## 三、什么时候升级成证书

- a 条：定义层落地查询／字段谓词模型后，按定义式补链接件（`core/law/axioms/links/` 下的 AGT-xx.link.toml 与相应 Lean 件）。
- b 条：待闸账行模型建成。
- c 条：待其运行时判定器冻结并向 Lean 抽取（refinement）后重估。
- 升级时另签；任何一条升级前，该条的设备行为钉必须在位且绿。

## 四、如实记

- 七条里六条置信高、AGT-53 一条置信中（「建模后可证」靠判断）。起草出自施工单 R40-W6-assumed（opencode），逐条出处见 ASSUMED.toml 各条 reason（执法登记册行号、状态、行为钉负例名）。银标口径：与起草者一致，非与用户逐条核过。
- 同批只动这一件法源；不动链接件、不动证书、不动执法登记册。

来源：R40-W6-wrap 探查报告第二节；R40-W6-assumed 施工报告（2026-12-14）；`core/mathematical-model/agent-runtime.toml` 第 466–518 行；`core/law/enforcement-registry.toml` 第 2584–2645 行。
