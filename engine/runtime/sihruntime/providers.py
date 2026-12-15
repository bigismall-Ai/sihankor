"""模型端口（provider）——代理的「大脑」可替换。

统一接口：complete(request) → response
  request  = {"agent","charter","task","turn","history","tools"}
             可选 `tool_specs`：外部工具表（OpenAI schema 数组），原样发出、
             不查白名单（批 29A）；不给就走内置白名单旧路径。
  response = {"action":"tool","tool","args","say","usage","unc"}
           | {"action":"final","text","verdict","usage","unc"}
  另带（真模型端口）：「dropped_history」「history_total」「history_kept」
           「reshaped」「renderer_version」——截断不静默，供账本落痕（CTX-03）。

本文件自带两个确定性的「剧本演员」（scripted-writer / scripted-verifier）：
不接网、不花钱、每次跑一样——用来演示和自测机制。
真模型走 openai-compatible 端口（OpenAI 兼容的 /chat/completions，DeepSeek／vLLM 都行）。

纪律：模型回复一律录进账本（model.responded 带 response_hash）。
所谓「重放」＝读录好的回复，不是重新问模型——LLM 本质不确定，别承诺做不到的事。
"""
from __future__ import annotations

import hashlib
import inspect
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

import desk_wake as _wake

from .directive import COLD_LINE_KEY, COLD_REF_KEY
from .renderpolicy import RenderPolicyError, load as load_render_policy
from .keybroker import BrokerError, KeyBroker

TOOL_SCHEMAS = {
    "read_file": {
        "description": "读工作目录里的文本文件；大文件请用 start/end 只读相关行（1 起始，end 含）",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "start": {"type": "integer", "description": "起始行（含）"},
                "end": {"type": "integer", "description": "结束行（含）"},
            },
            "required": ["path"],
        },
    },
    "dump": {
        "description": "一次取全文（整份文件，不给 start/end）。大文件会被压成指针卡，需用 expand 取回指定行段。",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "工作目录内的文件路径"},
            },
            "required": ["path"],
        },
    },
    "expand": {
        "description": "按行取回指针卡指向的原文（指针卡里有 pointer 与 total_lines）。大结果被压成指针时，用它取回需要的那几行。",
        "parameters": {
            "type": "object",
            "properties": {
                "ref": {"type": "string", "description": "指针卡里的 pointer 值（artifact:...）"},
                "start": {"type": "integer", "description": "起始行（1 起，含）"},
                "end": {"type": "integer", "description": "结束行（含；省略＝到末尾）"},
            },
            "required": ["ref"],
        },
    },
    "search": {
        "description": "在工作目录里按字面找词",
        "parameters": {
            "type": "object",
            "properties": {
                "pattern": {"type": "string"},
                "glob": {"type": "string"},
            },
            "required": ["pattern"],
        },
    },
    "glob": {
        "description": "按路径模式列文件（不是搜内容）：支持 *／**／?，结果相对工作目录；"
                       "默认跳过 .git／node_modules／.venv／__pycache__，按路径排序，"
                       "limit 默认 200，超了标 truncated。",
        "parameters": {
            "type": "object",
            "properties": {
                "pattern": {"type": "string",
                            "description": "相对路径模式，例如 **/*.py"},
                "base": {"type": "string",
                         "description": "起始目录（相对工作目录，缺省 .）"},
                "limit": {"type": "integer",
                          "description": "最多返回多少条（缺省 200）"},
            },
            "required": ["pattern"],
        },
    },
    "webfetch": {
        "description": "抓一个 http/https 页面并转正文。markdown＝去 script/style 的朴素文本，"
                       "text＝原文。只许公网地址（拒私网／环回），最多跟 3 次重定向，"
                       "体积上限 2MB；返回 status／content／truncated／fetched_at／sha16。",
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "format": {"type": "string", "enum": ["markdown", "text"],
                           "description": "缺省 markdown"},
                "max_chars": {"type": "integer",
                              "description": "正文最多多少字符（缺省 20000）"},
            },
            "required": ["url"],
        },
    },
    "websearch": {
        "description": "搜索。默认 local＝查我们自建的索引（先用 webindex add／crawl 建）；"
                       "也可选 searxng（需 SIH_SEARCH_URL）或 tavily／brave／exa／serper"
                       "（各需自己的 API key 环境变量）。结果统一为 title／url／snippet"
                       "／score／published／engine。缺配置即报错。",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "k": {"type": "integer", "description": "最多几条（缺省 8）"},
                "backend": {"type": "string",
                            "enum": ["local", "searxng", "tavily", "brave",
                                     "exa", "serper"],
                            "description": "后端名（缺省读 SIH_SEARCH_BACKEND，再缺省 local）"},
                "freshness": {"type": "string",
                              "description": "新鲜度提示（day/week/month/year，可选）"},
                "packs": {"type": "array", "items": {"type": "string"},
                          "description": "跨包检索：leaf 名或 bundle 名；结果按各卷 "
                                         "z-score 归一后合并，降级标 partial"},
                "lang": {"type": "string", "enum": ["en", "zh"],
                         "description": "按文档语言过滤（SQL 层，可选）"},
            },
            "required": ["query"],
        },
    },
    "webindex": {
        "description": "自研搜索索引：add 加源（url／sitemap／dir／seed 之一）、"
                       "crawl 增量抓取（守 robots.txt、限速、去重）、stats 看数目、"
                       "drop 删源。pack=<leaf> 时操作包卷"
                       "（SIH_WEBINDEX_DIR/webindex-<leaf>.sqlite）。",
        "parameters": {
            "type": "object",
            "properties": {
                "op": {"type": "string",
                       "enum": ["add", "crawl", "stats", "drop"]},
                "pack": {"type": "string",
                         "description": "行业包叶子名（add 省略其它源参数时登记该包全部种子）"},
                "url": {"type": "string", "description": "add 单页源"},
                "sitemap": {"type": "string", "description": "add 站点地图源"},
                "dir": {"type": "string", "description": "add 本地文档目录"},
                "seed": {"type": "array", "items": {"type": "string"},
                         "description": "add 一组起始 URL"},
                "source_id": {"type": "integer", "description": "crawl／drop 指定源"},
                "locator": {"type": "string", "description": "drop 按源地址删"},
                "max_pages": {"type": "integer", "description": "本次抓取页数上限（缺省取包配置或 200）"},
                "depth": {"type": "integer", "description": "抓取深度（缺省取包配置或 2）"},
            },
            "required": ["op"],
        },
    },
    "propose_patch": {
        "description": "生成补丁预览。优先用 old/new 做唯一片段替换（old 必须在文件里恰好出现一次）；也可以给 new_content 整文件重写。",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "old": {"type": "string", "description": "文件里原样的旧片段（必须唯一）"},
                "new": {"type": "string", "description": "替换成的新片段"},
                "new_content": {"type": "string", "description": "整文件新内容（与 old/new 二选一）"},
            },
            "required": ["path"],
        },
    },
    "run_tests": {
        "description": "在工作目录跑测试",
        "parameters": {"type": "object", "properties": {}},
    },
    # 批 48：构建工的两只手。此前只有 shell，模型把成果全塞在 `python3 - <<PY`
    # 的 stdout 里，工作区一个字节没落——100 轮零产物。
    "write_file": {
        "description": "把内容写进工作区里的文件（新建／整体覆盖／追加）。"
                       "这是落产物文件的首选；不要用 shell heredoc 代写。"
                       "父目录默认自动创建。",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "相对工作区的路径"},
                "content": {"type": "string", "description": "文件完整内容"},
                "mode": {"type": "string", "enum": ["overwrite", "append"],
                         "description": "缺省 overwrite；append 追加到现有内容后面"},
                "create_dirs": {"type": "boolean",
                                "description": "缺省 true：父目录不存在时自动创建"},
            },
            "required": ["path", "content"],
        },
    },
    "edit_file": {
        "description": "把文件里的一段唯一文本替换成新文本。old 必须在文件里恰好出现 "
                       "count 次（缺省 1），否则拒绝并告诉你实际出现几次。",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "相对工作区的路径"},
                "old": {"type": "string", "description": "要被替换的原样片段"},
                "new": {"type": "string", "description": "替换成的新片段"},
                "count": {"type": "integer",
                          "description": "期望出现次数（缺省 1）"},
            },
            "required": ["path", "old", "new"],
        },
    },
    "write_probe": {
        "description": "把你的探针测试件写进探针目录（目录名现读探活册 [probe_channel].dir）。"
                       "只许写在探针目录内（越界即拒）；文件名须形如 test_*.py。"
                       "探针是**你自己的检验面**——写完用 run_probe 拿读数。"
                       "探针不进交卷补丁、不进判卷。",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string",
                         "description": "探针目录内的路径（如 test_probe.py 或 .probes/test_probe.py）"},
                "content": {"type": "string", "description": "探针测试件的完整内容"},
            },
            "required": ["path", "content"],
        },
    },
    "run_probe": {
        "description": "只跑探针目录下的 pytest（收集面钳在探针目录内，不跑全仓套件）。"
                       "回读三值：green＝探针全过（真信号——你的理解被自己的探针检验过）、"
                       "fail＝探针有挂（探针证伪了你的当前理解）、gap＝收集崩/跑不起来"
                       "（无读数，不是通过也不是失败）。",
        "parameters": {
            "type": "object",
            "properties": {},
            "required": [],
        },
    },
    "worktree_create": {
        "description": "在会话工作区同级目录建一块 sih-wt-<name> 实验 worktree（detached，"
                       "不落在工作区内）。name 只许小写字母数字与连字符；重名即拒。",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string",
                         "description": "worktree 名（[a-z0-9][a-z0-9-]{0,40}）"},
                "base": {"type": "string",
                         "description": "基点 commit／ref，缺省 HEAD"},
            },
            "required": ["name"],
        },
    },
    "worktree_list": {
        "description": "列出已登记 worktree（path／head／branch 等），current=true 的是"
                       "当前会话工作区。只读。",
        "parameters": {"type": "object", "properties": {}},
    },
    "worktree_remove": {
        "description": "删一块我们建的 sih-wt-* worktree（必须在会话工作区外）。干净才删；"
                       "有未提交改动时 force=False 即拒并列出脏文件，force=True 强删需人签。",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "要删的 worktree 路径"},
                "force": {"type": "boolean",
                          "description": "缺省 false；true＝强删脏 worktree（按 packet 审批）"},
            },
            "required": ["path"],
        },
    },
    "symbol_search": {
        "description": "用 Python AST 搜符号（不接 LSP）：kind=def 找函数／类定义，ref 找"
                       "名字引用，call 找调用点。匹配精确>前缀>子串，按 score 降序取前 k 条。",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "要找的符号名"},
                "kind": {"type": "string", "enum": ["def", "ref", "call"],
                         "description": "缺省 def"},
                "k": {"type": "integer", "description": "最多几条（缺省 20）"},
                "path_prefix": {"type": "string",
                                "description": "只看该相对路径前缀下的文件（缺省不限）"},
            },
            "required": ["query"],
        },
    },
    "memory": {
        "description": "长期记忆（append-only）：read 检索（query 可选，k=10）、append 留存、"
                       "edit 追加新 revision、forget 追加墓碑、stats 看各 scope 统计、"
                       "compact 按留存分数淘汰到每 scope 200 条并把 WAL 压进 archive"
                       "（zstd＋字典，不用 gzip）、verify 按压缩件 sha16 解压复核。"
                       "近重复（Jaccard≥0.8）自动合并为 edit；project scope 落工作区 "
                       ".sih/memory.jsonl（WAL；另有 snapshot 与 archive/）。",
        "parameters": {
            "type": "object",
            "properties": {
                "action": {"type": "string",
                           "enum": ["read", "append", "edit", "forget",
                                    "stats", "compact", "verify"]},
                "scope": {"type": "string",
                          "enum": ["agent", "project", "user"],
                          "description": "agent＝跨项目代理经验；project＝本项目；user＝跨项目用户偏好；stats／verify 可省"},
                "text": {"type": "string",
                         "description": "append 的正文；edit 的新版本；read 的检索词"},
                "id": {"type": "string", "description": "edit／forget 的目标 id"},
                "kind": {"type": "string",
                         "enum": ["pref", "fact", "rule", "lesson"],
                         "description": "缺省 lesson"},
                "confidence": {"type": "number",
                               "description": "0–1，缺省 0.6"},
                "reason": {"type": "string", "description": "forget 的原因"},
                "k": {"type": "integer", "description": "read 返回条数，缺省 10"},
                "archive": {"type": "string",
                            "description": "verify 的压缩件 sha16（compact 回执里的 archive_sha16）"},
            },
            "required": ["action"],
        },
    },
    "declare_unknown": {
        "description": "交卷前如实声明没读全：missing 必须逐项等于『要求读的减已读的』（CTX-19）",
        "parameters": {
            "type": "object",
            "properties": {
                "reason": {"type": "string", "description": "为什么没读全"},
                "missing": {
                    "type": "array", "items": {"type": "string"},
                    "description": "差集清单（要求读但没读到的文件）",
                },
            },
            "required": ["reason", "missing"],
        },
    },
    "report_verdict": {
        "description": "验收员提交结构化判定（只许 pass/fail/unknown）",
        "parameters": {
            "type": "object",
            "properties": {
                "verdict": {"type": "string", "enum": ["pass", "fail", "unknown"]},
                "reason": {"type": "string"},
            },
            "required": ["verdict"],
        },
    },
    "present": {
        "description": "声明本次交付物：每项只给 path（kind 可省，设备自动判 created/modified/deleted）；"
                       "声明集合必须恰好等于 git 实际改动集合，多报／少报都拒。",
        "parameters": {
            "type": "object",
            "properties": {
                "files": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string"},
                            "kind": {"type": "string",
                                     "enum": ["created", "modified", "deleted"]},
                        },
                        "required": ["path"],
                    },
                },
                "note": {"type": "string"},
            },
            "required": ["files"],
        },
    },
    "task_done": {
        # 真跑修复批二（live2 phase2 现场，2026-11-11）：模型把 validation 写成人读叙述
        # [{"cmd","result"}] 被 AGT-03 拒且看不懂拒因——判法不动，说明里给足形状与正反例。
        "description": "收尾闸：交付物已 present 且未再改动，validation 逐条对上真实验证事件，"
                       "当前步骤的门已 pass。全满足才收工。"
                       "validation 必须逐项给验证事件的摘要值 out_hash（run_tests／shell／"
                       "background_job 的返回与账本摘要里看得见的那个 sha），"
                       "或 {label, out_hash}——不许给人读叙述。"
                       '正例："validation": ["a1b2c3d4e5f60718"] 或 '
                       '"validation": [{"label": "pytest", "out_hash": "a1b2c3d4e5f60718"}]。'
                       '反例（必拒）："validation": [{"cmd": "python -m pytest ...", '
                       '"result": "3 passed"}]——cmd／result 是人读叙述，没有 out_hash '
                       "对不上账，AGT-03 拒。",
        "parameters": {
            "type": "object",
            "properties": {
                "summary": {"type": "string"},
                "validation": {
                    "oneOf": [
                        {"type": "array", "items": {"type": "string"}},
                        {"type": "array", "items": {
                            "type": "object",
                            "properties": {
                                "label": {"type": "string"},
                                "out_hash": {"type": "string"},
                            },
                            "required": ["out_hash"],
                        }},
                        {"type": "object", "additionalProperties": {"type": "string"}},
                    ],
                },
            },
            "required": ["summary"],
        },
    },
    "shell": {
        "description": "在会话工作区内执行一条 shell 命令（/bin/sh -lc）；cwd 不得越界，"
                       "超时即杀；stdout/stderr 各截到 8KB；返回 exit_code/stdout/stderr/out_sha。"
                       "危险命令（sudo、rm -rf / 等）会转人签。",
        "parameters": {
            "type": "object",
            "properties": {
                "cmd": {"type": "string", "description": "要执行的命令"},
                "cwd": {"type": "string", "description": "相对会话工作区的目录（缺省 .）"},
                "timeout_s": {"type": "number", "description": "超时秒数（缺省 120）"},
            },
            "required": ["cmd"],
        },
    },
    "background_job": {
        "description": "后台作业：start 起命令（返回 job_id）、list 列作业、"
                       "output 取增量（上次读到哪、这次新增多少）、kill 杀进程组。",
        "parameters": {
            "type": "object",
            "properties": {
                "op": {"type": "string", "enum": ["start", "list", "output", "kill"]},
                "job_id": {"type": "string", "description": "start 返回的作业号"},
                "cmd": {"type": "string", "description": "op=start 时的命令"},
                "timeout_s": {"type": "number", "description": "作业时限（秒，可省）"},
            },
            "required": ["op"],
        },
    },
    "ask_user": {
        "description": "向人提问并暂停会话（awaiting_input）；人作答后答案会作为下一条提示喂回。",
        "parameters": {
            "type": "object",
            "properties": {
                "question": {"type": "string"},
                "options": {"type": "array", "items": {"type": "string"},
                            "description": "可选答案（省略＝自由作答）"},
                "default": {"type": "string", "description": "默认答案（须在 options 里）"},
            },
            "required": ["question"],
        },
    },
}


