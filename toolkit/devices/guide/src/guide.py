"""自报家门（guide）——机器照法源与盘上实况自报今日真实，全部机械抽取，不手写数字。

用法：
    python3 py/guide.py             # 人读文本：门、现数、命令面、地图、红线指针
    python3 py/guide.py --json      # agent 面：同一批数字与清单的结构化 JSON
    python3 py/guide.py --agents    # 渲染仓根 AGENTS.md（模板 core/law/agents-template.toml）
    python3 py/guide.py --check     # 自检：册盘对表＋usage 机械抄＋AGENTS 新鲜度＋抽针自检＋负例夹具证闸可杀
    python3 py/guide.py --hold-emit [--surface <面文件>]        # 注入面指纹＋三枚抗退化抽针
    python3 py/guide.py --hold-verify --held <指纹> --probe <针1> --probe <针2> --probe <针3>
    python3 py/guide.py --hold-selftest                         # 抽针自检（四种坏料＋退化面）
退出码：0＝绿/产出；1＝有红；2＝用法错或工具异常。
stdout 末行输出单行 JSON（tool/status/detail/forms_pending）。

三层（RUL cli-registry）：事实层＝盘上实况（identities.tsv／claims.toml／rulings/／
device-plates／GATES／注册表／文件系统——数字一个不手写，全现抽）；模板层＝
core/law/agents-template.toml（叙述与版面判据，指路不抄原文，改叙述走模板随裁定）；
渲染层＝本件（--agents 渲仓根 AGENTS.md——生成物，头标勿手改，重渲 diff 零即新鲜，
手改即红，--check 执法、进 gates 自报门）。

纪律：确定（无时间戳无随机，同盘况渲同字节）；不编造（缺件即红，不拿默认值冒充）；
数字不落档（AGENTS 里的数字是渲染时现抽的，重渲即随盘换血）。
"""
from __future__ import annotations 
import desk_wake as _wake 
import copy 
import json 
import subprocess 
import sys 
import tomllib 
from pathlib import Path 
sys .path .insert (0 ,str (Path (__file__ ).resolve ().parent ))
sys .path .insert (0 ,str (_wake .path ('py_face')))
import cli_registry as cr 
import gates as gates_mod 
import certificates as cert_mod 
import signoff as signoff_mod 
import hold_check as hold_mod 

def __getattr__ (name :str ):
    """模块级位置常量：**用到时再求值**（PEP 562）。

    导入期不取路径——本模块可被不经总台唤醒的路径直接 import（测试侧导法）；
    真用到时由 desk_wake 失败关闭（工具不许自己找仓根）。
    """
    _lazy ={
    'AGENTS':lambda :_wake .path ('file_repo_agents_md'),
    'CLAIMS':lambda :_wake .path_join ('dir_core','_material')/'claims.toml',
    'IDENTITIES':lambda :_wake .path ('generated')/'model'/'identities.tsv',
    'LAW':lambda :_wake .path ('dir_core')/'law',
    'MODEL':lambda :_wake .path ('dir_core')/'mathematical-model',
    'PLATES':lambda :_wake .path_join ('dir_core','device-plates.toml'),
    'ROOT':lambda :_wake .project_dir (Path (__file__ )),
    'TEMPLATE':lambda :_wake .path_join ('dir_core','agents-template.toml'),
    }
    if name in _lazy :
        return _lazy [name ]()
    raise AttributeError (f"module {__name__ !r } has no attribute {name !r }")
TOOL ='guide'
SECTION_KINDS =('intro','roots','redlines','numbers','commands','clone')
PROSE_KINDS =('intro','roots','clone')

def emit (status :str ,detail ,code :int )->int :
    print (json .dumps ({'tool':TOOL ,'status':status ,'detail':detail ,'forms_pending':[]},ensure_ascii =False ))
    return code 

