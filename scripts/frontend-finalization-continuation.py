#!/usr/bin/env python3
"""Canonical, fail-closed continuation for an accepted frontend-only window.

The wrapper owns the existing deployment lock and passes the authenticated open
file description as fd 9.  It never creates the lock, publishes acceptance, or
invokes activate/readiness/restart paths.
"""

from __future__ import annotations

import argparse
import array
import fcntl
import grp
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import pwd
import socket
import stat
import subprocess
import sys
import time
from typing import Any


class Denied(RuntimeError):
    pass


FRONTEND_LOCK_PREFIX = b"CONVERTA_FRONTEND_ONLY_V1:"
FIXED_CURRENT_LOCK_PREFIX = b"CONVERTA_FIXED_CURRENT_V1:"


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def read_regular(path: Path, mode: int | None = None) -> bytes:
    before = path.lstat()
    if stat.S_ISLNK(before.st_mode) or not stat.S_ISREG(before.st_mode):
        raise Denied(f"input_not_regular:{path}")
    if mode is not None and stat.S_IMODE(before.st_mode) != mode:
        raise Denied(f"input_mode:{path}")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    try:
        opened = os.fstat(fd)
        if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
            raise Denied(f"input_identity_changed:{path}")
        chunks: list[bytes] = []
        while chunk := os.read(fd, 1024 * 1024):
            chunks.append(chunk)
        after = os.fstat(fd)
        identity = lambda value: (value.st_dev, value.st_ino, value.st_size,
                                  value.st_mtime_ns, value.st_ctime_ns)
        if identity(opened) != identity(after):
            raise Denied(f"input_changed_during_read:{path}")
        return b"".join(chunks)
    finally:
        os.close(fd)


def load_request(path: Path, expected_sha256: str) -> dict[str, Any]:
    raw = read_regular(path, 0o600)
    if sha256(raw) != expected_sha256:
        raise Denied("request_sha256")
    value = json.loads(raw)
    base_required = {
        "schemaVersion", "action", "lockPath", "transactionRoot", "executor",
        "executorSha256", "target", "release", "acceptanceSha256", "dumpPath",
        "dumpSha256", "markerPath", "environment", "terminalStates",
    }
    version = value.get("schemaVersion")
    required = (base_required if version == 1 else base_required | {
        "permanentAcceptance", "permanentAcceptanceSha256",
        "permanentAcceptanceValidator", "permanentAcceptanceValidatorSha256",
    })
    if set(value) != required or version not in {1, 2} or value["action"] != "finalize":
        raise Denied("request_schema")
    if not isinstance(value["environment"], dict) or not all(
            isinstance(key, str) and isinstance(item, str)
            for key, item in value["environment"].items()):
        raise Denied("request_environment")
    if value["terminalStates"] != ["DEPLOYED_SANITIZED", "DEPLOYED_RETENTION_INCOMPLETE"]:
        raise Denied("request_terminal_states")
    if version == 2:
        tx = Path(value["transactionRoot"])
        if Path(value["permanentAcceptance"]) != tx / "acceptance.private.txt":
            raise Denied("permanent_acceptance_path")
        for name in ("permanentAcceptance", "permanentAcceptanceValidator"):
            if not Path(str(value.get(name, ""))).is_absolute():
                raise Denied(f"request_path:{name}")
        for name in ("permanentAcceptanceSha256", "permanentAcceptanceValidatorSha256"):
            candidate = str(value.get(name, ""))
            if len(candidate) != 64 or any(character not in "0123456789abcdef" for character in candidate):
                raise Denied(f"request_sha256:{name}")
    return value


def _deploy_ids() -> tuple[int, int]:
    return pwd.getpwnam("deploy").pw_uid, grp.getgrnam("deploy").gr_gid


def lock_binding(request: dict[str, Any]) -> tuple[str, bytes]:
    payload = json.dumps({
        "release": request["release"], "schemaVersion": 1,
        "target": request["target"],
        "transactionRoot": request["transactionRoot"],
    }, sort_keys=True, separators=(",", ":")).encode()
    digest = sha256(payload)
    return digest, FRONTEND_LOCK_PREFIX + digest.encode() + b"\n"


