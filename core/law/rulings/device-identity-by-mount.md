# 设备身份按挂载判

签发人：moc（用户 2026-12-13 回复「都行」点头，ZCode 代跑）。

## 一、判定

一句话：**一台设备的身份，看它挂的是哪个类型化的口、挂的是哪份验收；名字、说明、出处、实现路径都不进身份。**身份不再是「从散文里切出来的规范形」，而是设备卡上三格机械读得出的东西。

由此三条结论：

- **身份＝（In(d), Out(d), Acc(d)）**，三格全取自「装载时会拒载、跑批时会判红」的数据位（§三）。名字、说明文字、出处、实现路径都**不进**这三格。
- **同口不同规格不退人**：机器只有三种结果——同一身份→拒；不同→共存；没挂载→不进。「疑似→退人」这个悬置态不存在（§六）。
- **吊销置态是改法的方向，不是加一道门**：NPL-03 由假定转定理（空真转，限度见 §六）、NPL-07 走乙案整条退役、NPL-05／10／12／13 的「算不出就退人」改成「没挂载就不进册」。

本件只写方向、式子与判据；不改仓内任何法源件、不自签、不落账、不出包、不调真模型。

**今天与旧稿最大的不同（本批已建成、已验过）**：旧稿写的时候，「按挂载判」还只有方向——18 张法源牌上 0 张有机械口字段、0 张有验收挂载。本批把承载身份的那本册立起来了：**设备卡**（`toolkit/devices/<设备>/card.toml`，schema `architecture-prep/device-card@2`，84 台设备 84 张卡），判重门已建成并挂在提交闸第八道，实测读数见 §五。所以本件不再是「今天算不出」的草案，而是「今天算得出、已经拦住过东西」的口径。

## 二、身份与判重的读法（已落地）

```
In(d)  = 卡上 required=true 的输入的 contract 名，排序
Out(d) = 卡上 kind≠exit-code 的输出的 (kind, contract)，排序
Acc(d) = 该设备 tests 目录全部文件的（文件名, 内容哈希）多重集，α-归一后取

id_of(d)     = (In(d), Out(d), Acc(d))
同口(i, j)   ⟺ In(i)=In(j) ∧ Out(i)=Out(j)
dup(i, j)    ⟺ 进册(i) ∧ 进册(j) ∧ id_of(i) = id_of(j)
dup(i, j)    → ¬(在册(i) ∧ 在册(j))
admit(d)     ⟺ 有卡 ∧ 键集合规 ∧ 契约名全解得开 ∧ 对得上代码 ∧ 验收内容算得出
```

四条读法写死：

1. **Acc 是设备自己那份验收面**（tests 目录全部文件的「名＋内容哈希」多重集），不是验收命令的字面、不是「跑过几次」。同一份验收整件照抄、连名字一起改（α-归一：把双方自身标识集的并集记号按前后非字母数字整词替换成同一占位记号后仍相同）→ 判同一身份。这是「换名重造」那一类的唯一抓手。
2. **α-归一只吃「自己与对方的名字」**：短于 4 个字符、或纯常见词（cli／root／chat／bench／guard／judge／eyes／formal）的记号，只拿去替换自己，不拿去替换对方——防止「beta」替掉「alpha」里的同一个词造成误判。
3. **进不了册的不参与判重**：没挂载就不进册（`admit` 假），原因如实报（「没挂载就不进，不是『疑似』」）。人要做的是给这张卡补齐，不是在两张卡之间判像不像。
4. **`nil`／空口不是「没挂载」**：一张卡没有必填输入，`In(d)` 就是空序——空序算有挂载，身份照实取。这与 `open_file`（`nil → Raw`）那类空口牌同理。

## 三、身份从哪来：设备卡（`architecture-prep/device-card@2`）

卡是数据件，**闭键集 24 键真执行**（`device_cards.KEYS`；多一键、少一键即整卡判不进册）。三格各有出处：