def count_identities ()->int :
    """identities.tsv 数据行数（首行是表头 fact_id——不是表头即红，不猜）。"""
    lines =__getattr__('IDENTITIES') .read_text (encoding ='utf-8').splitlines ()
    if not lines or not lines [0 ].startswith ('fact_id\t'):
        raise ValueError (f'{__getattr__('IDENTITIES') } 首行不是表头（fact_id\\t…）——事实面变了，本工具须对表修')
    return sum ((1 for ln in lines [1 :]if ln .strip ()))

def count_claims ()->int :
    doc =tomllib .loads (__getattr__('CLAIMS') .read_text (encoding ='utf-8'))
    return len (doc .get ('claim',[]))

def count_rulings ()->int :
    return len (list ((__getattr__('LAW') /'rulings').glob ('*.md')))

def plate_facts ()->dict :
    doc =tomllib .loads (__getattr__('PLATES') .read_text (encoding ='utf-8'))
    plates =doc .get ('plate',[])
    watch_gate =[p ['id']for p in plates if str (p .get ('watch','')).startswith ('gate:')]
    watch_gw =[p ['id']for p in plates if str (p .get ('watch','')).startswith ('gateway:')]
    sealed =[p ['id']for p in plates if p .get ('sealed')is True ]
    return {'total':len (plates ),'watch_gate':watch_gate ,'watch_gateway':watch_gw ,'sealed':sealed }

def tracked_paths ()->set [Path ]:
    """git 跟踪事实（相对仓根）：脸只反映已提交的仓，未跟踪／本机垃圾不入脸——
    否则同一提交在不同检出渲出不同 AGENTS，新鲜度门就成了盘况门。"""
    out =subprocess .run (['git','-C',str (__getattr__('ROOT') ),'ls-files','-z'],capture_output =True ,text =True ).stdout 
    return {Path (x )for x in out .split ('\x00')if x }

def map_facts ()->dict :
    """两根结构＋generated/ 的地图，机械扫 git 跟踪事实（排序保确定；未跟踪不入脸）。"""
    tracked =tracked_paths ()

    def rel (p :Path )->Path :
        return p .relative_to (__getattr__('ROOT') )

    def dirs (p :Path )->list [str ]:
        base =rel (p )if p !=__getattr__('ROOT') else Path ('.')
        names =set ()
        for t in tracked :
            parts =t .parts if base ==Path ('.')else t .parts [len (base .parts ):]if t .parts [:len (base .parts )]==base .parts else ()
            if len (parts )>=2 and (not parts [0 ].startswith ('.')):
                names .add (parts [0 ])
        return sorted (names )

    def files (p :Path ,pat :str )->list [str ]:
        base =rel (p )
        return sorted ((t .name for t in tracked if t .parent ==base and t .match (pat )))
        # 设备面／引擎面向**登记面与键表**取（不写死目录；搬后布局同式）：
        #   设备 src＝toolkit/registry.toml 各设备的键（文件键取父目录）；
        #   共享库／引擎各按键取现位。扫描仍是 git 跟踪事实（确定、可复现）。
    reg_doc =tomllib .loads ((_wake .path ('toolkit_devices').parent /'registry.toml').read_text (encoding ='utf-8'))
    device_srcs =[]
    for _name ,_key in sorted ((reg_doc .get ('devices')or {}).items ()):
        _p =_wake .path (str (_key ))
        _p =_p .parent if _p .is_file ()else _p 
        if _p .parent .name =='src':# 键指包内件／包目录 ⇒ 归到该设备的 src
            _p =_p .parent 
        if 'engine'in _p .parts :# runtime 指针行不是 toolkit 设备面
            continue 
        if 'shared'in _p .parts :# 共享库另有栏位，不混进设备面
            continue 
        device_srcs .append (_p )

    def py_under (paths :list [Path ])->list [str ]:
        bases =[rel (p )for p in paths ]
        return sorted (str (t )for t in tracked 
        if t .suffix =='.py'and any (t .parent ==b or b in t .parents for b in bases ))

    shared =[_wake .path ('toolkit_shared')]
    runtime_root =_wake .path ('engine_runtime')
    kernel_root =_wake .path ('engine_kernel')
    return {'root_dirs':dirs (__getattr__('ROOT') ),'root_files':sorted ((t .name for t in tracked if len (t .parts )==1 and (not t .name .startswith ('.'))and (t .name !=__getattr__('AGENTS') .name ))),'law_toml':files (__getattr__('LAW') ,'*.toml'),'law_dirs':dirs (__getattr__('LAW') ),'books':[f for f in files (__getattr__('MODEL') ,'*.toml')],'device_count':len (device_srcs ),'device_py':py_under (device_srcs ),'shared_py':py_under (shared ),'runtime_py':py_under ([runtime_root ]),'kernel_py':py_under ([kernel_root ]),'generated':dirs (__getattr__('ROOT') /'generated')}