def acquire_lock(path: Path, expected_binding: bytes,
                 expected_ids: tuple[int, int] | None = None) -> int:
    expected_uid, expected_gid = expected_ids or _deploy_ids()
    before = path.lstat()
    if stat.S_ISLNK(before.st_mode) or not stat.S_ISREG(before.st_mode):
        raise Denied("lock_not_regular")
    if (before.st_uid, before.st_gid, stat.S_IMODE(before.st_mode)) != (
            expected_uid, expected_gid, 0o600):
        raise Denied("lock_owner_or_mode")
    fd = os.open(path, os.O_RDWR | getattr(os, "O_NOFOLLOW", 0))
    opened = os.fstat(fd)
    if (before.st_dev, before.st_ino) != (opened.st_dev, opened.st_ino):
        os.close(fd)
        raise Denied("lock_identity_changed")
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as error:
        os.close(fd)
        raise Denied("lock_busy") from error
    observed = os.pread(fd, max(len(expected_binding), len(FIXED_CURRENT_LOCK_PREFIX)) + 1, 0)
    if observed.startswith(FIXED_CURRENT_LOCK_PREFIX):
        os.close(fd)
        raise Denied("lock_bound_fixed_current")
    if observed != expected_binding:
        os.close(fd)
        raise Denied("lock_binding_unknown_or_divergent")
    if fd != 9:
        os.dup2(fd, 9, inheritable=True)
        os.close(fd)
        fd = 9
    else:
        os.set_inheritable(fd, True)
    return fd


def _process_start_ticks(pid: int) -> str:
    raw = Path(f"/proc/{pid}/stat").read_text()
    return raw.rsplit(") ", 1)[1].split()[19]


def _process_is_running(pid: int) -> bool:
    try:
        raw = Path(f"/proc/{pid}/stat").read_text()
    except FileNotFoundError:
        return False
    return raw.rsplit(") ", 1)[1].split()[0] != "Z"


def _normalize_fd9(fd: int) -> int:
    if fd != 9:
        os.dup2(fd, 9, inheritable=True)
        os.close(fd)
        return 9
    os.set_inheritable(fd, True)
    return fd


def _open_authenticated_transaction(tx: Path) -> tuple[int, os.stat_result]:
    before = tx.lstat()
    if stat.S_ISLNK(before.st_mode) or not stat.S_ISDIR(before.st_mode):
        raise Denied("holder_transaction_root")
    if (before.st_uid, before.st_gid, stat.S_IMODE(before.st_mode)) != (
            os.geteuid(), os.getegid(), 0o700):
        raise Denied("holder_transaction_root_identity")
    fd = os.open(tx, os.O_RDONLY | os.O_DIRECTORY |
                 getattr(os, "O_NOFOLLOW", 0))
    opened = os.fstat(fd)
    if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
        os.close(fd)
        raise Denied("holder_transaction_root_changed")
    return fd, opened


def _confined_endpoint_info(tx_fd: int, name: str) -> os.stat_result:
    if "/" in name or name in {"", ".", ".."}:
        raise Denied("holder_endpoint_basename")
    return os.stat(name, dir_fd=tx_fd, follow_symlinks=False)


