# 批75 完工报告（out-b75）——M Plan 用量余额查询接进跑批对账面

> **工单**：批75——M Plan 用量余额查询接进跑批对账面（用户令 2026-11-29「AB 同时开始」之 A 线）
> **施工**：主仓（照 b62/b63/b67 先例）；批前基线 HEAD `9595c2a`；**考场机零动作**（B 线 12 题精校准冒烟在跑，本批一件不碰）
> **红线**：`--no-verify` 带门禁红入仓（红形照实落台账，批前基线 22/27 红名单逐门同形）
> **一句话**：引擎跑批前后自动查一次 M Plan 余额并落 append-only 账（percent 当粗仪表）——跑批消耗与订阅额度不再人工看面板。

---

## 一、交付物（四件入仓＋一件机器本地）

| # | 件 | 落点 | 性质 |
|---|---|---|---|
| 1 | M Plan 余额查询件（查面＋落账面） | `py/plan_remains.py`（新，257 行） | 新件·**无 CLI**（册外无入口） |
| 2 | bench 真模型档接线（两路公共面） | `runtime/bench/cli.py`（改，＋26 行） | 纯工程接线 |
| 3 | 考题 12 例（工单 10 条考题落齐） | `runtime/tests/test_b75_plan_remains.py`（新，342 行） | 闸可杀 |
| 4 | AGENTS.md 机械重渲**一件**（唯一 diff ＝ py/ 60→61） | `AGENTS.md` | 生成物·走官方通道重渲 |
| 附 | 接入件补端点行（机器本地·不入 git） | `.sih/keys.toml` `[minimax]` 段**内模型子表** | 见 §七（段级键闭集） |

**零面**：零公式入册、零新增闭集值（除工单钦定的 phase∈{pre,post} 两值）、执法登记册零动、判卷零 LLM 不变、法源件（`core/law/`）零改、CLI 注册表零改。

---

## 二、接口与语义（照主编排实测，本批不另调研、不打其他探针）

- `GET https://www.minimaxi.com/v1/api/openplatform/coding_plan/remains`
- 头：`Authorization: Bearer <接入件 [minimax].api_key>` ＋ `Accept: application/json`
- 回包：`{"model_remains":[{"model_name":"general","current_interval_remaining_percent":99,
  "current_weekly_remaining_percent":19,"end_time":<ms>,"weekly_end_time":<ms>,...}],
  "base_resp":{"status_code":0}}`
- 官方语义（platform.minimaxi.com/docs/m-plan/usage-rules.md）：订阅 Key 与 MiniMax Code 同份额度；
  5h＋周双窗口独立刷新；percent 为整数（1% 分辨率）。

**本件读数口径**：取 `model_remains` 里 `model_name=="general"` 那条（无此名取第一条）；
两个 percent 须是 0..100 整数（官方 1% 分辨率，**当粗仪表用**，不拿它当精确计费账）；
窗口终点（毫秒时间戳）不在场则留空，不猜。

---

## 三、落账面（append-only JSONL）

- 落点：**本跑批 bench 根**的 `remains.ndjson`（`SIH_BENCH_ROOT` 缺省＝`generated/bench/`）。
- 一行＝`ts`（本地时区秒级，同成绩账形）／`phase`（闭集 `{pre,post}`）／`interval_pct`／`weekly_pct`／
  `interval_end`／`weekly_end`／`provider`。
- **只追加不改写旧行**；拿不到真读数＝**一行不落**（不造数）；phase 越闭集＝拒（fail-closed）。
- 接线点：`runtime/bench/cli.py::_cmd_run_real`——**两路真跑（`run_real_freeze_split`／`run_real_iterative`）
  的公共面**：开跑前 pre-query、收卷后 post-query。
- **零行为变化的情形**：provider 非 minimax、或接入件无端点行 ⇒ 不查不落（现状逐字节不变）；
  干跑档（零模型）不接；查余额全程 best-effort（网络失败／非 200／形态不合 ⇒ 读数 None ⇒ 跑批不受阻）。

---

## 四、考题（`runtime/tests/test_b75_plan_remains.py`，12 例全绿）

