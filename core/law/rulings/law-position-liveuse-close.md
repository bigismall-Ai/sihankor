# 法源件活取位旧位置值改指收口（law-position-liveuse-close）

签发人：moc（用户 2026-12-15「同意，全部按照你的建议，继续推进。」授权 ZCode 代签，ZCode 代跑）。

## 一、为什么改

- 搬家（整树搬位）之后，法源件里「机器真拿去开文件／执行／匹配」的旧位置值，独立验收逐类判读 734 件 859 处命中后只剩两处（ZCode 读数 R691 所引 v11 报告第六节），都在 `core/law/taskbook-policy.toml` 的 `[collect]`（跨仓收稿）节：第 558 行重渲落点（手册旧位：docs 目录下的 HANDBOOK.md）、第 630 行冲突分类 globs 里的同名串。手册搬后现位是 `generated/handbook/HANDBOOK.md`；旧位件已不在树、也不受版本管理。
- 后果（ZCode 读 `toolkit/devices/taskbook/src/taskbook.py` 第 2879–2914 行）：收稿第五步对每个落点跑命令，再 `git diff --exit-code -- <path>` 核对渲后无差；旧落点不受管 ⇒ 这道核对一直是空过，手册改了也核不出来。
- 口径：已签裁定 `routec-convention` 主张法源件与注册表里登记的仓内相对位置串不改字；搬家按用户后令（2026-12-11「把所有的硬编码都要去除掉」）改。本件不撤该裁定，只在「活取位」这一类上按用户 2026-12-15 的裁定改指：机器真拿去开文件／执行／匹配的，一律对上现位；登记面、注释、历史留档不动。

## 二、改了什么

- `core/law/taskbook-policy.toml` 两行（提交 `b72b3857`，父 `6ca6c626`，只此一件）：
  - 第 558 行重渲落点由「docs 目录下的 HANDBOOK.md」改为 `generated/handbook/HANDBOOK.md`（命令词 `handbook` 不改：收稿时经仓内命令登记解析）；
  - 第 630 行 globs 里的同名旧位改为 `generated/handbook/HANDBOOK.md`（名单原为 `AGENTS.md`、手册旧位、`generated/**` 三项）。
- 读数：落点核对由空变实——旧落点（docs 目录下的 HANDBOOK.md）`git diff --exit-code` 退码 0 但件不受管（空过）；新落点件受管，`python3 sih handbook` 后 `git diff --exit-code -- generated/handbook/HANDBOOK.md` 退码 0（实核），`handbook --check` 一致。靶向 14 件 146 例失败 0（跳过 1 为冒烟默认）；`ruling check` 106 件全过；拦截器 block 态 growth 空、class_growth 空（施工报告 `REPORT-zc-r40w12law.md`）。
- 法源覆盖：本件改的是法源件（`policy_changed`），按 `core/law/signoff-policy.toml` 属 D1（处置 packet，人签）。签核包 `records/signoff/packets/taskbook-collect-handbook-repoint.json`（`ph:562514c4607cc707`）由 ZCode 出包，经页账正门以 `moc` 名义落 human_signed（用户 2026-12-15 授权代签），包与本件同笔入仓。

## 三、影响面与不在本件范围

- 影响面：跨仓收稿 profile 的重渲落点与冲突分类名单；判据语义、命令词、五步顺序一字未改；`[collect.profile.sihankor]` 与 `[collect.profile.agent-framework]` 两节未动。
- 不在本件：`core/law/evolution-policy.toml` 第 263 行散文「重渲落点：AGENTS.md 与 docs 目录下的 HANDBOOK.md」是说明文字、不是落点，不改；其余命中为登记面、注释、历史留档、运行态缓存，不动；不改拦截器覆盖面；不推送（本地主干已按用户 2026-12-15 裁定快进，未推送）。

## 四、如实记

- 依据层：① 用户 2026-12-15 裁定「同意，全部按照你的建议，继续推进。」（ZCode 读数 R692）；② 独立验收 v11 报告第六节（活取位只剩这两处）；③ ZCode 读 taskbook 源码定的后果。
- 置信度：高（两行位置与后果可机械复核；用户裁定在册）。
- 银标口径：起草与签发皆 ZCode（用户授权代签），非用户逐字核过；施工由 opencode 执行，ZCode 亲核提交、名册、回执树与改动全文。

来源：core/law/taskbook-policy.toml；toolkit/devices/taskbook/src/taskbook.py；core/law/rulings/routec-convention.md；core/law/signoff-policy.toml；ZCode 读数 R691、R692
