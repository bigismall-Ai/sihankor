# out-ledger-cutover-w10 —— master 补缺交付报告

> 席：W10（master 补缺）。分支 `law/ledger-cutover-w10-master-supplement`。
> 基线：master `78005f88`（已含 W2 `9c7024ed`、W3 `bb77f478`、W7 现算化 `6ac72317`）。
> 边界：只补 W1／W5／W4／W6；不合主仓、不 rebase、不 push、不签、不写 `signoffs.ndjson`、不改生产 `ledger/` 与 `~/.sih`。

---

## ① 为什么以 master 为底，只补四包

master `78005f88` 已经有本线 W2／W3 的正式版本和 W7 式签收考题现算化。若再整分支合入我方 W2／W3，会重复带入旧 W2，并有覆盖 master 诚实门与现算考题的风险。

因此本批只按序补四包：

1. W1 `9e25e725`：签收批准范围改点名名单制；
2. W5 `a81b81cc`：签收单页批即时收口；
3. W4 `4efad4e8`：索引连接复用、目录计数缓存、头提示；
4. W6 只取 `cf6e27d1` 这一笔：W6 分支自身还含旧 W2 祖先 `e8b46019`／`b2049284`，整分支 merge 会重复合 W2，故用 cherry-pick 精确取 W6 单笔。

机械对表确认：相对 `78005f88`，master 的 W2／W3 法源与实现文件 `py/page_ledger/{cli,migrate,policy,extverify}.py`、`core/law/{ledger-policy,gate-wiring}.toml` 以及 `runtime/tests/test_page_ledger_{gate,cutover}.py` 均为零 diff；`core/law/signoffs.ndjson` 与生产 `ledger/` 也为零 diff。

---

## ② 冲突与语义解法

共 3 轮冲突、4 个冲突文件（W1 2 个、W5 1 个、W6 1 个；W4 自动合并）。

| 冲突 | 解法 |
|---|---|
| W1 × master 现算化：`test_page_ledger_migrate_signoffs.py`、`test_page_ledger_signoff_pages.py` | 迁移考题采用 W1 的点名名单不变量；签收页考题恢复 W1 的空名单夹具与批准范围负例，同时把 master `6ac72317` 的「真账行数现算」断言重新保留。没有退回写死 260／279。 |
| W1 × W5：`migrate_signoffs.py` 相邻函数 | 同时保留 `_check_scope_against_ledger` 与 `close_legacy_batch`；迁移步序补回 W1 批准范围段和 W5 第 6 步整批收口。 |
| W4 × W5：`writer.py` | 自动合并成功；W4 连接／计数／头提示缓存与 W5 `batch_settlement_state` 并存。 |
| W4 × W6：`writer.py` | 采用 W8 已验的合流语义：W4 `_acquire_index`／`_register_index` 继续持有连接所有权；新增 `_invalidate_page_caches`、`_ensure_index_complete`、`_open_write_index -> (index, pooled)`；`_fast_head` 增加可复用 `file_count`，完整索引仍零重建。 |
| W5 考题 × W3 诚实门 | 采用 W9 的 `ensure_cutover` 前置：合成签收账先切正，再验 W5 的清单／pending 绿面；不削弱 W5 断言。 |
| W3 检查点考题 × cutover 自带封条 | `test_40_uncovered_and_index_stale_red` 改删最后一张业务检查点，保留 cutover 自己的封条，避免先制造「检查点祖先缺失」而遮蔽本考要验的两条红面。 |

---

## ③ W1 名单适配 279 行真账的证据

真账现算：`core/law/signoffs.ndjson` 共 **279 行**；名单 `approved_count=35`、`approved_through_line=260`。35 个点名指纹全部落在第 40–155 行，均未越过 260 水位线；260 行之后还有 19 行。

用真账在临时页根完整迁移（未碰生产页根）：