def facts ()->dict :
    rows ,_ =cr .load ()
    return {'identities':count_identities (),'claims':count_claims (),'rulings':count_rulings (),'plates':plate_facts (),'gates':[{'gate':g ,'cli':n }for g ,n ,_ in gates_mod .GATES ],'registry':{'repo':[r for r in rows if r ['scope']=='repo'],'runtime':[r for r in rows if r ['scope']=='runtime'],'in_gates':sorted ((r ['name']for r in rows if r ['in_gates']))},'map':map_facts ()}

def validate_template (doc :dict )->tuple [list [dict ],list [dict ],tuple [str ,str ],list [str ]]:
    """校验并取出（sections, redlines, meta, problems）；problems 非空即拒渲（失败关闭）。"""
    problems :list [str ]=[]
    sections =doc .get ('section',[])
    redlines =doc .get ('redline',[])
    meta =(str (doc .get ('template',{}).get ('title','')),str (doc .get ('template',{}).get ('header','')))
    if not str (doc .get ('template',{}).get ('ruling','')).strip ():
        problems .append ('[template].ruling 缺——授权链指针必须有')
    if not meta [0 ].strip ():
        problems .append ('[template].title 缺')
    if not meta [1 ].strip ():
        problems .append ('[template].header 缺')
    ids :set [str ]=set ()
    redline_slots =0 
    for i ,sec in enumerate (sections ):
        tag =f'section[{i }]'
        kind =sec .get ('kind')
        if kind not in SECTION_KINDS :
            problems .append (f'{tag } kind={kind !r } 越闭集 {list (SECTION_KINDS )}')
            continue 
        allowed ={'id','kind','title'}|({'text'}if kind in PROSE_KINDS else set ())
        if (missing :=({'id','kind','title'}-set (sec ))):
            problems .append (f'{tag } 缺键 {sorted (missing )}')
        if (extra :=(set (sec )-allowed )):
            problems .append (f'{tag } 多余键 {sorted (extra )}（{kind } 槽位键闭集 {sorted (allowed )}）')
        if not str (sec .get ('title','')).strip ():
            problems .append (f'{tag } 标题为空')
        sid =str (sec .get ('id',''))
        if sid in ids :
            problems .append (f'{tag } id={sid !r } 重复')
        ids .add (sid )
        if kind =='redlines':
            redline_slots +=1 
    if redline_slots !=1 :
        problems .append (f'redlines 槽位须恰一段，现 {redline_slots } 段')
    if not redlines :
        problems .append ('[[redline]] 零条——红线指针至少一条')
    for i ,rl in enumerate (redlines ):
        for key in ('label','ptr'):
            if not str (rl .get (key ,'')).strip ():
                problems .append (f'redline[{i }] 缺 {key }（非空）')
        if (extra :=(set (rl )-{'label','ptr'})):
            problems .append (f'redline[{i }] 多余键 {sorted (extra )}（键闭集 label/ptr）')
    return (sections ,redlines ,meta ,problems )

