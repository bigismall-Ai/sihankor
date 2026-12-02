# P6-B 四数报账（four-numbers）交付报告

> 轨道：P6-B 四数报账　｜　工作树：`sihankor-wt-p6b-fournumbers`　｜　分支：`feat/p6b-four-numbers`
> 基底：`integ/p0-p6`　｜　席位：D 席（opencode / DeepSeek）　｜　日期：2026-12-03

## 〇、一句话结论

**过去对外只说「254 条公式」，现在一条命令能同时看到四个现算读数：形状 254/254（14/14 本书过骨架类型检查）、双向见证 254/254、推导边 195 条（红 0／已判定 195／判不了 0）、机器证明公理 8 条（proof 6／property 0／counterexample 0／none 2）且公式级有证明 250/254；另两行：语义降级 68 处、欠账三态黄（绿 6／黄 2／红 0）。全程只读，不缓存、不抄常量。**

## 一、这事为什么开始（前因）

- 整套法源长期对外只报一个数「254 条公式」，听起来像「254 条都成立」。真实情况分四层：**骨架能过类型检查**、**正反夹具齐备**、**推导边在哪一档**、**公理有没有机器证明**——四件事强度完全不同，却一直没有一行能同时看到。
- 用户在本批要求把这四个数做成**现算的单一命令**，随批可查；数字必须与各门现算一致，禁止缓存与抄常量。
- 本轨是只读统计轨：不碰模型书、符号表、政策件、证明文件；新增统计代码，必要时加命令注册行。

## 二、做了什么

### 2.1 新命令 `py/four_numbers.py`

单命令直跑，stdout 末行单行 JSON（`tool`／`status`／`detail`／`forms_pending`），正常退出码 0；三个面：

| 面 | 用法 | 输出 |
|---|---|---|
| 人读 | `python3 py/four_numbers.py` | 四数＋两条附注各一行，末行 JSON |
| Markdown | `python3 py/four_numbers.py --md` | `## 四数报账`＋表头＋四行表＋两条附注，末行 JSON；可直接贴报告 |
| 负例自证 | `python3 py/four_numbers.py --selftest` | 内存假料两条断言，末行 JSON |

四数全部现算、复用现成设备，不另立判据：

1. **形状**：import `lean_sketch`，调它的 `main(["--all"])` 跑骨架类型检查，取绿本与绿本里的公式数。
   **不传 `--semantic` 的那一趟才叫 θ 骨架**。
2. **双向见证**：用 `witness.load_cases_all` 读 `py/witness/*.toml`，按 `fact` 聚合 `expected`；
   同一公式同时有 `true` 与 `false` 才计入 `both`，只有单向的公式单列、不混入。
3. **推导边**：import `derive_check`，调它的 `main([])` 现跑，取 `edges`／`red`／
   `yellow_decided`／`yellow_undetermined`；**求值器一字未重写**。
4. **机器证明**：import `certificates`，用它的 `evidence_rows()` 现算公理档位分布；
   公式级有证明＝该公式 `axiom_context` 里**每条**公理都是 `proof` 档（lean4 证书）。
   另扫 `core/law/axioms/analysis/*.lean` 的分析档证明件数与 `theorem` 声明数。

两条附注：

- **语义降级数**：再调一次 `lean_sketch --all --semantic`，取 `degraded` 合计；
- **欠账三态**：`certificates` 的 `evidenced_rows`（绿）／`debt_rows`（黄）／`falsified_rows`（红），
  红优先于黄、黄优先于绿。

### 2.2 只读保证

- `lean_sketch` 默认把生成物写 `generated/lean/`；本命令把它重定向到系统临时目录
  （并抄一份 `lean-toolchain` 进临时根——实测不抄时 elan 每次现找工具链，单趟 24 秒；
  抄后两趟合计约 6.5 秒），跑完 `shutil.rmtree` 删除。
- 跑完 `git status --short` 为空（见 §五），证明不落盘。
- 未改任何模型书、符号表、政策件、证明文件；只新增统计代码与两处**命令注册**（见 §2.3）。

### 2.3 注册（两处，都是「新命令必须上册」的机械要求）

