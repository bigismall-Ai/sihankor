# 非 Python 件里余下四处活取位旧路径改指现位（nonpython-oldpath-repoint）（待签）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效，签发前为草稿。

## 一、为什么改

- 上一路（R40-W7-lean 收尾小批三）只把共享缓存脚本第 70 行改对，并在非 Python 件里做同类排查、列出余下四处「活着在用旧位置」的处所（不是注释、不是历史记述），按单只列未改。本批把这四处改指现位，属「硬编码位置串清零」目标正中；此前目标的查漏漏了非 Python 件（*.sh 与配置件里的命令值／登记值）。
- 四处性质：①同件自动找同胞种子的活取位；②l1-minigen 回归闸真跑生成器用旧位；③施工类任务在包线验收前机械执行的 `render_cmds`（旧位盘上已不存在，属活取位）；④`infra.toml` blobstore 三条人查登记值陈旧。

## 二、逐处改前改后与验证读数

- ① `experiments/rigs/mathlib_cache/setup_shared_cache.sh`（工单/上一路报的第 143 号，在改过第 70 行后现为第 170 行）：改前 `cand="$wt/lean/analysis/.lake/packages"`。改后把取键逻辑抽成 `lean_ws_for()`（与第 70 行同一取键写法），同胞树各自读它自己的键表 `formal_lean_workspace` 的 `current` 再拼 `.lake/packages`，不再写死搬家前旧位。验证（克隆检出本笔）：`--dry-run` = `预检通过（键 6fbccd97db20586f）`＋一条「建符号链接 → 共享缓存 packages」计划，退出 0；冷机空缓存 `--dry-run` 亦 `预检通过`（走冷机计划）；正式装配 = `装配完成（键 6fbccd97db20586f）`，退出 0；缓存根未增删（只读复用现成 7.2G 包）。
- ② `experiments/rigs/l1-minigen/check_baseline.sh`（第 24、31 行）：改前 `python3 py/lean_sketch.py`（第 24 当前树、第 31 基底导出树）。改后——第 24 当前树走现正式入口 `python3 sih lean-sketch --all --semantic`；第 31 基底是搬家前布局的历史导出树（无根入口／无键表），按文件名 `lean_sketch.py` 在该树内定位它自带的生成器（不写死旧位路径），仍以 `PYTHONPATH=py` 跑。改前证据：在 HEAD 直接跑旧命令 `python3 py/lean_sketch.py …` = `can't open file '…/py/lean_sketch.py': No such file or directory`（跑不起来）。改后真跑：三段 `== 1/3 当前树 ==`／`== 2/3 导出基底 f21e382 ==`／`== 3/3 逐件比对 ==` 全走通；结果 `相同 3 件，变化 11 件（违规 4 件）`、退出 1。该退出 1 是闸的实质判词——基底 `f21e382`（2026-12-03）已远落后于今日树，四本不用 `set *` 的书（evolution-control／layer-boundary／nameplate-registry／roundtrip-closure）相对老底确有变；本笔只改「怎么定位生成器」，当前树重跑成果与仓内 `generated/lean` 逐字节一致（克隆跑后仍干净），故这属基线陈旧、非定位改动所致。
- ③ `engine/runtime/config/tasks.toml`（第 92 行）：改前 `render_cmds = ["python3 py/guide.py --agents", "python3 runtime/bin/sih handbook"]`；现正式入口＝根入口 `python3 sih guide --agents` 与 `python3 sih handbook`（命令行册 guide／handbook 现名现位，消费面＝`sihruntime/engine.py` 的 `_render_cmds`，验收前逐条经 `_run_accept_cmd` 在会话工作树内真跑、账上 `render.mechanical`）。**本笔未落地**：`tasks.toml` 是资产 A4（签核包整件绑文件 sha，pointer `task.bugfix.reasoning_effort`），改第 92 行即改文件 sha → `check_assets` 判「A4 签后目标已变（文件 sha 签 ca9e2ed5… → 现 75cc1265…；包失效须重产重签）」→ 提交闸 GRA-14 拦、退出 1。重签须人／ZCode 经办（本批不许自签、不许造签核包），故原改动已回退、待 ZCode 重签 A4 后再落该一行。两条命令已在本笔树上真跑：`python3 sih guide --agents` 退出 0（`已渲 AGENTS.md`）；`python3 sih handbook` 退出 0（`已生成：generated/handbook/HANDBOOK.md`）；重渲后克隆仍干净（两件皆新鲜）。
- ④ `engine/runtime/config/infra.toml`（第 17、18、31 行）：改前 `contract = "runtime/sihruntime/blobstore.py::module-docstring"`、`code = "runtime/sihruntime/blobstore.py"`、`watch = "runtime/tests/test_ctx_batch66_blobinfra.py"`；改后 `contract = "engine/runtime/sihruntime/blobstore.py::module-docstring"`、`code = "engine/runtime/sihruntime/blobstore.py"`、`watch = "engine/runtime/tests/properties/test_ctx_batch66_blobinfra.py"`。三条现位均由搬家表与 `git ls-files` 核实；克隆 `test -f` 两件均 `OK`。
- 总验（克隆检出本笔）：`hardcoding-guard` block 态 `status=ok growth={} class_growth={}`、退出 0；证书检查（分析档钉的 `leanprover/lean4:v4.35.0`，共享缓存只读复用）`证书 46 张（公理 8＋公式级 38），46 绿；证明失败 0／环境缺件 0／未跑 0／axioms 未解析 0；sorry 命中 0`、`status ok`、`failed []`、退出 0。非 Python 旧位复扫（搬家表 old_path 对 git 跟踪非 Python 件、token 边界匹配）：本轮命中 866→861（减的 5 行＝①同件真取位（不在自动扫里）以外的 ②两行＋④三行），①②④活取位已清；③两行仍留（即上面未落地那条）。

