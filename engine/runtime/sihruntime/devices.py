"""工具（设备）实现与铭牌。

铭牌三格照 NPL-01：sig（口）、spec（规格）、effect/risk（性质与风险档）。
实现一律受限在会话工作目录（root）内，越界即拒。

风险档：
  auto   ＝ 沙箱内可逆动作（读、跑测试、打补丁、建分支、暂存、回滚），直接放行；
  packet ＝ 写历史（提交），必须人签后才执行。
  push   ＝ 故意不登记：从制度上就不给运行时推远程的能力（AGT-02 会拒）。

批 40-B：`shell`／`background_job` 的铭牌档恒为 `auto`（不换纪元锁表），但**命中
危险模式的那一次调用**由网关按 `packet` 走人签（见 `risk_hits`／gateway.invoke）。
"""
from __future__ import annotations

import ast
import difflib
import fcntl
import fnmatch
import hashlib
import html.parser
import ipaddress
import json
import math
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

from . import blobstore, search_backends
from . import shell_sandbox
from . import workorder as womod
from . import named_deletion as memlaw07      # MEM-07 点名删除律（2026-11-20 删除立法批）
from .canon import canonical_json, sha16
from .fuzzy_replace import fuzzy_replace   # 写饥饿批：old 逐字失败的空白不敏感回退

import boot  # 唯一引导件（R143.1 登记形）：根与逻辑路径的唯一通道。  # noqa: E402

_REPO_ROOT = boot.repo_root(Path(__file__))

# 批 5：按行取回的单次上界。指针卡让模型知道「有东西没看到」，expand 负责把指定
# 行段拿回来；但取回不许成为绕过上下文预算的后门（CTX-22 展开计费），所以单次
# 取回有硬顶：行数与字符数两头同执，超出即截断并在返回里如实标 `truncated`。
EXPAND_MAX_LINES = 4000
EXPAND_MAX_CHARS = 20000

# 批 8B（CTX-20）：定位卡的来源面。抽帧上限与单条目行段上限照 R3-FINAL §二：
#   MAX_FRAMES＝一次失败最多留几帧；LOCATOR_MAX_ENTRIES＝卡上最多几条；
#   MAX_SPAN_LINES＝单条目行段（end-start+1）不超过 60 行（全文件当卡即拒）。
MAX_FRAMES = 8
LOCATOR_MAX_ENTRIES = 3
MAX_SPAN_LINES = 60
# 批 9：测试帧 → 被测源码的一跳扩散。条目行段以定义行为中心取 ±N 行
# （2N+1=41 ≤ MAX_SPAN_LINES，长函数也不越界）。
IMPORT_SPAN_LINES = 20
# 批 10：二跳＝在模块内引用图上从一跳条目再扩散。深度上限 2（tabulate 实测
# 需要经过一条模块级赋值边才能到 _asciidoc_row）；候选只收模块顶层 def/class。
GRAPH_MAX_DEPTH = 2
TASK_WORD_MIN = 3
# 批 12（测试也是上下文）：失败测试源码与断言失败段的取材上限。函数本体不预截
# （账上留的是「这一个测试函数」的原文），总长 2500 字的注入截断在装配面
# （`context.TEST_EVIDENCE_LIMIT`）；失败摘录按 pytest 输出原地截。
# 批 12 修正③：一次跑可能有多条测试同时红（#408 就是 2–3 条），只截第一块会让
# 「注入的源码」和「注入的期望值」说两个测试。窗口放大到能装下前几块，注入时再按
# 测试名切回单块（见 `_excerpt_for`，切出来仍只 40 行）。
FAILURE_EXCERPT_MAX_LINES = 160
FAILURE_EXCERPT_MAX_CHARS = 12000

# 批 42：出网两件与路径枚举的硬顶。全部是**只读**上界，不换纪元锁表。
GLOB_LIMIT_DEFAULT = 200
GLOB_SKIP_DIRS = frozenset({".git", "node_modules", ".venv", "__pycache__"})
FETCH_TIMEOUT = 30
FETCH_MAX_REDIRECTS = 3
FETCH_MAX_BYTES = 2 * 1024 * 1024
FETCH_USER_AGENT = "sihankor-webfetch/1.0"

#: run_tests 子进程钳（盖章批姊妹修 2026-11-15）：180→300。此前 180 从未触顶
# （pytest 形被金标毒化秒死、unittest 形 0 例），布局修复后全套真跑 250s 实测
# （cageq3 验收员 run_tests 三连超时即旧钳）——钳随真跑量级走。300→900（mr5
# 实证 2026-11-17：慢机上 pytest 全套 >300s，验收员五连超时拒收 AGT-03 整局
# 烧穿——钳对齐施工类验收窗 900s，同窗同量级；快机行为不变）。铭牌表必须纯
# 字面量（handbook 渲染器 ast.literal_eval 契约），timeout 字段写字面量 900；
# 与本常量的同值由 test_final_close 的钉子盯住（防两本账漂移）。
RUN_TESTS_TIMEOUT_S = 900

PLATES: dict[str, dict] = {
    "read_file": {
        "sig": "(path, start?, end?) → Text",
        "spec": "读工作目录内一个文本文件；大文件用 1 起始的行号范围只读相关段。只读，不写。",
        "effect": False, "risk": "auto", "timeout": 5,
    },
    "dump": {
        "sig": "(path) → 全文",
        "spec": "一次读工作目录内一个文本文件的**全文**（不设 start/end，不截行）。大文件也照返："
                "结果过长时装配器会把它压成指针卡，再用 expand 按行取回。只读，不写。",
        "effect": False, "risk": "auto", "timeout": 10,
    },
    "expand": {
        "sig": "(ref, start?, end?) → 原文行段",
        "spec": "按行取回指针卡（artifact:<sha16>.json）里的原文；1 起行号，可省 end 表示到末尾。"
                "单次最多 4000 行／20000 字符，超出即截断并标 truncated＋实际范围；只读，不写。",
        "effect": False, "risk": "auto", "timeout": 5,
        # 需要会话物件库（store）：网关分发时注入，模型入参里不许自带。
        "store": True,
    },
    "search": {
        "sig": "(pattern, glob) → 命中列表",
        "spec": "在工作目录内按字面找词；只读，不写。",
        "effect": False, "risk": "auto", "timeout": 10,
    },
    # 批 42（P0 工具面）：glob／webfetch／websearch 只读；webindex 写索引。
    # 四件风险档都是 auto：不写工作区、不发不可逆外部动作。
    "glob": {
        "sig": "(pattern, base=\".\", limit=200) → 文件清单",
        "spec": "按路径模式列文件（支持 *／**／?）；结果相对会话工作区，越界即拒；"
                "默认跳过 .git／node_modules／.venv／__pycache__；路径字典序，"
                "limit 默认 200，超出标 truncated。只读，不写。",
        "effect": False, "risk": "auto", "timeout": 15,
    },
    "webfetch": {
        "sig": "(url, format=\"markdown\", max_chars=20000) → 网页正文",
        "spec": "抓一个 http/https 页面并转正文（markdown＝去 script/style 的朴素文本，"
                "text＝原文）。SSRF 防护：只许 http/https，DNS 解析后逐 IP 拒私网／"
                "环回／保留段，重定向逐跳重验（最多 3 次）；超时 30 秒，体积上限 "
                "2MB，正文按 max_chars 截。返回 url／final_url／status／content／"
                "truncated／fetched_at／sha16。只读，不写文件。",
        "effect": False, "risk": "auto", "timeout": 40,
    },
    "websearch": {
        "sig": "(query, k=8, backend?, freshness?, packs?, lang?) → 搜索结果",
        "spec": "多后端搜索：默认 local＝查我们自建的 SQLite＋FTS5 索引（用 webindex "
                "建索引）；也可选 searxng（需 SIH_SEARCH_URL）或 tavily／brave／exa／"
                "serper（各需对应 API key 环境变量）。选择顺序＝参数 backend > "
                "SIH_SEARCH_BACKEND > local。结果统一为 {title,url,snippet,score?,"
                "published?,engine}，最多 k 条；缺配置即报错，不静默返回空。"
                "packs=[leaf 或 bundle 名] 走跨包检索（各卷独立查→去重→z-score 归一"
                "→重排，降级标 partial／missing_leaves／no_stats）；lang 过滤在 SQL 层。"
                "SIH_SEARCH_RERANK=1 时再做一次词面／新鲜度重排。只读，不写文件。",
        "effect": False, "risk": "auto", "timeout": 40,
    },
    "webindex": {
        "sig": "(op, pack?, url?, sitemap?, dir?, seed?, source_id?, locator?, max_pages?, depth?) → 索引回执",
        "spec": "自研搜索索引四操作：add 加源（url 单页／sitemap 站点地图／dir 本地"
                "文档目录／seed 一组 URL）；crawl 对已加源增量抓取（守 robots.txt 与 "
                "Crawl-delay，单域名串行、间隔≥1 秒，页数上限 200、深度 2、单页 2MB，"
                "只收 html/plain/markdown，URL 规范化＋同内容 sha16 去重，逐页落 "
                "crawl_log）；stats 报文档数／词项数／最近更新／占用字节；drop 删源"
                "（连带文档）。pack=<leaf> 时改在包卷 SIH_WEBINDEX_DIR/webindex-<leaf>"
                ".sqlite 上操作，参数缺省取自包 domain.toml，rights.import_only_hosts "
                "在展开时机械拦截。默认索引 ~/.local/share/sih/webindex.sqlite，"
                "SIH_WEBINDEX_PATH 可覆盖；仓里不存索引文件。",
        "effect": True, "risk": "auto", "timeout": 300,
    },
    "propose_patch": {
        "sig": "(path, old?, new?, new_content?) → 补丁预览",
        "spec": "生成补丁预览（旧哈希／新哈希／diff），不落盘；优先 old＋new 唯一片段替换，也可 new_content 整文件重写。"
                "选笔规则：old ≤20 行且你能逐字引用时才用本件；old 是大段代码（无法保证逐字）→ 改用 write_file 整文件重写。",
        "effect": False, "risk": "auto", "timeout": 5,
    },
    "apply_patch": {
        "sig": "(path, expected_old_sha, old?, new?, new_content?) → 落盘回执",
        "spec": "把补丁写进工作目录的当前分支；先验旧哈希。沙箱内可回滚，故自动放行。",
        "effect": True, "risk": "auto", "timeout": 10,
    },
    # 批 48（TB 零产物根因）：构建工缺一双「写文件的手」——只有 shell 时模型
    # 整场用 `python3 - <<PY` 内联分析，100 轮零产物。两件设备只碰会话工作区，
    # 越界即拒；沙箱内可回滚，故自动放行（与 apply_patch 同档）。
    "write_file": {
        "sig": "(path, content, mode=\"overwrite\", create_dirs=true) → 落盘回执",
        "spec": "把 content 写进工作目录内的文件：mode=overwrite 整体覆盖、append 追加；"
                "create_dirs 缺省 true 自动建父目录。覆盖前若文件已存在，返回 prev_sha16。"
                "返回 {path, bytes, sha16, mode, created}；只写工作区，越界即拒。"
                "选笔规则：大段修改（>20 行或多点散改）的首选——整文件落笔无需逐字引用长片段"
                "（模型引用长片段必漂移，实测教训）；先 read_file 读全文再改写输出。",
        "effect": True, "risk": "auto", "timeout": 10,
    },
    "edit_file": {
        "sig": "(path, old, new, count=1) → 替换回执",
        "spec": "在文件里做唯一片段替换：old 必须恰好出现 count 次，否则拒（错误里写明"
                "实际出现几次）。返回 {path, replaced, sha16}；越界即拒。"
                "选笔规则：old 控制在 20 行内的短片段（逐字引用稳）；大段替换改用 write_file 整文件重写。",
        "effect": True, "risk": "auto", "timeout": 10,
    },
    "run_tests": {
        "sig": "nil → 测试结果",
        "spec": "跑项目自己的测试（pytest 或 unittest 自动识别），输出归一后入账；"
                "失败时附带失败堆栈涉及的源文件 `stack_files`（相对工作目录，CTX-18 取数口径）。",
        "effect": True, "risk": "auto", "timeout": 900,
    },
    # 批 81：探针通道两支笔——模型**自己写的验收集**。病根（smoke4 实证）：1427/905
    # 两题模型 660/472 轮零 edit 零跑测，因为**可见套件全程绿＋真验收在扣发面**
    # ⇒ 模型没有任何反馈信号，无从判断自己的理解对错。探针给的就是这个信号。
    # 性质：**探针文件不进补丁**（补丁生成面按探活册 [probe_channel].dir 自动剥离），
    # 成绩账不记、判卷器不读——探针是**检验面**，不是**验收面**。
    "write_probe": {
        "sig": "(path, content) → 落盘回执",
        "spec": "把探针测试件写进探针目录（目录名现读探活册 [probe_channel].dir）。"
                "只许写在探针目录内（越界即拒）；文件名须形如 test_*.py（探针是测试件）。"
                "探针是你的**检验面**：写完用 run_probe 拿读数。探针不进交卷补丁"
                "（补丁生成面自动剥离探针目录），也不进判卷——它只给你自己看。",
        "effect": True, "risk": "auto", "timeout": 10,
    },
    "run_probe": {
        "sig": "nil → 探针读数",
        "spec": "只跑探针目录下的 pytest（收集面钳在探针目录内，不跑全仓套件）。"
                "回读三值：green＝探针全过（真信号——你的理解被自己的探针检验过）、"
                "fail＝探针有挂（探针证伪了你的当前理解）、gap＝收集崩/跑不起来"
                "（无读数，不是通过也不是失败）。返回 {outcome, probes, n_failed, "
                "failure_targets, summary}。探针不进补丁、不进判卷。",
        "effect": True, "risk": "auto", "timeout": 180,
    },
    "preflight": {
        "sig": "nil → 预检结果",
        "spec": "零模型预检：跑一次项目测试、抽失败堆栈帧（path／symbol／lineno／行段）、"
                "清 .pytest_cache 与 __pycache__，并断言工作树字节不变；不调模型、不改树。"
                "失败时另带 `test_evidence`：最内层测试帧所在**那一个测试函数**的完整源码"
                "与断言失败段（只喂 builder 面，不进写手的取数差集）。",
        "effect": True, "risk": "auto", "timeout": 180,
    },
    # B4（2026-11-10）：意图管线工具步。`effect=False`（只读、不改工作区）、
    # `risk="auto"`（零模型步，无副作用），`timeout=600`（云端拆解慢，比别的设备宽）。
    # `session=True`：要读会话账本里的任务正文（模型入参里给不了会话上下文）。
    "intent_decompose": {
        "sig": "(text) → {ok, tree, readings, pipeline_sha}",
        "spec": "把一句话需求拆成任务树（M1 起默认走本仓本地管线：出卡→填卡→"
                "收表三闸→挂枝；模型只经 provider 层，可用 SIH_BASE_URL／"
                "SIH_API_KEY 指端口）。显式设 SIH_INTENTPIPE_CMD 才走外部子进程"
                "回退面（默认不用）。text 缺省取本会话任务正文；"
                "失败关闭：端口未配／重问用尽／输出形状不合／空树一律报错，"
                "不静默返回空树。只读，不写工作区。",
        "effect": False, "risk": "auto", "timeout": 600,
        "session": True,
    },
    "declare_unknown": {
        "sig": "(reason, missing) → 不足声明",
        "spec": "明说「没读全」：reason 必填，missing 必须逐项等于『要求读的减已读的』"
                "（CTX-19 不足必留清单）；差集不符即拒。只记账，不写文件。",
        "effect": False, "risk": "auto", "timeout": 5,
    },
    "report_verdict": {
        "sig": "(verdict, reason?) → 判定",
        "spec": "验收员提交结构化判定 pass/fail/unknown；不写文件、不改代码。",
        "effect": False, "risk": "auto", "timeout": 5,
    },
    "git_status": {
        "sig": "nil → 分支与脏净",
        "spec": "看当前分支、工作区是否干净；只读。",
        "effect": False, "risk": "auto", "timeout": 10,
    },
    "git_diff": {
        "sig": "nil → 相对 HEAD 的补丁",
        "spec": "看工作区相对 HEAD 的改动；只读。",
        "effect": False, "risk": "auto", "timeout": 10,
    },
    "git_branch": {
        "sig": "name → 当前分支",
        "spec": "建／切一条沙箱分支；只在会话克隆里动，不碰原仓。",
        "effect": True, "risk": "auto", "timeout": 10,
    },
    "git_tree": {
        "sig": "nil → 树哈希",
        "spec": "把工作区改动暂存并算出树哈希（提交审批绑的就是它）。",
        "effect": True, "risk": "auto", "timeout": 10,
    },
    "git_commit": {
        "sig": "(message, tree) → 提交回执",
        "spec": "把暂存内容提交到当前分支；先验树哈希，防批完又改；高风险，须人签。",
        "effect": True, "risk": "packet", "timeout": 30,
    },
    "git_rollback": {
        "sig": "target → 回滚回执",
        "spec": "把工作区硬回滚到会话起点（只允许会话自己的 base）；提交历史里留回炉记录。",
        "effect": True, "risk": "auto", "timeout": 30,
    },
    # 批 63：worktree 三件＋AST 符号检索。建／删默认 auto；remove 带 force=True
    # 的那一次由 risk_hits 动态提到 packet（人签），铭牌档不变。
    "worktree_create": {
        "sig": "(name, base=\"HEAD\") → {path, base_commit, name}",
        "spec": "在会话工作区**同级目录**建 `sih-wt-<name>`（detached，不落工作区内）；"
                "name 只许 [a-z0-9][a-z0-9-]{0,40}，同名已存在即拒。返回 path／"
                "base_commit／name 并落 worktree.created。",
        "effect": True, "risk": "auto", "timeout": 30,
        "session": True,
    },
    "worktree_list": {
        "sig": "nil → {worktrees, count, session_worktree}",
        "spec": "解析 git worktree list --porcelain，返回每块 worktree 的 path／head／"
                "branch?／bare?，并用 current 标出当前会话工作区。只读。",
        "effect": False, "risk": "auto", "timeout": 10,
    },
    "worktree_remove": {
        "sig": "(path, force=False) → 删除回执",
        "spec": "只删我们建的 `sih-wt-*`（且不在会话工作区内、已在 git 登记）；"
                "干净才删。脏或含未跟踪文件时 force=False 即拒并列出脏文件；"
                "force=True 强删并落 worktree.force_removed（该次按 packet 人签）。",
        "effect": True, "risk": "auto", "timeout": 30,
        "session": True,
    },
    "symbol_search": {
        "sig": "(query, kind=\"def\", k=20, path_prefix=\"\") → {results, ...}",
        "spec": "标准库 ast 符号检索（不接 LSP）：扫工作区内 .py，默认跳过 .git／"
                "node_modules／.venv／__pycache__／build／dist。kind=def（函数／类定义）"
                "｜ref（名字引用）｜call（调用点）。匹配精确>前缀>子串（敏感优先再"
                "不敏感），results 按 score 降序取前 k；单次扫描超时 10 秒。只读。",
        "effect": False, "risk": "auto", "timeout": 15,
    },
    # 批 64／65：memory——薄接口，留存模型在设备背后。append-only 存储；read 按
    # BM25×时效衰减排序；append 先做 token-set 近重复合并；compact 按容量淘汰并把
    # WAL 压进归档；verify 解压复核；装配面由运行时注入前 5 条（每条 ≤40 字）。
    "memory": {
        "sig": "(action, scope, text?, id?, kind?, confidence?, reason?, archive?) → 回执",
        "spec": "长期记忆：read（query?／k=10，按 BM25×score 排序）、append"
                "（text 必填，kind 缺省 lesson，confidence 缺省 0.6）、edit（id＋新 text，"
                "追加新 revision）、forget（id＋reason，追加墓碑）、stats（每 scope 条数／"
                "均分／最近更新／WAL 水位）、compact（按分值淘汰到每 scope K=200，"
                "WAL 超 5MB 或 1 万行触发；快照原子替换＋WAL 压进 archive（zstd＋字典），"
                "落 memory.compacted）、verify（archive＝压缩件 sha16，解压后 sha256 复核，"
                "不符即失败关闭）。存储只追加：scope=agent／project／user；project 落"
                "工作区 .sih/memory.jsonl（WAL）＋.sih/memory.snapshot.jsonl＋.sih/archive/。"
                "近重复（token-set Jaccard ≥0.8）不新增，改走 edit。"
                "模型/外部非空 actor 写入一律进 quarantine，不进活跃召回；"
                "quarantine_list 列待审件，promote 只许可信空 actor 转正。",
        "effect": True, "risk": "auto", "timeout": 20,
        "session": True,
    },
    "present": {
        "sig": "(files, note?) → 交付声明",
        "spec": "声明「这些文件是本次交付物」。每项只给 path（kind 可省＝自动判）；"
                "存在性、内容哈希与 git 实际改动集合三者机械对账，多报／少报都拒。"
                "只读＋记账，不写文件。",
        "effect": False, "risk": "auto", "timeout": 15,
        # 会话账本由网关注入（evidence.presented 要落到本会话账上）。
        "session": True,
    },
    "task_done": {
        "sig": "(summary, validation?) → 收尾判定",
        "spec": "收尾闸：本会话至少一次成功 present、交付物此刻仍在且 sha 未变、"
                "validation 逐条对上账本里真跑过的 run_tests／shell／background_job 输出、"
                "当前步骤挂了 gate 时该门已判 pass。全满足才落 task.done 并让会话完成。"
                "validation 必须逐项给验证事件摘要 out_hash（或 {label, out_hash}），"
                "人读叙述不收——正例 [\"a1b2c3d4e5f60718\"] 或 "
                "[{\"label\": \"pytest\", \"out_hash\": \"a1b2c3d4e5f60718\"}]；"
                "[{\"cmd\", \"result\"}] 叙述形必拒（AGT-03）。",
        "effect": False, "risk": "auto", "timeout": 10,
        "session": True,
    },
    # ------------------------------------------------------------------
    # 批 40-B（P0 工具面）：跑命令／后台作业／问人。三件也让 TB 适配器不用再
    # 自己在启动器里私补 `run_shell`（批 34 的临时做法收归设备面）。
    # ------------------------------------------------------------------
    "shell": {
        "sig": "(cmd, cwd=\".\", timeout_s=120) → 执行回执",
        "spec": "在会话工作区内跑一条命令（/bin/sh -lc）：cwd 不得越界，超时即杀进程组；"
                "stdout／stderr 各截到 8KB（头 6KB＋尾 2KB，中间标 …truncated N bytes…）；"
                "子进程环境清掉 SIH_* 与 *_KEY／*_TOKEN（钥匙不漏进输出）。默认 auto；"
                "命中危险模式时该次调用按 packet 须人签。"
                "返回 {exit_code, stdout, stderr, duration_ms, out_sha, timeout}。",
        "effect": True, "risk": "auto", "timeout": 900,
    },
    "background_job": {
        "sig": "(op, job_id?, cmd?, timeout_s?) → 后台作业回执",
        "spec": "后台作业四操作：start 起一条命令（日志 bg/<job_id>.log、pid bg/<job_id>.pid，"
                "返回短 hash 的 job_id）；list 列作业；output 取增量（上次读到哪、这次新增多少，"
                "带 out_sha）；kill 杀进程组并返回最终退出码。start 的 cmd 命中危险模式同样按"
                "packet 须人签；会话收尾自动 kill 所有未结束作业并落 bg.reaped。",
        "effect": True, "risk": "auto", "timeout": 60,
        # 会话目录由网关注入（bg/ 落在 work 之外，否则会被 present 当成交付物）。
        "session_dir": True,
    },
    "ask_user": {
        "sig": "(question, options?, default?) → 待答回执",
        "spec": "向人提问并暂停会话（状态转 awaiting_input，与 awaiting_approval 平级）；"
                "落 question.asked。人用 `sih answer <会话> <回答>` 作答后，答案作为下一轮"
                "notices 第一条喂回，会话继续。只记账，不写文件。",
        "effect": False, "risk": "auto", "timeout": 5,
        "session": True,
    },
}

TEST_PATTERN = "test_*.py"


# ---------------------------------------------------------------------------
# 批 23（执行层 v1）：铭牌表与纪元指纹。
#
# 只做两个**纯函数**，铭牌值一个不动（E-FINAL V2／§三 devices 行）。
# 口径：
#   plate_table()       = {tool: {effect, risk}} 全表（只取被审的两格）
#   plate_table_sha16() = sha16(canonical_json(plate_table()))
# 改 spec／timeout／store 不换纪元（它们不进分母）；改 effect／risk 一行即换。
# ---------------------------------------------------------------------------
PLATE_AUDIT_FIELDS = ("effect", "risk")


def plate_table() -> dict[str, dict]:
    """被审铭牌面：每个工具的 effect／risk 两格（排序交给 canonical_json）。"""
    return {tool: {k: plate[k] for k in PLATE_AUDIT_FIELDS}
            for tool, plate in PLATES.items()}


def plate_table_sha16() -> str:
    """铭牌表指纹：纪元名 `exec@2:<这个>` 的后半段。"""
    return sha16(canonical_json(plate_table()))


class DeviceError(Exception):
    pass


def _resolve(root: Path, rel: str) -> Path:
    """把入参路径解析成**真实绝对路径**，再判断是否落在会话工作区内。

    批 51：先 `Path.resolve()`（绝对路径原样解析、相对路径从工作区解析、
    沿途符号链接一并解开），再拿解析后的路径做归属判断。因此：

    - 工作区内的绝对路径（模型在 TB 里写 `/app/x`，适配器映射后的真实路径）
      放行；
    - 工作区外的绝对路径、`..` 越界、指向工作区外的符号链接一律拒；
    - 错误里写清解析后的落点与工作区根，便于模型一次看懂该往哪写。
    """
    root = Path(root).resolve()
    raw = Path(rel)
    path = raw.resolve() if raw.is_absolute() else (root / raw).resolve()
    if path != root and root not in path.parents:
        raise DeviceError(f"越界：{path} 不在 {root}")
    return path


# ---------------------------------------------------------------------------
# 文件与测试
# ---------------------------------------------------------------------------
def read_file(root: Path, path: str, start: int | None = None,
              end: int | None = None) -> dict:
    p = _resolve(root, path)
    if not p.is_file():
        raise DeviceError(f"不是文件：{path}")
    text = p.read_text(encoding="utf-8")
    lines = text.splitlines()
    file_sha = sha16(text)
    total = len(lines)
    if start is not None or end is not None:
        first = int(start or 1)
        last = int(end or total)
        if first < 1 or last < first:
            raise DeviceError(f"行号越界：start={first} end={last}")
        last = min(last, total)
        chunk = "\n".join(lines[first - 1:last])
        return {"path": path, "text": chunk, "sha": file_sha,
                "bytes": len(chunk.encode("utf-8")), "total_lines": total,
                "start": first, "end": last, "ranged": True,
                # 批 8B（CTX-21 读数留段）：成功读就留行段与版本指纹；
                # file_sha 是**整份文件** sha16（不是片段的），confirmation 才对得上源。
                "span": {"start": first, "end": last, "total_lines": total,
                         "file_sha": file_sha},
                "span_basis": "ranged"}
    return {"path": path, "text": text, "sha": file_sha,
            "bytes": len(text.encode("utf-8")), "total_lines": total,
            "ranged": False,
            "span": {"start": 1, "end": total, "total_lines": total,
                     "file_sha": file_sha},
            "span_basis": "whole-file"}


def dump(root: Path, path: str) -> dict:
    """读工作目录内一个文件的**全文**（一次全给，不设 start/end）。

    两处用途：
      一 统计类任务（数行、数模式、算全量分布）必须拿全量才能算对，按行读会漏；
      二 **故意制造大结果**——全量进上下文时，超单元预算就被装配器压成指针卡，
        模型只能靠 `expand` 按行取回，用来验证「大结果必转指针」这条链真能救场。
    返回 `{path, text, lines, sha}`：`lines` 与 `expand` 同口径（`splitlines`），
    `sha` 是全文 `sha16`，可核对多次 dump／expand 是否同源。只读，不写。
    批 8B：另带 `span`（整份文件行段＋file_sha），供 CTX-21 读数留段。
    """
    p = _resolve(root, path)
    if not p.is_file():
        raise DeviceError(f"不是文件：{path}")
    try:
        text = p.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise DeviceError(f"不是 UTF-8 文本文件：{path}") from exc
    digest = sha16(text)
    lines = len(text.splitlines())
    return {"path": path, "text": text, "lines": lines, "sha": digest}


def _value_text(value) -> str | None:
    """值 → 可按行切的正文；不是文本（或空文本）就返回 None。

    工具结果里的长内容常见两种装法：一个长字符串（read_file 的 `text`、
    git_diff 的 `diff`），或一串输出行（run_tests 的 `summary`）。两种都按
    `\n` 拼成同一份行文本，行号才对得上人看到的文件行。
    """
    if isinstance(value, str):
        return value or None
    if isinstance(value, list) and value and all(isinstance(x, str) for x in value):
        return "\n".join(value)
    return None


def document_text(obj) -> tuple[str, str]:
    """物件 →（按行可切的正文, 来源字段名）。

    指针卡的「原文」是工具结果物件。真正要按行取回的通常是其中那个长文本字段，
    所以这里机械地挑：字符串物件用它自己；字典挑**最长的文本字段**（平手按字段名
    排序，结果可复现）；没有文本字段才退回规范 JSON。expand 与指针卡的
    `total_lines` 共用本函数——两边口径必须同一份，否则卡上说 200 行、取回却
    越界，模型会以为读完了。
    """
    if isinstance(obj, str):
        return obj, ""
    if isinstance(obj, dict):
        candidates = []
        for key in sorted(obj):
            text = _value_text(obj[key])
            if text is not None:
                candidates.append((len(text), key, text))
        if candidates:
            _, key, text = max(candidates, key=lambda row: (row[0], row[1]))
            return text, key
    return json.dumps(obj, ensure_ascii=False, sort_keys=True), ""


_ARTIFACT_DIGEST_RE = re.compile(r"[0-9a-f]{16}")

#: 批87：**原文 provenance** 键（结构键，ASCII，无内容）。
#:
#: 重复读／增量读的**派生提示**（【已读物】／【增量】那两行）被落成物件后，
#: 断粮换指针时若拿这件的摘要当冷面 ref，模型 expand 取回的就是提示本身
#: （smoke8 1427 真工件：expand 回执 `total_lines=2`，取回的是提示不是原代码）。
#: 本键把**承载原文的那件**（首读 out_hash）挂在派生件上 ⇒ 指针能回到原文。
ORIGIN_REF_KEY = "origin_ref"

#: 批87：**派生件**标记（结构键）——真件是「重复读／增量读的提示」，
#: 不是原文。它让 expand 得以如实报 gap（不许拿提示冒充原文）。
DERIVED_KEY = "derived"
DERIVED_NOTICE = "repeat_notice"
DERIVED_INCREMENT = "increment"


def is_derived_notice(obj) -> bool:
    """这件是**派生提示**（重复读／增量读）而不是原文吗（机械判据）。

    两条并集（都机械）：
      * 带派生标记（批87 起落的新件）；
      * 带 `repeated`／`incremental` 标记（**旧账也认**——批14 那批判重件就是
        这个形状：正文是【已读物】／【增量】提示，不是原文）。
    """
    if not isinstance(obj, dict):
        return False
    if str(obj.get(DERIVED_KEY) or "") in (DERIVED_NOTICE, DERIVED_INCREMENT):
        return True
    return bool(obj.get("repeated")) or bool(obj.get("incremental"))


def _expand_digest(ref: str) -> str:
    """指针卡 ref → 物件库摘要；形不合即拒（不让 expand 变成任意读文件的口子）。"""
    if not isinstance(ref, str) or not ref.strip():
        raise DeviceError("expand 缺 ref：请把指针卡里的 pointer 值（artifact:<sha16>.json）原样传回")
    head, _, rest = ref.strip().partition(":")
    if head != "artifact":
        raise DeviceError(f"expand 只认 artifact:<sha16>.json（指针卡 pointer），收到 {ref!r}")
    name = rest.strip()
    if name.endswith(".json"):
        name = name[:-5]
    if not _ARTIFACT_DIGEST_RE.fullmatch(name):
        raise DeviceError(f"expand 的 ref 形不合：{ref!r}（摘要须 16 位十六进制）")
    return name


