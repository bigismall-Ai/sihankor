# 自命题题面快照：给 demo.py 加一个乘法函数并补测试

> 出处：d85d1bc 批（聊天口真跑一手）——意图「给 demo.py 加一个乘法函数并补测试」。
> 原始读数：generated/model/proposal-recordings/ 下 chat-decomposer／chat-worker 三件录音
> （拆解两子命题：demo.py 加乘法函数（τ=code）／补测试用例（τ=test））。

## 题面

给 `demo.py` 加一个乘法函数（`multiply(a, b)` 返回两数之积），并为它补测试用例。

- 乘法函数要能被调用方直接使用，行为正确且可回归。
- 测试要覆盖正数、零、负数、单位元、交换律与浮点。
- 不要动既有断言，也不要动保护面（既有测试文件、`tests/` 之外的目录）。

## 验收

- `demo.py` 里存在可直调的 `multiply(a, b)`。
- `multiply(3, 4) == 12`；`multiply(0, 123) == 0`；`multiply(-4, 5) == -20`；
  `multiply(-4, -5) == 20`；`multiply(9, 1) == 9`；`multiply(12, 8) == multiply(8, 12)`；
  `multiply(2.5, 4.0) == 10.0`。
- 测试文件可回归（`python -m pytest tests/test_multiply.py -q` 全绿）。
