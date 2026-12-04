# 新工作树的 Lean／mathlib 环境：`env_missing` 不等于「mathlib 没装」

一句话：**每个新工作树要各自装配一次共享缓存**。主检出的
`lean/analysis/.lake/packages` 是指向仓外共享缓存的软链，新工作树默认没有；
证书门于是把 2 张分析档证书记成 `env_missing`。跑一次装配脚本（约 19 秒）即恢复 13/13 绿。
**这不改任何门判据**——`env_missing` 仍如实记「没验」，不转绿、不当证明失败。

## 症状

在新工作树里跑证书门：

```bash
python3 py/certificates.py
```

看到：

```
证书 13 张（公理 8＋公式级 5），11 绿；红因：环境缺件 2／……
[FAIL] CONV-07 ... 'detail': '环境缺件：mathlib 包未装配（lean/analysis/.lake/packages/mathlib 不在；未验，非证明失败）'
[FAIL] CONV-01 ... 同上
```

主检出同一命令是 13/13 绿。差别只在工作树有没有装配共享缓存，
不是 mathlib 坏了，也不是证明失败。

## 修法（约 19 秒，命中缓存时 0 次联网）

在**该工作树根**跑：

```bash
bash experiments/rigs/mathlib_cache/setup_shared_cache.sh --worktree "$PWD" --verify
```

- 必须用 `bash`（用 `sh` 调用会在开头直接报错退出，不会半跑）。
- 脚本幂等：已装配则约 0.03 秒返回；`--verify` 会顺手 `lake build` 一次（实测 14–19 秒）。
- 缓存住仓外（`~/.cache/sihankor/lean/mathlib/…` 或 `--shared` 指定处），
  每个工作树只留软链与几 MB 本地构建产物；7.2 GB 全仓只留一份。
- 冷机首装才需要约 50 分钟／6.8 GB，见 `lean/analysis/CI.md` §一。

装完复验：

```bash
python3 py/certificates.py     # 预期：13 张全绿，环境缺件 0
```

## 为什么门不自动装配

证书门只判「有证必绿」，不替人改环境。`env_missing` 是「没验」的如实标记
（与 `check_failed` 分列），自动装缓存会把「环境没准备好」静默变成「跑过了」——
那是另一种假绿。装配是开工动作，不是门的职责（门判据一字不动）。

## 记在哪

- `py/certificates.py` 头注「环境探针」段有同样一句提醒与指针。
- 冷热机完整接法、下载量、失败重试：`lean/analysis/CI.md`。
- 缓存脚本与验收：`experiments/rigs/mathlib_cache/`（README／ACCEPTANCE）。
