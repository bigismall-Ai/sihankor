"""Z7 typed-ref domain, manifest, and five-layer gate tests.

All fixtures live in TemporaryDirectory.  Run this file through the existing
macOS Seatbelt runner so the code tree stays read-only and every write lands in
the runner's scratch root.
"""
from __future__ import annotations
import desk_wake as _wake
import base64
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from dataclasses import replace
from pathlib import Path
REPO_ROOT = _wake.project_dir(Path(__file__))
REPO = REPO_ROOT
#: 本设备（零密码学闸）的三份冻结清单——**位置一律按键取**（键表里三个件级键）。
TARGETS_MANIFEST = _wake.path('zero_crypto_targets_json')
DEPENDENCY_LIST = _wake.path('zero_crypto_dependencies_json')
ARTIFACT_INVENTORY = _wake.path('zero_crypto_artifact_inventory_json')
#: 七个治理设备的 src 目录键（清单里的目标＝各设备的包目录＝src 目录下的包名）。
GOVERNANCE_SRC_KEYS = ('governance_acceptance_src', 'governance_auth_src',
                        'governance_integration_src', 'governance_ledger_src',
                        'governance_provider_adapter_src', 'governance_recovery_src',
                        'governance_replica_src')
#: 候选产物根**由调用方给**（环境变量 ``SIH_CCR_ARTIFACTS``，与金标对账那件同一口径）：
#: 不按克隆深度猜上一级目录、不 skip；缺或空即明拒。
ARTIFACTS_ENV = 'SIH_CCR_ARTIFACTS'


def _artifacts_root() -> Path:
    """产物根只从调用方给的环境变量取；缺或空即明拒（失败关闭，不猜路径）。"""
    raw = str(os.environ.get(ARTIFACTS_ENV) or '').strip()
    if not raw:
        raise AssertionError(
            f'未给产物根：{ARTIFACTS_ENV} 未设——本件对表的候选产物目录须由调用方给'
            '（例：SIH_CCR_ARTIFACTS=<…>/contract-rounds/artifacts/<候选根>）')
    return Path(raw).resolve()


def _artifact_path(declared) -> Path:
    """把清单声明的产物位重挂到调用方给的产物根上（切点＝产物根**自己的目录名**）。

    清单里声明的是「仓根相对串」（形如 ``../…/artifacts/<候选根>/schemas/x.json``），
    按仓根解出来只对该仓深度成立；搬进克隆后那些位就落到克隆旁边。这里不写字面、
    不猜深度：取声明串里 ``<候选根>`` 之后的余下段，接到给定根上。
    """
    root = _artifacts_root()
    declared = Path(declared)
    parts = declared.parts
    if root.name not in parts:
        # 清单里同时有**本仓内**的产物（如 provider-v4 的 schema／golden）——那些照原位，
        # 只有候选面（路径里带候选根目录名）的才重挂。
        return declared.resolve()
    return (root.joinpath(*parts[parts.index(root.name) + 1:])).resolve()


def _load_config():
    """读缺省清单，并把产物位重挂到调用方给的产物根（清单本身不改）。"""
    config = load_gate_config(TARGETS_MANIFEST, DEPENDENCY_LIST, ARTIFACT_INVENTORY)
    return replace(config,
                   schema_files=tuple(_artifact_path(path) for path in config.schema_files),
                   golden_files=tuple(_artifact_path(path) for path in config.golden_files))
from run_zero_crypto_gate import main as run_gate_main
from zero_crypto_gate import DEFAULT_REF_POLICY, LAYER_ORDER, GateConfig, GateConfigError, OpaqueRef, RefInputError, RefKind, RefObservation, SqliteCheckpointStore, TargetSpec, check_ref_conflicts, load_gate_config, main as ref_gate_main, run_layered_gate, validate_ref_policy