# ---------------------------------------------------------------------------
# 渲染器面（批 2a）：HTTP body 是「模型真正看到的字节」，所以它的每一处来源
# 都要有版本指纹，并且与 body 一起落账（CTX-17 所见即所哈希）。
#
# renderer_version = sha256(规范 JSON{工具说明书＋阶段提示词＋消息形模板＋
# JSON 序列化口径＋截断阈值})[:16]。
# 同一输入两次调用必须同值；改这里任何一个字面量即换版本——跨版本的旧账不拿新
# 消息形去重渲染（那样会把「当时的字节」判成伪造），只做物件自洽复核。
# ---------------------------------------------------------------------------
PROMPT_VERDICT_REQUIRED = (
    "测试已经跑完。现在必须调用 report_verdict(verdict=\"pass\" 或 "
    "\"fail\", reason=\"...\")，不要再读文件。"
)
PROMPT_STEP_INVESTIGATE = (
    "【阶段】现在只做调查与提补丁：不要跑测试、不要落盘；"
    "propose_patch 之后立即 final。"
)
PROMPT_STEP_VERIFY = (
    "【阶段】现在是验收：跑 run_tests，然后必须调用 report_verdict；"
    "不要改文件、不要再提补丁。"
)

# 消息形模板：真拼装时**用这张表**（不是只拿来算版本），所以改表即改所见字节。
MESSAGE_SHAPE = {
    "system": {"role": "system", "content": "$charter"},
    "user": {"role": "user", "content": "$task"},
    "assistant_tool_call": {
        "role": "assistant",
        "content": "",
        "tool_calls": [{
            "id": "$call_id",
            "type": "function",
            "function": {"name": "$tool", "arguments": "$args_json"},
        }],
    },
    "tool_result": {"role": "tool", "tool_call_id": "$call_id", "content": "$result_json"},
    "prompt": {"role": "user", "content": "$prompt"},
}

# 消息内二次序列化的唯一口径（与 body 同一套规范形）：args／result 都按 sort_keys
# 落字节，否则「内存里的 dict 顺序」会漏进模型所见字节、重放复现不了。
JSON_OPTS = {"ensure_ascii": False, "sort_keys": True}

HISTORY_WINDOW = 20       # 提示里保留的最近工具条目数；再早的条目必须落 dropped 账（CTX-03）
READ_FILE_LIMIT = 20000   # read_file 回灌原文上限（超出截断并标记 reshaped）
DIFF_LIMIT = 8000         # git_diff 回灌上限

#: 批 32：思考档位（供应商口径的 `reasoning_effort`）。只在**显式给出**时才进
#: 请求体；不设＝payload 与批 31 及以前逐字节一致。可选值按供应商实测收敛为三档
#: （`minimal` 未纳入：本批只做可配与低档验证，不扩大取值面）。
REASONING_EFFORTS = ("low", "medium", "high")


def normalize_reasoning_effort(value) -> str:
    """档位取值的唯一归一／校验口：空＝不设；不认识的值失败关闭。

    不在这里写默认值——「不设」是一种合法状态（旧账面逐字节不变的必要条件），
    与「设成 medium」必须能分开。
    """
    if value is None:
        return ""
    text = str(value).strip()
    if not text:
        return ""
    if text not in REASONING_EFFORTS:
        raise ProviderError(
            f"未知思考档位：{text!r}（可选：{'、'.join(REASONING_EFFORTS)}）")
    return text

_PLACEHOLDER = re.compile(r"\$(\w+)")


class ProviderError(Exception):
    pass


# ══════════════════════════════════════════════════════════════════════
# 批㉑乙 E1：传输层死因**结构化**（2026-11-24 全量 500 复核实锤）
# ══════════════════════════════════════════════════════════════════════
#
# 病根（真机实锤）：零补丁死 38 题——死在**会话内第一次模型调用的出向**：
# `tokens_in` 有（同题跨重放分毫不差）、`tokens_out=0`、补丁空；6 份 log 无任何
# timeout/reset/502/异常记录，`abort_kind` 全 null，`status=completed`。**引擎零
# 痕迹**——「传输失败」是跑批层从结果反推的，账上没有任何一行说清为什么没出字。
#
# 治法：传输层三件套的 E1——**死因落盘**。模型端口这条路上可观测的三个死法
# （只认传输层形状，**零题目知识**）：
#   * "http"        —— HTTP 层异常（4xx／5xx／连接断／读超时）；
#   * "malformed"   —— 响应畸形（choices 空／message 缺）；
#   * "zero_output" —— 模型零输出（content 空且无 tool_calls：可观测的「没出字」）。
#
# 死因**类**走契约前缀（`[kind] 原文短摘`）随异常文本走：网关的 Reject、账本的
# `model.failed.error`、成绩行的 `reason` 都照这一句——下游按**括号头**取类
# （契约形，不是自由文本反推）。

#: 传输层死因类闭集（现读此处；下游按括号头取类，越闭集＝不认）。
#:
#: 批㉓ R2（2026-11-24 用户总授权）：`zero_output` 拆**两个子类**——
#:   * `truncated`——「推理烧穿」：服务端回包 `finish_reason=length` 且
#:     `reasoning_content` 有内容（生成预算烧到顶，content 没轮到出字）；
#:   * `empty`——「服务端空回包」：两者全空（没推理、没 finish_reason 异常）。
#: 拆开才处置得了（批㉒取证 §四.3：这两种死法重放收益完全不同，原来混在
#: 一个 `zero_output` 里，谁也分不清）。判据＝R1 的三判别位，**代码零阈值**。
#: `zero_output` 本身留在闭集里（父类：判别位读不出时的兜底，不猜子类）。
TRANSPORT_ERROR_KINDS = ("http", "malformed", "zero_output", "truncated", "empty")

#: 零输出两子类（批㉓ R2）——死因类闭集里的那两个新值。
ZERO_OUTPUT_TRUNCATED = "truncated"
ZERO_OUTPUT_EMPTY = "empty"

#: 死因类的**契约前缀**（异常文本形：`[kind] 原文短摘`）。
TRANSPORT_ERROR_PREFIX = "[{kind}] "


#: 回包判别位（批㉓ R1）——**三判别位**：`finish_reason`／`reasoning_content`
#: 有无／`usage`。落账口径：provider 面把判别位挂进回包（成功面挂 `responded`
#: 键）／挂进死因载荷（失败面），网关面照抄进 `model.responded`／`model.failed`
#: ——账上从此分得清「推理烧穿」与「服务端拒答／空回」（批㉒取证 §四.1 的
#: 机制推断就卡在这个缺口上：26/26 的零输出只有一句「content 空且无 tool_calls」）。
DISCRIMINATOR_KEYS = ("finish_reason", "reasoning_present", "reasoning_len",
                       "reasoning_head", "reasoning_sha256", "message_keys",
                       "prompt_tokens", "completion_tokens", "reasoning_tokens",
                       "total_tokens")


#: 快照身份键闭集（P0-5 模型快照身份批，2026-12-01）——回包里**能钉住「这局真实
#: 跑的是哪个模型快照」**的元数据键：`model`（服务端回的模型名——可能与请求同名
#: 不同快照）＋可选 `system_fingerprint`（OpenAI 系服务端快照指纹）＋可选
#: `revision`（部分网关给的版本号）。键缺席不写（旧账不漂，不伪造）。
#: 与 py/model_snapshot.py 的 [canary].identity_keys 同文对表（两根纪律：runtime
#: 不 import py——一致性由考题 runtime/tests/test_p0_model_snapshot.py 盯着）。
IDENTITY_KEYS = ("model", "system_fingerprint", "revision")


def response_identity(raw: dict) -> dict:
    """回包 → **快照身份元数据**（纯函数；键缺席不写——旧账不漂，不伪造）。

    与三判别位（`response_discriminators`）同款口径：服务端给什么抄什么，
    不倒推、不编造；回包里一个身份键都没有 → 空表（调用方据此**不写**身份键
    ——「端点无快照能力」与「快照身份是 X」在账上必须分得开）。
    """
    out: dict = {}
    if not isinstance(raw, dict):
        return out
    for key in IDENTITY_KEYS:
        value = raw.get(key)
        if isinstance(value, bool):
            continue
        if isinstance(value, str) and value.strip():
            out[key] = value.strip()
        elif isinstance(value, int):
            out[key] = value
    return out


def _reasoning_text_of(message: dict) -> str:
    """回包 message → reasoning 全文（`reasoning_content` ＞ `reasoning`；读不出＝空串，不猜）。

    bench-feedback-fix：全文只随响应交上层入物件库（`response_ref` 可取回），
    **不进账行**——账行只留判别位（head 80 字＋len＋全宽 sha256）。
    """
    message = message if isinstance(message, dict) else {}
    reasoning = message.get("reasoning_content")
    if reasoning is None:
        reasoning = message.get("reasoning")
    return str(reasoning or "")


def response_discriminators(raw: dict) -> dict:
    """回包 → **三判别位**（纯函数；读不出的位不落键，不猜）。

    `finish_reason`：choices[0].finish_reason（缺＝空串，不落键）；
    `reasoning_content` 有无：present（bool）＋len＋前 80 字（head）＋全文全宽 sha256
    （bench-feedback-fix：账上能对表全文指纹、取回全文靠 response_ref 物件）；
    `usage`：prompt_tokens／completion_tokens／reasoning_tokens／total_tokens
    （服务端给了才落，不倒推不编）。
    """
    out: dict = {}
    if not isinstance(raw, dict):
        return out
    choices = raw.get("choices")
    first = choices[0] if isinstance(choices, list) and choices else None
    message = first.get("message") if isinstance(first, dict) else None
    message = message if isinstance(message, dict) else {}
    finish = str(first.get("finish_reason") or "") if isinstance(first, dict) else ""
    if finish:
        out["finish_reason"] = finish
    reasoning = _reasoning_text_of(message)
    out["reasoning_present"] = bool(reasoning.strip())
    out["reasoning_len"] = len(reasoning)
    if reasoning:
        out["reasoning_head"] = reasoning[:80]
        out["reasoning_sha256"] = hashlib.sha256(reasoning.encode("utf-8")).hexdigest()
    if message:
        out["message_keys"] = sorted(str(k) for k in message.keys())
    usage = raw.get("usage")
    if isinstance(usage, dict):
        details = usage.get("completion_tokens_details")
        details = details if isinstance(details, dict) else {}
        for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
            if key in usage:
                try:
                    out[key] = int(usage.get(key) or 0)
                except (TypeError, ValueError):
                    pass
        if "reasoning_tokens" in usage:
            try:
                out["reasoning_tokens"] = int(usage.get("reasoning_tokens") or 0)
            except (TypeError, ValueError):
                pass
        elif "reasoning_tokens" in details:
            try:
                out["reasoning_tokens"] = int(details.get("reasoning_tokens") or 0)
            except (TypeError, ValueError):
                pass
    return out


def zero_output_kind(discriminators: dict) -> str:
    """判别位 → 零输出子类（批㉓ R2）：`truncated`／`empty`。

    判据只有一条：**推理烧穿**＝`finish_reason == "length"` 且推理侧有内容
    （`reasoning_content` 非空 或 `reasoning_tokens > 0`）；其余（两者全空／
    判别位读不出）＝`empty`（真没出字）。**不猜**：读不出就落 empty。
    """
    disc = discriminators if isinstance(discriminators, dict) else {}
    finish = str(disc.get("finish_reason") or "")
    has_reasoning = bool(disc.get("reasoning_present"))
    try:
        reasoning_tokens = int(disc.get("reasoning_tokens") or 0)
    except (TypeError, ValueError):
        reasoning_tokens = 0
    if finish == "length" and (has_reasoning or reasoning_tokens > 0):
        return ZERO_OUTPUT_TRUNCATED
    return ZERO_OUTPUT_EMPTY


def discriminator_summary(discriminators: dict) -> str:
    """判别位 → 一行短摘（人读；账上的结构化字段才是机器口径）。"""
    disc = discriminators if isinstance(discriminators, dict) else {}
    bits: list[str] = []
    finish = str(disc.get("finish_reason") or "")
    if finish:
        bits.append(f"finish_reason={finish}")
    if "reasoning_present" in disc:
        bits.append(f"reasoning={'有' if disc.get('reasoning_present') else '无'}")
        try:
            bits.append(f"reasoning_len={int(disc.get('reasoning_len') or 0)}")
        except (TypeError, ValueError):
            pass
    for key in ("prompt_tokens", "completion_tokens", "reasoning_tokens"):
        if key in disc:
            bits.append(f"{key}={disc.get(key)}")
    return "｜".join(bits)


