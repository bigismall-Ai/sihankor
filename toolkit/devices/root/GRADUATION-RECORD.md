# root 设备毕业记录（R71.3 / PATH-01B）

> 结论：`root` 按 R71.3「新设备」条款毕业（`pilot → graduated`），已从
> `toolkit/_pilot/root/` 用 `git mv` 迁入 `toolkit/devices/root/`。
> 基线＝`master@d5483f0b536c81cec8b2204f1d1898d275b8487c`（R68.2 冻结）；
> `production_consumer=false`（本设备仍不接生产消费者）。

## 1. 设备身份

| 字段 | 值 |
|---|---|
| device_id | `root` |
| owner_context | `foundation` |
| stage | `pilot → graduated` |
| location | `toolkit/devices/root` |
| production_consumer | `false` |
| card / spec / src / tests | `card.toml`／`SPEC.md`／`src/`／`tests/` |

契约来源（准备批，不是法源）：

- `experiments/rigs/architecture-prep/drafts/graduation.toml`（R71.3 已补新设备条款）
- `experiments/rigs/architecture-prep/drafts/GRADUATION.md` §2 新设备条款、§3 记录形状
- 准备批任务板：`PATH-01B`

## 2. 六条检查逐条判定

| # | check | 判定 | 证据 |
|---|---|---|---|
| 1 | `four_piece_set` | 通过 | `card.toml`、`SPEC.md` 为文件；`src/`、`tests/` 为目录（迁位后同目录四件在） |
| 2 | `acceptance_cmd_pass` | 通过 | 真跑 `card.toml` 的 `acceptance_cmd`：`Ran 9 tests … OK`，exit 0（见 §4） |
| 3 | `cli_parity` | **不适用**（新设备条款） | root 是新设备、无旧入口；显式 `no_old_entry` 检索证据见 §3 |
| 4 | `negative_coverage` | 通过（覆盖适用的负例） | 适用检查 `four_piece_set`／`acceptance_cmd_pass`／`negative_coverage`／`no_symlink`／`production_boundary` 的负例均已执行并被拒绝；`cli_parity` 随「不适用」记档（见 §5） |
| 5 | `no_symlink` | 通过 | 设备树 `Path.rglob` 扫 symlink 命中 **0**；负例（临时 symlink）被识别（见 §5） |
| 6 | `production_boundary` | 通过 | `card.toml` 的 `production_consumer=false`；进入 `toolkit/devices` 仅因本记录判定为 `graduated`；负例（`production_consumer=true`＋pilot 入量产位）被拒绝（见 §5） |

## 3. 「无旧入口」证据（`no_old_entry`）

在同一工作树 `sihankor-wt-arch-p1` 内检索可能的旧 root 入口，三类检索全部零命中：

| 检索 | 命令 | 结果 |
|---|---|---|
| 旧 CLI 文件 | `ls py/root.py` | 不存在（exit 2，无命中） |
| CLI 注册表 | `grep -n 'name = "root"' core/law/cli-registry.toml` | 无命中（exit 1） |
| 旧实现指纹 | `grep -rl 'TOOL = "root"' py/` | 无命中（exit 1，输出为空） |

设计文档亦明示：`toolkit/_pilot/root/SPEC.md` §5「旧入口 `py/sih.py` 与各设备 `py/*.py` 在本批不改一字」——
root 只有新入口 `toolkit/devices/root/src/root_resolver.py resolve|doctor`，无旧入口可对拍。
故 `cli_parity` 记「不适用」，不以旧/新对拍作毕业条件（R71.3 新设备条款）。

> 机器契约说明：`graduation.toml` 的 `cli_parity` 检查项仍保留，用于**有旧入口**的设备；
> 新设备豁免以本记录的显式 `no_old_entry` 证据为准，其余适用检查与负例不豁免。

## 4. 验收命令真跑（迁位后）

```bash
env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=toolkit/devices/root/src \
  python3 -m unittest discover -s toolkit/devices/root/tests -p test_root_resolver.py -v
```

