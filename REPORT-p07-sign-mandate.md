# P0.7 代签授权（law/p07-sign-mandate）施工报告

## 一、前因后果（给不看前情的人）

- **为什么开始**：用户 2026-12-02 裁定「这个要做成一个自动化工具，我可以授权 LLM 或者自动化程序签署」。此前只有「人签」和「机器凭证据签」两条路；人不在场时，LLM 只能代录（人已决定、机器誊录），不能代签（人授范围、机器自行判断）。本轨把「人签一次范围授权、机器在范围内长期代签」做成机制。
- **中途两条修正**（同一日，编排令）：其一「代签的东西经过你前面提过的那 7 道闸就可以变绿了，否则代签会变成无限债」——内容类代签七件全过即绿，不挂欠账；欠账只对方向类成立。其二「人签的黄，如果被闸打回来，照样要红，而且这个红必须是阻塞，比代签更严重」——证据面从「有证据/无证据」扩成绿/黄/红三态，红阻塞、退出码 1，且报告先报红。
- **干了什么**：立裁定 `sign-mandate`（待签）；改 `signoff-policy.toml`（`[mandate]` 段、`delegated_signed` 等事件）；立 `core/law/sign-mandates.ndjson` 只追加账；改 `py/signoff.py`（mandate list/grant/revoke、`sign --delegate` 代签路由、授权状包人签、四类禁区、范围/次数/到期校验）；改 `py/certificates.py`（三态、红阻塞、机械归因）；`py/guide.py` 接常驻代签提醒；加 11 例代签夹具＋三态自证。
- **结果**：`signoff check` 131/131 绿（原 118 全保；生产事故补丁后 +2）；`ruling check` 85 件全绿；`guide --check` 绿；`handbook --check` 绿；`certificates` 三态读数＝绿 6／黄 2（AX-GLOSS、AX-LEX）／红 0；`gates` 26/28 绿，两红均为既有基线（聊天口缺 tower_onnx 模型件；执法登记因工作树未提交、台账 commit 对不上 HEAD）。
- **下一步**：人签本裁定与政策 packet（`ph:6f7373b96b1b90d2`）→ 合入 `integ/p0-p6`；随后才可真正发第一张授权状（grant 本身也要人签）。

## 二、授权状 schema 全文

`core/law/sign-mandates.ndjson` 每行一个 JSON 对象，字段闭集（多一键少一键即拒载）：

| 字段 | 类型 | 语义 |
|---|---|---|
| `mandate_id` | `m:<16hex>` | 授权状 id，机器由主体摘要派生 |
| `event` | `granted`／`revoked`／`expired` | 授权状事件闭集（expired 由日期现算，不强制落行） |
| `principal` | 字符串 | 授权人（责任承担者），必须与 delegate 不同名 |
| `delegate` | 字符串 | 代签者（LLM 席位名／自动化程序名） |
| `scope` | 字符串列表 | 允许档位，`E1`／`E2`／`D1` 的非空子集 |
| `signals` | 字符串列表 | 允许信号种类，`[signals]` 闭集的非空子集 |
| `axioms` | 字符串列表 | 仅 D1 用：逐条点名的 axiom_id；出现「全部／所有／*」即拒 |
| `from` / `to` | `YYYY-MM-DD` | 有效期；from ≤ to；到期即失效 |
| `max_uses` | 整数 ≥1 | 可用次数 |
| `used` | 整数 0..max_uses | 已用次数；签时按 signoffs 台账现算复核 |
| `reason` | 非空字符串 | 为什么授权 |
| `packet_hash` | `mp:<16hex>` | 授权状包哈希（人签事件与代签事件回溯用） |
| `prev` | `mh:<16hex>` 或创世 16 个 0 | 只追加 hash 链前一行 |
| `hash` | `mh:<16hex>` | 本行哈希＝`mh:` + sha16(除 hash 外全行规范 JSON) |

授权状包（`generated/model/sign-mandate-packets/<id>-mandate.json`）字段闭集：
`kind`（mandate／mandate_revoke）／`mandate_id`／`principal`／`delegate`／`scope`／`signals`／`axioms`／`from`／`to`／`max_uses`／`reason`／`policy`／`packet_hash`。
包必须由 principal 以 `human_signed` 事件签进 `signoffs.ndjson`（`packet_hash` 形如 `mp:`），没有这张人签事件，`granted` 行不落账。

> 注：原任务行形状未列 `packet_hash`；为使代签事件能机械回溯到授权状，本轨把它加入闭集（多一个字段，装载即验，不放宽任何判据）。

