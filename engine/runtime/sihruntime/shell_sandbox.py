"""模型面 shell 沙箱（P0-2）——判据住 core/law/shell-isolation-policy.toml，代码只求值。

**为什么有这一件**：模型面的 `shell`／`background_job`（``inherit_env=False``）
原先是「字符串级越界检查 + 裸 ``/bin/sh -lc``」——正则拦得住 ``/etc/passwd``
这种明写路径，拦不住符号链接外指、变量间接、命令替换、也不管资源（内存／CPU／
进程数／输出体积／墙钟）。本件把模型面命令送进 **OS 级沙箱**（macOS＝
``sandbox-exec`` 的 Seatbelt profile；Linux＝``bwrap`` 的命名空间）并把五项资源
上限执法到位。

**判据与码的分工**：
  * 上限数值、平台矩阵、profile 模板、路径白／黑根——**住册子**
    ``core/law/shell-isolation-policy.toml``（改上限即改册，随裁定；码里零字面量）。
  * 本件只做机械求值：装 profile、设 rlimit、计字节、数进程、杀组、如实回报。

**失败关闭（fail-closed）**：册缺／键缺／值非法／平台不支持／沙箱不可用
（``sandbox-exec`` 或 ``bwrap`` 不在）＝**拒**（抛 :class:`SandboxError`），
**绝不静默回退到裸 ``/bin/sh``**——回退等于沙箱静默失效。

**两套策略的边界**：验收面（``inherit_env=True``）**不套**本沙箱——验收命令是
封口包线冻结的法定件，不是模型现编的；它照旧走既有验收白名单环境与既有墙钟钳。
"""
from __future__ import annotations 

import os 
import platform 
import resource 
import shutil 
import subprocess 
import threading 
import time 
import tomllib 
from pathlib import Path 
import desk_wake as _wake # noqa: E402  仓位置一律按键取

def __getattr__ (name :str ):
    """模块级位置常量：**用到时再求值**（PEP 562）。

    导入期不取路径——本模块可被不经总台唤醒的路径直接 import（测试侧导法）；
    真用到时由 desk_wake 失败关闭（工具不许自己找仓根）。
    """
    _lazy ={
    'POLICY_FILE':lambda :_wake .path_join ('core_law','shell-isolation-policy.toml'),
    }
    if name in _lazy :
        return _lazy [name ]()
    raise AttributeError (f"module {__name__ !r } has no attribute {name !r }")

__all__ =[
"SandboxError",
"load_policy",
"policy_limits",
"build_plan",
"run_sandboxed",
]


class SandboxError (Exception ):
    """沙箱不可用／册不合口径——一律拒（失败关闭）。"""


    # ---------------------------------------------------------------------------
    # 一、册子定位与读取
    # ---------------------------------------------------------------------------
def _repo_root ()->Path :
    here =Path (__file__ ).resolve ()
    for candidate in here .parents :
        if (candidate /"core"/"law").is_dir ():
            return candidate 
    raise SandboxError (f"找不到仓根（往上没有 core/law）：{here }")


ROOT =_repo_root ()
POLICY_ENV ="SIH_SHELL_ISOLATION_POLICY"

#: 册子缓存（册改即换血——按 mtime 认）。
_CACHE :dict ={"path":None ,"mtime":None ,"doc":None }

#: 上限五项的册内键名（本件只认这五个键，缺一即拒载）。
_LIMIT_KEYS =("memory_mb","cpu_seconds","max_processes",
"max_output_bytes","wall_clock_s")


def policy_path (path :Path |None =None )->Path :
    """册子路径：显式路径 > 环境变量 SIH_SHELL_ISOLATION_POLICY > 仓内默认件。"""
    if path is not None :
        return Path (path )
    env =str (os .environ .get (POLICY_ENV ,"")or "").strip ()
    return Path (env )if env else __getattr__('POLICY_FILE') 


