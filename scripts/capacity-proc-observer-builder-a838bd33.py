#!/usr/bin/env python3
"""Root-only, read-only /proc observer for canonical capacity recovery.

The program accepts one closed JSON request on stdin and emits one canonical JSON
observation on stdout.  It has no deletion, subprocess, import-from-request or
output-file capability outside the existing VPS preservation mode. Installation
is fixed to ROOT_HELPER_PATH. The builder command accepts either a direct root
session or the one closed authenticated-sudo command pinned below.
"""

from __future__ import annotations

import errno
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import signal
import stat
import sys
import time
from typing import Any


ROOT_HELPER_PATH = Path("/usr/local/libexec/re7online/capacity-proc-observer.py")
INSTALL_ANCESTORS = (
    Path("/usr"), Path("/usr/local"), Path("/usr/local/libexec"),
    Path("/usr/local/libexec/re7online"),
)
MAX_REQUEST_BYTES = 64 * 1024
MAX_RESPONSE_BYTES = 4 * 1024 * 1024
MAX_CANDIDATES = 16
MAX_PROCESSES = 32768
MAX_FDS_PER_PROCESS = 131072
MAX_MAPS_BYTES = 64 * 1024 * 1024
MAX_REFERENCES = 16384
MAX_FAILURE_DETAILS = 256
MAX_SECONDS = 12
SHA256_LENGTH = 64
NPM_CACHE = "/home/deploy/.npm/_cacache"
LEGACY_EMPTY_TRANSACTION = (
    "/opt/re7online/backups/converta-persistent/deploy-transactions/"
    "immutable-36b94c6d-vps-20261107T165118Z-api-frontend-b58ed195-v3-once")
LEGACY_EMPTY_TRANSACTION_ATTESTATION = Path(
    "/opt/re7online/backups/converta-persistent/preparations/"
    "p00-36b94c6d-b58ed195-v3-empty-transaction-preservation-v1/"
    "privileged-emission-attestation.private.json")
BUILD_OUTPUT_ROOT = Path("/opt/re7online/build-output")
RUNTIME_NAMES = {"api-runtime", "frontend-runtime"}
PREPARATIONS_ROOT = Path("/opt/re7online/backups/converta-persistent/preparations")
PREPARATION_ARCHIVE_NAMES = {
    "api-frontend-return.private.tar.gz", "worker-return.private.tar.gz",
}
PREPARATION_WINDOW_ARCHIVE_NAMES = {"worker-minimal-b9-v3.tar.gz"}
MANIFEST_DISPOSITION_PATHS = {
    "/opt/re7online/backups/converta-persistent/preparations/incident-6683-v4-reactive-afbb7455-20261006T010000Z/window/worker-reactive-afbb7455.tar.gz",
    "/opt/re7online/backups/converta-persistent/preparations/frontend-9f4cbe0f-20261007T012803Z/frontend-9f4cbe0f-v2.tar.gz",
    "/opt/re7online/backups/converta-persistent/preparations/frontend-fa60-css-supervision-20261007T224500Z/frontend-fa60-css-corrected.tar.gz",
    "/opt/re7online/backups/converta-persistent/preparations/incident-6683-v4-reactive-afbb7455-20261006T010000Z/window/worker-package-audit",
}
DEPLOY_CONTROL_DERIVED_PATHS = {
    "/opt/re7online/deploy-control/ef7db111-prep/node_modules",
    "/opt/re7online/deploy-control/ef7db111-prep/apps/whatsapp-agent/node_modules",
    "/opt/re7online/deploy-control/ef7db111-prep/.next",
    "/opt/re7online/deploy-control/ef7db111-prep/apps/whatsapp-agent/dist",
}
CRM_INACTIVE_STAGING_PATHS = {
    "/opt/re7online/releases/crm-csv-front-ea3d2788-20261016",
    "/opt/re7online/releases/crm-csv-front-return-d41ddd64-20261016",
}
PF_KTHREAD = 0x00200000
BUILDER_ROOT = Path("/tmp/re7-external-builder-a838bd33-v2")
BUILDER_RELEASE = "immutable-a838bd33-external-20261110T130618Z"
BUILDER_TARGET = "a838bd33ea00ea49be52d61e025a36320a4154c1"
BUILDER_DEVICE = 66306
BUILDER_OUTPUT = BUILDER_ROOT / "build-output"
BUILDER_PRODUCER = BUILDER_OUTPUT / f"{BUILDER_RELEASE}-producer"
BUILDER_RUNTIME_ROOT = BUILDER_PRODUCER / BUILDER_RELEASE
BUILDER_DIRECTORIES = (BUILDER_ROOT, BUILDER_OUTPUT, BUILDER_PRODUCER, BUILDER_RUNTIME_ROOT,
                       *(BUILDER_RUNTIME_ROOT / name for name in sorted(RUNTIME_NAMES)))
BUILDER_LOCKS = (BUILDER_ROOT / ".deployment-window.lock",
                 BUILDER_OUTPUT / ".generation-build.lock")
BUILDER_DIGESTS = {
    "contractSha256": "5e91a5d9c95b0845cc48a75e8a8f1473722c13901d1f058805f5fd70cb9faa8a",
    "packageSha256": "99b8ef1d6e056cc6846d6c85731bc41c53dfe251657ead62a12305d5b65ffacb",
    "manifestSha256": "389a1c9ead3fabab8e28b035cc0741bb090835fdb930aec6cf90b9a2afd477c3",
    "indexSha256": "490f96946172d0248647bba16fd51248fca13098a85b156b28aecc4843980af2",
}
BUILDER_SUDO_COMMAND = (
    "/usr/bin/python3 -I -B -E -s "
    "/usr/local/libexec/re7online/capacity-proc-observer.py "
    "collect-builder-a838bd33"
)
DISPOSABLE_GENERATION = "immutable-fa10f4f5-external-20261112T233820Z"
DISPOSABLE_TARGET = "fa10f4f59c9a05328e536dd25a1668c3ba25939e"
DISPOSABLE_ROOT = Path("/tmp/re7-disposable-builder-e1-fa10f4f5-20261112T233820Z")
DISPOSABLE_CUSTODY = Path(
    "/home/deifson-oliveira/DEIFSON/re7-disposable-builder-custody/"
    "immutable-fa10f4f5-external-20261112T233820Z")
DISPOSABLE_CONTRACT_SHA256 = "ababa172ff6a11bc1702b084ddf7668819e82db48690a4970ef479788799a0b2"
DISPOSABLE_LIFECYCLE_SHA256 = "b17053bf86407bce39870018e6eeaac967ce9e6b6f86af8f4da672c861b0c03a"
DISPOSABLE_LOCKS = (
    DISPOSABLE_CUSTODY / "disposable-builder.lifecycle.lock",
    DISPOSABLE_CUSTODY / "disposable-builder.writer.lock",
)
DISPOSABLE_SUDO_COMMAND = (
    "/usr/bin/python3 -I -B -E -s "
    "/usr/local/libexec/re7online/capacity-proc-observer.py "
    "collect-disposable-builder-fa10f4f5"
)
DURABLE_DISPOSABLE_COMMAND = "collect-disposable-builder-durable-v1"
DURABLE_DISPOSABLE_SUDO_COMMAND = (
    "/usr/bin/python3 -I -B -E -s "
    "/usr/local/libexec/re7online/capacity-proc-observer.py "
    + DURABLE_DISPOSABLE_COMMAND
)
DURABLE_ROOT_POLICY_SHA256 = "405d613026ce4b65c665f6bd9bdc07d14abc562489460d0417a96878307f4f8c"
DURABLE_ROOT_CLASS = "DURABLE_LOCAL_EXPLICIT_LIFECYCLE_RETIREMENT"
DURABLE_RETENTION = "PRESERVE_ACROSS_BOOT_UNTIL_EXPLICIT_LIFECYCLE_RETIREMENT"
DURABLE_ALLOWED_PREFIXES = {
    Path("/home"), Path("/opt/re7online/builders"), Path("/srv/re7online/builders"),
}
DURABLE_CONTRACT_KEYS = {
    "schemaVersion", "generationId", "targetCommit", "repository",
    "disposableRoot", "custodyRoot", "ownerUid", "groupGid", "rootMode",
    "budget", "roots", "worktreePath", "locks", "protectedPaths",
}
DURABLE_CONTRACT_V2_KEYS = DURABLE_CONTRACT_KEYS | {"admissionRequired", "releaseId"}
DURABLE_ROOT_KEYS = {
    "worktrees", "outputs", "releases", "staging", "cache", "temporary", "auxiliary",
}
AUTHORITY_CONTINUATION_KIND = "DISPOSABLE_BUILDER_AUTHORITY_CONTINUATION_V1"
CAPACITY_AUTHORITY_CONTINUATION_KIND = (
    "DISPOSABLE_BUILDER_CAPACITY_AUTHORITY_CONTINUATION_V1")
AUTHORITY_RECORD_KEYS = {"path", "sha256", "device", "inode", "uid", "gid", "mode", "size"}


class Refused(RuntimeError):
    pass


def refuse(predicate: str) -> None:
    raise Refused(predicate)


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def identity(info: os.stat_result) -> dict[str, Any]:
    return {
        "device": info.st_dev, "inode": info.st_ino, "uid": info.st_uid,
        "gid": info.st_gid, "mode": f"0{stat.S_IMODE(info.st_mode):03o}",
        "type": ("directory" if stat.S_ISDIR(info.st_mode) else
                 "regular" if stat.S_ISREG(info.st_mode) else "other"),
        "size": info.st_size, "mtimeNs": info.st_mtime_ns,
        "ctimeNs": info.st_ctime_ns,
    }


