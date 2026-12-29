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


def read_regular(path: Path, mode: int | None = None, *, private_owner: bool = False) -> bytes:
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
        if private_owner and (opened.st_uid, opened.st_gid) != (os.geteuid(), os.getegid()):
            raise Denied(f"input_owner:{path}")
        chunks: list[bytes] = []
        while chunk := os.read(fd, 1024 * 1024):
            chunks.append(chunk)
        after = os.fstat(fd)
        identity = lambda value: (value.st_dev, value.st_ino, value.st_size,
                                  value.st_mtime_ns, value.st_ctime_ns,
                                  value.st_uid, value.st_gid, value.st_mode)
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
    if version == 5:
        tool = Path(str(value.get("retirementTool", "")))
        if (value.get("action") != "resolve_fixed_current_post_terminal_retirement" or
                tool != Path(__file__).resolve().with_name("generation-retirement.py")):
            raise Denied("request_schema")
        return value
    if version in {3, 4}:
        required = {
            "schemaVersion", "action", "lockPath", "transactionRoot", "target", "release",
            "technicalAcceptance", "technicalAcceptanceSha256", "permanentAcceptance",
            "permanentAcceptanceSha256", "permanentAcceptanceValidator",
            "permanentAcceptanceValidatorSha256", "terminalJournal", "terminalJournalSha256",
            "finalizeReceipt", "finalizeReceiptSha256", "dumpPath", "dumpSha256",
            "markerPath", "markerSha256", "retirementTool", "retirementToolSha256",
            "intent", "intentSha256", "authorization", "authorizationSha256",
            "operationalState", "operationalStateSha256", "rootPolicy", "rootPolicySha256",
            "receiptRoot", "reviewOutput", "attemptOutput", "lockReleaseAttemptOutput",
            "executionOutput", "resolutionReceiptOutput",
            "terminalStates",
        }
        successor_fields = {
            "predecessorRequest", "predecessorRequestSha256",
            "predecessorStdout", "predecessorStdoutSha256",
            "predecessorStderr", "predecessorStderrSha256",
            "predecessorExit", "predecessorExitSha256",
            "preEffectResolutionOutput", "parentMaterializationAuthorization",
            "parentMaterializationAuthorizationSha256",
            "parentMaterializationAttemptOutput", "parentMaterializationReceiptOutput",
        }
        if version == 4:
            required |= successor_fields
        expected_action = ("resolve_post_terminal_retirement" if version == 3 else
                           "resolve_pre_effect_post_terminal_retirement")
        if set(value) != required or value.get("action") != expected_action:
            raise Denied("request_schema")
        tx = Path(str(value["transactionRoot"]))
        path_names = {
            "lockPath", "transactionRoot", "technicalAcceptance", "permanentAcceptance",
            "permanentAcceptanceValidator", "terminalJournal", "finalizeReceipt", "dumpPath",
            "markerPath", "retirementTool", "intent", "authorization", "operationalState",
            "rootPolicy", "receiptRoot", "reviewOutput", "attemptOutput",
            "executionOutput", "lockReleaseAttemptOutput", "resolutionReceiptOutput",
        }
        if version == 4:
            path_names |= {name for name in successor_fields if not name.endswith("Sha256")}
        if not all(Path(str(value[name])).is_absolute() for name in path_names):
            raise Denied("request_absolute_paths")
        exact = {
            "technicalAcceptance": tx / "technical-acceptance.private.json",
            "permanentAcceptance": tx / "acceptance.private.txt",
            "terminalJournal": tx / "window-state.private.json",
            "finalizeReceipt": tx / "frontend-finalization-receipt.private.json",
            "attemptOutput": tx / ("post-terminal-retirement-attempt.private.json" if version == 3 else "post-terminal-retirement-successor-attempt.private.json"),
            "executionOutput": tx / ("post-terminal-retirement-execution.private.json" if version == 3 else "post-terminal-retirement-successor-execution.private.json"),
            "lockReleaseAttemptOutput": tx / ("post-terminal-retirement-lock-release-attempt.private.json" if version == 3 else "post-terminal-retirement-successor-lock-release-attempt.private.json"),
            "resolutionReceiptOutput": tx / ("post-terminal-retirement-resolution-receipt.private.json" if version == 3 else "post-terminal-retirement-successor-resolution-receipt.private.json"),
        }
        if version == 4:
            exact |= {
                "preEffectResolutionOutput": tx / "post-terminal-retirement-pre-effect-resolution.private.json",
                "parentMaterializationAttemptOutput": tx / "post-terminal-retirement-parent-materialization-attempt.private.json",
                "parentMaterializationReceiptOutput": tx / "post-terminal-retirement-parent-materialization-receipt.private.json",
            }
        for name, expected in exact.items():
            if Path(str(value[name])) != expected:
                raise Denied(f"request_path:{name}")
        for name in required:
            if name.endswith("Sha256"):
                candidate = str(value.get(name, ""))
                if len(candidate) != 64 or any(character not in "0123456789abcdef"
                                                for character in candidate):
                    raise Denied(f"request_sha256:{name}")
        if value["terminalStates"] != ["DEPLOYED_RETENTION_INCOMPLETE"]:
            raise Denied("request_terminal_states")
        return value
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
    if request["schemaVersion"] >= 2 and (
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


def _deny(predicate: str) -> None:
    raise Denied(predicate)


def _read_fixed_current_authority(path: Path, expected: str) -> bytes:
    if not path.is_absolute():
        raise Denied("fixed_current_authority_path")
    raw = read_regular(path, 0o600, private_owner=True)
    if sha256(raw) != expected:
        raise Denied("fixed_current_authority_sha256")
    return raw


def _load_retirement_module(request: dict[str, Any], args: argparse.Namespace | None = None):
    tool = Path(request["retirementTool"])
    fixed_current = request["schemaVersion"] == 5
    raw = read_regular(tool, 0o600 if fixed_current else None, private_owner=fixed_current)
    if sha256(raw) != request["retirementToolSha256"]:
        raise Denied("retirement_tool_sha256")
    if fixed_current:
        if (args is None or args.resolution_authorization is None or
                args.resolution_authorization_sha256 is None):
            raise Denied("post_terminal_authorization_required")
        authorization = _read_fixed_current_authority(
            args.resolution_authorization, args.resolution_authorization_sha256)
        helper = tool.with_name("operational_state_contract.py")
        contract_bytes = read_regular(helper)
        if sha256(contract_bytes) != "b2d0c78000861af97eee7e0173344e03706dd9ed6abb5af09407e10f2958897c":
            raise Denied("post_terminal_contract_sha256")
        namespace = {"__name__": "_retirement_contract"}
        exec(compile(contract_bytes, str(helper), "exec"), namespace)
        namespace["validate_post_terminal_authorization"](
            authorization, args.request_sha256, _deny)
        namespace["authenticate_retirement_successor"](
            tool, raw, request["authority"], _read_fixed_current_authority, _deny)
    spec = importlib.util.spec_from_file_location("bound_generation_retirement", tool)
    if spec is None or spec.loader is None:
        raise Denied("retirement_tool_import")
    module = importlib.util.module_from_spec(spec)
    try:
        exec(compile(raw, str(tool), "exec"), module.__dict__)
    except Exception as error:
        raise Denied("retirement_tool_import") from error
    if not callable(getattr(module, "acquire_or_authenticate_lock", None)):
        raise Denied("retirement_lock_primitive")
    return module


def _post_terminal_lock_ids(request: dict[str, Any]) -> tuple[int, int]:
    lock = Path(request["lockPath"])
    tx = Path(request["transactionRoot"])
    if (os.environ.get("RE7_ISOLATED_TEST_CURRENT_LOCK_IDS") == "1" and
            Path("/tmp") in lock.resolve().parents and
            Path("/tmp") in tx.resolve().parents):
        return os.geteuid(), os.getegid()
    return _deploy_ids()


def _post_terminal_lock_authority(request: dict[str, Any], fd: int) -> dict[str, Any]:
    lock = Path(request["lockPath"])
    before = lock.lstat()
    opened = os.fstat(fd)
    expected_uid, expected_gid = _post_terminal_lock_ids(request)
    expected_binding = (request["intentSha256"] + "\n").encode()
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as error:
        raise Denied("retirement_lock_not_exclusive") from error
    observed = os.pread(fd, len(expected_binding) + 1, 0)
    if (lock.is_symlink() or not stat.S_ISREG(before.st_mode) or
            not stat.S_ISREG(opened.st_mode) or
            (before.st_dev, before.st_ino) != (opened.st_dev, opened.st_ino) or
            (opened.st_uid, opened.st_gid) != (expected_uid, expected_gid) or
            stat.S_IMODE(opened.st_mode) != 0o600 or opened.st_nlink != 1 or
            observed != expected_binding):
        raise Denied("retirement_lock_authority")
    return {
        "binding": request["intentSha256"], "device": opened.st_dev,
        "inode": opened.st_ino, "uid": opened.st_uid, "gid": opened.st_gid,
        "mode": "0600", "nlink": 1,
    }


def _post_terminal_attempt_value(request: dict[str, Any], terminal_raw: bytes,
                                 lock_authority: dict[str, Any]) -> dict[str, Any]:
    return {
        "schemaVersion": 2, "state": "POST_TERMINAL_RETIREMENT_ATTEMPT_PREPARED",
        "automaticRetry": False, "target": request["target"],
        "release": request["release"], "terminalJournalSha256": sha256(terminal_raw),
        "intentSha256": request["intentSha256"],
        "authorizationSha256": request["authorizationSha256"],
        "lock": lock_authority,
        **({"requestSha256": request["_requestSha256"],
            "resolutionAuthorizationSha256": request["_resolutionAuthorizationSha256"]}
           if request["schemaVersion"] == 5 else {}),
    }


def _authenticate_post_terminal_attempt(request: dict[str, Any], terminal_raw: bytes,
                                        lock_authority: dict[str, Any]) -> bytes:
    attempt = Path(request["attemptOutput"])
    expected = (_canonical(_post_terminal_attempt_value(request, terminal_raw, lock_authority)))
    if attempt.exists() or attempt.is_symlink():
        if read_regular(attempt, 0o600) != expected:
            raise Denied("retirement_resolution_attempt")
    else:
        exclusive_bytes(attempt, expected)
        directory = os.open(Path(request["transactionRoot"]), os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    return expected


def _canonical(value: dict[str, Any]) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def _expected_external_debt(request: dict[str, Any], module: Any,
                            intent: dict[str, Any]) -> Any:
    if intent.get("externalHandoff") is None:
        return None
    try:
        verifier = None
        if request["schemaVersion"] == 5:
            verifier = module.authenticate_fixed_current_post_terminal(
                {k: v for k, v in request.items() if not k.startswith("_")})
        evidence = module.authenticate_external_retirement_intent(argparse.Namespace(
            _post_terminal_verifier=verifier,
            root_policy=Path(request["rootPolicy"]),
            root_policy_sha256=request["rootPolicySha256"],
            deployment_lock=Path(request["lockPath"]),
        ), intent)
    except Exception as error:
        raise Denied(f"retirement_evidence:{error}") from error
    return evidence.get("externalRetentionDebt")


def _validate_zero_action_receipt(request: dict[str, Any], module: Any) -> bytes:
    receipt_path = Path(request["receiptRoot"]) / "execution-receipt.private.json"
    receipt_raw = read_regular(receipt_path, 0o600)
    receipt = json.loads(receipt_raw)
    journal_path = Path(request["receiptRoot"]) / "command-results.private.jsonl"
    journal_raw = read_regular(journal_path, 0o600)
    if journal_raw != b"" or receipt.get("commandLogSha256") != sha256(journal_raw):
        raise Denied("retirement_journal")
    intent = json.loads(read_regular(Path(request["intent"]), 0o600))
    authorization = json.loads(read_regular(Path(request["authorization"]), 0o600))
    operational = json.loads(read_regular(Path(request["operationalState"]), 0o600))
    expected_debt = _expected_external_debt(request, module, intent)
    expected_state = ("DEPLOYED_RETENTION_INCOMPLETE" if expected_debt is not None
                      else "DEPLOYED_SANITIZED")
    required = {
        "schemaVersion", "state", "failurePredicate", "attemptedCommands",
        "completedCommands", "removedPaths", "intentSha256", "commandLogSha256",
        "automaticRetry", "remainingDerivedPaths", "freshObservation", "lock",
    }
    optional = {"subordinateAbsences", "externalRetentionDebt"}
    if (not isinstance(receipt, dict) or not required.issubset(receipt) or
            not set(receipt).issubset(required | optional) or
            receipt.get("schemaVersion") != 1 or receipt.get("state") != expected_state or
            receipt.get("failurePredicate", "missing") is not None or
            receipt.get("attemptedCommands") != 0 or receipt.get("completedCommands") != 0 or
            receipt.get("removedPaths") != [] or receipt.get("remainingDerivedPaths") != [] or
            receipt.get("intentSha256") != request["intentSha256"] or
            receipt.get("automaticRetry") is not False or
            receipt.get("lock") != {"canonicalHeldThroughReceiptFsync": True,
                                    "writerHeldThroughReceiptFsync": True} or
            receipt.get("externalRetentionDebt") != expected_debt or
            (("externalRetentionDebt" in receipt) != (expected_debt is not None))):
        raise Denied("retirement_receipt")
    try:
        fresh = module.capture_fresh_operational(operational)
    except Exception as error:
        raise Denied(f"retirement_fresh_observation:{error}") from error
    if receipt.get("freshObservation") != fresh:
        raise Denied("retirement_fresh_observation")
    review_raw = read_regular(Path(request["reviewOutput"]), 0o600)
    review = json.loads(review_raw)
    expected_review = {
        "schemaVersion": 2, "generationId": intent["generationId"],
        "lifecycleSha256": intent["lifecycleSha256"],
        "state": "QUARANTINED" if expected_debt is not None else "SANITIZED",
        "reviewer": authorization["owner"],
        "reason": ("external builder custody retained" if expected_debt is not None
                   else "derived artifacts retired"),
        "evidenceSha256": sha256(receipt_raw),
    }
    if review != expected_review:
        raise Denied("retirement_review")
    return receipt_raw


def _durable_operation_authority(request: dict[str, Any], terminal_raw: bytes,
                                 *, require_execution: bool) -> tuple[bytes, dict[str, Any], bytes | None]:
    attempt_raw = read_regular(Path(request["attemptOutput"]), 0o600)
    attempt = json.loads(attempt_raw)
    lock = attempt.get("lock")
    if (not isinstance(lock, dict) or set(lock) !=
            {"binding", "device", "inode", "uid", "gid", "mode", "nlink"} or
            lock.get("binding") != request["intentSha256"] or lock.get("mode") != "0600" or
            lock.get("nlink") != 1 or any(type(lock.get(name)) is not int or lock[name] < 0
                                          for name in ("device", "inode", "uid", "gid")) or
            attempt_raw != _canonical(_post_terminal_attempt_value(request, terminal_raw, lock))):
        raise Denied("retirement_resolution_attempt")
    execution_path = Path(request["executionOutput"])
    if not execution_path.exists() and not execution_path.is_symlink():
        if require_execution:
            raise Denied("retirement_execution_authority_missing")
        return attempt_raw, lock, None
    execution_raw = read_regular(execution_path, 0o600)
    expected_execution = _canonical({
        "schemaVersion": 1, "state": "POST_TERMINAL_RETIREMENT_EXECUTION_STARTED",
        "automaticRetry": False, "target": request["target"], "release": request["release"],
        "intentSha256": request["intentSha256"], "attemptSha256": sha256(attempt_raw),
        "lock": lock,
    })
    if execution_raw != expected_execution:
        raise Denied("retirement_execution_authority")
    return attempt_raw, lock, execution_raw


def _validate_post_terminal_request(request: dict[str, Any]) -> tuple[Any, bytes]:
    tx = Path(request["transactionRoot"])
    tx_fd, _ = _open_authenticated_transaction(tx)
    os.close(tx_fd)
    terminal_raw = read_regular(Path(request["terminalJournal"]), 0o600)
    if sha256(terminal_raw) != request["terminalJournalSha256"]:
        raise Denied("terminal_journal_sha256")
    terminal = json.loads(terminal_raw)
    if (terminal.get("state") != "DEPLOYED_RETENTION_INCOMPLETE" or
            terminal.get("saveCount") != 1 or terminal.get("acceptance") is not True or
            terminal.get("deployedMarker") is not True or
            terminal.get("retirementReceiptSha256") not in {None, "null"}):
        raise Denied("terminal_journal_state")
    finalize_raw = read_regular(Path(request["finalizeReceipt"]), 0o600)
    if sha256(finalize_raw) != request["finalizeReceiptSha256"]:
        raise Denied("finalize_receipt_sha256")
    finalize = json.loads(finalize_raw)
    if (finalize.get("state") != terminal["state"] or finalize.get("saveCount") != 1 or
            finalize.get("retirementReceiptSha256") not in {None, "null"}):
        raise Denied("finalize_receipt_state")
    technical_raw = read_regular(Path(request["technicalAcceptance"]), 0o600)
    if sha256(technical_raw) != request["technicalAcceptanceSha256"]:
        raise Denied("technical_acceptance_sha256")
    technical = json.loads(technical_raw)
    if (technical.get("accepted") is not True or technical.get("target") != request["target"] or
            technical.get("release") != request["release"]):
        raise Denied("technical_acceptance_identity")
    _validate_permanent_acceptance(request)
    dump_raw = read_regular(Path(request["dumpPath"]))
    if sha256(dump_raw) != request["dumpSha256"]:
        raise Denied("dump_sha256")
    marker_raw = read_regular(Path(request["markerPath"]), 0o600)
    if sha256(marker_raw) != request["markerSha256"]:
        raise Denied("marker_sha256")
    marker = json.loads(marker_raw)
    if (marker.get("state") != "DEPLOYED" or marker.get("target") != request["target"] or
            marker.get("release") != request["release"] or marker.get("saveCount") != 1 or
            marker.get("accepted") != "ACEITE TÉCNICO PASS" or
            marker.get("acceptanceSha256") != request["permanentAcceptanceSha256"] or
            marker.get("dumpSha256") != request["dumpSha256"]):
        raise Denied("marker_identity")
    for name, mode in (("intent", 0o600), ("authorization", 0o600),
                       ("operationalState", 0o600)):
        if sha256(read_regular(Path(request[name]), mode)) != request[f"{name}Sha256"]:
            raise Denied(f"{name}_sha256")
    policy = Path(request["rootPolicy"])
    policy_raw = read_regular(policy)
    if stat.S_IMODE(policy.stat().st_mode) not in {0o600, 0o644}:
        raise Denied("root_policy_mode")
    if sha256(policy_raw) != request["rootPolicySha256"]:
        raise Denied("root_policy_sha256")
    intent = json.loads(read_regular(Path(request["intent"]), 0o600))
    authorization = json.loads(read_regular(Path(request["authorization"]), 0o600))
    if (intent.get("commands") != [] or authorization.get("approvedPaths") != [] or
            authorization.get("decision") != "AUTHORIZE_ONCE" or
            authorization.get("intentSha256") != request["intentSha256"] or
            not isinstance(intent.get("executionContract"), dict) or
            intent["executionContract"].get("canonicalLock") != request["lockPath"]):
        raise Denied("retirement_not_zero_action")
    holder = tx / "lock-holder.private.json"
    if holder.exists() or holder.is_symlink():
        evidence = json.loads(read_regular(holder, 0o600))
        if isinstance(evidence.get("pid"), int) and _process_is_running(evidence["pid"]):
            raise Denied("holder_still_running")
    completion = Path(request["resolutionReceiptOutput"])
    if completion.exists() or completion.is_symlink():
        completed = json.loads(read_regular(completion, 0o600))
        if (completed.get("state") != "POST_TERMINAL_RETIREMENT_RESOLVED" or
                completed.get("terminalJournalSha256") != request["terminalJournalSha256"] or
                completed.get("lockReleased") is not True):
            raise Denied("retirement_resolution_receipt")
        lock = Path(request["lockPath"])
        if not lock.exists() and not lock.is_symlink():
            raise Denied("retirement_resolution_already_completed")
    return _load_retirement_module(request), terminal_raw


def _retirement_argv(request: dict[str, Any], fd: int) -> list[str]:
    argv = [
        sys.executable, "-B", request["retirementTool"], "execute",
        "--intent", request["intent"], "--intent-sha256", request["intentSha256"],
        "--authorization", request["authorization"], "--authorization-sha256",
        request["authorizationSha256"], "--operational-state", request["operationalState"],
        "--operational-state-sha256", request["operationalStateSha256"],
        "--root-policy", request["rootPolicy"], "--root-policy-sha256",
        request["rootPolicySha256"], "--deployment-lock", request["lockPath"],
        "--deployment-lock-fd", str(fd), "--receipt-root", request["receiptRoot"],
        "--review-output", request["reviewOutput"],
    ]
    if request["schemaVersion"] == 5:
        argv.extend([
            "--post-terminal-resolution", request["_requestPath"],
            "--post-terminal-resolution-sha256", request["_requestSha256"],
            "--post-terminal-authorization", request["_resolutionAuthorization"],
            "--post-terminal-authorization-sha256", request["_resolutionAuthorizationSha256"],
        ])
    return argv


def _validate_pre_effect_predecessor(request: dict[str, Any],
                                     terminal_raw: bytes) -> tuple[dict[str, Any], Any]:
    predecessor = load_request(Path(request["predecessorRequest"]),
                               request["predecessorRequestSha256"])
    if predecessor.get("schemaVersion") != 3:
        raise Denied("predecessor_request_schema")
    immutable = {
        "lockPath", "transactionRoot", "target", "release", "technicalAcceptance",
        "technicalAcceptanceSha256", "permanentAcceptance", "permanentAcceptanceSha256",
        "permanentAcceptanceValidator", "permanentAcceptanceValidatorSha256",
        "terminalJournal", "terminalJournalSha256", "finalizeReceipt",
        "finalizeReceiptSha256", "dumpPath", "dumpSha256", "markerPath",
        "markerSha256", "retirementTool", "retirementToolSha256", "intent",
        "intentSha256", "operationalState", "operationalStateSha256", "rootPolicy",
        "rootPolicySha256", "receiptRoot", "reviewOutput", "terminalStates",
    }
    if any(predecessor[name] != request[name] for name in immutable):
        raise Denied("predecessor_request_identity")
    if predecessor["authorizationSha256"] == request["authorizationSha256"]:
        raise Denied("successor_authorization_not_distinct")
    predecessor_module, predecessor_terminal = _validate_post_terminal_request(predecessor)
    if (predecessor_terminal != terminal_raw or
            sha256(read_regular(Path(request["predecessorStdout"]), 0o600)) !=
            request["predecessorStdoutSha256"] or
            sha256(read_regular(Path(request["predecessorStderr"]), 0o600)) !=
            request["predecessorStderrSha256"] or
            sha256(read_regular(Path(request["predecessorExit"]), 0o600)) !=
            request["predecessorExitSha256"]):
        raise Denied("predecessor_execution_evidence")
    attempt_raw, lock, execution_raw = _durable_operation_authority(
        predecessor, terminal_raw, require_execution=True)
    assert execution_raw is not None
    stdout_raw = read_regular(Path(request["predecessorStdout"]), 0o600)
    stderr_raw = read_regular(Path(request["predecessorStderr"]), 0o600)
    exit_raw = read_regular(Path(request["predecessorExit"]), 0o600)
    predicate = f"evidence_destination_parent_missing:{Path(request['receiptRoot']).name}"
    if stdout_raw != b"" or stderr_raw != f"GENERATION_RETIREMENT_DENY:{predicate}\n".encode() or exit_raw != b"2\n":
        raise Denied("predecessor_not_proven_pre_effect")
    history = {
        "attemptSha256": sha256(attempt_raw), "executionSha256": sha256(execution_raw),
        "stdoutSha256": sha256(stdout_raw), "stderrSha256": sha256(stderr_raw),
        "exitSha256": sha256(exit_raw), "failurePredicate": predicate, "lock": lock,
    }
    return history, predecessor_module


def _authenticate_or_publish_pre_effect_resolution(
        request: dict[str, Any], history: dict[str, Any], module: Any) -> bytes:
    resolution_raw = _canonical({
        "schemaVersion": 2, "state": "PRE_EFFECT_RETIREMENT_DENIAL_AUTHENTICATED",
        "automaticRetry": False, "predecessorRequestSha256": request["predecessorRequestSha256"],
        "successorRequestSha256": request["_requestSha256"],
        "successorAuthorizationSha256": request["authorizationSha256"],
        **history,
    })
    resolution_path = Path(request["preEffectResolutionOutput"])
    if resolution_path.exists() or resolution_path.is_symlink():
        if read_regular(resolution_path, 0o600) != resolution_raw:
            raise Denied("pre_effect_resolution")
        return resolution_raw
    receipt_root = Path(request["receiptRoot"])
    if (receipt_root.exists() or receipt_root.is_symlink() or
            receipt_root.parent.exists() or receipt_root.parent.is_symlink()):
        raise Denied("pre_effect_predicate_no_longer_reproducible")
    operational = json.loads(read_regular(Path(request["operationalState"]), 0o600))
    try:
        module.evidence_destination(receipt_root, operational)
    except Exception as error:
        if str(error) != history["failurePredicate"]:
            raise Denied(f"predecessor_predicate:{error}") from error
    else:
        raise Denied("predecessor_predicate_not_reproduced")
    exclusive_bytes(resolution_path, resolution_raw)
    return resolution_raw


def _materialize_pre_effect_parent(request: dict[str, Any], history: dict[str, Any],
                                   resolution_raw: bytes,
                                   lock_authority: dict[str, Any], *,
                                   allow_materialization: bool = True) -> None:
    authorization_raw = read_regular(
        Path(request["parentMaterializationAuthorization"]), 0o600)
    if sha256(authorization_raw) != request["parentMaterializationAuthorizationSha256"]:
        raise Denied("parent_materialization_authorization_sha256")
    authorization = json.loads(authorization_raw)
    parent = Path(request["receiptRoot"]).parent
    required = {
        "schemaVersion", "kind", "decision", "automaticRetry", "authorizationId",
        "owner", "predecessorRequestSha256", "predecessorExecutionSha256",
        "failurePredicate", "parentPath", "receiptRoot", "successorAuthorizationSha256",
    }
    if (not isinstance(authorization, dict) or set(authorization) != required or
            authorization.get("schemaVersion") != 1 or
            authorization.get("kind") != "POST_TERMINAL_RETIREMENT_EVIDENCE_PARENT_MATERIALIZATION_AUTHORIZE_ONCE_V1" or
            authorization.get("decision") != "AUTHORIZE_ONCE" or
            authorization.get("automaticRetry") is not False or
            not isinstance(authorization.get("authorizationId"), str) or
            not authorization["authorizationId"] or not isinstance(authorization.get("owner"), str) or
            not authorization["owner"] or
            authorization.get("predecessorRequestSha256") != request["predecessorRequestSha256"] or
            authorization.get("predecessorExecutionSha256") != history["executionSha256"] or
            authorization.get("failurePredicate") != history["failurePredicate"] or
            authorization.get("parentPath") != str(parent) or
            authorization.get("receiptRoot") != request["receiptRoot"] or
            authorization.get("successorAuthorizationSha256") != request["authorizationSha256"]):
        raise Denied("parent_materialization_authorization")
    attempt_value = {
        "schemaVersion": 1, "state": "EVIDENCE_PARENT_MATERIALIZATION_ATTEMPT",
        "automaticRetry": False, "authorizationSha256": sha256(authorization_raw),
        "predecessorExecutionSha256": history["executionSha256"],
        "preEffectResolutionSha256": sha256(resolution_raw),
        "parentPath": str(parent), "receiptRoot": request["receiptRoot"],
        "lock": lock_authority,
    }
    attempt_raw = _canonical(attempt_value)
    attempt_path = Path(request["parentMaterializationAttemptOutput"])
    receipt_path = Path(request["parentMaterializationReceiptOutput"])
    if attempt_path.exists() or attempt_path.is_symlink():
        if read_regular(attempt_path, 0o600) != attempt_raw:
            raise Denied("parent_materialization_attempt")
    else:
        exclusive_bytes(attempt_path, attempt_raw)
    if parent.exists() or parent.is_symlink():
        if not receipt_path.exists() and not receipt_path.is_symlink():
            raise Denied("parent_materialization_outcome_uncertain")
    else:
        if not allow_materialization:
            raise Denied("parent_materialization_missing_after_lock_release")
        grandparent = parent.parent
        info = grandparent.lstat()
        if (grandparent.is_symlink() or not stat.S_ISDIR(info.st_mode) or
                (info.st_uid, info.st_gid) != (lock_authority["uid"], lock_authority["gid"]) or
                stat.S_IMODE(info.st_mode) not in {0o700, 0o750}):
            raise Denied("parent_materialization_grandparent_identity")
        os.mkdir(parent, mode=0o700)
        directory = os.open(grandparent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
        created = parent.lstat()
        receipt_raw = _canonical({
            "schemaVersion": 1, "state": "EVIDENCE_PARENT_MATERIALIZED",
            "automaticRetry": False, "authorizationSha256": sha256(authorization_raw),
            "attemptSha256": sha256(attempt_raw), "parentPath": str(parent),
            "device": created.st_dev, "inode": created.st_ino,
            "uid": created.st_uid, "gid": created.st_gid, "mode": "0700",
        })
        exclusive_bytes(receipt_path, receipt_raw)
    receipt = json.loads(read_regular(receipt_path, 0o600))
    info = parent.lstat()
    receipt_required = {"schemaVersion", "state", "automaticRetry", "authorizationSha256",
                        "attemptSha256", "parentPath", "device", "inode", "uid", "gid", "mode"}
    if (not isinstance(receipt, dict) or set(receipt) != receipt_required or
            receipt.get("schemaVersion") != 1 or receipt.get("automaticRetry") is not False or
            parent.is_symlink() or not stat.S_ISDIR(info.st_mode) or
            receipt.get("state") != "EVIDENCE_PARENT_MATERIALIZED" or
            receipt.get("authorizationSha256") != sha256(authorization_raw) or
            receipt.get("attemptSha256") != sha256(attempt_raw) or
            receipt.get("parentPath") != str(parent) or
            (receipt.get("device"), receipt.get("inode")) != (info.st_dev, info.st_ino) or
            (receipt.get("uid"), receipt.get("gid")) != (info.st_uid, info.st_gid) or
            receipt.get("mode") != "0700" or stat.S_IMODE(info.st_mode) != 0o700):
        raise Denied("parent_materialization_receipt")


def _prevalidate_retirement_destinations(request: dict[str, Any], module: Any) -> None:
    operational = json.loads(read_regular(Path(request["operationalState"]), 0o600))
    try:
        module.evidence_destination(Path(request["receiptRoot"]), operational)
    except Exception as error:
        raise Denied(f"retirement_destination:{error}") from error
    intent = json.loads(read_regular(Path(request["intent"]), 0o600))
    lifecycle = [Path(item["path"]) for item in intent.get("artifacts", [])
                 if Path(str(item.get("path", ""))).name == "generation-lifecycle.private.json"]
    if len(lifecycle) != 1:
        raise Denied("retirement_review_lifecycle")
    contract = lifecycle[0].parent / "generation-artifacts.private.json"
    policy_raw = read_regular(Path(request["rootPolicy"]))
    try:
        policy = module.validate_root_policy(policy_raw, request["rootPolicySha256"])
    except Exception as error:
        raise Denied(f"retirement_root_policy:{error}") from error
    try:
        module.canonical_review_destination(
            Path(request["reviewOutput"]), contract, lifecycle[0], policy)
    except Exception as error:
        raise Denied(f"retirement_review_destination:{error}") from error


def _prevalidate_execution_outputs(request: dict[str, Any]) -> None:
    tx = Path(request["transactionRoot"])
    prefix = ("post-terminal-retirement" if request["schemaVersion"] == 3 else
              "post-terminal-retirement-successor")
    destinations = [
        tx / f"{prefix}.stdout.private.txt", tx / f"{prefix}.stderr.private.txt",
        tx / f"{prefix}.exit.private.txt", Path(request["lockReleaseAttemptOutput"]),
        Path(request["resolutionReceiptOutput"]),
    ]
    if any(path.exists() or path.is_symlink() for path in destinations):
        raise Denied("retirement_execution_destination_exists")


def resolve_pre_effect_post_terminal_retirement(request: dict[str, Any], module: Any,
                                                fd: int, terminal_raw: bytes) -> None:
    history, predecessor_module = _validate_pre_effect_predecessor(request, terminal_raw)
    lock_authority = _post_terminal_lock_authority(request, fd)
    if history["lock"] != lock_authority:
        raise Denied("predecessor_lock_identity")
    resolution_raw = _authenticate_or_publish_pre_effect_resolution(
        request, history, predecessor_module)
    _materialize_pre_effect_parent(request, history, resolution_raw, lock_authority)
    isolated = (os.environ.get("RE7_ISOLATED_TEST_CURRENT_LOCK_IDS") == "1" and
                Path("/tmp") in Path(request["transactionRoot"]).parents)
    if (os.environ.get("RE7_TEST_FAIL_AFTER_PARENT_MATERIALIZATION") == "1" and isolated):
        raise Denied("isolated_failure_after_parent_materialization")
    resolve_post_terminal_retirement(request, module, fd, terminal_raw)


def _publish_post_terminal_resolution(request: dict[str, Any], module: Any,
                                      terminal_raw: bytes) -> None:
    receipt_raw = _validate_zero_action_receipt(request, module)
    attempt_raw, operation_lock, execution_raw = _durable_operation_authority(
        request, terminal_raw, require_execution=True)
    assert execution_raw is not None
    release_attempt = Path(request["lockReleaseAttemptOutput"])
    release_value = json.loads(read_regular(release_attempt, 0o600))
    if (release_value.get("state") != "POST_TERMINAL_RETIREMENT_LOCK_RELEASE_ATTEMPT" or
            release_value.get("terminalJournalSha256") != sha256(terminal_raw) or
            release_value.get("retirementReceiptSha256") != sha256(receipt_raw) or
            release_value.get("attemptSha256") != sha256(attempt_raw) or
            release_value.get("executionSha256") != sha256(execution_raw) or
            release_value.get("lock") != operation_lock):
        raise Denied("retirement_lock_release_attempt")
    lock = Path(request["lockPath"])
    if lock.exists() or lock.is_symlink():
        raise Denied("terminal_lock_present")
    receipt_value = json.loads(receipt_raw)
    resolution_raw = (json.dumps({
        "schemaVersion": 1, "state": "POST_TERMINAL_RETIREMENT_RESOLVED",
        "automaticRetry": False, "target": request["target"], "release": request["release"],
        "terminalJournalSha256": sha256(terminal_raw),
        "retirementReceiptSha256": sha256(receipt_raw),
        "retirementState": receipt_value["state"], "attemptedCommands": 0,
        "completedCommands": 0, "removedPaths": [], "lockReleased": True,
        "lockDevice": operation_lock["device"], "lockInode": operation_lock["inode"],
    }, sort_keys=True, separators=(",", ":")) + "\n").encode()
    exclusive_bytes(Path(request["resolutionReceiptOutput"]), resolution_raw)
    tx_fd = os.open(Path(request["transactionRoot"]), os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(tx_fd)
    finally:
        os.close(tx_fd)


def resolve_post_terminal_retirement(request: dict[str, Any], module: Any, fd: int,
                                     terminal_raw: bytes) -> None:
    validate_external_protocol(Path(request["lockPath"]), fd, {
        "RE7_DEPLOYMENT_LOCK_HELD": "1"
    })
    tx = Path(request["transactionRoot"])
    receipt = Path(request["receiptRoot"]) / "execution-receipt.private.json"
    lock_authority = _post_terminal_lock_authority(request, fd)
    attempt_raw = _authenticate_post_terminal_attempt(
        request, terminal_raw, lock_authority)
    _, durable_lock, execution_raw = _durable_operation_authority(
        request, terminal_raw, require_execution=False)
    if durable_lock != lock_authority:
        raise Denied("retirement_lock_attempt_identity")
    isolated = (os.environ.get("RE7_ISOLATED_TEST_CURRENT_LOCK_IDS") == "1" and
                Path("/tmp") in Path(request["transactionRoot"]).parents)
    if (execution_raw is None and
            os.environ.get("RE7_TEST_FAIL_AFTER_POST_TERMINAL_ATTEMPT") == "1" and isolated):
        raise Denied("isolated_failure_after_retirement_attempt")
    if not receipt.exists() and not receipt.is_symlink():
        if execution_raw is not None:
            raise Denied("retirement_execution_outcome_uncertain")
        # Validate every consumer-owned destination before publishing the
        # irrepeatable execution authority.  A missing evidence parent is an
        # administrative preparation denial, not an uncertain execution.
        _prevalidate_retirement_destinations(request, module)
        _prevalidate_execution_outputs(request)
        execution_raw = _canonical({
            "schemaVersion": 1, "state": "POST_TERMINAL_RETIREMENT_EXECUTION_STARTED",
            "automaticRetry": False, "target": request["target"], "release": request["release"],
            "intentSha256": request["intentSha256"], "attemptSha256": sha256(attempt_raw),
            "lock": lock_authority,
        })
        exclusive_bytes(Path(request["executionOutput"]), execution_raw)
        directory = os.open(tx, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
        if (os.environ.get("RE7_TEST_FAIL_AFTER_POST_TERMINAL_EXECUTION_AUTHORITY") == "1" and
                isolated):
            raise Denied("isolated_failure_after_retirement_execution_authority")
        completed = subprocess.run(
            _retirement_argv(request, fd), check=False, capture_output=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, pass_fds=(fd,))
        output_prefix = ("post-terminal-retirement" if request["schemaVersion"] == 3 else
                         "post-terminal-retirement-successor")
        exclusive_bytes(tx / f"{output_prefix}.stdout.private.txt", completed.stdout)
        exclusive_bytes(tx / f"{output_prefix}.stderr.private.txt", completed.stderr)
        exclusive_bytes(tx / f"{output_prefix}.exit.private.txt",
                        f"{completed.returncode}\n".encode())
        if completed.returncode != 0:
            raise Denied(f"retirement_exit:{completed.returncode}")
    receipt_raw = _validate_zero_action_receipt(request, module)
    attempt_raw, operation_lock, execution_raw = _durable_operation_authority(
        request, terminal_raw, require_execution=True)
    assert execution_raw is not None
    if operation_lock != lock_authority:
        raise Denied("retirement_lock_attempt_identity")
    if read_regular(Path(request["terminalJournal"]), 0o600) != terminal_raw:
        raise Denied("terminal_journal_rewritten")
    if (os.environ.get("RE7_TEST_FAIL_AFTER_POST_TERMINAL_RECEIPT") == "1" and isolated):
        raise Denied("isolated_failure_after_retirement_receipt")
    release_attempt = Path(request["lockReleaseAttemptOutput"])
    release_raw = (json.dumps({
        "schemaVersion": 1, "state": "POST_TERMINAL_RETIREMENT_LOCK_RELEASE_ATTEMPT",
        "automaticRetry": False, "target": request["target"], "release": request["release"],
        "terminalJournalSha256": sha256(terminal_raw),
        "retirementReceiptSha256": sha256(receipt_raw),
        "attemptSha256": sha256(attempt_raw), "executionSha256": sha256(execution_raw),
        "lock": lock_authority,
    }, sort_keys=True, separators=(",", ":")) + "\n").encode()
    if release_attempt.exists() or release_attempt.is_symlink():
        if read_regular(release_attempt, 0o600) != release_raw:
            raise Denied("retirement_lock_release_attempt")
    else:
        exclusive_bytes(release_attempt, release_raw)
    directory = os.open(tx, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    release_terminal_lock(Path(request["lockPath"]), fd)
    if (os.environ.get("RE7_TEST_FAIL_AFTER_POST_TERMINAL_LOCK_RELEASE") == "1" and isolated):
        raise Denied("isolated_failure_after_retirement_lock_release")
    _publish_post_terminal_resolution(request, module, terminal_raw)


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


def authenticate_fixed_current_execution_attempt(
        request: dict[str, Any], request_sha: str, authorization_sha: str, fd: int) -> None:
    """Reopen the existing protocol's durable attempt with the inherited lock."""
    request = dict(request, _requestSha256=request_sha,
                   _resolutionAuthorizationSha256=authorization_sha)
    terminal = read_regular(Path(request["terminalJournal"]), 0o600)
    if sha256(terminal) != request["terminalJournalSha256"]:
        raise Denied("terminal_journal_sha256")
    _, recorded, _ = _durable_operation_authority(request, terminal, require_execution=True)
    if _post_terminal_lock_authority(request, fd) != recorded:
        raise Denied("retirement_lock_attempt_identity")


def run_fixed_current_post_terminal(request: dict[str, Any], args: argparse.Namespace) -> None:
    try:
        module = _load_retirement_module(request, args)
        module.authenticate_fixed_current_post_terminal(request)
    except (KeyError, TypeError, ValueError, RuntimeError) as error:
        raise Denied(f"fixed_current_post_terminal:{error}") from error
    request.update(_requestPath=str(args.request), _requestSha256=args.request_sha256,
                   _resolutionAuthorization=str(args.resolution_authorization),
                   _resolutionAuthorizationSha256=args.resolution_authorization_sha256)
    tx_fd, _ = _open_authenticated_transaction(Path(request["transactionRoot"]))
    os.close(tx_fd)
    terminal_raw = read_regular(Path(request["terminalJournal"]), 0o600)
    if sha256(terminal_raw) != request["terminalJournalSha256"]:
        raise Denied("terminal_journal_sha256")
    lock = Path(request["lockPath"])
    if _post_terminal_lock_ids(request) != (os.geteuid(), os.getegid()):
        raise Denied("retirement_lock_operator_identity")
    attempt = Path(request["attemptOutput"])
    execution = Path(request["executionOutput"])
    receipt = Path(request["receiptRoot"]) / "execution-receipt.private.json"
    if os.path.lexists(request["resolutionReceiptOutput"]):
        raise Denied("retirement_resolution_already_completed")
    if os.path.lexists(request["lockReleaseAttemptOutput"]) and not os.path.lexists(lock):
        _publish_post_terminal_resolution(request, module, terminal_raw)
        return
    if os.path.lexists(execution) and not os.path.lexists(receipt):
        raise Denied("retirement_execution_outcome_uncertain")
    initial = not os.path.lexists(attempt)
    if initial:
        if os.path.lexists(lock) or os.path.lexists(execution) or os.path.lexists(receipt):
            raise Denied("retirement_initial_state_not_empty")
        _prevalidate_retirement_destinations(request, module)
        _prevalidate_execution_outputs(request)
    elif not os.path.lexists(lock):
        raise Denied("retirement_continuation_lock_missing")
    try:
        acquired = module.acquire_or_authenticate_lock(
            lock, None, request["intentSha256"], require_exclusive_creation=initial)
    except Exception as error:
        raise Denied(f"retirement_lock:{error}") from error
    fd = _normalize_fd9(acquired)
    try:
        resolve_post_terminal_retirement(request, module, fd, terminal_raw)
    finally:
        os.close(fd)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--request-sha256", required=True)
    parser.add_argument("--resolution-authorization", type=Path)
    parser.add_argument("--resolution-authorization-sha256")
    args = parser.parse_args()
    fd = -1
    try:
        request = load_request(args.request, args.request_sha256)
        if request["schemaVersion"] == 5:
            run_fixed_current_post_terminal(request, args)
            print("FIXED_CURRENT_POST_TERMINAL_RETIREMENT_PASS")
            return 0
        if args.resolution_authorization is not None or args.resolution_authorization_sha256 is not None:
            raise Denied("unexpected_resolution_authorization")
        # Internal-only binding: schema 4 resolves a consumed predecessor and
        # durably binds that resolution to the exact successor request bytes.
        if request["schemaVersion"] == 4:
            request["_requestSha256"] = args.request_sha256
        if request["action"] in {"resolve_post_terminal_retirement",
                                 "resolve_pre_effect_post_terminal_retirement"}:
            module, terminal_raw = _validate_post_terminal_request(request)
            attempt = Path(request["attemptOutput"])
            execution = Path(request["executionOutput"])
            receipt = Path(request["receiptRoot"]) / "execution-receipt.private.json"
            release_attempt = Path(request["lockReleaseAttemptOutput"])
            lock_path = Path(request["lockPath"])
            if ((release_attempt.exists() or release_attempt.is_symlink()) and
                    not lock_path.exists() and not lock_path.is_symlink()):
                if request["schemaVersion"] == 4:
                    history, predecessor_module = _validate_pre_effect_predecessor(
                        request, terminal_raw)
                    resolution_raw = _authenticate_or_publish_pre_effect_resolution(
                        request, history, predecessor_module)
                    _materialize_pre_effect_parent(
                        request, history, resolution_raw, history["lock"],
                        allow_materialization=False)
                _publish_post_terminal_resolution(request, module, terminal_raw)
                print("FRONTEND_POST_TERMINAL_RETIREMENT_PASS")
                return 0
            if request["schemaVersion"] == 4:
                if not lock_path.exists() and not lock_path.is_symlink():
                    raise Denied("predecessor_lock_missing")
                if ((execution.exists() or execution.is_symlink()) and
                        not receipt.exists() and not receipt.is_symlink()):
                    raise Denied("retirement_execution_outcome_uncertain")
            elif not attempt.exists() and not attempt.is_symlink():
                if lock_path.exists() or lock_path.is_symlink():
                    raise Denied("retirement_foreign_lock_without_attempt")
                if (execution.exists() or execution.is_symlink() or
                        receipt.exists() or receipt.is_symlink()):
                    raise Denied("retirement_initial_state_not_empty")
            elif (request["schemaVersion"] == 3 and
                  (execution.exists() or execution.is_symlink()) and
                  not receipt.exists() and not receipt.is_symlink()):
                raise Denied("retirement_execution_outcome_uncertain")
            elif not lock_path.exists() and not lock_path.is_symlink():
                raise Denied("retirement_continuation_lock_missing")
            try:
                acquired = module.acquire_or_authenticate_lock(
                    lock_path, None, request["intentSha256"])
            except Exception as error:
                raise Denied(f"retirement_lock:{error}") from error
            fd = _normalize_fd9(acquired)
            if request["schemaVersion"] == 4:
                resolve_pre_effect_post_terminal_retirement(
                    request, module, fd, terminal_raw)
            else:
                resolve_post_terminal_retirement(request, module, fd, terminal_raw)
            print("FRONTEND_POST_TERMINAL_RETIREMENT_PASS")
        else:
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
