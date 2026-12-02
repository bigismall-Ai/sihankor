# P6-B 四数报账（four-numbers）交付报告

> 轨道：P6-B 四数报账　｜　工作树：`sihankor-wt-p6b-fournumbers`　｜　分支：`feat/p6b-four-numbers`
> 基底：`integ/p0-p6`　｜　席位：D 席（opencode / DeepSeek）　｜　日期：2026-12-03

## 〇、一句话结论

**一条命令现算四个数：形状 254/254（14/14 本书过骨架类型检查）、双向见证 254/254、推导边 195 条（红 0／已判定 195／判不了 0）、公式级有定理 0/254。附注：公理 8 条（proof 6／property 0／counterexample 0／none 2），公理底座齐全 250/254——只说明假设有证明，不等于公式成立；语义降级 68 处；欠账三态黄（绿 6／黄 2／红 0）。**

> 口径修正（2026-12-03，编排令）：第四数原先误报「公式级有证明 250/254」，判据只是「引用的公理都有证明」，
> 会把「看起来被覆盖」说成「已经成立」。现拆成两个数，第四数改用「公式级有定理 0/254」；
> 旧的 250/254 降为附注「公理底座齐全」。详见 §三。

## 一、这事为什么开始（前因）

- 整套法源长期对外只报一个数「254 条公式」，听起来像「254 条都成立」。真实情况分四层：**骨架能过类型检查**、**正反夹具齐备**、**推导边在哪一档**、**公式自己有没有定理**——四件事强度完全不同，却一直没有一行能同时看到。
- 用户在本批要求把这四个数做成**现算的单一命令**，随批可查；数字必须与各门现算一致，禁止缓存与抄常量。
- 本轨是只读统计轨：不碰模型书、符号表、政策件、证明文件；新增统计代码，必要时加命令注册行。

## 二、做了什么

### 2.1 新命令 `py/four_numbers.py`

单命令直跑，stdout 末行单行 JSON（`tool`／`status`／`detail`／`forms_pending`），正常退出码 0；三个面：

| 面 | 用法 | 输出 |
|---|---|---|
| 人读 | `python3 py/four_numbers.py` | 四数＋三条附注各一行，末行 JSON |
| Markdown | `python3 py/four_numbers.py --md` | `## 四数报账`＋表头＋四行表＋附注，末行 JSON；可直接贴报告 |
| 负例自证 | `python3 py/four_numbers.py --selftest` | 内存假料四条断言，末行 JSON |

四数全部现算、复用现成设备，不另立判据：

1. **形状**：import `lean_sketch`，调它的 `main(["--all"])` 跑骨架类型检查，取绿本与绿本里的公式数。
   **不传 `--semantic` 的那一趟才叫 θ 骨架**。
2. **双向见证**：用 `witness.load_cases_all` 读 `py/witness/*.toml`，按 `fact` 聚合 `expected`；
   同一公式同时有 `true` 与 `false` 才计入 `both`，只有单向的公式单列、不混入。
3. **推导边**：import `derive_check`，调它的 `main([])` 现跑，取 `edges`／`red`／
   `yellow_decided`／`yellow_undetermined`；**求值器一字未重写**。
4. **公式级有定理**：只认**证书／定理直接指向该 `fact_id`**——公理证书不算。
   来源两处：① `core/law/axioms/analysis/*.lean` 里以该 fact 命名的 `theorem`／文件名；
   ② `certificate` 表里 `fact_id`／`fact`／`target_fact`／`formula_id`／`covers` 点名该 fact。
   同时用 `certificates` 现算公理档位分布（proof／property／counterexample／none）。

三条附注：

- **公理底座齐全**：该公式 `axiom_context` 全部 `proof` 档（现 250/254）；
  **只说明假设有证明，不等于公式成立**；
- **语义降级数**：再调一次 `lean_sketch --all --semantic`，取 `degraded` 合计；
- **欠账三态**：`certificates` 的 `evidenced_rows`（绿）／`debt_rows`（黄）／`falsified_rows`（红），
  红优先于黄、黄优先于绿。

### 2.2 只读保证

- `lean_sketch` 默认把生成物写 `generated/lean/`；本命令把它重定向到系统临时目录
  （并抄一份 `lean-toolchain` 进临时根——实测不抄时 elan 每次现找工具链，单趟 24 秒；
  抄后两趟合计约 6.5 秒），跑完 `shutil.rmtree` 删除。
