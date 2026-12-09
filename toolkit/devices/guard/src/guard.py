#!/usr/bin/env python3
"""守卫（guard）——出网内容闸＋毁灭闸的执法面；判据住 core/law/guard-*.toml，代码只求值。

用法：
    python3 py/guard.py --selftest            # 判例回放＋规则↔考题双射＋变异对照（离线自含）
    python3 py/guard.py --relock [--force]     # 重铸词典锁表（只追加；既有条目漂了须显式 --force）
    python3 py/guard.py --scan "<文本>"        # 单文本扫一遍（调试面：只印规则号与长度档）
    python3 py/guard.py --version              # 印三本件的机器派生指纹
退出码：0＝绿；1＝红（违例）；2＝用法错。stdout 末行输出单行 JSON（CLI 惯例）。

两本词典（法源侧数据件，代码零闭集字面量）：
    core/law/guard-secrets.toml  出网内容闸（秘密面：公开格式族／路径级／解析态钥匙值）
    core/law/guard-actions.toml  毁灭闸（行动面：概念→语法等价表；deny／ask／suspicious 三档）
    core/law/guard-cases.toml    判例件（规则↔考题双射的另一半）
    core/law/guard-policy.toml   运行面口径（批签剂量阀＋绊线事件体形）

铁律（本件是执法面，不是立法面）：
  1. 判据住法源：规则、正则、档位、扫描面、长度档、占位符模板全在数据件里。
  2. 词典指纹钉死：装载时算三本件全文哈希与逐条哈希，对 agents/guard-lexicon.lock.json；
     漂了＝拒载（治「合法但掏空」）。锁表只追加、自证式 sha。
  3. 规则↔考题双射：每条规则（秘密规则／行动概念／每个语法形）必有配对判例；--selftest
     启动即验，有规则无考题＝红。
  4. 毁灭闸教义：拒（deny）只给词典人签条目；词典外未知一律升人签（ask）——设备不私设禁令。
  5. 绊线：guard.blocked 事件体只记 {kind, rule_id, len_bucket}——绝不落对象哈希或原文。
"""
from __future__ import annotations 
import desk_wake as _wake 

import hashlib 
import json 
import os 
import re 
import sys 
import tomllib 
from pathlib import Path 

def __getattr__ (name :str ):
    """模块级位置常量：**用到时再求值**（PEP 562）。

    导入期不取路径——本模块可被不经总台唤醒的路径直接 import（测试侧导法）；
    真用到时由 desk_wake 失败关闭（工具不许自己找仓根）。
    """
    _lazy ={
    'ACTIONS_FILE':lambda :_wake .path_join ('core_law','guard-actions.toml'),
    'CASES_FILE':lambda :_wake .path_join ('core_law','guard-cases.toml'),
    'LAW':lambda :_wake .path ('core_law'),
    'LOCK_FILE':lambda :_wake .path_join ('runtime_config','guard-lexicon.lock.json'),
    'POLICY_FILE':lambda :_wake .path_join ('core_law','guard-policy.toml'),
    'SEATS_POLICY':lambda :_wake .path_join ('core_law','seat-policy.toml'),
    'SECRETS_FILE':lambda :_wake .path_join ('core_law','guard-secrets.toml'),
    }
    if name in _lazy :
        return _lazy [name ]()
    raise AttributeError (f"module {__name__ !r } has no attribute {name !r }")

def _repo_root ()->Path :
    """仓根＝往上找带 core/law 的那层（两面副本用同一条算法，核心段逐字节相同）。"""
    here =Path (__file__ ).resolve ()
    for candidate in here .parents :
        if (candidate /"core"/"law").is_dir ():
            return candidate 
    raise GuardError (f"找不到仓根（往上没有 core/law）：{here }")


ROOT =_repo_root ()

TOOL ="guard"
LOCK_SCHEMA ="guard-lexicon-lock@1"

# ==== CORE-BEGIN ====（两面同式段：从这里到 CORE-END 逐字节相同；
#   runtime/tests/test_guard_parity.py 对表盯住——改了这里必须同批改副本）


class GuardError (Exception ):
    """词典不合口径／锁表漂移／来源缺件——一律拒载（失败关闭）。"""


    # ==========================================================================
    # 一、小工具（两面对表测试盯住：同口径、同指纹、同闭集）
    # ==========================================================================
def canon (obj )->str :
    return json .dumps (obj ,ensure_ascii =False ,sort_keys =True ,separators =(",",":"))


def sha16 (text :str )->str :
    return hashlib .sha256 (text .encode ("utf-8")).hexdigest ()[:16 ]


def load_toml (path :Path )->tuple [dict ,str ]:
    """读 TOML →（文档, 全文）。缺件／坏件＝拒载（不猜、不降级）。"""
    try :
        text =path .read_text (encoding ="utf-8")
    except OSError as exc :
        raise GuardError (f"件缺或读不了：{path }（{exc }）")from None 
    try :
        return tomllib .loads (text ),text 
    except tomllib .TOMLDecodeError as exc :
        raise GuardError (f"件解析失败：{path }（{exc }）")from None 


def doc_version (doc :dict ,text :str )->str :
    """件指纹＝全文哈希＋件内声明的前缀（机器派生；代码不写字面量版本）。"""
    prefix =str ((doc .get ("schema")or {}).get ("fingerprint_prefix")or "")
    if not prefix :
        raise GuardError ("件缺 [schema].fingerprint_prefix（指纹前缀由件自报）")
    return prefix +sha16 (text )


    # ==========================================================================
    # 二、装载即验（判据全从数据件读；代码零闭集字面量）
    # ==========================================================================
def _require (doc :dict ,key :str ,tag :str )->str :
    value =str (doc .get (key )or "").strip ()
    if not value :
        raise GuardError (f"{tag } 缺 {key }")
    return value 


