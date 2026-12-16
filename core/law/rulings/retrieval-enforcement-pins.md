# 检索族六条法条的执法钉（retrieval-enforcement-pins）

签发人：ZCode 监务编排（用户 2026-12-16「RET按你的建议走」授权）。

本件裁 `core/law/enforcement-registry.toml` 检索族 RET-01／RET-02／RET-04／RET-05／RET-06／RET-07 六行由 `pure_law` 转 `enforced` 所依据的行为钉与门面；照 `core/law/rulings/intent-family-enforcement-pins.md` 的惯例另开件，不回改任何已签正文。

## 一、为什么立

- `core/mathematical-model/retrieval.toml` 的 RET-01..08 在 2026-12-15 入册时仍全是 `pure_law`＋`upgrade_when = "test-appears"`；W30／W31／W37／W38／W39 之后检索实现与行为测试已在树（`test_w30_search_return_face.py`、`test_w31_websearch_return_face.py`、`test_w37_code_search_gaps.py`、`test_w38_webindex_render.py`、`test_w39_websearch_norm.py`），但这些测试文件不在 `core/law/gate-wiring.toml` 的「真机运行时」门 pin 里，登记册没有可挂的机核钉。
- `gate-wiring.toml` 是已签政策面，按现行授权不改它；改走「把行为钉追加到该门已在跑的既有 pin 文件」路线：W72 在 `tests/acceptance/runtime-sihruntime/test_mvp.py` 末尾新增独立测试类 `RetrievalPins`（13 例），`tests/acceptance/runtime-sihruntime/test_mvp.py` 本就在「真机运行时」门 pin 列表内（gate-wiring.toml 第 43 行）。
- 登记册法 `enforcement-registry-law`：status／enforcers／tests 变更必挂已签裁定——本件即该裁定。

## 二、六条的执法面（每条一句：这条法现在由哪道门的哪条行为钉执法）

- RET-01 检索单元闭形：真机运行时门 `RetrievalPins` 的 RET-01 两例（`test_ret01_search_unit_carries_closed_form_fields`／`test_ret01_symbol_search_unit_carries_closed_form_fields`）——search 与 symbol_search 命中行 `path`／`line_span`／`file_sha`／`sha` 齐，`file_sha == sha16(整文件文本)`，`sha == sha16(原行含缩进)`，`text`／`line_text` 对得上原文，`line_span` 闭区间含该行。
- RET-02 查询规范形幂等与退形：`test_ret02_canon_query_is_idempotent_and_folds_whitespace`／`test_ret02_search_declares_regex_and_literal_fallback`——`canon_query` 连跑两次相同并折叠空白；合法正则 `form=="regex", fallback is False`，非法正则 `form=="literal", fallback is True` 且仍按字面命中。
- RET-04 排序确定：`test_ret04_score_rows_tie_break_is_deterministic`／`test_ret04_devices_search_is_stable_on_same_tree`——`score_rows` 同分按 `url`／`title`／`snippet_sha16` 升序且与输入顺序无关；同一临时树两次 `search` 逐字节相同。
- RET-05 截断留痕：`test_ret05_search_truncation_leaves_trace`／`test_ret05_glob_paths_limit_leaves_trace`／`test_ret05_symbol_search_k_truncation_leaves_trace`——`search` 超 20 命中 `total>count`、`truncated is True`、`count==len(matches)`；`glob_paths` 的 `total`／`count`／`omitted`／`truncated` 齐；`symbol_search` `k=1` 时 `total>count`、`truncated is True`。
- RET-06 单元唯一：`test_ret06_search_keeps_one_unit_per_url`——假 transport 返回大小写／`utm_`／fragment 归一后相同的 URL，结果只留首次一条、`dropped_duplicates==2`。
- RET-07 索引可重渲：`test_ret07_render_index_is_idempotent_and_clean_volume_verifies`／`test_ret07_hand_edited_title_mismatches_render`／`test_ret07_volume_inside_repo_is_not_ok`——`render_index` 两次同 `render_sha16`，干净卷 `verify_index` `ok is True`，手改 `docs.title` 后 `ok is False`，卷落在仓内 `in_repo is True`／`ok is False`。

W72 读数：`env PYTHONDONTWRITEBYTECODE=1 SIH_DESK_PROJECT_DIR="$PWD" python3 /Users/moc/workspaces/SiAgent/experiments/rigs/r50-toolchain-construct/run_wake_test.py tests/acceptance/runtime-sihruntime/test_mvp.py` → `Ran 48 tests in 13.167s / OK`（旧 35 例无回归、新 13 例全部通过）；报告见 `experiments/rigs/r50-toolchain-construct/REPORT-zc-w72-retrieval-pins.md`。

## 三、登记册面改动

- RET-01／RET-02／RET-04／RET-05／RET-06／RET-07 六行：`status = "enforced"`；`tests = [{ type = "gate-selftest", ref = "tests/acceptance/runtime-sihruntime/test_mvp.py::RetrievalPins …", runned_by = "真机运行时" }]`；`watchers = ["执法登记", "真机运行时"]`；新挂 `ruling = "retrieval-enforcement-pins"`；`enforcers` 按实际顶层符号补齐（RET-02 加 `search_backends.py:canon_query`；RET-04 加 `devices.py:search`、`search_backends.py:score_rows`；RET-06 加 `search_backends.py:search`；RET-07 加 `webindex.py:render_index`／`verify_index`）。
- 同笔新增唯一测试文件改动：`tests/acceptance/runtime-sihruntime/test_mvp.py` 追加 `RetrievalPins`（+280 行、零删除），该文件是「真机运行时」门既有 pin；未改 `core/law/gate-wiring.toml`。

## 四、仍留缺口（不谎报 enforced）

- RET-03「命中须回指（命中匹配单元原文且段指纹按代理轮次入账）」：本轮只验了四元组指纹字段，**未证**账本逐命中回指与轮次入账；如实保留 `pure_law`＋`upgrade_when = "test-appears"`。
- RET-08「五口同形」：五口各自返回面有测试，但**无五口同信封总测试**；如实保留 `pure_law`＋`upgrade_when = "test-appears"`。

来源：用户 2026-12-16「RET按你的建议走」；R50-W72 报告 `experiments/rigs/r50-toolchain-construct/REPORT-zc-w72-retrieval-pins.md`；`core/law/enforcement-registry.toml` 检索族八行；`tests/acceptance/runtime-sihruntime/test_mvp.py::RetrievalPins`；`core/mathematical-model/retrieval.toml`。