def load_template ()->tuple [list [dict ],list [dict ],tuple [str ,str ],list [str ]]:
    try :
        doc =tomllib .loads (__getattr__('TEMPLATE') .read_text (encoding ='utf-8'))
    except (OSError ,tomllib .TOMLDecodeError )as exc :
        return ([],[],('',''),[f'模板件读不了：{exc }'])
    return validate_template (doc )

def _map_lines (m :dict )->list [str ]:
    gen ='／'.join (m ['generated'])
    return [f"- 仓根：{'／'.join (m ['root_dirs'])}（另 {'、'.join (m ['root_files'])}）",f"- core/law/：{'、'.join (m ['law_toml'])}＋子目录 {'、'.join (m ['law_dirs'])}；core/mathematical-model/：{len (m ['books'])} 本模型书＋_material/",f"- 设备面：登记面 {m ['device_count']} 台（toolkit/registry.toml，src 位置按键取）；设备代码 {len (m ['device_py'])} 件（各设备 src/ 下 .py）；共享库 {len (m ['shared_py'])} 件（toolkit/shared/）",f"- 引擎：engine/runtime {len (m ['runtime_py'])} 件（.py）、engine/kernel（真机内核，Rust）",f'- generated/：{gen }（生成物勿手改，随批重渲）']

def _numbers_lines (f :dict )->list [str ]:
    p =f ['plates']
    return [f"- 公式身份：{f ['identities']} 条（generated/model/identities.tsv）",f"- 材料断言：{f ['claims']} 条（core/mathematical-model/_material/claims.toml）",f"- 裁定：{f ['rulings']} 件（core/law/rulings/）",f"- 铭牌：{p ['total']} 张——被组件引用＋值守面之外无人盯即红；声明值守 {len (p ['watch_gate'])+len (p ['watch_gateway'])} 张（gate {len (p ['watch_gate'])}／gateway {len (p ['watch_gateway'])}）、封存 {len (p ['sealed'])}（core/law/device-plates.toml）",f"- 门：{len (f ['gates'])} 道（GATES 现数，名册在册的 gates 设备）",f"- CLI：{len (f ['registry']['repo'])} 件仓内（被门引 {len (f ['registry']['in_gates'])} 件）＋{len (f ['registry']['runtime'])} 行 runtime 指针（core/law/cli-registry.toml）"]

def _commands_lines (f :dict )->list [str ]:
    by_name ={r ['name']:r for r in f ['registry']['repo']+f ['registry']['runtime']}
    out =['统一入口：python3 sih <名> [参数…]（薄壳，参数原样转发；无参即列全部命令）','',f"门（{len (f ['gates'])} 道，按跑序——门与注册表双向对齐，gates 自检执法）："]
    for i ,g in enumerate (f ['gates'],start =1 ):
        out .append (f"{i }. {g ['gate']} ← {g ['cli']}（{by_name [g ['cli']]['path']}）")
    out +=['',f"命令（{len (f ['registry']['repo'])} 件仓内＋{len (f ['registry']['runtime'])} 行指针）："]
    for r in f ['registry']['repo']:
        mark ='（门）'if r ['in_gates']else ''
        out .append (f"- {r ['name']}{mark } {r ['usage']}")
    for r in f ['registry']['runtime']:
        out .append (f"- {r ['name']}（runtime 未收编·指针行） {r ['usage']}")
    return out 