| 格 | 取自卡的哪一处 | 怎么算数（能拒载／能判红） |
|---|---|---|
| `In(d)` | `inputs` 里 `required=true` 的 `contract` | 契约名必须在 `core/law/contract-types.toml` 有行（查不到即不进册）；卡上 `kind=cli-flag` 的输入名集合必须**等于**入口源码里认得的全部命令行旗标（多登、漏登都红） |
| `Out(d)` | `outputs` 里 `kind≠exit-code` 的 `(kind, contract)` | 同上（契约名可解）；`kind` 从闭集取 |
| `Acc(d)` | 卡上 `tests` 指向的目录全部文件 | `acceptance_cmd` 的 `-s` 必须指向**本设备自己的** tests 目录（或其子目录）且非空，否则不进册 |

**不进身份的四处**（写死，防读者把它们塞回来）：`device_id` 与入口名（名字）、`responsibility`／`notes`（说明）、`sources` 的 role 与具体实现件（出处与实现路径）、`spec`／`spec_id`（规格出处）。换名字、换说明、换实现路径都能重造一张卡而不红——这正是「身份不绑名字」的代价，也是本件的取舍。

**契约类型表**（`core/law/contract-types.toml`）是卡能立住的另一半：每型一行（`id`／`cn`／`side`／`payload`／`check`／`negative`），`check` 取闭集，`negative` 必须**真的被自己的 check 拒绝**（「判据没牙」即整表拒载）。现 11 型，只许追加。

## 四、门与棘轮（已建成、已验过）

**门**：`python3 sih plate-map --cards [--staged | --family <设备名>]`，已挂在提交闸**第八道**（`python3 sih plate-map --cards --staged`，判本笔索引树）。

- `--cards`：全量逐台出结论，末行单行 JSON（`devices`／`with_card`／`admitted`／`cardless_baseline`／`defects_baseline`／`duplicates`／`families`／`problems`）。
- `--staged`：只判本笔要提交的索引树，另加两条「本笔新开目录无卡」「本笔新登记 CLI 指向进不了册的设备」。
- `--family <设备名>`：列该设备的同口家族（只列不判）。
- `--selftest`：经 `platec.py` 一并跑负例自检，自检全部通过才回 0。

**棘轮**：`toolkit/devices/plate-map/data/card-baseline.toml` 两张单，**只减不增**——

- `[cardless]`：起点上还没有卡的设备目录（本批起点已清空为 0）；
- `[defects]`：有卡却进不了册的设备 → 原因原句（本批起点 41 条）。

出现「既无卡又不在 cardless」「有卡却进不了册又不在 defects」「单里已经好了没划掉」——都红。基线件由人随批手写、门只机械判读（门不自动改基线）。

**同口家族（读数面，不判红）**：族键＝`(In, Out, touches)`，`touches` 是该设备**源码里碰到的仓内位置集合**——设备 `src/**/*.py` 里 AST 字符串常量中的仓内位置串 ∪ 等于键表键名的常量（记 `key:<键名>`），只读源码、不读卡、不读散文。族界因此从「只在 Out」细化到「进出口同且碰到的位置面一致」；`duplicates` 的判法不变（仍是 In、Out、Acc 三格全同）。

## 五、实测读数与钩子级演示

**门读数（`python3 sih plate-map --cards`，2026-12-13 `date -u` 亲跑）**：

