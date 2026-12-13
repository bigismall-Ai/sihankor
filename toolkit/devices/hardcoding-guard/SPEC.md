# 硬编码拦截器实现契约（hardcoding-guard，P3-B11 路甲）

> 元数据：`draft@78005f88`；先影子态（默认只报不拦），用户点头后转真拦。
> 本件不是法源。判据只求值，不私设规则；路径一律经键取（引导件 → 共享库 pathreg → 键表）。

## 1. 身份与边界

- 设备：`hardcoding-guard`；所有者上下文：`toolkit`；阶段：`pilot`。
- 职责：查**新增**硬编码位置串——按类逐件比基线计数，涨即红。
- 非目标：不判政策、不改法源、不写账、不动生产、不装钩子、不改 `py/hooks/` 现行行为。
- 本设备自己全程按键取（根与逻辑键经引导件取，git 只读）；不复刻旧件里的位置硬编码。

## 2. 模式与退出码

| 模式 | 语义 | 退出码 |
|---|---|---|
| `--rev <rev>` | 已提交树：逐件比**基线件**（`generated/enforcement/hardcode-baseline.json`） | 0 绿／1 红／2 用法错 |
| `--staged` | 暂存区对 HEAD：逐件比各类计数 | 0 绿／1 红／2 用法错 |
| `--rev <rev> --against <提交>` | 逐笔看：X 的树对指定提交的树（两边都现算） | 0 绿／1 红／2 用法错 |
| `--baseline-update --reason <理由>` | 重写基线件；**只许每类都 ≤ 旧基线时写**（四道闸，见下） | 0 绿／1 红／2 用法错 |
| `--baseline-update --worktree --reason <理由>` | 同上，但按**盘上实况**（工作树）重生成（提交前就能重生成基线；`rev` 栏记 HEAD） | 0 绿／1 红／2 用法错 |
| `--baseline-update --repin --reason <理由>` | **人签重钉专用**：跳过四道棘轮闸，把现盘整件钉成新基线（写 `repin: true`） | 0 绿／1 红／2 用法错 |

**仓根与键表（主干可跑，第十二批）**：仓根由显式 `--repo-root <仓根>` 给（缺省＝当前
目录 `git rev-parse --show-toplevel`，取不到＝用法错退出 2）；键表直读仓根下
`core/paths.toml`（不经引导件、不经 pathreg）。**键表缺席** → 依赖键表的八类
（`position_literal`／`key_rel_composed`／`segment_rebuild`／`getattr_fallback`／
`law_position`／`law_command`／`env_override`／`unregistered_cli`）这轮**报「未判」**，
总判写 **`未判（键表缺席，8 类未判）`** 且不许是绿：真拦态退出 1；影子态照旧只印不拦
（退出 0）。键面无关的五类（`level_count`／`resolve_rel_pin`／`pathreg_error_swallow`／
`path_read_required`／`root_var_concat`）照常计数。`--baseline-update` 在键表缺席时拒写
（基线件落位未定，不猜）。

**旧侧口径（更正十二·根因修）**：**一个比较函数、两个输入**（新侧树／旧侧树），
三种模式都是它的特例——

* `--rev X` 的旧侧＝**基线版提交的树**（基线件登记的 `rev`）：基线树里没有的件
  才是新件；基线树里有、但基线件里没它（基线时 0 命中）→ 按「涨」比（0→n），
  **不按「新件」比**；
* `--staged` 的旧侧＝**HEAD 树**：旧计数取 HEAD 版（只对暂存区内容与 HEAD
  不同的件现算 HEAD 版计数；HEAD 里没有的件＝新件）；
* `--against C` 的旧侧＝C 的树（两边现算）。

**基线版提交的树取不到 → 明报「判不出」并非零退出**（不许悄悄当空集：旧侧当
空集＝凡有命中的件都被当新件＝假拦一片）。