def render_agents (meta :tuple [str ,str ],sections :list [dict ],redlines :list [dict ],f :dict )->str :
    """照模板节序渲 AGENTS.md——模板定顺序与标题，guide 只填机械面。无时间戳无随机。"""
    t =f 
    out :list [str ]=[]
    for sec in sections :
        kind ,title =(sec ['kind'],sec ['title'])
        out .append (f'## {title }')
        out .append ('')
        if kind in PROSE_KINDS :
            out .append (sec ['text'].strip ())
            if kind =='roots':
                out +=['','地图（机械扫，今日盘况）：']+_map_lines (t ['map'])
        elif kind =='redlines':
            out +=[f"- **{rl ['label'].strip ()}** → {rl ['ptr'].strip ()}"for rl in redlines ]
        elif kind =='numbers':
            out +=_numbers_lines (t )
        elif kind =='commands':
            out +=_commands_lines (t )
        out .append ('')
    head =[f'# {meta [0 ]}','',f'> {meta [1 ]}（RUL cli-registry；叙述与版面住 core/law/agents-template.toml——改叙述走模板随裁定，数字渲染时机械抽取）。','']
    return '\n'.join (head +out ).rstrip ('\n')+'\n'

def human_lines (f :dict ,redlines :list [dict ])->list [str ]:
    p =f ['plates']
    gate_names ='、'.join ((g ['gate']for g in f ['gates']))
    return ['司衡仓自报（guide）——今日真实，全部机械抽取（无时间戳，同盘况渲同字节）',f"门：{len (f ['gates'])} 道（GATES 现数）——{gate_names }",f"现数：公式身份 {f ['identities']}｜材料断言 {f ['claims']}｜裁定 {f ['rulings']}｜铭牌 {p ['total']}（值守 {len (p ['watch_gate'])+len (p ['watch_gateway'])}、封存 {len (p ['sealed'])}）",f"CLI：仓内 {len (f ['registry']['repo'])} 件（被门引 {len (f ['registry']['in_gates'])}）＋runtime 指针 {len (f ['registry']['runtime'])} 行；统一入口 python3 sih <名>",f"地图：core/{{{','.join (f ['map']['law_dirs'])}}}｜py/ {len (f ['map']['py_cli'])} 件｜rust/{','.join (f ['map']['rust'])}｜generated/{{{','.join (f ['map']['generated'])}}}",'红线（只给指针）：']+[f"  - {rl ['label'].strip ()} → {rl ['ptr'].strip ()}"for rl in redlines ]+[cert_mod .format_debt_line (cert_mod .evidence_rows ()),signoff_mod .format_mandate_line ()]

def disk_cli_paths ()->set [str ]:
    """盘上 CLI：py/ 顶层与 py/ 各子包一层带 __main__ 守卫的脚本（相对仓根路径集）。

    子包一层扫描（活页账 v2 波三 F 台账门批扩）：py/<子包>/*.py——页账命令行
    （py/page_ledger/cli.py／extverify.py）等包内 CLI 上册后，册盘对表才闭合
    （缺此层＝册外有 CLI 查不到，自报门瞎）。
    """
    out :set [str ]=set ()
    dirs =[__getattr__('ROOT') /'py']
    dirs +=sorted ((d for d in (__getattr__('ROOT') /'py').iterdir ()if d .is_dir ()))
    for d in dirs :
        for f in sorted (d .glob ('*.py')):
            text =f .read_text (encoding ='utf-8')
            if '__main__'in text and '__name__'in text :
                out .add (str (f .relative_to (__getattr__('ROOT') )))
    return out 

def declared_target (rel :str )->Path :
    """登记串→盘上位：与 sih 同一读法（``cli_registry`` 解析登记串；只解析不查件）。

    三方共用同一读法（sih／gates／guide），防漂成两本账；登记串对不上任何
    逻辑键即红（不许回退成「按仓根相对串直接拼」那种旧办法）。
    """
    return cr .resolve_declared (rel )