def _connect_relative(connection: socket.socket, tx_fd: int, name: str) -> None:
    cwd_fd = os.open(".", os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fchdir(tx_fd)
        connection.connect(name)
    finally:
        os.fchdir(cwd_fd)
        os.close(cwd_fd)


def acquire_from_holder(request: dict[str, Any], expected_binding_sha: str,
                        expected_binding: bytes) -> int | None:
    tx = Path(request["transactionRoot"])
    holder_path = tx / "lock-holder.private.json"
    if not holder_path.exists() and not holder_path.is_symlink():
        return None
    holder = json.loads(read_regular(holder_path, 0o600))
    required = {"schemaVersion", "pid", "startTicks", "lockPath", "controlPath",
                "transferPath", "diagnosticPath", "state", "lockBindingSha256", "deadline",
                "releaseProtocol"}
    if (set(holder) != required or holder.get("schemaVersion") != 2 or
            holder.get("lockPath") != request["lockPath"] or
            holder.get("lockBindingSha256") != expected_binding_sha or
            holder.get("state") not in {"AWAITING_ACCEPTANCE", "FINALIZATION_INCOMPLETE"}):
        raise Denied("holder_evidence")
    pid = int(holder["pid"])
    try:
        if (_process_start_ticks(pid) != str(holder["startTicks"]) or
                os.readlink(f"/proc/{pid}/fd/9") != request["lockPath"]):
            raise Denied("holder_identity")
    except FileNotFoundError:
        return None
    control = Path(holder["controlPath"])
    transfer = Path(holder["transferPath"])
    expected_control = tx / "lock-control.private.fifo"
    expected_transfer = tx / "lock-transfer.private.sock"
    diagnostic = Path(holder["diagnosticPath"])
    diagnostic_id = diagnostic.name.removeprefix(
        "lock-holder-diagnostic.").removesuffix(".private.txt")
    if (control != expected_control or transfer != expected_transfer or
            diagnostic.parent != tx or
            not diagnostic.name.startswith("lock-holder-diagnostic.") or
            not diagnostic.name.endswith(".private.txt") or
            not diagnostic_id.isdigit()):
        raise Denied("holder_endpoint_path")
    diagnostic_info = diagnostic.lstat()
    if (diagnostic_info.st_uid, diagnostic_info.st_gid) != (
            os.geteuid(), os.getegid()):
        raise Denied("holder_diagnostic_identity")
    read_regular(diagnostic, 0o600)
    token_path = tx / "lock-control-token.private.txt"
    tx_fd, _ = _open_authenticated_transaction(tx)
    try:
        control_info = _confined_endpoint_info(tx_fd, control.name)
        transfer_info = _confined_endpoint_info(tx_fd, transfer.name)
        absolute_control_info = control.lstat()
        absolute_transfer_info = transfer.lstat()
        endpoint_identity = lambda value: (value.st_dev, value.st_ino)
        if (endpoint_identity(control_info) != endpoint_identity(absolute_control_info) or
                endpoint_identity(transfer_info) != endpoint_identity(absolute_transfer_info) or
                not stat.S_ISFIFO(control_info.st_mode) or
                not stat.S_ISSOCK(transfer_info.st_mode) or
                (control_info.st_uid, control_info.st_gid,
                 stat.S_IMODE(control_info.st_mode)) !=
                (os.geteuid(), os.getegid(), 0o600) or
                (transfer_info.st_uid, transfer_info.st_gid,
                 stat.S_IMODE(transfer_info.st_mode)) !=
                (os.geteuid(), os.getegid(), 0o600)):
            raise Denied("holder_control_identity")
        token = read_regular(token_path, 0o600)
        receipt = tx / f"lock-transfer.{pid}.private.json"
        if receipt.exists() or receipt.is_symlink():
            raise Denied("holder_transfer_already_recorded")
        connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        connection.settimeout(5)
        transferred = -1
        try:
            _connect_relative(connection, tx_fd, transfer.name)
            deadline = time.monotonic() + 5
            while True:
                try:
                    control_fd = os.open(control.name, os.O_WRONLY | os.O_NONBLOCK |
                                         getattr(os, "O_NOFOLLOW", 0), dir_fd=tx_fd)
                    break
                except OSError as error:
                    if error.errno != 6 or time.monotonic() >= deadline or not _process_is_running(pid):
                        raise
                    time.sleep(.01)
            try:
                if os.write(control_fd, token) != len(token):
                    raise Denied("holder_token_short_write")
            finally:
                os.close(control_fd)
            message, ancillary, _, _ = connection.recvmsg(
                64, socket.CMSG_SPACE(array.array("i").itemsize))
            received: list[int] = []
            for level, kind, data in ancillary:
                if level == socket.SOL_SOCKET and kind == socket.SCM_RIGHTS:
                    rights = array.array("i")
                    rights.frombytes(data[:len(data) - (len(data) % rights.itemsize)])
                    received.extend(rights.tolist())
            if message != b"LOCK_FD\n" or len(received) != 1:
                for candidate in received:
                    os.close(candidate)
                raise Denied("holder_fd_transfer")
            transferred = _normalize_fd9(received[0])
            opened = os.fstat(transferred); current = Path(request["lockPath"]).lstat()
            if ((opened.st_dev, opened.st_ino) != (current.st_dev, current.st_ino) or
                    os.pread(transferred, len(expected_binding) + 1, 0) != expected_binding):
                raise Denied("holder_transferred_lock_identity")
            validate_external_protocol(Path(request["lockPath"]), transferred,
                                       {"RE7_DEPLOYMENT_LOCK_HELD": "1"})
            exclusive_bytes(receipt, (json.dumps({
                "schemaVersion": 1, "state": "LOCK_TRANSFER_COMMITTED",
                "holderPid": pid, "holderStartTicks": str(holder["startTicks"]),
                "lockPath": request["lockPath"], "lockDevice": opened.st_dev,
                "lockInode": opened.st_ino, "lockBindingSha256": expected_binding_sha,
                "wrapperPid": os.getpid(), "wrapperStartTicks": _process_start_ticks(os.getpid()),
            }, sort_keys=True, separators=(",", ":")) + "\n").encode())
            os.fsync(tx_fd)
            connection.sendall(b"TRANSFER_COMMITTED\n")
        except Exception:
            if transferred >= 0:
                os.close(transferred)
            raise
        finally:
            connection.close()
        deadline = time.monotonic() + 5
        while _process_is_running(pid) and time.monotonic() < deadline:
            time.sleep(.05)
        if _process_is_running(pid):
            os.close(transferred)
            raise Denied("holder_exit_timeout")
        current_control = _confined_endpoint_info(tx_fd, control.name)
        current_transfer = _confined_endpoint_info(tx_fd, transfer.name)
        if ((current_control.st_dev, current_control.st_ino) !=
                (control_info.st_dev, control_info.st_ino) or
                (current_transfer.st_dev, current_transfer.st_ino) !=
                (transfer_info.st_dev, transfer_info.st_ino)):
            os.close(transferred)
            raise Denied("holder_control_changed")
        os.unlink(control.name, dir_fd=tx_fd)
        os.unlink(transfer.name, dir_fd=tx_fd)
        os.fsync(tx_fd)
        return transferred
    finally:
        os.close(tx_fd)


def validate_external_protocol(lock_path: Path, fd: int, environ: dict[str, str]) -> None:
    if environ.get("RE7_DEPLOYMENT_LOCK_HELD") != "1":
        raise Denied("external_lock_flag")
    opened = os.fstat(fd)
    current = lock_path.lstat()
    if not stat.S_ISREG(opened.st_mode) or (opened.st_dev, opened.st_ino) != (
            current.st_dev, current.st_ino):
        raise Denied("external_lock_fd")
    if not os.get_inheritable(fd):
        raise Denied("external_lock_not_inheritable")
    probe = os.open(lock_path, os.O_RDWR | getattr(os, "O_NOFOLLOW", 0))
    try:
        try:
            fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        fcntl.flock(probe, fcntl.LOCK_UN)
        raise Denied("external_lock_not_held")
    finally:
        os.close(probe)


def _json(path: Path) -> dict[str, Any]:
    return json.loads(read_regular(path, 0o600))


def _file_identity(path: Path, mode: int = 0o600) -> tuple[int, int, int, str]:
    raw = read_regular(path, mode)
    info = path.stat()
    return (info.st_dev, info.st_ino, info.st_mtime_ns, sha256(raw))


def _validate_permanent_acceptance(request: dict[str, Any]) -> tuple[int, int, int, str] | None:
    if request["schemaVersion"] == 1:
        return None
    acceptance = Path(request["permanentAcceptance"])
    if sha256(read_regular(acceptance, 0o600)) != request["permanentAcceptanceSha256"]:
        raise Denied("permanent_acceptance_sha256")
    validator = Path(request["permanentAcceptanceValidator"])
    if sha256(read_regular(validator)) != request["permanentAcceptanceValidatorSha256"]:
        raise Denied("permanent_acceptance_validator_sha256")
    spec = importlib.util.spec_from_file_location("bound_acceptance_validator", validator)
    if spec is None or spec.loader is None:
        raise Denied("permanent_acceptance_validator")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
        module.validate_acceptance_output(
            acceptance,
            binding={"release": request["release"], "target": request["target"]},
            transaction_root=Path(request["transactionRoot"]),
        )
    except Exception as error:
        raise Denied("permanent_acceptance_invalid") from error
    return _file_identity(acceptance)


def validate_prefinal(request: dict[str, Any]) -> tuple[tuple[int, int, int, str], tuple[int, int, int, str] | None]:
    tx = Path(request["transactionRoot"])
    if tx.is_symlink() or not tx.is_dir():
        raise Denied("transaction_root")
    state = _json(tx / "window-state.private.json")
    fresh = state.get("state") == "AWAITING_ACCEPTANCE" and state.get("saveCount") == 0
    continuation = (state.get("state") == "FINALIZATION_INCOMPLETE" and
                    state.get("saveCount") == 1 and
                    state.get("automaticRetry") is False)
    if not fresh and not continuation:
        raise Denied("state_or_save_count")
    if state.get("target") != request["target"] or state.get("release") != request["release"]:
        raise Denied("state_identity")
    acceptance = tx / "technical-acceptance.private.json"
    acceptance_raw = read_regular(acceptance, 0o600)
    if sha256(acceptance_raw) != request["acceptanceSha256"]:
        raise Denied("acceptance_sha256")
    accepted = json.loads(acceptance_raw)
    if accepted.get("accepted") is not True or accepted.get("target") != request["target"] or accepted.get("release") != request["release"]:
        raise Denied("acceptance_identity")
    marker = Path(request["markerPath"])
    dump = Path(request["dumpPath"])
    if fresh:
        for name in ("pm2-save-intent.private.json", "pm2-save-execution.private.json"):
            if (tx / name).exists() or (tx / name).is_symlink():
                raise Denied("save_already_started")
        if marker.exists() or marker.is_symlink():
            raise Denied("deployed_marker_exists")
        if sha256(read_regular(dump)) != request["dumpSha256"]:
            raise Denied("dump_sha256")
    else:
        execution = _json(tx / "pm2-save-execution.private.json")
        if (execution.get("state") != "PM2_SAVE_EXECUTED" or
                execution.get("exitCode") != 0 or execution.get("saveCount") != 1):
            raise Denied("continuation_save_execution")
        read_regular(tx / "pm2-save-intent.private.json", 0o600)
        read_regular(tx / "pm2-dump-validation.private.json", 0o600)
        read_regular(marker, 0o600)
        read_regular(dump)
    return _file_identity(acceptance), _validate_permanent_acceptance(request)


def exclusive_bytes(path: Path, raw: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                 getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        offset = 0
        while offset < len(raw):
            written = os.write(fd, raw[offset:])
            if written <= 0:
                raise OSError("short_write")
            offset += written
        os.fsync(fd)
    finally:
        os.close(fd)


def validate_terminal(request: dict[str, Any]) -> None:
    tx = Path(request["transactionRoot"])
    state = _json(tx / "window-state.private.json")
    if state.get("state") not in request["terminalStates"] or state.get("saveCount") != 1:
        raise Denied("terminal_state")
    execution = _json(tx / "pm2-save-execution.private.json")
    if execution.get("state") != "PM2_SAVE_EXECUTED" or execution.get("exitCode") != 0 or execution.get("saveCount") != 1:
        raise Denied("save_execution")
    for name in ("frontend-finalization-receipt.private.json", "pm2-dump-validation.private.json"):
        read_regular(tx / name, 0o600)
    marker = json.loads(read_regular(Path(request["markerPath"]), 0o600))
    if request["schemaVersion"] == 2 and (
            marker.get("accepted") != "ACEITE TÉCNICO PASS" or
            marker.get("acceptanceSha256") != request["permanentAcceptanceSha256"]):
        raise Denied("deployed_marker_acceptance")


def release_terminal_lock(lock_path: Path, fd: int) -> None:
    opened = os.fstat(fd)
    current = lock_path.lstat()
    if ((opened.st_dev, opened.st_ino) != (current.st_dev, current.st_ino) or
            not stat.S_ISREG(current.st_mode)):
        raise Denied("terminal_lock_identity")
    lock_path.unlink()
    parent = os.open(lock_path.parent, os.O_RDONLY | os.O_DIRECTORY |
                     getattr(os, "O_NOFOLLOW", 0))
    try:
        os.fsync(parent)
    finally:
        os.close(parent)
    if lock_path.exists() or lock_path.is_symlink():
        raise Denied("terminal_lock_present")


def run(request: dict[str, Any], fd: int) -> None:
    validate_external_protocol(Path(request["lockPath"]), fd, {
        "RE7_DEPLOYMENT_LOCK_HELD": "1"
    })
    acceptance_before = validate_prefinal(request)
    executor = Path(request["executor"])
    if sha256(read_regular(executor)) != request["executorSha256"]:
        raise Denied("executor_sha256")
    tx = Path(request["transactionRoot"])
    attempt = 1
    while (tx / f"continuation-finalize-attempt-{attempt:02d}.private.json").exists():
        attempt += 1
        if attempt > 32:
            raise Denied("finalize_attempt_limit")
    attempt_path = tx / f"continuation-finalize-attempt-{attempt:02d}.private.json"
    exclusive_bytes(attempt_path, (json.dumps({
        "schemaVersion": 1, "state": "FINALIZE_ATTEMPT_STARTED",
        "attemptOrdinal": attempt, "target": request["target"],
        "release": request["release"], "acceptanceSha256": request["acceptanceSha256"],
        "lockBindingSha256": lock_binding(request)[0], "automaticRetry": False,
    }, sort_keys=True, separators=(",", ":")) + "\n").encode())
    stdout_path = tx / f"continuation-finalize-attempt-{attempt:02d}.stdout.private.txt"
    stderr_path = tx / f"continuation-finalize-attempt-{attempt:02d}.stderr.private.txt"
    exit_path = tx / f"continuation-finalize-attempt-{attempt:02d}.exit.private.txt"
    directory = os.open(tx, os.O_RDONLY | os.O_DIRECTORY)
    try: os.fsync(directory)
    finally: os.close(directory)
    environment = dict(os.environ)
    environment.update(request["environment"])
    environment["RE7_DEPLOYMENT_LOCK_HELD"] = "1"
    environment["RE7_FRONTEND_LOCK_BINDING_SHA256"] = lock_binding(request)[0]
    if request["schemaVersion"] == 2:
        environment["RE7_PERMANENT_ACCEPTANCE"] = request["permanentAcceptance"]
        environment["RE7_PERMANENT_ACCEPTANCE_SHA256"] = \
            request["permanentAcceptanceSha256"]
    completed = subprocess.run(
        ["/usr/bin/bash", "--noprofile", "--norc", str(executor), "finalize"],
        check=False, capture_output=True, env=environment, pass_fds=(fd,))
    exclusive_bytes(stdout_path, completed.stdout)
    exclusive_bytes(stderr_path, completed.stderr)
    exclusive_bytes(exit_path, f"{completed.returncode}\n".encode())
    if completed.returncode != 0:
        raise Denied(f"finalize_exit:{completed.returncode}")
    acceptance = Path(request["transactionRoot"]) / "technical-acceptance.private.json"
    acceptance_after = (_file_identity(acceptance),
                        _validate_permanent_acceptance(request))
    if acceptance_after != acceptance_before:
        raise Denied("acceptance_republished")
    validate_terminal(request)
    directory = os.open(tx, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    release_terminal_lock(Path(request["lockPath"]), fd)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--request-sha256", required=True)
    args = parser.parse_args()
    fd = -1
    try:
        request = load_request(args.request, args.request_sha256)
        binding_sha, binding = lock_binding(request)
        transferred = acquire_from_holder(request, binding_sha, binding)
        if transferred is None:
            expected_ids = None
            if os.environ.get("RE7_ISOLATED_TEST_CURRENT_LOCK_IDS") == "1":
                lock = Path(request["lockPath"])
                transaction = Path(request["transactionRoot"])
                if Path("/tmp") not in lock.parents or Path("/tmp") not in transaction.parents:
                    raise Denied("isolated_test_lock_scope")
                expected_ids = (os.getuid(), os.getgid())
            fd = acquire_lock(Path(request["lockPath"]), binding, expected_ids)
        else:
            fd = transferred
        run(request, fd)
        print("FRONTEND_FINALIZATION_CONTINUATION_PASS")
        return 0
    except (Denied, OSError, ValueError, json.JSONDecodeError) as error:
        print(f"FRONTEND_FINALIZATION_CONTINUATION_DENY:{error}", file=sys.stderr)
        return 2
    finally:
        if fd >= 0:
            os.close(fd)


if __name__ == "__main__":
    raise SystemExit(main())