## 三、影响面与不在本件范围

- 影响面：仅五件——`experiments/rigs/mathlib_cache/setup_shared_cache.sh`、`experiments/rigs/l1-minigen/check_baseline.sh`（已提交）；`engine/runtime/config/tasks.toml`（未落地，待重签 A4）、`engine/runtime/config/infra.toml`（已提交）；加本草案。消费者：①同件种子逻辑；②l1-minigen 回归闸；③施工类验收前渲染；④blobstore 人查登记面。
- 不在本件范围：硬编码拦截器是否把覆盖面扩到 `*.sh` 与配置件里的命令值——留给 ZCode 记后迁移改进，本件不扩；资产 A4 的重产重签属 ZCode 签字面，本件不自签、不造包。

## 四、如实记

- 起草出自本单（R40-W7-lean2 收尾小批四），未经人审——按银标口径：读数逐条对表，判断性措辞待签前由人复核；本件未签字。③因资产 A4 整件签的拦截如实记「未落地」，并给出现正式入口与真跑读数；签署与重签由 ZCode 经办。
- 出处逐条：搬家对应见 `experiments/rigs/redesign-2026-12-05/rehearsal-p4-r9/r10/path-map-final.csv`（`lean/analysis` 系与 `runtime/sihruntime/blobstore.py`、`runtime/tests/test_ctx_batch66_blobinfra.py` 各旧→新行）；键位见 `core/paths.toml` 的 `formal_lean_workspace` 与 `file_py_lean_sketch_py`；命令行册现名现位见 `core/law/cli-registry.toml` 的 `lean-sketch`／`guide`／`handbook`；资产 A4 见 `core/law/assets.toml`。置信度：文件事实与读数字面复核，高；③的「未落地＝A4 整件签拦截」按提交闸原始报错核对，高；②退出 1 归因「基线陈旧」，按克隆跑后 `generated/lean` 逐字节未变佐证，中高。
- 未签字：签发由 ZCode 经办（`ruling sign`），本件不署、不落账。

来源：本单（ZCode 发 R40-W7-lean2 收尾小批四）起草，设备实跑读数对表；裁定的签核留由 ZCode 经办。