def _validate (doc :dict ,where :str )->dict :
    """装载即验（失败关闭）：段缺／键缺／值非法＝拒载点名。"""
    if not isinstance (doc ,dict ):
        raise SandboxError (f"{where } 不是表")
    limits =doc .get ("limits")
    if not isinstance (limits ,dict ):
        raise SandboxError (f"{where } 缺 [limits] 段")
    for key in _LIMIT_KEYS :
        val =limits .get (key )
        if isinstance (val ,bool )or not isinstance (val ,int ):
            raise SandboxError (
            f"{where } 的 limits.{key } 必须是整数（缺一即拒载）：{val !r }")
        if val <=0 :
            raise SandboxError (f"{where } 的 limits.{key } 必须为正：{val }")
    platforms =doc .get ("platforms")
    if not isinstance (platforms ,dict )or not platforms :
        raise SandboxError (f"{where } 缺 [platforms] 段")
    paths =doc .get ("paths")
    if not isinstance (paths ,dict ):
        raise SandboxError (f"{where } 缺 [paths] 段")
    for key in ("denied_read_roots","temp_roots"):
        val =paths .get (key )
        if not isinstance (val ,list )or not val :
            raise SandboxError (f"{where } 的 paths.{key } 必须是非空数组")
        for item in val :
            if not isinstance (item ,str )or not item .startswith ("/"):
                raise SandboxError (
                f"{where } 的 paths.{key } 只收绝对路径：{item !r }")
                # 设备节点可写面（/dev/null 等）——缺项即拒载：没有它，``2>/dev/null``
                # 这类常规习语会被写禁一刀切打死（面变形了还不自知）。
    literals =paths .get ("write_allow_literals")
    if not isinstance (literals ,list )or not literals :
        raise SandboxError (f"{where } 缺 paths.write_allow_literals（非空数组）")
    for item in literals :
        if not isinstance (item ,str )or not item .startswith ("/"):
            raise SandboxError (
            f"{where } 的 paths.write_allow_literals 只收绝对路径：{item !r }")
            # 法源根写禁（册不可改、不可删）——缺项即拒载：册是下一批的放行尺，
            # 少了这条＝自我提权面敞开。
    regexes =paths .get ("immutable_law_regexes")
    if not isinstance (regexes ,list )or not regexes :
        raise SandboxError (f"{where } 缺 paths.immutable_law_regexes（非空数组）")
    for item in regexes :
        if not isinstance (item ,str )or not item .strip ():
            raise SandboxError (
            f"{where } 的 paths.immutable_law_regexes 只收非空字符串：{item !r }")
    profiles =doc .get ("profiles")
    if not isinstance (profiles ,dict )or "macos"not in profiles :
        raise SandboxError (f"{where } 缺 [profiles.macos] 段")
    macos_tpl =(profiles .get ("macos")or {}).get ("template")
    if not isinstance (macos_tpl ,str )or not macos_tpl .strip ():
        raise SandboxError (f"{where } 的 profiles.macos.template 为空")
    backends =doc .get ("backends")
    if not isinstance (backends ,dict )or "bwrap"not in backends :
        raise SandboxError (f"{where } 缺 [backends.bwrap] 段")
    return doc 


def load_policy (path :Path |None =None )->dict :
    """读册（带缓存）——装载即验，坏件即拒（失败关闭，不猜、不降级）。"""
    target =policy_path (path )
    try :
        mtime =target .stat ().st_mtime_ns 
    except OSError as exc :
        raise SandboxError (f"沙箱册读不了（fail-closed）：{target }：{exc }")from exc 
    if _CACHE ["path"]==target and _CACHE ["mtime"]==mtime :
        return _CACHE ["doc"]
    try :
        doc =tomllib .loads (target .read_text (encoding ="utf-8"))
    except (OSError ,UnicodeDecodeError ,tomllib .TOMLDecodeError )as exc :
        raise SandboxError (f"沙箱册读不了（fail-closed）：{target }：{exc }")from exc 
    doc =_validate (doc ,str (target ))
    _CACHE .update ({"path":target ,"mtime":mtime ,"doc":doc })
    return doc 


def policy_limits (doc :dict |None =None )->dict :
    """五项上限的机械视图（字节／秒／个）——数值全部来自册子，码里零字面量。"""
    doc =doc if doc is not None else load_policy ()
    limits =doc ["limits"]
    return {
    "memory_bytes":int (limits ["memory_mb"])*1024 *1024 ,
    "memory_mb":int (limits ["memory_mb"]),
    "cpu_seconds":int (limits ["cpu_seconds"]),
    "max_processes":int (limits ["max_processes"]),
    "max_output_bytes":int (limits ["max_output_bytes"]),
    "wall_clock_s":int (limits ["wall_clock_s"]),
    }


    # ---------------------------------------------------------------------------
    # 二、平台与后端装配
    # ---------------------------------------------------------------------------