- `core/law/cli-registry.toml` 加 `four-numbers` 一行（`in_gates=false`，任务书允许）；
- `core/law/model-coverage.toml` 加 `four-numbers` 一条 **provisional（黄牌）** 通行证。
  这一处是门禁倒逼的：模型覆盖门与真机运行时门都要求「盘上 CLI 必须在法源通行证册」，
  不挂即红（首趟门实测见 §六）。挂黄理由写明「只读汇总面，四数分别由现有门与册定义，
  本件不另立判据」；**没有改任何模型／政策语义，只补登记行**。

## 三、四个数的真实读数

| 数 | 读数 | 现算口径 |
|---|---|---|
| 形状 | **254/254 条公式**（14/14 本书绿） | `lean_sketch --all` 骨架类型检查 |
| 双向见证 | **254/254 条公式** | `py/witness/*.toml` 正反夹具齐备 |
| 推导边 | **195 条**（红 0／已判定 195／判不了 0） | `derive_check` 现算 |
| 机器证明 | 公理 **8 条**：proof 6／property 0／counterexample 0／none 2；**公式级有证明 250/254** | `core/law/axioms/*.toml` 证书档位 |
| 语义降级 | **68 处**（`--semantic`） | `lean_sketch --all --semantic` |
| 欠账三态 | **黄**（绿 6／黄 2／红 0） | `certificates` 现算面 |

口径补充：

- 公式总数 254（`core/mathematical-model/*.toml` 的 `[[formula]]` 合计）。
- 公式级有证明 250/254；差 4 条是 `RT-03`、`RT-06`、`RT-10`、`THM-03`——
  它们的 `axiom_context` 含 `AX-LEX` 或 `AX-GLOSS`，而这两条公理是 `none` 档（无证明）。
- 公理 8 条里 6 条 Lean 证明（AX-ALPHA／AX-APPEND／AX-CANON-SUBSET／AX-HASH／
  AX-PAIRING／AX-REP），2 条无证据（AX-GLOSS／AX-LEX）；欠账黄即这两条。
- 分析档 `core/law/axioms/analysis/` 2 件、`theorem` 声明 10 条（Basic 3＋Convergence 7），
  是独立可引 mathlib 的分析档证明，不挂公理 toml 证书。

## 四、真实验收输出

### 4.1 单命令（人读面）

```
$ env PYTHONPATH=py python3 py/four_numbers.py
  形状：254/254 条公式通过 θ 骨架类型检查（14/14 本书绿）
  双向见证：254/254 条公式正反夹具齐备（只有正例 0、只有反例 0）
  推导边：195 条｜红 0｜已判定 195｜判不了 0
  机器证明：公理 8 条＝proof 6／property 0／counterexample 0／none 2｜公式级有证明 250/254
  语义降级：68 处（--semantic）
  欠账三态：黄（绿 6｜黄 2｜红 0）
  [PASS] 只有正例的假公式不进双向见证
  [PASS] 正反齐备的假公式进双向见证
{"tool": "four-numbers", "status": "ok", "detail": {...}}
```

退出码 0。

### 4.2 `--md`（与 JSON 同源）

```
## 四数报账

| 数 | 读数 | 口径 |
|---|---|---|
| 形状 | 254/254 条公式（14/14 本书绿） | lean_sketch 骨架类型检查 |
| 双向见证 | 254/254 条公式 | py/witness/*.toml 正反夹具 |
| 推导边 | 195 条（红 0／已判定 195／判不了 0） | derive_check 现算 |
| 机器证明 | 公理 8 条：proof 6／property 0／counterexample 0／none 2；公式级有证明 250/254 | core/law/axioms 证书档位 |

语义降级 68 处（--semantic）｜欠账三态：黄（绿 6／黄 2／红 0）
{"tool": "four-numbers", "status": "ok", "detail": {...}}
```

表里每个数与同一趟 JSON 的 `detail` 完全一致（回归考题 `test_four_numbers.py` 机械对表）。

### 4.3 负例自证（任务书要求）