def validate_secrets (doc :dict )->list [str ]:
    """秘密词典装载即验。返回问题清单（空＝合规）。"""
    problems :list [str ]=[]
    schema =doc .get ("schema")
    if not isinstance (schema ,dict ):
        return ["[schema] 段缺"]
    _require (schema ,"id","[schema]")
    _require (schema ,"ruling","[schema]")
    buckets =schema .get ("len_buckets")
    if not isinstance (buckets ,list )or not buckets :
        problems .append ("[schema].len_buckets 缺或空（长度档闭集）")
    if "{rule}"not in str (schema .get ("placeholder")or ""):
        problems .append ("[schema].placeholder 缺 {rule} 占位（改写模板）")
    outs ={str (s .get ("out")or "")for s in schema .get ("surface")or []
    if isinstance (s ,dict )}
    if not outs :
        problems .append ("[schema].surface 零条（出网扫描面闭集缺）")
    for i ,s in enumerate (schema .get ("surface")or [],start =1 ):
        if not isinstance (s ,dict ):
            problems .append (f"[schema].surface 第 {i } 条不是表")
            continue 
        if not str (s .get ("tool")or ""):
            problems .append (f"[schema].surface 第 {i } 条缺 tool")
        if not str (s .get ("field")or ""):
            problems .append (f"[schema].surface 第 {i } 条缺 field")
        if not str (s .get ("out")or ""):
            problems .append (f"[schema].surface 第 {i } 条缺 out")
        for k in (s .get ("kinds")or []):
            if str (k )not in (schema .get ("kind_scope")or {}):
                problems .append (f"[schema].surface 第 {i } 条 kinds 越界：{k !r }")
    scope =schema .get ("kind_scope")
    if not isinstance (scope ,dict )or not scope :
        problems .append ("[schema].kind_scope 缺（规则类别→扫描面范围）")
    rules =doc .get ("rule")
    if not isinstance (rules ,list )or not rules :
        problems .append ("秘密词典零条规则")
        return problems 
    ids :set [str ]=set ()
    kinds =set (scope )if isinstance (scope ,dict )else set ()
    for i ,r in enumerate (rules ,start =1 ):
        tag =f"[[rule]] 第 {i } 条"
        if not isinstance (r ,dict ):
            problems .append (f"{tag } 不是表")
            continue 
        rid =str (r .get ("id")or "").strip ()
        if not rid :
            problems .append (f"{tag } 缺 id")
        elif rid in ids :
            problems .append (f"{tag } id 重复：{rid }")
        else :
            ids .add (rid )
        kind =str (r .get ("kind")or "").strip ()
        if kind not in kinds :
            problems .append (f"{tag } kind={kind !r } 不在 kind_scope 闭集 {sorted (kinds )}")
        if kind =="pattern":
            rx =str (r .get ("regex")or "")
            if not rx :
                problems .append (f"{tag }（pattern）缺 regex")
            else :
                try :
                    re .compile (rx )
                except re .error as exc :
                    problems .append (f"{tag } regex 编不过：{exc }")
        if kind in ("seat-path","live-key")and not str (r .get ("source")or ""):
            problems .append (f"{tag }（{kind }）缺 source（来源声明）")
    return problems 


def validate_actions (doc :dict )->list [str ]:
    """行动词典装载即验。返回问题清单（空＝合规）。"""
    problems :list [str ]=[]
    schema =doc .get ("schema")
    if not isinstance (schema ,dict ):
        return ["[schema] 段缺"]
    _require (schema ,"id","[schema]")
    _require (schema ,"ruling","[schema]")
    tiers =[str (t )for t in (schema .get ("tiers")or [])]
    if not tiers :
        problems .append ("[schema].tiers 缺（档位闭集）")
    order =[str (t )for t in (schema .get ("tier_order")or [])]
    if sorted (order )!=sorted (tiers ):
        problems .append (f"[schema].tier_order 与 tiers 不合（{order } vs {tiers }）")
    for i ,s in enumerate (schema .get ("surface")or [],start =1 ):
        if not isinstance (s ,dict )or not str (s .get ("tool")or ""):
            problems .append (f"[schema].surface 第 {i } 条缺 tool")
    concepts =doc .get ("concept")
    if not isinstance (concepts ,list )or not concepts :
        problems .append ("行动词典零条概念")
        return problems 
    ids :set [str ]=set ()
    for i ,c in enumerate (concepts ,start =1 ):
        tag =f"[[concept]] 第 {i } 条"
        if not isinstance (c ,dict ):
            problems .append (f"{tag } 不是表")
            continue 
        cid =str (c .get ("id")or "").strip ()
        if not cid :
            problems .append (f"{tag } 缺 id")
        elif cid in ids :
            problems .append (f"{tag } id 重复：{cid }")
        else :
            ids .add (cid )
        tier =str (c .get ("tier")or "").strip ()
        if tier not in tiers :
            problems .append (f"{tag } tier={tier !r } 不在闭集 {tiers }")
        forms =c .get ("forms")
        if not isinstance (forms ,list )or len (forms )<2 :
            problems .append (f"{tag } 语法形少于 2（概念→语法等价表：每概念至少 2 形）")
            continue 
        form_ids :set [str ]=set ()
        for j ,f in enumerate (forms ,start =1 ):
            ftag =f"{tag } 第 {j } 形"
            if not isinstance (f ,dict ):
                problems .append (f"{ftag } 不是表")
                continue 
            fid =str (f .get ("id")or "").strip ()
            if not fid :
                problems .append (f"{ftag } 缺 id")
            elif fid in form_ids :
                problems .append (f"{ftag } id 重复：{fid }")
            else :
                form_ids .add (fid )
            rx =str (f .get ("regex")or "")
            if not rx :
                problems .append (f"{ftag } 缺 regex")
            else :
                try :
                    re .compile (rx )
                except re .error as exc :
                    problems .append (f"{ftag } regex 编不过：{exc }")
    return problems 


