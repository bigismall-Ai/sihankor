# D1 方向受理程序（law/direction-intake）施工报告

## 一、前因后果（给不看前情的人）

- **为什么开始**：用户 2026-12-04 在签发「签核分工」裁定时追加一条：**「方向类不是人的一句话，要过执法闸」「人类的一句话不能成为公理，而是方向，要通过固定化的程序拆解成执法闸能过的签约，是否和之前裁决冲突，是否和目标偏移」**（RUL signoff-scope-v2 §四之二）。此前方向类（立裁定、改政策、改门与验收口径、引依赖、动公理、退档）是人一句话即生效；问题有两层：①一句话没有逐字留档，下游转述会变宽或变窄；②一句话没有可执行条款，冲突与目标偏移只能靠人脑记。
- **干了什么**：建 `py/direction.py`（intake→decompose→check 五闸→freeze→sign），立判据件 `core/law/direction-law.toml`，立目标册 `core/law/goals.toml`，在 `py/gates.py` 加第 32 道「方向受理」门；用刚签的三件裁定（sign-mandate／signoff-scope-v2／p2-type-names）做首批真实输入自举。
- **结果**：五闸全部真能杀（六条负例逐条红）；三件先程序裁定全部在 G4「目标偏移」上红（4/5 闸绿：原文留存、可判定、冲突对表、闸可杀都过——说明工具没有放水，红的是「拆解时把原文没说的细节写进条款」）；新裁定门在历史欠账上不红（受管 0 件，基线豁免三件先程序裁定），且门内自证能杀「未签方向被新裁定引用」。
- **下一步**：三件自举方向保持 `decomposed` 草稿（未冻结、未签）；要真签须由用户 `moc` 决定是「按原文重拆」还是「把加料部分另立新方向」。方向签本批只演练于临时目录，未对真实记录签字。

## 二、落位与数据形态

| 件 | 落位 | 说明 |
|---|---|---|
| 工具 | `py/direction.py` | 子命令 intake／decompose／check／freeze／sign／list／show／gate／probe |
| 判据 | `core/law/direction-law.toml` | 五闸定义、验收形式闭集、负例退出码、冲突引用正则、目标偏移规则、签名人、新裁定门基线 |
| 目标册 | `core/law/goals.toml` | 一条 `G-MATH-MODEL-PARADIGM`，`status="proposed"`，等用户确认 |
| 记录 | `core/law/directions/<id>.ndjson` | **每方向一件、只追加**；逐行 `prev/hash` 哈希链 |
| 条款源件 | `core/law/directions/sources/<id>.clauses.toml` | 拆解输入材料（不是记录本体，可留档复核） |

记录事件闭集四型：`intake`／`decompose`／`freeze`／`sign`。**原文逐字存**：`intake` 行同时存 `text`（人读面）、`text_b64`（UTF-8 字节面）、`text_sha256`（字节哈希）；G1 三重对表，任一改写即红。条款集哈希＝`sha256(canonical_json(clauses))`，冻结点写入 `frozen_hash`；签名事件绑定该 `frozen_hash`。

## 三、五闸判据（全部住 direction-law.toml，代码只求值）

- **G1 原文留存**：`text_b64` 解出的字节 == `text.encode()`，且两者 sha256 == 记录里的 `text_sha256`；哈希链 `prev/hash` 逐行验。改原文一字即红。
- **G2 条款可判定**：每条 `acceptance` 非空，且是三种可跑形式之一——`gate:<门名>`（须在 py/gates.py GATES 真身）、`cli:<工具名>`（须在 CLI 注册表）、`run:<相对路径>::<参数>`（路径须在册工具，真跑 `--help`，退出 0 或 2 才算能起）。
- **G3 冲突对表**：从条款文字里机械抽在册 `fact_id`／`axiom_id`／`RUL <slug>`／`core/law/*.toml` 政策件路径；**点名了却未在 conflicts 里声明 `supersedes` 或 `consistent` 并给出非空对照说明 → 红**。声明对象不在册也红（不造参照物）。
- **G4 目标偏移**：`trace` 必须是原文逐字子串；`serves` 必须指向目标册在册目标；`statement` 里新出现而 trace 没有的数字／引号短语／代码标识符（≥4 字符）／具名法源引用 → 红；另以 statement 的 CJK 二字组在 trace 中的覆盖率 ≥0.6 作粗筛（不是语义蕴含，只防明显加料）；`rollback` 为空也红。
- **G5 闸可杀**：每条 `negative` 必须真跑，**退出码恰为 1** 才算「违反它时闸会红」；退出 0＝没杀红，其他＝跑不起来，两者都红。负例只许 `run:` 形、只许仓内注册工具，禁 shell。

