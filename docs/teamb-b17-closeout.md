# B17 收口报告（2026-12-06）

## 结论

B17 负责的 6 个在飞文件已定型，隔离测试 **130/130 通过**；object64 当前 lint **PASS（80/80，0 error，1 条既有 warning）**。未提交、未合并、未推送、未跑 gates/signoff，未碰生产 `/Users/moc/.sih/`。

## 改动清单

- `py/governance_auth/provider.py`：provider 异常只回传异常类型，不泄露异常正文；补上 `timeout=None` 直调路径的脱敏；scope 不匹配回固定原因码 `PROVIDER_FAILURE: scope_mismatch`。
- `tools/decision_claim_golden_decode.py`：金标解码覆盖扩到 18 个主向量、16 个契约示例；DecisionClaim 契约示例与金标逐例绑定；缺失命名金标案例、缺失 `checkpoint_receipt` 均 fail-closed；文档计数同步。
- `runtime/tests/test_decision_claim_golden_decode.py`：新增命名案例缺失、组成员缺失负例，并扩展契约示例增删改名负例。
- `runtime/tests/test_governance_auth.py`：新增异常正文不进入决策、序列化结果与日志的检查；覆盖无超时路径及 scope 固定原因码。
- `runtime/tests/test_governance_integration_readiness.py`：零写入探针按解析后的真实路径断言，修复 macOS `/var`→`/private/var` 假红。
- `runtime/tests/test_page_ledger_e2e.py`：夹具时间改为相对当前 UTC，避免固定日期触发 48h 过期规则。

## object64 红基线定位

保留的 `schema-lint-object64-final` 是历史中间态红基线：object64/generate_bundle 更新后，manifest 的 member64 哈希与文件身份未同步重绑，累计 6 项不一致；不是本次 B17 六件引入。该问题已由 `672f6168` 修复并重绑，当前复算：member64 匹配、candidate manifest SHA 匹配、schema lint 全绿。B19 独占的 v009 六件本批未改。

## 测试读数

- 隔离命令：`env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=.:../py python3 -m unittest -v tests.test_governance_auth tests.test_decision_claim_golden_decode tests.test_governance_integration_readiness tests.test_page_ledger_e2e`
- 结果：`Ran 130 tests in 5.056s — OK`。
- object64 lint：`status=PASS, file_count=80, object_count=80, error_count=0, warning_count=1`。
- `git diff --check`：通过。

## 仍未绿清单

- B17 范围内：无。
- 历史红证据文件按令保留，红值不代表当前树状态。
- B19 六件仅做只读联测，不在本批验收或代签范围内。