def authority_file(value: Any, custody: Path, predicate: str,
                   *, expected_path: Path | None = None) -> bytes:
    if (not isinstance(value, dict) or set(value) != AUTHORITY_RECORD_KEYS or
            value.get("mode") != "0600"):
        refuse(predicate)
    path = _closed_absolute_path(value.get("path"), predicate)
    if ((expected_path is None and path.parent != custody) or
            (expected_path is not None and path != expected_path) or
            custody != path and custody not in path.parents or
            not isinstance(value.get("sha256"), str)):
        refuse(predicate)
    try:
        before = path.lstat()
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
        try:
            opened = os.fstat(descriptor); chunks: list[bytes] = []
            while chunk := os.read(descriptor, 1024 * 1024):
                chunks.append(chunk)
            after = os.fstat(descriptor)
        finally:
            os.close(descriptor)
        current = path.lstat()
    except OSError:
        refuse(predicate)
    raw = b"".join(chunks)
    projection = lambda item: (item.st_dev, item.st_ino, item.st_uid, item.st_gid,
                               item.st_mode, item.st_size, item.st_mtime_ns, item.st_ctime_ns)
    expected = (value["device"], value["inode"], value["uid"], value["gid"],
                stat.S_IFREG | 0o600, value["size"])
    if (len({projection(item) for item in (before, opened, after, current)}) != 1 or
            path.is_symlink() or not stat.S_ISREG(current.st_mode) or
            (current.st_dev, current.st_ino, current.st_uid, current.st_gid,
             current.st_mode, current.st_size) != expected or digest(raw) != value["sha256"]):
        refuse(predicate)
    return raw


def versioned_custody_authority_path(value: Any, custody: Path, prefix: str,
                                     filename: str, predicate: str) -> Path:
    """Authenticate an explicitly selected custody namespace without discovery."""
    path = _closed_absolute_path(value, predicate)
    match = re.fullmatch(rf"{re.escape(prefix)}(?:-v([1-9][0-9]*))?", path.parent.name)
    if (path.name != filename or path.parent.parent != custody or match is None):
        refuse(predicate)
    try:
        custody_info = custody.lstat()
        parent_info = path.parent.lstat()
    except OSError:
        refuse(predicate)
    if (custody.is_symlink() or path.parent.is_symlink() or
            not stat.S_ISDIR(custody_info.st_mode) or
            not stat.S_ISDIR(parent_info.st_mode) or
            stat.S_IMODE(custody_info.st_mode) != 0o700 or
            stat.S_IMODE(parent_info.st_mode) != 0o700):
        refuse(predicate)
    return path


def versioned_contract_path(value: Any, custody: Path, predicate: str) -> Path:
    path = _closed_absolute_path(value, predicate)
    if (path.parent != custody or
            re.fullmatch(r"disposable-builder\.contract(?:\.v[1-9][0-9]*)?\.private\.json",
                         path.name) is None):
        refuse(predicate)
    return path


def durable_v2_admission(value: Any, contract: dict[str, Any], contract_raw: bytes,
                         lifecycle: dict[str, Any], custody: Path
                         ) -> tuple[dict[str, str], dict[str, Any], bytes, Path, Path]:
    """Authenticate the admission authorities that created one canonical V2 contract."""
    if not isinstance(value, dict) or set(value) != {"report", "capacityContract"}:
        refuse("DURABLE_DISPOSABLE_ADMISSION")
    report_value = value.get("report") if isinstance(value, dict) else None
    report_path = versioned_custody_authority_path(
        report_value.get("path") if isinstance(report_value, dict) else None,
        custody, "admission", "admission-report.private.json",
        "DURABLE_DISPOSABLE_ADMISSION_REPORT")
    capacity_path = custody / "capacity-contract.private.json"
    report_raw = authority_file(value.get("report"), custody,
                                "DURABLE_DISPOSABLE_ADMISSION_REPORT",
                                expected_path=report_path)
    capacity_raw = authority_file(value.get("capacityContract"), custody,
                                  "DURABLE_DISPOSABLE_ADMISSION_CAPACITY",
                                  expected_path=capacity_path)
    try:
        report = json.loads(report_raw)
        capacity = json.loads(capacity_raw)
    except json.JSONDecodeError:
        refuse("DURABLE_DISPOSABLE_ADMISSION")
    report_sha = digest(report_raw); capacity_sha = digest(capacity_raw)
    lifecycle_admission = lifecycle.get("admission")
    contract_binding = report.get("builderContract")
    contract_path = versioned_contract_path(
        contract_binding.get("path") if isinstance(contract_binding, dict) else None,
        custody, "DURABLE_DISPOSABLE_ADMISSION_CONTRACT")
    if (canonical(report) != report_raw or
            report.get("schemaVersion") != 1 or
            report.get("result") != "P00_AGGREGATE_ADMISSION_PASS" or
            report.get("generationId") != contract["generationId"] or
            report.get("releaseId") != contract["releaseId"] or
            report.get("targetCommit") != contract["targetCommit"] or
            report.get("builderContract") != {
                "path": str(contract_path),
                "sha256": digest(contract_raw)} or
            report.get("capacityContract") != {
                "path": str(capacity_path), "sha256": capacity_sha} or
            capacity.get("schemaVersion") != 1 or
            capacity.get("targetCommit") != contract["targetCommit"] or
            capacity.get("releaseId") != contract["releaseId"] or
            capacity.get("filesystemPath") != contract["disposableRoot"]):
        refuse("DURABLE_DISPOSABLE_ADMISSION_BINDING")
    expected = {"reportSha256": report_sha, "capacityContractSha256": capacity_sha}
    # Exported V2 lifecycles produced before V4 lost this projection while
    # retaining the immutable physical authorities. New exports must preserve it.
    if lifecycle_admission is not None and lifecycle_admission != expected:
        refuse("DURABLE_DISPOSABLE_ADMISSION_LIFECYCLE")
    if lifecycle_admission is None and not (
            report_path == custody / "admission/admission-report.private.json" and
            lifecycle.get("state") == "EXPORTED" and
            lifecycle.get("event") == "AUTHORITY_EXPORTED"):
        refuse("DURABLE_DISPOSABLE_ADMISSION_LIFECYCLE")
    return expected, capacity, capacity_raw, report_path, contract_path


def process_stat(proc: Path) -> tuple[str, int, int]:
    raw = (proc / "stat").read_text(errors="strict")
    closing = raw.rfind(") ")
    if closing < 0:
        refuse("PROCESS_STAT_SCHEMA")
    fields = raw[closing + 2:].split()
    if len(fields) <= 19:
        refuse("PROCESS_STAT_SCHEMA")
    try:
        return fields[0], int(fields[6]), int(fields[19])
    except ValueError:
        refuse("PROCESS_STAT_SCHEMA")


def start_ticks(proc: Path) -> int:
    return process_stat(proc)[2]


def status_uids(proc: Path) -> tuple[int, int, int, int]:
    for line in (proc / "status").read_text(errors="strict").splitlines():
        if line.startswith("Uid:"):
            fields = line.split()[1:]
            if len(fields) == 4:
                try:
                    return tuple(int(item) for item in fields)  # type: ignore[return-value]
                except ValueError:
                    break
    refuse("PROCESS_UID_SCHEMA")


def process_exists(proc: Path) -> bool:
    try:
        proc.stat()
        return True
    except FileNotFoundError:
        return False
    except OSError:
        return True


def normalized_path(value: Any) -> str:
    if not isinstance(value, str) or not value.startswith("/") or "\x00" in value:
        refuse("CANDIDATE_PATH")
    path = os.path.normpath(value)
    if path != value or ".." in Path(value).parts or any(ord(char) < 32 for char in value):
        refuse("CANDIDATE_PATH")
    return value


def canonical_candidate(value: Any) -> str:
    candidate = normalized_path(value)
    if candidate == NPM_CACHE:
        return candidate
    if candidate == LEGACY_EMPTY_TRANSACTION:
        return candidate
    if candidate in MANIFEST_DISPOSITION_PATHS:
        return candidate
    if candidate in DEPLOY_CONTROL_DERIVED_PATHS:
        return candidate
    if candidate in CRM_INACTIVE_STAGING_PATHS:
        return candidate
    path = Path(candidate)
    try:
        preparation_relative = path.relative_to(PREPARATIONS_ROOT)
    except ValueError:
        preparation_relative = None
    if (preparation_relative is not None and len(preparation_relative.parts) == 2 and
            preparation_relative.parts[0] not in {"", ".", ".."} and
            preparation_relative.parts[1] in PREPARATION_ARCHIVE_NAMES):
        return candidate
    if (preparation_relative is not None and len(preparation_relative.parts) == 3 and
            preparation_relative.parts[0] not in {"", ".", ".."} and
            preparation_relative.parts[1] == "window" and
            preparation_relative.parts[2] in PREPARATION_WINDOW_ARCHIVE_NAMES):
        return candidate
    try:
        relative = path.relative_to(BUILD_OUTPUT_ROOT)
    except ValueError:
        refuse("CANDIDATE_SCOPE")
    parts = relative.parts
    if (len(parts) != 3 or parts[2] not in RUNTIME_NAMES or
            not parts[0].startswith("immutable-") or not parts[0].endswith("-producer") or
            parts[1] != parts[0][:-len("-producer")]):
        refuse("CANDIDATE_SCOPE")
    return candidate


def references_candidate(candidate: str, target: str) -> bool:
    if target.endswith(" (deleted)"):
        target = target[:-10]
    if not target.startswith("/"):
        return False
    try:
        return os.path.commonpath((candidate, os.path.normpath(target))) == candidate
    except ValueError:
        return False


def active_writer(arguments: list[str]) -> bool:
    if not arguments:
        return False
    executable = Path(arguments[0]).name
    command = " ".join(arguments)
    return (executable in {"npm", "npx"} or
            any(Path(argument).name == "npm-cli.js" for argument in arguments[1:]) or
            "next build" in command or
            ("converta-release.py" in command and " build" in command))


