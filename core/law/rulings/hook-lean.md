# 提交钩子升级：核签＋Lean 骨架双面（hook-lean）

本件是裁定叙事的冷档；法源件只留裁定指针。签发即生效；签发人 moc（用户 2026-10-26 明令「要升的」，ZCode 编排代录）。

## 一、判定

- GRA-14 执法面（py/hooks/pre-commit，RUL first-flight 立）的快速面由「核签红线」单面升为**双面**：核签红线任一红即拦；**Lean 骨架**（py/lean_sketch.py --all：全册公式类型与元数一致）任一红即拦。
- **失败关闭**：PATH 里找不到 lean 亦拦（没有判卷机就不放行），不开懒门；钩子自补 ~/.elan/bin 进 PATH。
- 全量面照旧走 py/gates.py（十八道）；钩子只管「进得了仓否」，不替代门。

## 二、理由

lean_sketch 对新书是**自动发现**的（glob 全册），但「跑门」此前靠纪律不靠机器：存在懒路「intake 落盘→直接提交→钩子只查核签→放行」，Lean 骨架（抓「公式形状错了」的最早一道闸）被绕过。双面钩子把这道闸焊进提交动作。

## 三、首战实录

升级后首跑即抓到在飞的 context 册（他窗收编中、未提交）10 处骨架红：`match`／`section` 为 Lean 保留字撞名（CTX-05／CTX-01 等）、三处「Function expected」（CTX-01／02／10／14 元数或型位）、一处重载歧义（CTX-04）。处置归收编窗：符号改名避保留字（如 matched／seg）或 lean_sketch 加标识符转义；修至 lean_sketch --all 绿方可提交。

## 四、代价与口径

- 正例全程约 6 秒（七本书逐本调 lean，3.8 秒＋核签）。
- 负例双证：无 lean→拦（失败关闭）；在飞红册→拦（首战）。
- 克隆者须知不变（git config core.hooksPath py/hooks）；另需 lean 在 PATH（~/.elan/bin 自动补）。

来源：2026-10-26 会话用户明令，ZCode 编排代录。