冻结要求五闸全绿；签名要求已冻结且五闸全绿，且 `--by` 必须恰为 `moc`（判据件装载即验；机器只能代录，不能代签）。冻结后改条款或改原文，`check` 即红（记录链或哈希对不上）。

## 四、自举：三件先程序裁定逐条结果

三件都是**先于程序签发**的（基底提交 `cfa7c9c`，与本批同基），因此不对它们做任何原文修改，只把用户原话逐字录入、按我们的理解拆条款。红是工具在指出「我们的拆解超出了原文」，不是裁定原文有错。

| 方向 | 原文来源 | G1 | G2 | G3 | G4 | G5 | 条款逐条 |
|---|---|---|---|---|---|---|---|
| `boot-sign-mandate` | RUL sign-mandate 末段用户原话三条 | 绿 | 绿 | 绿 | **红** | 绿 | BM1 绿／BM2 **红**／BM3 绿 |
| `boot-signoff-scope-v2` | RUL signoff-scope-v2 §四之二用户原话 | 绿 | 绿 | 绿 | **红** | 绿 | BS1 绿／BS2 绿／BS3 绿／BS4 **红** |
| `boot-p2-type-names` | RUL p2-type-names 末行「来源」（无用户原话） | 绿 | 绿 | 绿 | **红** | 绿 | BP1 **红**／BP2 绿／BP3 **红** |

具体红因（机器原文）：

- `BM2`：原文只说「你前面提过的那 7 道闸」，条款却自行枚举「见证、推导边、Lean 语义档、身份波、语义差异摘要、expected=false、潮汐闭合」——`Lean`／`expected`／`false` 不在 trace，原文覆盖率 0.27＜0.6。**这是加料，不是原文。**
- `BS4`：原文只说「还有其他的一些约束，你需要补充」，条款却把补充约束点名成六条——覆盖率 0.06＜0.6。**用户授权了「补充」，但没在那一句里说补充什么；六条补充须另立方向/条款。**
- `BP1`：原文只有「2026-12-02 P2 类型层施工批（待用户裁定）」的来源行，条款写「立类型层（sorts 种类词表与 Lean 语义档）」——`sorts`／`Lean` 不在 trace，覆盖率 0.18。
- `BP3`：条款写「本件日期为 2026-12-02」，trace 只有「2026-12-02」——「本件日期为」不在原文，覆盖率 0.00。

**最重要的自举发现**：`p2-type-names` 根本没有用户原话（裁定末行是施工批来源，且标注「待用户裁定」）。本件如实把这行来源作为唯一可留存文本录入，并在 `show` 里标明「该件无用户原话」。按新规矩，「无原话可留存」的方向本就不该走方向签；它现在只能是草稿。

## 五、负例：六条逐条真跑真红

命令形：`env PYTHONPATH=py python3 py/direction.py probe <名>`。约定：退出码 **1＝预期红已观测（可杀）**，0＝没杀红（夹具失败），2＝夹具坏。

