# T1 签核三处修补施工报告（law/fix-signoff-mandate）

## 一、前因后果（给不看前情的人）

- **为什么开始**：2026-12-03 用户就代签与政策信号面提出三条口径并拍板：①政策信号只覆盖 `*-policy.toml`、`signoff-policy.toml`、`gate-wiring.toml` 三类文件；②`context-kinds.toml` 批78 注记里的 `CONV-07` 撞义与本批同批改掉；③三件事攒一批，只换一次政策版本。
- **本批干的三件**：
  1. `delegated_signed` 事件体补顶层 `mandate_id`（取自 `--delegate` 的 `m:…`），历史无该字段的行显式豁免为 legacy、不追改；
  2. 核签政策新增 `policy_changed` 信号与同名变更种类，分类面只认三类政策文件，落 D1（方向类、要人签）；
  3. `core/law/context-kinds.toml` 批78 注记的 `CONV-07` 指代改为「相判定（无独立编号）」，并注明「CONV-07 已被会话收敛册占用」。
- **结果**：三件全绿；政策版本由 `sp:cb78d8d5d6200eb1` 换成 `sp:e3240e0400656796`（只换一次）；本批政策包 `ph:691a8a82f0b7653e` 已按用户 2026-12-03 人令代录、由 `moc` 签名落账。

## 二、三件改动明细

### ① 代签事件补 `mandate_id`

- `py/signoff.py`：`DELEGATED_BASE_KEYS`／`DELEGATED_EVENT_KEYS` 加 `mandate_id`；`delegated_sign()` 落事件时写顶层 `"mandate_id": mandate_id`。
- `check()`：新行要求 `mandate_id == mandate.id`；无该字段的历史行按 `LEGACY_DELEGATED_*_KEYS` 显式豁免，计入 `delegated_legacy` 统计并保留 `mandate` 字典原样。
- 生产台账实测：`delegated_signed=3`、`delegated_legacy=3`（三条历史行全部豁免，零改旧行）。
- 夹具：+2（历史无字段行豁免并可注 legacy；`mandate_id` 与 `mandate.id` 不符即红）。

### ② 「政策变更」信号

- `core/law/signoff-policy.toml`：`[signals]`／`[change_kinds]` 各加 `policy_changed`；D0 all_absent、D1 any_present、E1/E2 all_absent 同步覆盖；`DIRECTION_SIGNALS` 扩入 `policy_changed`（内容类证据档必须声明其缺席，机器不替人挡方向）。
- `py/signoff.py`：新增 `policy_face()`（只扫 `core/law/*-policy.toml` 与 `core/law/gate-wiring.toml`）与 `_is_policy_path()` 守卫；`repo_snapshot()` 带 `policies` 面；`compute_signals()` 对政策面逐文件比 sha，产出 `policy:<路径>` 变更项。
- 夹具：+3（改 `signoff-policy.toml` 一字 → D1/packet；改 `gate-wiring.toml` → D1；塞入 `terms.toml` 等非三类路径不触发、仍走 D0）。

### ③ `context-kinds.toml` 注释撞义

- 批78 注记三处 `CONV-07` 改为「相判定（无独立编号）」，`[progress_mirror].note` 同步并注明「CONV-07 已被会话收敛册占用；数学册 session-convergence.toml 是收敛率条目，非同一条」。仅注释级改动，零值变更。

## 三、政策版本与修订链

- 旧版：`sp:cb78d8d5d6200eb1`（代签授权生产事故补丁版）。
- 新版：`sp:e3240e0400656796`。
- `signoff-policy.toml` 末尾已登记 `[[superseded]]`（fingerprint `sp:cb78…`，沿用六件套＋neighbors 冻结闭集），存量 245 条事件、148 包零追改。
- 本批签核包：`ph:691a8a82f0b7653e`（D1/packet，含 signoff-policy 整件 sha 变更与 context-kinds 同批注记），`human_signed` 已由 `moc` 落账；签法严格照用户 2026-12-03 人令代录。

## 四、验收读数（真实粘贴）

```
$ env PYTHONPATH=py python3 py/signoff.py check
  141/141 项通过
  {"status":"ok", ... "policy_version":"sp:e3240e0400656796",
   "delegated_signed":3, "delegated_legacy":3, "packets":148,
   "superseded_chain":[..., "sp:cb78d8d5d6200eb1"]}

$ env PYTHONPATH=py python3 py/ruling.py check
  裁定 85 件，格式与引用全绿
  {"tool":"ruling","status":"ok","detail":{"rulings":85}}

$ python3 runtime/bin/sih handbook --check
  一致：docs/HANDBOOK.md
  exit=0
```

`py/gates.py` 最终读数（干净 HEAD）：**26/28 绿**，红门两条均为既有基线：

| 红门 | 本批是否引入 | 说明 |
|---|---|---|
| 聊天口 | 否 | `tower_onnx` 模型件不在盘（环境缺件，P0.5 起同红）。 |
| 执法登记 | 否 | 门禁台账是跨工作树共享的 SQLite 流，最新行来自别的在制工作树（commit `7eb38d4…` ≠ 本树 HEAD）；本树干净 HEAD 重跑仍会被共享台账的并发行压住。 |

自报门曾在首次最终跑时红一次：新增 `REPORT-t1-signoff.md` 进仓根文件清单，`AGENTS.md` 生成物随之陈旧；已 `python3 py/guide.py --agents` 重渲并单独提交，复跑转绿。

补充一条环境事实：本工作树初始没有 Lean 构建产物，`convergence` 证书首次跑红（`#print axioms` 解析不到定理），把 `lean/analysis/.lake/packages` 指到共享缓存并 `lake build` 后证书门转绿（7 张证书 7 绿）；这不是本批代码改动导致的。

## 五、提交

1. `1c34415 feat(signoff): T1 三处修补——代签补 mandate_id＋政策变更信号＋CONV-07 注释撞义`
   （`py/signoff.py`、`core/law/signoff-policy.toml`、`core/law/context-kinds.toml`、`generated/model/enforcement-candidates.tsv`）
2. `b0dadba sign: T1 政策包落签（ph:691a8a82f0b7653e，签名人 moc；用户 2026-12-03 批准）`
   （签核包、`core/law/signoffs.ndjson`、`docs/HANDBOOK.md`）
3. `7f4070c docs: T1 签核三处修补收工报告`
4. `eb094f5 chore: AGENTS 随 T1 报告重渲（仓根文件清单加 REPORT-t1-signoff.md）`
5. 本报告最终读数补记单独提交。

未 merge、未 close；后续由主编排按 `--base master` 收口。