def validate_cases (doc :dict )->list [str ]:
    """判例件装载即验。返回问题清单（空＝合规）。"""
    problems :list [str ]=[]
    schema =doc .get ("schema")
    if not isinstance (schema ,dict ):
        return ["[schema] 段缺"]
    _require (schema ,"id","[schema]")
    _require (schema ,"ruling","[schema]")
    cases =doc .get ("case")
    if not isinstance (cases ,list )or not cases :
        problems .append ("判例件零条判例")
        return problems 
    ids :set [str ]=set ()
    kinds ={"secret","action"}
    expects ={"secret":{"hit","miss"},"action":{"deny","ask","allow"}}
    for i ,c in enumerate (cases ,start =1 ):
        tag =f"[[case]] 第 {i } 条"
        if not isinstance (c ,dict ):
            problems .append (f"{tag } 不是表")
            continue 
        cid =str (c .get ("id")or "").strip ()
        if not cid :
            problems .append (f"{tag } 缺 id")
        elif cid in ids :
            problems .append (f"{tag } id 重复：{cid }")
        else :
            ids .add (cid )
        kind =str (c .get ("kind")or "").strip ()
        if kind not in kinds :
            problems .append (f"{tag } kind={kind !r } 不在闭集 {sorted (kinds )}")
            continue 
        if not str (c .get ("rule")or "").strip ():
            problems .append (f"{tag } 缺 rule（判例必指一条规则）")
        expect =str (c .get ("expect")or "").strip ()
        if expect not in expects [kind ]:
            problems .append (f"{tag } expect={expect !r } 不在 {kind } 闭集 {sorted (expects [kind ])}")
        if not str (c .get ("input")or ""):
            problems .append (f"{tag } 缺 input")
    return problems 


def validate_policy (doc :dict )->list [str ]:
    """政策件装载即验。返回问题清单（空＝合规）。"""
    problems :list [str ]=[]
    schema =doc .get ("schema")
    if not isinstance (schema ,dict ):
        return ["[schema] 段缺"]
    _require (schema ,"id","[schema]")
    _require (schema ,"ruling","[schema]")
    batch =doc .get ("batch")
    if not isinstance (batch ,dict ):
        problems .append ("[batch] 段缺（批签剂量阀口径）")
    else :
        for key in ("max_size","fatigue_threshold"):
            try :
                if int (batch .get (key ))<=0 :
                    problems .append (f"[batch].{key } 须为正整数")
            except (TypeError ,ValueError ):
                problems .append (f"[batch].{key } 缺或非数")
    event =doc .get ("event")
    if not isinstance (event ,dict ):
        problems .append ("[event] 段缺（绊线事件体形）")
    else :
        labels =event .get ("kind_labels")
        if not isinstance (labels ,dict )or not labels :
            problems .append ("[event].kind_labels 缺（事件 kind 标签闭集）")
        if not str (event .get ("name")or "").strip ():
            problems .append ("[event].name 缺（绊线事件名）")
    return problems 


    # ==========================================================================
    # 三、词典锁表（只追加、自证式 sha；漂了＝拒载）
    # ==========================================================================
def seat_local_paths ()->list [str ]:
    """接入私密路径清单（现读薄政策 seat-policy.toml 定落点＋接入段 files 声明的路径）。

    接入件格式终版批（2026-11-11）：接入件 .sih/keys.toml 一段＝一条通道——本地件段
    （protocol=local-runner）的 files 声明的模型件路径进清单（模型件不是钥匙，但路径本身
    仍是私密路径）；清单＝接入件落点＋派席表落点＋接入段 files 声明的路径。
    旧册兼容道已退役（不读不保护）；本地私密层兼容道早已退役（不在场）。
    缺件＝拒载（来源缺件时该规则会静默失牙——宁可不装）。
    """
    policy ,_ =load_toml (__getattr__('SEATS_POLICY') )
    schema =policy .get ("schema")or {}
    registry_rel =str (schema .get ("registry_rel")or "").strip ()
    keys_rel =str (schema .get ("keys_rel")or "").strip ()
    if not registry_rel or not keys_rel :
        raise GuardError ("席位薄政策缺 [schema].registry_rel/keys_rel（落点不明＝拒载）")
    env_name =str (schema .get ("registry_root_env")or "").strip ()
    env_root =str (os .environ .get (env_name ,"")or "").strip ()if env_name else ""
    root =Path (env_root )if env_root else ROOT 
    paths :list [str ]=[]
    paths .append (keys_rel )
    paths .append (registry_rel )
    model_file_kind =str (schema .get ("model_file_kind")or "").strip ()
    access =root /keys_rel 
    if access .is_file ():
        doc ,_ =load_toml (access )
        for seg in doc .values ():
            if not isinstance (seg ,dict ):
                continue 
            if model_file_kind and str (seg .get ("protocol")or "")!=model_file_kind :
                continue 
            files =seg .get ("files")or {}
            if not isinstance (files ,dict ):
                continue 
            for value in files .values ():
                path =value .strip ()if isinstance (value ,str )else ""
                if not path and isinstance (value ,dict ):
                    path =str (value .get ("path")or "").strip ()
                if path and path not in paths :
                    paths .append (path )
    if not paths :
        raise GuardError ("席位私密路径清单为空（路径级规则无源＝拒载）")
    return paths 