## 三、代签准入与四类禁区（代码实际行为）

- `sign <packet_hash> --delegate <m:…> --actor <代签者> --reason <理由>`：给了 `--delegate` 即走代签路由，不降级成普通签。
- 校验顺序：授权状在账 → 状态 active（未撤、未到期、已到起始日）→ actor 等于 delegate → 未用满 → 四类禁区 → 包四查 → 档位在 scope → 信号在 signals → 动公理逐条点名 → 内容类七件全过。
- 内容类（E1／E2）：必须走证据包，七件任一缺／不 ok 即拒并点名第几件；全过才落 `delegated_signed`，状态 `evidenced`（绿），不进欠账。
- D1：只在授权状逐条点名 axiom_id 时开放；准入＝逐条点名＋包面四查（方向类无七件可算）。未点名即拒。
- 四类禁区：①授权状本身（`mp:` 包）②撤销授权（mandate_revoke）③翻案／撤单（retract 类）④动公理未逐条点名。禁区判定先于范围判定，授权状写得多宽都不放宽。
- 不许套娃：`grant` 时若 `--by` 是在册授权状的 delegate，即拒。
- 撤销：只有 principal 能撤；delegate 无权撤销、延期或改范围；撤销立即生效。
- 常驻提醒：`signoff check` 与 `guide` 各打一行「代签授权 N 张有效（…至…已用…）」；黄、不阻塞、每次跑门必现。

## 四、负例清单（全部真跑，夹具内嵌 `py/signoff.py`）

| # | 负例 | 期望 | 实测 |
|---|---|---|---|
| 1 | 范围外（E1 包 vs 只授 E2） | 拒签并点名越界 | PASS |
| 2 | 已撤销 | 拒签（状态 revoked） | PASS |
| 3 | 已过期 | 拒签（状态 expired） | PASS |
| 4 | 代签者再授权（套娃） | 拒发（不许套娃） | PASS |
| 5 | 动公理未逐条点名 | 拒签并点名未点名 axiom_id | PASS |
| 6 | 证据缺①（见证双向） | 拒签并点名①，零落账 | PASS |
| 7 | 内容类包缺证据走人签 | 人签同样拒（不许绕过七件） | PASS |
| 8 | 授权状本身代签 | 拒签（四类禁区） | PASS |
| 正 | 范围内＋七件齐 | 代签成功、状态绿、事件回溯授权状 | PASS |

另加三态自证 4 例（无证据→黄/退出 0；被见证判假→红/退出 1；补齐证据→转绿；红＋代签越界→先报红），并验「归因不出来记无法归因」。

## 五、验收输出（真实粘贴）

```
$ env PYTHONPATH=py python3 py/signoff.py check
  ...
  131/131 项通过
⚠ 代签授权 0 张有效——机器无代签权（人签一次授权才开）
{"tool":"signoff","status":"ok","detail":{"fixtures":{"pass":131,"total":131},
 "ledger":{"events":239,"delegated_signed":0,"mandates":0,"human_signed":110,
 "packet_tiers":["D1"],"evidence_tiers":["E1","E2"],"neighbor_audited":75,
 "policy_version":"sp:cb78d8d5d6200eb1","packets":146,...}}}

$ env PYTHONPATH=py python3 py/ruling.py check
  裁定 85 件，格式与引用全绿
{"tool":"ruling","status":"ok","detail":{"rulings":85}}

$ env PYTHONPATH=py python3 py/guide.py --check
  guide --check 绿：注册表对盘对表、usage 机械抄、AGENTS 新鲜度三查过；负例四型自证可杀。
{"tool":"guide","status":"ok","detail":"三查＋负例四型"}

$ env PYTHONPATH=py python3 py/certificates.py --selftest
  负例自证绿：sorry／admit 坏料必红、合法符号名与注释必绿、解析器与红因可区分；证据三态（绿／黄／红）与提醒可杀
{"tool":"certificates","status":"ok","detail":{"selftest":"green"}}

$ env PYTHONPATH=py python3 py/certificates.py
  证书 6 张，6 绿；红因：证明失败 0／环境缺件 0／未跑 0／axioms 未解析 0；sorry 命中 0
{"tool":"certificates","status":"ok","detail":{...,"falsified":{},"unattributed":[],
 "evidence_debt":2,"evidence_falsified":0}}
⚠ 欠账未验 2 条（黄）：AX-GLOSS 无证据…；AX-LEX 无证据…——人签条目证据不足，鲁棒性未验证

$ env PYTHONPATH=py python3 py/gates.py   # 编排令：只跑一次
  [PASS] 自检 … [PASS] 核签 … [PASS] 自报 …
  [FAIL] 聊天口  ← [model-assets] 拒载点名：tower_onnx：缺件（缺件：不在盘）
  [FAIL] 执法登记  ← 门禁台账过旧：最新行 commit 4ac5811efa7e ≠ HEAD e7a8e535b438——在 HEAD 干净树上重跑
  28 道门：26/28 绿
{"tool":"gates","status":"reject","detail":{"failed":["聊天口","执法登记"]}}
```