def _system ()->str :
    return str (platform .system ()or "").strip ().lower ()


def _toolchain_roots ()->list [Path ]:
    """工具链可读根——从 PATH 现抽（不写死主机路径）。

    只把 PATH 目录本身放行不够：pyenv 之类的 shim 目录只是入口，真解释器在
    工具链树的另一层（``…/.pyenv/versions/<ver>/bin/python3``）。故把 PATH 目录
    在**家目录之下**的祖先一并纳入（到家目录为止——不把家目录整个打开）。
    """
    roots :list [Path ]=[]
    raw =str (os .environ .get ("PATH","")or "")
    home =str (os .path .expanduser ("~")or "").strip ()
    for item in raw .split (os .pathsep ):
        item =item .strip ()
        if not item :
            continue 
        try :
            p =Path (item ).resolve ()
        except OSError :
            continue 
        if not p .is_dir ():
            continue 
        if p not in roots :
            roots .append (p )
            # 祖先链：停在「家目录之内、家目录本身之外」那一层。
        for parent in p .parents :
            text =str (parent )
            if not home or not text .startswith (home .rstrip ("/")+"/"):
                break 
            if parent not in roots :
                roots .append (parent )
    return roots 


def _home_dir ()->Path :
    home =str (os .path .expanduser ("~")or "").strip ()
    if not home .startswith ("/"):
        raise SandboxError (
        f"家目录不可判（{home !r }）——家目录禁读规则缺了就不许开沙箱（失败关闭）")
    return Path (home )


def _subpath_clause (roots :list [Path ])->str :
    """路径子句串：``(subpath "X")`` 逐根一条（Seatbelt 语法，码只拼不改判据）。"""
    out =[]
    for root in roots :
        text =str (root )
        if not text .startswith ("/"):
            continue 
        out .append (f'(subpath "{text }")')
    return " ".join (out )


def _literal_clause (paths :list [str ])->str :
    """字面量子句串：``(literal "X")`` 逐个一条（/dev/null 这类设备节点）。"""
    out =[]
    for item in paths :
        text =str (item )
        if not text .startswith ("/"):
            continue 
        out .append (f'(literal "{text }")')
    return " ".join (out )


def _law_roots (workspace :Path )->list [Path ]:
    """法源根（册所在目录）——沙箱内写禁。

    三处都护：① 代码所在仓的 ``core/law``（真身册）② 工作区内的 ``core/law``
    （另一个工作树的册）③ 现读册件本身（册被显式指到别处时）。
    **为什么必须护**：册是下一批的放行尺——模型能改尺就等于给自己发权限
    （放宽上限、换掉禁读根），故改册／删册在沙箱内一律拒。
    """
    roots :list [Path ]=[]
    for candidate in (ROOT /"core"/"law",workspace /"core"/"law"):
        try :
            resolved =Path (candidate ).resolve ()
        except OSError :
            continue 
        if resolved .is_dir ()and resolved not in roots :
            roots .append (resolved )
    return roots 


def _home_tree ()->Path :
    """家目录树根（macOS＝/Users，Linux＝/home）——整棵树禁读。

    只禁本家目录不够：他人目录（/Users/<别人>）同样是私域。工具链与工作区
    另开后读子句覆盖（Seatbelt 取末条命中）。
    """
    home =_home_dir ()
    parent =home .parent 
    if str (parent )=="/"or parent ==home :
        return home 
    return parent 