class TransportError(ProviderError):
    """传输层死因（结构化）：`kind`（死因类）＋`error`（原文短摘）＋`detail`。

    `str(exc)` 渲染成 `[kind] 原文短摘`——异常文本即契约形：账本／成绩行按
    括号头取死因类，不解析自由文本。`error` 是**原文短摘**（照服务端／异常
    原文截短，不改写、不翻译）。

    批㉓ R1：另带 `discriminators`（回包三判别位）与 `request_retries`
    （请求级重试次数）——**两层各记各账**：请求级重试在死因载荷里，整题级
    重放在跑批层的成绩行前缀里，两者不混。
    """

    def __init__(self, kind: str, error: str, detail: str = "",
                 discriminators: dict | None = None,
                 request_retries: int | None = None,
                 reasoning_text: str | None = None):
        self.kind = str(kind or "")
        self.error = str(error or "")[:200]
        self.detail = str(detail or "")
        self.discriminators = dict(discriminators or {})
        # bench-feedback-fix：provider 已拿到的 reasoning **全文**随死因走（不进
        # 异常文本、不进账行——网关面据此入物件库、账上只留 reasoning_ref 指针）。
        self.reasoning_text = str(reasoning_text or "")
        try:
            self.request_retries = int(request_retries) if request_retries is not None else 0
        except (TypeError, ValueError):
            self.request_retries = 0
        text = TRANSPORT_ERROR_PREFIX.format(kind=self.kind) + self.error
        if self.detail:
            text = f"{text}｜{self.detail}"
        # 判别位短摘跟在死因原文后（人读；机器口径读 `discriminators` 字段）。
        summary = discriminator_summary(self.discriminators)
        if summary:
            text = f"{text}｜{summary}"
        super().__init__(text)


def transport_error_kind(text: str) -> str:
    """从死因文本里取**死因类**（契约形：只认行首的 `[kind]` 括号头）。

    不是死因文本、或括号头不在闭集内 → 空串（**不猜**）。
    """
    raw = str(text or "").lstrip()
    if not raw.startswith("["):
        return ""
    end = raw.find("]")
    if end <= 1:
        return ""
    kind = raw[1:end].strip()
    return kind if kind in TRANSPORT_ERROR_KINDS else ""


def transport_error_excerpt(text: str) -> str:
    """死因文本 → 原文短摘（去掉契约括号头；不是死因文本 → 原样回）。

    「原文短摘」＝服务端／异常原文那一段——成绩行的 `reason` 落它（不改写）。
    """
    raw = str(text or "")
    kind = transport_error_kind(raw)
    if not kind:
        return raw.strip()
    body = raw.lstrip()[len(TRANSPORT_ERROR_PREFIX.format(kind=kind)):].strip()
    return body


def _exc_excerpt(exc: BaseException, limit: int = 160) -> str:
    """异常的原文短摘（类型名＋消息；截到 limit——账本／成绩行放得下）。"""
    try:
        message = str(exc)
    except Exception:                                # noqa: BLE001——异常自己坏掉也不糊
        message = ""
    text = f"{type(exc).__name__}: {message}" if message else type(exc).__name__
    return text[:limit]


def _tool(tool: str, args: dict, say: str = "", tokens: int = 120, unc: float = 0.1) -> dict:
    return {"action": "tool", "tool": tool, "args": args, "say": say,
            "usage": {"tokens": tokens}, "unc": unc}


def _final(text: str, verdict: str | None = None, tokens: int = 80, unc: float = 0.1) -> dict:
    response = {"action": "final", "text": text, "usage": {"tokens": tokens}, "unc": unc}
    if verdict is None:
        match = re.search(r"verdict\s*[=:：]\s*(pass|fail|unknown)", text or "", re.I)
        if match:
            verdict = match.group(1).lower()
    if verdict is not None:
        response["verdict"] = verdict
    return response


def _project_result(tool: str, result: dict) -> tuple[dict, list[str]]:
    """喂回模型的工具结果投影；同时报出**丢掉／截断**了哪些字段（重塑记账）。

    返回 `(投影, 丢字段名)`。第二个值非空＝模型看到的不是工具返回的原样，
    调用方据此打 `reshaped` 标（本批只标记，不逐字段落账）。

    批④（写饥饿家族，2026-11-18）**拒收回灌补漏**：拒收（`result["rejected"]`
    为真）时**原样返回**——拒收时模型必须看见「为什么被拒」（error 正文一字
    不截、任何工具适用）；这条短路在**所有白名单开关之前**（先前 propose_patch
    白名单把拒收洗成一排 null 字段，模型从没见过拒因；run_tests 的失败摘录
    同理被洗掉，只有 notices 通道是真送达）。
    """
    if result.get("rejected"):
        return result, []
    if result.get(COLD_REF_KEY):
        # 断粮冷面指针（批82）：正文已由**装配面**切进冷面，热面里只剩「可取回
        # 的 ref＋一行摘要」——**原样透传**（走下面的投影会把指针洗成空字段，
        # 模型就看不见「去哪儿取回」了）。渲染器**不造内容**：一行摘要的文案
        # 住法册，渲染器只负责传（只带这两格，多余的键不外泄）。
        return ({COLD_REF_KEY: result.get(COLD_REF_KEY),
                 COLD_LINE_KEY: str(result.get(COLD_LINE_KEY) or "")}, [])
    if tool == "read_file":
        text = result.get("text") or ""
        clipped = len(text) > READ_FILE_LIMIT
        projected = {
            "path": result.get("path"),
            "text": ((text[:READ_FILE_LIMIT] + "\n…（已截断；用 start/end 读指定行）")
                     if clipped else text),
            "sha": result.get("sha"),
            "total_lines": result.get("total_lines"),
            "ranged": result.get("ranged", False),
            "clipped": clipped,
        }
        dropped = [k for k in result
                   if k not in ("path", "text", "sha", "total_lines", "ranged")]
        if clipped:
            dropped.append("text")
        return projected, dropped
    if tool == "propose_patch":
        keys = ("path", "kind", "changed", "old_sha", "new_sha", "diff")
        return ({k: result.get(k) for k in keys},
                [k for k in result if k not in keys])
    if tool == "apply_patch":
        keys = ("path", "applied", "new_sha", "kind")
        return ({k: result.get(k) for k in keys},
                [k for k in result if k not in keys])
    if tool == "run_tests":
        keys = ("passed", "returncode", "summary", "failure_excerpt")
        return ({k: result.get(k) for k in keys},
                [k for k in result if k not in keys])
    if tool == "report_verdict":
        keys = ("verdict", "reason")
        return ({k: result.get(k) for k in keys},
                [k for k in result if k not in keys])
    if tool == "git_diff":
        diff = result.get("diff") or ""
        clipped = len(diff) > DIFF_LIMIT
        projected = {"diff": diff[:DIFF_LIMIT], "empty": result.get("empty")}
        dropped = [k for k in result if k not in ("diff", "empty")]
        if clipped:
            dropped.append("diff")
        return projected, dropped
    return result, []


def _result_for_model(tool: str, result: dict) -> dict:
    """喂回模型的工具结果：该给原文的给原文，该省的省（比如补丁不回灌整文件）。"""
    return _project_result(tool, result)[0]


def _fill(value, values: dict):
    """把消息形模板里的 `$name` 占位一次替换掉（单趟，插入值里再出现占位不再展开）。"""
    if isinstance(value, str):
        return _PLACEHOLDER.sub(lambda m: str(values[m.group(1)]), value)
    if isinstance(value, list):
        return [_fill(item, values) for item in value]
    if isinstance(value, dict):
        return {key: _fill(item, values) for key, item in value.items()}
    return value


def _message(shape: str, **values) -> dict:
    return _fill(MESSAGE_SHAPE[shape], values)


#: 只在引擎／网关里执行、**从不发给模型**的铭牌（批 29A）。
#:
#: 这些名字历来在 `tool_specs()` 里被静默跳过，所以「bugfix 请求体」里从来没有
#: 它们——要保持旧字节面，就不能把它们改成发出去。但它们也不是「不认识的名字」，
#: 故显式登记（点名册在 `devices.PLATES`；本表∪`TOOL_SCHEMAS` 必须覆盖整册，
#: 测试 `test_ctx_batch29_toolspecs` 盯着）。真正的未知名字（不在两边）一律报错：
#: 静默丢工具会让模型收到一张缺工具的菜单，事后无从判断是「没给」还是「丢过」。
ENGINE_ONLY_TOOLS = frozenset({
    "apply_patch", "preflight",
    # B4（2026-11-10）：意图拆解是**计划里的零模型工具步**，不是模型可选工具——
    # 与 preflight 同档（引擎驱动、模型工牌里不出现）。
    "intent_decompose",
    "git_status", "git_diff", "git_branch", "git_tree", "git_commit", "git_rollback",
})


def tool_specs(allowed: list[str]) -> list[dict]:
    """工牌工具名 → OpenAI 工具表；遇到既不认识也非引擎专用的名字即拒。

    批 29A 前的病根：不认识的工具名在这里被 `continue` 静默丢掉——工牌上写了
    `frobnicate`，模型却只收到半张菜单，账上也没有任何痕迹。现在改成失败关闭，
    错误里点名缺哪一个（静默丢工具＝适配器与工牌对不上却没人知道）。
    """
    specs = []
    missing = []
    for name in allowed:
        schema = TOOL_SCHEMAS.get(name)
        if schema is None:
            if name not in ENGINE_ONLY_TOOLS:
                missing.append(str(name))
            continue
        specs.append({
            "type": "function",
            "function": {"name": name, **schema},
        })
    if missing:
        raise ProviderError(
            "模型工具表里有点不出的名字：" + "、".join(missing)
            + "（既不在 TOOL_SCHEMAS，也不在 ENGINE_ONLY_TOOLS）")
    return specs


class RenderError(Exception):
    """渲染面装不了：小节 kind 未在 `render_policy.toml` 声明（失败关闭，不静默丢）。"""


def _block_parts(blk, idx: int) -> tuple[str, str]:
    """取一块的 `(kind, text)`；形状不对即拒（不猜）。"""
    if not isinstance(blk, dict):
        raise RenderError(f"blocks[{idx}] 不是表（给的是 {type(blk).__name__}）")
    kind = blk.get("kind")
    if not isinstance(kind, str) or not kind.strip():
        raise RenderError(f"blocks[{idx}] 缺 kind")
    text = blk.get("text")
    if not isinstance(text, str):
        raise RenderError(f"blocks[{idx}]（kind={kind!r}）的 text 须是字符串")
    return kind.strip(), text


def _group_texts(entries: list[tuple], policy: dict) -> list[str]:
    """同 kind 的块合成一段（表头只出一次），段与段之间由调用方用空行分隔。"""
    out: list[str] = []
    i = 0
    while i < len(entries):
        kind = entries[i][2]
        j = i
        while j < len(entries) and entries[j][2] == kind:
            j += 1
        row = policy[kind]
        parts: list[str] = []
        if row.get("header"):
            parts.append(f"【{row['header']}】")
        if row.get("note"):
            parts.append(str(row["note"]))
        parts.append("\n".join(entry[3] for entry in entries[i:j]))
        out.append("\n".join(parts))
        i = j
    return out


def _slot_text(entries: list[tuple], policy: dict) -> str:
    return "\n\n".join(_group_texts(entries, policy))


def _policy_head(request: dict, blocks: list) -> tuple[list[dict], list[dict]]:
    """批 68：有 `blocks` 时**只按政策件**拼消息头（零 if/else 特例）。

    `render_policy.toml` 说每个 kind 进哪个槽、排第几；表里没声明的 kind 直接报错
    ——批 17 的 locator 与批 67 的 memory 就是「装配了、渲染器不认识、静默丢」，
    这条失败关闭把同类病堵死在装配与渲染的交接处。

    返回 `(头部消息[system, user], 历史槽消息[])`；后者排在历史之后、提醒之前。
    """
    if not isinstance(blocks, list):
        raise RenderError(f"request['blocks'] 须是列表（给的是 {type(blocks).__name__}）")
    try:
        policy = load_render_policy()
    except RenderPolicyError as exc:
        raise RenderError(f"渲染政策件读不了：{exc}") from exc
    entries: list[tuple] = []
    for idx, blk in enumerate(blocks):
        kind, text = _block_parts(blk, idx)
        row = policy.get(kind)
        if row is None:
            raise RenderError(
                f"kind={kind!r} 未在 render_policy.toml 声明去向（失败关闭："
                f"装配单上的小节不许静默丢；请先在政策件里定 system／user／"
                f"user_prefix／history／channel）")
        if row["to"] == "channel":
            continue                      # 有专门通道送达（政策件里显式登记）
        if not text.strip():
            continue                      # 空小节＝没有正文可送，不占位
        entries.append((row["order"], idx, kind, text))
    entries.sort(key=lambda e: (e[0], e[1]))     # policy 的 order 小的先出现
    slots: dict[str, list[tuple]] = {"system": [], "user": [],
                                     "user_prefix": [], "history": []}
    for entry in entries:
        slots[policy[entry[2]]["to"]].append(entry)
    system_text = _slot_text(slots["system"], policy)
    user_text = _slot_text(slots["user"], policy) or str(request.get("task", ""))
    prefix = _slot_text(slots["user_prefix"], policy)
    if prefix:
        user_text = f"{prefix}\n\n{user_text}".strip() if user_text else prefix
    head = [_message("system", charter=system_text),
            _message("user", task=user_text)]
    tail = [_message("prompt", prompt=text)
            for text in _group_texts(slots["history"], policy) if text.strip()]
    return head, tail


