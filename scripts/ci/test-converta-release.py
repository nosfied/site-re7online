#!/usr/bin/env python3
"""Contract and tamper tests for the external immutable release producer."""

from __future__ import annotations

import hashlib
import datetime as dt
import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
import contextlib
import io
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
PRODUCER = ROOT / "scripts/converta-release.py"
sys.path.insert(0, str(ROOT / "scripts"))
COMPONENTS = "api,frontend"
EPOCH = "1792713600"
SPEC = importlib.util.spec_from_file_location("converta_release", PRODUCER)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
BUILDER_SPEC = importlib.util.spec_from_file_location(
    "disposable_builder_lifecycle_composed_test", ROOT / "scripts/disposable-builder-lifecycle.py")
assert BUILDER_SPEC and BUILDER_SPEC.loader
BUILDER = importlib.util.module_from_spec(BUILDER_SPEC); BUILDER_SPEC.loader.exec_module(BUILDER)
ADMISSION_TEST_SPEC = importlib.util.spec_from_file_location(
    "deploy_preparation_admission_fixture", ROOT / "scripts/ci/test-deploy-preparation-admission.py")
assert ADMISSION_TEST_SPEC and ADMISSION_TEST_SPEC.loader
ADMISSION_TEST = importlib.util.module_from_spec(ADMISSION_TEST_SPEC)
ADMISSION_TEST_SPEC.loader.exec_module(ADMISSION_TEST)
ADMISSION = ADMISSION_TEST.MODULE