| # | 负例 | 机器红点 | 退出码 |
|---|---|---|---|
| N1 | 冻结后改原文一字 | `[红] G1 原文留存`——原文文本/字节哈希对不上 | 1 |
| N2 | 条款没有 acceptance | `[红] G2 条款可判定`——acceptance 为空 | 1 |
| N3 | trace 不是原文子串（加料） | `[红] G4 目标偏移`——trace 不是原文逐字子串 | 1 |
| N4 | 点名 AX-ALPHA 却无声明 | `[红] G3 冲突对表`——未声明 supersedes／consistent | 1 |
| N5a | negative 退出 0（没杀红） | `[红] G5 闸可杀`——负例未杀红 | 1 |
| N5b | negative 退出 2（跑不起来） | `[红] G5 闸可杀`——负例跑不起来 | 1 |
| N6 | 未签方向被新裁定引用 | `[门红] 方向未签（现态 decomposed）——未签方向不得当判据` | 1 |

另有正例 `probe positive-clean`：一条干净方向五闸全绿、`--by d` 被拒、冻结后 `--by moc` 签讫并绑定冻结哈希（退出码 1＝夹具通过）。**该正例只跑在临时目录**，没有给任何真实方向伪造用户签名。

## 六、新裁定门：只对新裁定生效

`python3 py/direction.py gate` 的判据（住 `direction-law.toml [gate]`）：

- 受管对象＝**已签发**（首行不带「（待签）」）、签发日 ≥ `2026-12-04`、且不在 `exempt_rulings` 的裁定。
- 必须恰有一行指针 `方向受理：<id>@<frozen_hash>`（或 `direction: <id>@<hash>`），指向一条 `signed` 方向，且哈希与冻结哈希一致、签署人是 `moc`。缺指针、指空、未签、哈希不符、非人签，逐条红。
- **基线豁免**：`sign-mandate`／`signoff-scope-v2`／`p2-type-names` 三件在基底提交 `cfa7c9c` 签发，早于本程序立制；历史不追溯，否则程序一出生就倒灌三笔历史债。豁免清单一字一理由住判据件，新增豁免须改法源并说明。
- 门内自证（每次 `gate` 都跑）：临时目录造一条未签方向＋一条 2026-12-05 的假裁定引用 → 必红；冻结并签后同引用 → 必绿；哈希改错 → 必红。**闸可杀不是自证。**

真实仓当前输出：`受管 0 件，违例 0，门自证红 0`——历史三件在豁免清单里，没有欠账红。

## 七、验收读数（真实输出摘录）

- `py/direction.py gate`：`新裁定门：基线 2026-12-04（历史不追溯）；受管 0 件，违例 0，门自证红 0`；JSON `status=ok`。
- `runtime/tests/test_direction.py`：9 例全绿（五闸红/绿、只许 moc、新裁定门未签红/签后绿、历史不追溯）。
- `py/lawcov.py check`：基线 `9b8b65c4..HEAD`，法源提交 33 笔，`red_commits=[]`、`uncovered=0`——**绿**。本批新增的 `direction-law.toml`／`goals.toml`／`directions/` 不在 lawcov 法源面清单内（不是 `*-policy.toml`、不是公式/符号/裁定），未触法源覆盖债；改动的 `cli-registry.toml`／`model-coverage.toml` 也不在法源面。
- `py/gates.py`：32 道门。**「方向受理」门每次全量／会话面跑均 PASS**。本批收工时的两层读数：
  - **会话面**（`py/gates.py --face session`，跳过只在合并时点有意义的核签／提交门／自报／执法登记）：**27/28 绿，唯一红＝证书**（mathlib 未装配）。
  - **全量面**（`py/gates.py`）：在 `918405ac` 干净树上跑到 **31/32 绿，唯一红＝证书**；本批最后两笔（style／report）只动注释与报告，不触门判据。此后并行会话持续写共享门禁账，`执法登记` 的「最新行 commit」随对方写入切换，故不把某一瞬的 30/32 冒充成本批读数（见下条）。
  - **证书门红因**：`CONV-01`／`CONV-07` 是 **mathlib 未装配**（`lean/analysis/.lake/packages/mathlib` 不在盘），报 `env_missing`（未验，非证明失败）；本批未碰 `lean/` 与证明文件，属既有环境红。
  - 偶发 30/32（执法登记红）：该门读**全仓共享的 SQLite 门禁账**；本次施工期间另一工作树 `sihankor-wt-c1-certlink` 正在并行跑 `gates.py`，把它的 HEAD 行（观测到的 `7ac77b9b`／`84bd90bd`）写进同一本账。本树单跑 `py/enforcement_registry.py verify` 时而绿、时而红（取决于对方最后一次写入的 commit），说明红因是并行会话共享账的时序，不是本批改动。如实记在此，不冒充全绿。

