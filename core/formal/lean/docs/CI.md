# lean/analysis CI 与共享缓存接法

本件回答四件事：**冷机第一次怎么准备、热机怎么跑、缓存放哪怎么清、分析档构建怎么进 P6 的门。**
所有命令单条直跑；禁 `2>/dev/null` 吞错误；任何「没编过」都不许报绿。

## 〇、一句话读数（本机 macOS arm64，2026-12-02 实测）

| 场景 | 耗时 | 联网 | 落盘 |
|---|---|---|---|
| 冷机首装（克隆依赖＋下载 mathlib 缓存） | **约 50 分钟** | 是，下载 9044 文件／约 6.8 GB | 共享缓存 7.2 GB |
| 全新工作树，共享缓存已热（装配＋`lake build`） | **装配 0.03 秒＋构建 18.1 秒** | **否**（0 次网络调用） | 本工作树 `.lake` 仅 4.1 MB |
| 同一工作树复跑 `lake build` | **1.4 秒**（1722 job 全 replay） | 否 | — |

> 关键：7.2 GB 的 `.lake/packages` **全仓只留一份**，住仓外；每个工作树只留一个符号链接和几 MB 的本地构建产物。
> 验收详见 `experiments/rigs/mathlib_cache/ACCEPTANCE.md`。

## 一、冷机第一次准备（只做一次，约 50 分钟）

前置：`elan`（`~/.elan/bin` 在 PATH）、`git`、约 10 GB 空闲磁盘。
工具链不用另装——包内 `lean-toolchain` 钉 `leanprover/lean4:v4.35.0`，`lake` 首次会自动装。

```bash
# 在任一工作树根跑：缓存为空时脚本自己走冷机首装，装完收进共享缓存
experiments/rigs/mathlib_cache/setup_shared_cache.sh --worktree "$PWD"

# 等价的裸命令（脚本冷路径内部就是这两条）：
cd lean/analysis
lake update          # 克隆 mathlib 及传递依赖，生成/校验 lake-manifest.json
lake exe cache get   # 下载 mathlib 官方预编译 olean（9044 文件，最大头）
```

### 下载量与耗时（实测）

- `lake update`：克隆 mathlib＋aesop／batteries／Qq／plausible／proofwidgets／importGraph／LeanSearchClient／Cli；本机代理下约 **1.5 MB/s**。
- `lake exe cache get`：9044 个文件，解压后约 **6.8 GB**；全部命中时输出 `No files to download`（约 12 秒）。
- 合计 `.lake` 约 **7.2 GB**、墙钟约 **50 分钟**。慢在下载，不在编译。

### 失败与重试（照做，不要静默降级）

1. **git 拉取失败**（`SSL_ERROR_SYSCALL`、断网）：重跑 `lake update`。它是增量续传，不会从头克隆；最多重试 3 次，间隔 30 秒。
2. **`cache get` 失败**（缓存服务不可达／哈希未命中）：先原样重试 1 次；仍失败就**停**，不要退化成「从源码编 mathlib」（数小时级）。
   把退出码和错误原文留在日志里，报黄不报绿（见 §四）。
3. **工具链下载失败**：检查 `~/.elan`；无缓存且装不上＝该次 CI 红，不许假装通过。
4. 任何一条命令都**直接看退出码**；不要用管道吞掉（`cmd | tail` 必须配 `set -o pipefail` 或分开跑）。

## 二、热机：新开工作树怎么跑（每棵树约 20 秒）

```bash
# 1) 新工作树建好后，先装配共享缓存（幂等；已装配则 0.03 秒返回）
cd /path/to/new-worktree
experiments/rigs/mathlib_cache/setup_shared_cache.sh --worktree "$PWD"

# 2) 单命令直跑验收
cd lean/analysis
lake build
```

- 脚本把 `lean/analysis/.lake/packages` 换成指向共享缓存的符号链接；`.lake/build` 仍按工作树本地生成。
- **换 mathlib 版本**（改 `lakefile.toml` 的 rev 或 `lake-manifest.json`）会自动换缓存键：旧键缓存保留可回滚，新键没有就重新播种／冷装。
- **并发**：脚本用 `$SIH_LEAN_CACHE/.mathlib-cache.lock` 串行化装配；多工作树同时 `lake build` 只读共享缓存，安全。只有一个例外：**不要**在两个工作树同时跑 `lake update`（会改依赖检出）。

