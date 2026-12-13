"""法源覆盖（lawcov）——凡改过法源面的提交，其公式身份／符号变更必须有已签事件覆盖。

用法：
    python3 sih lawcov check                 # 基线（缺省 9b8b65c4）到 HEAD
    python3 sih lawcov check --base <ref>    # 指定基线（git 可达 commit）
    python3 sih lawcov check --json          # 附机器面明细
    python3 sih lawcov list-face             # 列法源面清单与理由
退出码：0＝绿（全部有覆盖）；1＝红（点名提交／变更／缺包）；2＝用法错或工具异常。
stdout 末行输出单行 JSON（tool/status/detail/forms_pending）。

页根（R130.3(2)）：页账形态下 check 经**注入件**（py/ledger_page_root.py 同款读法）
取法源页根再用它读已签事件——环境里的 SIH_LEDGER_HOME 与法源不一致 ⇒ 明报红
（单行 JSON reject、非零退出）；旧路形态 ⇒ 静默不取（行为与修前逐字相同）。

为什么有这道门（总审计 A3 第 5 项）：git merge 不触发 pre-commit（本仓钩子目录
只有 pre-commit，没有 pre-merge-commit），因此「在工作树里提交、再合并」可以
完全绕开签核门——L2（2f14016d）、N1（f6eb892e）两批法源改动就是这样进来的，
至今没有 E1 证据包。本门不看提交信息里有没有「签」字（那是可伪造的旁路），
只机械对表：把每个改过法源面文件的提交的变更集（用该提交自身版本的
signoff.repo_snapshot／compute_signals 在临时树里现算，避免用新代码读旧法）
逐个变更项（fact_id＋变更种类）拿到签核台账里找已签事件——kind 必须是
human_signed／evidence_signed／delegated_signed，且未被 signoff_retracted 撤掉，
且该事件是「改动之后才进入本树」的（intro commit 不是本提交第一父的祖先；
这一条挡住拿基线前的旧包冒充覆盖）。

判据边界（如实声明）：
  · 人签事件（human_signed）按 schema 只记 packet_hash、不记 changes；其变更清单从
    hash 绑定的签核包里取（D1／政策类必须人签，代签授权不覆盖该面）。事件与包仍是
    两道既有闸：包要过核签四查，事件要过红线五。
  · 事件台账只存 fact_id＋kinds，不存字段级 before/after；本门因此只能绑到
    fact_id＋kind＋时间窗，字段级「同一符号后来又被别的包签过」这类冒充仍属
    审计残余面（本批不扩 schema，扩 schema 须另立批）。
  · 本门要求三种「已签」事件；auto_signed 不算（D0 纯标签／注释不进门面）。
  · 合并提交照算：相对第一父的整批变更都要有覆盖——这正是 merge 绕过钩子的口。
"""
from __future__ import annotations
import desk_wake as _wake
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
sys.path.insert(0, str(_wake.path_join('toolkit_devices', 'lawcov', 'src')))
ROOT = _wake.project_dir(Path(__file__))
sys.path.insert(0, str(ROOT.joinpath(_wake.rel('py_face'))))
import signoff
TOOL = 'lawcov'
DEFAULT_BASE = '9b8b65c43a6d34cd2a06ab27126f16d33e9aeb1b'
LAW_FACE = ((_wake.rel('core_mathematical_model'), '公式本体：模型书 *.toml 是 fact 的唯一定义面；_material 材料锚同批'), (_wake.rel('core_law', 'signature.toml'), '符号表：type／term／status 变即公式解释面变（政策 symbols_changed）'), (_wake.rel('core_law', 'sorts.toml'), '种类册：Lean 语义域与参数序（政策 sorts_changed）'), (_wake.rel('core_law', 'terms.toml'), '词册：公式人话 gloss 的用词面（政策 terms_changed）'), (_wake.rel('core_law', 'expr-gap.toml'), '类型缺口台账：未定型公式的挂账面（N1 收口对象）'), (_wake.rel('core_law', 'axioms'), '公理册：axiom_context 指纹的来源（政策 axioms_changed）'), (_wake.rel('core_law', 'rebases'), '身份变更申报：改既有公式必须留一张，改它就是改追溯链'), (_wake.rel('core_law', 'rulings'), '裁定：签发即生效／待签即草稿，机制所依法源依据'), (_wake.rel('core_law', 'signoff-policy.toml'), '核签判据自身（档位／容许变更种类）'), (_wake.rel('core_law', 'gate-wiring.toml'), '门与验收口径接线（政策政策面）'), (_wake.rel('core_law', '*-policy.toml'), '其余政策件：判据住数据件，改判据即改法源'))
SIGNED_KINDS = frozenset({'human_signed', 'evidence_signed', 'delegated_signed'})
EXEMPT_ONLY_KINDS = frozenset({'label', 'gloss'})

