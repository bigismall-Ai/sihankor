# B25 生产 `.sih` 路径写入护栏（2026-12-06）

## 为什么补这道护栏

本轮integration 会新增和调整不少 runtime／schema-bundle 用例。考题一旦误写真实目录，轻则污染本机数据，重则让后续验收读到错误状态。B25 把“用例不得写 `/Users/moc/.sih` 或未隔离的 `~/.sih`”变成一道可重复执行的机械检查；它只读扫源码，不代替各用例自身的功能断言。

## 扫描范围与判红

- 扫 `runtime/tests/**/*.py`。
- 扫仓根 `schema-bundle/tests/**/*.py`（若存在），以及 `evidence/**/schema-bundle/**/tests/**/*.py`；当前 v009 等 schema-bundle 用例均被覆盖。
- 用 AST 看真实写调用：`Path.mkdir/write_text/write_bytes/touch/unlink`、`open(..., "w"/"a"/"x"/"+")`、`os.makedirs/remove/rename`、`shutil.copy/copytree/move/rmtree` 等；明显的 shell 重定向或 `tee/touch/cp/mv/rm` 落向生产路径也判红。
- 简单别名、`Path(...)`、`os.path.join`、f-string 会做有限静态求值，避免把生产路径藏进变量后漏报。

## 允许与豁免

- 注释、文档字符串、普通字符串常量、只读调用（如 `exists/read_text`）不判红。
- `TemporaryDirectory/mkdtemp/tmp_path` 等显式临时夹具本就落在隔离目录，不判红。
- `mock.patch.dict(os.environ, {"HOME": ...})`、`mock.patch("pathlib.Path.home", ...)`、临时 `HOME` 赋值或 `monkeypatch.setenv` 构成的显式 HOME 隔离不判红；绝对 `/Users/moc/.sih` 不因 HOME 隔离而放行。
- 确需保留的单个负例可在同一行写 `# b25-allow-production-write: 理由`。标记只认 tokenize 出来的真注释，且只作用于该行。

## 自测与验证

`runtime/tests/test_b25_no_production_path_writes.py` 含 7 道用例：全仓扫描、真实写调用反例、字符串／只读正例、临时与 HOME 隔离正例、未隔离 HOME／shell 反例、别名／f-string 反例、行级注释豁免反例。

在共享锁 `experiments/rigs/redesign-2026-12-05/fix-tmp/teamb-test.lock` 下持锁、单进程串行执行，环境含 `PYTHONDONTWRITEBYTECODE=1`；结束已 `rmdir`。

```text
cd runtime
env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=.:../py python3 -m unittest -v tests.test_b25_no_production_path_writes
Ran 7 tests — OK
```

## 边界

只新增本页与上述测试；未改生产代码、wave4/Team A 树或 tasks/progress；未碰 `/Users/moc/.sih/`，未跑 gates/signoff，未提交、合并、推送或代签。