**红门对照基线**：

| 红门 | 是否本轨引入 | 说明 |
|---|---|---|
| 聊天口 | 否 | `tower_onnx` 模型件不在盘；P0.5 基线同红，本轨未碰 chat/models。 |
| 执法登记 | 否 | 工作树未提交、台账最新行 commit 对不上 HEAD；提交后在干净 HEAD 重跑即绿。P0.5 基线同红。 |

## 六、待签 packet（我不签）

- 政策件属方向类，已产整件 sha 包（未提交，留工作树）：
  - **packet_hash：`ph:6f7373b96b1b90d2`**
  - content_hash：`pp:d9858f3f33e99183`
  - 包文件：`drafts/signoff-policy-mandate-store-unify.json`（**gitignored 的待签草稿**；签前复制回标准包仓）
  - 绑定：`core/law/signoff-policy.toml` 整件 sha256 `cb78d8d5d6200eb15e60780c0b9ae5382adebebc8913d93fa7d1d48f2b68501a`
  - 政策版本：`sp:cb78d8d5d6200eb1`
- 签法（人执行）：`cp drafts/signoff-policy-mandate-store-unify.json generated/model/signoff-packets/ && python3 py/signoff.py sign ph:6f7373b96b1b90d2 --by <你> --reason "<理由>"`
- 历史：旧包 `ph:41e0ae3a654281b1` 已由人签（`sp:e685…`），本补丁改政策后它只代表旧版；新版待人签上面这张。
- 裁定本身也待签：`python3 py/ruling.py sign sign-mandate --by <你>`

## 七、坑（如实记）

1. **政策换版必须补 `[[superseded]]`**：新增 `[mandate]` 段与事件种类后政策指纹从 `sp:f552…` 变为 `sp:e685…`，本补丁再变为 `sp:cb78…`；不把旧版指纹入链，存量事件会全红。已入链，老包老签零追改。
2. **待签 packet 不能随批提交**：提交后它变成「非本批新建且未签」，红线四会红，后续提交被 GRA-14 钩子拦。故包留工作树未跟踪；合入前须先签，或由主编排决定随签提交。
3. **授权状行多一个 `packet_hash` 字段**：原任务行形状未列，但代签事件要机械回溯授权状，必须有；已写进闭集并装载即验，属加强不属放宽。
4. **D1 与内容类准入不同**：用户令「代签准入＝七件全过」落在内容类；D1 方向类没有七件可算，本轨按「逐条点名 axiom_id＋包面四查」处置，未点名的 D1 一律拒。D1 未因此机器化，也未新增内容类欠账。
5. **红归因可能把公式错记到支撑公理**：见证判假时按公式的 `axiom_context` 归因；归因不出来记「无法归因」单列，不默认黄。归因是视线线索，不是对公理内容的终裁。
6. **`env_missing` 不算 falsified**：Lean 工具链缺件是「验不了」，不是「验不过」；只有证明真跑而失败、文件/hash 不符、见证/推导边判红才转红。
7. **代签夹具分两笔提交**：夹具内嵌 `py/signoff.py`，为保证「代码／夹具各一笔」，代码笔先移除夹具块提交（118 例），夹具笔再补回（129 例）；两笔提交时工作树各自自洽、钩子全绿。

## 八、下一步

1. 人签裁定 `sign-mandate` 与政策 packet `ph:6f7373b96b1b90d2`（旧 `ph:41e0…` 只代表旧版）。
2. 合入 `integ/p0-p6`；在干净 HEAD 重跑 `gates.py`，确认执法登记转绿（聊天口红仍是环境缺件）。
3. 发第一张授权状（示例）：
   `python3 py/signoff.py mandate grant --by moc --delegate "D席-DeepSeek" --scope E1,E2 --signals all --from 2026-12-02 --to 2027-06-02 --max-uses 200 --reason "内容类日常签核"`
   ——grant 本身会落一张 `mp:` 人签包；之后 `sign <ph> --delegate <m:…> --actor "D席-DeepSeek"` 才可代签。