### 「不联网」怎么验（可复跑）

用假 `curl`/`wget`/`ssh` 挡网络、真 `git` 记录调用：

```bash
SHIM=$(mktemp -d)
for c in curl wget ssh scp; do
  printf '#!/bin/sh\necho "NET-BLOCKED: %s $*" >> "$SHIM/log"\nexit 127\n' "$c" > "$SHIM/$c"
  chmod +x "$SHIM/$c"
done
printf '#!/bin/sh\nprintf "GIT: %%s\\n" "$*" >> "$SHIM/log"\nexec /usr/bin/git "$@"\n' > "$SHIM/git"
chmod +x "$SHIM/git"
cd lean/analysis
env PATH="$SHIM:$HOME/.elan/bin:$PATH" lake build
cat "$SHIM/log"   # 只应出现 git remote get-url / rev-parse / diff 等本地调用，不应有 NET-BLOCKED
```

本机实测：18.07 秒、退出 0、`NET-BLOCKED` **0 次**；`git` 只被调用 `remote get-url origin`、`rev-parse --verify HEAD`、`diff --exit-code HEAD`（全本地）。

## 三、缓存位置、键与清理

### 位置

| 件 | 路径 | 说明 |
|---|---|---|
| 共享包缓存根 | `$SIH_LEAN_CACHE`，缺省 `~/.cache/sihankor/lean` | 仓外；`SIH_LEAN_CACHE=/path` 可改 |
| 单版本缓存 | `$SIH_LEAN_CACHE/mathlib/<key>/packages` | `<key>`＝`lean-toolchain`＋`lake-manifest.json` 联合 sha256 前 16 位 |
| 工作树链接 | `<worktree>/lean/analysis/.lake/packages` | 指向上面那格；`.gitignore` 已忽略 `.lake/` |
| 工作树本地产物 | `<worktree>/lean/analysis/.lake/build` | 只含本包 2 个模块，约 4 MB |

### 键为什么这么定

`<key>` 同时吃工具链与依赖锁。**manifest 换了 rev 而键不换＝拿旧 revision 的 olean 冒充新 revision（假绿）**，所以升级 mathlib 必须换键，脚本自动做。

### 清理策略

- **保留当前键＋至多 1 个上一版键**（回滚用）。两版约 14.4 GB；确认不再回滚后删旧键：
  ```bash
  du -sh "$SIH_LEAN_CACHE"/mathlib/*          # 先看
  rm -rf "$SIH_LEAN_CACHE/mathlib/<旧key>"    # 确认没有工作树链接到它再删
  ```
- 删前查引用（有输出就说明还有工作树在用，别删）：
  ```bash
  find /Users/moc/workspaces/SiAgent -path '*/lean/analysis/.lake/packages' -type l \
    -exec readlink {} \; | grep '<旧key>'
  ```
- **不要在构建进行中删缓存**；不要删 `~/.elan`（工具链，约 3 GB，跨版本共用）。
- 磁盘水位：保留 2 键约 15 GB；低于 10 GB 空闲时先清旧键再开新版本。

## 四、P6 收口方案：分析档构建怎么进门（可直接照做）

> 本批**只写方案，不改 `py/gates.py`、不改 `py/certificates.py`**；代码由 P6 收口统一落。
> 下面给到「改哪个文件、哪个函数、字段长什么样、黄怎么显示、欠账怎么记」。

### 4.1 挂到哪道门：**证书门（`py/certificates.py`）**，不新增第 29 道门

理由：

1. 证书门已经是「有证必绿」的 Lean 验货口，分析档证明就是证书的一种；目录制（`core/law/axioms/analysis/`）也由它按 proof 路径分档。
2. 它已有 `env_missing`（环境缺件，非证明失败）与 `check_failed`（真跑不过）的分离语义——**「缓存缺失」正好归 `env_missing` 家族，天然是黄不是红**。
3. 新增门要动 `GATES` 表、CLI 注册表、门面册、接门钉面四处，P6 面太大；挂在证书门只动一个文件。

### 4.2 代码落点（P6 照改）

在 `py/certificates.py` 新增一段，`main()` 里在证书循环之后、`emit(...)` 之前调用：

