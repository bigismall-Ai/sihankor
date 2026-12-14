# 路径表八个失效旧地址改指现址（paths-inputs-repoint）（待签）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、为什么改指

- 用户 2026-12-14 裁定（原话「按照你的建议来」）：路径表里记的出处指针已全部失效，改指现址。
- `core/paths.toml` 的 `plan_ref` 一项与 `inputs` 七项，写的都是 `experiments/rigs/architecture-prep/…` 下的件；该目录现已只剩 `pageroot_*` 等页根迁移件，八项逐个按工作区根实测均不存在（`test -e` 全为假）。
- 这几项只是**出处指针**（材料谱系登记），不是运行期取位键：仓内无代码读 `plan_ref`／`inputs`（`pathreg` 只读 `[[paths]]` 行；`hardcoding-guard` 只读键名做对表）。因此改指不改变任何取位语义，只让登记重新指到在盘的件。
- 现址取最新一次演练（r9）：多数件在 r9 演练的 `rig/` 及 `drafts/` 下；`verify_path_map.py` 在 r9 演练 `rig/` 下无同名件，唯一同名件在 r9 演练的仓内快照 `repo/experiments/rigs/architecture-prep/` 下。

## 二、逐件新旧对照

基准＝工作区根 `/Users/moc/workspaces/SiAgent`；下表「旧值」均失效，「新值」均 `test -f` 为真。

- `PLAN.md`：旧 `experiments/rigs/architecture-prep/PLAN.md` → 新 `experiments/rigs/redesign-2026-12-05/rehearsal-p4-r9/rig/PLAN.md`，sha256 `2e382859f7a370bf051fcb9272eed80071252d0985ccfa948ce40d7c7ded3b6d`。
- `REVIEW-initial.md`：旧 `…/architecture-prep/REVIEW-initial.md` → 新 `…/rehearsal-p4-r9/rig/REVIEW-initial.md`，sha256 `235e0ed50824101c7abf61a6436509b4b2e9182a50ca80ece3305149698964eb`。
- `path-map.csv`：旧 `…/architecture-prep/path-map.csv` → 新 `…/rehearsal-p4-r9/rig/path-map.csv`，sha256 `d786ea02f818a6260d74de1c3d3f417ee11d261476ae960c848ddb418042bb8a`。
- `verify_path_map.py`：旧 `…/architecture-prep/verify_path_map.py` → 新 `…/rehearsal-p4-r9/repo/experiments/rigs/architecture-prep/verify_path_map.py`，sha256 `47f7454e92261927bc6816679033daaa371df03604a7bc721d7af0c1efe94f7d`。
- `lifecycle.csv`：旧 `…/architecture-prep/lifecycle.csv` → 新 `…/rehearsal-p4-r9/rig/lifecycle.csv`，sha256 `641454c3171cffebfef0beba87454cc9c85b2b02d973a8ccb43bcb6047c4f7fa`。
- `root-design.md`：旧 `…/architecture-prep/root-design.md` → 新 `…/rehearsal-p4-r9/rig/root-design.md`，sha256 `7daa3913a64ed9a9d2120c39de5ca0e4186bb88d94b0f66afc24952efaf425c4`。
- `drafts/root-compat.toml`：旧 `…/architecture-prep/drafts/root-compat.toml` → 新 `…/rehearsal-p4-r9/rig/drafts/root-compat.toml`，sha256 `048a7b398d6bac74ccd4e6f07e2b6bfc7cb0c7900a4c0c0eea70a35bed7c8790`。
- `hardcoding-inventory.csv`：旧 `…/architecture-prep/hardcoding-inventory.csv` → 新 `…/rehearsal-p4-r9/rig/hardcoding-inventory.csv`，sha256 `980e433e9d5b3560faa29e399372d3af69340f98df3c94b4e0ddd8fdced54e72`。

八项均找到现址，无「找不到」项。前七项与 r9 仓内快照 `repo/experiments/rigs/architecture-prep/` 下的同名件 sha256 逐一同值（即同一内容两处落点）；`PLAN.md` 只在 `rig/` 下。同名的其它落点集中在 r4–r8 演练 `rig/`、r7–r9 演练 `repo/…/architecture-prep/`、以及 batch10 的两棵 `verify-tree`；按「选最新 r9」口径取上表。

## 三、不在本件范围

- `core/paths.toml` 的 `[[paths]]` 键表一字不动：本件只改 `plan_ref` 与 `inputs` 的字面量，不增删键、不改任何 `current`／`target`／`evidence` 行。
- 演练 rig 与 batch10 快照里的同名副本不删、不并、不改；它们属实验材料，不是本件点名件。
- 不以本件改任何代码消费者：经查仓内无代码读 `plan_ref`／`inputs`，故不改代码。

## 四、如实记

- 起草出自本单（ZCode 发 R40-W7-paths 收尾小批二），未经人审——按银标口径记：本件为草稿，读数逐条对表，判断性措辞待签前由人复核。
- 出处逐条：旧值失效为本批在工作区根逐个 `test -e`（全假）；新值在盘为本批逐个 `test -f`（全真）；sha256 为 `shasum -a 256` 现算。消费者结论为仓内 `grep` `plan_ref`／`inputs` 与 `pathreg`、`hardcoding-guard` 源码阅读（`pathreg` 只读 `[[paths]]`、不读 `inputs`／`plan_ref`）。置信度：失效／在盘，高；sha256，高；「无代码消费者」，高（仓内 grep 无命中，仅仓外演练辅助脚本 `verify_paths.py`／`bring_declared_inputs.py` 读这两项）；`verify_path_map.py` 的现址取「r9 仓内快照唯一同名件」，中等（rig 工作集无同名件，故选快照副本，理由已在上文写明）。
- 未签字：本件首行留「（待签）」，签发由 ZCode 经办（`ruling sign`），本件不署、不落账。

来源：本单（ZCode 发 R40-W7-paths 收尾小批二）起草，设备实跑读数与文件指纹对表；法源件改动的签核留由 ZCode 经办。