- 84 台｜有卡 84｜进册 43｜基线：无卡 0／缺陷 41｜重复 0｜同口族 2（改前）。
- 改后（甲落地的同一天）：同口族从 2 族（8 台带 stdout 信封／33 台只有 exit-code）细化为 **3 族**——`derive-check、ledgerdb、sync-manifest`（3 台，共同位置为空）、`governance-integration、governance-ledger、governance-recovery、render-philosophy-patch`（4 台，共同位置为空）、`layer-loading、model-coverage、queue-consume、work-dedupe`（4 台，共同碰到 `key:core_law`）；其余 32 台各自成单家（族键共 35 个）。**同身份 0 对**。
- 一处与 ZCode「先证伪实验」读数的差（如实写）：ZCode 记的分布是「31 族各 1 台、1 族 4 台、1 族 8 台」。差在最后那一族——ZCode 的先证伪实验只按「碰到的位置集合」分组，把 8 台「碰不到任何位置」的设备并作一族；门的族键是 `(In, Out, touches)`，这 8 台的口并不一样：4 台无进无出（只有退出码）、3 台出侧带 stdout 信封、`model-check` 是「两个路径输入、三个输出」——所以分成 4 台、3 台两族，`model-check` 自成单家。位置面读数一致，差别只在族键口径（ZCode 2026-12-13 按卡逐台复算订正）。
- 本批乙（铁鸟补上验收面）后：进册 43→**44**、缺陷 41→**40**（ironbird 进册，同笔从 `[defects]` 划掉）。同口族仍 3 族，单一台变 33 台。这两笔读数都在提交回执里。

**钩子级红演示（第八道真跑）**：把 `model-check` 整件复制成一个新设备、连名字一起改，`--staged` 判 `same_identity` 并拦下提交——「换名重造」这一类在提交闸上真的拦得住。ZCode 在树外克隆里另做了四个独立演示（换名重造／换出处／换说明文字／旗标在卡与码上一起改名），四个都被判同一身份。

**自检**：`device_cards.selftest` 三十余例（正例＋负例①—⑫＋甲-a／b／c 三型＋基线棘轮＋staged 两型）全过；`plate-map` 单元测试 11 例（`test_device_cards` 6 ＋ `test_card_draft` 5），卡上验收命令已去掉 `-p`、盖整个 tests 目录。

## 六、「不退人」要改的法：逐条

逐条对 `core/mathematical-model/nameplate-registry.toml` 现式子（行号是该件的行号）。「类型」列：改式子／改读法／退役。

