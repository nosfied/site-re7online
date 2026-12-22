#!/usr/bin/env python3
"""Prove V2 builder closure through the real privileged helper and installer."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[2]
LIFECYCLE = ROOT / "scripts/disposable-builder-lifecycle.py"
HELPER = ROOT / "scripts/capacity-proc-observer-builder-a838bd33.py"
INSTALLER = ROOT / "scripts/install-capacity-proc-observer-builder-a838bd33.py"
POLICY = ROOT / "scripts/release-assets/disposable-builder-root-policy.v1.json"
ADMISSION_TEST = ROOT / "scripts/ci/test-deploy-preparation-admission.py"
V3_COMMIT = "f78f5bc4201ee03353fe6a3ec10aad8a154e9883"
V3_HELPER_SHA = "a234a141a08397599c263d341bcb9dd448a5e4c5f4d5ef57ae515557dbaf87a1"
V3_INSTALLER_SHA = "ca562def0151e0b56c45ba6046b8e0003f18ef3beda4f8c8587a68f85ce2af2f"
V4_COMMIT = "d3c32fe1c84eb3d55f57a184c2172c9b8f2a8164"
V4_HELPER_SHA = "49c5f6f04bb4bcc6c76b008cbc6b52d93616779b44e0bbf46a18c07cd2ffdd74"
V4_INSTALLER_SHA = "e51d7cfb55dc37275cf74898d913aca8f7bb777ab85032d502a0e31d57cb44b4"
V5_COMMIT = "b6b1935ec01be86ebc6f3834317821641478f4ae"
V5_HELPER_SHA = "13310318a4b7880cdce82d30e87e2c961a0a3e94096677ca510eeb1fb1cb1906"
V5_INSTALLER_SHA = "9c16c2183e744d039b1527f63661e5958d8509e984081993368db40400e0bb35"


def canonical(value) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def write(path: Path, value, mode: int = 0o600) -> str:
    raw = value if isinstance(value, bytes) else canonical(value)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.write_bytes(raw); path.chmod(mode)
    return digest(raw)


def run(*args: str, input: bytes | None = None, check: bool = True,
        cwd: Path | None = None) -> subprocess.CompletedProcess:
    result = subprocess.run(args, input=input, cwd=cwd, capture_output=True, timeout=120)
    if check and result.returncode:
        raise AssertionError((args, result.returncode, result.stdout, result.stderr))
    return result


def git(*args: str, cwd: Path = ROOT) -> bytes:
    return run("git", *args, cwd=cwd).stdout


def sudoers_projection() -> str:
    # The runner account cannot read 0440 sudoers files.  Read only their
    # identities and hashes through the already available ephemeral-runner
    # sudo authority; no policy file is ever written by this proof.
    source = (
        "import hashlib,json,os,stat; from pathlib import Path; "
        "paths=[Path('/etc/sudoers'),*sorted(Path('/etc/sudoers.d').glob('*'))]; "
        "items=[]; "
        "exec(\"for p in paths:\\n"
        " if p.is_file() and not p.is_symlink():\\n"
        "  s=p.stat(); items.append({'path':str(p),'mode':stat.S_IMODE(s.st_mode),"
        "'uid':s.st_uid,'gid':s.st_gid,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})\"); "
        "print(json.dumps(items,sort_keys=True,separators=(',',':')))"
    )
    raw = run("sudo", "-n", "/usr/bin/python3", "-B", "-c", source).stdout
    return digest(raw)


def install_helper(base: Path) -> tuple[dict, dict]:
    install_root = base / "install-authorities"; install_root.mkdir(mode=0o700)
    v3_installer = install_root / INSTALLER.name
    v3_helper = install_root / HELPER.name
    write(v3_installer, git("show", f"{V3_COMMIT}:scripts/{INSTALLER.name}"))
    write(v3_helper, git("show", f"{V3_COMMIT}:scripts/{HELPER.name}"))
    assert digest(v3_installer.read_bytes()) == V3_INSTALLER_SHA
    assert digest(v3_helper.read_bytes()) == V3_HELPER_SHA
    before = sudoers_projection()
    first = run("sudo", "-n", "/usr/bin/python3", "-B", str(v3_installer))
    v3_report = json.loads(first.stdout)
    assert v3_report["helper"]["sha256"] == V3_HELPER_SHA
    assert v3_report["sudoersChanged"] is False

    v4_root = base / "v4-install-authorities"; v4_root.mkdir(mode=0o700)
    v4_installer = v4_root / INSTALLER.name; v4_helper = v4_root / HELPER.name
    write(v4_installer, git("show", f"{V4_COMMIT}:scripts/{INSTALLER.name}"))
    write(v4_helper, git("show", f"{V4_COMMIT}:scripts/{HELPER.name}"))
    assert digest(v4_installer.read_bytes()) == V4_INSTALLER_SHA
    assert digest(v4_helper.read_bytes()) == V4_HELPER_SHA
    second = run("sudo", "-n", "/usr/bin/python3", "-B", str(v4_installer))
    v4_report = json.loads(second.stdout)
    assert v4_report["kind"] == "DISPOSABLE_BUILDER_DURABLE_PROC_V4_INSTALLATION"
    assert v4_report["state"] == "UPGRADED"
    assert v4_report["sudoersChanged"] is False

    v5_root = base / "v5-install-authorities"; v5_root.mkdir(mode=0o700)
    v5_installer = v5_root / INSTALLER.name; v5_helper = v5_root / HELPER.name
    write(v5_installer, git("show", f"{V5_COMMIT}:scripts/{INSTALLER.name}"))
    write(v5_helper, git("show", f"{V5_COMMIT}:scripts/{HELPER.name}"))
    assert digest(v5_installer.read_bytes()) == V5_INSTALLER_SHA
    assert digest(v5_helper.read_bytes()) == V5_HELPER_SHA
    third = run("sudo", "-n", "/usr/bin/python3", "-B", str(v5_installer))
    v5_report = json.loads(third.stdout)
    assert v5_report["kind"] == "DISPOSABLE_BUILDER_DURABLE_PROC_V5_INSTALLATION"
    assert v5_report["state"] == "UPGRADED"
    assert v5_report["sudoersChanged"] is False

    v6_root = base / "v6-install-authorities"; v6_root.mkdir(mode=0o700)
    v6_installer = v6_root / INSTALLER.name; v6_helper = v6_root / HELPER.name
    shutil.copyfile(INSTALLER, v6_installer); shutil.copyfile(HELPER, v6_helper)
    v6_installer.chmod(0o600); v6_helper.chmod(0o600)
    fourth = run("sudo", "-n", "/usr/bin/python3", "-B", str(v6_installer))
    v6_report = json.loads(fourth.stdout)
    assert v6_report["kind"] == "DISPOSABLE_BUILDER_DURABLE_PROC_V6_INSTALLATION"
    assert v6_report["state"] == "UPGRADED"
    assert v6_report["sudoersChanged"] is False
    assert sudoers_projection() == before
    report_path = base / "helper-v6-installation.private.json"
    write(report_path, fourth.stdout)
    return v3_report, {**v6_report, "reportPath": str(report_path),
                       "reportSha256": digest(fourth.stdout)}


def invoke(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return run("/usr/bin/python3", "-B", str(LIFECYCLE), *args, check=check)


def invoke_historical(lifecycle: Path, *args: str,
                      check: bool = True) -> subprocess.CompletedProcess:
    return run("/usr/bin/python3", "-B", str(lifecycle), *args, check=check)


def real_nominal_admission(contract_path: Path, contract_sha: str,
                           capacity_path: Path, capacity_sha: str,
                           generation: str, target: str):
    """Produce the nominal admission through the real schema-4 consumer.

    The imported test fixture only constructs isolated physical inputs.  The
    report consumed by the lifecycle is materialized by
    deploy-preparation-admission.py itself, not synthesized by this proof.
    """
    spec = importlib.util.spec_from_file_location(
        "nominal_admission_fixture", ADMISSION_TEST)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    fixture = module.AdmissionTests("test_valid_admission_materializes_atomic_private_control_plane")
    fixture.setUp()
    value = fixture.v3_request(("frontend",))
    fixture.bind_identity(value, generation, target)
    release_control = next(item for item in value["controlPlaneArtifacts"]
                           if item["role"] == "converta-release")
    release_source = ROOT / "scripts/converta-release.py"
    release_path = Path(release_control["sourcePath"])
    release_path.write_bytes(release_source.read_bytes()); release_path.chmod(0o600)
    release_control["sourceSha256"] = digest(release_path.read_bytes())
    for check in value["checks"]:
        if check["name"] == "contract":
            check.update(path=str(contract_path), sha256=contract_sha)
    value["preparationArtifacts"][0]["authority"] = {
        "path": str(contract_path), "sha256": contract_sha}
    value.update(
        schemaVersion=4,
        components=["frontend"],
        durablePersistence=None,
        finalRoot=str(fixture.private / "admitted-v4-nominal-closure"),
        consumerReleasesRoot="/opt/re7online/releases",
        capacityContract={"path": str(capacity_path), "sha256": capacity_sha},
    )
    process, report = fixture.run_request(value)
    assert process.returncode == 0, (process.stdout, process.stderr)
    assert report["result"] == "P00_AGGREGATE_ADMISSION_PASS"
    assert report["builderContract"] == {
        "path": str(contract_path), "sha256": contract_sha}
    assert report["capacityContract"] == {
        "path": str(capacity_path), "sha256": capacity_sha}
    report_path = Path(value["finalRoot"]) / "admission-report.private.json"
    return fixture, report_path, digest(report_path.read_bytes())


def prove_nominal_route(base: Path, installation: dict,
                        *, successor_authorities: bool = False) -> dict:
    """Compose real admission, canonical capacity, OPEN and terminal closure."""
    base.mkdir(mode=0o700)
    repository = base / "repository"; repository.mkdir(mode=0o700)
    run("git", "init", "-q", str(repository))
    run("git", "config", "user.email", "fixture@example.invalid", cwd=repository)
    run("git", "config", "user.name", "fixture", cwd=repository)
    write(repository / ".gitignore", b"node_modules/\n", 0o644)
    write(repository / "tracked.txt", b"nominal v2 authority\n", 0o644)
    target_executor = repository / "scripts/disposable-builder-lifecycle.py"
    write(target_executor, git("show", f"{V4_COMMIT}:scripts/{LIFECYCLE.name}"), 0o644)
    run("git", "add", ".", cwd=repository)
    run("git", "commit", "-qm", "fixture", cwd=repository)
    target = run("git", "rev-parse", "HEAD", cwd=repository).stdout.decode().strip()
    generation = f"immutable-{target[:8]}-external-20261210T000000Z"
    root = base / "builder"; custody = base / "custody"; custody.mkdir(mode=0o700)
    (custody / "exported").mkdir(mode=0o700)
    roots = {name: str(root / child) for name, child in {
        "worktrees": "build-worktrees", "outputs": "build-output", "releases": "releases",
        "staging": "staging", "cache": "npm-cache", "temporary": "temporary",
        "auxiliary": "auxiliary"}.items()}
    contract_path = custody / ("disposable-builder.contract.v3.private.json"
                               if successor_authorities else
                               "disposable-builder.contract.private.json")
    contract = {"schemaVersion": 2, "admissionRequired": True, "releaseId": generation,
                "generationId": generation, "targetCommit": target,
                "repository": str(repository), "disposableRoot": str(root),
                "custodyRoot": str(custody), "ownerUid": os.geteuid(),
                "groupGid": os.getegid(), "rootMode": "0700",
                "budget": {"requiredFreeBytes": 64 * 1024 * 1024,
                           "requiredFreeInodes": 8192,
                           "operationalReserveBytes": 16 * 1024 * 1024,
                           "operationalReserveInodes": 1024},
                "roots": roots, "worktreePath": str(Path(roots["worktrees"]) / "source"),
                "locks": {"lifecycle": str(custody / "disposable-builder.lifecycle.lock"),
                          "writer": str(custody / "disposable-builder.writer.lock")},
                "protectedPaths": [str(base / "protected")]}
    contract_sha = write(contract_path, contract)
    authority_suffix = "-v2" if successor_authorities else ""
    historical_executor = (custody /
        f"execution-controls{authority_suffix}/disposable-builder-lifecycle.py")
    historical_executor_sha = write(
        historical_executor, target_executor.read_bytes())
    capacity_path = custody / "capacity-contract.private.json"
    capacity = {"schemaVersion": 1, "contractId": "nominal-capacity-v1",
                "capturedAtUtc": "2026-12-10T00:00:00Z", "targetCommit": target,
                "releaseId": generation, "filesystemPath": str(root),
                "buildWorkspaceGrowthBytes": 1, "runtimePayloadBytes": 1,
                "packageTemporaryBytes": 1, "independentVerificationBytes": 1,
                "failureEvidenceBytes": 1, "operationalReserveBytes": 1,
                "peakInodes": 1, "operationalReserveInodes": 1}
    capacity_sha = write(capacity_path, capacity)
    fixture, produced_report, produced_report_sha = real_nominal_admission(
        contract_path, contract_sha, capacity_path, capacity_sha, generation, target)
    admission_path = custody / f"admission{authority_suffix}/admission-report.private.json"
    admission_sha = write(admission_path, produced_report.read_bytes())
    assert admission_sha == produced_report_sha
    common = ["--contract", str(contract_path), "--contract-sha256", contract_sha]
    opened = json.loads(invoke("open", *common,
        "--root-policy", str(POLICY), "--root-policy-sha256", digest(POLICY.read_bytes()),
        "--admission-report", str(admission_path),
        "--admission-report-sha256", admission_sha).stdout)
    lifecycle_sha = opened["lifecycleSha256"]
    worktree = Path(contract["worktreePath"])
    run("git", "worktree", "add", "--detach", str(worktree), target, cwd=repository)
    (worktree / "node_modules").mkdir(); write(worktree / "node_modules/derived", b"derived\n")
    output = Path(roots["outputs"]) / f"{generation}-producer"; release = output / generation
    release.mkdir(parents=True)
    sources = {"package": output / f"{generation}.tar.xz",
               "manifest": release / "manifest.json", "index": release / "index.sha256",
               "generation-contract": output / "generation-artifacts.private.json",
               "generation-lifecycle": output / "generation-lifecycle.private.json"}
    artifacts = []
    for name, source in sources.items():
        sha = write(source, (name + "\n").encode())
        artifacts.append({"name": name, "source": str(source),
                          "destination": str(custody / "exported" / source.name),
                          "sha256": sha})
    export_request = custody / "disposable-builder.export-request.private.json"
    export_sha = write(export_request, {"schemaVersion": 1, "generationId": generation,
        "contractSha256": contract_sha, "outcome": "SUCCESS", "artifacts": artifacts})
    exported = json.loads(invoke("export", *common, "--lifecycle-sha256", lifecycle_sha,
        "--export-request", str(export_request), "--export-request-sha256", export_sha).stdout)
    lifecycle_sha = exported["lifecycleSha256"]
    negative_predicates = []
    if successor_authorities:
        original_admission = custody / "admission/admission-report.private.json"
        original_report = {**json.loads(admission_path.read_bytes()),
                           "automaticRetry": True}
        original_admission_sha = write(original_admission, original_report)
        nominal_executor = custody / "execution-controls/disposable-builder-lifecycle.py"
        nominal_executor_sha = write(nominal_executor, historical_executor.read_bytes())
        original = invoke("materialize-closure-succession", *common,
            "--lifecycle-sha256", lifecycle_sha,
            "--historical-executor", str(nominal_executor),
            "--historical-executor-sha256", nominal_executor_sha,
            "--admission-report", str(original_admission),
            "--admission-report-sha256", original_admission_sha, check=False)
        assert original.returncode == 1 and b"disposable_closure_admission_lifecycle" in original.stderr
        negative_predicates.append("superseded_admission")

        crossed = invoke("materialize-closure-succession", *common,
            "--lifecycle-sha256", lifecycle_sha,
            "--historical-executor", str(nominal_executor),
            "--historical-executor-sha256", nominal_executor_sha,
            "--admission-report", str(admission_path),
            "--admission-report-sha256", admission_sha, check=False)
        assert crossed.returncode == 1 and b"disposable_closure_succession_authority_version" in crossed.stderr
        negative_predicates.append("crossed_authority_versions")

        external_executor = base / "external/disposable-builder-lifecycle.py"
        external_executor_sha = write(external_executor, historical_executor.read_bytes())
        external = invoke("materialize-closure-succession", *common,
            "--lifecycle-sha256", lifecycle_sha,
            "--historical-executor", str(external_executor),
            "--historical-executor-sha256", external_executor_sha,
            "--admission-report", str(admission_path),
            "--admission-report-sha256", admission_sha, check=False)
        assert external.returncode == 1 and b"disposable_closure_succession_historical" in external.stderr
        negative_predicates.append("external_executor")

        divergent = invoke("materialize-closure-succession", *common,
            "--lifecycle-sha256", lifecycle_sha,
            "--historical-executor", str(historical_executor),
            "--historical-executor-sha256", "0" * 64,
            "--admission-report", str(admission_path),
            "--admission-report-sha256", admission_sha, check=False)
        assert divergent.returncode == 1 and b"disposable_closure_succession_historical_hash" in divergent.stderr
        negative_predicates.append("divergent_executor_hash")

        target_bound_raw = historical_executor.read_bytes()
        unbound_sha = write(historical_executor, target_bound_raw + b"\n# operator-selected copy\n")
        unbound = invoke("materialize-closure-succession", *common,
            "--lifecycle-sha256", lifecycle_sha,
            "--historical-executor", str(historical_executor),
            "--historical-executor-sha256", unbound_sha,
            "--admission-report", str(admission_path),
            "--admission-report-sha256", admission_sha, check=False)
        assert unbound.returncode == 1 and b"disposable_closure_succession_historical_target_binding" in unbound.stderr
        negative_predicates.append("executor_not_target_bound")
        historical_executor_sha = write(historical_executor, target_bound_raw)
    succession = json.loads(invoke(
        "materialize-closure-succession", *common, "--lifecycle-sha256", lifecycle_sha,
        "--historical-executor", str(historical_executor),
        "--historical-executor-sha256", historical_executor_sha,
        "--admission-report", str(admission_path),
        "--admission-report-sha256", admission_sha).stdout)
    report_path = Path(installation["reportPath"])
    observer_args = ["--process-observer", "/usr/local/libexec/re7online/capacity-proc-observer.py",
                     "--process-observer-sha256", installation["helper"]["sha256"],
                     "--process-observer-installation-report", str(report_path),
                     "--process-observer-installation-report-sha256", installation["reportSha256"],
                     "--admission-report", str(admission_path),
                     "--admission-report-sha256", admission_sha,
                     "--closure-succession", succession["closureSuccessionPath"],
                     "--closure-succession-sha256", succession["closureSuccessionSha256"]]
    prepared = json.loads(invoke("prepare", *common, "--lifecycle-sha256", lifecycle_sha,
                                 *observer_args).stdout)
    intent_path = custody / "disposable-builder.intent.private.json"
    intent = json.loads(intent_path.read_bytes())
    authorization_path = custody / "disposable-builder.authorization.private.json"
    authorization_sha = write(authorization_path, {"schemaVersion": 1,
        "decision": "AUTHORIZE_ONCE", "intentSha256": prepared["intentSha256"],
        "approvedPaths": [item["path"] for item in intent["commands"]], "owner": "CI fixture"})
    terminal = json.loads(invoke("execute", *common, "--lifecycle-sha256", lifecycle_sha,
        *observer_args, "--intent", str(intent_path), "--intent-sha256", prepared["intentSha256"],
        "--authorization", str(authorization_path),
        "--authorization-sha256", authorization_sha).stdout)
    assert terminal["state"] == "SANITIZED" and not root.exists()
    assert str(worktree) not in run(
        "git", "worktree", "list", "--porcelain", cwd=repository).stdout.decode()
    lifecycle_path = custody / "disposable-builder.lifecycle.private.json"
    receipt_path = custody / "disposable-builder.terminal-receipt.private.json"
    journal_path = custody / "disposable-builder.journal.private.jsonl"
    assert json.loads(lifecycle_path.read_bytes())["event"] == "CLOSURE_RECORDED"
    terminal_hashes = {path: digest(path.read_bytes())
                       for path in (lifecycle_path, receipt_path, journal_path)}
    replay = json.loads(invoke("execute", *common, "--lifecycle-sha256",
        terminal_hashes[lifecycle_path], *observer_args,
        "--intent", str(intent_path), "--intent-sha256", prepared["intentSha256"],
        "--authorization", str(authorization_path),
        "--authorization-sha256", authorization_sha).stdout)
    assert replay["replayed"] is True
    assert terminal_hashes == {path: digest(path.read_bytes()) for path in terminal_hashes}
    fixture.tearDown()
    return {"admissionSha256": admission_sha, "capacitySha256": capacity_sha,
            "closureSuccessionSha256": succession["closureSuccessionSha256"],
            "terminalReceiptSha256": digest(receipt_path.read_bytes()),
            "journalSha256": digest(journal_path.read_bytes()),
            "lifecycleSha256": digest(lifecycle_path.read_bytes()),
            "rootAbsent": not root.exists(), "worktreeAbsent": not worktree.exists(),
            "authorityVersion": "v2" if successor_authorities else "nominal",
            "negativePredicates": negative_predicates, "replayReadOnly": True,
            "custodyPreserved": custody.is_dir()}


def main() -> None:
    assert os.geteuid() != 0, "run the lifecycle as the unprivileged CI account"
    base = Path(tempfile.mkdtemp(prefix="re7-v2-closure-", dir=str(Path.home())))
    v3_report, installation = install_helper(base)
    nominal = prove_nominal_route(base / "nominal", installation)
    successor = prove_nominal_route(
        base / "successor-authorities", installation, successor_authorities=True)
    repository = base / "repository"; repository.mkdir(mode=0o700)
    run("git", "init", "-q", str(repository))
    run("git", "config", "user.email", "fixture@example.invalid", cwd=repository)
    run("git", "config", "user.name", "fixture", cwd=repository)
    write(repository / ".gitignore", b"node_modules/\n", 0o644)
    write(repository / "tracked.txt", b"v2 authority\n", 0o644)
    run("git", "add", ".", cwd=repository); run("git", "commit", "-qm", "fixture", cwd=repository)
    target = run("git", "rev-parse", "HEAD", cwd=repository).stdout.decode().strip()
    generation = f"immutable-{target[:8]}-external-20261204T000000Z"
    root = base / "builder"; custody = base / "custody"; custody.mkdir(mode=0o700)
    (custody / "exported").mkdir(mode=0o700)
    roots = {name: str(root / child) for name, child in {
        "worktrees": "build-worktrees", "outputs": "build-output", "releases": "releases",
        "staging": "staging", "cache": "npm-cache", "temporary": "temporary",
        "auxiliary": "auxiliary"}.items()}
    contract_path = custody / "disposable-builder.contract.private.json"
    contract = {"schemaVersion": 2, "admissionRequired": True, "releaseId": generation,
                "generationId": generation, "targetCommit": target,
                "repository": str(repository), "disposableRoot": str(root),
                "custodyRoot": str(custody), "ownerUid": os.geteuid(),
                "groupGid": os.getegid(), "rootMode": "0700",
                "budget": {"requiredFreeBytes": 64 * 1024 * 1024,
                           "requiredFreeInodes": 8192,
                           "operationalReserveBytes": 16 * 1024 * 1024,
                           "operationalReserveInodes": 1024},
                "roots": roots, "worktreePath": str(Path(roots["worktrees"]) / "source"),
                "locks": {"lifecycle": str(custody / "disposable-builder.lifecycle.lock"),
                          "writer": str(custody / "disposable-builder.writer.lock")},
                "protectedPaths": [str(base / "protected")]}
    contract_sha = write(contract_path, contract)
    historical_executor = custody / "execution-controls/disposable-builder-lifecycle.py"
    historical_executor_sha = write(
        historical_executor,
        git("show", f"{V3_COMMIT}:scripts/disposable-builder-lifecycle.py"))
    capacity_path = custody / "capacity-contract.private.json"
    capacity = {"schemaVersion": 1, "targetCommit": target, "releaseId": generation,
                "filesystemPath": str(root)}
    capacity_sha = write(
        capacity_path, (json.dumps(capacity, sort_keys=True, indent=2) + "\n").encode())
    admission_path = custody / "admission/admission-report.private.json"
    admission = {"schemaVersion": 1, "result": "P00_AGGREGATE_ADMISSION_PASS",
                 "generationId": generation, "releaseId": generation, "targetCommit": target,
                 "builderContract": {"path": str(contract_path), "sha256": contract_sha},
                 "capacityContract": {"path": str(capacity_path), "sha256": capacity_sha}}
    admission_sha = write(admission_path, admission)
    common = ["--contract", str(contract_path), "--contract-sha256", contract_sha]
    opened = json.loads(invoke("open", *common,
        "--root-policy", str(POLICY), "--root-policy-sha256", digest(POLICY.read_bytes()),
        "--admission-report", str(admission_path),
        "--admission-report-sha256", admission_sha).stdout)
    lifecycle_sha = opened["lifecycleSha256"]
    worktree = Path(contract["worktreePath"])
    run("git", "worktree", "add", "--detach", str(worktree), target, cwd=repository)
    (worktree / "node_modules").mkdir(); write(worktree / "node_modules/derived", b"derived\n")
    output = Path(roots["outputs"]) / f"{generation}-producer"; release = output / generation
    release.mkdir(parents=True)
    sources = {"package": output / f"{generation}.tar.xz", "manifest": release / "manifest.json",
               "index": release / "index.sha256",
               "generation-contract": output / "generation-artifacts.private.json",
               "generation-lifecycle": output / "generation-lifecycle.private.json"}
    artifacts = []
    for name, source in sources.items():
        sha = write(source, (name + "\n").encode())
        destination = custody / "exported" / source.name
        artifacts.append({"name": name, "source": str(source),
                          "destination": str(destination), "sha256": sha})
    export_request = custody / "disposable-builder.export-request.private.json"
    export_sha = write(export_request, {"schemaVersion": 1, "generationId": generation,
        "contractSha256": contract_sha, "outcome": "SUCCESS", "artifacts": artifacts})
    exported = json.loads(invoke("export", *common, "--lifecycle-sha256", lifecycle_sha,
        "--export-request", str(export_request), "--export-request-sha256", export_sha).stdout)
    lifecycle_sha = exported["lifecycleSha256"]
    continuation = json.loads(invoke(
        "materialize-authority-continuation", *common,
        "--lifecycle-sha256", lifecycle_sha,
        "--admission-report", str(admission_path),
        "--admission-report-sha256", admission_sha).stdout)
    continuation_path = custody / "disposable-builder.authority-continuation.private.json"

    # Reproduce the D3 boundary with the historical consumer itself: its V4
    # succession remains immutable while the current consumer seals a distinct
    # V5 succession over it.  This is deliberately not a synthetic succession.
    historical_controls = base / "historical-d3-controls"
    historical_lifecycle = historical_controls / LIFECYCLE.name
    write(historical_lifecycle, git("show", f"{V4_COMMIT}:scripts/{LIFECYCLE.name}"), 0o644)
    write(historical_controls / "preparation_artifact_lifecycle.py",
          git("show", f"{V4_COMMIT}:scripts/preparation_artifact_lifecycle.py"), 0o644)
    predecessor = json.loads(invoke_historical(
        historical_lifecycle, "materialize-closure-succession", *common,
        "--lifecycle-sha256", lifecycle_sha,
        "--historical-executor", str(historical_executor),
        "--historical-executor-sha256", historical_executor_sha,
        "--admission-report", str(admission_path),
        "--admission-report-sha256", admission_sha).stdout)
    succession = json.loads(invoke(
        "materialize-closure-succession", *common, "--lifecycle-sha256", lifecycle_sha,
        "--historical-executor", str(historical_executor),
        "--historical-executor-sha256", historical_executor_sha,
        "--admission-report", str(admission_path),
        "--admission-report-sha256", admission_sha).stdout)
    succession_path = Path(succession["closureSuccessionPath"])
    predecessor_path = custody / "disposable-builder.closure-succession.private.json"
    assert predecessor_path.read_bytes() == canonical(json.loads(predecessor_path.read_bytes()))
    assert digest(predecessor_path.read_bytes()) == predecessor["closureSuccessionSha256"]
    assert succession_path.name == "disposable-builder.closure-succession-v2.private.json"
    report_path = Path(installation["reportPath"])
    observer_args = ["--process-observer", "/usr/local/libexec/re7online/capacity-proc-observer.py",
                     "--process-observer-sha256", installation["helper"]["sha256"],
                     "--process-observer-installation-report", str(report_path),
                     "--process-observer-installation-report-sha256", installation["reportSha256"],
                     "--admission-report", str(admission_path),
                     "--admission-report-sha256", admission_sha,
                     "--authority-continuation", str(continuation_path),
                     "--authority-continuation-sha256",
                     continuation["authorityContinuationSha256"],
                     "--closure-succession", str(succession_path),
                     "--closure-succession-sha256", succession["closureSuccessionSha256"]]
    prepared = json.loads(invoke("prepare", *common, "--lifecycle-sha256", lifecycle_sha,
                                 *observer_args).stdout)
    intent_path = custody / "disposable-builder.intent.private.json"
    intent = json.loads(intent_path.read_bytes())
    authorization_path = custody / "disposable-builder.authorization.private.json"
    authorization_sha = write(authorization_path, {"schemaVersion": 1,
        "decision": "AUTHORIZE_ONCE", "intentSha256": prepared["intentSha256"],
        "approvedPaths": [item["path"] for item in intent["commands"]], "owner": "CI fixture"})
    terminal = json.loads(invoke("execute", *common, "--lifecycle-sha256", lifecycle_sha,
        *observer_args, "--intent", str(intent_path), "--intent-sha256", prepared["intentSha256"],
        "--authorization", str(authorization_path),
        "--authorization-sha256", authorization_sha).stdout)
    assert terminal["state"] == "SANITIZED" and not root.exists()
    assert str(worktree) not in run("git", "worktree", "list", "--porcelain", cwd=repository).stdout.decode()
    lifecycle_path = custody / "disposable-builder.lifecycle.private.json"
    lifecycle = json.loads(lifecycle_path.read_bytes())
    assert lifecycle["event"] == "CLOSURE_RECORDED"
    receipt_path = custody / "disposable-builder.terminal-receipt.private.json"
    journal_path = custody / "disposable-builder.journal.private.jsonl"
    before_replay = {path: digest(path.read_bytes()) for path in (lifecycle_path, receipt_path, journal_path)}
    replay = json.loads(invoke("execute", *common, "--lifecycle-sha256",
        digest(lifecycle_path.read_bytes()), *observer_args, "--intent", str(intent_path),
        "--intent-sha256", prepared["intentSha256"], "--authorization", str(authorization_path),
        "--authorization-sha256", authorization_sha).stdout)
    assert replay["replayed"] is True
    assert before_replay == {path: digest(path.read_bytes()) for path in before_replay}
    print(canonical({"state": "V2_PRIVILEGED_CLOSURE_PASS",
        "nominalRoute": nominal,
        "successorAuthorityRoute": successor,
        "historicalCapacityRoute": "PASS",
        "v3HelperSha256": v3_report["helper"]["sha256"],
        "v6HelperSha256": installation["helper"]["sha256"],
        "v6InstallerSha256": installation["installerSha256"],
        "contractSha256": contract_sha, "admissionSha256": admission_sha,
        "capacitySha256": capacity_sha, "intentSha256": prepared["intentSha256"],
        "capacityCanonicalProjectionSha256": digest(canonical(capacity)),
        "authorityContinuationSha256": continuation["authorityContinuationSha256"],
        "closureSuccessionSha256": succession["closureSuccessionSha256"],
        "terminalReceiptSha256": digest(receipt_path.read_bytes()),
        "journalSha256": digest(journal_path.read_bytes()),
        "lifecycleSha256": digest(lifecycle_path.read_bytes()),
        "commandsExecuted": len(intent["commands"]), "custodyPreserved": custody.is_dir(),
        "rootAbsent": not root.exists(), "worktreeAbsent": not worktree.exists(),
        "replayReadOnly": True, "sudoersPreserved": True}).decode(), end="")


if __name__ == "__main__":
    main()