- 跑完 `git status --short` 为空，证明不落盘。
- 未改任何模型书、符号表、政策件、证明文件；只新增统计代码与两处**命令注册**（见 §2.3）。

### 2.3 注册（两处）

- `core/law/cli-registry.toml` 加 `four-numbers` 一行（`in_gates=false`）；
- `core/law/model-coverage.toml` 加 `four-numbers` 一条 **provisional（黄牌）** 通行证。
  模型覆盖门与真机运行时门都要求「盘上 CLI 必须在法源通行证册」，不挂即红。
  挂黄理由写明「只读汇总面，四数分别由现有门与册定义，本件不另立判据」；
  **没有改任何模型／政策语义，只补登记行**。

## 三、口径修正（2026-12-03，编排令）——旧标签为什么会撒谎

### 3.1 旧口径错在哪

旧代码把「公式级有证明」定义为：**该公式 `axiom_context` 里每条公理都是 `proof` 档**。
这只能推出「**这条公式引用的那几条假设有证明**」，推不出「**这条公式本身成立**」。
引对假设、写错结论的公式照样是错的；把 250/254 标成「公式级有证明」，会让整张四数表
变成自我欺骗——而这正是四数报账要防止的事。

### 3.2 新口径：拆成两个数，标签写死

| 数 | 标签 | 判据 | 现读数 |
|---|---|---|---|
| ① | **公理底座齐全**（附注） | 公式 `axiom_context` 全部 `proof` 档 | **250/254**；不等于公式成立 |
| ② | **公式级有定理**（第四数） | 证书／定理直接指向该 `fact_id`；公理证书不算 | **0/254** |

四数表第 4 行固定用 ②「公式级有定理」；① 只作附注一行，并固定带一句
「只说明假设有证明，不等于公式成立」。

### 3.3 负例自证（本次新增两例）

- 负例：造 `FAKE-ASSUMED-ONLY`（`axiom_context = ["AX-OK"]`，`AX-OK` 已是 proof 档），
  本身没有任何定理——断言它进 ①、**不进** ②；
- 正例：造 certificate 表 `fact_id = "FAKE-PROVED"` 并给同名定理
  `FAKE_PROVED_lemma`——断言 ② 的计数**含**它。

`--selftest` 四条全绿（两条旧的双向见证负例＋两条新的公式级有定理正负例）。

## 四、四个数的真实读数

| 数 | 读数 | 现算口径 |
|---|---|---|
| 形状 | **254/254 条公式**（14/14 本书绿） | `lean_sketch --all` 骨架类型检查 |
| 双向见证 | **254/254 条公式** | `py/witness/*.toml` 正反夹具齐备 |
| 推导边 | **195 条**（红 0／已判定 195／判不了 0） | `derive_check` 现算 |
| 公式级有定理 | **0/254 条公式** | 证书／定理直接指向 `fact_id`（公理证书不算） |
| 附注·公理底座齐全 | **250/254**（不等于公式成立） | `axiom_context` 全 proof 档 |
| 附注·公理档位 | **8 条**：proof 6／property 0／counterexample 0／none 2 | `certificates` 现算 |
| 附注·语义降级 | **68 处**（`--semantic`） | `lean_sketch --all --semantic` |
| 附注·欠账三态 | **黄**（绿 6／黄 2／红 0） | `certificates` 现算面 |

口径补充：

- 公式总数 254（`core/mathematical-model/*.toml` 的 `[[formula]]` 合计）。
- 公式级有定理 0：现状没有任何证书／定理直接指向某个 `fact_id`；`analysis/` 的 10 条定理
  （Basic 3＋Convergence 7）是压缩映射收敛族，不以任一 fact 命名，也不算公式级定理。
- 公理底座齐全 250/254；差 4 条是 `RT-03`、`RT-06`、`RT-10`、`THM-03`——
  它们的 `axiom_context` 含 `AX-LEX` 或 `AX-GLOSS`，而这两条公理是 `none` 档。
- 公理 8 条里 6 条 Lean 证明（AX-ALPHA／AX-APPEND／AX-CANON-SUBSET／AX-HASH／
  AX-PAIRING／AX-REP），2 条无证据（AX-GLOSS／AX-LEX）；欠账黄即这两条。

## 五、真实验收输出

### 5.1 单命令（人读面）

