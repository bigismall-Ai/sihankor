# 裁定甲：三条册外命令登记＋位置串当登记过的位置名（待签）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、裁定对象与范围

- 本件是总授权拆分后的「裁定甲」，只覆盖两件已批改动；裁定乙（四个设备开口的行与句）另单。
- 第一件：三条册外命令登记入册——在 core/law/cli-registry.toml 末尾追加三条 [[cli]] 登记行（governance-verify-readiness、governance-migrate-v3、governance-recovery-verify），各 in_gates=false，不单独成门。
- 第二件：位置写法约定——法源件与注册表里登记的仓根相对位置串不改字，承认为「冻结基线布局下的位置名」，一切读者与扫描器经路径源对号解析（Route C，详见第四节）。
- 范围外：硬编码拦截要阻塞（用户后半句话）单列另裁；四个设备新开口单列裁定乙；备签阶段由备签会话备料、不代签，签发见第六节。
- 人话：这份裁定是给「注册表加三行」和「位置串怎么读」两件事立一个授权指针，让核签工具知道它们有据可依，而不是凭空改动。

## 二、依据

- 两份设计件（只读，未改法源、未签字）：experiments/rigs/redesign-2026-12-05/SIGNOFF-PREP-20261208/SIGNOFF-PREP-DESIGN.md（§2.2 裁定指针、§2.5 lawcov、§2.6 并主干、§3 三条命令）与同目录 SIGNOFF-PREP-DESIGN-ADDENDUM.md（§一 Route C 口径、§4.2 提纲、§4.3 签发命令）。
- 现算输出：同目录 route-c-final.txt 与 guide-check-now.txt、guide-check-after-3rows-rerender.txt；数字由 route_c_final.py 现算，本件照抄不手写。
- 法源面机器读的位置串共 713 处 / 231 个唯一串。
- 其中今天对得上现有键的 135 处（唯一串 43）；要生成文件级键才能对上的 521 处（唯一串 141）；两键并列、今天解析会失败关闭的 22 串（全是 models/**）。
- 四类例外共 35 处：通配式 19、绝对路径与家目录 5、仓外（.sih／.sia）7、非路径值 4（唯一串合计 25）。
- 需生成文件级键 163 个（141 个 needs_file_key ＋ 22 个 models/* 歧义串）；另有 6 个串无 path-map 行，待人工定键。
- 三条册外 CLI 的现况：guide --check 加行前仅三条红，恰是 py/governance_integration/verify_readiness.py、py/governance_ledger/migrate_v3.py、py/governance_recovery/verify.py（对照 guide-check-now.txt）。

## 三、三条命令逐条（[[cli]] 原文）

- 以下十八行是追加到注册表末尾的三条 [[cli]] 全文，逐字照设计件 §3.2，一个标点不改；usage 从各件头注释首行机械抄（docstring_first_line）。
- 加行前现跑核对：三件在盘、各带 __main__、头注释首行与上面的 usage 逐字一致。
- 加行后必须同批重渲 AGENTS.md（python3 py/guide.py --agents），否则 guide --check 报 AGENTS 陈旧或被手改。
```toml
[[cli]]
name = "governance-verify-readiness"
path = "py/governance_integration/verify_readiness.py"
usage = "Machine-readable V1 readiness verification and anti-false-green probes."
in_gates = false
note = "册外 CLI 登记批（2026-12-08）：治理集成就绪验证；只读验 V1 就绪与反假绿，不进门"

[[cli]]
name = "governance-migrate-v3"
path = "py/governance_ledger/migrate_v3.py"
usage = "Explicit, fail-closed migration for legacy governance ledgers."
in_gates = false
note = "册外 CLI 登记批（2026-12-08）：旧治理账本显式迁移；写者授权＋回滚安全事务，不进门"

[[cli]]
name = "governance-recovery-verify"
path = "py/governance_recovery/verify.py"
usage = "Read-only public verification helpers and the independent-process probe."
in_gates = false
note = "册外 CLI 登记批（2026-12-08）：恢复代公共只读验证与独立进程探针，不进门"
```

## 四、位置写法约定（Route C 六条）

- 法源件与注册表里登记的仓根相对位置串不改字，承认为「冻结基线布局下的位置名」——正是 core/paths.toml 各键 current 栏那套词。
- 一切读者与扫描器一律经路径源对号解析（pathreg.Registry.resolve_declared：等于某文件键的 current，或落在某目录键的 current 之下 → 该键解析后的路径；对不上任何键即失败关闭）。
- 逐文件有独立目标位的，生成文件级键：current＝基线名、target＝path-map 目标位；由工具从 path-map 机械生成，不手写。
- 通配式、绝对路径与家目录、仓外（.sih／.sia）、非路径值四类进例外表；例外表住 core/paths.toml（[[declared_exception]]），不在法源面。
- 常设绊线（机器读的位置串逐个对键）挂现有 guide --check，不新开政策件、不新开门表段——因此不产生 D1 签核事件。
- 搬家时只切键的 current／target，法源零改动；回滚＝键的 current／target 对翻。

## 五、用户原话照录

- 引号内不改一字、不转述；每句写明它答的是哪一句。
- 「签署」——2026-12-08，对 ZCode 状态报告上「法源面硬编码、三条册外命令登记、15 个设备新开口——都要您本人签。」的批注。
- 「你跑」——2026-12-08，答 ZCode 问「签字那一下由谁按（您本人跑，或回「你跑」）」；即签发命令由 ZCode 照原文代跑。
- 「可以，但是硬编码这里我看你的意思是黄，不阻塞，我的意思是要阻塞。」——2026-12-08，答 ZCode 报告末尾「要您拍板」两条；头一个「可以」批准「法源里写的路径一个字不改，当成登记册里登记过的名字来认」（即本裁定第二件的授权来源），后半句是硬编码拦截要阻塞，不在本裁定范围，另立裁定。

## 六、授权链与签核口径

- 本裁定覆盖注册表加行的 D0／auto 改动；D0／auto 在核签工具眼里无单独签字口，故由本裁定作授权链指针。
- 不扩 signoff.policy_face()；本批不改核签口径。
- D1（人签保留面）仅在未来新增政策件（如 core/law/*-policy.toml）时另开签核包。
- 签发：账号与批准人是用户 moc；执行人是 ZCode 监督编排，照用户原话「你跑」代跑签发命令（python3 py/ruling.py sign routec-convention.md --by moc，cwd＝本工作树）。
- 本件签发只去掉 H1 的「（待签）」后缀，正文一字不动（py/ruling.py 的既定流程）。

## 七、限度与欠账

- 本裁定立的是约定，不声称改造已完成：文件级键生成、57 处读者改 resolve_declared、7 件扫描器改「先解析再核」、常设绊线挂 guide --check，另批进行。
- models/* 22 串：文件键精确命中优先于目录键，目标位取 path-map 行（17 个）；4 个未入库的模型 blob（path-map 无行，外部模型库）进例外表，由 model-assets 的政策解析。
- 其余处置：带尾斜杠的 generated/ 先归一再对键；runtime/tests/test_page_ledger_cutover.py 是漏登的已跟踪测试件，补一行 path-map（目标 tests/runtime/ 下同名）。实施时以工具读数为准。
- 163 个文件级键的生成另批；本单只加法源指针，不动 core/paths.toml。
- 现有 core/paths.toml 是 27 键版；Route C 的 45 键基线需在键与读者批先合入。
- pathreg（toolkit/shared/pathreg 的 resolve_declared）主干尚未落盘，随键与读者批一并移植。

## 八、执行顺序与回滚

- 执行顺序：先落地键与读者（包三）、再并主干；本裁定（授权指针）亦可与工程批并行，不阻塞。
- 本单只做三件事：追加三条 [[cli]]、新增本裁定 md、同批重渲 AGENTS.md。
- 回滚＝删三条 [[cli]]（core/law/cli-registry.toml 末尾）＋删本件（core/law/rulings/routec-convention.md）＋重渲 AGENTS.md（python3 py/guide.py --agents）。
- 并主干走 git merge --ff-only；不推送。

来源：2026-12-08 裁定甲备签工单（ZCode 监督编排 R83.4／R86；依据 experiments/rigs/redesign-2026-12-05/SIGNOFF-PREP-20261208/ 设计与续件；签发人与日期见提交信息）