| 法条 | 现式子 | 新式子 | 类型 | 连带 |
|---|---|---|---|---|
| **NPL-02** 机械判重 | `:17-22`（`:19`）`dup(i,j) ⟺ sig(i)=sig(j) ∧ canon(spec(i))=canon(spec(j))` | `dup(i,j) ⟺ admit(i) ∧ admit(j) ∧ id_of(i)=id_of(j)` | 改式子 | 身份变→申报 rebase；`links/NPL-02.link.toml:11-18` 与 prelude 的 `canon` 前置同批换；`nameplate.lean:76`（`def dup`）随改 |
| **NPL-04** 合法共存 | `:32-36`（`:34`）`sig(i)=sig(j) ∧ canon(spec(i))≠canon(spec(j)) → coexist(i,j)` | `In(i)=In(j) ∧ Out(i)=Out(j) ∧ Acc(i)≠Acc(j) → coexist(i,j)` | 改式子 | 与 NPL-02 同一把尺；rebase；`nameplate.lean:78` 随改 |
| **NPL-05** 三硬规则 | `:39-43`（`:41`）`¬parseable(spec(i)) → needs_human(i) ∧ ¬auto(spec(i))` | `¬admit(i) → ¬register(i) ∧ ¬auto(i)` | 改式子 | 「读不懂文字」不再单独退人；rebase；`nameplate.lean:69`／`:67` 随改 |
| **NPL-07** 疑似 | `:53-58`（`:55`）`suspect(i,j) ⟺ sig(i)=sig(j) ∧ ¬dup(i,j)` | **乙案（整条退役）**：不写 `suspect ⟺ ⊥`，整条熄灯 | 退役（乙案，ZCode 定） | 代价：编号 NPL-07 熄灯；`suspect` 符号与 `links/NPL-07.link.toml`、`enforcement-registry` 条目、`terms.toml:1198-1203` 词条同批退役；`nameplate.lean:82` 删 `def suspect`。ZCode 倾向乙案 |
| **NPL-03** 疑似退人 | `:25-29`（`:27`）`suspect(i,j) → human(i,j) ∧ ¬merge(i,j)`（假定，`links/ASSUMED.toml:18-22`，`class="c"`） | **乙案（整条退役）**：与 NPL-07 一并熄灯，不写空真式 | 退役（乙案，ZCode 定） | 代价：编号 NPL-03 熄灯；`ASSUMED.toml:18-22` 删条；`nameplate-registry.toml:26`（「疑似退人」）与 `:101`（「退人」）两处语义标签随改 |
| **NPL-08** 可共存 | `:61-66`（`:63`）`coexist(i,j) ⟺ ¬dup(i,j)` | `coexist(i,j) ⟺ admit(i) ∧ admit(j) ∧ ¬dup(i,j)` | 改式子 | 未挂载对不再被「共存」放行；rebase；`nameplate.lean:78` 随改 |
| **NPL-10** 人裁 | `:77-82`（`:79`）`human(i,j) ⟺ needs_human(i) ∨ needs_human(j)` | `human(i,j) ⟺ ¬admit(i) ∨ ¬admit(j)`（与 NPL-13 改后同值） | 改读法 | 人只看「这张卡没挂载、进不了册」，不是判两张卡像不像；rebase；`nameplate.lean:72` 随改 |
| **NPL-12** 可自动 | `:92-97`（`:94`）`auto(s) ⟺ parseable(s) ∧ gate(s) ≠ none` | `auto(i) ⟺ admit(i)` | 改式子 | `gate` 恒真桩退役（`nameplate.lean:62-64`）；`nameplate.lean:67` 随改；rebase |
| **NPL-13** 退人 | `:100-105`（`:102`）`needs_human(i) ⟺ ¬auto(spec(i))` | `needs_human(i) ⟺ ¬admit(i)` | 改式子 | 与 NPL-12 同尺；`nameplate.lean:69` 随改；`nameplate-registry.toml:101` 的 `semantic_label` 随改；rebase |
| **NPL-11** 可解析 | `:85-89`（`:87`）`parseable(x) ⟺ canon(x) ≠ nil` | **保留但退出身份链**：明写「只用于文本规范化，不再决定 `human`／`auto`／身份」 | 改读法 | 须在 `enforcement-registry` 记 `pure_law`（无人承重）；`nameplate.lean` 的 `auto`／`needs_human` 不再引用 `parseable` |
| NPL-01／09／14／17 | `:10-14`／`:69-74`／`:108-114`／`:131-137` | 不动（只引用上游，随读法自动跟） | 不动 | —— |

**甲乙两案的取舍（ZCode 定，取乙案）**：依用户 2026-12-12 令（技术难题由 ZCode 解决，不丢给用户），取舍由 ZCode 定；本件经用户点头、以 by=moc 签发后生效。取乙案（NPL-03／NPL-07 整条退役），理由是 NPL-04 新式已说尽同口的事，NPL-03 空真、NPL-07 恒假，留着是两枚死符号。**NPL-03 后半句「不自动合并」不丢**：NPL-09 `merge(i,j) ⟺ dup(i,j)` 与 NPL-08 `coexist(i,j) ⟺ admit(i) ∧ admit(j) ∧ ¬dup(i,j)` 已蕴含 `coexist(i,j) → ¬merge(i,j)`，不必另立。甲案（NPL-07 改 `suspect ⟺ ⊥`、NPL-03 假定转定理）仍并列：它的代价小、但留下两枚不承重的符号，且「空真转」只证「没有疑似这回事」，不证「判得准」。乙案之下 rebase 清单从八条减到六条（NPL-03／07 熄灯），`suspect` 符号、其链接件、执法登记条目与 `terms.toml` 词条同批退役。

**要申报的 rebases**（格式见 `core/law/rebases/canon-type.toml:1-5`）：NPL-02／04／05／08／10／12／13 七条身份必变（乙案下再减 NPL-03／07）。`ASSUMED.toml:18-22` 随乙案删条；`rebases/audit-tide-form.toml:10` 已牵过 NPL-06，须并批看。

**一处必须写明的限度**：甲案那条「假定转定理」是**空真转**——它证「没有疑似这回事」，不是「疑似判得准」。乙案省下的也不是「机器判得更准」，而是「拿不准就退人」这条制度选择。日后若要「疑似」这一格，等于把本批反过来，须另开裁定。