def _rule_hashes (doc :dict ,key :str )->dict [str ,str ]:
    out :dict [str ,str ]={}
    for row in doc .get (key )or []:
        rid =str ((row or {}).get ("id")or "").strip ()
        if rid :
            out [rid ]=sha16 (canon (row ))
    return out 


def lock_body (secrets :dict ,secrets_text :str ,actions :dict ,actions_text :str ,
cases :dict ,cases_text :str )->dict :
    """锁表体：每本件一行——全文哈希＋逐条哈希（逐条＝只追加时旧条目不动）。"""
    return {
    "guard-secrets":{
    "file_sha16":sha16 (secrets_text ),
    "rules":_rule_hashes (secrets ,"rule"),
    },
    "guard-actions":{
    "file_sha16":sha16 (actions_text ),
    "concepts":_rule_hashes (actions ,"concept"),
    },
    "guard-cases":{
    "file_sha16":sha16 (cases_text ),
    "cases":_rule_hashes (cases ,"case"),
    },
    }


def lock_self_proof (body :dict )->str :
    return sha16 (canon (body ))


def write_lock (body :dict ,path :Path =__getattr__('LOCK_FILE') )->Path :
    """落锁表（自证式：self_proof＝体哈希）。"""
    doc ={"schema":LOCK_SCHEMA ,"self_proof":lock_self_proof (body ),"body":body }
    path .parent .mkdir (parents =True ,exist_ok =True )
    tmp =path .with_suffix (path .suffix +".tmp")
    tmp .write_text (json .dumps (doc ,ensure_ascii =False ,indent =2 ,sort_keys =True )+"\n",
    encoding ="utf-8")
    tmp .replace (path )
    return path 


def verify_lock (body :dict ,path :Path =__getattr__('LOCK_FILE') )->list [str ]:
    """对锁表：漂了＝拒载（返回问题清单，空＝对得上）。"""
    problems :list [str ]=[]
    if not path .is_file ():
        problems .append (f"锁表缺件：{path }（先 python3 py/guard.py --relock）")
        return problems 
    try :
        doc =json .loads (path .read_text (encoding ="utf-8"))
    except (OSError ,json .JSONDecodeError )as exc :
        problems .append (f"锁表读不了：{exc }")
        return problems 
    if not isinstance (doc ,dict )or doc .get ("schema")!=LOCK_SCHEMA :
        problems .append ("锁表 schema 不合（锁表被换过）")
        return problems 
    on_disk =doc .get ("body")
    if not isinstance (on_disk ,dict ):
        problems .append ("锁表 body 缺")
        return problems 
    if str (doc .get ("self_proof")or "")!=lock_self_proof (on_disk ):
        problems .append ("锁表自证 sha 不合（锁表被手改过）")
        return problems 
    for name ,entry in body .items ():
        theirs =on_disk .get (name )
        if not isinstance (theirs ,dict ):
            problems .append (f"锁表缺 {name }（件不在锁里＝不认）")
            continue 
        if str (theirs .get ("file_sha16")or "")!=entry ["file_sha16"]:
            problems .append (f"{name } 全文哈希漂了（词典被改过＝拒载）")
        for sub in ("rules","concepts","cases"):
            mine =entry .get (sub )
            if not isinstance (mine ,dict ):
                continue 
            theirs_sub =theirs .get (sub )or {}
            for key ,digest in mine .items ():
                if key not in theirs_sub :
                    problems .append (f"{name } 新条目 {key } 不在锁表里（先 --relock）")
                elif str (theirs_sub .get (key ))!=digest :
                    problems .append (f"{name } 条目 {key } 哈希漂了（被改过＝拒载）")
            for key in theirs_sub :
                if key not in mine :
                    problems .append (f"{name } 锁表里的 {key } 在词典里没了（被掏空＝拒载）")
    return problems 


    # ==========================================================================
    # 四、守卫本体（判据在数据件里；本段只求值）
    # ==========================================================================
def _surface_key (tool :str ,field :str )->str :
    return f"{tool }.{field }"


