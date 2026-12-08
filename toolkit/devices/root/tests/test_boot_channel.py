"""通道（boot）用例：待路 B 门面接装（更正一，ZCode 2026-12-08）。

本文件原在测试进程里 `sys.path.insert` 设备 src 再 `import boot`，属「测试自己改
导入路径、另写一套找根」，已删。通道接入的回归将由路 B 的 `desk` 门面＋runner
在导入环境由 runner 给的形态下重建（P3-TESTKIT 同批）。

在门面到位前，本文件不跑用例；root 设备自身的根解析负例仍由
`test_root_resolver.py` 覆盖（导入环境由跑测试命令给，零数层级、零 sys.path）。
"""
