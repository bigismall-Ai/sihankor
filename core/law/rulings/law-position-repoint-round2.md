# 法源位置值改指·二轮补记（巡检面／bench／考题起始目录）（law-position-repoint-round2）

签发人：moc（用户 2026-12-15「同意，全部按照你的建议，继续推进。」授权 ZCode 代签，ZCode 代跑）。

## 一、为什么改

- 搬家后「不在树」的位置值仍有一批指向旧布局或写死了子件所在的测试根：巡检面两条源值指 `generated/evolution/…`（搬后现位是 `state/evolution/…`）；bench 面两条题面件的 `repo_url` 与机制普查归到法源线的三处位置值仍指老位；taskbook 政策件的「考题实跑」把起始目录写死在 taskbook 设备的测试根，新布局下考题件在子目录且 discover 不递归，跑出 `Ran 0 tests`。
- 谁派：ZCode 按用户「硬编码要拦」与「收口按完整运行时可跑 bench」两句（工单 `B-30-law-paths.txt` 第 1、13 行；`B-31-law-bench.txt` 第 1、8 行；`L-01-law-exam-dir.txt` 第 1、10 行）分单派工；法源改动一律在分支上做，「并主干时随法源签核包由用户签字」（B-30 第 1 行原文）。

## 二、改了什么

- 逐笔提交（括号内＝lawcov 点名缺项数，均为 `policy_changed`）：
  - `b5526c63`（1 项）巡检面两件老位置改现位：`core/law/evolution-policy.toml`（`watch.sources_excluded` 两条与同流新位一致）；同笔另改 `core/law/evolution-charter.toml` 的 `stub_dir`（该件不入 lawcov 政策面点数，按同一口径一并记）。
  - `f8c0c66c`（1 项）M-06a 并入法源线：同键 `evolution-policy.toml`（合并面）。
  - `125f7d2c`（1 项）T-16b0 并入集成尖：同键（合并面）。
  - `7cf1bc95`（1 项）甲类三处位置值随搬家表改到现位：`core/law/taskbook-policy.toml`（验收槽位正则与两处 `exam_glob`）；同笔另改 `core/law/mutations/crosscheck.mutations` 的 target（变异面不入政策点数）。
  - `d09accdc`（1 项）M-07a 并入法源线：同键 `taskbook-policy.toml`（合并面）。
  - `e7cb79f4`（1 项）考题实跑起始目录改随考题件所在目录：`core/law/taskbook-policy.toml` 两处 `-s` 改 `{exam_dir}`。
  - `cb1d19e8`（1 项）并入 tests14：同键（合并面）。
- 合计 **7 笔／7 个缺项行**。

## 三、影响面与不在本件范围

- 影响面：位置值改到搬家表现位、命令起始目录改运行期占位符；判据语义、断言强度、考试题面与金标一字未改；装载自检红 0；巡检面 4 件 46 例红数与改前同（26 红为既有），bench 真跑由 error 转 ok。
- 不在本件：不修测试侧红（按「红先放行，不陷入为退役件修复」）、不动乙／丙／丁类不在树值（只列清）、不改政策语义、不并主干、不推送。

## 四、如实记

- 依据层：① 仓内**无**直接管这三批的已签裁定；② `hardcoding-guard-scope`（已签）只定口径且明写不因本件改法源件；`routec-convention`（已签）当时主张位置串不改字，与本批相反。③ 仓外施工材料：工单 `B-30-law-paths.txt` 第 1 行（「这是法源改动……并主干时随法源签核包由用户签字——本单不签、不并、不推」）、第 13 行（用户原话）；`B-31-law-bench.txt` 第 1 行（「法源件只在分支上动、只动位置值；合并时由用户签字」）、第 8 行；`L-01-law-exam-dir.txt` 第 1 行（「合并主干时由用户签字。ZCode 裁 R296／R294」）、第 10 行；报告 `REPORT-zc-b103-law-paths.md` 第 33、37 行；`REPORT-zc-b126-law-bench.md` 第 5、39–44 行；`REPORT-zc-b146-law-exam-dir.md` 第 1、19 行；合并报告 `REPORT-zc-b131-gate-rerun.md` 第 19 行、`REPORT-zc-b150-integ9.md` 第 4 行。时间（2026-12-09～10）与内容（逐件、逐处）对得上。
- 置信度：**中**（依据到工单与报告一层，用户原话是转引；L-01 有 ZCode 裁 R296／R294 可追）。
- 起草出自 R40-W7-basis 只读探查单；银标口径：与起草者一致，非与用户逐条核过。签发（ZCode 按用户 2026-12-15 裁定复核后代签入仓）：所引提交皆在树且为终尖祖先；所引监督账行号逐条对得上；政策类提交仍在法源覆盖门红名单（须 D1 人签包，本件不代替包）。
- 签发时确认口径：以用户 2026-12-11「把所有的硬编码都要去除掉」与 2026-12-15 裁定「改」为准；与 `routec-convention` 的关系按本件第一节所写，与 `law-position-liveuse-close` 同一口径。

来源：core/law/evolution-policy.toml；core/law/taskbook-policy.toml；core/paths.toml；core/law/hardcoding-guard-scope.md 第三节；ZCode 读数 R218、R225、R662
