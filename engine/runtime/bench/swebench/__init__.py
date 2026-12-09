"""真 SWE-bench Verified 数据管线（批⑧）——数据侧四件。

本包只做**数据格式适配**，零题目知识：parquet 一行 → 一张考卷 TOML；官方镜像
名映射 ＋ 实测存在性；镜像拉取脚本；冒烟名单。判卷器与引擎行为一律不动。

面分四件（都在本目录下）：
  * `convert.py`     转换器：parquet → `questions/swebench-verified/<iid>.toml`
  * `image_map.py`   镜像名映射器：instance_id → 官方镜像名 → 实测存在性 → coverage.json
  * `pull_images.sh` 拉取器：按「有镜像」清单串行拉（**本批不执行**，夜里跑）
  * `smoke20.json`   冒烟单：20 题（仓库跨度优先 ＋ 难度三档齐）

规则出处（写死在码里，注明出处，防过拟合）：
  * 镜像名规则 —— SWE-bench 官方源码 `swebench/image_builder/image_spec.py`
    的 `ImageSpec.name`：
        key = f"sweb.eval.{arch}.{instance_id}:{tag}"
        if is_remote_image: key = f"{namespace}/{key}".replace("__", "_1776_")
        return key.lower()
    即：远端发布镜像为 `<ns>/sweb.eval.x86_64.<iid 把 __ 换成 _1776_>:latest`，
    全小写。（Docker 仓库名不接受 `__` 双下划线，故官方换成 `_1776_`。）
  * 出处三元组（origin／license／fingerprint）—— `bench/bank.toml [schema].source_fields`
    闭集三字段，缺一即拒载；指纹沿用 self 卷先例（`sha256:` 前缀）。
  * 判据形制 —— `bench/bank.toml [schema].gate_params`：nodes_pass 必带 fail_to_pass；
    环境形 remote-docker 必带 host／image。
"""