| 工单考题条 | 例 | 断的是什么（闸可杀） |
|---|---|---|
| ① 正例（http 回包 mock） | `test_01_good_payload_parses_reading` / `test_01b_request_carries_bearer_and_accept` | 合规回包读出读数（percent/终点/provider 逐字对上）；请求头形 Bearer＋Accept 不错 |
| ② 无 remains_url fail-closed | `test_02_missing_remains_url_means_no_query` / `test_02b_missing_api_key_means_no_query` | 缺端点行／缺钥匙 ⇒ 读数 None 且**一个请求都不发**（不查不造数） |
| ③ 网络失败 best-effort | `test_03_network_failure_is_none` | URLError ⇒ None（不抛不炸，跑批不受阻） |
| ④ 非 200 | `test_04_non_200_is_none` | 403 ⇒ None（不落账） |
| ⑤ 形态不符 | `test_05_malformed_payload_is_none` | 缺 model_remains／空表／base_resp 非 0／percent 非整数／percent 越界 ⇒ 四型全 None |
| ⑥ append-only 形制 | `test_06_append_only_and_row_shape` | 两行只追加不覆盖；行字段闭集恰＝ts＋phase＋读数五件 |
| ⑦ phase 两值闭集 | `test_07_phase_closed_set_and_no_reading_no_row` | 越值即拒（ValueError）；reading=None ⇒ 一行不落 |
| ⑧ 非 minimax 零行为变化 | `test_08_non_minimax_provider_is_noop` | 非 minimax provider 不落行（现状逐字节不变） |
| ⑨ bench 接线 | `test_09_bench_real_run_writes_pre_and_post` | **走真跑档 CLI 面**（跑批面替身，不烧额度）：pre/post 两行、阶段序正确 |
| ⑩ 接入件不因本行被拒载 | `test_10_live_access_still_loads` | 本机接入件带端点行时席装载器仍绿（段级键闭集不许越形） |

---

## 五、验证读数（pyenv 3.14.4 shims 前置；PATH 含 elan/cargo）

- **新考题**：12 例全绿。
- **真调用一次**（主编排那个端点，非另打探针）：`{"provider":"minimax","interval_pct":95,"weekly_pct":19,
  "interval_end":1795936993796,"weekly_end":1796025498979}`——真读数，非造数（走的是本机接入件真钥匙）。
- **全量 runtime 套件**：`Ran 2877 tests —— failures=12, errors=1, skipped=20`（709 秒）。
  **零新增红**，逐件对账：
  - 13 件红**全部**在 `py/known-reds.toml` 在册名册内（批61 基线 20 条中那 13 条测试面）；
  - 其中 9 件是批61 已登记面；另 4 件（`test_selfhost_bridge` 三件 ＋ `test_taskbook` 一件）**在
    批前基线 HEAD `9595c2a` 的干净 worktree 里复跑同形同因**（`git worktree add --detach /tmp/b75-head-wt 9595c2a`
    ＋ 四件单跑：门数 27≠24／23≠20、handbook 投影陈旧 inputs_sha）——**预存在，非本批引入**；
  - 本批新增测试件 `test_b75_plan_remains.py` **全绿**（12/12）。
- **门禁 27 道**：批前基线 **22/27**（红 5：核签／提交门／聊天口／执法登记／真机运行时）→ 收工 **22/27 逐门同形**
  （同红、同因、**同 detail 逐字**；自报门保持绿——AGENTS.md 重渲后新鲜度查过）。

### 门禁逐门对照（批前 `9595c2a` 基线 vs 收工）

| 门 | 批前 | 收工 | 同形？ |
|---|---|---|---|
| 核签 | 红（96/98 签核包） | 红（同） | ✅ |
| 提交门 | 红（钩子 45f5561 失效，须重产重签） | 红（同） | ✅ |
| 聊天口 | 红（115 checks，既有缺席面） | 红（同） | ✅ |
| 执法登记 | 红（三查②语义钉指向红门） | 红（同） | ✅ |
| 真机运行时 | 红（batch82 handbook 既有红） | 红（同） | ✅ |
| 其余 22 道 | 绿 | 绿 | ✅ |

---

## 六、红线逐条对表（两条**明示偏离**已如实落账，未藏）