def validate_request(raw: bytes) -> dict[str, Any]:
    if len(raw) > MAX_REQUEST_BYTES:
        refuse("REQUEST_VOLUME")
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        refuse("REQUEST_JSON")
    required = {"schemaVersion", "kind", "phase", "nonce", "deployUid",
                "candidatePaths", "consumer"}
    if isinstance(value, dict) and value.get("phase") == "preserve":
        required.add("preservationRequestSha256")
    if (not isinstance(value, dict) or set(value) != required or
            value.get("schemaVersion") != 1 or
            value.get("kind") != "CAPACITY_PROC_OBSERVATION_REQUEST" or
            value.get("phase") not in {"audit", "prepare", "execute", "preserve"}):
        refuse("REQUEST_SCHEMA")
    if (value["phase"] == "preserve" and
            (not isinstance(value.get("preservationRequestSha256"), str) or
             len(value["preservationRequestSha256"]) != SHA256_LENGTH or
             any(char not in "0123456789abcdef"
                 for char in value["preservationRequestSha256"]))):
        refuse("PRESERVATION_REQUEST_SHA256")
    nonce = value.get("nonce")
    if (not isinstance(nonce, str) or len(nonce) != SHA256_LENGTH or
            any(char not in "0123456789abcdef" for char in nonce)):
        refuse("REQUEST_NONCE")
    if not isinstance(value.get("deployUid"), int) or value["deployUid"] < 0:
        refuse("REQUEST_DEPLOY_UID")
    candidates = value.get("candidatePaths")
    if not isinstance(candidates, list) or not candidates or len(candidates) > MAX_CANDIDATES:
        refuse("REQUEST_CANDIDATES")
    normalized = [canonical_candidate(item) for item in candidates]
    if normalized != sorted(set(normalized)):
        refuse("REQUEST_CANDIDATES_ORDER")
    consumer = value.get("consumer")
    if (not isinstance(consumer, dict) or set(consumer) != {"pid", "startTicks"} or
            not isinstance(consumer.get("pid"), int) or consumer["pid"] <= 1 or
            not isinstance(consumer.get("startTicks"), int) or consumer["startTicks"] <= 0):
        refuse("REQUEST_CONSUMER")
    if canonical(value) != raw:
        refuse("REQUEST_NOT_CANONICAL")
    return value


def add_failure(failures: list[dict[str, Any]], truncated: list[int], *, pid: int,
                ticks: int | None, uids: tuple[int, int, int, int] | None,
                operation: str, predicate: str, error: BaseException | None = None) -> None:
    if len(failures) >= MAX_FAILURE_DETAILS:
        truncated[0] += 1
        return
    code = error.errno if isinstance(error, OSError) else None
    failures.append({
        "pid": pid, "startTicks": ticks,
        "uids": ({"real": uids[0], "effective": uids[1],
                  "saved": uids[2], "fs": uids[3]} if uids is not None else None),
        "operation": operation, "predicate": predicate, "errno": code,
        "errnoName": errno.errorcode.get(code) if code is not None else None,
    })


def scan_proc(candidate_paths: list[str], deploy_uid: int,
              proc_root: Path = Path("/proc")) -> dict[str, Any]:
    references: list[dict[str, Any]] = []
    writers: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    truncated = [0]
    reference_keys: set[tuple[Any, ...]] = set()
    complete = True
    summary = {
        "processesObserved": 0, "emptyCmdlineProcesses": 0,
        "emptyCmdlineProcessesInspected": 0, "kernelThreadsIgnored": 0,
        "vanishedProcesses": 0, "transientFdClosures": 0,
        "identityChanges": 0, "referenceReadFailures": 0,
    }
    processes = sorted((item for item in proc_root.iterdir() if item.name.isdigit()),
                       key=lambda item: int(item.name))
    if len(processes) > MAX_PROCESSES:
        refuse("PROCESS_VOLUME_LIMIT")

    def fail(pid: int, ticks: int | None, uids: tuple[int, int, int, int] | None,
             operation: str, predicate: str, error: BaseException | None = None) -> None:
        nonlocal complete
        complete = False
        summary["referenceReadFailures"] += 1
        add_failure(failures, truncated, pid=pid, ticks=ticks, uids=uids,
                    operation=operation, predicate=predicate, error=error)

    def classify_missing_process(pid: int, proc: Path, ticks: int | None,
                                 uids: tuple[int, int, int, int] | None,
                                 operation: str, error: FileNotFoundError) -> bool:
        """Return true only when absence of the PID directory is proven."""
        if process_exists(proc):
            fail(pid, ticks, uids, operation, "PROCESS_IDENTITY_UNREADABLE", error)
            return False
        summary["vanishedProcesses"] += 1
        return True

    def add_reference(pid: int, ticks: int, uids: tuple[int, int, int, int],
                      source: str, target: str) -> None:
        if target.endswith(" (deleted)"):
            target = target[:-10]
        for candidate in candidate_paths:
            if references_candidate(candidate, target):
                key = (candidate, pid, ticks, source, target)
                if key in reference_keys:
                    continue
                if len(references) >= MAX_REFERENCES:
                    refuse("REFERENCE_VOLUME_LIMIT")
                reference_keys.add(key)
                references.append({
                    "candidatePath": candidate, "pid": pid, "startTicks": ticks,
                    "uids": {"real": uids[0], "effective": uids[1],
                             "saved": uids[2], "fs": uids[3]},
                    "source": source, "target": target,
                })

    for proc in processes:
        pid = int(proc.name)
        if pid == os.getpid():
            continue
        ticks: int | None = None
        uid_values: tuple[int, int, int, int] | None = None
        local_references: list[tuple[str, str]] = []
        local_writer: dict[str, Any] | None = None
        try:
            _state, flags, ticks = process_stat(proc)
            uid_values = status_uids(proc)
            command_raw = (proc / "cmdline").read_bytes()
        except FileNotFoundError as exc:
            classify_missing_process(pid, proc, ticks, uid_values,
                                     "identity:initial", exc)
            continue
        except (OSError, Refused) as exc:
            if process_exists(proc):
                fail(pid, ticks, uid_values, "identity", "PROCESS_IDENTITY_UNREADABLE", exc)
            else:
                summary["vanishedProcesses"] += 1
            continue
        arguments = [item.decode(errors="replace") for item in command_raw.split(b"\0") if item]
        if not arguments:
            try:
                _after_state, after_flags, after = process_stat(proc)
                after_uids = status_uids(proc)
            except FileNotFoundError as exc:
                classify_missing_process(pid, proc, ticks, uid_values,
                                         "identity:empty-cmdline-revalidation", exc)
                continue
            if after != ticks or after_flags != flags or after_uids != uid_values:
                summary["identityChanges"] += 1
                fail(pid, ticks, uid_values, "identity:after", "PROCESS_IDENTITY_CHANGED")
                continue
            summary["emptyCmdlineProcesses"] += 1
            if flags & PF_KTHREAD:
                if uid_values != (0, 0, 0, 0):
                    fail(pid, ticks, uid_values, "classify:kthread", "KERNEL_THREAD_IDENTITY_INVALID")
                else:
                    summary["kernelThreadsIgnored"] += 1
                continue
            summary["emptyCmdlineProcessesInspected"] += 1
        for argument in arguments:
            possible = argument.split("=", 1)[-1]
            if possible.startswith("/"):
                local_references.append(("cmdline", possible))
        if active_writer(arguments):
            local_writer = {
                "pid": pid, "startTicks": ticks, "uid": uid_values[1],
                "commandSha256": digest(command_raw),
            }
        stable = True
        for leaf in ("cwd", "root", "exe"):
            try:
                local_references.append((leaf, os.readlink(proc / leaf)))
            except FileNotFoundError as exc:
                if process_exists(proc):
                    stable = False; fail(pid, ticks, uid_values, f"readlink:{leaf}",
                                         "PROCESS_REFERENCE_UNREADABLE", exc)
                else:
                    summary["vanishedProcesses"] += 1; stable = False
            except OSError as exc:
                stable = False; fail(pid, ticks, uid_values, f"readlink:{leaf}",
                                     "PROCESS_REFERENCE_UNREADABLE", exc)
        try:
            fd_entries = list((proc / "fd").iterdir())
            if len(fd_entries) > MAX_FDS_PER_PROCESS:
                stable = False; fail(pid, ticks, uid_values, "listdir:fd",
                                     "PROCESS_FD_VOLUME_LIMIT")
                fd_entries = []
        except FileNotFoundError:
            fd_entries = []
            if process_exists(proc):
                stable = False; fail(pid, ticks, uid_values, "listdir:fd",
                                     "PROCESS_REFERENCE_UNREADABLE")
            else:
                summary["vanishedProcesses"] += 1; stable = False
        except OSError as exc:
            fd_entries = []; stable = False
            fail(pid, ticks, uid_values, "listdir:fd", "PROCESS_REFERENCE_UNREADABLE", exc)
        for descriptor in fd_entries:
            try:
                local_references.append((f"fd/{descriptor.name}", os.readlink(descriptor)))
            except FileNotFoundError:
                summary["transientFdClosures"] += 1
            except OSError as exc:
                stable = False
                fail(pid, ticks, uid_values, f"readlink:fd/{descriptor.name}",
                     "PROCESS_REFERENCE_UNREADABLE", exc)
        try:
            maps_raw = (proc / "maps").read_bytes()
            if len(maps_raw) > MAX_MAPS_BYTES:
                stable = False
                fail(pid, ticks, uid_values, "read:maps", "PROCESS_MAPS_VOLUME_LIMIT")
            else:
                for line in maps_raw.decode(errors="replace").splitlines():
                    fields = line.split(None, 5)
                    if len(fields) == 6 and fields[5].startswith("/"):
                        local_references.append(("maps", fields[5]))
        except FileNotFoundError:
            if process_exists(proc):
                stable = False; fail(pid, ticks, uid_values, "read:maps",
                                     "PROCESS_REFERENCE_UNREADABLE")
            else:
                summary["vanishedProcesses"] += 1; stable = False
        except OSError as exc:
            stable = False
            fail(pid, ticks, uid_values, "read:maps", "PROCESS_REFERENCE_UNREADABLE", exc)
        try:
            _after_state, after_flags, after_ticks = process_stat(proc)
            after_uids = status_uids(proc)
        except FileNotFoundError as exc:
            classify_missing_process(pid, proc, ticks, uid_values,
                                     "identity:final-revalidation", exc)
            continue
        except (OSError, Refused) as exc:
            fail(pid, ticks, uid_values, "identity:after", "PROCESS_IDENTITY_UNREADABLE", exc)
            continue
        if (after_ticks != ticks or after_flags != flags or
                after_uids != uid_values):
            summary["identityChanges"] += 1
            fail(pid, ticks, uid_values, "identity:after", "PROCESS_IDENTITY_CHANGED")
            continue
        summary["processesObserved"] += 1
        if stable:
            for source, target in local_references:
                add_reference(pid, ticks, uid_values, source, target)
            if local_writer is not None:
                writers.append(local_writer)
    return {
        "complete": complete, "references": references, "activeWriters": writers,
        "failures": failures, "failureDetailsTruncated": truncated[0],
        "summary": summary,
    }


