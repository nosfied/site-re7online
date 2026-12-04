#!/usr/bin/env python3
"""Integrated regressions for the fixed-current finalize request producer."""

from __future__ import annotations

import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]


def module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    value = importlib.util.module_from_spec(spec)
    sys.modules[name] = value
    spec.loader.exec_module(value)
    return value


deploy_tests = module("finalize_materializer_deploy_fixture",
                      ROOT / "scripts/ci/test-converta-deploy.py")
continuation = module("finalize_materializer_consumer",
                      ROOT / "scripts/fixed-current-finalization-continuation.py")
producer = module("finalize_materializer_producer",
                  ROOT / "scripts/fixed-current-finalize-request-materialize.py")


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def private_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n")
    path.chmod(0o600)


class ProducerFixture:
    def __init__(self, test: unittest.TestCase, profile: str = "api_frontend",
                 *, live_read_state: bool = False,
                 consumed_control_plane: bool = False):
        self.test = test
        self.consumed_control_plane = consumed_control_plane
        self.deploy = deploy_tests.DeployFixture(methodName="runTest")
        self.deploy.setUp()
        if profile == "api":
            self.deploy.api_only()
        elif profile == "worker":
            self.deploy.worker_only()
        elif profile == "api_worker":
            self.deploy.api_worker()
        elif profile == "api_frontend_worker":
            self.deploy.three_component()
        elif profile != "api_frontend":
            raise ValueError(profile)
        self.base = self.deploy.base
        self.repo = self.base / "control"
        scripts = self.repo / "scripts"
        scripts.mkdir(parents=True)
        for name in (
            "converta-deploy.py", "fixed-current-finalization-continuation.py",
            "fixed-current-finalize-request-materialize.py",
            "fixed-current-acceptance-materialize.py",
            "durable_persistence_enforcement.py",
            "durable-runtime-persistence-gate.py",
            "pm2-definition-env-allowlist.v1.json", "pm2-definition-control.py",
        ):
            shutil.copyfile(ROOT / "scripts" / name, scripts / name)
            if name.endswith(".py"):
                (scripts / name).chmod(0o600)
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        subprocess.run(["git", "-C", str(self.repo), "add", "."], check=True)
        subprocess.run([
            "git", "-C", str(self.repo), "-c", "user.name=Fixture",
            "-c", "user.email=fixture@example.invalid", "commit", "-qm", "control plane",
        ], check=True)
        self.original_head = self.head()
        original_run = self.deploy.host.run

        def real_checkout(command: list[str], *, timeout: float = 40,
                          pass_fds: tuple[int, ...] = (), env: dict[str, str] | None = None
                          ) -> subprocess.CompletedProcess[str]:
            if command[:3] == ["git", "-C", str(self.repo)]:
                return subprocess.run(command, timeout=timeout, text=True,
                                      capture_output=True, check=False)
            return original_run(command, timeout=timeout, pass_fds=pass_fds, env=env)

        self.deploy.host.run = real_checkout  # type: ignore[method-assign]
        live_proof = (self.deploy.rolled_back_cutover_successor()
                      if live_read_state else None)
        if live_proof is not None:
            self.deploy.runtime_manifest = self.deploy.inputs.runtime_manifest
        if consumed_control_plane:
            self.deploy.driver = self.deploy._consumed_driver()
            self.deploy.inputs = self.deploy.driver.inputs
            self.original_head = self.deploy.inputs.control_plane
        else:
            self._bind_control_plane(self.original_head)
        self.deploy.driver.preflight()
        self.deploy.driver.activate()
        if live_proof is None:
            self.deploy.acceptance()
        else:
            authorization = json.loads(
                Path(live_proof["successorAuthorization"]).read_text())
            destination = Path(authorization["entries"][0]["destinationPath"])
            evolved = {
                "lastReadAtByConversationKey": {
                    "conversation-a": "2026-11-29T12:00:00.000Z"},
                "manuallyUnreadByConversationKey": {"conversation-a": True},
            }
            replacement = destination.with_suffix(".live.tmp")
            replacement.write_text(json.dumps(evolved, indent=2))
            replacement.chmod(0o600)
            old_inode = destination.stat().st_ino
            os.replace(replacement, destination)
            test.assertNotEqual(old_inode, destination.stat().st_ino)
            materializer, acceptance_request = \
                self.deploy.acceptance_materializer_request()
            completed = self.deploy.run_acceptance_materializer(
                materializer, acceptance_request)
            test.assertEqual(0, completed.returncode, completed.stderr)
        self.custody = self.base / "finalize-custody"
        self.custody.mkdir(mode=0o700)
        self.input = self.custody / "materialization-request.private.json"
        self.output = self.custody / "finalize-request.private.json"
        self.value = self._input_value()
        private_json(self.input, self.value)

    def close(self) -> None:
        self.deploy.tearDown()

    def head(self) -> str:
        return subprocess.run(["git", "-C", str(self.repo), "rev-parse", "HEAD"],
                              check=True, text=True, capture_output=True).stdout.strip()

    @property
    def driver(self) -> Path:
        return self.repo / "scripts/converta-deploy.py"

    @property
    def wrapper(self) -> Path:
        return self.repo / "scripts/fixed-current-finalization-continuation.py"

    @property
    def producer(self) -> Path:
        return self.repo / "scripts/fixed-current-finalize-request-materialize.py"

    def _bind_control_plane(self, head: str) -> None:
        runtime = json.loads(self.deploy.runtime_manifest.read_text())
        runtime["controlPlaneSha"] = head
        private_json(self.deploy.runtime_manifest, runtime)
        self.deploy.control_plane = head
        self.deploy.host.control_plane = head
        self.deploy.inputs = replace(
            self.deploy.inputs, control_plane=head,
            runtime_manifest_sha256=digest(self.deploy.runtime_manifest))
        self.deploy.driver = self.deploy._driver(self.repo)

    def _input_value(self) -> dict[str, object]:
        journal = self.deploy.transaction / "transaction.v1.private.json"
        acceptance = self.deploy.transaction / "acceptance.private.txt"
        value = {
            "schemaVersion": 1,
            "action": "materialize_fixed_current_finalize_request",
            "transactionRoot": str(self.deploy.transaction),
            "transactionJournal": str(journal),
            "transactionJournalSha256": digest(journal),
            "acceptance": str(acceptance), "acceptanceSha256": digest(acceptance),
            "lockPath": str(self.deploy.lock), "lockSha256": digest(self.deploy.lock),
            "wrapper": str(self.wrapper), "wrapperSha256": digest(self.wrapper),
            "finalizeRequestOutput": str(self.output), "optionalAuthorities": {},
        }
        if self.consumed_control_plane:
            value["wrapperControlPlane"] = self.head()
        else:
            value.update(driver=str(self.driver), driverSha256=digest(self.driver))
        return value

    def run(self) -> subprocess.CompletedProcess[str]:
        environment = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run([
            sys.executable, "-B", str(self.producer), "--request", str(self.input),
            "--request-sha256", digest(self.input),
        ], text=True, capture_output=True, check=False, env=environment)

    def add_runtime_cache(self) -> Path:
        authority = self.custody / "acceptance-journal.authenticated.private.json"
        authority.write_bytes((self.deploy.transaction / "transaction.v1.private.json").read_bytes())
        authority.chmod(0o600)
        # Advance only the authenticated executor checkout; the transaction keeps
        # the original control plane identity.
        marker = self.repo / "runtime-cache-successor.txt"
        marker.write_text("successor\n")
        subprocess.run(["git", "-C", str(self.repo), "add", marker.name], check=True)
        subprocess.run([
            "git", "-C", str(self.repo), "-c", "user.name=Fixture",
            "-c", "user.email=fixture@example.invalid", "commit", "-qm", "successor",
        ], check=True)
        successor = self.head()
        root = self.deploy.releases / self.deploy.candidate
        journal = json.loads((self.deploy.transaction / "transaction.v1.private.json").read_text())
        retirement = journal["binding"]["generationRetirement"]
        manifest = self.custody / "runtime-cache-reconciliation.private.json"
        private_json(manifest, {
            "schemaVersion": 1,
            "kind": "FIXED_CURRENT_RUNTIME_CACHE_FINALIZE_RECONCILIATION_V1",
            "releaseId": self.deploy.candidate, "targetCommit": self.deploy.target,
            "transactionRoot": str(self.deploy.transaction),
            "indexSha256": digest(root / "index.sha256"),
            "manifestSha256": digest(root / "manifest.json"),
            "retirementIntentSha256": retirement["intentSha256"],
            "originalControlPlane": self.original_head,
            "continuationControlPlane": successor,
            "continuationDriverSha256": digest(self.driver),
            "acceptanceJournal": {"path": str(authority), "sha256": digest(authority)},
            "acceptanceSha256": digest(self.deploy.transaction / "acceptance.private.txt"),
            "lockSha256": digest(self.deploy.lock), "cacheEntries": [],
        })
        self.value["optionalAuthorities"] = {
            "runtimeCacheReconciliation": {"path": str(manifest), "sha256": digest(manifest)}
        }
        self.value["driverSha256"] = digest(self.driver)
        self.value["wrapperSha256"] = digest(self.wrapper)
        private_json(self.input, self.value)
        return manifest

    def prepare_initial_runtime_cache(self) -> tuple[Path, Path]:
        release_root = self.deploy.releases / self.deploy.candidate
        (release_root / "index.sha256").chmod(0o644)
        (release_root / "manifest.json").chmod(0o644)
        cache = release_root / "frontend-runtime/.next/cache"
        (cache / "images").mkdir(parents=True)
        for directory in (cache, cache / "images"):
            directory.chmod(0o755)
        # Mirror the ten-entry CB3721D4 observation: two base directories,
        # four image-key directories and four bounded webp files.
        for ordinal, size in enumerate((10558, 11454, 3732, 4432), start=1):
            leaf_directory = cache / "images" / (
                f"PrivacyCacheKey{ordinal:02d}" + "A" * 24)
            leaf_directory.mkdir(); leaf_directory.chmod(0o755)
            leaf = leaf_directory / f"14400.privacy-runtime-cache-entry-{ordinal:02d}.webp"
            leaf.write_bytes(bytes([ordinal]) * size)
            leaf.chmod(0o644)
        self.driver.write_text(self.driver.read_text() + "\n# reusable runtime cache v2\n")
        subprocess.run(["git", "-C", str(self.repo), "add",
                        "scripts/converta-deploy.py"], check=True)
        subprocess.run([
            "git", "-C", str(self.repo), "-c", "user.name=Fixture",
            "-c", "user.email=fixture@example.invalid", "commit", "-qm",
            "runtime cache v2 successor",
        ], check=True)
        cache_output = self.custody / "runtime-cache-v2.private.json"
        journal_output = self.custody / "acceptance-journal.private.json"
        self.value.update({
            "driver": str(self.driver),
            "driverSha256": digest(self.driver),
            "wrapperSha256": digest(self.wrapper),
            "cacheManifestOutput": str(cache_output),
            "acceptanceJournalOutput": str(journal_output),
        })
        self.value.pop("wrapperControlPlane", None)
        private_json(self.input, self.value)
        return cache_output, journal_output