class LawcovError(Exception):
    """工具异常（git 读不了／快照算不出）——失败关闭，调用方判红。"""

def _git(*args: str, cwd: Path | None=None, binary: bool=False):
    proc = subprocess.run(['git', *args], cwd=str(cwd or ROOT), capture_output=True, text=not binary)
    if proc.returncode != 0:
        err = proc.stderr if not binary else proc.stderr.decode('utf-8', 'replace')
        raise LawcovError(f"git {' '.join(args)} 失败：{err.strip()[:400]}")
    return proc.stdout

def _rev(ref: str) -> str:
    return _git('rev-parse', '--verify', f'{ref}^{{commit}}').strip()

def law_face_paths() -> list[str]:
    return [path for path, _why in LAW_FACE]

def _is_law_face(rel: str) -> bool:
    """机械判定一份仓内路径是否落在法源面（用于报告文件名，不用于 git 过滤）。"""
    import fnmatch
    for pat, _why in LAW_FACE:
        if fnmatch.fnmatch(rel, pat) or rel == pat or rel.startswith(pat.rstrip('/*') + '/'):
            return True
    return False
#: 抽树面（现布局 R36-U）：快照要「用该提交自身代码」算，代码面＝py／core／toolkit
#: （设备各归各的 src）、engine/runtime（引导件与设备都按它装配导入面）；records/ledger、
#: records/signoff、generated 三个数据面不算快照内容，只喂该提交自己 core/paths.toml 的
#: 键位读件（signoff 等模块在**导入期**取（on_missing=fail）账本／包仓位，缺件即红）——
#: 抽进来只为让「缺件即红」照旧生效，快照本身一字不读它们。
#: R40-G2：仓根标志件 ``lean-toolchain`` 一并抽（老布局驱动靠 root 设备的标志组
#: 自认仓根——缺这一件，旧提交（如 57e58f1c）的快照一律 root_not_found）。
_SNAPSHOT_FACES = (_wake.rel('py_face'), _wake.rel('dir_core'), 'toolkit', _wake.rel('engine_runtime'),
                   _wake.rel('records_ledger'), _wake.rel('dir_records_signoff'), _wake.rel('generated'), 'lean-toolchain')

#: 现布局驱动：照总台同一套唤醒引导（py/boot.py 装配导入面＋desk_wake 唤醒）。
_DRIVER = (
    "import json, os, sys\n"
    "from pathlib import Path\n"
    "root = Path(os.environ['SIH_DESK_PROJECT_DIR']).resolve()\n"
    "sys.path.insert(0, str(root / 'py'))\n"
    "import boot\n"
    "dirs = [str(root / 'py'), *boot.import_surface_dirs(root), str(root / 'engine' / 'runtime')]\n"
    "for d in reversed(dirs):\n"
    "    if d not in sys.path:\n"
    "        sys.path.insert(0, d)\n"
    "import pathreg, desk_wake\n"
    "desk_wake.wake(project_dir=root, paths=pathreg.Registry(root),\n"
    "               ledger=json.loads(os.environ.get('SIH_DESK_LEDGER') or '{}'),\n"
    "               ticket=os.environ.get('SIH_DESK_TICKET') or None)\n"
    "import signoff\n"
    "s = signoff.repo_snapshot()\n"
    "s['terms'] = sorted(s['terms'])\n"
    "json.dump(s, sys.stdout, ensure_ascii=False, sort_keys=True)\n"
)

#: 老布局驱动（desk 唤醒面之前）：设备都在 py/ 面，直接按 PYTHONPATH 导入。
_LEGACY_DRIVER = "import json,sys\nimport signoff\ns = signoff.repo_snapshot()\ns['terms'] = sorted(s['terms'])\njson.dump(s, sys.stdout, ensure_ascii=False, sort_keys=True)\n"