```
$ env PYTHONPATH=py python3 py/four_numbers.py
  形状：254/254 条公式通过 θ 骨架类型检查（14/14 本书绿）
  双向见证：254/254 条公式正反夹具齐备（只有正例 0、只有反例 0）
  推导边：195 条｜红 0｜已判定 195｜判不了 0
  机器证明：公理 8 条＝proof 6／property 0／counterexample 0／none 2｜公式级有定理 0/254
  语义降级：68 处（--semantic）
  欠账三态：黄（绿 6｜黄 2｜红 0）
  附注·公理底座齐全：250/254（只说明假设有证明，不等于公式成立）
  [PASS] 只有正例的假公式不进双向见证
  [PASS] 正反齐备的假公式进双向见证
  [PASS] 引了已证公理但无自身定理的假公式不进公式级有定理
  [PASS] 证书直接指向 fact_id 的假公式进公式级有定理
{"tool": "four-numbers", "status": "ok", "detail": {...}}
```

退出码 0。

### 5.2 `--md`（与 JSON 同源）

```
## 四数报账

| 数 | 读数 | 口径 |
|---|---|---|
| 形状 | 254/254 条公式（14/14 本书绿） | lean_sketch 骨架类型检查 |
| 双向见证 | 254/254 条公式 | py/witness/*.toml 正反夹具 |
| 推导边 | 195 条（红 0／已判定 195／判不了 0） | derive_check 现算 |
| 公式级有定理 | 0/254 条公式 | 证书／定理直接指向 fact_id（公理证书不算） |

附注·公理 8 条：proof 6／property 0／counterexample 0／none 2；公理底座齐全 250/254（只说明假设有证明，不等于公式成立）
语义降级 68 处（--semantic）｜欠账三态：黄（绿 6／黄 2／红 0）
{"tool": "four-numbers", "status": "ok", "detail": {...}}
```

表里每个数与同一趟 JSON 的 `detail` 完全一致（回归考题 `test_four_numbers.py` 机械对表）。

### 5.3 负例自证（四条）

```
$ env PYTHONPATH=py python3 py/four_numbers.py --selftest
  [PASS] 只有正例的假公式不进双向见证
  [PASS] 正反齐备的假公式进双向见证
  [PASS] 引了已证公理但无自身定理的假公式不进公式级有定理
  [PASS] 证书直接指向 fact_id 的假公式进公式级有定理
{"tool": "four-numbers", "status": "ok", "detail": {"selftest": [...]}, "forms_pending": []}
```

## 六、手工核对（与四数逐项对表）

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

**推导边**：

```
$ env PYTHONPATH=py python3 py/derive_check.py | grep '^  边 '
  边 195 条：红 0｜黄·已判定未找到反例（非证明）195｜黄·夹具不足以判定 0｜其中带跨案线索 38
```

**公式级有定理**（独立扫 certificate 表与 analysis 定理名）：

```
$ env PYTHONPATH=py python3 - <<'PY'
import re, tomllib
from pathlib import Path
facts = [f['fact_id']
         for p in sorted(Path('core/mathematical-model').glob('*.toml'))
         for f in tomllib.loads(p.read_text()).get('formula', [])]
targets = set()
def walk(n):
    if isinstance(n, dict):
        c = n.get('certificate')
        if isinstance(c, dict):
            for k in ('fact_id', 'fact', 'target_fact', 'formula_id'):
                if isinstance(c.get(k), str): targets.add(c[k])
            for k in ('covers', 'formulas'):
                if isinstance(c.get(k), list): targets.update(x for x in c[k] if isinstance(x, str))
        for v in n.values(): walk(v)
    elif isinstance(n, list):
        for v in n: walk(v)
for p in (sorted(Path('core/law/axioms').glob('*.toml'))
          + sorted(Path('core/mathematical-model').glob('*.toml'))):
    walk(tomllib.loads(p.read_text()))
names = set()
for p in sorted(Path('core/law/axioms/analysis').glob('*.lean')):
    names.add(p.stem)
    names |= set(re.findall(r'^\s*(?:theorem|lemma)\s+([A-Za-z0-9_\'.]+)',
                            p.read_text(), re.M))
hit = [f for f in facts
       if ({f, f.replace('-', '_'), f.replace('_', '-')} & targets)
       or any(n == v or n.startswith(v + '_') or n.startswith(v + '-')
              for v in {f, f.replace('-', '_')} for n in names)]
print('formula_theorems=', len(hit), hit)
print('cert_targets=', sorted(targets))
PY
formula_theorems= 0 []
cert_targets= []
```

**公理底座齐全**（独立读 toml 的 certificate 与公式 `axiom_context`）：

