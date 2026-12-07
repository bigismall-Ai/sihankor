# T3 缓存脚本加固报告

日期：2026-12-03　工作树：`sihankor-wt-t3-cache`（分支 `fix/cache-script`，基底 `01c6742`）
范围：只动 `experiments/rigs/mathlib_cache/`（脚本、考题、README），未碰 `py/`、`core/`、`lean/analysis/` 源码。

## 一、为什么做

`setup_shared_cache.sh` 实测踩到两个缺陷：

1. 用 `sh` 跑会在原第 108 行 `syntax error near unexpected token '<'`（用了 bash 的进程替换）；
2. 更糟的是它**先改名再失败**：`lean/analysis/.lake/packages` 已被改名留档、链接还没建，
   现场断在半路，分析档证书直接红。

## 二、改了什么

**脚本 `setup_shared_cache.sh`**

- 开头自检 `BASH_VERSION`＋`shopt -qo posix`：非 bash／sh 调用直接报错退出，一行盘都不动。
- 全量预检（只读）：工作树形状、共享根/缓存键路径形态（非目录文件挡路即拒）、
  写入目标可写性、种子存在且含 mathlib、已有目录会不会被覆盖、冷机是否有 lake。
  预检不过＝退出码 1、盘零变化。
- 计划先打印再执行：先列 1/2/3 步，`--dry-run` 到此为止（不建目录、不建锁、不改名、不建链）。
- 执行面登记回滚状态：改名后失败→搬回原位；收养进共享后失败→搬回；克隆先落
  `packages.tmp.<pid>` 再 rename；建链先建临时链、替换失败→删新链、还原旧链；
  回滚结束打印可照抄的「恢复命令」。冷机首装失败会删残件但保留已下载缓存（不白扔 7 GB）。
- 已装配（同键链接正确）路径零写入：共享缓存只读时仍能幂等返回（不再碰 mkdir/锁）。
- 全部 `2>/dev/null` 已移除（哈希工具探测用 `>/dev/null 2>&1` 属正常探测，不吞错误）。

## 三、验收（真实输出）

### 1. `--dry-run` 不动盘

```
$ ls -la lean/analysis            # 跑前：无 .lake
$ bash experiments/rigs/mathlib_cache/setup_shared_cache.sh --worktree . --dry-run
shared-cache: 预检通过（键 6fbccd97db20586f）
  worktree : /Users/moc/workspaces/SiAgent/sihankor-wt-t3-cache
  shared   : /Users/moc/.cache/sihankor/lean/mathlib/6fbccd97db20586f/packages
  计划 1.  : 建符号链接 .../lean/analysis/.lake/packages → .../6fbccd97db20586f/packages（临时链 + 替换，失败回滚）
  dry-run  : 只预演，未改动任何文件
exit=0
$ ls -la lean/analysis            # 跑后：逐行一致
$ ls -la lean/analysis/.lake
ls: lean/analysis/.lake: No such file or directory
```

### 2. 失败回滚（改名后注入故障）

先造一个假本地包目录（含 `FAKE-LOCAL.txt`），在「建链前」注入失败：

```
$ SIH_CACHE_FAULT=before-link bash experiments/rigs/mathlib_cache/setup_shared_cache.sh --worktree .
shared-cache: 本地包目录与共享不同源，改名留档 → .../.lake/packages.local-20261203-081711
setup-shared-cache: 测试故障注入 SIH_CACHE_FAULT=before-link
shared-cache: 装配失败，开始回滚（撤销本次已做的改动）
shared-cache: 已把本地包目录搬回原位：.../.lake/packages
shared-cache: 恢复命令（如需人工核对）：
  mv '.../.lake/packages.local-20261203-081711' '.../.lake/packages'     # 把改名的本地包目录搬回原位
shared-cache: 回滚结束（盘已恢复到执行前状态）
exit=1
$ ls lean/analysis/.lake                       # 只剩 packages，无 .local-* 残留
packages
$ cat lean/analysis/.lake/packages/mathlib/FAKE-LOCAL.txt
fake-local
```

另验两种「真失败」入口：

```
$ bash ... --shared <chmod 555 的空目录>        # 预检拦截，盘未动
setup-shared-cache: 共享缓存目录：不可写：/tmp/t3-ro.ukg2cZ
exit=1
$ ls -la lean/analysis/.lake                    # 仍是指向原键的链接，build/config 未变
```

### 3. 连续跑两次：第一次装配、第二次幂等

```
$ bash experiments/rigs/mathlib_cache/setup_shared_cache.sh --worktree .
shared-cache: 装配完成（键 6fbccd97db20586f）
  link     : .../lean/analysis/.lake/packages -> .../6fbccd97db20586f/packages
7.2G	.../6fbccd97db20586f/packages
exit=0
$ bash experiments/rigs/mathlib_cache/setup_shared_cache.sh --worktree .
shared-cache: 已装配（键 6fbccd97db20586f）→ .../6fbccd97db20586f/packages
exit=0
$ find lean/analysis/.lake -maxdepth 1 -name 'packages.local-*' | wc -l
0                                              # 没有重复改名/重复下载
```

只读缓存下复跑同样幂等：

```
$ chmod 555 ~/.cache/sihankor/lean/mathlib/6fbccd97db20586f
$ bash ... --worktree .
shared-cache: 已装配（键 6fbccd97db20586f）→ ...
exit=0
```

### 4. 恢复后 `lake build` 仍绿

```
$ cd lean/analysis && env PATH="$HOME/.elan/bin:$PATH" lake build
...
Build completed successfully (1722 jobs).
real 12.30
```

### 5. `sh` 调用被拦下（原缺陷 1）

```
$ sh experiments/rigs/mathlib_cache/setup_shared_cache.sh --worktree .
setup-shared-cache: 检测到 POSIX/sh 兼容模式（通常是用 sh 调用本脚本）
  本脚本依赖 bash 特性；请改用：bash experiments/rigs/mathlib_cache/setup_shared_cache.sh ...
exit=1
```

### 6. 单元考题

```
$ python3 -m unittest discover -s experiments/rigs/mathlib_cache -p 'test_*.py' -v
8 tests, OK（新增 dry-run／回滚复原／只读预检拦截／只读幂等／sh 拒绝）
```

## 四、边界与诚实口径

- 回滚验收用 `SIH_CACHE_FAULT=before-link` 注入（脚本内显式的测试钩子），因为真实失败点
  （磁盘写满、权限中途变化）无法稳定复现；同一套回滚代码路径也被「只读共享根预检拦截」
  与单元测试覆盖。
- 建链采用「临时链 → 删旧链 → mv」：`rm` 与 `mv` 之间有微秒级窗口；BSD `mv` 会跟随指向目录的
  旧链（实测会把临时链搬进旧缓存），所以不能直接 `mv` 覆盖。窗口内失败由回滚状态机还原旧链。
- 冷机首装（`lake update`＋`lake exe cache get`，约 50 分钟联网）本次未实跑：本机共享缓存已热
  （键 `6fbccd97db20586f`，7.2 GB），只验证了其前置检查与回滚登记代码；该路径行为与改前一致。
- 共享缓存里另有旧键 `2aa51149a3516958`（7.2 GB），按原设计保留可回滚，未清理。

## 五、提交

- `f446e3d` fix(rig): 脚本加固
- `25b44d0` test(rig): 补考题
- 本报告随收工提交