def _has_path(rev: str, rel: str) -> bool:
    """该提交里有没有这个面（只问在不在，不读内容）。"""
    proc = subprocess.run(['git', 'cat-file', '-e', f'{rev}:{rel}'], cwd=str(ROOT), capture_output=True)
    return proc.returncode == 0

def _pick_driver(dest: Path) -> str:
    """按**唤醒件在不在**选驱动：树里有 ``py/desk_wake.py``（现布局）⇒ 总台唤醒引导。

    R40-G2：判据从「有没有 ``py/boot.py``」改到唤醒件。修前 57e58f1c 一类树
    （有 ``py/boot.py``、无 ``py/desk_wake.py``）被判成现布局，启动即缺件。
    """
    return _DRIVER if (dest / _wake.rel('py_face') / 'desk_wake.py').is_file() else _LEGACY_DRIVER

def _run_driver(driver: str, dest: Path, env: dict) -> tuple[bool, str]:
    """跑一次快照驱动 ⇒ (成功与否, 成功时 stdout／失败时末行错)。"""
    proc = subprocess.run([sys.executable, '-c', driver], cwd=str(dest), env=env, capture_output=True, text=True, timeout=300)
    if proc.returncode == 0:
        return True, proc.stdout
    err_lines = (proc.stderr or proc.stdout).strip().splitlines()
    return False, (err_lines[-1][:300] if err_lines else '')

