#!/usr/bin/env python3
"""Prove the first normal finalize through a physically consumed driver."""

from __future__ import annotations

import argparse
import dataclasses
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


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def private(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.write_text(json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n")
    path.chmod(0o600)


def run(command: list[str], environment: dict[str, str], *, check: bool = True,
        pass_fds: tuple[int, ...] = ()) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(command, env=environment, text=True, capture_output=True,
                            timeout=120, pass_fds=pass_fds)
    if check and result.returncode:
        raise AssertionError(
            f"subprocess_failed:{Path(command[0]).name}:{result.returncode}:"
            f"{result.stderr.strip()[:400]}")
    return result


def install_zero_action_retirement(case):
    fixture = TEST.generation_fixture.Fixture(
        active=True, release_id=case.candidate)
    contract = json.loads(fixture.contract.read_text())
    contract["artifacts"] = [
        artifact for artifact in contract["artifacts"]
        if artifact["class"] not in TEST.generation_fixture.MODULE.DERIVED_CLASSES
    ]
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


def bind_opt(case, node: Path) -> None:
    # GitHub-hosted runners install Node below /opt/hostedtoolcache.  Preserve
    # that already-resolved runtime inside this mount namespace before the
    # isolated /opt hides the runner's host tree.
    node_staging = Path(f"/tmp/re7-normal-finalize-node-{os.getpid()}")
    node_staging.mkdir(mode=0o700)
    subprocess.run(["mount", "--bind", str(node.parent), str(node_staging)], check=True)
    subprocess.run(["mount", "-t", "tmpfs", "tmpfs", "/opt"], check=True)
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


def main_inside(pm2: Path, node: Path) -> None:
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
        public_health_proxy, certificate = start_public_health_proxy(case)
        environment["SSL_CERT_FILE"] = str(certificate)
        environment["NO_PROXY"] = "127.0.0.1,localhost,converta.re7online.com"
        environment["no_proxy"] = environment["NO_PROXY"]
        host.environment["SSL_CERT_FILE"] = str(certificate)
        host.environment["NO_PROXY"] = environment["NO_PROXY"]
        host.environment["no_proxy"] = environment["NO_PROXY"]
        drop_to_invoking_user(case)
        REAL.prepare_real_driver_fixture(case, node)
        case.host = host
        case.pm2 = pm2
        retirement_fixture = install_zero_action_retirement(case)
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
        REAL.start_initial_processes(case, host, pm2)

        # Consume the real control plane and use it for the transaction from
        # preflight onward.  The final invocation itself is a subprocess.
        fixture_driver = case._consumed_driver()
        consumed_driver_class = fixture_driver.__class__.__mro__[1]
        driver = consumed_driver_class(
            fixture_driver.inputs, host=host, repo=fixture_driver.repo,
            releases=case.releases, stable=case.stable, lock=case.lock,
            dump=case.dump, pm2=pm2)
        driver.preflight()
        driver.activate()
        case.acceptance()
        retirement_fixture.pm2_state.write_text(json.dumps(host.pm2_rows(pm2)))

        source = case.base / "control-source"
        wrapper = source / "scripts/fixed-current-finalization-continuation.py"
        materializer = source / "scripts/fixed-current-finalize-request-materialize.py"
        wrapper.chmod(0o600)
        materializer.chmod(0o600)
        head = subprocess.check_output(
            ["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
        assert not subprocess.check_output(
            ["git", "-C", str(source), "status", "--porcelain=v1",
             "--untracked-files=all"]), "wrapper_checkout_dirty"

        custody = case.base / "normal-finalize-custody"
        custody.mkdir(mode=0o700)
        request = custody / "materialize.private.json"
        output = custody / "finalize.private.json"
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
            "wrapperControlPlane": head,
            "finalizeRequestOutput": str(output), "optionalAuthorities": {},
        })
        materialized = run([
            sys.executable, "-B", str(materializer), "--request", str(request),
            "--request-sha256", sha(request)], environment)
        report = json.loads(materialized.stdout)
        assert report["sha256"] == sha(output)
        finalize = json.loads(output.read_text())
        consumed_driver = Path(finalize["driver"])
        assert consumed_driver != source / "scripts/converta-deploy.py"
        assert consumed_driver.is_file() and sha(consumed_driver) == finalize["driverSha256"]

        completed = run([
            sys.executable, "-B", str(wrapper), "--request", str(output),
            "--request-sha256", sha(output)], environment, check=False)
        if completed.returncode:
            driver_stderr = (
                case.transaction / "fixed-current-finalize-continuation.stderr.private.txt")
            journal_detail = journal.read_text() if journal.is_file() else "journal_absent"
            stderr_detail = (driver_stderr.read_text() if driver_stderr.is_file()
                             else "driver_stderr_absent")
            raise AssertionError(
                f"normal_finalize_failed:{completed.returncode}:"
                f"{stderr_detail.strip()[:400]}:{journal_detail.strip()[:800]}")
        terminal = json.loads(journal.read_text())
        marker = case.releases / case.candidate / "DEPLOYED"
        assert terminal["state"] == "DEPLOYED_SANITIZED", terminal
        assert terminal["saveCount"] == 1
        assert marker.is_file() and not case.lock.exists()
        dump_before = sha(case.dump)
        replay = run([
            sys.executable, "-B", str(wrapper), "--request", str(output),
            "--request-sha256", sha(output)], environment, check=False)
        assert replay.returncode != 0, "finalize_replay_not_denied"
        assert sha(case.dump) == dump_before
        assert json.loads(journal.read_text())["saveCount"] == 1
        print(json.dumps({
            "result": "NORMAL_CONSUMED_FINALIZE_COMPOSITION_PASS",
            "wrapper": str(wrapper), "wrapperSha256": sha(wrapper),
            "executedDriver": str(consumed_driver),
            "executedDriverSha256": sha(consumed_driver),
            "requestSha256": sha(output), "journalSha256": sha(journal),
            "terminalState": terminal["state"], "saveCount": terminal["saveCount"],
            "dumpSha256": dump_before, "markerSha256": sha(marker),
            "retirementTool": str(case.retirement.tool),
            "retirementToolSha256": sha(case.retirement.tool),
            "retirementContractSha256": sha(case.generation_contract),
            "retirementIntentSha256": sha(case.retirement.intent),
            "retirementAuthorizationSha256": sha(case.retirement.authorization),
            "retirementJournalSha256": sha(
                case.retirement.receipt_root / "command-results.private.jsonl"),
            "retirementReceiptSha256": sha(
                case.retirement.receipt_root / "execution-receipt.private.json"),
            "retirementReviewSha256": sha(case.retirement.review_output),
            "lockAbsent": not case.lock.exists(), "replayDenied": True,
            "wrapperStdout": completed.stdout.strip(),
        }, sort_keys=True, separators=(",", ":")))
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
    parser.add_argument("--inside-namespace", action="store_true")
    args = parser.parse_args()
    pm2 = args.pm2.resolve(strict=True)
    node = args.node.resolve(strict=True)
    if not args.inside_namespace:
        raise SystemExit("run inside an isolated root mount namespace")
    main_inside(pm2, node)


if __name__ == "__main__":
    main()