def _declared_local_files(config, target_labels) -> set:
    """清单声明的本地边**带进来的**件（目标包之外的本地件）——按 dependency_roots 现算。

    清单（allowed_local_edges）声明一条边，闸就会顺着那条边把边指向的本地模块也扫进本地
    import 闭包（如 governance_replica→desk_wake ⇒ 唤醒面那件 py/desk_wake.py）。
    这里照闸的取法（root/<标签>.py ＝ root/<标签>/__init__.py ＝ root/<标签>/）现算那些件，
    **不写死件数**——清单改一条边，期望跟着清单走。
    """
    out = set()
    for _frm, to in config.allowed_local_edges:
        if to in target_labels:
            continue
        for root in config.dependency_roots:
            single = root / f'{to}.py'
            package = root / to
            if single.is_file():
                out.add(single.resolve())
                break
            if package.is_dir():
                out.update(path.resolve() for path in package.rglob('*.py') if path.is_file())
                break
    return out


class GateLayerTests(unittest.TestCase):

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(prefix='z7-gate-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / 'py' / 'sample_pkg').mkdir(parents=True)
        (self.root / 'py' / 'sample_pkg' / '__init__.py').write_text('"""Clean synthetic target."""\n', encoding='utf-8')

    def write_target(self, text: str, name: str='core.py') -> None:
        (self.root / 'py' / 'sample_pkg' / name).write_text(text, encoding='utf-8')

    def config(self, **overrides: object) -> GateConfig:
        values: dict[str, object] = {'repo_root': self.root, 'targets': (TargetSpec('sample', 'py/sample_pkg'),), 'dependency_roots': (Path('py'),), 'dependency_manifests': (), 'distributions': (), 'stdlib_only': True, 'ref_policy': dict(DEFAULT_REF_POLICY)}
        values.update(overrides)
        return GateConfig(**values)

    def layer(self, result: object, name: str) -> object:
        return next((layer for layer in result.layers if layer.name == name))

    def write_manifests(self, *, target_path: str='py/sample_pkg') -> tuple[Path, Path]:
        target_manifest = self.root / 'targets.json'
        dependency_list = self.root / 'dependencies.json'
        target_manifest.write_text(json.dumps({'schema_version': 'z7-target-manifest/v1', 'repo_root': '.', 'targets': [{'id': 'sample', 'path': target_path}], 'schema_files': [], 'golden_files': [], 'allowed_local_edges': [], 'ref_policy': dict(DEFAULT_REF_POLICY), 'secret_guard_data_files': []}), encoding='utf-8')
        dependency_list.write_text(json.dumps({'schema_version': 'z7-dependency-list/v1', 'repo_root': '.', 'dependency_roots': ['py'], 'dependency_manifests': [], 'distributions': [], 'stdlib_only': True}), encoding='utf-8')
        return (target_manifest, dependency_list)

    def test_positive_control_all_five_layers_pass_in_order(self) -> None:
        self.write_target("from __future__ import annotations\nfrom dataclasses import dataclass\nimport json\n\n@dataclass(frozen=True)\nclass Payload:\n    content_bytes: bytes\n\ndef render(value: Payload) -> str:\n    return json.dumps({'content_bytes': value.content_bytes.hex()})\n")
        result = run_layered_gate(self.config())
        self.assertTrue(result.ok, result.findings)
        self.assertEqual(result.reason_code, 'Z7_GATE_OK')
        self.assertEqual([layer.name for layer in result.layers], list(LAYER_ORDER))
        self.assertTrue(all((layer.ok for layer in result.layers)))
        self.assertEqual(result.counts['files_scanned'], 2)

    def test_forbidden_import_is_mechanical_red(self) -> None:
        self.write_target('import hashlib\n')
        result = run_layered_gate(self.config())
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, 'imports').reason_code, 'Z7_CRYPTO_IMPORT')

    def test_any_digest_field_alias_is_mechanical_red(self) -> None:
        for field_name in ('digest', 'content_digest', 'page_hash', 'checksum', 'sha256'):
            with self.subTest(field_name=field_name):
                self.write_target(f"{field_name}: str = ''\n")
                result = run_layered_gate(self.config())
                self.assertFalse(result.ok)
                self.assertEqual(self.layer(result, 'digest_fields_and_calls').reason_code, 'Z7_CRYPTO_FIELD')

    def test_forbidden_digest_call_is_mechanical_red(self) -> None:
        self.write_target('def derive(value: object) -> bytes:\n    return value.digest()\n')
        result = run_layered_gate(self.config())
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, 'digest_fields_and_calls').reason_code, 'Z7_CRYPTO_CALL')

    def test_nondefault_sha_default_is_unauthorized(self) -> None:
        self.write_target("def choose(algorithm: str = 'SHA-256') -> str:\n    return algorithm\n")
        result = run_layered_gate(self.config())
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, 'digest_fields_and_calls').reason_code, 'Z7_SHA_UNAUTHORIZED')

    def test_secret_field_is_mechanical_red(self) -> None:
        self.write_target("private_key: str = ''\n")
        result = run_layered_gate(self.config())
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, 'secret_materials').reason_code, 'Z7_SECRET_MATERIAL')

    def test_secret_material_literal_is_mechanical_red(self) -> None:
        self.write_target('material = "-----BEGIN PRIVATE KEY-----"\n')
        result = run_layered_gate(self.config())
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, 'secret_materials').reason_code, 'Z7_SECRET_MATERIAL')

    def test_declared_secret_guard_data_file_is_not_a_false_positive(self) -> None:
        self.write_target('material = "-----BEGIN PRIVATE KEY-----"\n', name='secrets.py')
        result = run_layered_gate(self.config(secret_guard_data_files=(Path('py/sample_pkg/secrets.py'),)))
        self.assertTrue(result.ok, result.findings)

    def test_unresolved_dynamic_import_is_mechanical_red(self) -> None:
        self.write_target('def load(name: str):\n    return __import__(name)\n')
        result = run_layered_gate(self.config())
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, 'dynamic_imports').reason_code, 'Z7_DYNAMIC_IMPORT_UNRESOLVED')

    def test_constant_banned_dynamic_import_is_mechanical_red(self) -> None:
        self.write_target("module = __import__('hash' + 'lib')\n")
        result = run_layered_gate(self.config())
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, 'dynamic_imports').reason_code, 'Z7_CRYPTO_IMPORT')

    def test_constant_allowed_dynamic_import_passes(self) -> None:
        self.write_target("module = __import__('json')\n")
        result = run_layered_gate(self.config())
        self.assertTrue(result.ok, result.findings)

    def test_dynamic_file_location_loading_is_forbidden(self) -> None:
        self.write_target("import importlib.util\nimportlib.util.spec_from_file_location('x', 'x.py')\n")
        result = run_layered_gate(self.config())
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, 'dynamic_imports').reason_code, 'Z7_DYNAMIC_IMPORT_FORBIDDEN')

    def test_forbidden_dependency_in_list_is_mechanical_red(self) -> None:
        result = run_layered_gate(self.config(distributions=('cryptography',), stdlib_only=False))
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, 'imports').reason_code, 'Z7_CRYPTO_DEPENDENCY')

    def test_default_dependency_list_is_explicit_stdlib_only(self) -> None:
        raw = json.loads(DEPENDENCY_LIST.read_text(encoding='utf-8'))
        self.assertEqual(raw['dependency_manifests'], [])
        self.assertEqual(raw['distributions'], [])
        self.assertIs(raw['stdlib_only'], True)
        config = _load_config()
        result = run_layered_gate(config)
        self.assertTrue(result.ok, result.findings)
        self.assertEqual(result.reason_code, 'Z7_GATE_OK')
        self.assertEqual([layer.name for layer in result.layers], list(LAYER_ORDER))
        self.assertTrue(all((layer.ok for layer in result.layers)))
        self.assertEqual(result.findings, ())
        self.assertEqual(result.counts['external_imports'], 0)
        self.assertEqual(result.counts['dependency_manifests'], 0)

    def test_external_import_requires_declared_distribution_when_not_stdlib_only(self) -> None:
        self.write_target('import requests\n')
        denied = run_layered_gate(self.config(stdlib_only=False))
        self.assertFalse(denied.ok)
        self.assertEqual(self.layer(denied, 'imports').reason_code, 'Z7_DEPENDENCY_GRAPH_INCOMPLETE')
        allowed = run_layered_gate(self.config(stdlib_only=False, distributions=('requests',)))
        self.assertTrue(allowed.ok, allowed.findings)

    def test_stdlib_only_rejects_external_import_even_if_declared(self) -> None:
        self.write_target('import requests\n')
        result = run_layered_gate(self.config(stdlib_only=True, distributions=('requests',)))
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, 'imports').reason_code, 'Z7_DEPENDENCY_GRAPH_INCOMPLETE')

    def test_dependency_manifest_requires_each_distribution_declared(self) -> None:
        (self.root / 'requirements.txt').write_text('requests\n', encoding='utf-8')
        denied = run_layered_gate(self.config(stdlib_only=False, dependency_manifests=(Path('requirements.txt'),)))
        self.assertFalse(denied.ok)
        self.assertEqual(self.layer(denied, 'imports').reason_code, 'Z7_DEPENDENCY_GRAPH_INCOMPLETE')
        allowed = run_layered_gate(self.config(stdlib_only=False, dependency_manifests=(Path('requirements.txt'),), distributions=('requests',)))
        self.assertTrue(allowed.ok, allowed.findings)

    def test_stdlib_only_rejects_declared_distribution(self) -> None:
        result = run_layered_gate(self.config(stdlib_only=True, distributions=('requests',)))
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, 'imports').reason_code, 'Z7_DEPENDENCY_GRAPH_INCOMPLETE')

    def test_undeclared_external_import_is_mechanical_red(self) -> None:
        self.write_target('import requests\n')
        result = run_layered_gate(self.config())
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, 'imports').reason_code, 'Z7_DEPENDENCY_GRAPH_INCOMPLETE')

    def test_local_dependency_edge_requires_authorization(self) -> None:
        (self.root / 'py' / 'base_pkg').mkdir()
        (self.root / 'py' / 'base_pkg' / '__init__.py').write_text('VALUE = 1\n', encoding='utf-8')
        self.write_target('from base_pkg import VALUE\n')
        denied = run_layered_gate(self.config())
        self.assertFalse(denied.ok)
        self.assertEqual(self.layer(denied, 'imports').reason_code, 'Z7_DEPENDENCY_EDGE_UNAUTHORIZED')
        allowed = run_layered_gate(self.config(allowed_local_edges=(('sample_pkg', 'base_pkg'),)))
        self.assertTrue(allowed.ok, allowed.findings)

    def test_schema_digest_field_is_mechanical_red(self) -> None:
        schema = self.root / 'schema.json'
        schema.write_text(json.dumps({'type': 'object', 'properties': {'digest': {'type': 'string'}}}), encoding='utf-8')
        result = run_layered_gate(self.config(schema_files=(Path('schema.json'),)))
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, 'digest_fields_and_calls').reason_code, 'Z7_CRYPTO_FIELD')

    def test_forbidden_digest_policy_declaration_is_not_a_false_positive(self) -> None:
        schema = self.root / 'schema.json'
        golden = self.root / 'golden.json'
        schema.write_text(json.dumps({'x-digest-mode': 'forbidden', 'x-checkpoint-ref-scope': 'Prose annotation only.'}), encoding='utf-8')
        golden.write_text(json.dumps({'digest_mode': 'forbidden'}), encoding='utf-8')
        result = run_layered_gate(self.config(schema_files=(Path('schema.json'),), golden_files=(Path('golden.json'),)))
        self.assertTrue(result.ok, result.findings)

    def test_nonforbidden_digest_policy_declaration_is_red(self) -> None:
        schema = self.root / 'schema.json'
        schema.write_text(json.dumps({'digest_mode': 'sha256'}), encoding='utf-8')
        result = run_layered_gate(self.config(schema_files=(Path('schema.json'),)))
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, 'digest_fields_and_calls').reason_code, 'Z7_SHA_UNAUTHORIZED')

    def test_exact_wrong_schema_ref_scope_is_red(self) -> None:
        schema = self.root / 'schema.json'
        schema.write_text(json.dumps({'x-checkpoint-ref-scope': 'single_reconcile_request'}), encoding='utf-8')
        result = run_layered_gate(self.config(schema_files=(Path('schema.json'),)))
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, 'ref_scope').reason_code, 'REF_SCOPE_VIOLATION')

    def test_target_manifest_missing_required_item_is_red(self) -> None:
        target_manifest, dependency_list = self.write_manifests()
        raw = json.loads(target_manifest.read_text(encoding='utf-8'))
        del raw['ref_policy']
        target_manifest.write_text(json.dumps(raw), encoding='utf-8')
        with self.assertRaises(GateConfigError) as caught:
            load_gate_config(target_manifest, dependency_list)
        self.assertEqual(caught.exception.reason_code, 'Z7_MANIFEST_INCOMPLETE')

    def test_target_manifest_missing_target_path_is_red(self) -> None:
        target_manifest, dependency_list = self.write_manifests(target_path='py/not_present')
        config = load_gate_config(target_manifest, dependency_list)
        with self.assertRaises(GateConfigError) as caught:
            run_layered_gate(config)
        self.assertEqual(caught.exception.reason_code, 'Z7_TARGET_MISSING')

    def test_ref_policy_scope_mixing_is_mechanical_red(self) -> None:
        policy = dict(DEFAULT_REF_POLICY)
        policy['checkpoint_ref'] = 'single_reconcile_request'
        result = run_layered_gate(self.config(ref_policy=policy))
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, 'ref_scope').reason_code, 'REF_SCOPE_VIOLATION')

    def test_source_scope_mixing_is_mechanical_red(self) -> None:
        self.write_target("CHECKPOINT_REF_SCOPE = 'single_reconcile_request'\n")
        result = run_layered_gate(self.config())
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, 'ref_scope').reason_code, 'REF_SCOPE_VIOLATION')

    def test_default_manifest_covers_all_candidate_schema_and_golden_files(self) -> None:
        config = _load_config()
        inventory = json.loads(ARTIFACT_INVENTORY.read_text(encoding='utf-8'))
        expected_schemas = {_artifact_path(path) for path in inventory['schema_files']}
        expected_goldens = {_artifact_path(path) for path in inventory['golden_files']}
        self.assertEqual(set(config.schema_files), expected_schemas)
        self.assertEqual(set(config.golden_files), expected_goldens)

    def test_default_manifest_scans_all_governance_modules_and_candidate_root(self) -> None:
        config = _load_config()
        expected_targets = {(_wake.path(key) / key.removesuffix('_src')).resolve()
                         for key in GOVERNANCE_SRC_KEYS}
        actual_targets = {(REPO_ROOT / target.path).resolve() for target in config.targets}
        self.assertEqual(actual_targets, expected_targets)
        expected_python_files = {path.resolve() for target in expected_targets for path in target.rglob('*.py') if path.is_file()}
        result = run_layered_gate(config)
        self.assertTrue(result.ok, result.findings)
        # 扫描件数＝**目标包的 .py 件数 ＋ 清单声明的本地边带进来的件**（按清单现算，不写死件数）：
        # 清单声明了 governance_replica→desk_wake 这条本地边 ⇒ 唤醒面那件（py/desk_wake.py）
        # 进了本地 import 闭包，闸会连它一起扫（故比目标包的件数多 1）。
        declared_extra = _declared_local_files(config, {target.name for target in expected_targets})
        expected_all = expected_python_files | declared_extra
        self.assertEqual(
            result.counts['files_scanned'], len(expected_all),
            f'扫描件数应＝目标包的 .py 件数（{len(expected_python_files)}）＋清单声明的本地边带进来的件'
            f'（{len(declared_extra)}：{sorted(str(p) for p in declared_extra)}）＝{len(expected_all)} 件',
        )
        provider_root = _wake.path('governance_provider_adapter_src') / 'governance_provider_adapter'
        provider_artifacts = {(provider_root / name).resolve() for name in ('provider-v4.schema.json', 'provider-v4.golden.json')}
        candidate_artifacts = set(config.schema_files) | set(config.golden_files)
        self.assertTrue(candidate_artifacts - provider_artifacts)
        for path in candidate_artifacts - provider_artifacts:
            self.assertTrue(path.is_relative_to(_artifacts_root()), f'artifact is not bound to the given candidate root: {path}')

    def test_default_manifest_provider_v4_omission_is_red(self) -> None:
        target_text = TARGETS_MANIFEST.read_text(encoding='utf-8')
        dependency_text = DEPENDENCY_LIST.read_text(encoding='utf-8')
        omissions = (('schema_files', 'toolkit/devices/governance-provider-adapter/src/governance_provider_adapter/provider-v4.schema.json'),
                    ('golden_files', 'toolkit/devices/governance-provider-adapter/src/governance_provider_adapter/provider-v4.golden.json'))
        for field_name, omitted in omissions:
            with self.subTest(field_name=field_name), tempfile.TemporaryDirectory(prefix='z7-manifest-omission-') as temporary:
                root = Path(temporary)
                target_raw = json.loads(target_text)
                target_raw['repo_root'] = str(REPO_ROOT)
                target_raw[field_name].remove(omitted)
                dependency_raw = json.loads(dependency_text)
                dependency_raw['repo_root'] = str(REPO_ROOT)
                target_manifest = root / 'targets.json'
                dependency_list = root / 'dependencies.json'
                target_manifest.write_text(json.dumps(target_raw), encoding='utf-8')
                dependency_list.write_text(json.dumps(dependency_raw), encoding='utf-8')
                output = io.StringIO()
                with redirect_stdout(output):
                    code = run_gate_main(['--target-manifest', str(target_manifest), '--dependency-list', str(dependency_list), '--artifact-inventory', str(ARTIFACT_INVENTORY)])
                self.assertEqual(code, 2)
                payload = json.loads(output.getvalue().splitlines()[-1])
                self.assertEqual(payload['reason_code'], 'Z7_ARTIFACT_COVERAGE_INCOMPLETE')
                self.assertIn(omitted, payload['detail'])

    def test_alias_checkpoint_scope_is_mechanical_red(self) -> None:
        self.write_target("CHECKPOINT_REF_SCOPE = 'single_device_database'\n")
        result = run_layered_gate(self.config())
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, 'ref_scope').reason_code, 'REF_SCOPE_VIOLATION')

    def test_alias_checkpoint_ref_policy_is_mechanical_red(self) -> None:
        policy = dict(DEFAULT_REF_POLICY)
        policy['checkpoint_ref'] = 'single_device_database'
        result = run_layered_gate(self.config(ref_policy=policy))
        self.assertFalse(result.ok)
        self.assertEqual(self.layer(result, 'ref_scope').reason_code, 'REF_SCOPE_VIOLATION')

    def test_default_manifest_covers_single_approval_integration_target(self) -> None:
        config = _load_config()
        self.assertIn('TB-INTEGRATION', {target.id for target in config.targets})
        integration = tuple((target for target in config.targets if target.id == 'TB-INTEGRATION'))
        result = run_layered_gate(replace(config, targets=integration))
        self.assertTrue(result.ok, result.findings)
        self.assertEqual(result.reason_code, 'Z7_GATE_OK')
        self.assertEqual(result.counts['schema_files_scanned'], len(config.schema_files))
        self.assertEqual(result.counts['golden_files_scanned'], len(config.golden_files))

    def test_single_command_emits_machine_json_and_layer_order(self) -> None:
        self.write_target('VALUE = 1\n')
        target_manifest, dependency_list = self.write_manifests()
        output = io.StringIO()
        with redirect_stdout(output):
            code = run_gate_main(['--target-manifest', str(target_manifest), '--dependency-list', str(dependency_list)])
        self.assertEqual(code, 0)
        payload = json.loads(output.getvalue().splitlines()[-1])
        self.assertEqual(payload['reason_code'], 'Z7_GATE_OK')
        self.assertEqual(payload['layer_order'], list(LAYER_ORDER))
        self.assertEqual(payload['digest_mode'], 'forbidden')
        self.assertEqual(len(payload['layers']), 5)

    def test_single_command_reports_missing_target_with_precise_code(self) -> None:
        target_manifest, dependency_list = self.write_manifests(target_path='py/not_present')
        output = io.StringIO()
        with redirect_stdout(output):
            code = run_gate_main(['--target-manifest', str(target_manifest), '--dependency-list', str(dependency_list)])
        self.assertEqual(code, 2)
        payload = json.loads(output.getvalue().splitlines()[-1])
        self.assertEqual(payload['reason_code'], 'Z7_TARGET_MISSING')

