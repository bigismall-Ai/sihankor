# 证明证书 · 入册格式（mathematical-model 的证明附件分区）

公理的证明不进公理正文；入册的是证书指针。证明文件住本分区（`_proofs/`），
公理件只在 provenance 里加一个可选 certificate 字段。
本分区是 `_` 前缀特殊分区（同 `_axioms`/`_material`/`_rulings`）：非普通成员，
不是模型书，不进加载器与指纹；一件公理至多一张证书。
本件随裁定 `axiom-upgrade` 立制，签发生效前不入册执法。

## 证书 schema（公理件 provenance 可选字段）

```toml
[[axiom]]
axiom_id = "AX-APPEND"
statement = "¬∃ d . d(append(L, e)) = L"
provenance = { ruling = "axiom-upgrade",
               source = "core/mathematical-model/_rulings/axiom-upgrade.md",
               certificate = { prover = "lean4",
                               proof = "core/mathematical-model/_proofs/ax-append.lean",
                               check = "lake env lean core/mathematical-model/_proofs/ax-append.lean",
                               hash = "sha256:<证明文件内容哈希>" } }
```

四格语义：

- prover：验书记名（lean4、性质测试器等）。性质测试算证书的证据档——证据不是证明，
  挂证据档证书的公理在裁定里写明档位，不得冒充形式证明。
- proof：证明文件路径，居本分区；文件名从公理 id 派生（axiom-upgrade → ax-upgrade、
  AX-APPEND → ax-append），全小写连字符。
- check：一条命令（禁管道），CI 原样执行；退出码 0＝绿，非 0＝红。
- hash：proof 文件内容的 sha256；防「证着 A 提交 B」。

## 升格流程（四步，缺一即红）

1. 裁定换锚：公理 provenance 的 ruling 指针换成升格裁定（立法锚→证明锚）。
   语句一字不动则版本不变（版本＝sha16(规范语句)，不吃 provenance），零指纹波。
2. 证书指针：certificate 四格填齐；证明文件入 `_proofs/`。
3. rebase 申报：语句动了才要——走既有 `core/rebases/` 规矩（旧→新逐字申报）
   并让潮汐把波传给下游；语句未动不得借升格改写公理。
4. CI 校验：对每张在册证书原样跑 check 命令＋核 hash；任何一格红即整门红。

## 验货门（有证必绿）

- 有 certificate 的公理必须 CI 校验绿：check 退出码 0、proof 文件存在、
  hash 与文件现内容一致、所指 axiom_id 在册。四查任一红即拦。
- 证书不得静默摘除：摘除须裁定（不留豁免清单——豁免清单是第二个说了算的地方的苗头）。
- 重新证明（换证明器或重写证明文件、语句未动）：只更新 hash，不算指纹变更、无须 rebase。

## 执法范围（当前）

- 在册证书：零。首证候 AX-APPEND 试金石（Lean 证明文件并行制作中，见裁定 axiom-upgrade）。
- 半升格公理（AX-ALPHA、AX-CANON-SUBSET、AX-REP）可挂性质测试证书：
  check 指向 `PYTHONPATH=py python3 py/prop_tests.py` 形命令；
  证据档位在对应升格裁定里声明「性质测试＝证据不是证明」。

## 消费方

- CI：check 命令执行＋hash 核对，是验货门的机械执行者。
- 升格裁定：换锚指针的落点；证书档位（证明／证据）在裁定里声明。
- 公理册加载器：只读 provenance 指针，不解析证明内容——证明器与加载器零调用。