def stable_root_file(path: Path) -> tuple[bytes, dict[str, Any]]:
    before = path.lstat()
    if (path.is_symlink() or not stat.S_ISREG(before.st_mode) or before.st_uid != 0 or
            before.st_gid != 0 or stat.S_IMODE(before.st_mode) != 0o500):
        refuse("HELPER_IDENTITY")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        opened = os.fstat(fd)
        blocks: list[bytes] = []
        while block := os.read(fd, 1024 * 1024):
            blocks.append(block)
        after = os.fstat(fd)
    finally:
        os.close(fd)
    current = path.lstat()
    compared = [(item.st_dev, item.st_ino, item.st_mode, item.st_size,
                 item.st_mtime_ns, item.st_ctime_ns) for item in (before, opened, after, current)]
    if len(set(compared)) != 1:
        refuse("HELPER_CHANGED")
    return b"".join(blocks), identity(current)


def installation_identity() -> dict[str, Any]:
    if Path(__file__).absolute() != ROOT_HELPER_PATH or os.geteuid() != 0:
        refuse("HELPER_EXECUTION_IDENTITY")
    ancestors: list[dict[str, Any]] = []
    for path in INSTALL_ANCESTORS:
        info = path.lstat()
        if (path.is_symlink() or not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or
                info.st_gid != 0 or stat.S_IMODE(info.st_mode) & 0o022):
            refuse("HELPER_ANCESTOR_IDENTITY")
        ancestors.append({"path": str(path), "identity": identity(info)})
    raw, helper_identity = stable_root_file(ROOT_HELPER_PATH)
    interpreter = Path("/proc/self/exe").resolve(strict=True)
    interpreter_info = interpreter.lstat()
    if (not stat.S_ISREG(interpreter_info.st_mode) or interpreter_info.st_uid != 0 or
            interpreter_info.st_gid != 0 or stat.S_IMODE(interpreter_info.st_mode) & 0o022):
        refuse("INTERPRETER_IDENTITY")
    return {
        "path": str(ROOT_HELPER_PATH), "sha256": digest(raw),
        "identity": helper_identity, "ancestors": ancestors,
        "interpreter": {"path": str(interpreter), "identity": identity(interpreter_info)},
    }


def emit_preservation_attestation(request_raw: bytes, request: dict[str, Any],
                                  observation: dict[str, Any], mechanism: dict[str, Any],
                                  deploy_gid: int) -> dict[str, Any]:
    if (request["candidatePaths"] != [LEGACY_EMPTY_TRANSACTION] or
            not observation["complete"] or observation["references"]):
        refuse("PRESERVATION_ATTESTATION_PRECONDITION")
    payload = {
        "schemaVersion": 1, "kind": "PRIVILEGED_PRESERVATION_ATTESTATION",
        "observerRequestSha256": digest(request_raw),
        "preservationRequestSha256": request["preservationRequestSha256"],
        "candidatePath": LEGACY_EMPTY_TRANSACTION,
        "observationSha256": digest(canonical(observation)),
        "helperSha256": mechanism["sha256"],
        "historicalInvocationResultAuthenticated": False,
    }
    path = LEGACY_EMPTY_TRANSACTION_ATTESTATION
    parent = path.parent
    parent_info = parent.lstat()
    if (parent.is_symlink() or not stat.S_ISDIR(parent_info.st_mode) or
            parent_info.st_uid != request["deployUid"] or
            parent_info.st_gid != deploy_gid or stat.S_IMODE(parent_info.st_mode) & 0o077):
        refuse("PRESERVATION_ATTESTATION_PARENT")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                 0o440)
    try:
        os.fchown(fd, 0, deploy_gid)
        os.fchmod(fd, 0o440)
        raw = canonical(payload)
        view = memoryview(raw)
        while view:
            view = view[os.write(fd, view):]
        os.fsync(fd)
        info = os.fstat(fd)
    finally:
        os.close(fd)
    directory = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    return {"path": str(path), "sha256": digest(raw), "identity": identity(info),
            "observationSha256": payload["observationSha256"],
            "helperSha256": payload["helperSha256"],
            "observerRequestSha256": payload["observerRequestSha256"],
            "preservationRequestSha256": payload["preservationRequestSha256"]}


def alarm_handler(_signum: int, _frame: Any) -> None:
    raise TimeoutError("OBSERVER_TIME_LIMIT")


def builder_request(raw: bytes) -> dict[str, Any]:
    if len(raw) > MAX_REQUEST_BYTES:
        refuse("REQUEST_VOLUME")
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        refuse("REQUEST_JSON")
    expected = {"schemaVersion": 1, "kind": "A838BD33_BUILDER_PROC_REQUEST",
                "targetCommit": BUILDER_TARGET, "releaseId": BUILDER_RELEASE,
                **BUILDER_DIGESTS}
    if (not isinstance(value, dict) or
            set(value) != set(expected) | {"nonce", "paths", "contract"} or
            any(value[key] != binding for key, binding in expected.items()) or
            canonical(value) != raw):
        refuse("BUILDER_REQUEST_SCHEMA")
    nonce = value["nonce"]
    if (not isinstance(nonce, str) or len(nonce) != SHA256_LENGTH or
            any(char not in "0123456789abcdef" for char in nonce)):
        refuse("REQUEST_NONCE")
    paths = value["paths"]
    if not isinstance(paths, dict) or set(paths) != {
            str(path) for path in (*BUILDER_DIRECTORIES, *BUILDER_LOCKS)}:
        refuse("BUILDER_PATHS")
    for path, binding in paths.items():
        lock = Path(path) in BUILDER_LOCKS
        fields = {"device", "inode", "sha256"} if lock else {"device", "inode"}
        if (not isinstance(binding, dict) or set(binding) != fields or
                type(binding["device"]) is not int or binding["device"] != BUILDER_DEVICE or
                type(binding["inode"]) is not int or binding["inode"] <= 0):
            refuse("BUILDER_PATH_BINDING")
        if lock and (not isinstance(binding["sha256"], str) or
                     len(binding["sha256"]) != SHA256_LENGTH or
                     any(char not in "0123456789abcdef" for char in binding["sha256"])):
            refuse("BUILDER_LOCK_BINDING")
    validate_builder_contract(value["contract"], paths)
    return value


def validate_builder_contract(raw: Any, paths: dict[str, Any]) -> None:
    if not isinstance(raw, str) or digest(raw.encode()) != BUILDER_DIGESTS["contractSha256"]:
        refuse("BUILDER_CONTRACT_SHA256")
    try:
        contract = json.loads(raw)
    except json.JSONDecodeError:
        refuse("BUILDER_CONTRACT_JSON")
    if (not isinstance(contract, dict) or contract.get("targetCommit") != BUILDER_TARGET or
            contract.get("releaseId") != BUILDER_RELEASE or
            contract.get("writerLockPath") != str(BUILDER_LOCKS[1]) or
            not isinstance(contract.get("artifacts"), list)):
        refuse("BUILDER_CONTRACT_BINDING")
    runtimes = [item for item in contract["artifacts"]
                if isinstance(item, dict) and item.get("class") == "DERIVED_OUTPUT_RUNTIME"]
    candidates = {str(path) for path in BUILDER_DIRECTORIES[-2:]}
    if (len(runtimes) != len(candidates) or
            any(not isinstance(item.get("path"), str) for item in runtimes) or
            {item["path"] for item in runtimes} != candidates):
        refuse("BUILDER_CONTRACT_PATHS")
    for item in runtimes:
        if (item.get("targetCommit") != BUILDER_TARGET or item.get("releaseId") != BUILDER_RELEASE or
                item.get("observedIdentity") != paths[item["path"]]):
            refuse("BUILDER_CONTRACT_RUNTIME_IDENTITY")


def builder_path_identity(path: Path, binding: dict[str, Any], owner: tuple[int, int],
                          *, lock: bool = False) -> dict[str, Any]:
    info = path.lstat()
    if (path.resolve(strict=True) != path or
            (info.st_dev, info.st_ino) != (binding["device"], binding["inode"]) or
            (info.st_uid, info.st_gid) != owner):
        refuse("BUILDER_PATH_IDENTITY")
    mode = stat.S_IMODE(info.st_mode)
    if lock:
        if (not stat.S_ISREG(info.st_mode) or mode != 0o600 or info.st_nlink != 1 or
                info.st_size > 4096):
            refuse("BUILDER_LOCK_IDENTITY")
    elif (not stat.S_ISDIR(info.st_mode) or mode not in {0o700, 0o755} or
          (path in (BUILDER_ROOT, BUILDER_OUTPUT) and mode != 0o700)):
        refuse("BUILDER_DIRECTORY_IDENTITY")
    return identity(info)


