# 证明证书 · 入册格式（证书与公理同居 `_axioms/`）

公理的证明不进公理正文；入册的是证书指针。证明文件**与它的公理同居 `_axioms/`**，
同名换后缀（`AX-APPEND.toml` ↔ `AX-APPEND.lean` ↔ `AX-APPEND-CHECK.md`），
公理件只在 provenance 里加一个可选 certificate 字段。
不另开 `_proofs` 分区：证书是公理的附件，附件离本体最近才不漂（同 gloss 与公式同文件之理）。
一件公理至多一张证书。本件随裁定 `axiom-upgrade` 立制，签发生效前不入册执法。

## 执法边界：Lean 只进 CI，不进运行时（用户裁定）

- 证明器（Lean 等）**只在 CI 里被调用**：跑 check 命令、核 hash。
- 运行时（加载器、潮汐、审计、性质测试）**一律不得调用证明器**，只读 provenance 里的证书指针与 hash。
- 任何运行时代码出现对 lean/lake 的调用即红——证明器与运行时零调用，与「工具间零调用」同一条纪律。

## 证书 schema（公理件 provenance 可选字段）

```toml
[[axiom]]
axiom_id = "AX-APPEND"
statement = "¬∃ d . d(append(L, e)) = L"
provenance = { ruling = "axiom-upgrade",
               source = "core/mathematical-model/_rulings/axiom-upgrade.md",
               certificate = { prover = "lean4",
                               proof = "core/mathematical-model/_axioms/AX-APPEND.lean",
                               check = "lean core/mathematical-model/_axioms/AX-APPEND.lean",
                               hash = "sha256:<证明文件内容哈希>" } }
```

四格语义：

- prover：验书记名（lean4、性质测试器等）。性质测试算证书的证据档——证据不是证明，
  挂证据档证书的公理在裁定里写明档位，不得冒充形式证明。
- proof：证明文件路径，与公理同居 `_axioms/`，文件名＝公理文件名换后缀。
- check：一条命令（禁管道），**CI 原样执行**；退出码 0＝绿，非 0＝红。
- hash：proof 文件内容的 sha256；防「证着 A 提交 B」。

## 升格流程（四步，缺一即红）

1. 裁定换锚：公理 provenance 的 ruling 指针换成升格裁定（立法锚→证明锚）。
   语句一字不动则版本不变（版本＝sha16(规范语句)，不吃 provenance），零指纹波。
2. 证书指针：certificate 四格填齐；证明文件与公理同居 `_axioms/`。
3. rebase 申报：语句动了才要——走既有 `core/rebases/` 规矩（旧→新逐字申报）
   并让潮汐把波传给下游；语句未动不得借升格改写公理。
4. CI 校验：对每张在册证书原样跑 check 命令＋核 hash；任何一格红即整门红。

## 验货门（有证必绿）

- 有 certificate 的公理必须 CI 校验绿：check 退出码 0、proof 文件存在、
  hash 与文件现内容一致、所指 axiom_id 在册。四查任一红即拦。
- 证书不得静默摘除：摘除须裁定（不留豁免清单——豁免清单是第二个说了算的地方的苗头）。
- 重新证明（换证明器或重写证明文件、语句未动）：只更新 hash，不算指纹变更、无须 rebase。

## 执法范围（当前）

- 在册证书：零（证书指针挂接候 `axiom-upgrade` 签发）。首证 `AX-APPEND.lean` 已就位且
  **本机 Lean 4.35.0 校验通过**（四定理全过，记录见 `AX-APPEND-CHECK.md`）；签发后按升格流程挂指针、CI 接 check。
- 半升格公理（AX-ALPHA、AX-CANON-SUBSET、AX-REP）可挂性质测试证书：
  check 指向 `PYTHONPATH=py python3 py/prop_tests.py` 形命令；
  证据档位在对应升格裁定里声明「性质测试＝证据不是证明」。

## 消费方

- CI：check 命令执行＋hash 核对，是验货门的机械执行者。
- 升格裁定：换锚指针的落点；证书档位（证明／证据）在裁定里声明。
- 公理册加载器：只读 provenance 指针，不解析证明内容——证明器与加载器零调用。
