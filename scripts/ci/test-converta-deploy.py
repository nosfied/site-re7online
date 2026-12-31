#!/usr/bin/env python3
"""Behavioral regression suite for the fixed-current API/frontend driver."""

from __future__ import annotations

import dataclasses
import fcntl
import hashlib
import importlib.util
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("converta_deploy", ROOT / "scripts/converta-deploy.py")
assert SPEC and SPEC.loader
deploy = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = deploy
SPEC.loader.exec_module(deploy)

PM2_CONTROL_SPEC = importlib.util.spec_from_file_location(
    "pm2_definition_control_runtime_logs", ROOT / "scripts/pm2-definition-control.py")
assert PM2_CONTROL_SPEC and PM2_CONTROL_SPEC.loader
pm2_control = importlib.util.module_from_spec(PM2_CONTROL_SPEC)
PM2_CONTROL_SPEC.loader.exec_module(pm2_control)

MATERIALIZER_SPEC = importlib.util.spec_from_file_location(
    "pm2_binding_materialize_integration", ROOT / "scripts/pm2-binding-materialize.py")
assert MATERIALIZER_SPEC and MATERIALIZER_SPEC.loader
materializer = importlib.util.module_from_spec(MATERIALIZER_SPEC)
MATERIALIZER_SPEC.loader.exec_module(materializer)

RETIREMENT_SPEC = importlib.util.spec_from_file_location(
    "generation_retirement_lock_consumer", ROOT / "scripts/generation-retirement.py")
assert RETIREMENT_SPEC and RETIREMENT_SPEC.loader
retirement = importlib.util.module_from_spec(RETIREMENT_SPEC)
RETIREMENT_SPEC.loader.exec_module(retirement)

CAPACITY_SPEC = importlib.util.spec_from_file_location(
    "capacity_recovery_lock_consumer", ROOT / "scripts/capacity-recovery.py")
assert CAPACITY_SPEC and CAPACITY_SPEC.loader
capacity = importlib.util.module_from_spec(CAPACITY_SPEC)
CAPACITY_SPEC.loader.exec_module(capacity)

CONTINUATION_SPEC = importlib.util.spec_from_file_location(
    "fixed_current_runtime_cache_continuation",
    ROOT / "scripts/fixed-current-finalization-continuation.py")
assert CONTINUATION_SPEC and CONTINUATION_SPEC.loader
continuation = importlib.util.module_from_spec(CONTINUATION_SPEC)
CONTINUATION_SPEC.loader.exec_module(continuation)

GENERATION_TEST_SPEC = importlib.util.spec_from_file_location(
    "generation_retirement_fixture",
    ROOT / "scripts/ci/test-generation-retirement.py")
assert GENERATION_TEST_SPEC and GENERATION_TEST_SPEC.loader
generation_fixture = importlib.util.module_from_spec(GENERATION_TEST_SPEC)
GENERATION_TEST_SPEC.loader.exec_module(generation_fixture)

PERSISTENCE_GATE_SPEC = importlib.util.spec_from_file_location(
    "durable_persistence_gate_succession_fixture",
    ROOT / "scripts/durable-runtime-persistence-gate.py")
assert PERSISTENCE_GATE_SPEC and PERSISTENCE_GATE_SPEC.loader
persistence_gate = importlib.util.module_from_spec(PERSISTENCE_GATE_SPEC)
PERSISTENCE_GATE_SPEC.loader.exec_module(persistence_gate)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def put(path: Path, value: Any, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n")
    path.chmod(mode)


def release_index(root: Path) -> dict[str, Any]:
    entries: list[dict[str, Any]] = []
    runtime_names = tuple(name for name in deploy.RUNTIME_DIR.values() if (root / name).is_dir())
    for runtime_name in runtime_names:
        runtime = root / runtime_name
        for path in (runtime, *sorted(runtime.rglob("*"))):
            info = path.lstat()
            item: dict[str, Any] = {
                "path": path.relative_to(root).as_posix(),
                "mode": stat.S_IMODE(info.st_mode),
            }
            if path.is_symlink():
                item.update(type="symlink", target=os.readlink(path))
            elif path.is_dir():
                item["type"] = "directory"
            else:
                item.update(type="file", size=info.st_size, sha256=sha(path))
            entries.append(item)
    return {"schemaVersion": 1, "scope": list(runtime_names), "entries": entries}


class FakeHost(deploy.Host):
    def __init__(self, control_plane: str, node: Path):
        self.control_plane = control_plane
        self.node = node.resolve()
        self.rows: dict[str, dict[str, Any]] = {}
        self.process_cwds: dict[int, Path] = {}
        self.events: list[str] = []
        self.dump: Path | None = None
        self.next_pid = 100
        self.wait_fail: str | None = None
        self.wait_samples = 3
        self.restart_drift: tuple[str, str] | None = None
        self.worker_drift = False
        self.worker_candidate_start_fail = False
        self.worker_candidate_disappears_after_start = False
        self.save_calls = 0
        self.retirement_calls = 0
        self.retirement_pass_fds: tuple[int, ...] = ()
        self.retirement_environment: dict[str, str] | None = None
        self.retirement_command: list[str] = []
        self.committed_driver: str | None = None
        self.historical_driver_commit: str | None = None
        self.historical_driver_blob: str | None = None
        self.cutover_publications: list[tuple[Path, bytes]] = []
        self.cutover_sealer: Any = None
        self.cutover_seal_result: dict[str, Any] | None = None
        self.cutover_result: dict[str, Any] | None = None
        self.cutover_fail = False
        self.cutover_fail_after_publications = False
        self.cutover_omit_aggregate = False
        self.cutover_divergent_aggregate = False
        self.cutover_replace_existing_destination = False
        self.lingering_processes: set[int] = set()

    def run(self, command: list[str], *, timeout: float = 40,
            pass_fds: tuple[int, ...] = (),
            env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        if command[:4] == ["git", "-C", str(ROOT), "rev-parse"]:
            return subprocess.CompletedProcess(command, 0, self.control_plane + "\n", "")
        if command[:4] == ["git", "-C", str(ROOT), "status"]:
            return subprocess.CompletedProcess(command, 0, "", "")
        if (command[:4] == ["git", "-C", str(ROOT), "ls-files"] and
                command[-1:] == ["scripts/converta-deploy.py"]):
            return subprocess.CompletedProcess(command, 0, "scripts/converta-deploy.py\n", "")
        if (command[:4] == ["git", "-C", str(ROOT), "show"] and
                command[-1].endswith(":scripts/converta-deploy.py")):
            historical_ref = (
                f"{self.historical_driver_commit}:scripts/converta-deploy.py"
                if self.historical_driver_commit is not None else None
            )
            source = (
                self.historical_driver_blob
                if historical_ref == command[-1] and self.historical_driver_blob is not None
                else self.committed_driver if self.committed_driver is not None
                else (ROOT / "scripts/converta-deploy.py").read_text()
            )
            return subprocess.CompletedProcess(command, 0, source, "")
        if (len(command) >= 7 and command[1:3] == ["--input-type=module", "--eval"]):
            return subprocess.CompletedProcess(command, 0, command[-1] + "\n", "")
        if len(command) == 5 and Path(command[1]).name == "readStateReconciliationBatch.js":
            action = command[2]
            self.events.append(f"CUTOVER:{action.upper()}")
            if self.cutover_fail:
                return subprocess.CompletedProcess(command, 2, "", "injected reconciliation failure\n")
            if action == "seal":
                if self.cutover_sealer is not None:
                    self.cutover_seal_result, self.cutover_publications = self.cutover_sealer(
                        Path(command[3]))
                    self.cutover_result = {
                        "state": "VERIFIED",
                        "receiptSha256": hashlib.sha256(
                            self.cutover_publications[-1][1]).hexdigest(),
                        "entryCount": self.cutover_seal_result["entryCount"],
                    }
                    seal_publications = self.cutover_publications[:-3]
                    if self.cutover_omit_aggregate:
                        self.cutover_publications = self.cutover_publications[:-1]
                    elif self.cutover_divergent_aggregate:
                        path, _ = self.cutover_publications[-1]
                        self.cutover_publications[-1] = (path, b"{}\n")
                else:
                    seal_publications = self.cutover_publications[:4]
                for path, payload in seal_publications:
                    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                    if not path.exists():
                        path.write_bytes(payload); path.chmod(0o600)
                return subprocess.CompletedProcess(
                    command, 0, json.dumps(self.cutover_seal_result) + "\n", "")
            if action != "reconcile":
                raise AssertionError(f"unexpected cutover action: {action}")
            if self.cutover_fail_after_publications:
                for path, payload in self.cutover_publications[-3:-1]:
                    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                    if not path.exists():
                        path.write_bytes(payload); path.chmod(0o600)
                return subprocess.CompletedProcess(
                    command, 2, "", "injected reconciliation failure after partial publication\n")
            for index, (path, payload) in enumerate(self.cutover_publications[-3:]):
                path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                if (not path.exists() or
                        (index == 0 and self.cutover_replace_existing_destination)):
                    path.write_bytes(payload); path.chmod(0o600)
            return subprocess.CompletedProcess(
                command, 0, json.dumps(self.cutover_result) + "\n", "")
        if command[-1:] == ["--version"]:
            return subprocess.CompletedProcess(command, 0, "6.0.14\n", "")
        if (len(command) > 2 and Path(command[1]).name == "pm2-definition-control.py" and
                command[2] == "validate-pair"):
            return subprocess.run(command, check=False, capture_output=True, text=True, timeout=timeout)
        if len(command) > 3 and command[2] == "execute" and "--intent" in command:
            self.retirement_calls += 1
            self.retirement_pass_fds = pass_fds
            self.retirement_environment = env
            self.retirement_command = list(command)
            receipt_root = Path(command[command.index("--receipt-root") + 1])
            receipt_root.mkdir(mode=0o700)
            intent_path = Path(command[command.index("--intent") + 1])
            intent = json.loads(intent_path.read_text())
            commands = intent.get("commands", [])
            journal = receipt_root / "execution-journal.private.jsonl"
            events: list[dict[str, Any]] = []
            for item in commands:
                events.extend((
                    {"event": "ATTEMPT", "ordinal": item["ordinal"],
                     "path": item["path"], "argv": item["argv"]},
                    {"event": "RESULT", "ordinal": item["ordinal"], "exitCode": 0},
                    {"event": "VERIFIED", "ordinal": item["ordinal"], "absent": True},
                ))
            journal.write_text("".join(json.dumps(event, sort_keys=True,
                                                   separators=(",", ":")) + "\n"
                                       for event in events))
            journal.chmod(0o600)
            receipt = receipt_root / "execution-receipt.private.json"
            intent_sha = command[command.index("--intent-sha256") + 1]
            put(receipt, {"state": "DEPLOYED_SANITIZED", "intentSha256": intent_sha,
                          "commandLogSha256": sha(journal),
                          "attemptedCommands": len(commands),
                          "completedCommands": len(commands),
                          "removedPaths": [item["path"] for item in commands]})
            review = Path(command[command.index("--review-output") + 1])
            put(review, {"schemaVersion": 2, "state": "SANITIZED",
                         "evidenceSha256": sha(receipt)})
            return subprocess.CompletedProcess(command, 0, json.dumps({
                "result": "DEPLOYED_SANITIZED", "receiptSha256": sha(receipt),
            }) + "\n", "")
        return subprocess.CompletedProcess(command, 0, "", "")

    def get(self, url: str, timeout: float = 10) -> int:
        self.events.append("GET:" + url)
        return 200

    def api_health(self, url: str, timeout: float = 10) -> tuple[int, str, dict[str, Any]]:
        self.events.append("HEALTH:" + url)
        return 200, "application/json", {"ok": True, "db": "ok"}

    def pm2_rows(self, pm2: Path) -> list[dict[str, Any]]:
        return list(self.rows.values())

    def pm2_mutate(self, pm2: Path, args: list[str]) -> None:
        self.events.append("PM2:" + " ".join(args))
        if args == ["save"]:
            assert self.dump is not None
            self.save_calls += 1
            put(self.dump, list(self.rows.values()))
            self.events.append("DUMP:SAVED")
            return
        if len(args) == 2 and args[0] == "stop":
            row = self.rows[args[1]]
            old_pid = row["pid"]
            self.process_cwds.pop(old_pid, None)
            row["pid"] = 0
            row["pm2_env"]["status"] = "stopped"
            return
        if len(args) == 2 and args[0] == "delete":
            row = self.rows.pop(args[1])
            self.process_cwds.pop(row["pid"], None)
            return
        if len(args) == 4 and args[0] == "start" and args[2] == "--only":
            definition = json.loads(Path(args[1]).read_text())["apps"][0]
            name = args[3]
            candidate_worker = (name == deploy.PROCESS_NAMES["worker"] and
                                "worker-candidate" in Path(args[1]).name)
            if candidate_worker and self.worker_candidate_start_fail:
                raise deploy.Denied("injected:worker_candidate_start")
            self.next_pid += 1
            env = {
                "status": "online", "pm_cwd": definition["cwd"],
                "pm_exec_path": definition["script"],
                "exec_interpreter": definition["interpreter"], "args": definition["args"],
                "node_args": definition["node_args"], "exec_mode": definition["exec_mode"],
                "instances": definition["instances"], "namespace": definition["namespace"],
                # PM2 6.0.14 jlist exposes the effective runtime paths and pm_id;
                # it does not reproduce the canonical definition fields here.
                "pm_id": 3,
                "pm_out_log_path": pm2_control.expected_pm2_log_path(
                    definition["out_file"], definition.get("merge_logs", False), 3),
                "pm_err_log_path": pm2_control.expected_pm2_log_path(
                    definition["error_file"], definition.get("merge_logs", False), 3),
                "restart_time": 0,
                **definition["env"],
            }
            self.rows[name] = {"name": name, "pid": self.next_pid, "pm2_env": env}
            self.process_cwds[self.next_pid] = Path(definition["cwd"]).resolve()
            if candidate_worker and self.worker_candidate_disappears_after_start:
                self.rows.pop(name)
                self.process_cwds.pop(self.next_pid, None)
            return
        if len(args) != 2 or args[0] != "restart":
            raise AssertionError(f"unexpected PM2 mutation: {args}")
        name = args[1]
        row = self.rows[name]
        old_pid = row["pid"]
        self.next_pid += 1
        row["pid"] = self.next_pid
        row["pm2_env"]["status"] = "online"
        row["pm2_env"]["restart_time"] += 1
        self.process_cwds.pop(old_pid, None)
        stable = Path(row["pm2_env"]["pm_cwd"])
        self.process_cwds[self.next_pid] = stable.resolve()
        if self.restart_drift and self.restart_drift[0] == name:
            field = self.restart_drift[1]
            if field == "env":
                row["pm2_env"]["NODE_ENV"] = "drift"
            elif field == "cwd":
                row["pm2_env"]["pm_cwd"] = str(stable.parent)
            elif field == "script":
                row["pm2_env"]["pm_exec_path"] = str(stable / "unexpected.js")
            else:
                row["pm2_env"][field] = ["drift"]
        if self.worker_drift:
            worker = self.rows[deploy.PROCESS_NAMES["worker"]]
            worker["pm2_env"]["restart_time"] += 1

    def process_cwd(self, pid: int) -> Path:
        return self.process_cwds[pid]

    def process_exe(self, pid: int) -> Path:
        return self.node

    def process_identity_absent(self, pid: int, start_ticks: int) -> bool:
        return pid not in self.process_cwds and pid not in self.lingering_processes

    def process_references(self, roots: list[Path]) -> list[dict[str, Any]]:
        return ([{"pid": pid, "kind": "cwd", "path": str(roots[0])}]
                if (pid := next(iter(self.lingering_processes), None)) is not None else [])

    def control_evidence(self, root: Path, args: list[str], *, report: Path,
                         stdout: Path, stderr: Path) -> dict[str, Any]:
        if args[0] == "wait-worker-readiness":
            component = "worker"
            source = json.loads(Path(args[args.index("--source-artifact") + 1]).read_text())
            release_id = source["releaseIdentity"]["releaseId"]
        else:
            assert args[0] == "wait-existing-readiness"
            component = args[args.index("--component") + 1]
            release_id = args[args.index("--release-id") + 1]
        phase = report.name.removesuffix(".report.private.json")
        self.events.append(f"WAIT:{phase}:{component}:{release_id}")
        row = self.rows[deploy.PROCESS_NAMES[component]]
        samples = [{"ordinal": number + 1, "result": "stable"}
                   for number in range(self.wait_samples)]
        if self.wait_fail == component and phase.startswith("activate-"):
            value = {"result": "READINESS_DENY", "component": component,
                     "reason": (f"READINESS_TIMEOUT:{component}" if component == "worker" else
                                f"READINESS_TIMEOUT:{component}:{deploy.PORT[component]}"),
                     "sampleCount": len(samples), "samples": samples}
            put(report, value)
            deploy.atomic_private_bytes(stdout, b"")
            deploy.atomic_private_bytes(stderr, value["reason"].encode() + b"\n")
            raise deploy.Denied(value["reason"])
        value = {"result": "READINESS_PASS", "component": component,
                 "pid": row["pid"], "startTicks": row["pid"] * 100,
                 "restartCount": row["pm2_env"]["restart_time"],
                 "stableSamples": 3, "sampleCount": len(samples), "samples": samples,
                 "socketOwnerRelation": "DIRECT", "releaseId": release_id}
        if component == "worker":
            value.update(processCardinality=1, duplicateWorkerPrevented=True)
        if getattr(self, "readiness_omit_restart_count", False):
            value.pop("restartCount")
        put(report, value)
        deploy.atomic_private_bytes(stdout, (json.dumps(value) + "\n").encode())
        deploy.atomic_private_bytes(stderr, b"")
        return value


class FixtureDriver(deploy.Driver):
    failpoints: set[str]

    def _ticks(self, pid: int) -> int:
        return pid * 100

    def _failpoint(self, name: str) -> None:
        if name in self.failpoints:
            self.failpoints.remove(name)
            raise deploy.Denied(f"injected:{name}")


class DeployFixture(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.base = Path(self.temporary.name)
        self.releases = self.base / "releases"
        self.current = self.base / "current"
        self.current.mkdir()
        self.transaction = self.base / "transaction"
        self.candidate = "immutable-candidate"
        self.rollback = "immutable-rollback"
        self.target = "a" * 40
        self.control_plane = "b" * 40
        self.node = self.base / "node"
        self.node.write_text("node\n"); self.node.chmod(0o755)
        self.pm2 = self.base / "pm2"
        self.pm2.write_text("pm2\n"); self.pm2.chmod(0o755)
        self.dump = self.base / "dump.pm2"
        self.lock = self.base / "deploy.lock"
        self.stable = {component: self.current / component for component in deploy.COMPONENTS}
        self._release(self.rollback, "rollback-build", "c" * 40)
        self._release(self.candidate, "candidate-build", self.target)
        for component in deploy.COMPONENTS:
            os.symlink(self.releases / self.rollback / deploy.RUNTIME_DIR[component], self.stable[component])
        self.worker = self.base / "worker"
        self.worker.mkdir()
        (self.worker / "index.js").write_text("worker\n")
        self.host = FakeHost(self.control_plane, self.node)
        self.host.dump = self.dump
        self.host.rows = {
            deploy.PROCESS_NAMES["api"]: self._row("api", 11),
            deploy.PROCESS_NAMES["frontend"]: self._row("frontend", 12),
            deploy.PROCESS_NAMES["worker"]: self._row("worker", 13),
        }
        self.host.process_cwds = {
            row["pid"]: Path(row["pm2_env"]["pm_cwd"]).resolve()
            for row in self.host.rows.values()
        }
        put(self.dump, list(self.host.rows.values()))
        self.runtime_manifest = self.base / "runtime-manifest.private.json"
        rollback_root = self.releases / self.rollback
        rollback_common = {
            "releaseId": self.rollback,
            "manifestSha256": sha(rollback_root / "manifest.json"),
            "indexSha256": sha(rollback_root / "index.sha256"),
        }
        put(self.runtime_manifest, {
            "schemaVersion": 1,
            "mode": "fixed-current-existing-pm2",
            "controlPlaneSha": self.control_plane,
            "pm2Version": "6.0.14",
            "environmentAllowlistSha256": sha(ROOT / "scripts/pm2-definition-env-allowlist.v1.json"),
            "processes": deploy.PROCESS_NAMES,
            "rollbackReleases": {
                "api": {**rollback_common,
                        "entrySha256": sha(rollback_root / "api-runtime/dist/index.js")},
                "frontend": {**rollback_common,
                             "entrySha256": sha(rollback_root / "frontend-runtime/node_modules/next/dist/bin/next"),
                             "buildId": "rollback-build"},
            },
        })
        retirement_paths: dict[str, Path] = {}
        for name in ("tool", "intent", "authorization", "operational", "policy"):
            path = self.base / f"{name}.private.json"
            put(path, {"name": name}, 0o644 if name == "policy" else 0o600)
            retirement_paths[name] = path
        self.generation_contract = self.base / "generation-artifacts.private.json"
        put(self.generation_contract, {
            "schemaVersion": 1, "generationId": self.candidate,
            "releaseId": self.candidate, "targetCommit": self.target, "state": "COMPLETE",
            "writerLockPath": str(self.base / ".generation-build.lock"),
            "classes": ["PRIVATE_DATA_NEVER_RETIRE"], "artifacts": [],
            "privateDataPolicy": "PRIVATE_DATA_NEVER_RETIRE",
            "privateDataOverlay": {
                "path": "api-runtime/.data", "classification": "PRIVATE_DATA_NEVER_RETIRE",
                "state": "ACTIVE_DEPENDENCY", "retirableOn": "NEVER_AUTOMATIC",
            },
        })
        put(retirement_paths["intent"], {"contractSha256": sha(self.generation_contract)})
        put(retirement_paths["operational"], {
            "observations": {
                "currentLinks": [{"path": str(path), "target": str(path.resolve())}
                                 for path in self.stable.values()],
                "pm2": {"fingerprintSha256": FixtureDriver._retirement_pm2_fingerprint(
                    list(self.host.rows.values()))},
                "dump": {"path": str(self.dump), "sha256": sha(self.dump)},
                "releaseGraph": {"path": str(self.dump), "sha256": sha(self.dump)},
            },
            "activeReleases": [self.rollback], "rollbackReleases": [self.rollback],
            "immediateRollbackReleases": {
                "api": self.rollback, "frontend": self.rollback,
            },
            "transitiveReturnReleases": [], "candidateReleases": [self.candidate],
            "installedVerifiedReleases": [self.candidate], "supersededCandidates": [],
        })
        self.retirement = deploy.RetirementBinding(
            retirement_paths["tool"], sha(retirement_paths["tool"]),
            retirement_paths["intent"], sha(retirement_paths["intent"]),
            retirement_paths["authorization"], sha(retirement_paths["authorization"]),
            retirement_paths["operational"], sha(retirement_paths["operational"]),
            retirement_paths["policy"], sha(retirement_paths["policy"]),
            self.base / "retirement-receipt", self.base / "generation-review.private.json", self.lock,
        )
        self.inputs = deploy.Inputs(
            self.candidate, self.target, self.control_plane, deploy.COMPONENTS,
            self.runtime_manifest, self.transaction, sha(self.runtime_manifest), self.retirement,
        )
        self.driver = self._driver()

    def tearDown(self) -> None:
        try:
            os.close(deploy.EXTERNAL_LOCK_FD)
        except OSError:
            pass
        self.temporary.cleanup()

    def _driver(self, repo: Path = ROOT) -> FixtureDriver:
        driver = FixtureDriver(
            self.inputs, host=self.host, repo=repo, releases=self.releases,
            stable=self.stable, lock=self.lock, dump=self.dump, pm2=self.pm2,
            clock=lambda: 1234567890.0,
        )
        driver.failpoints = set()
        return driver

    def _consumed_driver(self) -> Any:
        source_repo = self.base / "control-source"
        source_repo.mkdir()
        subprocess.run(["git", "-C", str(source_repo), "init", "-q"], check=True)
        subprocess.run(["git", "-C", str(source_repo), "config", "user.email",
                        "fixture@example.test"], check=True)
        subprocess.run(["git", "-C", str(source_repo), "config", "user.name",
                        "Fixture"], check=True)
        scripts = source_repo / "scripts"; scripts.mkdir()
        control_names = (
            "converta-deploy.py", "durable_persistence_enforcement.py",
            "durable-runtime-persistence-gate.py",
            "fixed-current-acceptance-materialize.py",
            "fixed-current-finalization-continuation.py",
            "fixed-current-finalize-request-materialize.py",
            "pm2-definition-control.py", "pm2-definition-env-allowlist.v1.json",
        )
        for name in control_names:
            shutil.copy2(ROOT / "scripts" / name, scripts / name)
        subprocess.run(["git", "-C", str(source_repo), "add", "scripts"], check=True)
        subprocess.run(["git", "-C", str(source_repo), "commit", "-qm", "control"],
                       check=True)
        commit = subprocess.check_output(
            ["git", "-C", str(source_repo), "rev-parse", "HEAD"], text=True).strip()
        tree = subprocess.check_output(
            ["git", "-C", str(source_repo), "rev-parse", "HEAD^{tree}"],
            text=True).strip()
        self.control_plane = commit
        self.host.control_plane = commit
        manifest = json.loads(self.runtime_manifest.read_text())
        manifest["controlPlaneSha"] = commit
        put(self.runtime_manifest, manifest)
        self.inputs = dataclasses.replace(
            self.inputs, control_plane=commit,
            runtime_manifest_sha256=sha(self.runtime_manifest))

        worktree, materialized = self.materialize_fixture_control(
            source_repo, commit, tree, "deploy-control")
        custody = self.base / "consumed-control"
        self.consume_fixture_control(source_repo, commit, worktree, materialized,
                                     control_names, custody)
        tool = ROOT / "scripts/deploy-control-worktree-materialize.py"
        environment = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        consumed_authority = custody / "consumed-control-plane-authority.private.json"
        execution = custody / "consumed-control-plane-execution.private.json"
        subprocess.run([
            sys.executable, "-B", str(tool), "bind-driver-execution",
            "--consumed-authority", str(consumed_authority),
            "--consumed-authority-sha256", sha(consumed_authority),
            "--runtime-manifest", str(self.runtime_manifest),
            "--runtime-manifest-sha256", sha(self.runtime_manifest),
            "--transaction-root", str(self.transaction), "--output", str(execution)],
            check=True, capture_output=True, text=True, env=environment)

        driver_path = custody / "scripts/converta-deploy.py"
        spec = importlib.util.spec_from_file_location(
            "consumed_preflight_driver_" + commit[:12], driver_path)
        assert spec and spec.loader
        consumed_module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = consumed_module
        spec.loader.exec_module(consumed_module)
        consumed_inputs = consumed_module.Inputs(
            release=self.inputs.release, target=self.inputs.target,
            control_plane=commit, components=self.inputs.components,
            runtime_manifest=self.runtime_manifest, transaction_root=self.transaction,
            runtime_manifest_sha256=sha(self.runtime_manifest), retirement=self.retirement,
            consumed_control_plane_execution=
                consumed_module.ConsumedControlPlaneExecutionBinding(execution, sha(execution)),
            control_plane_tree=tree)
        class ConsumedFixtureDriver(consumed_module.Driver):
            failpoints: set[str]
            def _ticks(inner_self, pid: int) -> int:
                return pid * 100
            def _failpoint(inner_self, name: str) -> None:
                if name in inner_self.failpoints:
                    inner_self.failpoints.remove(name)
                    raise consumed_module.Denied(f"injected:{name}")
        result = ConsumedFixtureDriver(
            consumed_inputs, host=self.host, releases=self.releases,
            stable=self.stable, lock=self.lock, dump=self.dump, pm2=self.pm2,
            clock=lambda: 1234567890.0)
        result.failpoints = set()
        return result

    def materialize_fixture_control(self, source_repo, commit, tree, label):
        controls_root = self.base / label; controls_root.mkdir()
        worktree = controls_root / commit[:12]
        contract = controls_root / "control-contract.private.json"
        authority = hashlib.sha256((commit + "\n").encode()).hexdigest()
        equivalence = hashlib.sha256((json.dumps({
            "commit": commit, "repository": str(source_repo), "tree": tree},
            sort_keys=True, separators=(",", ":")) + "\n").encode()).hexdigest()
        put(contract, {"schemaVersion": 1, "generationId": "control-" + commit[:12],
            "reservationRoot": str(controls_root), "preparationArtifacts": [{
                "path": str(worktree), "scope": "deploy-control:" + commit,
                "owner": "fixture", "budgetBytes": 16 * 1024 * 1024,
                "budgetInodes": 1000, "protection": "DERIVED_WITH_AUTHORITY",
                "authority": {"path": str(source_repo), "sha256": authority},
                "terminalDisposition": "SANITIZE_AFTER_USE",
                "equivalenceSha256": equivalence,
                "operation": {"name": "materialize-deploy-control-worktree",
                              "kind": "git-worktree", "artifactIndex": 0,
                              "predictedBytes": 16 * 1024 * 1024,
                              "predictedInodes": 1000}}]})
        tool = ROOT / "scripts/deploy-control-worktree-materialize.py"
        environment = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        materialized_run = subprocess.run([
            sys.executable, "-B", str(tool), "materialize",
            "--repository", str(source_repo), "--destination", str(worktree),
            "--commit", commit, "--contract", str(contract),
            "--contract-sha256", sha(contract)], check=True, capture_output=True,
            text=True, env=environment)
        materialized = json.loads(materialized_run.stdout)
        return worktree, materialized

    def consume_fixture_control(self, source_repo, commit, worktree, materialized,
                                control_names, custody, *, bind_driver=True):
        tool = ROOT / "scripts/deploy-control-worktree-materialize.py"
        environment = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        lifecycle_path = Path(materialized["lifecyclePath"])
        materialization = lifecycle_path.parent / "materialization-receipt.private.json"
        custody.mkdir(mode=0o700)
        consume_request = custody.parent / f"{custody.name}-request.private.json"
        control_entries = [{"source": "scripts/" + name,
                            "destination": "scripts/" + name,
                            "sha256": sha(source_repo / "scripts" / name)}
                           for name in control_names]
        request = {
            "schemaVersion": 3 if bind_driver else 1,
            "kind": "DEPLOY_CONTROL_MATERIALIZE_CONTROLS",
            "operationId": "control-" + commit[:12], "controlPath": str(worktree),
            "controlCommit": commit,
            "materializationReceiptSha256": sha(materialization),
            "outputRoot": str(custody), "controls": control_entries,
        }
        if bind_driver:
            request.update(derivedCopies=[], driverExecution={
                "source": "scripts/converta-deploy.py",
                "destination": "scripts/converta-deploy.py",
                "authorityDestination": "consumed-control-plane-authority.private.json"})
        put(consume_request, request)
        consumed = subprocess.run([
            sys.executable, "-B", str(tool), "consume",
            "--lifecycle", str(lifecycle_path), "--lifecycle-sha256", sha(lifecycle_path),
            "--materialization-receipt", str(materialization),
            "--materialization-receipt-sha256", sha(materialization),
            "--request", str(consume_request), "--request-sha256", sha(consume_request),
            "--owner", "fixture", "--reason", "preflight fixture"],
            check=True, capture_output=True, text=True, env=environment)
        result = json.loads(consumed.stdout)
        self.assertEqual(result["state"], "SANITIZED")
        self.assertFalse(worktree.exists())
        registrations = subprocess.check_output(
            ["git", "-C", str(source_repo), "worktree", "list", "--porcelain"], text=True)
        self.assertNotIn(f"worktree {worktree}\n", registrations)
        for entry in control_entries:
            self.assertEqual(sha(custody / entry["destination"]), entry["sha256"])
        terminal = custody / "deploy-control-terminal-receipt.private.json"
        self.assertEqual(sha(terminal), result["terminalReceiptSha256"])
        self.assertEqual(json.loads(terminal.read_text())["outcome"], "TERMINAL_SUCCESS")
        lifecycle = json.loads(lifecycle_path.read_text())
        self.assertEqual((lifecycle["state"], lifecycle["event"]),
                         ("SANITIZED", "CLOSURE_RECORDED"))
        return result

    def enable_durable_persistence(self, *, root_present: bool = True,
                                   dependencies: list[str] | None = None,
                                   invalid_receipt: bool = False) -> Path:
        root = self.base / "durable-read-state"
        if root_present:
            root.mkdir(mode=0o700); root.chmod(0o700)
        request = self.base / "durable-persistence.private.json"
        reconciliation = {"required": False, "state": "NOT_REQUIRED", "receipt": None,
                          "receiptSha256": None, "operationId": None, "tenantId": None,
                          "scope": None, "destinationPath": None}
        if invalid_receipt:
            reconciliation = {"required": True, "state": "VERIFIED",
                              "receipt": str(self.base / "missing-receipt.private.json"),
                              "receiptSha256": "0" * 64, "operationId": "op",
                              "tenantId": "tenant-a", "scope": {"type": "shared"},
                              "destinationPath": str(root / "tenant-a/shared.json")}
        put(request, {
            "schemaVersion": 2, "kind": "CONVERTA_DURABLE_RUNTIME_PERSISTENCE_GATE_V2",
            "requiredPhases": ["qualification", "admission", "preflight", "activation",
                               "acceptance", "finalize", "retirement"],
            "surface": "INBOX_READ_STATE_V1",
            "persistentRoot": {"path": str(root), "ownerUid": os.geteuid(),
                               "groupGid": os.getegid(), "mode": "0700"},
            "releaseRoots": [{"role": "candidate", "path": str(self.releases / self.candidate)},
                             {"role": "rollback", "path": str(self.releases / self.rollback)}],
            "reconciliation": reconciliation,
            "unreconciledReleaseDependencies": dependencies or [],
        })
        manifest = json.loads(self.runtime_manifest.read_text())
        manifest["schemaVersion"] = 4
        manifest["durablePersistence"] = {"request": str(request), "requestSha256": sha(request)}
        put(self.runtime_manifest, manifest)
        contract = json.loads(self.generation_contract.read_text())
        contract["durablePersistence"] = manifest["durablePersistence"]
        put(self.generation_contract, contract)
        intent = self.retirement.intent
        put(intent, {"contractSha256": sha(self.generation_contract)})
        self.retirement = dataclasses.replace(self.retirement, intent_sha256=sha(intent))
        self.inputs = dataclasses.replace(self.inputs, runtime_manifest_sha256=sha(self.runtime_manifest),
                                           retirement=self.retirement)
        self.driver = self._driver()
        return request

    @staticmethod
    def _root_authority(path: Path) -> dict[str, Any]:
        info = path.lstat()
        return {"path": str(path), "device": info.st_dev, "inode": info.st_ino,
                "ownerUid": info.st_uid, "groupGid": info.st_gid, "mode": "0700"}

    def configure_first_cutover_topology(self) -> str:
        predecessor = "immutable-cb-predecessor"
        historical_rollback = "immutable-41d-historical"
        preserved_worker = "immutable-ed74-worker"
        self._release(predecessor, "cb-build", "d" * 40)
        self._release(historical_rollback, "41d-build", "e" * 40)
        for component in deploy.COMPONENTS:
            self.stable[component].unlink()
            runtime = self.releases / predecessor / deploy.RUNTIME_DIR[component]
            os.symlink(runtime, self.stable[component])
            row = self.host.rows[deploy.PROCESS_NAMES[component]]
            self.host.process_cwds[row["pid"]] = runtime.resolve()
        operational = json.loads(self.retirement.operational_state.read_text())
        operational["observations"]["currentLinks"] = [
            {"path": str(path), "target": str(path.resolve())}
            for path in self.stable.values()
        ]
        operational["activeReleases"] = [predecessor, preserved_worker]
        operational["rollbackReleases"] = [historical_rollback]
        operational["immediateRollbackReleases"] = {
            component: historical_rollback for component in deploy.COMPONENTS
        }
        operational["installedVerifiedReleases"] = sorted(set(
            operational.get("installedVerifiedReleases", []) +
            [historical_rollback, predecessor, preserved_worker]
        ))
        operational["transitiveReturnReleases"] = [preserved_worker]
        put(self.retirement.operational_state, operational)
        self.retirement = dataclasses.replace(
            self.retirement,
            operational_state_sha256=sha(self.retirement.operational_state),
        )
        self.inputs = dataclasses.replace(self.inputs, retirement=self.retirement)
        self.driver = self._driver()
        return predecessor

    def enable_read_state_cutover(self, *, predecessor_release: str | None = None) -> Path:
        persistent = self.base / "durable-read-state"
        custody = self.base / "read-state-cutover-custody"
        source_release = predecessor_release or self.rollback
        source_root = self.releases / source_release / "api-runtime/.data/app-read-state"
        for directory in (persistent, custody):
            directory.mkdir(parents=True, mode=0o700); directory.chmod(0o700)
        source_root.mkdir(parents=True, mode=0o755); source_root.chmod(0o755)
        source = source_root / "tenant-a/shared.json"
        source.parent.mkdir(parents=True, exist_ok=True, mode=0o755); source.parent.chmod(0o755)
        source_payload = b'{"lastReadAtByConversationKey":{"conversation-a":"2026-11-22T00:00:00.000Z"},"manuallyUnreadByConversationKey":{}}\n'
        source.write_bytes(source_payload); source.chmod(0o644)
        privacy = custody / "privacy.private.json"
        put(privacy, {"schemaVersion": 1,
                      "kind": "CONVERTA_PRIVACY_ANONYMIZED_CONVERSATION_KEYS",
                      "tenantId": "tenant-a", "conversationKeys": []})
        operation = custody / "tenant-a-shared"
        operation.mkdir(mode=0o700)
        destination = persistent / "tenant-a/shared.json"
        individual_path = operation / "receipt.private.json"
        request_path = operation / "request.private.json"
        inventory = custody / "inventory.private.json"
        aggregate_path = custody / "aggregate/receipt.private.json"
        manifest = custody / "manifest.private.json"
        seal_receipt = custody / "snapshot-seal.private.json"
        snapshot_authorization = custody / "snapshot-authorization.private.json"
        private_copy = custody / "legacy-sources" / source_release / "tenant-a/shared.json"
        source_root_info = source_root.lstat()
        put(snapshot_authorization, {
            "schemaVersion": 2,
            "kind": "CONVERTA_INBOX_READ_STATE_CUTOVER_AUTHORIZATION_V2",
            "operationId": "cutover-aggregate", "custodyRoot": self._root_authority(custody),
            "persistentRoot": self._root_authority(persistent),
            "authorizedSourceReleases": [source_release],
            "entries": [{"operationId": "cutover-tenant-a-shared", "tenantId": "tenant-a",
                         "scope": {"type": "shared"}, "destinationPath": str(destination),
                         "sources": [{"releaseId": source_release, "path": str(source),
                                      "root": {"path": str(source_root),
                                               "device": source_root_info.st_dev,
                                               "inode": source_root_info.st_ino,
                                               "ownerUid": source_root_info.st_uid,
                                               "groupGid": source_root_info.st_gid,
                                               "mode": "0755"},
                                      "admission": "LEGACY_RELEASE_LOCAL_COPY_V1",
                                      "privateCopyPath": str(private_copy)}],
                         "anonymizationAuthority": {"path": str(privacy), "sha256": sha(privacy)},
                         "requestPath": str(request_path),
                         "journalPath": str(operation / "journal.private.jsonl"),
                         "receiptPath": str(individual_path)}],
            "inventoryPath": str(inventory), "manifestPath": str(manifest),
            "aggregateReceiptPath": str(aggregate_path),
            "sealReceiptPath": str(seal_receipt),
        })
        destination_payload = (b'{\n  "lastReadAtByConversationKey": {\n'
                               b'    "conversation-a": "2026-11-22T00:00:00.000Z"\n'
                               b'  },\n  "manuallyUnreadByConversationKey": {}\n}\n')

        def build_snapshot(authorization_path: Path = snapshot_authorization):
            source_sha = sha(source)
            reconciliation_request = {
                "schemaVersion": 2, "kind": "CONVERTA_INBOX_READ_STATE_RECONCILIATION_V2",
                "operationId": "cutover-tenant-a-shared", "tenantId": "tenant-a",
                "scope": {"type": "shared"}, "persistentRoot": self._root_authority(persistent),
                "custodyRoot": self._root_authority(custody),
                "sourceRoots": [self._root_authority(custody)],
                "sources": [{"path": str(private_copy), "sha256": source_sha}],
                "destination": {"path": str(destination), "expectedExistingSha256": None},
                "anonymizationAuthority": {"path": str(privacy), "sha256": sha(privacy)},
                "journalPath": str(operation / "journal.private.jsonl"),
                "receiptPath": str(individual_path),
            }
            request_raw = (json.dumps(reconciliation_request, sort_keys=True,
                                      separators=(",", ":")) + "\n").encode()
            source_authorities = [{"releaseId": source_release, "sha256": source_sha}]
            authority = {"tenantId": "tenant-a", "scope": {"type": "shared"},
                         "destinationPath": str(destination),
                         "sourceAuthorities": source_authorities,
                         "anonymizationAuthoritySha256": sha(privacy)}
            inventory_value = {"schemaVersion": 1,
                               "kind": "CONVERTA_INBOX_READ_STATE_AUTHORIZED_DESTINATION_INVENTORY_V1",
                               "inventoryId": "cutover-aggregate",
                               "authorizedSourceReleases": [source_release],
                               "destinations": [authority]}
            inventory_raw = (json.dumps(inventory_value, sort_keys=True,
                                        separators=(",", ":")) + "\n").encode()
            manifest_entry = {"requestPath": str(request_path),
                              "requestSha256": hashlib.sha256(request_raw).hexdigest(),
                              "receiptPath": str(individual_path), **authority}
            manifest_value = {"schemaVersion": 1,
                              "kind": "CONVERTA_INBOX_READ_STATE_RECONCILIATION_MANIFEST_V1",
                              "operationId": "cutover-aggregate",
                              "custodyRoot": self._root_authority(custody),
                              "inventoryAuthority": {"path": str(inventory),
                                                     "sha256": hashlib.sha256(inventory_raw).hexdigest()},
                              "entries": [manifest_entry],
                              "aggregateReceiptPath": str(aggregate_path)}
            manifest_raw = (json.dumps(manifest_value, sort_keys=True,
                                       separators=(",", ":")) + "\n").encode()
            manifest_sha = hashlib.sha256(manifest_raw).hexdigest()
            seal_value = {"schemaVersion": 1,
                          "kind": "CONVERTA_INBOX_READ_STATE_FINAL_SNAPSHOT_SEAL_V1",
                          "state": "SEALED", "operationId": "cutover-aggregate",
                          "authorizationSha256": sha(authorization_path),
                          "inventoryPath": str(inventory),
                          "inventorySha256": hashlib.sha256(inventory_raw).hexdigest(),
                          "manifestPath": str(manifest), "manifestSha256": manifest_sha,
                          "aggregateReceiptPath": str(aggregate_path),
                          "entries": [{"tenantId": "tenant-a", "scope": {"type": "shared"},
                                       "destinationPath": str(destination),
                                       "requestPath": str(request_path),
                                       "requestSha256": hashlib.sha256(request_raw).hexdigest(),
                                       "sourceAuthorities": source_authorities,
                                       "sourceSnapshots": [{"releaseId": source_release,
                                           "origin": {"path": str(source), "sha256": source_sha,
                                                      "device": source.lstat().st_dev,
                                                      "inode": source.lstat().st_ino,
                                                      "ownerUid": source.lstat().st_uid,
                                                      "groupGid": source.lstat().st_gid,
                                                      "mode": "0644"},
                                           "privateCopy": {"path": str(private_copy),
                                                           "sha256": source_sha,
                                                           "device": 0, "inode": 0,
                                                           "ownerUid": custody.lstat().st_uid,
                                                           "groupGid": custody.lstat().st_gid,
                                                           "mode": "0600"}}],
                                       "anonymizationAuthoritySha256": sha(privacy)}]}
            seal_raw = (json.dumps(seal_value, sort_keys=True,
                                   separators=(",", ":")) + "\n").encode()
            individual = {"schemaVersion": 2,
                          "kind": "CONVERTA_INBOX_READ_STATE_RECONCILIATION_RECEIPT_V2",
                          "operationId": "cutover-tenant-a-shared",
                          "requestSha256": hashlib.sha256(request_raw).hexdigest(),
                          "tenantId": "tenant-a", "scope": {"type": "shared"},
                          "state": "VERIFIED", "destinationPath": str(destination),
                          "destinationSha256": hashlib.sha256(destination_payload).hexdigest(),
                          "sourceSha256": [source_sha],
                          "anonymizationAuthoritySha256": sha(privacy)}
            individual_raw = (json.dumps(individual, sort_keys=True,
                                         separators=(",", ":")) + "\n").encode()
            aggregate_entry = {**authority,
                               "requestSha256": hashlib.sha256(request_raw).hexdigest(),
                               "receiptPath": str(individual_path),
                               "receiptSha256": hashlib.sha256(individual_raw).hexdigest()}
            aggregate = {"schemaVersion": 1,
                         "kind": "CONVERTA_INBOX_READ_STATE_RECONCILIATION_AGGREGATE_RECEIPT_V1",
                         "operationId": "cutover-aggregate", "manifestSha256": manifest_sha,
                         "inventorySha256": hashlib.sha256(inventory_raw).hexdigest(),
                         "state": "VERIFIED", "entries": [aggregate_entry]}
            aggregate_raw = (json.dumps(aggregate, sort_keys=True,
                                        separators=(",", ":")) + "\n").encode()
            publications = [(private_copy, source.read_bytes()),
                            (request_path, request_raw), (inventory, inventory_raw),
                            (manifest, manifest_raw), (seal_receipt, seal_raw),
                            (destination, destination_payload), (individual_path, individual_raw),
                            (aggregate_path, aggregate_raw)]
            return ({"state": "SEALED", "sealReceiptSha256": hashlib.sha256(seal_raw).hexdigest(),
                     "manifestPath": str(manifest), "manifestSha256": manifest_sha,
                     "entryCount": 1}, publications)

        candidate_runner = (self.releases / self.candidate /
                            "api-runtime/dist/inbox/readStateReconciliationBatch.js")
        candidate_runner.parent.mkdir(parents=True, exist_ok=True)
        candidate_runner.parent.chmod(0o755)
        candidate_runner.write_text("// authenticated fixture runner\n")
        candidate_runner.chmod(0o644)
        candidate_store = (self.releases / self.candidate /
                           "api-runtime/dist/inbox/readStateStore.js")
        store_fixture = ("export function resolveInboxReadStateRoot(o={}) {"
                         "const v=(o.configuredRoot||process.env.INBOX_READ_STATE_ROOT||'').trim();"
                         "if(!v||!v.startsWith('/')) throw new Error('root_required');return v;}\n")
        candidate_store.write_text(store_fixture)
        candidate_store.chmod(0o644)
        rollback_store = (self.releases / self.rollback /
                          "api-runtime/dist/inbox/readStateStore.js")
        rollback_store.parent.mkdir(parents=True, exist_ok=True)
        rollback_store.write_text(store_fixture)
        for release in dict.fromkeys((self.candidate, self.rollback, source_release)):
            root = self.releases / release
            (root / "index.sha256").chmod(0o644)
            (root / "manifest.json").chmod(0o644)
            put(root / "index.sha256", release_index(root), 0o444)
            manifest_value = json.loads((root / "manifest.json").read_text())
            manifest_value["indexSha256"] = sha(root / "index.sha256")
            put(root / "manifest.json", manifest_value, 0o444)

        runtime = json.loads(self.runtime_manifest.read_text())
        rollback_root = self.releases / self.rollback
        for identity in runtime["rollbackReleases"].values():
            identity["manifestSha256"] = sha(rollback_root / "manifest.json")
            identity["indexSha256"] = sha(rollback_root / "index.sha256")
        if predecessor_release is not None:
            predecessor_root = self.releases / predecessor_release
            common = {
                "releaseId": predecessor_release,
                "manifestSha256": sha(predecessor_root / "manifest.json"),
                "indexSha256": sha(predecessor_root / "index.sha256"),
            }
            runtime["predecessorReleases"] = {
                "api": {**common, "entrySha256":
                        sha(predecessor_root / "api-runtime/dist/index.js")},
                "frontend": {**common, "entrySha256": sha(
                    predecessor_root / "frontend-runtime/node_modules/next/dist/bin/next"),
                    "buildId": "cb-build"},
            }
        compatibility = custody / "rollback-compatibility.private.json"
        rollback_api = runtime["rollbackReleases"]["api"]
        put(compatibility, {
            "schemaVersion": 1,
            "kind": "CONVERTA_DURABLE_READ_STATE_ROLLBACK_COMPATIBILITY_V1",
            "releaseId": self.rollback, "manifestSha256": rollback_api["manifestSha256"],
            "indexSha256": rollback_api["indexSha256"],
            "apiEntrySha256": rollback_api["entrySha256"],
            "readStateStore": {"path": str(rollback_store), "sha256": sha(rollback_store)},
            "persistentRoot": str(persistent),
            "environment": {"INBOX_READ_STATE_ROOT": str(persistent)},
        })
        allowlist = json.loads((ROOT / "scripts/pm2-definition-env-allowlist.v1.json").read_text())
        api_pm2: dict[str, dict[str, Any]] = {}
        old_env = self.host.rows[deploy.PROCESS_NAMES["api"]]["pm2_env"]
        for role, scope, release_id in (("candidate", "candidate", self.candidate),
                                        ("rollback", "rollbackCompatibility", self.rollback)):
            allowed = set(allowlist["components"]["api"]["common"] +
                          allowlist["components"]["api"][scope])
            environment_keys = sorted((set(old_env) & allowed) | {"INBOX_READ_STATE_ROOT"})
            environment = {key: str(old_env[key]) for key in environment_keys
                           if key != "INBOX_READ_STATE_ROOT"}
            environment["INBOX_READ_STATE_ROOT"] = str(persistent)
            request_path_pm2 = custody / f"read-state-cutover-api-{role}-request.private.json"
            source_path_pm2 = custody / f"read-state-cutover-api-{role}-source.private.json"
            definition_path_pm2 = custody / f"read-state-cutover-api-{role}-definition.private.json"
            source_kind = ("canonical-private-config" if role == "candidate" else
                           "authenticated-proven-definition")
            definition = {"apps": [{
                "name": deploy.PROCESS_NAMES["api"], "namespace": old_env["namespace"],
                "script": str(self.stable["api"] / "dist/index.js"),
                "cwd": str(self.stable["api"]), "interpreter": old_env["exec_interpreter"],
                "args": old_env["args"], "node_args": old_env["node_args"],
                "exec_mode": old_env["exec_mode"], "instances": old_env["instances"],
                "autorestart": True, "wait_ready": False, "restart_delay": 0,
                "kill_timeout": 3000, "listen_timeout": 3000,
                "out_file": old_env["out_file"],
                "error_file": old_env["error_file"],
                "merge_logs": old_env["merge_logs"], "env": environment,
            }]}
            release_root = self.releases / release_id
            put(request_path_pm2, {"schemaVersion": 2, "scope": "isolated-test",
                                   "role": role, "component": "api",
                                   "sourceKind": source_kind,
                                   "environmentKeys": environment_keys})
            put(source_path_pm2, {
                "schemaVersion": 1, "role": role, "component": "api",
                "sourceKind": source_kind,
                "provenance": {
                    "authority": ("new-release-config" if role == "candidate" else
                                  "proven-production-definition"),
                    "evidenceSha256": hashlib.sha256(
                        f"read-state-cutover-api-{role}".encode()).hexdigest(),
                },
                "releaseIdentity": {
                    "releaseId": release_id,
                    "releaseManifestSha256": sha(release_root / "manifest.json"),
                    "componentTreeSha256": sha(release_root / "index.sha256"),
                    "apiEntrySha256": sha(release_root / "api-runtime/dist/index.js"),
                },
                "definition": definition,
            })
            put(definition_path_pm2, definition)
            api_pm2[role] = {"request": str(request_path_pm2),
                              "sourceArtifact": str(source_path_pm2),
                              "sourceSha256": sha(source_path_pm2),
                              "definition": str(definition_path_pm2)}
        gate_request = custody / "durable-persistence-cutover.private.json"
        put(gate_request, {
            "schemaVersion": 3, "kind": "CONVERTA_DURABLE_RUNTIME_PERSISTENCE_GATE_V3",
            "requiredPhases": ["qualification", "admission", "preflight", "activation",
                               "acceptance", "finalize", "retirement"],
            "surface": "INBOX_READ_STATE_V1",
            "persistentRoot": {"path": str(persistent), "ownerUid": os.geteuid(),
                               "groupGid": os.getegid(), "mode": "0700"},
            "releaseRoots": [{"role": "candidate", "path": str(self.releases / self.candidate)},
                             {"role": "rollback", "path": str(self.releases / self.rollback)}],
            "reconciliation": {"required": True, "state": "PENDING",
                               "receipt": str(aggregate_path),
                               "operationId": "cutover-aggregate", "manifest": str(manifest),
                               "authorization": str(snapshot_authorization),
                               "authorizationSha256": sha(snapshot_authorization),
                               "sealReceipt": str(seal_receipt), "destinationCount": 1},
            "unreconciledReleaseDependencies": [],
            "cutover": {"mode": "FIRST_RELEASE_LOCAL_TO_DURABLE_V1",
                        "runner": {"path": str(candidate_runner), "sha256": sha(candidate_runner)},
                        "candidateStorage": {"path": str(candidate_store),
                                             "sha256": sha(candidate_store)},
                        "pm2": api_pm2,
                        "rollbackCompatibility": {"path": str(compatibility),
                                                  "sha256": sha(compatibility)}},
        })
        runtime["schemaVersion"] = 5 if predecessor_release is not None else 4
        runtime["durablePersistence"] = {"request": str(gate_request),
                                         "requestSha256": sha(gate_request)}
        put(self.runtime_manifest, runtime)
        contract = json.loads(self.generation_contract.read_text())
        contract["durablePersistence"] = runtime["durablePersistence"]
        put(self.generation_contract, contract)
        put(self.retirement.intent, {"contractSha256": sha(self.generation_contract)})
        self.retirement = dataclasses.replace(
            self.retirement, intent_sha256=sha(self.retirement.intent))
        self.inputs = dataclasses.replace(
            self.inputs, runtime_manifest_sha256=sha(self.runtime_manifest),
            retirement=self.retirement)
        self.host.cutover_sealer = build_snapshot
        self.host.cutover_seal_result, self.host.cutover_publications = build_snapshot()
        self.host.cutover_result = {
            "state": "VERIFIED",
            "receiptSha256": hashlib.sha256(self.host.cutover_publications[-1][1]).hexdigest(),
            "entryCount": 1,
        }
        self.driver = self._driver()
        return gate_request

    def bind_compiled_temporal_authority(self, runtime_gate_path: Path) -> Path:
        """Bind the fixture candidate bytes to the original admission Gate V5."""
        runtime_request = json.loads(runtime_gate_path.read_text())
        candidate_root = self.releases / self.candidate
        admission_request = json.loads(json.dumps(runtime_request))
        admission_request.update(
            schemaVersion=5,
            kind="CONVERTA_DURABLE_RUNTIME_PERSISTENCE_GATE_V5",
            candidateIdentity={"generationId": self.candidate,
                               "targetCommit": self.target},
            externalAdmissionAuthority={
                "path": str(self.base / "external-admission.private.json"),
                "sha256": "1" * 64, "operationId": "provision",
                "provisionReceiptSha256": "2" * 64,
                "ownerAuthorizationSha256": "3" * 64,
                "materializationRequestSha256": "4" * 64,
                "materializerSha256": "5" * 64,
            },
        )
        relative_paths = {
            "runner": "api-runtime/dist/inbox/readStateReconciliationBatch.js",
            "candidateStorage": "api-runtime/dist/inbox/readStateStore.js",
        }
        for label, relative in relative_paths.items():
            admission_request["cutover"][label] = {
                "path": str(candidate_root / relative), "relativePath": relative,
                "state": "PENDING_BUILD_VERIFY",
            }
        admission_path = self.base / "durable-persistence-admission-v5.private.json"
        put(admission_path, admission_request)

        candidate_manifest_path = candidate_root / "manifest.json"
        candidate_manifest = json.loads(candidate_manifest_path.read_text())
        candidate_manifest["schemaVersion"] = 2
        candidate_manifest["durablePersistence"] = {
            "schemaVersion": 1,
            "kind": "CONVERTA_DURABLE_READ_STATE_COMPILED_AUTHORITY_V1",
            "sourceAdmissionRequestSha256": sha(admission_path),
            "artifacts": {
                label: {"path": str(candidate_root / relative),
                        "relativePath": relative,
                        "sha256": sha(candidate_root / relative)}
                for label, relative in relative_paths.items()
            },
        }
        candidate_manifest_path.chmod(0o644)
        put(candidate_manifest_path, candidate_manifest, 0o444)
        candidate_pm2 = runtime_request["cutover"]["pm2"]["candidate"]
        source_path = Path(candidate_pm2["sourceArtifact"])
        source_value = json.loads(source_path.read_text())
        source_value["releaseIdentity"]["releaseManifestSha256"] = sha(
            candidate_manifest_path)
        put(source_path, source_value)
        candidate_pm2["sourceSha256"] = sha(source_path)
        put(runtime_gate_path, runtime_request)

        runtime_manifest = json.loads(self.runtime_manifest.read_text())
        runtime_manifest["schemaVersion"] = 6
        runtime_manifest["durablePersistence"] = {
            "request": str(runtime_gate_path), "requestSha256": sha(runtime_gate_path)}
        runtime_manifest["durablePersistenceAdmission"] = {
            "request": str(admission_path), "requestSha256": sha(admission_path)}
        put(self.runtime_manifest, runtime_manifest)
        self.inputs = dataclasses.replace(
            self.inputs, runtime_manifest_sha256=sha(self.runtime_manifest))
        self.driver = self._driver()
        return admission_path

    def rolled_back_cutover_successor(self) -> dict[str, Any]:
        """Create a terminal mixed-source attempt and a CB-only successor."""
        predecessor = self.configure_first_cutover_topology()
        prior_gate_path = self.enable_read_state_cutover(
            predecessor_release=predecessor)
        prior_gate = json.loads(prior_gate_path.read_text())
        prior_authorization_path = Path(prior_gate["reconciliation"]["authorization"])
        prior_authorization = json.loads(prior_authorization_path.read_text())
        historical = "immutable-historical-41d"
        original_source = prior_authorization["entries"][0]["sources"][0]
        historical_source = json.loads(json.dumps(original_source))
        historical_source["releaseId"] = historical
        historical_source["privateCopyPath"] = str(
            prior_authorization_path.parent / "legacy-sources" / historical /
            "tenant-a/shared.json")
        prior_authorization["authorizedSourceReleases"] = [historical, predecessor]
        prior_authorization["entries"][0]["sources"].insert(0, historical_source)
        put(prior_authorization_path, prior_authorization)
        prior_gate["reconciliation"]["authorizationSha256"] = sha(
            prior_authorization_path)
        prior_gate["unreconciledReleaseDependencies"] = [historical, predecessor]
        put(prior_gate_path, prior_gate)
        admission_path = self.bind_compiled_temporal_authority(prior_gate_path)
        prior_gate = json.loads(prior_gate_path.read_text())
        prior_runtime_path = self.runtime_manifest
        prior_runtime_sha = sha(prior_runtime_path)
        prior_gate_sha = sha(prior_gate_path)

        self.driver.preflight()
        self.host.cutover_fail_after_publications = True
        with self.assertRaises((deploy.Denied, FileNotFoundError)):
            self.driver.activate()
        prior_journal = self.driver._journal_read()
        self.assertEqual("ROLLED_BACK", prior_journal["state"])
        self.assertEqual("RECOVERED", prior_journal["readStateCutover"]["state"])
        self.assertFalse(Path(prior_gate["reconciliation"]["receipt"]).exists())
        partial_destination = Path(prior_authorization["entries"][0]["destinationPath"])
        partial_value = json.loads(partial_destination.read_text())
        partial_value["lastReadAtByConversationKey"]["historical-only"] = (
            "2026-11-18T00:00:00.000Z")
        partial_destination.write_text(json.dumps(partial_value, indent=2) + "\n")
        partial_destination.chmod(0o600)

        successor_root = self.base / "successor-cutover"
        successor_root.mkdir(mode=0o700)
        operation = "cutover-aggregate-cb-only-successor"
        successor_authorization_path = successor_root / "authorization-v3.private.json"
        successor_plan_path = successor_root / "plan-v2.private.json"
        successor_owner_path = successor_root / "owner.private.json"
        successor_transaction = self.base / "successor-transaction"
        current_source = original_source
        destination = prior_authorization["entries"][0]["destinationPath"]
        privacy = prior_authorization["entries"][0]["anonymizationAuthority"]
        entry_operation = "tenant-a-shared-cb-only-successor"
        current_private_copy = str(successor_root / "legacy-sources" / predecessor /
                                   "tenant-a/shared.json")
        plan_entry = {
            "operationId": entry_operation, "tenantId": "tenant-a",
            "scope": {"type": "shared"}, "destinationPath": destination,
            "sources": [{"releaseId": predecessor, "path": current_source["path"],
                         "rootPath": current_source["root"]["path"],
                         "privateCopyPath": current_private_copy}],
            "anonymizationAuthority": privacy,
            "requestPath": str(successor_root / "tenant-a/request.private.json"),
            "journalPath": str(successor_root / "tenant-a/journal.private.jsonl"),
            "receiptPath": str(successor_root / "tenant-a/receipt.private.json"),
        }
        plan = {
            "schemaVersion": 2, "kind": "CONVERTA_READ_STATE_CUTOVER_ADMIN_PLAN_V2",
            "operationId": operation,
            "persistentRoot": prior_authorization["persistentRoot"],
            "custodyRoot": self._root_authority(successor_root),
            "authorizedSourceReleases": [predecessor], "entries": [plan_entry],
            "privacyBatchAuthority": {
                "path": str(successor_root / "privacy-batch.private.json"),
                "sha256": "1" * 64, "inventorySha256": "2" * 64,
                "journalSha256": "3" * 64, "custodyManifestSha256": "4" * 64,
                "verifiedCount": 34,
            },
            "provisionReceiptAuthority": {
                "path": str(successor_root / "provision-receipt.private.json"),
                "sha256": "5" * 64, "provisionIntentSha256": "6" * 64,
            },
            "outputs": {
                "materializationRequestPath": str(successor_root / "materialize.private.json"),
                "authorizationPath": str(successor_authorization_path),
            },
        }
        put(successor_plan_path, plan)
        put(successor_owner_path, {
            "schemaVersion": 1,
            "kind": "CONVERTA_READ_STATE_CUTOVER_AUTHORIZE_ONCE_V1",
            "decision": "AUTHORIZE_ONCE", "planSha256": sha(successor_plan_path),
            "provisionIntentSha256": "6" * 64,
            "approvedPersistentRoot": plan["persistentRoot"]["path"],
            "approvedTenants": ["tenant-a"], "owner": "fixture owner",
        })
        successor_authorization = {
            "schemaVersion": 3,
            "kind": "CONVERTA_INBOX_READ_STATE_CUTOVER_AUTHORIZATION_V3",
            "operationId": operation,
            "administrativeAuthority": {"path": str(successor_owner_path),
                                          "sha256": sha(successor_owner_path)},
            "custodyRoot": self._root_authority(successor_root),
            "persistentRoot": prior_authorization["persistentRoot"],
            "authorizedSourceReleases": [predecessor],
            "entries": [{
                "operationId": entry_operation, "tenantId": "tenant-a",
                "scope": {"type": "shared"}, "destinationPath": destination,
                "sources": [{**current_source, "privateCopyPath": current_private_copy}],
                "anonymizationAuthority": privacy,
                "requestPath": plan_entry["requestPath"],
                "journalPath": plan_entry["journalPath"],
                "receiptPath": plan_entry["receiptPath"],
            }],
            "inventoryPath": str(successor_root / "inventory.private.json"),
            "manifestPath": str(successor_root / "manifest.private.json"),
            "aggregateReceiptPath": str(successor_root / "aggregate/receipt.private.json"),
            "sealReceiptPath": str(successor_root / "snapshot-seal.private.json"),
        }
        put(successor_authorization_path, successor_authorization)

        def build_successor_snapshot(_authorization_path: Path):
            source_path = Path(current_source["path"])
            source_sha = sha(source_path)
            private_copy_path = Path(current_private_copy)
            request_path = Path(plan_entry["requestPath"])
            receipt_path = Path(plan_entry["receiptPath"])
            destination_path = Path(destination)
            desired = {
                "lastReadAtByConversationKey": {
                    "conversation-a": "2026-11-22T00:00:00.000Z"},
                "manuallyUnreadByConversationKey": {},
            }
            destination_raw = (json.dumps(desired, indent=2) + "\n").encode()
            request_value = {
                "schemaVersion": 2,
                "kind": "CONVERTA_INBOX_READ_STATE_RECONCILIATION_V2",
                "operationId": entry_operation, "tenantId": "tenant-a",
                "scope": {"type": "shared"},
                "persistentRoot": successor_authorization["persistentRoot"],
                "custodyRoot": successor_authorization["custodyRoot"],
                "sourceRoots": [current_source["root"]],
                "sources": [{"path": str(private_copy_path), "sha256": source_sha}],
                "destination": {"path": destination,
                                "expectedExistingSha256": sha(destination_path)},
                "anonymizationAuthority": privacy,
                "journalPath": plan_entry["journalPath"],
                "receiptPath": plan_entry["receiptPath"],
            }
            request_raw = (json.dumps(request_value, sort_keys=True,
                                      separators=(",", ":")) + "\n").encode()
            source_authorities = [{"releaseId": predecessor, "sha256": source_sha}]
            destination_authority = {
                "tenantId": "tenant-a", "scope": {"type": "shared"},
                "destinationPath": destination,
                "sourceAuthorities": source_authorities,
                "anonymizationAuthoritySha256": privacy["sha256"],
            }
            inventory_path = Path(successor_authorization["inventoryPath"])
            inventory_value = {
                "schemaVersion": 1,
                "kind": "CONVERTA_INBOX_READ_STATE_AUTHORIZED_DESTINATION_INVENTORY_V1",
                "inventoryId": operation,
                "authorizedSourceReleases": [predecessor],
                "destinations": [destination_authority],
            }
            inventory_raw = (json.dumps(inventory_value, sort_keys=True,
                                        separators=(",", ":")) + "\n").encode()
            manifest_path = Path(successor_authorization["manifestPath"])
            aggregate_path = Path(successor_authorization["aggregateReceiptPath"])
            manifest_entry = {
                "requestPath": str(request_path),
                "requestSha256": hashlib.sha256(request_raw).hexdigest(),
                "receiptPath": str(receipt_path), **destination_authority,
            }
            manifest_value = {
                "schemaVersion": 1,
                "kind": "CONVERTA_INBOX_READ_STATE_RECONCILIATION_MANIFEST_V1",
                "operationId": operation,
                "custodyRoot": successor_authorization["custodyRoot"],
                "inventoryAuthority": {
                    "path": str(inventory_path),
                    "sha256": hashlib.sha256(inventory_raw).hexdigest()},
                "entries": [manifest_entry],
                "aggregateReceiptPath": str(aggregate_path),
            }
            manifest_raw = (json.dumps(manifest_value, sort_keys=True,
                                       separators=(",", ":")) + "\n").encode()
            manifest_sha = hashlib.sha256(manifest_raw).hexdigest()
            seal_path = Path(successor_authorization["sealReceiptPath"])
            seal_value = {
                "schemaVersion": 1,
                "kind": "CONVERTA_INBOX_READ_STATE_FINAL_SNAPSHOT_SEAL_V1",
                "state": "SEALED", "operationId": operation,
                "authorizationSha256": sha(successor_authorization_path),
                "inventoryPath": str(inventory_path),
                "inventorySha256": hashlib.sha256(inventory_raw).hexdigest(),
                "manifestPath": str(manifest_path), "manifestSha256": manifest_sha,
                "aggregateReceiptPath": str(aggregate_path),
                "entries": [{
                    "tenantId": "tenant-a", "scope": {"type": "shared"},
                    "destinationPath": destination, "requestPath": str(request_path),
                    "requestSha256": hashlib.sha256(request_raw).hexdigest(),
                    "sourceAuthorities": source_authorities,
                    "sourceSnapshots": [{
                        "releaseId": predecessor,
                        "origin": {"path": str(source_path), "sha256": source_sha,
                                   "device": source_path.lstat().st_dev,
                                   "inode": source_path.lstat().st_ino,
                                   "ownerUid": source_path.lstat().st_uid,
                                   "groupGid": source_path.lstat().st_gid,
                                   "mode": "0644"},
                        "privateCopy": {"path": str(private_copy_path),
                                        "sha256": source_sha, "device": 0, "inode": 0,
                                        "ownerUid": successor_root.lstat().st_uid,
                                        "groupGid": successor_root.lstat().st_gid,
                                        "mode": "0600"}}],
                    "anonymizationAuthoritySha256": privacy["sha256"],
                }],
            }
            seal_raw = (json.dumps(seal_value, sort_keys=True,
                                   separators=(",", ":")) + "\n").encode()
            individual = {
                "schemaVersion": 2,
                "kind": "CONVERTA_INBOX_READ_STATE_RECONCILIATION_RECEIPT_V2",
                "operationId": entry_operation,
                "requestSha256": hashlib.sha256(request_raw).hexdigest(),
                "tenantId": "tenant-a", "scope": {"type": "shared"},
                "state": "VERIFIED", "destinationPath": destination,
                "destinationSha256": hashlib.sha256(destination_raw).hexdigest(),
                "sourceSha256": [source_sha],
                "anonymizationAuthoritySha256": privacy["sha256"],
            }
            individual_raw = (json.dumps(individual, sort_keys=True,
                                         separators=(",", ":")) + "\n").encode()
            aggregate_entry = {
                **destination_authority,
                "requestSha256": hashlib.sha256(request_raw).hexdigest(),
                "receiptPath": str(receipt_path),
                "receiptSha256": hashlib.sha256(individual_raw).hexdigest(),
            }
            aggregate_value = {
                "schemaVersion": 1,
                "kind": "CONVERTA_INBOX_READ_STATE_RECONCILIATION_AGGREGATE_RECEIPT_V1",
                "operationId": operation, "manifestSha256": manifest_sha,
                "inventorySha256": hashlib.sha256(inventory_raw).hexdigest(),
                "state": "VERIFIED", "entries": [aggregate_entry],
            }
            aggregate_raw = (json.dumps(aggregate_value, sort_keys=True,
                                        separators=(",", ":")) + "\n").encode()
            publications = [
                (private_copy_path, source_path.read_bytes()),
                (request_path, request_raw), (inventory_path, inventory_raw),
                (manifest_path, manifest_raw), (seal_path, seal_raw),
                (destination_path, destination_raw), (receipt_path, individual_raw),
                (aggregate_path, aggregate_raw),
            ]
            return ({"state": "SEALED",
                     "sealReceiptSha256": hashlib.sha256(seal_raw).hexdigest(),
                     "manifestPath": str(manifest_path),
                     "manifestSha256": manifest_sha, "entryCount": 1}, publications)

        self.host.cutover_sealer = build_successor_snapshot
        self.host.cutover_seal_result, self.host.cutover_publications = (
            build_successor_snapshot(successor_authorization_path))
        self.host.cutover_result = {
            "state": "VERIFIED",
            "receiptSha256": hashlib.sha256(
                self.host.cutover_publications[-1][1]).hexdigest(),
            "entryCount": 1,
        }
        succession_request_path = successor_root / "succession-request.private.json"
        succession_authority_path = successor_root / "succession.private.json"
        succession_request = {
            "schemaVersion": 1,
            "kind": "CONVERTA_DURABLE_READ_STATE_ADMINISTRATIVE_SUCCESSION_REQUEST_V1",
            "candidateIdentity": {"generationId": self.candidate,
                                  "targetCommit": self.target},
            "persistentRoot": plan["persistentRoot"]["path"],
            "priorAttempt": {
                "transactionRoot": str(self.transaction),
                "journal": {"path": str(self.driver.journal),
                            "sha256": sha(self.driver.journal)},
                "runtimeManifest": {"path": str(prior_runtime_path),
                                    "sha256": prior_runtime_sha},
                "gate": {"path": str(prior_gate_path), "sha256": prior_gate_sha},
                "operationId": prior_gate["reconciliation"]["operationId"],
                "aggregateReceiptPath": prior_gate["reconciliation"]["receipt"],
            },
            "successor": {
                "transactionRoot": str(successor_transaction),
                "plan": {"path": str(successor_plan_path),
                         "sha256": sha(successor_plan_path)},
                "authorization": {"path": str(successor_authorization_path),
                                  "sha256": sha(successor_authorization_path)},
                "operationId": operation, "policy": "CB_ONLY",
            },
            "outputPath": str(succession_authority_path),
        }
        put(succession_request_path, succession_request)
        result = subprocess.run([
            sys.executable, str(ROOT / "scripts/read-state-cutover-authority.py"),
            "materialize-administrative-succession", str(succession_request_path),
            sha(succession_request_path),
        ], check=False, capture_output=True, text=True)
        self.assertEqual(0, result.returncode, result.stderr)
        materialization = json.loads(result.stdout)

        successor_gate = json.loads(json.dumps(prior_gate))
        successor_gate.pop("authorizationRelocation", None)
        successor_gate["reconciliation"] = {
            "required": True, "state": "PENDING",
            "receipt": successor_authorization["aggregateReceiptPath"],
            "operationId": operation,
            "manifest": successor_authorization["manifestPath"],
            "authorization": str(successor_authorization_path),
            "authorizationSha256": sha(successor_authorization_path),
            "sealReceipt": successor_authorization["sealReceiptPath"],
            "destinationCount": 1,
        }
        successor_gate["unreconciledReleaseDependencies"] = [predecessor]
        successor_gate["administrativeSuccession"] = {
            "path": str(succession_authority_path),
            "sha256": materialization["administrativeSuccessionSha256"],
        }
        successor_gate_path = successor_root / "gate-v3.private.json"
        put(successor_gate_path, successor_gate)
        successor_runtime = json.loads(prior_runtime_path.read_text())
        successor_runtime["durablePersistence"] = {
            "request": str(successor_gate_path), "requestSha256": sha(successor_gate_path)}
        successor_runtime_path = successor_root / "runtime-v6.private.json"
        put(successor_runtime_path, successor_runtime)
        self.transaction = successor_transaction
        self.inputs = dataclasses.replace(
            self.inputs, transaction_root=successor_transaction,
            runtime_manifest=successor_runtime_path,
            runtime_manifest_sha256=sha(successor_runtime_path))
        self.host.cutover_fail_after_publications = False
        self.host.cutover_replace_existing_destination = True
        self.driver = self._driver()
        return {
            "predecessor": predecessor, "historical": historical,
            "priorGate": prior_gate_path, "priorJournal": succession_request["priorAttempt"]["journal"],
            "successorGate": successor_gate_path,
            "successorAuthorization": successor_authorization_path,
            "successorPlan": successor_plan_path,
            "successionAuthority": succession_authority_path,
            "successionRequest": succession_request_path,
            "materialization": materialization,
        }

    def terminal_retirement_sentinel(self) -> tuple[Path, bytes]:
        """Bind a real canonical closure to a removed synthetic release sentinel."""
        control = self.base / "retirement-control"
        control.mkdir()
        tool = control / "generation-retirement.py"
        dependency = control / "preparation_artifact_lifecycle.py"
        structural_contract = control / "operational_state_contract.py"
        tool.write_bytes((ROOT / "scripts/generation-retirement.py").read_bytes())
        dependency.write_bytes((ROOT / "scripts/preparation_artifact_lifecycle.py").read_bytes())
        structural_contract.write_bytes(
            (ROOT / "scripts/operational_state_contract.py").read_bytes()
        )
        tool.chmod(0o600); dependency.chmod(0o600); structural_contract.chmod(0o600)
        release = "immutable-retired-sentinel"
        target = "d" * 40
        removed = self.releases / release
        contract = self.base / "retired-generation-artifacts.private.json"
        lifecycle = self.base / "retired-generation-lifecycle.private.json"
        intent = self.base / "retired-intent.private.json"
        journal = self.base / "retired-journal.private.jsonl"
        receipt = self.base / "retired-receipt.private.json"
        review = self.base / "retired-review.private.json"
        put(contract, {"schemaVersion": 1, "generationId": release,
                       "releaseId": release, "targetCommit": target})
        put(lifecycle, {"schemaVersion": 1, "generationId": release,
                        "targetCommit": target, "state": "COMPLETE"})
        command = {"ordinal": 1, "path": str(removed),
                   "argv": ["/usr/bin/rm", "-r", "--", str(removed)]}
        put(intent, {"schemaVersion": 3, "generationId": release,
                     "releaseId": release, "targetCommit": target,
                     "contractSha256": sha(contract), "lifecycleSha256": sha(lifecycle),
                     "reconciliation": {"chain": [], "completed": [],
                                        "subordinateAbsences": []},
                     "artifacts": [], "commands": [command]})
        events = [
            {"event": "ATTEMPT", "ordinal": 1, "path": str(removed),
             "argv": command["argv"]},
            {"event": "RESULT", "ordinal": 1, "exitCode": 0},
            {"event": "VERIFIED", "ordinal": 1, "absent": True},
        ]
        journal.write_text("".join(json.dumps(event, sort_keys=True,
                                                separators=(",", ":")) + "\n"
                                   for event in events))
        journal.chmod(0o600)
        put(receipt, {"state": "SANITIZED", "intentSha256": sha(intent),
                      "commandLogSha256": sha(journal), "attemptedCommands": 1,
                      "completedCommands": 1, "removedPaths": [str(removed)],
                      "subordinateAbsences": []})
        put(review, {"schemaVersion": 2, "generationId": release,
                     "lifecycleSha256": sha(lifecycle), "state": "SANITIZED",
                     "evidenceSha256": sha(receipt)})
        closure = {"kind": "CANONICAL_RETIREMENT", "chain": [{
            "intent": {"path": str(intent), "sha256": sha(intent)},
            "receipt": {"path": str(receipt), "sha256": sha(receipt)},
            "journal": {"path": str(journal), "sha256": sha(journal)},
        }]}
        manifest = self.base / "retirement-sentinel-closure.private.json"
        put(manifest, {
            "schemaVersion": 1, "kind": "TERMINAL_GENERATION_RETIREMENT_SENTINEL_V1",
            "releaseId": release, "targetCommit": target, "removedPath": str(removed),
            "sentinelIntentSha256": sha(intent),
            "contract": {"path": str(contract), "sha256": sha(contract)},
            "lifecycle": {"path": str(lifecycle), "sha256": sha(lifecycle)},
            "review": {"path": str(review), "sha256": sha(review)},
            "closure": closure,
        })
        retirement_binding = dataclasses.replace(
            self.retirement, tool=tool, tool_sha256=sha(tool))
        self.inputs = dataclasses.replace(
            self.inputs, retirement=retirement_binding,
            retirement_sentinel_closure=deploy.RetirementSentinelClosureBinding(
                manifest, sha(manifest)))
        self.retirement = retirement_binding
        self.driver = self._driver()
        sentinel = (sha(intent) + "\n").encode()
        self.lock.write_bytes(sentinel); self.lock.chmod(0o600)
        return manifest, sentinel

    def _release(self, release: str, build_id: str, target: str) -> None:
        root = self.releases / release
        api = root / "api-runtime"
        frontend = root / "frontend-runtime"
        (api / "dist").mkdir(parents=True)
        (api / "dist/index.js").write_text("api\n")
        (frontend / "node_modules/next/dist/bin").mkdir(parents=True)
        (frontend / "node_modules/next/dist/bin/next").write_text("next\n")
        (frontend / ".next/static/chunks").mkdir(parents=True)
        (frontend / ".next/BUILD_ID").write_text(build_id + "\n")
        (frontend / ".next/static/chunks/app.js").write_text("asset\n")
        put(root / "index.sha256", release_index(root), 0o444)
        put(root / "manifest.json", {
            "targetCommit": target, "components": ["api", "frontend"],
            "indexSha256": sha(root / "index.sha256"),
            "runtimes": {
                "api": {"entrySha256": sha(api / "dist/index.js")},
                "frontend": {"buildId": build_id},
            },
        }, 0o444)

    def _row(self, component: str, pid: int) -> dict[str, Any]:
        if component == "worker":
            name = deploy.PROCESS_NAMES[component]
            cwd = self.worker
            script = cwd / "index.js"
            args: list[str] = []
        else:
            name = deploy.PROCESS_NAMES[component]
            cwd = self.stable[component]
            relative = "dist/index.js" if component == "api" else "node_modules/next/dist/bin/next"
            script = cwd / relative
            args = [] if component == "api" else ["start", "-p", "3000"]
        env = {
            "status": "online", "pm_cwd": str(cwd), "pm_exec_path": str(script),
            "exec_interpreter": str(self.node), "args": args, "node_args": [],
            "exec_mode": "fork_mode", "instances": 1, "namespace": "converta",
            "out_file": str(self.base / f"{component}.out.log"),
            "error_file": str(self.base / f"{component}.err.log"),
            "merge_logs": True, "restart_time": 0, "NODE_ENV": "production",
        }
        return {"name": name, "pid": pid, "pm2_env": env}

    def acceptance(self) -> None:
        self.driver.acceptance.write_text("ACEITE TÉCNICO PASS\n")
        self.driver.acceptance.chmod(0o600)

    def test_p0_restart_configuration_allows_only_pm2_merge_logs_normalization(
            self) -> None:
        before = {
            "pid": 100, "startTicks": 200, "restartCount": 0,
            "scriptPhysical": "/release/worker.js",
            "environmentSha256": "a" * 64,
            "logs": {"out": None, "error": None, "merge": None},
        }
        after = json.loads(json.dumps(before))
        after.update({"pid": 101, "startTicks": 201, "restartCount": 1})
        after["logs"]["merge"] = True
        self.assertTrue(self.driver._same_restart_configuration(before, after))
        for field, value in (
                ("scriptPhysical", "/release/other.js"),
                ("environmentSha256", "b" * 64)):
            divergent = json.loads(json.dumps(after))
            divergent[field] = value
            self.assertFalse(
                self.driver._same_restart_configuration(before, divergent))
        divergent = json.loads(json.dumps(after))
        divergent["logs"]["merge"] = False
        self.assertFalse(self.driver._same_restart_configuration(before, divergent))

    def test_finalize_denies_worker_restart_without_temporal_authority(self) -> None:
        self.driver.preflight(); self.driver.activate(); self.acceptance()
        self.host.pm2_mutate(
            self.pm2, ["restart", deploy.PROCESS_NAMES["worker"]])
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop(deploy.P0_WORKER_RESTART_RECOVERY_PATH_ENV, None)
            os.environ.pop(deploy.P0_WORKER_RESTART_RECOVERY_SHA_ENV, None)
            with self.assertRaisesRegex(
                    deploy.Denied, "finalize_worker_changed"):
                self.driver.finalize()
        self.assertEqual(self.host.save_calls, 0)
        self.assertFalse((self.driver.release_root / "DEPLOYED").exists())

    def acceptance_materializer_request(self) -> tuple[Path, Path]:
        custody = self.base / "acceptance-custody"
        custody.mkdir(mode=0o700)
        materializer = custody / "fixed-current-acceptance-materialize.py"
        copied_driver = custody / "converta-deploy.py"
        payload = custody / "acceptance.payload.private.txt"
        shutil.copyfile(ROOT / "scripts/fixed-current-acceptance-materialize.py", materializer)
        shutil.copyfile(ROOT / "scripts/converta-deploy.py", copied_driver)
        binding = self.driver._journal_read()["binding"]
        if "durablePersistence" in binding:
            for name in ("durable_persistence_enforcement.py", "durable-runtime-persistence-gate.py"):
                shutil.copyfile(ROOT / "scripts" / name, custody / name)
        materializer.chmod(0o600); copied_driver.chmod(0o600)
        payload.write_bytes("ACEITE TÉCNICO PASS\n".encode("utf-8")); payload.chmod(0o600)
        request = custody / "acceptance-request.private.json"
        request_value = {
            "schemaVersion": 1, "action": "materialize_fixed_current_acceptance",
            "transactionRoot": str(self.transaction),
            "transactionJournal": str(self.transaction / "transaction.v1.private.json"),
            "acceptanceOutput": str(self.transaction / "acceptance.private.txt"),
            "acceptancePayload": str(payload), "acceptancePayloadSha256": sha(payload),
            "driver": str(copied_driver), "driverSha256": sha(copied_driver),
            "binding": {name: binding[name] for name in
                        (("release", "target", "controlPlane", "components", "durablePersistence")
                         if "durablePersistence" in binding else
                         ("release", "target", "controlPlane", "components"))},
        }
        if "durablePersistence" in binding:
            profile = custody / "inbox-operational-continuity-acceptance.v1.json"
            shutil.copyfile(
                ROOT / "config/inbox-operational-continuity-acceptance.v1.json", profile)
            profile.chmod(0o644)
            profile_value = json.loads(profile.read_text())
            evidence_authority = custody / "continuity-test-report.private.json"
            execution_report = custody / "continuity-execution.private.txt"
            markers = {item["id"]: f"PASS isolated:{item['id']}"
                       for item in profile_value["requirements"]}
            execution_report.write_text("\n".join(markers.values()) + "\n")
            execution_report.chmod(0o600)
            tree = subprocess.run(
                ["git", "-C", str(ROOT), "rev-parse", "HEAD^{tree}"], check=True,
                capture_output=True, text=True).stdout.strip()
            put(evidence_authority, {
                "schemaVersion": 2,
                "kind": "CONVERTA_INBOX_CONTINUITY_TEST_RESULTS_V2",
                "executionId": "isolated-deploy-continuity-fixture-v1",
                "release": binding["release"], "target": binding["target"],
                "tree": tree,
                "transactionRoot": str(self.transaction),
                "scope": "isolated-deploy-lifecycle",
                "sourceReports": [{
                    "path": str(execution_report), "sha256": sha(execution_report),
                    "producer": str(copied_driver), "producerSha256": sha(copied_driver),
                    "argv": [sys.executable, "-B", str(copied_driver), "fixture"],
                    "exitCode": 0, "target": binding["target"], "tree": tree,
                }],
                "results": [{
                    "requirement": item["id"], "evidenceClass": "AUTOMATED",
                    "status": "PASS", "scenario": f"fixture:{item['id']}",
                    "sourceReportSha256": sha(execution_report),
                    "evidenceMarker": markers[item["id"]],
                } for item in profile_value["requirements"]],
            })
            evidence = custody / "continuity-evidence.private.json"
            put(evidence, {
                "schemaVersion": 1,
                "kind": "CONVERTA_INBOX_OPERATIONAL_CONTINUITY_EVIDENCE_V1",
                "release": binding["release"], "target": binding["target"],
                "transactionRoot": str(self.transaction),
                "profileSha256": sha(profile),
                "requirements": [{
                    "id": item["id"], "status": "PASS",
                    "evidenceClass": "AUTOMATED",
                    "authority": {"path": str(evidence_authority),
                                  "sha256": sha(evidence_authority)},
                } for item in profile_value["requirements"]],
            })
            request_value.update(
                schemaVersion=2, continuityProfile=str(profile),
                continuityProfileSha256=sha(profile), continuityEvidence=str(evidence),
                continuityEvidenceSha256=sha(evidence))
        put(request, request_value)
        return materializer, request

    @staticmethod
    def run_acceptance_materializer(
        materializer: Path, request: Path,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-B", str(materializer), "--request", str(request),
             "--request-sha256", sha(request)], capture_output=True, text=True)

    def api_only(self) -> FixtureDriver:
        self.inputs = dataclasses.replace(self.inputs, components=("api",))
        self.driver = self._driver()
        return self.driver

    def three_component(self, worker_pm2_override: dict[str, dict[str, Any]] | None = None) -> FixtureDriver:
        stable_worker = self.current / "worker"
        self.stable["worker"] = stable_worker
        for release, target in ((self.rollback, "c" * 40), (self.candidate, self.target)):
            root = self.releases / release
            worker = root / "worker-runtime/dist/whatsapp-web-worker/src"
            worker.mkdir(parents=True)
            (worker / "index.js").write_text(f"worker-{release}\n")
            manifest = json.loads((root / "manifest.json").read_text())
            manifest["components"] = list(deploy.THREE_COMPONENTS)
            manifest["runtimes"]["worker"] = {
                "entrySha256": sha(worker / "index.js"),
            }
            (root / "index.sha256").chmod(0o644)
            (root / "manifest.json").chmod(0o644)
            put(root / "index.sha256", release_index(root), 0o444)
            manifest["indexSha256"] = sha(root / "index.sha256")
            put(root / "manifest.json", manifest, 0o444)

        rollback_runtime = self.releases / self.rollback / "worker-runtime"
        old = self.host.rows[deploy.PROCESS_NAMES["worker"]]
        old_pid = old["pid"]
        old["pm2_env"]["pm_cwd"] = str(rollback_runtime)
        old["pm2_env"]["pm_exec_path"] = str(
            rollback_runtime / "dist/whatsapp-web-worker/src/index.js")
        self.host.process_cwds[old_pid] = rollback_runtime.resolve()

        pm2_bindings: dict[str, dict[str, Any]] = {}
        worker_environment_keys = sorted(json.loads(
            (ROOT / "scripts/pm2-definition-env-allowlist.v1.json").read_text()
        )["components"]["worker"]["common"])
        for role, release, evidence in (
            ("candidate", self.candidate, "1" * 64),
            ("rollback", self.rollback, "2" * 64),
        ):
            release_root = self.releases / release
            runtime = release_root / "worker-runtime"
            definition = {
                "apps": [{
                    "name": deploy.PROCESS_NAMES["worker"],
                    "script": str(stable_worker / "dist/whatsapp-web-worker/src/index.js"),
                    "args": [], "cwd": str(stable_worker), "interpreter": str(self.node),
                    "exec_mode": "fork_mode", "instances": 1, "namespace": "converta",
                    "autorestart": True, "restart_delay": 1000, "kill_timeout": 10000,
                    "listen_timeout": 10000, "wait_ready": False, "node_args": [],
                    "out_file": str(self.base / "worker.out.log"),
                    "error_file": str(self.base / "worker.err.log"), "merge_logs": True,
                    "env": {key: ("production" if key == "NODE_ENV" else f"fixture-{key}")
                            for key in worker_environment_keys},
                }]
            }
            request = self.base / f"worker-{role}.request.private.json"
            source = self.base / f"worker-{role}.source.private.json"
            definition_path = self.base / f"worker-{role}.pm2.private.json"
            put(request, {"schemaVersion": 2, "scope": "isolated-test", "role": role,
                          "component": "worker",
                          "sourceKind": ("canonical-private-config" if role == "candidate" else
                                         "authenticated-proven-definition"),
                          "environmentKeys": worker_environment_keys})
            put(source, {"schemaVersion": 1, "role": role, "component": "worker",
                         "sourceKind": ("canonical-private-config" if role == "candidate" else
                                        "authenticated-proven-definition"),
                         "provenance": {"authority": ("new-release-config" if role == "candidate" else
                                                       "proven-production-definition"),
                                        "evidenceSha256": evidence},
                         "releaseIdentity": {
                             "releaseId": release,
                             "releaseManifestSha256": sha(release_root / "manifest.json"),
                             "componentTreeSha256": sha(release_root / "index.sha256"),
                             "workerEntrySha256": sha(
                                 runtime / "dist/whatsapp-web-worker/src/index.js"),
                         }, "definition": definition})
            put(definition_path, definition)
            pm2_bindings[role] = {
                "request": str(request), "sourceArtifact": str(source),
                "sourceSha256": sha(source), "definition": str(definition_path),
            }

        rollback_root = self.releases / self.rollback
        manifest = json.loads(self.runtime_manifest.read_text())
        manifest["schemaVersion"] = 2
        manifest["workerPm2"] = worker_pm2_override or pm2_bindings
        rollback_common = {
            "releaseId": self.rollback,
            "manifestSha256": sha(rollback_root / "manifest.json"),
            "indexSha256": sha(rollback_root / "index.sha256"),
        }
        manifest["rollbackReleases"]["api"] = {
            **rollback_common,
            "entrySha256": sha(rollback_root / "api-runtime/dist/index.js"),
        }
        manifest["rollbackReleases"]["frontend"] = {
            **rollback_common,
            "entrySha256": sha(
                rollback_root / "frontend-runtime/node_modules/next/dist/bin/next"),
            "buildId": "rollback-build",
        }
        manifest["rollbackReleases"]["worker"] = {
            **rollback_common,
            "entrySha256": sha(
                rollback_root / "worker-runtime/dist/whatsapp-web-worker/src/index.js"),
        }
        put(self.runtime_manifest, manifest)
        operational = self.retirement.operational_state
        state = json.loads(operational.read_text())
        state["immediateRollbackReleases"]["worker"] = self.rollback
        put(operational, state)
        self.retirement = dataclasses.replace(
            self.retirement, operational_state_sha256=sha(operational))
        self.inputs = dataclasses.replace(
            self.inputs, components=deploy.THREE_COMPONENTS,
            runtime_manifest_sha256=sha(self.runtime_manifest), retirement=self.retirement)
        self.driver = self._driver()
        return self.driver

    def worker_only(self) -> FixtureDriver:
        """Use the integral 3/3 payload while selecting only the worker."""
        self.three_component()
        self.inputs = dataclasses.replace(
            self.inputs, components=deploy.WORKER_ONLY_COMPONENTS)
        self.driver = self._driver()
        return self.driver

    def api_worker(self) -> FixtureDriver:
        """Use the integral 3/3 payload while preserving the frontend."""
        self.three_component()
        self.inputs = dataclasses.replace(
            self.inputs, components=deploy.API_WORKER_COMPONENTS)
        self.driver = self._driver()
        return self.driver

    def external_lock(self, path: Path | None = None, *, held: bool = True) -> int:
        source = path or self.lock
        fd = os.open(source, os.O_RDWR | os.O_NOFOLLOW)
        if held:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if fd != deploy.EXTERNAL_LOCK_FD:
            os.dup2(fd, deploy.EXTERNAL_LOCK_FD, inheritable=True)
            os.close(fd)
        else:
            os.set_inheritable(fd, True)
        return deploy.EXTERNAL_LOCK_FD

    def legacy_overlay_finalize(self) -> tuple[FixtureDriver, Path, dict[str, Any]]:
        overlay = self.releases / self.candidate / "api-runtime/.data"
        overlay.mkdir(mode=0o755)
        (overlay / "state.json").write_text("before\n")
        driver = self.api_only(); driver.preflight(); driver.activate(); self.acceptance()
        acceptance_sha = sha(driver.acceptance)

        contract = json.loads(self.generation_contract.read_text())
        contract.pop("privateDataOverlay")
        put(self.generation_contract, contract)
        contract_sha = sha(self.generation_contract)
        put(self.retirement.intent, {"contractSha256": contract_sha})
        self.retirement = replace(self.retirement, intent_sha256=sha(self.retirement.intent))
        self.inputs = replace(self.inputs, retirement=self.retirement)

        journal = json.loads(driver.journal.read_text())
        journal["binding"] = self.inputs.binding()
        journal["preflight"]["release"].pop("privateDataOverlay", None)
        journal["state"] = "FAILED"
        journal["failure"] = "private_data_contract_overlay_missing"
        journal["recoveryAction"] = "finalize"
        journal["saveCount"] = 0
        put(driver.journal, journal)

        info = overlay.lstat()
        manifest = self.base / "private-data-reconciliation.private.json"
        put(manifest, {
            "schemaVersion": 1,
            "kind": deploy.PRIVATE_DATA_RECONCILIATION_KIND,
            "releaseId": self.candidate,
            "targetCommit": self.target,
            "contractSha256": contract_sha,
            "retirementIntentSha256": self.retirement.intent_sha256,
            "transactionRoot": str(self.transaction),
            "overlay": {
                "path": "api-runtime/.data",
                "classification": "PRIVATE_DATA_NEVER_RETIRE",
                "state": "ACTIVE_DEPENDENCY",
                "rootIdentity": {"device": info.st_dev, "inode": info.st_ino},
                "ownerUid": info.st_uid, "groupGid": info.st_gid,
                "mode": stat.S_IMODE(info.st_mode),
            },
            "requiredContinuation": {
                "state": "FAILED", "recoveryAction": "finalize",
                "acceptanceSha256": acceptance_sha, "saveCount": 0,
            },
        })
        self.inputs = replace(
            self.inputs, private_data_reconciliation=manifest,
            private_data_reconciliation_sha256=sha(manifest),
        )
        self.driver = self._driver()
        constants = {
            "LEGACY_0FDEC_RELEASE": self.candidate,
            "LEGACY_0FDEC_TARGET": self.target,
            "LEGACY_0FDEC_CONTRACT_SHA256": contract_sha,
            "LEGACY_0FDEC_RETIREMENT_INTENT_SHA256": self.retirement.intent_sha256,
            "LEGACY_0FDEC_TRANSACTION": self.transaction,
        }
        return self.driver, manifest, constants

    def runtime_cache_finalize(self, *, repo: Path = ROOT, prepare_transaction: bool = True,
                               continuation_control_plane: str | None = None,
                               preserve_retirement: bool = False,
                               acceptance_authority: bool = False,
                               ) -> tuple[FixtureDriver, Path, dict[str, Any]]:
        driver = self.driver
        if prepare_transaction:
            driver.preflight(); driver.activate(); self.acceptance()
        root = self.releases / self.candidate
        paths = sorted(deploy.RUNTIME_CACHE_36B_EXTRAS)
        if acceptance_authority:
            for suffix in ("png", "jpeg"):
                key = f"ed74CacheKey{suffix.upper()}" + "A" * 24
                directory = f"frontend-runtime/.next/cache/images/{key}"
                paths.extend((directory, f"{directory}/14400.ed74-cache-file.{suffix}"))
            paths.sort()
        files = [path for path in paths if path.endswith((".webp", ".png", ".jpeg"))]
        for relative in paths:
            target = root / relative
            if relative in files:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(("cache:" + relative).encode())
                target.chmod(0o644)
            else:
                target.mkdir(parents=True, exist_ok=True)
                target.chmod(0o755)

        if not preserve_retirement:
            contract_sha = sha(self.generation_contract)
            commands = [
                {"ordinal": ordinal, "path": str(path),
                 "argv": ["/usr/bin/rm", "-r", "--", str(path)]}
                for ordinal, path in enumerate((
                    self.base / "build-worktree",
                    self.base / "derived-api-runtime",
                    self.base / "derived-frontend-runtime"), 1)
            ]
            put(self.retirement.intent, {"contractSha256": contract_sha, "commands": commands})
            self.retirement = replace(self.retirement, intent_sha256=sha(self.retirement.intent))
            self.inputs = replace(self.inputs, retirement=self.retirement)

        journal = json.loads(driver.journal.read_text())
        journal["binding"] = self.inputs.binding()
        if not acceptance_authority:
            journal["state"] = "FAILED"
            journal["failure"] = "release_index_inventory"
            journal["recoveryAction"] = "finalize"
            journal["saveCount"] = 0
            put(driver.journal, journal)
        journal_authority = self.base / (
            "acceptance-journal.authenticated.private.json" if acceptance_authority else
            "negative-journal.authenticated.private.json")
        journal_authority.write_bytes(driver.journal.read_bytes())
        journal_authority.chmod(0o600)

        entries: list[dict[str, Any]] = []
        for relative in paths:
            target = root / relative
            info = target.lstat()
            item: dict[str, Any] = {"path": relative, "mode": stat.S_IMODE(info.st_mode)}
            if target.is_dir():
                item["type"] = "directory"
            else:
                item.update(type="file", size=info.st_size, sha256=sha(target))
            entries.append(item)
        manifest = self.base / "runtime-cache-reconciliation.private.json"
        continuation_control_plane = continuation_control_plane or "d" * 40
        payload = {
            "schemaVersion": 1, "kind": deploy.RUNTIME_CACHE_RECONCILIATION_KIND,
            "releaseId": self.candidate, "targetCommit": self.target,
            "transactionRoot": str(self.transaction),
            "indexSha256": sha(root / "index.sha256"),
            "manifestSha256": sha(root / "manifest.json"),
            "retirementIntentSha256": self.retirement.intent_sha256,
            "originalControlPlane": self.control_plane,
            "continuationControlPlane": continuation_control_plane,
            "continuationDriverSha256": sha(ROOT / "scripts/converta-deploy.py"),
            "acceptanceSha256": sha(driver.acceptance), "lockSha256": sha(self.lock),
            "cacheEntries": entries,
        }
        payload["acceptanceJournal" if acceptance_authority else "negativeJournal"] = {
            "path": str(journal_authority), "sha256": sha(journal_authority),
        }
        put(manifest, payload)
        self.inputs = replace(
            self.inputs, runtime_cache_reconciliation=manifest,
            runtime_cache_reconciliation_sha256=sha(manifest))
        self.driver = self._driver(repo)
        if repo == ROOT:
            self.host.control_plane = continuation_control_plane
        constants = {
            "RUNTIME_CACHE_36B_RELEASE": self.candidate,
            "RUNTIME_CACHE_36B_TARGET": self.target,
            "RUNTIME_CACHE_36B_TRANSACTION": self.transaction,
            "RUNTIME_CACHE_36B_INDEX_SHA256": sha(root / "index.sha256"),
            "RUNTIME_CACHE_36B_MANIFEST_SHA256": sha(root / "manifest.json"),
            "RUNTIME_CACHE_36B_INTENT_SHA256": self.retirement.intent_sha256,
            "RUNTIME_CACHE_36B_NEGATIVE_JOURNAL_SHA256": sha(journal_authority),
            "RUNTIME_CACHE_36B_ACCEPTANCE_SHA256": sha(driver.acceptance),
            "RUNTIME_CACHE_36B_LOCK_SHA256": sha(self.lock),
            "RUNTIME_CACHE_36B_EXTRAS": {
                item["path"]: {key: value for key, value in item.items() if key != "path"}
                for item in entries
            },
        }
        if acceptance_authority:
            constants = {
                "RUNTIME_CACHE_ED74_RELEASE": self.candidate,
                "RUNTIME_CACHE_ED74_TARGET": self.target,
                "RUNTIME_CACHE_ED74_TRANSACTION": self.transaction,
                "RUNTIME_CACHE_ED74_INDEX_SHA256": sha(root / "index.sha256"),
                "RUNTIME_CACHE_ED74_MANIFEST_SHA256": sha(root / "manifest.json"),
                "RUNTIME_CACHE_ED74_INTENT_SHA256": self.retirement.intent_sha256,
                "RUNTIME_CACHE_ED74_ACCEPTANCE_JOURNAL_SHA256": sha(journal_authority),
                "RUNTIME_CACHE_ED74_ACCEPTANCE_SHA256": sha(driver.acceptance),
                "RUNTIME_CACHE_ED74_LOCK_SHA256": sha(self.lock),
            }
        return self.driver, manifest, constants


class DriverTests(DeployFixture):
    def test_worker_successor_origin_is_pinned_outside_the_successor_manifest(self) -> None:
        self.assertEqual(deploy.WORKER_PM2_SUCCESSION_ORIGIN, {
            "releaseId": "immutable-ed74c483-external-20261115T162015Z",
            "targetCommit": "ed74c483b35c6cfebbdaa1a0a16e233101c46dd4",
            "controlPlane": "623cb42d1c2da644c15ac2c3a11d32f046e671e0",
            "requests": {
                "candidate": "c1ea9e71652661cc4e25c46fb1355c922c113776b10d20d3be5b2132ed266317",
                "rollback": "8ce314d98535ee6e10eec5879636ef34563e42747da43cdbbf26d7d9c2f1118a",
            },
        })

    def test_worker_source_to_materializer_to_validate_pair_to_successor_preflight(self) -> None:
        """Permanent gate for every producer needed by the 3/3 profile."""
        self.three_component()
        worker_keys = sorted(json.loads(
            (ROOT / "scripts/pm2-definition-env-allowlist.v1.json").read_text()
        )["components"]["worker"]["common"])
        self.assertEqual(17, len(worker_keys))
        producer = self.base / "synthetic-release-producer.py"
        producer.write_text(
            "import json,sys\n"
            "release=sys.argv[sys.argv.index('--release-id')+1]\n"
            "target=sys.argv[sys.argv.index('--target')+1]\n"
            "print(json.dumps({'result':'RELEASE VERIFIED','releaseId':release,'targetCommit':target}))\n"
        )
        bindings: dict[str, dict[str, Any]] = {}
        original_requests: dict[str, dict[str, str]] = {}
        for role, release, target in (
            ("candidate", self.candidate, self.target),
            ("rollback", self.rollback, "c" * 40),
        ):
            root = self.releases / release
            manifest = json.loads((root / "manifest.json").read_text())
            manifest.update(releaseId=release, targetCommit=target)
            (root / "manifest.json").chmod(0o644)
            put(root / "manifest.json", manifest, 0o444)
            request = self.base / f"successor-{role}.request.private.json"
            put(request, {
                "schemaVersion": 2, "scope": "isolated-test", "role": role,
                "component": "worker", "sourceKind": (
                    "canonical-private-config" if role == "candidate" else
                    "authenticated-proven-definition"),
                "environmentKeys": worker_keys,
            })
            environment = {key: f"fixture-{key}" for key in worker_keys}
            environment.update({
                "HOME": "/home/deploy", "LANG": "C.UTF-8", "PATH": "/usr/bin",
                "PM2_HOME": "/home/deploy/.pm2", "PM2_JSON_PROCESSING": "true",
                "PM2_USAGE": "CLI", "PWD": "/historical/worker", "USER": "deploy",
                "re7-whatsapp-web-worker": "{}", "unique_id": f"{role}-fixture",
            })
            source = self.base / f"historical-{role}.private.json"
            put(source, {"apps": [{
                "name": deploy.PROCESS_NAMES["worker"],
                "script": "/historical/worker/dist/whatsapp-web-worker/src/index.js",
                "args": [], "cwd": "/historical/worker", "interpreter": "/usr/bin/node",
                "exec_mode": "fork_mode", "instances": 1, "autorestart": True,
                "out_file": str(self.base / "worker.out.log"),
                "error_file": str(self.base / "worker.err.log"),
                "merge_logs": False, "watch": False, "env": environment,
            }]})
            output = self.base / f"materialized-{role}"
            result = materializer.materialize(materializer.argparse.Namespace(
                role=role, component="worker", target=target, release_id=release,
                release_root=root, deployed_marker_sha256=None,
                producer=producer, producer_sha256=sha(producer),
                control=ROOT / "scripts/pm2-definition-control.py",
                control_sha256=sha(ROOT / "scripts/pm2-definition-control.py"),
                template_request=request, template_request_sha256=sha(request),
                template_source=source, template_source_sha256=sha(source),
                template_source_identity=materializer.physical_identity_literal(
                    materializer.physical_identity(source)), output=output,
            ))
            self.assertEqual("PM2_DEFINITION_BUILT", result["controlResult"])
            projected = json.loads((output / "source.private.json").read_text())
            self.assertEqual(set(worker_keys), set(projected["definition"]["apps"][0]["env"]))
            self.assertNotIn("PWD", projected["definition"]["apps"][0]["env"])
            bindings[role] = {
                "request": str(output / "request.private.json"),
                "sourceArtifact": str(output / "source.private.json"),
                "sourceSha256": sha(output / "source.private.json"),
                "definition": str(output / "definition.private.json"),
            }
            old = self.base / f"original-{role}.request.private.json"
            put(old, {"preserved": True, "role": role})
            original_requests[role] = {"path": str(old), "sha256": sha(old)}

        runtime = json.loads(self.runtime_manifest.read_text())
        runtime["workerPm2"] = bindings
        rollback_manifest = self.releases / self.rollback / "manifest.json"
        for identity in runtime["rollbackReleases"].values():
            identity["manifestSha256"] = sha(rollback_manifest)

        authorities: dict[str, dict[str, str]] = {}
        for name in ("exportReceipt", "transferReceipt", "installationReceipt"):
            path = self.base / f"{name}.private.json"
            put(path, {"releaseId": self.candidate, "packageSha256": "9" * 64})
            authorities[name] = {"path": str(path), "sha256": sha(path)}
        succession = self.base / "control-plane-succession.private.json"
        put(succession, {
            "schemaVersion": 1, "kind": "WORKER_PM2_CONTROL_PLANE_SUCCESSION",
            "originalControlPlane": "6" * 40, "successorControlPlane": self.control_plane,
            "releaseId": self.candidate, "targetCommit": self.target,
            "packageSha256": "9" * 64, "authorities": authorities,
            "originalRequests": original_requests,
            "successorBindings": {
                role: {
                    key: {"path": value, "sha256": sha(Path(value))}
                    for key, value in {
                        "request": binding["request"],
                        "sourceArtifact": binding["sourceArtifact"],
                        "definition": binding["definition"],
                    }.items()
                } for role, binding in bindings.items()
            },
            "scripts": {
                "deploy": sha(ROOT / "scripts/converta-deploy.py"),
                "materializer": sha(ROOT / "scripts/pm2-binding-materialize.py"),
                "control": sha(ROOT / "scripts/pm2-definition-control.py"),
                "allowlist": sha(ROOT / "scripts/pm2-definition-env-allowlist.v1.json"),
            },
        })
        runtime["schemaVersion"] = 3
        runtime["controlPlaneSuccessionSha256"] = sha(succession)
        put(self.runtime_manifest, runtime)
        self.inputs = dataclasses.replace(
            self.inputs, runtime_manifest_sha256=sha(self.runtime_manifest),
            control_plane_succession=deploy.ControlPlaneSuccessionBinding(
                succession, sha(succession)))
        self.driver = self._driver()
        fixture_origin = {
            "releaseId": self.candidate, "targetCommit": self.target,
            "controlPlane": "6" * 40,
            "requests": {role: binding["sha256"] for role, binding in original_requests.items()},
        }
        # An unrelated origin is rejected by the real consumer before the
        # synthetic authority is substituted for this isolated fixture.
        with self.assertRaisesRegex(deploy.Denied, "control_plane_succession_identity"):
            self.driver._authenticated_runtime_manifest()
        with patch.object(deploy, "WORKER_PM2_SUCCESSION_ORIGIN", fixture_origin):
            self.driver.preflight()
            self.assertEqual("PREFLIGHT_PASS", self.driver._journal_read()["state"])

            # The manifest cannot replace an original sealed request while
            # retaining its self-declared binding.
            original_candidate = Path(original_requests["candidate"]["path"])
            original_candidate.write_text(original_candidate.read_text() + " ")
            with self.assertRaisesRegex(deploy.Denied, "original_request"):
                self._driver()._authenticated_runtime_manifest()
            original_candidate.write_text(original_candidate.read_text()[:-1])

            # The same chain must stop on any successor artifact drift.
            candidate_request = Path(bindings["candidate"]["request"])
            candidate_request.write_text(candidate_request.read_text() + " ")
            with self.assertRaisesRegex(deploy.Denied, "control_plane_succession"):
                self._driver()._authenticated_runtime_manifest()
            candidate_request.write_text(candidate_request.read_text()[:-1])

            # A later finalize checkout cannot retroactively change the driver
            # sealed by the historical worker PM2 succession. Without a cache
            # successor this difference must still fail closed.
            historical_blob = "# historical authenticated deploy driver\\n"
            self.host.committed_driver = historical_blob
            historical_manifest = json.loads(succession.read_text())
            historical_manifest["scripts"]["deploy"] = hashlib.sha256(
                historical_blob.encode()).hexdigest()
            put(succession, historical_manifest)
            runtime = json.loads(self.runtime_manifest.read_text())
            runtime["controlPlaneSuccessionSha256"] = sha(succession)
            put(self.runtime_manifest, runtime)
            self.inputs = dataclasses.replace(
                self.inputs, runtime_manifest_sha256=sha(self.runtime_manifest),
                control_plane_succession=deploy.ControlPlaneSuccessionBinding(
                    succession, sha(succession)))
            with self.assertRaisesRegex(deploy.Denied, "control_plane_succession_script:deploy"):
                self._driver()._authenticated_runtime_manifest()

            # Only a SHA-bound runtime cache continuation permits the historic
            # deploy blob, while current checkout identity is checked later.
            cache = self.base / "cache-succession.private.json"
            put(cache, {
                "schemaVersion": 1, "kind": deploy.RUNTIME_CACHE_RECONCILIATION_KIND,
                "releaseId": self.candidate, "targetCommit": self.target,
                "transactionRoot": str(self.transaction),
                "indexSha256": "a" * 64, "manifestSha256": "b" * 64,
                "retirementIntentSha256": "c" * 64,
                "originalControlPlane": self.control_plane,
                "continuationControlPlane": "d" * 40,
                "continuationDriverSha256": "e" * 64,
                "negativeJournal": {"path": str(self.driver.journal), "sha256": "f" * 64},
                "acceptanceSha256": "1" * 64, "lockSha256": "2" * 64,
                "cacheEntries": [],
            })
            self.inputs = dataclasses.replace(
                self.inputs, runtime_cache_reconciliation=cache,
                runtime_cache_reconciliation_sha256=sha(cache))
            self.assertEqual(self._driver()._authenticated_runtime_manifest()["schemaVersion"], 3)
            self.host.committed_driver = "# wrong historical deploy driver\\n"
            with self.assertRaisesRegex(deploy.Denied, "control_plane_succession_script:deploy"):
                self._driver()._authenticated_runtime_manifest()
            self.host.committed_driver = historical_blob
            self.inputs = dataclasses.replace(
                self.inputs, runtime_cache_reconciliation_sha256="0" * 64)
            with self.assertRaisesRegex(deploy.Denied, "runtime_cache_reconciliation_identity"):
                self._driver()._authenticated_runtime_manifest()

    def test_successor_accepts_only_closed_legacy_worker_rollback_authority(self) -> None:
        self.three_component()
        release = "immutable-legacy-worker-rollback"
        root = self.releases / release
        source = self.releases / self.rollback / "worker-runtime"
        shutil.copytree(source, root / "worker-runtime")
        entry_relative = "worker-runtime/dist/whatsapp-web-worker/src/index.js"
        entry = root / entry_relative
        index = root / "release-index.json"
        put(index, {"schemaVersion": 1, "targetCommit": "d" * 40,
                    "entries": [{"path": entry_relative, "type": "file", "mode": 0o644,
                                 "size": entry.stat().st_size, "sha256": sha(entry)}],
                    })
        manifest = root / "release-manifest.json"
        put(manifest, {
            "schemaVersion": 1, "releaseId": release, "targetCommit": "d" * 40,
            "components": ["api", "frontend", "worker"],
            "runtimeIndexSha256": sha(index), "workerEntrypoint": entry_relative,
            "workerEntrypointSha256": sha(entry),
        })
        identity = {
            "releaseId": release, "manifestSha256": sha(manifest),
            "indexSha256": sha(index), "entrySha256": sha(entry),
            "authorityKind": "legacy-enumerated-release",
            "manifestName": "release-manifest.json", "indexName": "release-index.json",
        }
        self.assertEqual((root / "worker-runtime").resolve(),
                         self.driver._rollback_release("worker", identity).resolve())
        identity["manifestName"] = "manifest.json"
        with self.assertRaises(deploy.Denied):
            self.driver._rollback_release("worker", identity)

    def test_existing_empty_free_lock_is_adopted_and_terminally_released(self) -> None:
        self.lock.write_bytes(b"")
        self.lock.chmod(0o600)
        original = self.lock.stat()
        self.driver.preflight()
        self.driver.activate()
        adopted = self.lock.stat()
        self.assertEqual((adopted.st_dev, adopted.st_ino),
                         (original.st_dev, original.st_ino))
        expected = deploy.FIXED_CURRENT_LOCK_PREFIX + hashlib.sha256(json.dumps(
            self.driver._journal_read()["binding"], sort_keys=True).encode()).hexdigest().encode() + b"\n"
        self.assertEqual(self.lock.read_bytes(), expected)
        self.assertEqual(self.driver._journal_read()["lockDigest"], sha(self.lock))
        self.acceptance()
        self.driver.finalize()
        self.assertEqual(self.driver._journal_read()["state"], "DEPLOYED_SANITIZED")
        self.assertFalse(self.lock.exists())

    def test_existing_empty_occupied_lock_denies_before_operational_effects(self) -> None:
        self.lock.write_bytes(b"")
        self.lock.chmod(0o600)
        fd = os.open(self.lock, os.O_RDWR | os.O_NOFOLLOW)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            self.driver.preflight()
            with self.assertRaisesRegex(deploy.Denied, "global_lock_active"):
                self.driver.activate()
        finally:
            os.close(fd)
        self.assertEqual(self.lock.read_bytes(), b"")
        self.assertFalse(any(event.startswith("PM2:") for event in self.host.events))

    def test_existing_empty_lock_inode_replacement_denies_before_operational_effects(self) -> None:
        self.lock.write_bytes(b"")
        self.lock.chmod(0o600)
        self.driver.preflight()
        replacement = self.base / "replacement.lock"
        replacement.write_bytes(b"")
        replacement.chmod(0o600)

        def replace_after_observation(name: str) -> None:
            if name == "existing_empty_lock_observed":
                os.replace(replacement, self.lock)

        with patch.object(self.driver, "_failpoint", side_effect=replace_after_observation):
            with self.assertRaisesRegex(deploy.Denied, "global_lock_changed"):
                self.driver.activate()
        self.assertEqual(self.lock.read_bytes(), b"")
        self.assertFalse(any(event.startswith("PM2:") for event in self.host.events))

    def test_terminal_retirement_sentinel_is_authenticated_and_adopted_in_place(self) -> None:
        _, sentinel = self.terminal_retirement_sentinel()
        original = self.lock.stat()
        self.driver.preflight()
        authenticate = self.driver._authenticate_retirement_sentinel_closure

        def prove_flock_scope(raw: bytes) -> dict[str, Any]:
            probe = os.open(self.lock, os.O_RDWR | os.O_NOFOLLOW)
            try:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
            finally:
                os.close(probe)
            return authenticate(raw)

        with patch.object(self.driver, "_authenticate_retirement_sentinel_closure",
                          side_effect=prove_flock_scope):
            self.driver.activate()
        adopted = self.lock.stat()
        self.assertEqual((adopted.st_dev, adopted.st_ino),
                         (original.st_dev, original.st_ino))
        self.assertNotEqual(self.lock.read_bytes(), sentinel)
        self.assertTrue(self.lock.read_bytes().startswith(deploy.FIXED_CURRENT_LOCK_PREFIX))
        transition = self.driver._journal_read()["lockTransition"]
        self.assertEqual(transition["state"], "BOUND")
        self.assertEqual(transition["adoptedRetirementSentinel"]["sentinelIntentSha256"],
                         sentinel.decode().strip())

    def test_interrupted_terminal_sentinel_adoption_restores_same_inode_and_bytes(self) -> None:
        _, sentinel = self.terminal_retirement_sentinel()
        original = self.lock.stat()
        self.driver.preflight()
        self.driver.failpoints.add("after_lock_binding_fsync")
        with self.assertRaisesRegex(deploy.Denied, "injected:after_lock_binding_fsync"):
            self.driver.activate()
        self.assertNotEqual(self.lock.read_bytes(), sentinel)
        self.driver.failpoints.clear()
        self.driver.rollback()
        restored = self.lock.stat()
        self.assertEqual((restored.st_dev, restored.st_ino),
                         (original.st_dev, original.st_ino))
        self.assertEqual(self.lock.read_bytes(), sentinel)
        journal = self.driver._journal_read()
        self.assertEqual(journal["rollback"]["result"], "RETIREMENT_SENTINEL_RESTORED")
        self.assertFalse(any(event.startswith("PM2:") for event in self.host.events))

    def test_terminal_sentinel_recovers_pending_before_first_write(self) -> None:
        _, sentinel = self.terminal_retirement_sentinel()
        original = self.lock.stat()
        self.driver.preflight()
        self.driver.failpoints.add("after_lock_transition_pending")
        with self.assertRaisesRegex(deploy.Denied, "injected:after_lock_transition_pending"):
            self.driver.activate()
        pending = self.driver._journal_read()
        self.assertEqual(pending["lockTransition"]["state"], "PENDING")
        self.assertEqual(self.lock.read_bytes(), sentinel)
        self.driver.failpoints.clear()
        self.driver.rollback()
        restored = self.lock.stat()
        self.assertEqual((restored.st_dev, restored.st_ino),
                         (original.st_dev, original.st_ino))
        self.assertEqual(self.lock.read_bytes(), sentinel)
        recovered = self.driver._journal_read()
        self.assertEqual(recovered["lockTransition"]["state"], "ROLLED_BACK")
        self.assertEqual(recovered["rollback"]["result"], "RETIREMENT_SENTINEL_RESTORED")
        self.assertFalse(any(event.startswith("PM2:") for event in self.host.events))

    def test_terminal_sentinel_recovers_interrupted_restoration(self) -> None:
        _, sentinel = self.terminal_retirement_sentinel()
        original = self.lock.stat()
        self.driver.preflight()
        self.driver.failpoints.add("after_lock_binding_fsync")
        with self.assertRaisesRegex(deploy.Denied, "injected:after_lock_binding_fsync"):
            self.driver.activate()
        self.driver.failpoints.clear()
        self.driver.failpoints.add("after_lock_sentinel_restore_fsync")
        with self.assertRaisesRegex(deploy.Denied, "injected:after_lock_sentinel_restore_fsync"):
            self.driver.rollback()
        interrupted = self.lock.stat()
        self.assertEqual((interrupted.st_dev, interrupted.st_ino),
                         (original.st_dev, original.st_ino))
        self.assertEqual(self.lock.read_bytes(), sentinel)
        self.assertNotEqual(self.driver._journal_read()["lockTransition"]["state"], "ROLLED_BACK")
        self.driver.failpoints.clear()
        self.driver.rollback()
        recovered = self.driver._journal_read()
        self.assertEqual(recovered["lockTransition"]["state"], "ROLLED_BACK")
        self.assertEqual(recovered["rollback"]["result"], "RETIREMENT_SENTINEL_RESTORED")
        self.assertEqual(self.lock.read_bytes(), sentinel)
        self.assertEqual((self.lock.stat().st_dev, self.lock.stat().st_ino),
                         (original.st_dev, original.st_ino))
        self.assertFalse(any(event.startswith("PM2:") for event in self.host.events))

    def test_terminal_sentinel_pending_recovery_rejects_unknown_content(self) -> None:
        self.terminal_retirement_sentinel()
        self.driver.preflight()
        self.driver.failpoints.add("after_lock_transition_pending")
        with self.assertRaisesRegex(deploy.Denied, "injected:after_lock_transition_pending"):
            self.driver.activate()
        self.lock.write_bytes(b"unknown-retirement-sentinel\n")
        self.driver.failpoints.clear()
        with self.assertRaisesRegex(deploy.Denied, "global_lock_recovery_content"):
            self.driver.rollback()
        self.assertEqual(self.lock.read_bytes(), b"unknown-retirement-sentinel\n")
        self.assertFalse(any(event.startswith("PM2:") for event in self.host.events))

    def test_terminal_retirement_sentinel_drift_denies_before_operational_effects(self) -> None:
        manifest, sentinel = self.terminal_retirement_sentinel()
        original = self.lock.stat()
        value = json.loads(manifest.read_text())
        receipt = Path(value["closure"]["chain"][-1]["receipt"]["path"])
        receipt.write_bytes(receipt.read_bytes() + b"\n")
        self.driver.preflight()
        with self.assertRaisesRegex(deploy.Denied, "retirement_sentinel_closure"):
            self.driver.activate()
        current = self.lock.stat()
        self.assertEqual((current.st_dev, current.st_ino),
                         (original.st_dev, original.st_ino))
        self.assertEqual(self.lock.read_bytes(), sentinel)
        self.assertFalse(any(event.startswith("PM2:") for event in self.host.events))

    def test_terminal_retirement_sentinel_without_binding_denies(self) -> None:
        _, sentinel = self.terminal_retirement_sentinel()
        self.inputs = dataclasses.replace(self.inputs, retirement_sentinel_closure=None)
        self.driver = self._driver()
        self.driver.preflight()
        with self.assertRaisesRegex(deploy.Denied, "retirement_sentinel_closure_required"):
            self.driver.activate()
        self.assertEqual(self.lock.read_bytes(), sentinel)
        self.assertFalse(any(event.startswith("PM2:") for event in self.host.events))

    def test_terminal_retirement_sentinel_occupied_or_crossed_closure_denies(self) -> None:
        _, sentinel = self.terminal_retirement_sentinel()
        self.driver.preflight()
        fd = os.open(self.lock, os.O_RDWR | os.O_NOFOLLOW)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            with self.assertRaisesRegex(deploy.Denied, "global_lock_active"):
                self.driver.activate()
        finally:
            os.close(fd)
        self.assertEqual(self.lock.read_bytes(), sentinel)
        self.assertFalse(any(event.startswith("PM2:") for event in self.host.events))

        # A different terminal intent cannot consume the authenticated closure.
        self.transaction.unlink(missing_ok=True) if self.transaction.is_file() else None
        if self.transaction.is_dir():
            for child in self.transaction.iterdir():
                child.unlink()
            self.transaction.rmdir()
        self.lock.write_bytes(("e" * 64 + "\n").encode())
        self.driver = self._driver()
        self.driver.preflight()
        with self.assertRaisesRegex(deploy.Denied, "retirement_sentinel_content"):
            self.driver.activate()
        self.assertEqual(self.lock.read_bytes(), ("e" * 64 + "\n").encode())
        self.assertFalse(any(event.startswith("PM2:") for event in self.host.events))

    def test_existing_lock_with_unexpected_content_denies_before_operational_effects(self) -> None:
        self.lock.write_text("unexpected\n")
        self.lock.chmod(0o600)
        original = self.lock.read_bytes()
        self.driver.preflight()
        with self.assertRaisesRegex(deploy.Denied, "global_lock_active"):
            self.driver.activate()
        self.assertEqual(self.lock.read_bytes(), original)
        self.assertFalse(any(event.startswith("PM2:") for event in self.host.events))

    def test_frontend_only_binding_denies_fixed_current_and_independent_retirement(self) -> None:
        value = b"CONVERTA_FRONTEND_ONLY_V1:" + b"a" * 64 + b"\n"
        self.lock.write_bytes(value)
        self.lock.chmod(0o600)
        self.driver.preflight()
        with self.assertRaisesRegex(deploy.Denied, "global_lock_active"):
            self.driver.activate()
        with self.assertRaisesRegex(retirement.Denied, "lock_bound_frontend_only"):
            retirement.acquire_existing_lock(self.lock)
        self.assertEqual(self.lock.read_bytes(), value)
        self.assertFalse(any(event.startswith("PM2:") for event in self.host.events))

    def test_adopted_lock_excludes_second_driver_acquisition_during_acceptance_window(self) -> None:
        self.lock.write_bytes(b"")
        self.lock.chmod(0o600)
        self.driver.preflight()
        self.driver.activate()
        restarts = [event for event in self.host.events if event.startswith("PM2:")]
        second_inputs = dataclasses.replace(
            self.inputs, transaction_root=self.base / "second-transaction")
        second = FixtureDriver(
            second_inputs, host=self.host, repo=ROOT, releases=self.releases,
            stable=self.stable, lock=self.lock, dump=self.dump, pm2=self.pm2,
            clock=lambda: 1234567890.0,
        )
        second.failpoints = set()
        with self.assertRaisesRegex(deploy.Denied, "global_lock_active"):
            second._acquire_lock({"binding": second.inputs.binding()})
        with self.assertRaisesRegex(retirement.Denied, "lock_bound_fixed_current"):
            retirement.acquire_existing_lock(self.lock)
        with self.assertRaisesRegex(capacity.Denied, "LOCK_BOUND_FIXED_CURRENT"):
            capacity.acquire_lock(self.lock)
        self.assertEqual([event for event in self.host.events if event.startswith("PM2:")],
                         restarts)
        self.assertEqual(self.driver._journal_read()["state"], "AWAITING_ACCEPTANCE")

    def test_failure_after_adoption_has_durable_zero_effect_rollback(self) -> None:
        self.lock.write_bytes(b"")
        self.lock.chmod(0o600)
        original = self.lock.stat()
        self.driver.preflight()
        self.driver.failpoints.add("after_lock_binding_fsync")
        with self.assertRaisesRegex(deploy.Denied, "injected:after_lock_binding_fsync"):
            self.driver.activate()
        current = self.lock.stat()
        self.assertEqual((current.st_dev, current.st_ino),
                         (original.st_dev, original.st_ino))
        expected = deploy.FIXED_CURRENT_LOCK_PREFIX + hashlib.sha256(json.dumps(
            self.driver._journal_read()["binding"], sort_keys=True).encode()).hexdigest().encode() + b"\n"
        self.assertEqual(self.lock.read_bytes(), expected)
        journal = self.driver._journal_read()
        self.assertEqual(journal["state"], "ACTIVATING")
        self.assertEqual(journal["lockTransition"]["state"], "PENDING")
        self.assertEqual(journal["lockDigest"], sha(self.lock))
        with self.assertRaisesRegex(deploy.Denied, "activate_state"):
            self.driver.activate()
        self.assertFalse(any(event.startswith("PM2:") for event in self.host.events))
        self.driver.failpoints.clear()
        self.driver.rollback()
        recovered = self.driver._journal_read()
        self.assertEqual(recovered["state"], "ROLLED_BACK")
        self.assertEqual(recovered["lockTransition"]["state"], "ROLLED_BACK")
        self.assertEqual(recovered["rollback"]["result"], "EMPTY_SENTINEL_RESTORED")
        self.assertEqual(self.lock.read_bytes(), b"")
        self.assertEqual((self.lock.stat().st_dev, self.lock.stat().st_ino),
                         (original.st_dev, original.st_ino))

    def test_adoption_recovery_denies_replaced_lock_identity(self) -> None:
        self.lock.write_bytes(b"")
        self.lock.chmod(0o600)
        self.driver.preflight()
        self.driver.failpoints.add("after_lock_binding_fsync")
        with self.assertRaisesRegex(deploy.Denied, "injected:after_lock_binding_fsync"):
            self.driver.activate()
        original = self.lock
        replacement = self.base / "replacement-bound.lock"
        replacement.write_bytes(original.read_bytes())
        replacement.chmod(0o600)
        os.replace(replacement, original)
        replacement_identity = (original.stat().st_dev, original.stat().st_ino)
        self.driver.failpoints.clear()
        with self.assertRaisesRegex(deploy.Denied, "global_lock_recovery_identity"):
            self.driver.rollback()
        self.assertEqual((original.stat().st_dev, original.stat().st_ino),
                         replacement_identity)
        journal = self.driver._journal_read()
        self.assertEqual(journal["state"], "FAILED")
        self.assertEqual(journal["recoveryAction"], "rollback")
        self.assertFalse(any(event.startswith("PM2:") for event in self.host.events))

    def test_api_only_passes_and_preserves_frontend_and_worker(self) -> None:
        driver = self.api_only()
        frontend_before = driver._process_snapshot(
            self.host.rows[deploy.PROCESS_NAMES["frontend"]], "frontend",
            self.stable["frontend"].resolve())
        worker_before = driver._worker(list(self.host.rows.values()))
        frontend_target = os.readlink(self.stable["frontend"])
        driver.preflight(); driver.activate()
        mutations = [event for event in self.host.events if event.startswith("PM2:")]
        self.assertEqual(mutations, ["PM2:restart re7-whatsapp-agent"])
        self.assertEqual(os.readlink(self.stable["frontend"]), frontend_target)
        journal = driver._journal_read()
        self.assertEqual(journal["candidate"]["processes"]["frontend"], frontend_before)
        self.assertEqual(journal["candidate"]["worker"], worker_before)
        self.assertEqual(journal["state"], "AWAITING_ACCEPTANCE")
        self.assertEqual(journal["saveCount"], 0)
        self.assertFalse((driver.release_root / "DEPLOYED").exists())

    def test_api_only_denies_frontend_pid_restart_symlink_or_listener_drift(self) -> None:
        for drift in ("pid", "restart", "symlink", "listener"):
            with self.subTest(drift=drift):
                self.tearDown(); self.setUp()
                driver = self.api_only(); driver.preflight()
                frontend = self.host.rows[deploy.PROCESS_NAMES["frontend"]]
                if drift == "pid":
                    old_pid = frontend["pid"]
                    frontend["pid"] = 98
                    self.host.process_cwds[98] = self.host.process_cwds.pop(old_pid)
                elif drift == "restart":
                    frontend["pm2_env"]["restart_time"] += 1
                elif drift == "symlink":
                    self.stable["frontend"].unlink()
                    os.symlink(self.releases / self.candidate / deploy.RUNTIME_DIR["frontend"],
                               self.stable["frontend"])
                else:
                    self.host.wait_fail = "frontend"
                with self.assertRaises(deploy.Denied):
                    driver.activate()
                self.assertFalse(any("re7-admin-front" in event
                                     for event in self.host.events if event.startswith("PM2:")))
                self.assertEqual(self.host.save_calls, 0)

    def test_api_only_denies_worker_drift_without_restarting_preserved_processes(self) -> None:
        driver = self.api_only(); driver.preflight()
        self.host.rows[deploy.PROCESS_NAMES["worker"]]["pm2_env"]["restart_time"] += 1
        with self.assertRaisesRegex(deploy.Denied, "pre_activation_worker_drift"):
            driver.activate()
        self.assertFalse(any(name in event for event in self.host.events
                             for name in ("re7-admin-front", "re7-whatsapp-web-worker")))

    def test_api_only_delayed_api_listener_passes_after_three_samples(self) -> None:
        driver = self.api_only(); self.host.wait_samples = 7
        driver.preflight(); driver.activate()
        report = json.loads((self.transaction / "activate-api.report.private.json").read_text())
        self.assertEqual(report["stableSamples"], 3)
        self.assertEqual(report["sampleCount"], 7)

    def test_api_only_readiness_failure_rolls_back_only_api(self) -> None:
        driver = self.api_only(); self.host.wait_fail = "api"
        driver.preflight()
        with self.assertRaisesRegex(deploy.Denied, "READINESS_TIMEOUT:api:3001"):
            driver.activate()
        mutations = [event for event in self.host.events if event.startswith("PM2:")]
        self.assertEqual(mutations, ["PM2:restart re7-whatsapp-agent",
                                     "PM2:restart re7-whatsapp-agent"])
        self.assertFalse(any("re7-admin-front" in event for event in mutations))
        self.assertEqual(driver._journal_read()["state"], "ROLLED_BACK")

    def test_api_only_finalize_saves_once_validates_all_processes_and_retires(self) -> None:
        driver = self.api_only(); driver.preflight(); driver.activate(); self.acceptance()
        driver.finalize()
        journal = driver._journal_read()
        self.assertEqual(journal["state"], "DEPLOYED_SANITIZED")
        self.assertEqual(journal["components"], ["api"])
        self.assertEqual(journal["saveCount"], 1)
        self.assertEqual(self.host.save_calls, 1)
        self.assertEqual(self.host.retirement_calls, 1)
        marker = deploy.read_json(driver.release_root / "DEPLOYED")
        self.assertEqual(marker["components"], ["api"])
        self.assertEqual(stat.S_IMODE((driver.release_root / "DEPLOYED").stat().st_mode), 0o600)
        graph = deploy.read_json(self.transaction / "generation-release-graph.final.private.json")
        self.assertEqual(graph["activeReleases"], sorted([self.candidate, self.rollback]))

    def test_api_only_preserves_predecessor_still_selected_by_worker(self) -> None:
        self.enable_durable_persistence()
        api_worker_predecessor = "immutable-b6-api-worker"
        self._release(api_worker_predecessor, "b6-build", "d" * 40)
        predecessor_root = self.releases / api_worker_predecessor
        worker_runtime = predecessor_root / "worker-runtime"
        (worker_runtime / "dist").mkdir(parents=True)
        (worker_runtime / "dist/index.js").write_text("worker-b6\n")

        self.stable["api"].unlink()
        os.symlink(predecessor_root / "api-runtime", self.stable["api"])
        self.stable["worker"] = self.current / "worker"
        os.symlink(worker_runtime, self.stable["worker"])

        api_row = self.host.rows[deploy.PROCESS_NAMES["api"]]
        self.host.process_cwds[api_row["pid"]] = (predecessor_root / "api-runtime").resolve()
        worker_row = self.host.rows[deploy.PROCESS_NAMES["worker"]]
        worker_row["pm2_env"]["pm_cwd"] = str(self.stable["worker"])
        worker_row["pm2_env"]["pm_exec_path"] = str(
            self.stable["worker"] / "dist/index.js")
        self.host.process_cwds[worker_row["pid"]] = worker_runtime.resolve()
        put(self.dump, list(self.host.rows.values()))

        runtime = deploy.read_json(self.runtime_manifest)
        predecessor_common = {
            "releaseId": api_worker_predecessor,
            "manifestSha256": sha(predecessor_root / "manifest.json"),
            "indexSha256": sha(predecessor_root / "index.sha256"),
        }
        runtime["schemaVersion"] = 5
        runtime["predecessorReleases"] = {
            "api": {**predecessor_common,
                    "entrySha256": sha(predecessor_root / "api-runtime/dist/index.js")},
            "frontend": dict(runtime["rollbackReleases"]["frontend"]),
        }
        put(self.runtime_manifest, runtime)

        operational = deploy.read_json(self.retirement.operational_state)
        operational["activeReleases"] = [api_worker_predecessor, self.rollback]
        operational["installedVerifiedReleases"] = sorted(set(
            operational["installedVerifiedReleases"] + [api_worker_predecessor, self.rollback]))
        operational["observations"]["currentLinks"] = [
            {"path": str(path), "target": str(path.resolve())}
            for path in self.stable.values()
        ]
        operational["observations"]["pm2"]["fingerprintSha256"] = \
            FixtureDriver._retirement_pm2_fingerprint(list(self.host.rows.values()))
        operational["observations"]["dump"] = {
            "path": str(self.dump), "sha256": sha(self.dump)}
        put(self.retirement.operational_state, operational)
        self.retirement = dataclasses.replace(
            self.retirement,
            operational_state_sha256=sha(self.retirement.operational_state),
        )
        self.inputs = dataclasses.replace(
            self.inputs,
            runtime_manifest_sha256=sha(self.runtime_manifest),
            retirement=self.retirement,
        )
        driver = self.api_only()
        contract_before = self.generation_contract.read_bytes()

        driver.preflight(); driver.activate()
        materializer, request = self.acceptance_materializer_request()
        completed = self.run_acceptance_materializer(materializer, request)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        driver.finalize()

        journal = driver._journal_read()
        graph = deploy.read_json(
            self.transaction / "generation-release-graph.final.private.json")
        self.assertEqual(journal["state"], "DEPLOYED_SANITIZED")
        self.assertEqual(journal["saveCount"], 1)
        self.assertEqual(self.host.save_calls, 1)
        self.assertEqual(self.host.retirement_calls, 1)
        self.assertEqual(graph["activeReleases"], sorted([
            self.candidate, self.rollback, api_worker_predecessor]))
        self.assertEqual(graph["immediateRollbackReleases"], {
            "api": api_worker_predecessor, "frontend": self.rollback})
        self.assertIn(api_worker_predecessor, graph["rollbackReleases"])
        self.assertEqual((self.stable["frontend"]).resolve(),
                         self.releases / self.rollback / "frontend-runtime")
        self.assertEqual((self.stable["worker"]).resolve(), worker_runtime)
        self.assertEqual(self.generation_contract.read_bytes(), contract_before)
        self.assertEqual(
            deploy.read_json(driver.release_root / "DEPLOYED")["components"], ["api"])

    def test_api_only_external_retirement_rechecked_before_restart_and_save(self) -> None:
        intent = deploy.read_json(self.retirement.intent)
        put(self.retirement.intent, {**intent, "externalHandoff": {"path": "fixture", "sha256": "f" * 64}})
        self.retirement = dataclasses.replace(self.retirement, intent_sha256=sha(self.retirement.intent))
        self.inputs = dataclasses.replace(self.inputs, retirement=self.retirement)
        driver = self.api_only()
        actual_run = self.host.run
        checks = []
        admitted = False

        def run(command, **kwargs):
            if command[2:3] != ["check-external-retirement"]:
                return actual_run(command, **kwargs)
            checks.append(command)
            if not admitted:
                return subprocess.CompletedProcess(command, 2, "", "external proof missing")
            report = {"result": "EXTERNAL_RETIREMENT_READY", "releaseId": self.candidate,
                      "targetCommit": self.target, "intentSha256": sha(self.retirement.intent),
                      "installedPath": str(driver.release_root),
                      "manifestSha256": sha(driver.release_root / "manifest.json"),
                      "indexSha256": sha(driver.release_root / "index.sha256")}
            return subprocess.CompletedProcess(command, 0, json.dumps(report), "")

        self.host.run = run
        with self.assertRaisesRegex(deploy.Denied, "external_retirement_verification"):
            driver.preflight()
        self.assertFalse(self.transaction.exists())
        admitted = True
        driver.preflight()
        admitted = False
        with self.assertRaisesRegex(deploy.Denied, "external_retirement_verification"):
            driver.activate()
        self.assertFalse(self.lock.exists())
        self.assertFalse(any(event.startswith("PM2:") for event in self.host.events))
        admitted = True
        driver.activate(); self.acceptance()
        admitted = False
        with self.assertRaisesRegex(deploy.Denied, "external_retirement_verification"):
            driver.finalize()
        self.assertEqual(self.host.save_calls, 0)
        admitted = True
        driver.finalize()
        self.assertEqual(driver._journal_read()["state"], "DEPLOYED_SANITIZED")
        self.assertEqual(self.host.save_calls, 1)
        self.assertEqual(self.host.retirement_calls, 1)
        self.assertEqual(len(checks), 6)

    def test_api_only_release_roles_preserve_unaffected_frontend(self) -> None:
        driver = self.api_only(); driver.preflight(); driver.activate()
        journal = driver._journal_read()
        frontend_release = "immutable-frontend-preserved"
        self._release(frontend_release, "frontend-preserved-build", "e" * 40)
        self.stable["frontend"].unlink()
        os.symlink(self.releases / frontend_release / "frontend-runtime",
                   self.stable["frontend"])
        frontend_row = self.host.rows[deploy.PROCESS_NAMES["frontend"]]
        self.host.process_cwds[frontend_row["pid"]] = \
            (self.releases / frontend_release / "frontend-runtime").resolve()
        journal["previous"]["releases"]["frontend"] = frontend_release
        operational = deploy.read_json(self.retirement.operational_state)
        operational["activeReleases"] = [self.rollback, frontend_release]
        put(self.retirement.operational_state, operational)
        binding = dataclasses.replace(
            self.retirement,
            operational_state_sha256=sha(self.retirement.operational_state),
        )
        final_path, _ = driver._retirement_final_operational(binding, journal)
        final = deploy.read_json(final_path)
        self.assertEqual(final["activeReleases"],
                         sorted([self.candidate, frontend_release]))
        self.assertIn(self.rollback, final["rollbackReleases"])
        self.assertNotIn(frontend_release, final["rollbackReleases"])

    def test_api_only_updates_only_authenticated_component_rollback(self) -> None:
        driver = self.api_only(); driver.preflight(); driver.activate()
        journal = driver._journal_read()
        operational = deploy.read_json(self.retirement.operational_state)
        operational["rollbackReleases"] = ["immutable-api-old", "immutable-frontend-return"]
        operational["immediateRollbackReleases"] = {
            "api": "immutable-api-old", "frontend": "immutable-frontend-return"}
        put(self.retirement.operational_state, operational)
        binding = dataclasses.replace(
            self.retirement,
            operational_state_sha256=sha(self.retirement.operational_state),
        )
        final_path, _ = driver._retirement_final_operational(binding, journal)
        final = deploy.read_json(final_path)
        self.assertEqual(final["immediateRollbackReleases"], {
            "api": self.rollback, "frontend": "immutable-frontend-return"})
        self.assertIn("immutable-api-old", final["rollbackReleases"])
        self.assertIn("immutable-frontend-return", final["rollbackReleases"])

    def test_legacy_graph_denies_partial_activation_before_transaction(self) -> None:
        operational = deploy.read_json(self.retirement.operational_state)
        operational.pop("immediateRollbackReleases")
        put(self.retirement.operational_state, operational)
        binding = dataclasses.replace(
            self.retirement,
            operational_state_sha256=sha(self.retirement.operational_state),
        )
        driver = self.api_only()
        driver.inputs = dataclasses.replace(driver.inputs, retirement=binding)
        with self.assertRaisesRegex(deploy.Denied, "rollback_role_legacy_transition_required"):
            driver.preflight()
        self.assertFalse(driver.journal.exists())

    def test_component_binding_blocks_next_activation_until_old_roles_reconciled(self) -> None:
        operational = deploy.read_json(self.retirement.operational_state)
        operational["rollbackReleases"] = [
            self.rollback, "immutable-frontend-return", "immutable-historical"]
        operational["immediateRollbackReleases"] = {
            "api": self.rollback, "frontend": "immutable-frontend-return"}
        put(self.retirement.operational_state, operational)
        binding = dataclasses.replace(
            self.retirement,
            operational_state_sha256=sha(self.retirement.operational_state),
        )
        self.driver.inputs = dataclasses.replace(self.driver.inputs, retirement=binding)
        with self.assertRaisesRegex(deploy.Denied, "rollback_role_reconciliation_required"):
            self.driver.preflight()
        self.assertFalse(self.driver.journal.exists())

    def test_external_lock_finalize_passes_fd_to_retirement_and_preserves_lock_file(self) -> None:
        driver = self.api_only(); driver.preflight(); driver.activate(); self.acceptance()
        restarts = [event for event in self.host.events if event.startswith("PM2:restart")]
        self.external_lock()
        with patch.dict(os.environ, {deploy.EXTERNAL_LOCK_ENV: "1"}):
            driver.finalize()
        self.assertEqual(driver._journal_read()["state"], "DEPLOYED_SANITIZED")
        self.assertEqual(self.host.save_calls, 1)
        self.assertEqual(self.host.retirement_calls, 1)
        self.assertEqual(self.host.retirement_pass_fds, (deploy.EXTERNAL_LOCK_FD,))
        self.assertEqual(self.host.retirement_environment[deploy.EXTERNAL_LOCK_ENV], "1")
        index = self.host.retirement_command.index("--deployment-lock-fd")
        self.assertEqual(self.host.retirement_command[index + 1], str(deploy.EXTERNAL_LOCK_FD))
        self.assertTrue(self.lock.is_file())
        self.assertEqual([event for event in self.host.events if event.startswith("PM2:restart")], restarts)

    def test_external_lock_flag_without_fd_denies_before_save(self) -> None:
        driver = self.api_only(); driver.preflight(); driver.activate(); self.acceptance()
        try:
            os.close(deploy.EXTERNAL_LOCK_FD)
        except OSError:
            pass
        with patch.dict(os.environ, {deploy.EXTERNAL_LOCK_ENV: "1"}):
            with self.assertRaisesRegex(deploy.Denied, "external_lock_fd"):
                driver.finalize()
        self.assertEqual(driver._journal_read()["saveCount"], 0)
        self.assertEqual(self.host.save_calls, 0)

    def test_fd9_without_flag_keeps_historical_driver_behavior(self) -> None:
        driver = self.api_only(); driver.preflight(); driver.activate(); self.acceptance()
        self.external_lock()
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop(deploy.EXTERNAL_LOCK_ENV, None)
            driver.finalize()
        self.assertEqual(driver._journal_read()["state"], "DEPLOYED_SANITIZED")
        self.assertEqual(self.host.save_calls, 1)
        self.assertFalse(self.lock.exists())

    def test_external_lock_inode_or_unlocked_fd_denies(self) -> None:
        for variant in ("inode", "unlocked"):
            with self.subTest(variant=variant):
                self.tearDown(); self.setUp()
                driver = self.api_only(); driver.preflight(); driver.activate(); self.acceptance()
                if variant == "inode":
                    other = self.base / "other.lock"; other.write_text(""); other.chmod(0o600)
                    self.external_lock(other)
                    predicate = "external_lock_identity"
                else:
                    self.external_lock(held=False)
                    predicate = "external_lock_not_held"
                with patch.dict(os.environ, {deploy.EXTERNAL_LOCK_ENV: "1"}):
                    with self.assertRaisesRegex(deploy.Denied, predicate):
                        driver.finalize()
                self.assertEqual(driver._journal_read()["saveCount"], 0)
                self.assertEqual(self.host.save_calls, 0)

    def test_external_lock_resume_after_save_does_not_repeat_save(self) -> None:
        driver = self.api_only(); driver.preflight(); driver.activate(); self.acceptance()
        self.external_lock(); driver.failpoints.add("after_save")
        with patch.dict(os.environ, {deploy.EXTERNAL_LOCK_ENV: "1"}):
            with self.assertRaisesRegex(deploy.Denied, "injected:after_save"):
                driver.finalize()
            driver.finalize()
        self.assertEqual(self.host.save_calls, 1)
        self.assertEqual(self.host.retirement_calls, 1)
        self.assertTrue(self.lock.is_file())

    def test_contract_without_overlay_is_denied_without_reconciliation(self) -> None:
        contract = json.loads(self.generation_contract.read_text())
        contract.pop("privateDataOverlay")
        put(self.generation_contract, contract)
        put(self.retirement.intent, {"contractSha256": sha(self.generation_contract)})
        self.retirement = replace(self.retirement, intent_sha256=sha(self.retirement.intent))
        self.inputs = replace(self.inputs, retirement=self.retirement)
        with self.assertRaisesRegex(deploy.Denied, "private_data_contract_overlay_missing"):
            self.api_only().preflight()
        reconciliation = self.base / "not-authorized-for-preflight.private.json"
        put(reconciliation, {"schemaVersion": 1})
        self.inputs = replace(
            self.inputs, private_data_reconciliation=reconciliation,
            private_data_reconciliation_sha256=sha(reconciliation),
        )
        self.driver = self._driver()
        with self.assertRaisesRegex(deploy.Denied, "private_data_contract_overlay_missing"):
            self.driver.preflight()
        self.assertEqual(self.host.save_calls, 0)

    def test_0fdec_reconciliation_resumes_finalize_without_repeating_acceptance_or_restart(self) -> None:
        driver, _, constants = self.legacy_overlay_finalize()
        acceptance_sha = sha(driver.acceptance)
        overlay = self.releases / self.candidate / "api-runtime/.data"
        (overlay / "state.json").write_text("after\n")
        restarts = [item for item in self.host.events if item.startswith("PM2:restart")]
        with patch.multiple(deploy, **constants):
            driver.finalize()
        self.assertEqual(sha(driver.acceptance), acceptance_sha)
        self.assertEqual(self.host.save_calls, 1)
        self.assertEqual([item for item in self.host.events if item.startswith("PM2:restart")], restarts)
        self.assertEqual(driver._journal_read()["state"], "DEPLOYED_SANITIZED")

    def test_0fdec_reconciliation_denies_release_target_contract_or_transaction_drift(self) -> None:
        for field, value in (
                ("releaseId", "immutable-other"),
                ("targetCommit", "f" * 40),
                ("contractSha256", "f" * 64),
                ("transactionRoot", str(self.base / "other-transaction"))):
            with self.subTest(field=field):
                self.tearDown(); self.setUp()
                driver, manifest, constants = self.legacy_overlay_finalize()
                payload = json.loads(manifest.read_text()); payload[field] = value; put(manifest, payload)
                self.inputs = replace(self.inputs, private_data_reconciliation_sha256=sha(manifest))
                driver = self._driver()
                with patch.multiple(deploy, **constants):
                    with self.assertRaisesRegex(deploy.Denied, "private_data_reconciliation_binding"):
                        driver.finalize()
                self.assertEqual(self.host.save_calls, 0)

    def test_0fdec_reconciliation_allows_content_change_but_denies_overlay_identity_change(self) -> None:
        driver, _, constants = self.legacy_overlay_finalize()
        overlay = self.releases / self.candidate / "api-runtime/.data"
        overlay.rename(self.base / "preserved-old-overlay")
        overlay.mkdir(mode=0o755)
        with patch.multiple(deploy, **constants):
            with self.assertRaisesRegex(deploy.Denied, "private_data_reconciliation_overlay_drift"):
                driver.finalize()
        self.assertEqual(self.host.save_calls, 0)

    def test_0fdec_reconciliation_constants_are_closed_to_the_open_transaction(self) -> None:
        self.assertEqual(deploy.LEGACY_0FDEC_RELEASE,
                         "immutable-0fdec8b0-vps-20261028T224726Z")
        self.assertEqual(deploy.LEGACY_0FDEC_TARGET,
                         "0fdec8b026b28acb42c2d95e1fe473b49b6b0a20")
        self.assertEqual(deploy.LEGACY_0FDEC_CONTRACT_SHA256,
                         "f3188049ea87c6f9e9ece01c4698d6e49994a13fe682cc828a0b0fc34e020c0a")
        self.assertEqual(deploy.LEGACY_0FDEC_RETIREMENT_INTENT_SHA256,
                         "edd0eedf0561c3634e369d605d8f94092e95e6e1726625df350a5378cf1b33c3")
        self.assertEqual(str(deploy.LEGACY_0FDEC_TRANSACTION),
                         "/opt/re7online/backups/converta-persistent/deploy-transactions/"
                         "immutable-0fdec8b0-vps-20261028T224726Z-api-only-a23aded8-v1-once")

    def test_36b_runtime_cache_continuation_finishes_once_with_three_derivatives(self) -> None:
        driver, _, constants = self.runtime_cache_finalize()
        commands = json.loads(self.retirement.intent.read_text())["commands"]
        self.assertEqual(len(commands), 3)
        with patch.multiple(deploy, **constants):
            driver.finalize()
        journal = driver._journal_read()
        self.assertEqual(journal["state"], "DEPLOYED_SANITIZED")
        self.assertEqual(journal["saveCount"], 1)
        self.assertEqual(self.host.save_calls, 1)
        self.assertEqual(self.host.retirement_calls, 1)
        receipt = self.base / "retirement-receipt/execution-receipt.private.json"
        receipt_value = json.loads(receipt.read_text())
        self.assertEqual(receipt_value["state"], "DEPLOYED_SANITIZED")
        self.assertEqual(receipt_value["completedCommands"], 3)
        self.assertEqual(len(receipt_value["removedPaths"]), 3)
        events = (self.base / "retirement-receipt/execution-journal.private.jsonl").read_text().splitlines()
        self.assertEqual(len(events), 9)
        self.assertEqual(json.loads(self.retirement.review_output.read_text())["state"], "SANITIZED")

    def test_36b_runtime_cache_continuation_recovers_save_without_duplicate(self) -> None:
        driver, _, constants = self.runtime_cache_finalize()
        self.external_lock(); driver.failpoints.add("after_save")
        with patch.multiple(deploy, **constants), patch.dict(
                os.environ, {deploy.EXTERNAL_LOCK_ENV: "1"}):
            with self.assertRaisesRegex(deploy.Denied, "injected:after_save"):
                driver.finalize()
            self.assertEqual(driver._journal_read()["state"], "FAILED")
            self.assertEqual(driver._journal_read()["saveCount"], 0)
            driver.finalize()
        terminal_journal = driver._journal_read()
        self.assertEqual(terminal_journal["state"], "DEPLOYED_SANITIZED", terminal_journal)
        self.assertEqual(terminal_journal["saveCount"], 1)
        self.assertEqual(self.host.save_calls, 1)
        self.assertEqual(self.host.retirement_calls, 1)

    def test_36b_wrapper_recovers_after_save_across_real_control_plane_heads(self) -> None:
        control = self.base / "successor-control"
        scripts = control / "scripts"; scripts.mkdir(parents=True)
        shutil.copyfile(ROOT / "scripts/pm2-definition-env-allowlist.v1.json",
                        scripts / "pm2-definition-env-allowlist.v1.json")
        (scripts / "converta-deploy.py").write_text("# original control plane\n")
        subprocess.run(["git", "init", "-q", str(control)], check=True)
        subprocess.run(["git", "-C", str(control), "config", "user.email", "fixture@example.test"], check=True)
        subprocess.run(["git", "-C", str(control), "config", "user.name", "Fixture"], check=True)
        subprocess.run(["git", "-C", str(control), "add", "."], check=True)
        subprocess.run(["git", "-C", str(control), "commit", "-q", "-m", "original"], check=True)
        original_head = subprocess.run(
            ["git", "-C", str(control), "rev-parse", "HEAD"], check=True,
            capture_output=True, text=True).stdout.strip()

        real_retirement = generation_fixture.Fixture(release_id=self.candidate)
        self.addCleanup(real_retirement.close)
        contract = json.loads(real_retirement.contract.read_text())
        contract["artifacts"] = [
            item for item in contract["artifacts"] if item["class"] != "DERIVED_STAGING"
        ]
        generation_fixture.private_json(real_retirement.contract, contract)
        prepared = real_retirement.prepare()
        self.assertEqual(prepared.returncode, 0, (prepared.stdout, prepared.stderr))
        real_intent = json.loads(real_retirement.intent.read_text())
        self.assertEqual(len(real_intent["commands"]), 3)
        authorization = real_retirement.authorize("36b-runtime-cache-once")
        retirement_control = real_retirement.root / "retirement-control"
        retirement_control.mkdir(mode=0o700)
        real_tool = retirement_control / "generation-retirement.py"
        real_dependency = retirement_control / "preparation_artifact_lifecycle.py"
        shutil.copyfile(ROOT / "scripts/generation-retirement.py", real_tool)
        shutil.copyfile(ROOT / "scripts/preparation_artifact_lifecycle.py", real_dependency)
        shutil.copyfile(ROOT / "scripts/operational_state_contract.py",
                        retirement_control / "operational_state_contract.py")
        real_tool.chmod(0o600); real_dependency.chmod(0o600)
        receipt_parent = real_retirement.evidence_root / "finalize-receipts"
        receipt_parent.mkdir(mode=0o700)
        self.retirement = deploy.RetirementBinding(
            real_tool, sha(real_tool), real_retirement.intent, sha(real_retirement.intent),
            authorization, sha(authorization), real_retirement.operational,
            sha(real_retirement.operational), real_retirement.policy,
            sha(real_retirement.policy), receipt_parent / "retirement-3-of-3",
            real_retirement.review, self.lock,
        )
        self.generation_contract = real_retirement.contract

        runtime = json.loads(self.runtime_manifest.read_text())
        runtime["controlPlaneSha"] = original_head
        put(self.runtime_manifest, runtime)
        self.control_plane = original_head
        self.inputs = replace(
            self.inputs, control_plane=original_head,
            runtime_manifest_sha256=sha(self.runtime_manifest), retirement=self.retirement)
        original_run = self.host.run

        def real_git(command: list[str], *, timeout: float = 40,
                     pass_fds: tuple[int, ...] = (), env: dict[str, str] | None = None
                     ) -> subprocess.CompletedProcess[str]:
            if command and command[0] == "git":
                return subprocess.run(command, timeout=timeout, text=True,
                                      capture_output=True, check=False)
            if (len(command) > 3 and Path(command[1]) == real_tool and
                    command[2] == "execute"):
                self.host.retirement_calls += 1
                return subprocess.run(command, timeout=timeout, text=True,
                                      capture_output=True, check=False,
                                      pass_fds=pass_fds, env=env)
            return original_run(command, timeout=timeout, pass_fds=pass_fds, env=env)

        self.host.run = real_git  # type: ignore[method-assign]
        self.driver = self._driver(control)
        self.driver.preflight(); self.driver.activate(); self.acceptance()

        shutil.copyfile(ROOT / "scripts/converta-deploy.py", scripts / "converta-deploy.py")
        subprocess.run(["git", "-C", str(control), "add", "."], check=True)
        subprocess.run(["git", "-C", str(control), "commit", "-q", "-m", "successor"], check=True)
        successor_head = subprocess.run(
            ["git", "-C", str(control), "rev-parse", "HEAD"], check=True,
            capture_output=True, text=True).stdout.strip()
        self.assertNotEqual(original_head, successor_head)
        driver, manifest, deploy_constants = self.runtime_cache_finalize(
            repo=control, prepare_transaction=False,
            continuation_control_plane=successor_head, preserve_retirement=True)
        real_retirement.pm2_state.write_text(json.dumps(list(self.host.rows.values())))

        custody = self.base / "continuation-custody"; custody.mkdir(mode=0o700)
        copied_driver = custody / "converta-deploy.py"
        shutil.copyfile(ROOT / "scripts/converta-deploy.py", copied_driver)
        copied_driver.chmod(0o600)
        copied_wrapper = custody / "fixed-current-finalization-continuation.py"
        shutil.copyfile(ROOT / "scripts/fixed-current-finalization-continuation.py", copied_wrapper)
        copied_wrapper.chmod(0o600)
        finalize_argv = [
            "/usr/bin/python3", "-B", str(copied_driver), "finalize",
            "--release", self.candidate, "--target", self.target,
            "--control-plane", original_head, "--components", "api,frontend",
            "--runtime-manifest", str(self.runtime_manifest),
            "--runtime-manifest-sha256", sha(self.runtime_manifest),
            "--transaction-root", str(self.transaction),
            "--generation-retirement-tool", str(self.retirement.tool),
            "--generation-retirement-tool-sha256", self.retirement.tool_sha256,
            "--generation-retirement-intent", str(self.retirement.intent),
            "--generation-retirement-intent-sha256", self.retirement.intent_sha256,
            "--generation-retirement-authorization", str(self.retirement.authorization),
            "--generation-retirement-authorization-sha256",
            self.retirement.authorization_sha256,
            "--generation-retirement-operational-state", str(self.retirement.operational_state),
            "--generation-retirement-operational-state-sha256",
            self.retirement.operational_state_sha256,
            "--generation-retirement-root-policy", str(self.retirement.root_policy),
            "--generation-retirement-root-policy-sha256", self.retirement.root_policy_sha256,
            "--generation-retirement-receipt-root", str(self.retirement.receipt_root),
            "--generation-retirement-review-output", str(self.retirement.review_output),
            "--generation-retirement-deployment-lock", str(self.retirement.deployment_lock),
            "--runtime-cache-reconciliation", str(manifest),
            "--runtime-cache-reconciliation-sha256", sha(manifest),
        ]
        failpoint = custody / "fail-after-save.once"
        failpoint.write_text("after_save\n"); failpoint.chmod(0o600)
        save_log = custody / "pm2-save.calls"
        fixture_config = custody / "subprocess-fixture.private.json"
        serialized_constants = {
            name: (str(value) if isinstance(value, Path) else value)
            for name, value in deploy_constants.items()
        }
        put(fixture_config, {
            "driver": str(copied_driver), "wrapper": str(copied_wrapper),
            "repo": str(control),
            "testModule": str(Path(__file__).resolve()),
            "controlPlane": successor_head, "node": str(self.node),
            "rows": list(self.host.rows.values()), "dump": str(self.dump),
            "pm2": str(self.pm2), "releases": str(self.releases),
            "stable": {name: str(path) for name, path in self.stable.items()},
            "lock": str(self.lock), "retirementTool": str(real_tool),
            "failpoint": str(failpoint), "saveLog": str(save_log),
            "constants": serialized_constants,
            "wrapperConstants": {
                "RUNTIME_CACHE_RELEASE": self.candidate,
                "RUNTIME_CACHE_TARGET": self.target,
                "RUNTIME_CACHE_TRANSACTION": str(self.transaction),
                "RUNTIME_CACHE_INTENT_SHA256": self.retirement.intent_sha256,
            },
        })
        fixture_python = custody / "fixture-python"
        fixture_python.mkdir(mode=0o700)
        (fixture_python / "sitecustomize.py").write_text("""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

config_path = os.environ.get("RE7_FINALIZE_SUBPROCESS_FIXTURE")
if config_path:
    config = json.loads(Path(config_path).read_text())

    def install_fixture(frame, event, argument):
        if event != "call" or frame.f_code.co_name != "main":
            return install_fixture
        executable = Path(frame.f_code.co_filename).resolve()
        if executable == Path(config["wrapper"]).resolve():
            sys.settrace(None)
            for name, value in config["wrapperConstants"].items():
                frame.f_globals[name] = Path(value) if name == "RUNTIME_CACHE_TRANSACTION" else value
            return None
        if executable != Path(config["driver"]).resolve():
            return install_fixture
        sys.settrace(None)
        globals_ = frame.f_globals
        spec = importlib.util.spec_from_file_location("deploy_subprocess_fixture", config["testModule"])
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        host = module.FakeHost(config["controlPlane"], Path(config["node"]))
        host.rows = {row["name"]: row for row in config["rows"]}
        host.process_cwds = {
            row["pid"]: Path(row["pm2_env"]["pm_cwd"]).resolve()
            for row in host.rows.values()
        }
        host.dump = Path(config["dump"])
        original_run = host.run

        def run(command, *, timeout=40, pass_fds=(), env=None):
            if command and command[0] == "git":
                return subprocess.run(command, timeout=timeout, text=True,
                                      capture_output=True, check=False)
            if (len(command) > 3 and Path(command[1]) == Path(config["retirementTool"]) and
                    command[2] == "execute"):
                return subprocess.run(command, timeout=timeout, text=True,
                                      capture_output=True, check=False,
                                      pass_fds=pass_fds, env=env)
            return original_run(command, timeout=timeout, pass_fds=pass_fds, env=env)

        host.run = run
        original_mutate = host.pm2_mutate

        def mutate(pm2, args):
            original_mutate(pm2, args)
            if args == ["save"]:
                with open(config["saveLog"], "a", encoding="utf-8") as stream:
                    stream.write("save\\n")

        host.pm2_mutate = mutate
        original_driver = globals_["Driver"]
        denied = globals_["Denied"]

        class SubprocessDriver(original_driver):
            def _ticks(self, pid):
                return pid * 100

            def _failpoint(self, name):
                marker = Path(config["failpoint"])
                if name == "after_save" and marker.exists():
                    marker.unlink()
                    raise denied("injected:after_save")

        def driver_factory(inputs):
            return SubprocessDriver(
                inputs, host=host, repo=Path(config["repo"]),
                releases=Path(config["releases"]),
                stable={name: Path(path) for name, path in config["stable"].items()},
                lock=Path(config["lock"]), dump=Path(config["dump"]),
                pm2=Path(config["pm2"]), clock=lambda: 1234567890.0)

        globals_["Driver"] = driver_factory
        for name, value in config["constants"].items():
            globals_[name] = Path(value) if name == "RUNTIME_CACHE_36B_TRANSACTION" else value
        return None

    sys.settrace(install_fixture)
""")
        def request_for(attempt: int) -> dict[str, Any]:
            return {
                "schemaVersion": 1, "action": "finalize_runtime_cache_continuation",
                "attemptOrdinal": attempt, "lockPath": str(self.lock),
                "transactionRoot": str(self.transaction), "driver": str(copied_driver),
                "driverSha256": sha(copied_driver),
                "evidenceOutputs": {
                    name: str(self.transaction /
                              f"runtime-cache-finalize-v1-attempt-{attempt:02d}.{name}.private.txt")
                    for name in ("stdout", "stderr", "exit")
                },
                "finalizeArgv": [
                    *finalize_argv,
                ],
            }

        def invoke(attempt: int) -> subprocess.CompletedProcess[str]:
            request = request_for(attempt)
            request_path = custody / f"attempt-{attempt:02d}.request.private.json"
            put(request_path, request)
            environment = dict(os.environ)
            environment.update(
                PYTHONPATH=str(fixture_python),
                RE7_FINALIZE_SUBPROCESS_FIXTURE=str(fixture_config))
            return subprocess.run([
                "/usr/bin/python3", "-B", str(copied_wrapper),
                "--request", str(request_path),
                "--request-sha256", sha(request_path),
            ], text=True, capture_output=True, check=False, env=environment)

        first = invoke(1)
        self.assertEqual(first.returncode, 2, (first.stdout, first.stderr))
        self.assertIn("finalize_exit:2", first.stderr)
        self.assertTrue(self.lock.is_file())
        second = invoke(2)
        self.assertEqual(second.returncode, 0, (second.stdout, second.stderr))
        self.assertFalse(self.lock.exists())
        self.assertEqual(save_log.read_text().splitlines(), ["save"])
        self.assertEqual((self.transaction /
            "runtime-cache-finalize-v1-attempt-01.exit.private.txt").read_text(), "2\n")
        self.assertEqual((self.transaction /
            "runtime-cache-finalize-v1-attempt-02.exit.private.txt").read_text(), "0\n")
        self.assertIn("DEPLOYED_SANITIZED", (self.transaction /
            "runtime-cache-finalize-v1-attempt-02.stdout.private.txt").read_text())
        terminal_journal = json.loads(driver.journal.read_text())
        self.assertEqual(terminal_journal["state"], "DEPLOYED_SANITIZED", terminal_journal)
        self.assertEqual(terminal_journal["saveCount"], 1)
        for attempt in (1, 2):
            for name in ("stdout", "stderr", "exit"):
                self.assertTrue((self.transaction /
                    f"runtime-cache-finalize-v1-attempt-{attempt:02d}.{name}.private.txt").is_file())
        for item in real_intent["commands"]:
            self.assertFalse(Path(item["path"]).exists())
        receipt_path = receipt_parent / "retirement-3-of-3/execution-receipt.private.json"
        receipt = json.loads(receipt_path.read_text())
        self.assertEqual(receipt["completedCommands"], 3)
        self.assertEqual(receipt["state"], "DEPLOYED_SANITIZED")
        self.assertEqual(json.loads(real_retirement.review.read_text())["state"], "SANITIZED")

    def test_fa10_wrapper_chain_reconciles_cache_and_resumes_after_save(self) -> None:
        control = self.base / "fa10-successor-control"
        scripts = control / "scripts"; scripts.mkdir(parents=True)
        shutil.copyfile(ROOT / "scripts/pm2-definition-env-allowlist.v1.json",
                        scripts / "pm2-definition-env-allowlist.v1.json")
        (scripts / "converta-deploy.py").write_text("# original control plane\n")
        subprocess.run(["git", "init", "-q", str(control)], check=True)
        subprocess.run(["git", "-C", str(control), "config", "user.email",
                        "fixture@example.test"], check=True)
        subprocess.run(["git", "-C", str(control), "config", "user.name", "Fixture"], check=True)
        subprocess.run(["git", "-C", str(control), "add", "."], check=True)
        subprocess.run(["git", "-C", str(control), "commit", "-q", "-m", "original"], check=True)
        original_head = subprocess.run(
            ["git", "-C", str(control), "rev-parse", "HEAD"], check=True,
            capture_output=True, text=True).stdout.strip()

        intent = json.loads(self.retirement.intent.read_text())
        intent["commands"] = []
        put(self.retirement.intent, intent)
        self.retirement = replace(self.retirement, intent_sha256=sha(self.retirement.intent))
        runtime = json.loads(self.runtime_manifest.read_text())
        runtime["controlPlaneSha"] = original_head
        put(self.runtime_manifest, runtime)
        self.control_plane = original_head
        self.inputs = replace(
            self.inputs, control_plane=original_head,
            runtime_manifest_sha256=sha(self.runtime_manifest), retirement=self.retirement)
        original_run = self.host.run

        def real_git(command: list[str], *, timeout: float = 40,
                     pass_fds: tuple[int, ...] = (), env: dict[str, str] | None = None
                     ) -> subprocess.CompletedProcess[str]:
            if command and command[0] == "git":
                return subprocess.run(command, timeout=timeout, text=True,
                                      capture_output=True, check=False)
            return original_run(command, timeout=timeout, pass_fds=pass_fds, env=env)

        self.host.run = real_git  # type: ignore[method-assign]
        self.driver = self._driver(control)
        self.driver.preflight(); self.driver.activate(); self.acceptance()

        shutil.copyfile(ROOT / "scripts/converta-deploy.py", scripts / "converta-deploy.py")
        subprocess.run(["git", "-C", str(control), "add", "."], check=True)
        subprocess.run(["git", "-C", str(control), "commit", "-q", "-m", "successor"], check=True)
        successor_head = subprocess.run(
            ["git", "-C", str(control), "rev-parse", "HEAD"], check=True,
            capture_output=True, text=True).stdout.strip()
        driver, manifest, old_constants = self.runtime_cache_finalize(
            repo=control, prepare_transaction=False,
            continuation_control_plane=successor_head, preserve_retirement=True)
        fa10_constants = {
            "RUNTIME_CACHE_36B_RELEASE": deploy.RUNTIME_CACHE_36B_RELEASE,
            "RUNTIME_CACHE_FA10_RELEASE": self.candidate,
            "RUNTIME_CACHE_FA10_TARGET": self.target,
            "RUNTIME_CACHE_FA10_TRANSACTION": self.transaction,
            "RUNTIME_CACHE_FA10_INDEX_SHA256": old_constants["RUNTIME_CACHE_36B_INDEX_SHA256"],
            "RUNTIME_CACHE_FA10_MANIFEST_SHA256":
                old_constants["RUNTIME_CACHE_36B_MANIFEST_SHA256"],
            "RUNTIME_CACHE_FA10_INTENT_SHA256": old_constants["RUNTIME_CACHE_36B_INTENT_SHA256"],
            "RUNTIME_CACHE_FA10_NEGATIVE_JOURNAL_SHA256":
                old_constants["RUNTIME_CACHE_36B_NEGATIVE_JOURNAL_SHA256"],
            "RUNTIME_CACHE_FA10_ACCEPTANCE_SHA256":
                old_constants["RUNTIME_CACHE_36B_ACCEPTANCE_SHA256"],
            "RUNTIME_CACHE_FA10_LOCK_SHA256": old_constants["RUNTIME_CACHE_36B_LOCK_SHA256"],
            "RUNTIME_CACHE_FA10_EXTRAS": old_constants["RUNTIME_CACHE_36B_EXTRAS"],
        }
        self.assertEqual(json.loads(self.retirement.intent.read_text())["commands"], [])

        custody = self.base / "fa10-continuation-custody"; custody.mkdir(mode=0o700)
        wrapper = custody / "fixed-current-finalization-continuation.py"
        shutil.copyfile(ROOT / "scripts/fixed-current-finalization-continuation.py", wrapper)
        wrapper.chmod(0o600)
        checkout_driver = control / "scripts/converta-deploy.py"
        checkout_driver.chmod(0o600)
        finalize_argv = [
            "/usr/bin/python3", "-B", str(checkout_driver), "finalize",
            "--release", self.candidate, "--target", self.target,
            "--control-plane", original_head, "--components", "api,frontend",
            "--runtime-manifest", str(self.runtime_manifest),
            "--runtime-manifest-sha256", sha(self.runtime_manifest),
            "--transaction-root", str(self.transaction),
            "--generation-retirement-tool", str(self.retirement.tool),
            "--generation-retirement-tool-sha256", self.retirement.tool_sha256,
            "--generation-retirement-intent", str(self.retirement.intent),
            "--generation-retirement-intent-sha256", self.retirement.intent_sha256,
            "--generation-retirement-authorization", str(self.retirement.authorization),
            "--generation-retirement-authorization-sha256",
            self.retirement.authorization_sha256,
            "--generation-retirement-operational-state", str(self.retirement.operational_state),
            "--generation-retirement-operational-state-sha256",
            self.retirement.operational_state_sha256,
            "--generation-retirement-root-policy", str(self.retirement.root_policy),
            "--generation-retirement-root-policy-sha256", self.retirement.root_policy_sha256,
            "--generation-retirement-receipt-root", str(self.retirement.receipt_root),
            "--generation-retirement-review-output", str(self.retirement.review_output),
            "--generation-retirement-deployment-lock", str(self.retirement.deployment_lock),
            "--runtime-cache-reconciliation", str(manifest),
            "--runtime-cache-reconciliation-sha256", sha(manifest),
        ]
        failpoint = custody / "fail-after-save.once"
        failpoint.write_text("after_save\n"); failpoint.chmod(0o600)
        save_log = custody / "pm2-save.calls"
        fixture_config = custody / "subprocess-fixture.private.json"
        serialized_constants = {
            name: (str(value) if isinstance(value, Path) else value)
            for name, value in fa10_constants.items()
        }
        put(fixture_config, {
            "driver": str(checkout_driver), "wrapper": str(wrapper),
            "repo": str(control), "testModule": str(Path(__file__).resolve()),
            "controlPlane": successor_head, "node": str(self.node),
            "rows": list(self.host.rows.values()), "dump": str(self.dump),
            "pm2": str(self.pm2), "releases": str(self.releases),
            "stable": {name: str(path) for name, path in self.stable.items()},
            "lock": str(self.lock), "failpoint": str(failpoint), "saveLog": str(save_log),
            "constants": serialized_constants,
            "wrapperConstants": {
                "FA10_RUNTIME_CACHE_RELEASE": self.candidate,
                "FA10_RUNTIME_CACHE_TARGET": self.target,
                "FA10_RUNTIME_CACHE_TRANSACTION": str(self.transaction),
                "FA10_RUNTIME_CACHE_INTENT_SHA256": self.retirement.intent_sha256,
            },
        })
        fixture_python = custody / "fixture-python"; fixture_python.mkdir(mode=0o700)
        (fixture_python / "sitecustomize.py").write_text("""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

config_path = os.environ.get("RE7_FINALIZE_SUBPROCESS_FIXTURE")
if config_path:
    config = json.loads(Path(config_path).read_text())
    def install_fixture(frame, event, argument):
        if event != "call" or frame.f_code.co_name != "main": return install_fixture
        executable = Path(frame.f_code.co_filename).resolve()
        if executable == Path(config["wrapper"]).resolve():
            sys.settrace(None)
            for name, value in config["wrapperConstants"].items():
                frame.f_globals[name] = Path(value) if name.endswith("TRANSACTION") else value
            return None
        if executable != Path(config["driver"]).resolve(): return install_fixture
        sys.settrace(None)
        globals_ = frame.f_globals
        spec = importlib.util.spec_from_file_location("deploy_fixture", config["testModule"])
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        host = module.FakeHost(config["controlPlane"], Path(config["node"]))
        host.rows = {row["name"]: row for row in config["rows"]}
        host.process_cwds = {row["pid"]: Path(row["pm2_env"]["pm_cwd"]).resolve()
                             for row in host.rows.values()}
        host.dump = Path(config["dump"])
        original_run = host.run
        def run(command, *, timeout=40, pass_fds=(), env=None):
            if command and command[0] == "git":
                return subprocess.run(command, timeout=timeout, text=True,
                                      capture_output=True, check=False)
            return original_run(command, timeout=timeout, pass_fds=pass_fds, env=env)
        host.run = run
        original_mutate = host.pm2_mutate
        def mutate(pm2, args):
            original_mutate(pm2, args)
            if args == ["save"]:
                with open(config["saveLog"], "a", encoding="utf-8") as stream:
                    stream.write("save\\n")
        host.pm2_mutate = mutate
        original_driver = globals_["Driver"]; denied = globals_["Denied"]
        class SubprocessDriver(original_driver):
            def _ticks(self, pid): return pid * 100
            def _failpoint(self, name):
                marker = Path(config["failpoint"])
                if name == "after_save" and marker.exists():
                    marker.unlink(); raise denied("injected:after_save")
        def driver_factory(inputs):
            return SubprocessDriver(inputs, host=host, repo=Path(config["repo"]),
                releases=Path(config["releases"]),
                stable={name: Path(path) for name, path in config["stable"].items()},
                lock=Path(config["lock"]), dump=Path(config["dump"]),
                pm2=Path(config["pm2"]), clock=lambda: 1234567890.0)
        globals_["Driver"] = driver_factory
        for name, value in config["constants"].items():
            globals_[name] = Path(value) if name.endswith("TRANSACTION") else value
        return None
    sys.settrace(install_fixture)
""")

        ordinal2_outputs = {
            name: str(self.transaction /
                      f"fixed-current-finalize-continuation-attempt-02.{name}.private.txt")
            for name in ("stdout", "stderr", "exit")
        }
        ordinal2 = {
            "schemaVersion": 1, "action": "finalize_continuation", "attemptOrdinal": 2,
            "lockPath": str(self.lock), "transactionRoot": str(self.transaction),
            "driver": str(checkout_driver), "driverSha256": sha(checkout_driver),
            "finalizeArgv": finalize_argv[:-4], "evidenceOutputs": ordinal2_outputs,
            "recovery": {},
        }
        ordinal2_path = custody / "attempt-02.request.private.json"; put(ordinal2_path, ordinal2)
        for name, path_value in ordinal2_outputs.items():
            path = Path(path_value)
            path.write_text("2\n" if name == "exit" else
                            ("DEPLOY_DENY:runtime_cache_reconciliation_binding\n"
                             if name == "stderr" else "")); path.chmod(0o600)

        environment = dict(os.environ)
        environment.update(PYTHONPATH=str(fixture_python),
                           RE7_FINALIZE_SUBPROCESS_FIXTURE=str(fixture_config))

        def request_for(attempt: int, prior_path: Path,
                        prior_outputs: dict[str, str]) -> tuple[Path, dict[str, str]]:
            outputs = {name: str(self.transaction /
                f"fixed-current-finalize-continuation-attempt-{attempt:02d}.{name}.private.txt")
                for name in ("stdout", "stderr", "exit")}
            request = {
                "schemaVersion": 1, "action": "finalize_continuation",
                "attemptOrdinal": attempt, "lockPath": str(self.lock),
                "transactionRoot": str(self.transaction), "driver": str(checkout_driver),
                "driverSha256": sha(checkout_driver), "finalizeArgv": finalize_argv,
                "evidenceOutputs": outputs,
                "recovery": {
                    "priorRequest": str(prior_path), "priorRequestSha256": sha(prior_path),
                    "negativeJournal": str(driver.journal),
                    "negativeJournalSha256": sha(driver.journal),
                    "priorEvidence": {name: {"path": path, "sha256": sha(Path(path))}
                                      for name, path in prior_outputs.items()},
                },
            }
            path = custody / f"attempt-{attempt:02d}.request.private.json"; put(path, request)
            return path, outputs

        attempt3, outputs3 = request_for(3, ordinal2_path, ordinal2_outputs)
        first = subprocess.run(["/usr/bin/python3", "-B", str(wrapper),
            "--request", str(attempt3), "--request-sha256", sha(attempt3)],
            text=True, capture_output=True, check=False, env=environment)
        self.assertEqual(first.returncode, 2, (first.stdout, first.stderr))
        self.assertIn("finalize_exit:2", first.stderr)
        self.assertTrue(self.lock.is_file())
        attempt4, outputs4 = request_for(4, attempt3, outputs3)
        second = subprocess.run(["/usr/bin/python3", "-B", str(wrapper),
            "--request", str(attempt4), "--request-sha256", sha(attempt4)],
            text=True, capture_output=True, check=False, env=environment)
        self.assertEqual(second.returncode, 0, (second.stdout, second.stderr))
        self.assertFalse(self.lock.exists())
        self.assertEqual(save_log.read_text().splitlines(), ["save"])
        terminal = json.loads(driver.journal.read_text())
        self.assertEqual(terminal["state"], "DEPLOYED_SANITIZED")
        self.assertEqual(terminal["saveCount"], 1)
        self.assertEqual(Path(outputs3["exit"]).read_text(), "2\n")
        self.assertEqual(Path(outputs4["exit"]).read_text(), "0\n")
        receipt = json.loads((self.retirement.receipt_root /
                              "execution-receipt.private.json").read_text())
        self.assertEqual(receipt["attemptedCommands"], 0)
        self.assertEqual(receipt["completedCommands"], 0)

    def test_36b_runtime_cache_continuation_denies_inventory_and_crossed_evidence(self) -> None:
        variants = ("cache_altered", "extra", "symlink", "indexed_missing",
                    "indexed_divergent", "crossed_evidence", "successor_head",
                    "successor_driver", "successor_blob")
        for variant in variants:
            with self.subTest(variant=variant):
                self.tearDown(); self.setUp()
                driver, manifest, constants = self.runtime_cache_finalize()
                root = self.releases / self.candidate
                payload = json.loads(manifest.read_text())
                cache_files = [item for item in payload["cacheEntries"] if item["type"] == "file"]
                if variant == "cache_altered":
                    (root / cache_files[0]["path"]).write_text("altered\n")
                elif variant == "extra":
                    (root / "frontend-runtime/.next/cache/new-extra").write_text("extra\n")
                elif variant == "symlink":
                    path = root / cache_files[0]["path"]
                    path.unlink(); path.symlink_to(root / cache_files[1]["path"])
                elif variant == "indexed_missing":
                    (root / "api-runtime/dist/index.js").unlink()
                elif variant == "indexed_divergent":
                    (root / "api-runtime/dist/index.js").write_text("divergent\n")
                elif variant == "crossed_evidence":
                    negative = Path(payload["negativeJournal"]["path"])
                    crossed = json.loads(negative.read_text())
                    crossed["binding"]["target"] = "f" * 40
                    put(negative, crossed)
                    payload["negativeJournal"]["sha256"] = sha(negative)
                    put(manifest, payload)
                    self.inputs = replace(
                        self.inputs, runtime_cache_reconciliation_sha256=sha(manifest))
                    driver = self._driver()
                    constants["RUNTIME_CACHE_36B_NEGATIVE_JOURNAL_SHA256"] = sha(negative)
                elif variant == "successor_head":
                    payload["continuationControlPlane"] = "e" * 40
                    put(manifest, payload)
                    self.inputs = replace(
                        self.inputs, runtime_cache_reconciliation_sha256=sha(manifest))
                    driver = self._driver()
                elif variant == "successor_blob":
                    self.host.committed_driver = "# tracked worktree is clean; committed blob differs\n"
                else:
                    payload["continuationDriverSha256"] = "f" * 64
                    put(manifest, payload)
                    self.inputs = replace(
                        self.inputs, runtime_cache_reconciliation_sha256=sha(manifest))
                    driver = self._driver()
                with patch.multiple(deploy, **constants):
                    with self.assertRaises(deploy.Denied):
                        driver.finalize()
                self.assertEqual(self.host.save_calls, 0)
                self.assertEqual(self.host.retirement_calls, 0)

    def test_ed74_runtime_cache_profile_resumes_without_second_save(self) -> None:
        intent = json.loads(self.retirement.intent.read_text())
        intent["commands"] = []
        put(self.retirement.intent, intent)
        self.retirement = replace(self.retirement, intent_sha256=sha(self.retirement.intent))
        self.inputs = replace(self.inputs, retirement=self.retirement)
        self.driver = self._driver()
        driver, _, constants = self.runtime_cache_finalize(
            acceptance_authority=True, preserve_retirement=True)
        driver.failpoints.add("after_save")
        with patch.multiple(deploy, **constants):
            with self.assertRaisesRegex(deploy.Denied, "injected:after_save"):
                driver.finalize()
            self.assertEqual(self.host.save_calls, 1)
            driver.finalize()
        self.assertEqual(driver._journal_read()["saveCount"], 1)
        self.assertEqual(self.host.save_calls, 1)

    def test_fa10_runtime_cache_profile_finishes_with_zero_command_retirement(self) -> None:
        intent = json.loads(self.retirement.intent.read_text())
        intent["commands"] = []
        put(self.retirement.intent, intent)
        self.retirement = replace(self.retirement, intent_sha256=sha(self.retirement.intent))
        self.inputs = replace(self.inputs, retirement=self.retirement)
        self.driver = self._driver()
        driver, _, old = self.runtime_cache_finalize(preserve_retirement=True)
        constants = {
            "RUNTIME_CACHE_36B_RELEASE": deploy.RUNTIME_CACHE_36B_RELEASE,
            "RUNTIME_CACHE_FA10_RELEASE": self.candidate,
            "RUNTIME_CACHE_FA10_TARGET": self.target,
            "RUNTIME_CACHE_FA10_TRANSACTION": self.transaction,
            "RUNTIME_CACHE_FA10_INDEX_SHA256": old["RUNTIME_CACHE_36B_INDEX_SHA256"],
            "RUNTIME_CACHE_FA10_MANIFEST_SHA256": old["RUNTIME_CACHE_36B_MANIFEST_SHA256"],
            "RUNTIME_CACHE_FA10_INTENT_SHA256": old["RUNTIME_CACHE_36B_INTENT_SHA256"],
            "RUNTIME_CACHE_FA10_NEGATIVE_JOURNAL_SHA256":
                old["RUNTIME_CACHE_36B_NEGATIVE_JOURNAL_SHA256"],
            "RUNTIME_CACHE_FA10_ACCEPTANCE_SHA256": old["RUNTIME_CACHE_36B_ACCEPTANCE_SHA256"],
            "RUNTIME_CACHE_FA10_LOCK_SHA256": old["RUNTIME_CACHE_36B_LOCK_SHA256"],
            "RUNTIME_CACHE_FA10_EXTRAS": old["RUNTIME_CACHE_36B_EXTRAS"],
        }
        with patch.multiple(deploy, **constants):
            driver.finalize()
        journal = driver._journal_read()
        self.assertEqual(journal["state"], "DEPLOYED_SANITIZED")
        self.assertEqual(journal["saveCount"], 1)
        self.assertEqual(self.host.save_calls, 1)
        self.assertEqual(self.host.retirement_calls, 1)

    def test_ed74_runtime_cache_profile_finalizes_from_awaiting_acceptance(self) -> None:
        intent = json.loads(self.retirement.intent.read_text())
        intent["commands"] = []
        put(self.retirement.intent, intent)
        self.retirement = replace(self.retirement, intent_sha256=sha(self.retirement.intent))
        self.inputs = replace(self.inputs, retirement=self.retirement)
        self.driver = self._driver()
        driver, manifest, constants = self.runtime_cache_finalize(
            acceptance_authority=True, preserve_retirement=True)
        payload = json.loads(manifest.read_text())
        self.assertIn("acceptanceJournal", payload)
        self.assertNotIn("negativeJournal", payload)
        self.assertEqual(driver._journal_read()["state"], "AWAITING_ACCEPTANCE")
        self.assertTrue(any(item["path"].endswith(".png")
                            for item in payload["cacheEntries"]))
        self.assertTrue(any(item["path"].endswith(".jpeg")
                            for item in payload["cacheEntries"]))
        with patch.multiple(deploy, **constants):
            driver.finalize()
        journal = driver._journal_read()
        self.assertEqual(journal["state"], "DEPLOYED_SANITIZED")
        self.assertEqual(journal["saveCount"], 1)
        self.assertEqual(self.host.save_calls, 1)
        self.assertEqual(self.host.retirement_calls, 1)

    def test_ed74_runtime_cache_profile_denies_drift_before_save(self) -> None:
        variants = ("extra", "outside", "symlink", "mode", "size", "sha",
                    "acceptance_state", "successor_control")
        for variant in variants:
            with self.subTest(variant=variant):
                self.tearDown(); self.setUp()
                driver, manifest, constants = self.runtime_cache_finalize(
                    acceptance_authority=True)
                root = self.releases / self.candidate
                payload = json.loads(manifest.read_text())
                file_entry = next(item for item in payload["cacheEntries"]
                                  if item["type"] == "file")
                file_path = root / file_entry["path"]
                if variant == "extra":
                    (root / "frontend-runtime/.next/cache/images/unsealed").mkdir()
                elif variant == "outside":
                    extra = root / "frontend-runtime/.next/cache/unexpected.txt"
                    extra.write_text("outside policy\n"); extra.chmod(0o644)
                    payload["cacheEntries"].append({
                        "path": "frontend-runtime/.next/cache/unexpected.txt",
                        "type": "file", "mode": 0o644, "size": extra.stat().st_size,
                        "sha256": sha(extra),
                    })
                    put(manifest, payload)
                elif variant == "symlink":
                    file_path.unlink(); file_path.symlink_to(root / "manifest.json")
                elif variant == "mode":
                    file_path.chmod(0o600)
                elif variant == "size":
                    file_entry["size"] += 1; put(manifest, payload)
                elif variant == "sha":
                    file_entry["sha256"] = "f" * 64; put(manifest, payload)
                elif variant == "acceptance_state":
                    authority = Path(payload["acceptanceJournal"]["path"])
                    value = json.loads(authority.read_text()); value["state"] = "FAILED"
                    put(authority, value)
                    payload["acceptanceJournal"]["sha256"] = sha(authority)
                    put(manifest, payload)
                    constants["RUNTIME_CACHE_ED74_ACCEPTANCE_JOURNAL_SHA256"] = sha(authority)
                else:
                    self.host.control_plane = "e" * 40
                self.inputs = replace(
                    self.inputs, runtime_cache_reconciliation_sha256=sha(manifest))
                driver = self._driver()
                with patch.multiple(deploy, **constants):
                    with self.assertRaises(deploy.Denied):
                        driver.finalize()
                self.assertEqual(self.host.save_calls, 0)
                self.assertEqual(self.host.retirement_calls, 0)

    def test_fa10_runtime_cache_profile_accepts_the_ten_observed_entries(self) -> None:
        driver, manifest, old = self.runtime_cache_finalize()
        root = self.releases / self.candidate
        payload = json.loads(manifest.read_text())
        for ordinal in (1, 2):
            key = (f"productionCacheKey{ordinal:02d}" + "A" * 24)
            directory = f"frontend-runtime/.next/cache/images/{key}"
            relative = f"{directory}/14400.production-cache-{ordinal:02d}.webp"
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.parent.chmod(0o755)
            target.write_bytes(f"production-cache-{ordinal}\n".encode())
            target.chmod(0o644)
            payload["cacheEntries"].extend((
                {"path": directory, "type": "directory", "mode": 0o755},
                {"path": relative, "type": "file", "mode": 0o644,
                 "size": target.stat().st_size, "sha256": sha(target)},
            ))
        self.assertEqual(len(payload["cacheEntries"]), 10)
        put(manifest, payload)
        self.inputs = replace(
            self.inputs, runtime_cache_reconciliation=manifest,
            runtime_cache_reconciliation_sha256=sha(manifest))
        driver = self._driver()
        constants = {
            "RUNTIME_CACHE_36B_RELEASE": deploy.RUNTIME_CACHE_36B_RELEASE,
            "RUNTIME_CACHE_FA10_RELEASE": self.candidate,
            "RUNTIME_CACHE_FA10_TARGET": self.target,
            "RUNTIME_CACHE_FA10_TRANSACTION": self.transaction,
            "RUNTIME_CACHE_FA10_INDEX_SHA256": old["RUNTIME_CACHE_36B_INDEX_SHA256"],
            "RUNTIME_CACHE_FA10_MANIFEST_SHA256": old["RUNTIME_CACHE_36B_MANIFEST_SHA256"],
            "RUNTIME_CACHE_FA10_INTENT_SHA256": old["RUNTIME_CACHE_36B_INTENT_SHA256"],
            "RUNTIME_CACHE_FA10_NEGATIVE_JOURNAL_SHA256":
                old["RUNTIME_CACHE_36B_NEGATIVE_JOURNAL_SHA256"],
            "RUNTIME_CACHE_FA10_ACCEPTANCE_SHA256": old["RUNTIME_CACHE_36B_ACCEPTANCE_SHA256"],
            "RUNTIME_CACHE_FA10_LOCK_SHA256": old["RUNTIME_CACHE_36B_LOCK_SHA256"],
        }
        with patch.multiple(deploy, **constants):
            driver.finalize()
        self.assertEqual(driver._journal_read()["saveCount"], 1)
        self.assertEqual(self.host.save_calls, 1)

    def test_fa10_runtime_cache_profile_recaptures_before_save(self) -> None:
        driver, _, old = self.runtime_cache_finalize()
        constants = {
            "RUNTIME_CACHE_36B_RELEASE": deploy.RUNTIME_CACHE_36B_RELEASE,
            "RUNTIME_CACHE_FA10_RELEASE": self.candidate,
            "RUNTIME_CACHE_FA10_TARGET": self.target,
            "RUNTIME_CACHE_FA10_TRANSACTION": self.transaction,
            "RUNTIME_CACHE_FA10_INDEX_SHA256": old["RUNTIME_CACHE_36B_INDEX_SHA256"],
            "RUNTIME_CACHE_FA10_MANIFEST_SHA256": old["RUNTIME_CACHE_36B_MANIFEST_SHA256"],
            "RUNTIME_CACHE_FA10_INTENT_SHA256": old["RUNTIME_CACHE_36B_INTENT_SHA256"],
            "RUNTIME_CACHE_FA10_NEGATIVE_JOURNAL_SHA256":
                old["RUNTIME_CACHE_36B_NEGATIVE_JOURNAL_SHA256"],
            "RUNTIME_CACHE_FA10_ACCEPTANCE_SHA256": old["RUNTIME_CACHE_36B_ACCEPTANCE_SHA256"],
            "RUNTIME_CACHE_FA10_LOCK_SHA256": old["RUNTIME_CACHE_36B_LOCK_SHA256"],
            "RUNTIME_CACHE_FA10_EXTRAS": old["RUNTIME_CACHE_36B_EXTRAS"],
        }
        original_release = driver._release
        calls = 0

        def release(*args, **kwargs):
            nonlocal calls
            result = original_release(*args, **kwargs)
            calls += 1
            if calls == 1:
                path = self.releases / self.candidate / "frontend-runtime/.next/cache/new-after-snapshot"
                path.write_text("concurrent cache\n")
            return result

        driver._release = release  # type: ignore[method-assign]
        with patch.multiple(deploy, **constants):
            with self.assertRaisesRegex(deploy.Denied, "runtime_cache_reconciliation_inventory"):
                driver.finalize()
        self.assertEqual(self.host.save_calls, 0)
        self.assertEqual(self.host.retirement_calls, 0)

    def test_fa10_runtime_cache_profile_resumes_before_save_without_duplicate(self) -> None:
        driver, _, old = self.runtime_cache_finalize()
        constants = {
            "RUNTIME_CACHE_36B_RELEASE": deploy.RUNTIME_CACHE_36B_RELEASE,
            "RUNTIME_CACHE_FA10_RELEASE": self.candidate,
            "RUNTIME_CACHE_FA10_TARGET": self.target,
            "RUNTIME_CACHE_FA10_TRANSACTION": self.transaction,
            "RUNTIME_CACHE_FA10_INDEX_SHA256": old["RUNTIME_CACHE_36B_INDEX_SHA256"],
            "RUNTIME_CACHE_FA10_MANIFEST_SHA256": old["RUNTIME_CACHE_36B_MANIFEST_SHA256"],
            "RUNTIME_CACHE_FA10_INTENT_SHA256": old["RUNTIME_CACHE_36B_INTENT_SHA256"],
            "RUNTIME_CACHE_FA10_NEGATIVE_JOURNAL_SHA256":
                old["RUNTIME_CACHE_36B_NEGATIVE_JOURNAL_SHA256"],
            "RUNTIME_CACHE_FA10_ACCEPTANCE_SHA256": old["RUNTIME_CACHE_36B_ACCEPTANCE_SHA256"],
            "RUNTIME_CACHE_FA10_LOCK_SHA256": old["RUNTIME_CACHE_36B_LOCK_SHA256"],
            "RUNTIME_CACHE_FA10_EXTRAS": old["RUNTIME_CACHE_36B_EXTRAS"],
        }
        driver.failpoints.add("before_save")
        with patch.multiple(deploy, **constants):
            with self.assertRaisesRegex(deploy.Denied, "injected:before_save"):
                driver.finalize()
            self.assertEqual(self.host.save_calls, 0)
            driver.finalize()
        self.assertEqual(driver._journal_read()["saveCount"], 1)
        self.assertEqual(self.host.save_calls, 1)

    def test_fa10_runtime_cache_profile_rejects_arbitrary_extra_path(self) -> None:
        driver, manifest, old = self.runtime_cache_finalize()
        constants = {
            "RUNTIME_CACHE_36B_RELEASE": deploy.RUNTIME_CACHE_36B_RELEASE,
            "RUNTIME_CACHE_FA10_RELEASE": self.candidate,
            "RUNTIME_CACHE_FA10_TARGET": self.target,
            "RUNTIME_CACHE_FA10_TRANSACTION": self.transaction,
            "RUNTIME_CACHE_FA10_INDEX_SHA256": old["RUNTIME_CACHE_36B_INDEX_SHA256"],
            "RUNTIME_CACHE_FA10_MANIFEST_SHA256": old["RUNTIME_CACHE_36B_MANIFEST_SHA256"],
            "RUNTIME_CACHE_FA10_INTENT_SHA256": old["RUNTIME_CACHE_36B_INTENT_SHA256"],
            "RUNTIME_CACHE_FA10_NEGATIVE_JOURNAL_SHA256":
                old["RUNTIME_CACHE_36B_NEGATIVE_JOURNAL_SHA256"],
            "RUNTIME_CACHE_FA10_ACCEPTANCE_SHA256": old["RUNTIME_CACHE_36B_ACCEPTANCE_SHA256"],
            "RUNTIME_CACHE_FA10_LOCK_SHA256": old["RUNTIME_CACHE_36B_LOCK_SHA256"],
        }
        extra = self.releases / self.candidate / "frontend-runtime/.next/cache/arbitrary.txt"
        extra.write_text("not an image cache entry\n"); extra.chmod(0o644)
        payload = json.loads(manifest.read_text())
        payload["cacheEntries"].append({
            "path": "frontend-runtime/.next/cache/arbitrary.txt", "type": "file",
            "mode": 0o644, "size": extra.stat().st_size, "sha256": sha(extra),
        })
        put(manifest, payload)
        self.inputs = replace(self.inputs,
                              runtime_cache_reconciliation_sha256=sha(manifest))
        driver = self._driver()
        with patch.multiple(deploy, **constants):
            with self.assertRaisesRegex(deploy.Denied, "runtime_cache_reconciliation_entries"):
                driver.finalize()
        self.assertEqual(self.host.save_calls, 0)

    def test_private_data_overlay_is_fail_closed_without_relaxing_other_inventory(self) -> None:
        for drift, predicate in (("extra", "release_index_inventory"),
                                 ("symlink", "private_data_overlay_identity"),
                                 ("writable", "private_data_overlay_identity")):
            with self.subTest(drift=drift):
                self.tearDown(); self.setUp()
                root = self.releases / self.candidate
                overlay = root / "api-runtime/.data"
                if drift == "extra":
                    (root / "api-runtime/unindexed.txt").write_text("extra\n")
                elif drift == "symlink":
                    target = root / "api-runtime/private-target"; target.mkdir()
                    overlay.symlink_to(target)
                else:
                    overlay.mkdir(mode=0o775); overlay.chmod(0o775)
                with self.assertRaisesRegex(deploy.Denied, predicate):
                    self.api_only().preflight()
                self.assertEqual(self.host.save_calls, 0)
    def test_api_only_finalize_resume_never_repeats_save_or_retirement(self) -> None:
        driver = self.api_only(); driver.preflight(); driver.activate(); self.acceptance()
        driver.failpoints.add("after_save")
        with self.assertRaisesRegex(deploy.Denied, "injected:after_save"):
            driver.finalize()
        driver.finalize()
        self.assertEqual(self.host.save_calls, 1)
        self.assertEqual(self.host.retirement_calls, 1)

    def test_api_only_preserved_builder_closes_with_debt_and_releases_lock_once(self) -> None:
        driver = self.api_only(); driver.preflight(); driver.activate(); self.acceptance()
        original = self.host.run

        def preserve(command, **kwargs):
            result = original(command, **kwargs)
            if command[2:3] != ["execute"]:
                return result
            receipt_root = Path(command[command.index("--receipt-root") + 1])
            receipt = receipt_root / "execution-receipt.private.json"
            value = deploy.read_json(receipt)
            value["state"] = "DEPLOYED_RETENTION_INCOMPLETE"
            value["externalRetentionDebt"] = {
                "state": "PRESERVED_RETENTION_DEBT", "responsible": "fixture-owner",
                "retainedBytes": 1024, "expiresAtUtc": "2099-01-01T00:00:00Z",
                "preservedPaths": ["/builder/source", "/builder/api-runtime", "/builder/frontend-runtime"],
            }
            put(receipt, value)
            return subprocess.CompletedProcess(command, 0, json.dumps({
                "result": value["state"], "receiptSha256": sha(receipt),
            }), "")

        self.host.run = preserve
        driver.finalize()
        journal = driver._journal_read()
        self.assertEqual(journal["state"], "DEPLOYED_RETENTION_INCOMPLETE")
        self.assertEqual(journal["saveCount"], 1)
        self.assertEqual(self.host.save_calls, 1)
        self.assertEqual(self.host.retirement_calls, 1)
        self.assertFalse(self.lock.exists())
        self.assertTrue((driver.release_root / "DEPLOYED").exists())
        self.assertEqual(self.stable["frontend"].resolve(),
                         self.releases / self.rollback / "frontend-runtime")
        with self.assertRaisesRegex(deploy.Denied, "finalize_state"):
            driver.finalize()
        self.assertEqual(self.host.save_calls, 1)
        self.assertEqual(self.host.retirement_calls, 1)

    def test_api_only_partial_retirement_is_terminal_without_retry(self) -> None:
        driver = self.api_only(); driver.preflight(); driver.activate(); self.acceptance()
        original = self.host.run

        def fail_retirement(command: list[str], *, timeout: float = 40) -> subprocess.CompletedProcess[str]:
            if len(command) > 3 and command[2] == "execute" and "--intent" in command:
                self.host.retirement_calls += 1
                return subprocess.CompletedProcess(command, 2, "partial\n", "RETENTION_DENY\n")
            return original(command, timeout=timeout)

        self.host.run = fail_retirement  # type: ignore[method-assign]
        driver.finalize()
        self.assertEqual(driver._journal_read()["state"], "DEPLOYED_RETENTION_INCOMPLETE")
        self.assertEqual(self.host.retirement_calls, 1)

    def test_only_exact_supported_component_sets_are_accepted(self) -> None:
        for components in ((), ("frontend",), ("frontend", "api"),
                           ("worker", "api"), ("frontend", "worker")):
            with self.subTest(components=components):
                self.tearDown(); self.setUp()
                self.inputs = dataclasses.replace(self.inputs, components=components)
                with self.assertRaisesRegex(
                        deploy.Denied,
                        "components_must_be_api_api_frontend_worker_api_worker_or_three_component"):
                    self._driver().preflight()

    def test_preflight_without_bindings_passes_and_authenticates_existing_records(self) -> None:
        self.driver.preflight()
        journal = self.driver._journal_read()
        self.assertEqual(journal["state"], "PREFLIGHT_PASS")
        self.assertEqual(set(journal["preflight"]["processes"]), {"api", "frontend"})
        self.assertNotIn("definition", self.runtime_manifest.read_text())
        self.assertEqual(len([event for event in self.host.events if event.startswith("WAIT:preflight")]), 2)

    def test_activation_restarts_api_before_frontend_without_delete_start_or_update_env(self) -> None:
        self.driver.preflight(); self.driver.activate()
        mutations = [event for event in self.host.events if event.startswith("PM2:")]
        self.assertEqual(mutations, ["PM2:restart re7-whatsapp-agent",
                                     "PM2:restart re7-admin-front"])
        self.assertFalse(any(event.startswith(("PM2:delete ", "PM2:start "))
                             or "--update-env" in event for event in mutations))
        self.assertEqual(self.driver._journal_read()["state"], "AWAITING_ACCEPTANCE")

    def test_three_component_activation_uses_one_worker_definition_without_overlap(self) -> None:
        driver = self.three_component()
        driver.preflight(); driver.activate()
        mutations = [event for event in self.host.events if event.startswith("PM2:")]
        self.assertEqual(mutations[:2], ["PM2:restart re7-whatsapp-agent",
                                        "PM2:restart re7-admin-front"])
        self.assertEqual(mutations[2].split(), ["PM2:delete", "re7-whatsapp-web-worker"])
        self.assertEqual(mutations[3].split()[-2:], ["--only", "re7-whatsapp-web-worker"])
        self.assertTrue(mutations[3].startswith("PM2:start "))
        self.assertFalse(any("--update-env" in event for event in mutations))
        journal = driver._journal_read()
        self.assertEqual(journal["state"], "AWAITING_ACCEPTANCE")
        self.assertEqual(journal["components"], list(deploy.THREE_COMPONENTS))
        self.assertEqual(journal["candidate"]["readiness"]["worker"]["processCardinality"], 1)
        self.assertEqual(self.stable["worker"].resolve(),
                         self.releases / self.candidate / "worker-runtime")

    def test_historical_graph_coverage_reaches_integral_finalize(self) -> None:
        self.historical_graph_coverage_reaches_integral_finalize()

    def test_historical_graph_coverage_reaches_schema6_acceptance_v2(self) -> None:
        self.historical_graph_coverage_reaches_integral_finalize(schema6=True)

    def historical_graph_coverage_reaches_integral_finalize(self, *, schema6=False) -> None:
        self.three_component()
        self.stable["worker"].symlink_to(self.releases / self.rollback / "worker-runtime")
        entrypoints = {"api": "dist/index.js", "frontend": "node_modules/next/dist/bin/next"}
        current_runtime = deploy.read_json(self.runtime_manifest)
        rollback_releases = json.loads(json.dumps(current_runtime["rollbackReleases"]))
        selected = {"api": "immutable-live-api", "frontend": "immutable-live-front", "worker": self.rollback}
        for component, entry in entrypoints.items():
            release = selected[component]
            self._release(release, "rollback-build", "c" * 40)
            root = self.releases / release
            runtime = root / deploy.RUNTIME_DIR[component]
            self.stable[component].unlink()
            self.stable[component].symlink_to(runtime)
            row = self.host.rows[deploy.PROCESS_NAMES[component]]
            self.host.process_cwds[row["pid"]] = runtime
            current_runtime["rollbackReleases"][component].update(
                releaseId=release, manifestSha256=sha(root / "manifest.json"),
                indexSha256=sha(root / "index.sha256"), entrySha256=sha(runtime / entry))
        put(self.runtime_manifest, current_runtime)
        if schema6:
            runtime_gate = self.enable_read_state_cutover(predecessor_release=selected["api"])
            self.bind_compiled_temporal_authority(runtime_gate)
            runtime = deploy.read_json(self.runtime_manifest)
            runtime["predecessorReleases"] = current_runtime["rollbackReleases"]
            runtime["rollbackReleases"] = rollback_releases
            for identity in (*runtime["predecessorReleases"].values(), *rollback_releases.values()):
                root = self.releases / identity["releaseId"]
                identity.update(manifestSha256=sha(root / "manifest.json"), indexSha256=sha(root / "index.sha256"))
            for role, release in (("candidate", self.candidate), ("rollback", self.rollback)):
                binding = runtime["workerPm2"][role]
                source_artifact = Path(binding["sourceArtifact"])
                source_definition = deploy.read_json(source_artifact)
                root = self.releases / release
                source_definition["releaseIdentity"].update(
                    releaseManifestSha256=sha(root / "manifest.json"),
                    componentTreeSha256=sha(root / "index.sha256"))
                put(source_artifact, source_definition)
                binding["sourceSha256"] = sha(source_artifact)
            put(self.runtime_manifest, runtime)
        historical_roles = {c: f"immutable-historical-{c}" for c in deploy.THREE_COMPONENTS}
        for component, release in historical_roles.items():
            (self.releases / release / deploy.RUNTIME_DIR[component]).mkdir(parents=True)
        retirement = generation_fixture.Fixture(active=True, release_id=self.candidate)
        self.addCleanup(retirement.close)
        self.releases.chmod(0o755)
        policy = deploy.read_json(retirement.policy)
        policy["canonicalRoots"]["releases"] = {
            "path": str(self.releases), "ownerUid": os.geteuid(), "groupGid": os.getegid(),
            "allowedModes": [f"{stat.S_IMODE(self.releases.stat().st_mode):04o}"],
        }
        put(retirement.policy, policy)
        generation = deploy.read_json(retirement.contract)
        generation["artifacts"] = [artifact for artifact in generation["artifacts"]
                                    if artifact["class"] in {"PACKAGE_PRESERVE", "EVIDENCE_PRESERVE"}]
        put(retirement.contract, generation)
        custody = retirement.evidence_root / "coverage"
        custody.mkdir(mode=0o700)
        source = self.base / "historical-graph.private.json"
        template = self.retirement.operational_state
        operational = deploy.read_json(retirement.operational)
        graph_keys = generation_fixture.MODULE.RICH_GRAPH_KEYS
        graph = {key: operational[key] for key in graph_keys}
        graph.update(activeReleases=list(selected.values()), rollbackReleases=list(historical_roles.values()),
                     installedVerifiedReleases=[self.candidate, *selected.values(), *historical_roles.values()],
                     immediateRollbackReleases={key: historical_roles[key] for key in ("api", "frontend")})
        put(source, graph)
        operational.update(graph)
        operational["canonicalRoots"]["releases"] = str(self.releases)
        operational["deploymentState"] = {"state": "PENDING"}
        retirement.pm2_state.write_text(json.dumps(list(self.host.rows.values())))
        operational["observations"]["pm2"]["fingerprintSha256"] = (
            FixtureDriver._retirement_pm2_fingerprint(list(self.host.rows.values())))
        operational["observations"]["dump"] = {"path": str(self.dump), "sha256": sha(self.dump)}
        operational["observations"]["currentLinks"] = [
            {"path": str(link), "target": str(link.resolve(strict=True))}
            for link in self.stable.values()]

        def file_binding(path: Path) -> dict[str, str]:
            return {"path": str(path), "sha256": sha(path)}

        operational["observations"]["releaseGraph"] = file_binding(source)
        put(template, operational)
        original_graph = source.read_bytes()
        original_template = template.read_bytes()
        historical_graph = dict(graph, immediateRollbackReleases=historical_roles)
        evidence = {}
        for component, promoted in (("worker", ["api", "worker"]),
                                     ("frontend", list(deploy.THREE_COMPONENTS)), ("api", ["api"])):
            release = selected[component]
            historical_tx = self.base / f"historical-{component}"
            marker = self.releases / release / "DEPLOYED"
            terminal_graph = historical_tx / "generation-release-graph.final.private.json"
            terminal_state = historical_tx / "generation-operational.final.private.json"
            historical_runtime = historical_tx / "runtime.private.json"
            historical_journal = historical_tx / "transaction.v1.private.json"
            receipt = historical_tx / "execution-receipt.private.json"
            terminal = "DEPLOYED_RETENTION_INCOMPLETE"
            manifest = {
                "schemaVersion": 6, "mode": "fixed-current-existing-pm2",
                "controlPlaneSha": self.control_plane,
                "predecessorReleases": {c: {"releaseId": historical_roles[c]} for c in promoted},
                "rollbackReleases": {c: {"releaseId": "immutable-durable"} for c in promoted},
            }
            put(historical_runtime, manifest)
            put(terminal_graph, historical_graph)
            put(terminal_state, {"releaseId": release, "targetCommit": "c" * 40,
                                 "immediateRollbackReleases": historical_roles,
                                 "observations": {"releaseGraph": file_binding(terminal_graph),
                                                  "currentLinks": operational["observations"]["currentLinks"]}})
            put(receipt, {"state": terminal, "intentSha256": "f" * 64})
            payload = {"release": release, "target": "c" * 40, "controlPlane": self.control_plane,
                       "accepted": "ACEITE TÉCNICO PASS", "components": promoted, "dumpSha256": "d" * 64}
            put(marker, payload)
            journal = {
                "binding": {"release": release, "target": "c" * 40, "controlPlane": self.control_plane,
                            "transactionRoot": str(historical_tx), "components": promoted,
                            "runtimeManifest": str(historical_runtime), "runtimeManifestSha256": sha(historical_runtime),
                            "generationRetirement": {"receiptRoot": str(historical_tx), "intentSha256": "f" * 64}},
                "state": terminal, "saveCount": 1, "deployedMarkerCreated": True,
                "deployedMarkerSha256": sha(marker), "finalDumpSha256": "d" * 64,
                "components": promoted, "activationProgress": promoted,
                "finalize": {"lockReleaseStarted": True, "markerPayload": payload},
                "generationRetirementState": terminal,
                "generationRetirement": {"receiptSha256": sha(receipt),
                                         "operationalStatePath": str(terminal_state),
                                         "operationalStateSha256": sha(terminal_state)},
                "preflight": {"selections": {c: {"releaseId": historical_roles[c], "physicalRuntime":
                    str(self.releases / historical_roles[c] / deploy.RUNTIME_DIR[c])} for c in promoted}},
                "previous": {"releases": {c: historical_roles[c] for c in promoted},
                             "durableRollbackReleases": {c: "immutable-durable" for c in promoted}},
            }
            put(historical_journal, journal)
            evidence[component] = {"runtimeManifest": file_binding(historical_runtime),
                                   "transactionJournal": file_binding(historical_journal)}
        request_path = custody / "request.private.json"
        request = {"schemaVersion": 2, "reconciliationId": "fixture-coverage",
                   "purpose": "COMPLETE_HISTORICAL_ROLLBACK_COVERAGE", "entries": [],
                   "releaseRoot": str(self.releases), "sourceGraph": file_binding(source),
                   "operationalState": file_binding(template), "activationEvidence": evidence}
        outputs = {name: custody / f"{name}.private.json"
                   for name in ("graph", "projection", "receipt", "operational")}

        def reconcile(value):
            put(request_path, value)
            return generation_fixture.invoke(
                "reconcile-release-graph", "--request", str(request_path),
                "--request-sha256", sha(request_path),
                *(arg for name, path in outputs.items() for arg in (f"--{name}-output", str(path))))

        # Exercise the same driver gate the malformed graph would hit before activation.
        self.retirement = dataclasses.replace(self.retirement, operational_state_sha256=sha(template))
        self.inputs = dataclasses.replace(self.inputs, retirement=self.retirement,
                                          runtime_manifest_sha256=sha(self.runtime_manifest))
        graph_denial = "rollback_role_historical_graph" if schema6 else "rollback_role_reconciliation_required"
        with self.assertRaisesRegex(deploy.Denied, graph_denial):
            self._driver().preflight()
        for change, reason in (
            ({"activationEvidence": {"api": evidence["api"]}}, "release_reconciliation_coverage_source"),
            ({"entries": [{}]}, "release_reconciliation_request_schema"),
            ({"sourceGraph": {"path": str(source), "sha256": "0" * 64}}, "private_hash"),
        ):
            failure = reconcile(dict(request, **change))
            self.assertNotEqual(failure.returncode, 0)
            self.assertIn(reason, failure.stderr)
            self.assertFalse(any(path.exists() for path in outputs.values()))

        for variant, reason in (
            (dict(journal, components=["frontend"]), "release_reconciliation_terminal_activation"),
            (dict(journal, state="FAILED"), "release_reconciliation_terminal_activation"),
            (dict(journal, deployedMarkerCreated=False), "release_reconciliation_terminal_activation"),
            (dict(journal, previous=dict(journal["previous"],
                 releases=dict(journal["previous"]["releases"], api=self.rollback))),
             "release_reconciliation_immediate_rollback_identity"),
        ):
            put(historical_journal, variant)
            changed = dict(evidence, api=dict(evidence["api"], transactionJournal=file_binding(historical_journal)))
            failure = reconcile(dict(request, activationEvidence=changed))
            self.assertNotEqual(failure.returncode, 0)
            self.assertIn(reason, failure.stderr)
        put(historical_journal, journal)
        put(historical_runtime, dict(manifest, schemaVersion=5))
        self.assertIn("private_hash", reconcile(request).stderr)
        put(historical_runtime, manifest)
        self.stable["api"].unlink()
        self.stable["api"].symlink_to(self.releases / self.candidate / "api-runtime")
        self.assertIn("release_reconciliation_coverage_selection", reconcile(request).stderr)
        self.stable["api"].unlink()
        self.stable["api"].symlink_to(self.releases / selected["api"] / "api-runtime")
        for changed_map, protected, reason in (
            (graph["immediateRollbackReleases"], [], "release_reconciliation_graph:source"),
            (dict(graph["immediateRollbackReleases"], api=self.rollback),
             [*historical_roles.values(), self.rollback], "release_reconciliation_coverage_existing_role"),
        ):
            changed_graph = dict(graph, immediateRollbackReleases=changed_map, rollbackReleases=protected)
            put(source, changed_graph)
            put(template, dict(operational, **changed_graph) | {
                "observations": dict(operational["observations"], releaseGraph=file_binding(source))})
            failure = reconcile(dict(request, sourceGraph=file_binding(source),
                                     operationalState=file_binding(template)))
            self.assertIn(reason, failure.stderr)
        source.write_bytes(original_graph)
        template.write_bytes(original_template)

        completed = reconcile(request)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(original_graph, source.read_bytes())
        self.assertEqual(original_template, template.read_bytes())
        successor = deploy.read_json(outputs["graph"])
        self.assertEqual(historical_graph, successor)
        self.assertEqual([], deploy.read_json(outputs["receipt"])["results"])
        self.assertEqual(0, deploy.read_json(outputs["receipt"])["destructiveCommands"])
        self.assertEqual(file_binding(outputs["operational"]),
                         deploy.read_json(outputs["receipt"])["successorOperationalState"])
        self.assertIn("release_reconciliation_output_identity", reconcile(request).stderr)

        admission_spec = importlib.util.spec_from_file_location(
            "coverage_admission_fixture", ROOT / "scripts/ci/test-deploy-preparation-admission.py")
        admission_module = importlib.util.module_from_spec(admission_spec)
        admission_spec.loader.exec_module(admission_module)
        admission = admission_module.AdmissionTests()
        admission.setUp()
        self.addCleanup(admission.tearDown)
        value = admission.v3_request(deploy.THREE_COMPONENTS)
        value.update(generationId=self.candidate, releaseId=self.candidate, targetCommit=self.target,
                     operationalStateTemplate=file_binding(outputs["operational"]))
        policy_control = next(item for item in value["controlPlaneArtifacts"] if item["role"] == "root-policy")
        policy_source = Path(policy_control["sourcePath"])
        policy_source.write_bytes(retirement.policy.read_bytes())
        policy_control["sourceSha256"] = sha(policy_source)
        graph_check = next(item for item in value["checks"] if item["name"] == "release-graph")
        graph_check.update(file_binding(outputs["graph"]))
        assertion = next(item for item in value["assertions"] if item["name"] == "release-graph-authenticated")
        canonical_receipt = deploy.read_json(outputs["receipt"])
        canonical_projection = deploy.read_json(outputs["projection"])
        legacy_text = admission.assertion_evidence["release-graph-authenticated"]
        assertion.update(evidencePath=str(legacy_text), evidenceSha256=sha(legacy_text))
        rejected, denied = admission.run_request(value)
        self.assertEqual(2, rejected.returncode, denied)
        self.assertFalse(Path(value["finalRoot"]).exists())
        for label, substitute in (
            ("text", b"prior historical evidence\n"),
            ("array", b"[]\n"),
            ("no-purpose", generation_fixture.MODULE.canonical(
                {key: item for key, item in canonical_receipt.items() if key != "purpose"})),
            ("wrong-purpose", generation_fixture.MODULE.canonical(dict(canonical_receipt, purpose="other"))),
            ("incomplete", generation_fixture.MODULE.canonical(
                {key: item for key, item in canonical_receipt.items() if key != "activationEvidence"})),
        ):
            forged_receipt = custody / f"substitute-{label}.private.json"
            forged_receipt.write_bytes(substitute)
            forged_receipt.chmod(0o600)
            forged_projection = custody / f"projection-{label}.private.json"
            put(forged_projection, dict(canonical_projection, reconciliationReceipt=file_binding(forged_receipt)))
            assertion.update(evidencePath=str(forged_projection), evidenceSha256=sha(forged_projection))
            rejected, denied = admission.run_request(value)
            self.assertEqual(2, rejected.returncode, denied)
            self.assertIn("historical_coverage", " ".join(denied["errors"]))
            self.assertFalse(Path(value["finalRoot"]).exists())
        for label, projection in (
            ("wrong-graph", dict(canonical_projection, successorGraph=file_binding(source))),
            ("without-protection", dict(canonical_projection, protectedGraphPaths=[])),
        ):
            wrong = custody / f"projection-{label}.private.json"
            put(wrong, projection)
            assertion.update(evidencePath=str(wrong), evidenceSha256=sha(wrong))
            rejected, denied = admission.run_request(value)
            self.assertEqual(2, rejected.returncode, denied)
            self.assertFalse(Path(value["finalRoot"]).exists())
        assertion.update(evidencePath=str(outputs["projection"]), evidenceSha256=sha(outputs["projection"]))
        parked_receipt = custody / "unavailable-receipt.private.json"
        outputs["receipt"].rename(parked_receipt)
        rejected, denied = admission.run_request(value)
        self.assertEqual(2, rejected.returncode, denied)
        self.assertIn("historical_coverage:receipt", " ".join(denied["errors"]))
        self.assertFalse(Path(value["finalRoot"]).exists())
        parked_receipt.rename(outputs["receipt"])
        admitted, report = admission.run_request(value)
        self.assertEqual(0, admitted.returncode, report)
        self.assertEqual("P00_AGGREGATE_ADMISSION_PASS", report["result"])
        self.assertEqual(file_binding(outputs["projection"]), report["historicalRollbackCoverage"]["projection"])
        admitted_state = Path(report["operationalStatePath"])
        self.assertEqual(sha(admitted_state), report["operationalStateSha256"])
        self.assertNotIn("historicalRollbackCoverage", deploy.read_json(admitted_state))
        retirement.operational = admitted_state
        prepared = retirement.prepare()
        self.assertEqual(prepared.returncode, 0, prepared.stderr)
        self.assertEqual([], deploy.read_json(retirement.intent)["commands"])
        authorization = retirement.authorize("coverage-retirement-once")
        tool = retirement.root / "retirement-tool"
        tool.mkdir(mode=0o700)
        for name in ("generation-retirement.py", "preparation_artifact_lifecycle.py",
                     "operational_state_contract.py"):
            (tool / name).write_bytes((ROOT / "scripts" / name).read_bytes())
            (tool / name).chmod(0o600)
        script = tool / "generation-retirement.py"
        self.generation_contract = retirement.contract
        self.retirement = deploy.RetirementBinding(
            script, sha(script), retirement.intent, sha(retirement.intent), authorization, sha(authorization),
            admitted_state, sha(admitted_state), retirement.policy, sha(retirement.policy),
            custody / "terminal-receipt", retirement.review, self.lock)
        self.inputs = dataclasses.replace(self.inputs, retirement=self.retirement)
        driver = self._consumed_driver() if schema6 else self._driver()
        run_host = self.host.run
        retirement_results = []

        def run_with_real_retirement(command, **kwargs):
            if command[1:3] == [str(script), "execute"]:
                retirement.pm2_state.write_text(json.dumps(list(self.host.rows.values())))
                self.host.retirement_calls += 1
                result = subprocess.run(command, capture_output=True, text=True, **kwargs)
                retirement_results.append(result)
                return result
            return run_host(command, **kwargs)

        self.host.run = run_with_real_retirement
        self.driver = driver
        driver.preflight(); driver.activate()
        if schema6:
            materializer, request = self.acceptance_materializer_request()
            accepted = self.run_acceptance_materializer(materializer, request)
            self.assertEqual(0, accepted.returncode, accepted.stderr)
            self.assertEqual(2, deploy.read_json(driver.acceptance)["schemaVersion"])
            finalize_spec = importlib.util.spec_from_file_location(
                "coverage_finalize_fixture", ROOT / "scripts/ci/verify-normal-consumed-finalize-isolated.py")
            finalize_fixture = importlib.util.module_from_spec(finalize_spec)
            finalize_spec.loader.exec_module(finalize_fixture)
            finalize_fixture.install_live_next_image_cache(self)
            successor, successor_driver, wrapper, materializer = finalize_fixture.commit_successor_control_plane(
                self.base / "control-source", "coverage V2 successor", preserve_driver=True)
            request, output = finalize_fixture.normal_materialization_request(self, custody, wrapper, successor)
            value_v2 = deploy.read_json(request)
            cache_manifest = custody / "runtime-cache-v2.private.json"
            value_v2.update(driver=str(successor_driver), driverSha256=sha(successor_driver),
                            cacheManifestOutput=str(cache_manifest),
                            acceptanceJournalOutput=str(custody / "accepted-journal.private.json"))
            value_v2.pop("wrapperControlPlane")
            with patch.object(sys, "dont_write_bytecode", True):
                module = finalize_fixture.load("coverage_finalize_materializer", materializer)
                with patch.object(module, "RELEASES_ROOT", self.releases):
                    result = module.publish_initial_cache_finalize(value_v2)
            self.assertEqual(sha(output), result["request"]["sha256"])
            argv = deploy.read_json(output)["finalizeArgv"]
            self.assertEqual(str(cache_manifest), argv[argv.index("--runtime-cache-reconciliation") + 1])
            self.assertEqual(result["cacheReconciliation"]["sha256"], sha(cache_manifest))
            driver.inputs = dataclasses.replace(driver.inputs, runtime_cache_reconciliation=cache_manifest,
                                                runtime_cache_reconciliation_sha256=sha(cache_manifest))
            # The fixture host routes Git calls for ROOT. The materializer
            # authenticated the real successor checkout and identical driver blob above.
            driver.repo = ROOT
            self.host.control_plane = successor
        else:
            self.acceptance()
        self.external_lock()
        with patch.dict(os.environ, {deploy.EXTERNAL_LOCK_ENV: "1"}):
            driver.finalize()
        self.assertEqual(1, driver._journal_read()["saveCount"])
        self.assertEqual(1, self.host.retirement_calls)
        self.assertEqual(1, len(retirement_results), driver._journal_read().get("generationRetirement"))
        self.assertEqual(0, retirement_results[0].returncode, retirement_results[0].stderr)
        final = deploy.read_json(self.transaction / "generation-release-graph.final.private.json")
        self.assertEqual([self.candidate], final["activeReleases"])
        self.assertEqual(selected, final["immediateRollbackReleases"])
        self.assertTrue(set(historical_roles.values()).issubset(final["rollbackReleases"]))
        terminal_receipt = deploy.read_json(self.retirement.receipt_root / "execution-receipt.private.json")
        self.assertEqual("DEPLOYED_SANITIZED", terminal_receipt["state"])
        self.assertEqual(0, terminal_receipt["attemptedCommands"])
        self.assertTrue(self.lock.is_file())  # The wrapper owns release of its inherited lock.

    def test_worker_only_uses_integral_payload_and_preserves_api_frontend(self) -> None:
        driver = self.worker_only()
        before_links = {component: self.stable[component].resolve()
                        for component in deploy.COMPONENTS}
        before_processes = {
            component: dict(self.host.rows[deploy.PROCESS_NAMES[component]])
            for component in deploy.COMPONENTS
        }
        driver.preflight(); driver.activate()
        mutations = [event for event in self.host.events if event.startswith("PM2:")]
        self.assertEqual(len(mutations), 2)
        self.assertEqual(mutations[0].split(),
                         ["PM2:delete", "re7-whatsapp-web-worker"])
        self.assertEqual(mutations[1].split()[-2:],
                         ["--only", "re7-whatsapp-web-worker"])
        self.assertTrue(mutations[1].startswith("PM2:start "))
        self.assertFalse(any("re7-whatsapp-agent" in item or
                             "re7-admin-front" in item for item in mutations))
        self.assertEqual({component: self.stable[component].resolve()
                          for component in deploy.COMPONENTS}, before_links)
        self.assertEqual({component: self.host.rows[deploy.PROCESS_NAMES[component]]
                          for component in deploy.COMPONENTS}, before_processes)
        journal = driver._journal_read()
        self.assertEqual(journal["components"], ["worker"])
        self.assertEqual(journal["activationProgress"], ["worker"])
        self.assertEqual(set(journal["candidate"]["processes"]),
                         {"api", "frontend", "worker"})

    def test_api_worker_uses_integral_payload_and_preserves_frontend_identity(self) -> None:
        driver = self.api_worker()
        frontend_link = self.stable["frontend"].resolve()
        frontend_process = json.loads(json.dumps(
            self.host.rows[deploy.PROCESS_NAMES["frontend"]]))

        driver.preflight(); driver.activate()

        mutations = [event for event in self.host.events if event.startswith("PM2:")]
        self.assertEqual(mutations[0], "PM2:restart re7-whatsapp-agent")
        self.assertEqual(mutations[1].split(), ["PM2:delete", "re7-whatsapp-web-worker"])
        self.assertEqual(mutations[2].split()[-2:], ["--only", "re7-whatsapp-web-worker"])
        self.assertFalse(any("re7-admin-front" in event for event in mutations))
        self.assertEqual(self.stable["frontend"].resolve(), frontend_link)
        self.assertEqual(
            self.host.rows[deploy.PROCESS_NAMES["frontend"]], frontend_process)
        journal = driver._journal_read()
        self.assertEqual(journal["components"], ["api", "worker"])
        self.assertEqual(journal["activationProgress"], ["api", "worker"])
        self.assertEqual(journal["candidate"]["processes"]["frontend"],
                         journal["previous"]["processes"]["frontend"])
        self.assertEqual(driver._payload_components(), deploy.THREE_COMPONENTS)

    def test_api_worker_api_failure_returns_only_api_and_preserves_worker_frontend(self) -> None:
        driver = self.api_worker()
        frontend = json.loads(json.dumps(self.host.rows[deploy.PROCESS_NAMES["frontend"]]))
        worker = json.loads(json.dumps(self.host.rows[deploy.PROCESS_NAMES["worker"]]))
        links = {component: self.stable[component].resolve()
                 for component in deploy.THREE_COMPONENTS}
        self.host.wait_fail = "api"
        driver.preflight()
        with self.assertRaisesRegex(deploy.Denied, "READINESS_TIMEOUT:api"):
            driver.activate()
        journal = driver._journal_read()
        self.assertEqual(journal["state"], "ROLLED_BACK")
        self.assertEqual(journal["activationAttempted"], ["api"])
        self.assertEqual(journal["rollback"]["restoredComponents"], ["api"])
        self.assertEqual(self.host.rows[deploy.PROCESS_NAMES["frontend"]], frontend)
        self.assertEqual(self.host.rows[deploy.PROCESS_NAMES["worker"]], worker)
        self.assertEqual({component: self.stable[component].resolve()
                          for component in deploy.THREE_COMPONENTS}, links)
        self.assertEqual(self.host.save_calls, 0)

    def test_api_worker_worker_failure_returns_api_and_worker_without_frontend_effect(self) -> None:
        driver = self.api_worker()
        frontend_link = self.stable["frontend"].resolve()
        frontend = json.loads(json.dumps(self.host.rows[deploy.PROCESS_NAMES["frontend"]]))
        self.host.worker_candidate_start_fail = True
        driver.preflight()
        with self.assertRaisesRegex(deploy.Denied, "injected:worker_candidate_start"):
            driver.activate()
        journal = driver._journal_read()
        self.assertEqual(journal["state"], "ROLLED_BACK")
        self.assertEqual(journal["activationAttempted"], ["api", "worker"])
        self.assertEqual(journal["rollback"]["restoredComponents"], ["worker", "api"])
        self.assertEqual(self.stable["frontend"].resolve(), frontend_link)
        self.assertEqual(self.host.rows[deploy.PROCESS_NAMES["frontend"]], frontend)
        self.assertFalse(any("re7-admin-front" in event for event in self.host.events))
        self.assertEqual(self.host.save_calls, 0)

    def test_api_worker_acceptance_rollback_and_finalize_preserve_frontend(self) -> None:
        for action in ("rollback", "finalize"):
            with self.subTest(action=action):
                self.tearDown(); self.setUp()
                driver = self.api_worker()
                frontend_link = self.stable["frontend"].resolve()
                frontend = json.loads(json.dumps(
                    self.host.rows[deploy.PROCESS_NAMES["frontend"]]))
                driver.preflight(); driver.activate()
                if action == "rollback":
                    driver.rollback()
                    self.assertEqual(driver._journal_read()["state"], "ROLLED_BACK")
                    self.assertEqual(driver._journal_read()["rollback"]["restoredComponents"],
                                     ["worker", "api"])
                    self.assertEqual(self.host.save_calls, 0)
                else:
                    self.acceptance(); driver.finalize()
                    journal = driver._journal_read()
                    self.assertEqual(journal["saveCount"], 1)
                    self.assertEqual(self.host.save_calls, 1)
                    marker = json.loads((driver.release_root / "DEPLOYED").read_text())
                    self.assertEqual(marker["components"], ["api", "worker"])
                self.assertEqual(self.stable["frontend"].resolve(), frontend_link)
                self.assertEqual(self.host.rows[deploy.PROCESS_NAMES["frontend"]], frontend)
                self.assertFalse(any("re7-admin-front" in event for event in self.host.events))

    def test_api_worker_rollback_resume_does_not_repeat_worker_or_touch_frontend(self) -> None:
        driver = self.api_worker()
        frontend = json.loads(json.dumps(self.host.rows[deploy.PROCESS_NAMES["frontend"]]))
        self.host.worker_candidate_start_fail = True
        driver.failpoints.add("rollback_worker_after_start_effect")
        driver.preflight()
        with self.assertRaisesRegex(deploy.Denied, "injected:rollback_worker_after_start_effect"):
            driver.activate()
        rollback_definition = str(self.base / "worker-rollback.pm2.private.json")
        rollback_start = ("PM2:start " + rollback_definition +
                          " --only " + deploy.PROCESS_NAMES["worker"])
        self.assertEqual(self.host.events.count(rollback_start), 1)
        self.host.worker_candidate_start_fail = False
        driver.rollback()
        self.assertEqual(driver._journal_read()["state"], "ROLLED_BACK")
        self.assertEqual(self.host.events.count(rollback_start), 1)
        self.assertEqual(self.host.rows[deploy.PROCESS_NAMES["frontend"]], frontend)
        self.assertFalse(any("re7-admin-front" in event for event in self.host.events))

    def test_worker_only_failure_rolls_back_only_worker_and_is_resumable(self) -> None:
        driver = self.worker_only()
        api_frontend = {component: self.stable[component].resolve()
                        for component in deploy.COMPONENTS}
        self.host.worker_candidate_start_fail = True
        driver.failpoints.add("rollback_worker_after_start_effect")
        driver.preflight()
        with self.assertRaisesRegex(deploy.Denied,
                                    "injected:rollback_worker_after_start_effect"):
            driver.activate()
        failed = driver._journal_read()
        self.assertEqual(failed["state"], "FAILED")
        self.assertEqual(failed["activationAttempted"], ["worker"])
        self.host.worker_candidate_start_fail = False
        driver.rollback()
        self.assertEqual(driver._journal_read()["state"], "ROLLED_BACK")
        self.assertEqual(self.stable["worker"].resolve(),
                         self.releases / self.rollback / "worker-runtime")
        self.assertEqual({component: self.stable[component].resolve()
                          for component in deploy.COMPONENTS}, api_frontend)
        self.assertEqual(self.host.save_calls, 0)

    def test_worker_only_v2_failure_preserves_ab_and_returns_only_to_ed74(self) -> None:
        driver = self.worker_only()
        persistent_root = self.enable_durable_persistence()
        ab_release = "immutable-ab-current"
        api_frontend_rollback = "immutable-444-durable-rollback"
        ed74_release = self.rollback
        self._release(ab_release, "ab-build", "d" * 40)
        self._release(api_frontend_rollback, "rollback-444-build", "e" * 40)

        ab_root = self.releases / ab_release
        rollback_root = self.releases / api_frontend_rollback
        for component in deploy.COMPONENTS:
            self.stable[component].unlink()
            runtime = ab_root / deploy.RUNTIME_DIR[component]
            os.symlink(runtime, self.stable[component])
            row = self.host.rows[deploy.PROCESS_NAMES[component]]
            row["pm2_env"]["pm_cwd"] = str(runtime)
            row["pm2_env"]["pm_exec_path"] = str(
                runtime / ("dist/index.js" if component == "api"
                           else "node_modules/next/dist/bin/next"))
            self.host.process_cwds[row["pid"]] = runtime.resolve()
        put(self.dump, list(self.host.rows.values()))

        runtime_manifest = json.loads(self.runtime_manifest.read_text())
        rollback_common = {
            "releaseId": api_frontend_rollback,
            "manifestSha256": sha(rollback_root / "manifest.json"),
            "indexSha256": sha(rollback_root / "index.sha256"),
        }
        runtime_manifest["schemaVersion"] = 5
        runtime_manifest["rollbackReleases"]["api"] = {
            **rollback_common,
            "entrySha256": sha(rollback_root / "api-runtime/dist/index.js"),
        }
        runtime_manifest["rollbackReleases"]["frontend"] = {
            **rollback_common,
            "entrySha256": sha(
                rollback_root / "frontend-runtime/node_modules/next/dist/bin/next"),
            "buildId": "rollback-444-build",
        }
        predecessor_common = {
            "releaseId": ab_release,
            "manifestSha256": sha(ab_root / "manifest.json"),
            "indexSha256": sha(ab_root / "index.sha256"),
        }
        runtime_manifest["predecessorReleases"] = {
            "api": {**predecessor_common,
                    "entrySha256": sha(ab_root / "api-runtime/dist/index.js")},
            "frontend": {**predecessor_common,
                         "entrySha256": sha(
                             ab_root / "frontend-runtime/node_modules/next/dist/bin/next"),
                         "buildId": "ab-build"},
            "worker": dict(runtime_manifest["rollbackReleases"]["worker"]),
        }
        put(self.runtime_manifest, runtime_manifest)

        operational = json.loads(self.retirement.operational_state.read_text())
        operational.update(
            activeReleases=[ab_release, ed74_release],
            rollbackReleases=[api_frontend_rollback, ed74_release],
            immediateRollbackReleases={
                "api": api_frontend_rollback,
                "frontend": api_frontend_rollback,
                "worker": ed74_release,
            },
            installedVerifiedReleases=[
                self.candidate, ab_release, api_frontend_rollback, ed74_release],
        )
        operational["observations"]["currentLinks"] = [
            {"path": str(path), "target": str(path.resolve())}
            for path in self.stable.values()
        ]
        operational["observations"]["pm2"]["fingerprintSha256"] = \
            driver._retirement_pm2_fingerprint(list(self.host.rows.values()))
        operational["observations"]["dump"] = {
            "path": str(self.dump), "sha256": sha(self.dump)}
        put(self.retirement.operational_state, operational)
        self.retirement = dataclasses.replace(
            self.retirement,
            operational_state_sha256=sha(self.retirement.operational_state))
        self.inputs = dataclasses.replace(
            self.inputs, runtime_manifest_sha256=sha(self.runtime_manifest),
            retirement=self.retirement)
        driver = self._driver()

        report = driver._enforce_durable_persistence(
            driver._authenticated_runtime_manifest(), "rollback")
        self.assertNotIn("rollbackAuthority", report)
        self.assertEqual(driver._payload_components(), deploy.THREE_COMPONENTS)
        before_links = {component: self.stable[component].resolve()
                        for component in deploy.COMPONENTS}
        before_processes = {
            component: json.loads(json.dumps(
                self.host.rows[deploy.PROCESS_NAMES[component]]))
            for component in deploy.COMPONENTS
        }
        root_identity = persistent_root.lstat().st_dev, persistent_root.lstat().st_ino

        self.host.worker_candidate_start_fail = True
        driver.failpoints.add("rollback_worker_after_start_effect")
        driver.preflight()
        with self.assertRaisesRegex(deploy.Denied,
                                    "injected:rollback_worker_after_start_effect"):
            driver.activate()
        self.host.worker_candidate_start_fail = False
        driver.rollback()

        journal = driver._journal_read()
        self.assertEqual(journal["state"], "ROLLED_BACK")
        self.assertEqual(journal["rollback"]["releaseRole"], "predecessor")
        self.assertEqual(journal["rollback"]["restoredComponents"], ["worker"])
        self.assertEqual(journal["previous"]["releases"], {
            "api": ab_release, "frontend": ab_release, "worker": ed74_release})
        self.assertEqual(journal["previous"]["durableRollbackReleases"], {
            "api": api_frontend_rollback,
            "frontend": api_frontend_rollback,
            "worker": ed74_release,
        })
        self.assertEqual({component: self.stable[component].resolve()
                          for component in deploy.COMPONENTS}, before_links)
        self.assertEqual({component: self.host.rows[deploy.PROCESS_NAMES[component]]
                          for component in deploy.COMPONENTS}, before_processes)
        self.assertFalse(any(
            "re7-whatsapp-agent" in event or "re7-admin-front" in event
            for event in self.host.events if event.startswith("PM2:")))
        self.assertEqual(self.stable["worker"].resolve(),
                         self.releases / ed74_release / "worker-runtime")
        self.assertEqual((persistent_root.lstat().st_dev, persistent_root.lstat().st_ino),
                         root_identity)
        self.assertEqual(self.host.save_calls, 0)

    def test_api_worker_v2_uses_ab_ed74_immediate_returns_and_preserves_444(self) -> None:
        driver = self.api_worker()
        persistent_root = self.enable_durable_persistence()
        ab_release = "immutable-ab-current"
        durable_rollback = "immutable-444-durable-rollback"
        ed74_release = self.rollback
        self._release(ab_release, "ab-build", "d" * 40)
        self._release(durable_rollback, "rollback-444-build", "e" * 40)
        ab_root = self.releases / ab_release
        rollback_root = self.releases / durable_rollback

        for component in deploy.COMPONENTS:
            self.stable[component].unlink()
            runtime = ab_root / deploy.RUNTIME_DIR[component]
            os.symlink(runtime, self.stable[component])
            row = self.host.rows[deploy.PROCESS_NAMES[component]]
            self.host.process_cwds[row["pid"]] = runtime.resolve()
        put(self.dump, list(self.host.rows.values()))

        runtime_manifest = json.loads(self.runtime_manifest.read_text())
        rollback_common = {
            "releaseId": durable_rollback,
            "manifestSha256": sha(rollback_root / "manifest.json"),
            "indexSha256": sha(rollback_root / "index.sha256"),
        }
        runtime_manifest["schemaVersion"] = 5
        runtime_manifest["rollbackReleases"]["api"] = {
            **rollback_common,
            "entrySha256": sha(rollback_root / "api-runtime/dist/index.js"),
        }
        runtime_manifest["rollbackReleases"]["frontend"] = {
            **rollback_common,
            "entrySha256": sha(
                rollback_root / "frontend-runtime/node_modules/next/dist/bin/next"),
            "buildId": "rollback-444-build",
        }
        predecessor_common = {
            "releaseId": ab_release,
            "manifestSha256": sha(ab_root / "manifest.json"),
            "indexSha256": sha(ab_root / "index.sha256"),
        }
        runtime_manifest["predecessorReleases"] = {
            "api": {**predecessor_common,
                    "entrySha256": sha(ab_root / "api-runtime/dist/index.js")},
            "frontend": {**predecessor_common,
                         "entrySha256": sha(
                             ab_root / "frontend-runtime/node_modules/next/dist/bin/next"),
                         "buildId": "ab-build"},
            "worker": dict(runtime_manifest["rollbackReleases"]["worker"]),
        }
        put(self.runtime_manifest, runtime_manifest)

        operational = json.loads(self.retirement.operational_state.read_text())
        operational.update(
            activeReleases=[ab_release, ed74_release],
            rollbackReleases=[durable_rollback, ed74_release],
            immediateRollbackReleases={
                "api": durable_rollback,
                "frontend": durable_rollback,
                "worker": ed74_release,
            },
            installedVerifiedReleases=[
                self.candidate, ab_release, durable_rollback, ed74_release],
        )
        operational["observations"]["currentLinks"] = [
            {"path": str(path), "target": str(path.resolve())}
            for path in self.stable.values()
        ]
        operational["observations"]["pm2"]["fingerprintSha256"] = \
            driver._retirement_pm2_fingerprint(list(self.host.rows.values()))
        operational["observations"]["dump"] = {
            "path": str(self.dump), "sha256": sha(self.dump)}
        put(self.retirement.operational_state, operational)
        self.retirement = dataclasses.replace(
            self.retirement,
            operational_state_sha256=sha(self.retirement.operational_state))
        self.inputs = dataclasses.replace(
            self.inputs, runtime_manifest_sha256=sha(self.runtime_manifest),
            retirement=self.retirement)
        driver = self._driver()

        report = driver._enforce_durable_persistence(
            driver._authenticated_runtime_manifest(), "rollback")
        self.assertNotIn("rollbackAuthority", report)
        frontend = json.loads(json.dumps(self.host.rows[deploy.PROCESS_NAMES["frontend"]]))
        frontend_link = self.stable["frontend"].resolve()
        root_identity = persistent_root.lstat().st_dev, persistent_root.lstat().st_ino
        self.host.worker_candidate_start_fail = True
        driver.preflight()
        with self.assertRaisesRegex(deploy.Denied, "injected:worker_candidate_start"):
            driver.activate()

        journal = driver._journal_read()
        self.assertEqual(journal["state"], "ROLLED_BACK")
        self.assertEqual(journal["rollback"]["releaseRole"], "predecessor")
        self.assertEqual(journal["rollback"]["restoredComponents"], ["worker", "api"])
        self.assertEqual(journal["previous"]["releases"], {
            "api": ab_release, "frontend": ab_release, "worker": ed74_release})
        self.assertEqual(journal["previous"]["durableRollbackReleases"], {
            "api": durable_rollback, "frontend": durable_rollback,
            "worker": ed74_release})
        self.assertEqual(self.stable["api"].resolve(), ab_root / "api-runtime")
        self.assertEqual(self.stable["worker"].resolve(),
                         self.releases / ed74_release / "worker-runtime")
        self.assertEqual(self.stable["frontend"].resolve(), frontend_link)
        self.assertEqual(self.host.rows[deploy.PROCESS_NAMES["frontend"]], frontend)
        self.assertEqual((persistent_root.lstat().st_dev, persistent_root.lstat().st_ino),
                         root_identity)
        self.assertFalse(any("re7-admin-front" in event for event in self.host.events))
        self.assertEqual(self.host.save_calls, 0)

    def test_worker_only_cannot_reuse_first_cutover_gate_v3(self) -> None:
        self.worker_only()
        predecessor = self.configure_first_cutover_topology()
        self.enable_read_state_cutover(predecessor_release=predecessor)
        with self.assertRaisesRegex(deploy.Denied, "read_state_cutover_request"):
            self.driver._read_state_cutover(
                json.loads(self.runtime_manifest.read_text()))
        self.assertFalse(self.transaction.exists())
        self.assertFalse(any(event.startswith("PM2:") for event in self.host.events))

    def test_api_worker_cannot_reuse_first_cutover_gate_v3(self) -> None:
        self.api_worker()
        predecessor = self.configure_first_cutover_topology()
        self.enable_read_state_cutover(predecessor_release=predecessor)
        with self.assertRaisesRegex(deploy.Denied, "read_state_cutover_request"):
            self.driver._read_state_cutover(
                json.loads(self.runtime_manifest.read_text()))
        self.assertFalse(self.transaction.exists())
        self.assertFalse(any(event.startswith("PM2:") for event in self.host.events))

    def test_worker_only_predecessors_preserve_ab_and_api_frontend_durable_rollback(self) -> None:
        driver = self.worker_only()
        self.enable_durable_persistence()
        predecessor = "immutable-ab-current"
        self._release(predecessor, "ab-build", "d" * 40)
        predecessor_root = self.releases / predecessor
        for component in deploy.COMPONENTS:
            self.stable[component].unlink()
            runtime = predecessor_root / deploy.RUNTIME_DIR[component]
            os.symlink(runtime, self.stable[component])
            row = self.host.rows[deploy.PROCESS_NAMES[component]]
            self.host.process_cwds[row["pid"]] = runtime.resolve()
        runtime = json.loads(self.runtime_manifest.read_text())
        rollback_root = self.releases / self.rollback
        predecessor_common = {
            "releaseId": predecessor,
            "manifestSha256": sha(predecessor_root / "manifest.json"),
            "indexSha256": sha(predecessor_root / "index.sha256"),
        }
        runtime["schemaVersion"] = 5
        runtime["predecessorReleases"] = {
            "api": {**predecessor_common,
                    "entrySha256": sha(predecessor_root / "api-runtime/dist/index.js")},
            "frontend": {**predecessor_common,
                         "entrySha256": sha(predecessor_root /
                                             "frontend-runtime/node_modules/next/dist/bin/next"),
                         "buildId": "ab-build"},
            "worker": dict(runtime["rollbackReleases"]["worker"]),
        }
        put(self.runtime_manifest, runtime)
        operational = json.loads(self.retirement.operational_state.read_text())
        operational["activeReleases"] = [predecessor, self.rollback]
        operational["rollbackReleases"] = [self.rollback]
        operational["immediateRollbackReleases"] = {
            "api": self.rollback, "frontend": self.rollback, "worker": self.rollback,
        }
        operational["observations"]["currentLinks"] = [
            {"path": str(path), "target": str(path.resolve())}
            for path in self.stable.values()
        ]
        put(self.retirement.operational_state, operational)
        self.retirement = dataclasses.replace(
            self.retirement,
            operational_state_sha256=sha(self.retirement.operational_state))
        self.inputs = dataclasses.replace(
            self.inputs, runtime_manifest_sha256=sha(self.runtime_manifest),
            retirement=self.retirement)
        driver = self._driver()
        driver.preflight(); driver.activate()
        self.assertEqual(self.stable["api"].resolve(),
                         predecessor_root / "api-runtime")
        self.assertEqual(self.stable["frontend"].resolve(),
                         predecessor_root / "frontend-runtime")
        self.assertEqual(driver._journal_read()["previous"]["durableRollbackReleases"], {
            "api": self.rollback, "frontend": self.rollback, "worker": self.rollback,
        })

    def test_worker_only_finalize_saves_once_and_preserves_api_frontend(self) -> None:
        driver = self.worker_only()
        api_frontend = {component: self.stable[component].resolve()
                        for component in deploy.COMPONENTS}
        driver.preflight(); driver.activate(); self.acceptance(); driver.finalize()
        journal = driver._journal_read()
        self.assertEqual(journal["saveCount"], 1)
        self.assertEqual(self.host.save_calls, 1)
        self.assertEqual(json.loads((driver.release_root / "DEPLOYED").read_text())[
            "components"], ["worker"])
        self.assertEqual({component: self.stable[component].resolve()
                          for component in deploy.COMPONENTS}, api_frontend)
        with self.assertRaisesRegex(deploy.Denied, "finalize_state"):
            driver.finalize()
        self.assertEqual(self.host.save_calls, 1)

    def test_three_component_worker_readiness_failure_rolls_back_all_in_reverse(self) -> None:
        driver = self.three_component()
        self.host.wait_fail = "worker"
        driver.preflight()
        with self.assertRaisesRegex(deploy.Denied, "READINESS_TIMEOUT:worker"):
            driver.activate()
        self.assertEqual(driver._journal_read()["state"], "ROLLED_BACK")
        self.assertEqual(self.stable["api"].resolve(), self.releases / self.rollback / "api-runtime")
        self.assertEqual(self.stable["frontend"].resolve(),
                         self.releases / self.rollback / "frontend-runtime")
        self.assertEqual(self.stable["worker"].resolve(),
                         self.releases / self.rollback / "worker-runtime")
        self.assertEqual(self.host.save_calls, 0)

    def test_worker_candidate_start_failure_restores_all_affected_components(self) -> None:
        driver = self.three_component()
        self.host.worker_candidate_start_fail = True
        driver.preflight()
        with self.assertRaisesRegex(deploy.Denied, "injected:worker_candidate_start"):
            driver.activate()
        journal = driver._journal_read()
        self.assertEqual(journal["state"], "ROLLED_BACK")
        self.assertEqual(journal["workerActivationTransition"]["state"], "START_ATTEMPT")
        self.assertEqual(journal["rollback"]["workerTransition"]["state"], "VERIFIED")
        self.assertEqual(journal["rollback"]["restoredComponents"],
                         ["worker", "frontend", "api"])
        self.assertEqual(set(self.host.rows), set(deploy.PROCESS_NAMES.values()))
        self.assertEqual(self.stable["api"].resolve(), self.releases / self.rollback / "api-runtime")
        self.assertEqual(self.stable["frontend"].resolve(),
                         self.releases / self.rollback / "frontend-runtime")
        self.assertEqual(self.stable["worker"].resolve(),
                         self.releases / self.rollback / "worker-runtime")
        self.assertEqual(self.host.save_calls, 0)

    def test_worker_disappearing_after_candidate_start_is_restored_without_overlap(self) -> None:
        driver = self.three_component()
        self.host.worker_candidate_disappears_after_start = True
        driver.preflight()
        with self.assertRaisesRegex(deploy.Denied, "process_identity_count.*:0"):
            driver.activate()
        journal = driver._journal_read()
        self.assertEqual(journal["state"], "ROLLED_BACK")
        self.assertEqual(journal["workerActivationTransition"]["state"], "START_CONFIRMED")
        self.assertTrue(journal["rollback"]["workerTransition"]
                        ["absenceReconciledFromActivation"])
        self.assertEqual(journal["rollback"]["workerTransition"]["state"], "VERIFIED")
        worker_rows = [row for row in self.host.rows.values()
                       if row["name"] == deploy.PROCESS_NAMES["worker"]]
        self.assertEqual(len(worker_rows), 1)
        self.assertEqual(self.stable["worker"].resolve(),
                         self.releases / self.rollback / "worker-runtime")

    def test_worker_rollback_resume_reconciles_start_without_second_effect(self) -> None:
        driver = self.three_component()
        self.host.worker_candidate_start_fail = True
        driver.failpoints.add("rollback_worker_after_start_effect")
        driver.preflight()
        with self.assertRaisesRegex(deploy.Denied, "injected:rollback_worker_after_start_effect"):
            driver.activate()
        failed = driver._journal_read()
        self.assertEqual(failed["state"], "FAILED")
        self.assertEqual(failed["recoveryAction"], "rollback")
        self.assertEqual(failed["rollback"]["workerTransition"]["state"], "START_ATTEMPT")
        rollback_definition = str(self.base / "worker-rollback.pm2.private.json")
        rollback_start = ("PM2:start " + rollback_definition +
                          " --only " + deploy.PROCESS_NAMES["worker"])
        self.assertEqual(self.host.events.count(rollback_start), 1)
        self.host.worker_candidate_start_fail = False
        driver.rollback()
        journal = driver._journal_read()
        self.assertEqual(journal["state"], "ROLLED_BACK")
        self.assertEqual(journal["rollback"]["workerTransition"]["state"], "VERIFIED")
        self.assertTrue(journal["rollback"]["workerTransition"]["startReconciled"])
        self.assertEqual(self.host.events.count(rollback_start), 1)
        self.assertEqual(len([row for row in self.host.rows.values()
                              if row["name"] == deploy.PROCESS_NAMES["worker"]]), 1)
        self.assertEqual(self.host.save_calls, 0)

    def test_real_pm2_log_identity_allows_only_authenticated_failed_rollback_continuation(self) -> None:
        self.three_component()
        runtime = json.loads(self.runtime_manifest.read_text())
        worker_pm2 = runtime["workerPm2"]
        original_requests = {
            role: {"path": binding["request"], "sha256": sha(Path(binding["request"]))}
            for role, binding in worker_pm2.items()
        }
        authorities: dict[str, dict[str, str]] = {}
        for name in ("exportReceipt", "transferReceipt", "installationReceipt"):
            path = self.base / f"continuation-{name}.private.json"
            put(path, {"releaseId": self.candidate, "packageSha256": "9" * 64})
            authorities[name] = {"path": str(path), "sha256": sha(path)}
        succession = self.base / "continuation-control-plane.private.json"
        origin_control = "6" * 40
        put(succession, {
            "schemaVersion": 1, "kind": "WORKER_PM2_CONTROL_PLANE_SUCCESSION",
            "originalControlPlane": origin_control,
            "successorControlPlane": self.control_plane,
            "releaseId": self.candidate, "targetCommit": self.target,
            "packageSha256": "9" * 64, "authorities": authorities,
            "originalRequests": original_requests,
            "successorBindings": {
                role: {
                    key: {"path": value, "sha256": sha(Path(value))}
                    for key, value in {
                        "request": binding["request"],
                        "sourceArtifact": binding["sourceArtifact"],
                        "definition": binding["definition"],
                    }.items()
                } for role, binding in worker_pm2.items()
            },
            "scripts": {
                "deploy": sha(ROOT / "scripts/converta-deploy.py"),
                "materializer": sha(ROOT / "scripts/pm2-binding-materialize.py"),
                "control": sha(ROOT / "scripts/pm2-definition-control.py"),
                "allowlist": sha(ROOT / "scripts/pm2-definition-env-allowlist.v1.json"),
            },
        })
        runtime["schemaVersion"] = 3
        runtime["controlPlaneSuccessionSha256"] = sha(succession)
        put(self.runtime_manifest, runtime)
        self.inputs = replace(
            self.inputs, runtime_manifest_sha256=sha(self.runtime_manifest),
            control_plane_succession=deploy.ControlPlaneSuccessionBinding(
                succession, sha(succession)))
        fixture_origin = {
            "releaseId": self.candidate, "targetCommit": self.target,
            "controlPlane": origin_control,
            "requests": {role: binding["sha256"]
                         for role, binding in original_requests.items()},
        }
        driver = self._driver()
        with patch.object(deploy, "WORKER_PM2_SUCCESSION_ORIGIN", fixture_origin):
            driver.preflight(); driver.activate()
            journal = driver._journal_read()
            journal.update(state="FAILED", recoveryAction="rollback", saveCount=0,
                           failure="rollback_worker_unrelated_process")
            put(driver.journal, journal)
            negative_sha = sha(driver.journal)
            row = self.host.rows[deploy.PROCESS_NAMES["worker"]]
            snapshot = driver._process_snapshot(
                row, "worker", (self.releases / self.candidate / "worker-runtime").resolve())
            continuation_control = "7" * 40
            definition = Path(worker_pm2["candidate"]["definition"])
            continuation = self.base / "worker-rollback-continuation.private.json"
            put(continuation, {
                "schemaVersion": 1,
                "kind": deploy.WORKER_ROLLBACK_CONTINUATION_KIND,
                "releaseId": self.candidate, "targetCommit": self.target,
                "transactionRoot": str(self.transaction),
                "originalControlPlane": self.control_plane,
                "continuationControlPlane": continuation_control,
                "originalDriverSha256": sha(ROOT / "scripts/converta-deploy.py"),
                "continuationDriverSha256": sha(ROOT / "scripts/converta-deploy.py"),
                "negativeJournal": {"path": str(driver.journal), "sha256": negative_sha},
                "lockSha256": journal["lockDigest"],
                "controlPlaneSuccessionSha256": sha(succession),
                "candidateDefinition": {"path": str(definition), "sha256": sha(definition)},
                "runtimeIdentity": {
                    "pid": snapshot["pid"], "startTicks": snapshot["startTicks"],
                    "pmId": row["pm2_env"]["pm_id"],
                    "runtime": str((self.releases / self.candidate / "worker-runtime").resolve()),
                    "entrypoint": snapshot["scriptPhysical"],
                    "environmentSha256": snapshot["environmentSha256"],
                    "outLog": row["pm2_env"]["pm_out_log_path"],
                    "errorLog": row["pm2_env"]["pm_err_log_path"],
                },
            })
            self.inputs = replace(
                self.inputs,
                worker_rollback_continuation=deploy.WorkerRollbackContinuationBinding(
                    continuation, sha(continuation)))
            self.host.control_plane = continuation_control

            # The exact PM2 6.0.14 representation has no artificial canonical
            # out_file/error_file/merge_logs fields and is still authenticated.
            self.assertFalse(any(key in row["pm2_env"]
                                 for key in ("out_file", "error_file", "merge_logs")))
            continued = self._driver()
            self.assertEqual(
                continued._worker_rollback_continuation_manifest(continued._journal_read())
                ["runtimeIdentity"]["pmId"], 3)

            for key, replacement in (
                ("pm_id", 4),
                ("pm_out_log_path", str(self.base / "unrelated-out-3.log")),
                ("NODE_ENV", "drift"),
            ):
                with self.subTest(runtime_drift=key):
                    original = row["pm2_env"].get(key)
                    row["pm2_env"][key] = replacement
                    with self.assertRaisesRegex(deploy.Denied,
                                                "worker_rollback_continuation_runtime"):
                        self._driver()._worker_rollback_continuation_manifest(
                            self._driver()._journal_read())
                    row["pm2_env"][key] = original

            base_inputs = self.inputs
            base_payload = json.loads(continuation.read_text())
            for field, replacement in (
                ("pid", snapshot["pid"] + 1),
                ("startTicks", snapshot["startTicks"] + 1),
                ("runtime", str(self.base / "unrelated-runtime")),
            ):
                with self.subTest(sealed_runtime_drift=field):
                    payload = json.loads(json.dumps(base_payload))
                    payload["runtimeIdentity"][field] = replacement
                    variant = self.base / f"continuation-{field}.private.json"
                    put(variant, payload)
                    self.inputs = replace(
                        base_inputs,
                        worker_rollback_continuation=deploy.WorkerRollbackContinuationBinding(
                            variant, sha(variant)))
                    with self.assertRaisesRegex(deploy.Denied,
                                                "worker_rollback_continuation_runtime"):
                        self._driver()._worker_rollback_continuation_manifest(
                            self._driver()._journal_read())
            payload = json.loads(json.dumps(base_payload))
            payload["candidateDefinition"]["sha256"] = "0" * 64
            variant = self.base / "continuation-definition.private.json"
            put(variant, payload)
            self.inputs = replace(
                base_inputs,
                worker_rollback_continuation=deploy.WorkerRollbackContinuationBinding(
                    variant, sha(variant)))
            with self.assertRaisesRegex(deploy.Denied,
                                        "worker_rollback_continuation_definition"):
                self._driver()._worker_rollback_continuation_manifest(
                    self._driver()._journal_read())
            self.inputs = base_inputs

            continued.rollback()
            terminal = continued._journal_read()
            self.assertEqual(terminal["state"], "ROLLED_BACK")
            self.assertEqual(terminal["rollback"]["restoredComponents"],
                             ["worker", "frontend", "api"])
            self.assertEqual(self.host.save_calls, 0)

    def test_worker_absence_without_authenticated_activation_frontier_is_denied(self) -> None:
        driver = self.three_component()
        driver.preflight()
        journal = driver._journal_read()
        journal["previous"] = {
            "worker": journal["preflight"]["worker"],
            "releases": {"worker": self.rollback},
        }
        journal["activationAttempted"] = ["worker"]
        self.host.pm2_mutate(self.host.node, ["delete", deploy.PROCESS_NAMES["worker"]])
        with self.assertRaisesRegex(deploy.Denied, "rollback_worker_absence_unauthenticated"):
            driver._restore_worker(
                journal, {"restoredComponents": []}, self.rollback,
                (self.releases / self.rollback / "worker-runtime").resolve())
        self.assertFalse(any(event.startswith("PM2:start ") for event in self.host.events))

    def test_drift_of_args_environment_cwd_or_script_is_denied(self) -> None:
        for field in ("args", "env", "cwd", "script"):
            with self.subTest(field=field):
                self.tearDown(); self.setUp()
                self.host.restart_drift = (deploy.PROCESS_NAMES["api"], field)
                self.driver.preflight()
                with self.assertRaises(deploy.Denied):
                    self.driver.activate()
                self.assertEqual(self.host.save_calls, 0)

    def test_delayed_listener_passes_only_after_three_stable_samples(self) -> None:
        self.host.wait_samples = 6
        self.driver.preflight(); self.driver.activate()
        report = json.loads((self.transaction / "activate-api.report.private.json").read_text())
        self.assertEqual(report["stableSamples"], 3)
        self.assertEqual(report["sampleCount"], 6)

    def test_api_failure_prevents_frontend_and_rolls_back_without_save(self) -> None:
        self.host.wait_fail = "api"
        self.driver.preflight()
        with self.assertRaisesRegex(deploy.Denied, "READINESS_TIMEOUT:api:3001"):
            self.driver.activate()
        mutations = [event for event in self.host.events if event.startswith("PM2:")]
        self.assertEqual(mutations, ["PM2:restart re7-whatsapp-agent",
                                     "PM2:restart re7-whatsapp-agent"])
        self.assertFalse(any("re7-admin-front" in event for event in mutations))
        self.assertEqual(self.driver._journal_read()["state"], "ROLLED_BACK")

    def test_frontend_failure_rolls_back_frontend_before_api(self) -> None:
        self.host.wait_fail = "frontend"
        self.driver.preflight()
        with self.assertRaisesRegex(deploy.Denied, "READINESS_TIMEOUT:frontend:3000"):
            self.driver.activate()
        mutations = [event for event in self.host.events if event.startswith("PM2:")]
        self.assertEqual(mutations[-2:], ["PM2:restart re7-admin-front",
                                         "PM2:restart re7-whatsapp-agent"])
        self.assertEqual(self.driver._journal_read()["state"], "ROLLED_BACK")

    def test_worker_drift_is_denied_and_never_restarted_or_saved(self) -> None:
        self.host.worker_drift = True
        self.driver.preflight()
        with self.assertRaises(deploy.Denied):
            self.driver.activate()
        self.assertFalse(any("re7-whatsapp-web-worker" in event for event in self.host.events))
        self.assertEqual(self.host.save_calls, 0)

    def test_release_inventory_mutation_is_denied(self) -> None:
        (self.driver.release_root / "api-runtime/dist/index.js").write_text("drift\n")
        with self.assertRaisesRegex(deploy.Denied, "release_index_mismatch"):
            self.driver.preflight()

    def test_runtime_manifest_drift_is_denied(self) -> None:
        value = json.loads(self.runtime_manifest.read_text())
        value["processes"]["api"] = "other"
        put(self.runtime_manifest, value)
        self.inputs = deploy.Inputs(
            self.candidate, self.target, self.control_plane, deploy.COMPONENTS,
            self.runtime_manifest, self.transaction, sha(self.runtime_manifest), self.retirement,
        )
        with self.assertRaisesRegex(deploy.Denied, "runtime_manifest_processes"):
            self._driver().preflight()

    def test_rollback_manifest_index_entry_and_build_id_are_authenticated(self) -> None:
        value = json.loads(self.runtime_manifest.read_text())
        value["rollbackReleases"]["api"]["entrySha256"] = "f" * 64
        put(self.runtime_manifest, value)
        self.inputs = deploy.Inputs(
            self.candidate, self.target, self.control_plane, deploy.COMPONENTS,
            self.runtime_manifest, self.transaction, sha(self.runtime_manifest), self.retirement,
        )
        with self.assertRaisesRegex(deploy.Denied, "rollback_entry:api"):
            self._driver().preflight()

    def test_finalize_saves_once_validates_instances_equivalence_and_retires(self) -> None:
        self.driver.preflight(); self.driver.activate(); self.acceptance()
        self.driver.finalize()
        journal = self.driver._journal_read()
        self.assertEqual(journal["state"], "DEPLOYED_SANITIZED")
        self.assertEqual(journal["saveCount"], 1)
        self.assertEqual(self.host.save_calls, 1)
        self.assertEqual(self.host.retirement_calls, 1)
        self.assertTrue((self.driver.release_root / "DEPLOYED").is_file())
        self.assertNotIn("components", deploy.read_json(self.driver.release_root / "DEPLOYED"))
        self.assertNotIn("components", journal)
        self.assertFalse(self.lock.exists())

    def test_sealed_acceptance_transport_readback_and_real_finalize(self) -> None:
        self.driver.preflight(); self.driver.activate()
        custody = self.base / "acceptance-custody"
        custody.mkdir(mode=0o700)
        materializer = custody / "fixed-current-acceptance-materialize.py"
        copied_driver = custody / "converta-deploy.py"
        copied_continuation = custody / "fixed-current-finalization-continuation.py"
        payload = custody / "acceptance.payload.private.txt"
        shutil.copyfile(ROOT / "scripts/fixed-current-acceptance-materialize.py", materializer)
        shutil.copyfile(ROOT / "scripts/converta-deploy.py", copied_driver)
        shutil.copyfile(ROOT / "scripts/fixed-current-finalization-continuation.py",
                        copied_continuation)
        materializer.chmod(0o600); copied_driver.chmod(0o600); copied_continuation.chmod(0o600)
        payload.write_bytes("ACEITE TÉCNICO PASS\n".encode("utf-8")); payload.chmod(0o600)
        binding = self.driver._journal_read()["binding"]
        request = custody / "acceptance-request.private.json"
        put(request, {
            "schemaVersion": 1, "action": "materialize_fixed_current_acceptance",
            "transactionRoot": str(self.transaction),
            "transactionJournal": str(self.transaction / "transaction.v1.private.json"),
            "acceptanceOutput": str(self.transaction / "acceptance.private.txt"),
            "acceptancePayload": str(payload), "acceptancePayloadSha256": sha(payload),
            "driver": str(copied_driver), "driverSha256": sha(copied_driver),
            "binding": {name: binding[name] for name in
                        ("release", "target", "controlPlane", "components")},
        })
        completed = subprocess.run(
            [sys.executable, "-B", str(materializer), "--request", str(request),
             "--request-sha256", sha(request)], check=True, capture_output=True, text=True)
        result = json.loads(completed.stdout)
        self.assertEqual(result["sha256"],
                         "1427ff7dd23e5a1059295fa400bc9f5d9def1c7d8395ff54a2cb3c47d238de7a")
        self.assertEqual(self.driver.acceptance.read_bytes(),
                         "ACEITE TÉCNICO PASS\n".encode("utf-8"))
        continuation_spec = importlib.util.spec_from_file_location(
            "copied_fixed_current_continuation", copied_continuation)
        assert continuation_spec and continuation_spec.loader
        continuation = importlib.util.module_from_spec(continuation_spec)
        continuation_spec.loader.exec_module(continuation)
        continuation_request = {
            "schemaVersion": 1, "action": "finalize", "lockPath": str(self.lock),
            "transactionRoot": str(self.transaction), "driver": str(copied_driver),
            "driverSha256": sha(copied_driver),
            "finalizeArgv": [sys.executable, "-B", str(copied_driver), "finalize",
                             "--release", self.candidate],
        }
        lock_fd = continuation.acquire_lock(self.lock)
        def run_real_consumer(argv, **kwargs):
            previous = os.environ.get(continuation.LOCK_ENV)
            os.environ[continuation.LOCK_ENV] = kwargs["env"][continuation.LOCK_ENV]
            try:
                self.driver.finalize()
            finally:
                if previous is None:
                    os.environ.pop(continuation.LOCK_ENV, None)
                else:
                    os.environ[continuation.LOCK_ENV] = previous
            return subprocess.CompletedProcess(argv, 0)
        try:
            self.assertEqual(continuation.run(
                continuation_request, lock_fd, runner=run_real_consumer), 0)
            continuation.release_terminal_lock(continuation_request, lock_fd)
        finally:
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
            finally:
                os.close(lock_fd)
        self.assertEqual(self.driver._journal_read()["state"], "DEPLOYED_SANITIZED")
        self.assertEqual(self.host.save_calls, 1)

    def test_acceptance_materializer_denies_payload_journal_and_request_drift(self) -> None:
        for variant in ("payload", "journal", "request"):
            with self.subTest(variant=variant):
                self.tearDown(); self.setUp()
                self.driver.preflight(); self.driver.activate()
                custody = self.base / "acceptance-custody"; custody.mkdir(mode=0o700)
                materializer = custody / "fixed-current-acceptance-materialize.py"
                copied_driver = custody / "converta-deploy.py"
                payload = custody / "acceptance.payload.private.txt"
                shutil.copyfile(ROOT / "scripts/fixed-current-acceptance-materialize.py", materializer)
                shutil.copyfile(ROOT / "scripts/converta-deploy.py", copied_driver)
                materializer.chmod(0o600); copied_driver.chmod(0o600)
                payload.write_bytes("ACEITE TÉCNICO PASS\n".encode("utf-8")); payload.chmod(0o600)
                binding = self.driver._journal_read()["binding"]
                request = custody / "acceptance-request.private.json"
                value = {
                    "schemaVersion": 1, "action": "materialize_fixed_current_acceptance",
                    "transactionRoot": str(self.transaction),
                    "transactionJournal": str(self.transaction / "transaction.v1.private.json"),
                    "acceptanceOutput": str(self.transaction / "acceptance.private.txt"),
                    "acceptancePayload": str(payload), "acceptancePayloadSha256": sha(payload),
                    "driver": str(copied_driver), "driverSha256": sha(copied_driver),
                    "binding": {name: binding[name] for name in
                                ("release", "target", "controlPlane", "components")},
                }
                put(request, value); sealed = sha(request)
                if variant == "payload":
                    payload.write_bytes(b"wrong\n")
                elif variant == "journal":
                    journal = self.driver._journal_read(); journal["state"] = "PREFLIGHT_PASS"
                    put(self.transaction / "transaction.v1.private.json", journal)
                else:
                    value["binding"]["target"] = "0" * 40; put(request, value)
                completed = subprocess.run(
                    [sys.executable, "-B", str(materializer), "--request", str(request),
                     "--request-sha256", sealed], capture_output=True, text=True)
                self.assertEqual(completed.returncode, 2)
                self.assertFalse(self.driver.acceptance.exists())

    def test_acceptance_materializer_accepts_all_fixed_current_profiles(self) -> None:
        for profile in ("api", "worker", "api_worker", "api_frontend_worker"):
            with self.subTest(profile=profile):
                self.tearDown(); self.setUp()
                if profile == "api":
                    self.api_only()
                elif profile == "worker":
                    self.worker_only()
                elif profile == "api_worker":
                    self.api_worker()
                else:
                    self.three_component()
                self.driver.preflight(); self.driver.activate()
                materializer, request = self.acceptance_materializer_request()
                completed = self.run_acceptance_materializer(materializer, request)
                self.assertEqual(completed.returncode, 0, completed.stderr)
                result = json.loads(completed.stdout)
                self.assertEqual(result["sha256"],
                                 "1427ff7dd23e5a1059295fa400bc9f5d9def1c7d8395ff54a2cb3c47d238de7a")
                self.assertEqual(self.driver.acceptance.read_bytes(),
                                 "ACEITE TÉCNICO PASS\n".encode("utf-8"))

    def test_three_component_acceptance_materializer_denies_noncanonical_component_sets(self) -> None:
        for components in (
            ["worker", "api"],
            ["frontend", "worker"],
            ["frontend", "api", "worker"],
            ["api", "frontend", "worker", "scheduler"],
        ):
            with self.subTest(components=components):
                self.tearDown(); self.setUp(); self.three_component()
                self.driver.preflight(); self.driver.activate()
                materializer, request = self.acceptance_materializer_request()
                value = json.loads(request.read_text())
                value["binding"]["components"] = components
                put(request, value)
                completed = self.run_acceptance_materializer(materializer, request)
                self.assertEqual(completed.returncode, 2)
                self.assertIn("FIXED_CURRENT_ACCEPTANCE_DENY:request_binding", completed.stderr)
                self.assertFalse(self.driver.acceptance.exists())

    def test_three_component_acceptance_materializer_denies_journal_drift_and_replay(self) -> None:
        for variant in ("activation_progress", "journal_state", "replay"):
            with self.subTest(variant=variant):
                self.tearDown(); self.setUp(); self.three_component()
                self.driver.preflight(); self.driver.activate()
                materializer, request = self.acceptance_materializer_request()
                if variant == "replay":
                    first = self.run_acceptance_materializer(materializer, request)
                    self.assertEqual(first.returncode, 0, first.stderr)
                    expected = self.driver.acceptance.read_bytes()
                else:
                    journal = self.driver._journal_read()
                    if variant == "activation_progress":
                        journal["activationProgress"] = ["api", "frontend"]
                    else:
                        journal["state"] = "PREFLIGHT_PASS"
                    put(self.driver.journal, journal)
                completed = self.run_acceptance_materializer(materializer, request)
                self.assertEqual(completed.returncode, 2)
                if variant == "replay":
                    self.assertIn("FIXED_CURRENT_ACCEPTANCE_DENY:acceptance_output", completed.stderr)
                    self.assertEqual(self.driver.acceptance.read_bytes(), expected)
                else:
                    self.assertIn(
                        "FIXED_CURRENT_ACCEPTANCE_DENY:transaction_not_awaiting_bound_acceptance",
                        completed.stderr,
                    )
                    self.assertFalse(self.driver.acceptance.exists())

    def test_dump_instances_missing_is_only_equivalent_for_single_fork_process(self) -> None:
        self.driver.preflight(); self.driver.activate(); self.acceptance()
        original = self.host.pm2_mutate
        def save_without_instances(pm2: Path, args: list[str]) -> None:
            original(pm2, args)
            if args == ["save"]:
                rows = json.loads(self.dump.read_text())
                for row in rows:
                    row["pm2_env"].pop("instances", None)
                put(self.dump, rows)
        self.host.pm2_mutate = save_without_instances  # type: ignore[method-assign]
        self.driver.finalize()
        self.assertEqual(self.driver._journal_read()["saveCount"], 1)

    def test_worker_saved_dump_uses_top_level_effective_logs_and_resumes_without_save(self) -> None:
        self.three_component()
        self.driver.preflight(); self.driver.activate(); self.acceptance()
        original = self.host.pm2_mutate

        def save_with_real_worker_dump_shape(pm2: Path, args: list[str]) -> None:
            original(pm2, args)
            if args != ["save"]:
                return
            rows = json.loads(self.dump.read_text())
            for row in rows:
                if row["name"] != deploy.PROCESS_NAMES["worker"]:
                    continue
                env = row["pm2_env"]
                for key in ("pm_out_log_path", "pm_err_log_path"):
                    row[key] = env.pop(key)
                env.pop("pm_id")
            put(self.dump, rows)

        self.host.pm2_mutate = save_with_real_worker_dump_shape  # type: ignore[method-assign]
        original_dump_validation = self.driver._candidate_dump_identity
        # Reproduce the actual ED74 frontier: the save completes durably, but
        # the first post-save dump validation fails. The same transaction then
        # resumes with saveCount=1 and must NOT save again.
        def fail_first_postsave_validation(journal: dict[str, Any]) -> dict[str, Any]:
            raise deploy.Denied("final_dump_field:worker:logs")

        self.driver._candidate_dump_identity = fail_first_postsave_validation  # type: ignore[method-assign]
        try:
            with self.assertRaisesRegex(deploy.Denied, "final_dump_field:worker:logs"):
                self.driver.finalize()
        finally:
            self.driver._candidate_dump_identity = original_dump_validation  # type: ignore[method-assign]
        failed = self.driver._journal_read()
        self.assertEqual((failed["state"], failed["recoveryAction"], failed["saveCount"]),
                         ("FAILED", "finalize", 1))
        self.assertEqual(self.host.save_calls, 1)
        self.assertEqual(self.host.retirement_calls, 0)
        self.driver.finalize()
        self.assertEqual(self.driver._journal_read()["saveCount"], 1)
        self.assertEqual(self.driver._journal_read()["state"], "DEPLOYED_SANITIZED")
        self.assertEqual(self.host.save_calls, 1)
        self.assertEqual(self.host.retirement_calls, 1)

    def test_worker_saved_dump_bad_top_level_logs_denied_and_resume_never_saves_twice(self) -> None:
        self.three_component()
        self.driver.preflight(); self.driver.activate(); self.acceptance()
        original = self.host.pm2_mutate

        def save_with_bad_worker_log(pm2: Path, args: list[str]) -> None:
            original(pm2, args)
            if args != ["save"]:
                return
            rows = json.loads(self.dump.read_text())
            for row in rows:
                if row["name"] == deploy.PROCESS_NAMES["worker"]:
                    env = row["pm2_env"]
                    row["pm_out_log_path"] = str(self.base / "unexpected-worker-out.log")
                    row["pm_err_log_path"] = env.pop("pm_err_log_path")
                    env.pop("pm_out_log_path"); env.pop("pm_id")
            put(self.dump, rows)

        self.host.pm2_mutate = save_with_bad_worker_log  # type: ignore[method-assign]
        with self.assertRaisesRegex(deploy.Denied, "final_dump_field:worker:logs"):
            self.driver.finalize()
        journal = self.driver._journal_read()
        self.assertEqual(journal["state"], "FAILED")
        self.assertEqual(journal["recoveryAction"], "finalize")
        self.assertEqual(journal["saveCount"], 1)
        self.assertEqual(self.host.save_calls, 1)
        self.assertEqual(self.host.retirement_calls, 0)
        with self.assertRaises(deploy.Denied):
            self.driver.finalize()
        self.assertEqual(self.host.save_calls, 1)
        self.assertEqual(self.host.retirement_calls, 0)

    def test_dump_top_level_pm2_6014_representation_matches_live_configuration(self) -> None:
        self.driver.preflight(); self.driver.activate(); self.acceptance()
        original = self.host.pm2_mutate

        def save_with_top_level_configuration(pm2: Path, args: list[str]) -> None:
            original(pm2, args)
            if args != ["save"]:
                return
            rows = json.loads(self.dump.read_text())
            for row in rows:
                env = row["pm2_env"]
                for key in (
                    "pm_cwd", "pm_exec_path", "exec_interpreter", "args", "node_args",
                    "exec_mode", "instances", "namespace", "out_file", "error_file",
                    "merge_logs",
                ):
                    if key in env:
                        row[key] = env[key]
                        env[key] = None
                component = next(
                    key for key, process_name in deploy.PROCESS_NAMES.items()
                    if process_name == row["name"]
                )
                for key in self.driver._environment_keys(component):
                    if key in env:
                        row[key] = env[key]
                        env[key] = None
            put(self.dump, rows)

        self.host.pm2_mutate = save_with_top_level_configuration  # type: ignore[method-assign]
        self.driver.finalize()
        self.assertEqual(self.driver._journal_read()["state"], "DEPLOYED_SANITIZED")
        self.assertEqual(self.host.save_calls, 1)

    def test_preflight_denies_missing_retirement_receipt_parent(self) -> None:
        binding = dataclasses.replace(
            self.retirement,
            receipt_root=self.base / "missing-parent" / "receipt",
        )
        inputs = dataclasses.replace(self.inputs, retirement=binding)
        with self.assertRaisesRegex(deploy.Denied, "generation_retirement_receipt_parent_missing"):
            FixtureDriver(
                inputs, host=self.host, repo=ROOT, releases=self.releases,
                stable=self.stable, lock=self.lock, dump=self.dump, pm2=self.pm2,
                clock=lambda: 1234567890.0,
            ).preflight()

    def test_retirement_failure_persists_complete_stdout_stderr_and_exit(self) -> None:
        self.driver.preflight(); self.driver.activate(); self.acceptance()
        original = self.host.run

        def fail_retirement(command: list[str], *, timeout: float = 40) -> subprocess.CompletedProcess[str]:
            if len(command) > 3 and command[2] == "execute" and "--intent" in command:
                self.host.retirement_calls += 1
                return subprocess.CompletedProcess(
                    command, 2, "retirement-out\n",
                    "GENERATION_RETIREMENT_DENY:fixture_predicate\n",
                )
            return original(command, timeout=timeout)

        self.host.run = fail_retirement  # type: ignore[method-assign]
        self.driver.finalize()
        journal = self.driver._journal_read()
        self.assertEqual(journal["state"], "DEPLOYED_RETENTION_INCOMPLETE")
        evidence = journal["generationRetirement"]
        self.assertEqual(evidence["failurePredicate"], "GENERATION_RETIREMENT_DENY:fixture_predicate")
        self.assertEqual(Path(evidence["stdoutPath"]).read_text(), "retirement-out\n")
        self.assertEqual(
            Path(evidence["stderrPath"]).read_text(),
            "GENERATION_RETIREMENT_DENY:fixture_predicate\n",
        )
        self.assertEqual(Path(evidence["exitPath"]).read_text(), "2\n")
        self.assertEqual(self.host.save_calls, 1)

    def test_finalize_resume_never_repeats_save_or_retirement(self) -> None:
        self.driver.preflight(); self.driver.activate(); self.acceptance()
        self.driver.failpoints.add("after_save")
        with self.assertRaisesRegex(deploy.Denied, "injected:after_save"):
            self.driver.finalize()
        self.driver.finalize()
        self.assertEqual(self.host.save_calls, 1)
        self.assertEqual(self.host.retirement_calls, 1)

    def test_rollback_resume_never_repeats_completed_restart(self) -> None:
        self.driver.preflight(); self.driver.activate()
        self.driver.failpoints.add("rollback_after_frontend")
        with self.assertRaisesRegex(deploy.Denied, "injected:rollback_after_frontend"):
            self.driver.rollback()
        before = self.host.events.count("PM2:restart re7-admin-front")
        self.driver.rollback()
        self.assertEqual(self.host.events.count("PM2:restart re7-admin-front"), before)
        self.assertEqual(self.host.save_calls, 0)

    def test_readiness_evidence_is_private_and_sanitized(self) -> None:
        self.driver.preflight(); self.driver.activate()
        for path in self.transaction.glob("*.private.*"):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        journal = self.driver.journal.read_text()
        self.assertNotIn("DATABASE_URL", journal)
        self.assertNotIn("token", journal.lower())

    def test_control_timeout_preserves_streams_and_denies_missing_report(self) -> None:
        class TimeoutHost(deploy.Host):
            def run(self, command: list[str], *, timeout: float = 40):
                raise subprocess.TimeoutExpired(command, timeout, output=b"partial-out",
                                                stderr=b"partial-error")

        evidence = self.base / "timeout-evidence"
        evidence.mkdir(mode=0o700)
        report = evidence / "report.private.json"
        stdout = evidence / "stdout.private.txt"
        stderr = evidence / "stderr.private.txt"
        with self.assertRaisesRegex(deploy.Denied, "READINESS_OBSERVABILITY_DEFECT"):
            TimeoutHost().control_evidence(
                ROOT, ["wait-existing-readiness"], report=report,
                stdout=stdout, stderr=stderr)
        self.assertEqual(stdout.read_bytes(), b"partial-out")
        self.assertEqual(stderr.read_bytes(), b"partial-error")
        self.assertFalse(report.exists())


    def test_durable_persistence_schema4_is_enforced_across_real_deploy_consumers(self):
        self.enable_durable_persistence()
        self.driver.preflight()
        journal = self.driver._journal_read()
        self.assertIn("durablePersistence", journal["binding"])
        self.driver.activate()
        materializer, request = self.acceptance_materializer_request()
        completed = self.run_acceptance_materializer(materializer, request)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.driver.finalize()
        self.assertIn(self.driver._journal_read()["state"],
                      {"DEPLOYED", "DEPLOYED_SANITIZED", "DEPLOYED_RETENTION_INCOMPLETE"})

    def test_durable_acceptance_derives_from_real_isolated_execution_reports(self):
        self.enable_durable_persistence()
        self.driver.preflight(); self.driver.activate()
        materializer, request = self.acceptance_materializer_request()
        request_value = json.loads(request.read_text())
        evidence = Path(request_value["continuityEvidence"])
        evidence_value = json.loads(evidence.read_text())
        authority = Path(evidence_value["requirements"][0]["authority"]["path"])
        authority_value = json.loads(authority.read_text())
        custody = authority.parent
        tree = subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD^{tree}"], check=True,
            capture_output=True, text=True).stdout.strip()
        executions = [
            ("gate", ROOT / "scripts/ci/test-durable-runtime-persistence-gate.py",
             [sys.executable, "-B", "-m", "unittest", "-v",
              "scripts.ci.test-durable-runtime-persistence-gate"]),
            ("tree", ROOT / "scripts/ci/verify-converta-ab-effective-tree.py",
             [sys.executable, "-B",
              str(ROOT / "scripts/ci/verify-converta-ab-effective-tree.py")]),
            ("driver", ROOT / "scripts/ci/test-converta-deploy.py",
             [sys.executable, "-B", "-m", "unittest", "-v",
              "scripts.ci.test-converta-deploy.DriverTests."
              "test_post_commit_live_read_state_rolls_back_durably_without_restoring_snapshot"]),
        ]
        reports = {}
        sources = []
        for label, producer, argv in executions:
            completed = subprocess.run(
                argv, cwd=ROOT, capture_output=True, text=True, timeout=120)
            self.assertEqual(0, completed.returncode, completed.stderr)
            transcript = custody / f"{label}-execution.private.txt"
            transcript.write_text(completed.stdout + completed.stderr); transcript.chmod(0o600)
            sealed_producer = custody / f"{label}-producer.private{producer.suffix}"
            shutil.copyfile(producer, sealed_producer); sealed_producer.chmod(0o600)
            reports[label] = (transcript, completed.stdout + completed.stderr)
            sources.append({
                "path": str(transcript), "sha256": sha(transcript),
                "producer": str(sealed_producer), "producerSha256": sha(sealed_producer),
                "argv": argv, "exitCode": 0, "target": self.target, "tree": tree,
            })
        markers = {
            "read_remains_read": ("driver", "test_post_commit_live_read_state_rolls_back_durably_without_restoring_snapshot"),
            "unread_remains_unread": ("driver", "test_post_commit_live_read_state_rolls_back_durably_without_restoring_snapshot"),
            "visual_dot_no_reappearance": ("tree", "CONVERTA_AB_EFFECTIVE_TREE_PASS"),
            "manually_unread_preserved": ("driver", "test_post_commit_live_read_state_rolls_back_durably_without_restoring_snapshot"),
            "shared_and_assigned_scopes": ("gate", "test_cross_host_authorization_relocation_is_closed_and_physical"),
            "new_message_activity": ("driver", "test_post_commit_live_read_state_rolls_back_durably_without_restoring_snapshot"),
            "legitimate_writer_concurrency": ("gate", "test_aggregate_reconciliation_requires_complete_individual_receipts"),
            "reload_and_restart": ("driver", "test_post_commit_live_read_state_rolls_back_durably_without_restoring_snapshot"),
            "compatible_release_switch": ("gate", "test_v2_authority_is_bound_to_every_canonical_phase"),
            "compatible_rollback": ("driver", "test_post_commit_live_read_state_rolls_back_durably_without_restoring_snapshot"),
            "tenant_isolation": ("gate", "test_cross_host_authorization_relocation_is_closed_and_physical"),
            "anonymization_preserved": ("gate", "test_live_destination_denies_reintroduced_anonymized_key"),
            "assignment_and_destination": ("tree", "CONVERTA_AB_EFFECTIVE_TREE_PASS"),
            "deploy_does_not_mutate_conversation_state": ("driver", "test_post_commit_live_read_state_rolls_back_durably_without_restoring_snapshot"),
        }
        authority_value["tree"] = tree
        authority_value["sourceReports"] = sources
        for result in authority_value["results"]:
            label, marker = markers[result["requirement"]]
            self.assertIn(marker, reports[label][1])
            result["scenario"] = marker
            result["sourceReportSha256"] = sha(reports[label][0])
            result["evidenceMarker"] = marker
        put(authority, authority_value)
        for item in evidence_value["requirements"]:
            item["authority"]["sha256"] = sha(authority)
        put(evidence, evidence_value)
        request_value["continuityEvidenceSha256"] = sha(evidence)
        put(request, request_value)

        completed = self.run_acceptance_materializer(materializer, request)

        self.assertEqual(0, completed.returncode, completed.stderr)
        self.assertTrue(self.driver.acceptance.exists())

    def test_durable_finalize_requires_all_fourteen_traced_acceptance_requirements(self):
        self.enable_durable_persistence()
        self.driver.preflight(); self.driver.activate()
        self.acceptance()
        with self.assertRaisesRegex(deploy.Denied, "technical_acceptance_v2"):
            self.driver.finalize()
        self.driver.acceptance.unlink()

        materializer, request = self.acceptance_materializer_request()
        request_value = json.loads(request.read_text())
        evidence = Path(request_value["continuityEvidence"])
        evidence_value = json.loads(evidence.read_text())
        evidence_value["requirements"].pop()
        put(evidence, evidence_value)
        request_value["continuityEvidenceSha256"] = sha(evidence)
        put(request, request_value)
        completed = self.run_acceptance_materializer(materializer, request)
        self.assertEqual(2, completed.returncode)
        self.assertIn("continuity_evidence", completed.stderr)
        self.assertFalse(self.driver.acceptance.exists())

        profile = json.loads(Path(request_value["continuityProfile"]).read_text())
        authority = evidence_value["requirements"][0]["authority"]
        evidence_value["requirements"] = [{
            "id": item["id"], "status": "PASS", "evidenceClass": "AUTOMATED",
            "authority": authority,
        } for item in profile["requirements"]]
        evidence_value["requirements"][0]["evidenceClass"] = "HUMAN"
        put(evidence, evidence_value)
        request_value["continuityEvidenceSha256"] = sha(evidence)
        put(request, request_value)
        completed = self.run_acceptance_materializer(materializer, request)
        self.assertEqual(2, completed.returncode)
        self.assertIn("continuity_human_evidence", completed.stderr)

    def test_durable_acceptance_denies_semantically_invalid_evidence(self):
        predicates = {
            "generic": "continuity_evidence_authority_semantics",
            "wrong_requirement": "continuity_evidence_result",
            "flexible_profile": "continuity_profile_authority",
            "other_target": "continuity_evidence_authority_semantics",
            "inferred_human": "continuity_human_evidence",
            "missing_result": "continuity_evidence_result",
            "invented_execution_marker": "continuity_evidence_result",
        }
        for variant, predicate in predicates.items():
            with self.subTest(variant=variant):
                self.tearDown(); self.setUp(); self.enable_durable_persistence()
                self.driver.preflight(); self.driver.activate()
                materializer, request = self.acceptance_materializer_request()
                request_value = json.loads(request.read_text())
                evidence = Path(request_value["continuityEvidence"])
                evidence_value = json.loads(evidence.read_text())
                authority = Path(evidence_value["requirements"][0]["authority"]["path"])
                if variant == "generic":
                    authority.write_text("AUTOMATED CONTINUITY PASS\n")
                    authority.chmod(0o600)
                elif variant == "flexible_profile":
                    profile = Path(request_value["continuityProfile"])
                    profile_value = json.loads(profile.read_text())
                    profile_value["requirements"][0]["allowedEvidenceClasses"].append(
                        "UNAUTHENTICATED")
                    put(profile, profile_value, 0o644)
                    request_value["continuityProfileSha256"] = sha(profile)
                    evidence_value["profileSha256"] = sha(profile)
                else:
                    authority_value = json.loads(authority.read_text())
                    if variant == "wrong_requirement":
                        authority_value["results"][0]["requirement"] = \
                            "unrelated_requirement"
                    elif variant == "other_target":
                        authority_value["target"] = "0" * 40
                    elif variant == "missing_result":
                        authority_value["results"].pop(0)
                    elif variant == "invented_execution_marker":
                        authority_value["results"][0]["evidenceMarker"] = \
                            "PASS invented scenario never executed"
                    elif variant == "inferred_human":
                        evidence_value["requirements"][0]["evidenceClass"] = "HUMAN"
                    put(authority, authority_value)
                authority_sha = sha(authority)
                for item in evidence_value["requirements"]:
                    item["authority"]["sha256"] = authority_sha
                put(evidence, evidence_value)
                request_value["continuityEvidenceSha256"] = sha(evidence)
                put(request, request_value)
                completed = self.run_acceptance_materializer(materializer, request)
                self.assertEqual(2, completed.returncode)
                self.assertIn(predicate, completed.stderr)
                self.assertFalse(self.driver.acceptance.exists())

    def test_durable_persistence_missing_root_denies_before_transaction(self):
        self.enable_durable_persistence(root_present=False)
        with self.assertRaisesRegex(deploy.Denied, "persistent_root_absent"):
            self.driver.preflight()
        self.assertFalse(self.transaction.exists())

    def test_durable_persistence_invalid_receipt_denies_before_transaction(self):
        self.enable_durable_persistence(invalid_receipt=True)
        with self.assertRaisesRegex(deploy.Denied, "durable_persistence"):
            self.driver.preflight()
        self.assertFalse(self.transaction.exists())

    def test_read_state_cutover_quiesces_reconciles_and_preserves_unselected_components(self):
        self.inputs = dataclasses.replace(self.inputs, components=("api",))
        self.enable_read_state_cutover()
        frontend_pid = self.host.rows[deploy.PROCESS_NAMES["frontend"]]["pid"]
        worker_pid = self.host.rows[deploy.PROCESS_NAMES["worker"]]["pid"]
        self.driver.preflight()
        self.assertNotIn("INBOX_READ_STATE_ROOT",
                         self.host.rows[deploy.PROCESS_NAMES["api"]]["pm2_env"])
        self.assertEqual("PENDING", self.driver._journal_read()["binding"][
            "durablePersistence"] and self.driver._enforce_durable_persistence(
                self.driver._authenticated_runtime_manifest(), "preflight")["reconciliation"])
        self.driver.activate()
        journal = self.driver._journal_read()
        self.assertEqual("AWAITING_ACCEPTANCE", journal["state"])
        self.assertEqual("AGGREGATE_VERIFIED", journal["readStateCutover"]["state"])
        self.assertEqual(1, journal["readStateCutover"]["runnerInvocations"])
        self.assertLess(self.host.events.index("PM2:stop re7-whatsapp-agent"),
                        self.host.events.index("CUTOVER:SEAL"))
        self.assertLess(self.host.events.index("CUTOVER:SEAL"),
                        self.host.events.index("CUTOVER:RECONCILE"))
        candidate_start = next(
            index for index, event in enumerate(self.host.events)
            if event.startswith("PM2:start ") and
            "read-state-cutover-api-candidate-definition.private.json" in event)
        self.assertLess(self.host.events.index("CUTOVER:RECONCILE"), candidate_start)
        self.assertEqual(frontend_pid, self.host.rows[deploy.PROCESS_NAMES["frontend"]]["pid"])
        self.assertEqual(worker_pid, self.host.rows[deploy.PROCESS_NAMES["worker"]]["pid"])
        self.assertEqual(str(self.base / "durable-read-state"),
                         self.host.rows[deploy.PROCESS_NAMES["api"]]["pm2_env"].get(
                             "INBOX_READ_STATE_ROOT"))
        materializer, acceptance_request = self.acceptance_materializer_request()
        completed = self.run_acceptance_materializer(materializer, acceptance_request)
        self.assertEqual(0, completed.returncode, completed.stderr)
        self.driver.finalize()
        self.assertEqual(1, self.host.save_calls)
        with self.assertRaisesRegex(deploy.Denied, "finalize_state"):
            self.driver.finalize()
        self.assertEqual(1, self.host.save_calls)

    def test_first_cutover_real_topology_reaches_finalize_with_distinct_release_roles(self):
        predecessor = self.configure_first_cutover_topology()
        self.enable_read_state_cutover(predecessor_release=predecessor)
        historical = deploy.read_json(self.retirement.operational_state)
        self.driver.preflight()
        self.assertEqual(historical, deploy.read_json(self.retirement.operational_state))
        self.assertEqual({"api": "immutable-41d-historical",
                          "frontend": "immutable-41d-historical"},
                         historical["immediateRollbackReleases"])
        preflight = self.driver._journal_read()["preflight"]
        self.assertEqual(predecessor, preflight["selections"]["api"]["releaseId"])
        self.assertEqual(predecessor, preflight["selections"]["frontend"]["releaseId"])
        manifest = self.driver._authenticated_runtime_manifest()
        self.assertEqual(self.rollback, manifest["rollbackReleases"]["api"]["releaseId"])
        self.driver.activate()
        journal = self.driver._journal_read()
        self.assertEqual("AWAITING_ACCEPTANCE", journal["state"])
        self.assertEqual("COMMITTED", journal["readStateCutover"]["durableCommit"]["state"])
        self.assertEqual("CANDIDATE_API_HEALTHY",
                         journal["readStateCutover"]["durableCommit"]["boundary"])
        self.assertEqual({"api": self.rollback, "frontend": self.rollback},
                         journal["previous"]["durableRollbackReleases"])
        materializer, acceptance_request = self.acceptance_materializer_request()
        completed = self.run_acceptance_materializer(materializer, acceptance_request)
        self.assertEqual(0, completed.returncode, completed.stderr)
        self.driver.finalize()
        self.assertIn(self.driver._journal_read()["state"],
                      {"DEPLOYED", "DEPLOYED_SANITIZED", "DEPLOYED_RETENTION_INCOMPLETE"})
        self.assertEqual(1, self.host.save_calls)

    def test_first_cutover_preflight_runs_from_consumed_control_without_git(self):
        predecessor = self.configure_first_cutover_topology()
        self.enable_read_state_cutover(predecessor_release=predecessor)
        consumed = self._consumed_driver()
        consumed.preflight()
        journal = consumed._journal_read()
        self.assertEqual(journal["state"], "PREFLIGHT_PASS")
        self.assertEqual(predecessor,
                         journal["preflight"]["selections"]["api"]["releaseId"])
        self.assertEqual(predecessor,
                         journal["preflight"]["selections"]["frontend"]["releaseId"])
        self.assertEqual(0, self.host.rows[deploy.PROCESS_NAMES["worker"]]
                         ["pm2_env"]["restart_time"])

    def test_first_cutover_pm2_uses_effective_environment_not_full_allowlist(self):
        predecessor = self.configure_first_cutover_topology()
        gate_path = self.enable_read_state_cutover(predecessor_release=predecessor)
        gate = json.loads(gate_path.read_text())
        optional_absent = {
            "APP_BASE_URL", "META_APP_ID", "META_APP_ID_FALLBACK_MODE",
            "META_GRAPH_API_VERSION", "PUBLIC_APP_BASE_URL", "SMTP_PASSWORD",
            "SMTP_SECURE", "TZ", "WHATSAPP_WABA_ID",
        }
        for role in ("candidate", "rollback"):
            request = json.loads(Path(gate["cutover"]["pm2"][role]["request"]).read_text())
            self.assertTrue(optional_absent.isdisjoint(request["environmentKeys"]))
            self.assertIn("INBOX_READ_STATE_ROOT", request["environmentKeys"])
        self.driver.preflight()
        self.assertEqual("PREFLIGHT_PASS", self.driver._journal_read()["state"])

    def test_first_cutover_pm2_denies_request_without_external_root(self):
        predecessor = self.configure_first_cutover_topology()
        gate_path = self.enable_read_state_cutover(predecessor_release=predecessor)
        gate = json.loads(gate_path.read_text())
        candidate = gate["cutover"]["pm2"]["candidate"]
        request_path = Path(candidate["request"])
        request = json.loads(request_path.read_text())
        request["environmentKeys"].remove("INBOX_READ_STATE_ROOT")
        put(request_path, request)
        with self.assertRaisesRegex(deploy.Denied,
                                    "read_state_cutover_pm2:candidate:environment"):
            self.driver._validate_read_state_cutover_pm2(
                gate["cutover"]["pm2"], gate["persistentRoot"]["path"])

    def test_first_cutover_pm2_denies_candidate_rollback_environment_drift(self):
        predecessor = self.configure_first_cutover_topology()
        gate_path = self.enable_read_state_cutover(predecessor_release=predecessor)
        gate = json.loads(gate_path.read_text())
        binding = gate["cutover"]["pm2"]["rollback"]
        request_path = Path(binding["request"])
        source_path = Path(binding["sourceArtifact"])
        definition_path = Path(binding["definition"])
        request = json.loads(request_path.read_text())
        removable = next(key for key in request["environmentKeys"]
                         if key != "INBOX_READ_STATE_ROOT")
        request["environmentKeys"].remove(removable)
        source = json.loads(source_path.read_text())
        del source["definition"]["apps"][0]["env"][removable]
        definition = json.loads(definition_path.read_text())
        del definition["apps"][0]["env"][removable]
        put(request_path, request); put(source_path, source); put(definition_path, definition)
        binding["sourceSha256"] = sha(source_path)
        with self.assertRaisesRegex(deploy.Denied,
                                    "read_state_cutover_pm2_pair_environment"):
            self.driver._validate_read_state_cutover_pm2(
                gate["cutover"]["pm2"], gate["persistentRoot"]["path"])

    def test_first_cutover_pm2_denies_candidate_rollback_value_drift(self):
        predecessor = self.configure_first_cutover_topology()
        gate_path = self.enable_read_state_cutover(predecessor_release=predecessor)
        gate = json.loads(gate_path.read_text())
        binding = gate["cutover"]["pm2"]["rollback"]
        source_path = Path(binding["sourceArtifact"])
        definition_path = Path(binding["definition"])
        source = json.loads(source_path.read_text())
        source["definition"]["apps"][0]["env"]["NODE_ENV"] = "staging"
        definition = json.loads(definition_path.read_text())
        definition["apps"][0]["env"]["NODE_ENV"] = "staging"
        put(source_path, source); put(definition_path, definition)
        binding["sourceSha256"] = sha(source_path)
        with self.assertRaisesRegex(deploy.Denied,
                                    "read_state_cutover_pm2_pair_environment_values"):
            self.driver._validate_read_state_cutover_pm2(
                gate["cutover"]["pm2"], gate["persistentRoot"]["path"])

    def test_first_cutover_pm2_denies_shared_removal_of_productive_variable(self):
        predecessor = self.configure_first_cutover_topology()
        gate_path = self.enable_read_state_cutover(predecessor_release=predecessor)
        gate = json.loads(gate_path.read_text())
        for role in ("candidate", "rollback"):
            binding = gate["cutover"]["pm2"][role]
            request_path = Path(binding["request"])
            source_path = Path(binding["sourceArtifact"])
            definition_path = Path(binding["definition"])
            request = json.loads(request_path.read_text())
            request["environmentKeys"].remove("NODE_ENV")
            source = json.loads(source_path.read_text())
            del source["definition"]["apps"][0]["env"]["NODE_ENV"]
            definition = json.loads(definition_path.read_text())
            del definition["apps"][0]["env"]["NODE_ENV"]
            put(request_path, request); put(source_path, source); put(definition_path, definition)
            binding["sourceSha256"] = sha(source_path)
        with self.assertRaisesRegex(deploy.Denied,
                                    "read_state_cutover_pm2_productive_environment"):
            self.driver._validate_read_state_cutover_pm2(
                gate["cutover"]["pm2"], gate["persistentRoot"]["path"])

    def test_first_cutover_pm2_denies_shared_unauthorized_optional_value(self):
        predecessor = self.configure_first_cutover_topology()
        gate_path = self.enable_read_state_cutover(predecessor_release=predecessor)
        gate = json.loads(gate_path.read_text())
        for role in ("candidate", "rollback"):
            binding = gate["cutover"]["pm2"][role]
            request_path = Path(binding["request"])
            source_path = Path(binding["sourceArtifact"])
            definition_path = Path(binding["definition"])
            request = json.loads(request_path.read_text())
            request["environmentKeys"] = sorted(request["environmentKeys"] + ["TZ"])
            source = json.loads(source_path.read_text())
            source["definition"]["apps"][0]["env"]["TZ"] = "UTC"
            definition = json.loads(definition_path.read_text())
            definition["apps"][0]["env"]["TZ"] = "UTC"
            put(request_path, request); put(source_path, source); put(definition_path, definition)
            binding["sourceSha256"] = sha(source_path)
        with self.assertRaisesRegex(deploy.Denied,
                                    "read_state_cutover_pm2_productive_environment"):
            self.driver._validate_read_state_cutover_pm2(
                gate["cutover"]["pm2"], gate["persistentRoot"]["path"])

    def test_first_cutover_denies_historical_rollback_missing_from_authenticated_graph(self):
        predecessor = self.configure_first_cutover_topology()
        self.enable_read_state_cutover(predecessor_release=predecessor)
        operational = deploy.read_json(self.retirement.operational_state)
        operational["rollbackReleases"] = []
        put(self.retirement.operational_state, operational)
        self.retirement = dataclasses.replace(
            self.retirement,
            operational_state_sha256=sha(self.retirement.operational_state),
        )
        self.inputs = dataclasses.replace(self.inputs, retirement=self.retirement)
        with self.assertRaisesRegex(deploy.Denied, "rollback_role_historical_graph"):
            self._driver().preflight()
        self.assertFalse(self.transaction.exists())

    def test_first_cutover_denies_predecessor_absent_from_operational_state(self):
        predecessor = self.configure_first_cutover_topology()
        self.enable_read_state_cutover(predecessor_release=predecessor)
        operational = deploy.read_json(self.retirement.operational_state)
        operational["activeReleases"] = ["immutable-41d-historical"]
        put(self.retirement.operational_state, operational)
        self.retirement = dataclasses.replace(
            self.retirement,
            operational_state_sha256=sha(self.retirement.operational_state),
        )
        self.inputs = dataclasses.replace(self.inputs, retirement=self.retirement)
        with self.assertRaisesRegex(deploy.Denied, "predecessor_role_operational_state"):
            self._driver().preflight()
        self.assertFalse(self.transaction.exists())

    def test_first_cutover_commit_uses_authenticated_process_identity_when_readiness_omits_restart(self):
        predecessor = self.configure_first_cutover_topology()
        self.enable_read_state_cutover(predecessor_release=predecessor)
        self.host.readiness_omit_restart_count = True
        self.driver.preflight()
        self.driver.activate()
        commit = self.driver._journal_read()["readStateCutover"]["durableCommit"]
        api = self.driver._process_snapshot(
            self.host.rows[deploy.PROCESS_NAMES["api"]], "api",
            self.releases / self.candidate / deploy.RUNTIME_DIR["api"])
        self.assertEqual(api["restartCount"], commit["restartCount"])

    def test_first_cutover_real_topology_denies_predecessor_identity_drift(self):
        predecessor = self.configure_first_cutover_topology()
        self.enable_read_state_cutover(predecessor_release=predecessor)
        self.stable["api"].unlink()
        os.symlink(self.releases / self.rollback / deploy.RUNTIME_DIR["api"], self.stable["api"])
        with self.assertRaisesRegex(deploy.Denied, "preflight_predecessor_runtime:api"):
            self.driver.preflight()
        self.assertFalse(self.transaction.exists())

    def test_first_cutover_real_topology_denies_rollback_compatibility_relabel(self):
        predecessor = self.configure_first_cutover_topology()
        gate = self.enable_read_state_cutover(predecessor_release=predecessor)
        runtime = json.loads(self.runtime_manifest.read_text())
        runtime["rollbackReleases"] = runtime["predecessorReleases"]
        put(self.runtime_manifest, runtime)
        self.inputs = dataclasses.replace(
            self.inputs, runtime_manifest_sha256=sha(self.runtime_manifest))
        self.driver = self._driver()
        with self.assertRaisesRegex(deploy.Denied, "read_state_cutover_rollback_compatibility"):
            self.driver.preflight()
        self.assertTrue(gate.is_file())
        self.assertFalse(self.transaction.exists())

    def test_first_cutover_failure_after_quiesce_recovers_predecessor(self):
        predecessor = self.configure_first_cutover_topology()
        self.enable_read_state_cutover(predecessor_release=predecessor)
        self.driver.preflight()
        self.driver.failpoints.add("read_state_cutover_after_quiesce")
        with self.assertRaisesRegex(deploy.Denied, "injected:read_state_cutover_after_quiesce"):
            self.driver.activate()
        self.assertEqual("ROLLED_BACK", self.driver._journal_read()["state"])
        self.assertEqual(predecessor, self.driver._selection_snapshot("api")["releaseId"])
        self.assertNotIn("INBOX_READ_STATE_ROOT",
                         self.host.rows[deploy.PROCESS_NAMES["api"]]["pm2_env"])

    def test_first_cutover_failure_after_aggregate_recovers_durable_rollback(self):
        predecessor = self.configure_first_cutover_topology()
        self.enable_read_state_cutover(predecessor_release=predecessor)
        self.driver.preflight()
        self.driver.failpoints.add("read_state_cutover_after_aggregate")
        with self.assertRaisesRegex(deploy.Denied, "injected:read_state_cutover_after_aggregate"):
            self.driver.activate()
        journal = self.driver._journal_read()
        self.assertEqual("ROLLED_BACK", journal["state"])
        self.assertEqual("durableRollback", journal["rollback"]["releaseRole"])
        for component in deploy.COMPONENTS:
            self.assertEqual(self.rollback,
                             self.driver._selection_snapshot(component)["releaseId"])
        self.assertEqual(str(self.base / "durable-read-state"),
                         self.host.rows[deploy.PROCESS_NAMES["api"]]["pm2_env"].get(
                             "INBOX_READ_STATE_ROOT"))

    def test_post_commit_live_read_state_rolls_back_durably_without_restoring_snapshot(self):
        predecessor = self.configure_first_cutover_topology()
        gate_path = self.enable_read_state_cutover(predecessor_release=predecessor)
        self.driver.preflight(); self.driver.activate()
        gate = json.loads(gate_path.read_text())
        authorization = json.loads(Path(gate["reconciliation"]["authorization"]).read_text())
        destination = Path(authorization["entries"][0]["destinationPath"])
        continuity_vector = json.loads(
            (ROOT / "tests/fixtures/inbox-continuity-state.v1.json").read_text())
        evolved = {
            "lastReadAtByConversationKey": {
                "conversation-a": continuity_vector["lastReadAt"]},
            "manuallyUnreadByConversationKey": {
                "conversation-a": continuity_vector["manuallyUnread"]},
        }
        temporary = destination.with_suffix(".post-commit.tmp")
        temporary.write_text(json.dumps(evolved, indent=2)); temporary.chmod(0o600)
        os.replace(temporary, destination)
        evolved_sha = sha(destination)

        self.driver.rollback()

        journal = self.driver._journal_read()
        self.assertEqual("ROLLED_BACK", journal["state"])
        self.assertEqual("durableRollback", journal["rollback"]["releaseRole"])
        self.assertEqual(evolved_sha, sha(destination))
        self.assertEqual(evolved, json.loads(destination.read_text()))
        for component in deploy.COMPONENTS:
            self.assertEqual(self.rollback,
                             self.driver._selection_snapshot(component)["releaseId"])

    def test_post_aggregate_missing_or_tampered_receipt_never_downgrades_boundary(self):
        for variant in ("absent", "tampered"):
            with self.subTest(variant=variant):
                self.tearDown(); self.setUp()
                predecessor = self.configure_first_cutover_topology()
                gate_path = self.enable_read_state_cutover(predecessor_release=predecessor)
                receipt = Path(json.loads(gate_path.read_text())["reconciliation"]["receipt"])
                self.driver.preflight()
                original_failpoint = self.driver._failpoint

                def corrupt_after_aggregate(point: str) -> None:
                    if point == "read_state_cutover_after_aggregate":
                        if variant == "absent":
                            receipt.unlink()
                        else:
                            receipt.write_text("{}\n"); receipt.chmod(0o600)
                        raise deploy.Denied("injected:post-aggregate-evidence")
                    original_failpoint(point)

                self.driver._failpoint = corrupt_after_aggregate  # type: ignore[method-assign]
                with self.assertRaisesRegex(
                        deploy.Denied, "injected:post-aggregate-evidence"):
                    self.driver.activate()
                journal = self.driver._journal_read()
                self.assertEqual("ROLLED_BACK", journal["state"])
                self.assertEqual("durableRollback", journal["rollback"]["releaseRole"])
                for component in deploy.COMPONENTS:
                    self.assertEqual(
                        self.rollback,
                        self.driver._selection_snapshot(component)["releaseId"])

    def test_post_commit_missing_or_tampered_receipt_recovers_only_durably(self):
        for variant in ("absent", "tampered"):
            with self.subTest(variant=variant):
                self.tearDown(); self.setUp()
                predecessor = self.configure_first_cutover_topology()
                gate_path = self.enable_read_state_cutover(predecessor_release=predecessor)
                self.driver.preflight(); self.driver.activate()
                gate = json.loads(gate_path.read_text())
                receipt = Path(gate["reconciliation"]["receipt"])
                authorization = json.loads(
                    Path(gate["reconciliation"]["authorization"]).read_text())
                destination = Path(authorization["entries"][0]["destinationPath"])
                destination_sha = sha(destination)
                if variant == "absent":
                    receipt.unlink()
                else:
                    receipt.write_text("{}\n"); receipt.chmod(0o600)
                self.driver.rollback()
                journal = self.driver._journal_read()
                self.assertEqual("ROLLED_BACK", journal["state"])
                self.assertEqual("durableRollback", journal["rollback"]["releaseRole"])
                self.assertEqual(destination_sha, sha(destination))
                for component in deploy.COMPONENTS:
                    self.assertEqual(
                        self.rollback,
                        self.driver._selection_snapshot(component)["releaseId"])

    def test_post_commit_missing_or_tampered_seal_recovers_only_durably(self):
        for variant in ("absent", "tampered"):
            with self.subTest(variant=variant):
                self.tearDown(); self.setUp()
                predecessor = self.configure_first_cutover_topology()
                gate_path = self.enable_read_state_cutover(predecessor_release=predecessor)
                self.driver.preflight(); self.driver.activate()
                gate = json.loads(gate_path.read_text())
                seal = Path(gate["reconciliation"]["sealReceipt"])
                authorization = json.loads(
                    Path(gate["reconciliation"]["authorization"]).read_text())
                destination = Path(authorization["entries"][0]["destinationPath"])
                destination_sha = sha(destination)
                if variant == "absent":
                    seal.unlink()
                else:
                    seal.write_text("{}\n"); seal.chmod(0o600)
                self.driver.rollback()
                journal = self.driver._journal_read()
                self.assertEqual("ROLLED_BACK", journal["state"])
                self.assertEqual("durableRollback", journal["rollback"]["releaseRole"])
                self.assertEqual(destination_sha, sha(destination))
                for component in deploy.COMPONENTS:
                    self.assertEqual(
                        self.rollback,
                        self.driver._selection_snapshot(component)["releaseId"])

    def test_post_commit_divergent_individual_evidence_recovers_only_durably(self):
        predecessor = self.configure_first_cutover_topology()
        gate_path = self.enable_read_state_cutover(predecessor_release=predecessor)
        self.driver.preflight(); self.driver.activate()
        gate = json.loads(gate_path.read_text())
        aggregate = json.loads(Path(gate["reconciliation"]["receipt"]).read_text())
        individual = Path(aggregate["entries"][0]["receiptPath"])
        individual_value = json.loads(individual.read_text())
        individual_value["state"] = "DIVERGENT"
        put(individual, individual_value)
        aggregate["entries"][0]["receiptSha256"] = sha(individual)
        put(Path(gate["reconciliation"]["receipt"]), aggregate)
        journal = self.driver._journal_read()
        journal["readStateCutover"]["aggregateReceiptSha256"] = sha(
            Path(gate["reconciliation"]["receipt"]))
        put(self.driver.journal, journal)

        self.driver.rollback()

        journal = self.driver._journal_read()
        self.assertEqual("ROLLED_BACK", journal["state"])
        self.assertEqual("durableRollback", journal["rollback"]["releaseRole"])
        for component in deploy.COMPONENTS:
            self.assertEqual(self.rollback,
                             self.driver._selection_snapshot(component)["releaseId"])

    def test_nominal_rollback_gate_denies_tampered_authority_before_effect(self):
        predecessor = self.configure_first_cutover_topology()
        gate = self.enable_read_state_cutover(predecessor_release=predecessor)
        self.driver.preflight(); self.driver.activate()
        candidate_api = self.driver._selection_snapshot("api")
        request = json.loads(gate.read_text())
        request["unreconciledReleaseDependencies"] = ["unauthorized-release-local-state"]
        put(gate, request)
        with self.assertRaisesRegex(deploy.Denied, "durable_persistence"):
            self.driver.rollback()
        self.assertEqual(candidate_api, self.driver._selection_snapshot("api"))
        self.assertEqual("AWAITING_ACCEPTANCE", self.driver._journal_read()["state"])

    def test_first_cutover_candidate_failure_never_returns_to_release_local_writer(self):
        predecessor = self.configure_first_cutover_topology()
        self.enable_read_state_cutover(predecessor_release=predecessor)
        self.driver.preflight()
        self.host.wait_fail = "api"
        with self.assertRaises(deploy.Denied):
            self.driver.activate()
        journal = self.driver._journal_read()
        self.assertEqual("ROLLED_BACK", journal["state"])
        self.assertEqual("durableRollback", journal["rollback"]["releaseRole"])
        self.assertEqual(self.rollback, self.driver._selection_snapshot("api")["releaseId"])
        self.assertEqual(str(self.base / "durable-read-state"),
                         self.host.rows[deploy.PROCESS_NAMES["api"]]["pm2_env"].get(
                             "INBOX_READ_STATE_ROOT"))

    def test_first_cutover_snapshot_resume_is_idempotent_with_real_topology(self):
        predecessor = self.configure_first_cutover_topology()
        self.enable_read_state_cutover(predecessor_release=predecessor)
        self.driver.preflight()
        original = self.driver._failpoint

        def abrupt(point: str) -> None:
            if point == "read_state_cutover_after_snapshot_seal":
                raise KeyboardInterrupt("simulated process loss after seal")
            original(point)

        self.driver._failpoint = abrupt  # type: ignore[method-assign]
        with self.assertRaises(KeyboardInterrupt):
            self.driver.activate()
        self.driver = self._driver()
        self.driver.activate()
        transition = self.driver._journal_read()["readStateCutover"]
        self.assertEqual(1, transition["sealInvocations"])
        self.assertEqual(1, transition["runnerInvocations"])
        self.assertEqual("COMMITTED", transition["durableCommit"]["state"])

    def test_first_cutover_frontend_failure_after_commit_rolls_both_roles_to_444(self):
        predecessor = self.configure_first_cutover_topology()
        self.enable_read_state_cutover(predecessor_release=predecessor)
        self.driver.preflight()
        self.host.wait_fail = "frontend"
        with self.assertRaises(deploy.Denied):
            self.driver.activate()
        journal = self.driver._journal_read()
        self.assertEqual("COMMITTED", journal["readStateCutover"]["durableCommit"]["state"])
        self.assertEqual("ROLLED_BACK", journal["state"])
        for component in deploy.COMPONENTS:
            self.assertEqual(self.rollback,
                             self.driver._selection_snapshot(component)["releaseId"])

    def test_first_cutover_durable_rollback_resumes_without_repeating_restored_component(self):
        predecessor = self.configure_first_cutover_topology()
        self.enable_read_state_cutover(predecessor_release=predecessor)
        self.driver.preflight()
        self.host.wait_fail = "frontend"
        self.driver.failpoints.add("rollback_after_frontend")
        with self.assertRaisesRegex(deploy.Denied, "injected:rollback_after_frontend"):
            self.driver.activate()
        journal = self.driver._journal_read()
        self.assertEqual("FAILED", journal["state"])
        self.assertEqual(["frontend"], journal["rollback"]["restoredComponents"])
        frontend_restarts = self.host.events.count("PM2:restart re7-admin-front")
        self.driver = self._driver()
        self.driver.rollback()
        journal = self.driver._journal_read()
        self.assertEqual("ROLLED_BACK", journal["state"])
        self.assertEqual(frontend_restarts,
                         self.host.events.count("PM2:restart re7-admin-front"))
        self.assertEqual(["frontend", "api"], journal["rollback"]["restoredComponents"])

    def test_read_state_cutover_preflight_consumes_compiled_temporal_authority(self):
        predecessor = self.configure_first_cutover_topology()
        runtime_gate_path = self.enable_read_state_cutover(predecessor_release=predecessor)
        runtime_request = json.loads(runtime_gate_path.read_text())
        candidate_root = self.releases / self.candidate
        admission_request = json.loads(json.dumps(runtime_request))
        admission_request.update(
            schemaVersion=5,
            kind="CONVERTA_DURABLE_RUNTIME_PERSISTENCE_GATE_V5",
            candidateIdentity={"generationId": self.candidate,
                               "targetCommit": self.target},
            externalAdmissionAuthority={
                "path": str(self.base / "external-admission.private.json"),
                "sha256": "1" * 64, "operationId": "provision",
                "provisionReceiptSha256": "2" * 64,
                "ownerAuthorizationSha256": "3" * 64,
                "materializationRequestSha256": "4" * 64,
                "materializerSha256": "5" * 64,
            },
        )
        relative_paths = {
            "runner": "api-runtime/dist/inbox/readStateReconciliationBatch.js",
            "candidateStorage": "api-runtime/dist/inbox/readStateStore.js",
        }
        for label, relative in relative_paths.items():
            admission_request["cutover"][label] = {
                "path": str(candidate_root / relative), "relativePath": relative,
                "state": "PENDING_BUILD_VERIFY",
            }
        admission_path = self.base / "durable-persistence-admission-v5.private.json"
        put(admission_path, admission_request)

        original_authorization = Path(runtime_request["reconciliation"]["authorization"])
        relocated_authorization = self.base / "vps-authority/cutover-authorization-v3.private.json"
        relocated_authorization.parent.mkdir(mode=0o700)
        shutil.copyfile(original_authorization, relocated_authorization)
        relocated_authorization.chmod(0o600)
        original_authorization.unlink()
        transfer_receipt = self.base / "vps-authority/transfer-readback.private.json"
        put(transfer_receipt, {
            "schemaVersion": 1,
            "kind": "CONVERTA_PRIVATE_AUTHORITY_TRANSFER_READBACK_V1",
            "state": "VERIFIED", "automaticRetry": False,
            "bytes": relocated_authorization.stat().st_size,
            "capturedAtUtc": "2026-11-25T21:16:34Z",
            "source": {"path": str(relocated_authorization),
                       "sha256": runtime_request["reconciliation"]["authorizationSha256"]},
            "destination": {"path": str(original_authorization),
                            "sha256": runtime_request["reconciliation"]["authorizationSha256"]},
        })
        relocated_info = relocated_authorization.stat()
        relocation_path = self.base / "vps-authority/authorization-relocation.private.json"
        put(relocation_path, {
            "schemaVersion": 1,
            "kind": "CONVERTA_CUTOVER_AUTHORIZATION_RELOCATION_V1",
            "operationId": runtime_request["reconciliation"]["operationId"],
            "field": "reconciliation.authorization",
            "candidateIdentity": admission_request["candidateIdentity"],
            "transactionRoot": str(self.inputs.transaction_root),
            "source": {"path": str(original_authorization),
                       "sha256": runtime_request["reconciliation"]["authorizationSha256"]},
            "destination": {"path": str(relocated_authorization),
                            "sha256": runtime_request["reconciliation"]["authorizationSha256"],
                            "device": relocated_info.st_dev, "inode": relocated_info.st_ino,
                            "ownerUid": relocated_info.st_uid,
                            "groupGid": relocated_info.st_gid,
                            "mode": "0600", "nlink": 1},
            "transferReceipt": {"path": str(transfer_receipt),
                                "sha256": sha(transfer_receipt)},
            "admissionGate": {"path": str(admission_path), "sha256": sha(admission_path)},
            "consumers": [
                "durable-runtime-persistence-gate.py",
                "converta-deploy.py::_validate_temporal_persistence_authority",
                "converta-deploy.py::_read_state_snapshot_authorization",
                "converta-deploy.py::_seal_read_state_snapshot",
            ],
            "phases": ["qualification", "admission", "preflight", "activation",
                       "acceptance", "finalize", "retirement"],
        })
        runtime_request["authorizationRelocation"] = {
            "path": str(relocation_path), "sha256": sha(relocation_path)}

        candidate_manifest_path = candidate_root / "manifest.json"
        candidate_manifest = json.loads(candidate_manifest_path.read_text())
        candidate_manifest["schemaVersion"] = 2
        candidate_manifest["durablePersistence"] = {
            "schemaVersion": 1,
            "kind": "CONVERTA_DURABLE_READ_STATE_COMPILED_AUTHORITY_V1",
            "sourceAdmissionRequestSha256": sha(admission_path),
            "artifacts": {
                label: {"path": str(candidate_root / relative),
                        "relativePath": relative,
                        "sha256": sha(candidate_root / relative)}
                for label, relative in relative_paths.items()
            },
        }
        verified_candidate_manifest = json.loads(json.dumps(candidate_manifest))
        candidate_manifest_path.chmod(0o644)
        put(candidate_manifest_path, candidate_manifest, 0o444)

        candidate_pm2 = runtime_request["cutover"]["pm2"]["candidate"]
        source_path = Path(candidate_pm2["sourceArtifact"])
        source_value = json.loads(source_path.read_text())
        source_value["releaseIdentity"]["releaseManifestSha256"] = sha(candidate_manifest_path)
        put(source_path, source_value)
        candidate_pm2["sourceSha256"] = sha(source_path)
        put(runtime_gate_path, runtime_request)

        runtime_manifest = json.loads(self.runtime_manifest.read_text())
        runtime_manifest["schemaVersion"] = 6
        runtime_manifest["durablePersistence"] = {
            "request": str(runtime_gate_path), "requestSha256": sha(runtime_gate_path)}
        runtime_manifest["durablePersistenceAdmission"] = {
            "request": str(admission_path), "requestSha256": sha(admission_path)}
        put(self.runtime_manifest, runtime_manifest)
        contract = json.loads(self.generation_contract.read_text())
        contract["durablePersistence"] = runtime_manifest["durablePersistence"]
        put(self.generation_contract, contract)
        put(self.retirement.intent, {"contractSha256": sha(self.generation_contract)})
        self.retirement = dataclasses.replace(
            self.retirement, intent_sha256=sha(self.retirement.intent))
        self.inputs = dataclasses.replace(
            self.inputs, runtime_manifest_sha256=sha(self.runtime_manifest),
            retirement=self.retirement)
        self.driver = self._driver()
        self.driver.preflight()
        self.assertEqual(self.driver._journal_read()["state"], "PREFLIGHT_PASS")
        self.assertEqual(
            self.driver._read_state_snapshot_authorization(runtime_request)["operationId"],
            runtime_request["reconciliation"]["operationId"])
        self.assertFalse(original_authorization.exists())

        compiled = json.loads(candidate_manifest_path.read_text())["durablePersistence"]
        compiled["artifacts"]["runner"]["sha256"] = "0" * 64
        candidate_manifest["durablePersistence"] = compiled
        candidate_manifest_path.chmod(0o644)
        put(candidate_manifest_path, candidate_manifest, 0o444)
        with self.assertRaisesRegex(deploy.Denied,
                                    "durable_persistence_compiled_artifact:runner"):
            self._driver()._read_state_cutover(runtime_manifest)

        candidate_manifest.pop("durablePersistence")
        candidate_manifest_path.chmod(0o644)
        put(candidate_manifest_path, candidate_manifest, 0o444)
        with self.assertRaisesRegex(deploy.Denied,
                                    "durable_persistence_compiled_authority"):
            self._driver()._read_state_cutover(runtime_manifest)

        candidate_manifest_path.chmod(0o644)
        put(candidate_manifest_path, verified_candidate_manifest, 0o444)
        self.host.wait_fail = "frontend"
        with self.assertRaises(deploy.Denied):
            self.driver.activate()
        journal = self.driver._journal_read()
        self.assertEqual(journal["state"], "ROLLED_BACK")
        self.assertEqual(journal["rollback"]["releaseRole"], "durableRollback")

    def test_rolled_back_cutover_accepts_only_authenticated_cb_only_successor(self):
        proof = self.rolled_back_cutover_successor()
        authority = json.loads(Path(proof["successionAuthority"]).read_text())
        successor_request = json.loads(Path(proof["successorGate"]).read_text())
        report = persistence_gate.validate_administrative_succession_authority(
            authority, request=successor_request,
            successor_transaction_root=self.inputs.transaction_root)
        self.assertEqual(proof["predecessor"], report["predecessorReleaseId"])
        self.assertEqual(1, report["destinationCount"])
        self.assertEqual(str(self.inputs.transaction_root),
                         report["successorTransactionRoot"])
        self.assertEqual(
            [proof["predecessor"]],
            persistence_gate.validate(successor_request, "preflight")[
                "unreconciledReleaseDependencies"])

        self.driver.preflight()
        self.assertEqual("PREFLIGHT_PASS", self.driver._journal_read()["state"])
        self.driver.activate()
        journal = self.driver._journal_read()
        self.assertEqual("AWAITING_ACCEPTANCE", journal["state"])
        self.assertEqual("AGGREGATE_VERIFIED", journal["readStateCutover"]["state"])
        self.assertEqual(1, journal["readStateCutover"]["runnerInvocations"])
        destination = Path(json.loads(
            Path(proof["successorAuthorization"]).read_text())["entries"][0]["destinationPath"])
        state = json.loads(destination.read_text())
        self.assertNotIn("historical-only", state["lastReadAtByConversationKey"])
        self.assertIn("conversation-a", state["lastReadAtByConversationKey"])
        aggregate = Path(json.loads(
            Path(proof["successorAuthorization"]).read_text())["aggregateReceiptPath"])
        self.assertEqual("VERIFIED", json.loads(aggregate.read_text())["state"])
        # Runtime writes replace the file atomically after the aggregate has
        # become historical evidence.  Activation must still compare the
        # aggregate bytes, while later phases authenticate the committed
        # transaction and the live read-state contract.
        evolved = {
            "lastReadAtByConversationKey": {
                "conversation-a": "2026-11-29T12:00:00.000Z"},
            "manuallyUnreadByConversationKey": {"conversation-a": True},
        }
        replacement = destination.with_suffix(".live.tmp")
        replacement.write_text(json.dumps(evolved, indent=2))
        replacement.chmod(0o600)
        prior_inode = destination.stat().st_ino
        os.replace(replacement, destination)
        self.assertNotEqual(prior_inode, destination.stat().st_ino)
        with self.assertRaisesRegex(
                persistence_gate.Denied, "reconciliation_destination_readback"):
            persistence_gate.validate(successor_request, "activation")
        for phase in ("acceptance", "finalize", "retirement"):
            phase_report = persistence_gate.validate(successor_request, phase)
            self.assertEqual("VERIFIED", phase_report["reconciliation"])
            self.assertEqual([], phase_report["unreconciledReleaseDependencies"])
            self.assertEqual("CANDIDATE_API_HEALTHY",
                             phase_report["liveReadStateAuthority"]["boundary"])
        materializer, acceptance_request = self.acceptance_materializer_request()
        completed = self.run_acceptance_materializer(materializer, acceptance_request)
        self.assertEqual(0, completed.returncode, completed.stderr)
        self.driver.finalize()
        terminal = self.driver._journal_read()
        self.assertEqual("DEPLOYED_SANITIZED", terminal["state"])
        self.assertEqual(1, terminal["saveCount"])
        self.assertEqual(1, self.host.save_calls)
        self.assertEqual(1, self.host.retirement_calls)

    def test_rolled_back_cutover_successor_authority_is_transaction_bound(self):
        proof = self.rolled_back_cutover_successor()
        runtime = self.driver._authenticated_runtime_manifest()
        request = json.loads(Path(proof["successorGate"]).read_text())
        other_transaction = self.base / "different-successor-transaction"
        self.inputs = dataclasses.replace(
            self.inputs, transaction_root=other_transaction)
        other_driver = self._driver()
        with self.assertRaisesRegex(
                deploy.Denied,
                "administrative_succession_successor_transaction"):
            other_driver._validate_temporal_persistence_authority(runtime, request)
        self.assertFalse(other_transaction.exists())

    def test_committed_cutover_live_read_state_remains_fail_closed(self):
        proof = self.rolled_back_cutover_successor()
        request = json.loads(Path(proof["successorGate"]).read_text())
        authorization = json.loads(Path(proof["successorAuthorization"]).read_text())
        self.driver.preflight(); self.driver.activate()
        destination = Path(authorization["entries"][0]["destinationPath"])
        valid = {
            "lastReadAtByConversationKey": {
                "conversation-a": "2026-11-29T12:00:00.000Z"},
            "manuallyUnreadByConversationKey": {},
        }

        def replace(value: object, mode: int = 0o600) -> None:
            temporary = destination.with_suffix(".negative.tmp")
            temporary.write_text(json.dumps(value, indent=2))
            temporary.chmod(mode); os.replace(temporary, destination)

        replace(valid)
        self.assertEqual("VERIFIED",
                         persistence_gate.validate(request, "acceptance")["reconciliation"])

        journal_path = self.inputs.transaction_root / "transaction.v1.private.json"
        journal = json.loads(journal_path.read_text())
        committed = journal["readStateCutover"].pop("durableCommit")
        put(journal_path, journal)
        with self.assertRaisesRegex(
                persistence_gate.Denied, "reconciliation_live_transaction_commit"):
            persistence_gate.validate(request, "acceptance")
        journal["readStateCutover"]["durableCommit"] = committed
        put(journal_path, journal)

        preserved = destination.with_suffix(".preserved")
        destination.rename(preserved)
        with self.assertRaisesRegex(
                persistence_gate.Denied, "reconciliation_live_destination_absent"):
            persistence_gate.validate(request, "acceptance")
        preserved.rename(destination)

        preserved = destination.with_suffix(".preserved")
        destination.rename(preserved); destination.symlink_to(preserved)
        with self.assertRaisesRegex(
                persistence_gate.Denied, "reconciliation_live_destination_absent"):
            persistence_gate.validate(request, "acceptance")
        destination.unlink(); preserved.rename(destination)

        destination.chmod(0o640)
        with self.assertRaisesRegex(
                persistence_gate.Denied, "reconciliation_live_destination_identity"):
            persistence_gate.validate(request, "acceptance")
        destination.chmod(0o600)

        replace({"unexpected": {}})
        with self.assertRaisesRegex(
                persistence_gate.Denied, "reconciliation_live_destination_schema"):
            persistence_gate.validate(request, "acceptance")
        replace(valid)

        entry = json.loads(Path(
            authorization["entries"][0]["requestPath"]).read_text())

        receipt = Path(authorization["entries"][0]["receiptPath"])
        receipt_raw = receipt.read_bytes(); receipt.write_bytes(b"{}\n")
        with self.assertRaisesRegex(persistence_gate.Denied, "request_sha256"):
            persistence_gate.validate(request, "acceptance")
        receipt.write_bytes(receipt_raw); receipt.chmod(0o600)

        aggregate = json.loads(Path(
            authorization["aggregateReceiptPath"]).read_text())
        manifest = json.loads(Path(authorization["manifestPath"]).read_text())
        aggregate_entry = aggregate["entries"][0]
        manifest_entry = manifest["entries"][0]
        outside = self.base / "outside.json"
        outside.write_text(json.dumps(valid)); outside.chmod(0o600)
        outside_request = json.loads(json.dumps(entry))
        outside_request["destination"]["path"] = str(outside)
        outside_request_path = self.base / "outside-request.private.json"
        put(outside_request_path, outside_request)
        outside_entry = json.loads(json.dumps(aggregate_entry))
        outside_entry["destinationPath"] = str(outside)
        outside_entry["requestSha256"] = sha(outside_request_path)
        outside_manifest_entry = json.loads(json.dumps(manifest_entry))
        outside_manifest_entry["destinationPath"] = str(outside)
        outside_manifest_entry["requestPath"] = str(outside_request_path)
        outside_manifest_entry["requestSha256"] = sha(outside_request_path)
        with self.assertRaisesRegex(
                persistence_gate.Denied, "reconciliation_live_destination_boundary"):
            persistence_gate._authenticate_live_destination(
                outside_entry, outside_manifest_entry,
                json.loads(receipt.read_text()), request["persistentRoot"])

    def test_rolled_back_cutover_successor_denies_reuse_missing_authority_and_expansion(self):
        proof = self.rolled_back_cutover_successor()
        authority = json.loads(Path(proof["successionAuthority"]).read_text())
        reused = json.loads(json.dumps(authority))
        reused["successor"]["transactionRoot"] = reused["priorAttempt"]["transactionRoot"]
        with self.assertRaisesRegex(
                persistence_gate.Denied, "administrative_succession_transaction"):
            persistence_gate.validate_administrative_succession_authority(reused)

        missing = json.loads(json.dumps(authority))
        missing["successor"]["authorization"]["sha256"] = "0" * 64
        with self.assertRaisesRegex(persistence_gate.Denied, "request_sha256"):
            persistence_gate.validate_administrative_succession_authority(missing)

        expanded_root = self.base / "expanded-successor"
        expanded_root.mkdir(mode=0o700)
        prior_aggregate = Path(authority["priorAttempt"]["aggregateReceiptPath"])
        prior_aggregate.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        put(prior_aggregate, {"state": "VERIFIED"})
        with self.assertRaisesRegex(
                persistence_gate.Denied, "administrative_succession_prior_aggregate"):
            persistence_gate.validate_administrative_succession_authority(authority)
        prior_aggregate.unlink()

        plan = json.loads(Path(proof["successorPlan"]).read_text())
        authorization = json.loads(Path(proof["successorAuthorization"]).read_text())
        privacy_drift = json.loads(json.dumps(authorization))
        privacy_drift["entries"][0]["anonymizationAuthority"]["sha256"] = "0" * 64
        privacy_drift_path = expanded_root / "privacy-drift-authorization.private.json"
        put(privacy_drift_path, privacy_drift)
        privacy_drift_authority = json.loads(json.dumps(authority))
        privacy_drift_authority["successor"]["authorization"] = {
            "path": str(privacy_drift_path), "sha256": sha(privacy_drift_path)}
        with self.assertRaisesRegex(
                persistence_gate.Denied, "administrative_succession_entry_reduction"):
            persistence_gate.validate_administrative_succession_authority(
                privacy_drift_authority)

        historical = proof["historical"]
        source_mismatch_plan = json.loads(json.dumps(plan))
        source_mismatch_authorization = json.loads(json.dumps(authorization))
        prior_gate = json.loads(Path(proof["priorGate"]).read_text())
        prior_authorization = json.loads(Path(
            prior_gate["reconciliation"]["authorization"]).read_text())
        historical_source = next(
            source for source in prior_authorization["entries"][0]["sources"]
            if source["releaseId"] == historical)
        source_mismatch_authorization["entries"][0]["sources"].append(
            historical_source)
        source_mismatch_plan["entries"][0]["sources"].append({
            "releaseId": historical,
            "path": historical_source["path"],
            "rootPath": historical_source["root"]["path"],
            "privateCopyPath": historical_source["privateCopyPath"],
        })
        source_mismatch_plan_path = expanded_root / "source-mismatch-plan.private.json"
        put(source_mismatch_plan_path, source_mismatch_plan)
        source_mismatch_owner = json.loads(Path(
            authorization["administrativeAuthority"]["path"]).read_text())
        source_mismatch_owner["planSha256"] = sha(source_mismatch_plan_path)
        source_mismatch_owner_path = expanded_root / "source-mismatch-owner.private.json"
        put(source_mismatch_owner_path, source_mismatch_owner)
        source_mismatch_authorization["administrativeAuthority"] = {
            "path": str(source_mismatch_owner_path),
            "sha256": sha(source_mismatch_owner_path),
        }
        source_mismatch_authorization_path = (
            expanded_root / "source-mismatch-authorization.private.json")
        put(source_mismatch_authorization_path, source_mismatch_authorization)
        source_mismatch = json.loads(json.dumps(authority))
        source_mismatch["successor"]["plan"] = {
            "path": str(source_mismatch_plan_path),
            "sha256": sha(source_mismatch_plan_path),
        }
        source_mismatch["successor"]["authorization"] = {
            "path": str(source_mismatch_authorization_path),
            "sha256": sha(source_mismatch_authorization_path),
        }
        with self.assertRaisesRegex(
                persistence_gate.Denied,
                "administrative_succession_entry_source_release"):
            persistence_gate.validate_administrative_succession_authority(
                source_mismatch)

        extra_source = json.loads(json.dumps(authorization["entries"][0]["sources"][0]))
        extra_source["releaseId"] = historical
        extra_source["privateCopyPath"] = str(expanded_root / "historical.json")
        authorization["authorizedSourceReleases"] = [historical, proof["predecessor"]]
        authorization["entries"][0]["sources"].append(extra_source)
        plan_source = {
            "releaseId": historical, "path": extra_source["path"],
            "rootPath": extra_source["root"]["path"],
            "privateCopyPath": extra_source["privateCopyPath"],
        }
        plan["authorizedSourceReleases"] = [historical, proof["predecessor"]]
        plan["entries"][0]["sources"].append(plan_source)
        expanded_plan = expanded_root / "plan.private.json"
        put(expanded_plan, plan)
        owner_path = Path(authorization["administrativeAuthority"]["path"])
        owner = json.loads(owner_path.read_text())
        owner["planSha256"] = sha(expanded_plan)
        expanded_owner = expanded_root / "owner.private.json"
        put(expanded_owner, owner)
        authorization["administrativeAuthority"] = {
            "path": str(expanded_owner), "sha256": sha(expanded_owner)}
        expanded_authorization = expanded_root / "authorization.private.json"
        put(expanded_authorization, authorization)
        expanded = json.loads(json.dumps(authority))
        expanded["successor"]["plan"] = {
            "path": str(expanded_plan), "sha256": sha(expanded_plan)}
        expanded["successor"]["authorization"] = {
            "path": str(expanded_authorization),
            "sha256": sha(expanded_authorization)}
        with self.assertRaisesRegex(
                persistence_gate.Denied, "administrative_succession_source_reduction"):
            persistence_gate.validate_administrative_succession_authority(expanded)

        reused_snapshot_authorization = json.loads(
            Path(proof["successorAuthorization"]).read_text())
        for key in ("manifestPath", "sealReceiptPath", "aggregateReceiptPath"):
            reused_snapshot_authorization[key] = prior_authorization[key]
        reused_snapshot_path = expanded_root / "reused-snapshot-authorization.private.json"
        put(reused_snapshot_path, reused_snapshot_authorization)
        reused_snapshot = json.loads(json.dumps(authority))
        reused_snapshot["successor"]["authorization"] = {
            "path": str(reused_snapshot_path), "sha256": sha(reused_snapshot_path)}
        with self.assertRaisesRegex(
                persistence_gate.Denied, "administrative_succession_fresh_snapshot"):
            persistence_gate.validate_administrative_succession_authority(reused_snapshot)

    def test_rolled_back_cutover_successor_uses_durable_rollback_after_aggregate(self):
        self.rolled_back_cutover_successor()
        self.driver.preflight()
        self.driver.failpoints.add("read_state_cutover_after_aggregate")
        with self.assertRaisesRegex(
                deploy.Denied, "injected:read_state_cutover_after_aggregate"):
            self.driver.activate()
        journal = self.driver._journal_read()
        self.assertEqual("ROLLED_BACK", journal["state"])
        self.assertEqual("durableRollback", journal["rollback"]["releaseRole"])
        for component in deploy.COMPONENTS:
            self.assertEqual(self.rollback,
                             self.driver._selection_snapshot(component)["releaseId"])

    def test_rolled_back_cutover_successor_preserves_compiled_artifact_identity(self):
        self.rolled_back_cutover_successor()
        candidate_manifest = self.releases / self.candidate / "manifest.json"
        value = json.loads(candidate_manifest.read_text())
        value["durablePersistence"]["artifacts"]["runner"]["sha256"] = "0" * 64
        candidate_manifest.chmod(0o644)
        put(candidate_manifest, value, 0o444)
        with self.assertRaisesRegex(
                deploy.Denied, "durable_persistence_compiled_artifact:runner"):
            self.driver.preflight()
        self.assertFalse(self.transaction.exists())

    def test_rolled_back_cutover_successor_preserves_original_admission_binding(self):
        proof = self.rolled_back_cutover_successor()
        runtime = self.driver._authenticated_runtime_manifest()
        request = json.loads(Path(proof["successorGate"]).read_text())
        candidate_manifest = self.releases / self.candidate / "manifest.json"
        value = json.loads(candidate_manifest.read_text())
        value["durablePersistence"]["sourceAdmissionRequestSha256"] = "0" * 64
        candidate_manifest.chmod(0o644)
        put(candidate_manifest, value, 0o444)
        with self.assertRaisesRegex(
                deploy.Denied, "durable_persistence_compiled_authority"):
            self.driver._validate_temporal_persistence_authority(runtime, request)
        self.assertFalse(self.transaction.exists())

    def test_read_state_cutover_seals_legitimate_final_cb_write_after_quiesce(self):
        gate = self.enable_read_state_cutover()
        self.driver.preflight()
        request = json.loads(gate.read_text())
        authorization = json.loads(Path(request["reconciliation"]["authorization"]).read_text())
        source = Path(authorization["entries"][0]["sources"][0]["path"])
        source.write_text(json.dumps(json.loads(source.read_text()), indent=2) + "\n")
        final_sha = sha(source)
        self.driver.activate()
        manifest = json.loads(Path(request["reconciliation"]["manifest"]).read_text())
        self.assertEqual(final_sha, manifest["entries"][0]["sourceAuthorities"][0]["sha256"])
        self.assertEqual("AWAITING_ACCEPTANCE", self.driver._journal_read()["state"])

    def test_read_state_cutover_partial_or_divergent_aggregate_never_activates(self):
        gate = self.enable_read_state_cutover()
        request = json.loads(gate.read_text())
        aggregate = Path(request["reconciliation"]["receipt"])
        self.host.cutover_omit_aggregate = True
        self.driver.preflight()
        with self.assertRaisesRegex(deploy.Denied, "durable_persistence"):
            self.driver.activate()
        self.assertEqual("ROLLED_BACK", self.driver._journal_read()["state"])
        self.assertEqual(self.rollback, self.driver._selection_snapshot("api")["releaseId"])

    def test_read_state_cutover_divergent_aggregate_never_activates(self):
        gate = self.enable_read_state_cutover()
        request = json.loads(gate.read_text())
        aggregate = Path(request["reconciliation"]["receipt"])
        self.host.cutover_divergent_aggregate = True
        self.driver.preflight()
        with self.assertRaisesRegex(deploy.Denied, "durable_persistence"):
            self.driver.activate()
        self.assertEqual("ROLLED_BACK", self.driver._journal_read()["state"])
        self.assertEqual(self.rollback, self.driver._selection_snapshot("api")["releaseId"])

    def test_read_state_cutover_lingering_writer_denies_without_reconciliation(self):
        self.enable_read_state_cutover()
        self.driver.preflight()
        prior_pid = self.host.rows[deploy.PROCESS_NAMES["api"]]["pid"]
        self.host.lingering_processes.add(prior_pid)
        with self.assertRaisesRegex(deploy.Denied, "writer_active_recovery"):
            self.driver.activate()
        self.assertNotIn("CUTOVER:RECONCILE", self.host.events)
        self.assertEqual("ACTIVATING", self.driver._journal_read()["state"])
        self.assertFalse(self.driver._selection_snapshot("api")["releaseId"] == self.candidate)

    def test_read_state_cutover_resumes_after_aggregate_without_repeating_reconciliation(self):
        self.enable_read_state_cutover()
        self.driver.preflight()
        original = self.driver._failpoint
        def abrupt(point: str) -> None:
            if point == "read_state_cutover_after_aggregate":
                raise KeyboardInterrupt("simulated abrupt process loss")
            original(point)
        self.driver._failpoint = abrupt  # type: ignore[method-assign]
        with self.assertRaises(KeyboardInterrupt):
            self.driver.activate()
        self.assertEqual("ACTIVATING", self.driver._journal_read()["state"])
        self.driver = self._driver()
        self.driver.activate()
        journal = self.driver._journal_read()
        self.assertEqual("AWAITING_ACCEPTANCE", journal["state"])
        self.assertEqual(1, journal["readStateCutover"]["runnerInvocations"])
        self.assertEqual(1, self.host.events.count("CUTOVER:RECONCILE"))

    def test_read_state_cutover_resumes_sealed_snapshot_without_resealing(self):
        self.enable_read_state_cutover()
        self.driver.preflight()
        original = self.driver._failpoint

        def abrupt(point: str) -> None:
            if point == "read_state_cutover_after_snapshot_seal":
                raise KeyboardInterrupt("simulated abrupt process loss")
            original(point)

        self.driver._failpoint = abrupt  # type: ignore[method-assign]
        with self.assertRaises(KeyboardInterrupt):
            self.driver.activate()
        transition = self.driver._journal_read()["readStateCutover"]
        self.assertEqual("SNAPSHOT_SEALED", transition["state"])
        self.assertEqual(1, transition["sealInvocations"])
        self.driver = self._driver()
        self.driver.activate()
        journal = self.driver._journal_read()
        self.assertEqual("AWAITING_ACCEPTANCE", journal["state"])
        self.assertEqual(1, journal["readStateCutover"]["sealInvocations"])
        self.assertEqual(1, self.host.events.count("CUTOVER:SEAL"))
        self.assertEqual(1, self.host.events.count("CUTOVER:RECONCILE"))

    def test_read_state_cutover_failed_candidate_recovers_durable_rollback(self):
        self.inputs = dataclasses.replace(self.inputs, components=("api",))
        self.enable_read_state_cutover()
        self.driver.preflight()
        self.host.wait_fail = "api"
        with self.assertRaises(deploy.Denied):
            self.driver.activate()
        self.assertEqual("ROLLED_BACK", self.driver._journal_read()["state"])
        self.assertEqual(self.rollback, self.driver._selection_snapshot("api")["releaseId"])
        self.assertEqual(str(self.base / "durable-read-state"),
                         self.host.rows[deploy.PROCESS_NAMES["api"]]["pm2_env"].get(
                             "INBOX_READ_STATE_ROOT"))

    def test_read_state_cutover_requires_authenticated_compatible_rollback(self):
        gate = self.enable_read_state_cutover()
        request = json.loads(gate.read_text())
        compatibility = Path(request["cutover"]["rollbackCompatibility"]["path"])
        compatibility.write_text(compatibility.read_text() + " ")
        with self.assertRaisesRegex(deploy.Denied, "rollback_binding"):
            self.driver.preflight()
        self.assertFalse(self.transaction.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