def build_messages(request: dict) -> tuple[list[dict], dict, bool]:
    """request → 真发出去的消息表；顺带算清历史截断账与重塑标。

    返回 `(messages, dropped_history, reshaped)`：
      - `dropped_history = {"count": n, "out_hashes": [...]}`——`history[-20:]`
        以外被截掉的条目（CTX-03：不许静默截断）；
      - `reshaped`——`_project_result` 丢过字段或截过文本即为 True。

    批 68：`request["blocks"]` 在 → 消息头**只按 `render_policy.toml` 拼**
    （装配即送达：inline 小节正文必须逐字进 payload）；不在 → 老路径
    （charter／task／history）逐字节不变，旧账与旧臂不受影响。
    """
    history = request.get("history", [])
    head_dropped = history[:max(0, len(history) - HISTORY_WINDOW)]
    kept = history[-HISTORY_WINDOW:]
    if "blocks" in request:
        messages, tail_prompts = _policy_head(request, request.get("blocks"))
    else:
        # 批 17（历史修正）：定位卡只写进 `request["locator"]`、装配单上也有，但
        # 渲染器从来不读它——模型从头到尾没看见过这张卡。老路径保留这段拼接原样
        # （旧账逐字节可复现）；新路径走 policy，不再是这里的特例。
        charter = request.get("charter", "")
        loc_text = str((request.get("locator") or {}).get("text") or "").strip()
        if loc_text:
            charter = (str(charter).rstrip() + "\n\n【定位卡】\n"
                       "（方向不是答案；卡可不信，但请先看这三条再决定读哪儿）\n"
                       + loc_text).strip()
        messages = [
            _message("system", charter=charter),
            _message("user", task=request.get("task", "")),
        ]
        tail_prompts = []
    reshaped = False
    for idx, item in enumerate(kept):
        call_id = f"call_{idx}"
        projected, dropped_fields = _project_result(item["tool"], item.get("result", {}))
        if dropped_fields:
            reshaped = True
        messages.append(_message(
            "assistant_tool_call", call_id=call_id, tool=item["tool"],
            args_json=json.dumps(item.get("args", {}), **JSON_OPTS)))
        messages.append(_message(
            "tool_result", call_id=call_id,
            result_json=json.dumps(projected, **JSON_OPTS)))
    # 批 68：政策件里指向 `history` 槽的块，排在历史条目之后、提醒之前。
    messages.extend(tail_prompts)
    # 批 7：运行时喂回的用户消息（被拒 final 的差集清单），在历史之后、阶段提示之前。
    for notice in request.get("notices") or []:
        if isinstance(notice, str) and notice.strip():
            messages.append(_message("prompt", prompt=notice))
    if (request.get("agent") in ("verifier", "writer_self") and history
            and history[-1]["tool"] == "run_tests"):
        messages.append(_message("prompt", prompt=PROMPT_VERDICT_REQUIRED))
    # 分阶段钉死行为：B 臂的同一个人既写又验，最容易在「调查阶段」抢跑去跑测试，
    # 结果把「补丁还没落盘」的失败当成验收失败，越查越乱。
    step = request.get("step", "")
    if step == "investigate":
        messages.append(_message("prompt", prompt=PROMPT_STEP_INVESTIGATE))
    elif step == "verify":
        messages.append(_message("prompt", prompt=PROMPT_STEP_VERIFY))
    dropped_history = {
        "count": len(head_dropped),
        "out_hashes": [str(item.get("out_hash", "")) for item in head_dropped],
    }
    return messages, dropped_history, reshaped


def renderer_manifest() -> dict:
    """渲染器的判据面：工具说明书、阶段提示词、消息形模板、截断阈值、渲染政策。"""
    return {
        "tool_schemas": TOOL_SCHEMAS,
        "prompts": {
            "verdict_required": PROMPT_VERDICT_REQUIRED,
            "investigate": PROMPT_STEP_INVESTIGATE,
            "verify": PROMPT_STEP_VERIFY,
        },
        "message_shape": MESSAGE_SHAPE,
        "json": dict(JSON_OPTS),
        # 批 68：kind→槽的去向表也是渲染判据——改表必须改指纹（版本不撒谎）。
        "render_policy": load_render_policy(),
        "limits": {
            "history_window": HISTORY_WINDOW,
            "read_file": READ_FILE_LIMIT,
            "diff": DIFF_LIMIT,
        },
    }


def renderer_version() -> str:
    """渲染器指纹（16 hex）：同一输入稳定，改一个提示词／模板／阈值即变。"""
    text = json.dumps(renderer_manifest(), ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def render_request(request: dict, model: str = "") -> dict:
    """纯渲染：request → 最终 HTTP body（不接网、不写状态，重放可重算）。

    返回 `payload`（transport 原样收）与 `body`（**真正发出去的规范 JSON 字节**）、
    `body_hash`（64 hex 全宽 sha256）、`renderer_version`、截断账与重塑标。
    """
    messages, dropped_history, reshaped = build_messages(request)
    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0,
    }
    # 批 32：思考档位。只有请求显式带 `reasoning_effort`（且非空）才进 payload；
    # 没这个键／空串＝**一个字节也不加**，与批 31 及以前的请求体逐字节一致。
    effort = normalize_reasoning_effort(request.get("reasoning_effort"))
    if effort:
        payload["reasoning_effort"] = effort
    # 生成顶（2026-11-25 用户裁定）：**席卡不得声明 max_tokens**——引擎不替模型定
    # 输出额度（那是模型提供方的事）。本通道**保留**：用户主动配置时，请求里带了正
    # 值的 `max_tokens` 才进 payload；没这个键＝一个字节也不加。
    max_tokens = request.get("max_tokens")
    if isinstance(max_tokens, int) and max_tokens > 0:
        payload["max_tokens"] = max_tokens
    # 批 29A：请求自带 tool_specs（任务类别声明的外部工具表）时**原样发出**——
    # 不查白名单、不改写，连空表也照发（显式「不给工具」不能被回落成「给内置工具」）。
    # 没有这个键＝旧路径，一字节不动。
    if "tool_specs" in request:
        specs = request["tool_specs"]
    else:
        specs = tool_specs(request.get("tools", []))
    if specs:
        payload["tools"] = specs
        payload["tool_choice"] = "auto"
    body = json.dumps(payload, **JSON_OPTS)
    history = request.get("history", [])
    return {
        "payload": payload,
        "body": body,
        "body_hash": hashlib.sha256(body.encode("utf-8")).hexdigest(),
        "renderer_version": renderer_version(),
        "dropped_history": dropped_history,
        "history_total": len(history),
        "history_kept": len(history[-HISTORY_WINDOW:]),
        "reshaped": reshaped,
    }


class ScriptedWriter:
    """剧本写手：读两个文件 → 找到 a - b → 提补丁 → 收工。

    它真的看了文件内容才动手（不是背台词），但没有语言理解能力——
    演示的是「机制」，不是「聪明」。
    """

    name = "scripted-writer@1"

    def complete(self, request: dict) -> dict:
        history = request.get("history", [])
        reads = [h for h in history if h["tool"] == "read_file"]
        paths = [h["args"].get("path") for h in reads]

        if "calc.py" not in paths:
            return _tool("read_file", {"path": "calc.py"}, "先看实现")
        if "test_calc.py" not in paths:
            return _tool("read_file", {"path": "test_calc.py"}, "再看测试")

        calc = next(h["result"] for h in reads if h["args"].get("path") == "calc.py")
        text = calc.get("text", "")
        if "return a - b" not in text:
            return _final("没找到已知的 a - b 写法，交回人工。")
        new_content = re.sub(r"return a - b.*", "return a + b", text, count=1)
        if not any(h["tool"] == "propose_patch" for h in history):
            return _tool("propose_patch", {"path": "calc.py", "new_content": new_content},
                         "补丁写好了，请审批")
        return _final("已提出补丁：把减法改成加法。")


class ScriptedVerifier:
    """剧本验收员：只跑测试，按返回码给三值判定（pass/fail）。"""

    name = "scripted-verifier@1"

    def complete(self, request: dict) -> dict:
        history = request.get("history", [])
        runs = [h for h in history if h["tool"] == "run_tests"]
        if not runs:
            return _tool("run_tests", {}, "先跑测试")
        result = runs[-1]["result"]
        if result.get("passed"):
            return _final("测试全过。", verdict="pass", tokens=60)
        return _final("测试没过。", verdict="fail", tokens=60)


class ScriptedSelf:
    """B 臂专用：同一个代理既写又验（自证不拦，用来量「没有独立验收」的代价）。"""

    name = "scripted-self@1"

    def complete(self, request: dict) -> dict:
        history = request.get("history", [])
        step = request.get("step", "")
        if step == "verify":
            runs = [h for h in history if h["tool"] == "run_tests"]
            if not runs:
                return _tool("run_tests", {}, "自己跑一下测试")
            passed = runs[-1]["result"].get("passed")
            return _final("自己验过了。", verdict="pass" if passed else "fail", tokens=60)

        reads = [h for h in history if h["tool"] == "read_file"]
        paths = [h["args"].get("path") for h in reads]
        if "calc.py" not in paths:
            return _tool("read_file", {"path": "calc.py"}, "先看实现")
        if "test_calc.py" not in paths:
            return _tool("read_file", {"path": "test_calc.py"}, "再看测试")
        calc = next(h["result"] for h in reads if h["args"].get("path") == "calc.py")
        text = calc.get("text", "")
        if "return a - b" not in text:
            return _final("没找到已知写法，交回人工。")
        new_content = re.sub(r"return a - b.*", "return a + b", text, count=1)
        if not any(h["tool"] == "propose_patch" for h in history):
            return _tool("propose_patch", {"path": "calc.py", "new_content": new_content},
                         "补丁写好了")
        return _final("已提出补丁。")


class ScriptedConstruction:
    """剧本施工工（施工类任务批，law/construction-class，2026-11-15）——交付型
    全链的演示端口（`--provider scripted`）：产出一件最小交付物 → present 声明
    （声明集合＝实际改动）→ task_done 收尾；验收由包线内命令在会话工作树真跑
    （AGT-19/20 既有执法面）。与 ScriptedWriter 同族：演示「机制」，不演「聪明」
    ——交付物是固定件（DELIVERY.md），不读题、不解题。
    """

    name = "scripted-construction@1"

    def complete(self, request: dict) -> dict:
        history = request.get("history", [])
        tools = [h.get("tool") for h in history]
        if "write_file" not in tools:
            return _tool("write_file",
                         {"path": "DELIVERY.md",
                          "content": "# 施工交付\n\n本件由剧本施工工产出"
                                     "（机制演示；目标不预钉，验收走包线管线）。\n"},
                         "产出交付物")
        if "present" not in tools:
            return _tool("present",
                         {"files": [{"path": "DELIVERY.md"}], "note": "施工交付"},
                         "声明交付物")
        if "task_done" not in tools:
            return _tool("task_done", {"summary": "DELIVERY.md 已交付"}, "收尾")
        return _final("交付完成。")


# ---------------------------------------------------------------------------
# 真模型端口：OpenAI 兼容 /chat/completions（DeepSeek、vLLM、OpenAI 都通）
# ---------------------------------------------------------------------------
# 限流与网络抖动是**传输层**的事，不是策略结果（2026-11-06 实验教训：F4–F6 有 7 单
# 死在 HTTP 429 上，分母被污染）。这里做指数退避重试：429/5xx/连接错误才重试，
# 4xx 其余（400/401/403/422…）立刻抛——配错钥匙重试没有意义。
# 重试次数可用 `SIH_HTTP_RETRY` 覆盖（0＝不重试，测试用）；睡眠函数可注入。
# 批 ⑦补一条：404 也是网关抖动形态之一——chat/completions 形请求体走**小额**重试
# 通道（固定 2 次，见 NOT_FOUND_RETRY_LIMIT）；别的 4xx 一律照旧立刻抛。
RETRY_CODES = frozenset({429, 500, 502, 503, 504})
RETRY_SLEEPS = (5, 10, 20, 30, 45, 60)

# 批 62：读超时／连接断与限流分开计上限——传输层只再试一次（首发＋1 次重试）。
# 批 55 的 foodstuff 单在第 20 轮撞上 MiniMax 读超时，旧的 6 次重试把一次
# 卡死的调用拖成十几分钟，仍然失败；这里按「重试一次」收口，避免吃光时间盒。
TIMEOUT_RETRY_LIMIT = 2

# 批 ⑦（2026-11-19，D 臂第九场 28 局实证）：**HTTP 404 也是网关抖动的一种形态**
# ——opencode-go 云端偶发「HTTP Error 404: Not Found」，重发就好；那 28 局里约三
# 分之一死于传输（另一形态：Remote end closed connection without response）。
# 这里给 chat/completions 形请求体开一条**小额**重试通道：固定 2 次重试，退避照
# RETRY_SLEEPS（与限流通道不共用上限——跟读超时通道同款，各记各的账）；2 次后仍
# 404 就如实 raise（配置型 404——URL 真打错——不会被两次退避救活，不会拖成慢死）。
# 其余 4xx（400/401/403/422…）照旧当场抛：语义型错误，重试无意义（白名单外行为
# 逐字节不变）。额度从紧是纪律：防把真配置错拖成慢死。
NOT_FOUND_RETRY_LIMIT = 2

# 批 62：模型返回的 tool_call 参数 JSON 被截断（多半是 content 太长）时，
# 同一轮**再问一次**，并把这条提示塞进本轮消息；不直接把整单判死（批 55
# bun-sourcemap-leak 第 84 次调用即因此拿 AGT-05 终止）。
TRUNCATION_HINT = (
    "【工具参数被截断】上一次 tool_call 的 arguments 不是完整 JSON（内容太长被截断）。"
    "请缩短参数：先落最小可运行版本，或用更短的内容分次写（write_file 先写骨架，"
    "再用 edit_file 补关键片段）；不要一次塞入整份大文件。现在请重新发出这次工具调用。"
)

# 本文件最近一次 HTTP 调用的传输层重试次数（0＝没重试）；`complete()` 抄进响应，
# 网关按需落账，跑批时可直接从 ledger 数「这次调用重试过几次」。
LAST_HTTP_RETRIES = 0


def _retry_after(headers) -> float:
    """服务端给的等待时长（`retry-after-ms` 优先，其次 `Retry-After` 秒）。

    实测 opencode 网关在“上游过载”时回 `Retry-After: 3` ＋ `retry-after-ms: 2078`，
    跟着它走比自定的 5/10/20 更贴合；夹在 1–60 秒，防被异常值拖死。
    """
    try:
        raw_ms = headers.get("retry-after-ms") if headers else None
        if raw_ms:
            return max(1.0, min(60.0, float(raw_ms) / 1000.0))
        raw = headers.get("Retry-After") if headers else None
        if raw:
            return max(1.0, min(60.0, float(raw)))
    except (TypeError, ValueError):
        pass
    return 0.0


def _retry_limit() -> int:
    try:
        return max(0, int(os.environ.get("SIH_HTTP_RETRY", "6")))
    except ValueError:
        return 6


#: 请求级重试上限（批㉓ R4）——HTTP 429／5xx／网络类：**同一个请求**就地退避
#: 重发，最多 3 次（进程内，不新起整题）。退避表照 `RETRY_SLEEPS`（5→10→20
#: ＝指数底 5；三档之内即指数增长）。
#:
#: 两层分家（工单 R4 原话「两层各记各账」）：
#:   * **请求级**＝本处：同一个 `ctx_ref` 的那一次调用失败就地重发（计数随死因
#:     落账——`TransportError.request_retries`）；
#:   * **整题级**＝跑批层：整局作废重开（`transport_retry_max`，计数在成绩行
#:     的「传输重试N:」前缀里）。
#: 零输出类**不走**本层（重放同一请求仍空＝确定性）——走整题级熔断（R3）。
REQUEST_RETRY_MAX = 3


def _is_chat_completions(payload) -> bool:
    """请求体是不是 chat/completions 形（`model` ＋ `messages`）。

    批 ⑦：404 只在**这一形**上按传输抖动重试——别的端点／别的体型的 404 一律
    当场抛（配置型 404 不该被重试拖成慢死）。判据只看协议形状（零任务知识）。
    """
    if not isinstance(payload, dict):
        return False
    return (isinstance(payload.get("model"), str)
            and isinstance(payload.get("messages"), list))