```
$ env PYTHONPATH=py python3 - <<'PY'
import tomllib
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
tot = covered = 0; missing = []
for p in sorted(Path('core/mathematical-model').glob('*.toml')):
    for f in tomllib.loads(p.read_text()).get('formula', []):
        tot += 1; ctx = f.get('axiom_context') or []
        if ctx and all(a in proof for a in ctx): covered += 1
        else: missing.append(f['fact_id'])
print(f"formulas={tot} axiom_base_covered={covered} missing={missing}")
PY
Counter({'proof': 6, 'none': 2})
formulas=254 axiom_base_covered=250 missing=['RT-03', 'RT-06', 'RT-10', 'THM-03']
```

**只读自证**：上面所有命令跑完，`git status --short` 为空（生成物只进系统临时目录）。

## 七、门禁对照与收口

### 7.1 `py/gates.py` 单趟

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
| 模型覆盖 | 绿 | 红（`未经允许的代码写入：不在法源通行证册：〈four-numbers〉`） | 本批新命令漏挂通行证；补 `model-coverage.toml` 黄牌后单门复跑绿（红 0） |
| 真机运行时 | 绿 | 红（`test_memory_law` 断言 `red == []`，被 four-numbers 未登记顶红） | 同一根因；补通行证后该考题复跑绿 |

按任务书纪律**未跑第二趟全量门**；最终两趟门由收口闸 `close` 自己跑（见 §八）。

### 7.2 口径修正后的门禁结论

口径修正只改 `py/four_numbers.py` 与回归考题，不碰法源；`close` 第二趟门实测
红 2 道（聊天口、执法登记），与基线同名单——修正没有引入新红。

## 八、提交

```
9276445 fix: P6-B 四数报账口径修正（公式级有定理只认直接指向 fact_id 的证书／定理；公理底座降附注）
2c18263 test: P6-B 四数报账新增公式级有定理正负例（引已证公理≠公式成立）
faac53f docs: P6-B 四数报账报告补记（close 实测 0/5 红）
1022f8a docs: P6-B 四数报账施工报告（四数实测＋手工核对＋门禁对照）
32331cf test: P6-B 四数报账回归考题（负例自证＋--md 与 JSON 同源对表）
aae0eef chore: P6-B four-numbers 通行证挂黄（先码后法；模型覆盖与真机运行时两门复绿）
4376337 chore: P6-B AGENTS 重渲（新增 four-numbers 后 py 件数 65→66）
cf58f77 test: P6-B 四数报账负例自证（只有正例的假公式目录不进双向见证）
6ef519e feat: P6-B 四数报账 --md 人读面（四行表与 JSON 同源现算）
380f621 feat: P6-B 四数报账统计器（形状／双向见证／推导边／机器证明现算）＋注册行
```

（本报告的口径修正提交与本报告提交在 close 前追加；最终笔数以 `git log` 现数为准。）

## 九、收口闸 close（口径修正后重跑）

命令：

```
env PYTHONPATH=py python3 py/taskbook.py close --worktree /Users/moc/workspaces/SiAgent/sihankor-wt-p6b-fournumbers --branch feat/p6b-four-numbers --base integ/p0-p6
```

结果：**0/5 项红（status ok）**。

```
收口闸 close：/Users/moc/workspaces/SiAgent/sihankor-wt-p6b-fournumbers（分支 feat/p6b-four-numbers／基线 integ/p0-p6）
基线红名单来源：台账最近一行（commit=f756c031）（2 道红）
  ✓ 分支相对 master 有提交且 diff 含考题文件——11 笔提交；考题件：runtime/tests/test_four_numbers.py
  ✓ 考题实跑绿（对新考题件跑 discover）——考题实跑绿：test_four_numbers:绿
  ✓ gates 两趟对照（第二趟不劣于基线红名单）——第二趟不劣于基线（红 2 道：聊天口、执法登记；基线来源：台账最近一行（commit=f756c031））
  ✓ 补笔检查（guide --agents 重渲 diff 空＋handbook --check）——重渲 diff 空＋handbook --check 绿
  ✓ commit 信息含批号/规范前缀——前缀「docs」＋批号描述在位＋主题行合固定模板
── 合计：0/5 项红（close 只核验，不合并）
```

说明：close 自己跑的两趟门第二趟红 2 道（聊天口、执法登记），与基线同名单；
口径修正没有引入新红。close 追加的门禁台账行按既有先例**还原**，不混进施工提交。