4. 后续可把「证据包写盘」接成 CLI（当前 `build_evidence_pack` 已是纯函数，代签扫描已认证据包仓）；本轨未擅自扩命令面。

## 八之二、生产事故补丁（包仓统一）

- **症状**：授权状包原落 `generated/model/sign-mandate-packets/`；`handbook` 只认政策 `[packet].store`，所以把 mp 包复制进标准包仓后，`signoff check` 的红线五又拿六件套 schema 校验它，129→125（两条 FAIL）。两边互斥。
- **修法**：`[mandate].packet_store` 与 `[packet].store` 同仓（政策装载即验，不同即拒载）；包仓校验按 kind／前缀分派——`ph:` 走六件套闭集，`mp:` 走授权状闭集；`sign_packet` 明确拒收 mp 包（授权状不走模型书人签流）。不放宽：字段多／少一个仍红。
- **夹具**：+2 例真跑——①mp 包在标准包仓不被六件套误杀；②mp 包字段多／少一个照样红。`signoff check` 131/131；`handbook --check` 退出 0。
- **政策版本**：`sp:cb78d8d5d6200eb1`；新版待签包 `ph:6f7373b96b1b90d2`（旧 `ph:41e0…` 是旧版已签包，留史不追改）。

## 十、工具缺陷修复：证据②三态（2026-12-03）

- **症状**：E1 代签的证据第二件（推导边反例）对「无上游的根公式」恒判红——拿本批未改的 `ONT-08` 也能复现；任何内容类改动都签不下来。
- **根因**：`_evidence_derive` 对 `derived_from == []` 的条目仍调 `derive_check.check_edge`；空父合取被当恒真，子公式自己的负例就成了「父真∧子假」的同案反例。空集当失败，把「不适用」误当「不通过」。
- **修法**：第二件改三态——成立（holds）／不适用（not_applicable）／红（red）；无上游记「不适用：无上游（根公式，无父真子假可搜）」且 `ok=True`；检查面收窄到本批波及边（`affected` 闭包），全库 195 条仍归 derive-check 门；只有「查过且找到反例」才红，不适用不阻断签。
- **夹具**：+5 条真跑——根公式不适用可签；波及边成立可签；波及边有反例红且拒签零落账；波及边成立落账；不适用逻辑没放宽。
- **P5-B 复现与真签**：从基底 `0560c9a` 取 before、当前 P5-B 取 after，跑 E1 证据包，七件 `missing: []`；第二件 43 条波及边查过、红 0、11 条根公式不适用。经授权状 `m:b52f906d5e9018e0`（principal moc → delegate d）代签成功：
  - `delegated_signed` 事件：`packet_hash=ph:6e22580bcb624bdb`、`tier=E1`、`disposition=evidence`、`actor=d`、`prev=mp:9b01c937df10f89f`；
  - 授权状已用 1/500；`signoff check` **136/136** 绿。
- **门禁**：`py/gates.py` 26/28 绿；两红＝既有基线（聊天口缺 `tower_onnx`；执法登记台账 commit 对不上当前 HEAD）。

## 九、收工（taskbook close，未合并）

```
$ env PYTHONPATH=py python3 py/taskbook.py close \
    --worktree /Users/moc/workspaces/SiAgent/sihankor-wt-p07-mandate \
    --branch law/p07-sign-mandate --base integ/p0-p6
收口闸 close：…（分支 law/p07-sign-mandate／基线 integ/p0-p6）
基线红名单来源：台账最近一行（commit=1fa2df3f）（2 道红）
  ✓ 分支相对 master 有提交且 diff 含考题文件——7 笔提交；考题件：experiments/rigs/p07-sign-mandate/test_p07_sign_mandate.py
  ✓ 考题实跑绿（对新考题件跑 discover）——考题实跑绿：test_p07_sign_mandate:绿
  ✓ gates 两趟对照（第二趟不劣于基线红名单）——第二趟不劣于基线（红 2 道：聊天口、执法登记）
  ✓ 补笔检查（guide --agents 重渲 diff 空＋handbook --check）——重渲 diff 空＋handbook --check 绿
  ✓ commit 信息含批号/规范前缀——前缀「chore」＋批号描述在位＋主题行合固定模板
── 合计：0/5 项红（close 只核验，不合并）
{"tool":"taskbook","op":"close","status":"ok","detail":{"failed":0,...}}
```

**未合并**：本轨只交工作树与分支 `law/p07-sign-mandate`，不 merge、不 push；合入由主编排按人签结果执行。
