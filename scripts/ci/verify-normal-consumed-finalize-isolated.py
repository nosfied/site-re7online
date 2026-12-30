#!/usr/bin/env python3
"""Prove the first normal finalize through a physically consumed driver."""

from __future__ import annotations

import argparse
import dataclasses
import fcntl
import hashlib
import http.client
import http.server
import importlib.util
import json
import os
import shutil
import ssl
import stat
import subprocess
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


REAL = load("normal_finalize_real_pm2", ROOT / "scripts/ci/verify-pm2-definition-isolated.py")
TEST = REAL.DEPLOY_TEST
BASELINE = "08f95684ec18a28fb0f1344f20b97f184de17e02"


def baseline_blob(name: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(ROOT), "show", f"{BASELINE}:scripts/{name}"])



def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def private(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.write_text(json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n")
    path.chmod(0o600)


def assert_external_retirement_recovery_negatives(
        module, request: dict[str, object], journal: Path, stderr: Path,
        old_cache: Path, original_tool: Path,
        original_tool_sha256: str) -> list[str]:
    """Exercise fail-closed recovery boundaries before publishing any output."""
    proven: list[str] = []

    def denied(label: str, value: dict[str, object]) -> None:
        try:
            module.derive_external_retirement_finalize_continuation(value)
        except module.Denied:
            proven.append(label)
        else:
            raise AssertionError(f"external_recovery_negative_not_denied:{label}")

    def changed(name: str, value: object) -> dict[str, object]:
        candidate = dict(request)
        candidate[name] = value
        return candidate

    denied("successor_wrapper_sha", changed("wrapperSha256", "0" * 64))
    denied("successor_tool_sha", changed("retirementToolSha256", "0" * 64))
    denied("lock_sha", changed("lockSha256", "0" * 64))
    old_tool = dict(request)
    old_tool.update(retirementTool=str(original_tool),
                    retirementToolSha256=original_tool_sha256)
    denied("unauthenticated_tool_succession", old_tool)

    journal_raw = journal.read_bytes()
    journal_value = json.loads(journal_raw)
    try:
        altered = json.loads(journal_raw)
        altered["binding"]["components"] = ["frontend"]
        private(journal, altered)
        candidate = changed("transactionJournalSha256", sha(journal))
        denied("operational_profile_and_promoted_components", candidate)
    finally:
        journal.write_bytes(journal_raw)
        journal.chmod(0o600)
    assert json.loads(journal.read_bytes()) == journal_value

    stderr_raw = stderr.read_bytes()
    try:
        stderr.write_bytes(b"DEPLOY_DENY:runtime_cache_reconciliation_binding\n")
        stderr.chmod(0o600)
        denied("different_prior_denial_and_outputs", request)
    finally:
        stderr.write_bytes(stderr_raw)
        stderr.chmod(0o600)

    cache_raw = old_cache.read_bytes()
    try:
        old_cache.write_bytes(cache_raw + b" ")
        old_cache.chmod(0o600)
        denied("cache_authority_tamper", request)
    finally:
        old_cache.write_bytes(cache_raw)
        old_cache.chmod(0o600)

    assert journal.read_bytes() == journal_raw
    assert stderr.read_bytes() == stderr_raw
    assert old_cache.read_bytes() == cache_raw
    return proven


def restrict_candidate_to_api_frontend(case, *, canonical_package: bool = False) -> None:
    """Make the installed candidate's physical payload genuinely two-component."""
    release = case.releases / case.candidate
    release.chmod(0o755)
    for directory in (path for path in release.rglob("*") if path.is_dir()):
        directory.chmod(0o755)
    worker = release / "worker-runtime"
    if worker.exists():
        shutil.rmtree(worker)
    build_cache = release / "frontend-runtime/.next/cache"
    if build_cache.exists():
        shutil.rmtree(build_cache)
    manifest_path = release / "manifest.json"
    build_id = (release / "frontend-runtime/.next/BUILD_ID").read_text().strip()
    epoch = 1234567890
    if canonical_package:
        producer = load("nominal_two_component_release", ROOT / "scripts/converta-release.py")
        producer.normalize_tree(release, epoch)
    manifest = {
        "schemaVersion": 1,
        "producer": {"name": "converta-release.py", "formatVersion": 1},
        "releaseId": case.candidate, "targetCommit": case.target,
        "components": ["api", "frontend"], "sourceDateEpoch": epoch,
        "builtAt": "2009-02-13T23:31:30Z",
        "toolchain": {"node": "v20.20.0", "npm": "10.8.2"},
        "runtimes": {
            "api": {"entrypoint": "api-runtime/dist/index.js",
                    "entrySha256": sha(release / "api-runtime/dist/index.js")},
            "frontend": {"buildId": build_id},
        },
        "indexSha256": "",
        "reproducibility": {"deterministic": True, "nonReproducibleFields": []},
    }
    manifest_path.chmod(0o644)
    index_path = release / "index.sha256"
    index_path.chmod(0o644)
    TEST.put(index_path, TEST.release_index(release), 0o444)
    manifest["indexSha256"] = sha(index_path)
    TEST.put(manifest_path, manifest, 0o444)


def policy_entry(path: Path) -> dict[str, object]:
    info = path.lstat()
    return {"path": str(path), "ownerUid": info.st_uid, "groupGid": info.st_gid,
            "allowedModes": [f"0{stat.S_IMODE(info.st_mode):03o}"]}


def run(command: list[str], environment: dict[str, str], *, check: bool = True,
        pass_fds: tuple[int, ...] = ()) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(command, env=environment, text=True, capture_output=True,
                            timeout=120, pass_fds=pass_fds)
    if check and result.returncode:
        raise AssertionError(
            f"subprocess_failed:{Path(command[0]).name}:{result.returncode}:"
            f"{result.stderr.strip()[:2000]}")
    return result


def install_zero_action_retirement(case):
    fixture = TEST.generation_fixture.Fixture(
        active=True, release_id=case.candidate)
    contract = json.loads(fixture.contract.read_text())
    contract["artifacts"] = [
        artifact for artifact in contract["artifacts"]
        if artifact["class"] not in TEST.generation_fixture.MODULE.DERIVED_CLASSES
    ]
    runtime_manifest = json.loads(case.runtime_manifest.read_text())
    if "durablePersistence" in runtime_manifest:
        contract["durablePersistence"] = runtime_manifest["durablePersistence"]
    TEST.generation_fixture.private_json(fixture.contract, contract)
    prepared = fixture.prepare()
    assert prepared.returncode == 0, (prepared.stdout, prepared.stderr)
    intent = json.loads(fixture.intent.read_text())
    assert intent["commands"] == [], "retirement_not_zero_action"
    authorization = fixture.authorize("normal-consumed-finalize-once")
    assert json.loads(authorization.read_text())["approvedPaths"] == []

    control = case.base / "retirement-control"
    control.mkdir(mode=0o700)
    tool = control / "generation-retirement.py"
    for name in (
            "generation-retirement.py", "preparation_artifact_lifecycle.py",
            "operational_state_contract.py"):
        destination = control / name
        shutil.copyfile(ROOT / "scripts" / name, destination)
        destination.chmod(0o600)
    receipt_parent = fixture.evidence_root / "normal-finalize-execution"
    receipt_parent.mkdir(mode=0o700)
    assert stat.S_IMODE(receipt_parent.stat().st_mode) == 0o700
    receipt_root = receipt_parent / "receipt"
    case.retirement = dataclasses.replace(
        case.retirement, tool=tool, tool_sha256=sha(tool),
        intent=fixture.intent, intent_sha256=sha(fixture.intent),
        authorization=authorization, authorization_sha256=sha(authorization),
        operational_state=fixture.operational,
        operational_state_sha256=sha(fixture.operational),
        root_policy=fixture.policy, root_policy_sha256=sha(fixture.policy),
        receipt_root=receipt_root, review_output=fixture.review)
    case.generation_contract = fixture.contract
    case.inputs = dataclasses.replace(case.inputs, retirement=case.retirement)
    return fixture


def install_external_zero_action_retirement(
        case, durable_request: Path | None, environment: dict[str, str], *,
        disposable: bool = False, baseline: bool = False,
        install_package: bool = False):
    """Create the real external projection consumed by fixed-current finalize."""
    fixture = TEST.generation_fixture.Fixture(
        active=False, candidate=True, deployed=False, release_id=case.candidate)
    fixture.target = case.target
    if install_package:
        producer = load("nominal_two_component_release", ROOT / "scripts/converta-release.py")
        fixture.package.unlink()
        producer.write_package(case.releases / case.candidate, fixture.package, 1234567890)

    # The external handoff is the builder authority for the installed bytes.
    # Keep the disposable fixture paths, but bind its manifest/index evidence to
    # the exact candidate that the fixed-current consumer will authenticate.
    shutil.copyfile(case.releases / case.candidate / "manifest.json", fixture.manifest)
    shutil.copyfile(case.releases / case.candidate / "index.sha256", fixture.index)
    fixture.manifest.chmod(0o644)
    fixture.index.chmod(0o644)
    lifecycle = json.loads(fixture.lifecycle.read_text())
    lifecycle.update({
        "targetCommit": case.target,
        "releaseRoot": str(fixture.output / case.candidate),
        "package": str(fixture.package),
        "artifactContract": str(fixture.contract),
        "packageSha256": sha(fixture.package),
        "manifestSha256": sha(fixture.manifest),
        "indexSha256": sha(fixture.index),
    })
    private(fixture.lifecycle, lifecycle)
    contract = json.loads(fixture.contract.read_text())
    contract["targetCommit"] = case.target
    package_manifest = json.loads(
        (case.releases / case.candidate / "manifest.json").read_text())
    if "worker" in package_manifest.get("components", []):
        worker = fixture.output / case.candidate / "worker-runtime"
        worker.mkdir()
        (worker / "app").write_text("worker")
        template = next(item for item in contract["artifacts"]
                        if Path(item["path"]) == fixture.api)
        worker_info = worker.lstat()
        contract["artifacts"].append({
            **template, "path": str(worker),
            "initialIdentity": {"device": worker_info.st_dev,
                                "inode": worker_info.st_ino},
            "observedIdentity": {"device": worker_info.st_dev,
                                 "inode": worker_info.st_ino},
            **TEST.generation_fixture.MODULE.structural_metrics(worker),
        })
    writer_lock = fixture.output_root / ".generation-build.lock"
    writer_lock.write_bytes(b"")
    writer_lock.chmod(0o600)
    contract["writerLockPath"] = str(writer_lock)
    by_path = {Path(item["path"]): item for item in contract["artifacts"]}
    for item in contract["artifacts"]:
        item["targetCommit"] = case.target
    by_path[fixture.package]["digest"] = {"sha256": sha(fixture.package)}
    by_path[fixture.manifest]["digest"] = {"sha256": sha(fixture.manifest)}
    by_path[fixture.index]["digest"] = {"sha256": sha(fixture.index)}
    by_path[fixture.lifecycle]["digest"] = {"sha256": sha(fixture.lifecycle)}
    by_path[fixture.installed_release]["digest"] = {"indexSha256": sha(fixture.index)}
    by_path[fixture.worktree]["digest"] = {"gitCommit": case.target}
    for path in (fixture.api, fixture.frontend, *([worker] if "worker" in
                                                  package_manifest.get("components", [])
                                                  else [])):
        by_path[path]["digest"] = {"indexSha256": sha(fixture.index)}
    staging = by_path[fixture.staging]
    staging.update(path=str(fixture.output_root / "staging"), state="SANITIZED",
                   removedAtProducerCompletion=True,
                   digest={"packageSha256": sha(fixture.package)})
    private(fixture.contract, contract)

    # Authenticate a closed builder chain without deleting fixture paths.  The
    # external consumer authenticates the durable journal/receipt, not this
    # test's disposable source tree.
    commands = []
    events = []
    builder_policy = json.loads(fixture.policy.read_text())["canonicalRoots"]
    source_repo = builder_policy["repository"]["path"]
    for ordinal, artifact in enumerate(contract["artifacts"], 1):
        if artifact["class"] == "DERIVED_WORKTREE":
            argv = ["/usr/bin/git", "-C", source_repo, "worktree", "remove",
                    artifact["path"]]
        elif artifact["class"] == "DERIVED_OUTPUT_RUNTIME":
            argv = ["/usr/bin/rm", "-r", "--", artifact["path"]]
        else:
            continue
        command = {"ordinal": ordinal, "path": artifact["path"],
                   "class": artifact["class"], "argv": argv,
                   "literal": " ".join(argv),
                   "allocatedBytes": artifact["allocatedBytes"],
                   "eligibilityAtPrepare": "RETIREMENT_READY"}
        commands.append(command)
        events.extend([
            {"event": "ATTEMPT", "ordinal": ordinal, "path": artifact["path"],
             "argv": argv},
            {"event": "RESULT", "ordinal": ordinal, "exitCode": 0,
             "stdoutSha256": hashlib.sha256(b"").hexdigest(),
             "stderrSha256": hashlib.sha256(b"").hexdigest()},
            {"event": "VERIFIED", "ordinal": ordinal, "absent": True},
        ])
    paths = [item["path"] for item in commands]
    builder_intent = fixture.evidence_root / "builder-intent.private.json"
    private(builder_intent, {
        "schemaVersion": 3, "generationId": case.candidate,
        "releaseId": case.candidate, "targetCommit": case.target,
        "state": "SEALED_FOR_EXPLICIT_AUTHORIZATION", "authorizationGranted": False,
        "contractSha256": sha(fixture.contract),
        "lifecycleSha256": sha(fixture.lifecycle),
        "operationalStateSha256": "f" * 64,
        "rootPolicySha256": sha(fixture.policy),
        "canonicalRoots": {key: ([item["path"] for item in value]
                                  if key == "evidence" else value["path"])
                           for key, value in builder_policy.items()},
        "reviewOutput": str(fixture.output / "generation-review.private.json"),
        "controlPlaneArtifacts": [], "freshObservation": {},
        "legacyMigration": None,
        "reconciliation": {"chain": [], "completed": [], "subordinateAbsences": []},
        "artifacts": [{**item, "retentionState":
                       "RETIREMENT_READY" if item["path"] in paths else item["state"]}
                      for item in contract["artifacts"]],
        "commands": commands,
        "commandsSha256": hashlib.sha256(
            "".join(item["literal"] + "\n" for item in commands).encode()).hexdigest(),
        "executionContract": {
            "canonicalLock": str(fixture.deploy_lock),
            "writerLock": contract["writerLockPath"], "attemptBeforeCommand": True,
            "stopOnFirstFailure": True, "automaticRetry": False, "force": False,
            "prune": False, "globExpansion": False, "receiptFsync": True,
        },
    })
    builder_auth = fixture.evidence_root / "builder-authorization.private.json"
    private(builder_auth, {"schemaVersion": 1, "authorizationId": "builder-fixture",
                           "decision": "AUTHORIZE_ONCE",
                           "intentSha256": sha(builder_intent),
                           "approvedPaths": paths, "owner": "fixture-owner"})
    builder_journal = fixture.evidence_root / "builder-journal.private.jsonl"
    builder_journal.write_text("".join(
        json.dumps(event, sort_keys=True, separators=(",", ":")) + "\n"
        for event in events))
    builder_journal.chmod(0o600)
    builder_receipt = fixture.evidence_root / "builder-receipt.private.json"
    private(builder_receipt, {
        "schemaVersion": 1, "state": "SANITIZED", "failurePredicate": None,
        "attemptedCommands": len(paths), "completedCommands": len(paths),
        "removedPaths": paths, "intentSha256": sha(builder_intent),
        "commandLogSha256": sha(builder_journal), "automaticRetry": False,
        "remainingDerivedPaths": [], "lock": {
            "canonicalHeldThroughReceiptFsync": True,
            "writerHeldThroughReceiptFsync": True,
        },
    })

    local = case.base / "external-retirement"
    case.releases.parent.chmod(0o755)
    case.releases.chmod(0o755)
    roots = {name: local / name for name in
             ("repository", "worktrees", "outputs", "staging", "evidence")}
    for name, path in roots.items():
        path.mkdir(parents=True, mode=0o700 if name == "evidence" else 0o755)
    local.chmod(0o755)
    local_writer_lock = roots["outputs"] / ".generation-build.lock"
    local_writer_lock.write_bytes(b"")
    local_writer_lock.chmod(0o600)
    local_policy = local / "root-policy.private.json"
    private(local_policy, {"schemaVersion": 1, "canonicalRoots": {
        "repository": policy_entry(roots["repository"]),
        "worktrees": policy_entry(roots["worktrees"]),
        "outputs": policy_entry(roots["outputs"]),
        "releases": policy_entry(case.releases),
        "staging": policy_entry(roots["staging"]),
        "evidence": [policy_entry(roots["evidence"]), policy_entry(fixture.root)],
    }})
    installation = roots["evidence"] / "installation.private.json"
    manifest = json.loads((case.releases / case.candidate / "manifest.json").read_text())
    installation_value = {
        "result": "RELEASE INSTALLED", "releaseId": case.candidate,
        "targetCommit": case.target,
        "releasePath": str(case.releases / case.candidate),
        "packageSha256": sha(fixture.package),
        "manifestSha256": sha(fixture.manifest),
        "indexSha256": sha(fixture.index),
        "apiEntrySha256": manifest["runtimes"]["api"]["entrySha256"],
        "buildId": manifest["runtimes"]["frontend"]["buildId"],
        "indexEntries": len(json.loads(
            (case.releases / case.candidate / "index.sha256").read_text())["entries"]),
    }
    if "worker" in manifest.get("runtimes", {}):
        installation_value["workerEntrySha256"] = \
            manifest["runtimes"]["worker"]["entrySha256"]
    private(installation, installation_value)
    copied: dict[str, Path] = {}
    for name, source in {
            "builder-policy": fixture.policy,
            "generation-contract": fixture.contract,
            "generation-lifecycle": fixture.lifecycle,
            "builder-intent": builder_intent,
            "builder-authorization": builder_auth,
            "builder-receipt": builder_receipt,
            "builder-journal": builder_journal,
    }.items():
        destination = roots["evidence"] / f"{name}.private.json"
        shutil.copyfile(source, destination)
        destination.chmod(0o600)
        copied[name] = destination
    package = roots["evidence"] / fixture.package.name
    shutil.copyfile(fixture.package, package)
    package.chmod(0o644)
    if install_package:
        assert durable_request is not None
        release = case.releases / case.candidate
        cache = release / "frontend-runtime/.next/cache"
        overlay = release / "api-runtime/.data"
        assert not cache.exists() and not overlay.exists()
        common = ["--package", str(package), "--target", case.target,
                  "--release-id", case.candidate, "--components", "api,frontend",
                  "--durable-persistence-request", str(durable_request),
                  "--durable-persistence-request-sha256", sha(durable_request)]
        verifier = [sys.executable, "-B", str(ROOT / "scripts/converta-release.py")]
        verified = run([*verifier, "verify", *common], environment)
        assert json.loads(verified.stdout)["result"] == "RELEASE VERIFIED"
        # Replace only the synthetic source in the isolated mount. Install
        # from the sealed package while the selected releases are untouched.
        shutil.rmtree(release)
        installed = run([*verifier, "install", *common,
                         "--installed-releases-root", str(case.releases),
                         "--root-policy", str(local_policy),
                         "--root-policy-sha256", sha(local_policy)], environment)
        assert json.loads(installed.stdout) == {
            **installation_value, "recoveredExistingStaging": False}
        installation.write_text(installed.stdout)
        assert not cache.exists() and not overlay.exists() and not (release / "DEPLOYED").exists()

    predecessor_handoff = roots["evidence"] / "handoff-predecessor.private.json"
    binding = lambda path: {"path": str(path), "sha256": sha(path)}
    verifier_bytes = (baseline_blob("converta-release.py") if baseline else
                      (ROOT / "scripts/converta-release.py").read_bytes())
    handoff_value = {
        "schemaVersion": 1, "builderPolicy": binding(copied["builder-policy"]),
        "contract": binding(copied["generation-contract"]),
        "lifecycle": binding(copied["generation-lifecycle"]),
        "intent": binding(copied["builder-intent"]),
        "authorization": binding(copied["builder-authorization"]),
        "receipt": binding(copied["builder-receipt"]),
        "journal": binding(copied["builder-journal"]),
        "installation": binding(installation), "packagePath": str(package),
        "canonicalVerifierSha256": hashlib.sha256(verifier_bytes).hexdigest(),
    }
    if disposable:
        disposable_root = fixture.root / "external-disposable"
        disposable_custody = fixture.root / "external-custody"
        for path in (disposable_root, disposable_custody):
            path.mkdir(mode=0o700)
        info = disposable_root.stat()
        identity = {"path": str(disposable_root), "device": info.st_dev, "inode": info.st_ino,
                    "ownerUid": info.st_uid, "groupGid": info.st_gid, "mode": "0700"}
        disposable_contract = roots["evidence"] / "disposable-contract.private.json"
        disposable_lifecycle = roots["evidence"] / "disposable-lifecycle.private.json"
        export = roots["evidence"] / "export-receipt.private.json"
        private(disposable_contract, {
            "schemaVersion": 1, "generationId": case.candidate, "targetCommit": case.target,
            "disposableRoot": str(disposable_root), "custodyRoot": str(disposable_custody),
        })
        private(export, {
            "schemaVersion": 1, "kind": "DISPOSABLE_BUILDER_EXPORT", "outcome": "SUCCESS",
            "generationId": case.candidate, "contractSha256": sha(disposable_contract),
            "artifacts": [{"name": name, **binding(path)} for name, path in (
                ("package", package), ("manifest", fixture.manifest), ("index", fixture.index),
                ("generation-contract", copied["generation-contract"]),
                ("generation-lifecycle", copied["generation-lifecycle"]))],
        })
        private(disposable_lifecycle, {
            "schemaVersion": 1, "generationId": case.candidate, "targetCommit": case.target,
            "contractSha256": sha(disposable_contract), "exportReceiptSha256": sha(export),
            "state": "EXPORTED", "event": "AUTHORITY_EXPORTED", "rootIdentity": identity,
        })
        for key in ("intent", "authorization", "receipt", "journal"):
            handoff_value.pop(key)
        handoff_value.update(schemaVersion=3, disposableContract=binding(disposable_contract),
                             disposableLifecycle=binding(disposable_lifecycle),
                             exportReceipt=binding(export), retentionDebt={
                                 "state": "PENDING_RETENTION_DEBT", "generationId": case.candidate,
                                 "targetCommit": case.target, "disposableRoot": str(disposable_root),
                                 "rootIdentity": identity, "custodyRoot": str(disposable_custody),
                                 "retainedBytes": 0, "retainedInodes": 1,
                                 "preservedPaths": [str(disposable_root)],
                             })
    private(predecessor_handoff, handoff_value)
    handoff = predecessor_handoff
    if durable_request is not None:
        durable_copy = roots["evidence"] / "durable-persistence.private.json"
        shutil.copyfile(durable_request, durable_copy)
        durable_copy.chmod(0o600)
        handoff = roots["evidence"] / "handoff.private.json"
        private(handoff, {
            "schemaVersion": 4,
            "kind": "CONVERTA_EXTERNAL_HANDOFF_DURABLE_PERSISTENCE_V1",
            "predecessorHandoff": binding(predecessor_handoff),
            "durablePersistenceAdmission": binding(durable_copy),
            "candidateIdentity": {"generationId": case.candidate,
                                  "targetCommit": case.target},
        })

    control = local / "control"
    control.mkdir(mode=0o700)
    for name in ("generation-retirement.py", "preparation_artifact_lifecycle.py",
                 "operational_state_contract.py", "converta-release.py",
                 "converta-deploy.py",
                 "fixed-current-finalization-continuation.py",
                 "fixed-current-finalize-request-materialize.py"):
        shutil.copyfile(ROOT / "scripts" / name, control / name)
        (control / name).chmod(0o600)
    if baseline:
        for name in ("generation-retirement.py", "converta-release.py", "operational_state_contract.py"):
            (control / name).write_bytes(baseline_blob(name))
    for label, path in {
            "builder-outputs": fixture.output_root,
            "local-outputs": roots["outputs"],
    }.items():
        current = path.parent
        while True:
            info = current.lstat()
            mode = stat.S_IMODE(info.st_mode)
            if (current.is_symlink() or not current.is_dir() or
                    (mode & 0o022 and not mode & stat.S_ISVTX)):
                raise AssertionError(f"unsafe_fixture_ancestor:{label}:{current}:{mode:04o}")
            if current == current.parent:
                break
            current = current.parent
    materialized = run([
        sys.executable, "-B", str(control / "generation-retirement.py"),
        "materialize-external-retirement", "--handoff", str(handoff),
        "--handoff-sha256", sha(handoff), "--root-policy", str(local_policy),
        "--root-policy-sha256", sha(local_policy)], os.environ.copy())
    projection = json.loads(materialized.stdout)
    projected_contract = Path(projection["contract"])
    projected_lifecycle = Path(projection["lifecycle"])
    review = projected_contract.parent / "generation-review.private.json"

    operational = roots["evidence"] / "operational.private.json"
    graph = roots["evidence"] / "graph.private.json"
    graph_value = {"activeReleases": [case.rollback],
                   "rollbackReleases": [case.rollback],
                   "transitiveReturnReleases": [],
                   "candidateReleases": [case.candidate],
                   "installedVerifiedReleases": [case.rollback, case.candidate],
                   "supersededCandidates": []}
    private(graph, graph_value)
    retirement_pm2_rows = case.host.pm2_rows(case.pm2)
    private(operational, {
        "schemaVersion": 2, "generationId": case.candidate,
        "releaseId": case.candidate, "targetCommit": case.target,
        "gitRepository": str(roots["repository"]),
        "canonicalRoots": {
            "repository": str(roots["repository"]),
            "worktrees": str(roots["worktrees"]), "outputs": str(roots["outputs"]),
            "releases": str(case.releases), "staging": str(roots["staging"]),
            "evidence": [str(roots["evidence"]), str(fixture.root)],
        },
        "currentPaths": [str(fixture.current.resolve())],
        "pm2LivePaths": [], "pm2DumpPaths": [], "dependencies": [],
        "controlPlaneArtifacts": [{**binding(control / "generation-retirement.py"),
                                   "copied": True}],
        **graph_value, "deploymentState": {"state": "PENDING"},
        "observations": {
            "currentLinks": [{"path": str(fixture.current),
                              "target": str(fixture.current.resolve())}],
            "pm2": {**binding(case.pm2), "fingerprintSha256":
                    TEST.generation_fixture.MODULE._pm2_fingerprint(
                        retirement_pm2_rows)},
            "dump": binding(case.dump), "releaseGraph": binding(graph),
        },
    })
    intent = roots["evidence"] / "intent.private.json"
    commands_output = roots["evidence"] / "commands.private.txt"
    case.lock.write_bytes(b"")
    case.lock.chmod(0o600)
    prepared = run([
        sys.executable, "-B", str(control / "generation-retirement.py"), "prepare",
        "--contract", str(projected_contract), "--contract-sha256", sha(projected_contract),
        "--lifecycle", str(projected_lifecycle), "--lifecycle-sha256", sha(projected_lifecycle),
        "--operational-state", str(operational), "--operational-state-sha256", sha(operational),
        "--root-policy", str(local_policy), "--root-policy-sha256", sha(local_policy),
        "--deployment-lock", str(case.lock), "--intent-output", str(intent),
        "--commands-output", str(commands_output), "--review-output", str(review),
        "--reviewer", "fixture-owner", "--reason", "external fixed-current fixture"],
        environment)
    assert json.loads(prepared.stdout)["commandCount"] == 0
    case.lock.unlink()
    authorization = roots["evidence"] / "authorization.private.json"
    private(authorization, {"schemaVersion": 1, "authorizationId": "external-once",
                            "decision": "AUTHORIZE_ONCE", "intentSha256": sha(intent),
                            "approvedPaths": [], "owner": "fixture-owner"})
    receipt_parent = roots["evidence"] / "execution"
    receipt_parent.mkdir(mode=0o700)
    case.retirement = dataclasses.replace(
        case.retirement, tool=control / "generation-retirement.py",
        tool_sha256=sha(control / "generation-retirement.py"),
        intent=intent, intent_sha256=sha(intent), authorization=authorization,
        authorization_sha256=sha(authorization), operational_state=operational,
        operational_state_sha256=sha(operational), root_policy=local_policy,
        root_policy_sha256=sha(local_policy), receipt_root=receipt_parent / "receipt",
        review_output=review)
    case.generation_contract = projected_contract
    case.inputs = dataclasses.replace(case.inputs, retirement=case.retirement)
    return fixture


def bind_opt(case, node: Path) -> None:
    # GitHub-hosted runners install Node below /opt/hostedtoolcache.  Preserve
    # that already-resolved runtime inside this mount namespace before the
    # isolated /opt hides the runner's host tree.
    node_under_opt = node.is_relative_to(Path("/opt"))
    node_staging = Path(f"/tmp/re7-normal-finalize-node-{os.getpid()}")
    if node_under_opt:
        node_staging.mkdir(mode=0o700)
        subprocess.run(["mount", "--bind", str(node.parent), str(node_staging)], check=True)
    subprocess.run(["mount", "-t", "tmpfs", "tmpfs", "/opt"], check=True)
    if node_under_opt:
        node.parent.mkdir(parents=True, mode=0o755)
        subprocess.run(["mount", "--bind", str(node_staging), str(node.parent)], check=True)
    base = Path("/opt/re7online")
    releases = base / "releases"
    current = base / "current"
    backups = base / "backups/converta-persistent"
    for path in (releases, current, backups):
        path.mkdir(parents=True, mode=0o700)
    subprocess.run(["mount", "--bind", str(case.releases), str(releases)], check=True)
    case.releases = releases
    case.current = current
    case.stable = {component: current / component for component in TEST.deploy.COMPONENTS}
    for component in TEST.deploy.COMPONENTS:
        case.stable[component].symlink_to(
            releases / case.rollback / TEST.deploy.RUNTIME_DIR[component])
    case.lock = backups / "deploy.lock"
    case.retirement = dataclasses.replace(case.retirement, deployment_lock=case.lock)
    case.inputs = dataclasses.replace(case.inputs, retirement=case.retirement)


def bind_fixture_deploy_identity(case) -> None:
    # The production-shaped lock must use the real deploy:deploy check even in
    # this fixture; define that identity only inside this mount namespace.
    uid = int(os.environ.get("SUDO_UID", os.getuid()))
    gid = int(os.environ.get("SUDO_GID", os.getgid()))
    for name, entry in (("passwd", f"deploy:x:{uid}:{gid}:fixture:/home/deploy:/bin/false"),
                        ("group", f"deploy:x:{gid}:")):
        destination = Path("/etc") / name
        local = case.base / ("fixture-" + name)
        rows = destination.read_text().splitlines()
        local.write_text("\n".join(
            [row for row in rows if not row.startswith("deploy:")] + [entry, ""]))
        subprocess.run(["mount", "--bind", str(local), str(destination)], check=True)


class _PublicHealthProxy(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 - stdlib handler contract
        api = self.path == "/agent-api/health"
        connection = http.client.HTTPConnection(
            "127.0.0.1", 3001 if api else 3000, timeout=10)
        try:
            connection.request("GET", "/health" if api else self.path)
            response = connection.getresponse()
            payload = response.read()
            self.send_response(response.status)
            self.send_header("Content-Type", response.getheader("Content-Type", "text/plain"))
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        finally:
            connection.close()

    def log_message(self, _format: str, *_args: object) -> None:
        return


def start_public_health_proxy(case) -> tuple[http.server.ThreadingHTTPServer, Path]:
    subprocess.run(["ip", "link", "set", "lo", "up"], check=True)
    certificate = case.base / "health-proxy.crt"
    private_key = case.base / "health-proxy.key"
    subprocess.run([
        "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
        "-keyout", str(private_key), "-out", str(certificate), "-days", "1",
        "-subj", "/CN=converta.re7online.com",
        "-addext", "subjectAltName=DNS:converta.re7online.com",
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    hosts = case.base / "hosts"
    hosts.write_bytes(Path("/etc/hosts").read_bytes() + b"\n127.0.0.1 converta.re7online.com\n")
    subprocess.run(["mount", "--bind", str(hosts), "/etc/hosts"], check=True)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 443), _PublicHealthProxy)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certificate, private_key)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, certificate


def drop_to_invoking_user(case) -> None:
    uid_raw = os.environ.get("SUDO_UID")
    gid_raw = os.environ.get("SUDO_GID")
    if os.geteuid() != 0 or uid_raw is None or gid_raw is None:
        return
    uid, gid = int(uid_raw), int(gid_raw)
    subprocess.run(["chown", "-R", f"{uid}:{gid}", str(case.base),
                    "/opt/re7online"], check=True)
    os.setgroups([])
    os.setgid(gid)
    os.setuid(uid)


def install_live_next_image_cache(case) -> list[Path]:
    """Create the legitimate post-activation cache shape consumed by V2/V3."""
    release = case.releases / case.candidate
    for name in ("index.sha256", "manifest.json"):
        (release / name).chmod(0o644)
    cache = release / "frontend-runtime/.next/cache"
    images = cache / "images"
    key = images / "RuntimeCacheAfterActivation95FD1234567890"
    key.mkdir(parents=True)
    for directory in (cache, images, key):
        directory.chmod(0o755)
    leaf = key / "14400.runtime-cache-after-activation-95fd.webp"
    leaf.write_bytes(b"runtime-cache-created-after-activation")
    leaf.chmod(0o644)
    return [cache, images, key, leaf]


def commit_successor_control_plane(
        source: Path, label: str, *, preserve_driver: bool = False,
) -> tuple[str, Path, Path, Path]:
    scripts = source / "scripts"
    driver = scripts / "converta-deploy.py"
    wrapper = scripts / "fixed-current-finalization-continuation.py"
    materializer = scripts / "fixed-current-finalize-request-materialize.py"
    changed = (wrapper, materializer) if preserve_driver else (
        driver, wrapper, materializer)
    for path in changed:
        path.write_text(path.read_text() + f"\n# isolated successor: {label}\n")
        path.chmod(0o600)
    if preserve_driver:
        driver.chmod(0o600)
    subprocess.run(["git", "-C", str(source), "add", "scripts"], check=True)
    subprocess.run(["git", "-C", str(source), "commit", "-qm", label], check=True)
    head = subprocess.check_output(
        ["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
    assert not subprocess.check_output(
        ["git", "-C", str(source), "status", "--porcelain=v1",
         "--untracked-files=all"]), "successor_checkout_dirty"
    return head, driver, wrapper, materializer


def commit_external_retirement_successor_control_plane(
        source: Path, label: str) -> tuple[str, Path, Path, Path, Path]:
    scripts = source / "scripts"
    retirement = scripts / "generation-retirement.py"
    for name in ("generation-retirement.py", "preparation_artifact_lifecycle.py",
                 "operational_state_contract.py", "converta-release.py"):
        shutil.copyfile(ROOT / "scripts" / name, scripts / name)
        (scripts / name).chmod(0o600)
    shutil.copyfile(
        ROOT / "scripts/durable-runtime-persistence-gate.py",
        scripts / "durable-runtime-persistence-gate.py")
    (scripts / "durable-runtime-persistence-gate.py").chmod(0o600)
    head, driver, wrapper, materializer = commit_successor_control_plane(source, label)
    assert sha(retirement) == sha(ROOT / "scripts/generation-retirement.py")
    return head, driver, wrapper, materializer, retirement


def normal_materialization_request(case, custody: Path, wrapper: Path,
                                   wrapper_head: str) -> tuple[Path, Path]:
    request = custody / "materialize-normal.private.json"
    output = custody / "finalize-normal.private.json"
    journal = case.transaction / "transaction.v1.private.json"
    acceptance = case.transaction / "acceptance.private.txt"
    private(request, {
        "schemaVersion": 1,
        "action": "materialize_fixed_current_finalize_request",
        "transactionRoot": str(case.transaction),
        "transactionJournal": str(journal),
        "transactionJournalSha256": sha(journal),
        "acceptance": str(acceptance), "acceptanceSha256": sha(acceptance),
        "lockPath": str(case.lock), "lockSha256": sha(case.lock),
        "wrapper": str(wrapper), "wrapperSha256": sha(wrapper),
        "wrapperControlPlane": wrapper_head,
        "finalizeRequestOutput": str(output), "optionalAuthorities": {},
    })
    return request, output


def assert_terminal(case, retirement_fixture, wrapper: Path, output: Path,
                    environment: dict[str, str], completed: subprocess.CompletedProcess[str],
                    scenario: str) -> dict[str, object]:
    journal = case.transaction / "transaction.v1.private.json"
    terminal = json.loads(journal.read_text())
    marker = case.releases / case.candidate / "DEPLOYED"
    if completed.returncode != 0:
        request_value = json.loads(output.read_text())
        evidence = request_value.get("evidenceOutputs") or {
            name: str(case.transaction /
                      f"fixed-current-finalize-continuation.{name}.private.txt")
            for name in ("stdout", "stderr", "exit")
        }
        detail = {name: Path(path).read_text() if Path(path).is_file() else None
                  for name, path in evidence.items()}
        raise AssertionError(f"{completed.stderr.strip()}:{detail}")
    expected = ("DEPLOYED_RETENTION_INCOMPLETE" if
                scenario in {"NORMAL_V2_THREE_COMPONENT_COMBINED_OVERLAYS_PASS",
                             "NORMAL_V2_TWO_COMPONENT_COMBINED_OVERLAYS_PASS"}
                else "DEPLOYED_SANITIZED")
    assert terminal["state"] == expected, terminal
    assert terminal["saveCount"] == 1
    assert marker.is_file() and not case.lock.exists()
    retirement_journal = case.retirement.receipt_root / "command-results.private.jsonl"
    retirement_receipt = case.retirement.receipt_root / "execution-receipt.private.json"
    assert retirement_journal.is_file() and retirement_receipt.is_file(), terminal["generationRetirement"]
    assert case.retirement.review_output.is_file()
    assert json.loads(case.retirement.intent.read_text())["commands"] == []
    receipt = json.loads(retirement_receipt.read_text())
    assert receipt["attemptedCommands"] == receipt["completedCommands"] == 0
    assert receipt["removedPaths"] == []
    if expected == "DEPLOYED_RETENTION_INCOMPLETE":
        debt = receipt["externalRetentionDebt"]
        assert Path(debt["disposableRoot"]).is_dir()
        assert not receipt["remainingDerivedPaths"]
    dump_before_replay = sha(case.dump)
    replay = run([
        sys.executable, "-B", str(wrapper), "--request", str(output),
        "--request-sha256", sha(output)], environment, check=False)
    assert replay.returncode != 0, "finalize_replay_not_denied"
    assert sha(case.dump) == dump_before_replay
    assert json.loads(journal.read_text())["saveCount"] == 1
    return {
        "result": scenario, "requestSha256": sha(output),
        "journalSha256": sha(journal), "terminalState": terminal["state"],
        "saveCount": terminal["saveCount"], "dumpSha256": dump_before_replay,
        "markerSha256": sha(marker), "retirementTool": str(case.retirement.tool),
        "retirementToolSha256": sha(case.retirement.tool),
        "retirementContractSha256": sha(case.generation_contract),
        "retirementIntentSha256": sha(case.retirement.intent),
        "retirementAuthorizationSha256": sha(case.retirement.authorization),
        "retirementJournalSha256": sha(retirement_journal),
        "retirementReceiptSha256": sha(retirement_receipt),
        "retirementReviewSha256": sha(case.retirement.review_output),
        "lockAbsent": True, "replayDenied": True,
        "wrapperStdout": completed.stdout.strip(),
    }


def prove_combined_verifier_negatives(case, environment):
    root = case.releases / case.candidate
    intent = json.loads(case.retirement.intent.read_text())
    handoff = json.loads(Path(intent["externalHandoff"]["path"]).read_text())
    predecessor = json.loads(Path(handoff["predecessorHandoff"]["path"]).read_text())
    durable = handoff["durablePersistenceAdmission"]
    contract = predecessor["contract"]
    verifier = case.retirement.tool.with_name("converta-release.py")
    marker = root / "DEPLOYED"
    core = [sys.executable, "-B", str(verifier), "verify", "--release-root", str(root),
            "--target", case.target, "--release-id", case.candidate,
            "--components", ",".join(case.inputs.components),
            "--deployed-marker-sha256", sha(marker),
            "--runtime-cache-policy", "NEXT_IMAGE_CACHE_V1",
            "--durable-persistence-request", durable["path"],
            "--durable-persistence-request-sha256", durable["sha256"]]
    bindings = ["--artifact-contract", contract["path"],
                "--artifact-contract-sha256", contract["sha256"]]
    positive = json.loads(run([*core, *bindings], environment).stdout)
    assert sha(verifier) == predecessor["canonicalVerifierSha256"]
    assert positive["privateDataOverlay"]["classification"] == "PRIVATE_DATA_NEVER_RETIRE"
    assert positive["runtimeCacheOverlay"]["policy"] == "NEXT_IMAGE_CACHE_V1"
    assert run(core, environment, check=False).returncode == 2
    divergent = run([*core, *bindings[:-1], "f" * 64], environment, check=False)
    assert divergent.returncode == 2 and "private_data_contract_identity" in divergent.stderr
    leaves = [
        (root / "frontend-runtime/.next/cache/images/unauthorized.bin", "runtime_cache_file"),
        (root / "frontend-runtime/.next/cache/outside-images.bin", "forbidden_release_entry"),
        (root / "api-runtime/outside-private-data.bin", "release_index_inventory"),
    ]
    for path, predicate in leaves:
        path.write_bytes(b"outside authorized overlay inventory")
        path.chmod(0o644)
        try:
            denied = run([*core, *bindings], environment, check=False)
            assert denied.returncode == 2 and predicate in denied.stderr, denied
        finally:
            path.unlink()
    proven = ["missing_artifact_contract", "wrong_artifact_contract_sha",
              "invalid_image_cache_entry", "cache_sibling_outside_overlay", "immutable_index_drift"]
    if case.inputs.components == TEST.deploy.COMPONENTS:
        def denied(args, predicate):
            result = run(args, environment, check=False)
            assert result.returncode == 2 and predicate in result.stderr, result
            proven.append(predicate)

        gate_index = core.index("--durable-persistence-request")
        denied([*core[:gate_index], *bindings], "legacy_overlay_conflict")
        wrong_components = core.copy()
        wrong_components[core.index("--components") + 1] = "api,frontend,worker"
        denied([*wrong_components, *bindings], "release_root_inventory")

        gate = case.base / "wrong-generation-gate.private.json"
        value = json.loads(Path(durable["path"]).read_text())
        value["candidateIdentity"]["generationId"] = "wrong-generation"
        private(gate, value)
        wrong_gate = core[:gate_index] + [
            "--durable-persistence-request", str(gate),
            "--durable-persistence-request-sha256", sha(gate)]
        denied([*wrong_gate, *bindings], "durable_persistence_request_schema")

        retirement = TEST.generation_fixture.MODULE
        try:
            retirement._run_legacy_verifier(
                {"canonicalVerifierSha256": hashlib.sha256(
                    baseline_blob("converta-release.py")).hexdigest()},
                ["--release-root", str(root)], "combined_verifier_binding",
                components=case.inputs.components)
        except retirement.Denied as error:
            assert str(error) == "legacy_verifier_identity", error
            proven.append(str(error))
        else:
            raise AssertionError("historical_verifier_binding_must_be_denied")

        marker_raw = marker.read_bytes()
        try:
            value = json.loads(marker_raw)
            value["components"] = ["frontend"]
            private(marker, value)
            wrong_marker = core.copy()
            wrong_marker[core.index("--deployed-marker-sha256") + 1] = sha(marker)
            denied([*wrong_marker, *bindings], "combined_overlay_marker_binding")

            # frontend-only-activation.sh also omits components, but does not
            # bind a control plane in its marker.
            legacy_marker = {key: value[key] for key in
                             ("target", "release", "dumpSha256", "accepted")}
            legacy_marker.update(state="DEPLOYED", saveCount=1,
                                 acceptanceSha256=sha(case.transaction / "acceptance.private.txt"))
            private(marker, legacy_marker)
            wrong_marker[core.index("--deployed-marker-sha256") + 1] = sha(marker)
            denied([*wrong_marker, *bindings], "combined_overlay_marker_binding")
            proven[-1] = "frontend_only_marker_denied"
        finally:
            marker.write_bytes(marker_raw)

        overlay = root / "api-runtime/.data"
        mode = stat.S_IMODE(overlay.stat().st_mode)
        try:
            overlay.chmod(0o777)
            denied([*core, *bindings], "private_data_overlay_identity")
        finally:
            overlay.chmod(mode)
    return proven


def prove_combined_post_terminal(case, source, custody, prior, completed, environment,
                                 uncertain):
    journal = case.transaction / "transaction.v1.private.json"
    terminal = json.loads(journal.read_text())
    assert completed.returncode == 0, completed
    assert terminal["state"] == "DEPLOYED_RETENTION_INCOMPLETE", terminal
    assert terminal["saveCount"] == 1 and not case.lock.exists(), terminal
    assert not case.retirement.receipt_root.exists()
    assert terminal["generationRetirement"]["failurePredicate"].endswith(
        "RELEASE_DENY:legacy_overlay_conflict"), terminal
    release = case.releases / case.candidate
    private_state = release / "api-runtime/.data/baileys-auth-state.private.json"
    images = release / "frontend-runtime/.next/cache/images"
    preserved = {path: sha(path) for path in (
        journal, case.dump, release / "DEPLOYED", private_state,
        *sorted(path for path in images.rglob("*") if path.is_file()))}

    successor_source = case.base / "fixed-current-post-terminal-successor"
    subprocess.run(["git", "-C", str(source), "worktree", "add", "--detach",
                    str(successor_source), "HEAD"], check=True, capture_output=True)
    resolver = successor_source / "scripts/frontend-finalization-continuation.py"
    shutil.copyfile(ROOT / "scripts/frontend-finalization-continuation.py", resolver)
    resolver.chmod(0o600)
    successor, _, _, producer, tool = commit_external_retirement_successor_control_plane(
        successor_source, "fixed-current post-terminal retirement successor")
    tree = subprocess.check_output(
        ["git", "-C", str(successor_source), "rev-parse", "HEAD^{tree}"], text=True).strip()
    authority = {
        "terminalJournal": {"path": str(journal), "sha256": sha(journal)},
        "priorRequest": {"path": str(prior), "sha256": sha(prior)},
        "successorCommit": successor, "successorTree": tree,
        "retirementTool": {"path": str(tool), "sha256": sha(tool)},
        "verifierSha256": sha(tool.with_name("converta-release.py")),
    }
    materialization = custody / "materialize-fixed-current-resolution.private.json"
    output = custody / "fixed-current-resolution.private.json"
    private(materialization, {
        "schemaVersion": 1, "action": "materialize_fixed_current_post_terminal_retirement",
        "authority": authority, "finalizeRequestOutput": str(output),
    })
    env = {**environment, "RE7_ISOLATED_TEST_CURRENT_LOCK_IDS": "1"}
    producer_argv = [sys.executable, "-B", str(producer), "--request",
                     str(materialization), "--request-sha256"]
    original_tool = tool.read_bytes()
    canary = custody / "untrusted-tool-executed"
    # Match the tampered bytes in both SHA-bound inputs, leaving the Git blob intact.
    tool.write_bytes(original_tool + (
        f"\nfrom pathlib import Path as _CanaryPath\n"
        f"_CanaryPath({str(canary)!r}).touch()\n").encode())
    try:
        forged_authority = {**authority, "retirementTool": {
            "path": str(tool), "sha256": sha(tool)}}
        forged_materialization = custody / "forged-materialization.private.json"
        private(forged_materialization, {
            **json.loads(materialization.read_text()), "authority": forged_authority})
        denied_producer = run([*producer_argv[:-2], str(forged_materialization),
                               "--request-sha256", sha(forged_materialization)], env, check=False)
        assert denied_producer.returncode == 2 and "post_terminal_successor_git" in denied_producer.stderr, denied_producer
        assert not canary.exists() and not output.exists()

        forged_request = custody / "forged-resolution.private.json"
        private(forged_request, {
            "schemaVersion": 5, "action": "resolve_fixed_current_post_terminal_retirement",
            "authority": forged_authority, "retirementTool": str(tool),
            "retirementToolSha256": sha(tool)})
        forged_auth = custody / "forged-resolution-auth.private.json"
        private(forged_auth, {"schemaVersion": 1, "decision": "AUTHORIZE_ONCE",
                              "requestSha256": sha(forged_request), "owner": "fixture-owner"})
        denied_resolver = run([
            sys.executable, "-B", str(resolver), "--request", str(forged_request),
            "--request-sha256", sha(forged_request), "--resolution-authorization",
            str(forged_auth), "--resolution-authorization-sha256", sha(forged_auth),
        ], env, check=False)
        assert denied_resolver.returncode == 2 and "post_terminal_successor_git" in denied_resolver.stderr, denied_resolver
        assert not canary.exists() and not case.lock.exists()
    finally:
        tool.write_bytes(original_tool)
    materialized = run([*producer_argv, sha(materialization)], env)
    request = json.loads(output.read_text())
    assert json.loads(materialized.stdout)["sha256"] == sha(output)
    authorization = custody / "resolution-authorization.private.json"
    private(authorization, {"schemaVersion": 1, "decision": "AUTHORIZE_ONCE",
                            "requestSha256": sha(output), "owner": "fixture-owner"})
    argv = [sys.executable, "-B", str(resolver), "--request", str(output),
            "--request-sha256", sha(output)]
    bound = [*argv, "--resolution-authorization", str(authorization),
             "--resolution-authorization-sha256", sha(authorization)]
    missing = run(argv, env, check=False)
    assert missing.returncode == 2 and "authorization" in missing.stderr, missing
    wrong = run([*bound[:-1], "f" * 64], env, check=False)
    assert wrong.returncode == 2 and "fixed_current_authority_sha256" in wrong.stderr, wrong
    assert not case.lock.exists() and not Path(request["attemptOutput"]).exists()
    crossed = custody / "crossed-request.private.json"
    private(crossed, {**request, "receiptRoot": str(custody / "unbound-receipt")})
    crossed_auth = custody / "crossed-authorization.private.json"
    private(crossed_auth, {"schemaVersion": 1, "decision": "AUTHORIZE_ONCE",
                           "requestSha256": sha(crossed), "owner": "fixture-owner"})
    crossed_args = [*bound[:3], "--request", str(crossed), "--request-sha256", sha(crossed),
                    "--resolution-authorization", str(crossed_auth),
                    "--resolution-authorization-sha256", sha(crossed_auth)]
    denied_cross = run(crossed_args, env, check=False)
    assert denied_cross.returncode == 2 and "post_terminal_request_binding" in denied_cross.stderr, denied_cross
    private(case.lock, {"fixture": "competing lock"})
    with case.lock.open("rb") as occupied:
        fcntl.flock(occupied, fcntl.LOCK_EX | fcntl.LOCK_NB)
        concurrent = run(bound, env, check=False)
        assert concurrent.returncode == 2 and "initial_state_not_empty" in concurrent.stderr, concurrent
    assert not Path(request["attemptOutput"]).exists()
    case.lock.unlink()

    if uncertain:
        interrupted = run(bound, {**env, "RE7_TEST_FAIL_AFTER_POST_TERMINAL_EXECUTION_AUTHORITY": "1"},
                          check=False)
        assert interrupted.returncode == 2 and "isolated_failure_after_retirement_execution_authority" in interrupted.stderr, interrupted
        denied = run(bound, env, check=False)
        assert denied.returncode == 2 and "retirement_execution_outcome_uncertain" in denied.stderr, denied
        assert Path(request["executionOutput"]).is_file()
        assert not Path(request["receiptRoot"]).exists()
    else:
        resolved = run(bound, env, check=False)
        assert resolved.returncode == 0, (
            resolved, (case.transaction / "post-terminal-retirement-successor.stderr.private.txt").read_text()
            if (case.transaction / "post-terminal-retirement-successor.stderr.private.txt").exists() else "")
        receipt_path = Path(request["receiptRoot"]) / "execution-receipt.private.json"
        receipt = json.loads(receipt_path.read_text())
        resolution = json.loads(Path(request["resolutionReceiptOutput"]).read_text())
        assert resolution["retirementReceiptSha256"] == sha(receipt_path)
        assert receipt["attemptedCommands"] == receipt["completedCommands"] == 0
        assert receipt["removedPaths"] == [] and not case.lock.exists()
        assert not case.retirement.receipt_root.exists()
        replay = run(bound, env, check=False)
        assert replay.returncode == 2 and "already_completed" in replay.stderr, replay
    assert {path: sha(path) for path in preserved} == preserved
    return {
        "result": ("FIXED_CURRENT_POST_TERMINAL_UNCERTAIN_DENIAL_PASS" if uncertain else
                   "FIXED_CURRENT_POST_TERMINAL_COMBINED_OVERLAYS_PASS"),
        "initialDenial": terminal["generationRetirement"]["failurePredicate"],
        "journalSha256": sha(journal), "saveCount": terminal["saveCount"],
        "requestSha256": sha(output), "historicalEvidencePreserved": True,
        "authorizationAndConcurrentLockDenied": True,
        "tamperedToolDeniedBeforeExecution": True,
    }


def main_inside(pm2: Path, node: Path, scenario: str) -> None:
    case = TEST.DeployFixture(methodName="runTest")
    case.setUp()
    home = case.base / "home"
    pm2_home = home / ".pm2"
    (home / ".npm-global/bin").mkdir(parents=True, mode=0o700)
    pm2_home.mkdir(mode=0o700)
    (home / ".npm-global/bin/pm2").symlink_to(pm2)
    environment = dict(os.environ, HOME=str(home), PM2_HOME=str(pm2_home),
                       PATH=str(node.parent) + os.pathsep + os.environ.get("PATH", ""),
                       PYTHONDONTWRITEBYTECODE="1")
    host = REAL.RealPm2Host(environment)
    public_health_proxy: http.server.ThreadingHTTPServer | None = None
    retirement_fixture = None
    try:
        bind_opt(case, node)
        if scenario.startswith("post-terminal-v2-3of3-overlays"):
            bind_fixture_deploy_identity(case)
        public_health_proxy, certificate = start_public_health_proxy(case)
        environment["SSL_CERT_FILE"] = str(certificate)
        environment["NO_PROXY"] = "127.0.0.1,localhost,converta.re7online.com"
        environment["no_proxy"] = environment["NO_PROXY"]
        host.environment["SSL_CERT_FILE"] = str(certificate)
        host.environment["NO_PROXY"] = environment["NO_PROXY"]
        host.environment["no_proxy"] = environment["NO_PROXY"]
        drop_to_invoking_user(case)
        partial_combined = scenario == "normal-v2-2of2-overlays"
        two_component = partial_combined or scenario in {
            "normal-v2-2of2", "recovery-external-retirement"}
        private_data_scenarios = {
            "recovery-private-data-retirement",
            "recovery-private-data-retirement-p0",
        }
        api_worker_private_data = scenario in private_data_scenarios
        historic_failure = scenario.startswith("post-terminal-v2-3of3-overlays")
        integral_combined = scenario == "normal-v2-3of3-overlays" or historic_failure
        combined = partial_combined or integral_combined
        p0_worker_restart = scenario == "recovery-private-data-retirement-p0"
        if two_component:
            REAL.prepare_real_api_frontend_fixture(case, node)
            restrict_candidate_to_api_frontend(case, canonical_package=partial_combined)
        else:
            REAL.prepare_real_driver_fixture(case, node)
            if api_worker_private_data:
                case.inputs = dataclasses.replace(
                    case.inputs, components=TEST.deploy.API_WORKER_COMPONENTS)
                case.driver = case._driver()
        if integral_combined or api_worker_private_data:
            candidate_root = case.releases / case.candidate
            candidate_root.chmod(0o755)
            for directory in (path for path in candidate_root.rglob("*") if path.is_dir()):
                directory.chmod(0o755)
            manifest_path = candidate_root / "manifest.json"
            index_path = candidate_root / "index.sha256"
            manifest_path.chmod(0o644); index_path.chmod(0o644)
            TEST.put(index_path, TEST.release_index(candidate_root), 0o444)
            TEST.put(manifest_path, {
                "schemaVersion": 1,
                "producer": {"name": "converta-release.py", "formatVersion": 1},
                "releaseId": case.candidate, "targetCommit": case.target,
                "components": ["api", "frontend", "worker"],
                "sourceDateEpoch": 1234567890,
                "builtAt": "2009-02-13T23:31:30Z",
                "toolchain": {"node": "v20.20.0", "npm": "10.8.2"},
                "runtimes": {
                    "api": {"entrypoint": "api-runtime/dist/index.js",
                            "entrySha256": sha(
                                candidate_root / "api-runtime/dist/index.js")},
                    "frontend": {"buildId": (candidate_root /
                        "frontend-runtime/.next/BUILD_ID").read_text().strip()},
                    "worker": {"entrypoint":
                        "worker-runtime/dist/whatsapp-web-worker/src/index.js",
                        "entrySha256": sha(candidate_root /
                            "worker-runtime/dist/whatsapp-web-worker/src/index.js")},
                },
                "indexSha256": sha(index_path),
                "reproducibility": {"deterministic": True,
                                    "nonReproducibleFields": []},
            }, 0o444)
        if integral_combined:
            rollback_root = case.releases / case.rollback
            rollback_manifest = rollback_root / "manifest.json"
            value = json.loads(rollback_manifest.read_text())
            value.update(releaseId=case.rollback, targetCommit="c" * 40)
            rollback_manifest.chmod(0o644)
            TEST.put(rollback_manifest, value, 0o444)
            durable_request = case.enable_read_state_cutover()
            durable_admission = case.bind_compiled_temporal_authority(durable_request)
            runtime = json.loads(case.runtime_manifest.read_text())
            runtime["predecessorReleases"] = runtime["rollbackReleases"]
            for role, release in (("candidate", case.candidate), ("rollback", case.rollback)):
                worker = runtime["workerPm2"][role]
                definition = Path(worker["sourceArtifact"])
                value = json.loads(definition.read_text())
                worker_root = case.releases / release
                value["releaseIdentity"].update(
                    releaseManifestSha256=sha(worker_root / "manifest.json"),
                    componentTreeSha256=sha(worker_root / "index.sha256"))
                private(definition, value)
                worker["sourceSha256"] = sha(definition)
            private(case.runtime_manifest, runtime)
            case.inputs = dataclasses.replace(
                case.inputs, runtime_manifest_sha256=sha(case.runtime_manifest))
        elif two_component:
            durable_request = case.enable_read_state_cutover()
            durable_admission = case.bind_compiled_temporal_authority(durable_request)
            runtime_value = json.loads(case.runtime_manifest.read_text())
            runtime_value["schemaVersion"] = 5
            TEST.put(case.runtime_manifest, runtime_value)
            case.inputs = dataclasses.replace(
                case.inputs, runtime_manifest_sha256=sha(case.runtime_manifest))
        else:
            durable_request = case.enable_durable_persistence()
            durable_admission = None
            if api_worker_private_data:
                runtime_value = json.loads(case.runtime_manifest.read_text())
                runtime_value["predecessorReleases"] = json.loads(json.dumps(
                    runtime_value["rollbackReleases"]))
                runtime_value["schemaVersion"] = 5
                TEST.put(case.runtime_manifest, runtime_value)
                case.inputs = dataclasses.replace(
                    case.inputs,
                    runtime_manifest_sha256=sha(case.runtime_manifest))
        prepared_host = case.host
        host.cutover_sealer = prepared_host.cutover_sealer
        host.cutover_seal_result = prepared_host.cutover_seal_result
        host.cutover_publications = prepared_host.cutover_publications
        host.cutover_result = prepared_host.cutover_result
        case.host = host
        case.pm2 = pm2
        if integral_combined:
            REAL.start_initial_processes(
                case, host, pm2, api_namespace="default", api_environment={
                    "TEMPLATE_MEDIA_ROOT": "/opt/re7online/content/template-campaign-media"})
            REAL.materialize_authenticated_api_pair(case, durable_request, pm2, pm2_home, node)
        else:
            REAL.start_initial_processes(case, host, pm2)
        retirement_fixture = (install_external_zero_action_retirement(
                                  case, (None if api_worker_private_data else
                                         durable_admission), environment,
                                  disposable=combined, baseline=historic_failure,
                                  install_package=partial_combined)
                              if two_component or api_worker_private_data or combined else
                              install_zero_action_retirement(case))
        if api_worker_private_data or integral_combined:
            operational_value = json.loads(
                case.retirement.operational_state.read_text())
            operational_value["immediateRollbackReleases"] = {
                component: case.rollback
                for component in ("api", "frontend", "worker")
            }
            operational_value["rollbackReleases"] = [case.rollback]
            operational_value["activeReleases"] = [case.rollback]
            private(case.retirement.operational_state, operational_value)
            case.retirement = dataclasses.replace(
                case.retirement,
                operational_state_sha256=sha(case.retirement.operational_state))
            case.inputs = dataclasses.replace(
                case.inputs, retirement=case.retirement)
        if scenario == "recovery-external-retirement" or api_worker_private_data:
            historical_control = ("ca636cc1186bfb467d169d307afb9c28a997c4d9"
                                  if api_worker_private_data else
                                  "4aeeaf6658232f95445f9f51bac2a450ee202b73")
            for name in ("generation-retirement.py", "operational_state_contract.py"):
                path = case.retirement.tool.with_name(name)
                path.write_bytes(subprocess.check_output(
                    ["git", "-C", str(ROOT), "show", f"{historical_control}:scripts/{name}"]))
                path.chmod(0o600)
            operational = json.loads(case.retirement.operational_state.read_text())
            controls = operational["controlPlaneArtifacts"]
            assert len(controls) == 1
            controls[0]["sha256"] = sha(case.retirement.tool)
            private(case.retirement.operational_state, operational)
            intent_value = json.loads(case.retirement.intent.read_text())
            intent_value["controlPlaneArtifacts"] = controls
            intent_value["operationalStateSha256"] = sha(
                case.retirement.operational_state)
            private(case.retirement.intent, intent_value)
            authorization_value = json.loads(case.retirement.authorization.read_text())
            authorization_value["intentSha256"] = sha(case.retirement.intent)
            private(case.retirement.authorization, authorization_value)
            case.retirement = dataclasses.replace(
                case.retirement, tool_sha256=sha(case.retirement.tool),
                intent_sha256=sha(case.retirement.intent),
                authorization_sha256=sha(case.retirement.authorization),
                operational_state_sha256=sha(case.retirement.operational_state))
            case.inputs = dataclasses.replace(case.inputs, retirement=case.retirement)
        if not two_component:
            operational = json.loads(case.retirement.operational_state.read_text())
            operational["observations"]["currentLinks"] = [
                {"path": str(path), "target": str(path.resolve())}
                for path in case.stable.values()
            ]
            TEST.put(case.retirement.operational_state, operational)
            case.retirement = dataclasses.replace(
                case.retirement,
                operational_state_sha256=sha(case.retirement.operational_state))
            case.inputs = dataclasses.replace(case.inputs, retirement=case.retirement)

        # Consume the real control plane and use it for the transaction from
        # preflight onward.  The final invocation itself is a subprocess.
        fixture_driver = case._consumed_driver()
        consumed_driver_class = fixture_driver.__class__.__mro__[1]
        driver = consumed_driver_class(
            fixture_driver.inputs, host=host, repo=fixture_driver.repo,
            releases=case.releases, stable=case.stable, lock=case.lock,
            dump=case.dump, pm2=pm2)
        # The acceptance request producer is a fixture helper, but it must read
        # the journal through the same consumed-driver instance that owns this
        # transaction.  Keeping the pre-consumption fixture driver here would
        # retain the runtime-manifest hash from before _consumed_driver().
        case.driver = driver
        if api_worker_private_data:
            debug_operational = json.loads(
                case.retirement.operational_state.read_text())
            debug_runtime = json.loads(case.runtime_manifest.read_text())
            assert debug_runtime["schemaVersion"] == 5, debug_runtime
            assert set(debug_operational["immediateRollbackReleases"]) == {
                "api", "frontend", "worker"}, debug_operational
            assert set(debug_operational["immediateRollbackReleases"].values()).issubset(
                set(debug_operational["rollbackReleases"])), debug_operational
            assert set(item["releaseId"] for item in
                       debug_runtime["predecessorReleases"].values()).issubset(
                set(debug_operational["activeReleases"])), (
                    debug_runtime, debug_operational)
        if two_component:
            retirement_check = host.run([
                sys.executable, str(case.retirement.tool), "check-external-retirement",
                "--intent", str(case.retirement.intent), "--intent-sha256",
                case.retirement.intent_sha256,
                "--authorization", str(case.retirement.authorization),
                "--authorization-sha256", case.retirement.authorization_sha256,
                "--deployment-lock", str(case.retirement.deployment_lock),
                "--root-policy", str(case.retirement.root_policy),
                "--root-policy-sha256", case.retirement.root_policy_sha256,
            ], timeout=180)
            assert retirement_check.returncode == 0, retirement_check.stderr
        worker_before = driver._worker(host.pm2_rows(pm2)) if partial_combined else None
        initial_cache = case.releases / case.candidate / "frontend-runtime/.next/cache"
        if partial_combined:
            assert not initial_cache.exists()
        driver.preflight()
        driver.activate()
        if partial_combined:
            assert not initial_cache.exists()
        if api_worker_private_data or combined:
            overlay = case.releases / case.candidate / "api-runtime/.data"
            overlay.mkdir(mode=0o755)
            state = overlay / "baileys-auth-state.private.json"
            state.write_text('{"preserved":true}\n')
            state.chmod(0o600)
        cache_paths = ([] if scenario == "normal-no-cache" or api_worker_private_data
                       else install_live_next_image_cache(case))
        preserved_overlays = ({item: sha(item) for item in (state, *cache_paths)
                               if item.is_file()} if partial_combined else {})
        acceptance_materializer, acceptance_request = \
            case.acceptance_materializer_request()
        accepted = case.run_acceptance_materializer(
            acceptance_materializer, acceptance_request)
        assert accepted.returncode == 0, accepted.stderr
        acceptance = case.transaction / "acceptance.private.txt"
        acceptance_sha256 = sha(acceptance)
        acceptance_receipt = json.loads(accepted.stdout)
        assert acceptance_receipt["sha256"] == acceptance_sha256
        acceptance_value = json.loads(acceptance.read_text())
        acceptance_request_value = json.loads(acceptance_request.read_text())
        assert acceptance_request_value["schemaVersion"] == 2
        assert acceptance_value["schemaVersion"] == 2
        assert acceptance_value["kind"] == "CONVERTA_FIXED_CURRENT_ACCEPTANCE_V2"
        assert acceptance_value["decision"] == "ACEITE TÉCNICO PASS"
        assert len(acceptance_value["requirements"]) == 14
        awaiting = driver._journal_read()
        durable_binding = awaiting["binding"]["durablePersistence"]
        assert awaiting["binding"]["components"] == (
            ["api", "frontend"] if two_component else
            ["api", "worker"] if api_worker_private_data else
            ["api", "frontend", "worker"])
        assert durable_binding["request"] == str(durable_request)
        assert durable_binding["requestSha256"] == sha(durable_request)
        if not two_component:
            retirement_fixture.pm2_state.write_text(json.dumps(host.pm2_rows(pm2)))

        source = case.base / "control-source"
        original_wrapper = source / "scripts/fixed-current-finalization-continuation.py"
        original_materializer = source / "scripts/fixed-current-finalize-request-materialize.py"
        original_wrapper.chmod(0o600)
        original_materializer.chmod(0o600)
        original_head = subprocess.check_output(
            ["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
        assert not subprocess.check_output(
            ["git", "-C", str(source), "status", "--porcelain=v1",
             "--untracked-files=all"]), "wrapper_checkout_dirty"

        custody_name = {
            "normal-no-cache": "normal-no-cache-custody",
            "normal-v2-3of3": "normal-v2-custody",
            "normal-v2-3of3-overlays": "normal-v2-overlay-custody",
            "post-terminal-v2-3of3-overlays": "post-terminal-v2-overlay-custody",
            "post-terminal-v2-3of3-overlays-uncertain": "post-terminal-v2-overlay-uncertain-custody",
            "recovery-v3": "recovery-v3-custody",
            "normal-v2-2of2": "normal-v2-2of2-custody",
            "normal-v2-2of2-overlays": "normal-v2-2of2-overlay-custody",
            "recovery-external-retirement": "recovery-external-retirement-custody",
            "recovery-private-data-retirement":
                "recovery-private-data-retirement-custody",
            "recovery-private-data-retirement-p0":
                "recovery-private-data-retirement-p0-custody",
        }[scenario]
        custody = case.base / custody_name
        custody.mkdir(mode=0o700)
        journal = case.transaction / "transaction.v1.private.json"
        if api_worker_private_data:
            request, prior_output = normal_materialization_request(
                case, custody, original_wrapper, original_head)
            materialized = run([
                sys.executable, "-B", str(original_materializer),
                "--request", str(request), "--request-sha256", sha(request),
            ], environment)
            assert json.loads(materialized.stdout)["sha256"] == sha(prior_output)
            prior = json.loads(prior_output.read_text())
            assert "--runtime-cache-reconciliation" not in prior["finalizeArgv"]
            consumed_execution = Path(prior["finalizeArgv"][prior["finalizeArgv"].index(
                "--consumed-control-plane-execution") + 1])
            consumed = json.loads(consumed_execution.read_text())
            consumed_driver = Path(consumed["driver"]["path"])
            assert prior["driver"] == str(consumed_driver)
            original_argv = prior["finalizeArgv"]
            old_tool = Path(original_argv[original_argv.index(
                "--generation-retirement-tool") + 1])
            diagnostic_before = run([
                sys.executable, "-B", str(old_tool), "check-external-retirement",
                "--intent", original_argv[original_argv.index(
                    "--generation-retirement-intent") + 1],
                "--intent-sha256", original_argv[original_argv.index(
                    "--generation-retirement-intent-sha256") + 1],
                "--authorization", original_argv[original_argv.index(
                    "--generation-retirement-authorization") + 1],
                "--authorization-sha256", original_argv[original_argv.index(
                    "--generation-retirement-authorization-sha256") + 1],
                "--deployment-lock", str(case.lock),
                "--root-policy", original_argv[original_argv.index(
                    "--generation-retirement-root-policy") + 1],
                "--root-policy-sha256", original_argv[original_argv.index(
                    "--generation-retirement-root-policy-sha256") + 1],
            ], environment, check=False)
            assert diagnostic_before.returncode == 2 and diagnostic_before.stderr == (
                "GENERATION_RETIREMENT_DENY:external_handoff_installation_verification:"
                "RELEASE_DENY:forbidden_release_entry:api-runtime/.data\n"), (
                    diagnostic_before,
                    (case.releases / case.candidate / "api-runtime/.data").exists())
            dump_before_failure = sha(case.dump)
            denied = run([
                sys.executable, "-B", str(original_wrapper), "--request",
                str(prior_output), "--request-sha256", sha(prior_output),
            ], environment, check=False)
            assert denied.returncode == 2, denied
            failed = json.loads(journal.read_text())
            assert failed["state"] == "FAILED"
            assert failed["recoveryAction"] == "finalize"
            assert failed["saveCount"] == 0
            assert not failed["deployedMarkerCreated"]
            assert failed["binding"]["components"] == ["api", "worker"]
            assert sha(case.dump) == dump_before_failure and case.lock.is_file()
            stdout = case.transaction / \
                "fixed-current-finalize-continuation.stdout.private.txt"
            stderr = case.transaction / \
                "fixed-current-finalize-continuation.stderr.private.txt"
            exit_output = case.transaction / \
                "fixed-current-finalize-continuation.exit.private.txt"
            assert stdout.read_bytes() == b""
            assert stderr.read_text() == \
                "DEPLOY_DENY:external_retirement_verification\n"
            assert exit_output.read_text() == "2\n"

            historical_worker = failed["candidate"]["processes"]["worker"]
            restarted_worker = None
            restart_evidence = None
            if p0_worker_restart:
                host.pm2_mutate(
                    pm2, ["restart", TEST.deploy.PROCESS_NAMES["worker"]])
                restarted_worker = case.driver._worker(host.pm2_rows(pm2))
                assert restarted_worker["restartCount"] == \
                    historical_worker["restartCount"] + 1
                assert restarted_worker["pid"] != historical_worker["pid"]
                assert restarted_worker["startTicks"] != \
                    historical_worker["startTicks"]
                assert case.driver._same_restart_configuration(
                    historical_worker, restarted_worker), (
                        case.driver._process_configuration(historical_worker),
                        case.driver._process_configuration(restarted_worker))
                restart_evidence = \
                    custody / "p0-worker-restart-evidence.private.json"
                private(restart_evidence, {
                    "schemaVersion": 1,
                    "kind": "P0_INCIDENT_SERVICE_RECOVERY_WORKER_RESTART_V1",
                    "reason": "P0_INCIDENT_SERVICE_RECOVERY",
                    "transactionRoot": str(case.transaction),
                    "releaseId": case.candidate,
                    "targetCommit": case.target,
                    "components": ["api", "worker"],
                    "journalSha256": sha(journal),
                    "lockSha256": sha(case.lock),
                    "processName": TEST.deploy.PROCESS_NAMES["worker"],
                    "before": historical_worker,
                    "after": restarted_worker,
                    "command": ["restart", TEST.deploy.PROCESS_NAMES["worker"]],
                    "updateEnv": False,
                    "pm2Save": False,
                    "apiRestarted": False,
                    "frontendRestarted": False,
                })

            successor_source = case.base / "private-data-retirement-successor-source"
            subprocess.run([
                "git", "-C", str(source), "worktree", "add", "--detach",
                str(successor_source), original_head,
            ], check=True, capture_output=True)
            successor, successor_driver, wrapper, materializer, retirement_tool = \
                commit_external_retirement_successor_control_plane(
                    successor_source, "private data retirement consumer successor")
            continuation_request = custody / \
                "materialize-private-data-retirement.private.json"
            output = custody / "finalize-private-data-retirement.private.json"
            negative = custody / "failed-journal.private.json"
            diagnostic = custody / "private-data-retirement-diagnostic.private.json"
            worker_temporal = (custody /
                "p0-worker-temporal-succession.private.json"
                if p0_worker_restart else None)
            continuation_request_value = {
                "schemaVersion": 1,
                "action":
                    "materialize_private_data_external_retirement_finalize_continuation",
                "transactionRoot": str(case.transaction),
                "transactionJournal": str(journal),
                "transactionJournalSha256": sha(journal),
                "priorRequest": str(prior_output),
                "priorRequestSha256": sha(prior_output),
                "acceptance": str(acceptance),
                "acceptanceSha256": acceptance_sha256,
                "lockPath": str(case.lock), "lockSha256": sha(case.lock),
                "driver": str(successor_driver),
                "driverSha256": sha(successor_driver),
                "wrapper": str(wrapper), "wrapperSha256": sha(wrapper),
                "wrapperControlPlane": successor,
                "retirementTool": str(retirement_tool),
                "retirementToolSha256": sha(retirement_tool),
                "negativeJournalOutput": str(negative),
                "diagnosticOutput": str(diagnostic),
                "finalizeRequestOutput": str(output),
            }
            if p0_worker_restart:
                assert restart_evidence is not None and worker_temporal is not None
                continuation_request_value.update({
                    "workerRestartEvidence": str(restart_evidence),
                    "workerRestartEvidenceSha256": sha(restart_evidence),
                    "workerTemporalAuthorityOutput": str(worker_temporal),
                })
            private(continuation_request, continuation_request_value)
            successor_materializer = load(
                "private_data_retirement_recovery_materializer", materializer)
            continuation_value = json.loads(continuation_request.read_text())

            negative_assertions: list[str] = []

            def recovery_denied(label: str, candidate: dict[str, object]) -> None:
                try:
                    successor_materializer.\
                        derive_private_data_external_retirement_finalize_continuation(
                            candidate)
                except successor_materializer.Denied:
                    negative_assertions.append(label)
                else:
                    raise AssertionError(
                        f"private_data_retirement_negative_not_denied:{label}")

            binding_negatives = [
                ("lock_divergent", "lockSha256", "0" * 64),
                ("successor_driver_divergent", "driverSha256", "0" * 64),
                ("prior_request_divergent", "priorRequestSha256", "0" * 64),
                ("acceptance_divergent", "acceptanceSha256", "0" * 64),
                ("cross_transaction", "transactionRoot", str(custody)),
            ]
            if p0_worker_restart:
                binding_negatives.append((
                    "restart_evidence_divergent",
                    "workerRestartEvidenceSha256", "0" * 64))
            for label, key, value in binding_negatives:
                candidate = dict(continuation_value); candidate[key] = value
                recovery_denied(label, candidate)

            partial = custody / "partial-worker-restart-request.private.json"
            exceptional_fields = (
                "workerRestartEvidence", "workerRestartEvidenceSha256",
                "workerTemporalAuthorityOutput",
            )
            for field in exceptional_fields:
                altered = {
                    key: value for key, value in continuation_value.items()
                    if key not in exceptional_fields
                }
                altered[field] = continuation_value.get(
                    field, str(custody / field))
                if field == "workerRestartEvidenceSha256":
                    altered[field] = "0" * 64
                private(partial, altered)
                try:
                    successor_materializer.load_request(partial, sha(partial))
                except successor_materializer.Denied:
                    negative_assertions.append(
                        f"partial_restart_binding:{field}")
                else:
                    raise AssertionError(
                        f"partial_restart_binding_not_denied:{field}")
            partial.unlink()

            if p0_worker_restart:
                assert restart_evidence is not None
                restart_evidence_raw = restart_evidence.read_bytes()
                try:
                    evidence_mutations = {
                        "restart_not_authorized": lambda value: value.update(
                            {"reason": "UNAUTHORIZED_RESTART"}),
                        "release_divergent": lambda value: value.update(
                            {"releaseId": case.rollback}),
                        "component_outside_scope": lambda value: value.update(
                            {"components": ["api", "frontend", "worker"]}),
                        "restart_command_divergent": lambda value: value.update(
                            {"command": ["restart", "all"]}),
                        "old_identity_incompatible": lambda value: value["after"].update(
                            {"pid": value["before"]["pid"]}),
                        "second_drift_after_observation":
                            lambda value: value["after"].update({
                                "restartCount":
                                    value["before"]["restartCount"] + 2}),
                        "runtime_path_drift": lambda value: value["after"].update(
                            {"scriptPhysical": str(custody / "other-worker.js")}),
                        "definition_environment_drift":
                            lambda value: value["after"].update(
                                {"environmentSha256": "0" * 64}),
                        "cross_lock_evidence": lambda value: value.update(
                            {"lockSha256": "0" * 64}),
                    }
                    for label, mutate in evidence_mutations.items():
                        altered = json.loads(restart_evidence_raw)
                        mutate(altered)
                        private(restart_evidence, altered)
                        candidate = dict(continuation_value)
                        candidate["workerRestartEvidenceSha256"] = \
                            sha(restart_evidence)
                        recovery_denied(label, candidate)
                finally:
                    restart_evidence.write_bytes(restart_evidence_raw)
                    restart_evidence.chmod(0o600)

            journal_raw = journal.read_bytes()
            try:
                for label, mutation in (
                    ("journal_not_failed", {"state": "AWAITING_ACCEPTANCE"}),
                    ("save_count_nonzero", {"saveCount": 1}),
                    ("marker_already_recorded", {"deployedMarkerCreated": True}),
                    ("components_different", {"binding.components": ["api"]}),
                ):
                    altered = json.loads(journal_raw)
                    if "binding.components" in mutation:
                        altered["binding"]["components"] = mutation["binding.components"]
                    else:
                        altered.update(mutation)
                    private(journal, altered)
                    candidate = dict(continuation_value)
                    candidate["transactionJournalSha256"] = sha(journal)
                    recovery_denied(label, candidate)
            finally:
                journal.write_bytes(journal_raw); journal.chmod(0o600)

            stderr_raw = stderr.read_bytes()
            try:
                stderr.write_text("DEPLOY_DENY:unrelated_failure\n"); stderr.chmod(0o600)
                recovery_denied("stderr_predicate_divergent", continuation_value)
            finally:
                stderr.write_bytes(stderr_raw); stderr.chmod(0o600)

            marker = case.releases / case.candidate / "DEPLOYED"
            marker.write_text("unexpected\n"); marker.chmod(0o600)
            try:
                recovery_denied("physical_marker_present", continuation_value)
            finally:
                marker.unlink()

            intent_path = Path(original_argv[original_argv.index(
                "--generation-retirement-intent") + 1])
            intent_value = json.loads(intent_path.read_text())
            handoff = Path(intent_value["externalHandoff"]["path"])
            handoff_value = json.loads(handoff.read_text())
            predecessor_binding = handoff_value.get("predecessorHandoff")
            effective_handoff = (Path(predecessor_binding["path"])
                                 if predecessor_binding else handoff)
            effective = json.loads(effective_handoff.read_text())
            contract = Path(effective["contract"]["path"])
            contract_raw = contract.read_bytes()
            try:
                contract.write_bytes(contract_raw + b" "); contract.chmod(0o600)
                recovery_denied("contract_sha_divergent", continuation_value)
            finally:
                contract.write_bytes(contract_raw); contract.chmod(0o600)

            continued = run([
                sys.executable, "-B", str(materializer), "--request",
                str(continuation_request), "--request-sha256",
                sha(continuation_request),
            ], environment)
            report = json.loads(continued.stdout)
            assert report["request"]["sha256"] == sha(output)
            assert negative.read_bytes() == journal.read_bytes()
            causal = json.loads(diagnostic.read_text())
            assert causal["outerPredicate"] == "external_retirement_verification"
            assert causal["internalPredicate"] == (
                "external_handoff_installation_verification:RELEASE_DENY:"
                "forbidden_release_entry:api-runtime/.data")
            continuation = json.loads(output.read_text())
            assert continuation["attemptOrdinal"] == 2
            assert continuation["driver"] == str(successor_driver)
            assert continuation["driverSha256"] == sha(successor_driver)
            assert causal["originalDriver"] == consumed["driver"]
            assert causal["successorDriver"] == {
                "path": str(successor_driver), "sha256": sha(successor_driver)}
            assert "--runtime-cache-reconciliation" not in continuation["finalizeArgv"]
            expected_profile = {
                "kind", "diagnostic", "originalRetirementTool",
                "successorRetirementTool", "artifactContract"}
            if p0_worker_restart:
                expected_profile.add("workerTemporalSuccession")
            assert set(continuation["recovery"][
                "externalRetirementProfile"]) == expected_profile
            if p0_worker_restart:
                assert worker_temporal is not None
                temporal = json.loads(worker_temporal.read_text())
                assert temporal["previousWorker"] == historical_worker
                assert temporal["authorizedWorker"] == restarted_worker
                assert temporal["reason"] == "P0_INCIDENT_SERVICE_RECOVERY"
            case.retirement = dataclasses.replace(
                case.retirement, tool=retirement_tool,
                tool_sha256=sha(retirement_tool))
            overlay = case.releases / case.candidate / "api-runtime/.data"
            overlay_before = {
                path.relative_to(overlay).as_posix(): sha(path)
                for path in overlay.rglob("*") if path.is_file()
            }
            if not p0_worker_restart:
                environment["RE7_P0_WORKER_RESTART_RECOVERY_AUTHORITY"] = \
                    str(custody / "must-not-propagate.private.json")
                environment["RE7_P0_WORKER_RESTART_RECOVERY_AUTHORITY_SHA256"] = \
                    "0" * 64
            try:
                completed = run([
                    sys.executable, "-B", str(wrapper), "--request", str(output),
                    "--request-sha256", sha(output),
                ], environment, check=False)
            finally:
                environment.pop(
                    "RE7_P0_WORKER_RESTART_RECOVERY_AUTHORITY", None)
                environment.pop(
                    "RE7_P0_WORKER_RESTART_RECOVERY_AUTHORITY_SHA256", None)
            result = assert_terminal(
                case, retirement_fixture, wrapper, output, environment, completed,
                ("FAILED_PRIVATE_DATA_RETIREMENT_P0_PHYSICAL_RECOVERY_PASS"
                 if p0_worker_restart else
                 "FAILED_PRIVATE_DATA_RETIREMENT_PHYSICAL_RECOVERY_PASS"))
            terminal_journal = json.loads(journal.read_text())
            restart_binding = terminal_journal.get("finalize", {}).get(
                "authorizedWorkerRestart")
            assert (restart_binding is not None) is p0_worker_restart
            overlay_after = {
                path.relative_to(overlay).as_posix(): sha(path)
                for path in overlay.rglob("*") if path.is_file()
            }
            assert overlay_before == overlay_after
            result.update({
                "initialOuterDenial": "external_retirement_verification",
                "initialInternalDenial": (
                    "external_handoff_installation_verification:RELEASE_DENY:"
                    "forbidden_release_entry:api-runtime/.data"),
                "initialJournalSha256": sha(negative),
                "initialRequestSha256": sha(prior_output),
                "causalDiagnosticSha256": sha(diagnostic),
                "originalConsumedDriver": str(consumed_driver),
                "originalConsumedDriverSha256": sha(consumed_driver),
                "successorControlPlane": successor,
                "successorRetirementToolSha256": sha(retirement_tool),
                "privateDataOverlayPreserved": overlay_before,
                "negativeAssertions": sorted(negative_assertions),
                "dumpPreservedThroughDenial": dump_before_failure,
                "p0WorkerRestart": p0_worker_restart,
            })
            if p0_worker_restart:
                assert restart_evidence is not None and worker_temporal is not None
                result.update({
                    "workerRestartEvidenceSha256": sha(restart_evidence),
                    "workerTemporalSuccessionSha256": sha(worker_temporal),
                    "workerBefore": historical_worker,
                    "workerAfter": restarted_worker,
                })
        elif scenario == "normal-no-cache":
            request, output = normal_materialization_request(
                case, custody, original_wrapper, original_head)
            materialized = run([
                sys.executable, "-B", str(original_materializer),
                "--request", str(request), "--request-sha256", sha(request)],
                environment)
            assert json.loads(materialized.stdout)["sha256"] == sha(output)
            finalize = json.loads(output.read_text())
            assert "--runtime-cache-reconciliation" not in finalize["finalizeArgv"]
            consumed_driver = Path(finalize["driver"])
            assert consumed_driver != source / "scripts/converta-deploy.py"
            assert sha(consumed_driver) == finalize["driverSha256"]
            consumed_execution = Path(
                finalize["finalizeArgv"][finalize["finalizeArgv"].index(
                    "--consumed-control-plane-execution") + 1])
            consumed = json.loads(consumed_execution.read_text())
            assert consumed["controlCommit"] == original_head
            completed = run([
                sys.executable, "-B", str(original_wrapper), "--request", str(output),
                "--request-sha256", sha(output)], environment, check=False)
            result = assert_terminal(
                case, retirement_fixture, original_wrapper, output, environment,
                completed, "NORMAL_NO_CACHE_PHYSICAL_COMPOSITION_PASS")
            result.update({
                "originalControlPlane": original_head,
                "executedDriver": str(consumed_driver),
                "executedDriverSha256": sha(consumed_driver),
                "cacheCreatedAfterActivation": [],
            })
        elif scenario in {"normal-v2-3of3", "normal-v2-2of2"} or combined:
            if partial_combined:
                shutil.copyfile(ROOT / "scripts/converta-release.py",
                                source / "scripts/converta-release.py")
            successor, successor_driver, wrapper, materializer = (
                commit_successor_control_plane(source, "normal v2 cache successor"))
            if partial_combined:
                tree = subprocess.check_output(
                    ["git", "-C", str(source), "rev-parse", f"{successor}^{{tree}}"],
                    text=True).strip()
                successor_checkout, successor_materialization = case.materialize_fixture_control(
                    source, successor, tree, "finalize-successor")
                successor_driver, wrapper, materializer = (
                    successor_checkout / "scripts" / path.name
                    for path in (successor_driver, wrapper, materializer))
                for path in (successor_driver, wrapper, materializer):
                    path.chmod(0o600)
                assert sha(successor_checkout / "scripts/converta-release.py") == sha(
                    case.retirement.tool.with_name("converta-release.py"))
            request, output = normal_materialization_request(
                case, custody, wrapper, successor)
            cache_manifest = custody / "runtime-cache-v2.private.json"
            journal_authority = custody / "acceptance-journal.private.json"
            request_value = json.loads(request.read_text())
            request_value.update({
                "driver": str(successor_driver),
                "driverSha256": sha(successor_driver),
                "cacheManifestOutput": str(cache_manifest),
                "acceptanceJournalOutput": str(journal_authority),
            })
            request_value.pop("wrapperControlPlane")
            private(request, request_value)
            materialized = run([
                sys.executable, "-B", str(materializer), "--request", str(request),
                "--request-sha256", sha(request)], environment)
            report = json.loads(materialized.stdout)
            assert report["request"]["sha256"] == sha(output)
            finalize = json.loads(output.read_text())
            argv = finalize["finalizeArgv"]
            consumed_execution = Path(argv[argv.index(
                "--consumed-control-plane-execution") + 1])
            consumed = json.loads(consumed_execution.read_text())
            assert consumed["controlCommit"] == original_head
            assert finalize["driver"] == str(successor_driver)
            assert "--runtime-cache-reconciliation" in argv
            cache_authority = Path(argv[argv.index(
                "--runtime-cache-reconciliation") + 1])
            profile_check = host.run([
                sys.executable, str(case.retirement.tool),
                "check-external-retirement",
                "--intent", str(case.retirement.intent), "--intent-sha256",
                case.retirement.intent_sha256,
                "--authorization", str(case.retirement.authorization),
                "--authorization-sha256", case.retirement.authorization_sha256,
                "--deployment-lock", str(case.lock),
                "--root-policy", str(case.retirement.root_policy),
                "--root-policy-sha256", case.retirement.root_policy_sha256,
                "--fixed-current-journal", str(journal),
                "--fixed-current-journal-sha256", sha(journal),
                "--fixed-current-runtime-manifest", str(case.runtime_manifest),
                "--fixed-current-runtime-manifest-sha256", sha(case.runtime_manifest),
                "--fixed-current-cache-authority", str(cache_authority),
                "--fixed-current-cache-authority-sha256", sha(cache_authority),
            ], timeout=180) if two_component else None
            if profile_check is not None:
                assert profile_check.returncode == 0, profile_check.stderr
            completed = run([
                sys.executable, "-B", str(wrapper), "--request", str(output),
                "--request-sha256", sha(output)], environment, check=False)
            if historic_failure:
                result = prove_combined_post_terminal(
                    case, source, custody, output, completed, environment,
                    scenario.endswith("-uncertain"))
            else:
                result = assert_terminal(
                    case, retirement_fixture, wrapper, output, environment, completed,
                    ("NORMAL_V2_TWO_COMPONENT_COMBINED_OVERLAYS_PASS" if partial_combined else
                     "NORMAL_V2_THREE_COMPONENT_COMBINED_OVERLAYS_PASS" if combined else
                     "NORMAL_V2_TWO_COMPONENT_PHYSICAL_COMPOSITION_PASS" if two_component else
                     "NORMAL_V2_THREE_COMPONENT_PHYSICAL_COMPOSITION_PASS"))
                if partial_combined:
                    assert driver._worker(host.pm2_rows(pm2)) == worker_before
                    graph = json.loads((case.transaction /
                        "generation-release-graph.final.private.json").read_text())
                    assert case.candidate in graph["activeReleases"]
                    assert case.rollback in graph["rollbackReleases"]
                    assert graph["immediateRollbackReleases"] == {
                        "api": case.rollback, "frontend": case.rollback}
                    assert sha(case.dump) == json.loads(journal.read_text())["finalDumpSha256"]
                    assert {item: sha(item) for item in preserved_overlays} == preserved_overlays
                    result.update(workerPreserved=True, activeGraph=graph, overlaysPreserved=True)
                if combined:
                    result["overlayNegatives"] = prove_combined_verifier_negatives(case, environment)
            result.update({
                "originalControlPlane": original_head,
                "successorControlPlane": successor,
                "executedDriver": str(successor_driver),
                "executedDriverSha256": sha(successor_driver),
                "cacheManifestSha256": sha(cache_manifest),
                "acceptanceJournalSha256": sha(journal_authority),
                "cacheCreatedAfterActivation": [str(path) for path in cache_paths],
            })
            if partial_combined:
                for path in (successor_driver, wrapper, materializer):
                    path.chmod(0o644)
                consumed_successor = case.consume_fixture_control(
                    source, successor, successor_checkout, successor_materialization,
                    [successor_driver.name, wrapper.name, materializer.name, "converta-release.py"],
                    custody / "successor-controls", bind_driver=False)
                result["successorControlPlaneClosure"] = consumed_successor
        elif scenario == "recovery-v3":
            request, prior_output = normal_materialization_request(
                case, custody, original_wrapper, original_head)
            materialized = run([
                sys.executable, "-B", str(original_materializer),
                "--request", str(request), "--request-sha256", sha(request)],
                environment)
            assert json.loads(materialized.stdout)["sha256"] == sha(prior_output)
            prior = json.loads(prior_output.read_text())
            consumed_driver = Path(prior["driver"])
            assert consumed_driver != source / "scripts/converta-deploy.py"
            assert sha(consumed_driver) == prior["driverSha256"]
            dump_before_failure = sha(case.dump)
            denied = run([
                sys.executable, "-B", str(original_wrapper), "--request",
                str(prior_output), "--request-sha256", sha(prior_output)],
                environment, check=False)
            assert denied.returncode == 2, denied
            failed = json.loads(journal.read_text())
            assert failed["state"] == "FAILED"
            assert failed["recoveryAction"] == "finalize"
            assert failed["saveCount"] == 0
            assert not failed["deployedMarkerCreated"]
            assert sha(case.dump) == dump_before_failure and case.lock.is_file()
            stderr = case.transaction / "fixed-current-finalize-continuation.stderr.private.txt"
            exit_output = case.transaction / "fixed-current-finalize-continuation.exit.private.txt"
            assert stderr.read_text() == "DEPLOY_DENY:runtime_cache_reconciliation_binding\n"
            assert exit_output.read_text() == "2\n"
            assert sha(acceptance) == acceptance_sha256

            successor, successor_driver, wrapper, materializer = (
                commit_successor_control_plane(source, "failed cache v3 successor"))
            continuation_request = custody / "materialize-v3.private.json"
            output = custody / "finalize-v3.private.json"
            negative = custody / "failed-journal.private.json"
            cache_manifest = custody / "runtime-cache-v3.private.json"
            private(continuation_request, {
                "schemaVersion": 1,
                "action": "materialize_consumed_control_plane_cache_finalize_continuation",
                "transactionRoot": str(case.transaction),
                "transactionJournal": str(journal),
                "transactionJournalSha256": sha(journal),
                "priorRequest": str(prior_output),
                "priorRequestSha256": sha(prior_output),
                "acceptance": str(acceptance),
                "acceptanceSha256": acceptance_sha256,
                "lockPath": str(case.lock), "lockSha256": sha(case.lock),
                "driver": str(successor_driver),
                "driverSha256": sha(successor_driver),
                "wrapper": str(wrapper), "wrapperSha256": sha(wrapper),
                "cacheManifestOutput": str(cache_manifest),
                "negativeJournalOutput": str(negative),
                "finalizeRequestOutput": str(output),
            })
            materialized = run([
                sys.executable, "-B", str(materializer), "--request",
                str(continuation_request), "--request-sha256",
                sha(continuation_request)], environment)
            report = json.loads(materialized.stdout)
            assert report["request"]["sha256"] == sha(output)
            assert negative.read_bytes() == journal.read_bytes()
            manifest = json.loads(cache_manifest.read_text())
            consumed_execution = Path(prior["finalizeArgv"][prior["finalizeArgv"].index(
                "--consumed-control-plane-execution") + 1])
            consumed = json.loads(consumed_execution.read_text())
            assert manifest["originalDriverSha256"] == consumed["driver"]["sha256"]
            assert manifest["continuationDriverSha256"] == sha(successor_driver)
            completed = run([
                sys.executable, "-B", str(wrapper), "--request", str(output),
                "--request-sha256", sha(output)], environment, check=False)
            result = assert_terminal(
                case, retirement_fixture, wrapper, output, environment, completed,
                "FAILED_CACHE_V3_PHYSICAL_RECOVERY_PASS")
            result.update({
                "initialDenial": "runtime_cache_reconciliation_binding",
                "initialExitCode": denied.returncode,
                "initialJournalSha256": sha(negative),
                "initialRequestSha256": sha(prior_output),
                "initialStderrSha256": sha(stderr),
                "initialExitSha256": sha(exit_output),
                "acceptancePreservedSha256": acceptance_sha256,
                "originalConsumedDriver": str(consumed_driver),
                "originalConsumedDriverSha256": sha(consumed_driver),
                "successorControlPlane": successor,
                "successorDriver": str(successor_driver),
                "successorDriverSha256": sha(successor_driver),
                "cacheManifestSha256": sha(cache_manifest),
                "cacheCreatedAfterActivation": [str(path) for path in cache_paths],
                "dumpPreservedThroughDenial": dump_before_failure,
            })
        else:
            request, prior_output = normal_materialization_request(
                case, custody, original_wrapper, original_head)
            cache_manifest = custody / "runtime-cache-v2.private.json"
            journal_authority = custody / "acceptance-journal.private.json"
            successor_v2, successor_driver_v2, wrapper_v2, materializer_v2 = (
                commit_successor_control_plane(
                    source, "cb2 predecessor v2", preserve_driver=True))
            request_value = json.loads(request.read_text())
            request_value.update({
                "driver": str(successor_driver_v2),
                "driverSha256": sha(successor_driver_v2),
                "wrapper": str(wrapper_v2), "wrapperSha256": sha(wrapper_v2),
                "cacheManifestOutput": str(cache_manifest),
                "acceptanceJournalOutput": str(journal_authority),
            })
            request_value.pop("wrapperControlPlane")
            private(request, request_value)
            materialized = run([
                sys.executable, "-B", str(materializer_v2), "--request", str(request),
                "--request-sha256", sha(request)], environment)
            assert json.loads(materialized.stdout)["request"]["sha256"] == sha(prior_output)
            prior = json.loads(prior_output.read_text())
            dump_before_failure = sha(case.dump)
            denied = run([
                sys.executable, "-B", str(wrapper_v2), "--request", str(prior_output),
                "--request-sha256", sha(prior_output)], environment, check=False)
            assert denied.returncode == 2, denied
            failed = json.loads(journal.read_text())
            assert failed["state"] == "FAILED" and failed["recoveryAction"] == "finalize"
            assert failed["saveCount"] == 0 and not failed["deployedMarkerCreated"]
            assert sha(case.dump) == dump_before_failure and case.lock.is_file()
            stderr = case.transaction / "fixed-current-finalize-continuation.stderr.private.txt"
            stdout = case.transaction / "fixed-current-finalize-continuation.stdout.private.txt"
            exit_output = case.transaction / "fixed-current-finalize-continuation.exit.private.txt"
            assert stdout.read_bytes() == b""
            assert stderr.read_text() == "DEPLOY_DENY:external_retirement_verification\n"
            assert exit_output.read_text() == "2\n"

            successor_source = case.base / "external-retirement-successor-source"
            subprocess.run([
                "git", "-C", str(source), "worktree", "add", "--detach",
                str(successor_source), successor_v2,
            ], check=True, capture_output=True)
            successor, successor_driver, wrapper, materializer, retirement_tool = (
                commit_external_retirement_successor_control_plane(
                    successor_source, "external retirement profile successor"))
            original_retirement_tool_sha = case.retirement.tool_sha256
            continuation_request = custody / "materialize-external-retirement.private.json"
            output = custody / "finalize-external-retirement.private.json"
            negative = custody / "failed-journal.private.json"
            diagnostic = custody / "external-retirement-diagnostic.private.json"
            refreshed_cache = custody / "runtime-cache-v2-successor.private.json"
            private(continuation_request, {
                "schemaVersion": 1,
                "action": "materialize_external_retirement_finalize_continuation",
                "transactionRoot": str(case.transaction),
                "transactionJournal": str(journal),
                "transactionJournalSha256": sha(journal),
                "priorRequest": str(prior_output),
                "priorRequestSha256": sha(prior_output),
                "acceptance": str(acceptance), "acceptanceSha256": acceptance_sha256,
                "lockPath": str(case.lock), "lockSha256": sha(case.lock),
                "priorWrapper": str(wrapper_v2),
                "priorWrapperSha256": sha(wrapper_v2),
                "driver": str(successor_driver), "driverSha256": sha(successor_driver),
                "wrapper": str(wrapper), "wrapperSha256": sha(wrapper),
                "retirementTool": str(retirement_tool),
                "retirementToolSha256": sha(retirement_tool),
                "negativeJournalOutput": str(negative),
                "diagnosticOutput": str(diagnostic),
                "cacheManifestOutput": str(refreshed_cache),
                "finalizeRequestOutput": str(output),
            })
            successor_materializer = load(
                "external_retirement_recovery_materializer",
                materializer)
            continuation_value = json.loads(continuation_request.read_text())
            original_argv = prior["finalizeArgv"]
            old_cache = Path(original_argv[original_argv.index(
                "--runtime-cache-reconciliation") + 1])
            original_tool = Path(original_argv[original_argv.index(
                "--generation-retirement-tool") + 1])
            original_tool_sha = original_argv[original_argv.index(
                "--generation-retirement-tool-sha256") + 1]
            consumed_execution = Path(original_argv[original_argv.index(
                "--consumed-control-plane-execution") + 1])
            consumed = json.loads(consumed_execution.read_text())
            consumed_driver = Path(consumed["driver"]["path"])
            prior_driver = Path(prior["driver"])
            assert prior_driver == Path(original_argv[2])
            assert prior_driver.parent == wrapper_v2.parent
            assert prior_driver != consumed_driver
            assert sha(prior_driver) == prior["driverSha256"]
            assert sha(consumed_driver) == consumed["driver"]["sha256"]
            assert sha(prior_driver) == sha(consumed_driver)
            assert all(stat.S_IMODE(path.stat().st_mode) == 0o600 for path in (
                prior_driver, wrapper_v2, consumed_execution,
                consumed_driver, original_tool))
            negative_assertions = assert_external_retirement_recovery_negatives(
                successor_materializer, continuation_value, journal, stderr,
                old_cache, original_tool, original_tool_sha)
            historical_cache_entries = json.loads(
                old_cache.read_text())["cacheEntries"]
            live_cache = (case.releases / case.candidate /
                          "frontend-runtime/.next/cache/images")
            evolved_key = live_cache / "RuntimeCacheRecoveryEvolutionCB2Valid123456"
            evolved_key.mkdir(mode=0o755)
            evolved_leaf = evolved_key / \
                "28800.runtime-cache-recovery-evolution-cb2.webp"
            evolved_leaf.write_bytes(b"legitimate-cache-evolution-before-successor")
            evolved_leaf.chmod(0o644)
            continued = run([
                sys.executable, "-B", str(materializer), "--request",
                str(continuation_request), "--request-sha256",
                sha(continuation_request)], environment)
            report = json.loads(continued.stdout)
            assert report["request"]["sha256"] == sha(output)
            assert negative.read_bytes() == journal.read_bytes()
            causal = json.loads(diagnostic.read_text())
            assert causal["predicate"] == "external_handoff_runtime_cache_marker"
            refreshed_cache_value = json.loads(refreshed_cache.read_text())
            recaptured_cache_entries = successor_materializer.next_image_cache_inventory(
                case.candidate, refreshed_cache_value["indexSha256"],
                refreshed_cache_value["manifestSha256"])
            assert historical_cache_entries != recaptured_cache_entries
            assert refreshed_cache_value["cacheEntries"] == recaptured_cache_entries
            case.retirement = dataclasses.replace(
                case.retirement, tool=retirement_tool,
                tool_sha256=sha(retirement_tool))
            successor_check_argv = [
                sys.executable, str(retirement_tool), "check-external-retirement",
                "--intent", str(case.retirement.intent), "--intent-sha256",
                case.retirement.intent_sha256,
                "--authorization", str(case.retirement.authorization),
                "--authorization-sha256", case.retirement.authorization_sha256,
                "--deployment-lock", str(case.lock),
                "--root-policy", str(case.retirement.root_policy),
                "--root-policy-sha256", case.retirement.root_policy_sha256,
                "--fixed-current-journal", str(journal),
                "--fixed-current-journal-sha256", sha(journal),
                "--fixed-current-runtime-manifest", str(case.runtime_manifest),
                "--fixed-current-runtime-manifest-sha256", sha(case.runtime_manifest),
                "--fixed-current-cache-authority", str(refreshed_cache),
                "--fixed-current-cache-authority-sha256", sha(refreshed_cache),
            ]
            successor_check = run(
                successor_check_argv, environment, check=False)
            assert successor_check.returncode == 0, successor_check.stderr

            def corrected_tool_denies_cache(label: str, path: Path,
                                             create) -> None:
                create(path)
                try:
                    denied_cache = run(
                        successor_check_argv, environment, check=False)
                    assert denied_cache.returncode == 2, (label, denied_cache)
                    negative_assertions.append(label)
                finally:
                    path.unlink()

            post_seal_key = live_cache / "RuntimeCachePostSealEvolutionCB2Valid1234"
            post_seal_key.mkdir(mode=0o755)
            post_seal_leaf = post_seal_key / \
                "43200.runtime-cache-post-seal-evolution-cb2.webp"
            post_seal_leaf.write_bytes(b"legitimate-cache-evolution-after-seal")
            post_seal_leaf.chmod(0o644)
            try:
                denied_cache = run(
                    successor_check_argv, environment, check=False)
                assert denied_cache.returncode == 2, denied_cache
                negative_assertions.append("cache_changed_after_successor_seal")
            finally:
                post_seal_leaf.unlink()
                post_seal_key.rmdir()

            corrected_tool_denies_cache(
                "cache_outside_scope",
                live_cache / "outside-authorized-image-cache.bin",
                lambda path: (path.write_bytes(b"not an authorized cache entry"),
                              path.chmod(0o644)))
            corrected_tool_denies_cache(
                "cache_symlink",
                live_cache / "outside-authorized-image-cache-link",
                lambda path: path.symlink_to("outside-authorized-image-cache.bin"))
            cache_leaf = next(path for path in live_cache.rglob("*") if path.is_file())
            corrected_tool_denies_cache(
                "cache_hardlink", cache_leaf.with_name(cache_leaf.name + ".hardlink.webp"),
                lambda path: os.link(cache_leaf, path))
            completed = run([
                sys.executable, "-B", str(wrapper), "--request", str(output),
                "--request-sha256", sha(output)], environment, check=False)
            result = assert_terminal(
                case, retirement_fixture, wrapper, output, environment, completed,
                "FAILED_EXTERNAL_RETIREMENT_PROFILE_PHYSICAL_RECOVERY_PASS")
            result.update({
                "initialDenial": "external_handoff_runtime_cache_marker",
                "initialOuterDenial": "external_retirement_verification",
                "initialJournalSha256": sha(negative),
                "initialRequestSha256": sha(prior_output),
                "initialStdoutSha256": sha(stdout),
                "initialStderrSha256": sha(stderr),
                "initialExitSha256": sha(exit_output),
                "causalDiagnosticSha256": sha(diagnostic),
                "originalRetirementToolSha256": original_retirement_tool_sha,
                "successorRetirementTool": str(retirement_tool),
                "successorRetirementToolSha256": sha(retirement_tool),
                "successorControlPlane": successor,
                "successorDriverSha256": sha(successor_driver),
                "refreshedCacheAuthoritySha256": sha(refreshed_cache),
                "priorDriver": str(prior_driver),
                "priorDriverSha256": sha(prior_driver),
                "priorWrapper": str(wrapper_v2),
                "priorWrapperSha256": sha(wrapper_v2),
                "originalRetirementTool": str(original_tool),
                "originalRetirementToolMode": "0600",
                "consumedDriver": str(consumed_driver),
                "consumedDriverSha256": sha(consumed_driver),
                "priorAndConsumedDriverBytesEqual": True,
                "priorAndConsumedDriverPathsDistinct": True,
                "historicalCacheEntries": len(historical_cache_entries),
                "recapturedCacheEntries": len(recaptured_cache_entries),
                "cacheEvolutionRecaptured": True,
                "dumpPreservedThroughDenial": dump_before_failure,
                "negativeAssertions": negative_assertions,
            })
        result.update({
            "acceptanceFormat": "CONVERTA_FIXED_CURRENT_ACCEPTANCE_V2",
            "acceptanceSchemaVersion": acceptance_value["schemaVersion"],
            "acceptanceSha256": acceptance_sha256,
            "acceptanceMaterializer": str(acceptance_materializer),
            "acceptanceMaterializerSha256": sha(acceptance_materializer),
            "acceptanceRequestSha256": sha(acceptance_request),
            "acceptanceEvidenceScope": "isolated-deploy-lifecycle",
            "acceptanceAuthorityClass":
                "ISOLATED_STRUCTURAL_PROOF_NOT_PRODUCTIVE_ACCEPTANCE",
            "durablePersistenceRequest": str(durable_request),
            "durablePersistenceRequestSha256": sha(durable_request),
            "consumedControlPlaneExecution": str(consumed_execution),
            "consumedControlPlaneExecutionSha256": sha(consumed_execution),
        })
        print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    finally:
        REAL.pm2_cli(pm2, environment, "delete", "all", check=False)
        REAL.pm2_cli(pm2, environment, "kill", check=False)
        if public_health_proxy is not None:
            public_health_proxy.shutdown()
            public_health_proxy.server_close()
        if retirement_fixture is not None:
            retirement_fixture.close()
        case.tearDown()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pm2", type=Path, required=True)
    parser.add_argument("--node", type=Path, required=True)
    parser.add_argument("--scenario", choices=(
        "normal-no-cache", "normal-v2-2of2", "normal-v2-3of3", "recovery-v3",
        "normal-v2-2of2-overlays", "normal-v2-3of3-overlays", "post-terminal-v2-3of3-overlays",
        "post-terminal-v2-3of3-overlays-uncertain",
        "recovery-external-retirement", "recovery-private-data-retirement",
        "recovery-private-data-retirement-p0"),
                        required=True)
    parser.add_argument("--inside-namespace", action="store_true")
    args = parser.parse_args()
    pm2 = args.pm2.resolve(strict=True)
    node = args.node.resolve(strict=True)
    if not args.inside_namespace:
        raise SystemExit("run inside an isolated root mount namespace")
    main_inside(pm2, node, args.scenario)


if __name__ == "__main__":
    main()