class FixedCurrentFinalizeRequestMaterializerTests(unittest.TestCase):
    def test_normal_consumed_finalize_derives_driver_and_authenticates_wrapper_separately(
            self) -> None:
        fixture = ProducerFixture(
            self, "api_frontend_worker", consumed_control_plane=True)
        try:
            loaded = producer.load_request(fixture.input, digest(fixture.input))
            produced = producer.derive(loaded)
            journal = json.loads((fixture.deploy.transaction /
                                  "transaction.v1.private.json").read_text())
            consumed_binding = journal["binding"]["consumedControlPlaneExecution"]
            consumed = json.loads(Path(consumed_binding["authority"]).read_text())
            self.assertEqual(produced["driver"], consumed["driver"]["path"])
            self.assertEqual(produced["driverSha256"], consumed["driver"]["sha256"])
            self.assertEqual(produced["finalizeArgv"][2], consumed["driver"]["path"])
            self.assertEqual(produced["wrapper"], str(fixture.wrapper))
            self.assertEqual(produced["wrapperControlPlane"], fixture.head())
            self.assertNotEqual(Path(produced["driver"]).parent,
                                Path(produced["wrapper"]).parent)
            private_json(fixture.output, produced)
            with patch.object(continuation, "__file__", str(fixture.wrapper)):
                self.assertEqual(
                    continuation.load_request(fixture.output, digest(fixture.output)),
                    produced)
        finally:
            fixture.close()

    def test_normal_consumed_finalize_denies_effective_driver_wrapper_and_authority_drift(
            self) -> None:
        for variant in ("driver", "wrapper_tree", "execution_sha"):
            with self.subTest(variant=variant):
                fixture = ProducerFixture(
                    self, "api_frontend_worker", consumed_control_plane=True)
                try:
                    produced = producer.derive(producer.load_request(
                        fixture.input, digest(fixture.input)))
                    if variant == "driver":
                        produced["driverSha256"] = "0" * 64
                    elif variant == "wrapper_tree":
                        produced["wrapperControlPlane"] = "0" * 40
                    else:
                        index = produced["finalizeArgv"].index(
                            "--consumed-control-plane-execution-sha256") + 1
                        produced["finalizeArgv"][index] = "0" * 64
                    private_json(fixture.output, produced)
                    with patch.object(continuation, "__file__", str(fixture.wrapper)), \
                            self.assertRaises(continuation.Denied):
                        continuation.load_request(fixture.output, digest(fixture.output))
                finally:
                    fixture.close()

    def test_normal_consumed_finalize_denies_journal_acceptance_and_lock_drift(
            self) -> None:
        for variant in ("journal", "acceptance", "lock"):
            with self.subTest(variant=variant):
                fixture = ProducerFixture(
                    self, "api_frontend_worker", consumed_control_plane=True)
                try:
                    journal_path = (fixture.deploy.transaction /
                                    "transaction.v1.private.json")
                    acceptance = fixture.deploy.transaction / "acceptance.private.txt"
                    if variant == "journal":
                        journal = json.loads(journal_path.read_text())
                        journal["state"] = "FAILED"
                        private_json(journal_path, journal)
                        fixture.value["transactionJournalSha256"] = digest(journal_path)
                    elif variant == "acceptance":
                        acceptance.write_text("ACEITE NÃO AUTORIZADO\n")
                        acceptance.chmod(0o600)
                        fixture.value["acceptanceSha256"] = digest(acceptance)
                    else:
                        fixture.deploy.lock.write_text("drift\n")
                        fixture.deploy.lock.chmod(0o600)
                        fixture.value["lockSha256"] = digest(fixture.deploy.lock)
                    private_json(fixture.input, fixture.value)
                    with self.assertRaises(producer.Denied):
                        producer.derive(producer.load_request(
                            fixture.input, digest(fixture.input)))
                    self.assertFalse(fixture.output.exists())
                    self.assertEqual(fixture.deploy.host.save_calls, 0)
                finally:
                    fixture.close()

    def test_runtime_schema6_cannot_bypass_acceptance_v2_by_omitting_binding(self) -> None:
        fixture = ProducerFixture(
            self, "api_frontend", live_read_state=True,
            consumed_control_plane=True)
        try:
            fixture.prepare_initial_runtime_cache()
            journal_path = fixture.deploy.transaction / "transaction.v1.private.json"
            journal = json.loads(journal_path.read_text())
            self.assertEqual(
                6, json.loads(Path(journal["binding"]["runtimeManifest"]).read_text())[
                    "schemaVersion"])
            journal["binding"].pop("durablePersistence")
            private_json(journal_path, journal)
            acceptance = fixture.deploy.transaction / "acceptance.private.txt"
            acceptance.write_text("ACEITE TÉCNICO PASS\n"); acceptance.chmod(0o600)
            fixture.value.update(
                transactionJournalSha256=digest(journal_path),
                acceptanceSha256=digest(acceptance))
            private_json(fixture.input, fixture.value)
            loaded = producer.load_request(fixture.input, digest(fixture.input))
            with patch.object(producer, "RELEASES_ROOT", fixture.deploy.releases), \
                    self.assertRaisesRegex(producer.Denied, "acceptance_v2_authority"):
                producer.publish_initial_cache_finalize(loaded)
        finally:
            fixture.close()

    def test_reusable_initial_cache_materializer_wrapper_driver_chain(self) -> None:
        fixture = ProducerFixture(
            self, "api_frontend_worker", consumed_control_plane=True)
        try:
            cache_output, journal_output = fixture.prepare_initial_runtime_cache()
            loaded = producer.load_request(fixture.input, digest(fixture.input))
            with patch.object(producer, "RELEASES_ROOT", fixture.deploy.releases):
                result = producer.publish_initial_cache_finalize(loaded)
            self.assertEqual(result["result"], "FIXED_CURRENT_FINALIZE_REQUEST_MATERIALIZED")
            self.assertEqual(result["cacheReconciliation"]["sha256"], digest(cache_output))
            self.assertEqual(result["acceptanceJournalAuthority"]["sha256"],
                             digest(journal_output))
            manifest = json.loads(cache_output.read_text())
            self.assertEqual(manifest["kind"],
                             "FIXED_CURRENT_RUNTIME_CACHE_FINALIZE_RECONCILIATION_V2")
            self.assertEqual(manifest["cachePolicy"], "NEXT_IMAGE_CACHE_V1")
            self.assertEqual(len(manifest["cacheEntries"]), 10)
            with patch.object(continuation, "RELEASES_ROOT", fixture.deploy.releases):
                request = continuation.load_request(fixture.output, digest(fixture.output))
            self.assertEqual(request["action"], "finalize")
            self.assertEqual(request["finalizeArgv"].count(
                "--runtime-cache-reconciliation"), 1)
            journal = json.loads((fixture.deploy.transaction /
                                  "transaction.v1.private.json").read_text())
            consumed = journal["binding"]["consumedControlPlaneExecution"]
            argv = request["finalizeArgv"]
            self.assertEqual(argv[argv.index("--control-plane-tree") + 1],
                             journal["binding"]["controlPlaneTree"])
            self.assertEqual(argv[argv.index(
                "--consumed-control-plane-execution") + 1], consumed["authority"])
            self.assertEqual(argv[argv.index(
                "--consumed-control-plane-execution-sha256") + 1],
                consumed["authoritySha256"])

            fixture.deploy.host.control_plane = fixture.head()
            class SuccessorFixtureDriver(deploy_tests.deploy.Driver):
                def _ticks(self, pid: int) -> int:
                    return pid * 100
            worker_before = fixture.deploy.host.rows["re7-whatsapp-web-worker"].copy()
            save_before = fixture.deploy.host.save_calls
            lock_fd = continuation.acquire_lock(fixture.deploy.lock)

            def real_driver(argv, **kwargs):
                previous = os.environ.get(continuation.LOCK_ENV)
                os.environ[continuation.LOCK_ENV] = kwargs["env"][continuation.LOCK_ENV]
                try:
                    with patch.object(sys, "argv", [argv[2], *argv[3:]]):
                        command, parsed_inputs = deploy_tests.deploy.parse()
                    self.assertEqual(command, "finalize")
                    self.assertEqual(parsed_inputs.control_plane_tree,
                                     journal["binding"]["controlPlaneTree"])
                    self.assertEqual(
                        str(parsed_inputs.consumed_control_plane_execution.authority),
                        consumed["authority"])
                    fixture.deploy.driver = SuccessorFixtureDriver(
                        parsed_inputs, host=fixture.deploy.host, repo=fixture.repo,
                        releases=fixture.deploy.releases, stable=fixture.deploy.stable,
                        lock=fixture.deploy.lock, dump=fixture.deploy.dump,
                        pm2=fixture.deploy.pm2, clock=lambda: 1234567890.0)
                    fixture.deploy.driver.finalize()
                finally:
                    if previous is None:
                        os.environ.pop(continuation.LOCK_ENV, None)
                    else:
                        os.environ[continuation.LOCK_ENV] = previous
                return subprocess.CompletedProcess(argv, 0)

            try:
                with patch.object(deploy_tests.deploy, "__file__", str(fixture.driver)), \
                        patch.object(continuation, "__file__", str(fixture.wrapper)), \
                        patch.object(continuation, "RELEASES_ROOT", fixture.deploy.releases):
                    self.assertEqual(continuation.run(request, lock_fd, runner=real_driver), 0)
                    continuation.release_terminal_lock(request, lock_fd)
            finally:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
                os.close(lock_fd)
            journal = fixture.deploy.driver._journal_read()
            self.assertEqual(journal["saveCount"], 1)
            self.assertIn(journal["state"], {
                "DEPLOYED_SANITIZED", "DEPLOYED_RETENTION_INCOMPLETE"})
            self.assertEqual(fixture.deploy.host.save_calls, save_before + 1)
            self.assertEqual(fixture.deploy.host.rows["re7-whatsapp-web-worker"], worker_before)
            self.assertTrue((fixture.deploy.releases / fixture.deploy.candidate /
                             "DEPLOYED").exists())
            self.assertFalse(fixture.deploy.lock.exists())
        finally:
            fixture.close()

    def test_three_component_initial_cache_uses_reusable_v2_contract(self) -> None:
        fixture = ProducerFixture(
            self, "api_frontend_worker", consumed_control_plane=True)
        try:
            cache_output, journal_output = fixture.prepare_initial_runtime_cache()
            loaded = producer.load_request(fixture.input, digest(fixture.input))
            with patch.object(producer, "RELEASES_ROOT", fixture.deploy.releases):
                result = producer.publish_initial_cache_finalize(loaded)
            self.assertEqual(result["result"],
                             "FIXED_CURRENT_FINALIZE_REQUEST_MATERIALIZED")
            manifest = json.loads(cache_output.read_text())
            self.assertEqual(manifest["kind"],
                             "FIXED_CURRENT_RUNTIME_CACHE_FINALIZE_RECONCILIATION_V2")
            self.assertEqual(manifest["acceptanceJournal"]["sha256"],
                             digest(journal_output))
            with patch.object(continuation, "RELEASES_ROOT", fixture.deploy.releases):
                request = continuation.load_request(fixture.output, digest(fixture.output))
            self.assertEqual(request["finalizeArgv"][
                request["finalizeArgv"].index("--components") + 1],
                "api,frontend,worker")
        finally:
            fixture.close()

    def test_consumed_three_component_cache_denial_continues_once(self) -> None:
        fixture = ProducerFixture(
            self, "api_frontend_worker", consumed_control_plane=True)
        try:
            normal = producer.derive(producer.load_request(
                fixture.input, digest(fixture.input)))
            private_json(fixture.output, normal)
            prior = fixture.custody / "prior-normal-finalize.private.json"
            prior.write_bytes(fixture.output.read_bytes()); prior.chmod(0o600)

            release_root = fixture.deploy.releases / fixture.deploy.candidate
            (release_root / "index.sha256").chmod(0o644)
            (release_root / "manifest.json").chmod(0o644)
            cache = release_root / "frontend-runtime/.next/cache"
            leaf_dir = cache / "images" / "RuntimeCacheKey95FD12345678901234567890"
            leaf_dir.mkdir(parents=True)
            for directory in (cache, cache / "images", leaf_dir):
                directory.chmod(0o755)
            leaf = leaf_dir / "14400.runtime-cache-after-activation.webp"
            leaf.write_bytes(b"runtime-cache-after-activation"); leaf.chmod(0o644)

            journal_path = fixture.deploy.transaction / "transaction.v1.private.json"
            journal = json.loads(journal_path.read_text())
            journal.update(state="FAILED", recoveryAction="finalize", saveCount=0,
                           deployedMarkerCreated=False,
                           failure="runtime_cache_reconciliation_binding")
            private_json(journal_path, journal)
            for name, content in (
                ("stdout", ""),
                ("stderr", "DEPLOY_DENY:runtime_cache_reconciliation_binding\n"),
                ("exit", "2\n"),
            ):
                path = fixture.deploy.transaction / (
                    f"fixed-current-finalize-continuation.{name}.private.txt")
                path.write_text(content); path.chmod(0o600)

            fixture.driver.write_text(
                fixture.driver.read_text() + "\n# failed cache continuation successor\n")
            subprocess.run(["git", "-C", str(fixture.repo), "add",
                            "scripts/converta-deploy.py"], check=True)
            subprocess.run([
                "git", "-C", str(fixture.repo), "-c", "user.name=Fixture",
                "-c", "user.email=fixture@example.invalid", "commit", "-qm",
                "failed cache continuation successor",
            ], check=True)

            cache_output = fixture.custody / "failed-cache-v3.private.json"
            negative_output = fixture.custody / "failed-journal.private.json"
            successor_request = fixture.custody / "failed-cache-continuation.private.json"
            fixture.output = successor_request
            fixture.value = {
                "schemaVersion": 1,
                "action": "materialize_consumed_control_plane_cache_finalize_continuation",
                "transactionRoot": str(fixture.deploy.transaction),
                "transactionJournal": str(journal_path),
                "transactionJournalSha256": digest(journal_path),
                "priorRequest": str(prior), "priorRequestSha256": digest(prior),
                "acceptance": str(fixture.deploy.transaction / "acceptance.private.txt"),
                "acceptanceSha256": digest(
                    fixture.deploy.transaction / "acceptance.private.txt"),
                "lockPath": str(fixture.deploy.lock),
                "lockSha256": digest(fixture.deploy.lock),
                "driver": str(fixture.driver), "driverSha256": digest(fixture.driver),
                "wrapper": str(fixture.wrapper), "wrapperSha256": digest(fixture.wrapper),
                "cacheManifestOutput": str(cache_output),
                "negativeJournalOutput": str(negative_output),
                "finalizeRequestOutput": str(successor_request),
            }
            private_json(fixture.input, fixture.value)
            with patch.object(producer, "RELEASES_ROOT", fixture.deploy.releases):
                result = producer.publish_consumed_cache_finalize_continuation(
                    producer.load_request(fixture.input, digest(fixture.input)))
            self.assertEqual(result["result"],
                             "CONSUMED_CONTROL_PLANE_CACHE_FINALIZE_CONTINUATION_MATERIALIZED")
            self.assertEqual(negative_output.read_bytes(), journal_path.read_bytes())
            manifest = json.loads(cache_output.read_text())
            self.assertEqual(manifest["kind"],
                             "FIXED_CURRENT_FAILED_RUNTIME_CACHE_FINALIZE_RECONCILIATION_V3")
            self.assertEqual(manifest["originalDriverSha256"], normal["driverSha256"])
            with patch.object(continuation, "__file__", str(fixture.wrapper)), \
                    patch.object(continuation, "RELEASES_ROOT", fixture.deploy.releases):
                request = continuation.load_request(successor_request,
                                                    digest(successor_request))

            stderr_path = fixture.deploy.transaction / (
                "fixed-current-finalize-continuation.stderr.private.txt")
            stderr_path.write_text("DEPLOY_DENY:unrelated_failure\n"); stderr_path.chmod(0o600)
            with patch.object(continuation, "__file__", str(fixture.wrapper)), \
                    patch.object(continuation, "RELEASES_ROOT", fixture.deploy.releases), \
                    self.assertRaises(continuation.Denied):
                continuation.load_request(successor_request, digest(successor_request))
            stderr_path.write_text(
                "DEPLOY_DENY:runtime_cache_reconciliation_binding\n")
            stderr_path.chmod(0o600)
            outside = release_root / "frontend-runtime/.next/cache/outside.txt"
            outside.write_text("outside\n"); outside.chmod(0o644)
            with patch.object(continuation, "__file__", str(fixture.wrapper)), \
                    patch.object(continuation, "RELEASES_ROOT", fixture.deploy.releases), \
                    self.assertRaises(continuation.Denied):
                continuation.load_request(successor_request, digest(successor_request))
            outside.unlink()
            with patch.object(continuation, "__file__", str(fixture.wrapper)), \
                    patch.object(continuation, "RELEASES_ROOT", fixture.deploy.releases):
                request = continuation.load_request(successor_request,
                                                    digest(successor_request))

            fixture.deploy.host.control_plane = fixture.head()
            class SuccessorFixtureDriver(deploy_tests.deploy.Driver):
                def _ticks(self, pid: int) -> int:
                    return pid * 100
            save_before = fixture.deploy.host.save_calls
            lock_fd = continuation.acquire_lock(fixture.deploy.lock)

            def real_driver(argv, **kwargs):
                previous = os.environ.get(continuation.LOCK_ENV)
                os.environ[continuation.LOCK_ENV] = kwargs["env"][continuation.LOCK_ENV]
                try:
                    with patch.object(sys, "argv", [argv[2], *argv[3:]]):
                        command, parsed_inputs = deploy_tests.deploy.parse()
                    self.assertEqual(command, "finalize")
                    fixture.deploy.driver = SuccessorFixtureDriver(
                        parsed_inputs, host=fixture.deploy.host, repo=fixture.repo,
                        releases=fixture.deploy.releases, stable=fixture.deploy.stable,
                        lock=fixture.deploy.lock, dump=fixture.deploy.dump,
                        pm2=fixture.deploy.pm2, clock=lambda: 1234567890.0)
                    fixture.deploy.driver.finalize()
                finally:
                    if previous is None:
                        os.environ.pop(continuation.LOCK_ENV, None)
                    else:
                        os.environ[continuation.LOCK_ENV] = previous
                return subprocess.CompletedProcess(argv, 0)

            try:
                with patch.object(deploy_tests.deploy, "__file__", str(fixture.driver)), \
                        patch.object(continuation, "__file__", str(fixture.wrapper)), \
                        patch.object(continuation, "RELEASES_ROOT", fixture.deploy.releases):
                    self.assertEqual(continuation.run(request, lock_fd,
                                                      runner=real_driver), 0)
                    continuation.release_terminal_lock(request, lock_fd)
            finally:
                fcntl.flock(lock_fd, fcntl.LOCK_UN); os.close(lock_fd)
            final = fixture.deploy.driver._journal_read()
            self.assertEqual(final["saveCount"], 1)
            self.assertEqual(fixture.deploy.host.save_calls, save_before + 1)
            self.assertTrue((release_root / "DEPLOYED").exists())
            self.assertFalse(fixture.deploy.lock.exists())
            self.assertEqual(fixture.run().returncode, 2)
        finally:
            fixture.close()

    def test_consumed_control_plane_finalize_rejects_incomplete_or_divergent_authority(
            self) -> None:
        for variant in ("missing_execution", "missing_tree", "tree", "authority",
                        "transaction"):
            with self.subTest(variant=variant):
                fixture = ProducerFixture(
                    self, "api_frontend", consumed_control_plane=True)
                try:
                    cache_output, journal_output = fixture.prepare_initial_runtime_cache()
                    journal_path = fixture.deploy.transaction / "transaction.v1.private.json"
                    journal = json.loads(journal_path.read_text())
                    binding = journal["binding"]
                    if variant == "missing_execution":
                        binding.pop("consumedControlPlaneExecution")
                    elif variant == "missing_tree":
                        binding.pop("controlPlaneTree")
                    elif variant == "tree":
                        binding["controlPlaneTree"] = "0" * 40
                    else:
                        execution_binding = binding["consumedControlPlaneExecution"]
                        execution_path = Path(execution_binding["authority"])
                        execution = json.loads(execution_path.read_text())
                        if variant == "authority":
                            execution["controlPlaneSuccession"]["sha256"] = "0" * 64
                        else:
                            execution["transactionRoot"] = str(
                                fixture.deploy.transaction) + "-other"
                        private_json(execution_path, execution)
                        execution_binding["authoritySha256"] = digest(execution_path)
                    private_json(journal_path, journal)
                    fixture.value["transactionJournalSha256"] = digest(journal_path)
                    private_json(fixture.input, fixture.value)
                    loaded = producer.load_request(fixture.input, digest(fixture.input))
                    with patch.object(producer, "RELEASES_ROOT", fixture.deploy.releases):
                        journal_raw, cache = producer.derive_initial_cache_manifest(loaded)
                    journal_output.write_bytes(journal_raw); journal_output.chmod(0o600)
                    private_json(cache_output, cache)
                    bound = dict(loaded)
                    bound.pop("cacheManifestOutput"); bound.pop("acceptanceJournalOutput")
                    bound["optionalAuthorities"] = {"runtimeCacheReconciliation": {
                        "path": str(cache_output), "sha256": digest(cache_output)}}
                    with patch.object(producer, "RELEASES_ROOT", fixture.deploy.releases), \
                            self.assertRaises(producer.Denied):
                        producer.derive(bound)
                    self.assertFalse(fixture.output.exists())
                finally:
                    fixture.close()

    def test_driver_parser_rejects_consumed_execution_without_control_tree(self) -> None:
        fixture = ProducerFixture(
            self, "api_frontend", consumed_control_plane=True)
        try:
            cache_output, _ = fixture.prepare_initial_runtime_cache()
            loaded = producer.load_request(fixture.input, digest(fixture.input))
            with patch.object(producer, "RELEASES_ROOT", fixture.deploy.releases):
                result = producer.publish_initial_cache_finalize(loaded)
            request_path = Path(result["request"]["path"])
            with patch.object(continuation, "RELEASES_ROOT", fixture.deploy.releases):
                request = continuation.load_request(request_path, digest(request_path))
            argv = list(request["finalizeArgv"])
            index = argv.index("--control-plane-tree")
            del argv[index:index + 2]
            with patch.object(sys, "argv", [str(fixture.driver), *argv[3:]]), \
                    self.assertRaisesRegex(deploy_tests.deploy.Denied,
                                           "consumed_control_plane_tree"):
                deploy_tests.deploy.parse()
        finally:
            fixture.close()

    def test_reusable_initial_cache_denies_drift_scope_and_replay(self) -> None:
        for variant in ("cache_sha", "outside", "hardlink", "journal", "acceptance",
                        "cross_release", "runtime_manifest", "retirement"):
            with self.subTest(variant=variant):
                fixture = ProducerFixture(self, "api_frontend")
                try:
                    cache_output, journal_output = fixture.prepare_initial_runtime_cache()
                    if variant == "outside":
                        outside = (fixture.deploy.releases / fixture.deploy.candidate /
                                   "frontend-runtime/.next/cache/outside.txt")
                        outside.write_text("outside\n"); outside.chmod(0o644)
                    elif variant == "hardlink":
                        leaf = next((fixture.deploy.releases / fixture.deploy.candidate /
                                     "frontend-runtime/.next/cache/images").glob("*/*.webp"))
                        os.link(leaf, leaf.with_name("14400.linked-runtime-cache.webp"))
                    elif variant == "journal":
                        journal = json.loads((fixture.deploy.transaction /
                                              "transaction.v1.private.json").read_text())
                        journal["saveCount"] = 1
                        private_json(fixture.deploy.transaction /
                                     "transaction.v1.private.json", journal)
                        fixture.value["transactionJournalSha256"] = digest(
                            fixture.deploy.transaction / "transaction.v1.private.json")
                        private_json(fixture.input, fixture.value)
                    elif variant == "acceptance":
                        acceptance = fixture.deploy.transaction / "acceptance.private.txt"
                        acceptance.write_text("ACEITE INCONSISTENTE\n"); acceptance.chmod(0o600)
                        fixture.value["acceptanceSha256"] = digest(acceptance)
                        private_json(fixture.input, fixture.value)
                    elif variant in {"cross_release", "runtime_manifest"}:
                        journal_path = (fixture.deploy.transaction /
                                        "transaction.v1.private.json")
                        journal = json.loads(journal_path.read_text())
                        if variant == "cross_release":
                            journal["binding"]["release"] = "immutable-crossed-release"
                        else:
                            journal["binding"]["runtimeManifestSha256"] = "0" * 64
                        private_json(journal_path, journal)
                        fixture.value["transactionJournalSha256"] = digest(journal_path)
                        private_json(fixture.input, fixture.value)
                    elif variant == "retirement":
                        journal = json.loads((fixture.deploy.transaction /
                                              "transaction.v1.private.json").read_text())
                        journal["binding"]["generationRetirement"]["intentSha256"] = "0" * 64
                        private_json(fixture.deploy.transaction /
                                     "transaction.v1.private.json", journal)
                        fixture.value["transactionJournalSha256"] = digest(
                            fixture.deploy.transaction / "transaction.v1.private.json")
                        private_json(fixture.input, fixture.value)
                    loaded = producer.load_request(fixture.input, digest(fixture.input))
                    if variant == "cache_sha":
                        with patch.object(producer, "RELEASES_ROOT", fixture.deploy.releases):
                            journal_raw, manifest = producer.derive_initial_cache_manifest(loaded)
                        producer.publish_raw(journal_output, journal_raw)
                        manifest["cacheEntries"][-1]["sha256"] = "0" * 64
                        producer.publish({"finalizeRequestOutput": str(cache_output)}, manifest)
                        bound = dict(loaded)
                        bound.pop("cacheManifestOutput"); bound.pop("acceptanceJournalOutput")
                        bound["optionalAuthorities"] = {"runtimeCacheReconciliation": {
                            "path": str(cache_output), "sha256": digest(cache_output)}}
                        with self.assertRaises(producer.Denied):
                            producer.derive(bound)
                    else:
                        with patch.object(producer, "RELEASES_ROOT", fixture.deploy.releases), \
                                self.assertRaises(producer.Denied):
                            producer.publish_initial_cache_finalize(loaded)
                    self.assertFalse(fixture.output.exists())
                    replay = None
                    if cache_output.exists():
                        with patch.object(producer, "RELEASES_ROOT", fixture.deploy.releases):
                            with self.assertRaises(producer.Denied):
                                producer.publish_initial_cache_finalize(loaded)
                        replay = True
                    self.assertIn(replay, (None, True))
                finally:
                    fixture.close()

    def test_meta_dbfirst_failed_initial_finalize_derives_cache_and_finishes_once(self) -> None:
        fixture = ProducerFixture(self, "api_frontend")
        try:
            self.assertEqual(fixture.run().returncode, 0)
            prior = fixture.custody / "meta-dbfirst-prior-finalize.private.json"
            prior.write_bytes(fixture.output.read_bytes()); prior.chmod(0o600)

            release_root = fixture.deploy.releases / fixture.deploy.candidate
            (release_root / "index.sha256").chmod(0o644)
            (release_root / "manifest.json").chmod(0o644)
            cache_root = release_root / "frontend-runtime/.next/cache"
            leaf_dir = cache_root / "images" / "MetaDbfirstCacheKey123456789012345"
            leaf_dir.mkdir(parents=True)
            for directory in (cache_root, cache_root / "images", leaf_dir):
                directory.chmod(0o755)
            leaf = leaf_dir / "14400.meta-dbfirst-runtime-cache-value.webp"
            leaf.write_bytes(b"meta-dbfirst-runtime-cache"); leaf.chmod(0o644)

            journal_path = fixture.deploy.transaction / "transaction.v1.private.json"
            journal = json.loads(journal_path.read_text())
            journal.update(state="FAILED", recoveryAction="finalize", saveCount=0,
                           deployedMarkerCreated=False)
            private_json(journal_path, journal)
            evidence = {
                "stdout": "",
                "stderr": "DEPLOY_DENY:runtime_cache_reconciliation_binding\n",
                "exit": "2\n",
            }
            for name, content in evidence.items():
                path = fixture.deploy.transaction / (
                    f"fixed-current-finalize-continuation.{name}.private.txt")
                path.write_text(content); path.chmod(0o600)

            fixture.driver.write_text(fixture.driver.read_text() +
                                      "\n# meta db-first cache continuation\n")
            subprocess.run(["git", "-C", str(fixture.repo), "add",
                            "scripts/converta-deploy.py"], check=True)
            subprocess.run([
                "git", "-C", str(fixture.repo), "-c", "user.name=Fixture",
                "-c", "user.email=fixture@example.invalid", "commit", "-qm",
                "meta db-first cache successor",
            ], check=True)

            cache_output = fixture.custody / "meta-dbfirst-cache.private.json"
            negative_output = fixture.custody / "meta-dbfirst-negative-journal.private.json"
            fixture.output = fixture.custody / "meta-dbfirst-continuation.private.json"
            fixture.value = {
                "schemaVersion": 1,
                "action": "materialize_fixed_current_finalize_continuation",
                "transactionRoot": str(fixture.deploy.transaction),
                "transactionJournal": str(journal_path),
                "transactionJournalSha256": digest(journal_path),
                "priorRequest": str(prior), "priorRequestSha256": digest(prior),
                "lockPath": str(fixture.deploy.lock),
                "lockSha256": digest(fixture.deploy.lock),
                "driver": str(fixture.driver), "driverSha256": digest(fixture.driver),
                "wrapper": str(fixture.wrapper), "wrapperSha256": digest(fixture.wrapper),
                "cacheManifestOutput": str(cache_output),
                "negativeJournalOutput": str(negative_output),
                "finalizeRequestOutput": str(fixture.output),
            }
            private_json(fixture.input, fixture.value)
            retirement = fixture.deploy.retirement
            assert retirement is not None
            patches = {
                "RELEASES_ROOT": fixture.deploy.releases,
                "META_DBFIRST_RELEASE": fixture.deploy.candidate,
                "META_DBFIRST_TARGET": fixture.deploy.target,
                "META_DBFIRST_ORIGINAL_CONTROL_PLANE": fixture.original_head,
                "META_DBFIRST_TRANSACTION": fixture.deploy.transaction,
                "META_DBFIRST_INDEX_SHA256": digest(release_root / "index.sha256"),
                "META_DBFIRST_MANIFEST_SHA256": digest(release_root / "manifest.json"),
                "META_DBFIRST_INTENT_SHA256": retirement.intent_sha256,
                "META_DBFIRST_NEGATIVE_JOURNAL_SHA256": digest(journal_path),
                "META_DBFIRST_ACCEPTANCE_SHA256": digest(
                    fixture.deploy.transaction / "acceptance.private.txt"),
                "META_DBFIRST_LOCK_SHA256": digest(fixture.deploy.lock),
            }
            before = journal_path.read_bytes()
            with patch.multiple(producer, **patches):
                loaded = producer.load_request(fixture.input, digest(fixture.input))
                wrong = dict(patches, META_DBFIRST_LOCK_SHA256="0" * 64)
                with patch.multiple(producer, **wrong), self.assertRaisesRegex(
                        producer.Denied, "continuation_meta_dbfirst_scope"):
                    producer.derive_failed_finalize_continuation(loaded)
                result = producer.publish_failed_finalize_continuation(loaded)
            self.assertEqual(result["result"],
                             "FIXED_CURRENT_FINALIZE_CONTINUATION_REQUEST_MATERIALIZED")
            self.assertEqual(negative_output.read_bytes(), before)
            self.assertEqual(result["negativeJournalAuthority"]["sha256"], digest(journal_path))
            self.assertEqual(journal_path.read_bytes(), before)
            produced = json.loads(fixture.output.read_text())
            self.assertEqual(produced["attemptOrdinal"], 2)
            manifest = json.loads(cache_output.read_text())
            self.assertEqual(manifest["negativeJournal"]["sha256"], digest(journal_path))
            self.assertEqual(manifest["negativeJournal"]["path"], str(negative_output))
            self.assertEqual(len(manifest["cacheEntries"]), 4)
            self.assertEqual({item["type"] for item in manifest["cacheEntries"]},
                             {"directory", "file"})
            with patch.multiple(
                continuation,
                META_DBFIRST_RUNTIME_CACHE_RELEASE=fixture.deploy.candidate,
                META_DBFIRST_RUNTIME_CACHE_TARGET=fixture.deploy.target,
                META_DBFIRST_RUNTIME_CACHE_TRANSACTION=fixture.deploy.transaction,
                META_DBFIRST_RUNTIME_CACHE_INTENT_SHA256=retirement.intent_sha256,
            ):
                request = continuation.load_request(fixture.output, digest(fixture.output))

            worker_before = fixture.deploy.host.rows["re7-whatsapp-web-worker"].copy()
            fixture.deploy.inputs = replace(
                fixture.deploy.inputs, runtime_cache_reconciliation=cache_output,
                runtime_cache_reconciliation_sha256=digest(cache_output))
            fixture.deploy.host.control_plane = fixture.head()
            fixture.deploy.driver = fixture.deploy._driver(fixture.repo)
            lock_fd = continuation.acquire_lock(fixture.deploy.lock)
            save_before = fixture.deploy.host.save_calls

            def real_driver(argv, **kwargs):
                previous = os.environ.get(continuation.LOCK_ENV)
                os.environ[continuation.LOCK_ENV] = kwargs["env"][continuation.LOCK_ENV]
                try:
                    fixture.deploy.driver.finalize()
                finally:
                    if previous is None:
                        os.environ.pop(continuation.LOCK_ENV, None)
                    else:
                        os.environ[continuation.LOCK_ENV] = previous
                return subprocess.CompletedProcess(argv, 0)

            driver_patches = {
                "RUNTIME_CACHE_41D_RELEASE": fixture.deploy.candidate,
                "RUNTIME_CACHE_41D_TARGET": fixture.deploy.target,
                "RUNTIME_CACHE_41D_TRANSACTION": fixture.deploy.transaction,
                "RUNTIME_CACHE_41D_INDEX_SHA256": digest(release_root / "index.sha256"),
                "RUNTIME_CACHE_41D_MANIFEST_SHA256": digest(release_root / "manifest.json"),
                "RUNTIME_CACHE_41D_INTENT_SHA256": retirement.intent_sha256,
                "RUNTIME_CACHE_41D_NEGATIVE_JOURNAL_SHA256": digest(journal_path),
                "RUNTIME_CACHE_41D_ACCEPTANCE_SHA256": digest(
                    fixture.deploy.transaction / "acceptance.private.txt"),
                "RUNTIME_CACHE_41D_LOCK_SHA256": digest(fixture.deploy.lock),
            }
            try:
                with patch.object(deploy_tests.deploy, "__file__", str(fixture.driver)), \
                        patch.multiple(deploy_tests.deploy, **driver_patches), \
                        patch.multiple(
                            continuation,
                            META_DBFIRST_RUNTIME_CACHE_RELEASE=fixture.deploy.candidate,
                            META_DBFIRST_RUNTIME_CACHE_TARGET=fixture.deploy.target,
                            META_DBFIRST_RUNTIME_CACHE_TRANSACTION=fixture.deploy.transaction,
                            META_DBFIRST_RUNTIME_CACHE_INTENT_SHA256=retirement.intent_sha256,
                        ):
                    self.assertEqual(continuation.run(request, lock_fd, runner=real_driver), 0)
                    continuation.release_terminal_lock(request, lock_fd)
            finally:
                fcntl.flock(lock_fd, fcntl.LOCK_UN); os.close(lock_fd)
            self.assertEqual(fixture.deploy.host.save_calls, save_before + 1)
            self.assertEqual(fixture.deploy.driver._journal_read()["saveCount"], 1)
            self.assertEqual(fixture.deploy.host.rows["re7-whatsapp-web-worker"], worker_before)
            self.assertFalse(fixture.deploy.lock.exists())
        finally:
            fixture.close()

    def test_meta_dbfirst_cache_inventory_rejects_symlink_mode_and_unknown_path(self) -> None:
        for variant in ("symlink", "mode", "unknown"):
            with self.subTest(variant=variant), tempfile.TemporaryDirectory() as temporary:
                releases = Path(temporary); release = releases / "candidate"
                cache = release / "frontend-runtime/.next/cache"
                leaf_dir = cache / "images" / "MetaDbfirstCacheKey123456789012345"
                leaf_dir.mkdir(parents=True)
                for directory in (release, cache, cache / "images", leaf_dir):
                    directory.chmod(0o755)
                (release / "index.sha256").write_text("index\n")
                (release / "manifest.json").write_text("{}\n")
                leaf = leaf_dir / "14400.meta-dbfirst-runtime-cache-value.webp"
                leaf.write_bytes(b"cache"); leaf.chmod(0o644)
                if variant == "symlink":
                    (leaf_dir / "linked-cache.webp").symlink_to(leaf)
                elif variant == "mode":
                    leaf.chmod(0o664)
                else:
                    extra = cache / "unknown.txt"; extra.write_text("unknown")
                    extra.chmod(0o644)
                with patch.multiple(
                    producer, RELEASES_ROOT=releases, META_DBFIRST_RELEASE="candidate",
                    META_DBFIRST_INDEX_SHA256=digest(release / "index.sha256"),
                    META_DBFIRST_MANIFEST_SHA256=digest(release / "manifest.json"),
                ), self.assertRaises(producer.Denied):
                    producer.meta_dbfirst_cache_inventory()

    def test_profiles_derive_exact_scope_and_consumer_accepts_request(self) -> None:
        for profile, expected in (
            ("api", "api"), ("api_frontend", "api,frontend"),
            ("worker", "worker"),
            ("api_worker", "api,worker"),
            ("api_frontend_worker", "api,frontend,worker"),
        ):
            with self.subTest(profile=profile):
                fixture = ProducerFixture(self, profile)
                try:
                    before = fixture.deploy.driver._journal_read()
                    result = fixture.run()
                    self.assertEqual(result.returncode, 0, result.stderr)
                    produced = json.loads(fixture.output.read_text())
                    argv = produced["finalizeArgv"]
                    self.assertEqual(argv[argv.index("--components") + 1], expected)
                    self.assertNotIn("finalizeArgv", fixture.value)
                    self.assertEqual(continuation.load_request(
                        fixture.output, digest(fixture.output)), produced)
                    self.assertEqual(fixture.deploy.driver._journal_read(), before)
                    self.assertEqual(fixture.deploy.host.save_calls, 0)
                finally:
                    fixture.close()

    def test_real_producer_wrapper_driver_chain_finalizes_once_in_isolation(self) -> None:
        fixture = ProducerFixture(self, "api_frontend_worker")
        try:
            result = fixture.run()
            self.assertEqual(result.returncode, 0, result.stderr)
            request = continuation.load_request(fixture.output, digest(fixture.output))
            lock_fd = continuation.acquire_lock(fixture.deploy.lock)

            def real_driver(argv, **kwargs):
                previous = os.environ.get(continuation.LOCK_ENV)
                os.environ[continuation.LOCK_ENV] = kwargs["env"][continuation.LOCK_ENV]
                try:
                    fixture.deploy.driver.finalize()
                finally:
                    if previous is None:
                        os.environ.pop(continuation.LOCK_ENV, None)
                    else:
                        os.environ[continuation.LOCK_ENV] = previous
                return subprocess.CompletedProcess(argv, 0)

            try:
                self.assertEqual(continuation.run(request, lock_fd, runner=real_driver), 0)
                continuation.release_terminal_lock(request, lock_fd)
            finally:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
                os.close(lock_fd)
            self.assertEqual(fixture.deploy.host.save_calls, 1)
            self.assertEqual(fixture.deploy.driver._journal_read()["saveCount"], 1)
        finally:
            fixture.close()

    def test_consumed_driver_failed_finalize_derives_original_driver_without_cache(self) -> None:
        fixture = ProducerFixture(
            self, "api_worker", consumed_control_plane=True)
        try:
            # Preserve a byte-shaped historical request from before the normal
            # route derived the consumed driver.  Recovery must remain able to
            # authenticate that already-published evidence without making the
            # legacy mismatch producible again.
            loaded_initial = producer.load_request(fixture.input, digest(fixture.input))
            normal = producer.derive(loaded_initial)
            legacy = dict(normal)
            for name in ("wrapper", "wrapperSha256", "wrapperControlPlane"):
                legacy.pop(name)
            legacy["driver"] = str(fixture.driver)
            legacy["driverSha256"] = digest(fixture.driver)
            legacy["finalizeArgv"] = list(legacy["finalizeArgv"])
            legacy["finalizeArgv"][2] = str(fixture.driver)
            private_json(fixture.output, legacy)
            prior = fixture.custody / "consumed-driver-prior-finalize.private.json"
            prior.write_bytes(fixture.output.read_bytes()); prior.chmod(0o600)
            journal_path = fixture.deploy.transaction / "transaction.v1.private.json"
            journal = json.loads(journal_path.read_text())
            journal.update(
                state="FAILED", recoveryAction="finalize",
                failure="consumed_control_plane_driver", saveCount=0,
                deployedMarkerCreated=False)
            private_json(journal_path, journal)
            prior_evidence = {}
            for name, content in (
                ("stdout", ""),
                ("stderr", "DEPLOY_DENY:consumed_control_plane_driver\n"),
                ("exit", "2\n"),
            ):
                path = fixture.deploy.transaction / (
                    f"fixed-current-finalize-continuation.{name}.private.txt")
                path.write_text(content); path.chmod(0o600)
                prior_evidence[name] = path.read_bytes()
            fixture.output = fixture.custody / "consumed-driver-continuation.private.json"
            fixture.value = {
                "schemaVersion": 1,
                "action": "materialize_consumed_control_plane_finalize_continuation",
                "transactionRoot": str(fixture.deploy.transaction),
                "transactionJournal": str(journal_path),
                "transactionJournalSha256": digest(journal_path),
                "priorRequest": str(prior), "priorRequestSha256": digest(prior),
                "lockPath": str(fixture.deploy.lock),
                "lockSha256": digest(fixture.deploy.lock),
                "wrapper": str(fixture.wrapper),
                "wrapperSha256": digest(fixture.wrapper),
                "wrapperControlPlane": fixture.head(),
                "finalizeRequestOutput": str(fixture.output),
            }
            private_json(fixture.input, fixture.value)
            before_journal = journal_path.read_bytes()
            result = fixture.run()
            self.assertEqual(result.returncode, 0, result.stderr)
            produced = json.loads(fixture.output.read_text())
            consumed_binding = journal["binding"]["consumedControlPlaneExecution"]
            consumed = json.loads(Path(consumed_binding["authority"]).read_text())
            self.assertEqual(produced["driver"], consumed["driver"]["path"])
            self.assertEqual(produced["driverSha256"], consumed["driver"]["sha256"])
            self.assertEqual(produced["finalizeArgv"][2], consumed["driver"]["path"])
            self.assertNotIn("runtime-cache-reconciliation", " ".join(
                produced["finalizeArgv"]))
            self.assertNotIn("driver", fixture.value)
            self.assertEqual(journal_path.read_bytes(), before_journal)
            self.assertEqual({
                name: (fixture.deploy.transaction /
                       f"fixed-current-finalize-continuation.{name}.private.txt").read_bytes()
                for name in prior_evidence
            }, prior_evidence)

            with patch.object(continuation, "__file__", str(fixture.wrapper)):
                loaded = continuation.load_request(fixture.output, digest(fixture.output))
                wrong_driver = json.loads(fixture.output.read_text())
                wrong_driver["driver"] = str(fixture.driver)
                wrong_driver["finalizeArgv"][2] = str(fixture.driver)
                private_json(fixture.output, wrong_driver)
                with self.assertRaisesRegex(
                        continuation.Denied, "request_consumed_driver_binding"):
                    continuation.load_request(fixture.output, digest(fixture.output))
                private_json(fixture.output, loaded)

                wrong_wrapper = json.loads(fixture.output.read_text())
                wrong_wrapper["wrapperControlPlane"] = "0" * 40
                private_json(fixture.output, wrong_wrapper)
                with self.assertRaisesRegex(
                        continuation.Denied, "request_wrapper_checkout"):
                    continuation.load_request(fixture.output, digest(fixture.output))
                private_json(fixture.output, loaded)

                crossed = json.loads(fixture.output.read_text())
                index = crossed["finalizeArgv"].index(
                    "--consumed-control-plane-execution-sha256") + 1
                crossed["finalizeArgv"][index] = "0" * 64
                private_json(fixture.output, crossed)
                with self.assertRaises(continuation.Denied):
                    continuation.load_request(fixture.output, digest(fixture.output))
                private_json(fixture.output, loaded)

                before_rows = json.loads(json.dumps(fixture.deploy.host.rows))
                lock_fd = continuation.acquire_lock(fixture.deploy.lock)
                try:
                    self.assertEqual(continuation.run(
                        loaded, lock_fd,
                        runner=lambda argv, **kwargs: subprocess.CompletedProcess(argv, 0)), 0)
                finally:
                    fcntl.flock(lock_fd, fcntl.LOCK_UN); os.close(lock_fd)
                self.assertEqual(fixture.deploy.host.rows, before_rows)
                self.assertEqual(fixture.deploy.host.save_calls, 0)

            # A post-save denial is resumable without a second save or a cache
            # authority: the next request remains bound to ordinal 02, the
            # FAILED journal and the same original consumed driver.
            journal = json.loads(journal_path.read_text())
            journal.update(saveCount=1, failure="final_dump_field:worker:logs")
            private_json(journal_path, journal)
            for name, content in (
                ("stdout", ""),
                ("stderr", "DEPLOY_DENY:final_dump_field:worker:logs\n"),
                ("exit", "2\n"),
            ):
                path = fixture.deploy.transaction / (
                    f"fixed-current-finalize-continuation-attempt-02.{name}.private.txt")
                path.write_text(content); path.chmod(0o600)
            ordinal2 = fixture.output
            ordinal3 = fixture.custody / "consumed-driver-continuation-03.private.json"
            fixture.value.update(
                transactionJournalSha256=digest(journal_path),
                priorRequest=str(ordinal2), priorRequestSha256=digest(ordinal2),
                finalizeRequestOutput=str(ordinal3))
            private_json(fixture.input, fixture.value)
            result = fixture.run()
            self.assertEqual(result.returncode, 0, result.stderr)
            resumed = json.loads(ordinal3.read_text())
            self.assertEqual(resumed["attemptOrdinal"], 3)
            self.assertEqual(resumed["driver"], consumed["driver"]["path"])
            self.assertEqual(resumed["driverSha256"], consumed["driver"]["sha256"])
            self.assertNotIn("runtime-cache-reconciliation", " ".join(
                resumed["finalizeArgv"]))
        finally:
            fixture.close()

    def test_consumed_driver_recovery_runs_real_driver_once_in_isolation(self) -> None:
        fixture = ProducerFixture(
            self, "api_worker", consumed_control_plane=True)
        try:
            loaded_initial = producer.load_request(fixture.input, digest(fixture.input))
            normal = producer.derive(loaded_initial)
            legacy = dict(normal)
            for name in ("wrapper", "wrapperSha256", "wrapperControlPlane"):
                legacy.pop(name)
            legacy["driver"] = str(fixture.driver)
            legacy["driverSha256"] = digest(fixture.driver)
            legacy["finalizeArgv"] = list(legacy["finalizeArgv"])
            legacy["finalizeArgv"][2] = str(fixture.driver)
            private_json(fixture.output, legacy)
            prior = fixture.custody / "consumed-driver-real-prior.private.json"
            prior.write_bytes(fixture.output.read_bytes()); prior.chmod(0o600)
            journal_path = fixture.deploy.transaction / "transaction.v1.private.json"
            journal = json.loads(journal_path.read_text())
            journal.update(
                state="FAILED", recoveryAction="finalize",
                failure="consumed_control_plane_driver", saveCount=0,
                deployedMarkerCreated=False)
            private_json(journal_path, journal)
            for name, content in (
                ("stdout", ""),
                ("stderr", "DEPLOY_DENY:consumed_control_plane_driver\n"),
                ("exit", "2\n"),
            ):
                path = fixture.deploy.transaction / (
                    f"fixed-current-finalize-continuation.{name}.private.txt")
                path.write_text(content); path.chmod(0o600)
            fixture.output = fixture.custody / "consumed-driver-real-continuation.private.json"
            fixture.value = {
                "schemaVersion": 1,
                "action": "materialize_consumed_control_plane_finalize_continuation",
                "transactionRoot": str(fixture.deploy.transaction),
                "transactionJournal": str(journal_path),
                "transactionJournalSha256": digest(journal_path),
                "priorRequest": str(prior), "priorRequestSha256": digest(prior),
                "lockPath": str(fixture.deploy.lock),
                "lockSha256": digest(fixture.deploy.lock),
                "wrapper": str(fixture.wrapper),
                "wrapperSha256": digest(fixture.wrapper),
                "wrapperControlPlane": fixture.head(),
                "finalizeRequestOutput": str(fixture.output),
            }
            private_json(fixture.input, fixture.value)
            result = fixture.run()
            self.assertEqual(result.returncode, 0, result.stderr)
            with patch.object(continuation, "__file__", str(fixture.wrapper)):
                request = continuation.load_request(
                    fixture.output, digest(fixture.output))
                lock_fd = continuation.acquire_lock(fixture.deploy.lock)
                rows_before = json.loads(json.dumps(fixture.deploy.host.rows))

                def real_consumed_driver(argv, **kwargs):
                    previous = os.environ.get(continuation.LOCK_ENV)
                    os.environ[continuation.LOCK_ENV] = kwargs["env"][continuation.LOCK_ENV]
                    try:
                        fixture.deploy.driver.finalize()
                    finally:
                        if previous is None:
                            os.environ.pop(continuation.LOCK_ENV, None)
                        else:
                            os.environ[continuation.LOCK_ENV] = previous
                    return subprocess.CompletedProcess(argv, 0)

                try:
                    self.assertEqual(continuation.run(
                        request, lock_fd, runner=real_consumed_driver), 0)
                finally:
                    fcntl.flock(lock_fd, fcntl.LOCK_UN); os.close(lock_fd)
            self.assertEqual(fixture.deploy.host.save_calls, 1)
            self.assertEqual(fixture.deploy.driver._journal_read()["saveCount"], 1)
            self.assertEqual(fixture.deploy.host.rows, rows_before)
            self.assertNotIn("frontend", fixture.deploy.driver._journal_read()["binding"]["components"])
        finally:
            fixture.close()

    def test_three_component_runtime_cache_successor_is_derived_and_consumed(self) -> None:
        fixture = ProducerFixture(self, "api_frontend_worker")
        try:
            manifest = fixture.add_runtime_cache()
            result = fixture.run()
            self.assertEqual(result.returncode, 0, result.stderr)
            produced = json.loads(fixture.output.read_text())
            argv = produced["finalizeArgv"]
            self.assertEqual(argv[argv.index("--components") + 1], "api,frontend,worker")
            self.assertEqual(argv[argv.index("--runtime-cache-reconciliation") + 1],
                             str(manifest))
            retirement = fixture.deploy.retirement
            assert retirement is not None
            with patch.multiple(
                continuation,
                ED74_RUNTIME_CACHE_RELEASE=fixture.deploy.candidate,
                ED74_RUNTIME_CACHE_TARGET=fixture.deploy.target,
                ED74_RUNTIME_CACHE_TRANSACTION=fixture.deploy.transaction,
                ED74_RUNTIME_CACHE_INTENT_SHA256=retirement.intent_sha256,
            ):
                self.assertEqual(continuation.load_request(
                    fixture.output, digest(fixture.output)), produced)
            self.assertEqual(fixture.deploy.host.save_calls, 0)
        finally:
            fixture.close()

    def test_failed_ed74_continuation_materialized_without_operator_argv(self) -> None:
        fixture = ProducerFixture(self, "api_frontend_worker")
        try:
            original_cache = fixture.add_runtime_cache()
            cache_root = (fixture.deploy.releases / fixture.deploy.candidate /
                          "frontend-runtime/.next/cache")
            cache_leaf_dir = cache_root / "images" / "SyntheticEd74ImageCacheKey123456789"
            cache_leaf_dir.mkdir(parents=True)
            # The fixture must model the sealed Next image cache modes under
            # any runner umask; do not relax the production validator.
            for directory in (cache_root, cache_root / "images", cache_leaf_dir):
                directory.chmod(0o755)
            cache_leaf = cache_leaf_dir / "14400.synthetic-ed74-cache-value.webp"
            cache_leaf.write_bytes(b"synthetic-cache-fixture")
            cache_leaf.chmod(0o644)
            cache_entries = []
            for path in (cache_root, cache_root / "images", cache_leaf_dir, cache_leaf):
                info = path.lstat()
                item = {
                    "path": path.relative_to(
                        fixture.deploy.releases / fixture.deploy.candidate).as_posix(),
                    "type": "file" if path == cache_leaf else "directory",
                    "mode": 0o644 if path == cache_leaf else 0o755,
                }
                if path == cache_leaf:
                    item.update(size=info.st_size, sha256=digest(path))
                cache_entries.append(item)
            old_cache_payload = json.loads(original_cache.read_text())
            old_cache_payload["cacheEntries"] = cache_entries
            private_json(original_cache, old_cache_payload)
            fixture.value["optionalAuthorities"]["runtimeCacheReconciliation"]["sha256"] = (
                digest(original_cache))
            private_json(fixture.input, fixture.value)
            self.assertEqual(fixture.run().returncode, 0)
            old_request = fixture.custody / "prior-finalize-request.private.json"
            old_request.write_bytes(fixture.output.read_bytes())
            old_request.chmod(0o600)
            journal_path = fixture.deploy.transaction / "transaction.v1.private.json"
            journal = json.loads(journal_path.read_text())
            journal.update(
                state="FAILED", recoveryAction="finalize",
                failure="control_plane_succession_script:deploy", saveCount=0)
            private_json(journal_path, journal)
            for name, content in (
                ("stdout", ""),
                ("stderr", "DEPLOY_DENY:control_plane_succession_script:deploy\n"),
                ("exit", "2\n"),
            ):
                path = fixture.deploy.transaction / (
                    f"fixed-current-finalize-continuation.{name}.private.txt")
                path.write_text(content); path.chmod(0o600)
            fixture.driver.write_text(fixture.driver.read_text() +
                                      "\n# successor control plane test\n")
            subprocess.run(["git", "-C", str(fixture.repo), "add",
                            "scripts/converta-deploy.py"], check=True)
            subprocess.run([
                "git", "-C", str(fixture.repo), "-c", "user.name=Fixture",
                "-c", "user.email=fixture@example.invalid",
                "commit", "-qm", "corrected driver successor",
            ], check=True)
            fixture.output = fixture.custody / "continuation-request.private.json"
            new_cache = fixture.custody / "continuation-cache.private.json"
            fixture.value = {
                "schemaVersion": 1,
                "action": "materialize_fixed_current_finalize_continuation",
                "transactionRoot": str(fixture.deploy.transaction),
                "transactionJournal": str(journal_path),
                "transactionJournalSha256": digest(journal_path),
                "priorRequest": str(old_request),
                "priorRequestSha256": digest(old_request),
                "lockPath": str(fixture.deploy.lock),
                "lockSha256": digest(fixture.deploy.lock),
                "driver": str(fixture.driver),
                "driverSha256": digest(fixture.driver),
                "wrapper": str(fixture.wrapper),
                "wrapperSha256": digest(fixture.wrapper),
                "cacheManifestOutput": str(new_cache),
                "finalizeRequestOutput": str(fixture.output),
            }
            private_json(fixture.input, fixture.value)
            before = journal_path.read_bytes()
            result = fixture.run()
            self.assertEqual(result.returncode, 0, result.stderr)
            output = json.loads(fixture.output.read_text())
            self.assertEqual(output["action"], "finalize_continuation")
            self.assertEqual(output["attemptOrdinal"], 2)
            self.assertEqual(output["driverSha256"], digest(fixture.driver))
            self.assertEqual(output["finalizeArgv"][2], str(fixture.driver))
            self.assertNotIn("finalizeArgv", fixture.value)
            self.assertEqual(journal_path.read_bytes(), before)
            self.assertEqual(fixture.deploy.host.save_calls, 0)
            retirement = fixture.deploy.retirement
            assert retirement is not None
            with patch.multiple(
                continuation,
                ED74_RUNTIME_CACHE_RELEASE=fixture.deploy.candidate,
                ED74_RUNTIME_CACHE_TARGET=fixture.deploy.target,
                ED74_RUNTIME_CACHE_TRANSACTION=fixture.deploy.transaction,
                ED74_RUNTIME_CACHE_INTENT_SHA256=retirement.intent_sha256,
            ):
                self.assertEqual(continuation.load_request(
                    fixture.output, digest(fixture.output)), output)
            replay = fixture.run()
            self.assertEqual(replay.returncode, 2)
            self.assertEqual(journal_path.read_bytes(), before)

            # Complete the same FAILED transaction through the existing wrapper
            # and deploy driver, not just through request schema validation.
            # This isolated fixture intentionally does not claim to reproduce
            # the VPS's private worker succession manifest.
            deploy_module = deploy_tests.deploy
            fixture.deploy.inputs = replace(
                fixture.deploy.inputs,
                runtime_cache_reconciliation=new_cache,
                runtime_cache_reconciliation_sha256=digest(new_cache),
            )
            fixture.deploy.driver = fixture.deploy._driver(fixture.repo)
            fixture.deploy.host.control_plane = fixture.head()
            lock_fd = continuation.acquire_lock(fixture.deploy.lock)
            save_before = fixture.deploy.host.save_calls

            def real_driver(argv, **kwargs):
                previous = os.environ.get(continuation.LOCK_ENV)
                os.environ[continuation.LOCK_ENV] = kwargs["env"][continuation.LOCK_ENV]
                try:
                    fixture.deploy.driver.finalize()
                finally:
                    if previous is None:
                        os.environ.pop(continuation.LOCK_ENV, None)
                    else:
                        os.environ[continuation.LOCK_ENV] = previous
                return subprocess.CompletedProcess(argv, 0)

            try:
                with patch.multiple(
                    continuation,
                    ED74_RUNTIME_CACHE_RELEASE=fixture.deploy.candidate,
                    ED74_RUNTIME_CACHE_TARGET=fixture.deploy.target,
                    ED74_RUNTIME_CACHE_TRANSACTION=fixture.deploy.transaction,
                    ED74_RUNTIME_CACHE_INTENT_SHA256=retirement.intent_sha256,
                ), patch.object(
                    deploy_module, "__file__", str(fixture.driver)
                ), patch.multiple(
                    deploy_module,
                    RUNTIME_CACHE_ED74_RELEASE=fixture.deploy.candidate,
                    RUNTIME_CACHE_ED74_TARGET=fixture.deploy.target,
                    RUNTIME_CACHE_ED74_TRANSACTION=fixture.deploy.transaction,
                    RUNTIME_CACHE_ED74_INDEX_SHA256=digest(
                        fixture.deploy.releases / fixture.deploy.candidate / "index.sha256"),
                    RUNTIME_CACHE_ED74_MANIFEST_SHA256=digest(
                        fixture.deploy.releases / fixture.deploy.candidate / "manifest.json"),
                    RUNTIME_CACHE_ED74_INTENT_SHA256=retirement.intent_sha256,
                    RUNTIME_CACHE_ED74_ACCEPTANCE_JOURNAL_SHA256=digest(
                        fixture.custody / "acceptance-journal.authenticated.private.json"),
                    RUNTIME_CACHE_ED74_ACCEPTANCE_SHA256=digest(
                        fixture.deploy.transaction / "acceptance.private.txt"),
                    RUNTIME_CACHE_ED74_LOCK_SHA256=digest(fixture.deploy.lock),
                ):
                    self.assertEqual(continuation.run(
                        output, lock_fd, runner=real_driver), 0)
                    continuation.release_terminal_lock(output, lock_fd)
            finally:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
                os.close(lock_fd)
            final_journal = fixture.deploy.driver._journal_read()
            self.assertIn(final_journal["state"], {
                "DEPLOYED_SANITIZED", "DEPLOYED_RETENTION_INCOMPLETE"})
            self.assertEqual(final_journal["saveCount"], 1)
            self.assertEqual(fixture.deploy.host.save_calls, save_before + 1)
            self.assertFalse(fixture.deploy.lock.exists())
            self.assertTrue((fixture.deploy.releases /
                             fixture.deploy.candidate / "DEPLOYED").exists())
            self.assertEqual(fixture.deploy.host.retirement_calls, 1)
        finally:
            fixture.close()

    def test_ed74_postsave_failed_ordinal2_produces_only_ordinal3_no_save(self) -> None:
        fixture = ProducerFixture(self, "api_frontend_worker")
        try:
            fixture.add_runtime_cache()
            first = fixture.run()
            self.assertEqual(first.returncode, 0, first.stderr)
            original_request = fixture.custody / "original-finalize.private.json"
            original_request.write_bytes(fixture.output.read_bytes())
            original_request.chmod(0o600)
            journal_path = fixture.deploy.transaction / "transaction.v1.private.json"
            journal = json.loads(journal_path.read_text())
            journal.update(state="FAILED", recoveryAction="finalize",
                           failure="control_plane_succession_script:deploy", saveCount=0)
            private_json(journal_path, journal)
            for name, content in (("stdout", ""),
                                  ("stderr", "DEPLOY_DENY:control_plane_succession_script:deploy\n"),
                                  ("exit", "2\n")):
                path = fixture.deploy.transaction / (
                    f"fixed-current-finalize-continuation.{name}.private.txt")
                path.write_text(content); path.chmod(0o600)
            fixture.driver.write_text(fixture.driver.read_text() +
                                      "\n# second control plane\n")
            subprocess.run(["git", "-C", str(fixture.repo), "add",
                            "scripts/converta-deploy.py"], check=True)
            subprocess.run(["git", "-C", str(fixture.repo),
                            "-c", "user.name=Fixture", "-c",
                            "user.email=fixture@example.invalid", "commit", "-qm",
                            "ordinal-02-control"], check=True)
            fixture.output = fixture.custody / "ordinal-02.private.json"
            cache02 = fixture.custody / "cache-02.private.json"
            base = {
                "schemaVersion": 1,
                "action": "materialize_fixed_current_finalize_continuation",
                "transactionRoot": str(fixture.deploy.transaction),
                "transactionJournal": str(journal_path),
                "transactionJournalSha256": digest(journal_path),
                "lockPath": str(fixture.deploy.lock),
                "lockSha256": digest(fixture.deploy.lock),
                "driver": str(fixture.driver), "driverSha256": digest(fixture.driver),
                "wrapper": str(fixture.wrapper), "wrapperSha256": digest(fixture.wrapper),
            }
            fixture.value = dict(base, priorRequest=str(original_request),
                                 priorRequestSha256=digest(original_request),
                                 cacheManifestOutput=str(cache02),
                                 finalizeRequestOutput=str(fixture.output))
            private_json(fixture.input, fixture.value)
            result02 = fixture.run()
            self.assertEqual(result02.returncode, 0, result02.stderr)
            produced02 = json.loads(fixture.output.read_text())
            self.assertEqual(produced02["attemptOrdinal"], 2)

            # The second attempt has already saved the PM2 dump durably.
            journal = json.loads(journal_path.read_text())
            journal.update(state="FAILED", recoveryAction="finalize",
                           failure="final_dump_field:worker:logs", saveCount=1)
            private_json(journal_path, journal)
            for name, content in (("stdout", ""),
                                  ("stderr", "DEPLOY_DENY:final_dump_field:worker:logs\n"),
                                  ("exit", "2\n")):
                path = fixture.deploy.transaction / (
                    f"fixed-current-finalize-continuation-attempt-02.{name}.private.txt")
                path.write_text(content); path.chmod(0o600)
            second_request = fixture.output
            fixture.driver.write_text(fixture.driver.read_text() +
                                      "\n# corrected post-save dump parser\n")
            subprocess.run(["git", "-C", str(fixture.repo), "add",
                            "scripts/converta-deploy.py"], check=True)
            subprocess.run(["git", "-C", str(fixture.repo),
                            "-c", "user.name=Fixture", "-c",
                            "user.email=fixture@example.invalid", "commit", "-qm",
                            "ordinal-03-control"], check=True)
            cache03 = fixture.custody / "cache-03.private.json"
            fixture.output = fixture.custody / "ordinal-03.private.json"
            fixture.value = dict(base, transactionJournalSha256=digest(journal_path),
                                 driverSha256=digest(fixture.driver),
                                 priorRequest=str(second_request),
                                 priorRequestSha256=digest(second_request),
                                 cacheManifestOutput=str(cache03),
                                 finalizeRequestOutput=str(fixture.output))
            private_json(fixture.input, fixture.value)
            journal_before = journal_path.read_bytes()
            dump_before = fixture.deploy.dump.read_bytes()
            save_before = fixture.deploy.host.save_calls
            result03 = fixture.run()
            self.assertEqual(result03.returncode, 0, result03.stderr)
            produced03 = json.loads(fixture.output.read_text())
            self.assertEqual(produced03["action"], "finalize_continuation")
            self.assertEqual(produced03["attemptOrdinal"], 3)
            self.assertEqual(produced03["recovery"]["priorRequestSha256"],
                             digest(second_request))
            self.assertEqual(journal_path.read_bytes(), journal_before)
            self.assertEqual(fixture.deploy.dump.read_bytes(), dump_before)
            self.assertEqual(fixture.deploy.host.save_calls, save_before)
            retirement = fixture.deploy.retirement
            assert retirement is not None
            with patch.multiple(
                continuation,
                ED74_RUNTIME_CACHE_RELEASE=fixture.deploy.candidate,
                ED74_RUNTIME_CACHE_TARGET=fixture.deploy.target,
                ED74_RUNTIME_CACHE_TRANSACTION=fixture.deploy.transaction,
                ED74_RUNTIME_CACHE_INTENT_SHA256=retirement.intent_sha256,
            ):
                self.assertEqual(continuation.load_request(
                    fixture.output, digest(fixture.output)), produced03)
            attempt02_stderr = fixture.deploy.transaction / (
                "fixed-current-finalize-continuation-attempt-02.stderr.private.txt")
            attempt02_stderr.write_text("DEPLOY_DENY:final_dump_field:api:logs\n")
            attempt02_stderr.chmod(0o600)
            loaded_input = producer.load_request(fixture.input, digest(fixture.input))
            with patch.object(producer, "META_DBFIRST_RELEASE", fixture.deploy.candidate):
                _, meta03 = producer.derive_failed_finalize_continuation(loaded_input)
                self.assertEqual(meta03["attemptOrdinal"], 3)
                attempt02_stderr.write_text("DEPLOY_DENY:unrelated_failure\n")
                attempt02_stderr.chmod(0o600)
                with self.assertRaisesRegex(
                        producer.Denied, "continuation_prior_failure_evidence"):
                    producer.derive_failed_finalize_continuation(loaded_input)
            self.assertEqual(fixture.run().returncode, 2)
            self.assertEqual(journal_path.read_bytes(), journal_before)
        finally:
            fixture.close()

    def test_denies_authority_drift_cross_transaction_arbitrary_argv_and_replay(self) -> None:
        variants = ("sha", "path", "identity", "journal", "scope", "cross", "argv")
        for variant in variants:
            with self.subTest(variant=variant):
                fixture = ProducerFixture(self)
                try:
                    if variant == "sha":
                        fixture.value["acceptanceSha256"] = "0" * 64
                    elif variant == "path":
                        fixture.value["transactionJournal"] = str(
                            fixture.custody / "missing.private.json")
                    elif variant == "identity":
                        fixture.driver.chmod(0o644)
                    elif variant == "journal":
                        journal_path = fixture.deploy.transaction / "transaction.v1.private.json"
                        journal = json.loads(journal_path.read_text()); journal["state"] = "FAILED"
                        private_json(journal_path, journal)
                        fixture.value["transactionJournalSha256"] = digest(journal_path)
                    elif variant == "scope":
                        journal_path = fixture.deploy.transaction / "transaction.v1.private.json"
                        journal = json.loads(journal_path.read_text())
                        journal["binding"]["components"] = ["frontend"]
                        private_json(journal_path, journal)
                        fixture.value["transactionJournalSha256"] = digest(journal_path)
                    elif variant == "cross":
                        other = fixture.base / "other-transaction"; other.mkdir(mode=0o700)
                        copied = other / "transaction.v1.private.json"
                        copied.write_bytes((fixture.deploy.transaction /
                                            "transaction.v1.private.json").read_bytes())
                        copied.chmod(0o600)
                        fixture.value["transactionRoot"] = str(other)
                        fixture.value["transactionJournal"] = str(copied)
                        fixture.value["transactionJournalSha256"] = digest(copied)
                        fixture.value["acceptance"] = str(other / "acceptance.private.txt")
                    else:
                        fixture.value["finalizeArgv"] = ["/bin/true"]
                    private_json(fixture.input, fixture.value)
                    result = fixture.run()
                    self.assertEqual(result.returncode, 2)
                    self.assertFalse(fixture.output.exists())
                finally:
                    fixture.close()

        fixture = ProducerFixture(self)
        try:
            first = fixture.run(); second = fixture.run()
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertEqual(second.returncode, 2)
            self.assertIn("finalize_request_output", second.stderr)
        finally:
            fixture.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
