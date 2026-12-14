# 法源位置值改指·搬家遗留四批补记（law-position-repoint-move）

签发人：moc（用户 2026-12-15「同意，全部按照你的建议，继续推进。」授权 ZCode 代签，ZCode 代跑）。

## 一、为什么改

- 搬家（整树搬位 B-040）之后，法源件里「机器要吃的」仓内位置值仍有一部分指着旧布局：一条机器读的值对不上位置、一个读者按旧串取件即失败关闭。用户 2026-12-09 原话「可以，但是硬编码这里我看你的意思是黄，不阻塞，我的意思是要阻塞。」（工单 B-14 第 6 行、B-16 第 6 行、B-18 第 6 行、B-18b 第 6 行逐处引；ZCode 读数 R86.1）——硬编码要拦，存量须清。
- 同一时段另有已签裁定 `routec-convention`（裁定甲）主张「法源件与注册表里登记的仓根相对位置串不改字」；本四批与此相反，是按用户后令（2026-12-11「把所有的硬编码都要去除掉」，ZCode 读数 R364）改的。两件并存的关系须由本件在签发时点明：位置串的「冻结名」口径自本件起只适用于例外表内的串，其余一律对上键。
- 谁派：监督编排 ZCode 按上述用户令分四单派工（B-045／B-047／B-049／B-053），全部只改位置值与文案，不改判据语义。

## 二、改了什么

- 逐笔提交（括号内＝lawcov 点名的缺项数，均为 `policy_changed`）：
  - `3c7b79cf`（5 项）法源数据件老位置串机械改指：`core/law/code-probe-policy.toml`、`feedback-policy.toml`、`gate-wiring.toml`、`mutation-policy.toml`、`taskbook-policy.toml`（整位优先＋最长目录前缀回退，223 处／10 件）。
  - `280c509b`（4 项）法源文案里的路径改键名／只留件名：`feedback-policy.toml`、`mutation-policy.toml`、`roundtable-policy.toml`、`taskbook-policy.toml`（prose 71→0）。
  - `565f94f4`（1 项）运行期真缺件改按键取：`ledger-policy.toml`（四条 legacy_path 改指 `records/ledger/…` 现位）。
  - `cb2edba1`（13 项）法源件路径值全量清零＋B-14 四处返工：`code-probe-policy.toml`、`decision-policy.toml`、`evolution-policy.toml`、`eye-policy.toml`、`feedback-policy.toml`、`gate-wiring.toml`、`health-policy.toml`、`lease-policy.toml`、`lesion-policy.toml`、`mutation-policy.toml`、`signoff-policy.toml`、`taskbook-policy.toml`、`work-dedupe-policy.toml`（47 件、503＋／503−）。
  - `2273f2a2`（4 项）未出生追加账改落 `records/ledger/<流>/`：`evolution-policy.toml`、`health-policy.toml`、`lease-policy.toml`、`merge-review-policy.toml`（甲类 9 处＋键表只追加 7 键）。
  - `fb2f0ddc`（2 项）余下三处同规：`evolution-policy.toml`、`health-policy.toml`。
  - `d06d013d`（16 项）合并提交 `fix-law`：把上述清零侧并回方案线并重放 tools 改名（`d06d013d` 自身按父→本笔快照差计，逐件与上面各笔同键）。
- 合计 **7 笔／45 个缺项行**（其中合并提交 16 项与前几笔同键，属同一改动的合并面）。

## 三、影响面与不在本件范围

- 影响面：法源件里的位置值、键名文案与未出生追加账路径；读者一律经位置表 `core/paths.toml` 的键解析，值改键不改语义；各批装载自检 toml 红 0。
- 余留不动（如实）：`shell-isolation-policy.toml` 的正则模式 1 处、`taskbook-policy.toml` 的裸段 1 处（B-045 判明非位置，留人工）；「不在树」25 处按乙／丙／丁分类留档（B-30 起逐条查清）。
- 不在本件：不改任何政策语义、不改代码、不改测试件、不动退役面（旧钩子／法源覆盖门／老检查员）、不并主干、不推送。

## 四、如实记

- 依据层：① 仓内**无**直接管这四批的已签裁定；`hardcoding-guard-scope`（已签，2026-12-13）只定「什么算位置」并明写「`core/law/**` 法源件……不因本件改」——它是口径依据，不是本四批的授权。② `routec-convention`（已签）当时定「位置串不改字」，与本四批相反，本件以用户后令为准并改写该口径的适用范围。③ 仓外施工材料：工单 `B-14-law-literals.txt` 第 6 行、`B-16-product-positions.txt` 第 6 行、`B-18-law-path-values.txt` 第 6 行、`B-18b-law-path-values-b.txt` 第 6 行（用户原话逐处引）；施工报告 `REPORT-zc-b045-law-literals.md` 第 9–21 行、`REPORT-zc-b047-product-positions.md` 第 5、15–20 行、`REPORT-zc-b049-law-path-values.md` 第 3、6–8 行、`REPORT-zc-b053-law-path-values-b.md` 第 5、9–12 行；合并单 `REPORT-zc-b057-consolidate.md` 第 23 行。时间（2026-12-09）与内容（逐件、逐值）对得上。
- 置信度：**中**（依据只到 ZCode 工单与用户原话的转引，未见用户对逐件值签字；且与已签 routec 相反，须签时确认口径）。
- 起草出自 R40-W7-basis 只读探查单；银标口径：与起草者一致，非与用户逐条核过。签发（ZCode 按用户 2026-12-15 裁定复核后代签入仓）：所引提交皆在树且为终尖祖先；所引监督账行号逐条对得上；政策类提交仍在法源覆盖门红名单（须 D1 人签包，本件不代替包）。
- 签发时确认口径：以用户 2026-12-11「把所有的硬编码都要去除掉」与 2026-12-15 裁定「改」为准；与 `routec-convention` 的关系按本件第一节所写，与 `law-position-liveuse-close` 同一口径。另：`taskbook-policy.toml` `[collect]` 节两处手册旧位（活取位）已于 2026-12-15 由 `law-position-liveuse-close` 改指现位，不在本件。

来源：core/law/hardcoding-guard-scope.md 第三节；core/law/rulings/routec-convention.md 第四节；core/paths.toml；core/law/shell-isolation-policy.toml；ZCode 读数 R86.1、R364、R662
