# 工具库（toolkit）——自命题靶场的起始工作区。

这一版**还没有** slugify 函数——题面要求补一个并附三个单元测试。

现有约定：

- 工具函数放在 `toolkit/` 包里，函数名即 API 名。
- 测试放在 `tests/`，用 pytest 跑（`python -m pytest tests -q`）。
- slugify 的语义：中文标题 → URL 安全的英文拼音 slug（无声调、小写、连字符分隔）。