def builder_administrative_execution(owner: tuple[int, int],
                                     expected_command: str = BUILDER_SUDO_COMMAND) -> dict[str, Any]:
    if os.geteuid() != 0:
        refuse("BUILDER_ROOT_REQUIRED")
    sudo = {key: value for key, value in os.environ.items() if key.startswith("SUDO_")}
    if not sudo:
        return {"mode": "DIRECT_ROOT"}
    expected_keys = {"SUDO_UID", "SUDO_GID", "SUDO_USER", "SUDO_COMMAND"}
    accepted_key_sets = {frozenset(expected_keys),
                         frozenset(expected_keys | {"SUDO_HOME"})}
    try:
        account = pwd.getpwuid(owner[0])
    except KeyError:
        refuse("BUILDER_SUDO_CALLER_IDENTITY")
    if frozenset(sudo) not in accepted_key_sets:
        refuse("BUILDER_SUDO_ENVIRONMENT")
    if (sudo["SUDO_UID"] != str(owner[0]) or
            sudo["SUDO_GID"] != str(owner[1]) or
            sudo["SUDO_USER"] != account.pw_name):
        refuse("BUILDER_SUDO_CALLER_IDENTITY")
    if "SUDO_HOME" in sudo and sudo["SUDO_HOME"] != account.pw_dir:
        refuse("BUILDER_SUDO_CALLER_IDENTITY")
    if sudo["SUDO_COMMAND"] != expected_command:
        refuse("BUILDER_SUDO_COMMAND")
    return {"mode": "AUTHENTICATED_SUDO", "uid": owner[0], "gid": owner[1],
            "user": account.pw_name, "commandSha256": digest(expected_command.encode())}


def disposable_request(raw: bytes) -> dict[str, Any]:
    if len(raw) > MAX_REQUEST_BYTES:
        refuse("REQUEST_VOLUME")
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        refuse("REQUEST_JSON")
    expected_fields = {
        "schemaVersion", "kind", "phase", "generationId", "targetCommit",
        "contractSha256", "lifecycleSha256", "contract", "lifecycle", "nonce",
        "consumer", "root", "worktree", "locks", "maxAgeSeconds",
    }
    if (not isinstance(value, dict) or set(value) != expected_fields or canonical(value) != raw or
            value.get("schemaVersion") != 1 or
            value.get("kind") != "DISPOSABLE_BUILDER_PROC_REQUEST" or
            value.get("phase") not in {"PREPARE", "EXECUTE"} or
            value.get("generationId") != DISPOSABLE_GENERATION or
            value.get("targetCommit") != DISPOSABLE_TARGET or
            value.get("contractSha256") != DISPOSABLE_CONTRACT_SHA256 or
            value.get("lifecycleSha256") != DISPOSABLE_LIFECYCLE_SHA256 or
            value.get("maxAgeSeconds") != (300 if value.get("phase") == "PREPARE" else 60)):
        refuse("DISPOSABLE_REQUEST_SCHEMA")
    nonce = value.get("nonce")
    if (not isinstance(nonce, str) or len(nonce) != SHA256_LENGTH or
            any(char not in "0123456789abcdef" for char in nonce)):
        refuse("REQUEST_NONCE")
    try:
        contract_raw = value["contract"].encode()
        lifecycle_raw = value["lifecycle"].encode()
    except (AttributeError, UnicodeEncodeError):
        refuse("DISPOSABLE_AUTHORITY")
    if (digest(contract_raw) != DISPOSABLE_CONTRACT_SHA256 or
            digest(lifecycle_raw) != DISPOSABLE_LIFECYCLE_SHA256):
        refuse("DISPOSABLE_AUTHORITY")
    try:
        contract = json.loads(contract_raw)
        lifecycle = json.loads(lifecycle_raw)
    except json.JSONDecodeError:
        refuse("DISPOSABLE_AUTHORITY")
    if (contract.get("schemaVersion") != 1 or contract.get("generationId") != DISPOSABLE_GENERATION or
            contract.get("targetCommit") != DISPOSABLE_TARGET or
            contract.get("disposableRoot") != str(DISPOSABLE_ROOT) or
            contract.get("custodyRoot") != str(DISPOSABLE_CUSTODY) or
            contract.get("locks") != {"lifecycle": str(DISPOSABLE_LOCKS[0]),
                                      "writer": str(DISPOSABLE_LOCKS[1])} or
            lifecycle.get("schemaVersion") != 1 or lifecycle.get("generationId") != DISPOSABLE_GENERATION or
            lifecycle.get("targetCommit") != DISPOSABLE_TARGET or lifecycle.get("state") != "EXPORTED" or
            lifecycle.get("event") != "AUTHORITY_EXPORTED" or
            lifecycle.get("contractSha256") != DISPOSABLE_CONTRACT_SHA256):
        refuse("DISPOSABLE_AUTHORITY")
    root_binding = value.get("root")
    if (not isinstance(root_binding, dict) or root_binding != lifecycle.get("rootIdentity")):
        refuse("DISPOSABLE_ROOT_BINDING")
    if value.get("worktree") != contract.get("worktreePath"):
        refuse("DISPOSABLE_WORKTREE_BINDING")
    locks = value.get("locks")
    if (not isinstance(locks, list) or len(locks) != 2 or
            [item.get("path") for item in locks if isinstance(item, dict)] !=
            [str(path) for path in DISPOSABLE_LOCKS]):
        refuse("DISPOSABLE_LOCK_BINDING")
    consumer = value.get("consumer")
    if (not isinstance(consumer, dict) or set(consumer) != {"pid", "startTicks"} or
            type(consumer.get("pid")) is not int or type(consumer.get("startTicks")) is not int or
            consumer["pid"] <= 0 or consumer["startTicks"] <= 0):
        refuse("DISPOSABLE_CONSUMER_BINDING")
    return value


def _closed_absolute_path(value: Any, predicate: str) -> Path:
    if not isinstance(value, str) or not value.startswith("/") or "\x00" in value:
        refuse(predicate)
    path = Path(value)
    if os.path.normpath(value) != value or ".." in path.parts:
        refuse(predicate)
    return path


def _disjoint_paths(left: Path, right: Path) -> bool:
    return left != right and left not in right.parents and right not in left.parents


