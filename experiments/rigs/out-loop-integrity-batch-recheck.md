# AGT-18 批内复核——基线红记录（law/loop-integrity）

- 批次：loop-integrity 最小批（工单封口对表从「只验批首」补到「步循环内每步开工前复核」）
- worktree：`sihankor-wt-loop-integrity`（分支 `law/loop-integrity`）
- 日期：2026-12-02

## 一、要修什么

`runtime/sihruntime/engine.py` 的 `advance()` 只在**批次开头**（循环外）调一次
`_check_workorder_batch`（→ `gateway.check_workorder` 三道对表，Reject 即
`workorder.voided`＋`task.failed`）。同一 advance 批内、第一步之后工单件被篡改，
后续步骤照跑，要等**步骤耗尽走收工口**才被 AGT-19 拦下——死因记错（AGT-19 而非
AGT-18），且被篡改考题下的第二步已经真跑了。

## 二、新增测试（先红）

文件：`runtime/tests/test_workorder.py`，新类 `BatchMidAdvanceRecheck`。

- `test_tamper_after_first_step_blocks_before_next_step`：两步只读工具步
  （read_file 探针）最小计划＋工单件（wo_ref）；第一步真跑完后（真实调用链内，
  包一层 `_run_tool_step` 后置钩子）在同一批内重写工单件——json.loads 后
  **显式改一个非判据字段**（`kappa_at_seal` +0.1，不碰 accept_cmds）再
  json.dumps，考题变了没重封；改动不依赖任何字符串在文中的位置。断言：
  `workorder.voided` 落账且在第一步收尾之后（批内）；
  `task.failed` 死因 `AGT-18`；第二步**没有** step.finished、没有 tool.invoked；
  `exec.audited` 恰一条（fold 见 done=failed 即停，不死循环）。
  （审阅修订注：基线红当时录的是等价的字符串替换变体
  `"true"`→`"trxe"`；经审阅指出过脆，已改为现行的显式字段篡改面，
  基线红的结论不受影响——封口哈希盖全包线，改任意一字即对不上。）
- `test_no_workorder_session_unaffected`：同夹具无工单（旧 str 任务白名单豁免）
  两步照跑完 completed，账上无工单事件——旧臂行为不变。

## 三、基线红（实现前）

命令（仓内现成 python3.12；系统 python3 是 3.9 不用）：

```
cd runtime && ~/.local/share/uv/python/cpython-3.12-macos-aarch64-none/bin/python3.12 \
  -m unittest discover -s tests -p "test_workorder.py" -k BatchMidAdvanceRecheck -v
```

关键输出（原样摘录）：

```
test_no_workorder_session_unaffected ... ok
test_tamper_after_first_step_blocks_before_next_step ... FAIL
======================================================================
FAIL: test_tamper_after_first_step_blocks_before_next_step
----------------------------------------------------------------------
AssertionError: 'workorder.voided' not found in ['session.opened', 'workorder.sealed',
'tool.invoked', 'tool.returned', 'step.finished', 'tool.invoked', 'tool.returned',
'step.finished', 'task.failed', 'exec.audited'] : 批内篡改必须落 workorder.voided

Ran 2 tests in 0.250s
FAILED (failures=1)
```

红因解读：账面事件序显示 **probe1 与 probe2 两步都真跑了**（两组
tool.invoked／step.finished），全程无 `workorder.voided`，`task.failed` 是收工口
落的（AGT-19 无判卷 pass）——即「批内篡改不被 AGT-18 阻断，第二步照跑」的旧病，
正是本批要修的。

## 四、修后

见本批改动（分支 `law/loop-integrity`，**未提交**——原因见第五节）：`advance`
步循环体开头复用 `_check_workorder_batch`（不新造检查器/事件/字段/阈值；
done／voided／无工单会话由该件自身早退跳过；失败后下一轮头 fold 见
done=failed 走既有终局路径收口）。修后两组用例全绿；`test_workorder.py`／
`test_task_validity.py`／`test_event_closure.py`／`test_finish_rule_matrix.py`
四件回归全绿。

## 五、GRA-14 提交门红＝既存基线红（与本批无关，已核实）

git commit 被 pre-commit 钩子（GRA-14 签核门，`py/hooks/pre-commit`）拦下。
核实结论（同用仓内 py3.12，只读面，未放宽未绕过）：

- **master（主仓检出 7608fce，即本分支基点）上跑同一 `signoff.py check`**：
  RC=1、status=reject、夹具 96/98、资产漂移 5 项（A1–A5，全是
  `runtime/agents/*.toml`——本批未触碰的文件；政策件注记自述「签核包与签名
  待人重产重签」，系批 68／批⑳乙／b58 遗留的人签形）。
- **本批改动在盘上跑同一检查**：输出与 master **逐字节相同**
  （附件 `experiments/rigs/_sigcheck-master.json` 与 `_sigcheck-batch.json`
  byte-identical）——本批零新增红。
- 钩子解释：`py/hooks/pre-commit` 六道闸全部用**裸 `python3`**（第 16 行起
  `env PYTHONPATH=py python3 py/signoff.py check` 等），仓内不钉解释器——
  依赖提交环境 PATH 上的 python3 ≥3.11（signoff.py 等 `import tomllib`）。
  本会话沙箱 PATH 上只有系统 `/usr/bin/python3`（3.9.6，无 tomllib），钩子
  第一道闸即 ImportError 崩；把 py3.12 放上 PATH 后第一道闸能跑，但如上所述
  exit 1（既存红）。即：换环境修正只能让闸跑起来，闸本身在 master 基线上
  就是红的——提交按既有基线流程待人处置，本批不自行落 commit。

## 六、本批改动清单（待审）

- `runtime/sihruntime/engine.py`：advance 步循环体开头 +6 行（批内复核）。
- `runtime/tests/test_workorder.py`：+141 行（BatchMidAdvanceRecheck 两用例）。
- `experiments/rigs/out-loop-integrity-batch-recheck.md`（本件）＋两份签核门
  核实附件 JSON。

回归读数（py3.12，命令见上）：test_workorder 23 绿／test_task_validity 37 绿／
test_event_closure 7 绿／test_finish_rule_matrix 8 绿；另 targeted：
test_accept_retry_loop 22 绿／test_mvp 35 绿。