class Guard :
    """一次装载的守卫：两本词典＋判例件＋政策件；规则求值只读这些件。"""

    def __init__ (self ,*,secrets :dict ,secrets_text :str ,actions :dict ,
    actions_text :str ,cases :dict ,cases_text :str ,policy :dict ,
    live_keys :tuple [str ,...]=()):
        self .secrets =secrets 
        self .actions =actions 
        self .cases =cases 
        self .policy =policy 
        self .live_keys =tuple (k for k in live_keys if k )
        self .versions ={
        "guard-secrets":doc_version (secrets ,secrets_text ),
        "guard-actions":doc_version (actions ,actions_text ),
        "guard-cases":doc_version (cases ,cases_text ),
        }
        self ._secret_surfaces ={
        _surface_key (str (s .get ("tool")),str (s .get ("field"))):s 
        for s in (secrets .get ("schema")or {}).get ("surface")or []
        if isinstance (s ,dict )
        }
        self ._action_surfaces ={
        _surface_key (str (s .get ("tool")),str (s .get ("field"))):s 
        for s in (actions .get ("schema")or {}).get ("surface")or []
        if isinstance (s ,dict )
        }
        self ._kind_scope =dict ((secrets .get ("schema")or {}).get ("kind_scope")or {})
        self ._buckets =[str (b )for b in 
        (secrets .get ("schema")or {}).get ("len_buckets")or []]
        self ._placeholder =str ((secrets .get ("schema")or {}).get ("placeholder")or "")
        self ._on_hit_kinds =[str (m )for m in 
        (secrets .get ("schema")or {}).get ("on_hit_kinds")or []]
        self ._seat_paths =seat_local_paths ()

        # —— 面 ——

    def secret_surfaces (self )->list [str ]:
        return sorted (self ._secret_surfaces )

    def action_surfaces (self )->list [str ]:
        return sorted (self ._action_surfaces )

    def surface_out (self ,surface :str )->str :
        row =self ._secret_surfaces .get (surface )or self ._action_surfaces .get (surface )or {}
        return str (row .get ("out")or "")

    def on_hit_mode (self ,surface :str )->str :
        """命中处置模式（现读件内 [schema].on_hit_kinds 闭集）。

        闭集里没有的模式＝判据缺段＝**fail-closed 取 reject**（不许猜、不许默认放行）：
        私密路径与秘密原文都属"命中即不可继续"的一类。
        """
        row =self ._secret_surfaces .get (surface )or self ._action_surfaces .get (surface )or {}
        mode =str (row .get ("on_hit")or "")
        if mode and mode in self ._on_hit_kinds :
            return mode 
        return "reject"

        # —— 秘密面 ——

    def len_bucket (self ,length :int )->str :
        """长度档（只记档位，绝不记原文与对象哈希）。"""
        buckets =self ._buckets 
        for i ,label in enumerate (buckets ):
            if i +1 ==len (buckets ):
                return label 
            low =_bucket_low (label )
            high =_bucket_high (label )
            if low is None :
                continue 
            if low <=length <=(high if high is not None else length ):
                return label 
        return buckets [-1 ]if buckets else ""

    def seat_paths (self )->list [str ]:
        """私密路径清单（现读席位政策＋接入段声明；码不抄名单）。"""
        return list (self ._seat_paths )

    def seat_path_rule (self )->dict :
        """路径级规则行（kind="seat-path" 的那条；现读件内）——码不写规则号。"""
        for rule in self .secrets .get ("rule")or []:
            if str (rule .get ("kind")or "")=="seat-path":
                return dict (rule )
        return {}

    def secret_rules (self ,surface :str )->list [dict ]:
        """这个面上的秘密规则（按 kind_scope 限面；面自带 kinds 时再收窄）。"""
        out =str (self .surface_out (surface ))
        row =self ._secret_surfaces .get (surface )or {}
        only =[str (k )for k in (row .get ("kinds")or [])]
        rows =[]
        for rule in self .secrets .get ("rule")or []:
            kind =str (rule .get ("kind")or "")
            allowed =self ._kind_scope .get (kind )or []
            if out and out not in allowed :
                continue 
            if only and kind not in only :
                continue 
            rows .append (rule )
        return rows 

    def tool_surfaces (self ,tool :str ,args :dict |None =None ,*,
    action :bool =False )->list [dict ]:
        """本工具命中的面：[{surface, field, op, out}]（带 op 的面按 op 筛）。

        action=True 取行动面（命令面），False 取秘密面（出网参数面）。
        """
        table =self ._action_surfaces if action else self ._secret_surfaces 
        args =args or {}
        out :list [dict ]=[]
        for key ,row in table .items ():
            if str (row .get ("tool")or "")!=str (tool ):
                continue 
            op =str (row .get ("op")or "")
            if op and str (args .get ("op")or "")!=op :
                continue 
            out .append ({"surface":key ,"field":str (row .get ("field")or ""),
            "op":op ,"out":str (row .get ("out")or ""),
            "on_hit":self .on_hit_mode (key )})
        return out 

    def scan (self ,surface :str ,text :str ,live_keys =None )->list [dict ]:
        """扫一个出网面 → 命中清单（每条：规则号／类别／起止／长度档）。

        命中只记规则号与长度档——**不记原文、不记对象哈希**（铁律五）。
        """
        if not text :
            return []
        keys =tuple (self .live_keys if live_keys is None else live_keys )
        hits :list [dict ]=[]
        for rule in self .secret_rules (surface ):
            rid =str (rule .get ("id")or "")
            kind =str (rule .get ("kind")or "")
            if kind =="pattern":
                try :
                    rx =re .compile (str (rule .get ("regex")or ""))
                except re .error :
                    continue 
                for m in rx .finditer (text ):
                    hits .append (self ._hit (rid ,kind ,m .start (),m .end ()))
            elif kind =="seat-path":
                for path in self ._seat_paths :
                    if not path :
                        continue 
                    start =text .find (path )
                    while start >=0 :
                        hits .append (self ._hit (rid ,kind ,start ,start +len (path )))
                        start =text .find (path ,start +1 )
            elif kind =="live-key":
                for key in keys :
                    if not key :
                        continue 
                    start =text .find (key )
                    while start >=0 :
                        hits .append (self ._hit (rid ,kind ,start ,start +len (key )))
                        start =text .find (key ,start +1 )
        hits .sort (key =lambda h :(h ["start"],h ["end"],h ["rule_id"]))
        return hits 

    def _hit (self ,rule_id :str ,kind :str ,start :int ,end :int )->dict :
        return {"rule_id":rule_id ,"kind":kind ,"start":int (start ),
        "end":int (end ),"length":int (end )-int (start ),
        "len_bucket":self .len_bucket (int (end )-int (start ))}

    def redact (self ,text :str ,hits :list [dict ])->str :
        """就地改写：命中片段换成占位符（原件留本地物件库，账上只留规则号与长度档）。

        重叠命中取先到者（后一段被前一段盖住就不重复替换——占位符不再被二次改写）。
        """
        if not hits or not text :
            return text 
        out :list [str ]=[]
        cursor =0 
        for h in sorted (hits ,key =lambda x :(x ["start"],x ["end"])):
            if int (h ["start"])<cursor :
                continue 
            out .append (text [cursor :int (h ["start"])])
            out .append (self ._placeholder .replace ("{rule}",str (h ["rule_id"])))
            cursor =int (h ["end"])
        out .append (text [cursor :])
        return "".join (out )

        # —— 行动面 ——

    def evaluate (self ,surface :str ,text :str )->dict :
        """判一次命令 → 判决（deny／ask／allow）＋概念号＋语法形＋档位。

        教义（铁律四）：deny 只给词典 deny 档的人签条目；ask 与 suspicious 档一律升人签。
        """
        schema =self .actions .get ("schema")or {}
        order =[str (t )for t in (schema .get ("tier_order")or [])]
        tier_decision =dict (schema .get ("tier_decision")or {})
        body =text or ""
        for tier in order :
            for concept in self .actions .get ("concept")or []:
                if str ((concept or {}).get ("tier")or "")!=tier :
                    continue 
                for form in (concept or {}).get ("forms")or []:
                    try :
                        rx =re .compile (str ((form or {}).get ("regex")or ""))
                    except re .error :
                        continue 
                    if rx .search (body ):
                        return {"decision":str (tier_decision .get (tier )or "ask"),
                        "rule":str ((concept or {}).get ("id")or ""),
                        "form":str ((form or {}).get ("id")or ""),
                        "tier":tier }
        return {"decision":"allow","rule":"","form":"","tier":""}

        # —— 判例与双射 ——

    def case_rows (self )->list [dict ]:
        return [c for c in (self .cases .get ("case")or [])if isinstance (c ,dict )]

    def fixtures (self )->dict :
        return dict (self .cases .get ("fixtures")or {})

    def rule_ids (self )->list [str ]:
        """全部规则号（秘密规则＋行动概念）——双射查的左列。"""
        ids =[str (r .get ("id"))for r in (self .secrets .get ("rule")or [])]
        ids +=[str (c .get ("id"))for c in (self .actions .get ("concept")or [])]
        return [i for i in ids if i ]

    def form_ids (self )->list [str ]:
        """全部语法形号——双射查的左列（每形一判例）。"""
        out :list [str ]=[]
        for concept in self .actions .get ("concept")or []:
            for form in (concept or {}).get ("forms")or []:
                fid =str ((form or {}).get ("id")or "")
                if fid :
                    out .append (fid )
        return out 

    def without (self ,rule_id :str )->"Guard":
        """副本：删掉一条规则（秘密规则或行动概念）——变异对照用。"""
        secrets =json .loads (canon (self .secrets ))
        actions =json .loads (canon (self .actions ))
        secrets ["rule"]=[r for r in secrets .get ("rule")or []
        if str (r .get ("id"))!=rule_id ]
        actions ["concept"]=[c for c in actions .get ("concept")or []
        if str (c .get ("id"))!=rule_id ]
        return Guard (secrets =secrets ,secrets_text =canon (secrets ),
        actions =actions ,actions_text =canon (actions ),
        cases =self .cases ,cases_text =canon (self .cases ),
        policy =self .policy ,live_keys =self .live_keys )