def durable_disposable_request(raw: bytes) -> dict[str, Any]:
    """Authenticate one durable-root lifecycle request without trusting request paths alone."""
    if len(raw) > MAX_REQUEST_BYTES:
        refuse("REQUEST_VOLUME")
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        refuse("REQUEST_JSON")
    expected_fields = {
        "schemaVersion", "kind", "phase", "generationId", "targetCommit",
        "contractSha256", "lifecycleSha256", "contract", "lifecycle", "nonce",
        "consumer", "root", "worktree", "locks", "maxAgeSeconds",
    }
    actual_fields = set(value) if isinstance(value, dict) else set()
    continuation_present = "authorityContinuation" in actual_fields
    recovery_present = "retirementRecovery" in actual_fields
    admission_present = "admission" in actual_fields
    continuation_fields = {"authorityContinuation", "authorityContinuationAuthority"}
    recovery_fields = {"retirementRecovery"} if recovery_present else set()
    admission_fields = {"admission"} if admission_present else set()
    if (not isinstance(value, dict) or
            actual_fields != expected_fields | (continuation_fields
                                                 if continuation_present else set()) |
            recovery_fields | admission_fields or
            canonical(value) != raw or
            value.get("schemaVersion") != 1 or
            value.get("kind") != "DISPOSABLE_BUILDER_PROC_REQUEST" or
            value.get("phase") not in {"PREPARE", "EXECUTE"} or
            value.get("maxAgeSeconds") != (300 if value.get("phase") == "PREPARE" else 60)):
        refuse("DURABLE_DISPOSABLE_REQUEST_SCHEMA")
    generation = value.get("generationId")
    target = value.get("targetCommit")
    nonce = value.get("nonce")
    if (not isinstance(generation, str) or not generation.startswith("immutable-") or
            not isinstance(target, str) or len(target) != 40 or
            any(char not in "0123456789abcdef" for char in target) or
            not isinstance(nonce, str) or len(nonce) != SHA256_LENGTH or
            any(char not in "0123456789abcdef" for char in nonce)):
        refuse("DURABLE_DISPOSABLE_REQUEST_IDENTITY")
    try:
        contract_raw = value["contract"].encode()
        lifecycle_raw = value["lifecycle"].encode()
        contract = json.loads(contract_raw)
        lifecycle = json.loads(lifecycle_raw)
    except (AttributeError, UnicodeEncodeError, json.JSONDecodeError):
        refuse("DURABLE_DISPOSABLE_AUTHORITY")
    canonical_contract = canonical(contract)
    if (canonical(lifecycle) != lifecycle_raw or digest(contract_raw) != value.get("contractSha256") or
            digest(lifecycle_raw) != value.get("lifecycleSha256")):
        refuse("DURABLE_DISPOSABLE_AUTHORITY")
    contract_v1 = (isinstance(contract, dict) and
                   set(contract) == DURABLE_CONTRACT_KEYS and
                   contract.get("schemaVersion") == 1 and not admission_present)
    contract_v2 = (isinstance(contract, dict) and
                   set(contract) == DURABLE_CONTRACT_V2_KEYS and
                   contract.get("schemaVersion") == 2 and admission_present and
                   contract.get("admissionRequired") is True and
                   contract.get("releaseId") == generation)
    if (not (contract_v1 or contract_v2) or contract.get("generationId") != generation or
            contract.get("targetCommit") != target or contract.get("rootMode") != "0700" or
            type(contract.get("ownerUid")) is not int or type(contract.get("groupGid")) is not int or
            contract["ownerUid"] <= 0 or contract["groupGid"] < 0):
        refuse("DURABLE_DISPOSABLE_CONTRACT")
    root = _closed_absolute_path(contract.get("disposableRoot"), "DURABLE_DISPOSABLE_ROOT")
    custody = _closed_absolute_path(contract.get("custodyRoot"), "DURABLE_DISPOSABLE_CUSTODY")
    repository = _closed_absolute_path(contract.get("repository"), "DURABLE_DISPOSABLE_REPOSITORY")
    admission_capacity: dict[str, Any] = {}
    admission_capacity_raw = b""
    admission_report_path: Path | None = None
    admission_contract_path: Path | None = None
    if contract_v2:
        (_admission_binding, admission_capacity, admission_capacity_raw,
         admission_report_path, admission_contract_path) = durable_v2_admission(
             value.get("admission"), contract, contract_raw, lifecycle, custody)
    capacity_variant = (contract_v2 and contract_raw == canonical_contract and
                        admission_capacity_raw != canonical(admission_capacity))
    if contract_raw == canonical_contract and not capacity_variant:
        if continuation_present:
            refuse("DURABLE_DISPOSABLE_CONTINUATION_UNEXPECTED")
    elif contract_raw != canonical_contract:
        if contract_v2 and admission_capacity_raw != canonical(admission_capacity):
            refuse("DURABLE_DISPOSABLE_ADMISSION_BINDING")
        if not continuation_present:
            refuse("DURABLE_DISPOSABLE_CONTINUATION_REQUIRED")
        try:
            continuation_raw = value["authorityContinuation"].encode()
            continuation = json.loads(continuation_raw)
        except (AttributeError, UnicodeEncodeError, json.JSONDecodeError):
            refuse("DURABLE_DISPOSABLE_CONTINUATION")
        required = {"schemaVersion", "kind", "state", "generationId", "targetCommit",
                    "historicalContract", "canonicalProjectionSha256", "lifecycle",
                    "exportReceipt", "observerCommand", "automaticSubstitution"}
        if (not isinstance(continuation, dict) or set(continuation) != required or
                canonical(continuation) != continuation_raw or
                continuation.get("schemaVersion") != 1 or
                continuation.get("kind") != AUTHORITY_CONTINUATION_KIND or
                continuation.get("state") != "SEALED_FOR_PRIVILEGED_OBSERVER" or
                continuation.get("generationId") != generation or
                continuation.get("targetCommit") != target or
                continuation.get("canonicalProjectionSha256") != digest(canonical_contract) or
                continuation.get("observerCommand") != DURABLE_DISPOSABLE_COMMAND or
                continuation.get("automaticSubstitution") is not False):
            refuse("DURABLE_DISPOSABLE_CONTINUATION")
        sealed_raw = authority_file(
            value.get("authorityContinuationAuthority"), custody,
            "DURABLE_DISPOSABLE_CONTINUATION_SEAL")
        if sealed_raw != continuation_raw:
            refuse("DURABLE_DISPOSABLE_CONTINUATION_SEAL")
        historical_raw = authority_file(
            continuation.get("historicalContract"), custody,
            "DURABLE_DISPOSABLE_CONTINUATION_CONTRACT")
        observed_lifecycle_raw = authority_file(
            continuation.get("lifecycle"), custody,
            "DURABLE_DISPOSABLE_CONTINUATION_LIFECYCLE")
        receipt_raw = authority_file(
            continuation.get("exportReceipt"), custody,
            "DURABLE_DISPOSABLE_CONTINUATION_EXPORT")
        if historical_raw != contract_raw or observed_lifecycle_raw != lifecycle_raw:
            refuse("DURABLE_DISPOSABLE_CONTINUATION_AUTHORITY")
        try:
            receipt = json.loads(receipt_raw)
        except json.JSONDecodeError:
            refuse("DURABLE_DISPOSABLE_CONTINUATION_EXPORT")
        if (canonical(receipt) != receipt_raw or receipt.get("generationId") != generation or
                receipt.get("contractSha256") != digest(contract_raw) or
                receipt.get("outcome") != "FAILED" or
                lifecycle.get("exportReceiptSha256") != digest(receipt_raw) or
                lifecycle.get("outcome") != "FAILED"):
            refuse("DURABLE_DISPOSABLE_CONTINUATION_EXPORT")
    else:
        if not continuation_present:
            refuse("DURABLE_DISPOSABLE_CONTINUATION_REQUIRED")
        try:
            continuation_raw = value["authorityContinuation"].encode()
            continuation = json.loads(continuation_raw)
        except (AttributeError, UnicodeEncodeError, json.JSONDecodeError):
            refuse("DURABLE_DISPOSABLE_CONTINUATION")
        required = {"schemaVersion", "kind", "state", "generationId", "releaseId",
                    "targetCommit", "contract", "admissionReport", "historicalCapacity",
                    "canonicalProjectionSha256", "lifecycle", "exportReceipt",
                    "observerCommand", "automaticSubstitution"}
        if (not isinstance(continuation, dict) or set(continuation) != required or
                canonical(continuation) != continuation_raw or
                continuation.get("schemaVersion") != 1 or
                continuation.get("kind") != CAPACITY_AUTHORITY_CONTINUATION_KIND or
                continuation.get("state") != "SEALED_FOR_PRIVILEGED_OBSERVER" or
                continuation.get("generationId") != generation or
                continuation.get("releaseId") != contract.get("releaseId") or
                continuation.get("targetCommit") != target or
                continuation.get("canonicalProjectionSha256") !=
                digest(canonical(admission_capacity)) or
                continuation.get("observerCommand") != DURABLE_DISPOSABLE_COMMAND or
                continuation.get("automaticSubstitution") is not False):
            refuse("DURABLE_DISPOSABLE_CONTINUATION")
        sealed_raw = authority_file(
            value.get("authorityContinuationAuthority"), custody,
            "DURABLE_DISPOSABLE_CONTINUATION_SEAL")
        contract_authority = authority_file(
            continuation.get("contract"), custody,
            "DURABLE_DISPOSABLE_CONTINUATION_CONTRACT",
            expected_path=admission_contract_path)
        report_authority = authority_file(
            continuation.get("admissionReport"), custody,
            "DURABLE_DISPOSABLE_CONTINUATION_ADMISSION",
            expected_path=admission_report_path)
        capacity_authority = authority_file(
            continuation.get("historicalCapacity"), custody,
            "DURABLE_DISPOSABLE_CONTINUATION_CAPACITY",
            expected_path=custody / "capacity-contract.private.json")
        observed_lifecycle_raw = authority_file(
            continuation.get("lifecycle"), custody,
            "DURABLE_DISPOSABLE_CONTINUATION_LIFECYCLE",
            expected_path=custody / "disposable-builder.lifecycle.private.json")
        receipt_raw = authority_file(
            continuation.get("exportReceipt"), custody,
            "DURABLE_DISPOSABLE_CONTINUATION_EXPORT",
            expected_path=custody / "disposable-builder.export-receipt.private.json")
        try:
            report = json.loads(report_authority)
            receipt = json.loads(receipt_raw)
        except json.JSONDecodeError:
            refuse("DURABLE_DISPOSABLE_CONTINUATION_AUTHORITY")
        if (sealed_raw != continuation_raw or contract_authority != contract_raw or
                capacity_authority != admission_capacity_raw or
                canonical(report) != report_authority or
                report.get("builderContract") != {
                    "path": str(admission_contract_path),
                    "sha256": digest(contract_raw)} or
                report.get("capacityContract") != {
                    "path": str(custody / "capacity-contract.private.json"),
                    "sha256": digest(admission_capacity_raw)} or
                observed_lifecycle_raw != lifecycle_raw or
                canonical(receipt) != receipt_raw or
                receipt.get("generationId") != generation or
                receipt.get("contractSha256") != digest(contract_raw) or
                receipt.get("outcome") != "SUCCESS" or
                lifecycle.get("exportReceiptSha256") != digest(receipt_raw) or
                lifecycle.get("outcome") != "SUCCESS"):
            refuse("DURABLE_DISPOSABLE_CONTINUATION_AUTHORITY")
    root_storage = lifecycle.get("rootStorage")
    if (not isinstance(root_storage, dict) or
            root_storage.get("policySha256") != DURABLE_ROOT_POLICY_SHA256 or
            root_storage.get("rootClass") != DURABLE_ROOT_CLASS or
            root_storage.get("retention") != DURABLE_RETENTION):
        refuse("DURABLE_DISPOSABLE_ROOT_POLICY")
    allowed_raw = root_storage.get("allowedPrefix")
    allowed = _closed_absolute_path(allowed_raw, "DURABLE_DISPOSABLE_ROOT_POLICY")
    if (allowed not in DURABLE_ALLOWED_PREFIXES or root == allowed or allowed not in root.parents or
            not _disjoint_paths(root, custody) or not _disjoint_paths(root, repository) or
            not _disjoint_paths(custody, repository) or root_storage.get("parentPath") != str(root.parent)):
        refuse("DURABLE_DISPOSABLE_ROOT_SCOPE")
    roots = contract.get("roots")
    if (not isinstance(roots, dict) or set(roots) != DURABLE_ROOT_KEYS or
            any(_closed_absolute_path(item, "DURABLE_DISPOSABLE_ROOTS").parent != root
                for item in roots.values()) or
            roots.get("cache") != str(root / "npm-cache")):
        refuse("DURABLE_DISPOSABLE_ROOTS")
    worktree = _closed_absolute_path(contract.get("worktreePath"),
                                     "DURABLE_DISPOSABLE_WORKTREE")
    if worktree != Path(roots["worktrees"]) / "source" or value.get("worktree") != str(worktree):
        refuse("DURABLE_DISPOSABLE_WORKTREE")
    lock_map = contract.get("locks")
    expected_lock_paths = ([lock_map.get(key) for key in ("lifecycle", "writer")]
                           if isinstance(lock_map, dict) and
                           set(lock_map) == {"lifecycle", "writer"} else [])
    if (len(expected_lock_paths) != 2 or len(set(expected_lock_paths)) != 2 or
            any(_closed_absolute_path(item, "DURABLE_DISPOSABLE_LOCKS").parent != custody
                for item in expected_lock_paths)):
        refuse("DURABLE_DISPOSABLE_LOCKS")
    protected = contract.get("protectedPaths")
    if (not isinstance(protected, list) or len(protected) != len(set(protected)) or
            any(not _disjoint_paths(root, _closed_absolute_path(item,
                    "DURABLE_DISPOSABLE_PROTECTED")) or
                not _disjoint_paths(custody, _closed_absolute_path(item,
                    "DURABLE_DISPOSABLE_PROTECTED")) for item in protected)):
        refuse("DURABLE_DISPOSABLE_PROTECTED")
    normal_lifecycle = (lifecycle.get("state") == "EXPORTED" and
                        lifecycle.get("event") == "AUTHORITY_EXPORTED")
    recovery = value.get("retirementRecovery")
    recovery_common = {
        "schemaVersion", "kind", "decision", "authorizationId", "owner",
        "lifecycleSha256", "intentSha256", "authorizationSha256",
        "consumptionSha256", "executorSuccessionSha256", "automaticRetry",
    }
    recovery_predicate = lifecycle.get("failurePredicate")
    recovery_fields_expected = (recovery_common if recovery_predicate ==
        "disposable_privileged_observer_execution" else
        recovery_common | {"failurePredicate", "identityRecoverySuccessionSha256",
                           "authenticatedProcessObserverSha256"})
    recovery_lifecycle = (
        value.get("phase") == "EXECUTE" and recovery_present and
        lifecycle.get("state") == "RETENTION_DEBT" and
        lifecycle.get("event") == "RETIREMENT_INTERRUPTED" and
        recovery_predicate in {"disposable_privileged_observer_execution",
                               "disposable_privileged_observer_identity"} and
        lifecycle.get("terminalReceiptSha256") is None and
        isinstance(recovery, dict) and set(recovery) == recovery_fields_expected and
        recovery.get("schemaVersion") == 1 and
        recovery.get("kind") == "DISPOSABLE_BUILDER_RETIREMENT_RECOVERY_AUTHORIZE_ONCE" and
        recovery.get("decision") == "AUTHORIZE_ONCE" and
        isinstance(recovery.get("authorizationId"), str) and recovery["authorizationId"].strip() and
        isinstance(recovery.get("owner"), str) and recovery["owner"].strip() and
        recovery.get("lifecycleSha256") == value.get("lifecycleSha256") and
        isinstance(recovery.get("intentSha256"), str) and
        len(recovery["intentSha256"]) == SHA256_LENGTH and
        isinstance(recovery.get("authorizationSha256"), str) and
        len(recovery["authorizationSha256"]) == SHA256_LENGTH and
        isinstance(recovery.get("consumptionSha256"), str) and
        len(recovery["consumptionSha256"]) == SHA256_LENGTH and
        isinstance(recovery.get("executorSuccessionSha256"), str) and
        len(recovery["executorSuccessionSha256"]) == SHA256_LENGTH and
        (recovery_predicate != "disposable_privileged_observer_identity" or
         (recovery.get("failurePredicate") == recovery_predicate and
          isinstance(recovery.get("identityRecoverySuccessionSha256"), str) and
          len(recovery["identityRecoverySuccessionSha256"]) == SHA256_LENGTH and
          isinstance(recovery.get("authenticatedProcessObserverSha256"), str) and
          len(recovery["authenticatedProcessObserverSha256"]) == SHA256_LENGTH)) and
        recovery.get("automaticRetry") is False)
    if (not isinstance(lifecycle, dict) or lifecycle.get("schemaVersion") != 1 or
            lifecycle.get("generationId") != generation or lifecycle.get("targetCommit") != target or
            lifecycle.get("contractSha256") != value.get("contractSha256") or
            not (normal_lifecycle or recovery_lifecycle)):
        refuse("DURABLE_DISPOSABLE_LIFECYCLE")
    root_binding = value.get("root")
    if (not isinstance(root_binding, dict) or root_binding != lifecycle.get("rootIdentity") or
            root_binding.get("path") != str(root)):
        refuse("DURABLE_DISPOSABLE_ROOT_BINDING")
    locks = value.get("locks")
    if (not isinstance(locks, list) or len(locks) != 2 or
            [item.get("path") for item in locks if isinstance(item, dict)] != expected_lock_paths):
        refuse("DURABLE_DISPOSABLE_LOCK_BINDING")
    consumer = value.get("consumer")
    if (not isinstance(consumer, dict) or set(consumer) != {"pid", "startTicks"} or
            type(consumer.get("pid")) is not int or type(consumer.get("startTicks")) is not int or
            consumer["pid"] <= 0 or consumer["startTicks"] <= 0):
        refuse("DURABLE_DISPOSABLE_CONSUMER")
    value["_durable"] = {"root": root, "custody": custody, "contract": contract}
    return value


