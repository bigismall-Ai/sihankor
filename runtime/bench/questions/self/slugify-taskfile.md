# 自命题题面快照：给工具库加 slugify ＋三测试

> 出处：live-runs 四代（gen1-live2／gen2-attempt2／gen3-attempt3／gen4-closed——
> 归档在 experiments/live-runs-archive/）。三代测试全会话内真绿；三代终态皆
> task.failed（格式/预算/落点）。

## 题面

给工具库加一个 `slugify` 函数（中文标题 → URL 安全的英文拼音 slug）＋三个单元测试。

- 放在工具库包里（`toolkit/slugify.py`），函数名即 API 名。
- 语义：文本先 NFKC 归一；汉字转无声调拼音（小写，ü→v），非汉字原样保留；
  非字母数字折叠成连字符；去掉首尾连字符；无可保留字符时返回空串。
- 测试三个用例：纯中文标题转拼音 slug；中英混排（英文保留并小写、数字保留、
  标点折叠成连字符）；标点折叠且空白输入返回空串。

## 验收

- `slugify("中文标题") == "zhong-wen-biao-ti"`
- `slugify("Python 3.12 发布了！") == "python-3-12-fa-bu-le"`
- `slugify("Hello, World! -- 中文") == "hello-world-zhong-wen"`
- `slugify("   ") == ""`
- `python -m pytest tests/test_slugify.py -q` 全绿。