读数：`Ran 9 tests in 0.215s` — `OK`，exit 0。

迁位原因导致的测试件路径硬编码已同步修正：`tests/test_root_resolver.py` 里的
`RESOLVER` 与临时仓安装路径改为按设备目录相对推导（`DEVICE_REL`），不再写死
`toolkit/_pilot/root/...`，迁位后仍绿。`src/root_resolver.py` 实现代码一字未动。

## 5. 负例执行记录（适用项）

| check | 负例探针 | 读数 |
|---|---|---|
| `four_piece_set` | 指向不存在设备目录，四件 `exists=false` | `rejected=true` |
| `acceptance_cmd_pass` | 真跑 `python3 -c 'raise SystemExit(1)'` | `exit=1`，`rejected=true` |
| `negative_coverage` | 构造缺 `four_piece_set` 负例的记录，过 `test_graduation.evaluate_check` | `error_codes=["negative_missing"]`，`rejected=true` |
| `no_symlink` | `TMPDIR` 临时 symlink 检测＋设备树扫描 | `detected=true`；设备树 `device_symlinks=[]` |
| `production_boundary` | `production_consumer=true`＋pilot 置于 `toolkit/devices` | `error_codes=["premature_production_placement","production_consumer_forbidden"]`，`rejected=true` |
| `cli_parity` | 不适用（见 §3） | `reason=not_applicable_no_old_entry` |

## 6. 迁位与偏离照实

- 迁位：`git mv toolkit/_pilot/root toolkit/devices/root`（只动索引，未提交、未 amend）。
- 同步改件（均在设备目录内）：`card.toml`（`stage=graduated`、路径改 `toolkit/devices/root`、
  `baseline` 跟 R68.2 冻结值）、`SPEC.md`（阶段与新设备条款说明、入口路径）、
  `tests/test_root_resolver.py`（路径硬编码改为设备相对推导）。
- 未改：`src/root_resolver.py` 实现与测试断言语义；`toolkit/shared/pathreg` 仍不在本批写面。
- 未触法源：全程未改 `core/law/**`，未跑 `py/gates.py` 全量门禁，未改钩子。
- 遗留（不阻塞本设备）：`drafts/root-compat.toml` 与 `root-design.md` 仍写 `toolkit/_pilot/root`
  （准备批草案件，不在本批写面），待后续批次随设计件统一更新。

## 7. 补记：P3 通道定型（R77.1-1，2026-12-08）

> 本节是**补记**，不改上文 R71.3 毕业判定的历史读数；只记录本设备之后承担的行为与
> 验收面的扩展（ZCode 更正三：设备行为超出原毕业面，本次补记）。

- **行为扩展**：本设备自 P3 起除四级根发现与只读 `doctor` 外，另承担两职——
  ①共享库 `pathreg` 的落位唯一告知（`PATHREG_SRC_REL`，本件唯一布局字面锚）；
  ②`resolve_paths(root)` 转发共享 `pathreg.Registry`（未知键 fail-closed）。
- **`production_consumer`**：由 `false` 改正为 `true`（生产代码经引导件的 `repo_root()`／
  `paths()`／`tool()` 消费本设备；此前 P2-04 期确实无生产消费者）。
- **验收面**（`card.toml` 的 `acceptance_cmd` 真跑，共 17 例）：
  `test_pathreg_source_is_the_single_announced_slot`／`test_resolve_paths_returns_logical_registry`／
  `test_resolve_paths_unknown_key_is_fail_closed`／`test_resolve_rel_rejects_escaping_paths`；
  另有 cwd 与模块不同根红、半套 marker 红、第二套 marker 组合红、env 相对／`..`／空白三例。
- **边界不变**：仍不拥有 CLI 路由、不写账、不建软链、不开 SQLite、不重解释保留环境变量；
  设备若需根解析只经引导件 API，不 import 本设备。