#: 在途可见性事件型（批㊷ ②）——照 `model.failed` 的做法：事件型登记在
#: `exec_audit.EXEC2_EVENT_TYPES`（活跑账本的唯一闭集），载荷字段逐个列册。
#:
#: * `model.request_started` ＝ 网络出口**前**（此刻起该请求在途）；
#: * `model.request_finished` ＝ 网络出口**后**（带 `elapsed_ms`——这次请求
#:   在途了多久；终态到达即消警，见 `IN_FLIGHT_TERMINALS`）；
#: * `model.request_backoff` ＝ 退避 `time.sleep` **前**（带 `sleep_s`——让探活
#:   器能区分「在退避」与「卡死」）。
#:
#: 三型都**只加不改**（既有行逐字节不可变）；终态（`model.responded`／
#: `model.failed`）到达即意味着对应在途消警——探活器按账本差集读，不用引擎内轮询。
EVENT_REQUEST_STARTED = "model.request_started"
EVENT_REQUEST_FINISHED = "model.request_finished"
EVENT_REQUEST_BACKOFF = "model.request_backoff"

#: 消警口径：这几型落账即意味着「此前的在途请求已终结」。
IN_FLIGHT_TERMINALS = (EVENT_REQUEST_FINISHED, "model.responded", "model.failed")


def _accepts_kw(func, name: str) -> bool:
    """这个 callable 接不接受某个关键字参数（**签名探测**，不靠 try/except 猜）。

    批㊷ ②：夹具里的假 transport 与第三方端口签名各异（多数没有 `_events`／
    `events`）——硬传会 TypeError 打穿老路。探不出（内置件、Mock 等）就按
    「不传」处理：事件没落账，但**老行为逐字节不变**。
    """
    try:
        params = inspect.signature(func).parameters
    except (TypeError, ValueError):
        return False
    for p in params.values():
        if p.kind is inspect.Parameter.VAR_KEYWORD:
            return True
        if p.name == name and p.kind in (inspect.Parameter.POSITIONAL_OR_KEYWORD,
                                          inspect.Parameter.KEYWORD_ONLY):
            return True
    return False


def provider_accepts_events(provider) -> bool:
    """`provider.complete` 接不接受 `events=` 关键字（网关用；探不出＝不传）。

    剧本端口（scripted-*）与第三方 provider 的 `complete(request)` 只有一参——
    老调用方**一个都不许报错**：不接回调的一律照旧调用（不落事件）。
    """
    complete = getattr(provider, "complete", None)
    return complete is not None and _accepts_kw(complete, "events")


def _http_json(url: str, headers: dict, payload: dict, timeout: int = 120,
               _sleep=time.sleep, _retry: int | None = None,
               _events=None) -> dict:
    # 规范 JSON（sort_keys）＝账上 `last_body` 的同一套序列化：发出去的字节就是被哈希的字节。
    data = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    headers = {"User-Agent": "sih-runtime/0.2", **headers}
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    limit = _retry_limit() if _retry is None else max(0, int(_retry))
    # 批㉓ R4：请求级重试封顶 3 次（429／5xx／网络类；404 与读超时各走各的
    # 通道上限，不受此封顶影响）。封顶只压**环境缺省**那一条路（生产面）；
    # 显式传进来的 `_retry` 是程序级注入口（诊断／夹具），照给的数走——
    # 「各记各的账」那条既有口径（404 用掉自己的额度后 429 仍按自己的上限走）
    # 不受本封顶影响。
    if _retry is None:
        limit = min(limit, REQUEST_RETRY_MAX)
    global LAST_HTTP_RETRIES
    LAST_HTTP_RETRIES = 0
    attempt = 0
    # 读超时／连接断单独计数：上限 TIMEOUT_RETRY_LIMIT（默认首发＋1 次重试），
    # 与 429/5xx 的 `limit` 互不占用。
    timeout_attempt = 0
    # 批 ⑦：404 通道单独计数：上限 NOT_FOUND_RETRY_LIMIT（固定 2 次重试），
    # 与 429/5xx 的 `limit`、读超时的上限三者互不占用。
    notfound_attempt = 0

    def _backoff(seconds: float, why: str) -> None:
        """退避**前**落一条在途事件（带睡秒数）——探活器据此区分「在退避」与「卡死」。"""
        if _events is not None:
            _events(EVENT_REQUEST_BACKOFF, {"sleep_s": round(float(seconds), 3),
                                            "why": str(why)})

    def _retry_transport(*, is_timeout: bool) -> None:
        nonlocal attempt, timeout_attempt
        global LAST_HTTP_RETRIES
        _backoff(RETRY_SLEEPS[min(attempt, len(RETRY_SLEEPS) - 1)], "transport")
        _sleep(RETRY_SLEEPS[min(attempt, len(RETRY_SLEEPS) - 1)])
        attempt += 1
        if is_timeout:
            timeout_attempt += 1
        LAST_HTTP_RETRIES += 1

    def _network_exit():
        """网络出口（带在途事件）：发出去 → 等回包 → 落「请求结束」。

        批㊷ ②：出口**前**落 `model.request_started`（此刻起在途）；出口**后**落
        `model.request_finished`（带 elapsed_ms 与 ok 标志）——失败路径也落，
        保证「每个 started 都有对应 finished」＝终态到达即消警（探活器按账本
        差集读，不靠引擎内轮询）。
        """
        if _events is not None:
            _events(EVENT_REQUEST_STARTED, {"attempt": attempt + 1})
        _t0 = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                out = json.loads(resp.read().decode("utf-8"))
        except BaseException:
            # 出口失败也算「这一趟在途终结」——带 elapsed_ms 如实落账。
            if _events is not None:
                _events(EVENT_REQUEST_FINISHED,
                        {"attempt": attempt + 1,
                         "elapsed_ms": int((time.monotonic() - _t0) * 1000),
                         "ok": False})
            raise
        if _events is not None:
            _events(EVENT_REQUEST_FINISHED,
                    {"attempt": attempt + 1,
                     "elapsed_ms": int((time.monotonic() - _t0) * 1000),
                     "ok": True})
        return out

    while True:
        try:
            return _network_exit()
        except urllib.error.HTTPError as exc:
            # 批 ⑦：404 也是网关抖动形态之一（D 臂第九场 28 局约三分之一死于
            # 传输）——chat/completions 形请求体按传输重试：小额度（固定 2 次），
            # 退避照 RETRY_SLEEPS（不套 Retry-After：那不是限流语义）。2 次后
            # 仍 404 → 落回下面的 raise（如实——配置型 404 不会被退避救活）。
            if (exc.code == 404 and notfound_attempt < NOT_FOUND_RETRY_LIMIT
                    and _is_chat_completions(payload)):
                _backoff(RETRY_SLEEPS[min(attempt, len(RETRY_SLEEPS) - 1)], "not_found")
                _sleep(RETRY_SLEEPS[min(attempt, len(RETRY_SLEEPS) - 1)])
                attempt += 1
                notfound_attempt += 1
                LAST_HTTP_RETRIES += 1
                continue
            # 只有限流与 5xx 值得重试；其余 4xx 是真错（钥匙／模型名／请求体）。
            if exc.code not in RETRY_CODES or attempt >= limit:
                # 账上只留 "Too Many Requests" 判不了因：把服务端原文（如
                # `[overloaded] the server is overloaded`）一起带上去。
                try:
                    body = exc.read().decode("utf-8", "replace")[:200]
                except (OSError, AttributeError):
                    body = ""
                reason = f"{exc.reason}｜{body}" if body else str(exc.reason)
                raise urllib.error.HTTPError(exc.url, exc.code, reason,
                                             exc.headers, None) from None
            # 服务端说等多久就等多久（有 header 时），没有才用自定退避。
            _backoff(_retry_after(exc.headers)
                     or RETRY_SLEEPS[min(attempt, len(RETRY_SLEEPS) - 1)], "retryable")
            _sleep(_retry_after(exc.headers)
                   or RETRY_SLEEPS[min(attempt, len(RETRY_SLEEPS) - 1)])
            attempt += 1
            LAST_HTTP_RETRIES += 1
        except urllib.error.URLError as exc:
            is_timeout = isinstance(getattr(exc, "reason", None),
                                    (TimeoutError, ConnectionError))
            if is_timeout:
                if timeout_attempt >= TIMEOUT_RETRY_LIMIT - 1:
                    raise
            elif attempt >= limit:
                raise
            _retry_transport(is_timeout=is_timeout)
        except (TimeoutError, ConnectionError):
            # 读超时／连接断在 urlopen 之后抛（不是 URLError 包着），同样是传输层。
            if timeout_attempt >= TIMEOUT_RETRY_LIMIT - 1:
                raise
            _retry_transport(is_timeout=True)


# ---------------------------------------------------------------------------
# 批 62：传输层三格式（wire×stream 出口归一）
#
# 定性：**传输格式完备性＝agent runtime 的本分能力**，不是场景化补丁。
# provider 行声明选用哪种协议（`wire`）与哪种传输态（`stream`），引擎**不为任何
# 特定通道定制**——换一家供应商只改数据件（providers.toml），不改代码。
#
#   * `openai`（缺省）：非流式 JSON（`_http_json`，老路逐字节不变）＋
#     SSE 流式（`_http_sse`，`"stream": true`）；
#   * `anthropic`：`/v1/messages` 协议形（`_http_anthropic`，非流式＋SSE 双态）。
#
# **出口归一**：两协议 × 两传输态的产出，一律归一成**与非流式 openai 同形**的
# 回包（`choices[0].message` ＋ `finish_reason` ＋ `usage`）——下游解析器、
# 渲染器、契约面**零改动**。
# ---------------------------------------------------------------------------

#: 传输协议（wire）闭集——provider 行声明选用哪种出口协议。
WIRE_OPENAI = "openai"
WIRE_ANTHROPIC = "anthropic"
WIRE_KINDS = (WIRE_OPENAI, WIRE_ANTHROPIC)

#: anthropic 协议的头版本（协议常量，不是配置项）。
ANTHROPIC_VERSION = "2023-06-01"

#: anthropic 协议**要求**请求带 `max_tokens`（协议层的硬性要求）——这不是引擎
#: 替模型定输出额度（席卡级生成顶的裁定不变），只是把协议要的字段补齐。
ANTHROPIC_DEFAULT_MAX_TOKENS = 4096

#: 两协议的消息面地址后缀（协议翻译层用）。
OPENAI_CHAT_PATH = "/chat/completions"
ANTHROPIC_MESSAGES_PATH = "/v1/messages"

#: anthropic `stop_reason` → openai `finish_reason`（协议对照表；表外按 `stop` 记）。
_ANTHROPIC_STOP_MAP = {
    "end_turn": "stop",
    "stop_sequence": "stop",
    "tool_use": "tool_calls",
    "max_tokens": "length",
    "refusal": "content_filter",
    "pause_turn": "stop",
}


def _anthropic_tools(specs) -> list[dict]:
    """OpenAI 工具表 → Anthropic 工具表（`input_schema` 形）。

    openai：`{"type":"function","function":{"name","description","parameters"}}`；
    anthropic：`{"name","description","input_schema"}`（`parameters` 原样搬成
    `input_schema`，缺省补空对象形）。
    """
    out: list[dict] = []
    for spec in specs or []:
        if not isinstance(spec, dict):
            continue
        fn = spec.get("function")
        fn = fn if isinstance(fn, dict) else spec
        name = str(fn.get("name") or "")
        if not name:
            continue
        row: dict = {"name": name}
        if fn.get("description"):
            row["description"] = str(fn["description"])
        params = fn.get("parameters")
        row["input_schema"] = params if isinstance(params, dict) else {
            "type": "object", "properties": {}}
        out.append(row)
    return out


def _merge_anthropic_messages(messages: list[dict]) -> list[dict]:
    """同角色相邻消息合并成一条（anthropic 要求 user／assistant 角色交替）。"""
    out: list[dict] = []
    for msg in messages:
        if out and out[-1]["role"] == msg["role"]:
            out[-1]["content"].extend(msg["content"])
            continue
        out.append({"role": msg["role"], "content": list(msg["content"])})
    return out


def _anthropic_payload(payload: dict, *, stream: bool = False) -> dict:
    """OpenAI 形请求体 → Anthropic Messages 形请求体（协议翻译层）。

    翻译规则（逐条可对表）：
      * `system` 消息 → **顶层 `system` 字段**（anthropic 形）；
      * `assistant`＋`tool_calls` → `content` 块数组里的 `tool_use` 块
        （`arguments`（JSON 串）→ `input`（对象））；
      * `role=tool` 的工具结果 → `user` 消息里的 `tool_result` 块
        （`tool_call_id` → `tool_use_id`）；
      * 同角色相邻消息**合并**（anthropic 角色交替要求）；
      * `tools` → `{"name","description","input_schema"}`；
      * `temperature`／`max_tokens` 照搬（anthropic 必须有 `max_tokens`，缺则补
        协议缺省）；`tool_choice`／`reasoning_effort` 是 openai 专有键，anthropic
        形**不带**（不带＝用协议缺省，不猜）。
    """
    src = payload if isinstance(payload, dict) else {}
    system_parts: list[str] = []
    messages: list[dict] = []
    for msg in src.get("messages") or []:
        if not isinstance(msg, dict):
            continue
        role = str(msg.get("role") or "")
        content = msg.get("content")
        if role == "system":
            if isinstance(content, str) and content.strip():
                system_parts.append(content)
            continue
        if role == "assistant":
            blocks: list[dict] = []
            if isinstance(content, str) and content:
                blocks.append({"type": "text", "text": content})
            for call in msg.get("tool_calls") or []:
                call = call if isinstance(call, dict) else {}
                fn = call.get("function")
                fn = fn if isinstance(fn, dict) else {}
                raw = fn.get("arguments")
                try:
                    parsed = json.loads(raw or "{}")
                except (json.JSONDecodeError, TypeError):
                    parsed = {"__raw__": raw if isinstance(raw, str) else ""}
                if not isinstance(parsed, dict):
                    parsed = {"__raw__": parsed}
                blocks.append({
                    "type": "tool_use",
                    "id": str(call.get("id") or ""),
                    "name": str(fn.get("name") or ""),
                    "input": parsed,
                })
            if not blocks:
                blocks.append({"type": "text", "text": ""})
            messages.append({"role": "assistant", "content": blocks})
            continue
        if role == "tool":
            text = content if isinstance(content, str) else json.dumps(content, **JSON_OPTS)
            messages.append({
                "role": "user",
                "content": [{
                    "type": "tool_result",
                    "tool_use_id": str(msg.get("tool_call_id") or ""),
                    "content": text,
                }],
            })
            continue
        text = content if isinstance(content, str) else (
            "" if content is None else json.dumps(content, **JSON_OPTS))
        messages.append({"role": "user", "content": [{"type": "text", "text": text}]})
    out: dict = {"model": str(src.get("model") or "")}
    if system_parts:
        out["system"] = "\n\n".join(system_parts)
    out["messages"] = _merge_anthropic_messages(messages)
    try:
        max_tokens = int(src.get("max_tokens") or 0)
    except (TypeError, ValueError):
        max_tokens = 0
    out["max_tokens"] = max_tokens or ANTHROPIC_DEFAULT_MAX_TOKENS
    if src.get("temperature") is not None:
        out["temperature"] = src.get("temperature")
    tools = _anthropic_tools(src.get("tools"))
    if tools:
        out["tools"] = tools
    if stream:
        out["stream"] = True
    return out


