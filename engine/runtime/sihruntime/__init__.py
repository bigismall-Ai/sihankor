"""sih 运行时——多代理改代码最小切片（MVP）。

对外接口冻结版见 runtime/API.md；改接口须同步升 RUNTIME_API 并通知实验侧。
RUNTIME_API 2（工单批，AGT-17~20）：create(workorder=…)／sih run --workorder 与
工单三事件（workorder.sealed／voided、batch.judged）为**增量**面——不碰工单的
旧调用行为逐字节不变（旧 str 任务改走显式白名单，见 API.md §七）。
"""
RUNTIME_API = 2
__version__ = "0.2.1"