```python
# 常量
ANALYSIS_DIR = ROOT / "lean" / "analysis"
ANALYSIS_SENTINEL = ANALYSIS_DIR / ".lake/packages/mathlib/.lake/build/lib/lean/Mathlib.olean"
ANALYSIS_TIMEOUT = 300
ANALYSIS_YELLOW = "⚠ 分析档构建欠账"
ANALYSIS_DEBT = ROOT / "core/law/analysis-build-debt.ndjson"

def analysis_build() -> dict:
    """三态：built（真编过，绿）／skipped（环境/缓存缺，黄）／failed（真编不过，红）。
    绝不返回「没跑但绿」。"""
```

判据顺序（**fail-closed**，先查再跑）：

1. 工具链：`lake` 可执行（`shutil.which`），`lean-toolchain` 钉的版本在 `~/.elan/toolchains`；
   缺 → `skipped`，`reason="toolchain_missing"`。
2. 缓存键与在位：`.lake/packages` 能解析到目录、`mathlib` 子目录在、键＝当前 manifest 计算值；
   缺/不符 → `skipped`，`reason="cache_missing"`。
3. 缓存完整性哨兵：`ANALYSIS_SENTINEL`（`Mathlib.olean`）在，且 `mathlib` 的 git HEAD 等于 manifest 的 rev；
   缺 → `skipped`，`reason="cache_incomplete"`。**这一步挡住「缓存半套，一跑就联网补 50 分钟」**。
4. 过完 1–3 才真跑：`subprocess.run(["lake","build"], cwd=ANALYSIS_DIR, timeout=ANALYSIS_TIMEOUT)`。
   - 退出 0 → `built`；
   - 退出非零 → `failed`（红）；
   - 超时 → `skipped`，`reason="timeout"`（黄，记欠账；超时多半是缓存没命中）。
5. 无论哪种，**都不读、不写网络**；不跑 `lake update`、不跑 `cache get`（补缓存是人的显式动作，见 §一）。

### 4.3 「降黄不报绿」怎么显示

- 证书门 JSON（末行上一行）新增字段，**状态名不许叫 ok**：
  ```json
  {"analysis_build": {"state": "skipped", "reason": "cache_missing",
                      "manifest": "6fbccd97db20586f", "debt": 2, "duration_s": 0.0},
   "yellow": ["分析档未验：cache_missing"]}
  ```
  成功时 `state="built"`；失败时 `state="failed"` 并进 `failed` 红因（红因新增 `analysis_failed`，与 `check_failed` 分开计数）。
- stdout **黄行**（与证据欠账同族，不改退出码）：
  ```
  ⚠ 分析档构建欠账 2 笔（最近 cache_missing·欠 3 天·manifest 6fbccd9）——分析档未验，不报绿
  ```
  位置：在现有「公理证据欠账」行之前；若两者都有，末行仍是一条 `⚠` 提醒，符合「末行恒提醒」惯例。
- `py/gates.py`（**P6 改**，本批不动）：读 `detail["yellow"]`，该门打印 `[WARN] 证书` 而不是 `[PASS] 证书`，退出码仍按红决定。
  这就是「降黄不报绿」的机械面：**黄不绿、黄不红、但必须露脸**。没有 `yellow` 字段时行为逐字节不变（旧门不受影响）。

### 4.4 「跳过一次」怎么记一条证据欠账

只追加账本：`core/law/analysis-build-debt.ndjson`（schema 与 `gate-ledger.ndjson` 同风格，逐行 JSON、只 append、不改旧行）。

每次 `skipped` 追加一行：

```json
{"schema":"analysis-build-debt@1","ts":"2026-12-02T18:00:00Z","kind":"skip",
 "reason":"cache_missing","commit":"<HEAD>","manifest":"6fbccd97db20586f",
 "toolchain":"leanprover/lean4:v4.35.0","host":"<hostname>","detail":"..."}
```

`failed` 追加 `kind:"fail"`（红，也留账）；真编过时，**只有存在未清欠账才**追加一行 `kind:"built"` 作为清偿：

```json
{"schema":"analysis-build-debt@1","ts":"...","kind":"built","commit":"<HEAD>",
 "manifest":"6fbccd97db20586f","duration_s":18.07}
```