def _from_anthropic_message(raw: dict) -> dict:
    """Anthropic 回包 → **openai 形**回包（出口归一的第一跳）。

    产出与非流式 openai 回包**同形**：`choices[0].message`（`content` 文本 ＋
    `tool_calls`）＋ `finish_reason` ＋ `usage`（`total_tokens`／
    `prompt_tokens`／`completion_tokens`）——下游解析器一个都不用改。
    """
    src = raw if isinstance(raw, dict) else {}
    texts: list[str] = []
    calls: list[dict] = []
    for blk in src.get("content") or []:
        if not isinstance(blk, dict):
            continue
        btype = str(blk.get("type") or "")
        if btype == "text":
            texts.append(str(blk.get("text") or ""))
        elif btype == "tool_use":
            payload = blk.get("input")
            if not isinstance(payload, dict):
                payload = {"__raw__": payload}
            calls.append({
                "id": str(blk.get("id") or ""),
                "type": "function",
                "function": {
                    "name": str(blk.get("name") or ""),
                    "arguments": json.dumps(payload, **JSON_OPTS),
                },
            })
    message: dict = {"role": "assistant", "content": "".join(texts)}
    if calls:
        message["tool_calls"] = calls
    stop = str(src.get("stop_reason") or "")
    finish = _ANTHROPIC_STOP_MAP.get(stop, "stop") if stop else ""
    try:
        prompt_tokens = int((src.get("usage") or {}).get("input_tokens") or 0)
    except (TypeError, ValueError, AttributeError):
        prompt_tokens = 0
    try:
        completion_tokens = int((src.get("usage") or {}).get("output_tokens") or 0)
    except (TypeError, ValueError, AttributeError):
        completion_tokens = 0
    usage: dict = {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": prompt_tokens + completion_tokens,
    }
    try:
        cached = int((src.get("usage") or {}).get("cache_read_input_tokens") or 0)
    except (TypeError, ValueError, AttributeError):
        cached = 0
    if cached:
        usage["prompt_tokens_details"] = {"cached_tokens": cached}
    # P0-5：anthropic 回包自带 `model`（服务端回的模型名）——出口归一时**原样带过**，
    # 让快照身份提取在 anthropic 通道也读得到（system_fingerprint／revision 这类
    # openai 系键 anthropic 不给＝不写——键缺席不写，不伪造）。
    out: dict = {"choices": [{"index": 0, "message": message, "finish_reason": finish}],
                 "usage": usage}
    model_name = str(src.get("model") or "").strip()
    if model_name:
        out["model"] = model_name
    return out


def _sse_events(lines) -> list[tuple[str, str]]:
    """SSE 行 → `[(事件类型, 数据文本)]`。

    行形：`event: <类型>` 头行（可省）＋ `data: <数据>` 行；空行＝事件分隔。
    openai 形没有 `event:` 头（类型在数据体的 `type` 字段里），anthropic 形两个
    都有——这里两头都给：类型取 `event:` 头，数据取 `data:` 后的正文。
    """
    out: list[tuple[str, str]] = []
    ev = ""
    for raw in lines or []:
        line = str(raw).rstrip("\r\n")
        if not line.strip():
            ev = ""
            continue
        if line.startswith(":"):
            continue                      # 注释行（心跳）
        if line.startswith("event:"):
            ev = line[len("event:"):].strip()
        elif line.startswith("data:"):
            out.append((ev, line[len("data:"):].strip()))
            ev = ""
    return out


def _assemble_openai_sse(events) -> dict:
    """OpenAI SSE 事件 → openai 形回包（与非流式同形）。

    拼装规则：
      * `delta.content` 逐片拼成一条 `content`（`delta.reasoning_content` 同理
        拼成 `reasoning_content`，让回包判别位读得出推理侧）；
      * `delta.tool_calls` 按 `index` 归位（同一条工具调用的 `id`／`name` 取首片，
        `arguments` **逐片接龙**——分片参数拼不成对象是这类通道最常见的病）；
      * `finish_reason` 取最后一个非空值；`usage` 取最后一块给了 usage 的片。

    残流（既无 `[DONE]` 哨兵又无 `finish_reason`）＝**判错**：回一个没有 choices
    的破包，让上层按「响应畸形」落结构化死因（不静默当空回交卷）。
    """
    content_parts: list[str] = []
    reasoning_parts: list[str] = []
    slots: dict[int, dict] = {}
    finish = ""
    usage: dict = {}
    # P0-5：SSE 片里的快照身份（OpenAI 系流式每片头都带 `model`／可选
    # `system_fingerprint`）——片内非空即抄，逐片覆盖（末片为准，与 usage 同口径）。
    identity: dict = {}
    done = False
    for _ev, data in events or []:
        if data == "[DONE]":
            done = True
            break
        try:
            obj = json.loads(data)
        except (json.JSONDecodeError, TypeError):
            continue
        if not isinstance(obj, dict):
            continue
        identity.update(response_identity(obj))
        for choice in obj.get("choices") or []:
            if not isinstance(choice, dict):
                continue
            delta = choice.get("delta")
            if not isinstance(delta, dict):
                delta = choice.get("message") if isinstance(choice.get("message"), dict) else {}
            piece = delta.get("content")
            if piece:
                content_parts.append(str(piece))
            reasoning = delta.get("reasoning_content")
            if reasoning is None:
                reasoning = delta.get("reasoning")
            if reasoning:
                reasoning_parts.append(str(reasoning))
            for call in delta.get("tool_calls") or []:
                if not isinstance(call, dict):
                    continue
                try:
                    idx = int(call.get("index") or 0)
                except (TypeError, ValueError):
                    idx = 0
                slot = slots.setdefault(idx, {"id": "", "name": "", "arguments": ""})
                if call.get("id"):
                    slot["id"] = str(call["id"])
                fn = call.get("function")
                fn = fn if isinstance(fn, dict) else {}
                if fn.get("name"):
                    slot["name"] = str(fn["name"])
                if fn.get("arguments"):
                    slot["arguments"] += str(fn["arguments"])
            if choice.get("finish_reason"):
                finish = str(choice["finish_reason"])
        if isinstance(obj.get("usage"), dict) and obj["usage"]:
            usage = obj["usage"]
    if not done and not finish:
        return {"_stream_error": "OpenAI SSE 残流：未收到 [DONE] 哨兵且无 finish_reason",
                "choices": []}
    message: dict = {"role": "assistant", "content": "".join(content_parts)}
    if reasoning_parts:
        message["reasoning_content"] = "".join(reasoning_parts)
    calls: list[dict] = []
    for idx in sorted(slots):
        slot = slots[idx]
        calls.append({
            "id": slot["id"] or f"call_{idx}",
            "type": "function",
            "function": {"name": slot["name"],
                         "arguments": slot["arguments"] or "{}"},
        })
    if calls:
        message["tool_calls"] = calls
    raw: dict = {"choices": [{"index": 0, "message": message, "finish_reason": finish}]}
    if usage:
        raw["usage"] = usage
    if identity:
        raw.update(identity)
    return raw


def _assemble_anthropic_sse(events) -> dict:
    """Anthropic SSE 事件 → anthropic 形回包（与非流式同形）。

    拼装规则：`message_start` 取回包骨架（id／model／初始 usage）；`content_block_start`
    开块（`text` 块／`tool_use` 块）；`content_block_delta` 增量（`text_delta` 拼文本、
    `input_json_delta` 拼工具参数的**半截 JSON**）；`content_block_stop` 收块（工具
    参数的半截 JSON 在此刻合成对象）；`message_delta` 取 `stop_reason` 与末了 usage；
    `message_stop` 收尾。残流（无 `message_stop` 且无 `stop_reason`）＝判错。
    """
    head: dict = {}
    blocks: dict[int, dict] = {}
    order: list[int] = []
    stop_reason = ""
    usage: dict = {}
    stopped = False
    for ev, data in events or []:
        if data == "[DONE]":
            break
        try:
            obj = json.loads(data)
        except (json.JSONDecodeError, TypeError):
            continue
        if not isinstance(obj, dict):
            continue
        etype = str(obj.get("type") or ev or "")
        if etype == "message_start":
            m = obj.get("message")
            m = m if isinstance(m, dict) else {}
            head = {
                "id": str(m.get("id") or ""),
                "type": "message",
                "role": str(m.get("role") or "assistant"),
                "model": str(m.get("model") or ""),
                "content": [],
                "stop_reason": None,
                "stop_sequence": m.get("stop_sequence"),
                "usage": dict(m.get("usage") or {}) if isinstance(m.get("usage"), dict) else {},
            }
        elif etype == "content_block_start":
            try:
                idx = int(obj.get("index") or 0)
            except (TypeError, ValueError):
                idx = len(order)
            cb = obj.get("content_block")
            cb = cb if isinstance(cb, dict) else {}
            btype = str(cb.get("type") or "text")
            if btype == "tool_use":
                blk = {"type": "tool_use", "id": str(cb.get("id") or ""),
                       "name": str(cb.get("name") or ""),
                       "input": cb.get("input") if isinstance(cb.get("input"), dict) else {}}
            else:
                blk = {"type": btype, "text": str(cb.get("text") or "")}
            blocks[idx] = blk
            order.append(idx)
        elif etype == "content_block_delta":
            try:
                idx = int(obj.get("index") or 0)
            except (TypeError, ValueError):
                continue
            blk = blocks.get(idx)
            if blk is None:
                continue
            delta = obj.get("delta")
            delta = delta if isinstance(delta, dict) else {}
            dtype = str(delta.get("type") or "")
            if dtype == "text_delta" or (not dtype and "text" in delta):
                blk["text"] = str(blk.get("text") or "") + str(delta.get("text") or "")
            elif dtype == "input_json_delta":
                blk["__partial__"] = (str(blk.get("__partial__") or "")
                                      + str(delta.get("partial_json") or ""))
            elif dtype == "thinking_delta":
                blk["thinking"] = (str(blk.get("thinking") or "")
                                   + str(delta.get("thinking") or ""))
        elif etype == "content_block_stop":
            try:
                idx = int(obj.get("index") or 0)
            except (TypeError, ValueError):
                continue
            blk = blocks.get(idx)
            if blk is None:
                continue
            if blk.get("type") == "tool_use":
                partial = str(blk.pop("__partial__", "") or "")
                if partial.strip():
                    try:
                        parsed = json.loads(partial)
                    except (json.JSONDecodeError, TypeError):
                        parsed = {"__raw__": partial}
                    if not isinstance(parsed, dict):
                        parsed = {"__raw__": parsed}
                    blk["input"] = parsed
        elif etype == "message_delta":
            delta = obj.get("delta")
            delta = delta if isinstance(delta, dict) else {}
            if delta.get("stop_reason"):
                stop_reason = str(delta["stop_reason"])
            if isinstance(obj.get("usage"), dict):
                usage.update(obj["usage"])
        elif etype == "message_stop":
            stopped = True
    if not stopped and not stop_reason:
        return {"_stream_error": "Anthropic SSE 残流：未收到 message_stop 且无 stop_reason",
                "content": []}
    raw = dict(head)
    raw["content"] = [{k: v for k, v in blocks[i].items() if k != "__partial__"}
                      for i in sorted(order)]
    raw["stop_reason"] = stop_reason or head.get("stop_reason")
    final_usage = dict(head.get("usage") or {})
    final_usage.update(usage)
    raw["usage"] = final_usage
    return raw


def _base_from_openai_url(url: str) -> str:
    """openai 形地址 → base（摘掉 `/chat/completions` 尾段）。"""
    text = str(url or "")
    if text.endswith(OPENAI_CHAT_PATH):
        return text[: -len(OPENAI_CHAT_PATH)]
    return text


def _anthropic_messages_endpoint(base_url: str) -> str:
    """base → anthropic messages 形地址（协议翻译层）。

    `…/v1` 形态的 base 摘掉 `/v1` 再接 `/v1/messages`（与 openai 侧 `base_url`
    带 `/v1` 的写法对齐），其余形态原样接尾段。
    """
    base = str(base_url or "").rstrip("/")
    if base.endswith("/v1"):
        base = base[: -len("/v1")]
    return base + ANTHROPIC_MESSAGES_PATH


def _anthropic_headers(headers: dict) -> dict:
    """openai 形请求头 → anthropic 形请求头（协议翻译层）。

    钥匙从 `Authorization: Bearer K` 搬进 `x-api-key: K`，并补 `anthropic-version`
    头；其余头（`Content-Type`、`x-opencode-session`）原样带过去。
    """
    out: dict = {}
    for key, value in (headers or {}).items():
        if str(key).lower() == "authorization":
            text = str(value)
            token = text[7:].strip() if text[:7].lower() == "bearer " else text.strip()
            out["x-api-key"] = token
        else:
            out[key] = value
    out["anthropic-version"] = ANTHROPIC_VERSION
    return out


def _wire_payload(built: dict, wire: str, stream: bool) -> dict:
    """渲染结果 → 本 wire 的真身（协议翻译层）。

    缺省组合（openai×非流）＝**原样返回 built**（一个字节都不动——老路零变化）；
    openai×流＝体里补 `"stream": true`＋`"stream_options": {"include_usage": true}`
    （bench-feedback-fix：流式末片带 usage，token 账不靠估算兜底；服务端不回时
    端口面按既有估算口径记账——见 `complete()`）；anthropic×两态＝整份体翻译成
    anthropic 形。返回体的 `body`／`body_hash` 同步重算——「所见即所哈希」：
    发出去的字节就是被哈希的字节。
    """
    payload = built.get("payload") if isinstance(built, dict) else None
    payload = payload if isinstance(payload, dict) else {}
    if wire == WIRE_ANTHROPIC:
        payload = _anthropic_payload(payload, stream=bool(stream))
    elif stream:
        payload = {**payload, "stream": True,
                   "stream_options": {"include_usage": True}}
    else:
        return built
    body = json.dumps(payload, **JSON_OPTS)
    return {**built, "payload": payload, "body": body,
            "body_hash": hashlib.sha256(body.encode("utf-8")).hexdigest()}