影子态（默认）：只打印 `[硬编码·影子] 本笔会被拦：…`，**不改退出码**（仍 0）。
真拦态：`SIH_HARDCODING_GUARD_MODE=block` 时涨即红（退出码 1）。
基线件是生成物：带内容摘要（sha256 over 内容），**手改即红**（读时摘要不符即红）。
`--baseline-update` 必带 `--reason`；缺理由即用法错（退出码 2）。

**棘轮（更正十二·根因修）**：旧值取 **HEAD 里已提交的基线件**，不取工作树里的件
（工作树里的件可被手改＝自己给自己放行）；且**树里有命中、而旧基线里没有的件
即拒写**——「先删旧件再建」这种平移绕过＝**新债永远进不了基线**。
**逐件逐类只降不涨（第十二批）**：同一个件、同一个类，新计数不得高于 HEAD 基线里
该件该类的计数——一类里此消彼长（甲件 +1、乙件 −1、类合计不变）同样拒写。
**字面集只许缩不许增（第四闸，同数替换批）**：新基线里任何「旧基线没有的字面」都不许进，
逐件逐类。旧基线是 `@1`（无 `lits`）时无 `--repin` 一律拒写（须先人签重钉）。
`--repin` 跳过四闸、把现盘整件钉成新基线并记 `repin: true`。

**基线件版式（同数替换批）**：`sihankor/hardcode-baseline@2` 新增 `lits` 段＝逐件逐类
**命中证据字面清单**（排序去重；`digest` 仍覆盖全 payload）。只收「证据里嵌着被检字面
本身」的类：`position_literal`／`segment_rebuild`／`key_rel_composed`／`getattr_fallback`／
`env_override`／`wake_segment_slash`／`law_position`；`level_count`／`resolve_rel_pin`／
`pathreg_error_swallow`／`path_read_required`／`law_command` 的证据是固定文案（同类所有
命中同一句）只按计数比。读 `@1` 基线（无 `lits`）时：影子态照旧按计数比并明报
「基线旧版式：判不了同数替换」；真拦态判不出即非零退出（失败关闭），不许当绿。

**基线件须有人签（只读判据，同数替换批）**：比较面每次都判——基线件整件 sha256
（按写盘序列化算）须等于 `core/law/assets.toml` 里 `path` 正是基线件、`pointer =
"<whole-file>"` 的声明 `value`；且该声明 id 的签核包（`changes[].fact_id == "assert:<id>"`）
在包仓里、其 `change_detail` 记的 `file_sha256` 与基线件整件 sha256 一致；且页账
`effective_decisions` 给出的该 `packet_hash` 生效裁决页里至少一张 `signoff_human` 且
`public.decision == "sign"`（被撤不算；`signoff_delegated` 不算）。页根／包仓／声明任一
读不到、形态不对、`effective_decisions` 报失效撤单红单 → 判红（失败关闭）。只读：不写页根、
不写包仓、不调 `signoff`。影子态印 `[硬编码·影子] 基线件未签：<原因>` 并照旧退出 0；
真拦态「未签」与既有红一样非零退出。

**首建口子（第十二批）**：仅当 HEAD 里**确无**已提交的基线件（`cat-file -e` 证实，
不是别的原因取不出）才允许 `--baseline-update` 建第一份基线；`--reason` 必填（缺＝
用法错退出 2）、落进基线件 `reason` 栏留痕。HEAD 已有基线件时行为不变（三闸照卡）。
键表缺席时不可建（基线件落位未定，拒写）。

**读数三栏（影子回放分三类用）**：设备输出 `growth`（真拦：逐条列件、类、行）、
`exempted`（已登记豁免：件、类、行号、豁免理由）、`verdict=判不出`（附原因）。

## 3. 判法一：检查类闭集与逐类判据（每类都有正例与负例）

类闭集（计数口径，只增不减＝基线上涨要理由）：