## 八、硬边界与残余面（如实记）

1. **G3 是「点名即须声明」的机械闸，不是语义冲突证明**：它保证「提到既有法源就必须表态并留对照」，不保证「声明 consistent 就真的不冲突」。后者仍需人裁。
2. **G4 的「不超出」是机械代理**：逐字子串＋具名单元（数字/引号/代码词/法源引用）包含＋CJK 二字组覆盖率 0.6；纯自然语言的隐性扩权（同义改写、把「可以」写成「应当」）仍可能漏过。残余面不隐藏。
3. **原文防篡改是哈希链级，不是外部锚级**：能抓「改一行不重算链」，抓不住「有全写权限者重算整条链」。真正的不可抵赖靠 `moc` 签名与仓外副本；本批不假装超越这一点。
4. **方向签未对真实记录执行**：三件自举全部停在 `decomposed`；正例签名只在临时目录。没有伪造任何用户签名。
5. **本批未改任何既有裁定正文**：`core/law/rulings/*.md` 零改动；三件方向只录入新目录。

## 八之二、收口闸（taskbook close，未合并）

`python3 py/taskbook.py close --worktree ... --branch law/direction-intake --base master`：**6/7 项绿，唯一红＝gates 两趟对照**。

- ✓ 提交且 diff 含考题件（15 笔；考题 `test_direction.py`／`test_memory_law.py`）
- ✓ 考题实跑绿（两件）
- ✗ gates 两趟对照：第二趟仅 [证书] 红；基线行是旧台账（`d57bb96b`，聊天口／执法登记），「证书」不在差分带适用范围——即上条 mathlib 环境红，不是本批引入
- ✓ 补笔检查（`guide --agents` 重渲 diff 空＋handbook --check 绿）
- ✓ commit 前缀与批号
- ✓ 预测面对账（本单无预测面）

## 九、提交清单（细粒度，未 merge、未 `--no-verify`）

本分支 15 笔：

1. `law(d1-direction): 立方向受理法与目标册——人一句话不是公理`
2. `feat(d1-direction): 方向受理程序——只追加记录＋五闸＋冻结＋moc 人签＋新裁定门`
3. `feat(d1-direction): 第 32 道「方向受理」门＋CLI 注册＋模型覆盖 ruling 锚`
4. `test(d1-direction): 方向受理九道考题（五闸可杀＋只许人签＋新裁定门）`
5. `law(d1-direction): 三件先程序裁定方向自举录入与拆解（如实暴露加料红条）`
6. `docs(d1-direction): AGENTS 随新工具／新门重渲`
7. `docs(d1-direction): AGENTS 补笔（新件入 git 后重渲）`
8. `test(d1-direction): 黄牌/升级清单计数随新登记单位对齐＋门禁台账落行`
9. `feat(d1-direction): G3 冲突对表扩政策件路径点名（未声明即红）`
10. `docs(d1-direction): 施工报告（自举红条如实列、负例与门读数）`
11. `style(d1-direction): 清理 os 导入与空拼接（行为不变）`
12. `docs(d1-direction): 报告补并行共享账时序读数`
13. `docs(d1-direction): 报告补会话面/全量面两层读数`
14. `docs(d1-direction): 报告提交清单对齐 13 笔`
15. `docs: d1-direction AGENTS 重渲（施工报告入图）`

分支：`law/direction-intake`；基底：master `cfa7c9c`；未 merge、未 push。