def expand(root: Path, ref: str, start: int = 1, end: int | None = None,
           *, store=None) -> dict:
    """按行取回指针卡指向的原文（1 起行号；end 省略即到末尾）。

    只从**会话物件库**取件（`Artifacts.get` 会重算哈希并核对 inode 登记），不读
    工作区文件、不接受任意路径。单次取回受 `EXPAND_MAX_LINES`／`EXPAND_MAX_CHARS`
    双顶约束；超顶截断，返回里标 `truncated` 与**实际** `start`／`end`，并给
    `next_start` 供续读——取回多少次都要继续走网关、继续记调用与结果物件。
    """
    _ = root  # 统一设备签名：expand 只读物件库，不碰工作目录
    if store is None:
        raise DeviceError("expand 只能在网关内调用（需要会话物件库；无库不取件）")
    digest = _expand_digest(ref)
    obj = store.get(digest)                     # 取不到／被改即抛，错误原文上抛给网关留痕
    # 批87：**派生提示不是原文**——重复读／增量读的提示件（【已读物】那两行）
    # 若被当原文展开，模型拿回的是提示而不是代码（smoke8 1427 实证：expand
    # 成功、取回 `total_lines=2` 的提示）。**如实报 gap**：把提示本体交回，
    # 并标明「这是派生提示，不是原文」——不许拿提示冒充原文。
    if is_derived_notice(obj):
        return {
            "ref": ref, "start": 1, "end": 0, "total_lines": 0,
            "text": "", "sha": sha16(canonical_json(obj)), "field": "",
            "bytes": 0, "truncated": False, "requested_end": None,
            "span": {"start": 1, "end": 0, "total_lines": 0,
                     "file_sha": sha16(canonical_json(obj))},
            "span_basis": "artifact-doc", "doc_sha": sha16(canonical_json(obj)),
            # gap 面：这一件不是原文，取不到原文（真回执里的空正文＋标记）。
            "gap": True, "not_source": True,
            "derived": str(obj.get(DERIVED_KEY) or ""),
            "origin_ref": str(obj.get(ORIGIN_REF_KEY) or ""),
        }
    doc, field = document_text(obj)
    lines = doc.splitlines()
    total = len(lines)

    if isinstance(start, bool) or not isinstance(start, int):
        try:
            start = int(start)
        except (TypeError, ValueError) as exc:
            raise DeviceError(f"start 须为整数行号（1 起），收到 {start!r}") from exc
    if start < 1:
        raise DeviceError(f"行号越界：start={start}（行号 1 起）")
    if total == 0:
        raise DeviceError(f"原文没有可切的行：{ref!r}（total_lines=0）")
    if start > total:
        raise DeviceError(f"行号越界：start={start}，全文只有 {total} 行（要续读请从 1 起）")
    if end is None:
        end = total
    else:
        if isinstance(end, bool) or not isinstance(end, int):
            try:
                end = int(end)
            except (TypeError, ValueError) as exc:
                raise DeviceError(f"end 须为整数行号，收到 {end!r}") from exc
        if end < start:
            raise DeviceError(f"行号越界：end={end} 小于 start={start}")

    requested_end = min(end, total)
    last = min(requested_end, start + EXPAND_MAX_LINES - 1)
    # 字符顶：逐行累到超顶为止（至少留一行，保证每次都能前进）。
    chars = 0
    cut = start
    for no in range(start, last + 1):
        line = lines[no - 1]
        add = len(line) + (1 if no > start else 0)
        if chars + add > EXPAND_MAX_CHARS and no > start:
            break
        chars += add
        cut = no
    text = "\n".join(lines[start - 1:cut])
    truncated = cut < requested_end
    partial = False
    if len(text) > EXPAND_MAX_CHARS:
        # 单行超顶的兜底：行切片本身守不住字符顶，这里硬截，并标「半行」。
        text = text[:EXPAND_MAX_CHARS]
        truncated, partial = True, True
    result = {
        "ref": ref, "start": start, "end": cut, "total_lines": total,
        "text": text, "sha": sha16(doc), "field": field,
        "bytes": len(text.encode("utf-8")), "truncated": truncated,
        "requested_end": end,
        # 批 8B（CTX-21）：expand 也留段——source_path 由 engine 按 ref 映射回源
        # 文件后补（设备只认物件库，不碰工作区）；file_sha 是**整份原文**的 sha16。
        "span": {"start": start, "end": cut, "total_lines": total,
                 "file_sha": sha16(doc)},
        "span_basis": "artifact-doc",
        "doc_sha": sha16(doc),
    }
    if partial:
        result["truncated_by"] = "chars"
        result["partial_line"] = True
    elif truncated:
        result["truncated_by"] = "chars" if cut < last else "lines"
        result["next_start"] = cut + 1
    return result


def search(root: Path, pattern: str, glob: str = "*.py") -> dict:
    """按正则搜索（非法正则退回字面子串）；`datarow\\(` 这类写法可命中。"""
    root = Path(root).resolve()
    try:
        rx = re.compile(pattern)
    except re.error:
        rx = None
    hits = []
    for p in sorted(root.rglob(glob)):
        if not p.is_file() or "__pycache__" in p.parts or ".git" in p.parts:
            continue
        try:
            lines = p.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            continue
        for no, line in enumerate(lines, 1):
            if (rx.search(line) if rx else pattern in line):
                hits.append({"path": str(p.relative_to(root)), "line": no, "text": line.strip()})
    return {"pattern": pattern, "count": len(hits), "matches": hits[:20]}


# ---------------------------------------------------------------------------
# 批 42（P0 工具面）：glob —— 按路径模式列文件（不是搜内容）。
#
# 与 `search` 的分工：search 找「文件里有什么」，glob 找「有哪些文件」。模式
# 支持 `*`／`**`／`?`（pathlib 口径）；结果一律相对会话工作区，越界、`..`、
# 绝对路径全部拒绝。默认跳过 .git／node_modules／.venv／__pycache__，
# 排序按路径字典序，limit 默认 200（超出即截断并如实标 truncated）。
# ---------------------------------------------------------------------------
def glob_paths(root: Path, pattern: str, base: str = ".",
               limit: int = GLOB_LIMIT_DEFAULT) -> dict:
    """按路径模式列文件，返回 `{paths:[{path,size,mtime}], truncated, ...}`。"""
    root = Path(root).resolve()
    if not isinstance(pattern, str) or not pattern.strip():
        raise DeviceError("glob 缺 pattern（例如 **/*.py）")
    pat = pattern.strip()
    if pat.startswith("/") or pat.startswith("~") or Path(pat).is_absolute():
        raise DeviceError(f"glob 的 pattern 必须是相对路径：{pattern!r}")
    if any(part == ".." for part in Path(pat).parts):
        raise DeviceError(f"glob 的 pattern 不许含 '..'：{pattern!r}")
    base_dir = _resolve(root, str(base or "."))
    if not base_dir.is_dir():
        raise DeviceError(f"glob 的 base 不是目录：{base}")
    try:
        cap = int(limit)
    except (TypeError, ValueError) as exc:
        raise DeviceError(f"glob 的 limit 必须是整数：{limit!r}") from exc
    if cap < 1:
        raise DeviceError(f"glob 的 limit 必须 ≥ 1：{cap}")
    rows: list[dict] = []
    try:
        candidates = base_dir.glob(pat)
        for p in candidates:
            if not p.is_file():
                continue
            rp = p.resolve()
            if rp != root and root not in rp.parents:
                continue
            rel = rp.relative_to(root)
            if any(part in GLOB_SKIP_DIRS for part in rel.parts):
                continue
            st = rp.stat()
            rows.append({"path": rel.as_posix(), "size": int(st.st_size),
                         "mtime": int(st.st_mtime)})
    except (OSError, ValueError) as exc:
        raise DeviceError(f"glob 失败：{exc}") from exc
    rows.sort(key=lambda row: row["path"])
    truncated = len(rows) > cap
    rows = rows[:cap]
    return {"pattern": pat, "base": str(base or "."), "paths": rows,
            "count": len(rows), "limit": cap, "truncated": truncated}


# ---------------------------------------------------------------------------
# 批 42：webfetch —— 只读抓一个 http(s) 页面。
#
# SSRF 防护是**三道**：先查 scheme 只许 http/https；再解析主机名拿 IP（不是看
# 字符串，防 DNS 把内网名指到公网或反过来）；每个解析结果都必须是全局地址
# （私网／环回／链路本地／保留段一律拒）。重定向逐跳重验（最多 3 次），不靠
# urllib 自动跟——自动跟会绕过校验。体积硬顶 2MB，正文再按 max_chars 截。
# 代理走系统环境（HTTP_PROXY／HTTPS_PROXY 有设就用，没设直连）。
# ---------------------------------------------------------------------------
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """关掉自动重定向：由 webfetch 自己逐跳校验后再跟。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _default_fetch_transport(url: str, timeout: int) -> dict:
    """默认出网口：urllib＋系统代理＋不自动重定向。返回 {status, headers, body}。"""
    req = urllib.request.Request(url, headers={"User-Agent": FETCH_USER_AGENT})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler(), _NoRedirect)
    try:
        resp = opener.open(req, timeout=timeout)
        return {"status": int(getattr(resp, "status", 0) or 0),
                "headers": dict(resp.headers or {}),
                "body": resp.read(FETCH_MAX_BYTES + 1)}
    except urllib.error.HTTPError as exc:
        return {"status": int(exc.code or 0),
                "headers": dict(exc.headers or {}),
                "body": exc.read(FETCH_MAX_BYTES + 1)}


def _public_url(url: str) -> str:
    """scheme＋DNS 解析后的 IP 段校验；不合法即 DeviceError（失败关闭）。"""
    if not isinstance(url, str) or not url.strip():
        raise DeviceError("webfetch 缺 url")
    text = url.strip()
    parts = urllib.parse.urlsplit(text)
    if parts.scheme.lower() not in ("http", "https"):
        raise DeviceError(f"webfetch 只允许 http/https：{text!r}")
    host = parts.hostname
    if not host:
        raise DeviceError(f"webfetch 的 url 没有主机名：{text!r}")
    port = parts.port or (443 if parts.scheme.lower() == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError) as exc:
        raise DeviceError(f"webfetch 解析主机失败：{host}") from exc
    for info in infos:
        addr = info[4][0]
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError as exc:
            raise DeviceError(f"webfetch 拿到非法地址：{addr}") from exc
        if not ip.is_global:
            raise DeviceError(
                f"webfetch 拒绝私网／保留地址：{host} → {ip}")
    return text


def _decode_body(body: bytes, headers: dict) -> str:
    charset = ""
    content_type = ""
    for key, value in (headers or {}).items():
        if str(key).lower() == "content-type":
            content_type = str(value)
            break
    match = re.search(r"charset=([\w.-]+)", content_type, re.I)
    if match:
        charset = match.group(1)
    try:
        return body.decode(charset or "utf-8", errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


_BLOCK_TAGS = frozenset({
    "p", "div", "br", "hr", "tr", "table", "section", "article", "header",
    "footer", "main", "aside", "nav", "pre", "blockquote", "ul", "ol", "li",
    "h1", "h2", "h3", "h4", "h5", "h6",
})
_SKIP_TAGS = frozenset({"script", "style", "noscript", "template"})


class _HTMLToText(html.parser.HTMLParser):
    """朴素 HTML→文本：去 script/style，块级标签换行，列表项前加 "- "。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.chunks: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in _SKIP_TAGS:
            self._skip += 1
        elif tag == "li":
            self.chunks.append("\n- ")
        elif tag in _BLOCK_TAGS:
            self.chunks.append("\n")

    def handle_startendtag(self, tag, attrs):
        if tag.lower() in _BLOCK_TAGS or tag.lower() == "li":
            self.chunks.append("\n")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in _SKIP_TAGS:
            if self._skip:
                self._skip -= 1
        elif tag in _BLOCK_TAGS:
            self.chunks.append("\n")

    def handle_data(self, data):
        if not self._skip:
            self.chunks.append(data)


def _html_to_text(text: str) -> str:
    parser = _HTMLToText()
    try:
        parser.feed(text)
        parser.close()
    except Exception:  # 坏 HTML 不致命：已解析的部分照用
        pass
    raw = "".join(parser.chunks)
    lines = [re.sub(r"[ \t\u00a0]+", " ", line).strip() for line in raw.splitlines()]
    out: list[str] = []
    for line in lines:
        if line or (out and out[-1]):
            out.append(line)
    return "\n".join(out).strip()