| 类 | 判据 | 正例 | 负例 |
|---|---|---|---|
| `level_count` | 数层级换写法：`parents[N]`／`.parent` 连写 ≥2 段／`dirname` 套两层及以上／对 `__file__` 取 `.parent` 或 `dirname` | `Path(__file__).resolve().parent.parent / "x"`；`os.path.dirname(os.path.dirname(__file__))` | `Path(__file__).resolve()`；`Path("a").parent` |
| `key_rel_composed` | 键＋相对名拼完整位置（严判见 §4） | `PATHS.get("core_law") / "cli-registry.toml"` | `PATHS.get("core_law")`（纯键） |
| `segment_rebuild` | 拆段重拼：字面段拼成位置串（`"core" + "/law"`；`X / "段"` 布局段） | `"core" + "/law"`；`root / "core"` | `"core"` 单独一段（裸名不是位置） |
| `resolve_rel_pin` | `rel()` 取现名再 `resolve_rel()` 钉回老位（假按键） | `PATHS.resolve_rel(PATHS.rel("gates_src"))` | `PATHS.rel("gates_src")`（只取串） |
| `getattr_fallback` | `getattr` 兜底值是位置串 | `getattr(x, "p", "core/law/a.toml")` | `getattr(x, "p", None)` |
| `pathreg_error_swallow` | `except PathregError` 后换路径或置 `None` 继续（不重抛） | `except PathregError: p = Path("core/law/x.toml")` | `except PathregError: raise` |
| `path_read_required` | 用 `path()` 读必需件（`path()` 只许写入目标／缺件如实报缺两用）**——按类的本意判（R202）：读必需件要走**查件**的取法** | `PATHS.path("core_law").read_text()` | `PATHS.path("generated")`（写入目标）；`PATHS.get("core_law").read_text()` |
| `root_var_concat` | 仓根变量拼非常量字符串 | `ROOT / name` | `ROOT / "core"`（常量段） |
| `law_position` | 法源位置串：**要么对上键、要么在例外表，没有第三种**（见 §5） | 对不上键也不在例外表的串 | 落在某目录键 current 之下的串 |
| `law_command` | 法源命令串带仓内路径（`check`/`cmd`/`command`/`repro`/`run`/`script` 键值里带 `py/`…） | `check = "python3 py/foo.py"` | `check = "verify_structural_only"` |
| `env_override` | 给**没有 `env` 栏**的键设 `SIH_*` 环境变量（零容忍） | 设某无 env 栏键的 `SIH_*` | 设已有 env 栏键的 `SIH_*` |
| `unregistered_cli` | 册外程序：**判据调 `guide` 的册盘对表，不另立** | `guide --check` 报「册外有 CLI」 | 无册外 CLI 时 |
| `wake_segment_slash` | **唤醒面取位调用的字符串实参里含「/」**（多段写进单参）——运行时 pathreg 必拒（「非法路径片段」），静态面原先无人报 | `_wake.path_join('core_law','a/b')` | `_wake.path_join('core_law','a','b')`（一段一个参数） |

计数口径：逐件逐类计数（每件每类一个数）；`--staged`/`--rev` 逐件比：
任一类**涨即红**；**新件有任何命中即红**；**删行不罚**；**同数替换即红**
（`same_count_swap`：同件同类计数没涨、但字面集里冒出旧侧没有的字面，带件、类、行号、
新增字面；显示截断到 120 字符）。计数已涨的仍走 `file_growth`（不重复记）。

### 3.1 唤醒面取位＝新写法（明文口径，B-28a）
**判据**：调用形如 `_wake.<fn>(...)`／`desk_wake.<fn>(...)`，其中
`fn ∈ {path, path_join, rel, path_unchecked, optional}`。

- 这类调用的**字符串实参是键与片段**，**不是仓位置字面** ⇒ **不计入任何既有类**
  （`position_literal`／`key_rel_composed` 等一律不计）。依据：键与片段都在键表里对着，
  拼不出「自己找仓位」的位置串。
- **但实参里含「/」的**（＝多段写进单参）⇒ 计入新类 **`wake_segment_slash`**：
  pathreg 运行时会拒这种写法（`PathregError 非法路径片段 'a/b'`），静态面原先无人报。
- 一段一个参数（`_wake.path_join('键','a','b')`）**不计** `wake_segment_slash`（合法）。
- 计数口径与其它类一致：逐件逐类一个数；涨即红（影子态只报不拦）。