`--selftest` 造两份内存料：一份「只有正例的假公式目录」（`FAKE-ONLY-POS`，两条都 `expected=true`），
一份「正反齐备」（`FAKE-BOTH`，一正一反）。断言前者**不进**双向见证、后者**进**：

```
$ env PYTHONPATH=py python3 py/four_numbers.py --selftest
  [PASS] 只有正例的假公式不进双向见证
  [PASS] 正反齐备的假公式进双向见证
{"tool": "four-numbers", "status": "ok", "detail": {"selftest": [...]}, "forms_pending": []}
```

同一断言另落在回归考题 `runtime/tests/test_four_numbers.py::WitnessNegative`。

## 五、手工核对（与四数逐项对表）

四数不只看工具自报；下面是独立的手工核对命令与真实输出。

**形状**（公式总数＋骨架绿本数）：

```
$ grep -h '^\[\[formula\]\]' core/mathematical-model/*.toml | wc -l
     254
$ env PYTHONPATH=py PATH="$HOME/.elan/bin:$PATH" python3 py/lean_sketch.py --all | grep '共 '
  共 14 本：绿 14、红 0
```

**双向见证**（独立按 toml 聚合，不经 `four_numbers`）：

```
$ env PYTHONPATH=py python3 - <<'PY'
import tomllib
from pathlib import Path
from collections import defaultdict
d = defaultdict(set)
for p in sorted(Path('py/witness').glob('*.toml')):
    for c in tomllib.loads(p.read_text()).get('case', []):
        d[c['fact']].add(bool(c['expected']))
print(f"facts={len(d)} both={sum(1 for s in d.values() if s == {True, False})} "
      f"pos_only={sum(1 for s in d.values() if s == {True})} "
      f"neg_only={sum(1 for s in d.values() if s == {False})}")
PY
facts=254 both=254 pos_only=0 neg_only=0
```

**推导边**（直接跑门工具）：

```
$ env PYTHONPATH=py python3 py/derive_check.py | grep '^  边 '
  边 195 条：红 0｜黄·已判定未找到反例（非证明）195｜黄·夹具不足以判定 0｜其中带跨案线索 38
```

**机器证明**（独立读 toml 的 certificate 与公式 `axiom_context`）：

```
$ env PYTHONPATH=py python3 - <<'PY'
import tomllib, re
from pathlib import Path
from collections import Counter
tiers = {}
for p in sorted(Path('core/law/axioms').glob('*.toml')):
    for a in tomllib.loads(p.read_text()).get('axiom', []):
        cert = (a.get('provenance') or {}).get('certificate') or {}
        tiers[a['axiom_id']] = ('proof' if str(cert.get('prover', '')).lower() == 'lean4'
                                else ('certified' if cert else 'none'))
print(Counter(tiers.values()))
proof = {k for k, v in tiers.items() if v == 'proof'}
tot = withp = 0; missing = []
for p in sorted(Path('core/mathematical-model').glob('*.toml')):
    for f in tomllib.loads(p.read_text()).get('formula', []):
        tot += 1; ctx = f.get('axiom_context') or []
        if ctx and all(a in proof for a in ctx): withp += 1
        else: missing.append(f['fact_id'])
print(f"formulas={tot} with_proof={withp} missing={missing}")
print("analysis theorems:", sum(len(re.findall(r'^theorem\\s', p.read_text(), re.M))
                               for p in Path('core/law/axioms/analysis').glob('*.lean')))
PY
Counter({'proof': 6, 'none': 2})
formulas=254 with_proof=250 missing=['RT-03', 'RT-06', 'RT-10', 'THM-03']
analysis theorems: 10
```

**只读自证**：上面所有命令跑完，`git status --short` 为空（生成物只进系统临时目录）。

## 六、门禁对照（`py/gates.py` 只跑一次）

命令：`env PYTHONPATH=py python3 py/gates.py`（跑在提交 `4376337` 的干净树上）。

```
28 道门：24/28 绿
{"tool": "gates", "status": "reject",
 "detail": {"failed": ["聊天口", "执法登记", "模型覆盖", "真机运行时"]}}
```

基线＝门禁台账最近一行 `f756c03`（2 道红：聊天口、执法登记）。逐门对照：