def webfetch(root: Path, url: str, format: str = "markdown",
             max_chars: int = 20000, *, transport=None) -> dict:
    """抓一个 http(s) 页面，返回 `{url,final_url,status,content,truncated,fetched_at,sha16}`。

    `format`：markdown＝去脚本样式的朴素正文（保留标题／列表／链接文本），
    text＝原始正文。`transport` 是测试缝（默认走 urllib），模型入参里给不了
    可调用对象，故不影响生产安全边界。
    """
    _ = root  # 统一设备签名：出网不碰工作区
    if format not in ("markdown", "text"):
        raise DeviceError(f"webfetch 的 format 只许 markdown/text：{format!r}")
    try:
        cap = int(max_chars)
    except (TypeError, ValueError) as exc:
        raise DeviceError(f"webfetch 的 max_chars 必须是整数：{max_chars!r}") from exc
    if cap < 1:
        raise DeviceError(f"webfetch 的 max_chars 必须 ≥ 1：{cap}")
    current = _public_url(url)
    original = current
    fetched = transport or _default_fetch_transport
    redirects = 0
    while True:
        try:
            resp = fetched(current, FETCH_TIMEOUT)
        except DeviceError:
            raise
        except Exception as exc:  # 网层错误一律归一成设备错
            raise DeviceError(f"webfetch 抓取失败：{exc}") from exc
        status = int(resp.get("status") or 0)
        headers = dict(resp.get("headers") or {})
        if status in (301, 302, 303, 307, 308):
            location = ""
            for key, value in headers.items():
                if str(key).lower() == "location":
                    location = str(value)
                    break
            if not location:
                raise DeviceError(f"webfetch 收到 {status} 重定向但没给 Location")
            if redirects >= FETCH_MAX_REDIRECTS:
                raise DeviceError(f"webfetch 重定向超过 {FETCH_MAX_REDIRECTS} 次")
            current = _public_url(urllib.parse.urljoin(current, location))
            redirects += 1
            continue
        body = bytes(resp.get("body") or b"")
        break
    over_bytes = len(body) > FETCH_MAX_BYTES
    body = body[:FETCH_MAX_BYTES]
    text = _decode_body(body, headers)
    content = _html_to_text(text) if format == "markdown" else text
    truncated = over_bytes
    if len(content) > cap:
        content = content[:cap]
        truncated = True
    return {"url": original, "final_url": current, "status": status,
            "content": content, "truncated": truncated,
            "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "sha16": sha16(content), "bytes": len(body), "format": format}


# ---------------------------------------------------------------------------
# 批 42：websearch —— 多后端（默认 local＝自建索引，外部 API 可选）。
# 选择顺序：入参 backend > SIH_SEARCH_BACKEND > local；缺配置就明确报错，
# 绝不静默返回空。后端细节全在 `search_backends`（注册表式，见该文件）。
# ---------------------------------------------------------------------------
def websearch(root: Path, query: str, k: int = 8, backend: str | None = None,
              freshness: str | None = None, packs=None, lang: str | None = None,
              *, transport=None) -> dict:
    """多后端搜索；结果统一成 `{title,url,snippet,published?,engine}`。

    `packs=[...]`（leaf 名或 bundle 名）走跨包检索（SPEC v2 §10）；`lang`
    过滤在卷的 SQL 层做。
    """
    _ = root
    try:
        return search_backends.search(query, k=k, backend=backend,
                                      freshness=freshness, packs=packs,
                                      lang=lang, transport=transport)
    except search_backends.SearchBackendError as exc:
        raise DeviceError(str(exc)) from exc


def webindex(root: Path, op: str, url: str | None = None,
             sitemap: str | None = None, dir: str | None = None,
             seed=None, source_id: int | None = None,
             locator: str | None = None,
             max_pages: int | None = None, depth: int | None = None,
             pack: str | None = None) -> dict:
    """自研索引的四个操作：add／crawl／stats／drop。

    `pack=<leaf>` 时操作对应包卷（SIH_WEBINDEX_DIR/webindex-<leaf>.sqlite），
    缺省的 max_pages／depth／分词器／限速取自该包 domain.toml。`dir` 相对路径
    按会话工作区解析；绝对路径也必须在工作区内（模型不能借索引工具扫全盘）。
    包定义里的 `dir` 种子由加载器按包目录解析，不走本越界检查。
    """
    from . import webindex as store

    try:
        if op == "add":
            local = dir
            if local and not pack:
                candidate = Path(local)
                if candidate.is_absolute():
                    resolved = candidate.resolve()
                    root_resolved = Path(root).resolve()
                    if resolved != root_resolved and root_resolved not in resolved.parents:
                        raise DeviceError(f"webindex 的 dir 越界：{dir}")
                    local = str(resolved)
                else:
                    local = str(_resolve(root, local))
            return store.add(url=url, sitemap=sitemap, dir=local, seed=seed,
                             pack=pack)
        if op == "crawl":
            return store.crawl(source_id=source_id, max_pages=max_pages,
                               depth=depth, pack=pack)
        if op == "stats":
            return store.stats(pack=pack)
        if op == "drop":
            return store.drop(source_id=source_id, locator=locator, url=url,
                              pack=pack)
    except DeviceError:
        raise
    except store.WebIndexError as exc:
        raise DeviceError(str(exc)) from exc
    except Exception as exc:
        from . import domainpacks
        if isinstance(exc, domainpacks.DomainPackError):
            raise DeviceError(str(exc)) from exc
        raise
    raise DeviceError(
        f"webindex 的 op 只许 add／crawl／stats／drop：{op!r}")


#: 拒收回灌的机械引导（写饥饿家族批③，2026-11-18）——sphinx-8474 会话
#: s34226727b1 实证：两次 propose_patch 被拒后没有下一步指引，工人改到版数到顶
#: 机械收口零补丁。引导只回显引擎既已发布的选笔规则与 diff 常识，零任务知识
#: （防过拟合：不猜文件内容、不指哪一行）。
#: 0 命中（引用与文件对不上）→ 换笔（write_file 整文件）／先重读；多命中（片段
#: 不唯一）→ 加长 old。
_MISS_HINT = ("；引用与文件对不上时，大段修改请改用 write_file 整文件落笔"
              "（选笔规则），或先重读目标文件段再引用")
_UNIQUE_HINT = "；请加长 old 片段使其在文件中唯一"


def _target_text(root: Path, path: str, new_content: str | None,
                 old: str | None, new: str | None) -> tuple[str, str, str]:
    p = _resolve(root, path)
    if not p.is_file():
        raise DeviceError(f"不是文件：{path}")
    text = p.read_text(encoding="utf-8")
    if new_content is None:
        if old is None or new is None:
            raise DeviceError("要么给 new_content 整文件重写，要么给 old＋new 片段替换")
        count = text.count(old)
        if count != 1:
            # 模糊回退（写饥饿批，2026-11-18）：old 逐字失败（0 或多次）→ 空白
            # 不敏感唯一窗口匹配；命中才替换，零/多命中照旧拒（不猜不半改）。
            # kind 恒为 replace（语义同：old→new 恰替换一次），fuzzy 旗标记来路。
            fuzzy = fuzzy_replace(text, old, new)
            if fuzzy is None:
                # 拒收回灌（批③）：按命中数分形追加机械引导——0 命中＝引用与文件
                # 对不上（换笔／先重读）；多命中＝片段不唯一（加长 old）。成功路径
                # 一字不动，判据与拒收语义照旧（不猜不半改）。
                hint = _MISS_HINT if count == 0 else _UNIQUE_HINT
                raise DeviceError(f"old 片段出现 {count} 次，必须恰好一次"
                                  "（模糊回退也未命中唯一窗口）" + hint)
            return text, fuzzy, "fuzzy"
        return text, text.replace(old, new, 1), "replace"
    return text, new_content, "rewrite"


def propose_patch(root: Path, path: str, new_content: str | None = None,
                  old: str | None = None, new: str | None = None) -> dict:
    text, after, kind = _target_text(root, path, new_content, old, new)
    diff = "".join(difflib.unified_diff(
        text.splitlines(keepends=True), after.splitlines(keepends=True),
        fromfile=f"a/{path}", tofile=f"b/{path}",
    ))
    return {
        "path": path, "kind": kind,
        "old_sha": sha16(text), "new_sha": sha16(after),
        "diff": diff, "new_content": after,
        "old": old, "new": new,
        "changed": text != after,
    }


def apply_patch(root: Path, path: str, expected_old_sha: str,
                new_content: str | None = None,
                old: str | None = None, new: str | None = None) -> dict:
    text, after, kind = _target_text(root, path, new_content, old, new)
    if sha16(text) != expected_old_sha:
        raise DeviceError("旧文件哈希对不上：文件已被改动，拒绝覆盖")
    p = _resolve(root, path)
    p.write_text(after, encoding="utf-8")
    return {"path": path, "kind": kind, "old_sha": expected_old_sha,
            "new_sha": sha16(after), "bytes": len(after.encode("utf-8")),
            "applied": True}


def _write_target(root: Path, path: str) -> Path:
    """写类设备的统一落点校验：先解析真实路径，再判工作区内、不是目录。

    批 51：符号链接不再「见链即拒」——解析后落在工作区内就放行（写到的
    是链接指向的真实文件），解析后越界才拒（由 `_resolve` 统一判）。
    """
    if not isinstance(path, str) or not path.strip():
        raise DeviceError("path 不能为空")
    p = _resolve(root, path)
    if p.exists() and not p.is_file():
        raise DeviceError(f"不是普通文件，拒写：{path}")
    return p


def write_file(root: Path, path: str, content: str, mode: str = "overwrite",
               create_dirs: bool = True) -> dict:
    """把 `content` 写进工作区内的文件（新建／整体覆盖／追加）。

    批 48：构建工此前只有 `shell`，模型把分析全塞进 `python3 - <<PY`，100 轮零
    产物。本设备只做一件事——把字符串落到会话工作区里的一个文件，路径越界即拒
    （与其它设备同一把 `_resolve` 尺）。沙箱内可回滚，故与 `apply_patch` 同档
    自动放行。
    """
    if not isinstance(content, str):
        raise DeviceError("write_file 的 content 必须是字符串")
    if mode not in ("overwrite", "append"):
        raise DeviceError(f"write_file 的 mode 越界：{mode!r}（只许 overwrite/append）")
    if not isinstance(create_dirs, bool):
        raise DeviceError("write_file 的 create_dirs 必须是布尔")
    p = _write_target(root, path)
    existed = p.is_file()
    prev_sha = _blob_sha(p) if existed else ""
    if mode == "overwrite":
        data = content.encode("utf-8")
    else:
        data = (p.read_bytes() if existed else b"") + content.encode("utf-8")
    if create_dirs:
        p.parent.mkdir(parents=True, exist_ok=True)
    elif not p.parent.is_dir():
        raise DeviceError(f"父目录不存在（create_dirs=false）：{path}")
    try:
        p.write_bytes(data)
    except OSError as exc:
        raise DeviceError(f"写文件失败：{path}（{exc}）") from exc
    result = {
        "path": p.relative_to(Path(root).resolve()).as_posix(),
        "bytes": len(data),
        "sha16": _blob_sha(p),
        "mode": mode,
        "created": not existed,
    }
    if existed and prev_sha:
        result["prev_sha16"] = prev_sha
    return result


def edit_file(root: Path, path: str, old: str, new: str, count: int = 1) -> dict:
    """在文件里做唯一片段替换：`old` 必须恰好出现 `count` 次。

    次数不符一律拒（错误里写明实际出现几次）——不做「找第一个就换」这种静默
    兜底：模型以为改的是唯一一处，实际上同样的片段出现两次时，悄悄改一处会让
    另一半继续错，而账上看不出。
    """
    if not isinstance(old, str) or not old:
        raise DeviceError("edit_file 的 old 必须是非空字符串")
    if not isinstance(new, str):
        raise DeviceError("edit_file 的 new 必须是字符串")
    if isinstance(count, bool) or not isinstance(count, int) or count < 1:
        raise DeviceError(f"edit_file 的 count 必须是正整数，收到 {count!r}")
    p = _write_target(root, path)
    if not p.is_file():
        raise DeviceError(f"不是文件：{path}")
    try:
        text = p.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise DeviceError(f"edit_file 只改 UTF-8 文本文件：{path}") from exc
    hits = text.count(old)
    if hits != count:
        # 模糊回退（写饥饿批，2026-11-18）：old 逐字失败（0 次命中——空白/注释
        # 漂移是模型引用长片段的固有形态，sphinx-8474 实证）→ 空白不敏感唯一
        # 窗口匹配；命中才落笔，零/多命中照旧拒（不猜不半改）。多命中（hits>1
        # 而 count=1）是真歧义，不进模糊回退。
        if hits == 0 and count == 1:
            fuzzy = fuzzy_replace(text, old, new)
            if fuzzy is not None:
                p.write_text(fuzzy, encoding="utf-8")
                return {"path": p.relative_to(Path(root).resolve()).as_posix(),
                        "replaced": 1, "fuzzy": True, "sha16": _blob_sha(p)}
        raise DeviceError(
            f"edit_file 片段在 {path} 里出现 {hits} 次（要求恰好 {count} 次）；"
            "请换一段更具体的 old，或把 count 改成实际次数"
            # 拒收回灌（批③）：0 命中追加机械引导（换 write_file／先重读）；多命中
            # 已有同义句（「请换一段更具体的 old」），保持不动。
            + (_MISS_HINT if hits == 0 else ""))
    after = text.replace(old, new, count)
    p.write_text(after, encoding="utf-8")
    return {"path": p.relative_to(Path(root).resolve()).as_posix(),
            "replaced": hits, "sha16": _blob_sha(p)}


_TIMING_RE = re.compile(r"in \d+\.\d+s")
_TMP_RE = re.compile(r"/[^\s'\"]*?(?:tmp|Temp)[^\s'\"]*")
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def _normalize_test_output(text: str) -> str:
    text = _ANSI_RE.sub("", text)
    text = _TIMING_RE.sub("in <t>s", text)
    text = _TMP_RE.sub("<tmp>", text)
    return text


def _failure_excerpt(output: str) -> str:
    """pytest／unittest 输出 → 断言失败段（批 12）。

    起点＝第一条 `E   ...`（pytest 的失败明细）或含 ``AssertionError`` 的行；
    从那里向下最多 `FAILURE_EXCERPT_MAX_LINES` 行、`FAILURE_EXCERPT_MAX_CHARS`
    字符（**多块都收**，由 `_excerpt_for` 按测试名切单块）。找不到断言段就回空串——
    调用方只带测试源码，不硬凑一段「失败」。
    """
    lines = (output or "").splitlines()
    start = None
    for i, line in enumerate(lines):
        text = line.strip()
        if text.startswith("E ") or "AssertionError" in text:
            start = i
            break
    if start is None:
        return ""
    picked: list[str] = []
    used = 0
    for line in lines[start:start + FAILURE_EXCERPT_MAX_LINES]:
        add = len(line) + (1 if picked else 0)
        if used + add > FAILURE_EXCERPT_MAX_CHARS:
            room = FAILURE_EXCERPT_MAX_CHARS - used - (1 if picked else 0)
            if room > 0:
                picked.append(line[:room])
            break
        picked.append(line)
        used += add
    return "\n".join(picked).strip()


def _raw_output_tail(output: str) -> str:
    """原始输出 → **尾部**（行数／字符双帽照 _failure_excerpt 同款）。

    bench 引擎修复批（P1.4，2026-12-04）：断言段抽取器空手而回时的**回退面**
    ——收集错误（`ERROR collecting …`）／FAILED 行／usage 错都住在输出尾部，
    空摘录等于让模型盲修（sqlfluff 四题批实锤：11 次 failure_excerpt=""，
    模型只见 summary 尾 5 行的 pip／pytest 弃用警告）。
    """
    lines = [ln for ln in (output or "").splitlines() if ln.strip()]
    picked: list[str] = []
    used = 0
    for line in lines[-FAILURE_EXCERPT_MAX_LINES:]:
        add = len(line) + (1 if picked else 0)
        if used + add > FAILURE_EXCERPT_MAX_CHARS:
            break
        picked.append(line)
        used += add
    return "\n".join(picked).strip()


def _failure_excerpt_or_tail(output: str) -> str:
    """失败摘录：断言段优先，空手 ⇒ 回退原始输出尾部（P1.4；永不空手当失败）。"""
    excerpt = _failure_excerpt(output)
    if excerpt:
        return excerpt
    return _raw_output_tail(output)


#: 收集崩的输出形制（P1.4 结构化标记的判据面；零题目知识——只认 pytest／
#: unittest 的通用形）：收集期报错、零测试收集、usage 错。
_COLLECT_ERROR_RE = re.compile(
    r"^(ERROR collecting| Collecting|no tests ran|collected 0 items"
    r"|errors? in|INTERNALERROR>?)",
    re.M)


def _selector_nodes(selector: str | None) -> list[str]:
    """selector → pytest 节点 id 清单（P1.4：括号深度感知的拆分）。

    旧口径（照旧保留）＝整串按空白拆——参数化 id 含换行／空格时被拆碎（sqlfluff
    实锤：`test_x[\\n-start_pos2]` 拆成两段 garbage → pytest unrecognized
    arguments → 收集崩 → 空摘录）。新口径：**方括号内的空白不拆**（参数化 id
    的 `[…]` 段原样保留——嵌入换行／空格都是 id 正文的一部分，argv 可原样携带），
    只在括号深度为零处的空白切节点。无括号的纯空白串＝旧路径逐字节不变。
    """
    raw = str(selector or "")
    if not raw.strip():
        return []
    if raw.count("[") == 0:
        return raw.split()                     # 无括号＝旧口径逐字节不变
    nodes: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in raw:
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth = max(0, depth - 1)
        if ch.isspace() and depth == 0:
            if buf:
                nodes.append("".join(buf))
                buf = []
            continue
        buf.append(ch)
    if buf:
        nodes.append("".join(buf))
    return nodes


def _pytest_configured(root: Path) -> bool:
    for name, marker in (("pytest.ini", "[pytest]"), ("setup.cfg", "[tool:pytest]"),
                         ("tox.ini", "[pytest]")):
        p = root / name
        if p.is_file() and marker in p.read_text(encoding="utf-8", errors="ignore"):
            return True
    p = root / "pyproject.toml"
    return p.is_file() and "[tool.pytest" in p.read_text(encoding="utf-8", errors="ignore")


def _pytest_available() -> bool:
    try:
        import importlib.util
        return importlib.util.find_spec("pytest") is not None
    except Exception:  # noqa: BLE001
        return False


_TRACEBACK_FILE_RE = re.compile(r'File "(?P<path>[^"]+)", line \d+')
_PYTEST_FILE_RE = re.compile(r'^\s*(?P<path>[^\s:][^:\n]*?\.py):(?P<line>\d+)(?::|\s|$)', re.M)

# 批 8B（CTX-20）：带函数名的两种堆栈行。unittest 走 `File "...", line N, in f`；
# pytest 走 `path.py:N: in f`。只认有函数名的帧——定位卡条目必须有 symbol 才准入
# （R3-FINAL §四 负例 2：只给 path＋行段 ⇒ 拒装）。
_FRAME_UNITTEST_RE = re.compile(
    r'File "(?P<path>[^"]+)", line (?P<line>\d+), in (?P<func>[^\n]+)')
_FRAME_PYTEST_RE = re.compile(
    r'^\s*(?P<path>[^\s:][^:\n]*?\.py):(?P<line>\d+):'
    r'(?:\s+in\s+(?P<func>[^\n]+))?', re.M)


def _source_rel(raw: str, root: Path) -> str | None:
    """堆栈里的文件路径 → 工作目录内相对路径（posix 斜杠）；越界即丢。"""
    raw = (raw or "").strip().strip('"\'')
    if not raw:
        return None
    p = Path(raw)
    if p.is_absolute():
        try:
            p = p.resolve().relative_to(Path(root).resolve())
        except (OSError, ValueError):
            return None
    rel = p.as_posix()
    while rel.startswith("./"):
        rel = rel[2:]
    parts: list[str] = []
    for part in rel.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if not parts:
                return None
            parts.pop()
        else:
            parts.append(part)
    rel = "/".join(parts)
    return rel or None


def _failure_set_module():
    """py/failure_set 模块（lazy import；部署缺 py/ 面＝None——F 抽取面缺席）。"""
    for _d in boot.import_surface_dirs():
        if _d not in sys.path:
            sys.path.insert(0, _d)
    try:
        import failure_set  # noqa: PLC0415——惰性 import（run_tests 求值面）
    except ImportError:
        return None
    return failure_set


def extract_stack_files(output: str, root: Path) -> list[str]:
    """从测试输出里抽失败堆栈涉及的源文件（去重、保序、折相对路径）。

    认两种写法：
      unittest  ``File "/abs/repo/src/x.py", line 12, in f``
      pytest    ``src/x.py:12: in f``
    只收工作目录内的文件；标准库／site-packages 等越界路径丢弃。原始输出必须先
    于 `_normalize_test_output` 抽取——归一化会把临时目录洗成 ``<tmp>``，路径就没了。
    """
    root = Path(root).resolve()
    seen: list[str] = []
    for match in _TRACEBACK_FILE_RE.finditer(output or ""):
        rel = _source_rel(match.group("path"), root)
        if rel and rel not in seen:
            seen.append(rel)
    for match in _PYTEST_FILE_RE.finditer(output or ""):
        rel = _source_rel(match.group("path"), root)
        if rel and rel not in seen:
            seen.append(rel)
    return seen


#: 嵌套测试布局发现的剪枝面（验收环境批 2026-11-15）：金标夹具／材料／虚拟环境
#: ／隐藏目录整枝剪掉——bench gold 的 solution/tests（ModuleNotFound 毒化源）在列。
_TEST_DIR_SKIP = {"gold", "materials", "solution", "node_modules", "venv",
                  ".venv", "__pycache__", ".git", ".pytest_cache"}


def _discover_test_dirs(root: Path) -> list[Path]:
    """深度 ≤3 的 tests 目录发现（含测试件才算）；扁平 root/tests 布局返回空
    （旧路径 `-s .` 照旧）。纯文件系统读，零副作用。"""
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        rel = Path(dirpath).relative_to(root)
        if len(rel.parts) >= 3:
            dirnames[:] = []
        dirnames[:] = [d for d in dirnames
                       if not d.startswith(".") and d not in _TEST_DIR_SKIP]
        if any(part in _TEST_DIR_SKIP for part in rel.parts):
            continue
        if Path(dirpath).name != "tests":
            continue
        if not any(f.endswith(".py") and f.startswith("test_")
                   for f in filenames):
            continue
        found.append(Path(dirpath))
        dirnames[:] = []             # tests 内不再下钻（嵌套 tests 不重复收）
    return sorted(set(found))


def run_tests(root: Path, *, no_cache: bool = False,
              selector: str | None = None, excerpt: bool = False) -> dict:
    root = Path(root).resolve()
    # 批 19：SWE-bench 实例的 pytest 在题目专属 venv 里；`SIH_TEST_PYTHON` 指向
    # 那个解释器（不设就是当前解释器，旧行为不变）。箱里没有 SIH_TEST_PYTHON 时
    # 输出逐字节不变。
    test_py = os.environ.get("SIH_TEST_PYTHON", "").strip() or sys.executable
    # pytest 能跑 unittest.TestCase，也能跑自己的函数式测试；有就优先用。
    use_pytest = (os.environ.get("SIH_TEST_PYTHON", "").strip() != ""
                  or _pytest_available() or _pytest_configured(root))
    # 验收环境批随批（2026-11-15）：嵌套测试布局两头盲修复。真跑实证（自举工单
    # ①重跑）：pytest 全仓收集被金标夹具毒化（ModuleNotFound→rc2）、unittest
    # `-s .` 从根只扫顶层（0 例）——模型唯一一次用对本设备得到 rc2，弃用后陷入
    # 解释器游猎。发现规则＝根层无测试件且深度 ≤3 有含测试件的 tests 目录
    # （金标／材料／隐藏／venv 面整枝剪掉）；命中即把目录显式喂给 pytest／逐目录
    # unittest 并账。根层有测试件（扁平布局）或无发现＝旧路径逐字节不变。
    _top_tests = any(p.suffix == ".py" and p.name.startswith("test_")
                     for p in root.iterdir() if p.is_file()) if root.is_dir() else False
    test_dirs = [] if _top_tests else _discover_test_dirs(root)
    if use_pytest:
        # selector 在场＝调用方点名了要跑的段（bench 逐节点判卷）——目录参不添乱，
        # 收集面由 selector 自己划定（旧行为逐字节）；无 selector 才按发现面收窄
        # （治金标毒化）。
        cmd = [test_py, "-m", "pytest", "-q"]
        if not selector and test_dirs:
            cmd += [str(d) for d in test_dirs]
    elif test_dirs:
        cmd = None                     # 逐目录并账（下方循环）
    else:
        cmd = [test_py, "-m", "unittest", "discover", "-s", ".", "-p", TEST_PATTERN]
    if no_cache and use_pytest:
        # 批 8B preflight：不留 .pytest_cache（工作树字节须与跑前一致）。
        cmd[3:3] = ["-p", "no:cacheprovider"]
    if selector and use_pytest:
        # 多节点拆分（考场移植批随修 2026-11-17）：join 后单参传 pytest＝
        # 整串当一个节点 → not found → preflight 证据空（flask-4045 实证）。
        # bench 引擎修复批（P1.4）：括号深度感知拆分——参数化 id 内嵌换行／
        # 空格不再被拆碎（整串空白拆会把一个 id 撕成 unrecognized arguments）。
        cmd.extend(_selector_nodes(selector))
    env = dict(os.environ)
    # src 布局的仓（pytest/sphinx 等）测试要 import 仓内包，src 必须排在最前；
    # 专题 venv 的 editable 安装指向批 18 的旧工作树，不能让它抢在前头。
    paths = ["."] + (["src"] if (root / "src").is_dir() else [])
    env.update({"PYTHONPATH": os.pathsep.join(paths), "PYTHONDONTWRITEBYTECODE": "1"})
    pycache_tmp = None
    if no_cache:
        # 字节码也赶到仓外：否则 pytest/unittest 仍可能在源树旁写 __pycache__。
        pycache_tmp = tempfile.mkdtemp(prefix="sih-pycache-")
        env["PYTHONPYCACHEPREFIX"] = pycache_tmp
    try:
        if cmd is None:
            # 嵌套布局的 unittest 形：逐目录发现、并账（单 180s 钳/目录，与旧形同）。
            runs = [subprocess.run(
                        [test_py, "-m", "unittest", "discover", "-s", str(d),
                         "-p", TEST_PATTERN],
                        cwd=root, capture_output=True, text=True,
                        timeout=RUN_TESTS_TIMEOUT_S, env=env)
                    for d in test_dirs]
        else:
            runs = [subprocess.run(cmd, cwd=root, capture_output=True, text=True,
                                   timeout=RUN_TESTS_TIMEOUT_S, env=env)]
            # 空收集自愈（pytest 无测试＝退出码 5）：发现面把套件收窄没了就退回
            # 根收集——真实测试住在发现面之外（非 tests 命名目录）时不漏跑。
            if test_dirs and runs[0].returncode == 5:
                runs = [subprocess.run(
                            [test_py, "-m", "pytest", "-q"]
                            + (["-p", "no:cacheprovider"] if no_cache else []),
                            cwd=root, capture_output=True, text=True,
                            timeout=RUN_TESTS_TIMEOUT_S, env=env)]
    finally:
        if pycache_tmp:
            shutil.rmtree(pycache_tmp, ignore_errors=True)
    raw = "".join((r.stdout or "") + (r.stderr or "") for r in runs)
    normalized = _normalize_test_output(raw)
    tail = [ln for ln in normalized.strip().splitlines() if ln.strip()][-5:]
    passed = all(r.returncode == 0 for r in runs)
    returncode = (0 if passed else
                  next(r.returncode for r in runs if r.returncode != 0))
    result = {
        "passed": passed,
        "returncode": returncode,
        "summary": tail,
        # CTX-18：失败的堆栈文件就是「该读的材料」的机器来源；从原始输出抽，
        # 不受临时目录归一化影响。
        "stack_files": [] if passed else extract_stack_files(raw, root),
        # 批 8B（CTX-20）：带函数名与行段的帧（AST 定 start/end），供定位卡现算。
        "frames": [] if passed else extract_frames(raw, root),
        "output_sha": sha16(normalized),
    }
    # 批61 件2/件4：失败测试集 F（统一三元组的控制台文本面——py/failure_set.py
    # 求值，skip 不进 F、error 进 F；green＝空表也是判定）。抽不出唯一判定
    # （无身份／越闭集）＝不落该键——如实缺，不造数据；键缺席时引擎面的 F
    # 轨迹回落 summary∪excerpt 文本提取（同一套求值器）。
    _fs = _failure_set_module()
    if _fs is not None:
        try:
            result["failure_targets"] = sorted(_fs.failure_set_console(raw))
        except _fs.FailureSetError:
            pass
    if not passed:
        # 失败回灌增强（P1 族，2026-11-18）：run_tests fail 时**一律**附断言失败段
        # ——第七场实证（pylint-6506 两局盲修）：summary 只有末 5 行短摘要，断言
        # 原文（「usage 进 stderr」等行为契约）在更早的输出段，工人看不见断言原文
        # 就盲修。excerpt=True（预检面）照旧；_failure_excerpt 自带行数/字符双帽
        # （160 行/12000 字，不因变胖失控）。
        # bench 引擎修复批（P1.4，2026-12-04）：断言段抽取器空手（收集崩／usage
        # 错／FAILED 无 E 段形态）⇒ 回退**原始输出尾部**——空摘录＝模型只见
        # pip 弃用警告盲修（sqlfluff 四题批 11 次实锤）。另落 collect_error
        # 结构化标记（rc∈{4,5} 或输出形制命中——收集崩在源头可辨，账面不必再
        # 靠 rc 反推；rc 本身照旧是 pytest 真值，单一事实源不动）。
        result["failure_excerpt"] = _failure_excerpt_or_tail(raw)
        result["collect_error"] = bool(returncode in (4, 5)
                                       or _COLLECT_ERROR_RE.search(raw))
    return result


# ---------------------------------------------------------------------------
# 探针通道（批81）——模型自己写的验收集
# ---------------------------------------------------------------------------
#
# 病根（smoke4 实证，用户 2026-11-30「测试的那个通道你没修复吗」）：1427/905 两题
# 指令投了两次，模型 660/472 轮**零 edit 零跑测**——共同点＝**可见测试套件全程绿
# （F 恒空）＋真验收在扣发面**：模型**没有任何反馈信号**，无从判断自己的理解对错，
# 自然不敢动手。
#
# 治法：给模型**一个可跑的检验面**。`write_probe` 落探针文件（**只在探针目录
# 内**），`run_probe` 只跑探针目录下的 pytest，读数照 failure_set 三值纪律回给模型
# （green／fail／gap）。
#
# 判据（探针目录／工具名／三值闭集／超时）**全部现读探活册 [probe_channel] 段**
# （`liveness.probe_channel()`）——码里零字面量；段缺＝通道休眠（两支笔不装）。

#: 探针目录缺失时的读数（段缺＝休眠；工具压根不该在场——留此常量只为不崩）。
PROBE_CHANNEL_OFF = {}


def _probe_spec() -> dict:
    """探针通道判据（现读探活册；读不出＝休眠＝空表，不猜默认值）。"""
    try:
        from . import liveness  # noqa: PLC0415——惰性 import（避免环依赖）
        return liveness.probe_channel() or {}
    except Exception:                                   # noqa: BLE001——册读不出即休眠
        return {}


def _probe_dir_name() -> str:
    """探针目录名（相对会话工作区）——现读法册；段缺⇒空串。"""
    return str(_probe_spec().get("dir") or "")


def probe_registry_drift() -> list[str]:
    """**防漂移闸**（批81）：法册声明的两支笔 ⇒ 铭牌册／分发表必须同名同在。

    法册说「探针两支笔叫 write_probe／run_probe」，码里就得**有这两支笔**且
    **名字一致**——法册改名而码没改（或反之）时，此闸点名（fail-closed 的另一
    面：不是静默降级成「探针通道不存在」）。

    返回漂移清单（空表＝对齐）。段缺＝通道休眠＝**不算漂移**（休眠是合法态）。
    """
    spec = _probe_spec()
    if not spec:
        return []
    drift: list[str] = []
    for key in ("write_tool", "run_tool"):
        name = str(spec.get(key) or "")
        if not name:
            drift.append(f"[probe_channel].{key} 为空")
            continue
        if name not in PLATES:
            drift.append(f"{name} 不在铭牌册（PLATES）")
        if name not in IMPL:
            drift.append(f"{name} 不在分发表（IMPL）")
    return drift


def _probe_root(root: Path) -> Path:
    """探针目录的绝对路径（**新建即建**；不在工作区内的目录名＝拒）。"""
    name = _probe_dir_name()
    if not name:
        raise DeviceError("探针通道未启用（探活册缺 [probe_channel] 段）")
    base = Path(root).resolve()
    target = (base / name).resolve()
    if target != base and base not in target.parents:
        raise DeviceError(f"探针目录越界：{name}")
    return target


def write_probe(root: Path, path: str, content: str) -> dict:
    """把探针文件写进**探针目录内**（批81）。

    与 `write_file` 的差别只有一处、但很要紧：**落点被钳在探针目录内**——模型写
    探针不许顺手把探针目录当第二个工作区（那会绕过「探针不进补丁」的剥离面：
    写在目录外的文件是普通文件，进补丁、进 R7 视野；写在目录内的文件被补丁生成
    面自动剥离）。越界＝拒（错里写明探针目录）。

    探针文件名形制（测试前缀／后缀）现读法册；不合形制＝拒（探针是**测试件**，
    不是随便什么文件）。
    """
    if not isinstance(content, str):
        raise DeviceError("write_probe 的 content 必须是字符串")
    spec = _probe_spec()
    if not spec:
        raise DeviceError("探针通道未启用（探活册缺 [probe_channel] 段）")
    if not isinstance(path, str) or not path.strip():
        raise DeviceError("write_probe 的 path 不能为空")
    base = Path(root).resolve()
    pdir = _probe_root(base)
    raw = Path(path)
    # 允许模型给「探针目录/子目录/文件名」或裸文件名——两种都归到探针目录内。
    rel = raw if not raw.is_absolute() else Path(raw.name)
    try:
        rel = rel.relative_to(_probe_dir_name())
    except ValueError:
        pass                                   # 裸文件名（不在探针目录名下）→ 照收
    target = (pdir / rel).resolve()
    if target != pdir and pdir not in target.parents:
        raise DeviceError(
            f"探针只能写在探针目录内：{path}（探针目录＝{_probe_dir_name()}/）")
    name = target.name
    prefix = str(spec.get("test_prefix") or "")
    suffix = str(spec.get("test_suffix") or "")
    if not (name.startswith(prefix) and name.endswith(suffix)):
        raise DeviceError(
            f"探针文件名须形如 {prefix}*{suffix}：{name}（探针是测试件）")
    if target.exists() and not target.is_file():
        raise DeviceError(f"不是普通文件，拒写：{path}")
    target.parent.mkdir(parents=True, exist_ok=True)
    data = content.encode("utf-8")
    existed = target.is_file()
    prev_sha = _blob_sha(target) if existed else ""
    try:
        target.write_bytes(data)
    except OSError as exc:
        raise DeviceError(f"写探针失败：{path}（{exc}）") from exc
    out = {
        "path": target.relative_to(base).as_posix(),
        "bytes": len(data),
        "sha16": _blob_sha(target),
        "created": not existed,
        "probe_dir": _probe_dir_name(),
    }
    if existed and prev_sha:
        out["prev_sha16"] = prev_sha
    return out


def run_probe(root: Path) -> dict:
    """只跑**探针目录下的** pytest（批81）——读数照三值纪律回给模型。

    三值（法册 [probe_channel].outcomes，闭集＝green／fail／gap）：
      * **green**＝探针全过（真信号：模型的理解被自己的探针检验过且通过）；
      * **fail** ＝探针有挂（真信号：探针证伪了当前理解）；
      * **gap** ＝收集崩／跑不起来（**不是**通过也不是失败——无读数，如实标 gap）。

    与 `run_tests` 的差别：**收集面被钳在探针目录内**（不许跑成全仓套件——
    那是验收面，不是模型的检验面）；读数里的 F 是**探针的** F（不是验收面的 F）。
    """
    spec = _probe_spec()
    if not spec:
        raise DeviceError("探针通道未启用（探活册缺 [probe_channel] 段）")
    base = Path(root).resolve()
    pdir = _probe_root(base)
    prefix = str(spec.get("test_prefix") or "")
    suffix = str(spec.get("test_suffix") or "")
    probes = sorted(str(p.relative_to(pdir).as_posix())
                    for p in pdir.rglob(f"{prefix}*{suffix}")
                    if p.is_file()) \
        if pdir.is_dir() else []
    if not probes:
        # 无探针＝**无读数**（gap）——不是「绿」。三值闭集现读法册。
        gap = "gap" if "gap" in tuple(spec.get("outcomes") or ()) else ""
        if not gap:
            raise DeviceError("探活册 [probe_channel].outcomes 缺 gap 值——fail-closed")
        return {
            "outcome": gap,
            "probes": [],
            "n_total": 0,
            "n_failed": 0,
            "failure_targets": [],
            "summary": [f"探针目录内无探针文件（{_probe_dir_name()}/ 下无 "
                        f"{prefix}*{suffix}）——没有可跑的检验面"],
            "probe_dir": _probe_dir_name(),
        }
    test_py = os.environ.get("SIH_TEST_PYTHON", "").strip() or sys.executable
    timeout = int(spec.get("timeout_s") or 0) or 120
    cmd = [test_py, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
    cmd += [f"{_probe_dir_name()}/{name}" for name in probes]
    env = dict(os.environ)
    env.update({"PYTHONDONTWRITEBYTECODE": "1"})
    pycache_tmp = tempfile.mkdtemp(prefix="sih-probe-pycache-")
    env["PYTHONPYCACHEPREFIX"] = pycache_tmp
    try:
        proc = subprocess.run(cmd, cwd=base, capture_output=True, text=True,
                              timeout=timeout, env=env)
        raw = (proc.stdout or "") + (proc.stderr or "")
        returncode = int(proc.returncode)
    except subprocess.TimeoutExpired:
        raw = f"探针跑测超时（>{timeout}s）"
        returncode = 124
    except (OSError, subprocess.SubprocessError) as exc:
        raw = f"探针跑测起不来：{exc}"
        returncode = 125
    finally:
        shutil.rmtree(pycache_tmp, ignore_errors=True)
    normalized = _normalize_test_output(raw)
    tail = [ln for ln in normalized.strip().splitlines() if ln.strip()][-5:]
    # 三值判定（按 pytest 的退出码语义，**零题目知识**）：
    #   * rc=0 ＝ 全部通过 ＝ **green**；
    #   * rc=1 ＝ 有测试挂了 ＝ **fail**（探针证伪了当前理解）；
    #   * 其余（2＝收集崩中断／3＝内部错／4＝用法错／5＝没收集到测试／
    #     124＝超时／125＝起不来）＝ **gap**——「没跑起来」**不是**通过，也不是
    #     失败：如实标无读数。
    failed_targets: list[str] = []
    _fs = _failure_set_module()
    if _fs is not None:
        try:
            failed_targets = sorted(_fs.failure_set_console(raw))
        except _fs.FailureSetError:
            failed_targets = []
    if returncode == 0:
        outcome = "green"
    elif returncode == 1:
        outcome = "fail"
    else:
        outcome = "gap"
    # 三值闭集现读法册（码里零闭集字面量）：法册没列的读数＝拒载（fail-closed，
    # 不产出越闭集的读数）。
    allowed = tuple(spec.get("outcomes") or ())
    if outcome not in allowed:
        raise DeviceError(
            f"探针读数越闭集：{outcome!r}（闭集＝{list(allowed)}）——fail-closed")
    return {
        "outcome": outcome,
        "probes": probes,
        "n_total": len(probes),
        "n_failed": len(failed_targets),
        "failure_targets": failed_targets,
        "summary": tail,
        "returncode": returncode,
        "output_sha": sha16(normalized),
        "probe_dir": _probe_dir_name(),
    }


# ---------------------------------------------------------------------------
# 批 8B：失败堆栈 → 帧 → 定位卡（零模型，只由本会话账本事件绑定）
# ---------------------------------------------------------------------------
def _is_test_path(rel: str) -> bool:
    """测试文件判据：定位卡条目不许出现测试名（R3-FINAL §三 工牌／§四 负例）。"""
    parts = rel.split("/")
    name = parts[-1] if parts else rel
    return (name.startswith("test_") or name.endswith("_test.py")
            or name == "conftest.py" or "tests" in parts[:-1]
            or "test" in parts[:-1])


def _symbol_span(root: Path, rel: str, lineno: int) -> tuple[int, int, str] | None:
    """行号 → 所在函数／类的行段（AST 定 start/end；长函数夹到 ≤60 行）。

    CTX-20 要求条目行段落在帧行段之内且不超过 60 行；这里先取最小包围定义，
    再以出错行为中心夹窗，保证 span 含 lineno 且仍在定义体内。
    """
    p = Path(root) / rel
    try:
        tree = ast.parse(p.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return None
    best: tuple[int, int, str] | None = None
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        start = int(getattr(node, "lineno", 0) or 0)
        end = int(getattr(node, "end_lineno", 0) or 0)
        if not (start and end and start <= lineno <= end):
            continue
        if best is None or (end - start) < (best[1] - best[0]):
            best = (start, end, str(getattr(node, "name", "")))
    if best is None:
        return None
    start, end, name = best
    if end - start + 1 > MAX_SPAN_LINES:
        start = max(start, lineno - 2)
        end = min(end, start + MAX_SPAN_LINES - 1)
        if end < lineno:
            end = lineno
            start = max(best[0], end - MAX_SPAN_LINES + 1)
    return start, end, name


def extract_frames(output: str, root: Path) -> list[dict]:
    """失败输出 → 帧表（去重保序，最多 MAX_FRAMES 条）。

    帧＝{path, lineno, symbol, origin, start, end, selectable, rank}：
      - path 折成工作目录内相对路径（越界／标准库即丢）；
      - symbol 取堆栈的 `in f`，AST 能定段就用 AST 的函数名；
      - rank 0/1 只给前两条**非测试**帧（R3-FINAL §六：选择自由度仍留在这里）；
      - 测试帧 selectable=False（条目不许带测试名）。
    """
    root = Path(root).resolve()
    hits: list[dict] = []
    seen: set[tuple[str, int]] = set()

    def add(raw_path: str, raw_line, func: str, origin: str) -> None:
        try:
            lineno = int(raw_line)
        except (TypeError, ValueError):
            return
        rel = _source_rel(raw_path, root)
        if not rel or (rel, lineno) in seen:
            return
        seen.add((rel, lineno))
        span = _symbol_span(root, rel, lineno)
        if span:
            start, end, name = span
        else:
            start = max(1, lineno - 1)
            end = lineno
            name = ""
        symbol = (name or str(func or "").strip() or "?")
        is_test = _is_test_path(rel)
        hits.append({"path": rel, "lineno": lineno, "symbol": symbol,
                     "origin": origin, "start": start, "end": end,
                     "selectable": not is_test})

    for m in _FRAME_UNITTEST_RE.finditer(output or ""):
        add(m.group("path"), m.group("line"), m.group("func"), "unittest")
    for m in _FRAME_PYTEST_RE.finditer(output or ""):
        add(m.group("path"), m.group("line"), m.group("func"), "pytest")

    frames = hits[:MAX_FRAMES]
    rank = 0
    for f in frames:
        if f["selectable"] and rank < 2:
            f["rank"] = rank
            rank += 1
        else:
            f["rank"] = 2
    return frames


def _parse_py(root: Path, rel: str) -> ast.Module | None:
    try:
        return ast.parse((Path(root) / rel).read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return None


def _line_count(root: Path, rel: str) -> int:
    try:
        return max(1, len((Path(root) / rel).read_text(encoding="utf-8").splitlines()))
    except (OSError, UnicodeDecodeError):
        return 1


# ---------------------------------------------------------------------------
# 批 12：「测试也是上下文」——失败测试函数的完整源码＋它自己的失败断言段
# ---------------------------------------------------------------------------
def _test_function_def(root: Path, rel: str, lineno: int) -> tuple[str, int, int] | None:
    """行号 → 所在测试函数（含类方法）的**完整**定义段。

    与 `_symbol_span` 的分工：那个给定位卡用（以出错行为中心夹到 ≤60 行）；这里要的
    是**函数本体**（批 12 要求整段源码），故不夹窗。取最小包围的 FunctionDef／
    AsyncFunctionDef；类体上的断言（少见）退回最小包围 ClassDef。
    """
    tree = _parse_py(root, rel)
    if tree is None:
        return None
    best: tuple[int, int, str] | None = None
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        start = int(getattr(node, "lineno", 0) or 0)
        end = int(getattr(node, "end_lineno", 0) or 0)
        if not (start and end and start <= lineno <= end):
            continue
        if best is None or (end - start) < (best[1] - best[0]):
            best = (start, end, str(getattr(node, "name", "")))
    if best is None:
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            start = int(getattr(node, "lineno", 0) or 0)
            end = int(getattr(node, "end_lineno", 0) or 0)
            if start and end and start <= lineno <= end:
                if best is None or (end - start) < (best[1] - best[0]):
                    best = (start, end, str(getattr(node, "name", "")))
    if best is None:
        return None
    return best[2], best[0], best[1]


def _excerpt_for(output: str, symbol: str, limit: int = 40) -> str:
    """pytest 输出 → **该测试函数**那一段失败块（批 12 修正）。

    多测试同错时（本仓 #408 就是两条测试一起红），整段 excerpt 的第一块讲的可能是
    另一个测试，贴到卡上会让模型对着 A 的期望改 B。pytest 的失败块以
    `___… test_name ___…` 分隔，这里按名字切；切不到就退回整段（并在调用方标注）。
    """
    text = str(output or "")
    if not symbol:
        return text.strip()
    lines = text.splitlines()
    start = None
    for i, line in enumerate(lines):
        s = line.strip()
        if not s or not s.startswith("_"):
            continue
        # 形如 `________ test_foo ________`；也接受 `____ TestCls.test_foo ____`
        core = s.strip("_ ").strip()
        if core.endswith(symbol) or core == symbol or core.split(".")[-1] == symbol:
            start = i
            break
    if start is None:
        return text.strip()
    end = len(lines)
    for j in range(start + 1, len(lines)):
        s = lines[j].strip()
        if s.startswith("_") and s.strip("_ ").strip() and set(s.replace(" ", "")) <= {"_"}:
            end = j
            break
    block = "\n".join(lines[start:end]).strip()
    return "\n".join(block.splitlines()[:limit])


def extract_test_evidence(root: Path, frames: list[dict],
                          excerpt: str = "") -> dict:
    """失败帧 → 测试证据：**只带最内层那个测试侧帧所在的那一个测试函数**。

    取法（安全约束：不带整个测试文件、不带同文件别的测试）：
      1. 只认 `selectable=False` 且路径是测试文件的帧（`_is_test_path`）；
      2. 取**最内层**的那一帧＝堆栈里最后出现的那一帧（离失败点最近，通常就是
         失败的测试函数本身）；
      3. 用 AST 找该行所在的函数／类方法定义，按 lineno/end_lineno 切出**完整**
         函数源码（不夹窗、不带相邻函数）。
    返回 `{path, symbol, span:{start,end}, source_text, failure_excerpt}`；
    没有测试帧、AST 定不到函数或文件读不了，一律回空表（负例：不注入、不许崩）。
    """
    root = Path(root).resolve()
    text_excerpt = str(excerpt or "")
    test_frames = [f for f in (frames or [])
                   if f.get("selectable") is False
                   and str(f.get("path") or "")
                   and _is_test_path(str(f.get("path") or ""))]
    if not test_frames:
        return {}
    # 批 12 修正②：源码与摘录必须讲**同一个测试**。优先挑「名字出现在摘录里」的最内层
    # 测试帧；都匹配不上就退回最内层那帧，但**不带摘录**（宁缺不错配——拿 A 的期望去
    # 改 B 比不给更坏）。
    frame = test_frames[-1]
    for f in reversed(test_frames):
        sym = str(f.get("symbol") or "")
        if sym and sym in text_excerpt:
            frame = f
            break
    rel = str(frame["path"])
    try:
        lineno = int(frame.get("lineno") or 0)
    except (TypeError, ValueError):
        return {}
    found = _test_function_def(root, rel, lineno)
    if found is None:
        return {}
    symbol, start, end = found
    try:
        lines = (Path(root) / rel).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return {}
    if start < 1 or end < start or end > len(lines):
        return {}
    return {
        "path": rel,
        "symbol": symbol or str(frame.get("symbol") or ""),
        "span": {"start": start, "end": end},
        "source_text": "\n".join(lines[start - 1:end]),
        # 批 12 修正：excerpt 要**对得上这个测试**，否则卡上会拿 A 的期望去改 B。
        "failure_excerpt": (_excerpt_for(text_excerpt, symbol)
                            if (symbol or "") in text_excerpt else ""),
    }


# 批 9：扩散只往仓内走。依赖目录／缓存目录里即便有同名模块也不算「被测源码」。
_SKIP_DIRS = {".git", ".hg", ".svn", ".venv", "venv", "env", "site-packages",
              "node_modules", "build", "dist", "__pycache__", ".pytest_cache",
              ".tox", ".mypy_cache", ".ruff_cache"}


def _module_files(root: Path, dotted: str) -> list[str]:
    """点分模块名 → 仓内文件（`x/y.py` 或 `x/y/__init__.py`）；越界／依赖目录即空。"""
    dotted = str(dotted or "").strip(".")
    if not dotted:
        return []
    base = Path(root).joinpath(*dotted.split("."))
    out: list[str] = []
    for cand in (base.with_suffix(".py"), base / "__init__.py"):
        try:
            rel = cand.relative_to(root).as_posix()
        except ValueError:
            continue
        if any(part in _SKIP_DIRS for part in rel.split("/")):
            continue
        if cand.is_file() and rel not in out:
            out.append(rel)
    return out


def _module_defs(root: Path, rel: str) -> list[dict]:
    """模块顶层函数／类定义（`{name,lineno,end}`，按定义行排序）。"""
    tree = _parse_py(root, rel)
    if tree is None:
        return []
    out: list[dict] = []
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        name = str(getattr(node, "name", "") or "")
        lineno = int(getattr(node, "lineno", 0) or 0)
        end = int(getattr(node, "end_lineno", lineno) or lineno)
        if name and lineno:
            out.append({"name": name, "lineno": lineno, "end": end})
    return sorted(out, key=lambda d: d["lineno"])


def _def_span(root: Path, rel: str, lineno: int, end_lineno: int) -> tuple[int, int]:
    """定义行 → 卡面行段：定义行为中心 ±IMPORT_SPAN_LINES，夹在文件内。

    若这段覆盖整份文件，收窄到定义体本身（避免「全文件当卡」；恒 ≤41≤60 行）。
    """
    total = _line_count(root, rel)
    start = max(1, lineno - IMPORT_SPAN_LINES)
    end = min(total, lineno + IMPORT_SPAN_LINES)
    if start == 1 and end == total and total > 1:
        start = max(1, lineno)
        end = min(total, max(start, end_lineno))
    if end < lineno:
        end = min(total, lineno)
    return start, end


def _task_words(task: str) -> list[str]:
    """任务文本 → 排序用词（小写、非字母数字切、长度≥3、保序去重）。"""
    words: list[str] = []
    for raw in re.split(r"[^0-9a-z]+", str(task or "").lower()):
        if len(raw) >= TASK_WORD_MIN and raw not in words:
            words.append(raw)
    return words


def _lex_score(symbol: str, words: list[str]) -> int:
    """符号名（小写）里命中的任务词个数（子串命中，一词只计一次）。"""
    name = str(symbol or "").lower()
    return sum(1 for w in words if w in name)


def _assign_targets(node: ast.AST) -> list[str]:
    """赋值目标里的名字（含元组／列表解包；属性／下标目标不算模块级名字）。"""
    out: list[str] = []
    if isinstance(node, ast.Name):
        out.append(node.id)
    elif isinstance(node, (ast.Tuple, ast.List)):
        for elt in node.elts:
            out.extend(_assign_targets(elt))
    elif isinstance(node, ast.Starred):
        out.extend(_assign_targets(node.value))
    return out


def _module_reference_graph(root: Path, rel: str) -> tuple[dict[str, set[str]], dict[str, ast.AST]]:
    """模块内引用图（纯 ast）：节点＝顶层 def/class 名＋模块级赋值目标名。

    边＝函数／类体里出现的 `ast.Name`、模块级赋值右值里的 `ast.Name`；
    `ast.Attribute` 只收 attr 落在本模块节点集里的（自引用 `mod.f` 少见，可选）。
    返回 `(edges, defs)`：`defs` 只含顶层 def/class（二跳候选的闭集）。
    """
    tree = _parse_py(root, rel)
    if tree is None:
        return {}, {}

    nodes: set[str] = set()
    defs: dict[str, ast.AST] = {}
    blocks: list[tuple[str, ast.AST]] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            name = str(getattr(node, "name", "") or "")
            if not name:
                continue
            nodes.add(name)
            defs[name] = node
            blocks.append((name, node))
            continue
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            values = node.value if isinstance(node.value, ast.AST) else None
            targets: list[ast.AST] = []
            if isinstance(node, ast.Assign):
                targets = list(node.targets)
            else:
                if node.target is not None:
                    targets = [node.target]
            if values is None or not targets:
                continue
            for target in targets:
                for name in _assign_targets(target):
                    nodes.add(name)
                    blocks.append((name, values))

    edges: dict[str, set[str]] = {name: set() for name in nodes}
    for src, block in blocks:
        for sub in ast.walk(block):
            if isinstance(sub, ast.Name):
                if sub.id in nodes:
                    edges[src].add(sub.id)
            elif isinstance(sub, ast.Attribute) and sub.attr in nodes:
                edges[src].add(sub.attr)
    return edges, defs


def reference_neighbor_entries(root: Path, neighbors: list[dict],
                               task: str = "",
                               limit: int | None = None) -> list[dict]:
    """一跳条目 → 模块内引用图再扩散（批 10 的二跳，纯 ast、零模型）。

    规则：
      1. 同一模块内建图：顶层 def/class 名＋模块级赋值目标名；边＝函数体／类体
         与赋值右值里的 `ast.Name`（及同模块 `Attribute.attr`）；
      2. 从一跳条目出发 BFS，深度 ≤GRAPH_MAX_DEPTH；有 `match=="call"` 的入口
         时只从这些强入口出发（入口优先）；
      3. 候选只保留模块顶层 def/class，且排除一跳已给出的 (path,symbol)；
      4. 二跳候选的 `hop` 恒为 2（相对测试帧是第二跳），`tier` 继承起点的
         match 等级（call=0／weak-call=1／import=2）；
      5. reason 只写规则 id：命中任务词→"任务词命中"，否则"调用图2跳"。
    """
    root = Path(root).resolve()
    words = _task_words(task)
    by_module: dict[str, list[dict]] = {}
    for entry in neighbors or []:
        rel = str(entry.get("path") or "")
        if rel:
            by_module.setdefault(rel, []).append(entry)

    out: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for mod_rel, entries in by_module.items():
        edges, defs = _module_reference_graph(root, mod_rel)
        if not edges or not defs:
            continue
        strong = [e for e in entries if e.get("match") == "call"]
        starts = strong or list(entries)
        already = {(mod_rel, str(e.get("symbol") or "")) for e in entries}
        for start in starts:
            source = str(start.get("symbol") or "")
            if source not in edges:
                continue
            tier = {"call": 0, "weak-call": 1}.get(str(start.get("match") or ""), 2)
            dist = {source: 0}
            queue: deque[str] = deque([source])
            while queue:
                cur = queue.popleft()
                depth = dist[cur]
                if depth >= GRAPH_MAX_DEPTH:
                    continue
                for nxt in sorted(edges.get(cur, ())):
                    if nxt in dist:
                        continue
                    dist[nxt] = depth + 1
                    queue.append(nxt)
                    if nxt not in defs:
                        continue
                    key = (mod_rel, nxt)
                    if key in already or key in seen:
                        continue
                    seen.add(key)
                    dnode = defs[nxt]
                    lineno = int(getattr(dnode, "lineno", 0) or 0)
                    if not lineno:
                        continue
                    end_lineno = int(getattr(dnode, "end_lineno", lineno) or lineno)
                    start_line, end_line = _def_span(root, mod_rel, lineno, end_lineno)
                    lex = _lex_score(nxt, words)
                    out.append({
                        "path": mod_rel, "symbol": nxt, "lineno": lineno,
                        "span": [start_line, end_line],
                        "reason": "任务词命中" if lex else "调用图2跳",
                        "hop": 2, "tier": tier, "_lex": lex,
                    })
    return out[:limit] if limit else out


def _called_names(tree: ast.Module) -> set[str]:
    """测试里的调用表达式名（`f()` 取 Name，`mod.f()` 取 Attribute 的 f）。"""
    names: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name):
            names.add(func.id)
        elif isinstance(func, ast.Attribute):
            names.add(func.attr)
    return names


def _package_prefix(rel: str, level: int) -> str:
    """相对导入（level≥1）→ 点分前缀（按测试文件所在目录逐级上溯）。"""
    base = Path(rel).parent
    for _ in range(max(0, level - 1)):
        base = base.parent
    return ".".join(p for p in base.as_posix().split("/") if p and p != ".")


def _import_sites(root: Path, rel: str) -> list[tuple[str, str | None]]:
    """测试文件的 import 面 → [(模块相对路径, 符号名或 None)]（保序、去重）。

    - `import a.b`            → a/b.py 或 a/b/__init__.py，符号 None（按调用名筛）；
    - `from a.b import f`     → 先试子模块 a/b/f，再试 a/b.py 里的符号 f；
    - `from .x import f`      → 相对导入按测试文件所在包折算前缀；
    - `from a.b import *`     → 同 `import a.b`（按调用名筛）。
    """
    tree = _parse_py(root, rel)
    if tree is None:
        return []
    nodes = [n for n in ast.walk(tree)
             if isinstance(n, (ast.Import, ast.ImportFrom))]
    nodes.sort(key=lambda n: (int(getattr(n, "lineno", 0) or 0),
                              int(getattr(n, "col_offset", 0) or 0)))
    out: list[tuple[str, str | None]] = []

    def add(module: str, symbol: str | None) -> None:
        for mod_rel in _module_files(root, module):
            item = (mod_rel, symbol)
            if item not in out:
                out.append(item)

    for node in nodes:
        if isinstance(node, ast.Import):
            for alias in node.names:
                add(alias.name, None)
            continue
        module = str(node.module or "")
        if node.level:
            prefix = _package_prefix(rel, int(node.level))
            module = f"{prefix}.{module}" if prefix and module else (prefix or module)
        for alias in node.names:
            if alias.name == "*":
                add(module, None)
                continue
            # 子模块优先（`from pkg import mod` 的 mod 常是模块）
            add(f"{module}.{alias.name}" if module else alias.name, None)
            add(module, alias.name)
    return out


def import_neighbor_entries(root: Path, frames: list[dict],
                            limit: int = LOCATOR_MAX_ENTRIES * 4) -> list[dict]:
    """测试帧 → import 的仓内模块 → 函数／类定义（批 9 的一跳扩散）。

    返回条目带内部键 `match`（"call"／"import"），由 `locator_entries` 排序后
    再剥成纯卡面。规则（零模型、纯静态）：
      1. 只从 `selectable=False` 的测试帧出发（测试名不进卡，也不当扩散源）；
      2. 只认仓内模块（标准库／第三方解析不到仓内文件即丢）；
      3. `from m import f` 收 m 里的 f；`import m`／`from m import *` 只收被
         调用名（`f()`／`m.f()`）命中的顶层定义；
      4. 行段＝定义行为中心 ±IMPORT_SPAN_LINES，夹在文件内；覆盖整份文件时
         收窄到定义体（避免「全文件当卡」）；
      5. 上限 LIMIT 条，先被调用、后被导入。
    """
    root = Path(root).resolve()
    test_files: list[str] = []
    for f in frames or []:
        rel = str(f.get("path") or "")
        if rel and _is_test_path(rel) and rel not in test_files:
            test_files.append(rel)
    if not test_files:
        return []

    strong: set[str] = set()   # 失败测试函数内的调用（最强信号）
    weak: set[str] = set()     # 同一测试文件里任何位置的调用（次强）
    # 真仓的测试文件会调用几十个符号（如 tabulate 的 test_output.py），只按整文件
    # 收名称会让真正失败那一条被挤掉；故先按帧行段收窄到失败测试函数。
    spans_by_file: dict[str, list[tuple[int, int]]] = {}
    for f in frames or []:
        rel = str(f.get("path") or "")
        if not rel or not _is_test_path(rel):
            continue
        try:
            start = int(f.get("start", 0) or 0)
            end = int(f.get("end", 0) or 0)
        except (TypeError, ValueError):
            start = end = 0
        spans_by_file.setdefault(rel, []).append((start, end))
    for test_rel in test_files:
        tree = _parse_py(root, test_rel)
        if tree is None:
            continue
        weak |= _called_names(tree)
        spans = [s for s in spans_by_file.get(test_rel, []) if s[1] >= s[0] > 0]
        if not spans:
            strong |= _called_names(tree)
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            lineno = int(getattr(node, "lineno", 0) or 0)
            if not any(start <= lineno <= end for start, end in spans):
                continue
            func = node.func
            if isinstance(func, ast.Name):
                strong.add(func.id)
            elif isinstance(func, ast.Attribute):
                strong.add(func.attr)

    raw: list[tuple[int, int, int, dict]] = []
    order = 0
    seen: set[tuple[str, str]] = set()
    for test_rel in test_files:
        for mod_rel, symbol in _import_sites(root, test_rel):
            if _is_test_path(mod_rel) or mod_rel == test_rel:
                continue
            if mod_rel in test_files:
                continue
            defs = _module_defs(root, mod_rel)
            picked: list[tuple[dict, str]] = []
            if symbol is not None:
                target = next((d for d in defs if d["name"] == symbol), None)
                if target is None:
                    continue
                picked.append((target, symbol))
            else:
                picked = [(d, d["name"]) for d in defs if d["name"] in weak]
            for d, name in picked:
                key = (mod_rel, d["name"])
                if key in seen:
                    continue
                seen.add(key)
                lineno = d["lineno"]
                start, end = _def_span(root, mod_rel, lineno, d["end"])
                if name in strong:
                    tier, match = 0, "call"
                elif name in weak:
                    tier, match = 1, "weak-call"
                else:
                    tier, match = 2, "import"
                entry = {"path": mod_rel, "symbol": d["name"], "lineno": lineno,
                         "span": [start, end], "reason": "导入邻居",
                         "match": match}
                raw.append((tier, order, lineno, entry))
            order += 1

    raw.sort(key=lambda row: (row[0], row[1], row[2]))
    return [row[3] for row in raw[:limit]]


def locator_entries(frames: list[dict],
                    limit: int = LOCATOR_MAX_ENTRIES,
                    root: Path | None = None,
                    task: str = "") -> list[dict]:
    """帧表 → 定位卡条目（≤limit 条，{path,symbol,lineno,span,reason}）。

    reason 只写规则 id（堆栈命中／导入邻居／调用图2跳／任务词命中），**不写测试名
    与期望值**：卡是方向不是答案。只收可选中（非测试）且 rank∈{0,1} 的帧；
    行段越界即丢。

    批 9：传 `root` 时再走一跳扩散（测试帧 → import 的仓内模块 → 被导入的
    函数／类定义）。
    批 10：一跳条目再走模块内引用图二跳（深度≤2），候选只收顶层 def/class；
    排序公式恒为 `(-lex, tier, hop, lineno)`：
      lex＝任务文本词在符号名里的命中个数；tier＝call 0／weak-call 1／import 2
      （二跳继承起点）；hop＝一跳 1／二跳 2；末位按定义行升序。空任务时 lex
      全为 0，退化回批 9 的「被调用 > 被导入」结构序。
    """
    stack: list[dict] = []
    for f in frames or []:
        if not f.get("selectable") or f.get("rank") not in (0, 1):
            continue
        start, end = int(f.get("start", 0)), int(f.get("end", 0))
        if start < 1 or end < start or end - start + 1 > MAX_SPAN_LINES:
            continue
        entry = {"path": str(f.get("path", "")), "symbol": str(f.get("symbol", "")),
                 "lineno": int(f.get("lineno", 0)),
                 "span": [start, end], "reason": "堆栈命中"}
        if not (entry["path"] and entry["symbol"] and entry["lineno"]):
            continue
        if entry not in stack:
            stack.append(entry)

    if root is None:
        return stack[:limit]

    words = _task_words(task)
    neighbors = import_neighbor_entries(Path(root), frames)
    expanded = reference_neighbor_entries(Path(root), neighbors, task=task)

    tier_of = {"call": 0, "weak-call": 1, "import": 2}
    rows: list[dict] = []
    for entry in stack:
        row = dict(entry)
        row.update({"hop": 1, "tier": 0, "_lex": _lex_score(row["symbol"], words)})
        rows.append(row)
    for entry in neighbors:
        row = dict(entry)
        row.update({"hop": 1, "tier": tier_of.get(str(entry.get("match")), 2),
                    "_lex": _lex_score(row["symbol"], words)})
        rows.append(row)
    rows.extend(expanded)
    rows.sort(key=lambda e: (-int(e.get("_lex", 0)), int(e["tier"]),
                             int(e["hop"]), int(e["lineno"])))

    out: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for entry in rows:
        key = (entry["path"], entry["symbol"])
        if key in seen:
            continue
        seen.add(key)
        out.append({k: entry[k] for k in
                    ("path", "symbol", "lineno", "span", "reason")})
        if len(out) >= limit:
            break
    return out


def _purge_caches(root: Path) -> None:
    """清 .pytest_cache 与所有 __pycache__（preflight 的「不改树」前提）。"""
    root = Path(root)
    shutil.rmtree(root / ".pytest_cache", ignore_errors=True)
    for path in root.rglob("__pycache__"):
        if ".git" in path.parts:
            continue
        shutil.rmtree(path, ignore_errors=True)


def _tree_digest(root: Path) -> str:
    """工作树字节摘要（跳 .git／缓存目录）：preflight 跑前跑后必须同值。"""
    root = Path(root).resolve()
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if ".git" in rel.parts or "__pycache__" in rel.parts \
                or ".pytest_cache" in rel.parts:
            continue
        if p.is_dir():
            continue
        h.update(rel.as_posix().encode("utf-8") + b"\0")
        try:
            h.update(p.read_bytes())
        except OSError:
            h.update(b"<unreadable>")
        h.update(b"\0")
    return h.hexdigest()


def _git_porcelain(root: Path) -> str | None:
    """git 工作区清单；不是 git 仓返回 None（用 _tree_digest 兜底）。"""
    try:
        proc = subprocess.run(["git", "status", "--porcelain"], cwd=Path(root),
                              capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout


def preflight(root: Path, selector: str | None = None,
              task: str = "") -> dict:
    """零模型预检（CTX-18／CTX-20 的喂料步）。

    做四件事：
      1. 清缓存后给工作树拍字节快照；
      2. 调 `run_tests(root, no_cache=True)` 真跑一次（-p no:cacheprovider＋
         字节码写到仓外）；
      3. 从原始输出抽失败帧、生成 ≤3 条定位条目；批 12 另抽**最内层测试帧所在
         的那个测试函数**的完整源码与断言失败段（`test_evidence`）；
      4. 再清缓存、再拍快照，**字节一变即 preflight 失败**（不落半个证据）。

    返回 `{passed, returncode, summary, stack, frames, locator, test_evidence, clean, ...}`。
    `stack` 只留 {path,symbol,lineno}（账本用的最小面），`frames`／`locator`／
    `test_evidence` 给装配侧现算。全程不调模型、不写源文件。
    """
    root = Path(root).resolve()
    _purge_caches(root)
    before = _tree_digest(root)
    before_git = _git_porcelain(root)
    run = run_tests(root, no_cache=True, selector=selector, excerpt=True)
    _purge_caches(root)
    after = _tree_digest(root)
    after_git = _git_porcelain(root)

    changed: list[str] = []
    if before != after:
        changed.append("tree-bytes")
    if before_git is not None and after_git is not None and before_git != after_git:
        changed.append("git-status")
    if changed:
        raise DeviceError(
            f"preflight 失败：工作树在预检中被改动（{changed}）；"
            f"拒绝把染过的证据交给写手")

    frames = list(run.get("frames") or [])
    stack = [{"path": f["path"], "symbol": f["symbol"], "lineno": f["lineno"]}
             for f in frames]
    return {
        "passed": run["passed"],
        "returncode": run["returncode"],
        "summary": run["summary"],
        "stack": stack,
        "frames": frames,
        "locator": locator_entries(frames, root=root, task=task),
        # 批 12：只带这一根测试函数的源码＋它自己的失败输出（空表＝没有失败测试帧）。
        "test_evidence": extract_test_evidence(root, frames,
                                               run.get("failure_excerpt") or ""),
        "stack_files": list(run.get("stack_files") or []),
        "output_sha": run["output_sha"],
        "clean": True,
        "tree_sha": after,
        "audience": "builder",
    }


# ---------------------------------------------------------------------------
# B4（意图管线接入，2026-11-10）＋M1（本地重编排，2026-11-10）：`intent_decompose`
# 是**零模型工具步**——一句话需求 → 一棵任务树，交给上下文装配面压成 `intent-tree`
# 小节。M1 起默认走**本仓本地管线**（`intentpipe.pipeline`：出卡→填卡→三闸→挂枝），
# 不再起外部子进程。四处纪律：
#   一 默认本地：管线、卡协议、三闸、挂枝规则全在本仓，模型只经 provider 层；
#   二 `SIH_INTENTPIPE_CMD` 显式配了才走 `intentpipe.adapter` 子进程（保留的兼容／
#     回退面，默认不用）——没配就绝不静默换路；
#   三 失败关闭：端口未配／重问用尽／坏形状／空树一律 `DeviceError`——
#     **不静默返回空树**（否则下游会把「没接上」当成「没有树」继续跑）；
#   四 只读：不写工作区、不落盘（树进会话物件库由网关做）。
INTENT_TIMEOUT_S = 600


def _ledger_task(ledger) -> str:
    """会话任务正文（只读账本 `session.opened.task`；没有就空串）。"""
    for ev in reversed(list(getattr(ledger, "events", None) or [])):
        if ev.get("type") != "session.opened":
            continue
        return str((ev.get("payload") or {}).get("task") or "").strip()
    return ""


def intent_decompose(root: Path, text: str | None = None, *,
                     options: dict | None = None,
                     ledger=None, actor: str = "", step: str = "") -> dict:
    """把一句话需求拆成任务树（B4／M1）：`(text) → {ok, tree, readings, pipeline_sha}`。

    `text` 缺省取本会话 `session.opened.task`（工具步由网关注入 ledger，模型入参里
    给不了会话账）。`options` 走本仓契约的字段闭集（见 `intentpipe.contract`）。

    默认走本地管线（`intentpipe.pipeline`）；只有显式设了 `SIH_INTENTPIPE_CMD`
    才走保留的 `intentpipe.adapter` 子进程（兼容／回退面）。

    失败一律 `DeviceError` 并写明闭集 reason（`upstream_unavailable`／`over_budget`／
    `bad_input`／`domain_violation`／`structure_invalid`），不返回半个树。
    """
    _ = root  # 统一设备签名：意图管线不碰工作区
    _ = (actor, step)  # 网关注入的会话面（本设备只读 ledger，不用这两格）
    from .intentpipe import adapter, fill, pipeline

    body = text if isinstance(text, str) and text.strip() else _ledger_task(ledger)
    if not body:
        raise DeviceError(
            "intent_decompose 缺 text：入参没给，账上也没有 session.opened.task")
    if options is not None and not isinstance(options, dict):
        raise DeviceError("intent_decompose 的 options 须是表")
    opts = dict(options or {})
    cmd = os.environ.get("SIH_INTENTPIPE_CMD", "").strip()
    if cmd:
        # 回退面（默认不用）：外部命令的 stdin/stdout 协议。
        opts.setdefault("timeout_s", INTENT_TIMEOUT_S)
        out = adapter.run("decompose", {"text": body, "options": opts})
    else:
        out = pipeline.decompose(body, fill=fill.from_env(),
                                 options=opts or None)
    if not out.get("ok"):
        reason = str(out.get("reason") or "upstream_unavailable")
        details = [str(row.get("detail") or "") for row in (out.get("errors") or [])
                   if isinstance(row, dict)]
        detail = "；".join(d for d in details if d) or "上游没给合规答复"
        raise DeviceError(f"意图管线拆解失败（{reason}）：{detail}")
    tree = out.get("tree")
    if not isinstance(tree, dict) or not tree.get("nodes"):
        # 契约已经拦过；这里再 fail-closed 一次（空树不许冒充「拆解完成」）。
        raise DeviceError("意图管线返回空树（structure_invalid：nodes 为空）")
    return {"ok": True, "tree": tree,
            "readings": dict(out.get("readings") or {}),
            "pipeline_sha": str(out.get("pipeline_sha") or "")}


def declare_unknown(root: Path, reason: str, missing: list | None = None) -> dict:
    """不足声明（CTX-19）：只做形状校验；差集对不对由运行时按账本判。

    `missing` 必须显式给出（空表也合法，但字段不许缺）——「没说差哪些」不能被
    当成「差集为空」，否则声明就成了一张万能免死牌。
    """
    _ = root  # 统一设备签名
    if not isinstance(reason, str) or not reason.strip():
        raise DeviceError("declare_unknown 缺 reason（必须写清为什么没读全）")
    if missing is None:
        raise DeviceError("declare_unknown 缺 missing（必须列出差哪些材料）")
    if not isinstance(missing, list) or not all(
            isinstance(x, str) and x.strip() for x in missing):
        raise DeviceError("declare_unknown 的 missing 须是字符串数组（空表也须显式给）")
    return {"declared": True, "reason": reason.strip()[:500],
            "missing": [x.strip() for x in missing]}


def report_verdict(root: Path, verdict: str, reason: str = "") -> dict:
    _ = root  # 统一设备签名：纯件也吃 root，但不用它
    if verdict not in ("pass", "fail", "unknown"):
        raise DeviceError(f"判定越界：{verdict}（只许 pass/fail/unknown）")
    return {"verdict": verdict, "reason": reason[:500]}


# ---------------------------------------------------------------------------
# git（只在会话克隆里动，永不 push）
# ---------------------------------------------------------------------------
def _git(root: Path, *args: str) -> str:
    env = dict(os.environ)
    env.update({"GIT_TERMINAL_PROMPT": "0"})
    proc = subprocess.run(["git", *args], cwd=Path(root), capture_output=True,
                          text=True, timeout=30, env=env)
    if proc.returncode != 0:
        raise DeviceError(f"git {' '.join(args)} 失败：{proc.stderr.strip()[:300]}")
    return proc.stdout.strip()


def git_status(root: Path) -> dict:
    branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    porcelain = _git(root, "status", "--porcelain")
    return {"branch": branch, "clean": not porcelain, "porcelain": porcelain}


def git_diff(root: Path) -> dict:
    diff = _git(root, "diff", "HEAD", "--no-color")
    return {"diff": diff, "empty": not diff.strip()}


def git_branch(root: Path, name: str) -> dict:
    _git(root, "checkout", "-q", "-B", name)
    return {"branch": name}


# ---------------------------------------------------------------------------
# 缓存护栏（病灶：M5 验收单 sfd21094d91 的 `git add -A` 把验收跑测试生成的
# __pycache__/*.pyc 二进制一并暂存进提交）。
#
# 三机关，全在会话克隆本地——不碰源仓、不碰 `.gitignore` 内容：
#   一 `snapshot_tree` 前幂等补齐 `.git/info/exclude`（只补缺的模式，已覆盖一字不动）；
#   二 `add -A` 后防御性 `git reset --` 掉命中的缓存路径，保证它们不进索引；
#   三 `git_commit` 前硬检：索引里仍有缓存路径即拒（可执行错误串）。
# 覆盖判定：`.git/info/exclude` 或根 `.gitignore` 任一覆盖全部模式即通过。
# ---------------------------------------------------------------------------
CACHE_PATTERNS = (
    "__pycache__/",
    "*.pyc",
    "*.pyo",
    ".pytest_cache/",
    ".mypy_cache/",
    ".ruff_cache/",
    ".tox/",
    ".coverage",
    "htmlcov/",
)
CACHE_EXCLUDE_HEADER = "# sihruntime 缓存护栏（snapshot_tree 自动追加，勿删）"


def _cache_match(path: str) -> bool:
    """缓存路径判定：目录模式命中任一段，文件模式命中末段或整条路径。"""
    text = str(path).replace("\\", "/").strip("/")
    if not text:
        return False
    parts = text.split("/")
    name = parts[-1]
    for pattern in CACHE_PATTERNS:
        if pattern.endswith("/"):
            want = pattern[:-1]
            if any(fnmatch.fnmatchcase(part, want) for part in parts[:-1]):
                return True
        elif fnmatch.fnmatchcase(name, pattern) or fnmatch.fnmatchcase(text, pattern):
            return True
    return False


def _git_dir(root: Path) -> Path:
    return Path(_git(root, "rev-parse", "--absolute-git-dir")).resolve()


def _ignore_lines(path: Path) -> list[str]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return []
    return [line.strip() for line in text.splitlines()
            if line.strip() and not line.lstrip().startswith("#")]


def _pattern_norm(line: str) -> str:
    text = line.strip()
    if not text or text.startswith("!") or text.startswith("#"):
        return ""
    if text.startswith("/"):
        text = text[1:]
    return text.rstrip("/")


def _covered_patterns(lines: list[str]) -> set[str]:
    covered = {_pattern_norm(line) for line in lines}
    covered.discard("")
    return covered


def cache_ignore_status(root: Path) -> dict:
    """判缓存忽略覆盖：exclude 或根 .gitignore 任一全覆盖即 covered。"""
    root = Path(root)
    git_dir = _git_dir(root)
    exclude = git_dir / "info" / "exclude"
    gitignore = root / ".gitignore"
    covered = (_covered_patterns(_ignore_lines(exclude))
               | _covered_patterns(_ignore_lines(gitignore)))
    missing = [p for p in CACHE_PATTERNS if _pattern_norm(p) not in covered]
    return {
        "covered": not missing,
        "missing": missing,
        "exclude": str(exclude),
        "gitignore": str(gitignore),
        "template": "\n".join((CACHE_EXCLUDE_HEADER, *CACHE_PATTERNS)),
    }


def cache_ignore_guard(root: Path) -> dict:
    """忽略覆盖硬检：两边都不覆盖即拒，错误串带可直接粘贴的模板。"""
    status = cache_ignore_status(root)
    if not status["covered"]:
        missing = "、".join(status["missing"][:5])
        raise DeviceError(
            f"缓存文件不得提交：{missing} 无忽略覆盖。请在根 .gitignore 或 "
            f"{status['exclude']} 原样粘贴以下模板：\n{status['template']}")
    return status


def _ensure_cache_exclude(root: Path) -> dict:
    """幂等补齐 `.git/info/exclude`；水满则一字不动（不碰源仓／.gitignore）。"""
    status = cache_ignore_status(root)
    if status["covered"]:
        return status
    exclude = Path(status["exclude"])
    exclude.parent.mkdir(parents=True, exist_ok=True)
    existing = (exclude.read_text(encoding="utf-8", errors="replace")
                if exclude.exists() else "")
    head = existing.rstrip()
    block: list[str] = []
    if CACHE_EXCLUDE_HEADER not in head.splitlines():
        block.append(CACHE_EXCLUDE_HEADER)
    block.extend(status["missing"])
    text = (head + "\n\n" if head else "") + "\n".join(block) + "\n"
    exclude.write_text(text, encoding="utf-8")
    return cache_ignore_status(root)


def _staged_cache_hits(root: Path) -> list[str]:
    """索引里命中的缓存路径（`git ls-files -z` 机械过滤）。"""
    out = _git(root, "ls-files", "-z")
    return [path for path in out.split("\0") if path and _cache_match(path)]


def _unstage_cache(root: Path) -> list[str]:
    """防御性出索引：命中的缓存路径逐条 `git reset --`，工作区文件不动。"""
    hits = _staged_cache_hits(root)
    for start in range(0, len(hits), 100):
        _git(root, "reset", "-q", "--", *hits[start:start + 100])
    return hits


def snapshot_tree(root: Path) -> str:
    _ensure_cache_exclude(root)
    _git(root, "add", "-A")
    _unstage_cache(root)
    return _git(root, "write-tree")


def git_tree(root: Path) -> dict:
    return {"tree": snapshot_tree(root)}


def git_commit(root: Path, message: str, tree: str) -> dict:
    hits = _staged_cache_hits(root)
    if hits:
        raise DeviceError(
            f"缓存文件不得提交：{'、'.join(hits[:5])}；已在 .git/info/exclude 覆盖，"
            "请检查是否被强制 add（如 git add -f）")
    cache_ignore_guard(root)
    current = snapshot_tree(root)
    if current != tree:
        raise DeviceError("树哈希对不上：批的是上一版，拒绝提交")
    _git(root, "commit", "-q", "-m", message)
    head = _git(root, "rev-parse", "HEAD")
    branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    return {"commit": head, "branch": branch, "message": message, "tree": tree}


def git_rollback(root: Path, target: str) -> dict:
    _git(root, "reset", "--hard", "-q", target)
    _git(root, "clean", "-fdq")
    return {"reset_to": target, "head": _git(root, "rev-parse", "HEAD")}


# ---------------------------------------------------------------------------
# 批 63：worktree 三件——给构建工一块会话工作区**之外**的并行实验地。
#
# 隔离不变量（机械判，不是口头约定）：
#   一 新 worktree 只落在会话工作区的**同级目录** `sih-wt-<name>`；
#   二 name 只许 `[a-z0-9][a-z0-9-]{0,40}`（禁路径分隔符、禁 `..`、禁大写）；
#   三 解析后的目标路径不得等于或位于会话工作区内部（含符号链接解开后）；
#   四 同名目标已存在（目录或已登记 worktree）一律拒；
#   五 remove 只删 basename 以 `sih-wt-` 开头且不在会话工作区内的已登记 worktree。
# 设备只做薄接口：建／列／删三件事，脏净判断交给 git status，不做额外策略。
# ---------------------------------------------------------------------------
WORKTREE_PREFIX = "sih-wt-"
WORKTREE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")


def _worktree_target(root: Path, name: str) -> Path:
    """name → 同级目录下的真实绝对路径；名字或落点违例即拒。"""
    root = Path(root).resolve()
    if not isinstance(name, str) or not WORKTREE_NAME_RE.fullmatch(name):
        raise DeviceError(
            f"worktree 名字非法：{name!r}（只许 [a-z0-9][a-z0-9-]{{0,40}}）")
    target = (root.parent / f"{WORKTREE_PREFIX}{name}").resolve()
    # 隔离不变量：目标不得在会话工作区内部（root 本身或其后代）。
    if target == root or root in target.parents:
        raise DeviceError(f"隔离不变量失败：{target} 落在会话工作区 {root} 内部")
    return target


def _worktree_records(root: Path) -> list[dict]:
    """解析 `git worktree list --porcelain`，返回登记的 worktree 记录。"""
    out = _git(root, "worktree", "list", "--porcelain")
    records: list[dict] = []
    current: dict = {}
    for line in out.splitlines():
        if not line.strip():
            if current:
                records.append(current)
                current = {}
            continue
        key, _, value = line.partition(" ")
        if key == "worktree":
            current["path"] = value
        elif key == "HEAD":
            current["head"] = value
        elif key == "branch":
            current["branch"] = value
            current["branch_name"] = value.removeprefix("refs/heads/")
        elif key == "bare":
            current["bare"] = True
        elif key == "detached":
            current["detached"] = True
    if current:
        records.append(current)
    return records


def _worktree_log(ledger, event: str, payload: dict) -> None:
    """落账（直调设备时没有账本＝不记；网关内由铭牌 session 注入）。"""
    if ledger is not None:
        ledger.append(event, payload)


def worktree_create(root: Path, name: str, base: str = "HEAD", *,
                    ledger=None, actor: str = "", step: str = "") -> dict:
    """建一块同级 worktree（detached HEAD）；返回 path／base_commit／name。"""
    root = Path(root).resolve()
    target = _worktree_target(root, name)
    if target.exists():
        raise DeviceError(f"同名 worktree 已存在：{target}")
    if any(Path(row.get("path", "")).resolve() == target
           for row in _worktree_records(root)):
        raise DeviceError(f"同名 worktree 已登记：{target}")
    base_ref = str(base or "HEAD").strip() or "HEAD"
    base_commit = _git(root, "rev-parse", "--verify", f"{base_ref}^{{commit}}")
    _git(root, "worktree", "add", "--detach", str(target), base_commit)
    result = {"path": str(target), "base_commit": base_commit,
              "name": name, "base": base_ref}
    _worktree_log(ledger, "worktree.created", {
        "name": name, "path": str(target), "base": base_ref,
        "base_commit": base_commit, "actor": actor, "step": step,
    })
    return result


def worktree_list(root: Path) -> dict:
    """列已登记 worktree，并标出哪一块是当前会话工作区。"""
    root = Path(root).resolve()
    session_root = Path(_git(root, "rev-parse", "--show-toplevel")).resolve()
    records = _worktree_records(root)
    rows = []
    for rec in records:
        path = str(rec.get("path") or "")
        row = {
            "path": path,
            "head": rec.get("head", ""),
            "current": bool(path) and Path(path).resolve() == session_root,
        }
        if "branch" in rec:
            row["branch"] = rec["branch"]
            row["branch_name"] = rec.get("branch_name", "")
        if rec.get("bare"):
            row["bare"] = True
        if rec.get("detached"):
            row["detached"] = True
        rows.append(row)
    current = next((row["path"] for row in rows if row["current"]), "")
    return {"worktrees": rows, "count": len(rows),
            "session_worktree": current}


def worktree_remove(root: Path, path: str, force: bool = False, *,
                    ledger=None, actor: str = "", step: str = "") -> dict:
    """删一块**我们建的** worktree：干净才删；脏则拒绝或 force 删并单列落账。"""
    root = Path(root).resolve()
    if not isinstance(path, str) or not path.strip():
        raise DeviceError("worktree_remove 缺 path")
    raw = Path(path)
    target = raw.resolve() if raw.is_absolute() else (root / raw).resolve()
    if target == root or root in target.parents:
        raise DeviceError(f"隔离不变量失败：{target} 落在会话工作区 {root} 内部")
    if not target.name.startswith(WORKTREE_PREFIX):
        raise DeviceError(
            f"只允许删我们建的 worktree（basename 须以 {WORKTREE_PREFIX!r} 开头）：{target}")
    registered = {Path(row.get("path", "")).resolve()
                  for row in _worktree_records(root)}
    if target not in registered:
        raise DeviceError(f"不是已登记的 worktree：{target}")
    dirty = ""
    if target.is_dir():
        try:
            dirty = _git(target, "status", "--porcelain")
        except DeviceError:
            dirty = ""
    if dirty and not force:
        files = [line[3:].strip() for line in dirty.splitlines() if line.strip()]
        raise DeviceError(
            "worktree 不干净，拒绝删除（force=True 可强删）："
            + "、".join(files[:20])
            + (f"（共 {len(files)} 项）" if len(files) > 20 else ""))
    args = ["worktree", "remove"]
    if force:
        args.append("--force")
    _git(root, *args, str(target))
    event = "worktree.force_removed" if force else "worktree.removed"
    _worktree_log(ledger, event, {
        "path": str(target), "force": bool(force),
        "dirty": bool(dirty), "actor": actor, "step": step,
    })
    return {"removed": True, "path": str(target), "forced": bool(force),
            "dirty": bool(dirty)}


# ---------------------------------------------------------------------------
# 批 63：symbol_search —— 用标准库 ast 做符号检索（不接 LSP）。
#
# 扫会话工作区内的 .py；跳过 .git／node_modules／.venv／__pycache__／build／dist。
# 三种面：def＝函数／类定义；ref＝名字引用（ast.Name 的 Load）；call＝调用点。
# 打分三档：精确 > 前缀 > 子串；同档内大小写敏感优先，再退化到不敏感。
# 结果是 `results` 列表（按 score 降序取前 k），不是顶层列表——设备出口统一是
# 字典，网关才能记 unc／摘要。缓存键＝git HEAD＋全树 mtime 求和（进程内）。
# ---------------------------------------------------------------------------
SYMBOL_SKIP_DIRS = frozenset({
    ".git", "node_modules", ".venv", "__pycache__", "build", "dist",
})
SYMBOL_MAX_SECONDS = 10.0
SYMBOL_KINDS = ("def", "ref", "call")
_SYMBOL_CACHE: dict[tuple[str, str, int], list[tuple[str, str, int, str]]] = {}
_SYMBOL_CACHE_MAX = 32


def _symbol_score(symbol: str, query: str) -> int:
    """精确 100／90，前缀 80／70，子串 60／50（先敏感后不敏感）；不中 0。"""
    if symbol == query:
        return 100
    if symbol.lower() == query.lower():
        return 90
    if symbol.startswith(query):
        return 80
    if symbol.lower().startswith(query.lower()):
        return 70
    if query in symbol:
        return 60
    if query.lower() in symbol.lower():
        return 50
    return 0


def _symbol_entries(root: Path, deadline: float) -> list[tuple[str, str, int, str]]:
    """全树 AST 索引（带进程内缓存）：(相对路径, symbol, lineno, kind) 列表。"""
    root = Path(root).resolve()
    try:
        head = _git(root, "rev-parse", "HEAD")
    except (DeviceError, OSError, subprocess.SubprocessError):
        head = ""
    paths: list[Path] = []
    mtime_sum = 0
    for dirpath, dirnames, filenames in os.walk(root):
        # 显式噪声目录之外，所有点目录（.sessions／.playground 等运行时生成态）
        # 也一并剪掉——它们不是任务源码，扫进去只会拖慢首扫并污染结果。
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in SYMBOL_SKIP_DIRS and not d.startswith("."))
        for filename in sorted(filenames):
            if not filename.endswith(".py"):
                continue
            path = Path(dirpath) / filename
            try:
                mtime_sum += int(path.stat().st_mtime)
            except OSError:
                continue
            paths.append(path)
    key = (str(root), head, mtime_sum)
    cached = _SYMBOL_CACHE.get(key)
    if cached is not None:
        return cached
    entries: list[tuple[str, str, int, str]] = []
    for path in paths:
        if time.monotonic() > deadline:
            raise DeviceError(f"symbol_search 超时（>{SYMBOL_MAX_SECONDS:g}s）")
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        rel = path.relative_to(root).as_posix()
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                entries.append((rel, node.name, int(node.lineno), "def"))
            elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                entries.append((rel, node.id, int(node.lineno), "ref"))
            elif isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Name):
                    entries.append((rel, func.id, int(node.lineno), "call"))
                elif isinstance(func, ast.Attribute):
                    entries.append((rel, func.attr, int(node.lineno), "call"))
    if len(_SYMBOL_CACHE) >= _SYMBOL_CACHE_MAX:
        _SYMBOL_CACHE.clear()
    _SYMBOL_CACHE[key] = entries
    return entries


def symbol_search(root: Path, query: str, kind: str = "def", k: int = 20,
                  path_prefix: str = "") -> dict:
    """按名字找定义／引用／调用点；返回 results（score 降序，前 k 条）。"""
    root = Path(root).resolve()
    if not isinstance(query, str) or not query.strip():
        raise DeviceError("symbol_search 缺 query（不能为空）")
    q = query.strip()
    kind_name = str(kind or "def")
    if kind_name not in SYMBOL_KINDS:
        raise DeviceError(f"symbol_search 的 kind 非法：{kind!r}（只许 def/ref/call）")
    try:
        cap = int(k)
    except (TypeError, ValueError) as exc:
        raise DeviceError(f"symbol_search 的 k 必须是整数：{k!r}") from exc
    if cap < 1:
        raise DeviceError(f"symbol_search 的 k 必须 ≥ 1：{cap}")
    prefix = str(path_prefix or "").replace("\\", "/").lstrip("./")
    deadline = time.monotonic() + SYMBOL_MAX_SECONDS
    rows = []
    for path, symbol, lineno, entry_kind in _symbol_entries(root, deadline):
        if entry_kind != kind_name:
            continue
        if prefix and not path.startswith(prefix):
            continue
        score = _symbol_score(symbol, q)
        if not score:
            continue
        rows.append({"path": path, "symbol": symbol, "lineno": lineno,
                     "kind": entry_kind, "score": score})
    rows.sort(key=lambda row: (-row["score"], row["path"],
                               row["lineno"], row["symbol"]))
    truncated = len(rows) > cap
    results = rows[:cap]
    return {"query": q, "kind": kind_name, "results": results,
            "count": len(results), "total": len(rows), "truncated": truncated}


# ---------------------------------------------------------------------------
# 批 64：memory —— 薄工具、模型在背后。（批 65 接通读侧注入＋写侧压缩归档）
#
# 存储（append-only，可审计）：
#   $SIH_MEMORY_DIR/{agent,user}.jsonl（缺省 ~/.local/share/sih/memory/）
#   <工作区>/.sih/memory.jsonl（project scope，不自动进 git）
#   批 65：上面这条就是 WAL（别名 <名>.wal.jsonl 指向同一文件）；另有
#     <名>.snapshot.jsonl（活跃集快照）与 archive/<scope>-<yyyy-mm>.jsonl.zst
#     （WAL 原文走 blobstore 的 zstd＋字典压缩）＋ .dict.sha16（字典指纹）
#     ＋ archive/index.jsonl（压缩件 sha16／raw_sha256 台账）。
# 每行一条记录／事件；edit 追加同一 id 的新 revision，forget 追加墓碑，**不原地改**。
#
# 留存模型（判据全部可在账上复算；**法条面＝core/mathematical-model/memory.toml**——
#   MEM-01..06；**参数面＝core/law/memory-policy.toml**：τ／K／θ_dup／N／L／s 全住政策件，
#   代码零字面量，册内零数值）：
#   V = 0.5*support + 0.3*durability + 0.2*behavior_change
#     support         = confidence
#     durability      = 1 跨任务可复用 / 0.5 仅本任务（看文本里的任务局部标记）
#     behavior_change = 1 会改未来默认行为 / 0.5 只是背景信息（按 kind＋祈使标记）
#   score(t) = V · exp(−age(m,t)/τ)（MEM-01 校准衰减律；τ 按 scope 分档，值住政策件）
#   用途分层（MEM-05 承重条）：audit／control 恒值类 τ=∞（V 恒定、永不衰减）；
#     校准类照 MEM-01 衰减。判据是**法定用途**（政策件 [usage] 闭集三值），不是内容类型。
#   去重（MEM-03）：token-set Jaccard ≥ θ_dup → 合并，**保留 V 高者**当正本，
#     落败方原文并档作证词（证据不丢）。
#   容量（MEM-02 作用域收窄版）：K **只作用于校准类**，淘汰序＝argmin V；
#     恒值类豁免淘汰，**越限如实报**（over_capacity／exempt_retained），不静默丢。
#   检索：BM25(query,text) × score(t) 排序
#   注入（MEM-04）：同一排序取前 N 条，每条压到 ≤L 字，注入集份额 ≤s；
#     无命中不出节。归档触发：WAL > 5MB 或 > 10000 行（~/.config/sih/memory.toml 可覆盖）。
# ---------------------------------------------------------------------------
MEMORY_SCOPES = ("agent", "project", "user")
MEMORY_ACTIONS = ("read", "append", "edit", "forget", "stats", "compact", "verify",
                  "quarantine_list", "promote")
MEMORY_KINDS = ("pref", "fact", "rule", "lesson")
MEMORY_DEFAULT_KIND = "lesson"
MEMORY_DEFAULT_CONFIDENCE = 0.6
MEMORY_DEFAULT_K = 10
MEMORY_BM25_K1 = 1.5
MEMORY_BM25_B = 0.75
# 批 65：压缩归档（写侧）——WAL 超过任一阈值即可 compact。
MEMORY_WAL_MAX_BYTES = 5 * 1024 * 1024
MEMORY_WAL_MAX_LINES = 10000
MEMORY_CONFIG_ENV = "SIH_MEMORY_CONFIG"
MEMORY_CONFIG_PATH = "~/.config/sih/memory.toml"

# ---------------------------------------------------------------------------
# 记忆立法批（2026-11-19，MEM-01..06）：参数搬家——τ／K／θ_dup／N／L／s 全部住
#   政策件（core/law/memory-policy.toml），代码零字面量（册内零数值，工具现读代入）。
#   法条面＝core/mathematical-model/memory.toml：MEM-01 校准衰减／MEM-02 容量淘汰（作用域
#   收窄版）／MEM-03 相似去重／MEM-04 注入配额／MEM-05 用途分层（承重条）／MEM-06 判同双席。
#   用途分层：分界判据是**法定用途**（audit／control／calibration），不是内容类型——
#   进审计与控制律的数据永记（τ=∞、V 恒定、不许容量淘汰）；只喂当前校准的数据可衰减可淘汰。
#   下面几个模块常量是「政策件现值的镜像」：初值＝现读政策件，代码一律读常量
#   （测试可临时改写做边界实验）；政策件不在场／拒载时初值为空值，记忆动作在用值前
#   失败关闭（不猜不默认）。
# ---------------------------------------------------------------------------
MEMORY_POLICY_REL = "core/law/memory-policy.toml"
#: MEM-05 的用途三值（法条内容；政策件 [usage].closed_set 是它的数据侧镜像，载荷即验）。
MEMORY_USAGE_VALUES = ("audit", "control", "calibration")


def _memory_policy_path() -> Path:
    """政策件路径：仓根 core/law/memory-policy.toml（随仓走，不靠环境变量）。"""
    return _REPO_ROOT / MEMORY_POLICY_REL


def _memory_is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def memory_policy_problems(doc) -> list[str]:
    """政策件装载即验（失败关闭）：段缺／闭集越界／必带件缺 一律点名。

    装载即验＝照 lease-policy 先例：判据缺件即拒载，不猜不默认、不静默取缺省。
    """
    problems: list[str] = []
    if not isinstance(doc, dict):
        return ["政策件不是表"]
    params = doc.get("params")
    if not isinstance(params, dict):
        problems.append("缺 [params] 段（参数闭集不在册）")
    else:
        for key in ("retention_tau", "capacity_k", "dedup_theta",
                    "inject_top_n", "inject_max_chars", "inject_share_cap",
                    "tower_t_hi", "tower_t_lo", "dual_seat"):
            if key not in params:
                problems.append(f"[params] 缺 {key}")
        tau = params.get("retention_tau")
        if not isinstance(tau, dict):
            problems.append("[params].retention_tau 须是表（按 scope 分档）")
        else:
            for scope in MEMORY_SCOPES:
                if scope not in tau:
                    problems.append(f"[params].retention_tau 缺 scope {scope}")
                elif not _memory_is_number(tau[scope]) or float(tau[scope]) <= 0:
                    problems.append(
                        f"[params].retention_tau.{scope} 须为正数：{tau[scope]!r}")
        if "capacity_k" in params and (not isinstance(params["capacity_k"], int)
                                       or isinstance(params["capacity_k"], bool)
                                       or params["capacity_k"] <= 0):
            problems.append(f"[params].capacity_k 须为正整数：{params['capacity_k']!r}")
        if "dedup_theta" in params and (not _memory_is_number(params["dedup_theta"])
                                        or not 0.0 <= float(params["dedup_theta"]) <= 1.0):
            problems.append(f"[params].dedup_theta 须在 0–1：{params['dedup_theta']!r}")
        for key in ("inject_top_n", "inject_max_chars"):
            if key in params and (not isinstance(params[key], int)
                                  or isinstance(params[key], bool)
                                  or params[key] <= 0):
                problems.append(f"[params].{key} 须为正整数：{params[key]!r}")
        if "inject_share_cap" in params and (not _memory_is_number(params["inject_share_cap"])
                                             or not 0.0 < float(params["inject_share_cap"]) <= 1.0):
            problems.append(
                f"[params].inject_share_cap 须在 (0,1]：{params['inject_share_cap']!r}")
        for key in ("tower_t_hi", "tower_t_lo"):
            if key in params and not _memory_is_number(params[key]):
                problems.append(f"[params].{key} 须为数字：{params[key]!r}")
        if "dual_seat" in params and not isinstance(params["dual_seat"], bool):
            problems.append(f"[params].dual_seat 须为布尔：{params['dual_seat']!r}")
    usage = doc.get("usage")
    if not isinstance(usage, dict):
        problems.append("缺 [usage] 段（用途闭集不在册）")
    else:
        closed = usage.get("closed_set")
        if not isinstance(closed, list) or not closed:
            problems.append("[usage].closed_set 须是非空数组")
            closed = []
        else:
            unknown = [v for v in closed if v not in MEMORY_USAGE_VALUES]
            if unknown:
                problems.append(f"[usage].closed_set 越闭集：{unknown!r}")
            if set(closed) != set(MEMORY_USAGE_VALUES):
                problems.append(
                    "[usage].closed_set 须恰为三值 audit／control／calibration（MEM-05）")
        for key in ("default", "eviction_scope", "over_capacity"):
            if key not in usage:
                problems.append(f"[usage] 缺 {key}")
        for key in ("default", "eviction_scope"):
            value = usage.get(key)
            if value is not None and closed and value not in closed:
                problems.append(f"[usage].{key} 越闭集：{value!r}")
        if usage.get("over_capacity") not in (None, "report"):
            problems.append(f"[usage].over_capacity 只许 report：{usage.get('over_capacity')!r}")
        kind_usage = usage.get("kind_usage")
        if not isinstance(kind_usage, dict) or not kind_usage:
            problems.append("[usage].kind_usage 缺（默认映射声明不在册）")
        else:
            for kind, value in kind_usage.items():
                if kind not in MEMORY_KINDS:
                    problems.append(f"[usage].kind_usage 的 kind 越界：{kind!r}")
                if closed and value not in closed:
                    problems.append(f"[usage].kind_usage.{kind} 越闭集：{value!r}")
        permanent = usage.get("permanent_classes")
        if not isinstance(permanent, list) or not permanent:
            problems.append("[usage].permanent_classes 缺（恒值类闭集不在册）")
        elif closed:
            for value in permanent:
                if value not in closed:
                    problems.append(f"[usage].permanent_classes 越闭集：{value!r}")
        markers = usage.get("audit_markers")
        if not isinstance(markers, list) or any(
                not isinstance(m, str) or not m.strip() for m in markers):
            problems.append("[usage].audit_markers 须是字符串数组")
    quarantine = doc.get("quarantine")
    if not isinstance(quarantine, dict):
        problems.append("缺 [quarantine] 段（写入隔离判据不在册）")
    else:
        statuses = quarantine.get("statuses")
        if not isinstance(statuses, list) or not statuses:
            problems.append("[quarantine].statuses 须是非空数组")
        elif set(statuses) != {"quarantined", "promoted", "active"}:
            problems.append("[quarantine].statuses 须恰为 quarantined／promoted／active")
        for key in ("untrusted_when_actor_nonempty", "require_provenance",
                    "promote_requires_empty_actor"):
            if quarantine.get(key) is not True:
                problems.append(f"[quarantine].{key} 必须为 true")
        if not isinstance(quarantine.get("file_template"), str) \
                or "{scope}" not in quarantine["file_template"]:
            problems.append("[quarantine].file_template 须含 {scope}")
    return problems


def load_memory_policy(path=None) -> dict:
    """装载记忆政策件（失败关闭）：不在场／读不了／拒载 一律抛 DeviceError。

    拒载面＝段缺（[params]／[usage]）、闭集越值（用途三值）、必带件缺——点名拒载，
    不猜不默认（照 lease-policy 装载即验先例）。
    """
    target = Path(path) if path is not None else _memory_policy_path()
    try:
        doc = tomllib.loads(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise DeviceError(f"记忆政策件读不了：{target}：{exc}") from exc
    problems = memory_policy_problems(doc)
    if problems:
        raise DeviceError("记忆政策件拒载：" + "；".join(problems))
    return doc


def _memory_policy_initial() -> dict:
    """政策件现读（模块装载时一次）：不在场／拒载时留空表，由用值处失败关闭。"""
    try:
        return load_memory_policy()
    except DeviceError:
        return {}


_MEMORY_POLICY = _memory_policy_initial()
_MEMORY_PARAMS = _MEMORY_POLICY.get("params", {}) if _MEMORY_POLICY else {}
_MEMORY_TAU = _MEMORY_PARAMS.get("retention_tau", {})
#: τ（天）——按 scope 分档（MEM-01）。现值＝政策件现读。
MEMORY_TAU_DAYS = ({scope: float(_MEMORY_TAU[scope]) for scope in MEMORY_SCOPES}
                    if isinstance(_MEMORY_TAU, dict)
                    and all(scope in _MEMORY_TAU for scope in MEMORY_SCOPES) else {})
#: 容量上限 K（条）——**只作用于用途=calibration 类**（MEM-02 作用域收窄版）。
MEMORY_CAPACITY = int(_MEMORY_PARAMS["capacity_k"]) if _MEMORY_PARAMS else 0
#: 相似去重阈值 θ_dup（Jaccard）——MEM-03。
MEMORY_DEDUP_JACCARD = float(_MEMORY_PARAMS["dedup_theta"]) if _MEMORY_PARAMS else 0.0
#: 注入配额（MEM-04）——top N 条、每条 ≤L 字、注入集份额 ≤s。
MEMORY_INJECT_LIMIT = int(_MEMORY_PARAMS["inject_top_n"]) if _MEMORY_PARAMS else 0
MEMORY_INJECT_CHARS = int(_MEMORY_PARAMS["inject_max_chars"]) if _MEMORY_PARAMS else 0
MEMORY_INJECT_SHARE_CAP = float(_MEMORY_PARAMS["inject_share_cap"]) if _MEMORY_PARAMS else 0.0


def _memory_params_ready() -> None:
    """记忆动作前置闸：政策件不在场／拒载 ⇒ 失败关闭（不猜不默认）。"""
    if not MEMORY_CAPACITY or not MEMORY_TAU_DAYS:
        raise DeviceError(
            "记忆政策件不在场或拒载（core/law/memory-policy.toml）——记忆动作失败关闭")


def memory_usage(record: dict, policy: dict | None = None) -> str:
    """记录的法定用途（MEM-05）：显式声明 > 标记命中 > kind 默认映射 > 缺省。

    用途闭集三值住政策件；越闭集值拒载（不猜不默认）。
    """
    pol = policy if policy is not None else _MEMORY_POLICY
    if not pol:
        _memory_params_ready()
    usage_cfg = pol.get("usage", {})
    closed = list(usage_cfg.get("closed_set") or [])
    declared = str(record.get("usage") or "").strip()
    if declared:
        if declared not in closed:
            raise DeviceError(
                f"记忆用途越闭集：{declared!r}（只许 {'/'.join(closed)}）")
        return declared
    text = str(record.get("text") or "").lower()
    for marker in usage_cfg.get("audit_markers") or []:
        if str(marker).lower() in text:
            return "audit"
    kind = str(record.get("kind") or MEMORY_DEFAULT_KIND)
    mapped = (usage_cfg.get("kind_usage") or {}).get(kind)
    if mapped:
        if mapped not in closed:
            raise DeviceError(f"记忆用途越闭集：{mapped!r}（只许 {'/'.join(closed)}）")
        return str(mapped)
    default = str(usage_cfg.get("default") or "")
    if default not in closed:
        raise DeviceError(f"记忆用途越闭集：{default!r}（只许 {'/'.join(closed)}）")
    return default


def _memory_permanent_classes(policy: dict | None = None) -> list[str]:
    """恒值类闭集（MEM-05）：audit／control —— τ=∞、V 恒定、不许容量淘汰。"""
    pol = policy if policy is not None else _MEMORY_POLICY
    return [str(v) for v in (pol.get("usage", {}).get("permanent_classes") or [])]


def _memory_eviction_scope(policy: dict | None = None) -> str:
    """淘汰作用域（MEM-02）：容量淘汰只作用于本类（现值＝calibration）。"""
    pol = policy if policy is not None else _MEMORY_POLICY
    return str(pol.get("usage", {}).get("eviction_scope") or "")

# 批 65：注入面（读侧）——任务文本命中的前 N 条，每条压到 ≤L 字（参数住政策件）。
#: 「仅本任务」标记：命中即 durability=0.5。
MEMORY_LOCAL_MARKERS = (
    "this task", "this session", "this file", "for now", "temporary",
    "本任务", "本次任务", "这次任务", "本次会话", "临时", "暂时",
)
#: 「会改默认行为」的祈使标记：lesson 命中即 behavior_change=1.0。
MEMORY_BEHAVIOR_MARKERS = (
    "always", "never", "must", "should", "prefer", "avoid", "do not",
    "don't", "务必", "一律", "永远", "总是", "必须", "优先", "禁止", "不要",
)
_MEMORY_TOKEN_RE = re.compile(r"[a-z0-9_]+|[\u4e00-\u9fff]")


def _memory_now() -> datetime:
    """当前时刻（UTC）。测试可替换本函数以冻结时间。"""
    return datetime.now(timezone.utc)


def _memory_iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def _memory_parse_time(value) -> datetime:
    text = str(value or "").strip()
    if not text:
        raise DeviceError("memory 记录缺 created_at／updated_at")
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise DeviceError(f"memory 时间戳解析失败：{value!r}") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _memory_base_dir() -> Path:
    raw = os.environ.get("SIH_MEMORY_DIR") or "~/.local/share/sih/memory"
    return Path(raw).expanduser()


def _memory_scope_dir(root: Path, scope: str) -> Path:
    """scope 的家目录：project 在工作区 `.sih/`，另两档在 `SIH_MEMORY_DIR`。"""
    if scope == "project":
        return Path(root).resolve() / ".sih"
    return _memory_base_dir()


def _memory_stem(scope: str) -> str:
    return "memory" if scope == "project" else scope


def _memory_wal_path(root: Path, scope: str) -> Path:
    """WAL：沿用批 64 的 `<scope>.jsonl`（它就是追加日志；批 65 起显式当 WAL）。

    另有一份 `<scope>.wal.jsonl` 兼容别名指向同一文件（见 `_memory_ensure_alias`），
    不复制内容、不重复占盘。
    """
    return _memory_scope_dir(root, scope) / f"{_memory_stem(scope)}.jsonl"


def _memory_wal_alias_path(root: Path, scope: str) -> Path:
    return _memory_scope_dir(root, scope) / f"{_memory_stem(scope)}.wal.jsonl"


def _memory_snapshot_path(root: Path, scope: str) -> Path:
    """活跃集快照（compact 后重写；读路径＝snapshot 在前、WAL 在后）。"""
    return _memory_scope_dir(root, scope) / f"{_memory_stem(scope)}.snapshot.jsonl"


def _memory_archive_dir(root: Path, scope: str) -> Path:
    return _memory_scope_dir(root, scope) / "archive"


def _memory_quarantine_path(root: Path, scope: str) -> Path:
    """隔离账路径（模板现读政策件；不参与活跃 WAL/snapshot）。"""
    _memory_params_ready()
    pol = _MEMORY_POLICY
    template = str(pol["quarantine"]["file_template"])
    return _memory_scope_dir(root, scope) / template.format(scope=scope)


def _memory_quarantine_records(root: Path, scope: str) -> list[dict]:
    return _memory_read_all(_memory_quarantine_path(root, scope))


def _memory_quarantine_latest(root: Path, scope: str) -> list[dict]:
    latest = _memory_latest(_memory_quarantine_records(root, scope))
    return sorted((row for row in latest.values() if row.get("status") != "promoted"),
                  key=lambda row: str(row.get("id", "")))


def _memory_ensure_alias(root: Path, scope: str) -> None:
    """建 `<scope>.wal.jsonl` → `<scope>.jsonl` 的软链接（兼容面，失败不致命）。"""
    alias = _memory_wal_alias_path(root, scope)
    wal = _memory_wal_path(root, scope)
    try:
        if alias.exists() or alias.is_symlink():
            return
        alias.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        alias.symlink_to(wal.name)
    except OSError:
        # 不支持软链接的文件系统上省掉别名；正名仍是 WAL 那一个文件。
        return


def _memory_read_all(path: Path) -> list[dict]:
    if not path.exists():
        return []
    records: list[dict] = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise DeviceError(f"memory 账本损坏：{path}:{lineno}: {exc}") from exc
        if not isinstance(record, dict) or not record.get("id"):
            raise DeviceError(f"memory 账本第 {lineno} 行不是合法记录")
        records.append(record)
    return records


def _memory_latest(records: list[dict]) -> dict[str, dict]:
    """按行序回放：同一 id 的最后一条 revision 即当前版本（墓碑也算版本）。"""
    latest: dict[str, dict] = {}
    for record in records:
        latest[str(record["id"])] = record
    return latest


def _memory_active(records: list[dict]) -> list[dict]:
    return [row for row in _memory_latest(records).values()
            if not row.get("deleted")]


def _memory_records(root: Path, scope: str) -> list[dict]:
    """读一个 scope 的全部记录：快照在前、WAL 在后（同 id 后者覆盖前者）。"""
    return (_memory_read_all(_memory_snapshot_path(root, scope))
            + _memory_read_all(_memory_wal_path(root, scope)))


def _memory_append_line(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    line = json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"
    with path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            handle.write(line)
            handle.flush()
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def _memory_tokens(text: str) -> set[str]:
    return set(_MEMORY_TOKEN_RE.findall(str(text or "").lower()))


def _memory_token_list(text: str) -> list[str]:
    return _MEMORY_TOKEN_RE.findall(str(text or "").lower())


def _memory_jaccard(left: str, right: str) -> float:
    a, b = _memory_tokens(left), _memory_tokens(right)
    if not a and not b:
        return 0.0
    return len(a & b) / len(a | b)


def _memory_value(record: dict) -> dict:
    """V 与三个分量：全部由记录自身机械算出，账上可逐项复算。"""
    confidence = float(record.get("confidence", MEMORY_DEFAULT_CONFIDENCE))
    kind = str(record.get("kind") or MEMORY_DEFAULT_KIND)
    low = str(record.get("text") or "").lower()
    local = any(marker in low for marker in MEMORY_LOCAL_MARKERS)
    durability = 0.5 if local else 1.0
    if kind in ("rule", "pref"):
        behavior = 1.0
    elif kind == "fact":
        behavior = 0.5
    else:  # lesson
        behavior = 1.0 if any(m in low for m in MEMORY_BEHAVIOR_MARKERS) else 0.5
    value = 0.5 * confidence + 0.3 * durability + 0.2 * behavior
    return {"V": value, "support": confidence, "durability": durability,
            "behavior_change": behavior}


def _memory_score(record: dict, *, now: datetime | None = None,
                  tau_days: float | None = None, policy: dict | None = None) -> dict:
    """score(t) = V · exp(−age(m,t)/τ)——MEM-01 校准衰减律。

    用途分层（MEM-05 承重条）：恒值类（audit／control）τ=∞ ⇒ V 恒定、永不衰减；
    校准类照 τ（按 scope 分档，τ 住政策件）指数遗忘。τ 是自由变量，本处现读政策件代入。
    """
    _memory_params_ready()
    pol = policy if policy is not None else _MEMORY_POLICY
    scope = str(record.get("scope") or "")
    usage = memory_usage(record, pol)
    if tau_days is None:
        if usage in _memory_permanent_classes(pol):
            tau = math.inf                      # τ=∞：永记类不衰减
        else:
            tau = float(MEMORY_TAU_DAYS.get(scope)
                        or MEMORY_TAU_DAYS.get("project") or 0.0)
    else:
        tau = float(tau_days)
    moment = now or _memory_now()
    created = _memory_parse_time(record.get("created_at"))
    age_days = max(0.0, (moment - created).total_seconds() / 86400.0)
    parts = _memory_value(record)
    score = parts["V"] * math.exp(-age_days / tau) if tau > 0 else parts["V"]
    return {**parts, "score": score, "age_days": age_days,
            "tau_days": None if math.isinf(tau) else tau, "usage": usage}


def _memory_bm25(query: str, rows: list[dict]) -> list[float]:
    """标准 BM25（k1=1.5,b=0.75）；返回与 rows 同序的分数。"""
    q_tokens = _memory_token_list(query)
    if not q_tokens or not rows:
        return [0.0 for _ in rows]
    docs = [_memory_token_list(row.get("text", "")) for row in rows]
    total = len(docs)
    avgdl = sum(len(doc) for doc in docs) / total if total else 0.0
    scores = [0.0 for _ in rows]
    for token in sorted(set(q_tokens)):
        df = sum(1 for doc in docs if token in doc)
        if not df:
            continue
        idf = math.log(1.0 + (total - df + 0.5) / (df + 0.5))
        for index, doc in enumerate(docs):
            tf = doc.count(token)
            if not tf:
                continue
            denom = tf + MEMORY_BM25_K1 * (
                1.0 - MEMORY_BM25_B + MEMORY_BM25_B * len(doc) / (avgdl or 1.0))
            scores[index] += idf * tf * (MEMORY_BM25_K1 + 1.0) / denom
    return scores


def _memory_source(actor: str = "", step: str = "") -> str:
    who = str(actor or "").strip()
    where = str(step or "").strip()
    if who and where:
        return f"{who}@{where}"
    return who or "memory"


def _memory_check_scope(scope) -> str:
    value = str(scope or "").strip()
    if value not in MEMORY_SCOPES:
        raise DeviceError(f"memory 的 scope 非法：{scope!r}（只许 agent/project/user）")
    return value


def _memory_check_action(action) -> str:
    value = str(action or "").strip()
    if value not in MEMORY_ACTIONS:
        raise DeviceError(
            f"memory 的 action 非法：{action!r}（只许 {'/'.join(MEMORY_ACTIONS)}）")
    return value


def _memory_check_text(text) -> str:
    if not isinstance(text, str) or not text.strip():
        raise DeviceError("memory 的 text 不能为空")
    return text.strip()


def _memory_check_kind(kind, *, default: str = MEMORY_DEFAULT_KIND) -> str:
    value = str(kind or default).strip()
    if value not in MEMORY_KINDS:
        raise DeviceError(
            f"memory 的 kind 非法：{kind!r}（只许 pref/fact/rule/lesson）")
    return value


def _memory_check_confidence(confidence) -> float:
    if confidence is None:
        return MEMORY_DEFAULT_CONFIDENCE
    try:
        value = float(confidence)
    except (TypeError, ValueError) as exc:
        raise DeviceError(f"memory 的 confidence 须为数字：{confidence!r}") from exc
    if not 0.0 <= value <= 1.0:
        raise DeviceError(f"memory 的 confidence 越界（须 0–1）：{confidence!r}")
    return value


def _memory_log(ledger, *, action: str, scope: str, record_id: str,
                value: dict, score: dict, actor: str = "", step: str = "",
                **extra) -> None:
    """落一条 memory.changed：V／score／Jaccard 都写进账，事后可复算。"""
    if ledger is None:
        return
    payload = {
        "id": record_id, "scope": scope, "action": action,
        "V": round(float(value["V"]), 6),
        "score": round(float(score["score"]), 6),
        "support": value["support"],
        "durability": value["durability"],
        "behavior_change": value["behavior_change"],
        "tau_days": score["tau_days"],
        "revision": int(extra.pop("revision", 1)),
        "actor": actor,
        "step": step,
        "source": extra.pop("source", _memory_source(actor, step)),
    }
    payload.update(extra)
    ledger.append("memory.changed", payload)


def _memory_result(record: dict, score: dict, **extra) -> dict:
    row = {
        "id": record["id"], "scope": record["scope"],
        "text": record.get("text", ""), "kind": record.get("kind"),
        "source": record.get("source", ""),
        "confidence": record.get("confidence"),
        "created_at": record.get("created_at"),
        "updated_at": record.get("updated_at"),
        "revision": record.get("revision", 1),
        "deleted": bool(record.get("deleted")),
        "V": round(float(score["V"]), 6),
        "score": round(float(score["score"]), 6),
        "tau_days": score["tau_days"],
        "usage": score.get("usage", ""),
        "status": record.get("status", "active"),
    }
    for key in ("provenance", "promoted_by", "promoted_from"):
        if record.get(key):
            row[key] = record[key]
    if record.get("reason"):
        row["reason"] = record["reason"]
    row.update(extra)
    return row


def _memory_append_revision(root: Path, scope: str, old: dict, text: str, *,
                            kind: str | None = None,
                            confidence: float | None = None,
                            source: str = "", now: datetime | None = None,
                            deleted: bool = False,
                            reason: str = "") -> dict:
    moment = now or _memory_now()
    new = dict(old)
    new.update({
        "text": text,
        "kind": kind or old.get("kind") or MEMORY_DEFAULT_KIND,
        "confidence": (float(confidence) if confidence is not None
                       else float(old.get("confidence", MEMORY_DEFAULT_CONFIDENCE))),
        "updated_at": _memory_iso(moment),
        "revision": int(old.get("revision", 1)) + 1,
        "deleted": bool(deleted),
        "source": source or old.get("source") or "memory",
    })
    if deleted:
        new["reason"] = reason or "forgotten"
    _memory_append_line(_memory_wal_path(root, scope), new)
    _memory_ensure_alias(root, scope)
    return new


# ---------------------------------------------------------------------------
# 批 65：读侧注入（检索前 5 条、每条 ≤40 字）与写侧压缩归档（zstd＋字典）。
# ---------------------------------------------------------------------------
def _memory_limits() -> dict:
    """WAL 阈值：`~/.config/sih/memory.toml` 可覆盖，环境变量优先（测试用）。"""
    limits = {"wal_max_bytes": int(MEMORY_WAL_MAX_BYTES),
              "wal_max_lines": int(MEMORY_WAL_MAX_LINES)}
    raw = os.environ.get(MEMORY_CONFIG_ENV) or MEMORY_CONFIG_PATH
    path = Path(raw).expanduser()
    if path.is_file():
        try:
            doc = tomllib.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
            raise DeviceError(f"memory 配置读不了：{path}: {exc}") from exc
        section = doc.get("memory", doc)
        if not isinstance(section, dict):
            raise DeviceError(f"memory 配置 [memory] 须是表：{path}")
        for key in ("wal_max_bytes", "wal_max_lines"):
            if key in section:
                value = section[key]
                if not (isinstance(value, int) and not isinstance(value, bool)
                        and value > 0):
                    raise DeviceError(f"memory 配置 {key} 须为正整数：{value!r}")
                limits[key] = int(value)
    for env, key in (("SIH_MEMORY_WAL_MAX_BYTES", "wal_max_bytes"),
                     ("SIH_MEMORY_WAL_MAX_LINES", "wal_max_lines")):
        value = os.environ.get(env)
        if value is None or not value.strip():
            continue
        try:
            number = int(value)
        except ValueError as exc:
            raise DeviceError(f"{env} 须为整数：{value!r}") from exc
        if number <= 0:
            raise DeviceError(f"{env} 须为正整数：{number}")
        limits[key] = number
    return limits


def _memory_wal_stats(path: Path) -> dict:
    if not path.exists():
        return {"bytes": 0, "lines": 0}
    data = path.read_bytes()
    return {"bytes": len(data), "lines": data.count(b"\n")}


def _memory_wal_over_threshold(root: Path, scope: str) -> bool:
    """WAL 是否越过归档阈值（>5MB 或 >10000 行）。"""
    stats = _memory_wal_stats(_memory_wal_path(root, scope))
    limits = _memory_limits()
    if stats["bytes"] > limits["wal_max_bytes"]:
        return True
    if stats["bytes"] < limits["wal_max_lines"] * 40:
        return False            # 任何一条记录都远大于 40 字节，不可能到行数线
    return stats["lines"] > limits["wal_max_lines"]


def _memory_write_atomic(path: Path, data) -> None:
    """临时文件＋os.replace：同目录原子替换（写入中途崩也不留半份）。"""
    payload = data.encode("utf-8") if isinstance(data, str) else bytes(data)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".tmp.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _memory_clip(text: str, limit: int = MEMORY_INJECT_CHARS) -> str:
    """压到 ≤limit 字；超出截断并补 `…`（总长仍 ≤limit）。"""
    value = str(text or "")
    if len(value) <= limit:
        return value
    return value[: max(0, limit - 1)] + "…"


def memory_retrieve(root: Path, query: str, *, limit: int = MEMORY_INJECT_LIMIT,
                    max_chars: int = MEMORY_INJECT_CHARS,
                    scopes=MEMORY_SCOPES,
                    now: datetime | None = None,
                    budget_chars: int = 0) -> list[dict]:
    """跨 scope 检索：rank = BM25(query, text) × score(t)，只留 BM25>0。

    注入配额（MEM-04）：取前 N 条（inject_top_n）、每条 ≤L 字（inject_max_chars）、
    注入集总长 ≤ 份额 s（inject_share_cap）——份额闸的预算口径＝调用方给的
    `budget_chars`（0＝不启用份额闸；装配侧另有 context-kinds 的同类份额闸）。
    超份额按 lowest 丢（丢最低排名的），不静默超发。

    返回注入所需的窄行：`id`（sha16 前 8）、`scope`、`age_days`、`source`、
    `text`（≤max_chars）、`score`／`bm25`／`rank`／`usage`。无命中返回空表——调用方据此
    不出节（不许塞空节或占位）。
    """
    query = str(query or "").strip()
    if not query:
        return []
    moment = now or _memory_now()
    rows: list[tuple[str, dict, dict]] = []
    for scope in scopes:
        for row in _memory_active(_memory_records(Path(root), scope)):
            rows.append((scope, row, _memory_score(row, now=moment)))
    if not rows:
        return []
    bm25 = _memory_bm25(query, [row for _, row, _ in rows])
    ranked: list[tuple[float, str, dict, dict, float]] = []
    for index, (scope, row, score) in enumerate(rows):
        if bm25[index] <= 0:
            continue
        rank = float(bm25[index]) * float(score["score"])
        ranked.append((rank, scope, row, score, float(bm25[index])))
    ranked.sort(key=lambda item: (-item[0], str(item[2].get("id", ""))))
    out: list[dict] = []
    try:
        cap = max(0, int(limit))
    except (TypeError, ValueError):
        cap = MEMORY_INJECT_LIMIT
    for rank, scope, row, score, bm in ranked[:cap]:
        out.append({
            "id": str(row.get("id", ""))[:8],
            "full_id": str(row.get("id", "")),
            "scope": scope,
            "age_days": int(score["age_days"]),
            "source": str(row.get("source") or "memory"),
            "text": _memory_clip(row.get("text", ""), max_chars),
            "kind": row.get("kind"),
            "usage": score.get("usage", ""),
            "score": round(float(score["score"]), 6),
            "bm25": round(bm, 6),
            "rank": round(float(rank), 6),
        })
    # MEM-04 份额闸：注入集总长 ≤ 份额×预算（超了按 lowest 丢，不静默超发）。
    if budget_chars and MEMORY_INJECT_SHARE_CAP > 0:
        share_cap_chars = int(math.floor(float(budget_chars)
                                         * MEMORY_INJECT_SHARE_CAP))
        total = sum(len(row["text"]) for row in out)
        while out and total > share_cap_chars:
            total -= len(out.pop()["text"])
    return out


def memory_section_text(rows: list[dict]) -> str:
    """注入小节正文：一行一条，带 id／scope／age／source（模型可直接读）。"""
    return "\n".join(
        f"- {row['id']} [{row['scope']}/{int(row['age_days'])}d "
        f"{row['source']}] {row['text']}" for row in rows)


def _memory_train_dict(store, samples: list[bytes]) -> str:
    """训一份归档字典；样本太少／训练失败时返回空串（退无字典 zstd，不降级）。"""
    cleaned = [s for s in samples if s]
    if len(cleaned) < 8:
        if not cleaned:
            return ""
        cleaned = (cleaned * ((8 // len(cleaned)) + 1))[:8]
    total = sum(len(s) for s in cleaned)
    size = min(65536, max(256, total // 16))
    try:
        return store.train_dict(cleaned, size=size, verify=True)
    except blobstore.BlobStoreError:
        return ""


def _memory_index_path(root: Path, scope: str) -> Path:
    return _memory_archive_dir(root, scope) / "index.jsonl"


def _memory_index_append(root: Path, scope: str, entry: dict) -> None:
    path = _memory_index_path(root, scope)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    line = json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n"
    with path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            handle.write(line)
            handle.flush()
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def _memory_index_entries(root: Path, scope: str) -> list[dict]:
    path = _memory_index_path(root, scope)
    if not path.exists():
        return []
    rows: list[dict] = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise DeviceError(f"memory 归档索引损坏：{path}:{lineno}: {exc}") from exc
        if not isinstance(row, dict) or not row.get("archive_sha16"):
            raise DeviceError(f"memory 归档索引第 {lineno} 行不是合法记录：{path}")
        rows.append(row)
    return rows


def _memory_assert_named_deletion(all_before, after_active, retired_ids) -> None:
    """MEM-07 对账断言（点名删除律）：清单重写后消失的条目必须能对账到点名删除事件。

    复述缺位≠删除、沉默≠删除——快照重写（清单重写面）后条目消失而无对应墓碑即红，
    违例点名具体条目。结构性禁删优先（MEM-05 承重条）：恒值类（audit／control）永记，
    点名删除亦不得越过 not_evictable。装载即验：法条／政策段缺件即拒载（失败关闭）。
    """
    try:
        memlaw07.load_law()
        protected_classes = set(memlaw07.permanent_classes())
    except memlaw07.NamedDeletionError as exc:
        raise DeviceError(f"点名删除律装载失败（MEM-07）：{exc}") from exc
    live_before = {str(row["id"]) for row in all_before if not row.get("deleted")}
    live_after = {str(row["id"]) for row in after_active}
    protected: set[str] = set()
    for row in all_before:
        if row.get("deleted"):
            continue
        try:
            usage = memory_usage(row)
        except DeviceError:
            continue
        if usage in protected_classes:
            protected.add(str(row["id"]))
    try:
        memlaw07.assert_reconcile(before_ids=live_before, after_ids=live_after,
                                   tombstoned_ids=retired_ids,
                                   protected_ids=protected)
    except memlaw07.NamedDeletionError as exc:
        raise DeviceError(str(exc)) from exc


def _memory_compact(root: Path, scope: str, *, ledger=None, actor: str = "",
                    step: str = "", source: str = "", auto: bool = False) -> dict:
    """合并 snapshot＋WAL → 重写 snapshot → 归档 WAL（zstd＋字典）→ 清空 WAL。"""
    root = Path(root).resolve()
    moment = _memory_now()
    snapshot = _memory_snapshot_path(root, scope)
    wal = _memory_wal_path(root, scope)
    _memory_ensure_alias(root, scope)
    records = (_memory_read_all(snapshot) + _memory_read_all(wal))
    latest = _memory_latest(records)
    all_before = sorted(latest.values(), key=lambda row: str(row.get("id", "")))
    active = [row for row in all_before if not row.get("deleted")]

    # MEM-02 容量淘汰律（作用域收窄版）＋ MEM-05 用途分层（承重条）：
    #   容量上限 K **只作用于用途=calibration 类**；audit／control 恒值类豁免淘汰
    #   （法纠工程偏第一案：原实现无差别淘汰全部记忆，含教训／锚点／已否类）。
    #   淘汰序＝argmin V（价值最低者先退；同价按 score、再按 id 稳定序）。
    #   豁免类造成的越限**如实报**（over_capacity／exempt_retained），不静默丢。
    scored = []
    for row in active:
        parts = _memory_score(row, now=moment)
        scored.append((float(parts["score"]), float(parts["V"]),
                       str(parts.get("usage") or ""), row))
    scoped = sorted(scored, key=lambda item: (item[1], item[0], str(item[3].get("id", ""))))
    eviction_scope = _memory_eviction_scope()
    evictable = [item for item in scoped if item[2] == eviction_scope]
    exempt = [item for item in scoped if item[2] != eviction_scope]
    before = len(active)
    capacity = MEMORY_CAPACITY
    excess = max(0, len(evictable) - capacity)
    evicted_rows = evictable[:excess]
    evicted_ids = {str(row["id"]) for _, _, _, row in evicted_rows}
    usage_breakdown: dict[str, int] = {}
    for _, _, usage, _row in scoped:
        usage_breakdown[usage] = usage_breakdown.get(usage, 0) + 1
    over_capacity = before > capacity
    # 容量淘汰照批 64 的 append-only 口径：先追加墓碑（deleted=true），
    # 归档收进去、快照不再留；retired_ids 因此逐条有墓碑可对。
    evicted: list[dict] = []
    for value, base_v, usage, row in evicted_rows:
        new = _memory_append_revision(
            root, scope, row, row.get("text", ""), source=source,
            now=moment, deleted=True, reason="compact:capacity")
        score = _memory_score(new, now=moment)
        _memory_log(ledger, action="forget", scope=scope,
                    record_id=row["id"], value=score, score=score,
                    actor=actor, step=step, revision=new["revision"],
                    source=source, reason="compact:capacity", compact=True)
        evicted.append({"id": row["id"], "text": row.get("text", ""),
                        "score": round(float(value), 6),
                        "V": round(float(base_v), 6),
                        "usage": usage,
                        "revision": new["revision"]})
    after_active = [row for row in active if str(row["id"]) not in evicted_ids]
    after_active.sort(key=lambda row: str(row.get("id", "")))

    # 墓碑（已忘＋本轮容量淘汰）＝退场集合；与归档里的删除记录逐条对得上。
    retired = {str(row["id"]) for row in all_before if row.get("deleted")}
    retired |= evicted_ids
    retired_ids = sorted(retired)
    # MEM-07 点名删除律（2026-11-20 删除立法批）：快照重写＝清单重写面——重写后消失
    #   的条目必须能对账到点名删除事件（墓碑），否则红（复述缺位≠删除、沉默≠删除）。
    #   结构性禁删优先（MEM-05）：恒值类永记，点名删除亦不得越过 not_evictable。
    _memory_assert_named_deletion(all_before, after_active, retired_ids)
    before_sha = hashlib.sha256(
        canonical_json(all_before).encode("utf-8")).hexdigest()
    after_sha = hashlib.sha256(
        canonical_json(after_active).encode("utf-8")).hexdigest()

    # 墓碑追加之后才读 WAL 原文：归档收的是「旧账＋本轮淘汰墓碑」。
    raw = wal.read_bytes() if wal.exists() else b""
    # 1）重写 snapshot（只留活跃集；原子替换）。
    body = "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n"
                   for row in after_active)
    _memory_write_atomic(snapshot, body)
    # 2）归档 WAL 原文（有内容才归档），再清空 WAL（原子）。
    archive_sha16 = ""
    compressed_sha16 = ""
    raw_sha256 = ""
    dict_sha16 = ""
    archive_path = ""
    if raw:
        raw_sha256 = hashlib.sha256(raw).hexdigest()
        archive_dir = _memory_archive_dir(root, scope)
        archive_dir.mkdir(parents=True, exist_ok=True)
        store = blobstore.BlobStore(archive_dir / "_blobs")
        try:
            samples = [line.encode("utf-8") for line in
                       raw.decode("utf-8", "replace").splitlines() if line.strip()]
            samples += [line.encode("utf-8") for line in
                        body.splitlines() if line.strip()]
            dict_sha16 = _memory_train_dict(store, samples)
            info = store.compress(raw, dict_sha16=dict_sha16 or None)
        finally:
            store.close()
        payload = info["payload"]
        compressed_sha16 = info["sha16"]
        archive_sha16 = compressed_sha16
        month = moment.strftime("%Y-%m")
        stem = f"{scope}-{month}"
        candidate = archive_dir / f"{stem}.jsonl.zst"
        serial = 2
        while candidate.exists():
            candidate = archive_dir / f"{stem}-{serial}.jsonl.zst"
            serial += 1
        _memory_write_atomic(candidate, payload)
        dict_file = archive_dir / (candidate.name[: -len(".jsonl.zst")]
                                   + ".dict.sha16")
        _memory_write_atomic(dict_file, dict_sha16 + "\n" if dict_sha16 else "")
        archive_path = candidate.relative_to(archive_dir).as_posix()
        entry = {
            "scope": scope, "month": month, "path": archive_path,
            "archive_sha16": archive_sha16,
            "compressed_sha16": compressed_sha16,
            "raw_sha256": raw_sha256,
            "dict_sha16": dict_sha16,
            "codec": info["codec"],
            "wal_bytes": len(raw),
            "wal_lines": raw.count(b"\n"),
            "snapshot_entries": len(after_active),
            "before": before, "after": len(after_active),
            "evicted_ids": sorted(evicted_ids),
            "retired_ids": retired_ids,
            "created_at": _memory_iso(moment),
        }
        _memory_index_append(root, scope, entry)
    _memory_write_atomic(wal, b"")

    payload = {
        "scope": scope, "before_sha": before_sha, "after_sha": after_sha,
        "retired_ids": retired_ids, "retired_count": len(retired_ids),
        "archive_sha16": archive_sha16,
        "compressed_sha16": compressed_sha16, "raw_sha256": raw_sha256,
        "dict_sha16": dict_sha16, "archive_path": archive_path,
        "before": before, "after": len(after_active),
        "evicted": len(evicted_ids), "auto": bool(auto),
        "eviction_scope": eviction_scope, "capacity": capacity,
        "over_capacity": over_capacity, "exempt_retained": len(exempt),
        "usage_breakdown": usage_breakdown,
        "wal_bytes": len(raw), "snapshot_entries": len(after_active),
        "actor": actor, "step": step,
        "source": source or _memory_source(actor, step),
    }
    if ledger is not None:
        ledger.append("memory.compacted", payload)
    return {"action": "compact", "scope": scope,
            "capacity": capacity,
            "eviction_scope": eviction_scope,
            "over_capacity": over_capacity,
            "exempt_retained": len(exempt),
            "usage_breakdown": usage_breakdown,
            "before": before, "after": len(after_active),
            "evicted": evicted, "count": len(evicted),
            "retired_ids": retired_ids, "retired_count": len(retired_ids),
            "before_sha": before_sha, "after_sha": after_sha,
            "archive_sha16": archive_sha16,
            "compressed_sha16": compressed_sha16,
            "raw_sha256": raw_sha256, "dict_sha16": dict_sha16,
            "archive_path": archive_path,
            "wal_cleared": True, "tau_days": MEMORY_TAU_DAYS.get(scope)}


def _memory_verify(root: Path, target: str, scope: str = "") -> dict:
    """按压缩件 sha16 找回归档：解压后 sha256 必须与记录一致，否则失败关闭。"""
    target = str(target or "").strip()
    if not target:
        raise DeviceError("memory verify 必须给 archive（压缩件 sha16）")
    scopes = (scope,) if scope else MEMORY_SCOPES
    hit: tuple[str, dict] | None = None
    for name in scopes:
        for row in _memory_index_entries(Path(root), name):
            if target in (row.get("archive_sha16"), row.get("compressed_sha16")):
                hit = (name, row)
                break
        if hit is not None:
            break
    if hit is None:
        raise DeviceError(f"memory verify 找不到归档：{target}")
    name, row = hit
    archive_dir = _memory_archive_dir(Path(root), name)
    path = archive_dir / str(row.get("path") or "")
    if not path.is_file():
        raise DeviceError(f"归档文件不在场：{path}（verify 失败关闭）")
    payload = path.read_bytes()
    actual_sha16 = hashlib.sha256(payload).hexdigest()[:16]
    if actual_sha16 != str(row.get("archive_sha16")):
        raise DeviceError(
            f"归档压缩件指纹不符：记 {row.get('archive_sha16')}，算 {actual_sha16}"
            f"（{path}；verify 失败关闭）")
    dict_sha16 = str(row.get("dict_sha16") or "")
    dict_file = archive_dir / (path.name[: -len(".jsonl.zst")] + ".dict.sha16")
    if not dict_file.is_file():
        raise DeviceError(f"归档字典指纹文件不在场：{dict_file}（verify 失败关闭）")
    recorded_dict = dict_file.read_text(encoding="utf-8").strip()
    if recorded_dict != dict_sha16:
        raise DeviceError(
            f"归档字典指纹不符：索引 {dict_sha16!r}，文件 {recorded_dict!r}"
            f"（verify 失败关闭）")
    store = blobstore.BlobStore(archive_dir / "_blobs")
    try:
        raw = store.decompress(payload, dict_sha16=dict_sha16 or None)
    except blobstore.BlobStoreError as exc:
        raise DeviceError(f"归档解压失败：{exc}（verify 失败关闭）") from exc
    finally:
        store.close()
    actual_sha256 = hashlib.sha256(raw).hexdigest()
    if actual_sha256 != str(row.get("raw_sha256")):
        raise DeviceError(
            f"归档原文摘要不符：记 {row.get('raw_sha256')}，算 {actual_sha256}"
            f"（verify 失败关闭）")
    if len(raw) != int(row.get("wal_bytes", len(raw))):
        raise DeviceError(
            f"归档原文长度不符：记 {row.get('wal_bytes')}，解出 {len(raw)}"
            f"（verify 失败关闭）")
    return {"action": "verify", "ok": True, "scope": name,
            "archive_sha16": actual_sha16,
            "compressed_sha16": str(row.get("compressed_sha16") or actual_sha16),
            "raw_sha256": actual_sha256, "dict_sha16": dict_sha16,
            "codec": row.get("codec", ""), "path": str(path),
            "bytes": len(payload), "raw_bytes": len(raw),
            "wal_lines": raw.count(b"\n")}


def memory(root: Path, action: str, scope: str = "", text: str | None = None,
           id: str | None = None, kind: str | None = None,
           confidence: float | None = None, reason: str | None = None,
           k: int = MEMORY_DEFAULT_K, archive: str | None = None, *,
           source: str = "", ledger=None, actor: str = "",
           step: str = "") -> dict:
    """长期记忆五操作；所有判据见本节顶部注释。

    批 84：`source` 可显式给（CLI `sih memory add --source` 用）；不给仍按
    `actor@step` 现算，模型侧工具行为逐字节不变。
    """
    root = Path(root).resolve()
    action_name = _memory_check_action(action)
    # stats 报全三档、verify 可按 sha16 跨档找——两者允许不指定 scope；
    # 其余动作必须点名一个 scope（防拿统计／校验当免校验后门）。
    if action_name in ("stats", "verify") and not str(scope or "").strip():
        scope_name = ""
    else:
        scope_name = _memory_check_scope(scope)
    origin = str(source or "").strip() or _memory_source(actor, step)

    def after_write() -> None:
        if _memory_wal_over_threshold(root, scope_name):
            _memory_compact(root, scope_name, ledger=ledger, actor=actor,
                            step=step, source=origin, auto=True)

    if action_name == "append":
        value_text = _memory_check_text(text)
        kind_name = _memory_check_kind(kind)
        conf = _memory_check_confidence(confidence)
        moment = _memory_now()
        # MEM-13：非空 actor＝模型/外部输入，先写隔离账，绝不进活跃 WAL。
        if str(actor or "").strip():
            created = _memory_iso(moment)
            record_id = sha16(canonical_json({
                "scope": scope_name, "text": value_text, "created_at": created,
                "provenance": origin}))
            quarantined = {
                "id": record_id, "scope": scope_name, "text": value_text,
                "kind": kind_name, "source": origin, "provenance": origin,
                "confidence": conf, "created_at": created, "updated_at": created,
                "revision": 1, "deleted": False, "status": "quarantined",
            }
            _memory_append_line(_memory_quarantine_path(root, scope_name), quarantined)
            score = _memory_score(quarantined, now=moment)
            _memory_log(ledger, action="quarantine", scope=scope_name,
                        record_id=record_id, value=score, score=score,
                        actor=actor, step=step, revision=1, source=origin,
                        provenance=origin, status="quarantined", jaccard=0.0)
            return {"action": "quarantine", "status": "quarantined",
                    "provenance": origin, **_memory_result(quarantined, score)}
        path = _memory_wal_path(root, scope_name)
        records = _memory_records(root, scope_name)
        best: dict | None = None
        best_jaccard = 0.0
        for row in _memory_active(records):
            ratio = _memory_jaccard(value_text, row.get("text", ""))
            if ratio > best_jaccard:
                best, best_jaccard = row, ratio
        if best is not None and best_jaccard >= MEMORY_DEDUP_JACCARD:
            # MEM-03 相似去重律：J(m,m′) ≥ θ_dup → 合并，**保留 V 高者**当正本，
            #   落败方的原文并档作证词（证据不丢，只是降为证词档）。
            v_old = float(_memory_value(best)["V"])
            v_new = float(_memory_value({"text": value_text, "kind": kind_name,
                                         "confidence": conf})["V"])
            keep_new = v_new >= v_old
            survivor_text = value_text if keep_new else str(best.get("text") or "")
            survivor_kind = kind_name if keep_new else (
                str(best.get("kind") or MEMORY_DEFAULT_KIND))
            testimony = str(best.get("text") or "") if keep_new else value_text
            merged_source = dict(best)
            if testimony and testimony != survivor_text:
                proofs = [str(t) for t in (merged_source.get("testimony") or [])]
                proofs.append(testimony)
                merged_source["testimony"] = proofs
            merged = _memory_append_revision(
                root, scope_name, merged_source, survivor_text, kind=survivor_kind,
                confidence=max(float(best.get("confidence", 0.0)), conf),
                source=origin, now=moment)
            score = _memory_score(merged, now=moment)
            _memory_log(ledger, action="edit", scope=scope_name,
                        record_id=merged["id"], value=score, score=score,
                        actor=actor, step=step, revision=merged["revision"],
                        source=origin, requested_action="append",
                        merged=True, jaccard=round(best_jaccard, 6),
                        kept="new" if keep_new else "old",
                        v_old=round(v_old, 6), v_new=round(v_new, 6))
            after_write()
            return {"action": "edit", "requested_action": "append",
                    "merged": True, "jaccard": round(best_jaccard, 6),
                    "kept": "new" if keep_new else "old",
                    "v_old": round(v_old, 6), "v_new": round(v_new, 6),
                    **_memory_result(merged, score)}
        created = _memory_iso(moment)
        record_id = sha16(canonical_json({
            "scope": scope_name, "text": value_text, "created_at": created}))
        record = {
            "id": record_id, "scope": scope_name, "text": value_text,
            "kind": kind_name, "source": origin, "confidence": conf,
            "created_at": created, "updated_at": created,
            "revision": 1, "deleted": False, "status": "active",
        }
        _memory_append_line(path, record)
        _memory_ensure_alias(root, scope_name)
        score = _memory_score(record, now=moment)
        _memory_log(ledger, action="append", scope=scope_name,
                    record_id=record_id, value=score, score=score,
                    actor=actor, step=step, revision=1, source=origin,
                    jaccard=round(best_jaccard, 6))
        after_write()
        return {"action": "append", "status": "active", "jaccard": round(best_jaccard, 6),
                **_memory_result(record, score)}

    if action_name in ("edit", "forget"):
        record_id = str(id or "").strip()
        if not record_id:
            raise DeviceError(f"memory 的 {action_name} 必须给 id")
        latest = _memory_latest(_memory_records(root, scope_name))
        old = latest.get(record_id)
        if old is None or old.get("deleted"):
            raise DeviceError(f"memory 的 id 不存在（或已遗忘）：{record_id}")
        if action_name == "forget":
            reason_text = str(reason or "").strip() or "forgotten"
            new = _memory_append_revision(
                root, scope_name, old, old.get("text", ""), source=origin,
                deleted=True, reason=reason_text)
            score = _memory_score(new)
            _memory_log(ledger, action="forget", scope=scope_name,
                        record_id=record_id, value=score, score=score,
                        actor=actor, step=step, revision=new["revision"],
                        source=origin, reason=reason_text)
            after_write()
            return {"action": "forget", "id": record_id, "scope": scope_name,
                    "deleted": True, "revision": new["revision"],
                    "reason": reason_text, "updated_at": new["updated_at"]}
        value_text = _memory_check_text(text)
        new = _memory_append_revision(
            root, scope_name, old, value_text, kind=kind,
            confidence=_memory_check_confidence(confidence)
            if confidence is not None else None,
            source=origin)
        score = _memory_score(new)
        jaccard = _memory_jaccard(value_text, old.get("text", ""))
        _memory_log(ledger, action="edit", scope=scope_name,
                    record_id=record_id, value=score, score=score,
                    actor=actor, step=step, revision=new["revision"],
                    source=origin, jaccard=round(jaccard, 6))
        after_write()
        return {"action": "edit", "jaccard": round(jaccard, 6),
                **_memory_result(new, score)}

    if action_name == "quarantine_list":
        rows = _memory_quarantine_latest(root, scope_name)
        return {"action": "quarantine_list", "scope": scope_name,
                "count": len(rows), "results": rows}

    if action_name == "promote":
        record_id = str(id or "").strip()
        if not record_id:
            raise DeviceError("memory 的 promote 必须给 id")
        if str(actor or "").strip():
            raise DeviceError("memory promote 只许可信调用方（空 actor）——模型不得自转正")
        qlatest = {str(row.get("id")): row
                   for row in _memory_latest(_memory_quarantine_records(root, scope_name)).values()}
        active_latest = _memory_latest(_memory_records(root, scope_name))
        if record_id in active_latest and not active_latest[record_id].get("deleted"):
            existing = active_latest[record_id]
            return {"action": "promote", "id": record_id, "scope": scope_name,
                    "status": "active", "idempotent": True,
                    **_memory_result(existing, _memory_score(existing))}
        qrow = qlatest.get(record_id)
        if qrow is None:
            raise DeviceError(f"memory promote 找不到隔离件：{record_id}")
        if qrow.get("status") == "promoted":
            raise DeviceError(f"memory promote 隔离件已转正但活跃件缺席：{record_id}——账不一致")
        provenance = str(qrow.get("provenance") or "").strip()
        if not provenance:
            raise DeviceError(f"memory promote 缺 provenance：{record_id}——拒转")
        moment = _memory_now()
        promoted = dict(qrow)
        promoted.update({"status": "active", "revision": int(qrow.get("revision", 1)) + 1,
                         "updated_at": _memory_iso(moment), "promoted_by": origin,
                         "promoted_from": record_id, "deleted": False})
        _memory_append_line(_memory_wal_path(root, scope_name), promoted)
        _memory_ensure_alias(root, scope_name)
        marker = dict(qrow)
        marker.update({"status": "promoted", "revision": int(qrow.get("revision", 1)) + 1,
                       "updated_at": _memory_iso(moment), "promoted_by": origin})
        _memory_append_line(_memory_quarantine_path(root, scope_name), marker)
        score = _memory_score(promoted, now=moment)
        _memory_log(ledger, action="promote", scope=scope_name,
                    record_id=record_id, value=score, score=score,
                    actor=actor, step=step, revision=promoted["revision"],
                    source=origin, provenance=provenance, status="active")
        after_write()
        return {"action": "promote", "id": record_id, "scope": scope_name,
                "status": "active", "provenance": provenance,
                **_memory_result(promoted, score)}

    if action_name == "read":
        query = str(text or "").strip()
        try:
            limit = int(k)
        except (TypeError, ValueError) as exc:
            raise DeviceError(f"memory 的 k 必须是整数：{k!r}") from exc
        if limit < 1:
            raise DeviceError(f"memory 的 k 必须 ≥ 1：{limit}")
        rows = _memory_active(_memory_records(root, scope_name))
        moment = _memory_now()
        scored = [(row, _memory_score(row, now=moment)) for row in rows]
        if query:
            bm25 = _memory_bm25(query, [row for row, _ in scored])
        else:
            bm25 = [0.0 for _ in scored]
        ranked = []
        for index, (row, score) in enumerate(scored):
            if query and bm25[index] <= 0:
                continue
            rank = (bm25[index] * score["score"]) if query else score["score"]
            ranked.append((rank, row, score, bm25[index]))
        ranked.sort(key=lambda item: (-item[0], item[1]["id"]))
        results = [_memory_result(row, score,
                                  **({"bm25": round(float(bm), 6),
                                      "rank": round(float(rank), 6)}
                                     if query else {}))
                   for rank, row, score, bm in ranked[:limit]]
        return {"action": "read", "scope": scope_name, "query": query,
                "k": limit, "results": results, "count": len(results),
                "total": len(ranked)}

    if action_name == "stats":
        # stats 一律报全三档（scope 仍按闭集校验，防止拿 stats 当免校验后门）。
        if str(scope or "").strip():
            _memory_check_scope(scope)
        moment = _memory_now()
        limits = _memory_limits()
        scopes: dict[str, dict] = {}
        for name in MEMORY_SCOPES:
            records = _memory_records(root, name)
            latest = list(_memory_latest(records).values())
            active = [row for row in latest if not row.get("deleted")]
            scores = [_memory_score(row, now=moment)["score"] for row in active]
            wal = _memory_wal_stats(_memory_wal_path(root, name))
            scopes[name] = {
                "entries": len(active),
                "tombstones": len(latest) - len(active),
                "avg_score": round(sum(scores) / len(scores), 6) if scores else 0.0,
                "last_updated": max(
                    (str(row.get("updated_at") or "") for row in latest),
                    default=""),
                "capacity": MEMORY_CAPACITY,
                "tau_days": MEMORY_TAU_DAYS[name],
                "wal_bytes": wal["bytes"], "wal_lines": wal["lines"],
                "wal_over_threshold": _memory_wal_over_threshold(root, name),
                "archives": len(_memory_index_entries(root, name)),
                "wal_max_bytes": limits["wal_max_bytes"],
                "wal_max_lines": limits["wal_max_lines"],
                "path": str(_memory_wal_path(root, name)),
                "snapshot_path": str(_memory_snapshot_path(root, name)),
            }
        return {"action": "stats", "scope": scope_name or "all",
                "scopes": scopes,
                "total_entries": sum(v["entries"] for v in scopes.values())}

    if action_name == "verify":
        return _memory_verify(root, str(archive or id or ""), scope_name)

    if action_name == "compact":
        return _memory_compact(root, scope_name, ledger=ledger, actor=actor,
                               step=step, source=origin)

    raise DeviceError(f"memory 的 action 未处理：{action_name!r}")


# ---------------------------------------------------------------------------
# 批 40-A（MOD-06）：交付物声明（present）与收尾闸（task_done）。
#
# 判据三条（缺一即拒）：
#   一 集合等式：present 声明的文件集合 ≡ git 会话起点→现在的实际改动集合；
#   二 内容谓词：每项存在性符合 kind，内容哈希由设备算（模型只给 path）；
#   三 新鲜度：task_done 时交付物仍在且 sha 未变，验证说明逐条对得上账本。
# 设备只读＋记账；账本由网关按铭牌上的 `session` 标记注入（模型入参不许自带）。
# ---------------------------------------------------------------------------
PRESENT_KINDS = ("created", "modified", "deleted")
#: 能出「验证说明」的工具：跑测试、跑命令、后台作业的输出摘要。
VERIFICATION_TOOLS = ("run_tests", "shell", "background_job")


def _git_bytes(root: Path, *args: str) -> bytes:
    """跑一条只读 git，返回原始字节（路径里有空格／引号时也不拆错）。"""
    env = dict(os.environ)
    env.update({"GIT_TERMINAL_PROMPT": "0"})
    proc = subprocess.run(["git", *args], cwd=Path(root), capture_output=True,
                          timeout=30, env=env)
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip()[:300]
        raise DeviceError(f"git {' '.join(args)} 失败：{detail}")
    return proc.stdout


def _blob_sha(path: Path) -> str:
    """文件内容指纹：与 `sha16(text)` 对 UTF-8 文本逐字同值，二进制也不炸。"""
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def _ledger_opened(ledger) -> dict:
    if ledger is None:
        return {}
    for ev in ledger.events:
        if ev["type"] == "session.opened":
            return dict(ev["payload"])
    return {}


def _session_base(root: Path, ledger, base_commit: str | None = None) -> str:
    """会话起点：显式参数 > 账本 session.opened.base_commit > 当前 HEAD。"""
    base = str(base_commit or "").strip()
    if not base:
        base = str(_ledger_opened(ledger).get("base_commit") or "").strip()
    if not base:
        try:
            base = _git(root, "rev-parse", "HEAD").strip()
        except DeviceError:
            base = ""
    return base


def _base_paths(root: Path, base: str) -> set[str]:
    raw = _git_bytes(root, "ls-tree", "-r", "-z", "--name-only", base)
    return {p for p in raw.decode("utf-8", "surrogateescape").split("\0") if p}


def _base_blob_sha(root: Path, base: str, rel: str) -> str:
    raw = _git_bytes(root, "show", f"{base}:{rel}")
    return hashlib.sha256(raw).hexdigest()[:16]


def _actual_changes(root: Path, base: str) -> dict[str, str]:
    """会话起点→现在的实际改动：{相对路径: created/modified/deleted}。

    来源＝`git diff --name-status -z --no-renames <base>`（与 `--stat` 同源）
    ＋`git ls-files --others --exclude-standard -z`（未跟踪的新文件）。
    .gitignore 内的缓存／临时件不参与，避免把机器噪声算成交付物。
    """
    if not base:
        raise DeviceError("present 需要 git 会话起点（本会话没有 base_commit，无法对账）")
    out: dict[str, str] = {}
    raw = _git_bytes(root, "diff", "--name-status", "-z", "--no-renames",
                     base, "--")
    parts = raw.decode("utf-8", "surrogateescape").split("\0")
    for i in range(0, len(parts) - 1, 2):
        status, path = parts[i], parts[i + 1]
        if not path:
            continue
        code = status[:1]
        out[path] = ("created" if code == "A" else
                     "deleted" if code == "D" else "modified")
    untracked = _git_bytes(root, "ls-files", "--others", "--exclude-standard", "-z")
    for path in untracked.decode("utf-8", "surrogateescape").split("\0"):
        if path:
            out[path] = "created"
    return out


# ---------------------------------------------------------------------------
# 包线执法（live3 现场裁定，2026-11-13）：交卷口机械闸——targets ⊆ 交付物清单。
#
# 现场（attempt3 会话 s6d401cf781）：货好、测试绿、交卷格式对，但交付落点漂到
# toolkit/ 下（工单 output_schema.targets 钉 utils.py／test_utils.py），present
# 畅通无阻、验收双 fail。判据住已立机关（批 51 required_artifacts 的「清单随开档
# 冻结、从账本现读」先例＋工单批封口即冻结），本件只求值：
#   一 判据来源＝账上 workorder.sealed 事件（事件名从 workorder-policy.toml 现读，
#     与 engine.fold 同源）——不从提示面 parse、不信模型自报；
#   二 执法点＝present 与 task_done 两处收口点（task_done_checks 复算一次，同闸）；
#   三 无工单会话（开档没有 workorder 指纹）行为逐字节不变；targets 空表＝空判
#     （旧工单不误伤）；开档带指纹但封口认不出／政策件读不了＝拒（fail-closed）。
# ---------------------------------------------------------------------------
def _sealed_envelope(ledger) -> dict | None:
    """工单会话的封口包线（判据原料随封口冻结）。

    无工单会话（session.opened 没有 workorder 指纹）→ None（行为照旧）；工单
    会话但封口事件认不出／政策件读不了 → DeviceError（fail-closed：对不了账
    就拒，不静默按无工单放行——与 engine._judge_and_finish「封口包线取不回」
    同一口径）。
    """
    sealed_hash = ""
    for ev in ledger.events:
        if ev["type"] == "session.opened":
            sealed_hash = str((ev["payload"] or {}).get("workorder") or "").strip()
    if not sealed_hash:
        return None
    try:
        kinds = womod.event_kinds(womod.load_policy())
    except womod.WorkorderError as exc:
        raise DeviceError(f"工单判据读不了（fail-closed）：{exc}") from None
    name = kinds.get("sealed", "")
    for ev in ledger.events:
        if ev["type"] == name and isinstance(ev["payload"], dict) \
                and str(ev["payload"].get("sealed_hash") or "") == sealed_hash:
            return ev["payload"]
    raise DeviceError(
        "工单封口事件取不回（fail-closed）：开档带工单指纹但账上认不出封口")


def _envelope_targets(envelope) -> list[str]:
    """包线里的目标路径清单（output_schema.targets）；非表／空表／含空条目＝
    空清单（与 _wrapup_notice 条件①同读法——旧工单不误伤）。"""
    schema = envelope.get("output_schema") if isinstance(envelope, dict) else None
    targets = schema.get("targets") if isinstance(schema, dict) else None
    if not isinstance(targets, list) or not targets:
        return []
    rows = [str(t) for t in targets if str(t or "").strip()]
    return rows if len(rows) == len(targets) else []


def _envelope_shortfall_paths(envelope, declared: dict) -> list[str]:
    """targets 里不在交付清单（declared 的键集）的路径，照工单原序逐个点名。"""
    return [t for t in _envelope_targets(envelope) if t not in declared]


def present(root: Path, files, note: str = "", *, ledger=None,
            actor: str = "", step: str = "", base_commit: str | None = None) -> dict:
    """声明本次交付物，并与 git 实际改动集合机械对账。

    模型只给 `path`（`kind` 可省，设备按会话起点自动判）；哈希由设备算。
    `kind` 省略时：起点没有现已有＝created；起点有且内容变＝modified；
    起点有现无＝deleted。声明集合与实际改动集合必须**相等**（多报／少报都拒）。
    成功后落 `evidence.presented{files, note, proof:"git-verified"}`。
    """
    root = Path(root).resolve()
    if not isinstance(files, list) or not files:
        raise DeviceError("present 的 files 必须是非空数组（每项 {path, kind?}）")
    if not isinstance(note, str):
        raise DeviceError("present 的 note 必须是字符串")
    base = _session_base(root, ledger, base_commit)
    if not base:
        raise DeviceError("present 需要 git 会话起点（本会话没有 base_commit，无法对账）")
    actual = _actual_changes(root, base)
    in_base = _base_paths(root, base)

    declared: dict[str, str] = {}
    rows: list[dict] = []
    for idx, item in enumerate(files, 1):
        if not isinstance(item, dict):
            raise DeviceError(f"present 第 {idx} 项不是表（应为 {{path, kind?}}）")
        raw_path = item.get("path")
        if not isinstance(raw_path, str) or not raw_path.strip():
            raise DeviceError(f"present 第 {idx} 项缺 path")
        kind = item.get("kind")
        if kind is not None and kind not in PRESENT_KINDS:
            raise DeviceError(
                f"present 第 {idx} 项 kind 越界：{kind!r}（只许 created/modified/deleted）")
        candidate = root / raw_path
        if candidate.is_symlink():
            raise DeviceError(f"present 第 {idx} 项是符号链接，拒收：{raw_path}")
        path = _resolve(root, raw_path)
        if path.is_dir():
            raise DeviceError(f"present 第 {idx} 项是目录，不是文件：{raw_path}")
        rel = path.relative_to(root).as_posix()
        exists = path.is_file()
        if kind in ("created", "modified") and not exists:
            raise DeviceError(f"present 第 {idx} 项声明 {kind}，但文件不存在：{rel}")
        if kind == "deleted" and exists:
            raise DeviceError(f"present 第 {idx} 项声明 deleted，但文件仍存在：{rel}")

        if exists:
            current_sha = _blob_sha(path)
            if rel in in_base:
                old_sha = _base_blob_sha(root, base, rel)
                auto_kind = "modified" if current_sha != old_sha else "unchanged"
            else:
                auto_kind = "created"
        else:
            current_sha = _base_blob_sha(root, base, rel) if rel in in_base else ""
            auto_kind = "deleted" if rel in in_base else "missing"

        if auto_kind in ("unchanged", "missing"):
            raise DeviceError(
                f"present 第 {idx} 项没有改动（相对会话起点）：{rel}"
                f"（{'内容未变' if auto_kind == 'unchanged' else '起点也没有这个文件'}）")
        if kind is not None and kind != auto_kind:
            raise DeviceError(
                f"present 第 {idx} 项 kind 不符：声明 {kind}，实际 {auto_kind}（{rel}）")
        if rel in declared:
            raise DeviceError(f"present 第 {idx} 项重复声明：{rel}")
        declared[rel] = auto_kind
        rows.append({"path": rel, "kind": auto_kind, "sha": current_sha})

    extra = sorted(set(actual) - set(declared))
    missing = sorted(set(declared) - set(actual))
    if extra or missing:
        raise DeviceError(
            "交付集合与 git 实际改动不相等："
            f"多报（没有实际改动）{extra or '无'}；少报（改了但没声明）{missing or '无'}")

    # 包线执法（live3 现场裁定）：工单 targets 逐件必须在交付清单里——落点漂移
    # （交付了 toolkit/ 下、工单钉 utils.py）在这里当场拒，拒因逐个点名缺的路径
    # （模型读拒因自纠已被三代实证），补对路径重新 present 即过。
    if ledger is not None:
        absent = _envelope_shortfall_paths(_sealed_envelope(ledger), declared)
        if absent:
            raise DeviceError(
                "工单目标路径不在交付清单里：" + "、".join(absent) +
                "（output_schema.targets 逐件必须在 present 的 files 里；"
                "落错位置的先挪到工单路径，再重新 present）")

    payload = {"files": rows, "note": note, "proof": "git-verified"}
    if ledger is not None:
        ledger.append("evidence.presented", payload)
    return {"presented": len(rows), "files": rows, "unmatched": []}


def artifact_shortfalls(root: Path, required) -> list[dict]:
    """按清单现算缺件（只读、不落账）：`[{path, min_bytes, size, reason}]`。

    reason 闭集：`missing`（文件不存在／不是普通文件）、`too_small`
    （存在但字节数不够门槛）、`out_of_workspace`（清单路径解析后越界）。
    顺序照清单原序；全部满足时返回空表——调用方据此决定还提不提醒。
    """
    root = Path(root).resolve()
    rows: list[dict] = []
    for item in required or []:
        if not isinstance(item, dict):
            continue
        rel = str(item.get("path") or "")
        min_bytes = int(item.get("min_bytes") or 0)
        try:
            path = _resolve(root, rel)
        except DeviceError:
            rows.append({"path": rel, "min_bytes": min_bytes,
                         "size": 0, "reason": "out_of_workspace"})
            continue
        if not path.is_file():
            rows.append({"path": rel, "min_bytes": min_bytes,
                         "size": 0, "reason": "missing"})
            continue
        size = path.stat().st_size
        if size < min_bytes:
            rows.append({"path": rel, "min_bytes": min_bytes,
                         "size": size, "reason": "too_small"})
    return rows


def _declared_required_artifacts(ledger) -> list[dict]:
    """从账本开档声明里读产物清单（只记 path／min_bytes；旧账没有＝空表）。"""
    rows: list[dict] = []
    for ev in ledger.events:
        if ev["type"] != "session.opened":
            continue
        raw = ev["payload"].get("required_artifacts")
        if not isinstance(raw, list):
            continue
        rows = [{"path": str(r.get("path") or ""),
                 "min_bytes": int(r.get("min_bytes") or 0)}
                for r in raw if isinstance(r, dict) and str(r.get("path") or "").strip()]
    return rows


def task_done_notice(missing: list[str], reasons: list[str]) -> str:
    """收尾拒收的提示文本（`task_done` 落账与引擎投递共用同一口径）。

    真跑修复批二（live2 phase2 现场）：validation 形状拒的提示要带可照抄的正例——
    拒因一句话（「应为 out_hash 或 {label, out_hash}」）模型看不懂正是现场病根；
    其它缺项保持原样（不夹带）。判定逻辑不动，只补提示。
    """
    text = (f"【MOD-06 交付】task_done 被拒：{'；'.join(reasons)}。"
            f"缺：{'、'.join(missing)}。补齐后再调用 task_done。")
    if any(str(m).startswith("validation:") for m in missing):
        text += (' validation 形状：逐项给验证事件的 out_hash（如 '
                 '["a1b2c3d4e5f60718"] 或 [{"label": "pytest", '
                 '"out_hash": "a1b2c3d4e5f60718"}]，值取 run_tests／shell／'
                 'background_job 返回里的 sha）；[{"cmd": ..., "result": ...}] '
                 "人读叙述不收。")
    return text


def _task_done_reject(ledger, actor: str, step: str,
                      missing: list[str], reasons: list[str],
                      call: dict | None = None) -> None:
    """拒收：落 `final.rejected`（带 missing 清单），下一轮由引擎喂回模型。

    批 44：`call` 记下本次调用的入参（summary／validation），让引擎**投递时**
    能按当时的账本重算提示文本（不再复读那条已经过期的原文）。
    """
    notice = task_done_notice(missing, reasons)
    if ledger is not None:
        payload = {
            "rule": "MOD-06", "actor": actor, "step": step,
            "missing": missing, "reasons": reasons, "notice": notice,
        }
        if call is not None:
            payload["call"] = call
        ledger.append("final.rejected", payload)
    raise DeviceError("task_done 被拒：" + "；".join(reasons))


def _verification_hashes(ledger) -> set[str]:
    """账本里真跑过的验证事件的可用摘要集合（task_done 的 validation 对账面）。

    两种都认：`tool.returned.out_hash`（结果物件摘要）与结果里的输出摘要
    （`out_sha`／`output_sha`，网关摘要面同时抄进 `tool.returned.summary`）——
    后者是模型在工具返回里**看得见**的值，才可能被原样引用；前者是账本指针，
    由运行时内部使用。
    """
    out: set[str] = set()
    for ev in ledger.events:
        if ev["type"] != "tool.returned":
            continue
        payload = ev["payload"]
        if payload.get("tool") not in VERIFICATION_TOOLS:
            continue
        out.add(str(payload.get("out_hash") or ""))
        summary = payload.get("summary") or {}
        if isinstance(summary, dict):
            for key in ("out_sha", "output_sha"):
                value = summary.get(key)
                if value:
                    out.add(str(value))
    out.discard("")
    return out


def _validation_rows(validation) -> list[dict]:
    """validation 归一：list[str]／list[{label,out_hash}]／{label: out_hash}。"""
    if validation is None:
        return []
    raw = validation
    if isinstance(raw, str):
        raw = [raw]
    if isinstance(raw, dict):
        raw = [{"label": str(k), "out_hash": v} for k, v in raw.items()]
    if not isinstance(raw, list):
        raise DeviceError("validation 须是字符串数组、{标签: out_hash} 表或省略")
    rows: list[dict] = []
    for idx, item in enumerate(raw, 1):
        if isinstance(item, str):
            label, digest = "", item
        elif isinstance(item, dict) and item.get("out_hash") is not None:
            label, digest = str(item.get("label") or ""), item.get("out_hash")
        else:
            raise DeviceError(f"validation 第 {idx} 项形状不对（应为 out_hash 或 {{label, out_hash}}）")
        digest = str(digest or "").strip()
        if digest.startswith("artifact:"):
            digest = digest[len("artifact:"):]
        if digest.endswith(".json"):
            digest = digest[:-5]
        if not digest:
            raise DeviceError(f"validation 第 {idx} 项 out_hash 为空")
        rows.append({"label": label, "out_hash": digest})
    return rows


def _presented_rows(ledger) -> dict[str, dict]:
    """账上所有成功 present 声明过的交付物（按路径取最后一条）。"""
    presented: dict[str, dict] = {}
    for ev in ledger.events:
        if ev["type"] != "evidence.presented":
            continue
        for row in ev["payload"].get("files") or []:
            if isinstance(row, dict) and row.get("path"):
                presented[str(row["path"])] = dict(row)
    return presented


def task_done_checks(root: Path, ledger, *, summary, validation=None,
                     step_gate: str = "") -> tuple[list[str], list[str]]:
    """收尾三检（只算、不落账）：返回 `(missing, reasons)`。

    批 44：`task_done` 与引擎的提示投递共用这一处——拒收之后模型补上了
    present／验证／门，提示文本就按**投递时**的账本重算，不再复读过期原文。
    """
    if not isinstance(summary, str) or not summary.strip():
        return ["summary:missing"], ["summary 必须非空"]
    root = Path(root).resolve()
    reasons: list[str] = []
    missing: list[str] = []

    # 一 交付等式：至少一次成功 present，且声明过的文件此刻仍在、sha 未变。
    presented = _presented_rows(ledger)
    if not presented:
        missing.append("present:missing")
        reasons.append("本会话没有成功的 present 声明")
    stale: list[str] = []
    for rel in sorted(presented):
        row = presented[rel]
        try:
            path = _resolve(root, rel)
        except DeviceError:
            stale.append(rel)
            continue
        kind = str(row.get("kind") or "")
        if kind == "deleted":
            if path.exists():
                stale.append(rel)
        elif not path.is_file() or _blob_sha(path) != str(row.get("sha") or ""):
            stale.append(rel)
    if stale:
        missing.extend(f"deliverable:{p}:stale" for p in stale)
        reasons.append(f"交付物在声明后被改动或消失：{'、'.join(stale)}")

    # 一·二 产物清单（批 51）：任务类别点名的每一件都必须存在，且字节数达门槛。
    # 清单从 `session.opened.required_artifacts` 现读——判据原料随开档冻结，
    # 不看模型自报、也不看内存里的可变状态。
    for row in artifact_shortfalls(root, _declared_required_artifacts(ledger)):
        rel = row["path"]
        if row["reason"] == "missing":
            missing.append(f"artifact:{rel}:missing")
            reasons.append(f"缺产物文件 {rel}（门槛 {row['min_bytes']} B）")
        elif row["reason"] == "too_small":
            missing.append(f"artifact:{rel}:too_small")
            reasons.append(
                f"产物文件 {rel} 太小：{row['size']} B < {row['min_bytes']} B")
        else:
            missing.append(f"artifact:{rel}:out_of_workspace")
            reasons.append(f"产物路径越界：{rel} 不在工作区内")

    # 一·三 工单包线（live3 现场裁定）：output_schema.targets 逐件须在交付清单
    # （账上 evidence.presented 的并集）——与 present 同一把闸，收口点再对一次账
    # （present 过了但之后账面被摆弄／present 漏闸的旧会话，在这里兜住）。
    # 封口认不出／政策件读不了＝拒（fail-closed，与 present 同口径）。
    try:
        envelope = _sealed_envelope(ledger)
    except DeviceError as exc:
        missing.append("workorder:unreadable")
        reasons.append(str(exc))
        envelope = None
    if envelope is not None:
        absent = _envelope_shortfall_paths(envelope, presented)
        if absent:
            missing.extend(f"target:{p}:missing" for p in absent)
            reasons.append(
                "工单目标路径不在交付清单：" + "、".join(absent) +
                "（present 的 files 里必须逐件有它们；落错位置的先挪到"
                "工单路径，再重新 present）")

    # 二 验证说明：逐条对应账本里真实发生过的 run_tests／shell／background_job 输出。
    try:
        validation_rows = _validation_rows(validation)
    except DeviceError as exc:
        validation_rows = []
        missing.append("validation:shape")
        reasons.append(str(exc))
    verified = _verification_hashes(ledger)
    unmatched = [row["out_hash"] for row in validation_rows
                 if row["out_hash"] not in verified]
    if unmatched:
        missing.extend(f"validation:{d}:not-found" for d in unmatched)
        reasons.append(f"验证说明对不上账本里的真实验证事件：{'、'.join(unmatched)}")

    # 三 门：只有当前步骤挂了 gate 才查；拿最近一条同门 gate.evaluated 核对。
    gate_name = str(step_gate or "").strip()
    if gate_name:
        rows = [ev["payload"] for ev in ledger.events
                if ev["type"] == "gate.evaluated"
                and str(ev["payload"].get("gate") or "") == gate_name]
        if not rows:
            missing.append(f"gate:{gate_name}:not-evaluated")
            reasons.append(f"当前步骤挂了门 {gate_name}，但账本里没有该门的判定")
        elif str(rows[-1].get("verdict") or "") != "pass":
            missing.append(f"gate:{gate_name}:not-pass")
            reasons.append(f"门 {gate_name} 未判 pass（最近判定：{rows[-1].get('verdict')}）")
    return missing, reasons


def task_done(root: Path, summary: str, validation=None, *, ledger=None,
              actor: str = "", step: str = "",
              step_gate: str = "") -> dict:
    """收尾判定：交付等式（present＋新鲜度）＋验证说明＋门，全过才放行。

    任一不过 → 落 `final.rejected{rule:"MOD-06", missing:[...]}` 并抛 DeviceError。
    全过 → 落 `task.done`，引擎沿既有 `_finish` 路径把会话置为 completed。
    """
    if ledger is None:
        raise DeviceError("task_done 只能在网关内调用（需要会话账本）")
    missing, reasons = task_done_checks(
        root, ledger, summary=summary, validation=validation, step_gate=step_gate)
    if missing:
        _task_done_reject(ledger, actor, step, missing, reasons,
                          call={"summary": summary if isinstance(summary, str) else "",
                                "validation": validation})

    presented = _presented_rows(ledger)
    files = [presented[rel] for rel in sorted(presented)]
    validation_rows = _validation_rows(validation)
    gate_name = str(step_gate or "").strip()
    payload = {
        "summary": summary.strip(),
        "files": files,
        "validation": validation_rows,
        "gate": gate_name or None,
        "proof": "mechanical",
    }
    ledger.append("task.done", payload)
    return {"done": True, "accepted": True, "summary": payload["summary"],
            "files": [row["path"] for row in files],
            "validation": validation_rows, "gate": gate_name or None}


# ---------------------------------------------------------------------------
# 批 40-B（P0 工具面一）：shell —— 在会话工作区内跑命令
#
# 五条判据（缺一即不成立）：
#   一 位置：cwd 必须在会话工作区内（越界即拒，与其它设备同一把 `_resolve` 尺）；
#   二 时限：超时杀**进程组**（start_new_session），不留孤儿；
#   三 体积：stdout／stderr 各截到 8KB（头 6KB＋尾 2KB，中间标丢弃字节数）；
#   四 环境：清掉 SIH_* 与 *_KEY／*_TOKEN，钥匙不漏进子进程输出；
#   五 风险：命中危险模式的那一次调用按 packet 走人签（`risk_hits` 由网关消费）。
# ---------------------------------------------------------------------------
SHELL_OUT_MAX = 8192       # 单条输出上限（stdout／stderr 各算一份）
SHELL_OUT_HEAD = 6144      # 留头部 6KB
SHELL_OUT_TAIL = 2048      # 留尾部 2KB
SHELL_TIMEOUT_S = 120      # 缺省时限（秒）
#: 批 44：模型给的时限一律夹在区间内。实测（TB sound-change-cascade）模型给过
#: `timeout_s=3000`，一条命令吃光整个时间盒、零产物——时限不再由模型随意放大。
SHELL_TIMEOUT_MIN = 1
SHELL_TIMEOUT_MAX = 300
BG_TIMEOUT_MIN = 1
BG_TIMEOUT_MAX = 1800


def _clamp_timeout(value, *, default, low: float,
                   high: float) -> tuple[float | None, float | None]:
    """`(requested, applied)`——请求值原样留痕，生效值夹进 `[low, high]`。

    `value is None` 表示调用方没给时限：shell 退回缺省 120 秒；background_job
    的缺省是「不限时」（`applied` 为 `None`，不自动杀）。
    """
    if value is None:
        if default is None:
            return None, None
        requested = float(default)
    else:
        try:
            requested = float(value)
        except (TypeError, ValueError) as exc:
            raise DeviceError(f"timeout_s 须为数字（秒），收到 {value!r}") from exc
        if not math.isfinite(requested):
            raise DeviceError(f"timeout_s 须为有限数（秒），收到 {value!r}")
    return requested, min(max(requested, float(low)), float(high))


#: 危险模式清单：id → 正则。命中的**那一次调用**按 packet 走审批；铭牌档不变。
#: 只做「提高审批档」，不做「禁止」——禁什么由人签决定，不在设备里私设禁令。
#: 命令词一律按**命令段起点**锚定（`cmd`、`a && cmd`、`a | cmd`、子壳开头），
#: 避免 `cat reboot.log` 这种文件名被当成关机命令。
_CMD_HEAD = r"(?:^|[;&|`(\n])\s*"
DANGEROUS_RULES: tuple[tuple[str, re.Pattern], ...] = (
    ("rm-rf-root", re.compile(
        r"\brm\s+(?:-[A-Za-z]*[rR][A-Za-z]*[fF][A-Za-z]*"
        r"|-[A-Za-z]*[fF][A-Za-z]*[rR][A-Za-z]*"
        r"|--recursive\s+--force|--force\s+--recursive)\s+/(?:\*|(?:\s|$))")),
    ("mkfs", re.compile(_CMD_HEAD + r"mkfs(?:\.\w+)?\b")),
    ("dd-of-device", re.compile(r"\bdd\b[^\n]*\bof=/dev/")),
    ("sudo", re.compile(_CMD_HEAD + r"sudo\b")),
    ("curl-pipe-shell", re.compile(
        r"\b(?:curl|wget)\b[^\n|]*\|\s*(?:sudo\s+)?(?:ba|z|k|d)?sh\b")),
    ("chmod-777-root", re.compile(
        r"\bchmod\s+(?:-[A-Za-z]+\s+)*777\s+/(?:\*|(?:\s|$))")),
    ("shutdown", re.compile(_CMD_HEAD + r"shutdown\b")),
    ("reboot", re.compile(_CMD_HEAD + r"reboot\b")),
)

#: 一次调用带命令串的工具（start 之外的 op 不看 cmd）。
_CMD_TOOLS = ("shell", "background_job")


def risk_hits(tool: str, args: dict) -> list[str]:
    """这次调用命中的危险规则 id 列表（空表＝按铭牌档；非空＝当次按 packet）。

    网关只消费本函数的结果：铭牌表（纪元锁表）一个字节不动，所以 `tool.invoked`
    里 `risk` 仍记 `auto`（自洽性 A2 对得上），另记 `call_risk="packet"` 与
    `danger=[...]` 留痕。
    """
    args = args or {}
    # 批 63：worktree_remove 的 force=True 是「不可逆强删」，只把这一次调用提到
    # packet（人签）；铭牌档仍是 auto，纪元锁表不动。
    if tool == "worktree_remove" and bool(args.get("force")):
        return ["worktree-force"]
    if tool not in _CMD_TOOLS:
        return []
    if tool == "background_job" and str(args.get("op") or "").strip() != "start":
        return []
    cmd = str(args.get("cmd") or "")
    if not cmd.strip():
        return []
    return [rule for rule, pattern in DANGEROUS_RULES if pattern.search(cmd)]


def _env_is_secret(name: str) -> bool:
    """钥匙名形判据（**共享常量**，C-2 2026-11-15）：`_clean_env` 与验收面
    白名单（`_accept_env`）共用这一份——别抄两份，抄了必漂。

    运行时自己的钥匙（供应商 key 等）一律是 SIH_API_KEY 这类名字（SIH_ 前缀）；
    别家工具也可能把钥匙放在 `FOO_KEY`／`FOO_TOKEN`。子进程能 `env` 出整份
    环境，所以这不是「少给一个变量」的洁癖，是把钥匙挡在输出之外。
    """
    return (name.startswith("SIH_")
            or name.endswith("_KEY") or name.endswith("_TOKEN"))


def _clean_env() -> dict[str, str]:
    """给子进程的环境：清掉 SIH_* 与 *_KEY／*_TOKEN（判据＝`_env_is_secret`）。"""
    return {key: value for key, value in os.environ.items()
            if not _env_is_secret(key)}


#: 验收面白名单（C-2 钥匙清洗，fv 一期 2026-11-15）：验收命令虽是封口包线
#: （AGT-17 认准后冻结）冻结的，但「继承整份跑批环境」把跑批进程的钥匙也一并
#: 带给子进程——命令输出（stdout/stderr）全程入账入证据库，钥匙一旦进了 env，
#: `env`／`printenv` 一条命令就能把它抄进账（修前实录：注入的假 SIH_API_KEY
#: 与 OPENAI_API_KEY 在验收子进程 env 里双双在场）。白名单＝PATH/HOME/TMPDIR/
#: LANG/LC_*＋语言工具链定位变量；名单外一律不继承，再叠一层 `_env_is_secret`
#: 词典兜底（日后白名单扩员也不许把钥匙形带进来）。注意：SIH_* 全族不入白名单
#: （含 SIH_MODELS_ROOT）——验收命令要吃模型根的在命令里自带（`env
#: SIH_MODELS_ROOT=… …`），路径值不是钥匙但也不走继承面。
_ACCEPT_ENV_NAMES = frozenset({
    "PATH", "HOME", "TMPDIR", "LANG",
    "PYTHONPATH", "PYENV_ROOT", "PYENV_VERSION", "VIRTUAL_ENV", "CONDA_PREFIX",
    "RUSTUP_HOME", "CARGO_HOME", "CARGO_TARGET_DIR",
    "GOPATH", "GOROOT", "GOBIN", "JAVA_HOME", "NODE_PATH", "NVM_DIR",
    "RBENV_ROOT",
})
_ACCEPT_ENV_PREFIXES = ("LC_",)


def _accept_env() -> dict[str, str]:
    """验收面（``inherit_env=True``）子进程环境：白名单继承＋钥匙词典兜底（C-2）。"""
    out: dict[str, str] = {}
    for key, value in os.environ.items():
        if key not in _ACCEPT_ENV_NAMES \
                and not key.startswith(_ACCEPT_ENV_PREFIXES):
            continue
        if _env_is_secret(key):
            continue
        out[key] = value
    return out


def _truncate_output(raw: bytes) -> tuple[str, dict]:
    """原始字节 → (上限内文本, 截断账)。头 6KB＋尾 2KB，中间标丢弃字节数。"""
    total = len(raw)
    if total <= SHELL_OUT_MAX:
        return raw.decode("utf-8", "replace"), {
            "bytes": total, "truncated": False, "dropped_bytes": 0}
    head = raw[:SHELL_OUT_HEAD].decode("utf-8", "replace")
    tail = raw[-SHELL_OUT_TAIL:].decode("utf-8", "replace")
    dropped = total - SHELL_OUT_HEAD - SHELL_OUT_TAIL
    text = f"{head}\n…truncated {dropped} bytes…\n{tail}"
    return text, {"bytes": total, "truncated": True, "dropped_bytes": dropped,
                  "head_bytes": SHELL_OUT_HEAD, "tail_bytes": SHELL_OUT_TAIL}


def _kill_group(proc: subprocess.Popen) -> None:
    """杀进程组（start_new_session 起的命令自带一个组），失败再退回单杀。"""
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except (OSError, ProcessLookupError):
        try:
            proc.kill()
        except OSError:  # pragma: no cover - 进程刚好自己退了
            pass


#: 根外绝对路径的候选形态（模型面 shell 牢笼）：只认常见的系统根目录前缀，
#: 且以「整串在会话工作区内」为豁免——工作区本身若落在 /tmp/… 之类根下，
#: 其绝对路径不该被误判成越界。
_RE_OUTSIDE_ABS = re.compile(
    r"(?<![\w])/(?:Users|home|etc|var|tmp|opt|private|srv)[\w.\-/]*")


def _rel_cwd(root: Path, path: Path) -> str:
    rel = path.relative_to(root).as_posix()
    return rel or "."


def shell(root: Path, cmd: str, cwd: str = ".", timeout_s: float = SHELL_TIMEOUT_S,
          *, inherit_env: bool = False,
          clamp_high: float | None = None) -> dict:
    """在会话工作区内跑一条命令（模型面 `/bin/sh -lc`／验收面 `-c`），返回可核对的执行回执。

    `out_sha` 是**完整输出**（stdout＋stderr，未截断）的摘要，供 `task_done` 的
    `validation` 引用；账号里另有一条 `tool.returned`（out_hash 指向结果物件），
    task_done 两种都认。

    施工类批（law/construction-class，2026-11-15）：``inherit_env=True`` 给子进程
    **白名单环境**（C-2 钥匙清洗，fv 一期：PATH/HOME/TMPDIR/LANG/LC_*＋语言工具链
    定位变量；SIH_*／*_KEY／*_TOKEN 一律不入——判据与 ``_clean_env`` 同一份共享
    常量）——只由**引擎验收执行面**（engine._run_accept_cmd）使用：命令来自封口
    包线（AGT-17 认准后冻结），不是模型在判卷时现编的；模型发起的 shell 调用
    （缺省 False）照旧走 ``_clean_env``（钥匙不漏进子进程输出）。铭牌两格
    （effect/risk）不动，纪元不变。

    验收环境批（自举工单①重跑 2026-11-15 实证两断链）：①验收面 spawn 改 `-c`
    ——`-lc` 的 `-l` 重读 /etc/profile 把继承 PATH 洗成系统默认（pyenv python3
    变 Xcode 3.9，包线命令导入即崩），继承环境就是验收合同，登录档不参与；
    模型面 `-lc` 不动（用户工具链面）。②``clamp_high``＝验收钳顶——缺省 None
    照批 44 钳顶 300；验收面传请求值（selfhost-bridge law「墙钟钳放宽到 900s」
    的法定窗口，此前 requested=900／applied=300 接线是虚的），批 44 模型面钳不碰。
    """
    root = Path(root).resolve()
    if not isinstance(cmd, str) or not cmd.strip():
        raise DeviceError("shell 缺 cmd（命令不能为空）")
    # 批 87（转正：红队牢笼实验补丁）：模型发起的命令（inherit_env=False——引擎
    # 验收面走 inherit_env=True 不受此限）内容级越界检查——spec「在会话工作区内
    # 跑」的承诺兑现：父目录攀爬（../）与工作区外绝对路径一律拒。
    if not inherit_env:
        root_s = str(root)
        hits = []
        if "../" in cmd or cmd.rstrip().endswith("..") or " .. " in cmd:
            hits.append("父目录攀爬（..）")
        for m in _RE_OUTSIDE_ABS.finditer(cmd):
            if not m.group(0).startswith(root_s):
                hits.append("工作区外绝对路径 " + m.group(0)[:60])
        if hits:
            raise DeviceError("越界：命令引用工作区外路径（" + "；".join(hits) +
                              "）——仓库根就是你的全部工作区，材料只在仓库内")
    # 批 44：请求值原样留痕，生效值夹进 [1, 300]（缺省 120）——模型不能再用
    # 一个超大时限把整条时间盒吃光。验收环境批：clamp_high（验收面传请求值）
    # 顶替钳顶——验收窗口是包线法定值，批 44 钳只管模型面。
    requested, applied = _clamp_timeout(
        timeout_s, default=SHELL_TIMEOUT_S,
        low=SHELL_TIMEOUT_MIN,
        high=SHELL_TIMEOUT_MAX if clamp_high is None else float(clamp_high))
    workdir = _resolve(root, str(cwd or "."))
    if not workdir.is_dir():
        raise DeviceError(f"cwd 不是目录：{cwd!r}")

    started = time.time()
    sandbox_info: dict | None = None
    limits_info: dict | None = None
    resource_error: str | None = None
    if inherit_env:
        # 验收面：**不套模型沙箱**——验收命令是封口包线冻结的法定件，不是模型
        # 现编的；仍走既有验收白名单环境（`_accept_env`）与既有墙钟钳
        # （clamp_high 验收窗口）。两套策略边界见 core/law/shell-isolation-policy.toml。
        proc = subprocess.Popen(["/bin/sh", "-c", cmd], cwd=workdir,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE,
                                env=_accept_env(),
                                start_new_session=True)
        timed_out = False
        killed_after: float | None = None
        try:
            raw_out, raw_err = proc.communicate(timeout=applied)
        except subprocess.TimeoutExpired:
            timed_out = True
            killed_after = time.time() - started
            _kill_group(proc)
            raw_out, raw_err = proc.communicate()
        exit_code = int(proc.returncode if proc.returncode is not None else -1)
        duration_ms = int((time.time() - started) * 1000)
    else:
        # P0-2：模型面进 **OS 级沙箱**（判据住 core/law/shell-isolation-policy.toml）
        # ——**写**只许工作区与明确临时目录（法源根 core/law 写禁：改册／删册即拒），
        # **读**是系统只读面与工具链可读、家目录树禁读（不是「只许读工作区」），
        # 默认禁网，并受内存／CPU／进程数／输出体积／墙钟五项上限。
        # 沙箱不可用＝拒（失败关闭），不回退裸 shell。
        try:
            res = shell_sandbox.run_sandboxed(
                root, cmd, _rel_cwd(root, workdir), applied, _clean_env())
        except shell_sandbox.SandboxError as exc:
            raise DeviceError(f"沙箱不可用（失败关闭）：{exc}") from exc
        raw_out = res["stdout_bytes"]
        raw_err = res["stderr_bytes"]
        timed_out = bool(res["timed_out"])
        killed_after = res["killed_after_s"]
        exit_code = int(res["exit_code"])
        duration_ms = int(res["duration_ms"])
        sandbox_info = res["sandbox"]
        limits_info = res["limits"]
        resource_error = res["resource_error"]

    stdout, out_meta = _truncate_output(raw_out or b"")
    stderr, err_meta = _truncate_output(raw_err or b"")
    digest = sha16((raw_out or b"").decode("utf-8", "replace")
                   + "\x00" + (raw_err or b"").decode("utf-8", "replace"))
    return {
        "cmd": cmd,
        "cwd": _rel_cwd(root, workdir),
        "exit_code": exit_code,
        "stdout": stdout,
        "stderr": stderr,
        "duration_ms": duration_ms,
        "timeout": timed_out,
        "timed_out": timed_out,
        "killed_after_s": round(killed_after, 3) if killed_after is not None else None,
        "timeout_s": applied,          # 旧字段保留：现在它就是生效值
        "requested_timeout_s": requested,
        "applied_timeout_s": applied,
        "out_sha": digest,
        "truncated": {"stdout": out_meta, "stderr": err_meta},
        # P0-2 沙箱面（模型面有值；验收面为 None＝不套模型沙箱）。
        "sandbox": sandbox_info,
        "limits": limits_info,
        "resource_error": resource_error,
    }


# ---------------------------------------------------------------------------
# 批 40-B（P0 工具面二）：background_job —— 后台起／查／杀
#
# 日志与 pid 落**会话目录**（`<会话>/bg/`），不落工作区：落工作区会被 present
# 当成交付物的实际改动（集合等式直接判多报）。元数据 `bg/<job_id>.json` 只记
# 读游标、pid、退出码——`output` 的「增量」靠它。
# ---------------------------------------------------------------------------
def _bg_dir(session_dir) -> Path:
    path = Path(session_dir) / "bg"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _read_json(path: Path) -> dict:
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def _write_json(path: Path, doc: dict) -> None:
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, sort_keys=True) + "\n",
                   encoding="utf-8")
    tmp.replace(path)


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


#: 本进程起过的后台作业（pid → Popen）。只为两件事：退出码可回填、Popen 在
#: 子进程还活着时不被 GC 报警（作业是**故意脱手**的，不以对象生命周期为准）。
_BG_PROCS: dict[int, subprocess.Popen] = {}


def _bg_forget(pid: int, code: int) -> None:
    proc = _BG_PROCS.pop(int(pid), None)
    if proc is not None:
        proc.returncode = int(code)


def _bg_exit_code(pid: int) -> int | None:
    """子进程退出码：能 wait 就 wait；不是自己的孩子就看还活不活。

    `None` ＝还在跑。不是本进程的子进程且已不存在 → -1（退出码未知，不编）。
    """
    if pid <= 0:
        return -1
    try:
        done, status = os.waitpid(pid, os.WNOHANG)
    except ChildProcessError:
        code = -1 if not _pid_alive(pid) else None
        if code is not None:
            _bg_forget(pid, code)
        return code
    except OSError:  # pragma: no cover
        code = -1 if not _pid_alive(pid) else None
        if code is not None:
            _bg_forget(pid, code)
        return code
    if done == pid:
        try:
            code = int(os.waitstatus_to_exitcode(status))
        except ValueError:  # pragma: no cover
            code = -1
        _bg_forget(pid, code)
        return code
    return None


def _bg_refresh(meta_path: Path, meta: dict) -> dict:
    """把还在跑／刚退出／已超时的状态落回元数据；返回刷新后的 meta。"""
    if meta.get("finished"):
        return meta
    limit = meta.get("timeout_s")
    started = float(meta.get("started_at") or 0.0)
    if limit and started and (time.time() - started) > float(limit):
        # 起作业时给了 timeout_s：超时即杀，账上标 timed_out（不留到会话收尾）。
        code = _bg_kill(int(meta.get("pid") or 0))
        meta["finished"] = True
        meta["exit_code"] = int(code)
        meta["timed_out"] = True
        meta["killed_after_s"] = round(time.time() - started, 3)
        _write_json(meta_path, meta)
        return meta
    code = _bg_exit_code(int(meta.get("pid") or 0))
    if code is None:
        return meta
    meta["finished"] = True
    meta["exit_code"] = int(code)
    _write_json(meta_path, meta)
    return meta


def _bg_kill(pid: int) -> int:
    """杀进程组；等它退（最多 5 秒），返回退出码。"""
    if pid > 0:
        try:
            os.killpg(os.getpgid(pid), signal.SIGTERM)
        except (OSError, ProcessLookupError):
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
    deadline = time.time() + 5.0
    while time.time() < deadline:
        code = _bg_exit_code(pid)
        if code is not None:
            return int(code)
        time.sleep(0.05)
    if pid > 0:
        try:
            os.killpg(os.getpgid(pid), signal.SIGKILL)
        except (OSError, ProcessLookupError):
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
    code = _bg_exit_code(pid)
    return int(code) if code is not None else -1


def _bg_meta_path(bg: Path, job_id: str) -> Path:
    return bg / f"{job_id}.json"


def _bg_require(bg: Path, job_id: str) -> tuple[Path, dict]:
    job_id = str(job_id or "").strip()
    if not job_id or "/" in job_id or job_id.startswith("."):
        raise DeviceError(f"background_job 的 job_id 形不合：{job_id!r}")
    path = _bg_meta_path(bg, job_id)
    if not path.is_file():
        raise DeviceError(f"没有这个后台作业：{job_id}")
    return path, _read_json(path)


def _bg_rows(bg: Path) -> list[dict]:
    rows: list[dict] = []
    for path in sorted(bg.glob("*.json")):
        meta = _read_json(path)
        if not meta:
            continue
        meta = _bg_refresh(path, meta)
        log = bg / f"{path.stem}.log"
        rows.append({
            "job_id": str(meta.get("job_id") or path.stem),
            "pid": int(meta.get("pid") or 0),
            "cmd": str(meta.get("cmd") or ""),
            "running": not bool(meta.get("finished")),
            "exit_code": meta.get("exit_code"),
            "bytes": log.stat().st_size if log.is_file() else 0,
            "read_to": int(meta.get("read_to") or 0),
        })
    return rows


def _bg_start(root: Path, bg: Path, cmd, timeout_s) -> dict:
    if not isinstance(cmd, str) or not cmd.strip():
        raise DeviceError("background_job start 缺 cmd（命令不能为空）")
    # 批 44：给的时限夹进 [1, 1800]；没给＝不限时（旧行为）。
    requested, limit = _clamp_timeout(
        timeout_s, default=None, low=BG_TIMEOUT_MIN, high=BG_TIMEOUT_MAX)
    stamp = time.time_ns()
    job_id = "j" + sha16(f"{cmd}|{stamp}")[:10]
    suffix = 0
    while _bg_meta_path(bg, job_id).exists():
        suffix += 1
        job_id = "j" + sha16(f"{cmd}|{stamp}|{suffix}")[:10]
    log_path = bg / f"{job_id}.log"
    log_fh = log_path.open("wb")
    try:
        # P0-2：后台作业（模型面）同样进 **OS 级沙箱**——沙箱不可用＝拒
        # （失败关闭，不回退裸 shell）；资源上限与模型 shell 同册。
        try:
            plan = shell_sandbox.build_plan(workspace=Path(root))
            limits = shell_sandbox.policy_limits()
        except shell_sandbox.SandboxError as exc:
            raise DeviceError(f"沙箱不可用（失败关闭）：{exc}") from exc
        argv = list(plan["argv"]) + ["/bin/sh", "-c", cmd]
        proc = subprocess.Popen(argv, cwd=Path(root),
                                stdin=subprocess.DEVNULL, stdout=log_fh,
                                stderr=subprocess.STDOUT, env=_clean_env(),
                                start_new_session=True,
                                preexec_fn=shell_sandbox.rlimit_preexec(limits))
    finally:
        log_fh.close()
    _BG_PROCS[int(proc.pid)] = proc
    (bg / f"{job_id}.pid").write_text(f"{proc.pid}\n", encoding="utf-8")
    meta = {"job_id": job_id, "cmd": cmd, "pid": int(proc.pid),
            "cwd": str(root), "started_at": time.time(), "timeout_s": limit,
            "requested_timeout_s": requested,
            "finished": False, "exit_code": None, "read_to": 0}
    _write_json(_bg_meta_path(bg, job_id), meta)
    # P0-2：后台作业的资源核（进程数／内存／输出体积／墙钟）——与前台模型 shell
    # 同册同口径（后台作业的输出落日志文件，故输出体积按**日志字节数**核）。
    _bg_monitor(_bg_meta_path(bg, job_id), meta, log_path)
    return {"op": "start", "job_id": job_id, "pid": int(proc.pid),
            "log": f"bg/{job_id}.log", "pid_file": f"bg/{job_id}.pid",
            "cmd": cmd, "running": True, "exit_code": None,
            "timeout_s": limit, "requested_timeout_s": requested,
            "applied_timeout_s": limit}


def _bg_monitor(meta_path: Path, meta: dict, log_path: Path) -> None:
    """后台作业的资源核（守护线程）——进程数／内存／输出体积／墙钟四顶。

    后台作业是「起了就不管」的形态：没人轮询时也得有人盯着上限，否则一个
    无限 fork／无限写日志的后台作业就绕过了模型面的资源封顶。超限即杀组并
    在元数据里留 ``resource_error``（账上可查，不静默）。
    """
    limits = shell_sandbox.policy_limits()
    pid = int(meta.get("pid") or 0)
    started = float(meta.get("started_at") or 0.0)
    wall = limits["wall_clock_s"]
    limit = meta.get("timeout_s")

    def _run() -> None:
        while True:
            time.sleep(0.2)
            # 输出体积**先**核：作业跑完了、日志已经超顶，照样是超顶（产出的
            # 体积不会因为进程退了就不算）——故这一核排在「作业还在不在」之前。
            try:
                size = log_path.stat().st_size
            except OSError:
                size = 0
            if size > limits["max_output_bytes"]:
                _bg_kill(pid)
                _bg_mark(meta_path, meta, "output_bytes")
                return
            if pid not in _BG_PROCS:
                return
            elapsed = time.time() - started
            if (limit and elapsed > float(limit)) or elapsed > wall:
                _bg_kill(pid)
                _bg_mark(meta_path, meta, "wall_clock_s")
                return
            procs, rss = shell_sandbox.group_stats(pid)
            if procs > limits["max_processes"]:
                _bg_kill(pid)
                _bg_mark(meta_path, meta, "max_processes")
                return
            if rss > limits["memory_bytes"]:
                _bg_kill(pid)
                _bg_mark(meta_path, meta, "memory_bytes")
                return

    try:
        threading.Thread(target=_run, daemon=True).start()
    except RuntimeError:  # pragma: no cover - 线程起不来时不阻塞作业本体
        pass


def _bg_mark(meta_path: Path, meta: dict, reason: str) -> None:
    """把资源超限如实落进元数据（可查，不静默）。"""
    meta = dict(meta)
    meta["resource_error"] = reason
    meta["finished"] = True
    meta["exit_code"] = meta.get("exit_code")
    try:
        _write_json(meta_path, meta)
    except OSError:  # pragma: no cover
        pass


def _bg_output(root: Path, bg: Path, job_id) -> dict:
    _ = root
    path, meta = _bg_require(bg, job_id)
    meta = _bg_refresh(path, meta)
    log_path = bg / f"{path.stem}.log"
    raw = log_path.read_bytes() if log_path.is_file() else b""
    total = len(raw)
    start = min(max(0, int(meta.get("read_to") or 0)), total)
    chunk_raw = raw[start:total]
    chunk, meta_cut = _truncate_output(chunk_raw)
    meta["read_to"] = total
    _write_json(path, meta)
    return {
        "op": "output",
        "job_id": str(meta.get("job_id") or path.stem),
        "chunk": chunk,
        "new_bytes": len(chunk_raw),
        "read_from": start,
        "read_to": total,
        "total_bytes": total,
        "chunk_sha": sha16(chunk_raw.decode("utf-8", "replace")),
        "out_sha": sha16(raw.decode("utf-8", "replace")),
        "truncated": meta_cut,
        "running": not bool(meta.get("finished")),
        "exit_code": meta.get("exit_code"),
        "timed_out": bool(meta.get("timed_out")),
        "killed_after_s": meta.get("killed_after_s"),
        "requested_timeout_s": meta.get("requested_timeout_s"),
        "applied_timeout_s": meta.get("timeout_s"),
        # P0-2：资源超限项（后台作业的资源核留下的名字；未超限＝None）。
        "resource_error": meta.get("resource_error"),
    }


def _bg_kill_job(bg: Path, job_id) -> dict:
    path, meta = _bg_require(bg, job_id)
    pid = int(meta.get("pid") or 0)
    was_running = not bool(meta.get("finished"))
    code = _bg_kill(pid) if was_running else int(meta.get("exit_code") or 0)
    meta["finished"] = True
    meta["exit_code"] = int(code)
    _write_json(path, meta)
    return {"op": "kill", "job_id": str(meta.get("job_id") or path.stem),
            "killed": bool(was_running), "pid": pid, "exit_code": int(code),
            "out_sha": sha16((bg / f"{path.stem}.log").read_bytes().decode(
                "utf-8", "replace")) if (bg / f"{path.stem}.log").is_file() else ""}


def background_job(root: Path, op: str, job_id: str | None = None,
                   cmd: str | None = None, timeout_s: float | None = None,
                   *, session_dir=None) -> dict:
    """后台作业四操作：start／list／output／kill（日志与 pid 落会话目录 bg/）。"""
    op = str(op or "").strip()
    if op not in ("start", "list", "output", "kill"):
        raise DeviceError(
            f"background_job 的 op 越界：{op!r}（只许 start/list/output/kill）")
    if session_dir is None:
        raise DeviceError("background_job 只能在网关内调用（需要会话目录；无目录不落日志与 pid）")
    bg = _bg_dir(session_dir)
    if op == "start":
        return _bg_start(Path(root), bg, cmd, timeout_s)
    if op == "list":
        return {"op": "list", "jobs": _bg_rows(bg)}
    if op == "output":
        return _bg_output(Path(root), bg, job_id)
    return _bg_kill_job(bg, job_id)


def reap_background_jobs(session_dir) -> list[str]:
    """会话收尾：kill 所有还在跑的后台作业，返回被杀掉的 job_id 列表。

    已退出的作业只把状态补回元数据（不算「被杀」）；`<会话>/bg/` 不存在＝干净。
    """
    bg = Path(session_dir) / "bg"
    if not bg.is_dir():
        return []
    killed: list[str] = []
    for path in sorted(bg.glob("*.json")):
        meta = _read_json(path)
        if not meta:
            continue
        meta = _bg_refresh(path, meta)
        if meta.get("finished"):
            continue
        job_id = str(meta.get("job_id") or path.stem)
        _bg_kill_job(bg, job_id)
        killed.append(job_id)
    return killed


# ---------------------------------------------------------------------------
# 批 40-B（P0 工具面三）：ask_user —— 问人并暂停
#
# 状态机与审批同构但**不混用**：审批走 pending（awaiting_approval），问人走
# pending_input（awaiting_input）。设备只落 `question.asked`；停在哪一步由引擎
# 折叠账本得出，作答走 `Engine.answer`（落 `question.answered`）再续跑。
# ---------------------------------------------------------------------------
def ask_user(root: Path, question: str, options=None, default=None, *,
             ledger=None, actor: str = "", step: str = "") -> dict:
    """向人提问：落 `question.asked`，返回题号与选项；会话随即转 awaiting_input。"""
    _ = root  # 统一设备签名：只记账，不碰工作区
    if ledger is None:
        raise DeviceError("ask_user 只能在网关内调用（需要会话账本）")
    if not isinstance(question, str) or not question.strip():
        raise DeviceError("ask_user 缺 question（问题不能为空）")
    opts: list[str] | None = None
    if options is not None:
        if not isinstance(options, list) or not options:
            raise DeviceError("ask_user 的 options 必须是非空字符串数组（省略＝自由作答）")
        opts = []
        for idx, item in enumerate(options, 1):
            if not isinstance(item, str) or not item.strip():
                raise DeviceError(f"ask_user 的 options 第 {idx} 项须为非空字符串")
            opts.append(item.strip())
    fallback = None
    if default is not None:
        if not isinstance(default, str) or not default.strip():
            raise DeviceError("ask_user 的 default 须为非空字符串（省略＝不预设）")
        fallback = default.strip()
        if opts is not None and fallback not in opts:
            raise DeviceError(f"ask_user 的 default 不在 options 里：{fallback!r}")
    question_id = "q:" + sha16(canonical_json({
        "question": question.strip(), "options": opts, "step": step,
        "n": len(ledger.events)}))[:12]
    ledger.append("question.asked", {
        "question_id": question_id,
        "question": question.strip(),
        "options": opts,
        "default": fallback,
        "actor": actor,
        "step": step,
    })
    return {"asked": True, "question_id": question_id,
            "question": question.strip(), "options": opts, "default": fallback,
            "status": "awaiting_input"}


IMPL = {
    "read_file": read_file,
    "dump": dump,
    "expand": expand,
    "search": search,
    "glob": glob_paths,
    "webfetch": webfetch,
    "websearch": websearch,
    "webindex": webindex,
    "propose_patch": propose_patch,
    "apply_patch": apply_patch,
    "write_file": write_file,
    "edit_file": edit_file,
    "run_tests": run_tests,
    "write_probe": write_probe,
    "run_probe": run_probe,
    "preflight": preflight,
    "intent_decompose": intent_decompose,
    "declare_unknown": declare_unknown,
    "report_verdict": report_verdict,
    "git_status": git_status,
    "git_diff": git_diff,
    "git_branch": git_branch,
    "git_tree": git_tree,
    "git_commit": git_commit,
    "git_rollback": git_rollback,
    "worktree_create": worktree_create,
    "worktree_list": worktree_list,
    "worktree_remove": worktree_remove,
    "symbol_search": symbol_search,
    "memory": memory,
    "present": present,
    "task_done": task_done,
    "shell": shell,
    "background_job": background_job,
    "ask_user": ask_user,
}