def _macos_profile (doc :dict ,workspace :Path )->str :
    """按册内模板机械展开 Seatbelt profile（占位符只做替换，判据不住码）。"""
    tmp_roots =[Path (p )for p in doc ["paths"]["temp_roots"]]
    toolchain =_toolchain_roots ()
    law_roots =_law_roots (workspace )
    template =doc ["profiles"]["macos"]["template"]
    subs ={
    "__WRITE_WORKSPACE__":_subpath_clause ([workspace ]),
    "__WRITE_SCOPE__":_subpath_clause (tmp_roots ),
    "__WRITE_LITERALS__":_literal_clause (
    list (doc ["paths"].get ("write_allow_literals")or [])),
    "__WRITE_DENY__":_law_deny_clauses (doc ,law_roots ),
    "__READ_HOME__":_subpath_clause ([_home_tree ()]),
    "__READ_SCOPE__":_subpath_clause ([workspace ]+toolchain ),
    }
    profile =template 
    for token ,value in subs .items ():
        profile =profile .replace (token ,value )
        # 册里点名的禁读根（系统敏感面）：追加在末尾——Seatbelt 取末条命中者，
        # 故追加＝禁读不被前面的放行覆盖。
    denied =" ".join (f'(subpath "{p }")'for p in doc ["paths"]["denied_read_roots"])
    if denied :
        profile =profile .rstrip ()+f"\n(deny file-read* {denied })\n"
    return profile 


def _law_deny_clauses (doc :dict ,law_roots :list [Path ])->str :
    """法源根写禁子句——册不可改、不可删（自我提权面封死）。"""
    clauses :list [str ]=[]
    for root in law_roots :
        clauses .append (f'(subpath "{root }")')
    for pattern in doc ["paths"].get ("immutable_law_regexes")or []:
        clauses .append (f'(regex "{pattern }")')
        # 现读册件本身（显式路径指过来时，册可能不在 core/law 下）。
    try :
        clauses .append (f'(literal "{policy_path ().resolve ()}")')
    except OSError :
        pass 
    return " ".join (clauses )


def _bwrap_argv (doc :dict ,workspace :Path )->list [str ]:
    """Linux 后端 argv（bwrap）——按册装配，缺目录者跳过。"""
    backend =doc ["backends"]["bwrap"]
    exe =str (backend .get ("exe")or "bwrap")
    argv =[exe ]
    if bool (backend .get ("unshare_all",True )):
        argv .append ("--unshare-all")
    if bool (backend .get ("die_with_parent",True )):
        argv .append ("--die-with-parent")
    proc_root =str (backend .get ("proc")or "/proc")
    dev_root =str (backend .get ("dev")or "/dev")
    argv +=["--proc",proc_root ,"--dev",dev_root ]
    bind_roots :list [Path ]=[workspace ]
    bind_roots +=[Path (p )for p in doc ["paths"]["temp_roots"]]
    seen :set [str ]=set ()
    for root in bind_roots :
        text =str (root )
        if text in seen :
            continue 
        seen .add (text )
        if not Path (text ).exists ():
            continue 
        argv +=["--bind",text ,text ]
        # 工具链与系统面：**只读**绑定（与 macOS 面同语义——工具链可读不可写）。
    for root in _toolchain_roots ():
        text =str (root )
        if text in seen :
            continue 
        seen .add (text )
        if not Path (text ).exists ():
            continue 
        argv +=["--ro-bind",text ,text ]
    for raw in backend .get ("ro_bind_roots",[]):
        text =str (raw )
        if not text .startswith ("/")or not Path (text ).exists ():
            continue 
        argv +=["--ro-bind",text ,text ]
        # root 专属根：只在以 root 身份跑时绑（非 root 绑它没意义）。
    if os .geteuid ()==0 :
        for raw in backend .get ("root_only_bind_roots",[]):
            text =str (raw )
            if not text .startswith ("/")or not Path (text ).exists ():
                continue 
            argv +=["--ro-bind",text ,text ]
            # 法源根只读绑定：放在工作区可写绑定**之后**——bwrap 按序施加，后者覆盖
            # 前者，故册在沙箱内不可写（与 macOS 面同语义：册不可改、不可删）。
    if bool (backend .get ("law_ro_bind",True )):
        for root in _law_roots (workspace ):
            argv +=["--ro-bind",str (root ),str (root )]
    return argv 