- `rows=279`、`imported=279`、`verify_reds=[]`；
- `user_confirmed` 页恰 **35**；
- 名单外机器代录 live 人签页 **39**，全部 `legacy_unverified`；
- 第 268 行 `human_signed / signer=ZCode` 实落 `legacy_unverified`，证明 260 之后新增行不会按形状自动获得用户批准；
- 考题只断言「读取行数＝真账现算行数」及名单不变量，不把 279 写死。

---

## ④ W4／W6／W5 守卫保留证据

- **W4**：`_COUNT_CACHE`／`_COUNT_HITS` 目录计数缓存、`_head_hints` 头提示、`_acquire_index`／`_register_index` 连接缓存均在；`Benchmark10k`（n=1000）平均单发 **0.95ms**。
- **W6 三写径**：`emit`、`emit_many`、`close_batch` 写前均过 `_ensure_index_complete`；索引缺席、少行、多行会先全量重建，坏页则拒写。
- **W5 直写径**：`migrate_signoffs.emit_signoff_page` 在既有 `_emit_lock` 内调用 `_open_write_index`，新建索引通过守卫后才登记 W4 缓存；`pooled=False` 才关闭连接。
- **考题**：`test_page_ledger_indexboot.py` 11 例覆盖删索引后 `emit`／`emit_many`／`close_batch`／`emit_signoff_page` 自愈、坏页拒写、完整索引零重建、W4 计数缓存失效与连接所有权；`test_page_ledger_signoff_batch.py` 10 例覆盖单页批、多批、幂等、撤单、迁移批、崩溃在途与 flock。

---

## ⑤ targeted 末 3–5 行

```text
env PYTHONPATH=py:runtime python3 -m unittest [11 个指定模块]
Ran 203 tests in 23.191s
OK

SIH_V2A_BENCH_N=1000 env PYTHONPATH=py:runtime python3 -m unittest runtime.tests.test_page_ledger_v2_write.Benchmark10k
Ran 1 test in 1.136s
OK
[bench] n=1000 平均单发=0.95ms 最慢=44.82ms 连写总耗时=0.9s
```

其中 master W3 的 `test_page_ledger_gate.py` 29 例全绿。

---

## ⑥ 生产页根只读 verify 红单

命令：`env PYTHONPATH=py python3 -m page_ledger.cli verify --root ledger --require-checkpoint`

结果仍为 `status=red`，恰两条：

1. `账本尚未切正：无 cutover 冻结水位线页（生产账仍是影子／空壳）`
2. `锚页 pg:1ad1a88522da9371c4c64ff8fe010a33267d8259349c5bf46d57f367d7af26cb（genesis，未被 cutover 接管）档案缺席（锚悬空）：ar:e0350737aee1cf3138892171e71b284bc4de69c56b2b6f4f197298150512c630`

`pages=2`、`checkpoints=1`、`cutover=null`、`superseded_anchors=[]`；生产 `ledger/` 未改一个字节。

---

## ⑦ lawcov 修前／修后缺包集合

| 时点 | 缺包集合 |
|---|---|
| 修前 master `78005f88` | `{9c7024ed: policy:core/law/ledger-policy.toml[policy_changed], bb77f478: policy:core/law/gate-wiring.toml[policy_changed]}` |
| 修后本分支 | **同集**；`red_commits=[9c7024ed, bb77f478]`、`uncovered=2` |

结论：W1／W4／W5／W6 **没有新增第三个缺包**。本批未签任何包，也未写 `core/law/signoffs.ndjson`。

---

## ⑧ 提交哈希

| 提交 | 内容 |
|---|---|
| `69485d7c` | W1 点名名单制入 master 补缺 |
| `d31035c0` | W5 签收单页批收口入 master 补缺 |
| `2af038af` | W4 写径维护入 master 补缺 |
| `c8eb8070` | W6 索引缺席自愈入 master 补缺 |
| `24e7cdaf` | 删业务检查点时保留 cutover 封条 |

功能集成终提交：`24e7cdaffa0d351a2b636f5f6236758c59ddf9c8`。本报告提交为分支最终 HEAD，最终回话给出。
