# REPORT — T2 证书环境与挂门（含追加：公式级证书支持核心档）

一句话结论：**分析档证书「缺包」不再冒充「证明失败」——缺包记 `env_missing` 且写明缺 mathlib 包；
包装了才真编译。红因分类与提示已分开，证书门仍 7/7 绿，负例真跑过并已恢复原状。**
追加项也完成：公式级证书现在两档都收（核心档零依赖、分析档可引 mathlib），档位与公理证书
共用同一判法，核心档 import Mathlib 机械扫红。

## 一、为什么开始

- 起点：分析档证书（CONV-07）的 check 是 `lake --dir lean/analysis env lean …`。
  新克隆／CI 上 `lean/analysis/.lake/packages` 往往还没装配，lake 起不来，旧代码把它记成
  `check_failed`（看起来像「证明错了」），红因误导。
- 用户裁定要求：① 缺包记 `env_missing`，红因与提示说清「环境缺件：mathlib 包未装配」，
  汇总单列「环境缺件 N」；**不许转绿**（没验就是没验）。② 分析档挂进证书门子项（门数仍 28，
  不改 `py/gates.py`）。③ 追加：公式级证书要支持核心档（`[[formula_certificate]]` 不能只认
  `analysis/` 前缀），核心档证明出现 `import Mathlib` 必须红（RUL lean-semantic-tier §二①）。

## 二、改了什么（只动 `py/certificates.py` 与其内置夹具）

1. **环境探针** `probe_lake_env()`：check 是 `lake … --dir <目录> …` 时，跑之前读该目录
   `lakefile.toml` 的 `[[require]]` 包名，逐个探 `<目录>/.lake/packages/<包>`。
   缺任一 → `ENV_MISSING`，detail＝
   `环境缺件：mathlib 包未装配（lean/analysis/.lake/packages/mathlib 不在；未验，非证明失败）`；
   不执行 check、不进绿、不伪造 #print axioms 行（沿用「缺件保留上次好行」）。
   包在 → 原样执行 check。
2. **分析档证书归档**：包在而证明文件 sha256 与证书不符 → `check_failed`
   （与缺包分开）；核心档沿用 `not_run` 旧口径，核心档证书规矩不动。
3. **公式级证书支持核心档**：`certificate_tier()` 与公理证书共用——
   `core/law/axioms/analysis/` 前缀＝分析档；`core/law/axioms/` 其余＝核心档；
   两档之外＝`invalid`（判不出档即红，不猜）。
4. **核心档 import 扫** `core_import_violations()`：核心档证明只许 `Init`，
   出现 `import Mathlib`／分析档模块即红，detail 点名违禁模块。公理证书与公式级证书
   走同一函数、同一口径。
5. **夹具（内存／临时目录，不碰生产包）**，`--selftest` 每次真跑：
   ①分析档真定理（check 换 `true`）→ 绿；②定理不存在 → 红；
   ③hash 不符 → 红；④档位判不出 → 红；
   ⑤**核心档零依赖证明 → 绿**；⑥**核心档证明 `import Mathlib` → 红**；
   ⑦临时 lake 目录缺包 → `env_missing` 且 detail 含「mathlib 包未装配」；
   ⑧临时 lake 目录包在、hash 不符 → `check_failed`。

不改：`py/gates.py`（门表仍是 28 道）、证明文件、证书 hash、模型书。

## 三、验收（真实输出）

### 1) 当前机器（包已装配）→ 证书 7/7 绿

```
$ env PYTHONPATH=py python3 py/certificates.py
  [PASS] CONV-07（公式级／analysis·定理 Analysis.dist_iterate_fixedPoint_le） … 'check_status': 'ok' … 'deps': ['propext', 'Classical.choice', 'Quot.sound']
  证书 7 张（公理 6＋公式级 1），7 绿；红因：证明失败 0／环境缺件 0／未跑 0／axioms 未解析 0；sorry 命中 0
{"tool": "certificates", "status": "ok", …}
```

### 2) 负例：包目录临时改名 → `env_missing`；改回 → 绿

```
$ mv lean/analysis/.lake/packages lean/analysis/.lake/packages.off
$ env PYTHONPATH=py python3 py/certificates.py        # gate_exit=1
  [FAIL] CONV-07（公式级／analysis…） … 'check_status': 'env_missing',
         'detail': '环境缺件：mathlib 包未装配（lean/analysis/.lake/packages/mathlib 不在；未验，非证明失败）'
  证书 7 张（公理 6＋公式级 1），6 绿；红因：证明失败 0／环境缺件 1／未跑 0／axioms 未解析 0
$ mv lean/analysis/.lake/packages.off lean/analysis/.lake/packages   # 已恢复原状
$ env PYTHONPATH=py python3 py/certificates.py        # gate_exit=0
  证书 7 张（公理 6＋公式级 1），7 绿；红因：证明失败 0／环境缺件 0／未跑 0／axioms 未解析 0
```

说明：本工作树不重复下载 6.8G mathlib，`.lake/packages` 是指向主工作树已装配 mathlib 的符号链接
（`.lake/` 在 `lean/analysis/.gitignore` 内，不入仓）。负例改名的是该链接，探针判法与真实目录一致；
生产包未被改动或删除。

### 3) 内置夹具（每次 `--selftest` 与证书门同跑）

```
$ env PYTHONPATH=py python3 py/certificates.py --selftest
  负例自证绿：sorry／admit 坏料必红、合法符号名与注释必绿、解析器与红因可区分；证据三态（绿／黄／红）与提醒可杀
{"tool": "certificates", "status": "ok", "detail": {"selftest": "green"}, "forms_pending": []}
```

### 4) `py/gates.py` 对照基线（改前／改后）

- 改前（本工作树、包已装配）：`28 道门：26/28 绿`，红＝聊天口（tower_onnx 模型件不在盘）、
  执法登记（台账过旧）。「证书」门 PASS。
- 改后（代码提交前）：`26/28 绿`，红门集合不变；「证书」门 PASS。
- 改后（HEAD `f514fe6` 上重跑）：`28 道门：26/28 绿`；红＝聊天口（同一机器缺件）＋
  执法登记。执法登记的红因是闸内读台账时上一行还停在旧 HEAD（台账行每跑一次只追加一行，
  天然慢一拍）；该次跑完后单跑
  `python3 py/enforcement_registry.py verify` 得
  `第 24 道门·执法登记：登记行 255（enforced 147／pure_law 73／broken 33）——绿`。
  即：与基线同类同名红门，无新增红门；报告提交后由收口方在干净树上再跑一次
  `py/gates.py` 即可让台账对齐最后提交。

## 四、边界与遗留

- `core/law/axioms/CERTIFICATE-SCHEMA.md` 里仍写着「核心档若被写成公式级即红」，与新行为相反。
  本批按用户「只改 `py/certificates.py` 与其夹具」未改该文档，**建议随下一批法源文档更新**。
- 核心档「60 秒红线」（RUL lean-semantic-tier §二②）本批未接计时器——本批只接 · ① import 扫与
  目录分档；计时执法留待接门批，未实现前按裁定人工核。
- 公式级证书的 `#print axioms` 解析沿用旧逻辑：check 输出为空时不强制解析（夹具用 `true` 即此路径）；
  真跑分析档时照旧必须解析到该定理。

## 五、提交

- `c20170f` feat(certificates): 环境缺件记 env_missing ＋公式级证书扩核心档（T2）
- `f514fe6` chore(generated): 随码重渲执法登记候选面（证书夹具行号/hits 随
  `py/certificates.py` 变动；工具投影，未手改）
- 本报告单独一笔提交（见下条 `git log`）。