### 3.2 「读件前须查件」对唤醒面怎么判（R202）

**类的本意**：读**必需件**要走**查件**的取法——查件形缺件即抛（登记面 `pathreg.get` 抛
`PathregError("missing_path", …)`），不查件形会把「缺件即红」偷换成「缺件也不管」。

**唤醒面五种取法的真义**（亲核依据）：

| 取法 | 实现 | 查不查件 |
|---|---|---|
| `_wake.path(key)` | `py/desk_wake.py:103` → `pathreg.get`（`pathreg/__init__.py:172`） | **查**：键 `on_missing=fail` 且缺件 ⇒ 抛 `missing_path` |
| `_wake.path_join(key, *parts)` | `desk_wake.py:113` → `pathreg.join`（`pathreg/__init__.py:209`＝`get(key).joinpath(…)`） | **查**（查键自身；最终拼出的位不查） |
| `_wake.path_unchecked(key)` | `desk_wake.py:108` → `pathreg.path`（`pathreg/__init__.py:192`） | **不查**（只解析） |
| `_wake.optional(key)` | `desk_wake.py:128` → `pathreg.optional`（`pathreg/__init__.py:187`） | **不查**（缺件回 `None`，不抛） |
| `_wake.rel(key, *parts)` | `desk_wake.py:123` → `pathreg.rel`（`pathreg/__init__.py:214`） | **不碰盘**（只回仓根相对串） |

**判法**：
- 接收者是**唤醒面**时：**查件形**（`path`／`path_join`）后面接读件＝**已走查件取法，不计入**；
  **不查件形**（`path_unchecked`／`optional`）后面接读件＝**计入**。
- 接收者是**登记面**（`PATHS` 之类）时：**一律照旧**（`path` 接读件照旧计入）。
- `rel` 不在这一类的话下（不碰盘）。
- **「接收者是唤醒面」按名认**：接收者是名字 `_wake`／`desk_wake` 的调用（仓内约定；别名的
  `import desk_wake as dw` 认不出——按 R202 的「按名认」口径，本设备只认这两个名）。

### 3.3 「什么算位置」的用途判据（裁定 `core/law/rulings/hardcoding-guard-scope.md` §一）

`position_literal` 与 `segment_rebuild` 只算**拿去定位仓内件**的串：做**件内**流向判定
（函数内＋模块级常量；不跨件、不跨进程）。三条口径只放宽「不计」，**不放宽任何「计」**；
`EXEMPTIONS` 表不因本条增减，别的类判据不动。

| 口径 | 判据 | 正例 | 负例 |
|---|---|---|---|
| 用途（`position_literal`） | 字面或其所在变量／容器／拼接式**流到**汇点才计；汇点＝`Path(...)`、`/` 拼路径、`open`、`read_text`／`read_bytes`／`write_text`／`write_bytes`、`glob`／`rglob`／`iterdir`、`exists`／`is_file`／`is_dir`、`mkdir`／`unlink`／`rmdir`／`rename`、`shutil.*`、`os.path.*`、`sqlite3.connect`、`subprocess.*` 的 `cwd=` | `open('core/law/x.toml')`；`p = 'core/law/x.toml'` 后 `Path(p).read_text()` | `print('core/law/x.toml 找不到')`（报错文案） |
| 判不出（`position_literal`） | 流到文本汇（`print`／日志／异常消息／断言消息）以外的、做不出结论的一律**照旧计**：传给未知函数、被 `return`、存进对象或类属性、跨函数取用、**模块级名字件内从未被读**（模块级名字可被别的件 import，件内流向判不出） | `p = 'core/law/x.toml'` 后 `run(p)`；`return 'core/law/x.toml'`；类体里 `rel = 'core/law/x.toml'`；模块级 `MSG = 'core/law/x.toml'` 件内从不读 | 函数内局部名字赋了从不读（出不了函数）＝不计 |
| 临时目录基底（`segment_rebuild`） | `X / '段'` 里 `X` 由 `tempfile.TemporaryDirectory()`／`mkdtemp()` 派生（含 `Path(tds)` 一步包装与由它再赋值的名字）＝不计；基底是形参／属性／动态根＝判不出，照旧计 | `with TemporaryDirectory() as td:` 后 `Path(td) / 'core'`；`td = Path(mkdtemp())` 后 `td / 'core'`（均不计） | `ROOT = Path('/srv/r')` 后 `ROOT / 'core'`；形参 `def f(root): return root / 'core'`（均计） |
| 仓外绝对路径（`position_literal`） | 字面是绝对路径、且不在仓根之下、后缀也不对上任何键 `current`／布局段的＝不计 | `open('/Users/someone/other-project/.venv/bin/python')` | `open('/srv/fixture-repo/core/law/x.toml')`（本仓根之下）；`open('/Users/…/sihankor/core/law/x.toml')`（后缀对上布局段） |