| 红线 | 处置 | 说明 |
|---|---|---|
| 考场机零动作 | ✅ 守住 | 本批零跑批、零改题库、零碰 batch2 冻结面；余额面只在真模型档接线，未真跑一次批（不烧额度、不扰 B 冒烟） |
| AGENTS.md 零改动 | ⚠️ **明示偏离一件** | 新增 `py/plan_remains.py` ⇒ 地图段 py/ 件数 60→61 ⇒ 不重渲则**自报门（第十八道）新增红**（「AGENTS.md 陈旧或被手改」），与「22/27 逐门同形」直接冲突。处置：走仓内唯一合法通道 `python3 py/guide.py --agents` **机械重渲**（零手改、零叙述改、diff 恰一行数字）。先例照 b61 归并批与 b67（两批新增 py/ 件时同批重渲） |
| pyenv 3.14 | ✅ 守住 | 3.14.4（shims 前置；PATH 含 ~/.elan/bin、~/.cargo/bin） |
| `--no-verify` 带门禁红入仓 | ✅ 守住 | 本笔提交照 b62/b63/b67 先例带红入仓；红形照实落门禁台账（`core/law/gate-ledger.ndjson` 跑门行**不入提交**，照 b50-62 先例） |
| 登记册四态现算照常 | ✅ 守住 | 执法登记册四态零动（136/66/33/2），本批不新增法条、不改判据 |

---

## 七、施工途中实测发现：接入件的**段级键是闭集**（工单原写法撞上现行判据）

工单原话是「把 `.sih/keys.toml` 的 `[minimax]` **段**补上 `remains_url`」。实测（不是推测）：

```
$ python3 py/seats.py list
{"tool":"seats","status":"reject","detail":"接入件段 [minimax] 键 'remains_url' 越形
 （只许 ['vendor','protocol','base_url','api_key','default_model','model','files','auth_env','legacy_env']）"}

$ python3 py/chat_entry.py --selftest
seats.SeatsError: 接入件段 [minimax] 键 'remains_url' 越形（…）   ← 聊天口门由「115 项读数」变成崩溃
```

判据住 `core/law/seat-policy.toml` [segment].allowed_fields——**段键是闭集**，册外键＝整件拒载（fail-closed），
且连带坏掉 live 席位解析（chat/守卫/眼睛三面）。

**处置（两条同时）**：

1. **端点行落段内模型子表**（`[minimax.model."MiniMax-M3.1-Flash"]` 下一行）——模型子表是**开放键集**（值须字符串），
   席装载器照旧绿；本机接入件实测装载通过（考题⑩钉着）。
2. **代码两处都读**：段级 `remains_url` 优先，其次段内模型子表同名行——将来若裁定把段级闭集扩开，
   端点行收回段级即可，**代码零改动**。

**候办（不在本批）**：若工单原写法（段级）为准，须同批扩 `seat-policy` [segment].allowed_fields 并随裁定走法源——
本批是纯工程接线（零公式入册、执法登记册零动），故**未动任何法源件**。

---

## 八、遗留与候办

- 端点行落位（段级 vs 段内模型子表）候裁定（见 §七末）。
- 余额面只在**真模型档**接线；干跑档零模型不查；非 minimax provider 零行为变化。
- percent 是**粗仪表**（1% 分辨率）；「跑批消耗 ↔ 订阅额度」的精确对数若要做，另立册另立判据。
- 端点行在接入件里（机器本地·不入 git）——换机/克隆态＝缺行＝不查（返回 None，不造数），属预期。

---

## 九、收工回执

新 HEAD **`e3937a8`**（批前基线 `9595c2a`）＋新考题 **12 例**（工单 10 条考题）＋主仓回归**零新增红**读数：
门禁 **22/27**（＝批前基线 `9595c2a` 红名单逐门同形、同 detail 逐字；自报门绿）、
全量 runtime 套件 `2877 tests / 12 failed + 1 error / 20 skipped`（13 件红**全在** known-reds 在册名册内，
另 4 件经基线干净 worktree 复跑同形同因——预存在，非本批引入）。

**两处明示偏离**（详见 §六、§七）：① AGENTS.md 机械重渲一行数字（60→61）——不重渲则自报门新增红，
与「22/27 逐门同形」冲突；② 端点行落接入段**内模型子表**而非段级——段级键是闭集，
段级多一个键会整件拒载并崩聊天口门（实测）。