读数规则（现算，不手维护）：

- 欠账笔数＝同一 `manifest` 键下，最后一条 `built` 之后的 `skip`＋`fail` 行数（无 `built` 则全算）。
- 欠账年龄＝最早未清 `skip` 的 `ts` 到今日天数。
- 提示只列最近 1–3 笔，避免长串刷屏；完整账在 ndjson 里可查。

**为什么不是每次跑都写**：只在 `skipped`/`failed`/「有欠账时的 built」写，正常绿跑零写入，不制造每日脏树；这与现有门禁台账「跑门落一行」的既有做法同族，P6 可决定是否并入 `gate-ledger`，但**不要**改成内存态（重跑即丢＝没账）。

### 4.5 P6 收口验收清单（机械可复算）

1. `cd lean/analysis && lake build` 退出 0（本批实测 18.1 秒）。
2. 移走 `.lake/packages`（或指到空目录）后跑 `python3 py/certificates.py`：
   - 退出码仍 0；
   - stdout 出现 `⚠ 分析档构建欠账`；
   - JSON `analysis_build.state == "skipped"`、`yellow` 非空；
   - `core/law/analysis-build-debt.ndjson` 多一行 `kind:"skip"`。
3. 恢复缓存再跑：`state == "built"`，账本多一行 `kind:"built"`，黄行消失。
4. 在分析档里写一个必错证明（如 `theorem bad : 1 = 2 := rfl`）再跑：退出码 1，`state == "failed"`，红因 `analysis_failed` 计数 1——**真编不过必须红，不许降黄**。
5. `python3 py/gates.py`：分析档 skipped 时证书门显示 `[WARN]`，全门退出码与基线一致；built 时恢复 `[PASS]`。
6. 负例自证：`py/certificates.py --selftest` 增加三型（cache_missing 黄、真错红、built 清账），随门常跑。

## 五、CI（GitHub Actions）接法

仓内暂无 `.github/`；下面片段可直接用。**缓存两层**：elan 工具链（约 3 GB）＋共享包缓存（7.2 GB）。键必须含 `lake-manifest.json` 哈希。

```yaml
jobs:
  analysis:
    runs-on: ubuntu-latest
    timeout-minutes: 90
    steps:
      - uses: actions/checkout@v4
      - name: elan
        run: |
          curl https://raw.githubusercontent.com/leanprover/elan/master/elan-init.sh -sSf | sh -s -- -y --default-toolchain none
          echo "$HOME/.elan/bin" >> "$GITHUB_PATH"
      - uses: actions/cache@v4
        with:
          path: |
            ~/.elan
            ~/.cache/sihankor/lean
          key: lean-${{ runner.os }}-${{ hashFiles('lean/analysis/lean-toolchain', 'lean/analysis/lake-manifest.json') }}
          restore-keys: lean-${{ runner.os }}-
      - name: 装配共享缓存（命中则秒回；未命中走冷装，约 50 分钟）
        run: experiments/rigs/mathlib_cache/setup_shared_cache.sh --worktree "$GITHUB_WORKSPACE"
      - name: 构建
        run: cd lean/analysis && lake build
      - name: 隔离闸
        run: python3 lean/analysis/check_isolation.py
```

- **`lake exe cache get` 仍建议在冷装后照跑一次**：脚本冷路径已包含；缓存命中时它按内容哈希补齐缺件，输出 `No files to download` 即秒回。
- `setup_shared_cache.sh --verify` 可直接在 CI 用（装配＋构建＋计时一步完成）。
- 缓存 key 用 `lake-manifest.json` 哈希：manifest 变＝key 变，不会拿旧 rev 冒充新 rev。
- 失败处理遵循 §一：git 重试、cache get 重试一次、工具链失败即红；**`lake build` 非零退出即红**，绝不用 `|| true`。

## 六、本批未做（边界）

- 未改 `py/`、`core/`、`generated/`；§四全部是方案，代码归 P6。
- 未新增 `.github/` 工作流文件（只给接法）；CI 冷启动 50 分钟的真实 runner 读数待首次跑出。
- 共享缓存只在本机 macOS arm64 验证；Linux 上 `cp -c` 不可用，脚本自动退回 `rsync -aH` 全拷（见脚注），功能等价、首次播种较慢。
