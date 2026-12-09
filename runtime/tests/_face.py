"""总台登记面搬运（B023 步2；R143.2 延伸）——一份实现，各夹具共用。

把「让被测代码、真钩子、真启动器在临时仓里跑起来」所需的总台面搬进目标根：
引导件的家（py 面）、键表（core/paths.toml）、根设备与共享库（toolkit/）、
runtime 树、generated 面、根标记组（boot.markers() 组合件，含 lean-toolchain
这类单件文件）。位置一律按键取（boot.paths()／boot.markers()），不写字面布局段。

来源＝`_mutation_kit._stage` 已有布景的那套（本件抽出；`_stage` 也调本件——
不许第二份实现，不许各夹具各抄一遍）。幂等：对同一目标可重复叠（先搬面、
后叠夹具自己的输入与 stub）。

跑法（导入环境由命令/runner 给，本文件不改 sys.path）：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1）
"""
from __future__ import annotations

import shutil
from pathlib import Path

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）

#: 布景剪除面（大数据/缓存/演习区不进临时仓——与 _stage 同一口径）。
IGNORE = shutil.ignore_patterns("target", "__pycache__", "questions", "gold",
                                "materials", ".playground", ".sessions",
                                "swebench_verified.parquet")


def stage_host_face(dst: Path, extra_dirs: tuple[Path, ...] = ()) -> None:
    """把总台登记面（＋extra_dirs 目录面）搬进 dst。幂等，可重复叠。

    目录面按键取：py 面＝引导件的家；core＝键表所在目录；toolkit＝共享库键
    （toolkit_shared）第一段；runtime 树＝engine_runtime 键；generated＝generated 键
    （path() 只解析不查件——写入目标位允许暂缺）。
    """
    dst.mkdir(parents=True, exist_ok=True)
    paths = boot.paths()
    core_dir = paths.registry_path.parent
    toolkit_dir = core_dir.parent / Path(paths.rel("toolkit_shared")).parts[0]
    runtime_tree = paths.get("engine_runtime")
    gen_dir = paths.path("generated")
    py_face = Path(boot.__file__).resolve().parent
    dirs = [py_face, core_dir, toolkit_dir, runtime_tree, gen_dir, *extra_dirs]
    for src in dirs:
        src = Path(src)
        if not src.is_dir() or src.resolve() == dst.resolve():
            continue
        dst_rel = src.name
        target = dst / dst_rel
        if target.resolve() == src.resolve():
            continue
        shutil.copytree(src, target, ignore=IGNORE, dirs_exist_ok=True)
    # 根标记组按 root 设备 canonical 组合补拷（单件文件面——copytree 盖不住的从这补）。
    for rels in boot.markers().values():
        for rel in rels:
            src_m = py_face.parent / rel
            if not src_m.is_file():
                continue
            dst_m = dst / rel
            if dst_m.exists():
                continue
            dst_m.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_m, dst_m)