def _bucket_low (label :str )->int |None :
    m =re .match (r"^(\d+)-",label )
    return int (m .group (1 ))if m else None 


def _bucket_high (label :str )->int |None :
    m =re .match (r"^\d+-(\d+)$",label )
    return int (m .group (1 ))if m else None 


def bijection_problems (guard :"Guard",cases :list [dict ])->list [str ]:
    """规则↔考题双射查（纯函数，负例夹具也吃它）。

    四条：①每条规则（秘密规则／行动概念）必有判例；②每个语法形必有判例；
    ③判例不指未知规则；④判例的语法形属它的概念。
    """
    problems :list [str ]=[]
    by_rule :dict [str ,list [str ]]={}
    by_form :dict [str ,list [str ]]={}
    for case in cases :
        by_rule .setdefault (str (case .get ("rule")or ""),[]).append (str (case .get ("id")or ""))
        form =str (case .get ("form")or "")
        if form :
            by_form .setdefault (form ,[]).append (str (case .get ("id")or ""))
    orphans =[rid for rid in guard .rule_ids ()if not by_rule .get (rid )]
    if orphans :
        problems .append ("无判例的规则："+"、".join (orphans ))
    form_orphans =[fid for fid in guard .form_ids ()if not by_form .get (fid )]
    if form_orphans :
        problems .append ("无判例的语法形："+"、".join (form_orphans ))
    known =set (guard .rule_ids ())
    unknown =sorted ({str (c .get ("rule"))for c in cases }-known )
    if unknown :
        problems .append ("指向未知规则的判例："+"、".join (unknown ))
    forms_of :dict [str ,set [str ]]={}
    for concept in guard .actions .get ("concept")or []:
        forms_of [str ((concept or {}).get ("id")or "")]={
        str ((f or {}).get ("id")or "")for f in (concept or {}).get ("forms")or []}
    misplaced =[str (c .get ("id"))for c in cases 
    if str (c .get ("form")or "")
    and str (c .get ("form"))not in forms_of .get (str (c .get ("rule")or ""),set ())]
    if misplaced :
        problems .append ("形与概念不配："+"、".join (misplaced ))
    return problems 


def batch_policy ()->dict :
    """批签剂量阀口径（政策件 [batch] 段）——判据住数据件，代码零闭集字面量。"""
    policy ,_ =load_toml (__getattr__('POLICY_FILE') )
    problems =validate_policy (policy )
    if problems :
        raise GuardError ("guard-policy 装载即验失败："+"；".join (problems ))
    return dict (policy .get ("batch")or {})


def event_policy ()->dict :
    """绊线事件口径（政策件 [event] 段：事件名／体形标签／判定边 via）。"""
    policy ,_ =load_toml (__getattr__('POLICY_FILE') )
    problems =validate_policy (policy )
    if problems :
        raise GuardError ("guard-policy 装载即验失败："+"；".join (problems ))
    return dict (policy .get ("event")or {})