def _http_sse_lines(url: str, headers: dict, data: bytes, payload=None,
                    timeout: int = 120, _sleep=time.sleep, _retry: int | None = None,
                    _events=None) -> bytes:
    """SSE 家族的出口：POST 出去，把回包**按行**读回来（openai `data:` 行／
    anthropic `event:`＋`data:` 事件行）。

    退避语义照 `_http_json`（429／5xx／网络类退避重发；404 按 chat/completions 形
    走单独的小额度；读超时／连接断各有各的上限）——**已读出字节后不重发**（重发
    会把半截流拼成两遍）。在途事件也照旧：出口前 `model.request_started`、出口后
    `model.request_finished`、退避前 `model.request_backoff`（**不加新事件类型**）。
    """
    headers = {"User-Agent": "sih-runtime/0.2", **headers}
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    limit = _retry_limit() if _retry is None else max(0, int(_retry))
    if _retry is None:
        limit = min(limit, REQUEST_RETRY_MAX)
    global LAST_HTTP_RETRIES
    LAST_HTTP_RETRIES = 0
    attempt = 0
    timeout_attempt = 0
    notfound_attempt = 0

    def _backoff(seconds: float, why: str) -> None:
        if _events is not None:
            _events(EVENT_REQUEST_BACKOFF, {"sleep_s": round(float(seconds), 3),
                                            "why": str(why)})

    def _retry_transport(*, is_timeout: bool) -> None:
        nonlocal attempt, timeout_attempt
        global LAST_HTTP_RETRIES
        _backoff(RETRY_SLEEPS[min(attempt, len(RETRY_SLEEPS) - 1)], "transport")
        _sleep(RETRY_SLEEPS[min(attempt, len(RETRY_SLEEPS) - 1)])
        attempt += 1
        if is_timeout:
            timeout_attempt += 1
        LAST_HTTP_RETRIES += 1

    def _network_exit():
        if _events is not None:
            _events(EVENT_REQUEST_STARTED, {"attempt": attempt + 1})
        _t0 = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                out = resp.read()
        except BaseException:
            if _events is not None:
                _events(EVENT_REQUEST_FINISHED,
                        {"attempt": attempt + 1,
                         "elapsed_ms": int((time.monotonic() - _t0) * 1000),
                         "ok": False})
            raise
        if _events is not None:
            _events(EVENT_REQUEST_FINISHED,
                    {"attempt": attempt + 1,
                     "elapsed_ms": int((time.monotonic() - _t0) * 1000),
                     "ok": True})
        return out

    while True:
        try:
            return _network_exit()
        except urllib.error.HTTPError as exc:
            if (exc.code == 404 and notfound_attempt < NOT_FOUND_RETRY_LIMIT
                    and _is_chat_completions(payload)):
                _backoff(RETRY_SLEEPS[min(attempt, len(RETRY_SLEEPS) - 1)], "not_found")
                _sleep(RETRY_SLEEPS[min(attempt, len(RETRY_SLEEPS) - 1)])
                attempt += 1
                notfound_attempt += 1
                LAST_HTTP_RETRIES += 1
                continue
            if exc.code not in RETRY_CODES or attempt >= limit:
                try:
                    body = exc.read().decode("utf-8", "replace")[:200]
                except (OSError, AttributeError):
                    body = ""
                reason = f"{exc.reason}｜{body}" if body else str(exc.reason)
                raise urllib.error.HTTPError(exc.url, exc.code, reason,
                                             exc.headers, None) from None
            _backoff(_retry_after(exc.headers)
                     or RETRY_SLEEPS[min(attempt, len(RETRY_SLEEPS) - 1)], "retryable")
            _sleep(_retry_after(exc.headers)
                   or RETRY_SLEEPS[min(attempt, len(RETRY_SLEEPS) - 1)])
            attempt += 1
            LAST_HTTP_RETRIES += 1
        except urllib.error.URLError as exc:
            is_timeout = isinstance(getattr(exc, "reason", None),
                                    (TimeoutError, ConnectionError))
            if is_timeout:
                if timeout_attempt >= TIMEOUT_RETRY_LIMIT - 1:
                    raise
            elif attempt >= limit:
                raise
            _retry_transport(is_timeout=is_timeout)
        except (TimeoutError, ConnectionError):
            if timeout_attempt >= TIMEOUT_RETRY_LIMIT - 1:
                raise
            _retry_transport(is_timeout=True)


def _http_sse(url: str, headers: dict, payload: dict, timeout: int = 120,
              _sleep=time.sleep, _retry: int | None = None, _events=None) -> dict:
    """OpenAI SSE 出口（wire=openai × stream=true）。

    发出去的字节＝`render()` 定稿的那份（`"stream": true` 已在体里）——本函数只
    做**读与拼**：把 `data:` 行拼成与非流式 openai 回包**同形**的 dict。
    """
    data = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    raw = _http_sse_lines(url, headers, data, payload=payload, timeout=timeout,
                          _sleep=_sleep, _retry=_retry, _events=_events)
    events = _sse_events(raw.decode("utf-8", "replace").splitlines())
    return _assemble_openai_sse(events)


def _http_anthropic(url: str, headers: dict, payload: dict, timeout: int = 120,
                    _sleep=time.sleep, _retry: int | None = None,
                    _events=None) -> dict:
    """Anthropic Messages 出口（wire=anthropic；非流式＋SSE 双态）。

    `url`／`headers` 交过来的是**openai 形**（端口面的老路不改）：本函数在协议
    翻译层把它换算成 anthropic 形——地址 `…/chat/completions` → `…/v1/messages`、
    钥匙 `Authorization: Bearer K` → `x-api-key: K`（＋ `anthropic-version` 头）。
    回包（两种态）一律翻译成 **openai 形**——出口归一，下游解析器零改动。
    """
    endpoint = _anthropic_messages_endpoint(_base_from_openai_url(url))
    head = _anthropic_headers(headers)
    if payload.get("stream"):
        data = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
        raw = _http_sse_lines(endpoint, head, data, payload=payload, timeout=timeout,
                              _sleep=_sleep, _retry=_retry, _events=_events)
        events = _sse_events(raw.decode("utf-8", "replace").splitlines())
        return _from_anthropic_message(_assemble_anthropic_sse(events))
    raw = _http_json(endpoint, head, payload, timeout=timeout, _sleep=_sleep,
                     _retry=_retry, _events=_events)
    return _from_anthropic_message(raw)


def probe_target(row: dict, model: str, *, wire: str = "", stream: bool = False,
                 session: str = "probe", prompt: str = "ping", max_tokens: int = 4,
                 key: str | None = None, broker=None, capability: str = "",
                 scope: str = ""):
    """探针目标：按 provider 行声明的 wire/stream 给出 `(url, headers, payload, transport)`。

    与端口面**共用同一套协议翻译**（同一份地址换算、同一份头换算、同一份体翻译）
    ——探针不走另一条路（否则「探通了」不等于「跑得通」）。

    **钥匙面＝broker**（宿主持钥）：本函数**不再直读 env**——探针与端口面共用
    同一把钥匙、同一个取钥门。鉴权行（`auth` ≠ "none"）缺 broker／缺钥匙＝
    **KEY-01 拒**（fail-closed，不静默降级成无钥匙探活）；明确声明
    `auth = "none"` 的本地行＝无鉴权（不发 Authorization 头）。
    """
    wire = str(wire or row.get("wire") or WIRE_OPENAI)
    stream = bool(stream or row.get("stream"))
    base_url = str(row.get("base_url") or "").rstrip("/")
    auth_kind = str(row.get("auth") or "bearer")
    scope = str(scope or row.get("seat") or "")
    key_value = ""
    if key is not None:
        key_value = str(key or "")
    elif auth_kind != "none":
        if broker is None:
            raise ProviderError(
                "KEY-01: 探针行需鉴权但缺 broker——fail-closed（不静默降级成无钥匙探活）")
        try:
            key_value = (broker.resolve(capability, scope) if capability
                         else broker.host_key(scope))
        except BrokerError as exc:
            raise ProviderError(f"KEY-01: 探针钥匙面不在场（{exc}）——fail-closed")
    # 模型名：显式给的（`--model`）优先；否则读 provider 行——provider 行是唯一的账。
    model = str(model or row.get("model") or "")
    headers = {"Content-Type": "application/json", "x-opencode-session": session}
    if key_value:
        headers["Authorization"] = f"Bearer {key_value}"
    url = f"{base_url}{OPENAI_CHAT_PATH}"
    if wire == WIRE_ANTHROPIC:
        payload = _anthropic_payload(
            {"model": model, "messages": [{"role": "user", "content": prompt}],
             "max_tokens": max_tokens}, stream=stream)
        return url, headers, payload, _http_anthropic
    payload = {"model": model, "messages": [{"role": "user", "content": prompt}],
               "max_tokens": max_tokens}
    if stream:
        payload = {**payload, "stream": True}
        return url, headers, payload, _http_sse
    return url, headers, payload, _http_json


class OpenAICompatible:
    """最小适配器：请求/响应映射可注入 transport，便于离线自测。"""

    name = "openai-compatible@1"

    def __init__(self, base_url: str, api_key: str, model: str, transport=None,
                 session: str = "sih", timeout: int = 120, max_tokens: int | None = None,
                 wire: str = WIRE_OPENAI, stream: bool = False):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.session = session
        # 盖章批随修（2026-11-15）：请求时限进工位卡（providers.toml timeout_s）——
        # 缺省 120s 旧行为不变；重思考工位（Q 席本地 vLLM）单回合可远超 120s，
        # 超时＝AGT-05 判死（cageq3 实证：第 19 轮 timed out 整局报废）。
        self.timeout = int(timeout) if int(timeout) > 0 else 120
        # 批 62：传输协议与传输态的声明（provider 行现读）。缺省＝openai×非流
        # ——**老路逐字节不变**（transport 仍是 `_http_json`）。
        self.wire = str(wire or WIRE_OPENAI)
        self.stream = bool(stream)
        if transport:
            self.transport = transport
        elif self.wire == WIRE_ANTHROPIC:
            self.transport = _http_anthropic
        elif self.stream:
            self.transport = _http_sse
        else:
            self.transport = _http_json
        # 生成顶（2026-11-25 用户裁定）：席卡**不得**声明 max_tokens（引擎不替模型
        # 定输出额度）——None＝不设（请求体逐字节不变）。通道保留：用户主动配置时
        # 走这里（显式给正数才进请求体）。
        self.max_tokens = int(max_tokens) if max_tokens else None
        # 批 2a 契约面：complete() 每次都会重设这三项（供 engine 落账／复核）。
        self.last_body = ""            # 最后一轮真正发出去的 HTTP body（规范 JSON 字符串）
        self.last_body_hash = ""       # 它的全宽 sha256（64 hex；CTX-17）
        self.renderer_version = ""     # 渲染器指纹（16 hex；改提示词／模板即变）

    def render(self, request: dict) -> dict:
        """纯渲染（不接网、不改 last_*）：request → 最终 body 与账目，供重放复核。

        批 62：渲染完的 openai 形请求体在**协议翻译层**换成本 wire 的真身
        （anthropic 形／SSE 的 `"stream": true`）——`body`／`body_hash` 跟着重算，
        所见即所哈希。缺省组合原样返回，一个字节不动。
        """
        built = render_request(request, self.model)
        return _wire_payload(built, self.wire, self.stream)

    def complete(self, request: dict, *, events=None) -> dict:
        # 批㊷ ②：`events` ＝在途可见性回调（签名 `_events(type_str, payload_dict)`）。
        # 缺省 None ＝**老路逐字节不变**（不落任何事件）；给了才往下传到
        # transport → `_http_json`（出口前落 started、出口后落 finished、
        # 退避前落 backoff）。transport 不接 `_events` 的（夹具里的假端口、
        # 第三方端口）照旧不传——签名探测，不硬塞。
        #
        # 批 62：工具参数 JSON 截断时同一轮再问一次。重试请求在 `notices` 末尾
        # 追加一条短提示（render 会把它拼成一条 user 消息），不另起一轮、不改
        # 工具表；第二次仍不是完整 JSON 才按 AGT-05 失败。
        global LAST_HTTP_RETRIES
        retried_args = False
        while True:
            if self.max_tokens and "max_tokens" not in request:
                request = {**request, "max_tokens": self.max_tokens}
            built = self.render(request)
            # 「所见即所哈希」：先把**真正要发出去的字节**定稿并记在自己身上，
            # transport 收到的是同一个 payload（_http_json 用同一套规范 JSON）。
            self.last_body = built["body"]
            self.last_body_hash = built["body_hash"]
            self.renderer_version = built["renderer_version"]
            LAST_HTTP_RETRIES = 0
            # 批㊷ ②：在途回调随请求下沉（见上）。transport 认不认 `_events`
            # 靠签名探测——不认就不传（老行为逐字节不变）。
            kw = ({"_events": events}
                  if events is not None and _accepts_kw(self.transport, "_events")
                  else {})
            # 批㉑乙 E1：HTTP 层异常 → **结构化死因**（原文短摘照服务端给，
            # 不改写）——不再让裸异常裸奔到下游（零补丁死 38 题就是裸奔的后果：
            # 引擎零痕迹，账上没一行说清为什么没出字）。
            try:
                raw = self.transport(
                    f"{self.base_url}/chat/completions",
                    {
                        "Content-Type": "application/json",
                        "Authorization": f"Bearer {self.api_key}",
                        "x-opencode-session": request.get("session") or self.session,
                    },
                    built["payload"],
                    timeout=self.timeout,
                    **kw,
                )
            except Exception as exc:                  # noqa: BLE001——传输层死因一律结构化
                # 批㉓ R4：请求级重试次数**随死因一起落账**——两层各记各账
                # （请求级＝同请求退避重发；整题级＝跑批层重开一局）。
                raise TransportError("http", _exc_excerpt(exc),
                                     request_retries=LAST_HTTP_RETRIES) from exc
            try:
                message = raw["choices"][0]["message"]
                if not isinstance(message, dict):
                    raise TypeError(f"message 不是对象：{type(message).__name__}")
            except (KeyError, IndexError, TypeError) as exc:
                # 批㉑乙 E1：响应畸形（choices 空／message 缺）→ 结构化死因
                # （原文短摘＝回包原文的前一段——不猜它该长什么样）。
                raise TransportError(
                    "malformed",
                    f"模型回复形状不对：{_exc_excerpt(exc)}｜回包：{str(raw)[:160]}") from exc
            calls = message.get("tool_calls") or []
            # 批㉓ R1：回包三判别位（finish_reason／reasoning_content 有无／usage）
            # 现读服务端——「推理烧穿」与「服务端空回」从此在账上可分。
            disc = response_discriminators(raw)
            # bench-feedback-fix：reasoning 全文随响应交上层（入物件库，response_ref 可取回）；
            # 账行（model.responded.responded）只留判别位，不塞全文字节。
            reasoning_text = _reasoning_text_of(message)
            if not calls:
                content = message.get("content") or ""
                # 批㉑乙 E1：**模型零输出**（content 空且无 tool_calls）——可观测的
                # 「没出字」。旧路把它当正常 final 交卷（tokens_out=0、补丁空、
                # 账上零痕迹）；现在落结构化死因（下游据此判死因、判重放）。
                #
                # 批㉓ R2：零输出拆两子类（判别位判定，不猜）：
                #   * `truncated`——推理烧穿（finish_reason=length 且推理侧有内容）；
                #   * `empty`——服务端空回包（两者全空）。
                # 死因类闭集同步扩（TRANSPORT_ERROR_KINDS 现读；下游按括号头取类）。
                if not str(content).strip():
                    raise TransportError(
                        zero_output_kind(disc),
                        "模型零输出：content 空且无 tool_calls（可观测的没出字）",
                        discriminators=disc, reasoning_text=reasoning_text)
                response = _final(content)
                break
            # 批 78：一轮可请求多个工具（OpenAI 协议天然支持）。逐个解析；
            # 单条参数 JSON 不完整时不牵连同批其它条——先按批 62 的口径整批
            # 重问一次；仍不完整且**只有这一条**时照旧失败（单调用行为不变），
            # 多条时把坏条标成 skipped，交给引擎跳过并记账。
            parsed: list[dict] = []
            bad: list[dict] = []
            for idx, call in enumerate(calls):
                fn = call.get("function") or {}
                arg_raw = fn.get("arguments")
                try:
                    args = json.loads(arg_raw or "{}")
                    if not isinstance(args, dict):
                        raise ValueError("arguments 不是 JSON 对象")
                except (json.JSONDecodeError, ValueError, TypeError) as exc:
                    row = {
                        "id": str(call.get("id") or f"call_{idx}"),
                        "name": str(fn.get("name") or ""),
                        "arguments": arg_raw if isinstance(arg_raw, str) else "",
                        "args": {},
                        "skipped": True,
                        "error": f"工具参数不是完整 JSON：{exc}",
                    }
                    parsed.append(row)
                    bad.append(row)
                    continue
                parsed.append({
                    "id": str(call.get("id") or f"call_{idx}"),
                    "name": str(fn.get("name") or ""),
                    "arguments": arg_raw if isinstance(arg_raw, str) else "{}",
                    "args": args,
                    "skipped": False,
                })
            if bad and not retried_args:
                retried_args = True
                request = dict(request)
                request["notices"] = list(request.get("notices") or []) + [
                    TRUNCATION_HINT]
                continue
            if bad and len(calls) == 1:
                raise ProviderError(
                    f"工具参数不是 JSON：{bad[0]['arguments']}")
            if len(calls) == 1:
                # 单调用：响应形状与批 62 完全一致（不加 calls 键）。
                one = parsed[0]
                response = _tool(one["name"], one["args"],
                                 say=message.get("content") or "", unc=0.2)
                response["call_id"] = one["id"]
            else:
                # 批 78：多调用——`tool`／`args` 仍指向第一条可执行调用（旧消费者
                # 只读这两个键不会看到空），完整清单在 `calls`。
                valid = [row for row in parsed if not row["skipped"]]
                first = valid[0] if valid else parsed[0]
                response = _tool(first["name"], first["args"],
                                 say=message.get("content") or "", unc=0.2)
                response["calls"] = parsed
            break
        raw_usage = raw.get("usage") if isinstance(raw.get("usage"), dict) else {}
        # bench-feedback-fix：流式服务端可能不回 usage——token 账**不许静默归零**：
        # 流式且回包缺 total_tokens 时不落 `tokens` 键，网关按既有估算口径记账
        # （output_source=estimate、tokens=input_tokens）；非流式老路逐字节不变
        # （无 usage 仍记 tokens=0，与改前一致）。
        usage = {}
        if raw_usage.get("total_tokens") or not self.stream:
            usage["tokens"] = int(raw_usage.get("total_tokens", 0))
        # 批 32：把供应商的用量拆分写全（此前只取 total_tokens，缓存与思考两项被丢）。
        # 口径：`tokens` 保持旧义（总 token），新字段只是**如实抄录**；供应商没给
        # 的字段记 0，不推算、不编（`prompt_tokens` 缺失时也不拿 total−completion 倒推）。
        def _int_field(mapping, key):
            try:
                return max(0, int(mapping.get(key, 0) or 0))
            except (TypeError, ValueError, AttributeError):
                return 0
        usage["prompt_tokens"] = _int_field(raw_usage, "prompt_tokens")
        usage["completion_tokens"] = _int_field(raw_usage, "completion_tokens")
        usage["cached_tokens"] = _int_field(
            raw_usage.get("prompt_tokens_details") or {}, "cached_tokens")
        usage["reasoning_tokens"] = _int_field(
            raw_usage.get("completion_tokens_details") or {}, "reasoning_tokens")
        # 批 32：把完整用量（含拆分字段）随响应交给网关落账；`tokens` 仍在这张表里。
        response["usage"] = usage
        # bench-feedback-fix：reasoning 全文随响应交上层入物件库（final 回合与工具回合
        # 都盖；`model.answered.response_ref` 可取回全文）。账行不塞全文字节。
        if reasoning_text:
            response["reasoning_text"] = reasoning_text
        # 截断／重塑不静默：交回 engine 落账（CTX-03），调用方接口不变。
        response["dropped_history"] = built["dropped_history"]
        response["history_total"] = built["history_total"]
        response["history_kept"] = built["history_kept"]
        response["reshaped"] = built["reshaped"]
        response["renderer_version"] = built["renderer_version"]
        # 批 62：把「传输层重试了几次」与「工具参数是否截断重试过」交给网关，
        # 跑批后能从 ledger 直接数，不靠猜。
        response["http_retries"] = LAST_HTTP_RETRIES
        if retried_args:
            response["tool_args_retried"] = True
        # 批㉓ R1：回包三判别位随响应交给网关落账（`model.responded` 载荷）。
        if disc:
            response["responded"] = disc
        # P0-5（模型快照身份批，2026-12-01）：回包快照身份随响应交给网关落账
        # （`model.responded.model_identity`）。键缺席不写——端点不回身份元数据
        # 时账上没有这个键（「无快照能力」与「快照是 X」在账上分得开；旧账不漂）。
        identity = response_identity(raw)
        if identity:
            response["model_identity"] = identity
        return response