| 红门 | 基线 | 本批首趟 | 判定 |
|---|---|---|---|
| 聊天口 | 红（`tower_onnx 缺件：不在盘`） | 红，同一条 | 与基线同，非本批引入 |
| 执法登记 | 红（台账行 commit ≠ HEAD） | 红（台账最新行 `f756c03` ≠ HEAD `4376337`） | 台账新鲜度门按定义必红；非本批引入 |
| 模型覆盖 | 绿 | 红（`未经允许的代码写入：不在法源通行证册：〈four-numbers〉`） | **本批新命令漏挂通行证**；补 `model-coverage.toml` 黄牌后单门复跑绿（红 0） |
| 真机运行时 | 绿 | 红（`test_memory_law` 断言 `red == []`，被 four-numbers 未登记顶红） | **同一根因**；补通行证后该考题复跑绿（15 例 OK） |

补挂通行证后，两个受影响门单独复跑的真实输出：

```
$ env PYTHONPATH=py python3 py/model_coverage.py | tail -1
  [PASS] 模型覆盖  绿(fact) 188／绿(ruling) 29／黄 90／红 0／升级清单 29
$ env PYTHONPATH=py python3 -m unittest runtime/tests/test_memory_law.py
Ran 15 tests in 0.128s — OK
```

按任务书纪律**未跑第二趟全量门**；最终两趟门由收口闸 `close` 自己跑。close 第二趟的真实红集为
**2 道（聊天口、执法登记）——与基线同名单**，证实补挂通行证后「模型覆盖」与「真机运行时」
两个门在最终树上已复绿（结果见 §八）。

## 七、提交（七笔，一笔一面）

```
1022f8a docs: P6-B 四数报账施工报告（四数实测＋手工核对＋门禁对照）
32331cf test: P6-B 四数报账回归考题（负例自证＋--md 与 JSON 同源对表）
aae0eef chore: P6-B four-numbers 通行证挂黄（先码后法；模型覆盖与真机运行时两门复绿）
4376337 chore: P6-B AGENTS 重渲（新增 four-numbers 后 py 件数 65→66）
cf58f77 test: P6-B 四数报账负例自证（只有正例的假公式目录不进双向见证）
6ef519e feat: P6-B 四数报账 --md 人读面（四行表与 JSON 同源现算）
380f621 feat: P6-B 四数报账统计器（形状／双向见证／推导边／机器证明现算）＋注册行
```

（本报告的收口补记会在 close 后追加一笔 docs 提交，故最终笔数以此节现列加补记笔为准。）

## 八、收口闸 close（实测）

命令：

```
env PYTHONPATH=py python3 py/taskbook.py close --worktree /Users/moc/workspaces/SiAgent/sihankor-wt-p6b-fournumbers --branch feat/p6b-four-numbers --base integ/p0-p6
```

结果：**0/5 项红（status ok）**。

```
收口闸 close：/Users/moc/workspaces/SiAgent/sihankor-wt-p6b-fournumbers（分支 feat/p6b-four-numbers／基线 integ/p0-p6）
基线红名单来源：台账最近一行（commit=f756c031）（2 道红）
  ✓ 分支相对 master 有提交且 diff 含考题文件——7 笔提交；考题件：runtime/tests/test_four_numbers.py
  ✓ 考题实跑绿（对新考题件跑 discover）——考题实跑绿：test_four_numbers:绿
  ✓ gates 两趟对照（第二趟不劣于基线红名单）——第二趟不劣于基线（红 2 道：聊天口、执法登记；基线来源：台账最近一行（commit=f756c031））
  ✓ 补笔检查（guide --agents 重渲 diff 空＋handbook --check）——重渲 diff 空＋handbook --check 绿
  ✓ commit 信息含批号/规范前缀——前缀「docs」＋批号描述在位＋主题行合固定模板
── 合计：0/5 项红（close 只核验，不合并）
```

说明：close 自己跑的两趟门第二趟红 2 道（聊天口、执法登记），与基线同名单；
首趟门里那两个同根新红（模型覆盖、真机运行时）已由通行证补挂消除。close 追加的门禁台账行
按既有先例**还原**，不混进施工提交。