def _extract_tree(rev: str, dest: Path) -> None:
    faces = [p for p in _SNAPSHOT_FACES if _has_path(rev, p)]
    if not faces:
        raise LawcovError(f'{rev[:8]} 树里连代码面（py／core）都没有——不是本仓提交？')
    data = _git('archive', rev, *faces, binary=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as tf:
        tf.extractall(dest)

def snapshot(rev: str) -> dict:
    """取某提交的法源快照（facts／axioms／terms／term_table／symbols／sorts／policies）。

    口径照旧：**用该提交自己的代码**在临时树里现算（不许拿新代码读旧法）；算不出仍
    fail-closed 抛 :class:`LawcovError`。驱动按 :func:`_pick_driver` 选（树里有
    ``py/desk_wake.py`` ⇒ 走总台同一套唤醒引导，否则直接按 ``py`` 面导入）；首选的
    驱动起不来（典型：树里布局与判据不符）再退另一种驱动试一次——**两种都起不来
    才算不出**，报两种各自的末行错。
    """
    with tempfile.TemporaryDirectory(prefix='lawcov-') as tmp:
        dest = Path(tmp)
        _extract_tree(rev, dest)
        env = dict(os.environ)
        env['PYTHONPATH'] = str(dest / _wake.rel('py_face'))
        # 唤醒上下文一律现建：父进程的账本票／项目目录不许漏进临时树（否则读回真仓账册）。
        env['SIH_DESK_PROJECT_DIR'] = str(dest)
        for leaked in ('SIH_DESK_LEDGER', 'SIH_DESK_TICKET'):
            env.pop(leaked, None)
        primary = _pick_driver(dest)
        fallback = _LEGACY_DRIVER if primary is _DRIVER else _DRIVER
        ok, out = _run_driver(primary, dest, env)
        if not ok:
            primary_err = out
            ok, out = _run_driver(fallback, dest, env)
            if not ok:
                label = ('现布局', '老布局') if primary is _DRIVER else ('老布局', '现布局')
                raise LawcovError(f'{rev[:8]} 法源快照算不出（用该提交自身代码）：{label[0]}={primary_err}；{label[1]}={out}')
        snap = json.loads(out)
    snap['terms'] = set(snap.get('terms', []))
    return snap

def _gated_changes(before: dict, after: dict) -> list[dict]:
    """快照差 → 需要覆盖的变更项（fact_id＋kind；纯 label/gloss 不进门面）。"""
    _signals, changes = signoff.compute_signals(before, after)
    out = []
    for ch in changes:
        kinds = [k for k in ch['kinds'] if k not in EXEMPT_ONLY_KINDS]
        if kinds:
            item = {'fact_id': ch['fact_id'], 'kinds': sorted(kinds)}
            if 'before_sha' in ch or 'after_sha' in ch:
                item['before_sha'] = ch.get('before_sha')
                item['after_sha'] = ch.get('after_sha')
            dig = signoff._hash_bearing_change(ch).get('detail_digest')
            if dig:
                item['detail_digest'] = dig
            out.append(item)
    return out

def _packet_change_index(stores: list | None=None) -> dict[str, list[dict]]:
    """已签包的变更清单索引（packet_hash → changes）——**只收四查过的包**。

    人签事件（human_signed）按 schema 只记 packet_hash，不重复记 changes；包仓里的
    签核包才是变更清单的权威面。缺这一步，D1／政策类（必须人签、不许代签）的变更
    在门里永远不可覆盖——门就会红在本不该由代签解决的方向类面上。

    R145-A②：包文件**先过四查**（check_packet_file／check_evidence_packet_file，
    按仓各用各的 schema）才进索引——四查红的包（典型：篡改 changes 不重算哈希，
    键仍是旧 packet_hash ⇒ 恰好顶替已签事件的清单＝伪造按内容覆盖）**失败关闭
    明报红**，不悄悄用、也不悄悄跳过。stores 参数供夹具注入临时包仓（缺省＝
    包仓＋证据包仓两处）。
    """
    pol = signoff.load_policy()
    out: dict[str, list[dict]] = {}
    bad: list[str] = []
    if stores is None:
        stores = [signoff.packet_store(pol), signoff.DEFAULT_EVIDENCE_PACKET_STORE]
    for store in stores:
        try:
            is_evidence = Path(store).resolve() == signoff.DEFAULT_EVIDENCE_PACKET_STORE.resolve()
        except OSError:
            is_evidence = False
        checker = signoff.check_evidence_packet_file if is_evidence else signoff.check_packet_file
        for _ph, (_tag, doc) in signoff.scan_packets(Path(store)).items():
            problems = checker(doc, _tag, pol)
            if problems:
                bad.append(f"包 {_tag} 四查红：{'；'.join(problems[:2])}")
                continue
            ph = doc.get('packet_hash')
            changes = doc.get('changes')
            if isinstance(ph, str) and isinstance(changes, list):
                out.setdefault(ph, changes)
    if bad:
        raise LawcovError('签核包仓读红（fail-closed，四查不过的包不进覆盖判）：' + '；'.join(bad[:3]))
    return out

def _signed_events() -> tuple[list[dict], dict[str, str]]:
    """已签事件——**走签收件同一个读面**（R130.2(a)）：页账形态读页、旧路形态读旧台账。

    读面在签收件那边（`signoff.signed_events_for_coverage`），本门不另写第二个读者。
    """
    events, bad = signoff.signed_events_for_coverage()
    if bad:
        raise LawcovError(f'签收已签事件读红（fail-closed）：{bad[0]}')
    packet_changes = _packet_change_index()
    signed = []
    for e in events:
        if e.get('kind') not in SIGNED_KINDS:
            continue
        ev = dict(e)
        if not ev.get('changes'):
            ev['changes'] = packet_changes.get(ev.get('packet_hash', ''), [])
        signed.append(ev)
    return (signed, {e.get('packet_hash', ''): e for e in signed})

def _event_intro_commits(base: str) -> dict[str, list[str]]:
    """packet_hash → 首次出现该行的提交（在 base..HEAD 的台账改动提交里逐版对表）。"""
    commits = _git('log', '--full-history', '--reverse', '--format=%H', f'{base}..HEAD', '--', 'core/law/signoffs.ndjson').split()
    intro: dict[str, list[str]] = {}
    seen: set[str] = set()
    try:
        base_text = _git('show', f'{base}:core/law/signoffs.ndjson')
    except LawcovError:
        base_text = ''
    for line in base_text.splitlines():
        if not line.strip():
            continue
        try:
            ph = json.loads(line).get('packet_hash', '')
        except json.JSONDecodeError:
            continue
        if ph:
            seen.add(ph)
    for commit in commits:
        try:
            text = _git('show', f'{commit}:core/law/signoffs.ndjson')
        except LawcovError:
            continue
        hashes = []
        for line in text.splitlines():
            if not line.strip():
                continue
            try:
                hashes.append(json.loads(line).get('packet_hash', ''))
            except json.JSONDecodeError:
                hashes.append('')
        current = set((h for h in hashes if h))
        for ph in sorted(current - seen):
            intro.setdefault(ph, []).append(commit)
        seen |= current
    return intro

def _ancestors(rev: str) -> set[str]:
    return set(_git('rev-list', rev).split())

def _covers(ch: dict, cands: list[dict], before_tree: set[str]) -> tuple[bool, bool]:
    """这一笔变更是否被已签事件覆盖 ⇒ (覆盖成立, 是不是旧包)。

    口径（R130.2(b)／R130.3(1)／R130.3(5)）：
      1. **原口径（只认树内事件）**：候选的 intro commit **非空**且在本提交之后进树
         （live）⇒ 覆盖成立——页账事件没有 intro commit（空串），**不走这条**
         （R130.3(1) 修前空串永远不在祖先集合里 ⇒ 任何同键页账事件都被误判 live）；
      2. **按内容**：签收事件的变更项内容摘要与本提交自己的对得上 ⇒ 覆盖成立
         ——旧包冒充不了新改动（防重放不降级）；**页账事件（commit 为空）只走这条**。
         摘要比法（与包面 R130.1 同源）：政策项比 before/after 内容摘要；**全部各项**
         再比 detail 摘要（`signoff._hash_bearing_change` 同一个函数算的 `dg:` 串，
         政策项的 detail 里本就含 path＋before/after，同摘要 ⇒ 同内容）——
         任一对得上即覆盖（修前只认政策项 ⇒ 页账形态下非政策项恒不覆盖）。
      3. 都不成立 ⇒ 不覆盖；若有过候选但都不 live ⇒ 标「旧包」（stale）。
    """
    if any((c.get('commit') and c['commit'] not in before_tree for c in cands)):
        return (True, False)
    if ch.get('before_sha') or ch.get('after_sha'):
        if any((c.get('before_sha') == ch.get('before_sha') and c.get('after_sha') == ch.get('after_sha') for c in cands)):
            return (True, False)
    dig = ch.get('detail_digest')
    if dig and any((c.get('detail_digest') == dig for c in cands)):
        return (True, False)
    return (False, bool(cands))

def analyze(base_ref: str) -> dict:
    base = _rev(base_ref)
    head = _rev('HEAD')
    try:
        _git('merge-base', '--is-ancestor', base, head)
    except LawcovError:
        raise LawcovError(f'基线 {base_ref} 不是 HEAD 的祖先（基线选错或历史被改写）')
    commits = []
    raw = _git('log', '--full-history', '--reverse', '--format=%H%x00%P%x00%s', f'{base}..HEAD', '--', *law_face_paths()).splitlines()
    for line in raw:
        if not line.strip():
            continue
        parts = line.split('\x00')
        if len(parts) < 3:
            continue
        commits.append({'commit': parts[0], 'parents': parts[1].split(), 'subject': parts[2]})
    signed, _by_hash = _signed_events()
    intro = _event_intro_commits(base)
    signed_in_range = []
    for ev in signed:
        ph = ev.get('packet_hash', '')
        ev_commits = intro.get(ph, [])
        if not ev_commits:
            ev_commits = ['']
        for commit in ev_commits:
            signed_in_range.append((ev, commit))
    index: dict[tuple[str, str], list[dict]] = {}
    for ev, commit in signed_in_range:
        for ch in ev.get('changes') or []:
            for kind in ch.get('kinds') or []:
                index.setdefault((ch.get('fact_id', ''), kind), []).append({'ph': ev.get('packet_hash', ''), 'commit': commit, 'kind': ev.get('kind'), 'before_sha': ch.get('before_sha'), 'after_sha': ch.get('after_sha'), 'detail_digest': ch.get('detail_digest')})
    snap_cache: dict[str, dict] = {}
    anc_cache: dict[str, set[str]] = {}
    results = []
    uncovered_total = 0
    for item in commits:
        commit = item['commit']
        if not item['parents']:
            continue
        parent = item['parents'][0]
        if commit not in snap_cache:
            snap_cache[commit] = snapshot(commit)
        if parent not in snap_cache:
            snap_cache[parent] = snapshot(parent)
        changes = _gated_changes(snap_cache[parent], snap_cache[commit])
        if not changes:
            continue
        if parent not in anc_cache:
            anc_cache[parent] = _ancestors(parent)
        before_tree = anc_cache[parent]
        files = _git('diff', '--name-only', parent, commit, '--', *law_face_paths()).splitlines()
        missing = []
        stale = {}
        for ch in changes:
            for kind in ch['kinds']:
                cands = index.get((ch['fact_id'], kind), [])
                covered, is_stale = _covers(ch, cands, before_tree)
                if covered:
                    continue
                if is_stale:
                    stale[ch['fact_id'], kind] = sorted({(c['ph'], c['kind']) for c in cands})
                missing.append({'fact_id': ch['fact_id'], 'kind': kind})
        if missing:
            uncovered_total += len(missing)
            results.append({**item, 'parent': parent, 'files': files, 'missing': missing, 'stale': {f'{fid}[{kind}]': v for (fid, kind), v in stale.items()}})
        else:
            results.append({**item, 'parent': parent, 'files': files, 'missing': [], 'stale': {}})
    return {'base': base, 'head': head, 'commits': len(commits), 'red_commits': [r for r in results if r['missing']], 'green_commits': [r for r in results if not r['missing']], 'uncovered_total': uncovered_total}

def _emit(status: str, detail, code: int) -> int:
    print(json.dumps({'tool': TOOL, 'status': status, 'detail': detail, 'forms_pending': []}, ensure_ascii=False))
    return code

def _wire_page_root() -> None:
    """lawcov 命令入口经注入件取页根（R130.3(2)）——页根只由法源给，与钩子／正门同款。

    形态用**现行同一个解析器**判（page_ledger.policy.resolve_mode，含会话覆盖），
    本门不另写判断：
      · 旧路形态（read=legacy 且 write=legacy_only）⇒ 静默：不取、不注入、不报错，
        行为与修前逐字相同；
      · 页账形态 ⇒ 取法源页根（ledger_page_root.resolve_page_root，按声明 home
        展开）并用它读——环境里没有 SIH_LEDGER_HOME 时注入本进程；有一个与法源
        **一致**的值 ⇒ 无差别照常；**不一致** ⇒ 明报红（LawcovError → 单行 JSON
        reject、非零退出），不许静默二选一；
      · 页账形态下页根取不到（法源缺段／件坏／路径不合形）⇒ 明报红，不退旧面
        （旧台账已封存）。
    """
    import ledger_page_root
    from page_ledger import policy as page_policy
    from page_ledger.errors import PageLedgerError
    doc = ledger_page_root.load_law_doc()
    mode = page_policy.resolve_mode(policy=doc)
    if not ledger_page_root.mode_touches_pages(mode):
        return
    try:
        root = ledger_page_root.resolve_page_root(doc=doc)
    except PageLedgerError as exc:
        raise LawcovError(f'页账形态下页根取不到（经注入件，不退旧面）：{exc}——核 core/law/ledger-policy.toml 的 [page.production]（home／page_root／db_path 三键在位、page_root 按声明 home 展开）') from exc
    env_value = str(os.environ.get(ledger_page_root.PAGE_ROOT_ENV, '') or '').strip()
    if env_value:
        try:
            same = ledger_page_root._physical(env_value) == ledger_page_root._physical(root)
        except OSError:
            same = False
        if not same:
            raise LawcovError(f'环境里的 {ledger_page_root.PAGE_ROOT_ENV} 与法源页根不一致（不许静默二选一）：环境＝{env_value}，法源＝{root}——撤掉环境里的旧导出（页根只由法源给），或改法源使两者一致')
    os.environ[ledger_page_root.PAGE_ROOT_ENV] = str(root)

def _print_report(report: dict, json_face: bool=False) -> None:
    red = report['red_commits']
    print(f"法源覆盖（lawcov）：基线 {report['base'][:8]}..{report['head'][:8]}，动了法源面的提交 {report['commits']} 笔")
    print(f'  判据：每个变更项（fact_id＋kind）须有一条已签事件（human／evidence／delegated，未撤）的 changes 覆盖，且该事件是改动之后才进树的；merge 提交照算')
    if not red:
        print(f"  [绿] {len(report['green_commits'])} 笔法源提交的变更全部有签核包覆盖")
    for r in red:
        print(f"  [红] {r['commit'][:8]} {r['subject']}")
        print(f"       改过的法源件：{', '.join(r['files']) or '（无）'}")
        for m in r['missing']:
            key = f"{m['fact_id']}[{m['kind']}]"
            print(f'       缺包：{key} —— 无已签事件的 changes 覆盖')
            st = r['stale'].get(key)
            if st:
                names = '、'.join((f'{ph}（{kind}）' for ph, kind in st[:3]))
                print(f'             同键旧包只在改动前已进树，不能覆盖本次：{names}')
    if red:
        print(f"  法源覆盖 红：{len(red)} 笔提交、{report['uncovered_total']} 项变更无签核包覆盖")
    if json_face:
        print(json.dumps(report, ensure_ascii=False, indent=1))

def _window(args: list[str]) -> int:
    """列窗口（起点..终点）内每笔法源提交的**原始变更项**（R130.3(8)，JSON）。

    与覆盖门同一套现算口径（lawcov.snapshot＋signoff.compute_signals）；给
    `signoff.build_window_packet` 造包用（逐笔内容摘要对的机械取法——「造包只走
    公开面」的那一步）。stdout 末行单行 JSON：{tool, status, detail:{window,
    commits:[{commit, parent, changes:[…原始项…]}]}, forms_pending}。
    """
    if not args:
        return _emit('usage', 'window 用法：lawcov.py window <起点提交> [终点提交＝HEAD]', 2)
    try:
        start = _rev(args[0])
        end = _rev(args[1]) if len(args) > 1 else _rev('HEAD')
        _git('merge-base', '--is-ancestor', start, end)
        raw = _git('log', '--full-history', '--reverse', '--format=%H %P', f'{start}..{end}', '--', *law_face_paths())
        commits = []
        cache: dict[str, dict] = {}
        for line in raw.splitlines():
            if not line.strip():
                continue
            parts = line.split()
            if len(parts) < 2:
                return _emit('reject', {'error': f'窗口内含无父提交（根提交）：{parts[0][:12]}——window 的起点必须在仓库根之后（孤儿历史并入请先核历史）'}, 1)
            commit, parent = (parts[0], parts[1])
            if parent not in cache:
                cache[parent] = snapshot(parent)
            if commit not in cache:
                cache[commit] = snapshot(commit)
            _signals, changes = signoff.compute_signals(cache[parent], cache[commit])
            if changes:
                commits.append({'commit': commit, 'parent': parent, 'changes': changes})
    except LawcovError as exc:
        print(f'  [FAIL] window（失败关闭）：{exc}')
        return _emit('reject', {'error': str(exc)}, 1)
    return _emit('ok', {'window': [start, end], 'commits': commits}, 0)

def main(argv: list[str]) -> int:
    args = list(argv)
    command = 'check'
    if args and (not args[0].startswith('-')):
        command = args.pop(0)
    if command == 'window':
        return _window(args)
    base = os.environ.get('LAWCOV_BASE') or DEFAULT_BASE
    json_face = False
    while args:
        a = args.pop(0)
        if a in ('--json',):
            json_face = True
        elif a == '--base' and args:
            base = args.pop(0)
        elif a.startswith('--base='):
            base = a.split('=', 1)[1]
        else:
            return _emit('usage', f'不认得参数 {a!r}', 2)
    if command == 'list-face':
        for path, why in LAW_FACE:
            print(f'{path}\t{why}')
        return _emit('ok', {'law_face': law_face_paths()}, 0)
    if command != 'check':
        return _emit('usage', f'不认得子命令 {command!r}', 2)
    try:
        _wire_page_root()
        report = analyze(base)
    except LawcovError as exc:
        print(f'  [FAIL] 法源覆盖（失败关闭）：{exc}')
        return _emit('reject', {'error': str(exc), 'base': base}, 1)
    _print_report(report, json_face=json_face)
    red = report['red_commits']
    return _emit('ok' if not red else 'reject', {'base': report['base'], 'head': report['head'], 'commits': report['commits'], 'red_commits': [r['commit'] for r in red], 'uncovered': report['uncovered_total']}, 0 if not red else 1)
if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