## 4. 判法二：键＋相对名的甲／乙严判（R96.2②）

键＋相对名拼出来的**现位** L＝键 `current`＋相对名段；**实去** T＝键 `target`＋相对名段。
搬迁表＝键表里 `current≠target` 的行（仓内唯一搬迁事实面）。

- **甲（被搬走的前缀）**：搬迁表里有一行要搬走这个凑出来位置的一段前缀（取最长一行 `old≠new`），
  则应去处 E＝`new`＋L 去掉 `old` 的尾巴；**T≠E 即违规**。
- **乙（搬完分家）**：凑出来的是目录，且表上登记在它底下的行**全被搬走**（一件不留）；
  底下有「留」的行即合法（不违规）。「留行」证据两条：①键表里登记在它底下、且
  `current == target` 的行；②被扫树上有件落在它底下、而键表**没登记**它（表上没搬它＝留）。

**搬迁表（设备自己算，不引外部文件）**：以键表（`core/paths.toml`）的 `current→target` 行为搬迁行，
并由文件级行**机械派生父目录粒度**的搬迁行（条件：①真搬；②源与目标末段同名；③同一父目录
**至少两行且一致**搬到同一目标父目录；④该父目录本身没有键行）。派生只为甲判据提供
「前缀被搬走」那一层；无唯一去处即不派生（不猜）。

链尖读数（树尖 `4cefed49`，本设备现算）：`key_rel_composed` 命中 **0**——R96.1① 已把
`py/evolution.py` 的「generated 键＋字面子路径」改成按键取，参考实现当年报的 6 处／2 件
（`py/evolution.py` ×5、`py/transcriber.py` ×1）在 R96.1① 修完后应为 0。

链尖读数（参考实现口径，同语义）：判定 131 处、违规 6 处／2 件。

**补上参考实现没追的缺口**：模块级别名——`GEN = PATHS.join(…)` 之后再 `GEN / "x"`，
本设备按同语义追（级别名表在扫件时先收模块级赋值，再判续接位置）。

## 5. 判据三：例外表只做精确匹配（R96.2①）

例外表（`[[declared_exception]]`）**只做精确匹配**：去尾斜杠后整串相等才算豁免；
`kind` 栏说的是「这个字面是什么」（通配式／绝对路径／外部位置／不是路径／模型块），**不是「它盖住什么」**——
glob 条目只豁免**它自己那个字面**，绝不放大到别的串。

负例：`generated/foo` **不被** `generated/**` 豁免（精确匹配下 `generated/foo` 不在例外表里）。

法源位置串的合法判据只有两条：**对上键**（等于某文件键 `current`，或落在某目录键 `current` 之下）或
**在例外表**（精确匹配）；没有第三种。例外表的条目数与类别分布随基线件留痕；
**例外表加一条＝基线上涨**（要 `--reason`）。

## 6. 判据四：法源命令串（R96.2④）

法源件里 `check = "… py/… …"` 这类带仓内路径的**命令行**，作为**新登记的一类**进基线与计数口径：
现读数 **38 行**（35 处 `py/`、3 处 `lean/`）。**只降不升**——本批只计不改（基线记下现值，
后续只许不涨）。

