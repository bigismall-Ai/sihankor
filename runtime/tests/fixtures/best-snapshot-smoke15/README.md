# smoke15 best 快照回归夹具

来源：考场机 `siinfer-si`，2026-12-01 `minimax-smoke15`，题目
`swerebench/sqlfluff__sqlfluff-1427`，长会话 `sce51c95849`。

- `run_tests.json`：该会话第一次 `run_tests` 的完整回执工件
  （源路径 `/srv/siagent/bench/b2-run/minimax-smoke15/lane0/sessions/.sessions/sce51c95849/artifacts/57e7ccb7cb774c70.json`）。
- `patch.diff`：该轮最终真实补丁
  （源路径 `/srv/siagent/bench/b2-run/minimax-smoke15/lane0/patches/swerebench__sqlfluff__sqlfluff-1427.diff`）。

两件均逐字节取回，未改写。sha256：

```text
57e7ccb7cb774c70033bf829edbde88a6e0663ebf663f9f04d12df7c53b7028b  run_tests.json
fa86914ebb4f35fe5c64afdaf8340bc17472834b943cc50b1a205534535f20a1  patch.diff
```

用途：钉住 `[convergence].w_min = 0` 时 best 快照仍须存档、落账并供 park
重开继承的回归。