def build_plan (doc :dict |None =None ,workspace :Path |None =None )->dict :
    """装配本机可执行路径——**平台不支持／沙箱不可用即拒**（不伪装支持）。"""
    doc =doc if doc is not None else load_policy ()
    workspace =Path (workspace or Path .cwd ()).resolve ()
    system =_system ()
    backends =doc .get ("platforms")or {}
    if system =="darwin":
        name =str (backends .get ("macos")or "").strip ()
        if name !="sandbox-exec":
            raise SandboxError (
            f"本机（macOS）册内后端不是 sandbox-exec：{name !r }——模型 shell 拒（失败关闭）")
        exe =shutil .which ("sandbox-exec")or "/usr/bin/sandbox-exec"
        if not Path (exe ).exists ():
            raise SandboxError (
            "沙箱不可用：找不到 sandbox-exec——模型 shell 拒（失败关闭，不回退裸 shell）")
        profile =_macos_profile (doc ,workspace )
        return {"backend":"sandbox-exec","executable":exe ,
        "argv":[exe ,"-p",profile ],
        "profile":profile ,"workspace":str (workspace )}
    if system =="linux":
        name =str (backends .get ("linux")or "").strip ()
        if name !="bwrap":
            raise SandboxError (
            f"本机（Linux）册内后端不是 bwrap：{name !r }——模型 shell 拒（失败关闭）")
        exe =shutil .which ("bwrap")
        if not exe :
            raise SandboxError (
            "沙箱不可用：找不到 bwrap——模型 shell 拒（失败关闭，不回退裸 shell）")
        argv =_bwrap_argv (doc ,workspace )
        return {"backend":"bwrap","executable":exe ,"argv":argv ,
        "profile":"","workspace":str (workspace )}
    raise SandboxError (
    f"本机平台不支持模型 shell 沙箱（{system or '未知'}）——拒（不伪装支持，不回退裸 shell）")


    # ---------------------------------------------------------------------------
    # 三、资源核（内存／CPU／进程数／输出体积／墙钟）
    # ---------------------------------------------------------------------------
def _preexec (limits :dict ):
    """子进程 rlimit：CPU 时间（RLIMIT_CPU）——数值取自册子。

    内存（RLIMIT_AS／RLIMIT_DATA）**不在这里设**：macOS 的 setrlimit 在
    「新限低于当前进程地址空间用量」时回 EINVAL（fork 出来的 Python 子进程
    本身就带着上 GB 的虚拟地址空间）——设了等于没设。内存改由父面按进程组
    RSS 实测执法（见 ``_proc_table``），Linux 上 RLIMIT_AS 另作一道硬顶。
    """
    cpu =int (limits ["cpu_seconds"])

    def _apply ()->None :
    # CPU：软限到点 SIGXCPU，硬限再补一刀 SIGKILL。
        try :
            resource .setrlimit (resource .RLIMIT_CPU ,(cpu ,cpu +2 ))
        except (ValueError ,OSError ):
            pass 
            # 内存：能设就设（Linux 有效；macOS 多半被拒——拒了就走 RSS 监控面）。
        mem =int (limits ["memory_bytes"])
        for name in ("RLIMIT_AS","RLIMIT_DATA"):
            attr =getattr (resource ,name ,None )
            if attr is None :
                continue 
            try :
                resource .setrlimit (attr ,(mem ,mem ))
                break 
            except (ValueError ,OSError ):
                continue 

    return _apply 


def rlimit_preexec (limits :dict |None =None ):
    """公开口：取册内上限装 rlimit 预置函数（后台作业面用；数值仍住册子）。"""
    return _preexec (limits if limits is not None else policy_limits ())


def _rss_bytes (max_rss :int )->int :
    """rusage 的 ru_maxrss → 字节（macOS 是字节，Linux 是 KB——按平台归一）。"""
    value =int (max_rss or 0 )
    if platform .system ().lower ()=="darwin":
        return value 
    return value *1024 


def group_stats (pgid :int )->tuple [int ,int ]:
    """进程组实况：(活进程数, 合计 RSS 字节)——公开口（后台作业面用）。"""
    count =0 
    rss =0 
    for _pid ,pgid_row ,rss_kb in _proc_table ():
        if pgid_row !=pgid :
            continue 
        count +=1 
        rss +=int (rss_kb )*1024 
    return count ,rss 


