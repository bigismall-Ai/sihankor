# 判卷容器网络整改 runbook（socat 桥＋国内镜像）

**裁定出处**：用户 2026-12-04——直接上方案 2（判卷容器走现有代理通道）＋方案 3
（国内 pypi 镜像），不改基准题面、不抽回归；pip 网络属基建。
**病根**：siinfer 代理只配给 Docker daemon（127.0.0.1:7898，Mac Clash 反向隧道，
只绑 127.0.0.1）——判卷容器无 proxy env，直连国外 pypi 5–18KB/s、间歇破 15s
超时（marshmallow-1359／2271 实锤；取证材料 `/srv/siagent/netdiag-20261204T191721/`）。

## 架构（一图）

```
Mac Clash :7897
   │ sshd 反向隧道（-R 7898:127.0.0.1:7897，只绑 127.0.0.1，不改）
   ▼
siinfer-si 127.0.0.1:7898（sshd 监听）
   ▲ socat-proxy-bridge.service（复听 172.17.0.1:7898 → 127.0.0.1:7898）
   │
docker0 网桥 172.17.0.1
   ▼
判卷/会话容器（env 注入 http_proxy=…172.17.0.1:7898 ＋ PIP_INDEX_URL=TUNA）
   ├→ pypi.tuna.tsinghua.edu.cn（NO_PROXY 名单内：容器直连，快路）
   └→ pypi.org 等国外源（经代理兜底）
```

## 主机侧件（socat 桥）

| 项 | 值 |
|---|---|
| 单元 | `/etc/systemd/system/socat-proxy-bridge.service`（源件随仓：`docs/runbooks/socat-proxy-bridge.service`） |
| 命令 | `socat TCP-LISTEN:7898,fork,reuseaddr,bind=172.17.0.1 TCP:127.0.0.1:7898` |
| 网关 | docker0＝172.17.0.1（`ip addr show docker0`；换网机器改 bind 与政策件 `[proxy].url`） |
| 状态 | `systemctl status socat-proxy-bridge`（active＋enabled＝开机自起） |
| 依赖 | socat（apt；Ubuntu 24.04 装的是 1.8.0.0） |

**只绑 docker0 网桥地址**（不绑 0.0.0.0）——局域网/公网不可达；`fork` 每连接一进程，
Mac 隧道断开时连接报错但监听仍在，隧道恢复即自愈（无状态转发，不需重启）。

### 验证（改动后照跑）

```bash
# 宿主走网关代理（200 且秒级；/simple/ 全索引页大，超 3s 正常）
curl -x http://172.17.0.1:7898 -s -o /dev/null -w '%{http_code} %{time_total}s\n' \
     --max-time 20 https://pypi.org/simple/requests/
# 容器走同一代理（200 且 <3s）
docker run --rm <任一 sweb.eval 镜像> sh -c \
  'curl -x http://172.17.0.1:7898 -s -o /dev/null -w "%{http_code} %{time_total}s\n" \
   --max-time 20 https://pypi.org/simple/requests/'
# 4 并发（对照 netdiag：整改前 1359/2271 直接 15s 超时）
for i in 1 2 3 4; do docker run --rm <镜像> sh -c '…同上…' & done; wait
```

## 回滚

```bash
# 停桥＋撤自起（容器回到直连现状——判卷慢但不假绿；政策件另有关，见下）
sudo systemctl disable --now socat-proxy-bridge.service
sudo rm /etc/systemd/system/socat-proxy-bridge.service
sudo systemctl daemon-reload
```

**代码侧回滚**（两级，不必回滚代码）：
* 单角色关：`runtime/bench/judge-network.toml` 的 `[policy.roles]` 对应角色改
  `false`（该类容器不注入，network_route 如实记 direct）；
* 总开关关：`[policy].enabled = false`（全角色回到直连现状）。
政策件缺件/坏形＝fail-closed 拒载（判卷直接红，不静默回慢路）——回滚开关走
改件，不走删件。

## 风险

1. **Mac 依赖**：代理链终点是 Mac Clash——Mac 关机/Clash 退出/隧道断 ⇒ 代理
   不可用。兜底＝TUNA 镜像直连不受影响（NO_PROXY 名单内），只有 pypi.org 兜底
   路退化；镜像直连也够跑（pip 默认源已在容器 env 里换成 TUNA）。
2. **镜像源口径**：主源＝TUNA（`pip_index_url`）；extra＝pypi.org（经代理）。
   pip 在两源都搜，取最高版本——极端场景某包只在其中一源有 ⇒ 仍可装。判卷
   语义零接触（只换下载源，不换版本解析规则的语义；如需钉死单源，改政策件
   `[pip]` 节）。
3. **socat 单点**：桥进程死＝容器侧代理不可达（镜像直连不受影响）。systemd
   `Restart=on-failure`＋开机自起；哨兵如需盯它，盯法＝`systemctl is-active
   socat-proxy-bridge`（本件未接哨兵，属主机侧基建）。
4. **宿主零接触**：注入只在容器创建 argv（`docker run -e`／`docker create -e`），
   `docker exec` 继承容器 env——宿主进程、模型 API 链路、跑测命令、基准题面
   全部不动。

## 施工中撞出的两件事（后续批注意）

1. **SOURCE_DATE_EPOCH（已修，随政策件注入）**：网络修好后 marshmallow-2271
   撞出第二步病——部分官方镜像 /testbed 文件 mtime 早于 1980，`pip install -e .`
   的 flit_core 打 wheel 时 `ZIP does not support timestamps before 1980` 直接炸。
   修法＝判卷/会话容器统一注入 `SOURCE_DATE_EPOCH=315532800`（1980-01-01，
   reproducible-builds.org 公共锚点；flit_core/setuptools 都认）。政策件
   `[build]` 节声明，与代理 env 同一注入缝。
2. **运行位 bank.toml 与主仓分叉（既有部署态，未动）**：运行位生产题库册
   679 题（500 swebench-verified＋154 swerebench＋25 基座）、scorecard_fields
   为老 13 列闭集——与主仓 bank.toml（45 题）是**有意的分叉**（生产考试册在
   运行机侧维护）。本批只机械追加一列 `network_route` 进 scorecard_fields
   （679 题、154 swerebench 逐数核对不变）。因此运行位上有 4 道考题
   （batch21 字段闭集对表、ingest 两道、replay 重算）**sync 前就红**（考题按
   主仓册校准）——sync 前后各跑一遍实证同为红，非本批引入。

## 部署对账（节律·九口径）

同步用**全量 diff 清单**（`diff -rq` 本支与部署树），逐件 md5 校验后才算传完；
本批改动件清单见 `git show law/bench-judge-network --stat`：
`runtime/bench/judge-network.toml`（新）、`runtime/bench/netpolicy.py`（新）、
`runtime/tests/test_bench_netpolicy.py`（新）、`runtime/bench/judge.py`、
`runtime/bench/runner.py`、`runtime/bench/bank.toml`。