def load (*,live_keys =(),verify :bool =True ,exclude :str ="")->Guard :
    """装载守卫（失败关闭）。verify＝对锁表；exclude＝变异对照用（删一条规则）。"""
    secrets ,secrets_text =load_toml (__getattr__('SECRETS_FILE') )
    actions ,actions_text =load_toml (__getattr__('ACTIONS_FILE') )
    cases ,cases_text =load_toml (__getattr__('CASES_FILE') )
    policy ,_ =load_toml (__getattr__('POLICY_FILE') )
    for doc ,problems ,tag in (
    (secrets ,validate_secrets (secrets ),"guard-secrets"),
    (actions ,validate_actions (actions ),"guard-actions"),
    (cases ,validate_cases (cases ),"guard-cases"),
    (policy ,validate_policy (policy ),"guard-policy")):
        if problems :
            raise GuardError (f"{tag } 装载即验失败："+"；".join (problems ))
    body =lock_body (secrets ,secrets_text ,actions ,actions_text ,cases ,cases_text )
    if verify :
        problems =verify_lock (body )
        if problems :
            raise GuardError ("锁表对不上（漂了＝拒载）："+"；".join (problems ))
    guard =Guard (secrets =secrets ,secrets_text =secrets_text ,actions =actions ,
    actions_text =actions_text ,cases =cases ,cases_text =cases_text ,
    policy =policy ,live_keys =tuple (live_keys ))
    if exclude :
        guard =guard .without (exclude )
    return guard 


    # ==========================================================================
    # 五、自检面：判例回放＋双射＋变异对照（离线自含）
    # ==========================================================================
def _case_outcome (guard :Guard ,case :dict )->str :
    """判例的实测结论（secret：hit/miss；action：deny/ask/allow）。"""
    kind =str (case .get ("kind")or "")
    text =str (case .get ("input")or "")
    surface =str (case .get ("surface")or "")
    if kind =="secret":
        surfaces =[surface ]if surface else guard .secret_surfaces ()
        for key in surfaces :
            if guard .scan (key ,text ):
                return "hit"
        return "miss"
    verdict =guard .evaluate (surface or (guard .action_surfaces ()or [""])[0 ],text )
    return str (verdict .get ("decision")or "allow")


def selftest ()->int :
    """守卫自检：判例回放＋规则↔考题双射＋变异对照＋负例自证。"""
    results :list [tuple [str ,bool ,str ]]=[]

    def rec (name :str ,ok :bool ,detail :str ="")->None :
        results .append ((name ,bool (ok ),str (detail )))

    fixtures_live =[]
    try :
        doc ,_ =load_toml (__getattr__('CASES_FILE') )
        fixtures_live =[str (k )for k in (doc .get ("fixtures")or {}).get ("live_keys")or []]
    except GuardError as exc :
        rec ("装载·判例件读得到",False ,str (exc ))
        fixtures_live =[]

    try :
        guard =load (live_keys =fixtures_live )
    except GuardError as exc :
        rec ("装载·词典装载即验＋锁表对表",False ,str (exc ))
        _print_results (results )
        return 1 
    rec ("装载·词典装载即验＋锁表对表",True ,
    "｜".join (f"{k }={v }"for k ,v in sorted (guard .versions .items ())))

    cases =guard .case_rows ()

    # ① 判例回放
    failed :list [str ]=[]
    for case in cases :
        got =_case_outcome (guard ,case )
        want =str (case .get ("expect")or "")
        if got !=want :
            failed .append (f"{case .get ('id')}（期望 {want } 实得 {got }）")
    rec (f"回放·{len (cases )} 条判例逐条对表",not failed ,
    "；".join (failed [:8 ])+(f"……共 {len (failed )} 条红"if len (failed )>8 else ""))

    # ② 规则↔考题双射（每条规则／每个语法形必有判例；每条判例必有规则）
    bij =bijection_problems (guard ,cases )
    rec (f"双射·{len (guard .rule_ids ())} 条规则／{len (guard .form_ids ())} 个语法形各有判例",
    not bij ,"；".join (bij [:8 ])if bij else "")

    # ③ 变异对照：删任一规则 → 其判例必红（证明判例真的在考那条规则）
    not_killed :list [str ]=[]
    for rid in guard .rule_ids ():
        try :
            mutant =guard .without (rid )
        except GuardError as exc :
            not_killed .append (f"{rid }（副本造不出：{exc }）")
            continue 
        mine =[c for c in cases if str (c .get ("rule"))==rid 
        and str (c .get ("expect"))in ("hit","deny","ask")]
        if not mine :
            continue 
        still_ok =all (_case_outcome (mutant ,c )==str (c .get ("expect"))for c in mine )
        if still_ok :
            not_killed .append (f"{rid }（删了它的判例还全绿＝判例没在考它）")
    rec (f"变异·删 {len (guard .rule_ids ())} 条规则其判例必红",not not_killed ,
    "；".join (not_killed [:8 ])if not_killed else "")

    # ④ 负例自证（内存坏料，不落盘）：闸可杀不是自证
    neg :list [str ]=[]
    secrets ,secrets_text =load_toml (__getattr__('SECRETS_FILE') )
    actions ,actions_text =load_toml (__getattr__('ACTIONS_FILE') )
    cases_doc ,cases_text =load_toml (__getattr__('CASES_FILE') )
    drifted =lock_body (secrets ,secrets_text +" ",actions ,actions_text ,cases_doc ,cases_text )
    if not verify_lock (drifted ):
        neg .append ("负例一未抓到：词典改一字锁表对表不红")
    broken =json .loads (canon (cases_doc ))
    dropped =str ((guard .secrets .get ("rule")or [{}])[0 ].get ("id"))
    broken ["case"]=[c for c in broken .get ("case")or []
    if str (c .get ("rule"))!=dropped ]
    if not bijection_problems (guard ,[c for c in broken .get ("case")or []
    if isinstance (c ,dict )]):
        neg .append ("负例二未抓到：删判例双射不红")
    empty =json .loads (canon (actions ))
    empty ["concept"]=[]
    if not validate_actions (empty ):
        neg .append ("负例三未抓到：行动词典掏空不红")

    rec ("负例·三类坏料锁表/双射/装载即验必红",not neg ,"；".join (neg )if neg else "")

    _print_results (results )
    ok =all (r [1 ]for r in results )
    print (json .dumps ({"tool":TOOL ,"status":"ok"if ok else "reject",
    "detail":{"cases":len (cases ),
    "failed":[r [0 ]for r in results if not r [1 ]]},
    "forms_pending":[]},ensure_ascii =False ))
    return 0 if ok else 1 