def registry_disk_problems (rows :list [dict ])->list [str ]:
    """册盘对表：盘上 CLI 恰好在册（缺行＝册外有 CLI；多行＝册上指空）。

    「指空」判据（两半都留，不为过而改弱）：
      1. 登记的 path **在盘上不存在** → 红「注册表指空：在册却不在盘」；
      2. 登记的 path **在盘上存在、但没有 ``__main__``／``__name__`` 守卫** → 仍红
         「注册表指空：… 丢了 ``__main__`` 守卫」（照 ``disk_cli_paths()`` 同一个判法
         读该件文本里找 ``__main__`` 与 ``__name__``）；
      3. 登记的 path 在盘上存在且带守卫（设备面 ``toolkit/devices/*/src/`` 的行属这一类）→ 不红。

    理由：目标布局的设备源件不在 ``py/`` 面下，旧判据把「不在 py/ 扫描集」一律当
    指空＝误报；但不因此放松第 1、2 条两处检测。
    """
    problems :list [str ]=[]
    on_disk =disk_cli_paths ()
    in_book ={r ['path']for r in rows if r ['scope']=='repo'}
    for p in sorted (on_disk -in_book ):
        problems .append (f'册外有 CLI：{p } 带 __main__ 却不在注册表（加命令＝加一行＋裁定口径）')
    for p in sorted (in_book -on_disk ):
        target =declared_target (p )
        if not target .is_file ():
            problems .append (f'注册表指空：{p } 在册却不在盘')
            continue 
        if not _has_main_guard (target ):
            problems .append (f'注册表指空：{p } 在册却不在盘（或丢了 __main__ 守卫）')
    return problems 

def _has_main_guard (path :Path )->bool :
    """件是否带 ``__main__`` 守卫（照 ``disk_cli_paths()`` 同一个判法读该件文本）。"""
    try :
        text =path .read_text (encoding ='utf-8')
    except OSError :
        return False 
    return '__main__'in text and '__name__'in text 

def usage_problems (rows :list [dict ])->list [str ]:
    """usage 机械抄对表：每 repo 行 usage 须与 path 件头注释首行逐字同（runtime 行跳过）。"""
    problems :list [str ]=[]
    for r in rows :
        if r ['scope']!='repo':
            continue 
        first =cr .docstring_first_line (__getattr__('ROOT') /r ['path'])
        if first is None :
            problems .append (f"{r ['name']}：{r ['path']} 无头注释——usage 无抄写源")
        elif first !=r ['usage']:
            problems .append (f"{r ['name']}：usage 与头注释首行不一致（册：{r ['usage']!r }｜头注：{first !r }）——改头注释首行须同批改注册表")
    return problems 

def freshness_problems (on_disk :str |None ,fresh :str )->list [str ]:
    """AGENTS 新鲜度：盘上缺件或与重渲逐字节不同即红。"""
    if on_disk is None :
        return ['仓根 AGENTS.md 缺件——python3 py/guide.py --agents 首渲']
    if on_disk !=fresh :
        return ['AGENTS.md 陈旧或被手改（重渲 diff 非零）——python3 py/guide.py --agents 重渲；手改即红，改叙述走 core/law/agents-template.toml']
    return []

