# root 设备实现契约（P2-04 pilot 子集）

> 元数据：`draft@78005f88`；`production_consumer=false`；依 `experiments/rigs/architecture-prep/root-design.md`
> 与 `drafts/root-compat.toml` 的 root 子集实现。本件不是法源，不授权生产接入。

## 1. 身份与边界

- 设备：`root`；所有者上下文：`foundation`；阶段：`pilot`（R71.3 已按新设备条款毕业，落 `toolkit/devices/root/`）。
- 职责：仓根发现与布局判定；输出诊断字段供设备与测试消费。
- 非目标：不拥有 CLI 路由；不解析 `core/paths.toml` 全表；不创建/修复软链；不写账；不打开
  SQLite 或模型资产；不把 `SIH_MODELS_ROOT`／`SIH_BENCH_ROOT`／`SIH_LEDGER_HOME`／
  `SIH_LEDGER_DB` 改名或改指。

## 2. 发现顺序

1. 显式 `--repo-root`：必须是存在目录并通过 marker 组合；失败即红，不回退。
2. 环境 `SIH_REPO_ROOT`：空白视未设置；相对值相对调用时 cwd；`..`、NUL、反斜杠拒绝；失败即红。
3. cwd marker 上行扫描；模块位置只用于“当前文件属于哪个仓”的上行候选。
4. fail-closed：无完整 marker、cwd 与模块不同根、向上扫到多个根，都返回错误码而非猜测。

marker 组合：

- current：`core/law/cli-registry.toml` + `py/sih.py` + `lean-toolchain`；
- target：`core/law/cli-registry.toml` + `toolkit/registry.toml` + `lean-toolchain`。

单个 `.git` 不是充分 marker；实现不使用固定 `parents[N]` 求仓根。

## 3. 结果与错误

成功末行 JSON 字段：`repo_root`、`requested_root`、`source`（explicit/env/cwd/module）、
`layout`、`marker_evidence`、`pathreg_version`。错误码闭集（pilot 子集）：
`root_not_found`、`root_ambiguous`、`layout_conflict`、`invalid_input`。

`doctor` 只报告四个既有环境变量的 set/blank 与 `reinterpreted=false`，不打印值、不打开目标。

## 4. 入口与依赖

- 入口：`toolkit/devices/root/src/root_resolver.py resolve|doctor`。
- 依赖：无设备依赖。设备若需根解析，只经本设备 CLI 或 root-context，不 import 本设备。

## 5. 兼容与到期

- 旧入口 `py/sih.py` 与各设备 `py/*.py` 在本批不改一字；root 不发射 alias、不建软链。
- root 是新设备、无旧入口：`cli_parity` 记「不适用」，以毕业记录里的显式 `no_old_entry` 检索证据为证（R71.3）。
- 兼容到期批次沿用设计草案 `P6`；在 P5 对拍与 P6 生产切换前，旧入口仍为 canonical。
- `toolkit/shared/pathreg` 是设计指定的共享解析库，但不在 P2-04 写面内；本件是 pilot-local
  实现，待主编排另批授权后迁移到共享层。