def invoke(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    if args and args[0] == "build":
        args = tuple(prepare_build_args(list(args)))
    return subprocess.run([sys.executable, str(PRODUCER), *args], text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)


def invoke_in_process(*args: str, consumer_root: Path) -> subprocess.CompletedProcess[str]:
    parsed = MODULE.parser().parse_args(args)
    output = io.StringIO()
    try:
        with patch.object(MODULE, "CONSUMER_RELEASES_ROOT", consumer_root), \
                contextlib.redirect_stdout(output):
            parsed.handler(parsed)
        return subprocess.CompletedProcess(args, 0, output.getvalue(), "")
    except MODULE.Denied as error:
        return subprocess.CompletedProcess(args, 2, output.getvalue(), f"RELEASE_DENY:{error}\n")


def write(path: Path, value: str, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value)
    path.chmod(mode)


def capacity_contract(path: Path, filesystem: Path, target: str, release_id: str,
                      *, reserve_bytes: int = 4096) -> Path:
    value = {
        "schemaVersion": 1,
        "contractId": f"capacity-{release_id}",
        "capturedAtUtc": "2026-10-25T00:00:00Z",
        "targetCommit": target,
        "releaseId": release_id,
        "filesystemPath": str(filesystem.resolve()),
        "buildWorkspaceGrowthBytes": 4096,
        "runtimePayloadBytes": 4096,
        "packageTemporaryBytes": 4096,
        "independentVerificationBytes": 4096,
        "failureEvidenceBytes": 4096,
        "operationalReserveBytes": reserve_bytes,
        "peakInodes": 10,
        "operationalReserveInodes": 10,
    }
    write(path, json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n", 0o600)
    return path


def build_admission(path: Path, capacity: Path, target: str, release_id: str,
                    consumer_root: Path) -> tuple[Path, str]:
    value = {"schemaVersion": 1, "result": "P00_AGGREGATE_ADMISSION_PASS",
             "generationId": release_id, "releaseId": release_id,
             "targetCommit": target, "consumerReleasesRoot": str(consumer_root),
             "capacityContract": {"path": str(capacity),
                                  "sha256": hashlib.sha256(capacity.read_bytes()).hexdigest()}}
    write(path, json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n", 0o600)
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


def prepare_build_args(arguments: list[str], *, consumer_root: Path | None = None) -> list[str]:
    """Give unrelated producer tests a closed synthetic OPEN authority.

    The composed continuity test below deliberately does not use this helper.
    """
    result = list(arguments)
    def option(name: str) -> str | None:
        return result[result.index(name) + 1] if name in result else None
    release_id = str(option("--release-id")); target = str(option("--target"))
    repo = Path(str(option("--repo"))); output = Path(str(option("--output")))
    capacity = Path(str(option("--capacity-contract")))
    policy = json.loads(Path(str(option("--root-policy"))).read_text())["canonicalRoots"]
    root = Path(json.loads(capacity.read_text())["filesystemPath"])
    worktrees = Path(policy["worktrees"]["path"]); outputs = Path(policy["outputs"]["path"])
    releases = Path(policy["releases"]["path"]); staging = Path(policy["staging"]["path"])
    cache_value = option("--npm-cache-root")
    temporary_value = option("--temporary-root")
    cache = Path(cache_value) if cache_value else worktrees.parent / "npm-cache"
    temporary = Path(temporary_value) if temporary_value else worktrees.parent / "temporary"
    for flag, item in (("--npm-cache-root", cache), ("--temporary-root", temporary)):
        if not item.exists():
            item.mkdir(mode=0o700)
        item.chmod(0o700)
        if flag not in result:
            result.extend([flag, str(item)])
    suffix = hashlib.sha256((release_id + str(output)).encode()).hexdigest()[:12]
    custody = capacity.parent / f".builder-authority-{suffix}"
    custody.mkdir(mode=0o700, exist_ok=True)
    auxiliary = custody / "auxiliary"
    auxiliary.mkdir(mode=0o700, exist_ok=True)
    roots = {"worktrees": str(worktrees), "outputs": str(outputs),
             "releases": str(releases), "staging": str(staging),
             "cache": str(cache), "temporary": str(temporary),
             "auxiliary": str(auxiliary)}
    contract_path = custody / "disposable-builder.contract.private.json"
    contract = {"schemaVersion": 2, "admissionRequired": True,
                "generationId": release_id, "releaseId": release_id,
                "targetCommit": target, "repository": str(repo),
                "disposableRoot": str(root), "custodyRoot": str(custody),
                "ownerUid": os.geteuid(), "groupGid": os.getegid(),
                "rootMode": f"0{stat.S_IMODE(root.lstat().st_mode):03o}",
                "budget": {"requiredFreeBytes": 1, "requiredFreeInodes": 1,
                           "operationalReserveBytes": 1, "operationalReserveInodes": 1},
                "roots": roots, "worktreePath": str(repo),
                "locks": {"lifecycle": str(custody / "lifecycle.lock"),
                          "writer": str(custody / "writer.lock")},
                "protectedPaths": []}
    write(contract_path, json.dumps(contract, sort_keys=True, separators=(",", ":")) + "\n", 0o600)
    contract_sha = hashlib.sha256(contract_path.read_bytes()).hexdigest()
    gate = None
    if option("--durable-persistence-request") is not None or option(
            "--durable-persistence-request-sha256") is not None:
        gate = {"request": str(option("--durable-persistence-request")),
                "requestSha256": option("--durable-persistence-request-sha256")}
        if consumer_root is None:
            gate_value = json.loads(Path(gate["request"]).read_text())
            candidate = next(item for item in gate_value["releaseRoots"]
                             if item.get("role") == "candidate")
            consumer_root = Path(candidate["path"]).parent
    report_path = custody / "admission-report.private.json"
    report = {"schemaVersion": 1, "result": "P00_AGGREGATE_ADMISSION_PASS",
              "generationId": release_id, "releaseId": release_id, "targetCommit": target,
              "consumerReleasesRoot": str(consumer_root or MODULE.CONSUMER_RELEASES_ROOT),
              "builderContract": {"path": str(contract_path), "sha256": contract_sha},
              "capacityContract": {"path": str(capacity),
                                   "sha256": hashlib.sha256(capacity.read_bytes()).hexdigest()}}
    if gate is not None:
        report["durablePersistence"] = gate
    write(report_path, json.dumps(report, sort_keys=True, separators=(",", ":")) + "\n", 0o600)
    report_sha = hashlib.sha256(report_path.read_bytes()).hexdigest()
    def identity(path: Path) -> dict[str, object]:
        info = path.lstat()
        return {"path": str(path), "device": info.st_dev, "inode": info.st_ino,
                "ownerUid": info.st_uid, "groupGid": info.st_gid,
                "mode": f"0{stat.S_IMODE(info.st_mode):03o}"}
    lifecycle_path = custody / "disposable-builder.lifecycle.private.json"
    lifecycle = {"schemaVersion": 1, "generationId": release_id,
                 "targetCommit": target, "contractSha256": contract_sha,
                 "state": "OPEN", "event": "ROOT_ALLOCATED",
                 "admission": {"reportSha256": report_sha,
                               "capacityContractSha256": report["capacityContract"]["sha256"]},
                 "rootIdentity": identity(root),
                 "rootIdentities": {key: identity(Path(value)) for key, value in roots.items()}}
    write(lifecycle_path, json.dumps(lifecycle, sort_keys=True, separators=(",", ":")) + "\n", 0o600)
    lifecycle_sha = hashlib.sha256(lifecycle_path.read_bytes()).hexdigest()
    for name in ("--generation-id", "--admission-report", "--admission-report-sha256",
                 "--builder-lifecycle", "--builder-lifecycle-sha256"):
        while name in result:
            index = result.index(name); del result[index:index + 2]
    result.extend(["--generation-id", release_id,
                   "--admission-report", str(report_path),
                   "--admission-report-sha256", report_sha,
                   "--builder-lifecycle", str(lifecycle_path),
                   "--builder-lifecycle-sha256", lifecycle_sha])
    return result


ORIGINAL_RELEASE_PARSER = MODULE.parser


class FixtureReleaseParser:
    def __init__(self) -> None:
        self.parser = ORIGINAL_RELEASE_PARSER()

    def parse_args(self, arguments):
        values = list(arguments)
        if values and values[0] == "build":
            values = prepare_build_args(values)
        return self.parser.parse_args(values)


MODULE.parser = FixtureReleaseParser


def p00_static_floor_override(path: Path, capacity: Path, target: str, release_id: str,
                              *, issued: dt.datetime | None = None,
                              expires: dt.datetime | None = None) -> tuple[Path, str]:
    issued = issued or dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1)
    expires = expires or issued + dt.timedelta(hours=2)
    value = {
        "schemaVersion": 1,
        "targetCommit": target,
        "releaseId": release_id,
        "capacityContractSha256": hashlib.sha256(capacity.read_bytes()).hexdigest(),
        "reason": "P00_TENANT_ISOLATION_RECOVERY",
        "responsible": "fixture-owner",
        "issuedAtUtc": issued.isoformat().replace("+00:00", "Z"),
        "expiresAtUtc": expires.isoformat().replace("+00:00", "Z"),
    }
    write(path, json.dumps(value, sort_keys=True) + "\n", 0o600)
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


def fixture_repo(root: Path) -> tuple[Path, str, dict[str, str]]:
    worktrees = root / "build-worktrees"
    worktrees.mkdir()
    repo = worktrees / "source"
    repo.mkdir()
    write(repo / "package.json", '{"scripts":{"build":"fixture"}}\n')
    write(repo / "package-lock.json", '{"lockfileVersion":3}\n')
    write(repo / ".gitignore", "node_modules/\n.next/\napps/*/dist/\n")
    write(repo / "next.config.ts", "export default {};\n")
    write(repo / "public/logo.txt", "public\n")
    api = repo / "apps/whatsapp-agent"
    write(api / "package.json", '{"scripts":{"build":"fixture","db:generate":"fixture"}}\n')
    write(api / "package-lock.json", '{"lockfileVersion":3}\n')
    write(api / "src/index.ts", "fixture\n")
    worker = repo / "apps/whatsapp-web-worker"
    write(worker / "package.json", '{"scripts":{"build":"fixture"}}\n')
    write(worker / "package-lock.json", '{"lockfileVersion":3}\n')
    write(worker / "scripts/copy-prisma-client.mjs", "// fixture\n")
    write(worker / "src/index.ts", "fixture\n")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "fixture@example.invalid"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Fixture"], cwd=repo, check=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    environment = os.environ.copy()
    environment.update(GIT_AUTHOR_DATE="2026-10-23T00:00:00Z", GIT_COMMITTER_DATE="2026-10-23T00:00:00Z")
    subprocess.run(["git", "commit", "-qm", "fixture"], cwd=repo, check=True, env=environment)
    target = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()

    shims = root / "shims"
    shims.mkdir()
    write(shims / "node", "#!/bin/sh\n[ \"$1\" = --version ] && { echo v20.20.0; exit 0; }\ncase \"${1:-}\" in *copy-prisma-client.mjs) mkdir -p node_modules/.prisma/client; printf 'generated\\n' > node_modules/.prisma/client/index.js; exit 0;; esac\nexit 64\n", 0o755)
    npm = r'''#!/bin/sh
set -eu
if [ "${1:-}" = --version ]; then echo 10.8.2; exit 0; fi
case "$PWD:$*" in
  */apps/whatsapp-web-worker:*ci*)
    mkdir -p node_modules/runtime-package
    printf 'worker-runtime\n' > node_modules/runtime-package/index.js
    ;;
  */apps/whatsapp-web-worker:*build*)
    mkdir -p dist/whatsapp-web-worker/src dist/whatsapp-agent/src
    printf 'console.log("worker fixture");\n' > dist/whatsapp-web-worker/src/index.js
    printf 'shared\n' > dist/whatsapp-agent/src/shared.js
    ;;
  */apps/whatsapp-agent:*db:generate*)
    mkdir -p node_modules/.prisma/client
    printf 'generated\n' > node_modules/.prisma/client/index.js
    ;;
  */apps/whatsapp-agent:*build*)
    mkdir -p dist/inbox
    printf 'console.log("api fixture");\n' > dist/index.js
    printf 'console.log("reconciliation fixture");\n' > dist/inbox/readStateReconciliationBatch.js
    printf 'console.log("storage fixture");\n' > dist/inbox/readStateStore.js
    ;;
  */apps/whatsapp-agent:*ci*)
    mkdir -p node_modules/.bin node_modules/runtime-package
    printf 'runtime\n' > node_modules/runtime-package/index.js
    ln -sf ../runtime-package/index.js node_modules/.bin/runtime-tool
    ;;
  *:*ci*)
    mkdir -p node_modules/.bin node_modules/next/dist/bin
    printf '#!/usr/bin/env node\n' > node_modules/next/dist/bin/next
    chmod 755 node_modules/next/dist/bin/next
    ln -sf ../next/dist/bin/next node_modules/.bin/next
    ;;
  *:*build*)
    mkdir -p .next/static/chunks .next/server
    printf 'fixture-build-id\n' > .next/BUILD_ID
    printf 'asset\n' > .next/static/chunks/app.js
    printf 'server\n' > .next/server/app.js
    ;;
  *) exit 65 ;;
esac
'''
    write(shims / "npm", npm, 0o755)
    environment["PATH"] = f"{shims}:{environment['PATH']}"
    return repo, target, environment


class ReleaseProducerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temp = tempfile.TemporaryDirectory(prefix="converta-release-test-")
        cls.base = Path(cls.temp.name)
        cls.repo, cls.target, cls.env = fixture_repo(cls.base)
        cls.release_id = f"immutable-{cls.target[:8]}-external-20261023T000000Z"
        worktrees = cls.base / "build-worktrees"
        cls.outputs = cls.base / "build-output"; cls.outputs.mkdir()
        cls.releases = cls.base / "releases"; cls.releases.mkdir()
        shared = cls.base / "shared-checkout-parent"
        shared.mkdir()
        shared.chmod(0o775)
        repository = shared / "repository"
        repository.mkdir()
        repository.chmod(0o775)
        staging = cls.base / "staging"; staging.mkdir()
        evidence = cls.base / "evidence"; evidence.mkdir()
        # Retirement deliberately rejects group-writable artifact roots.  Keep
        # this physical fixture deterministic even on developer hosts whose
        # interactive umask is 0002; only the shared checkout remains 0775.
        for protected_root in (worktrees, cls.outputs, cls.releases, staging, evidence):
            protected_root.chmod(0o755)
        def policy_entry(path: Path) -> dict:
            info = path.lstat()
            return {"path": str(path), "ownerUid": info.st_uid, "groupGid": info.st_gid,
                    "allowedModes": [f"0{stat.S_IMODE(info.st_mode):03o}"]}
        cls.root_policy = cls.base / "root-policy.private.json"
        write(cls.root_policy, json.dumps({"schemaVersion": 1, "canonicalRoots": {
            "repository": policy_entry(repository), "worktrees": policy_entry(worktrees),
            "outputs": policy_entry(cls.outputs), "releases": policy_entry(cls.releases),
            "staging": policy_entry(staging), "evidence": [policy_entry(evidence)],
        }}, sort_keys=True) + "\n", 0o600)
        cls.root_policy_sha = hashlib.sha256(cls.root_policy.read_bytes()).hexdigest()
        cls.output_a = cls.outputs / "output-a"
        cls.npm_cache = cls.base / "npm-cache"; cls.npm_cache.mkdir(mode=0o700)
        cls.temporary_root = cls.base / "temporary"; cls.temporary_root.mkdir(mode=0o700)
        cls.capacity = capacity_contract(
            cls.base / "capacity.private.json", cls.base, cls.target, cls.release_id
        )
        command = [sys.executable, str(PRODUCER), "build", "--repo", str(cls.repo),
                   "--target", cls.target, "--release-id", cls.release_id,
                   "--components", COMPONENTS, "--output", str(cls.output_a),
                   "--installed-releases-root", str(cls.releases),
                   "--source-date-epoch", EPOCH,
                   "--capacity-contract", str(cls.capacity),
                   "--root-policy", str(cls.root_policy), "--root-policy-sha256", cls.root_policy_sha]
        command.extend(["--npm-cache-root", str(cls.npm_cache),
                        "--temporary-root", str(cls.temporary_root)])
        args = MODULE.parser().parse_args(command[2:])
        with patch.dict(os.environ, cls.env, clear=True):
            args.handler(args)
        cls.release = cls.output_a / cls.release_id
        cls.package = cls.output_a / f"{cls.release_id}.tar.xz"
        # Preserve the original PENDING lifecycle; a separate operator review
        # records why this authenticated fixture is retained for verification.
        raw = (cls.output_a / "generation-lifecycle.private.json").read_bytes()
        write(cls.output_a / "generation-review.private.json", json.dumps({
            "schemaVersion": 1, "generationId": cls.release_id,
            "lifecycleSha256": hashlib.sha256(raw).hexdigest(),
            "decision": "SANITIZED", "reviewer": "synthetic-test",
            "reason": "derived fixture artifacts sanitized", "evidenceSha256": "a" * 64,
        }) + "\n", 0o600)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temp.cleanup()

    def test_safe_extract_normalizes_directory_modes_under_group_writable_umask(self) -> None:
        with tempfile.TemporaryDirectory(prefix="release-extract-mode-") as directory:
            destination = Path(directory)
            previous = os.umask(0o002)
            try:
                extracted = MODULE.safe_extract(self.package, destination, self.release_id)
            finally:
                os.umask(previous)
            directories = [extracted, *(path for path in extracted.rglob("*")
                                        if path.is_dir() and not path.is_symlink())]
            self.assertTrue(directories)
            self.assertTrue(all(stat.S_IMODE(path.lstat().st_mode) == 0o755
                                for path in directories))

    def test_disposable_build_environment_pins_cache_and_temporary_root(self) -> None:
        with patch.dict(os.environ, {
                "npm_config_cache": "/shared/cache", "TMPDIR": "/shared/tmp",
                "PATH": os.environ["PATH"]}, clear=True):
            environment = MODULE.build_environment(self.npm_cache, self.temporary_root)
        self.assertEqual(environment["npm_config_cache"], str(self.npm_cache))
        self.assertEqual(environment["TMPDIR"], str(self.temporary_root))

    def copy_release(self, name: str) -> Path:
        destination = self.base / name / self.release_id
        destination.parent.mkdir()
        shutil.copytree(self.release, destination, symlinks=True)
        return destination

    def verify(self, root: Path, marker_sha256: str | None = None) -> subprocess.CompletedProcess[str]:
        arguments = ["verify", "--release-root", str(root), "--target", self.target,
                     "--release-id", self.release_id, "--components", COMPONENTS]
        if marker_sha256 is not None:
            arguments.extend(("--deployed-marker-sha256", marker_sha256))
        return invoke(*arguments)

    def verify_contract_overlay(self, root: Path) -> subprocess.CompletedProcess[str]:
        contract = self.output_a / "generation-artifacts.private.json"
        return invoke(
            "verify", "--release-root", str(root), "--target", self.target,
            "--release-id", self.release_id, "--components", COMPONENTS,
            "--artifact-contract", str(contract),
            "--artifact-contract-sha256", hashlib.sha256(contract.read_bytes()).hexdigest(),
        )

    def copy_a959_release(self, name: str) -> tuple[Path, str]:
        destination = self.base / name / MODULE.A959_LEGACY_RELEASE_ID
        destination.parent.mkdir()
        shutil.copytree(self.release, destination, symlinks=True)
        manifest = json.loads((destination / "manifest.json").read_text())
        manifest["releaseId"] = MODULE.A959_LEGACY_RELEASE_ID
        manifest["targetCommit"] = MODULE.A959_LEGACY_TARGET
        (destination / "manifest.json").write_text(
            json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n"
        )
        marker = destination / "DEPLOYED"
        write(marker, '{"state":"DEPLOYED"}\n', 0o600)
        return destination, hashlib.sha256(marker.read_bytes()).hexdigest()

    def verify_a959_overlay(self, root: Path, marker_sha256: str) -> subprocess.CompletedProcess[str]:
        return invoke(
            "verify", "--release-root", str(root), "--target", MODULE.A959_LEGACY_TARGET,
            "--release-id", MODULE.A959_LEGACY_RELEASE_ID, "--components", COMPONENTS,
            "--deployed-marker-sha256", marker_sha256,
            "--legacy-a959-private-data-overlay",
        )

    def copy_f160_release(self, name: str) -> tuple[Path, str]:
        destination = self.base / name / MODULE.F160_LEGACY_RELEASE_ID
        destination.parent.mkdir()
        shutil.copytree(self.release, destination, symlinks=True)
        manifest = json.loads((destination / "manifest.json").read_text())
        manifest["releaseId"] = MODULE.F160_LEGACY_RELEASE_ID
        manifest["targetCommit"] = MODULE.F160_LEGACY_TARGET
        (destination / "manifest.json").write_text(
            json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n"
        )
        marker = destination / "DEPLOYED"
        write(marker, '{"state":"DEPLOYED"}\n', 0o600)
        return destination, hashlib.sha256(marker.read_bytes()).hexdigest()

    def verify_f160_overlay(self, root: Path, marker_sha256: str) -> subprocess.CompletedProcess[str]:
        return invoke(
            "verify", "--release-root", str(root), "--target", MODULE.F160_LEGACY_TARGET,
            "--release-id", MODULE.F160_LEGACY_RELEASE_ID, "--components", COMPONENTS,
            "--deployed-marker-sha256", marker_sha256,
            "--legacy-f160-runtime-cache-overlay",
        )

    def assert_denied(self, result: subprocess.CompletedProcess[str], predicate: str) -> None:
        self.assertEqual(result.returncode, 2, (result.stdout, result.stderr))
        self.assertIn(f"RELEASE_DENY:{predicate}", result.stderr)

    def test_build_once_verify_and_same_payload_packaging_is_reproducible(self) -> None:
        result = self.verify(self.release)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["result"], "RELEASE VERIFIED")
        package_result = invoke("verify", "--package", str(self.package), "--target", self.target,
                                "--release-id", self.release_id, "--components", COMPONENTS)
        self.assertEqual(package_result.returncode, 0, package_result.stderr)
        packaging = self.base / "same-payload-packaging"
        packaging.mkdir()
        tar_a, tar_b = packaging / "a.tar", packaging / "b.tar"
        self.assertEqual(MODULE.write_tar(self.release, tar_a, int(EPOCH)),
                         MODULE.write_tar(self.release, tar_b, int(EPOCH)))
        self.assertEqual(tar_a.read_bytes(), tar_b.read_bytes())
        package_a, package_b = packaging / "a.tar.xz", packaging / "b.tar.xz"
        self.assertEqual(MODULE.compress_tar(tar_a, package_a),
                         MODULE.compress_tar(tar_b, package_b))
        self.assertEqual(package_a.read_bytes(), package_b.read_bytes())
        self.assertEqual(package_a.read_bytes(), self.package.read_bytes())
        manifest_before = (self.release / "manifest.json").read_bytes()
        index_before = (self.release / "index.sha256").read_bytes()
        self.assertEqual(manifest_before, (self.release / "manifest.json").read_bytes())
        self.assertEqual(index_before, (self.release / "index.sha256").read_bytes())
        lifecycle = json.loads((self.output_a / "generation-lifecycle.private.json").read_text())
        self.assertEqual(lifecycle["state"], "COMPLETE")
        self.assertEqual(lifecycle["classification"], "PENDING")
        self.assertEqual(lifecycle["packageSha256"], hashlib.sha256(self.package.read_bytes()).hexdigest())
        self.assertEqual(stat.S_IMODE((self.output_a / "generation-lifecycle.private.json").stat().st_mode), 0o600)
        artifact_contract = json.loads((self.output_a / "generation-artifacts.private.json").read_text())
        self.assertEqual(artifact_contract["schemaVersion"], 1)
        self.assertEqual(artifact_contract["state"], "COMPLETE")
        self.assertEqual({item["class"] for item in artifact_contract["artifacts"]}, {
            "PACKAGE_PRESERVE", "EVIDENCE_PRESERVE", "RELEASE_RUNTIME",
            "DERIVED_WORKTREE", "DERIVED_OUTPUT_RUNTIME", "DERIVED_STAGING",
        })
        self.assertTrue(all("initialIdentity" in item and "observedIdentity" in item
                            for item in artifact_contract["artifacts"]))
        self.assertEqual(artifact_contract["privateDataOverlay"], {
            "path": "api-runtime/.data", "classification": "PRIVATE_DATA_NEVER_RETIRE",
            "state": "ACTIVE_DEPENDENCY", "retirableOn": "NEVER_AUTOMATIC",
        })

    def test_build_produces_compiled_authority_from_typed_pending_request(self) -> None:
        release_id = f"{self.release_id}-temporal"
        output = self.outputs / "output-temporal-authority"
        capacity = capacity_contract(
            self.base / "capacity-temporal.private.json", self.base, self.target, release_id)
        candidate = self.releases / release_id
        request_value = {
            "schemaVersion": 5, "kind": MODULE.PENDING_GATE_KIND,
            "requiredPhases": ["qualification", "admission", "preflight", "activation",
                               "acceptance", "finalize", "retirement"],
            "surface": "INBOX_READ_STATE_V1",
            "persistentRoot": {"path": "/opt/re7online/runtime-data/inbox-read-state",
                               "ownerUid": 1000, "groupGid": 1000, "mode": "0700"},
            "releaseRoots": [{"role": "candidate", "path": str(candidate)},
                             {"role": "rollback", "path": str(self.releases / "rollback")}],
            "reconciliation": {"required": True, "state": "PENDING",
                               "receipt": "/private/aggregate", "operationId": "cutover",
                               "manifest": "/private/manifest",
                               "authorization": "/private/authorization",
                               "authorizationSha256": "1" * 64,
                               "sealReceipt": "/private/seal", "destinationCount": 17},
            "unreconciledReleaseDependencies": [],
            "externalAdmissionAuthority": {
                "path": "/private/external", "sha256": "2" * 64,
                "operationId": "provision", "provisionReceiptSha256": "3" * 64,
                "ownerAuthorizationSha256": "4" * 64,
                "materializationRequestSha256": "5" * 64,
                "materializerSha256": "6" * 64},
            "candidateIdentity": {"generationId": release_id,
                                  "targetCommit": self.target},
            "cutover": {
                "mode": "FIRST_RELEASE_LOCAL_TO_DURABLE_V1",
                "runner": {"path": str(candidate / MODULE.COMPILED_RELATIVE_PATHS["runner"]),
                           "relativePath": MODULE.COMPILED_RELATIVE_PATHS["runner"],
                           "state": MODULE.PENDING_COMPILED_STATE},
                "candidateStorage": {
                    "path": str(candidate / MODULE.COMPILED_RELATIVE_PATHS["candidateStorage"]),
                    "relativePath": MODULE.COMPILED_RELATIVE_PATHS["candidateStorage"],
                    "state": MODULE.PENDING_COMPILED_STATE},
                "pm2": {"candidate": {}, "rollback": {}},
                "rollbackCompatibility": {"path": "/private/rollback", "sha256": "7" * 64},
            },
        }
        request = self.base / "pending-temporal-build.private.json"
        write(request, json.dumps(request_value, sort_keys=True,
                                  separators=(",", ":")) + "\n", 0o600)
        request_sha = hashlib.sha256(request.read_bytes()).hexdigest()
        admission, admission_sha = build_admission(
            self.base / "admission-temporal.private.json", capacity,
            self.target, release_id, self.releases)
        arguments = [
            "build", "--repo", str(self.repo), "--target", self.target,
            "--release-id", release_id, "--generation-id", release_id,
            "--components", COMPONENTS,
            "--output", str(output), "--installed-releases-root", str(self.releases),
            "--source-date-epoch", EPOCH, "--capacity-contract", str(capacity),
            "--admission-report", str(admission),
            "--admission-report-sha256", admission_sha,
            "--root-policy", str(self.root_policy), "--root-policy-sha256", self.root_policy_sha,
            "--npm-cache-root", str(self.npm_cache), "--temporary-root", str(self.temporary_root),
            "--durable-persistence-request", str(request),
            "--durable-persistence-request-sha256", request_sha,
        ]
        parsed = MODULE.parser().parse_args(arguments)
        parsed._test_consumer_releases_root = self.releases
        with patch.dict(os.environ, self.env, clear=True), \
                patch.object(MODULE, "CONSUMER_RELEASES_ROOT", self.releases):
            parsed.handler(parsed)
        manifest = json.loads((output / release_id / "manifest.json").read_text())
        self.assertEqual(manifest["schemaVersion"], 2)
        self.assertEqual(manifest["durablePersistence"]["sourceAdmissionRequestSha256"],
                         request_sha)
        for label, relative in MODULE.COMPILED_RELATIVE_PATHS.items():
            self.assertEqual(manifest["durablePersistence"]["artifacts"][label]["sha256"],
                             hashlib.sha256((output / release_id / relative).read_bytes()).hexdigest())
        verified = invoke_in_process(
            "verify", "--package", str(output / f"{release_id}.tar.xz"),
            "--target", self.target, "--release-id", release_id, "--components", COMPONENTS,
            "--durable-persistence-request", str(request),
            "--durable-persistence-request-sha256", request_sha,
            consumer_root=self.releases)
        self.assertEqual(verified.returncode, 0, verified.stderr)
        lifecycle = output / "generation-lifecycle.private.json"
        write(output / "generation-review.private.json", json.dumps({
            "schemaVersion": 1, "generationId": release_id,
            "lifecycleSha256": hashlib.sha256(lifecycle.read_bytes()).hexdigest(),
            "decision": "SANITIZED", "reviewer": "synthetic-test",
            "reason": "temporal authority fixture closed", "evidenceSha256": "a" * 64,
        }) + "\n", 0o600)

    def test_build_requires_the_exact_open_admission_lifecycle_capacity_and_gate(self) -> None:
        release_id = f"{self.release_id}-authority-chain"
        output = self.outputs / "authority-chain-output"
        capacity = capacity_contract(
            self.base / "authority-chain-capacity.private.json",
            self.base, self.target, release_id)
        candidate = MODULE.CONSUMER_RELEASES_ROOT / release_id
        def gate(path: Path, operation: str) -> tuple[Path, str]:
            value = {
                "schemaVersion": 5, "kind": MODULE.PENDING_GATE_KIND,
                "requiredPhases": ["qualification", "admission", "preflight", "activation",
                                   "acceptance", "finalize", "retirement"],
                "surface": "INBOX_READ_STATE_V1",
                "persistentRoot": {"path": "/private/read-state", "ownerUid": os.geteuid(),
                                   "groupGid": os.getegid(), "mode": "0700"},
                "releaseRoots": [{"role": "candidate", "path": str(candidate)},
                                 {"role": "rollback", "path": "/private/rollback"}],
                "reconciliation": {"required": True, "state": "PENDING",
                    "receipt": "/private/receipt", "operationId": operation,
                    "manifest": "/private/manifest", "authorization": "/private/auth",
                    "authorizationSha256": "1" * 64, "sealReceipt": "/private/seal",
                    "destinationCount": 1},
                "unreconciledReleaseDependencies": [],
                "externalAdmissionAuthority": {"path": "/private/external", "sha256": "2" * 64,
                    "operationId": "provision", "provisionReceiptSha256": "3" * 64,
                    "ownerAuthorizationSha256": "4" * 64,
                    "materializationRequestSha256": "5" * 64,
                    "materializerSha256": "6" * 64},
                "candidateIdentity": {"generationId": release_id, "targetCommit": self.target},
                "cutover": {"mode": "FIRST_RELEASE_LOCAL_TO_DURABLE_V1",
                    "runner": {"path": str(candidate / MODULE.COMPILED_RELATIVE_PATHS["runner"]),
                               "relativePath": MODULE.COMPILED_RELATIVE_PATHS["runner"],
                               "state": MODULE.PENDING_COMPILED_STATE},
                    "candidateStorage": {
                        "path": str(candidate / MODULE.COMPILED_RELATIVE_PATHS["candidateStorage"]),
                        "relativePath": MODULE.COMPILED_RELATIVE_PATHS["candidateStorage"],
                        "state": MODULE.PENDING_COMPILED_STATE},
                    "pm2": {"candidate": {}, "rollback": {}},
                    "rollbackCompatibility": {"path": "/private/rollback", "sha256": "7" * 64}}}
            write(path, json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n", 0o600)
            return path, hashlib.sha256(path.read_bytes()).hexdigest()
        first_gate, first_sha = gate(self.base / "authority-chain-gate.private.json", "first")
        second_gate, second_sha = gate(self.base / "authority-chain-gate-other.private.json", "other")
        base = ["build", "--repo", str(self.repo), "--target", self.target,
                "--release-id", release_id, "--components", COMPONENTS,
                "--output", str(output), "--installed-releases-root", str(self.releases),
                "--source-date-epoch", EPOCH, "--capacity-contract", str(capacity),
                "--root-policy", str(self.root_policy), "--root-policy-sha256", self.root_policy_sha,
                "--npm-cache-root", str(self.npm_cache), "--temporary-root", str(self.temporary_root),
                "--durable-persistence-request", str(first_gate),
                "--durable-persistence-request-sha256", first_sha]
        arguments = prepare_build_args(base)
        parsed = ORIGINAL_RELEASE_PARSER().parse_args(arguments)
        self.assertEqual(MODULE.validate_build_admission(parsed), MODULE.CONSUMER_RELEASES_ROOT)
        self.assertFalse(output.exists())
        report_raw = parsed.admission_report.read_bytes()
        lifecycle_raw = parsed.builder_lifecycle.read_bytes()
        capacity_raw = capacity.read_bytes()
        alternate = json.loads(report_raw)
        alternate["schemaVersion"] = 2
        write(parsed.admission_report,
              json.dumps(alternate, sort_keys=True, separators=(",", ":")) + "\n", 0o600)
        parsed.admission_report_sha256 = hashlib.sha256(parsed.admission_report.read_bytes()).hexdigest()
        with self.assertRaisesRegex(MODULE.Denied, "build_builder_lifecycle_binding"):
            MODULE.validate_build_admission(parsed)
        parsed.admission_report.write_bytes(report_raw)
        parsed.admission_report_sha256 = hashlib.sha256(report_raw).hexdigest()
        parsed.durable_persistence_request = second_gate
        parsed.durable_persistence_request_sha256 = second_sha
        with self.assertRaisesRegex(MODULE.Denied, "build_admission_gate_binding"):
            MODULE.validate_build_admission(parsed)
        parsed.durable_persistence_request = first_gate
        parsed.durable_persistence_request_sha256 = first_sha
        capacity.write_bytes(capacity_raw + b"{}\n")
        with self.assertRaisesRegex(MODULE.Denied, "build_admission_capacity_binding"):
            MODULE.validate_build_admission(parsed)
        capacity.write_bytes(capacity_raw)
        changed = json.loads(lifecycle_raw); changed["generationId"] = "immutable-other"
        write(parsed.builder_lifecycle,
              json.dumps(changed, sort_keys=True, separators=(",", ":")) + "\n", 0o600)
        parsed.builder_lifecycle_sha256 = hashlib.sha256(parsed.builder_lifecycle.read_bytes()).hexdigest()
        with self.assertRaisesRegex(MODULE.Denied, "build_builder_lifecycle_binding"):
            MODULE.validate_build_admission(parsed)
        self.assertFalse(output.exists())
        with self.assertRaises(SystemExit):
            ORIGINAL_RELEASE_PARSER().parse_args(base)

    def real_admission_open(self, release_id: str, gate: Path, gate_sha: str,
                            consumer_root: Path):
        fixture = ADMISSION_TEST.AdmissionTests("test_valid_admission_materializes_atomic_private_control_plane")
        fixture.setUp(); self.addCleanup(fixture.tearDown)
        fixture.target = self.target; fixture.release = release_id; fixture.generation = release_id
        fixture._write_operational_authorities()
        persistent = fixture.base / "remote-runtime" / "inbox-read-state"
        external_path, external_result, external_plan, external_request_sha = \
            fixture.external_admission_fixture(persistent)
        external_value = json.loads(external_path.read_text())
        persistent.rmdir(); persistent.parent.rmdir()
        gate_value = json.loads(gate.read_text())
        authorization = fixture.private / "cutover-authorization.private.json"
        reconciliation = gate_value["reconciliation"]
        write(authorization, json.dumps({"schemaVersion": 1,
            "kind": "CONVERTA_INBOX_READ_STATE_CUTOVER_AUTHORIZATION_V1",
            "operationId": reconciliation["operationId"], "entries": [{}],
            "manifestPath": reconciliation["manifest"],
            "aggregateReceiptPath": reconciliation["receipt"],
            "sealReceiptPath": reconciliation["sealReceipt"]},
            sort_keys=True, separators=(",", ":")) + "\n", 0o600)
        gate_value["persistentRoot"] = external_plan["root"]
        gate_value["reconciliation"]["authorization"] = str(authorization)
        gate_value["reconciliation"]["authorizationSha256"] = \
            hashlib.sha256(authorization.read_bytes()).hexdigest()
        gate_value["externalAdmissionAuthority"] = {
            "path": str(external_path),
            "sha256": external_result["externalAdmissionAuthoritySha256"],
            "operationId": external_plan["operationId"],
            "provisionReceiptSha256": external_result["provisionReceiptSha256"],
            "ownerAuthorizationSha256": external_value["provisioningAuthority"][
                "ownerAuthorizationSha256"],
            "materializationRequestSha256": external_request_sha,
            "materializerSha256": external_result["materializerSha256"]}
        write(gate, json.dumps(gate_value, sort_keys=True, separators=(",", ":")) + "\n", 0o600)
        gate_sha = hashlib.sha256(gate.read_bytes()).hexdigest()
        builder_root = fixture.base / "builder-root"
        custody = fixture.private
        roots = {key: str(builder_root / name) for key, name in {
            "worktrees": "build-worktrees", "outputs": "build-output", "releases": "releases",
            "staging": "staging", "cache": "npm-cache", "temporary": "temporary",
            "auxiliary": "auxiliary"}.items()}
        contract = {"schemaVersion": 2, "admissionRequired": True,
            "generationId": release_id, "releaseId": release_id, "targetCommit": self.target,
            "repository": str(self.repo), "disposableRoot": str(builder_root),
            "custodyRoot": str(custody), "ownerUid": os.geteuid(), "groupGid": os.getegid(),
            "rootMode": "0700", "budget": {"requiredFreeBytes": 1,
                "requiredFreeInodes": 1, "operationalReserveBytes": 1,
                "operationalReserveInodes": 1}, "roots": roots,
            "worktreePath": str(Path(roots["worktrees"]) / "source"),
            "locks": {"lifecycle": str(custody / "builder-lifecycle.lock"),
                      "writer": str(custody / "builder-writer.lock")}, "protectedPaths": []}
        write(fixture.paths["contract"],
              json.dumps(contract, sort_keys=True, separators=(",", ":")) + "\n", 0o600)
        contract_sha = hashlib.sha256(fixture.paths["contract"].read_bytes()).hexdigest()
        capacity = fixture.private / "capacity-composed.private.json"
        capacity_contract(capacity, builder_root, self.target, release_id)
        release_control = next(item for item in fixture.controls
                               if item["role"] == "converta-release")
        Path(release_control["sourcePath"]).write_bytes(PRODUCER.read_bytes())
        release_control["sourceSha256"] = hashlib.sha256(PRODUCER.read_bytes()).hexdigest()
        value = fixture.request()
        value.update(schemaVersion=4, components=["api", "frontend"],
                     finalRoot=str(fixture.private / "admitted-v4-composed"),
                     preparationReservationRoot=str(fixture.private),
                     preparationProducerArtifacts=fixture.producer_artifacts(),
                     consumerReleasesRoot=str(consumer_root),
                     capacityContract={"path": str(capacity),
                                       "sha256": hashlib.sha256(capacity.read_bytes()).hexdigest()},
                     durablePersistence={"request": str(gate), "requestSha256": gate_sha})
        value["preparationArtifacts"] = [{"path": str(fixture.private / "future/archive.tar"),
            "scope": "api,frontend:composed", "owner": "release-owner", "budgetBytes": 4096,
            "budgetInodes": 1, "protection": "DERIVED_WITH_AUTHORITY",
            "authority": {"path": str(fixture.paths["contract"]), "sha256": contract_sha},
            "terminalDisposition": "SANITIZE_AFTER_USE", "equivalenceSha256": "b" * 64,
            "operation": {"name": "pack", "kind": "tar", "artifactIndex": 0,
                          "predictedBytes": 4096, "predictedInodes": 1}}]
        with patch.object(ADMISSION, "CANONICAL_CONSUMER_RELEASES_ROOT", str(consumer_root)):
            errors, controls, template_info, producer = ADMISSION.validate_request(value)
            self.assertEqual(errors, [])
            ADMISSION.materialize(value, controls, template_info, producer)
        report = Path(value["finalRoot"]) / "admission-report.private.json"
        report_sha = hashlib.sha256(report.read_bytes()).hexdigest()
        open_args = type("OpenArgs", (), {"contract": fixture.paths["contract"],
            "contract_sha256": contract_sha, "lifecycle_sha256": None,
            "root_policy": self.root_policy, "root_policy_sha256": self.root_policy_sha,
            "admission_report": report, "admission_report_sha256": report_sha})()
        with patch.object(BUILDER, "durable_root_authority", return_value={"fixture": True}):
            opened = BUILDER.open_generation(open_args)
        lifecycle = custody / "disposable-builder.lifecycle.private.json"
        self.assertEqual(opened["state"], "OPEN")
        worktree = Path(contract["worktreePath"])
        subprocess.run(["git", "clone", "-q", str(self.repo), str(worktree)], check=True)
        def policy_entry(path: Path) -> dict[str, object]:
            info = path.lstat()
            return {"path": str(path), "ownerUid": info.st_uid, "groupGid": info.st_gid,
                    "allowedModes": [f"0{stat.S_IMODE(info.st_mode):03o}"]}
        policy = custody / "build-root-policy.private.json"
        write(policy, json.dumps({"schemaVersion": 1, "canonicalRoots": {
            "repository": policy_entry(self.repo.parent),
            "worktrees": policy_entry(Path(roots["worktrees"])),
            "outputs": policy_entry(Path(roots["outputs"])),
            "releases": policy_entry(Path(roots["releases"])),
            "staging": policy_entry(Path(roots["staging"])),
            "evidence": [policy_entry(custody)]}}, sort_keys=True) + "\n", 0o600)
        return (fixture, contract, capacity, report, report_sha, lifecycle, policy, worktree,
                gate_sha, gate_value)

    def test_external_handoff_v5_successor_reaches_zero_action_retirement_prepare(self) -> None:
        retirement = ROOT / "scripts/generation-retirement.py"
        bind = lambda path: {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        with tempfile.TemporaryDirectory(prefix="external-handoff-v5-") as directory:
            receiver = Path(directory)
            roots = {}
            for name in ("repository", "worktrees", "outputs", "releases", "staging", "evidence"):
                roots[name] = receiver / name
                roots[name].mkdir(mode=0o700)
            def entry(path):
                info = path.lstat()
                return {"path": str(path), "ownerUid": info.st_uid,
                        "groupGid": info.st_gid, "allowedModes": ["0700"]}
            receiver_policy = receiver / "evidence/receiver-policy.private.json"
            write(receiver_policy, json.dumps({"schemaVersion": 1, "canonicalRoots": {
                "repository": entry(roots["repository"]),
                "worktrees": entry(roots["worktrees"]),
                "outputs": entry(roots["outputs"]), "releases": entry(roots["releases"]),
                "staging": entry(roots["staging"]), "evidence": [entry(roots["evidence"])],
            }}, sort_keys=True) + "\n", 0o600)
            release_id = f"{self.release_id}-handoff-v5"
            installed = roots["releases"] / release_id
            gate_value = {
                "schemaVersion": 5, "kind": MODULE.PENDING_GATE_KIND,
                "requiredPhases": ["qualification", "admission", "preflight", "activation",
                                   "acceptance", "finalize", "retirement"],
                "surface": "INBOX_READ_STATE_V1",
                "persistentRoot": {"path": str(receiver / "runtime-data/inbox-read-state"),
                                   "ownerUid": os.getuid(), "groupGid": os.getgid(), "mode": "0700"},
                "releaseRoots": [{"role": "candidate", "path": str(installed)},
                                 {"role": "rollback", "path": str(roots["releases"] / "rollback")}],
                "reconciliation": {"required": True, "state": "PENDING",
                                   "receipt": str(roots["evidence"] / "aggregate"),
                                   "operationId": "handoff-v5", "manifest": str(roots["evidence"] / "manifest"),
                                   "authorization": str(roots["evidence"] / "authorization"),
                                   "authorizationSha256": "1" * 64,
                                   "sealReceipt": str(roots["evidence"] / "seal"), "destinationCount": 1},
                "unreconciledReleaseDependencies": [],
                "externalAdmissionAuthority": {"path": str(roots["evidence"] / "external"),
                    "sha256": "2" * 64, "operationId": "provision",
                    "provisionReceiptSha256": "3" * 64, "ownerAuthorizationSha256": "4" * 64,
                    "materializationRequestSha256": "5" * 64, "materializerSha256": "6" * 64},
                "candidateIdentity": {"generationId": release_id, "targetCommit": self.target},
                "cutover": {"mode": "FIRST_RELEASE_LOCAL_TO_DURABLE_V1",
                    "runner": {"path": str(installed / MODULE.COMPILED_RELATIVE_PATHS["runner"]),
                               "relativePath": MODULE.COMPILED_RELATIVE_PATHS["runner"],
                               "state": MODULE.PENDING_COMPILED_STATE},
                    "candidateStorage": {
                        "path": str(installed / MODULE.COMPILED_RELATIVE_PATHS["candidateStorage"]),
                        "relativePath": MODULE.COMPILED_RELATIVE_PATHS["candidateStorage"],
                        "state": MODULE.PENDING_COMPILED_STATE},
                    "pm2": {"candidate": {}, "rollback": {}},
                    "rollbackCompatibility": {"path": str(roots["evidence"] / "rollback"),
                                               "sha256": "7" * 64}},
            }
            gate = roots["evidence"] / "gate-v5.private.json"
            write(gate, json.dumps(gate_value, sort_keys=True, separators=(",", ":")) + "\n", 0o600)
            gate_sha = bind(gate)["sha256"]
            (admission_fixture, disposable_contract_value, capacity, admission, admission_sha,
             disposable_lifecycle, builder_policy, worktree, gate_sha,
             gate_value) = self.real_admission_open(
                 release_id, gate, gate_sha, roots["releases"])
            builder_root = Path(disposable_contract_value["disposableRoot"])
            custody = Path(disposable_contract_value["custodyRoot"])
            receiver_policy_value = json.loads(receiver_policy.read_text())
            receiver_policy_value["canonicalRoots"]["evidence"].append(entry(custody))
            write(receiver_policy, json.dumps(receiver_policy_value, sort_keys=True) + "\n", 0o600)
            output = Path(disposable_contract_value["roots"]["outputs"]) / "output-handoff-v5"
            arguments = ["build", "--repo", str(worktree), "--target", self.target,
                "--release-id", release_id, "--generation-id", release_id,
                "--components", COMPONENTS, "--output", str(output),
                "--installed-releases-root", disposable_contract_value["roots"]["releases"],
                "--source-date-epoch", EPOCH,
                "--capacity-contract", str(capacity), "--root-policy", str(builder_policy),
                "--admission-report", str(admission),
                "--admission-report-sha256", admission_sha,
                "--builder-lifecycle", str(disposable_lifecycle),
                "--builder-lifecycle-sha256", bind(disposable_lifecycle)["sha256"],
                "--root-policy-sha256", bind(builder_policy)["sha256"],
                "--npm-cache-root", disposable_contract_value["roots"]["cache"],
                "--temporary-root", disposable_contract_value["roots"]["temporary"],
                "--durable-persistence-request", str(gate),
                "--durable-persistence-request-sha256", gate_sha]
            def replaced(flag: str, path: Path, sha_flag: str | None = None):
                changed = list(arguments)
                changed[changed.index(flag) + 1] = str(path)
                if sha_flag is not None:
                    changed[changed.index(sha_flag) + 1] = bind(path)["sha256"]
                return ORIGINAL_RELEASE_PARSER().parse_args(changed)
            def validate(parsed_arguments):
                with patch.object(MODULE, "CONSUMER_RELEASES_ROOT", roots["releases"]):
                    return MODULE.validate_build_admission(parsed_arguments)
            alternate_gate = custody / "alternate-gate-v5.private.json"
            shutil.copyfile(gate, alternate_gate); alternate_gate.chmod(0o600)
            with self.assertRaisesRegex(MODULE.Denied, "build_admission_gate_binding"):
                validate(replaced(
                    "--durable-persistence-request", alternate_gate,
                    "--durable-persistence-request-sha256"))
            alternate_report = custody / "alternate-admission-report.private.json"
            alternate_report_value = json.loads(admission.read_text())
            alternate_report_value["substituted"] = True
            write(alternate_report, json.dumps(alternate_report_value, sort_keys=True,
                separators=(",", ":")) + "\n", 0o600)
            with self.assertRaisesRegex(MODULE.Denied, "build_builder_lifecycle_binding"):
                validate(replaced(
                    "--admission-report", alternate_report, "--admission-report-sha256"))
            alternate_capacity = custody / "alternate-capacity.private.json"
            shutil.copyfile(capacity, alternate_capacity); alternate_capacity.chmod(0o600)
            with self.assertRaisesRegex(MODULE.Denied, "build_admission_capacity_binding"):
                validate(replaced("--capacity-contract", alternate_capacity))
            incomplete = list(arguments)
            lifecycle_index = incomplete.index("--builder-lifecycle")
            del incomplete[lifecycle_index:lifecycle_index + 2]
            lifecycle_sha_index = incomplete.index("--builder-lifecycle-sha256")
            del incomplete[lifecycle_sha_index:lifecycle_sha_index + 2]
            with self.assertRaises(SystemExit):
                ORIGINAL_RELEASE_PARSER().parse_args(incomplete)
            self.assertFalse(output.exists())
            parsed = ORIGINAL_RELEASE_PARSER().parse_args(arguments)
            with patch.dict(os.environ, self.env, clear=True), \
                    patch.object(MODULE, "CONSUMER_RELEASES_ROOT", roots["releases"]):
                parsed.handler(parsed)
            producer_lifecycle = output / "generation-lifecycle.private.json"
            write(output / "generation-review.private.json", json.dumps({
                "schemaVersion": 1, "generationId": release_id,
                "lifecycleSha256": hashlib.sha256(producer_lifecycle.read_bytes()).hexdigest(),
                "decision": "SANITIZED", "reviewer": "synthetic-test",
                "reason": "external handoff V5 fixture closed",
                "evidenceSha256": "a" * 64,
            }) + "\n", 0o600)
            produced_package = output / f"{release_id}.tar.xz"
            export_root = custody / "exported"; export_root.mkdir(mode=0o700)
            export_sources = {
                "package": produced_package,
                "manifest": output / release_id / "manifest.json",
                "index": output / release_id / "index.sha256",
                "generation-contract": output / "generation-artifacts.private.json",
                "generation-lifecycle": producer_lifecycle,
            }
            export_request = custody / "export-request.private.json"
            export_value = {"schemaVersion": 1, "generationId": release_id,
                "contractSha256": bind(admission_fixture.paths["contract"])["sha256"],
                "outcome": "SUCCESS", "artifacts": [
                    {"name": name, "source": str(source),
                     "destination": str(export_root / source.name),
                     "sha256": bind(source)["sha256"]}
                    for name, source in export_sources.items()]}
            write(export_request, json.dumps(export_value, sort_keys=True,
                separators=(",", ":")) + "\n", 0o600)
            export_args = type("ExportArgs", (), {
                "contract": admission_fixture.paths["contract"],
                "contract_sha256": bind(admission_fixture.paths["contract"])["sha256"],
                "lifecycle_sha256": bind(disposable_lifecycle)["sha256"],
                "export_request": export_request,
                "export_request_sha256": bind(export_request)["sha256"]})()
            exported_result = BUILDER.export_generation(export_args)
            self.assertEqual(exported_result["state"], "EXPORTED")
            package = export_root / produced_package.name
            installed_result = invoke_in_process("install", "--package", str(package), "--target", self.target,
                "--release-id", release_id, "--components", COMPONENTS,
                "--installed-releases-root", str(roots["releases"]),
                "--root-policy", str(receiver_policy),
                "--root-policy-sha256", bind(receiver_policy)["sha256"],
                "--durable-persistence-request", str(gate),
                "--durable-persistence-request-sha256", gate_sha,
                consumer_root=roots["releases"])
            self.assertEqual(installed_result.returncode, 0, installed_result.stderr)
            installation = roots["evidence"] / "installation.private.json"
            write(installation, installed_result.stdout, 0o600)
            copied_builder_policy = roots["evidence"] / "build-root-policy.private.json"
            shutil.copyfile(builder_policy, copied_builder_policy)
            copied_builder_policy.chmod(0o600)
            copied_contract = export_root / "generation-artifacts.private.json"
            copied_lifecycle = export_root / "generation-lifecycle.private.json"
            export_receipt = custody / "disposable-builder.export-receipt.private.json"
            disposable_contract = admission_fixture.paths["contract"]
            disposable_lifecycle_value = json.loads(disposable_lifecycle.read_text())
            root_identity = disposable_lifecycle_value["rootIdentity"]
            retained_entries, retained_totals = BUILDER.inventory(builder_root)
            base_handoff = roots["evidence"] / "handoff-schema3.private.json"
            base_value = {"schemaVersion": 3, "builderPolicy": bind(copied_builder_policy),
                "contract": bind(copied_contract), "lifecycle": bind(copied_lifecycle),
                "disposableContract": bind(disposable_contract),
                "disposableLifecycle": bind(disposable_lifecycle), "exportReceipt": bind(export_receipt),
                "retentionDebt": {"state": "PENDING_RETENTION_DEBT", "generationId": release_id,
                    "targetCommit": self.target, "disposableRoot": str(builder_root),
                    "rootIdentity": root_identity, "custodyRoot": str(custody),
                    "retainedBytes": retained_totals["allocatedBytes"],
                    "retainedInodes": retained_totals["allocatedInodes"],
                    "preservedPaths": [str(builder_root)]},
                "installation": bind(installation), "packagePath": str(package),
                "canonicalVerifierSha256": bind(PRODUCER)["sha256"]}
            write(base_handoff, json.dumps(base_value, sort_keys=True, separators=(",", ":")) + "\n", 0o600)

            def retirement_run(command, *extra):
                return subprocess.run([sys.executable, str(retirement), command, *map(str, extra)],
                                      text=True, capture_output=True)
            original = retirement_run("verify-external-handoff", "--handoff", base_handoff,
                "--handoff-sha256", bind(base_handoff)["sha256"], "--root-policy", receiver_policy,
                "--root-policy-sha256", bind(receiver_policy)["sha256"])
            self.assertEqual(original.returncode, 2, original.stderr)
            self.assertIn("release_manifest_durable_persistence_binding", original.stderr)
            wrong_sha = retirement_run("materialize-external-handoff-v5", "--handoff", base_handoff,
                "--handoff-sha256", bind(base_handoff)["sha256"],
                "--durable-persistence-request", gate, "--durable-persistence-request-sha256", "0" * 64,
                "--root-policy", receiver_policy, "--root-policy-sha256", bind(receiver_policy)["sha256"],
                "--output", roots["evidence"] / "wrong-sha.private.json")
            self.assertEqual(wrong_sha.returncode, 2, wrong_sha.stderr)
            self.assertIn("private_hash", wrong_sha.stderr)
            for label, mutation in (
                ("generation", lambda value: value["candidateIdentity"].update(generationId="other")),
                ("target", lambda value: value["candidateIdentity"].update(targetCommit="f" * 40)),
            ):
                altered = json.loads(json.dumps(gate_value)); mutation(altered)
                altered_gate = roots["evidence"] / f"{label}-gate.private.json"
                write(altered_gate, json.dumps(altered, sort_keys=True, separators=(",", ":")) + "\n", 0o600)
                denied = retirement_run("materialize-external-handoff-v5", "--handoff", base_handoff,
                    "--handoff-sha256", bind(base_handoff)["sha256"],
                    "--durable-persistence-request", altered_gate,
                    "--durable-persistence-request-sha256", bind(altered_gate)["sha256"],
                    "--root-policy", receiver_policy,
                    "--root-policy-sha256", bind(receiver_policy)["sha256"],
                    "--output", roots["evidence"] / f"{label}-successor.private.json")
                self.assertEqual(denied.returncode, 2, denied.stderr)
                self.assertIn("external_handoff_durable_identity", denied.stderr)
            divergent = json.loads(json.dumps(gate_value))
            divergent["externalAdmissionAuthority"]["materializerSha256"] = "9" * 64
            divergent_gate = roots["evidence"] / "divergent-compiled-gate.private.json"
            write(divergent_gate, json.dumps(divergent, sort_keys=True, separators=(",", ":")) + "\n", 0o600)
            incompatible = retirement_run("materialize-external-handoff-v5", "--handoff", base_handoff,
                "--handoff-sha256", bind(base_handoff)["sha256"],
                "--durable-persistence-request", divergent_gate,
                "--durable-persistence-request-sha256", bind(divergent_gate)["sha256"],
                "--root-policy", receiver_policy, "--root-policy-sha256", bind(receiver_policy)["sha256"],
                "--output", roots["evidence"] / "divergent-successor.private.json")
            self.assertEqual(incompatible.returncode, 2, incompatible.stderr)
            self.assertIn("external_handoff_durable_compiled_authority", incompatible.stderr)
            bad_base_value = json.loads(json.dumps(base_value))
            bad_base_value["canonicalVerifierSha256"] = "0" * 64
            bad_base = roots["evidence"] / "bad-verifier-handoff.private.json"
            write(bad_base, json.dumps(bad_base_value, sort_keys=True, separators=(",", ":")) + "\n", 0o600)
            bad_verifier = retirement_run("materialize-external-handoff-v5", "--handoff", bad_base,
                "--handoff-sha256", bind(bad_base)["sha256"],
                "--durable-persistence-request", gate, "--durable-persistence-request-sha256", gate_sha,
                "--root-policy", receiver_policy, "--root-policy-sha256", bind(receiver_policy)["sha256"],
                "--output", roots["evidence"] / "bad-verifier-successor.private.json")
            self.assertEqual(bad_verifier.returncode, 2, bad_verifier.stderr)
            self.assertIn("legacy_verifier_identity", bad_verifier.stderr)
            successor = roots["evidence"] / "handoff-v5.private.json"
            produced = retirement_run("materialize-external-handoff-v5", "--handoff", base_handoff,
                "--handoff-sha256", bind(base_handoff)["sha256"],
                "--durable-persistence-request", gate, "--durable-persistence-request-sha256", gate_sha,
                "--root-policy", receiver_policy, "--root-policy-sha256", bind(receiver_policy)["sha256"],
                "--output", successor)
            self.assertEqual(produced.returncode, 0, produced.stderr)
            verified = retirement_run("verify-external-handoff", "--handoff", successor,
                "--handoff-sha256", bind(successor)["sha256"], "--root-policy", receiver_policy,
                "--root-policy-sha256", bind(receiver_policy)["sha256"])
            self.assertEqual(verified.returncode, 0, verified.stderr)
            manifest_path = installed / "manifest.json"
            manifest_raw = manifest_path.read_bytes()
            manifest_mode = stat.S_IMODE(manifest_path.stat().st_mode)
            manifest_path.chmod(0o644); manifest_path.write_bytes(manifest_raw + b"\n")
            tampered = retirement_run("verify-external-handoff", "--handoff", successor,
                "--handoff-sha256", bind(successor)["sha256"], "--root-policy", receiver_policy,
                "--root-policy-sha256", bind(receiver_policy)["sha256"])
            self.assertEqual(tampered.returncode, 2, tampered.stderr)
            self.assertIn("external_handoff_manifest", tampered.stderr)
            manifest_path.write_bytes(manifest_raw); manifest_path.chmod(manifest_mode)
            wrong_scope = invoke("verify", "--release-root", str(installed), "--target", self.target,
                "--release-id", release_id, "--components", "api",
                "--durable-persistence-request", str(gate),
                "--durable-persistence-request-sha256", gate_sha)
            self.assertEqual(wrong_scope.returncode, 2, wrong_scope.stderr)
            self.assertIn("RELEASE_DENY:components", wrong_scope.stderr)
            repeated = retirement_run("materialize-external-handoff-v5", "--handoff", base_handoff,
                "--handoff-sha256", bind(base_handoff)["sha256"],
                "--durable-persistence-request", gate, "--durable-persistence-request-sha256", gate_sha,
                "--root-policy", receiver_policy, "--root-policy-sha256", bind(receiver_policy)["sha256"],
                "--output", successor)
            self.assertEqual(repeated.returncode, 2, repeated.stderr)
            self.assertIn("evidence_destination_exists", repeated.stderr)

            writer_lock = roots["outputs"] / ".generation-build.lock"
            write(writer_lock, "", 0o600)
            materialized = retirement_run("materialize-external-retirement", "--handoff", successor,
                "--handoff-sha256", bind(successor)["sha256"], "--root-policy", receiver_policy,
                "--root-policy-sha256", bind(receiver_policy)["sha256"])
            self.assertEqual(materialized.returncode, 0, materialized.stderr)
            projection = json.loads(materialized.stdout)
            graph = roots["evidence"] / "graph.private.json"
            previous = roots["releases"] / "previous"; previous.mkdir()
            graph_value = {"activeReleases": [previous.name], "rollbackReleases": [previous.name],
                "transitiveReturnReleases": [], "candidateReleases": [release_id],
                "installedVerifiedReleases": [release_id], "supersededCandidates": []}
            write(graph, json.dumps(graph_value), 0o600)
            pm2 = roots["evidence"] / "pm2"; write(pm2, "#!/bin/sh\nprintf '[]\\n'\n", 0o700)
            dump = roots["evidence"] / "dump.pm2"; write(dump, "[]\n", 0o600)
            current = receiver / "current-api"; current.symlink_to(previous)
            control = roots["evidence"] / "control.py"; write(control, "# fixture\n", 0o600)
            parsed_policy = json.loads(receiver_policy.read_text())["canonicalRoots"]
            root_paths = {key: ([item["path"] for item in value] if key == "evidence" else value["path"])
                          for key, value in parsed_policy.items()}
            operational = roots["evidence"] / "operational.private.json"
            write(operational, json.dumps({"schemaVersion": 2, "generationId": release_id,
                "releaseId": release_id, "targetCommit": self.target,
                "gitRepository": root_paths["repository"], "canonicalRoots": root_paths,
                "currentPaths": [str(previous)], "pm2LivePaths": [], "pm2DumpPaths": [],
                "dependencies": [], "controlPlaneArtifacts": [{**bind(control), "copied": True}],
                **graph_value, "deploymentState": {"state": "PENDING"},
                "observations": {"currentLinks": [{"path": str(current), "target": str(previous)}],
                    "pm2": {**bind(pm2), "fingerprintSha256": MODULE.sha256_bytes(b"[]\n")},
                    "dump": bind(dump), "releaseGraph": bind(graph)}}), 0o600)
            deployment_lock = receiver / ".deployment-window.lock"; write(deployment_lock, "", 0o600)
            intent = roots["evidence"] / "intent.private.json"
            commands = roots["evidence"] / "commands.private.txt"
            contract = Path(projection["contract"]); lifecycle = Path(projection["lifecycle"])
            prepared = retirement_run("prepare", "--contract", contract, "--contract-sha256", bind(contract)["sha256"],
                "--lifecycle", lifecycle, "--lifecycle-sha256", bind(lifecycle)["sha256"],
                "--operational-state", operational, "--operational-state-sha256", bind(operational)["sha256"],
                "--root-policy", receiver_policy, "--root-policy-sha256", bind(receiver_policy)["sha256"],
                "--deployment-lock", deployment_lock, "--intent-output", intent,
                "--commands-output", commands, "--review-output", contract.parent / "generation-review.private.json",
                "--reviewer", "fixture", "--reason", "durable handoff zero-action")
            self.assertEqual(prepared.returncode, 0, prepared.stderr)
            self.assertEqual(json.loads(prepared.stdout)["commandCount"], 0)
            self.assertEqual(commands.read_bytes(), b"")
            self.assertEqual(json.loads(intent.read_text())["commands"], [])

    def test_pending_cutover_becomes_compiled_authority_for_verify_install_and_preflight(self) -> None:
        with tempfile.TemporaryDirectory(prefix="durable-temporal-authority-") as directory:
            base = Path(directory)
            releases = base / "releases"; releases.mkdir()
            source_parent = base / "source"; source_parent.mkdir()
            source = source_parent / self.release_id
            shutil.copytree(self.release, source, symlinks=True)
            persistent = base / "runtime-data/inbox-read-state"
            persistent.mkdir(parents=True, mode=0o700); persistent.chmod(0o700)
            persistent.parent.chmod(0o700)
            authorization = base / "cutover-authorization.private.json"
            manifest_path = base / "reconciliation-manifest.private.json"
            receipt_path = base / "aggregate-receipt.private.json"
            seal_path = base / "snapshot-seal.private.json"
            write(authorization, json.dumps({
                "schemaVersion": 1,
                "kind": "CONVERTA_INBOX_READ_STATE_CUTOVER_AUTHORIZATION_V1",
                "operationId": "temporal-authority-fixture",
                "entries": [{}],
                "manifestPath": str(manifest_path),
                "aggregateReceiptPath": str(receipt_path),
                "sealReceiptPath": str(seal_path),
            }, sort_keys=True, separators=(",", ":")) + "\n", 0o600)
            candidate = releases / self.release_id
            external_custody = base / "external-custody"; external_custody.mkdir(mode=0o700)
            root_info = persistent.lstat(); custody_info = external_custody.lstat()
            physical_root = {"path": str(persistent), "device": root_info.st_dev,
                             "inode": root_info.st_ino, "ownerUid": root_info.st_uid,
                             "groupGid": root_info.st_gid, "mode": "0700"}
            external = base / "external-admission-authority.private.json"
            external_value = {
                "schemaVersion": 1,
                "kind": "CONVERTA_DURABLE_READ_STATE_EXTERNAL_ADMISSION_AUTHORITY_V1",
                "state": "ROOT_PROVISIONED_VERIFIED", "operationId": "provision",
                "sourceCustody": {"path": str(external_custody),
                                  "device": custody_info.st_dev, "inode": custody_info.st_ino,
                                  "ownerUid": custody_info.st_uid,
                                  "groupGid": custody_info.st_gid, "mode": "0700"},
                "persistentRoot": physical_root, "createdDirectories": [physical_root],
                "provisioningAuthority": {
                    "planSha256": "0" * 64, "provisionIntentSha256": "1" * 64,
                    "ownerAuthorizationSha256": "3" * 64, "journalSha256": "4" * 64,
                    "provisionReceiptSha256": "2" * 64,
                    "materializationRequestSha256": "4" * 64,
                },
                "materializer": {"kind": "READ_STATE_CUTOVER_AUTHORITY_V1",
                                 "sha256": "5" * 64},
                "automaticExecution": False,
            }
            write(external, json.dumps(external_value, sort_keys=True,
                                       separators=(",", ":")) + "\n", 0o600)
            request_value = {
                "schemaVersion": 5,
                "kind": MODULE.PENDING_GATE_KIND,
                "requiredPhases": ["qualification", "admission", "preflight", "activation",
                                   "acceptance", "finalize", "retirement"],
                "surface": "INBOX_READ_STATE_V1",
                "persistentRoot": {"path": str(persistent), "ownerUid": os.geteuid(),
                                   "groupGid": os.getegid(), "mode": "0700"},
                "releaseRoots": [
                    {"role": "candidate", "path": str(candidate)},
                    {"role": "rollback", "path": str(releases / "rollback-compatible")},
                ],
                "reconciliation": {
                    "required": True, "state": "PENDING", "receipt": str(receipt_path),
                    "operationId": "temporal-authority-fixture", "manifest": str(manifest_path),
                    "authorization": str(authorization),
                    "authorizationSha256": hashlib.sha256(authorization.read_bytes()).hexdigest(),
                    "sealReceipt": str(seal_path), "destinationCount": 1,
                },
                "unreconciledReleaseDependencies": [],
                "externalAdmissionAuthority": {
                    "path": str(external),
                    "sha256": hashlib.sha256(external.read_bytes()).hexdigest(),
                    "operationId": "provision", "provisionReceiptSha256": "2" * 64,
                    "ownerAuthorizationSha256": "3" * 64,
                    "materializationRequestSha256": "4" * 64,
                    "materializerSha256": "5" * 64,
                },
                "candidateIdentity": {"generationId": self.release_id,
                                      "targetCommit": self.target},
                "cutover": {
                    "mode": "FIRST_RELEASE_LOCAL_TO_DURABLE_V1",
                    "runner": {
                        "path": str(candidate / MODULE.COMPILED_RELATIVE_PATHS["runner"]),
                        "relativePath": MODULE.COMPILED_RELATIVE_PATHS["runner"],
                        "state": MODULE.PENDING_COMPILED_STATE,
                    },
                    "candidateStorage": {
                        "path": str(candidate / MODULE.COMPILED_RELATIVE_PATHS["candidateStorage"]),
                        "relativePath": MODULE.COMPILED_RELATIVE_PATHS["candidateStorage"],
                        "state": MODULE.PENDING_COMPILED_STATE,
                    },
                    "pm2": {"candidate": {}, "rollback": {}},
                    "rollbackCompatibility": {"path": str(base / "rollback.private.json"),
                                              "sha256": "6" * 64},
                },
            }
            request = base / "durable-persistence-pending.private.json"
            write(request, json.dumps(request_value, sort_keys=True, separators=(",", ":")) + "\n",
                  0o600)
            request_sha = hashlib.sha256(request.read_bytes()).hexdigest()
            with self.assertRaisesRegex(MODULE.Denied,
                                        "durable_persistence_candidate_root"):
                MODULE.pending_persistence_request(
                    request, request_sha, self.target, self.release_id,
                    consumer_releases_root=MODULE.CONSUMER_RELEASES_ROOT)
            pending = MODULE.pending_persistence_request(
                request, request_sha, self.target, self.release_id,
                consumer_releases_root=releases)
            self.assertIsNotNone(pending)
            manifest = json.loads((source / "manifest.json").read_text())
            manifest["schemaVersion"] = 2
            manifest["durablePersistence"] = MODULE.compile_persistence_request(
                request_value, request_sha, source)
            (source / "manifest.json").write_bytes(MODULE.canonical_json(manifest))
            self.assertEqual(
                MODULE.verify_root(source, self.target, self.release_id,
                                   durable_persistence_request_sha256=request_sha)["buildId"],
                "fixture-build-id")

            tar_path = base / "candidate.tar"
            package = base / f"{self.release_id}.tar.xz"
            MODULE.write_tar(source, tar_path, int(EPOCH)); MODULE.compress_tar(tar_path, package)
            verified = invoke(
                "verify", "--package", str(package), "--target", self.target,
                "--release-id", self.release_id, "--components", COMPONENTS,
                "--durable-persistence-request", str(request),
                "--durable-persistence-request-sha256", request_sha)
            self.assertEqual(verified.returncode, 0, verified.stderr)

            roots = {}
            for name in ("repository", "worktrees", "outputs", "releases", "staging"):
                path = releases if name == "releases" else base / name
                path.mkdir(exist_ok=True)
                info = path.lstat()
                roots[name] = {"path": str(path), "ownerUid": info.st_uid,
                               "groupGid": info.st_gid,
                               "allowedModes": [f"0{stat.S_IMODE(info.st_mode):03o}"]}
            evidence = base / "evidence"; evidence.mkdir()
            info = evidence.lstat()
            roots["evidence"] = [{"path": str(evidence), "ownerUid": info.st_uid,
                                  "groupGid": info.st_gid,
                                  "allowedModes": [f"0{stat.S_IMODE(info.st_mode):03o}"]}]
            policy = base / "roots.private.json"
            write(policy, json.dumps({"schemaVersion": 1, "canonicalRoots": roots},
                                     sort_keys=True) + "\n", 0o600)
            installed = invoke(
                "install", "--package", str(package), "--target", self.target,
                "--release-id", self.release_id, "--components", COMPONENTS,
                "--installed-releases-root", str(releases), "--root-policy", str(policy),
                "--root-policy-sha256", hashlib.sha256(policy.read_bytes()).hexdigest(),
                "--durable-persistence-request", str(request),
                "--durable-persistence-request-sha256", request_sha)
            self.assertEqual(installed.returncode, 0, installed.stderr)

            installed_manifest = json.loads((candidate / "manifest.json").read_text())
            compiled = installed_manifest["durablePersistence"]
            self.assertEqual(compiled["sourceAdmissionRequestSha256"], request_sha)
            for label, relative in MODULE.COMPILED_RELATIVE_PATHS.items():
                self.assertEqual(compiled["artifacts"][label], {
                    "path": str(candidate / relative), "relativePath": relative,
                    "sha256": hashlib.sha256((candidate / relative).read_bytes()).hexdigest(),
                })

            still_pending = subprocess.run([
                sys.executable, str(ROOT / "scripts/durable-runtime-persistence-gate.py"),
                "validate", "--request", str(request), "--request-sha256", request_sha,
                "--phase", "preflight",
            ], text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertEqual(still_pending.returncode, 2)
            self.assertIn("compiled_authority_pending", still_pending.stderr)

            wrong_target = invoke(
                "verify", "--release-root", str(candidate), "--target", "f" * 40,
                "--release-id", self.release_id, "--components", COMPONENTS,
                "--durable-persistence-request", str(request),
                "--durable-persistence-request-sha256", request_sha)
            self.assertEqual(wrong_target.returncode, 2)
            self.assertIn("durable_persistence_request_schema", wrong_target.stderr)

            other_root = base / "other-generation"
            shutil.copytree(candidate, other_root)
            other = invoke(
                "verify", "--release-root", str(other_root), "--target", self.target,
                "--release-id", self.release_id, "--components", COMPONENTS,
                "--durable-persistence-request", str(request),
                "--durable-persistence-request-sha256", request_sha)
            self.assertEqual(other.returncode, 2)
            self.assertIn("release_directory_identity", other.stderr)

            store = candidate / MODULE.COMPILED_RELATIVE_PATHS["candidateStorage"]
            saved_store = store.read_bytes(); store.unlink()
            with self.assertRaises(MODULE.Denied):
                MODULE.verify_root(
                    candidate, self.target, self.release_id,
                    durable_persistence_request_sha256=request_sha)
            store.write_bytes(saved_store); store.chmod(0o644)

            runner = candidate / MODULE.COMPILED_RELATIVE_PATHS["runner"]
            runner.write_bytes(runner.read_bytes() + b"tampered\n")
            with self.assertRaisesRegex(MODULE.Denied, "release_index_mismatch"):
                MODULE.verify_root(
                    candidate, self.target, self.release_id,
                    durable_persistence_request_sha256=request_sha)

    def install_arguments(self) -> list[str]:
        return [
            "install", "--package", str(self.package), "--target", self.target,
            "--release-id", self.release_id, "--components", COMPONENTS,
            "--installed-releases-root", str(self.releases),
            "--root-policy", str(self.root_policy),
            "--root-policy-sha256", self.root_policy_sha,
        ]

    def recovery_manifest(self, staged: Path, *, inode: int | None = None) -> tuple[Path, str]:
        info = staged.lstat()
        path = self.base / "install-recovery.private.json"
        value = {
            "schemaVersion": 1,
            "targetCommit": self.target,
            "releaseId": self.release_id,
            "packagePath": str(self.package.resolve()),
            "packageSha256": hashlib.sha256(self.package.read_bytes()).hexdigest(),
            "stagingPath": str(staged),
            "stagingDevice": info.st_dev,
            "stagingInode": info.st_ino if inode is None else inode,
            "ownerUid": info.st_uid,
            "groupGid": info.st_gid,
            "mode": 0o700,
            "finalPath": str(self.releases / self.release_id),
        }
        write(path, json.dumps(value, sort_keys=True) + "\n", 0o600)
        return path, hashlib.sha256(path.read_bytes()).hexdigest()

    def test_canonical_install_extracts_under_release_name_and_preserves_root_mode(self) -> None:
        final = self.releases / self.release_id
        self.assertFalse(final.exists())
        try:
            result = invoke(*self.install_arguments())
            self.assertEqual(result.returncode, 0, (result.stdout, result.stderr))
            payload = json.loads(result.stdout)
            self.assertEqual(payload["result"], "RELEASE INSTALLED")
            self.assertFalse(payload["recoveredExistingStaging"])
            self.assertEqual(stat.S_IMODE(final.stat().st_mode), 0o755)
            self.assertEqual(self.verify(final).returncode, 0)
            self.assertFalse(any(self.releases.glob(f".{self.release_id}.installing.*")))
        finally:
            if final.exists():
                shutil.rmtree(final)

    def test_external_handoff_requires_builder_closure_and_reverifies_installed_release(self) -> None:
        retirement_tool = ROOT / "scripts/generation-retirement.py"
        with tempfile.TemporaryDirectory(prefix="external-handoff-receiver-") as directory:
            receiver = Path(directory)
            policy = json.loads(self.root_policy.read_bytes())
            for key, definition in policy["canonicalRoots"].items():
                entry = definition[0] if key == "evidence" else definition
                path = receiver / key
                path.mkdir(mode=0o700 if key == "evidence" else 0o755)
                entry.update(path=str(path), allowedModes=["0700" if key == "evidence" else "0755"])
            evidence = receiver / "evidence"
            receiver_policy = receiver / "policy.private.json"
            write(receiver_policy, json.dumps(policy), 0o600)
            bind = lambda path: {"path": str(path), "sha256": MODULE.sha256_bytes(path.read_bytes())}
            package = evidence / self.package.name
            shutil.copyfile(self.package, package)
            package.chmod(0o644)
            install = invoke("install", "--package", str(package), "--target", self.target,
                             "--release-id", self.release_id, "--components", COMPONENTS,
                             "--installed-releases-root", str(receiver / "releases"),
                             "--root-policy", str(receiver_policy),
                             "--root-policy-sha256", bind(receiver_policy)["sha256"])
            self.assertEqual(install.returncode, 0, install.stderr)
            installation = evidence / "installation.private.json"
            write(installation, install.stdout, 0o600)
            contract = self.output_a / "generation-artifacts.private.json"
            lifecycle = self.output_a / "generation-lifecycle.private.json"
            producer = json.loads(contract.read_bytes())
            roots = json.loads(self.root_policy.read_bytes())["canonicalRoots"]
            source_roots = {key: ([item["path"] for item in value] if key == "evidence" else value["path"])
                            for key, value in roots.items()}
            # The builder closure is synthetic. Build, transport, install and
            # verification use the real producer and distinct receiver roots.
            commands = []
            events = []
            for ordinal, artifact in enumerate(producer["artifacts"], 1):
                kind = artifact["class"]
                path = artifact["path"]
                if kind == "DERIVED_WORKTREE":
                    argv = ["/usr/bin/git", "-C", source_roots["repository"], "worktree", "remove", path]
                elif kind == "DERIVED_OUTPUT_RUNTIME":
                    argv = ["/usr/bin/rm", "-r", "--", path]
                else:
                    continue
                commands.append({"ordinal": ordinal, "path": path, "class": kind, "argv": argv,
                                 "literal": " ".join(argv), "allocatedBytes": artifact["allocatedBytes"],
                                 "eligibilityAtPrepare": "RETIREMENT_READY"})
                events.extend([{"event": "ATTEMPT", "ordinal": ordinal, "path": path, "argv": argv},
                               {"event": "RESULT", "ordinal": ordinal, "exitCode": 0,
                                "stdoutSha256": MODULE.sha256_bytes(b""), "stderrSha256": MODULE.sha256_bytes(b"")},
                               {"event": "VERIFIED", "ordinal": ordinal, "absent": True}])
            paths = [item["path"] for item in commands]
            intent = evidence / "intent.private.json"
            write(intent, json.dumps({
                "schemaVersion": 3, "generationId": self.release_id, "releaseId": self.release_id,
                "targetCommit": self.target, "state": "SEALED_FOR_EXPLICIT_AUTHORIZATION",
                "authorizationGranted": False, "contractSha256": bind(contract)["sha256"],
                "lifecycleSha256": bind(lifecycle)["sha256"], "operationalStateSha256": "f" * 64,
                "rootPolicySha256": self.root_policy_sha, "canonicalRoots": source_roots,
                "reviewOutput": str(self.output_a / "generation-review.private.json"),
                "controlPlaneArtifacts": [], "freshObservation": {}, "legacyMigration": None,
                "reconciliation": {"chain": [], "completed": [], "subordinateAbsences": []},
                "artifacts": [{**item, "retentionState": "RETIREMENT_READY" if item["path"] in paths
                               else item["state"]} for item in producer["artifacts"]],
                "commands": commands, "commandsSha256": MODULE.sha256_bytes(
                    "".join(item["literal"] + "\n" for item in commands).encode()),
                "executionContract": {"canonicalLock": str(self.base / ".deployment-window.lock"),
                                      "writerLock": producer["writerLockPath"], "attemptBeforeCommand": True,
                                      "stopOnFirstFailure": True, "automaticRetry": False, "force": False,
                                      "prune": False, "globExpansion": False, "receiptFsync": True},
            }), 0o600)
            auth = evidence / "authorization.private.json"
            write(auth, json.dumps({"schemaVersion": 1, "authorizationId": "fixture-once",
                                    "decision": "AUTHORIZE_ONCE", "intentSha256": bind(intent)["sha256"],
                                    "approvedPaths": paths, "owner": "fixture"}), 0o600)
            journal = evidence / "journal.private.jsonl"
            write(journal, "".join(json.dumps(event) + "\n" for event in events), 0o600)
            receipt = evidence / "receipt.private.json"
            receipt_value = {"schemaVersion": 1, "state": "SANITIZED", "failurePredicate": None,
                             "attemptedCommands": 3, "completedCommands": 3, "removedPaths": paths,
                             "intentSha256": bind(intent)["sha256"], "commandLogSha256": bind(journal)["sha256"],
                             "automaticRetry": False, "remainingDerivedPaths": [],
                             "lock": {"canonicalHeldThroughReceiptFsync": True,
                                      "writerHeldThroughReceiptFsync": True}}
            write(receipt, json.dumps(receipt_value), 0o600)
            for original in (self.root_policy, contract, lifecycle):
                copy = evidence / original.name
                shutil.copyfile(original, copy)
                copy.chmod(0o600)
            manifest = evidence / "handoff.private.json"
            descriptor = {
                "schemaVersion": 1, "builderPolicy": bind(evidence / self.root_policy.name),
                "contract": bind(evidence / contract.name), "lifecycle": bind(evidence / lifecycle.name),
                "intent": bind(intent), "authorization": bind(auth), "receipt": bind(receipt),
                "journal": bind(journal), "installation": bind(installation), "packagePath": str(package),
                "canonicalVerifierSha256": bind(PRODUCER)["sha256"],
            }

            def verify(value: dict, policy_path: Path = receiver_policy) -> subprocess.CompletedProcess[str]:
                write(manifest, json.dumps(value), 0o600)
                return subprocess.run(
                    [sys.executable, str(retirement_tool), "verify-external-handoff",
                     "--handoff", str(manifest), "--handoff-sha256", bind(manifest)["sha256"],
                     "--root-policy", str(policy_path), "--root-policy-sha256", bind(policy_path)["sha256"]],
                    text=True, capture_output=True)

            result = verify(descriptor)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["result"], "EXTERNAL_HANDOFF_EVIDENCE_VERIFIED")
            self.check_external_retirement_route(receiver, receiver_policy, policy, manifest, bind)
            with self.subTest("missing builder evidence"):
                denied = verify({key: value for key, value in descriptor.items() if key != "receipt"})
                self.assertEqual(denied.returncode, 2, denied.stderr)
                self.assertIn("external_handoff_schema", denied.stderr)
            with self.subTest("same host"):
                overlapping = receiver / "overlapping-policy.private.json"
                overlapping_policy = json.loads(receiver_policy.read_bytes())
                overlapping_policy["canonicalRoots"]["releases"] = roots["releases"]
                write(overlapping, json.dumps(overlapping_policy), 0o600)
                denied = verify(descriptor, overlapping)
                self.assertEqual(denied.returncode, 2, denied.stderr)
                self.assertTrue(
                    "external_handoff_host_roots_overlap" in denied.stderr or
                    "root_policy_identity:releases" in denied.stderr,
                    denied.stderr,
                )
            with self.subTest("incomplete receipt with matching hash"):
                write(receipt, json.dumps({**receipt_value, "remainingDerivedPaths": paths[1:]}), 0o600)
                denied = verify({**descriptor, "receipt": bind(receipt)})
                self.assertEqual(denied.returncode, 2, denied.stderr)
                self.assertIn("external_handoff_retention_incomplete", denied.stderr)
                write(receipt, json.dumps(receipt_value), 0o600)
            with self.subTest("journal reordered with matching hashes"):
                old_journal = journal.read_text()
                write(journal, "".join(json.dumps(event) + "\n" for event in events[1:] + events[:1]), 0o600)
                write(receipt, json.dumps({**receipt_value, "commandLogSha256": bind(journal)["sha256"]}), 0o600)
                denied = verify({**descriptor, "receipt": bind(receipt), "journal": bind(journal)})
                self.assertEqual(denied.returncode, 2, denied.stderr)
                self.assertIn("external_handoff_journal_order", denied.stderr)
                write(journal, old_journal, 0o600)
                write(receipt, json.dumps(receipt_value), 0o600)
            with self.subTest("installed runtime drift"):
                entry = receiver / "releases" / self.release_id / "api-runtime/dist/index.js"
                entry.write_bytes(entry.read_bytes() + b"// changed\n")
                denied = verify(descriptor)
                self.assertEqual(denied.returncode, 2, denied.stderr)
                self.assertIn("external_handoff_installation_verification", denied.stderr)
            with self.subTest("package drift"):
                package.write_bytes(b"changed")
                denied = verify(descriptor)
                self.assertEqual(denied.returncode, 2, denied.stderr)
                self.assertIn("external_handoff_package_hash_or_drift", denied.stderr)

    def test_preserved_builder_handoff_closes_with_explicit_retention_debt(self) -> None:
        tool = ROOT / "scripts/generation-retirement.py"
        bind = lambda path: {"path": str(path), "sha256": MODULE.sha256_bytes(path.read_bytes())}
        custody = self.base / "evidence" / "preservation"
        custody.mkdir(mode=0o700)
        lock = self.base / ".deployment-window.lock"
        self.assertFalse(lock.exists())
        contract = self.output_a / "generation-artifacts.private.json"
        lifecycle = self.output_a / "generation-lifecycle.private.json"
        review = self.output_a / "generation-review.private.json"
        original_review = review.read_bytes()
        request = custody / "request.private.json"
        write(request, json.dumps({
            "schemaVersion": 1, "contract": bind(contract), "lifecycle": bind(lifecycle),
            "rootPolicy": bind(self.root_policy), "deploymentLock": str(lock),
            "responsible": "fixture-owner", "expiresAtUtc": "2099-01-01T00:00:00Z",
            "reason": "retain source custody without historical inventory",
        }), 0o600)
        intent = custody / "intent.private.json"

        def run(command, **inputs):
            argv = [sys.executable, "-B", str(tool), command]
            for key, path in inputs.items():
                argv.extend([f"--{key.replace('_', '-')}", str(path)])
                if key in {"request", "intent", "authorization", "handoff", "root_policy"}:
                    argv.extend([f"--{key.replace('_', '-')}-sha256", bind(path)["sha256"]])
            return subprocess.run(argv, text=True, capture_output=True)

        materialized = run("materialize-builder-preservation-lock", request=request,
                           report_output=custody / "lock-report.private.json")
        self.assertEqual(materialized.returncode, 0, materialized.stderr)
        self.assertTrue(json.loads(materialized.stdout)["created"])
        self.assertEqual(stat.S_IMODE(lock.stat().st_mode), 0o600)
        prepared = run("prepare-builder-preservation", request=request, intent_output=intent)
        self.assertEqual(prepared.returncode, 0, prepared.stderr)
        self.assertEqual(json.loads(intent.read_bytes())["commands"], [])
        authorization = custody / "authorization.private.json"
        value = {"schemaVersion": 1, "authorizationId": "preserve-once", "decision": "AUTHORIZE_ONCE",
                 "intentSha256": bind(intent)["sha256"], "approvedPaths": [], "owner": "fixture-owner"}
        write(authorization, json.dumps({**value, "approvedPaths": [str(self.repo)]}), 0o600)
        receipt_root = custody / "receipt"
        denied = run("record-builder-preservation", intent=intent, authorization=authorization, receipt_root=receipt_root)
        self.assertEqual(denied.returncode, 2, denied.stderr)
        self.assertFalse(receipt_root.exists())
        write(authorization, json.dumps(value), 0o600)
        recorded = run("record-builder-preservation", intent=intent, authorization=authorization, receipt_root=receipt_root)
        self.assertEqual(recorded.returncode, 0, recorded.stderr)
        self.assertEqual(json.loads(recorded.stdout)["result"], "PRESERVED_RETENTION_DEBT")
        try:
            # Other tests deliberately leave unrelated failed generations in outputs.
            # Check the real producer gate against only this generation's closure.
            with tempfile.TemporaryDirectory(prefix="preservation-review-gate-") as gate:
                generation = Path(gate) / self.release_id
                generation.mkdir()
                for source in (lifecycle, review):
                    write(generation / source.name, source.read_text(), 0o600)
                MODULE.require_generation_reviews(Path(gate))
            with tempfile.TemporaryDirectory(prefix="preserved-builder-receiver-") as directory:
                receiver = Path(directory)
                policy = json.loads(self.root_policy.read_bytes())
                for key, definition in policy["canonicalRoots"].items():
                    entry = definition[0] if key == "evidence" else definition
                    destination = receiver / key
                    destination.mkdir(mode=0o700 if key == "evidence" else 0o755)
                    entry.update(path=str(destination), allowedModes=["0700" if key == "evidence" else "0755"])
                receiver_policy = receiver / "policy.private.json"
                write(receiver_policy, json.dumps(policy), 0o600)
                evidence = receiver / "evidence"
                package = evidence / self.package.name
                shutil.copyfile(self.package, package)
                package.chmod(0o644)
                installed = invoke("install", "--package", str(package), "--target", self.target,
                                   "--release-id", self.release_id, "--components", COMPONENTS,
                                   "--installed-releases-root", str(receiver / "releases"),
                                   "--root-policy", str(receiver_policy),
                                   "--root-policy-sha256", bind(receiver_policy)["sha256"])
                self.assertEqual(installed.returncode, 0, installed.stderr)
                installation = evidence / "installation.private.json"
                write(installation, installed.stdout, 0o600)
                descriptor = {"schemaVersion": 2, "installation": bind(installation),
                              "packagePath": str(package), "canonicalVerifierSha256": bind(PRODUCER)["sha256"]}
                for key, source in {
                    "builderPolicy": self.root_policy, "contract": contract, "lifecycle": lifecycle,
                    "intent": intent, "authorization": authorization, "review": review,
                    "receipt": receipt_root / "preservation-receipt.private.json",
                    "journal": receipt_root / "preservation-journal.private.jsonl",
                }.items():
                    destination = evidence / f"{key}.private.json"
                    shutil.copyfile(source, destination)
                    destination.chmod(0o600)
                    descriptor[key] = bind(destination)
                manifest = evidence / "handoff.private.json"
                write(manifest, json.dumps(descriptor), 0o600)
                verified = run("verify-external-handoff", handoff=manifest, root_policy=receiver_policy)
                self.assertEqual(verified.returncode, 0, verified.stderr)
                debt = json.loads(verified.stdout)["externalRetentionDebt"]
                self.assertEqual(debt["state"], "PRESERVED_RETENTION_DEBT")
                self.assertEqual(len(debt["preservedPaths"]), 3)
                self.check_preserved_builder_driver(receiver, receiver_policy, policy, manifest, bind, debt)
                descriptor = json.loads(manifest.read_bytes())
                source_intent = Path(descriptor["intent"]["path"])
                intent_value = json.loads(source_intent.read_bytes())
                intent_value["request"]["expiresAtUtc"] = "2000-01-01T00:00:00Z"
                write(source_intent, json.dumps(intent_value), 0o600)
                write(manifest, json.dumps({**descriptor, "intent": bind(source_intent)}), 0o600)
                expired = run("verify-external-handoff", handoff=manifest, root_policy=receiver_policy)
                self.assertEqual(expired.returncode, 2, expired.stderr)
                self.assertIn("builder_preservation_expiry", expired.stderr)
        finally:
            review.write_bytes(original_review)
        self.assertTrue(self.repo.exists())
        self.assertTrue((self.release / "api-runtime").exists())
        self.assertTrue((self.release / "frontend-runtime").exists())

    def check_preserved_builder_driver(self, receiver, policy_path, policy, manifest, bind, debt,
                                       *, preflight_only=False) -> None:
        import dataclasses

        spec = importlib.util.spec_from_file_location("preserved_builder_driver_tests",
                                                      ROOT / "scripts/ci/test-converta-deploy.py")
        driver_tests = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(driver_tests)
        case = driver_tests.DriverTests()
        case.setUp()
        try:
            # Use the already installed, verified payload in the simulated host.
            candidate = case.releases / self.release_id
            case.releases.chmod(0o755)
            shutil.copytree(receiver / "releases" / self.release_id, candidate, symlinks=True)
            local_policy = json.loads(policy_path.read_bytes())
            local_policy["canonicalRoots"]["releases"]["path"] = str(case.releases)
            local_policy["canonicalRoots"]["releases"]["allowedModes"] = ["0755"]
            write(policy_path, json.dumps(local_policy), 0o600)
            handoff = json.loads(manifest.read_bytes())
            installation = Path(handoff["installation"]["path"])
            report = json.loads(installation.read_bytes())
            report["releasePath"] = str(candidate)
            write(installation, json.dumps(report), 0o600)
            handoff["installation"] = bind(installation)
            write(manifest, json.dumps(handoff), 0o600)
            evidence = receiver / "evidence"
            control = evidence / "control"
            control.mkdir(mode=0o700)
            for name in ("generation-retirement.py", "preparation_artifact_lifecycle.py",
                         "operational_state_contract.py",
                         "converta-release.py", "converta-deploy.py"):
                shutil.copyfile(ROOT / "scripts" / name, control / name)
                (control / name).chmod(0o600)
            rows = evidence / "pm2-rows.private.json"
            write(rows, json.dumps(case.host.pm2_rows(case.pm2)), 0o600)
            pm2_reader = evidence / "pm2-reader"
            write(pm2_reader, "#!/usr/bin/env python3\nfrom pathlib import Path\nprint(Path(" +
                  repr(str(rows)) + ").read_text())\n", 0o700)
            graph = evidence / "graph.private.json"
            graph_value = {"activeReleases": [case.rollback], "rollbackReleases": [case.rollback],
                           "immediateRollbackReleases": {"api": case.rollback, "frontend": case.rollback},
                           "transitiveReturnReleases": [], "candidateReleases": [self.release_id],
                           "installedVerifiedReleases": [case.rollback, self.release_id], "supersededCandidates": []}
            write(graph, json.dumps(graph_value), 0o600)
            operational = evidence / "operational.private.json"
            roots = {key: ([item["path"] for item in value] if key == "evidence" else value["path"])
                     for key, value in local_policy["canonicalRoots"].items()}
            write(operational, json.dumps({
                "schemaVersion": 2, "generationId": self.release_id, "releaseId": self.release_id,
                "targetCommit": self.target, "gitRepository": roots["repository"], "canonicalRoots": roots,
                "currentPaths": [str(path.resolve()) for path in case.stable.values()],
                "pm2LivePaths": [], "pm2DumpPaths": [], "dependencies": [],
                "controlPlaneArtifacts": [{**bind(control / "generation-retirement.py"), "copied": True}],
                **graph_value, "deploymentState": {"state": "PENDING"},
                "observations": {
                    "currentLinks": [{"path": str(path), "target": str(path.resolve())} for path in case.stable.values()],
                    "pm2": {**bind(pm2_reader), "fingerprintSha256":
                            driver_tests.deploy.Driver._retirement_pm2_fingerprint(case.host.pm2_rows(case.pm2))},
                    "dump": bind(case.dump), "releaseGraph": bind(graph)},
            }), 0o600)
            writer_lock = receiver / "outputs/.generation-build.lock"
            write(writer_lock, "", 0o600)
            tool = control / "generation-retirement.py"
            materialized = subprocess.run(
                [sys.executable, "-B", str(tool), "materialize-external-retirement",
                 "--handoff", str(manifest), "--handoff-sha256", bind(manifest)["sha256"],
                 "--root-policy", str(policy_path), "--root-policy-sha256", bind(policy_path)["sha256"]],
                text=True, capture_output=True)
            self.assertEqual(materialized.returncode, 0, materialized.stderr)
            projection = json.loads(materialized.stdout)
            contract = Path(projection["contract"]); lifecycle = Path(projection["lifecycle"])
            review = contract.parent / "generation-review.private.json"
            intent = evidence / "local-intent.private.json"
            prepared = subprocess.run(
                [sys.executable, "-B", str(tool), "prepare",
                 "--contract", str(contract), "--contract-sha256", bind(contract)["sha256"],
                 "--lifecycle", str(lifecycle), "--lifecycle-sha256", bind(lifecycle)["sha256"],
                 "--operational-state", str(operational), "--operational-state-sha256", bind(operational)["sha256"],
                 "--root-policy", str(policy_path), "--root-policy-sha256", bind(policy_path)["sha256"],
                 "--deployment-lock", str(case.lock), "--intent-output", str(intent),
                 "--commands-output", str(evidence / "commands.private.txt"), "--review-output", str(review),
                 "--reviewer", "fixture-owner", "--reason", "external preservation rollout"],
                text=True, capture_output=True)
            self.assertEqual(prepared.returncode, 0, prepared.stderr)
            authorization = evidence / "local-authorization.private.json"
            write(authorization, json.dumps({"schemaVersion": 1, "authorizationId": "local-once",
                  "decision": "AUTHORIZE_ONCE", "intentSha256": bind(intent)["sha256"],
                  "approvedPaths": [], "owner": "fixture-owner"}), 0o600)
            binding = driver_tests.deploy.RetirementBinding(
                tool, bind(tool)["sha256"], intent, bind(intent)["sha256"],
                authorization, bind(authorization)["sha256"], operational, bind(operational)["sha256"],
                policy_path, bind(policy_path)["sha256"], evidence / "local-receipt", review, case.lock)
            case.candidate = self.release_id
            case.retirement = binding
            case.inputs = dataclasses.replace(case.inputs, release=self.release_id, target=self.target, retirement=binding)
            original_run = case.host.run
            executions = []

            def run(argv, **kwargs):
                if argv[2:3] in (["check-external-retirement"], ["execute"]):
                    write(rows, json.dumps(case.host.pm2_rows(case.pm2)), 0o600)
                    if argv[2] == "execute":
                        executions.append(argv)
                    return subprocess.run(argv, text=True, capture_output=True, **kwargs)
                return original_run(argv, **kwargs)

            case.host.run = run
            driver = case.api_only()
            frontend_pid = case.host.rows[driver_tests.deploy.PROCESS_NAMES["frontend"]]["pid"]
            worker_pid = case.host.rows[driver_tests.deploy.PROCESS_NAMES["worker"]]["pid"]
            driver.preflight()
            if preflight_only:
                journal = driver._journal_read()
                self.assertEqual(journal["state"], "PREFLIGHT_PASS")
                self.assertEqual(case.host.save_calls, 0)
                self.assertEqual(case.host.retirement_calls, 0)
                return
            driver.activate(); case.acceptance()
            continuation = driver_tests.continuation
            copied_driver = control / "converta-deploy.py"
            continuation_request = {
                "schemaVersion": 1, "action": "finalize", "lockPath": str(case.lock),
                "transactionRoot": str(case.transaction), "driver": str(copied_driver),
                "driverSha256": bind(copied_driver)["sha256"],
                "finalizeArgv": [sys.executable, "-B", str(copied_driver), "finalize"],
            }
            lock_fd = continuation.acquire_lock(case.lock)

            def finalize(argv, **kwargs):
                with patch.dict(os.environ, {continuation.LOCK_ENV: kwargs["env"][continuation.LOCK_ENV]}):
                    driver.finalize()
                return subprocess.CompletedProcess(argv, 0)

            try:
                self.assertEqual(continuation.run(continuation_request, lock_fd, runner=finalize), 0)
                continuation.release_terminal_lock(continuation_request, lock_fd)
            finally:
                os.close(lock_fd)
            journal = driver._journal_read()
            self.assertEqual(journal["state"], "DEPLOYED_RETENTION_INCOMPLETE")
            self.assertEqual(journal["saveCount"], 1)
            self.assertEqual(case.host.save_calls, 1)
            self.assertEqual(len(executions), 1)
            self.assertFalse(case.lock.exists())
            self.assertEqual(journal["generationRetirement"].get("executionEvidence", {}).get("exitCode"),
                             0, journal["generationRetirement"])
            receipt = json.loads((binding.receipt_root / "execution-receipt.private.json").read_bytes())
            self.assertEqual(receipt["externalRetentionDebt"], debt)
            self.assertEqual(receipt["attemptedCommands"], 0)
            self.assertEqual(case.host.rows[driver_tests.deploy.PROCESS_NAMES["frontend"]]["pid"], frontend_pid)
            self.assertEqual(case.host.rows[driver_tests.deploy.PROCESS_NAMES["worker"]]["pid"], worker_pid)
        finally:
            case.tearDown()

    def test_disposable_exported_success_handoff_reaches_fixed_current_preflight(self) -> None:
        tool = ROOT / "scripts/generation-retirement.py"
        bind = lambda path: {"path": str(path), "sha256": MODULE.sha256_bytes(path.read_bytes())}
        with tempfile.TemporaryDirectory(prefix="disposable-handoff-receiver-") as directory:
            receiver = Path(directory)
            policy = json.loads(self.root_policy.read_bytes())
            for key, definition in policy["canonicalRoots"].items():
                entry = definition[0] if key == "evidence" else definition
                destination = receiver / key
                destination.mkdir(mode=0o700 if key == "evidence" else 0o755)
                entry.update(path=str(destination), allowedModes=["0700" if key == "evidence" else "0755"])
            receiver_policy = receiver / "policy.private.json"
            write(receiver_policy, json.dumps(policy), 0o600)
            evidence = receiver / "evidence"
            package = evidence / self.package.name
            shutil.copyfile(self.package, package)
            package.chmod(0o644)
            installed = invoke("install", "--package", str(package), "--target", self.target,
                               "--release-id", self.release_id, "--components", COMPONENTS,
                               "--installed-releases-root", str(receiver / "releases"),
                               "--root-policy", str(receiver_policy),
                               "--root-policy-sha256", bind(receiver_policy)["sha256"])
            self.assertEqual(installed.returncode, 0, installed.stderr)
            installation = evidence / "installation.private.json"
            write(installation, installed.stdout, 0o600)
            producer_contract = self.output_a / "generation-artifacts.private.json"
            producer_lifecycle = self.output_a / "generation-lifecycle.private.json"
            disposable_root = Path(directory) / "builder-root"
            custody = Path(directory) / "builder-custody"
            root_identity = {"path": str(disposable_root), "device": 77, "inode": 88,
                             "ownerUid": os.getuid(), "groupGid": os.getgid(), "mode": "0700"}
            disposable_contract = evidence / "disposable-contract.private.json"
            write(disposable_contract, json.dumps({
                "schemaVersion": 1, "generationId": self.release_id, "targetCommit": self.target,
                "repository": str(Path(directory) / "repo"), "disposableRoot": str(disposable_root),
                "custodyRoot": str(custody), "ownerUid": os.getuid(), "groupGid": os.getgid(),
                "rootMode": "0700", "budget": {}, "roots": {},
                "worktreePath": str(disposable_root / "worktrees/source"),
                "locks": {"lifecycle": str(custody / "lifecycle.lock"),
                          "writer": str(custody / "writer.lock")}, "protectedPaths": [],
            }), 0o600)
            export_receipt = evidence / "disposable-export-receipt.private.json"
            exported = {
                "package": bind(package)["sha256"],
                "manifest": bind(self.release / "manifest.json")["sha256"],
                "index": bind(self.release / "index.sha256")["sha256"],
                "generation-contract": bind(producer_contract)["sha256"],
                "generation-lifecycle": bind(producer_lifecycle)["sha256"],
            }
            write(export_receipt, json.dumps({
                "schemaVersion": 1, "kind": "DISPOSABLE_BUILDER_EXPORT",
                "generationId": self.release_id, "contractSha256": bind(disposable_contract)["sha256"],
                "requestSha256": "1" * 64, "outcome": "SUCCESS",
                "artifacts": [{"name": name, "path": str(custody / name), "sha256": value}
                              for name, value in exported.items()],
            }), 0o600)
            disposable_lifecycle = evidence / "disposable-lifecycle.private.json"
            write(disposable_lifecycle, json.dumps({
                "schemaVersion": 1, "generationId": self.release_id, "targetCommit": self.target,
                "contractSha256": bind(disposable_contract)["sha256"], "state": "EXPORTED",
                "event": "AUTHORITY_EXPORTED", "rootIdentity": root_identity,
                "rootIdentities": {}, "exportReceiptSha256": bind(export_receipt)["sha256"],
            }), 0o600)
            copies = {}
            for name, source in {"builderPolicy": self.root_policy, "contract": producer_contract,
                                 "lifecycle": producer_lifecycle}.items():
                destination = evidence / f"{name}.private.json"
                shutil.copyfile(source, destination); destination.chmod(0o600)
                copies[name] = bind(destination)
            debt = {"state": "PENDING_RETENTION_DEBT", "generationId": self.release_id,
                    "targetCommit": self.target, "disposableRoot": str(disposable_root),
                    "rootIdentity": root_identity, "custodyRoot": str(custody),
                    "retainedBytes": 2508197888, "retainedInodes": 75640,
                    "preservedPaths": [str(disposable_root)]}
            descriptor = {"schemaVersion": 3, **copies,
                          "disposableContract": bind(disposable_contract),
                          "disposableLifecycle": bind(disposable_lifecycle),
                          "exportReceipt": bind(export_receipt), "retentionDebt": debt,
                          "installation": bind(installation), "packagePath": str(package),
                          "canonicalVerifierSha256": bind(PRODUCER)["sha256"]}
            manifest = evidence / "handoff.private.json"
            write(manifest, json.dumps(descriptor), 0o600)

            def verify(value):
                write(manifest, json.dumps(value), 0o600)
                return subprocess.run([
                    sys.executable, str(tool), "verify-external-handoff",
                    "--handoff", str(manifest), "--handoff-sha256", bind(manifest)["sha256"],
                    "--root-policy", str(receiver_policy),
                    "--root-policy-sha256", bind(receiver_policy)["sha256"],
                ], text=True, capture_output=True)

            accepted = verify(descriptor)
            self.assertEqual(accepted.returncode, 0, accepted.stderr)
            authenticated_debt = json.loads(accepted.stdout)["externalRetentionDebt"]
            self.assertEqual(authenticated_debt["state"], "PENDING_RETENTION_DEBT")
            for field, predicate in (("contract", "external_handoff_disposable_authority"),
                                     ("retentionDebt", "external_handoff_disposable_debt")):
                with self.subTest(field=field):
                    altered = json.loads(json.dumps(descriptor))
                    if field == "contract":
                        receipt = json.loads(export_receipt.read_bytes())
                        receipt["artifacts"][3]["sha256"] = "f" * 64
                        bad_receipt = evidence / "bad-disposable-export-receipt.private.json"
                        write(bad_receipt, json.dumps(receipt), 0o600)
                        altered["exportReceipt"] = bind(bad_receipt)
                    else:
                        altered[field]["state"] = "SANITIZED"
                    denied = verify(altered)
                    self.assertEqual(denied.returncode, 2, denied.stderr)
                    self.assertIn(predicate, denied.stderr)
            verify(descriptor)
            self.check_preserved_builder_driver(receiver, receiver_policy, policy, manifest, bind,
                                                authenticated_debt, preflight_only=True)

    def check_external_retirement_route(self, receiver, policy_path, policy, manifest, bind, debt=None) -> None:
        evidence = receiver / "evidence"
        output = receiver / "outputs"
        for path in (receiver / ".deployment-window.lock", output / ".generation-build.lock"):
            write(path, "", 0o600)
        lock = receiver / ".deployment-window.lock"
        pm2 = receiver / "pm2"
        write(pm2, "#!/bin/sh\nprintf '[]\\n'\n", 0o700)
        dump = evidence / "dump.pm2"
        write(dump, "[]\n", 0o600)
        graph = evidence / "graph.private.json"
        operational = evidence / "operational.private.json"
        installed = receiver / "releases" / self.release_id
        previous = receiver / "releases" / "immutable-fixture-previous"
        previous.mkdir()
        current = receiver / "current-api"
        current.symlink_to(previous)
        roots = {key: ([item["path"] for item in value] if key == "evidence" else value["path"])
                 for key, value in policy["canonicalRoots"].items()}
        control = evidence / "control.py"
        write(control, "# fixture\n", 0o600)

        def snapshot(deployed):
            active = installed if deployed else previous
            graph_value = {"activeReleases": [active.name], "rollbackReleases": [previous.name],
                           "transitiveReturnReleases": [], "candidateReleases": [] if deployed else [self.release_id],
                           "installedVerifiedReleases": [self.release_id], "supersededCandidates": []}
            write(graph, json.dumps(graph_value), 0o600)
            write(operational, json.dumps({
                "schemaVersion": 2, "generationId": self.release_id, "releaseId": self.release_id,
                "targetCommit": self.target, "gitRepository": roots["repository"], "canonicalRoots": roots,
                "currentPaths": [str(active)], "pm2LivePaths": [], "pm2DumpPaths": [], "dependencies": [],
                "controlPlaneArtifacts": [{**bind(control), "copied": True}], **graph_value,
                "deploymentState": {"state": "DEPLOYED" if deployed else "PENDING"},
                "observations": {"currentLinks": [{"path": str(current), "target": str(active)}],
                                 "pm2": {**bind(pm2), "fingerprintSha256": MODULE.sha256_bytes(b"[]\n")},
                                 "dump": bind(dump), "releaseGraph": bind(graph)},
            }), 0o600)

        def retirement(command, **inputs):
            argv = [sys.executable, str(ROOT / "scripts/generation-retirement.py"), command]
            for name, value in {"root-policy": policy_path, **inputs}.items():
                argv.extend([f"--{name.replace('_', '-')}", str(value)])
                if name in {"root-policy", "handoff", "contract", "lifecycle", "operational_state",
                            "intent", "authorization"}:
                    argv.extend([f"--{name.replace('_', '-')}-sha256", bind(value)["sha256"]])
            return subprocess.run(argv, text=True, capture_output=True)

        materialized = retirement("materialize-external-retirement", handoff=manifest)
        self.assertEqual(materialized.returncode, 0, materialized.stderr)
        projection = json.loads(materialized.stdout)
        contract = Path(projection["contract"])
        lifecycle = Path(projection["lifecycle"])
        review = contract.parent / "generation-review.private.json"
        intent = evidence / "local-intent.private.json"
        commands = evidence / "local-commands.private.txt"
        snapshot(deployed=False)
        prepared = retirement("prepare", contract=contract, lifecycle=lifecycle,
                              operational_state=operational, deployment_lock=lock, intent_output=intent,
                              commands_output=commands, review_output=review,
                              reviewer="fixture", reason="external import")
        self.assertEqual(prepared.returncode, 0, prepared.stderr)
        self.assertEqual(commands.read_bytes(), b"")
        authorization = evidence / "local-authorization.private.json"
        auth = {"schemaVersion": 1, "authorizationId": "fixture", "decision": "AUTHORIZE_ONCE",
                "intentSha256": bind(intent)["sha256"], "approvedPaths": [], "owner": "fixture"}
        write(authorization, json.dumps({**auth, "approvedPaths": [str(installed)]}), 0o600)
        denied = retirement("check-external-retirement", intent=intent, authorization=authorization,
                            deployment_lock=lock)
        self.assertEqual(denied.returncode, 2, denied.stderr)
        self.assertIn("external_projection_authorization", denied.stderr)
        write(authorization, json.dumps(auth), 0o600)
        checked = retirement("check-external-retirement", intent=intent, authorization=authorization,
                             deployment_lock=lock)
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.assertEqual(json.loads(checked.stdout)["result"], "EXTERNAL_RETIREMENT_READY")

        private_data = installed / "api-runtime/.data"
        private_data.mkdir(mode=0o755)
        private_state = private_data / "state.json"
        write(private_state, "initial private state\n", 0o600)
        with_private_data = retirement(
            "check-external-retirement", intent=intent,
            authorization=authorization, deployment_lock=lock)
        self.assertEqual(with_private_data.returncode, 0, with_private_data.stderr)
        write(private_state, "changed private state\n", 0o600)
        changed_private_data = retirement(
            "check-external-retirement", intent=intent,
            authorization=authorization, deployment_lock=lock)
        self.assertEqual(changed_private_data.returncode, 0, changed_private_data.stderr)

        extra = installed / "api-runtime/unindexed.txt"
        write(extra, "not private data\n", 0o600)
        rejected = retirement(
            "check-external-retirement", intent=intent,
            authorization=authorization, deployment_lock=lock)
        self.assertEqual(rejected.returncode, 2, rejected.stderr)
        self.assertIn("release_index_inventory", rejected.stderr)
        extra.unlink()

        shutil.rmtree(private_data)
        private_target = installed / "api-runtime/private-target"
        private_target.mkdir(mode=0o755)
        private_data.symlink_to(private_target)
        rejected = retirement(
            "check-external-retirement", intent=intent,
            authorization=authorization, deployment_lock=lock)
        self.assertEqual(rejected.returncode, 2, rejected.stderr)
        self.assertIn("private_data_overlay_identity", rejected.stderr)
        private_data.unlink()
        private_target.rmdir()

        private_data.mkdir(mode=0o775)
        private_data.chmod(0o775)
        rejected = retirement(
            "check-external-retirement", intent=intent,
            authorization=authorization, deployment_lock=lock)
        self.assertEqual(rejected.returncode, 2, rejected.stderr)
        self.assertIn("private_data_overlay_identity", rejected.stderr)
        private_data.rmdir()

        current.unlink()
        current.symlink_to(installed)
        snapshot(deployed=True)
        marker = installed / "DEPLOYED"
        write(marker, json.dumps({"release": self.release_id, "target": self.target,
                                  "accepted": "ACEITE TÉCNICO PASS", "dumpSha256": bind(dump)["sha256"]}), 0o600)
        # Next creates this derived cache only after activation.  The sealed
        # external contract remains byte-exact and its original metrics remain
        # authoritative for every non-cache path.
        cache = installed / "frontend-runtime/.next/cache"
        images = cache / "images"
        cache_key = images / "RuntimeCacheCreatedAfterActivation1234567890"
        cache_key.mkdir(parents=True)
        for directory in (cache, images, cache_key):
            directory.chmod(0o755)
        cache_leaf = cache_key / "14400.runtime-cache-after-activation.webp"
        cache_leaf.write_bytes(b"derived after activation")
        cache_leaf.chmod(0o644)
        for mutation, predicate in (
            ("symlink", "runtime_cache_symlink"),
            ("hardlink", "runtime_cache_file"),
            ("invalid", "runtime_cache_file"),
            ("wrong-path", "release_index_inventory"),
        ):
            with self.subTest(external_runtime_cache=mutation):
                extra = None
                original = cache_leaf.read_bytes()
                cache_leaf.unlink()
                try:
                    if mutation == "symlink":
                        cache_leaf.symlink_to(installed / "manifest.json")
                    elif mutation == "hardlink":
                        os.link(installed / "manifest.json", cache_leaf)
                    else:
                        cache_leaf.write_bytes(original); cache_leaf.chmod(0o644)
                        extra = (images / "bad.webp" if mutation == "invalid"
                                 else installed / "frontend-runtime/.next/not-cache")
                        extra.write_bytes(b"not authorized"); extra.chmod(0o644)
                    rejected = retirement(
                        "check-external-retirement", intent=intent,
                        authorization=authorization, deployment_lock=lock)
                    self.assertEqual(rejected.returncode, 2, rejected.stderr)
                    self.assertIn(predicate, rejected.stderr)
                finally:
                    if cache_leaf.exists() or cache_leaf.is_symlink(): cache_leaf.unlink()
                    if extra is not None and (extra.exists() or extra.is_symlink()): extra.unlink()
                    cache_leaf.write_bytes(original); cache_leaf.chmod(0o644)
        checked_after_activation = retirement(
            "check-external-retirement", intent=intent,
            authorization=authorization, deployment_lock=lock)
        self.assertEqual(checked_after_activation.returncode, 0,
                         checked_after_activation.stderr)
        receipt = evidence / "local-receipt"
        executed = retirement("execute", intent=intent, authorization=authorization, operational_state=operational,
                              deployment_lock=lock, receipt_root=receipt, review_output=review)
        self.assertEqual(executed.returncode, 0, executed.stderr)
        closure = json.loads((receipt / "execution-receipt.private.json").read_bytes())
        self.assertEqual(closure["state"], "DEPLOYED_RETENTION_INCOMPLETE" if debt else "DEPLOYED_SANITIZED")
        self.assertEqual(closure["attemptedCommands"], 0)
        self.assertEqual(closure["removedPaths"], [])
        self.assertEqual(cache_leaf.read_bytes(), b"derived after activation")
        shutil.rmtree(cache)
        self.assertEqual((receipt / "command-results.private.jsonl").read_bytes(), b"")
        self.assertEqual(json.loads(review.read_bytes())["state"], "QUARANTINED" if debt else "SANITIZED")
        if debt:
            self.assertEqual(closure["externalRetentionDebt"], debt)
        marker.unlink()

    def test_recovery_install_reuses_exact_staging_without_reextracting(self) -> None:
        final = self.releases / self.release_id
        staged = self.releases / f".{self.release_id}.installing"
        shutil.copytree(self.release, staged, symlinks=True)
        staged.chmod(0o700)
        inode = staged.stat().st_ino
        manifest, manifest_sha = self.recovery_manifest(staged)
        try:
            result = invoke(
                *self.install_arguments(),
                "--recovery-manifest", str(manifest),
                "--recovery-manifest-sha256", manifest_sha,
            )
            self.assertEqual(result.returncode, 0, (result.stdout, result.stderr))
            payload = json.loads(result.stdout)
            self.assertTrue(payload["recoveredExistingStaging"])
            self.assertFalse(staged.exists())
            self.assertEqual(final.stat().st_ino, inode)
            self.assertEqual(stat.S_IMODE(final.stat().st_mode), 0o755)
            self.assertEqual(self.verify(final).returncode, 0)
        finally:
            if final.exists():
                shutil.rmtree(final)
            if staged.exists():
                shutil.rmtree(staged)

    def test_recovery_identity_drift_denies_without_mutating_staging(self) -> None:
        staged = self.releases / f".{self.release_id}.installing"
        shutil.copytree(self.release, staged, symlinks=True)
        staged.chmod(0o700)
        manifest, manifest_sha = self.recovery_manifest(
            staged, inode=staged.stat().st_ino + 1)
        before = (staged.stat().st_ino, stat.S_IMODE(staged.stat().st_mode))
        try:
            result = invoke(
                *self.install_arguments(),
                "--recovery-manifest", str(manifest),
                "--recovery-manifest-sha256", manifest_sha,
            )
            self.assert_denied(result, "install_recovery_staging_identity")
            self.assertEqual(
                (staged.stat().st_ino, stat.S_IMODE(staged.stat().st_mode)),
                before,
            )
            self.assertFalse((self.releases / self.release_id).exists())
        finally:
            if staged.exists():
                shutil.rmtree(staged)

    def test_release_root_mode_is_part_of_verified_identity(self) -> None:
        root = self.copy_release("invalid-release-root-mode")
        root.chmod(0o700)
        self.assert_denied(self.verify(root), "release_directory_identity")

    def test_failed_command_preserves_private_output_without_printing_it(self) -> None:
        root = self.base / "failed-command-evidence"
        root.mkdir()
        secret_output = "private diagnostic value must not reach stderr\n"
        with self.assertRaises(MODULE.Denied) as caught:
            MODULE.run(
                ["sh", "-c", f"printf '{secret_output}'; exit 37"],
                self.repo,
                os.environ.copy(),
                failure_root=root,
                stage="root_npm_ci",
            )
        message = str(caught.exception)
        evidence = root / "failure-evidence.private"
        metadata_path = evidence / "root_npm_ci.private.json"
        output_path = evidence / "root_npm_ci.output.private.log"
        self.assertIn("command_failed:root_npm_ci", message)
        self.assertIn(f"cwd={self.repo}", message)
        self.assertIn("exit=37", message)
        self.assertIn(f"evidence={metadata_path}", message)
        self.assertNotIn(secret_output.strip(), message)
        self.assertEqual(stat.S_IMODE(evidence.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(metadata_path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(output_path.stat().st_mode), 0o600)
        self.assertEqual(output_path.read_text(), secret_output)
        metadata = json.loads(metadata_path.read_text())
        self.assertEqual(metadata["schemaVersion"], 1)
        self.assertEqual(metadata["stage"], "root_npm_ci")
        self.assertEqual(metadata["cwd"], str(self.repo))
        self.assertEqual(metadata["exitCode"], 37)
        self.assertEqual(metadata["outputFile"], output_path.name)
        self.assertEqual(metadata["outputSize"], len(secret_output.encode()))
        self.assertEqual(metadata["outputSha256"], hashlib.sha256(secret_output.encode()).hexdigest())

    def test_authenticated_deployed_marker_is_the_only_allowed_operational_addition(self) -> None:
        root = self.copy_release("deployed-marker")
        marker = root / "DEPLOYED"
        write(marker, '{"state":"DEPLOYED"}\n', 0o600)
        marker_sha256 = hashlib.sha256(marker.read_bytes()).hexdigest()
        self.assert_denied(self.verify(root), "release_root_inventory")
        accepted = self.verify(root, marker_sha256)
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        self.assertEqual(json.loads(accepted.stdout)["operationalMarkerSha256"], marker_sha256)
        self.assert_denied(self.verify(root, "0" * 64), "deployed_marker_mismatch")
        marker.chmod(0o644)
        self.assert_denied(self.verify(root, marker_sha256), "deployed_marker_identity")

    def test_deployed_marker_symlink_and_package_override_are_denied(self) -> None:
        root = self.copy_release("deployed-marker-symlink")
        marker = root / "DEPLOYED"
        marker.symlink_to(root / "manifest.json")
        self.assert_denied(self.verify(root, hashlib.sha256((root / "manifest.json").read_bytes()).hexdigest()),
                           "not_regular:DEPLOYED")
        package_result = invoke(
            "verify", "--package", str(self.package), "--target", self.target,
            "--release-id", self.release_id, "--components", COMPONENTS,
            "--deployed-marker-sha256", "a" * 64,
        )
        self.assert_denied(package_result, "deployed_marker_package")

    def test_runtime_addition_denied(self) -> None:
        root = self.copy_release("extra")
        write(root / "api-runtime/extra.js", "extra\n")
        self.assert_denied(self.verify(root), "release_index_inventory")

    def test_current_release_contract_allows_only_literal_private_data_overlay(self) -> None:
        root = self.copy_release("current-overlay-valid")
        overlay = root / "api-runtime/.data"
        write(overlay / "private/state.json", "mutable\n", 0o600)
        overlay.chmod(0o755)
        accepted = self.verify_contract_overlay(root)
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        observed = json.loads(accepted.stdout)["privateDataOverlay"]
        self.assertEqual((observed["present"], observed["path"], observed["mode"]),
                         (True, "api-runtime/.data", 0o755))

        (overlay / "private/state.json").write_text("changed\n")
        self.assertEqual(self.verify_contract_overlay(root).returncode, 0)
        write(root / "api-runtime/unindexed.txt", "extra\n")
        self.assert_denied(self.verify_contract_overlay(root), "release_index_inventory")

    def test_current_release_contract_accepts_absent_overlay_and_denies_appearance_during_scan(self) -> None:
        root = self.copy_release("current-overlay-absent")
        accepted = self.verify_contract_overlay(root)
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        self.assertEqual(json.loads(accepted.stdout)["privateDataOverlay"], {
            "present": False,
            "path": "api-runtime/.data",
            "classification": "PRIVATE_DATA_NEVER_RETIRE",
            "state": "ACTIVE_DEPENDENCY",
        })

        absent = MODULE.validate_private_data_overlay(root)
        appeared = {
            "present": True,
            "path": "api-runtime/.data",
            "classification": "PRIVATE_DATA_NEVER_RETIRE",
            "state": "ACTIVE_DEPENDENCY",
            "rootIdentity": {"device": 1, "inode": 2},
            "ownerUid": root.stat().st_uid,
            "groupGid": root.stat().st_gid,
            "mode": 0o755,
            "observedEntries": 1,
        }
        with patch.object(MODULE, "validate_private_data_overlay",
                          side_effect=[absent, appeared]):
            with self.assertRaises(MODULE.Denied) as caught:
                MODULE.scan_runtime(root, allow_private_data_overlay=True)
        self.assertIn("legacy_overlay_changed", str(caught.exception))

    def test_current_release_contract_denies_overlay_symlink_and_unsafe_identity(self) -> None:
        linked = self.copy_release("current-overlay-symlink")
        target = linked / "api-runtime/private-target"; target.mkdir()
        (linked / "api-runtime/.data").symlink_to(target)
        self.assert_denied(self.verify_contract_overlay(linked), "private_data_overlay_identity")

        writable = self.copy_release("current-overlay-writable")
        overlay = writable / "api-runtime/.data"; overlay.mkdir(mode=0o775); overlay.chmod(0o775)
        self.assert_denied(self.verify_contract_overlay(writable), "private_data_overlay_identity")

    def test_private_data_overlay_contract_is_installed_only_and_hash_bound(self) -> None:
        contract = self.output_a / "generation-artifacts.private.json"
        original_contract = json.loads(contract.read_text())
        package = invoke(
            "verify", "--package", str(self.package), "--target", self.target,
            "--release-id", self.release_id, "--components", COMPONENTS,
            "--artifact-contract", str(contract),
            "--artifact-contract-sha256", hashlib.sha256(contract.read_bytes()).hexdigest(),
        )
        self.assert_denied(package, "private_data_contract_binding")
        root = self.copy_release("current-overlay-bad-contract-hash")
        bad = invoke(
            "verify", "--release-root", str(root), "--target", self.target,
            "--release-id", self.release_id, "--components", COMPONENTS,
            "--artifact-contract", str(contract), "--artifact-contract-sha256", "0" * 64,
        )
        self.assert_denied(bad, "private_data_contract_identity")

        missing = json.loads(contract.read_text())
        missing.pop("privateDataOverlay")
        write(contract, json.dumps(missing, sort_keys=True, separators=(",", ":")) + "\n", 0o600)
        absent = self.verify_contract_overlay(root)
        self.assert_denied(absent, "private_data_contract_schema")

        wrong_path = original_contract
        wrong_path["privateDataOverlay"]["path"] = "api-runtime/.other"
        write(contract, json.dumps(wrong_path, sort_keys=True, separators=(",", ":")) + "\n", 0o600)
        mismatched = self.verify_contract_overlay(root)
        self.assert_denied(mismatched, "private_data_contract_overlay")

    def test_a959_installed_overlay_is_closed_and_does_not_relax_package_inventory(self) -> None:
        root, marker_sha = self.copy_a959_release("a959-overlay-valid")
        write(root / "api-runtime/.data/private/state.json", "fixture-private-state\n", 0o600)
        (root / "api-runtime/.data").chmod(0o755)
        accepted = self.verify_a959_overlay(root, marker_sha)
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        result = json.loads(accepted.stdout)
        self.assertEqual(result["indexEntries"], len(json.loads((root / "index.sha256").read_text())["entries"]))
        self.assertEqual(result["privateDataOverlay"]["path"], "api-runtime/.data")
        self.assertEqual(result["privateDataOverlay"]["classification"], "PRIVATE_DATA_NEVER_RETIRE")
        self.assertEqual(result["privateDataOverlay"]["state"], "ACTIVE_DEPENDENCY")

        strict = invoke("verify", "--release-root", str(root), "--target", MODULE.A959_LEGACY_TARGET,
                        "--release-id", MODULE.A959_LEGACY_RELEASE_ID, "--components", COMPONENTS,
                        "--deployed-marker-sha256", marker_sha)
        self.assert_denied(strict, "forbidden_release_entry:api-runtime/.data")
        package = invoke("verify", "--package", str(self.package), "--target", MODULE.A959_LEGACY_TARGET,
                         "--release-id", MODULE.A959_LEGACY_RELEASE_ID, "--components", COMPONENTS,
                         "--legacy-a959-private-data-overlay")
        self.assert_denied(package, "legacy_a959_private_data_overlay_package")

        contaminated = self.copy_release("package-with-private-data")
        write(contaminated / "api-runtime/.data/state.json", "must-not-ship\n", 0o600)
        contaminated_package = contaminated.parent / "contaminated.tar.xz"
        MODULE.write_package(contaminated, contaminated_package, int(EPOCH))
        package_result = invoke("verify", "--package", str(contaminated_package),
                                "--target", self.target, "--release-id", self.release_id,
                                "--components", COMPONENTS)
        self.assert_denied(package_result, "forbidden_release_entry:api-runtime/.data")

    def test_a959_overlay_denies_wrong_path_symlink_escape_and_unrelated_addition(self) -> None:
        wrong, marker_sha = self.copy_a959_release("a959-overlay-wrong-path")
        write(wrong / "api-runtime/.private-data/state.json", "state\n", 0o600)
        self.assert_denied(self.verify_a959_overlay(wrong, marker_sha),
                           "legacy_a959_private_data_overlay_missing")

        linked, marker_sha = self.copy_a959_release("a959-overlay-symlink")
        target = linked / "api-runtime/private-target"; target.mkdir()
        (linked / "api-runtime/.data").symlink_to(target)
        self.assert_denied(self.verify_a959_overlay(linked, marker_sha),
                           "legacy_a959_private_data_overlay_identity")

        escaped, marker_sha = self.copy_a959_release("a959-overlay-escape")
        overlay = escaped / "api-runtime/.data"; overlay.mkdir(mode=0o755); overlay.chmod(0o755)
        (overlay / "outside").symlink_to("/etc/passwd")
        self.assert_denied(self.verify_a959_overlay(escaped, marker_sha),
                           "legacy_a959_private_data_overlay_symlink")

        writable, marker_sha = self.copy_a959_release("a959-overlay-writable")
        writable_overlay = writable / "api-runtime/.data"; writable_overlay.mkdir(mode=0o775)
        writable_overlay.chmod(0o775)
        self.assert_denied(self.verify_a959_overlay(writable, marker_sha),
                           "legacy_a959_private_data_overlay_identity")

        extra, marker_sha = self.copy_a959_release("a959-overlay-extra")
        (extra / "api-runtime/.data").mkdir(mode=0o755)
        (extra / "api-runtime/.data").chmod(0o755)
        write(extra / "api-runtime/unindexed.txt", "extra\n")
        self.assert_denied(self.verify_a959_overlay(extra, marker_sha), "release_index_inventory")

    def test_f160_cache_overlay_is_exact_mutable_and_forbidden_from_packages(self) -> None:
        root, marker_sha = self.copy_f160_release("f160-cache-valid")
        cache = root / "frontend-runtime/.next/cache"
        write(cache / "webpack/state.bin", "mutable-cache\n", 0o600)
        cache.chmod(0o755)
        accepted = self.verify_f160_overlay(root, marker_sha)
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        observed = json.loads(accepted.stdout)["runtimeCacheOverlay"]
        self.assertEqual((observed["path"], observed["classification"], observed["state"]),
                         ("frontend-runtime/.next/cache", "EPHEMERAL_RUNTIME_CACHE",
                          "ACTIVE_DEPENDENCY"))
        write(cache / "webpack/state.bin", "changed-cache\n", 0o600)
        self.assertEqual(self.verify_f160_overlay(root, marker_sha).returncode, 0)

        wrong, wrong_marker = self.copy_f160_release("f160-cache-wrong-path")
        write(wrong / "frontend-runtime/.next/runtime-cache/state", "wrong\n", 0o600)
        self.assert_denied(self.verify_f160_overlay(wrong, wrong_marker),
                           "legacy_f160_runtime_cache_overlay_missing")

        linked, linked_marker = self.copy_f160_release("f160-cache-symlink")
        target = linked / "frontend-runtime/cache-target"; target.mkdir()
        (linked / "frontend-runtime/.next/cache").symlink_to(target)
        self.assert_denied(self.verify_f160_overlay(linked, linked_marker),
                           "legacy_f160_runtime_cache_overlay_identity")

        contaminated = self.copy_release("package-with-runtime-cache")
        write(contaminated / "frontend-runtime/.next/cache/state", "must-not-ship\n", 0o600)
        contaminated_package = contaminated.parent / "contaminated.tar.xz"
        MODULE.write_package(contaminated, contaminated_package, int(EPOCH))
        package_result = invoke("verify", "--package", str(contaminated_package),
                                "--target", self.target, "--release-id", self.release_id,
                                "--components", COMPONENTS)
        self.assert_denied(package_result,
                           "forbidden_release_entry:frontend-runtime/.next/cache")

    def test_nominal_image_cache_stays_confined_without_private_overlay(self) -> None:
        root = self.copy_release("nominal-next-image-cache")
        marker = root / "DEPLOYED"
        write(marker, '{"state":"DEPLOYED"}\n', 0o600)
        cache = root / "frontend-runtime/.next/cache"
        key = cache / "images/RuntimeCacheAfterActivation1234567890"
        image = key / "14400.runtime-cache-after-activation.webp"
        write(image, "image fixture", 0o644)
        for directory in (cache, key.parent, key):
            directory.chmod(0o755)
        args = ("verify", "--release-root", str(root), "--target", self.target,
                "--release-id", self.release_id, "--components", COMPONENTS,
                "--deployed-marker-sha256", hashlib.sha256(marker.read_bytes()).hexdigest(),
                "--runtime-cache-policy", "NEXT_IMAGE_CACHE_V1")
        accepted = invoke(*args)
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        result = json.loads(accepted.stdout)
        self.assertNotIn("privateDataOverlay", result)
        self.assertEqual(result["runtimeCacheOverlay"], {
            "path": "frontend-runtime/.next/cache", "classification": "EPHEMERAL_RUNTIME_CACHE",
            "state": "ACTIVE_DEPENDENCY", "rootIdentity": {
                "device": cache.stat().st_dev, "inode": cache.stat().st_ino},
            "ownerUid": cache.stat().st_uid, "groupGid": cache.stat().st_gid,
            "mode": 0o755, "observedEntries": 4})
        write(cache / "outside-images.bin", "not covered by the policy", 0o644)
        self.assert_denied(invoke(*args),
                           "forbidden_release_entry:frontend-runtime/.next/cache/outside-images.bin")

    def test_p00_cache_overlay_is_closed_to_known_releases_and_denies_external_drift(self) -> None:
        release_id, target = next(iter(MODULE.P00_LEGACY_RUNTIME_CACHE_RELEASES.items()))
        root = self.base / "p00-cache" / release_id
        root.parent.mkdir()
        shutil.copytree(self.release, root, symlinks=True)
        manifest = json.loads((root / "manifest.json").read_text())
        manifest["releaseId"] = release_id; manifest["targetCommit"] = target
        (root / "manifest.json").write_text(
            json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n")
        marker = root / "DEPLOYED"; write(marker, '{"state":"DEPLOYED"}\n', 0o600)
        cache = root / "frontend-runtime/.next/cache"
        write(cache / "webpack/state.bin", "derived\n", 0o600); cache.chmod(0o755)
        args = ("verify", "--release-root", str(root), "--target", target,
                "--release-id", release_id, "--components", COMPONENTS,
                "--deployed-marker-sha256", hashlib.sha256(marker.read_bytes()).hexdigest(),
                "--legacy-p00-runtime-cache-overlay")
        accepted = invoke(*args)
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        self.assertEqual(json.loads(accepted.stdout)["runtimeCacheOverlay"]["path"],
                         "frontend-runtime/.next/cache")
        write(root / "frontend-runtime/unclassified.extra", "drift\n", 0o600)
        self.assert_denied(invoke(*args), "release_index_inventory")
        wrong = list(args); wrong[wrong.index("--release-id") + 1] = "immutable-unknown"
        self.assert_denied(invoke(*wrong), "legacy_p00_runtime_cache_overlay_binding")

    def test_runtime_removal_denied(self) -> None:
        root = self.copy_release("missing")
        (root / "api-runtime/dist/index.js").unlink()
        self.assert_denied(self.verify(root), "release_index_inventory")

    def test_runtime_modification_denied(self) -> None:
        root = self.copy_release("modified")
        write(root / "api-runtime/dist/index.js", "changed\n")
        self.assert_denied(self.verify(root), "release_index_mismatch:api-runtime/dist/index.js")

    def test_directory_mode_denied(self) -> None:
        root = self.copy_release("mode")
        (root / "frontend-runtime/.next").chmod(0o700)
        self.assert_denied(self.verify(root), "release_index_mismatch:frontend-runtime/.next")

    def test_broken_symlink_denied(self) -> None:
        root = self.copy_release("broken-link")
        link = root / "frontend-runtime/node_modules/.bin/next"
        link.unlink()
        link.symlink_to("../missing/next")
        self.assert_denied(self.verify(root), "release_symlink_broken:frontend-runtime/node_modules/.bin/next")

    def test_escaping_symlink_denied(self) -> None:
        root = self.copy_release("escape-link")
        link = root / "frontend-runtime/node_modules/.bin/next"
        link.unlink()
        link.symlink_to("/etc/passwd")
        self.assert_denied(self.verify(root), "release_symlink_escape:frontend-runtime/node_modules/.bin/next")

    def test_stale_manifest_metadata_denied(self) -> None:
        root = self.copy_release("stale")
        manifest = json.loads((root / "manifest.json").read_text())
        manifest["runtimes"]["frontend"]["buildId"] = "stale"
        (root / "manifest.json").write_text(json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n")
        self.assert_denied(self.verify(root), "release_frontend_build_id")

    def test_missing_build_id_denied(self) -> None:
        root = self.copy_release("missing-build-id")
        (root / "frontend-runtime/.next/BUILD_ID").unlink()
        self.assert_denied(self.verify(root), "release_index_inventory")

    def test_invalid_build_id_denied(self) -> None:
        root = self.copy_release("invalid-build-id")
        write(root / "frontend-runtime/.next/BUILD_ID", "bad\ninternal\n")
        self.assert_denied(self.verify(root), "release_index_mismatch:frontend-runtime/.next/BUILD_ID")

    def test_build_id_reader_rejects_empty_internal_newline_and_non_ascii(self) -> None:
        root = self.base / "build-id-format-cases"
        root.mkdir()
        for index, raw in enumerate((b"", b"bad\ninternal", b"bad value", b"\xff")):
            path = root / str(index)
            path.write_bytes(raw)
            with self.assertRaises(MODULE.Denied):
                MODULE.read_build_id(path)
        valid = root / "valid"
        valid.write_bytes(b"valid_BUILD-ID_1\n")
        self.assertEqual(MODULE.read_build_id(valid), "valid_BUILD-ID_1")

    def test_different_runtime_identity_denied(self) -> None:
        root = self.copy_release("different-runtime")
        write(root / "frontend-runtime/.next/BUILD_ID", "different\n")
        self.assert_denied(self.verify(root), "release_index_mismatch:frontend-runtime/.next/BUILD_ID")

    def test_truncated_package_denied(self) -> None:
        package = self.base / "truncated.tar.xz"
        package.write_bytes(self.package.read_bytes()[:1024])
        result = invoke("verify", "--package", str(package), "--target", self.target,
                        "--release-id", self.release_id, "--components", COMPONENTS)
        self.assert_denied(result, "package_integrity")

    def test_incomplete_or_reused_output_denied(self) -> None:
        existing = self.outputs / "existing-output"
        existing.mkdir()
        release_id = "immutable-incomplete"
        capacity = capacity_contract(
            self.base / "incomplete-capacity.private.json",
            self.base, self.target, release_id,
        )
        result = invoke("build", "--repo", str(self.repo), "--target", self.target,
                        "--release-id", release_id, "--components", COMPONENTS,
                        "--output", str(existing), "--source-date-epoch", EPOCH,
                        "--installed-releases-root", str(self.releases),
                        "--capacity-contract", str(capacity), "--root-policy", str(self.root_policy),
                        "--root-policy-sha256", self.root_policy_sha, env=self.env)
        self.assert_denied(result, "output_exists")

    def test_clean_target_repo_outside_canonical_worktrees_is_denied(self) -> None:
        external = self.base / "external-clean-repo"
        subprocess.run(["git", "clone", "-q", str(self.repo), str(external)], check=True)
        release_id = "immutable-external-repo"
        output = self.outputs / "external-output"
        capacity = capacity_contract(self.base / "external-capacity.private.json",
                                     self.base, self.target, release_id)
        result = invoke(
            "build", "--repo", str(external), "--target", self.target,
            "--release-id", release_id, "--components", COMPONENTS,
            "--output", str(output), "--source-date-epoch", EPOCH,
            "--installed-releases-root", str(self.releases),
            "--capacity-contract", str(capacity), "--root-policy", str(self.root_policy),
            "--root-policy-sha256", self.root_policy_sha, env=self.env,
        )
        self.assert_denied(result, "repo_outside_canonical_build_worktrees")
        self.assertFalse(output.exists())

    def test_external_output_and_release_root_are_denied_before_build(self) -> None:
        external_parent = self.base / "external-output-parent"
        external_parent.mkdir()
        external_releases = self.base / "external-releases"
        external_releases.mkdir()
        for release_id, output, releases, predicate in (
            ("immutable-external-output", external_parent / "generation", self.releases,
             "build_builder_identity"),
            ("immutable-external-releases", self.outputs / "external-releases-generation",
             external_releases, "installed_releases_root_mismatch"),
        ):
            capacity = capacity_contract(
                self.base / f"{release_id}.capacity.private.json",
                self.base, self.target, release_id,
            )
            args = MODULE.parser().parse_args([
                "build", "--repo", str(self.repo), "--target", self.target,
                "--release-id", release_id, "--components", COMPONENTS,
                "--output", str(output), "--installed-releases-root", str(releases),
                "--source-date-epoch", EPOCH, "--capacity-contract", str(capacity),
                "--root-policy", str(self.root_policy),
                "--root-policy-sha256", self.root_policy_sha,
            ])
            with patch.object(MODULE, "toolchain") as tool:
                with self.assertRaisesRegex(MODULE.Denied, predicate):
                    MODULE.build(args)
                tool.assert_not_called()
            self.assertFalse(output.exists())
        self.assertFalse((external_parent / ".generation-build.lock").exists())

    def test_capacity_denied_before_output_or_npm(self) -> None:
        release_id = "immutable-capacity-denied"
        output = self.outputs / "capacity-denied-output"
        usage = os.statvfs(self.base)
        capacity = capacity_contract(
            self.base / "capacity-denied.private.json", self.base, self.target, release_id,
            reserve_bytes=usage.f_blocks * usage.f_frsize + 1,
        )
        result = invoke(
            "build", "--repo", str(self.repo), "--target", self.target,
            "--release-id", release_id, "--components", COMPONENTS,
            "--output", str(output), "--source-date-epoch", EPOCH,
            "--installed-releases-root", str(self.releases),
            "--capacity-contract", str(capacity), "--root-policy", str(self.root_policy),
            "--root-policy-sha256", self.root_policy_sha, env=self.env,
        )
        self.assert_denied(result, "capacity_bytes:")
        self.assertFalse(output.exists())

    def test_capacity_contract_rejects_zero_budget(self) -> None:
        release_id = "immutable-zero-budget"
        capacity = capacity_contract(
            self.base / "zero-budget.private.json", self.base, self.target, release_id
        )
        value = json.loads(capacity.read_text())
        value["operationalReserveBytes"] = 0
        write(capacity, json.dumps(value, sort_keys=True) + "\n", 0o600)
        with self.assertRaises(MODULE.Denied) as caught:
            MODULE.read_capacity_contract(
                capacity, self.repo, self.base, self.target, release_id
            )
        self.assertIn("capacity_contract_value:operationalReserveBytes", str(caught.exception))

    def test_capacity_contract_uses_contract_derived_observation_margin(self) -> None:
        release_id = "immutable-capacity-derived"
        capacity = capacity_contract(
            self.base / "capacity-derived.private.json", self.base, self.target, release_id
        )
        from types import SimpleNamespace
        contract = json.loads(capacity.read_text())
        contracted = sum(contract[field] for field in MODULE.CAPACITY_BYTE_FIELDS)
        margin = contract["failureEvidenceBytes"]
        usage = SimpleNamespace(
            f_bavail=contracted + margin - 1, f_frsize=1, f_favail=1_000_000
        )
        with patch.object(MODULE.os, "statvfs", return_value=usage):
            with self.assertRaisesRegex(MODULE.Denied, "capacity_bytes"):
                MODULE.read_capacity_contract(
                    capacity, self.repo, self.base, self.target, release_id
                )

        below_historical_floor = SimpleNamespace(
            f_bavail=contracted + margin, f_frsize=1, f_favail=1_000_000
        )
        with patch.object(MODULE.os, "statvfs", return_value=below_historical_floor):
            accepted = MODULE.read_capacity_contract(
                capacity, self.repo, self.base, self.target, release_id
            )
        self.assertEqual(accepted["contractRequiredBytes"], contracted)
        self.assertEqual(accepted["admissionMarginBytes"], margin)
        self.assertEqual(accepted["requiredBytes"], contracted + margin)
        self.assertEqual(accepted["admissionMarginSource"], "failureEvidenceBytes")
        self.assertEqual(
            accepted["admissionFormula"],
            "sum(capacityByteFields)+failureEvidenceBytes",
        )

    def test_p00_override_is_historical_evidence_and_never_waives_derived_gate(self) -> None:
        from types import SimpleNamespace
        release_id = "immutable-p00-capacity-floor"
        capacity = capacity_contract(
            self.base / "p00-capacity-floor.private.json", self.base, self.target, release_id
        )
        current = dt.datetime(2026, 10, 28, 12, tzinfo=dt.timezone.utc)
        override, override_sha = p00_static_floor_override(
            self.base / "p00-static-floor-override.private.json", capacity,
            self.target, release_id, issued=current - dt.timedelta(minutes=5),
            expires=current + dt.timedelta(hours=1),
        )
        floor = 12 * 1024 * 1024 * 1024
        sufficient = SimpleNamespace(f_bavail=floor - 1, f_frsize=1, f_favail=1_000_000)
        with patch.object(MODULE.os, "statvfs", return_value=sufficient):
            result = MODULE.read_capacity_contract(
                capacity, self.repo, self.base, self.target, release_id,
                override, override_sha, current,
            )
        self.assertEqual(result["availableBytes"], floor - 1)
        self.assertEqual(result["p00StaticFloorOverride"]["historicalWaiver"],
                         "MINIMUM_BUILD_FREE_BYTES")
        self.assertFalse(result["p00StaticFloorOverride"]["effectiveAdmissionWaiver"])
        self.assertEqual(result["p00StaticFloorOverride"]["sha256"], override_sha)

        below_budget = SimpleNamespace(f_bavail=1, f_frsize=1, f_favail=1_000_000)
        with patch.object(MODULE.os, "statvfs", return_value=below_budget), \
                self.assertRaisesRegex(MODULE.Denied, "capacity_bytes"):
            MODULE.read_capacity_contract(
                capacity, self.repo, self.base, self.target, release_id,
                override, override_sha, current,
            )
        low_inodes = SimpleNamespace(f_bavail=floor - 1, f_frsize=1, f_favail=1)
        with patch.object(MODULE.os, "statvfs", return_value=low_inodes), \
                self.assertRaisesRegex(MODULE.Denied, "capacity_inodes"):
            MODULE.read_capacity_contract(
                capacity, self.repo, self.base, self.target, release_id,
                override, override_sha, current,
            )

        checkpoint_usage = SimpleNamespace(f_bavail=1, f_frsize=1, f_favail=1_000_000)
        with patch.object(MODULE.os, "statvfs", return_value=checkpoint_usage), \
                self.assertRaisesRegex(MODULE.Denied, "capacity_checkpoint"):
            MODULE.capacity_checkpoint(result, "after_override")

    def test_p00_override_rejects_expiry_binding_identity_and_open_schema(self) -> None:
        from types import SimpleNamespace
        release_id = "immutable-p00-invalid"
        capacity = capacity_contract(
            self.base / "p00-invalid-capacity.private.json", self.base, self.target, release_id
        )
        current = dt.datetime(2026, 10, 28, 12, tzinfo=dt.timezone.utc)
        floor = 12 * 1024 * 1024 * 1024
        usage = SimpleNamespace(f_bavail=floor - 1, f_frsize=1, f_favail=1_000_000)

        def denied(name: str, mutate, predicate: str, *, expected_sha: str | None = None,
                   symlink: bool = False, mode: int = 0o600) -> None:
            path, digest = p00_static_floor_override(
                self.base / f"p00-{name}.private.json", capacity, self.target, release_id,
                issued=current - dt.timedelta(minutes=5), expires=current + dt.timedelta(hours=1),
            )
            if mutate is not None:
                value = json.loads(path.read_text())
                mutate(value)
                write(path, json.dumps(value, sort_keys=True) + "\n", mode)
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
            elif mode != 0o600:
                path.chmod(mode)
            if symlink:
                target = path.with_suffix(".target")
                path.rename(target)
                path.symlink_to(target)
            with patch.object(MODULE.os, "statvfs", return_value=usage), \
                    self.assertRaisesRegex(MODULE.Denied, predicate):
                MODULE.read_capacity_contract(
                    capacity, self.repo, self.base, self.target, release_id,
                    path, expected_sha or digest, current,
                )

        denied("expired", lambda value: value.update(
            issuedAtUtc="2026-10-28T10:00:00Z", expiresAtUtc="2026-10-28T11:00:00Z"
        ), "p00_static_floor_override_time")
        denied("target", lambda value: value.update(targetCommit="f" * 40),
               "p00_static_floor_override_binding")
        denied("release", lambda value: value.update(releaseId="immutable-other"),
               "p00_static_floor_override_binding")
        denied("capacity", lambda value: value.update(capacityContractSha256="f" * 64),
               "p00_static_floor_override_binding")
        denied("extra", lambda value: value.update(extra=True),
               "p00_static_floor_override_schema")
        denied("mode", None, "p00_static_floor_override_identity", mode=0o664)
        denied("symlink", None, "not_regular", symlink=True)
        denied("hash", None, "p00_static_floor_override_identity", expected_sha="f" * 64)

    def test_p00_override_is_recorded_in_lifecycle_and_artifact_contract(self) -> None:
        from types import SimpleNamespace
        release_id = "immutable-p00-evidence"
        parent = self.outputs / "p00-evidence-parent"
        parent.mkdir()
        output = parent / "p00-evidence-output"
        capacity = capacity_contract(
            self.base / "p00-evidence-capacity.private.json", self.base, self.target, release_id
        )
        override, override_sha = p00_static_floor_override(
            self.base / "p00-evidence-override.private.json", capacity, self.target, release_id
        )
        args = MODULE.parser().parse_args([
            "build", "--repo", str(self.repo), "--target", self.target,
            "--release-id", release_id, "--components", COMPONENTS,
            "--output", str(output), "--installed-releases-root", str(self.releases),
            "--source-date-epoch", EPOCH, "--capacity-contract", str(capacity),
            "--p00-static-floor-override", str(override),
            "--p00-static-floor-override-sha256", override_sha,
            "--root-policy", str(self.root_policy),
            "--root-policy-sha256", self.root_policy_sha,
        ])
        floor = 12 * 1024 * 1024 * 1024
        usage = SimpleNamespace(f_bavail=floor - 1, f_frsize=1, f_favail=1_000_000)
        try:
            with patch.dict(os.environ, self.env, clear=True), \
                    patch.object(MODULE.os, "statvfs", return_value=usage):
                args.handler(args)
            lifecycle = json.loads((output / "generation-lifecycle.private.json").read_text())
            self.assertEqual(lifecycle["capacity"]["p00StaticFloorOverride"]["sha256"],
                             override_sha)
            contract = json.loads((output / "generation-artifacts.private.json").read_text())
            evidence = [item for item in contract["artifacts"]
                        if item["path"] == str(override)]
            self.assertEqual(len(evidence), 1)
            self.assertEqual(evidence[0]["class"], "EVIDENCE_PRESERVE")
            self.assertEqual(evidence[0]["digest"], {"sha256": override_sha})
        finally:
            shutil.rmtree(parent, ignore_errors=True)

    def test_failed_generation_is_closed_as_failed(self) -> None:
        release_id = "immutable-failed-generation"
        output = self.outputs / "failed-generation-output"
        capacity = capacity_contract(
            self.base / "failed-generation-capacity.private.json",
            self.base, self.target, release_id,
        )
        args = MODULE.parser().parse_args([
            "build", "--repo", str(self.repo), "--target", self.target,
            "--release-id", release_id, "--components", COMPONENTS,
            "--output", str(output), "--source-date-epoch", EPOCH,
            "--installed-releases-root", str(self.releases),
            "--capacity-contract", str(capacity), "--root-policy", str(self.root_policy),
            "--root-policy-sha256", self.root_policy_sha,
        ])
        with patch.object(MODULE, "toolchain", side_effect=MODULE.Denied("fixture_failure")):
            with self.assertRaises(MODULE.Denied):
                MODULE.build(args)
        lifecycle = json.loads((output / "generation-lifecycle.private.json").read_text())
        self.assertEqual(lifecycle["state"], "FAILED")
        self.assertEqual(lifecycle["failureClass"], "Denied")
        self.assertEqual(lifecycle["classification"], "PENDING")
        self.assertEqual(lifecycle["dispositionState"], "RETENTION_DEBT")

    def test_pending_generation_blocks_before_output_or_command(self) -> None:
        parent = self.outputs / "generation-pending"
        parent.mkdir()
        try:
            previous = parent / "previous"
            previous.mkdir()
            write(previous / "generation-lifecycle.private.json", json.dumps({
                "schemaVersion": 1, "generationId": "previous",
                "state": "COMPLETE", "classification": "PENDING",
            }), 0o600)
            capacity = capacity_contract(parent / "capacity.json", parent, self.target, "next")
            output = parent / "next"
            args = MODULE.parser().parse_args([
                "build", "--repo", str(self.repo), "--target", self.target,
                "--release-id", "next", "--components", COMPONENTS,
                "--output", str(output), "--source-date-epoch", EPOCH,
                "--installed-releases-root", str(self.releases),
                "--capacity-contract", str(capacity), "--root-policy", str(self.root_policy),
                "--root-policy-sha256", self.root_policy_sha,
            ])
            with patch.object(MODULE, "toolchain") as tool:
                with self.assertRaisesRegex(MODULE.Denied, "generation_review_pending:previous"):
                    MODULE.build(args)
                tool.assert_not_called()
            self.assertFalse(output.exists())
        finally:
            shutil.rmtree(parent)

    def test_generation_review_is_bound_to_terminal_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory(prefix="generation-review-") as temp:
            parent = Path(temp)
            old = parent / "old"
            old.mkdir()
            lifecycle = old / "generation-lifecycle.private.json"
            write(lifecycle, json.dumps({"schemaVersion": 1, "generationId": "old", "state": "FAILED"}), 0o600)
            review = {"schemaVersion": 1, "generationId": "old",
                      "lifecycleSha256": hashlib.sha256(lifecycle.read_bytes()).hexdigest(),
                      "decision": "SANITIZED", "reviewer": "synthetic-test",
                      "reason": "diagnosis retained", "evidenceSha256": "a" * 64}
            write(old / "generation-review.private.json", json.dumps(review), 0o600)
            MODULE.require_generation_reviews(parent)
            review["lifecycleSha256"] = "b" * 64
            write(old / "generation-review.private.json", json.dumps(review), 0o600)
            with self.assertRaisesRegex(MODULE.Denied, "generation_review_invalid"):
                MODULE.require_generation_reviews(parent)

    def test_v1_preserve_is_retention_debt_and_sanitized_allows(self) -> None:
        with tempfile.TemporaryDirectory(prefix="generation-v1-review-") as temp:
            parent = Path(temp); old = parent / "old"; old.mkdir()
            lifecycle = old / "generation-lifecycle.private.json"
            write(lifecycle, json.dumps({"schemaVersion": 1, "generationId": "old", "state": "COMPLETE"}), 0o600)
            review = {"schemaVersion": 1, "generationId": "old",
                      "lifecycleSha256": hashlib.sha256(lifecycle.read_bytes()).hexdigest(),
                      "decision": "PRESERVE", "reviewer": "owner", "reason": "legacy",
                      "evidenceSha256": "a" * 64}
            write(old / "generation-review.private.json", json.dumps(review), 0o600)
            with self.assertRaisesRegex(MODULE.Denied, "retention_debt:old:v1_preserve"):
                MODULE.require_generation_reviews(parent)
            review["decision"] = "SANITIZED"
            write(old / "generation-review.private.json", json.dumps(review), 0o600)
            self.assertEqual(MODULE.require_generation_reviews(parent)[0]["state"], "SANITIZED")

    def test_pending_candidate_and_expired_override_deny_next_build(self) -> None:
        with tempfile.TemporaryDirectory(prefix="generation-v2-review-") as temp:
            parent = Path(temp); old = parent / "old"; old.mkdir()
            lifecycle = old / "generation-lifecycle.private.json"
            write(lifecycle, json.dumps({"schemaVersion": 1, "generationId": "old", "state": "COMPLETE"}), 0o600)
            base = {"schemaVersion": 2, "generationId": "old",
                    "lifecycleSha256": hashlib.sha256(lifecycle.read_bytes()).hexdigest(),
                    "reviewer": "owner", "reason": "candidate", "evidenceSha256": "a" * 64}
            write(old / "generation-review.private.json",
                  json.dumps({**base, "state": "CANDIDATE_PENDING_ACTIVATION"}), 0o600)
            with self.assertRaisesRegex(MODULE.Denied, "second_candidate_pending:old"):
                MODULE.require_generation_reviews(parent)
            write(old / "generation-review.private.json", json.dumps({
                **base, "state": "PRESERVE_OVERRIDE", "retainedBytes": 1,
                "responsible": "owner", "expiresAtUtc": "2026-01-01T00:00:00Z",
            }), 0o600)
            with self.assertRaisesRegex(MODULE.Denied, "generation_override_expired:old"):
                MODULE.require_generation_reviews(
                    parent, dt.datetime(2026, 10, 26, tzinfo=dt.timezone.utc)
                )
            write(old / "generation-review.private.json", json.dumps({
                **base, "state": "PRESERVE_OVERRIDE", "retainedBytes": 4096,
                "responsible": "owner", "expiresAtUtc": "2026-11-01T00:00:00Z",
            }), 0o600)
            accepted = MODULE.require_generation_reviews(
                parent, dt.datetime(2026, 10, 26, tzinfo=dt.timezone.utc)
            )
            self.assertEqual(accepted[0]["state"], "PRESERVE_OVERRIDE")
            write(lifecycle, json.dumps({"schemaVersion": 1, "generationId": "old", "state": "BUILDING"}), 0o600)
            with self.assertRaisesRegex(MODULE.Denied, "generation_not_terminal"):
                MODULE.require_generation_reviews(parent)

    def test_build_window_contention_never_unlinks_lock(self) -> None:
        with tempfile.TemporaryDirectory(prefix="generation-lock-") as temp:
            parent = Path(temp)
            with MODULE.generation_build_window(parent):
                with self.assertRaisesRegex(MODULE.Denied, "generation_build_busy"):
                    with MODULE.generation_build_window(parent):
                        self.fail("second producer entered")
            self.assertTrue((parent / ".generation-build.lock").is_file())
            with MODULE.generation_build_window(parent):
                pass

    def test_capacity_loss_stops_before_next_command_and_records_failed(self) -> None:
        parent = self.outputs / "capacity-phase"
        parent.mkdir()
        try:
            capacity = capacity_contract(parent / "capacity.json", parent, self.target, "phase-test")
            output = parent / "next"
            args = MODULE.parser().parse_args([
                "build", "--repo", str(self.repo), "--target", self.target,
                "--release-id", "phase-test", "--components", COMPONENTS,
                "--output", str(output), "--source-date-epoch", EPOCH,
                "--installed-releases-root", str(self.releases),
                "--capacity-contract", str(capacity), "--root-policy", str(self.root_policy),
                "--root-policy-sha256", self.root_policy_sha,
            ])
            commands = []
            original_run = MODULE.run
            def run(*args, **kwargs):
                if "stage" not in kwargs:
                    return original_run(*args, **kwargs)
                commands.append(kwargs["stage"])
                return ""
            def checkpoint(_capacity, phase, _remaining=(), _overrides=None,
                           _remaining_peak_inodes=None):
                if phase == "before_api_npm_ci":
                    raise MODULE.Denied("capacity_checkpoint:after_root_npm_ci")
                return {"phase": phase, "requiredBytes": 1, "requiredInodes": 1,
                        "remainingPeakInodes": 0,
                        "remainingBudgets": {field: 0 for field in _remaining}}
            with patch.object(MODULE, "toolchain", return_value={}), \
                 patch.object(MODULE, "run", side_effect=run), \
                 patch.object(MODULE, "capacity_checkpoint", side_effect=checkpoint):
                with self.assertRaisesRegex(MODULE.Denied, "capacity_checkpoint"):
                    MODULE.build(args)
            self.assertEqual(commands, ["root_npm_ci"])
            lifecycle = json.loads((output / "generation-lifecycle.private.json").read_text())
            self.assertEqual(lifecycle["state"], "FAILED")
            self.assertEqual(lifecycle["dispositionState"], "RETENTION_DEBT")
        finally:
            shutil.rmtree(parent)

    def test_capacity_checkpoint_reserves_future_copy_and_inodes(self) -> None:
        from types import SimpleNamespace
        capacity = {"filesystemPath": str(self.base), "device": self.base.stat().st_dev,
                    "budgets": {"operationalReserveBytes": 100, "failureEvidenceBytes": 50,
                                "operationalReserveInodes": 10, "peakInodes": 10,
                                "runtimePayloadBytes": 500}}
        capacity.update(admissionMarginBytes=50, requiredInodes=20)
        with patch.object(MODULE.os, "statvfs", return_value=SimpleNamespace(f_bavail=250, f_frsize=1, f_favail=20)):
            MODULE.capacity_checkpoint(capacity, "between_commands")
            with self.assertRaisesRegex(MODULE.Denied, "capacity_checkpoint:before_copy"):
                MODULE.capacity_checkpoint(capacity, "before_copy", ("runtimePayloadBytes",))
        with patch.object(MODULE.os, "statvfs", return_value=SimpleNamespace(f_bavail=1000, f_frsize=1, f_favail=9)):
            with self.assertRaisesRegex(MODULE.Denied, "capacity_checkpoint:inodes"):
                MODULE.capacity_checkpoint(capacity, "inodes")

    def test_phase_monitor_invasion_preserves_residue_as_retention_debt(self) -> None:
        parent = self.outputs / "capacity-monitor-invasion"
        parent.mkdir()
        output = parent / "next"
        residue = output / "authorized-workspace-residue.fixture"
        try:
            capacity = capacity_contract(
                parent / "capacity.json", parent, self.target, "monitor-invasion"
            )
            args = MODULE.parser().parse_args([
                "build", "--repo", str(self.repo), "--target", self.target,
                "--release-id", "monitor-invasion", "--components", COMPONENTS,
                "--output", str(output), "--source-date-epoch", EPOCH,
                "--installed-releases-root", str(self.releases),
                "--capacity-contract", str(capacity), "--root-policy", str(self.root_policy),
                "--root-policy-sha256", self.root_policy_sha,
            ])
            commands = []
            original_run = MODULE.run
            def run(*arguments, **kwargs):
                if "stage" not in kwargs:
                    return original_run(*arguments, **kwargs)
                commands.append(kwargs["stage"])
                residue.write_text("preserved\n")
                return ""
            def checkpoint(_capacity, phase, remaining=(), _overrides=None,
                           _remaining_peak_inodes=None):
                return {"phase": phase, "requiredBytes": 800, "requiredInodes": 50,
                        "remainingPeakInodes": 20,
                        "remainingBudgets": {field: 300 for field in remaining}}
            class InvadedMonitor:
                def __init__(self, *_args, **_kwargs): pass
                def start(self): pass
                def finish(self):
                    return {"phase": "root_npm_ci", "sampleCount": 2,
                            "observationGaps": 0, "observedBelowProtected": True,
                            "minAvailableBytesObserved": 499,
                            "protectedBytesDuringPhase": 500,
                            "minAvailableInodesObserved": 29,
                            "protectedInodesDuringPhase": 30}
            with patch.object(MODULE, "toolchain", return_value={}), \
                 patch.object(MODULE, "run", side_effect=run), \
                 patch.object(MODULE, "capacity_checkpoint", side_effect=checkpoint), \
                 patch.object(MODULE, "CapacityPhaseMonitor", InvadedMonitor):
                with self.assertRaisesRegex(
                        MODULE.Denied, "capacity_observed_below_protected:root_npm_ci"):
                    MODULE.build(args)
            self.assertEqual(commands, ["root_npm_ci"])
            lifecycle = json.loads((output / "generation-lifecycle.private.json").read_text())
            self.assertEqual(lifecycle["state"], "FAILED")
            self.assertEqual(lifecycle["dispositionState"], "RETENTION_DEBT")
            self.assertTrue(residue.is_file())
        finally:
            shutil.rmtree(parent, ignore_errors=True)

    def test_capacity_checkpoint_detects_concurrent_consumption_before_next_phase(self) -> None:
        from types import SimpleNamespace
        capacity = {
            "filesystemPath": str(self.base),
            "device": self.base.stat().st_dev,
            "budgets": {
                "operationalReserveBytes": 100,
                "failureEvidenceBytes": 50,
                "operationalReserveInodes": 10,
                "peakInodes": 10,
            },
            "admissionMarginBytes": 50,
            "requiredInodes": 20,
        }
        observations = [
            SimpleNamespace(f_bavail=250, f_frsize=1, f_favail=30),
            SimpleNamespace(f_bavail=199, f_frsize=1, f_favail=30),
        ]
        with patch.object(MODULE.os, "statvfs", side_effect=observations):
            MODULE.capacity_checkpoint(capacity, "after_phase_a")
            with self.assertRaisesRegex(MODULE.Denied, "capacity_checkpoint:before_phase_b"):
                MODULE.capacity_checkpoint(capacity, "before_phase_b")

    def test_capacity_monitor_allows_active_budget_and_denies_protected_balance_loss(self) -> None:
        from types import SimpleNamespace
        capacity = {"filesystemPath": str(self.base), "device": self.base.stat().st_dev}
        monitor = MODULE.CapacityPhaseMonitor(
            capacity, "workspace", admission_required_bytes=9663676416,
            admission_required_inodes=800000, active_budget_bytes=1610612736,
            active_budget_inodes=400000, interval=60
        )
        samples = [
            SimpleNamespace(f_bavail=10731368448, f_frsize=1, f_favail=900000),
            SimpleNamespace(f_bavail=9120755712, f_frsize=1, f_favail=500000),
            SimpleNamespace(f_bavail=9120755712, f_frsize=1, f_favail=500000),
            SimpleNamespace(f_bavail=9120755712, f_frsize=1, f_favail=500000),
        ]
        with patch.object(MODULE.os, "statvfs", side_effect=samples):
            monitor._sample()
            monitor._sample()
            monitor._sample()
            result = monitor.finish()
        self.assertEqual(result["minAvailableBytesObserved"], 9120755712)
        self.assertEqual(result["minAvailableInodesObserved"], 500000)
        self.assertFalse(result["observedBelowProtected"])
        self.assertEqual(result["admissionRequiredBytesBeforePhase"], 9663676416)
        self.assertEqual(result["activePhaseBudgetBytes"], 1610612736)
        self.assertEqual(result["protectedBytesDuringPhase"], 8053063680)
        self.assertEqual(result["proofLimit"],
                         "SAMPLED_MINIMUM_NOT_CONTINUOUS_PEAK_GUARANTEE")

        invaded = MODULE.CapacityPhaseMonitor(
            capacity, "workspace", admission_required_bytes=9663676416,
            admission_required_inodes=800000, active_budget_bytes=1610612736,
            active_budget_inodes=400000, interval=60
        )
        invaded_samples = [
            SimpleNamespace(f_bavail=9663676416, f_frsize=1, f_favail=800000),
            SimpleNamespace(f_bavail=8053063679, f_frsize=1, f_favail=399999),
            SimpleNamespace(f_bavail=8053063679, f_frsize=1, f_favail=399999),
        ]
        with patch.object(MODULE.os, "statvfs", side_effect=invaded_samples):
            invaded._sample()
            invaded._sample()
            invaded_result = invaded.finish()
        self.assertTrue(invaded_result["observedBelowProtected"])
        self.assertEqual(invaded_result["minAvailableBytesObserved"], 8053063679)
        self.assertEqual(invaded_result["minAvailableInodesObserved"], 399999)

    def test_capacity_monitor_records_collection_gap(self) -> None:
        capacity = {"filesystemPath": str(self.base), "device": self.base.stat().st_dev}
        monitor = MODULE.CapacityPhaseMonitor(
            capacity, "frontend_build", admission_required_bytes=1,
            admission_required_inodes=1, active_budget_bytes=0,
            active_budget_inodes=0, interval=60
        )
        with patch.object(MODULE.os, "statvfs", side_effect=OSError("fixture gap")):
            monitor._sample()
            result = monitor.finish()
        self.assertEqual(result["sampleCount"], 0)
        self.assertEqual(result["observationGaps"], 2)
        self.assertIsNone(result["minAvailableBytesObserved"])

    def test_interruption_preserves_residue_and_closes_retention_debt(self) -> None:
        parent = self.outputs / "interrupted-phase"
        parent.mkdir()
        residue = parent / "next" / "partial.fixture"
        try:
            capacity = capacity_contract(parent / "capacity.json", parent, self.target,
                                         "interrupted")
            output = parent / "next"
            args = MODULE.parser().parse_args([
                "build", "--repo", str(self.repo), "--target", self.target,
                "--release-id", "interrupted", "--components", COMPONENTS,
                "--output", str(output), "--source-date-epoch", EPOCH,
                "--installed-releases-root", str(self.releases),
                "--capacity-contract", str(capacity), "--root-policy", str(self.root_policy),
                "--root-policy-sha256", self.root_policy_sha,
            ])
            original_run = MODULE.run
            def interrupted_run(*arguments, **kwargs):
                if kwargs.get("stage") == "root_npm_ci":
                    residue.write_text("partial\n")
                    raise KeyboardInterrupt()
                return original_run(*arguments, **kwargs)
            with patch.object(MODULE, "toolchain", return_value={}), \
                 patch.object(MODULE, "run", side_effect=interrupted_run):
                with self.assertRaises(KeyboardInterrupt):
                    MODULE.build(args)
            lifecycle = json.loads((output / "generation-lifecycle.private.json").read_text())
            self.assertEqual(lifecycle["state"], "FAILED")
            self.assertEqual(lifecycle["dispositionState"], "RETENTION_DEBT")
            self.assertEqual(lifecycle["failureClass"], "KeyboardInterrupt")
            self.assertEqual(len(lifecycle["capacityObservations"]), 1)
            self.assertEqual(lifecycle["capacityObservations"][0]["phase"], "root_npm_ci")
            self.assertTrue(residue.is_file())
        finally:
            shutil.rmtree(parent, ignore_errors=True)

    def test_911a_reviewed_budget_passes_contract_derived_admission(self) -> None:
        target = "911a970838233ae92e00a45ef371f619511d8602"
        release_id = "immutable-911a9708-budget-qualification"
        budgets = {
            "buildWorkspaceGrowthBytes": 1610612736,
            "runtimePayloadBytes": 1342177280,
            "packageTemporaryBytes": 536870912,
            "independentVerificationBytes": 1342177280,
            "failureEvidenceBytes": 268435456,
            "operationalReserveBytes": 4294967296,
        }
        contracted = sum(budgets.values())
        margin = budgets[MODULE.CAPACITY_OBSERVATION_MARGIN_SOURCE]
        self.assertEqual(contracted, 9395240960)
        self.assertEqual(contracted + margin, 9663676416)
        self.assertGreaterEqual(10731368448, contracted + margin)
        contract_path = self.base / "capacity-911a.private.json"
        write(contract_path, json.dumps({
            "schemaVersion": 1,
            "contractId": "capacity-911a-reviewed",
            "capturedAtUtc": "2026-11-02T00:00:00Z",
            "targetCommit": target,
            "releaseId": release_id,
            "filesystemPath": str(self.base.resolve()),
            **budgets,
            "peakInodes": 400000,
            "operationalReserveInodes": 400000,
        }, sort_keys=True) + "\n", 0o600)
        from types import SimpleNamespace
        observation = SimpleNamespace(
            f_bavail=10731368448, f_frsize=1, f_favail=800000
        )
        with patch.object(MODULE.os, "statvfs", return_value=observation):
            qualified = MODULE.read_capacity_contract(
                contract_path, self.repo, self.base, target, release_id
            )
        self.assertEqual(qualified["requiredBytes"], 9663676416)
        self.assertEqual(qualified["availableBytes"], 10731368448)
        self.assertEqual(qualified["requiredInodes"], 800000)

    def test_package_inventory_excludes_source_worker_and_sensitive_files(self) -> None:
        with tarfile.open(self.package, "r:xz") as archive:
            names = [member.name for member in archive.getmembers()]
        self.assertFalse(any("worker" in name.casefold() for name in names))
        self.assertFalse(any("/.git/" in name or "/.env" in name or name.endswith(".log") for name in names))
        self.assertEqual({Path(name).parts[1] for name in names if len(Path(name).parts) > 1},
                         {"api-runtime", "frontend-runtime", "manifest.json", "index.sha256"})

    def test_dependency_uploads_directory_is_runtime_content(self) -> None:
        self.assertFalse(MODULE.forbidden(
            MODULE.PurePosixPath("node_modules/openai/resources/uploads/uploads.mjs")
        ))
        self.assertTrue(MODULE.forbidden(MODULE.PurePosixPath("uploads/customer-media.bin")))

    def test_cache_secret_and_worker_entries_are_denied(self) -> None:
        for label, relative in (("cache-entry", "api-runtime/cache/value"),
                                ("secret-entry", "api-runtime/.env.production"),
                                ("worker-entry", "api-runtime/worker/value")):
            root = self.copy_release(label)
            write(root / relative, "forbidden\n")
            result = self.verify(root)
            self.assertEqual(result.returncode, 2)
            self.assertIn("RELEASE_DENY:forbidden_release_entry:", result.stderr)

    def test_manifest_and_index_are_closed_contracts(self) -> None:
        manifest = json.loads((self.release / "manifest.json").read_text())
        self.assertEqual(manifest["schemaVersion"], 1)
        self.assertEqual(manifest["components"], ["api", "frontend"])
        self.assertEqual(manifest["toolchain"], {"node": "v20.20.0", "npm": "10.8.2"})
        index = json.loads((self.release / "index.sha256").read_text())
        self.assertEqual(set(index), {"schemaVersion", "scope", "entries"})
        self.assertEqual(index["scope"], ["api-runtime", "frontend-runtime"])

    def test_three_component_manifest_index_and_worker_entry_are_integral(self) -> None:
        root = self.copy_release("three-component")
        worker_entry = root / "worker-runtime/dist/whatsapp-web-worker/src/index.js"
        write(worker_entry, "worker-entry\n")
        write(root / "worker-runtime/package.json", "{}\n")
        components = MODULE.THREE_COMPONENTS
        entries, _ = MODULE.scan_runtime(root, components)
        index_raw = MODULE.canonical_json({
            "schemaVersion": 1,
            "scope": list(MODULE.runtime_names(components)),
            "entries": entries,
        })
        (root / "index.sha256").chmod(0o644)
        (root / "index.sha256").write_bytes(index_raw)
        (root / "index.sha256").chmod(0o444)
        manifest_path = root / "manifest.json"
        manifest_path.chmod(0o644)
        manifest = json.loads(manifest_path.read_text())
        manifest["components"] = list(components)
        manifest["runtimes"]["worker"] = {
            "entrypoint": "worker-runtime/dist/whatsapp-web-worker/src/index.js",
            "entrySha256": hashlib.sha256(worker_entry.read_bytes()).hexdigest(),
        }
        manifest["indexSha256"] = hashlib.sha256(index_raw).hexdigest()
        manifest_path.write_bytes(MODULE.canonical_json(manifest)); manifest_path.chmod(0o444)
        result = invoke(
            "verify", "--target", self.target, "--release-id", self.release_id,
            "--components", "api,frontend,worker", "--release-root", str(root),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        verified = json.loads(result.stdout)
        self.assertEqual(verified["workerEntrySha256"], manifest["runtimes"]["worker"]["entrySha256"])
        worker_entry.write_text("drift\n")
        denied = invoke(
            "verify", "--target", self.target, "--release-id", self.release_id,
            "--components", "api,frontend,worker", "--release-root", str(root),
        )
        self.assertEqual(denied.returncode, 2)
        self.assertIn("release_index_mismatch:", denied.stderr)

    def test_worker_only_promotion_reuses_integral_three_component_payload(self) -> None:
        self.assertEqual(
            MODULE.requested_components("api,frontend,worker"),
            MODULE.THREE_COMPONENTS,
        )
        with self.assertRaisesRegex(MODULE.Denied, "components"):
            MODULE.requested_components("worker")

    def test_three_component_build_install_contract_is_one_integral_payload(self) -> None:
        release_id = f"immutable-{self.target[:8]}-three-component-fixture"
        # Keep the generation-review gate isolated from fixtures that intentionally
        # leave another generation pending in the shared output parent.
        output_parent = self.base / "three-component-output-parent"
        output_parent.mkdir(mode=0o755)
        builder_policy_value = json.loads(self.root_policy.read_text())
        output_info = output_parent.lstat()
        builder_policy_value["canonicalRoots"]["outputs"] = {
            "path": str(output_parent), "ownerUid": output_info.st_uid,
            "groupGid": output_info.st_gid,
            "allowedModes": [f"0{stat.S_IMODE(output_info.st_mode):03o}"],
        }
        builder_policy_source = self.base / "three-component-builder-policy.private.json"
        write(builder_policy_source, json.dumps(builder_policy_value, sort_keys=True) + "\n", 0o600)
        builder_policy_sha = hashlib.sha256(builder_policy_source.read_bytes()).hexdigest()
        output = output_parent / "output-three-component"
        capacity = capacity_contract(
            self.base / "capacity-three-component.private.json", self.base,
            self.target, release_id, reserve_bytes=64 * 1024,
        )
        value = json.loads(capacity.read_text())
        for field in ("buildWorkspaceGrowthBytes", "runtimePayloadBytes",
                      "packageTemporaryBytes", "independentVerificationBytes",
                      "failureEvidenceBytes"):
            value[field] = 64 * 1024 * 1024
        value["peakInodes"] = 10000; value["operationalReserveInodes"] = 10000
        write(capacity, json.dumps(value, sort_keys=True) + "\n", 0o600)
        arguments = [
            "build", "--repo", str(self.repo), "--target", self.target,
            "--release-id", release_id, "--components", "api,frontend,worker",
            "--output", str(output), "--installed-releases-root", str(self.releases),
            "--source-date-epoch", EPOCH, "--capacity-contract", str(capacity),
            "--root-policy", str(builder_policy_source), "--root-policy-sha256", builder_policy_sha,
            "--npm-cache-root", str(self.npm_cache), "--temporary-root", str(self.temporary_root),
        ]
        try:
            args = MODULE.parser().parse_args(arguments)
            with patch.dict(os.environ, self.env, clear=True):
                args.handler(args)
            root = output / release_id
            manifest = json.loads((root / "manifest.json").read_text())
            self.assertEqual(manifest["components"], ["api", "frontend", "worker"])
            self.assertEqual(set(manifest["runtimes"]), {"api", "frontend", "worker"})
            index = json.loads((root / "index.sha256").read_text())
            self.assertEqual(index["scope"], ["api-runtime", "frontend-runtime", "worker-runtime"])
            self.assertTrue((root / "worker-runtime/dist/whatsapp-web-worker/src/index.js").is_file())
            self.assertEqual(json.loads((output / "generation-lifecycle.private.json").read_text())["state"],
                             "COMPLETE")
            receiver = self.base / "three-component-receiver"
            receiver.mkdir(mode=0o700)
            receiver_policy_value = json.loads(self.root_policy.read_text())
            for key, definition in receiver_policy_value["canonicalRoots"].items():
                entry = definition[0] if key == "evidence" else definition
                path = receiver / key
                path.mkdir(mode=0o700 if key == "evidence" else 0o755)
                entry.update(path=str(path), allowedModes=["0700" if key == "evidence" else "0755"])
            receiver_policy = receiver / "policy.private.json"
            write(receiver_policy, json.dumps(receiver_policy_value), 0o600)
            bind = lambda path: {"path": str(path), "sha256": MODULE.sha256_bytes(path.read_bytes())}
            package = receiver / "evidence" / f"{release_id}.tar.xz"
            shutil.copyfile(output / f"{release_id}.tar.xz", package); package.chmod(0o644)
            installed_result = invoke(
                "install", "--package", str(package), "--target", self.target,
                "--release-id", release_id, "--components", "api,frontend,worker",
                "--installed-releases-root", str(receiver / "releases"),
                "--root-policy", str(receiver_policy),
                "--root-policy-sha256", bind(receiver_policy)["sha256"],
            )
            self.assertEqual(installed_result.returncode, 0, installed_result.stderr)
            installed = receiver / "releases" / release_id
            self.assertTrue((installed / "worker-runtime/dist/whatsapp-web-worker/src/index.js").is_file())

            # The real handoff consumer must propagate the authenticated 3/3
            # scope to the real producer verifier.  It may not infer a scope
            # from the installed directory or silently fall back to 2/2.
            evidence = receiver / "evidence"
            installation = evidence / "installation.private.json"
            write(installation, installed_result.stdout, 0o600)
            copied = {}
            for name in ("generation-artifacts.private.json", "generation-lifecycle.private.json"):
                source = output / name
                destination = evidence / name
                shutil.copyfile(source, destination); destination.chmod(0o600)
                copied[name] = destination
            builder_policy = evidence / "builder-policy.private.json"
            shutil.copyfile(builder_policy_source, builder_policy); builder_policy.chmod(0o600)
            disposable_root = self.base / "three-component-disposable-root"
            custody_root = self.base / "three-component-custody"
            disposable_root.mkdir(mode=0o700); custody_root.mkdir(mode=0o700)
            root_info = disposable_root.lstat()
            root_identity = {"path": str(disposable_root), "device": root_info.st_dev,
                             "inode": root_info.st_ino, "ownerUid": root_info.st_uid,
                             "groupGid": root_info.st_gid, "mode": "0700"}
            disposable_contract = evidence / "disposable-builder.contract.private.json"
            write(disposable_contract, json.dumps({
                "schemaVersion": 1, "generationId": release_id, "targetCommit": self.target,
                "disposableRoot": str(disposable_root), "custodyRoot": str(custody_root),
            }), 0o600)
            disposable_lifecycle = evidence / "disposable-builder.lifecycle.private.json"
            export_receipt = evidence / "disposable-builder.export-receipt.private.json"
            lifecycle_value = {
                "schemaVersion": 1, "generationId": release_id, "targetCommit": self.target,
                "contractSha256": bind(disposable_contract)["sha256"], "state": "EXPORTED",
                "event": "AUTHORITY_EXPORTED", "rootIdentity": root_identity,
            }
            export_value = {
                "schemaVersion": 1, "kind": "DISPOSABLE_BUILDER_EXPORT",
                "generationId": release_id, "contractSha256": bind(disposable_contract)["sha256"],
                "outcome": "SUCCESS", "artifacts": [
                    {"name": "package", "path": str(output / f"{release_id}.tar.xz"),
                     "sha256": bind(output / f"{release_id}.tar.xz")["sha256"]},
                    {"name": "manifest", "path": str(root / "manifest.json"),
                     "sha256": bind(root / "manifest.json")["sha256"]},
                    {"name": "index", "path": str(root / "index.sha256"),
                     "sha256": bind(root / "index.sha256")["sha256"]},
                    {"name": "generation-contract", "path": str(copied["generation-artifacts.private.json"]),
                     "sha256": bind(copied["generation-artifacts.private.json"])["sha256"]},
                    {"name": "generation-lifecycle", "path": str(copied["generation-lifecycle.private.json"]),
                     "sha256": bind(copied["generation-lifecycle.private.json"])["sha256"]},
                ],
            }
            write(export_receipt, json.dumps(export_value), 0o600)
            lifecycle_value["exportReceiptSha256"] = bind(export_receipt)["sha256"]
            write(disposable_lifecycle, json.dumps(lifecycle_value), 0o600)
            handoff = evidence / "handoff.schema3.private.json"
            handoff_value = {
                "schemaVersion": 3, "builderPolicy": bind(builder_policy),
                "contract": bind(copied["generation-artifacts.private.json"]),
                "lifecycle": bind(copied["generation-lifecycle.private.json"]),
                "disposableContract": bind(disposable_contract),
                "disposableLifecycle": bind(disposable_lifecycle),
                "exportReceipt": bind(export_receipt), "installation": bind(installation),
                "retentionDebt": {"state": "PENDING_RETENTION_DEBT", "generationId": release_id,
                    "targetCommit": self.target, "disposableRoot": str(disposable_root),
                    "rootIdentity": root_identity, "custodyRoot": str(custody_root),
                    "retainedBytes": 0, "retainedInodes": 1,
                    "preservedPaths": [str(disposable_root)]},
                "packagePath": str(package), "canonicalVerifierSha256": bind(PRODUCER)["sha256"],
            }
            retirement = ROOT / "scripts/generation-retirement.py"
            def verify_handoff() -> subprocess.CompletedProcess[str]:
                write(handoff, json.dumps(handoff_value), 0o600)
                return subprocess.run([
                    sys.executable, str(retirement), "verify-external-handoff",
                    "--handoff", str(handoff), "--handoff-sha256", bind(handoff)["sha256"],
                    "--root-policy", str(receiver_policy),
                    "--root-policy-sha256", bind(receiver_policy)["sha256"],
                ], text=True, capture_output=True)

            verified_handoff = verify_handoff()
            self.assertEqual(verified_handoff.returncode, 0, verified_handoff.stderr)
            self.assertEqual(json.loads(verified_handoff.stdout)["result"],
                             "EXTERNAL_HANDOFF_EVIDENCE_VERIFIED")
            wrong_scope = invoke(
                "verify", "--target", self.target, "--release-id", release_id,
                "--components", "api,frontend", "--release-root", str(installed),
            )
            self.assertEqual(wrong_scope.returncode, 2)
            self.assertIn("release_root_inventory", wrong_scope.stderr)
            worker = installed / "worker-runtime"
            worker_absent = installed.parent / "worker-runtime.absent"
            worker.rename(worker_absent)
            absent = verify_handoff()
            self.assertEqual(absent.returncode, 2)
            self.assertIn("external_handoff_installation_verification", absent.stderr)
            worker_absent.rename(worker)
            worker_entry = worker / "dist/whatsapp-web-worker/src/index.js"
            original_entry = worker_entry.read_bytes()
            worker_entry.write_bytes(original_entry + b"drift\n")
            drift = verify_handoff()
            self.assertEqual(drift.returncode, 2)
            self.assertIn("external_handoff_installation_verification", drift.stderr)
            worker_entry.write_bytes(original_entry)
        finally:
            shutil.rmtree(output, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)