def check ()->int :
    problems :list [str ]=[]
    rows ,load_problems =cr .load ()
    sections ,redlines ,meta ,tpl_problems =load_template ()
    problems +=load_problems 
    problems +=tpl_problems 
    if not load_problems :
        problems +=registry_disk_problems (rows )
        problems +=usage_problems (rows )
    if not tpl_problems and sections :
        fresh =render_agents (meta ,sections ,redlines ,facts ())
        on_disk =__getattr__('AGENTS') .read_text (encoding ='utf-8')if __getattr__('AGENTS') .is_file ()else None 
        problems +=freshness_problems (on_disk ,fresh )
        problems +=hold_mod .surface_problems (on_disk if on_disk is not None else fresh )
    if not load_problems and rows :
        bad_rows =copy .deepcopy (rows )
        repo_idx =next ((i for i ,r in enumerate (rows )if r ['scope']=='repo'))
        bad_rows .pop (repo_idx )
        if not registry_disk_problems (bad_rows ):
            problems .append ('负例型一未抓到：删注册表行册盘对表不红')
        bad_usage =copy .deepcopy (rows )
        bad_usage [repo_idx ]['usage']=bad_usage [repo_idx ]['usage']+'Ｘ'
        if not usage_problems (bad_usage ):
            problems .append ('负例型二未抓到：usage 篡改机械抄查不红')
    if not tpl_problems and sections :
        fresh =render_agents (meta ,sections ,redlines ,facts ())
        if not freshness_problems (fresh [:-1 ]+'Ｘ',fresh ):
            problems .append ('负例型三未抓到：AGENTS 篡改新鲜度查不红')
        bad_tpl ={'template':{'ruling':'x','title':'x','header':'x'},'section':[dict (sections [0 ],extra_key =1 )],'redline':[{'label':'a','ptr':'b'}]}
        _ ,_ ,_ ,bad_p =validate_template (bad_tpl )
        if not bad_p :
            problems .append ('负例型四未抓到：坏模板（多余键）拒载查不红')
    degenerate ='\n'.join ((f'- [narrative] 同一段叙事重复出现，抽针必然退化。第{i :02d}行'for i in range (1 ,91 )))
    if not hold_mod .surface_problems (degenerate ):
        problems .append ('负例型五未抓到：三针雷同的退化面抽针自检不红')
    if problems :
        print ('guide --check 红：')
        for p in problems :
            print (f'  - {p }')
        return emit ('reject',problems ,1 )
    print ('guide --check 绿：注册表对盘对表、usage 机械抄、AGENTS 新鲜度、注入面抽针自检四查过；负例五型自证可杀。')
    return emit ('ok','四查＋负例五型',0 )

def main (argv :list [str ])->int :
    if argv ==[]:
        _ ,redlines ,_ ,problems =load_template ()
        if problems :
            return emit ('reject',problems ,2 )
        for ln in human_lines (facts (),redlines ):
            print (ln )
        return emit ('ok','人读面',0 )
    if argv ==['--json']:
        _ ,redlines ,_ ,problems =load_template ()
        if problems :
            return emit ('reject',problems ,2 )
        f =facts ()
        print (json .dumps ({'tool':TOOL ,'facts':{'identities':f ['identities'],'claims':f ['claims'],'rulings':f ['rulings'],'plates':f ['plates'],'gates':f ['gates'],'cli_total':len (f ['registry']['repo'])+len (f ['registry']['runtime']),'cli_repo':len (f ['registry']['repo']),'cli_in_gates':len (f ['registry']['in_gates']),'redlines':[{'label':rl ['label'],'ptr':rl ['ptr']}for rl in redlines ],'map':f ['map']}},ensure_ascii =False ,indent =2 ))
        return 0 
    if argv ==['--agents']:
        sections ,redlines ,meta ,problems =load_template ()
        if problems :
            print ('模板红（失败关闭，拒渲）：')
            for p in problems :
                print (f'  - {p }')
            return emit ('reject',problems ,1 )
        __getattr__('AGENTS') .write_text (render_agents (meta ,sections ,redlines ,facts ()),encoding ='utf-8')
        print (f'已渲 {__getattr__('AGENTS') .relative_to (__getattr__('ROOT') )}（生成物·勿手改；新鲜度归 --check 执法）')
        return emit ('ok',str (__getattr__('AGENTS') .relative_to (__getattr__('ROOT') )),0 )
    if argv ==['--check']:
        return check ()
    if argv and argv [0 ]in ('--hold-emit','--hold-verify','--hold-selftest'):
        cmd ={'--hold-emit':'emit','--hold-verify':'verify','--hold-selftest':'--selftest'}[argv [0 ]]
        return hold_mod .main ([cmd ]+argv [1 :])
    return emit ('usage',f'不认得参数 {argv }',2 )
if __name__ =='__main__':
    sys .exit (main (sys .argv [1 :]))
