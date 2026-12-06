# B31：CommittedProjectionSource 适配器（CCR v0.4 §2.1）

- 日期：2026-12-06
- 状态：**A 队核心已落地；本批只做 B31 适配器、fake exporter 回归与本文。生产、gates/signoff、提交均未放行。**
- 结论：B31 已改接 A 队实例方法 `export_event_package(device_id, through_local_seq, *, package_ref)`；不传 `inventory_ref` 或 `control_refs`，记录直接使用 `content_bytes/content_type`，控制引用从返回包真实读取并复核。

## 一、B 队落点与边界

| 落点 | 行为 |
|---|---|
| `py/governance_integration/committed_projection.py::CommittedProjectionSourceAdapter` | 调用 A 队 §2.1 实例方法；校验 `schema/package_ref/device_id/scope/inventory/records/control_refs/complete`，把字节记录与真实控制引用转换为 Team B `EventPackage` |
| `build_committed_projection_source(...)` | 共享开关 `SIH_GOVERNANCE_V04_WIRING` 缺省 off；关闭时返回 `None` 且不触碰 exporter；开启但缺 §2.1 方法即报错 |
| `runtime/tests/test_step3b_committed_projection_adapter.py` | fake exporter 正负例覆盖 §2.1 调用形、字节记录、真实 control refs、UNKNOWN、APPLYING、孤儿 resolution、v1／缺字段／旧 base64 形／坏页／错引用／异常 |

`OpaqueRef → string` 仍使用 `canonical_json_bytes(ref.to_dict()).decode("utf-8")`，完整保留 `copy_id/source_id/local_id`。A 队 `package_ref` 必须原样回显；A 队 `inventory_ref` 固定为 `inventory:<package_ref>`，适配器核验后映射回请求中的 B 侧 `inventory_ref`，该字段不作为导出入口入参。

## 二、A 队已落地契约与 B 侧复核

1. **调用入口**：`export_event_package(device_id, through_local_seq, *, package_ref) -> EventPackage`；`through_local_seq` 必须显式、非负且不超过 A 队可投影边界。
2. **包形状**：`schema/package_ref/device_id/scope/inventory/records/control_refs/complete`；`schema="i2-event-package/v2"`、`scope="effective_committed_projection_v1"`、`complete=true`。
3. **记录形状**：`content_bytes: bytes` 与 `content_type` 直接运输；`page_bytes/page_byte_length` 同为字节。旧 `content_base64/page_base64` 记录形不再接受。base64 只允许作为页内 resolution evidence 的传输编码，由适配器内部解码校验。
4. **Inventory**：A 队派生 `inventory:<package_ref>`；条目与记录逐项核对 `device_id/local_seq/stream/seq/page_byte_length/parent_refs`。
5. **真实控制引用**：适配器不把请求中的 `control_refs` 传给 A 队，而是读取返回包实际控制引用；checkpoint 绑定的 `inventory_ref.local_id` 必须等于 A 队派生 inventory ref，再映射为 B 侧 opaque ref。请求中声明的控制必须真实出现；重复或非 checkpoint 控制失败关闭。
6. **有效 COMMITTED 投影**：UNKNOWN、未终态 APPLYING、孤儿 resolution、resolution 伪装业务记录、重复业务身份、缺父／跨设备父一律失败关闭；投影页须具备同源 `source_anchor` 与更晚的 COMMITTED `resolution`。

## 三、锁、临时根与红绿验证

- 共享锁只使用 `experiments/rigs/redesign-2026-12-05/fix-tmp/teamb-test.lock` 的 `mkdir/rmdir`；等待超过 **180 秒**立即停止并上报，不清理他人锁。
- 临时目录只建在工作区级 `experiments/rigs/redesign-2026-12-05/fix-tmp/b31-*.XXXXXX`，禁用系统临时目录；退出时锁与临时根一并清理。
- 红测：先只改测试，旧实现下 **38 tests，28 failures／8 errors**，固化 §2.1 方法、字节记录与真实控制引用要求。
- 绿测：改适配器后复跑 **38 tests，OK**；`git diff --check` 通过，锁与临时根均已释放。

未改 A 队核心文件，未碰生产，未跑 gates/signoff，未提交、合并或推送。待命。