def _proc_table ()->list [tuple [int ,int ,int ]]:
    """全机进程表：[(pid, pgid, rss_kb)]——进程数与内存的实测面。

    实测取 ``ps -A -o pid= -o pgid= -o rss=``（本机 11ms／次）——不读系统私有
    面，纯标准库可见的公开事实。
    """
    try :
        out =subprocess .run (["ps","-A","-o","pid=","-o","pgid=","-o","rss="],
        stdout =subprocess .PIPE ,stderr =subprocess .DEVNULL ,
        timeout =10 ,check =False )
    except (OSError ,subprocess .SubprocessError ):
        return []
    rows :list [tuple [int ,int ,int ]]=[]
    for line in out .stdout .decode ("utf-8","replace").splitlines ():
        parts =line .split ()
        if len (parts )<3 :
            continue 
        try :
            rows .append ((int (parts [0 ]),int (parts [1 ]),int (parts [2 ])))
        except ValueError :
            continue 
    return rows 


def _kill_group (proc :subprocess .Popen )->None :
    """杀进程组（不留孤儿）。

    组号直接用 ``proc.pid``（``start_new_session`` ⇒ 子进程自成组长，pgid == pid），
    **不**回头 ``os.getpgid(proc.pid)`` 查：组长一旦被回收，那个查法就失败，
    于是只杀掉组长，而孙进程（真正的越限元凶）活着继续烧资源——进程组在有成员
    时并不会因组长被回收而消失，故按组号杀才杀得干净。
    """
    try :
        os .killpg (proc .pid ,9 )
    except (OSError ,ProcessLookupError ):
        try :
            proc .kill ()
        except OSError :
            pass 