def _disposable_identity(path: Path, expected: dict[str, Any], owner: tuple[int, int],
                         *, lock: bool = False) -> dict[str, Any]:
    info = path.lstat()
    projected = identity(info)
    if (path.resolve(strict=True) != path or (info.st_uid, info.st_gid) != owner or
            projected.get("device") != expected.get("device") or
            projected.get("inode") != expected.get("inode")):
        refuse("DISPOSABLE_PATH_IDENTITY")
    if lock:
        if (not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600 or
                info.st_nlink != 1 or digest(path.read_bytes()) != expected.get("sha256")):
            refuse("DISPOSABLE_LOCK_IDENTITY")
    elif (not stat.S_ISDIR(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o700):
        refuse("DISPOSABLE_ROOT_IDENTITY")
    return projected


def _consumer_holds_locks(consumer: dict[str, int], locks: list[dict[str, Any]],
                          owner: tuple[int, int]) -> None:
    process = Path("/proc") / str(consumer["pid"])
    if (start_ticks(process) != consumer["startTicks"] or status_uids(process) != (owner[0],) * 4):
        refuse("DISPOSABLE_CONSUMER_IDENTITY")
    wanted = {(item["device"], item["inode"]) for item in locks}
    observed: set[tuple[int, int]] = set()
    try:
        descriptors = list((process / "fd").iterdir())
    except OSError:
        refuse("DISPOSABLE_CONSUMER_LOCKS")
    for descriptor in descriptors:
        try:
            info = descriptor.stat()
        except OSError:
            continue
        key = (info.st_dev, info.st_ino)
        if key in wanted:
            observed.add(key)
    if observed != wanted:
        refuse("DISPOSABLE_CONSUMER_LOCKS")
    for item in locks:
        descriptor = os.open(item["path"], os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
        try:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                continue
            refuse("DISPOSABLE_CONSUMER_LOCKS")
        finally:
            os.close(descriptor)


def collect_disposable(raw: bytes) -> dict[str, Any]:
    request = disposable_request(raw)
    root = DISPOSABLE_ROOT.lstat()
    owner = (root.st_uid, root.st_gid)
    if owner[0] == 0:
        refuse("DISPOSABLE_OWNER")
    before_root = _disposable_identity(DISPOSABLE_ROOT, request["root"], owner)
    before_locks = [
        _disposable_identity(Path(item["path"]), item, owner, lock=True)
        for item in request["locks"]
    ]
    _consumer_holds_locks(request["consumer"], request["locks"], owner)
    started = time.time_ns()
    observation = scan_proc([str(DISPOSABLE_ROOT)], owner[0])
    if observation.get("complete") is not True:
        refuse("DISPOSABLE_PROCESS_OBSERVATION_INCOMPLETE")
    if observation.get("references"):
        refuse("DISPOSABLE_PROCESS_REFERENCE")
    if observation.get("activeWriters"):
        refuse("DISPOSABLE_ACTIVE_WRITER")
    if (_disposable_identity(DISPOSABLE_ROOT, request["root"], owner) != before_root or
            [_disposable_identity(Path(item["path"]), item, owner, lock=True)
             for item in request["locks"]] != before_locks):
        refuse("DISPOSABLE_PATH_CHANGED")
    _consumer_holds_locks(request["consumer"], request["locks"], owner)
    return {
        "schemaVersion": 1, "kind": "DISPOSABLE_BUILDER_PROC_ATTESTATION",
        "state": "COMPLETE", "phase": request["phase"],
        "requestSha256": digest(raw), "nonce": request["nonce"],
        "generationId": DISPOSABLE_GENERATION, "targetCommit": DISPOSABLE_TARGET,
        "contractSha256": DISPOSABLE_CONTRACT_SHA256,
        "lifecycleSha256": DISPOSABLE_LIFECYCLE_SHA256,
        "candidatePaths": [str(DISPOSABLE_ROOT)], "root": before_root,
        "locks": before_locks, "consumer": request["consumer"],
        "capturedAtNs": started, "finishedAtNs": time.time_ns(),
        "observation": observation,
    }


def collect_disposable_durable(raw: bytes) -> dict[str, Any]:
    request = durable_disposable_request(raw)
    durable = request.pop("_durable")
    root: Path = durable["root"]
    custody: Path = durable["custody"]
    contract: dict[str, Any] = durable["contract"]
    root_info = root.lstat()
    custody_info = custody.lstat()
    owner = (contract["ownerUid"], contract["groupGid"])
    if (owner[0] == 0 or (root_info.st_uid, root_info.st_gid) != owner or
            (custody_info.st_uid, custody_info.st_gid) != owner or custody.is_symlink() or
            not stat.S_ISDIR(custody_info.st_mode) or stat.S_IMODE(custody_info.st_mode) != 0o700 or
            root_info.st_dev != request["root"].get("device")):
        refuse("DURABLE_DISPOSABLE_OWNER")
    before_root = _disposable_identity(root, request["root"], owner)
    before_locks = [
        _disposable_identity(Path(item["path"]), item, owner, lock=True)
        for item in request["locks"]
    ]
    _consumer_holds_locks(request["consumer"], request["locks"], owner)
    started = time.time_ns()
    observation = scan_proc([str(root)], owner[0])
    if observation.get("complete") is not True:
        refuse("DURABLE_DISPOSABLE_PROCESS_OBSERVATION_INCOMPLETE")
    if observation.get("references"):
        refuse("DURABLE_DISPOSABLE_PROCESS_REFERENCE")
    if observation.get("activeWriters"):
        refuse("DURABLE_DISPOSABLE_ACTIVE_WRITER")
    if (_disposable_identity(root, request["root"], owner) != before_root or
            [_disposable_identity(Path(item["path"]), item, owner, lock=True)
             for item in request["locks"]] != before_locks):
        refuse("DURABLE_DISPOSABLE_PATH_CHANGED")
    _consumer_holds_locks(request["consumer"], request["locks"], owner)
    return {
        "schemaVersion": 1, "kind": "DISPOSABLE_BUILDER_PROC_ATTESTATION",
        "state": "COMPLETE", "phase": request["phase"],
        "requestSha256": digest(raw), "nonce": request["nonce"],
        "generationId": request["generationId"], "targetCommit": request["targetCommit"],
        "contractSha256": request["contractSha256"],
        "lifecycleSha256": request["lifecycleSha256"],
        "candidatePaths": [str(root)], "root": before_root,
        "locks": before_locks, "consumer": request["consumer"],
        "capturedAtNs": started, "finishedAtNs": time.time_ns(),
        "observation": observation,
    }


def collect_builder(raw: bytes) -> dict[str, Any]:
    request = builder_request(raw)
    bindings = request["paths"]
    root = BUILDER_ROOT.lstat()
    owner = (root.st_uid, root.st_gid)
    if owner[0] == 0:
        refuse("BUILDER_OWNER")
    paths = (*BUILDER_DIRECTORIES, *BUILDER_LOCKS)

    def capture() -> dict[str, dict[str, Any]]:
        return {str(path): builder_path_identity(
            path, bindings[str(path)], owner, lock=path in BUILDER_LOCKS) for path in paths}

    before = capture()
    descriptors: list[int] = []
    try:
        for path in BUILDER_LOCKS:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
            descriptors.append(fd)
            opened = os.fstat(fd)
            if identity(opened) != before[str(path)] or opened.st_nlink != 1:
                refuse("BUILDER_LOCK_IDENTITY")
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                refuse("BUILDER_LOCK_BUSY")
            if digest(os.pread(fd, 4097, 0)) != bindings[str(path)]["sha256"]:
                refuse("BUILDER_LOCK_BINDING")
        if capture() != before:
            refuse("BUILDER_PATH_CHANGED")
        candidates = [str(path) for path in BUILDER_DIRECTORIES[-2:]]
        started = time.time_ns()
        observation = scan_proc(candidates, owner[0])
        if observation["complete"] is not True:
            refuse("BUILDER_PROCESS_OBSERVATION_INCOMPLETE")
        if observation["references"]:
            refuse("BUILDER_PROCESS_REFERENCE")
        if observation["activeWriters"]:
            refuse("BUILDER_ACTIVE_WRITER")
        if capture() != before:
            refuse("BUILDER_PATH_CHANGED")
        return {"schemaVersion": 1, "kind": "A838BD33_BUILDER_PROC_ATTESTATION",
                "state": "COMPLETE", "requestSha256": digest(raw), "nonce": request["nonce"],
                "targetCommit": BUILDER_TARGET, "releaseId": BUILDER_RELEASE, **BUILDER_DIGESTS,
                "candidatePaths": candidates, "paths": before, "bindings": bindings,
                "capturedAtNs": started,
                "finishedAtNs": time.time_ns(), "observation": observation}
    finally:
        for fd in reversed(descriptors):
            os.close(fd)


def run() -> dict[str, Any]:
    if sys.argv[1:] == [DURABLE_DISPOSABLE_COMMAND]:
        mechanism = installation_identity()
        request_raw = sys.stdin.buffer.read(MAX_REQUEST_BYTES + 1)
        request = durable_disposable_request(request_raw)
        durable = request["_durable"]
        root = durable["root"].lstat()
        administrative_execution = builder_administrative_execution(
            (root.st_uid, root.st_gid), DURABLE_DISPOSABLE_SUDO_COMMAND)
        result = collect_disposable_durable(request_raw)
        result["mechanism"] = mechanism
        result["administrativeExecution"] = administrative_execution
        if len(canonical(result)) > MAX_RESPONSE_BYTES:
            refuse("RESPONSE_VOLUME")
        return result
    if sys.argv[1:] == ["collect-disposable-builder-fa10f4f5"]:
        mechanism = installation_identity()
        root = DISPOSABLE_ROOT.lstat()
        administrative_execution = builder_administrative_execution(
            (root.st_uid, root.st_gid), DISPOSABLE_SUDO_COMMAND)
        result = collect_disposable(sys.stdin.buffer.read(MAX_REQUEST_BYTES + 1))
        result["mechanism"] = mechanism
        result["administrativeExecution"] = administrative_execution
        if len(canonical(result)) > MAX_RESPONSE_BYTES:
            refuse("RESPONSE_VOLUME")
        return result
    if sys.argv[1:] == ["collect-builder-a838bd33"]:
        mechanism = installation_identity()
        root = BUILDER_ROOT.lstat()
        administrative_execution = builder_administrative_execution((root.st_uid, root.st_gid))
        result = collect_builder(sys.stdin.buffer.read(MAX_REQUEST_BYTES + 1))
        result["mechanism"] = mechanism
        result["administrativeExecution"] = administrative_execution
        if len(canonical(result)) > MAX_RESPONSE_BYTES:
            refuse("RESPONSE_VOLUME")
        return result
    if len(sys.argv) != 2 or sys.argv[1] != "collect":
        refuse("ARGUMENTS")
    try:
        deploy = pwd.getpwnam("deploy")
    except KeyError:
        refuse("DEPLOY_IDENTITY")
    if (os.environ.get("SUDO_UID") != str(deploy.pw_uid) or
            os.environ.get("SUDO_GID") != str(deploy.pw_gid) or
            os.environ.get("SUDO_USER") != "deploy"):
        refuse("SUDO_CALLER_IDENTITY")
    mechanism = installation_identity()
    request_raw = sys.stdin.buffer.read(MAX_REQUEST_BYTES + 1)
    request = validate_request(request_raw)
    if request["deployUid"] != deploy.pw_uid:
        refuse("REQUEST_DEPLOY_UID")
    consumer_path = Path("/proc") / str(request["consumer"]["pid"])
    expected_uids = (deploy.pw_uid,) * 4
    if (start_ticks(consumer_path) != request["consumer"]["startTicks"] or
            status_uids(consumer_path) != expected_uids):
        refuse("CONSUMER_IDENTITY")
    started_wall = time.time_ns()
    started_mono = time.monotonic_ns()
    observation = scan_proc(request["candidatePaths"], deploy.pw_uid)
    if (start_ticks(consumer_path) != request["consumer"]["startTicks"] or
            status_uids(consumer_path) != expected_uids):
        observation["complete"] = False
        observation["summary"]["identityChanges"] += 1
        truncated = [observation["failureDetailsTruncated"]]
        add_failure(observation["failures"], truncated,
                    pid=request["consumer"]["pid"], ticks=request["consumer"]["startTicks"],
                    uids=None, operation="consumer:after", predicate="CONSUMER_IDENTITY_CHANGED")
        observation["failureDetailsTruncated"] = truncated[0]
    finished_wall = time.time_ns()
    result = {
        "schemaVersion": 1, "kind": "CAPACITY_PROC_OBSERVATION",
        "state": "COMPLETE" if observation["complete"] else "INCOMPLETE",
        "phase": request["phase"], "nonce": request["nonce"],
        "requestSha256": digest(request_raw), "candidatePaths": request["candidatePaths"],
        "deployUid": request["deployUid"], "consumer": request["consumer"],
        "mechanism": mechanism, "capturedAtNs": started_wall,
        "finishedAtNs": finished_wall,
        "durationMs": (time.monotonic_ns() - started_mono) // 1_000_000,
        "observation": observation,
    }
    if request["phase"] == "preserve":
        result["attestation"] = emit_preservation_attestation(
            request_raw, request, observation, mechanism, deploy.pw_gid)
    raw = canonical(result)
    if len(raw) > MAX_RESPONSE_BYTES:
        refuse("RESPONSE_VOLUME")
    return result


def main() -> None:
    signal.signal(signal.SIGALRM, alarm_handler)
    signal.alarm(MAX_SECONDS)
    try:
        result = run()
        sys.stdout.buffer.write(canonical(result))
        sys.stdout.buffer.flush()
    except (Refused, TimeoutError, OSError) as exc:
        predicate = str(exc) if isinstance(exc, (Refused, TimeoutError)) else "OBSERVER_IO"
        sys.stdout.buffer.write(canonical({
            "schemaVersion": 1, "kind": "CAPACITY_PROC_OBSERVATION_ERROR",
            "state": "DENY", "predicate": predicate,
        }))
        sys.stdout.buffer.flush()
        raise SystemExit(2)
    finally:
        signal.alarm(0)


if __name__ == "__main__":
    main()