## 七、盲区与限度（如实写）

- **同口另写一套验收判不出**：两台设备同口、验收面确实不同（另写一份 tests）——按法是**合法共存**，不是重复，判不出也不该判。这是口径的边界，不是漏洞。
- **40 台进不了册的判不了**（本批乙后；甲时为 41 台）：无验收面 28 台（`bench、certificates、chat、context-assembler、coverage、formal、formula-link、governance-acceptance、governance-provider-adapter、guard、header-claims、intent-chain、judge、kernel-check、lean-isolation、lean-sketch、probe、prop-tests、rt-check、ruling、scaffold、severity、symbols、terms、transcriber、type-negatives、view、witness`）、无命令行入口 16 台（`bench、chat-entry、chat-proposer、claim-checks、code-index、eyes、failure-set、governance-acceptance、governance-auth、governance-provider-adapter、governance-replica、judge、page-ledger、plan-remains、runtime-entry、seats`），两者兼有 4 台（`bench、governance-acceptance、governance-provider-adapter、judge`）。没挂载就不进册，因此不参与判重——**这 40 台今天判不出重复**。
- **名字换了说法的靠词册查名与设备名单注入补**：卡上的名字若被人换一种说法写，`Acc` 的 α-归一按「自身标识集」替换，抓不到「语义同、字面全换」的；这一层靠词册查名与设备名单注入兜。词册实测：十个伪装名字拦 6 个——剩下 4 个是词册没收录的写法，属已知缺口。
- **类型标法不一致会判成不同口**：两张卡一个标 `str`、一个标 `path-new`，虽然是同一件事，机器判不同口——这是类型表的纪律问题，靠补卡时统一标法，不靠代码猜。
- **`touches` 只认位置串与键名，不认语义**：位置面相同、语义不同的两件仍会同族（族只是读数面，不判红）。
- **`impl`／`prov` 不进身份**：这意味着「换实现」不算换设备。这是有意的（身份绑口与验收，不绑实现件），代价是「同口同验收、实现不同的两张卡」会被判重复；要区分实现须另立一维，不许偷偷塞回 `id_of`。

## 八、今天算不出的、没做的

- **法源牌与设备卡是两本册**：`core/law/device-plates.toml` 18 张牌（铭牌线），`toolkit/devices/*/card.toml` 84 张卡（设备卡线）。两本今天**没有对齐**——18 张牌里 0 张带机械口字段，84 张卡里的 In／Out 也不来自牌。对齐是后续批，不在本件。
- **没做的**：不并主干、不推送、不改任何法源件（`core/law/**` 未动）、不改身份判据算法、不改硬编码拦截器与基线、不动 `toolkit/registry.toml`。
- **门只到设备层**：本件判的是「设备卡之间重不重」，不判「同一台设备在潮汐账上算不算同一台的那条链」——后者归《潮汐账本本体与「跑过」》。

来源：用户 2026-12-12 对五条方向的方向一／二／五（按挂载判、同口不同规格不退人、未声明同义按不同类型放行）；ZCode 裁 R541／R546；已建成并验过的读数＝`python3 sih plate-map --cards`（84／84／43／41 → 44／40，同一身份 0 对，同口族 3 族 3／4／4 台）、`device_cards.selftest`、plate-map 单元测试 11 例、提交闸第八道钩子级红演示、ZCode 克隆四演示；只读核对＝`toolkit/devices/plate-map/src/device_cards.py`／`toolkit/devices/plate-map/card.toml`／`toolkit/devices/plate-map/data/card-baseline.toml`／`core/law/contract-types.toml`（11 型）／`core/mathematical-model/nameplate-registry.toml`（NPL-01…17）／`core/law/axioms/links/NPL-02/04/05/07/08/10/11/12/13.link.toml`、`ASSUMED.toml`／`core/law/axioms/models/nameplate.lean`／`core/law/rulings/` 90 件／`r37tide8-prep/READINGS-v2.md`。