def run_sandboxed (root :Path ,cmd :str ,cwd :str ,timeout_s :float ,
env :dict )->dict :
    """在 OS 级沙箱里跑一条模型面命令——五项上限同时执法。

    返回形状照旧件 ``devices.shell`` 的回执（``exit_code``／``stdout``／
    ``stderr``／``duration_ms``／``timed_out`` …），另加三格沙箱面：
    ``sandbox``（后端与 profile 摘要）、``limits``（生效上限）、
    ``resource_error``（超限项名；``None`` 即未超限）。

    超限与沙箱不可用都是**失败关闭**：超限＝杀组并如实报 ``resource_error``；
    沙箱不可用＝抛 :class:`SandboxError`（调用面转成拒），绝不回退裸 shell。
    """
    doc =load_policy ()
    limits =policy_limits (doc )
    workspace =Path (root ).resolve ()
    plan =build_plan (doc ,workspace )
    wall =min (float (timeout_s ),float (limits ["wall_clock_s"]))
    if wall <=0 :
        raise SandboxError (f"墙钟上限非法：{wall !r }")

    workdir =(workspace /str (cwd or ".")).resolve ()
    # 沙箱内用 `-c`（**不**重读登录档）：/etc/profile 与 ~/.profile 都在禁读面内
    # （~/.profile 可能藏着钥匙），`-lc` 重读只会给每条命令添两行
    # 「Operation not permitted」噪声；而工具链 PATH 由继承的干净环境给足，
    # 登录档在沙箱里本也读不到——`-lc` 在此无收益。
    argv =list (plan ["argv"])+["/bin/sh","-c",cmd ]
    started =time .time ()
    proc =subprocess .Popen (
    argv ,cwd =str (workdir ),stdin =subprocess .DEVNULL ,
    stdout =subprocess .PIPE ,stderr =subprocess .PIPE ,env =env ,
    start_new_session =True ,preexec_fn =_preexec (limits ))

    chunks :dict [str ,list [bytes ]]={"stdout":[],"stderr":[]}
    counter ={"bytes":0 }
    lock =threading .Lock ()
    overflow =threading .Event ()

    def _drain (stream ,key :str )->None :
        try :
            while True :
                data =stream .read (65536 )
                if not data :
                    break 
                with lock :
                    chunks [key ].append (data )
                    counter ["bytes"]+=len (data )
                    over =counter ["bytes"]>limits ["max_output_bytes"]
                if over :
                    overflow .set ()
                    break 
        except (OSError ,ValueError ):
            pass 
        finally :
            try :
                stream .close ()
            except OSError :
                pass 

    threads =[threading .Thread (target =_drain ,args =(proc .stdout ,"stdout"),
    daemon =True ),
    threading .Thread (target =_drain ,args =(proc .stderr ,"stderr"),
    daemon =True )]
    for t in threads :
        t .start ()

    timed_out =False 
    resource_error :str |None =None 
    child_max_rss =0 
    deadline =time .monotonic ()+wall 
    pgid =proc .pid # start_new_session ⇒ 子进程自成组长，pgid == pid

    def _group_stats ()->tuple [int ,int ]:
        """进程组实况：(活进程数, 合计 RSS 字节)。"""
        return group_stats (pgid )

    while True :
        child_done =False 
        # wait4 收尸：既拿退出码，又拿**它及后代的最大 RSS**（ru_maxrss）——
        # 轮询监控会漏掉「分配完就跑」的快内存hog，rusage 是硬证据（不漏）。
        try :
            waited ,status ,usage =os .wait4 (proc .pid ,os .WNOHANG )
        except ChildProcessError :
            waited ,status ,usage =proc .pid ,0 ,None 
        if waited ==proc .pid :
            child_done =True 
            proc .returncode =os .waitstatus_to_exitcode (status )
            if usage is not None :
                child_max_rss =_rss_bytes (usage .ru_maxrss )
        if overflow .is_set ():
            resource_error ="output_bytes"
            break 
        procs ,rss_bytes =_group_stats ()
        if procs >limits ["max_processes"]:
            resource_error ="max_processes"
            break 
        if rss_bytes >limits ["memory_bytes"]:
            resource_error ="memory_bytes"
            break 
            # 直接子进程退了**不等于**活干完了——孙进程（孤儿）还在组里就继续盯：
            # 进程数与内存按**组**算，组没清空就不许提前收工。
        if child_done and procs ==0 :
            break 
        if time .monotonic ()>=deadline :
            timed_out =True 
            break 
            # 节流：wait4(WNOHANG) 是非阻塞的——不睡的话本圈会空转成
            # 「每圈 fork 一次 ps」的忙轮询（实测：CPU 空烧、采样率虚高）。
            # 每轮末尾睡 0.2s＝采样周期 200ms，与法面与报告口径一致；
            # 墙钟超限最多迟 0.2s 判（超限仍由墙钟钳收口）。
        time .sleep (0.2 )
        # 收尾硬证据：直接子进程（含它等过的后代）的最大 RSS 超上限＝资源错。
    if resource_error is None and child_max_rss >limits ["memory_bytes"]:
        resource_error ="memory_bytes"
    if resource_error or timed_out :
        _kill_group (proc )
    try :
        proc .wait (timeout =10 )
    except (subprocess .TimeoutExpired ,ChildProcessError ):# pragma: no cover
        _kill_group (proc )
    for t in threads :
        t .join (timeout =5 )

    with lock :
        raw_out =b"".join (chunks ["stdout"])
        raw_err =b"".join (chunks ["stderr"])
        total_bytes =counter ["bytes"]
        # 收尾再核一次输出体积：命令在监控轮询的间隙里写完并退出时，溢出事件可能
        # 与「子进程已退」撞车——字节数是硬证据，以它为准。
    if resource_error is None and total_bytes >limits ["max_output_bytes"]:
        resource_error ="output_bytes"
    if resource_error :
        exit_code =-1 
    duration_ms =int ((time .time ()-started )*1000 )
    exit_code =int (proc .returncode if proc .returncode is not None else -1 )
    if resource_error :
        exit_code =-1 
    return {
    "exit_code":exit_code ,
    "stdout_bytes":raw_out ,
    "stderr_bytes":raw_err ,
    "duration_ms":duration_ms ,
    "timed_out":timed_out ,
    "killed_after_s":None if not timed_out else round (wall ,3 ),
    "timeout_s":wall ,
    "sandbox":{"backend":plan ["backend"],"executable":plan ["executable"],
    "profile_sha":_profile_sha (plan .get ("profile")or "")},
    "limits":limits ,
    "resource_error":resource_error ,
    "output_bytes":total_bytes ,
    }


def _profile_sha (profile :str )->str :
    """profile 摘要（十六位）——账上留证，不留全文。"""
    import hashlib 
    return hashlib .sha256 (profile .encode ("utf-8")).hexdigest ()[:16 ]