class OpaqueRefTests(unittest.TestCase):

    def ref(self, kind: RefKind=RefKind.PACKAGE, device: str | None=None) -> OpaqueRef:
        return OpaqueRef(kind, 'copy-A', 'source-A', device)

    def test_opaque_ref_has_exact_typed_shape(self) -> None:
        ref = self.ref()
        self.assertEqual(ref.canonical_bytes(), b'{"kind":"package_ref","copy":"copy-A","source":"source-A","device":null}')
        self.assertEqual(ref.scope, 'single_reconcile_request')
        self.assertEqual(OpaqueRef.from_mapping(json.loads(ref.canonical_bytes())), ref)

    def test_missing_copy_source_or_device_key_is_rejected(self) -> None:
        complete = self.ref().to_dict()
        for missing in ('copy', 'source', 'device'):
            with self.subTest(missing=missing):
                value = dict(complete)
                del value[missing]
                with self.assertRaises(RefInputError) as caught:
                    OpaqueRef.from_mapping(value)
                self.assertEqual(caught.exception.reason_code, 'INVALID_OPAQUE_REF')

    def test_checkpoint_requires_explicit_device(self) -> None:
        with self.assertRaises(RefInputError) as caught:
            self.ref(RefKind.CHECKPOINT, None)
        self.assertEqual(caught.exception.reason_code, 'REF_DEVICE_REQUIRED')
        checkpoint = self.ref(RefKind.CHECKPOINT, 'device-A')
        self.assertEqual(checkpoint.scope, 'single_i1_device_database')

    def test_invalid_kind_is_rejected(self) -> None:
        with self.assertRaises(RefInputError) as caught:
            OpaqueRef.from_mapping({'kind': 'global', 'copy': 'copy-A', 'source': 'source-A', 'device': None})
        self.assertEqual(caught.exception.reason_code, 'INVALID_REF_KIND')

    def test_package_and_checkpoint_scope_domains_are_distinct(self) -> None:
        self.assertNotEqual(self.ref(RefKind.PACKAGE).scope, self.ref(RefKind.CHECKPOINT, 'device-A').scope)
        with self.assertRaises(RefInputError):
            validate_ref_policy({**DEFAULT_REF_POLICY, 'package_ref': 'single_device_database'})