## 7. 判据五：位置覆盖只认登记了的（R96.2③）

测试与程序给**没有 `env` 栏**的键设 `SIH_*` 环境变量＝违规（**现 0 处，进零容忍**）。
判据：键表该键 `env` 栏为空，而代码里设了 `SIH_<该键大写>`。

## 8. 合法登记位（逐行豁免＋每行写理由）

豁免表在本件内（`EXEMPTIONS`），逐条带理由：

| 位置 | 豁免理由 |
|---|---|
| `py/boot.py` 单锚一行 | 引导件唯一锚：root 设备入口（登记位，全仓唯一） |
| `toolkit/devices/root/src/root_resolver.py` 的 `PATHREG_SRC_REL` 一行与它自己的 `MARKER_SETS` | root 设备本职数据：pathreg 落位与 canonical marker 组合（登记位） |
| `toolkit/shared/pathreg/src/pathreg/__init__.py` 的 `REGISTRY_REL` 一行 | 共享库 pathreg 本体：路径源件登记位（登记位） |
| `core/paths.toml` 整件 | 路径源件整件豁免：键表与例外表本体即登记面（登记位） |
| 本设备自测里的负例逐件登记 | 负例故意含违规写法（逐件登记） |
| 本设备本体逐件登记 | 判据实现含判据字面与示例（逐件登记） |
| `runtime/tests/test_code_probe.py` 的沙箱布局行（32 行／37 处命中：64、87、88、93、95、99、103、104、108、116、117、126、134、135、136、138、143、144、146、150、151、155、156、159、168、169、173、181、182、190、209、212） | **测试沙箱内的微缩仓布局，非本仓位置**（ZCode 批准·第十二批甲段 2(b)）——该件在临时目录里造一个微缩仓（`py/a.py` 等）喂判重器，那些位置串不是本仓位置；行号随件变，件一改须重核本行 |
| `runtime/tests/test_gates.py` 的**被测字面量**（96, 97, 199） | **测试数据**：门表把「py/ 子包件」转模块形的**被转换对象**——改了就测不到（第十二批乙一段·断言搬进 gates 自测面） |
| **legacy 引导两行**（类级一条登记）：`REPO = Path(__file__).resolve().parents[2]` ＋ `sys.path.insert(0, str(REPO / "py"))` | legacy discover 跑法下每个测试件都有的标准引导；裁为**登记在册的例外**——**每件至多一段、且只有这两行**；别处再出现位置字面即红。计数口径：**按件计数封顶、不随新件增长**（每件这段至多一行豁免记录；测试改经 runner 跑之后这段即删——豁免数随之减少，不许涨）。负例：①同一件里出现**第二段**引导 → 红；②引导段里多出**第三行**位置字面 → 红 |

## 9. 本批只计存量不拦的三类

跨设备 import、按路径字面起子进程、测试直接 import 设备三类**本批只计存量**：
归属表 `dispatch` 列＋「待开口」注解算已登记存量；本批不因此判红。

## 10. 兼容与到期

- 本批**不装影子钩子段**（等注册表行并主干后再装）；`py/hooks/` 现行行为不动。
- 影子→真拦的开关＝环境变量 `SIH_HARDCODING_GUARD_MODE=block`（用户点头后才切）。
- 兼容到期批次沿用 `P6`。

## 11. 现成草稿（注册表行并主干后原样落）

### 11.1 门表行（落 `py/gates.py` 的 `GATES` 表）

```python
("硬编码拦截", "hardcoding-guard", ["--rev", "HEAD"]),
```

- 门名「硬编码拦截」；命令名 `hardcoding-guard`（注册表行同名）；固定参数 `--rev HEAD`（扫已提交树）。
- 与注册表 `in_gates = true` **同批**落（`gates.py` 的双向对齐查：册上 `in_gates=true` 的行必须恰被 `GATES` 引用一次）。
- 落位顺序：注册表行（`in_gates=true`）＋ `GATES` 行**同批**；只落一边即红。