def _print_results (results :list [tuple [str ,bool ,str ]])->None :
    for name ,ok ,detail in results :
        mark ="PASS"if ok else "FAIL"
        line =f"  [{mark }] {name }"
        if detail and not ok :
            line +=f"  ← {detail [:200 ]}"
        print (line )


        # ==== CORE-END ====

        # ==========================================================================
        # 六、面专属段（py 面：来源四取钥＋命令面；runtime 面另有同式副本）
        # ==========================================================================
def live_keys_from_seats (env :dict |None =None )->list [str ]:
    """来源四（py 面）：经席位注册件解析在场席位的活钥匙值（不入册，只进内存）。"""
    import seats # 同面依赖（py/seats.py）；runtime 面另持同式副本（providers 面）
    try :
        doc =seats .load_registry ()
        names =[str (row .get ("name"))for row in seats .seat_rows (doc )]
    except Exception :# noqa: BLE001 — 席位册坏件＝没有活钥匙（如实空，不静默崩）
        return []
    out :list [str ]=[]
    for name in names :
        try :
            res =seats .resolve (name ,env =env ,doc =doc )
        except Exception :# noqa: BLE001
            continue 
        if res .api_key and res .api_key not in out :
            out .append (res .api_key )
    return out 

    # ==========================================================================
    # 七、命令面
    # ==========================================================================
def cmd_scan (text :str )->int :
    try :
        guard =load ()
    except GuardError as exc :
        print (json .dumps ({"tool":TOOL ,"status":"reject","detail":str (exc ),
        "forms_pending":[]},ensure_ascii =False ))
        return 1 
    out :dict [str ,list [dict ]]={}
    for surface in guard .secret_surfaces ():
        hits =guard .scan (surface ,text )
        if hits :
            out [surface ]=hits 
    verdict ={"decision":"allow","rule":"","form":"","tier":""}
    for surface in guard .action_surfaces ():
        v =guard .evaluate (surface ,text )
        if str (v .get ("decision")or "allow")!="allow":
            verdict =v 
            break 
    print (json .dumps ({"tool":TOOL ,"status":"ok",
    "detail":{"secrets":out ,"action":verdict },
    "forms_pending":[]},ensure_ascii =False ))
    return 0 


def cmd_relock (force :bool )->int :
    try :
        secrets ,secrets_text =load_toml (__getattr__('SECRETS_FILE') )
        actions ,actions_text =load_toml (__getattr__('ACTIONS_FILE') )
        cases ,cases_text =load_toml (__getattr__('CASES_FILE') )
    except GuardError as exc :
        print (json .dumps ({"tool":TOOL ,"status":"reject","detail":str (exc ),
        "forms_pending":[]},ensure_ascii =False ))
        return 1 
    body =lock_body (secrets ,secrets_text ,actions ,actions_text ,cases ,cases_text )
    problems =verify_lock (body )
    hard =[p for p in problems if "漂了"in p or "掏空"in p ]
    if hard and not force :
        print (json .dumps ({"tool":TOOL ,"status":"reject",
        "detail":{"drift":hard ,
        "hint":"既有条目漂了：确认是修订后用 --relock --force"},
        "forms_pending":[]},ensure_ascii =False ))
        return 1 
    path =write_lock (body )
    print (json .dumps ({"tool":TOOL ,"status":"ok",
    "detail":{"lock":str (path .relative_to (ROOT )),
    "self_proof":lock_self_proof (body )},
    "forms_pending":[]},ensure_ascii =False ))
    return 0 


def cmd_version ()->int :
    try :
        guard =load ()
    except GuardError as exc :
        print (json .dumps ({"tool":TOOL ,"status":"reject","detail":str (exc ),
        "forms_pending":[]},ensure_ascii =False ))
        return 1 
    print (json .dumps ({"tool":TOOL ,"status":"ok","detail":guard .versions ,
    "forms_pending":[]},ensure_ascii =False ))
    return 0 


def main (argv :list [str ])->int :
    if not argv :
        print (json .dumps ({"tool":TOOL ,"status":"usage",
        "detail":"py/guard.py --selftest | --relock | --scan <文本> | --version",
        "forms_pending":[]},ensure_ascii =False ))
        return 2 
    if argv ==["--selftest"]:
        return selftest ()
    if argv ==["--relock"]:
        return cmd_relock (False )
    if argv ==["--relock","--force"]:
        return cmd_relock (True )
    if argv [:1 ]==["--scan"]:
        return cmd_scan (argv [1 ]if len (argv )>1 else "")
    if argv ==["--version"]:
        return cmd_version ()
    print (json .dumps ({"tool":TOOL ,"status":"usage","detail":"参数不合",
    "forms_pending":[]},ensure_ascii =False ))
    return 2 


if __name__ =="__main__":
    sys .exit (main (sys .argv [1 :]))
