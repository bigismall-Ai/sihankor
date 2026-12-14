# 非 Python 旧位改指收口与核签切换三缺陷修复（nonpython-oldpath-repoint-close）

签发人：moc（用户 2026-12-13「后面都是你代签就好了」授权 ZCode 代签，ZCode 代跑）。

## 一、为什么改

- 前一件裁定 nonpython-oldpath-repoint 的第③处（`engine/runtime/config/tasks.toml` 第 92 行 `render_cmds` 旧位）当时未落地：改该行即改资产 A4 整件绑的文件 sha，旧台账面判「A4 签后目标已变」、提交闸拦。
- 账本切换（旧台账→页账）后核签设备三处缺陷：①页账面检查仍强制 `page_face=False`，资产面读旧账，页账签不认；②页账形态「最新人签」按页库迭代序（页文件名哈希序）取末，不按页 `ts`，晚签会被早签盖过；③旧面红线四把切换后新产／重产的包也当「老包无签」红。
- 本批：三缺陷修在 signoff 设备；A4 新包在页账面已由 ZCode 代签（用户 2026-12-13「后面都是你代签就好了」授权），故第 92 行随本批落地。

## 二、逐处改前改后与读数

- ① `_check_from_pages` 调 `check_assets` 不再强塞 `page_face=False`：页账面资产面改读页签线。读数：签落页后资产面报 `signed`；签后再改件报 `drift`（新增回归件 8/8；改前同一批 8 例全红）。
- ② 页账形态 `_latest_asset_signatures` 按页 `ts` 取最晚，同 `ts` 按 `page_id` 降序，被撤页不计。读数：探针故意让页 ID 哈希序与时间序相反——旧法取到早签（红），新法取晚签。
- ③ 旧面红线四只审封存时点已在包仓的包：封存点＝最后一笔动 `records/ledger/signoffs-legacy/signoffs.ndjson` 的提交（现 `4070f781`），按该路径在封存树里的包身份比对；封存树无此路径／git 定不出＝行为同改前（从重）。页账体检面的无签红线不适用此豁免，原样保留。
- ④ 旧面资产现盘口径按封存树取：A4 封存签 `ph:0f98de388e617a1b` 对封存树 `engine/runtime/config/tasks.toml`（sha `ca9e2ed5…`），现盘 `75cc1265…` 属切换后改指；于是旧面 A4＝已签（非漂移），切换后重产包 `ph:22b6c8cd345de2c0` 不触发旧面红线四。
- ⑤ `engine/runtime/config/tasks.toml` 第 92 行：`render_cmds` 旧位两条改现入口 `python3 sih guide --agents`、`python3 sih handbook`；文件 sha `ca9e2ed5…`→`75cc1265…`，与 A4 页账新包 `change_detail` 的 `file_sha256` 一致。A4 页账人签页 2026-12-14T12:16:38Z（by=moc，ZCode 代签；同日 11:58:03Z 的首签因包未入仓已于 12:13:35Z 撤回，监督账 R671–R672）。
- 总验（共享验证克隆检出本笔代码＋配置）：旧面 `sih signoff check` 151/151（资产 6 已签／漂移 0）；`runtime-tests` signoff 设备面 5 件 29 例 0 失；page-ledger 设备面 33 件 664 例 0 失；`handbook --check` 一致；`hardcoding-guard` block 态 `growth={}`／`class_growth={}`。
- ZCode 签前亲验（集成树经页账正门只读真实页账）：新版页账体检 151/151、0 红，资产 6 已签／漂移 0——A2 取 `ph:c07374ad7a90b21e`、A4 取 `ph:22b6c8cd345de2c0`、A5 取 `ph:d113212c6f54f1a7`，皆是时间上最晚那张。

## 三、影响面与不在本件范围

- 影响面：`toolkit/devices/signoff/src/signoff.py`（三缺陷＋封存口径）、`toolkit/devices/signoff/tests/contracts/test_w8_signoff_closeout.py`（回归面）、`engine/runtime/config/tasks.toml`（第 92 行）、`generated/handbook/HANDBOOK.md`（随改重渲：手册按旧台账面「现盘 vs 旧签」自有口径把 A4 记「漂移」，与核签旧面按封存点审计的口径并列，两者如实投影不互相改写）、本件。
- 不在本件范围：页账红线强度不动；A4 页账人签不由本批产出（既有）；生产页根不读不写；旧台账不新增任何签；手册生成器（`engine/runtime/sihruntime/handbook.py`）的资产面与已签法条面仍读封存旧账——须随后改读页账（后迁移项）；`core/law/taskbook-policy.toml` 第 558、630 行两处旧位不在本件（候位置串口径裁定）。

## 四、如实记

- 起草出自本单（R40-W8-signoff），ZCode 签前逐条复核：订正两处笔误（授权出处、A4 人签页时刻），补记签前亲验读数。银标口径：读数与起草者一致，非与用户逐条核过。
- 新增回归面改前 8 例全红（3 例断言红、5 例因注入点尚不存在报错——同一事实的两种红），改后 8 例全绿；克隆实跑。
- 出处：封存提交 `4070f781`（`git log --oneline -1 -- records/ledger/signoffs-legacy/signoffs.ndjson`）；A4 旧包 `records/signoff/packets/assert-A4-archive-rendercmds.json`（`ph:0f98de388e617a1b`）；A4 新包 `records/signoff/packets/assert-A4.json`（`ph:22b6c8cd345de2c0`，`change_detail` `file_sha256=75cc1265…`）；`core/law/assets.toml` A4 行；`core/paths.toml` 键 `signoffs`。
- 手册读数如实：`generated/handbook/HANDBOOK.md` 资产面记 A4「漂移」，与核签旧面按封存点审计的结论并存（口径不同），本件不改写任何一方。

来源：本单（ZCode 发 R40-W8-signoff）起草，设备实跑读数对表；前一件 nonpython-oldpath-repoint 第③处由本件收口。