class RefConflictTests(unittest.TestCase):

    def ref(self, kind: RefKind, device: str | None=None) -> OpaqueRef:
        return OpaqueRef(kind, 'copy-A', 'source-A', device)

    def test_same_package_ref_same_content_is_duplicate(self) -> None:
        ref = self.ref(RefKind.PACKAGE)
        result = check_ref_conflicts([RefObservation(ref, b'same'), RefObservation(ref, b'same')])
        self.assertTrue(result.ok)
        self.assertEqual(result.reason_code, 'DUPLICATE_REFERENCE')
        self.assertFalse(result.freeze_required)

    def test_same_package_ref_different_content_conflicts_in_one_request(self) -> None:
        ref = self.ref(RefKind.PACKAGE)
        result = check_ref_conflicts([RefObservation(ref, b'left'), RefObservation(ref, b'right')])
        self.assertFalse(result.ok)
        self.assertEqual(result.reason_code, 'REF_CONTENT_CONFLICT')
        self.assertEqual(result.findings[0].scope, 'single_reconcile_request')
        self.assertTrue(result.freeze_required)
        self.assertFalse(result.clean_report_allowed)

    def test_package_cross_request_different_content_does_not_conflict(self) -> None:
        ref = self.ref(RefKind.PACKAGE)
        first = check_ref_conflicts([RefObservation(ref, b'before-restart')])
        second = check_ref_conflicts([RefObservation(ref, b'after-restart')])
        self.assertTrue(first.ok)
        self.assertTrue(second.ok)
        self.assertEqual(second.reason_code, 'REF_SCOPE_OK')
        self.assertEqual(second.to_dict()['ref_scopes']['package_ref'], 'single_reconcile_request')

    def test_inventory_conflict_is_request_local(self) -> None:
        ref = self.ref(RefKind.INVENTORY)
        result = check_ref_conflicts([RefObservation(ref, b'left'), RefObservation(ref, b'right')])
        self.assertFalse(result.ok)
        self.assertEqual(result.findings[0].scope, 'single_reconcile_request')

    def test_checkpoint_same_content_is_idempotent_across_restart(self) -> None:
        with tempfile.TemporaryDirectory(prefix='z7-checkpoint-') as temporary:
            database = Path(temporary) / 'checkpoints.sqlite'
            ref = self.ref(RefKind.CHECKPOINT, 'device-A')
            first = SqliteCheckpointStore(database).checkpoint(ref, b'same')
            reopened = SqliteCheckpointStore(database)
            replay = reopened.checkpoint(ref, b'same')
            self.assertTrue(first.accepted)
            self.assertTrue(first.created)
            self.assertTrue(replay.accepted)
            self.assertFalse(replay.created)
            self.assertEqual(replay.reason_code, 'CHECKPOINT_REPLAY_IDEMPOTENT')

    def test_checkpoint_different_content_is_rejected_across_restart(self) -> None:
        with tempfile.TemporaryDirectory(prefix='z7-checkpoint-') as temporary:
            database = Path(temporary) / 'checkpoints.sqlite'
            ref = self.ref(RefKind.CHECKPOINT, 'device-A')
            first = SqliteCheckpointStore(database).checkpoint(ref, b'same')
            reopened = SqliteCheckpointStore(database)
            conflict = reopened.checkpoint(ref, b'different')
            self.assertTrue(first.accepted)
            self.assertFalse(conflict.accepted)
            self.assertEqual(conflict.reason_code, 'REF_CONTENT_CONFLICT')

    def test_checkpoint_without_persistent_store_fails_closed(self) -> None:
        ref = self.ref(RefKind.CHECKPOINT, 'device-A')
        with self.assertRaises(RefInputError) as caught:
            check_ref_conflicts([RefObservation(ref, b'same')])
        self.assertEqual(caught.exception.reason_code, 'CHECKPOINT_STORE_REQUIRED')

    def test_same_identity_different_ref_kinds_do_not_collide(self) -> None:
        package = self.ref(RefKind.PACKAGE)
        inventory = self.ref(RefKind.INVENTORY)
        result = check_ref_conflicts([RefObservation(package, b'same'), RefObservation(inventory, b'different')])
        self.assertTrue(result.ok)
        self.assertEqual(result.reason_code, 'REF_SCOPE_OK')

    def test_ref_cli_emits_precise_reason_code(self) -> None:
        request = {'scope': 'typed_ref_domains', 'observations': [{'ref': self.ref(RefKind.PACKAGE).to_dict(), 'content_b64': base64.b64encode(b'left').decode('ascii')}, {'ref': self.ref(RefKind.PACKAGE).to_dict(), 'content_b64': base64.b64encode(b'right').decode('ascii')}]}
        with tempfile.TemporaryDirectory(prefix='z7-ref-cli-') as temporary:
            path = Path(temporary) / 'request.json'
            path.write_text(json.dumps(request), encoding='utf-8')
            output = io.StringIO()
            with redirect_stdout(output):
                code = ref_gate_main(['ref-conflicts', '--input', str(path)])
        self.assertEqual(code, 1)
        payload = json.loads(output.getvalue().splitlines()[-1])
        self.assertEqual(payload['reason_code'], 'REF_CONTENT_CONFLICT')
        self.assertEqual(payload['ref_scope'], 'typed_ref_domains')
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