PROVIDERS = {
    "scripted-writer": ScriptedWriter,
    "scripted-verifier": ScriptedVerifier,
    "scripted-self": ScriptedSelf,
    # 施工类批（law/construction-class，2026-11-15）：`--provider scripted`＝
    # 剧本施工工（交付型全链演示端口；真跑冒烟归主编排亲跑）。
    "scripted": ScriptedConstruction,
}


# ---------------------------------------------------------------------------
# 钥匙解析（批 84 真机金标 401 修复）：主模型端口与意图管线端口共用一把钥匙
#
# 判据住法源 core/law/seat-policy.toml：
#   * [resolution].order ＝ ["env", "access"]（钥匙面解析序两级：env → 接入件）；
#   * [schema].keys_rel ＝ ".sih/keys.toml"（接入件落点·机器本地·不进 git）；
#   * [schema].env_prefix ＝ "SIH_SEAT_"（新名 env 约定）；
#   * [schema].registry_root_env ＝ "SIH_SEATS_ROOT"（册子根覆盖·测试与多仓场景）。
#
# env 级内部口径照 py/seats.py 现行顺序（席卡 api_key_env ≡ 接入段 auth_env）：
#   SIH_SEAT_<段名>_API_KEY → 席卡 api_key_env → 接入段 legacy_env.api_key
# 接入件级：接入段的 api_key（暗格）。
#
# **secret 卫生**：本面只把钥匙交给调用方内存——不进 repr／日志／回执／账本／
# 成绩账；调用方自己决定注到哪里（端口面自己读，不落盘）。
# ---------------------------------------------------------------------------


def _repo_root() -> Path | None:
    """仓根＝往上找带 core/law 的那层（与 runtime/sihruntime/budget_policy.py 同算法）。"""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "core" / "law").is_dir():
            return parent
    return None


def seat_policy() -> dict:
    """法源座位政策（core/law/seat-policy.toml）；不在场＝空表（退回 env-only 老路）。"""
    root = _repo_root()
    if root is None:
        return {}
    try:
        import tomllib
        return tomllib.loads(
            (root / "core" / "law" / "seat-policy.toml").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def access_segments(*, root: Path | None = None) -> dict:
    """接入件（.sih/keys.toml）→ {段名: 段}；不在场＝空表（不猜、不造默认钥匙）。"""
    import tomllib
    schema = dict(seat_policy().get("schema") or {})
    # 接入件缺省落点经唤醒面按键取位（键 state_config_secrets 的现名＝同一位置）；
    # 法源 schema.keys_rel 在册时照读它，行为与旧字面串一字不变。
    rel = str(schema.get("keys_rel") or _wake.rel("state_config_secrets"))
    env_root = str(os.environ.get(
        str(schema.get("registry_root_env") or "SIH_SEATS_ROOT"), "") or "").strip()
    base = Path(root) if root is not None else (
        Path(env_root) if env_root else (_repo_root() or Path.cwd()))
    try:
        doc = tomllib.loads((base / rel).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(name): row for name, row in (doc or {}).items() if isinstance(row, dict)}


def host_key_map(*, env: dict | None = None, cards: dict | None = None,
                 segments: dict | None = None, policy: dict | None = None
                 ) -> dict[str, tuple[str, str]]:
    """宿主侧钥匙面：{scope: (钥匙, 来源名)}——**只有宿主侧调它**。

    解析序照法源 seat-policy [resolution].order（env → 接入件）；env 级内部口径照
    现行三条（SIH_SEAT_<段名>_API_KEY → 席卡 api_key_env → 接入段 legacy_env.api_key）；
    接入件级＝接入段的 api_key（暗格）。来源名取法源 [schema].key_sources 闭集
    （env／access-file／absent）——不自造第四值。

    **模型侧不许直读 env／接入件**：钥匙先进 broker 内存（宿主持钥面），
    provider 面只从 broker 取（见 `resolve_api_key(..., broker=...)`）。
    """
    env = dict(os.environ) if env is None else dict(env)
    policy = dict(policy if policy is not None else seat_policy())
    schema = dict(policy.get("schema") or {})
    resolution = dict(policy.get("resolution") or {})
    order = [str(level) for level in (resolution.get("order") or ["env", "access"])]
    source_of = dict(resolution.get("key_source_of") or
                      {"env": "env", "access": "access-file"})
    prefix = str(schema.get("env_prefix") or "SIH_SEAT_")
    cards = dict(cards if cards is not None else {})
    segments = dict(segments if segments is not None else access_segments())
    out: dict[str, tuple[str, str]] = {}
    for name in sorted(set(cards) | set(segments)):
        card = dict(cards.get(name) or {})
        seg = dict(segments.get(name) or {})
        if not seg:
            # 名录行的名字与**席名**不同（`seat = "..."`）时，接入件的段按席名找。
            seg = dict(segments.get(str(card.get("seat") or "")) or {})
        uname = name.upper().replace("-", "_")
        if "env" in order:
            key = str(env.get(f"{prefix}{uname}_API_KEY", "") or "").strip()
            if not key:
                key = str(env.get(str(card.get("api_key_env") or ""), "") or "").strip()
            if not key:
                legacy = dict(seg.get("legacy_env") or {})
                if legacy.get("api_key"):
                    key = str(env.get(str(legacy["api_key"]), "") or "").strip()
            if key:
                out[name] = (key, str(source_of.get("env") or "env"))
        if "access" in order and name not in out:
            key = str(seg.get("api_key") or "").strip()
            if key:
                out[name] = (key, str(source_of.get("access") or "access-file"))
    return out


def host_broker(*, env: dict | None = None, cards: dict | None = None,
                segments: dict | None = None, policy: dict | None = None,
                ttl_seconds: int = 300) -> KeyBroker:
    """宿主侧 broker：现读钥匙面进内存（模型侧不可达；进程退出即失）。

    这就是「网关持钥」的那道门：**钥匙只在 broker 内存里**，provider 面
    （resolve_api_key／probe_target）只从 broker 取，不再各自直读 env／接入件。
    """
    table = host_key_map(env=env, cards=cards, segments=segments, policy=policy)
    return KeyBroker(keys={k: v[0] for k, v in table.items()},
                     sources={k: v[1] for k, v in table.items()},
                     ttl_seconds=int(ttl_seconds))


def resolve_api_key(provider: str, *, card: dict | None = None,
                    env: dict | None = None, segments: dict | None = None,
                    broker=None, capability: str = "",
                    allow_legacy: bool = False) -> tuple[str, str]:
    """provider 的钥匙 → (钥匙, 来源名)。找不到＝("", "absent")。

    **生产路径＝broker**（宿主持钥面）：给了 broker 就只从 broker 取——本函数
    **不再直读 env／接入件**（模型侧不许碰钥匙源）。
    `allow_legacy=True` 才走旧的 env→接入件直读链——**仅宿主侧旧路**
    （跑批器旧调用点与单测用；生产调用点不许开）。

    来源名取法源 [schema].key_sources 闭集（env／access-file／absent）。
    **钥匙值只在本函数的返回值里**——不进日志、不进 repr、不进回执。
    """
    name = str(provider or "").strip()
    if broker is not None:
        try:
            key = (broker.resolve(capability, name) if capability
                   else broker.host_key(name))
        except BrokerError:
            return "", "absent"
        return key, broker.key_source(name)
    if not allow_legacy:
        raise ProviderError(
            "KEY-01: provider 钥匙面缺 broker——fail-closed"
            "（模型侧不直读 env／接入件；宿主持钥面请给 broker=）")
    env = dict(os.environ) if env is None else dict(env)
    card = dict(card or {})
    seg = dict((segments if segments is not None else access_segments()).get(name) or {})
    if not seg:
        seg = dict((segments if segments is not None else access_segments())
                   .get(str(card.get("seat") or "")) or {})
    seg = dict((segments if segments is not None else access_segments()).get(name) or {})
    policy = seat_policy()
    schema = dict(policy.get("schema") or {})
    resolution = dict(policy.get("resolution") or {})
    prefix = str(schema.get("env_prefix") or "SIH_SEAT_")
    order = [str(level) for level in (resolution.get("order") or ["env", "access"])]
    source_of = dict(resolution.get("key_source_of") or
                      {"env": "env", "access": "access-file"})
    uname = name.upper().replace("-", "_")
    if "env" in order:
        key = str(env.get(f"{prefix}{uname}_API_KEY", "") or "").strip()
        if not key:
            key = str(env.get(str(card.get("api_key_env") or "") or "", "") or "").strip()
        if not key:
            legacy = dict(seg.get("legacy_env") or {})
            if legacy.get("api_key"):
                key = str(env.get(str(legacy["api_key"]), "") or "").strip()
        if key:
            return key, str(source_of.get("env") or "env")
    if "access" in order:
        key = str(seg.get("api_key") or "").strip()
        if key:
            return key, str(source_of.get("access") or "access-file")
    return "", "absent"


def make_provider(name: str, **options):
    if name in PROVIDERS:
        return PROVIDERS[name]()
    if name == "openai-compatible":
        return OpenAICompatible(**options)
    raise ProviderError(f"未知模型端口：{name}")