### 11.2 注册表行（`core/law/cli-registry.toml`，并主干后把 `in_gates` 改 true）

```toml
[[cli]]
name = "hardcoding-guard"
path = "toolkit/devices/hardcoding-guard/src/hardcoding_guard.py"
usage = "硬编码拦截器（hardcoding-guard）——查新增硬编码位置串：按类逐件比基线计数，涨即红（先影子态只报不拦）。"
in_gates = true
note = "硬编码拦截器收编批（2026-12-08）：影子态已跑过读数，用户点头后改 in_gates=true 并随门表行入 GATES"
```

- 与备签分支那一行**同名同 path 同 usage**；差别只有 `in_gates`（false→true）与 `note`（登记批→收编批）。
- `usage` 逐字取设备头注释首行（改头注释首行须同批改注册表）。

### 11.3 常驻测试（落 `runtime/tests/test_hardcoding_guard.py`）

```python
"""硬编码拦截器常驻测试：判据逐类正负例＋基线棘轮＋影子态行为。"""
```

- 落位照 `runtime/tests/` 既有同类件的落位与命名（`test_*.py`，仓根 `sys.path` 加 `py/`）。
- 覆盖：
  1. 每类一正一负（判据一节的表逐行钉住）；
  2. 甲／乙严判各一例（`key_rel_composed` 判红／判不红）；
  3. 模块级别名缺口一例（`GEN = PATHS.join(…)` 后 `GEN / "x"` 也要算）；
  4. 例外表精确匹配一例（`generated/foo` **不**被 `generated/**` 豁免）；
  5. env 栏零容忍一例（给无 `env` 栏的键设 `SIH_*` ＝红）；
  6. 基线棘轮一例（计数上涨时 `--baseline-update` 拒写）；
  7. 影子态一例（涨了只打印、不改退出码）。
- 跑法：`env PYTHONPATH=py python3 -m unittest discover -s runtime/tests -p test_hardcoding_guard.py -v`。

### 11.4 设备自测（落 `toolkit/devices/hardcoding-guard/tests/test_hardcoding_guard.py`）

除既有的「每类一正一负」外，**更正十二**补两组（夹具＝一次性临时 git 仓）：

- **旧侧口径五型**（修前红／修后绿）：
  1. 在基线版提交上跑 `--rev` → 增长 0、新件 0；
  2. 基线后被清过的件，暂存区加回命中 → 红（0→n 涨）；
  3. 全新件带命中 → 红（新件零容忍）；
  4. 基线时 0 命中的老件现在带命中 → 红，且**按「涨」比**（新件表须空）；
  5. 删掉的件不报（删行不罚）。
  另加：**基线版树取不到 → 明报「判不出」并非零退出**；`--against` 逐笔看一例。
- **棘轮两型**：先删旧件再建 → 拒写；带命中的新件在树里 → 拒写。
  另加：**棘轮旧值取 HEAD 里已提交的基线件**（工作树里的件被手改抬高上限也拒写）。

同数替换批补四组（夹具＝一次性临时 git 仓；签核组造页用共享库纯函数 `build_page`，
页根注入不写盘、不碰生产；包仓／声明件住临时目录）：

- **同数替换 3 例**：计数持平、字面换一条 → 红（红类 `same_count_swap`）；只删一条字面 → 不红；
  计数涨 → 仍走 `file_growth`（不重复记）。
- **字面进基线 2 例**：新基线出现旧基线没有的字面 → 拒写（「字面集」）；`--repin` → 可写且记 `repin: true`。
- **旧版式 `@1` 3 例**：影子态只报（明报「基线旧版式：判不了同数替换」）退出 0；真拦态非零；
  无 `--repin` 拒写。
- **基线件须有人签 5 例**：未签 → 红；已签（临时页链 genesis→人签页＋对应包）→ 绿；
  被撤 → 红；声明值与基线件不符 → 红；包仓缺件 → 红。

- 跑法：`env PYTHONPATH=py python3 -m unittest discover -s toolkit/devices/hardcoding-guard/tests -p test_hardcoding_guard.py -v`。
