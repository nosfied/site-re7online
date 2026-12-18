#!/usr/bin/env python3
"""Closed lifecycle for one independent disposable builder generation.

This is not a deployment driver.  It opens an isolated builder root, exports
the package/evidence authority to custody outside that root, and retires only
the sealed derived tree.  Installation, activation, rollback and release
retirement continue to use their existing canonical consumers.
"""
from __future__ import annotations

import argparse
import fcntl
import fnmatch
import hashlib
import importlib.util
import json
import marshal
import os
from pathlib import Path, PurePosixPath
import pwd
import re
import secrets
import shlex
import stat
import subprocess
import sys
import time
from typing import Any

import preparation_artifact_lifecycle as common


HEX = set("0123456789abcdef")
ROOT_KEYS = ("worktrees", "outputs", "releases", "staging", "cache", "temporary", "auxiliary")
CONTRACT_KEYS = {
    "schemaVersion", "generationId", "targetCommit", "repository",
    "disposableRoot", "custodyRoot", "ownerUid", "groupGid", "rootMode",
    "budget", "roots", "worktreePath", "locks", "protectedPaths",
}
CONTRACT_V2_KEYS = CONTRACT_KEYS | {"admissionRequired", "releaseId"}
EXPORT_NAMES_SUCCESS = {"package", "manifest", "index", "generation-contract", "generation-lifecycle"}
EXPORT_NAMES_FAILURE = {"failure-evidence"}
RESIDUE_SOURCE = "scripts/preparation_artifact_lifecycle.py"
RESIDUE_DIRECTORY = "scripts/__pycache__"
RESIDUE_FILE = "scripts/__pycache__/preparation_artifact_lifecycle.cpython-312.pyc"
PRIVILEGED_GENERATION = "immutable-fa10f4f5-external-20261112T233820Z"
PRIVILEGED_OBSERVER_PATH = Path("/usr/local/libexec/re7online/capacity-proc-observer.py")
PRIVILEGED_OBSERVER_COMMAND = "collect-disposable-builder-fa10f4f5"
PRIVILEGED_INSTALLER_SHA256 = "a39a3e2c9106baf9a1e19be1ab569528288ac4285e3423d59874484473feb9c1"
PRIVILEGED_OBSERVER_SHA256 = "f154dcfebc3d767cbb319dc2c30cf2b125c178401af3775c4dea93969d1d4003"
DURABLE_PRIVILEGED_OBSERVER_COMMAND = "collect-disposable-builder-durable-v1"
# Updated after the successor helper and installer are finalized. Keeping the
# command literal means the installed sudoers rule does not broaden.
V5_PRIVILEGED_OBSERVER_SHA256 = "13310318a4b7880cdce82d30e87e2c961a0a3e94096677ca510eeb1fb1cb1906"
V5_PRIVILEGED_INSTALLER_SHA256 = "9c16c2183e744d039b1527f63661e5958d8509e984081993368db40400e0bb35"
V5_PRIVILEGED_INSTALLATION_KIND = "DISPOSABLE_BUILDER_DURABLE_PROC_V5_INSTALLATION"
DURABLE_PRIVILEGED_OBSERVER_SHA256 = "bd97111f322bfda2e5fb7c7767a7a8a4766c5754da861ac76637322a76ca54b0"
DURABLE_PRIVILEGED_INSTALLER_SHA256 = "42a8e5c15e1694252276f5f8dd9511d422cc956510511e18856fdc48ec3f0176"
DURABLE_PRIVILEGED_INSTALLATION_KIND = "DISPOSABLE_BUILDER_DURABLE_PROC_V6_INSTALLATION"
IDENTITY_RECOVERY_SUCCESSION_NAME = (
    "disposable-builder.retirement-identity-recovery-succession.private.json")
DURABLE_ROOT_POLICY_SHA256 = "405d613026ce4b65c665f6bd9bdc07d14abc562489460d0417a96878307f4f8c"
DURABLE_ROOT_CLASS = "DURABLE_LOCAL_EXPLICIT_LIFECYCLE_RETIREMENT"
DURABLE_ROOT_RETENTION = "PRESERVE_ACROSS_BOOT_UNTIL_EXPLICIT_LIFECYCLE_RETIREMENT"
CANONICAL_ROOT_POLICY = (Path(__file__).resolve().parent /
                         "release-assets/disposable-builder-root-policy.v1.json")


class Denied(RuntimeError):
    pass


def deny(predicate: str) -> None:
    raise Denied(predicate)


def require(value: bool, predicate: str) -> None:
    if not value:
        deny(predicate)


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def canonical(value: Any) -> bytes:
    return common.canonical(value)


def is_digest(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 64 and set(value) <= HEX


def fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def stable_bytes(path: Path, expected: str, predicate: str,
                 *, mode: int | None = None) -> bytes:
    require(path.is_absolute() and is_digest(expected), predicate)
    before = path.lstat()
    require(not path.is_symlink() and stat.S_ISREG(before.st_mode), predicate)
    if mode is not None:
        require(stat.S_IMODE(before.st_mode) == mode, predicate + "_mode")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        opened = os.fstat(fd); chunks: list[bytes] = []
        while chunk := os.read(fd, 1024 * 1024):
            chunks.append(chunk)
        after = os.fstat(fd)
    finally:
        os.close(fd)
    identity = lambda item: (item.st_dev, item.st_ino, item.st_mode, item.st_size,
                             item.st_mtime_ns, item.st_ctime_ns)
    require(identity(before) == identity(opened) == identity(after) == identity(path.lstat()),
            predicate + "_changed")
    raw = b"".join(chunks)
    require(digest(raw) == expected, predicate + "_hash")
    return raw


def stable_json(path: Path, expected: str, predicate: str,
                *, mode: int = 0o600) -> tuple[dict[str, Any], bytes]:
    raw = stable_bytes(path, expected, predicate, mode=mode)
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        deny(predicate + "_json")
    require(isinstance(value, dict), predicate + "_json")
    return value, raw


def stable_file_hash(path: Path, expected: str, predicate: str,
                     *, mode: int | None = None) -> os.stat_result:
    require(path.is_absolute() and is_digest(expected), predicate)
    before = path.lstat()
    require(not path.is_symlink() and stat.S_ISREG(before.st_mode), predicate)
    if mode is not None:
        require(stat.S_IMODE(before.st_mode) == mode, predicate + "_mode")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    calculated = hashlib.sha256()
    try:
        opened = os.fstat(fd)
        while chunk := os.read(fd, 1024 * 1024):
            calculated.update(chunk)
        after = os.fstat(fd)
    finally:
        os.close(fd)
    identity = lambda item: (item.st_dev, item.st_ino, item.st_mode, item.st_size,
                             item.st_mtime_ns, item.st_ctime_ns)
    require(identity(before) == identity(opened) == identity(after) == identity(path.lstat()),
            predicate + "_changed")
    require(calculated.hexdigest() == expected, predicate + "_hash")
    return after


def file_authority(path: Path, expected: str, predicate: str,
                   *, mode: int = 0o600) -> dict[str, Any]:
    info = stable_file_hash(path, expected, predicate, mode=mode)
    return {"path": str(path), "sha256": expected, "device": info.st_dev,
            "inode": info.st_ino, "uid": info.st_uid, "gid": info.st_gid,
            "mode": f"0{stat.S_IMODE(info.st_mode):03o}", "size": info.st_size}


def calculate_stable_hash(path: Path, predicate: str) -> str:
    before = path.lstat()
    require(not path.is_symlink() and stat.S_ISREG(before.st_mode), predicate)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    calculated = hashlib.sha256()
    try:
        opened = os.fstat(fd)
        while chunk := os.read(fd, 1024 * 1024):
            calculated.update(chunk)
        after = os.fstat(fd)
    finally:
        os.close(fd)
    identity = lambda item: (item.st_dev, item.st_ino, item.st_mode, item.st_size,
                             item.st_mtime_ns, item.st_ctime_ns)
    require(identity(before) == identity(opened) == identity(after) == identity(path.lstat()),
            predicate + "_changed")
    return calculated.hexdigest()


def exclusive_bytes(path: Path, raw: bytes, predicate: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        view = memoryview(raw)
        while view:
            written = os.write(fd, view)
            require(written > 0, predicate + "_short_write")
            view = view[written:]
        os.fsync(fd)
    finally:
        os.close(fd)
    fsync_dir(path.parent)


def replace_json(path: Path, value: dict[str, Any]) -> bytes:
    raw = canonical(value)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    exclusive_bytes(temporary, raw, "disposable_replace")
    os.replace(temporary, path)
    fsync_dir(path.parent)
    return raw


def private_directory(path: Path, predicate: str) -> os.stat_result:
    info = path.lstat()
    require(not path.is_symlink() and stat.S_ISDIR(info.st_mode) and
            (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)) ==
            (os.geteuid(), os.getegid(), 0o700), predicate)
    return info


def strict_child(child: Path, parent: Path, predicate: str) -> None:
    require(child.is_absolute() and parent.is_absolute() and child != parent and parent in child.parents,
            predicate)


def disjoint(left: Path, right: Path) -> bool:
    return left != right and left not in right.parents and right not in left.parents


def no_symlink_ancestors(path: Path, boundary: Path, predicate: str) -> None:
    current = path
    while current != boundary:
        require(boundary in current.parents and not current.is_symlink(), predicate)
        current = current.parent
    require(not boundary.is_symlink(), predicate)


def versioned_custody_authority(path: Path, custody: Path, prefix: str,
                                filename: str, predicate: str) -> str:
    """Authenticate one explicit nominal or versioned custody namespace.

    The caller selects the authority path.  This helper only authenticates that
    selection; it never discovers a directory or prefers the greatest suffix.
    """
    require(path.is_absolute() and path.name == filename and
            path.parent.parent == custody, predicate)
    match = re.fullmatch(rf"{re.escape(prefix)}(?:-v([1-9][0-9]*))?", path.parent.name)
    require(match is not None, predicate)
    private_directory(custody, predicate + "_custody")
    private_directory(path.parent, predicate + "_parent")
    no_symlink_ancestors(path, custody, predicate + "_ancestors")
    return match.group(1) if match and match.group(1) is not None else "nominal"


def _mountinfo_path(value: str) -> Path:
    return Path(re.sub(r"\\([0-7]{3})",
                       lambda match: chr(int(match.group(1), 8)), value))


def filesystem_authority(path: Path) -> dict[str, Any]:
    """Return the effective mount that owns an existing path."""
    resolved = path.resolve(strict=True)
    matches: list[tuple[int, Path, str, list[str]]] = []
    for line in Path("/proc/self/mountinfo").read_text(encoding="utf-8").splitlines():
        before, separator, after = line.partition(" - ")
        require(bool(separator), "disposable_root_mountinfo")
        fields = before.split(); trailing = after.split()
        require(len(fields) >= 6 and len(trailing) >= 3,
                "disposable_root_mountinfo")
        mount = _mountinfo_path(fields[4])
        if resolved == mount or mount in resolved.parents:
            matches.append((len(mount.parts), mount, trailing[0], fields[5].split(",")))
    require(bool(matches), "disposable_root_mountinfo")
    _, mount, filesystem, options = max(matches, key=lambda item: item[0])
    return {"mountPoint": str(mount), "filesystemType": filesystem,
            "mountOptions": sorted(options)}


def tmpfiles_authority(root: Path) -> str:
    """Authenticate effective tmpfiles configuration and reject matching cleanup."""
    result = subprocess.run(["systemd-tmpfiles", "--cat-config"],
                            capture_output=True, check=False)
    require(result.returncode == 0, "disposable_root_tmpfiles_policy")
    try:
        text = result.stdout.decode("utf-8")
    except UnicodeDecodeError:
        deny("disposable_root_tmpfiles_policy")
    candidates = [str(root), *(str(item) for item in root.parents)]
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        try:
            fields = shlex.split(stripped, comments=True)
        except ValueError:
            deny("disposable_root_tmpfiles_policy")
        require(len(fields) >= 2, "disposable_root_tmpfiles_policy")
        type_token = fields[0]
        require(bool(type_token) and type_token[0] in set(
                    "fFwdDevqQpLcbCmxXrRzZtThHaA") and
                all(item in "+!-=~^$" for item in type_token[1:]) and
                len(type_token[1:]) == len(set(type_token[1:])),
                "disposable_root_tmpfiles_policy")
        entry_type = type_token[0]
        rule_path = fields[1]
        require(rule_path.startswith("/"), "disposable_root_tmpfiles_policy")
        age = fields[5] if len(fields) > 5 else "-"
        # D participates in --remove regardless of Age.  The Age column only
        # controls --clean.  r/R are likewise explicit removal rules.  `$`
        # makes creation entries removable by --purge and is therefore also
        # incompatible with lifecycle-only retirement.
        cleanup_capable = (entry_type in {"D", "r", "R"} or
                           (entry_type in {"d", "D", "e", "v", "q", "Q",
                                           "C", "r", "R"} and age != "-") or
                           "$" in type_token[1:])
        if cleanup_capable:
            require("\\" not in rule_path and "%" not in rule_path,
                    "disposable_root_tmpfiles_policy")
        if cleanup_capable and any(fnmatch.fnmatchcase(item, rule_path)
                                   for item in candidates):
            deny("disposable_root_tmpfiles_cleanup")
    return digest(result.stdout)


def durable_root_authority(args: argparse.Namespace, root: Path) -> dict[str, Any]:
    """Authenticate the versioned policy and the root's effective storage."""
    policy_path = getattr(args, "root_policy", None)
    policy_sha = getattr(args, "root_policy_sha256", None)
    require(isinstance(policy_path, Path) and is_digest(policy_sha),
            "disposable_root_policy_required")
    canonical_raw = stable_bytes(CANONICAL_ROOT_POLICY,
                                 calculate_stable_hash(CANONICAL_ROOT_POLICY,
                                                       "disposable_root_policy_canonical"),
                                 "disposable_root_policy_canonical")
    require(digest(canonical_raw) == policy_sha, "disposable_root_policy_version")
    policy, raw = stable_json(policy_path, policy_sha, "disposable_root_policy",
                              mode=None)
    require(raw == canonical_raw and set(policy) == {
                "schemaVersion", "kind", "rootClass", "allowedPathPrefixes",
                "deniedBootCleanupPrefixes", "deniedFilesystemTypes",
                "requiredMountOptions", "retention"} and
            policy.get("schemaVersion") == 1 and
            policy.get("kind") == "DISPOSABLE_BUILDER_DURABLE_ROOT_POLICY" and
            policy.get("rootClass") ==
            "DURABLE_LOCAL_EXPLICIT_LIFECYCLE_RETIREMENT" and
            policy.get("retention") ==
            "PRESERVE_ACROSS_BOOT_UNTIL_EXPLICIT_LIFECYCLE_RETIREMENT",
            "disposable_root_policy_schema")
    allowed = [Path(item) for item in policy.get("allowedPathPrefixes", [])]
    denied = [Path(item) for item in policy.get("deniedBootCleanupPrefixes", [])]
    require(all(item.is_absolute() for item in (*allowed, *denied)) and
            allowed and len(allowed) == len(set(allowed)) and
            len(denied) == len(set(denied)), "disposable_root_policy_paths")
    require(any(root == item or item in root.parents for item in allowed),
            "disposable_root_not_durable")
    require(not any(root == item or item in root.parents for item in denied),
            "disposable_root_boot_cleanup")
    parent = root.parent.resolve(strict=True)
    require(parent == root.parent and not root.parent.is_symlink(),
            "disposable_root_parent_identity")
    mount = filesystem_authority(parent)
    denied_filesystems = policy.get("deniedFilesystemTypes")
    required_options = policy.get("requiredMountOptions")
    require(isinstance(denied_filesystems, list) and
            all(isinstance(item, str) for item in denied_filesystems) and
            mount["filesystemType"] not in denied_filesystems,
            "disposable_root_filesystem")
    require(isinstance(required_options, list) and
            all(isinstance(item, str) for item in required_options) and
            set(required_options) <= set(mount["mountOptions"]),
            "disposable_root_mount_options")
    info = parent.stat()
    return {"policySha256": policy_sha, "rootClass": policy["rootClass"],
            "retention": policy["retention"], "allowedPrefix": str(next(
                item for item in allowed if root == item or item in root.parents)),
            **mount, "parentPath": str(parent), "parentDevice": info.st_dev,
            "tmpfilesConfigSha256": tmpfiles_authority(root)}


def validate_contract(value: dict[str, Any]) -> dict[str, Any]:
    version = value.get("schemaVersion")
    require((version == 1 and set(value) == CONTRACT_KEYS) or
            (version == 2 and set(value) == CONTRACT_V2_KEYS and
             value.get("admissionRequired") is True and
             isinstance(value.get("releaseId"), str) and value.get("releaseId")),
            "disposable_contract_schema")
    generation = value.get("generationId")
    target = value.get("targetCommit")
    require(isinstance(generation, str) and generation.startswith("immutable-") and
            isinstance(target, str) and len(target) == 40 and set(target) <= HEX,
            "disposable_contract_identity")
    repository = Path(str(value.get("repository", "")))
    root = Path(str(value.get("disposableRoot", "")))
    custody = Path(str(value.get("custodyRoot", "")))
    require(all(path.is_absolute() for path in (repository, root, custody)) and
            disjoint(repository, root) and disjoint(repository, custody) and disjoint(root, custody),
            "disposable_contract_root_isolation")
    require(value.get("ownerUid") == os.geteuid() and value.get("groupGid") == os.getegid() and
            value.get("rootMode") == "0700", "disposable_contract_owner")
    roots = value.get("roots")
    require(isinstance(roots, dict) and set(roots) == set(ROOT_KEYS),
            "disposable_contract_roots")
    root_paths = [Path(str(roots[key])) for key in ROOT_KEYS]
    require(len(set(root_paths)) == len(ROOT_KEYS), "disposable_contract_roots")
    for path in root_paths:
        require(path.parent == root, "disposable_contract_roots")
    worktree = Path(str(value.get("worktreePath", "")))
    require(worktree.parent == Path(roots["worktrees"]) and worktree.name == "source",
            "disposable_contract_worktree")
    locks = value.get("locks")
    require(isinstance(locks, dict) and set(locks) == {"lifecycle", "writer"} and
            all(Path(str(path)).parent == custody for path in locks.values()) and
            len(set(locks.values())) == 2, "disposable_contract_locks")
    budget = value.get("budget")
    require(isinstance(budget, dict) and set(budget) == {
                "requiredFreeBytes", "requiredFreeInodes", "operationalReserveBytes",
                "operationalReserveInodes"} and
            all(type(item) is int and item > 0 for item in budget.values()),
            "disposable_contract_budget")
    protected = value.get("protectedPaths")
    require(isinstance(protected, list) and len(protected) == len(set(protected)),
            "disposable_contract_protected")
    for raw in protected:
        protected_path = Path(str(raw))
        require(protected_path.is_absolute() and disjoint(root, protected_path) and
                disjoint(custody, protected_path), "disposable_contract_protected")
    return value


def validate_open_admission(args: argparse.Namespace, contract: dict[str, Any],
                            contract_raw: bytes) -> dict[str, Any] | None:
    """Bind a new V2 builder allocation to its admitted capacity authority."""
    if contract.get("schemaVersion") == 1:
        require(getattr(args, "admission_report", None) is None and
                getattr(args, "admission_report_sha256", None) is None,
                "disposable_admission_unexpected")
        return None
    require(getattr(args, "admission_report", None) is not None and
            getattr(args, "admission_report_sha256", None) is not None,
            "disposable_admission_required")
    report, _ = stable_json(args.admission_report, args.admission_report_sha256,
                            "disposable_admission")
    require(report.get("result") == "P00_AGGREGATE_ADMISSION_PASS" and
            report.get("generationId") == contract["generationId"] and
            report.get("releaseId") == contract["releaseId"] and
            report.get("targetCommit") == contract["targetCommit"] and
            report.get("builderContract") == {
                "path": str(args.contract), "sha256": digest(contract_raw)},
            "disposable_admission_binding")
    capacity = report.get("capacityContract")
    require(isinstance(capacity, dict) and set(capacity) == {"path", "sha256"},
            "disposable_admission_capacity")
    capacity_path = Path(str(capacity.get("path", "")))
    capacity_value, capacity_raw = stable_json(
        capacity_path, str(capacity.get("sha256", "")), "disposable_admission_capacity")
    require(capacity_value.get("targetCommit") == contract["targetCommit"] and
            capacity_value.get("releaseId") == contract["releaseId"] and
            capacity_value.get("filesystemPath") == contract["disposableRoot"],
            "disposable_admission_capacity_binding")
    return {"reportSha256": args.admission_report_sha256,
            "capacityContractSha256": digest(capacity_raw)}


def closure_admission_authority(args: argparse.Namespace, contract: dict[str, Any],
                                contract_raw: bytes,
                                lifecycle: dict[str, Any]) -> dict[str, Any] | None:
    """Reopen the physical admission authority before each privileged V2 observation."""
    report_path = getattr(args, "admission_report", None)
    report_sha = getattr(args, "admission_report_sha256", None)
    if contract.get("schemaVersion") == 1:
        require(report_path is None and report_sha is None,
                "disposable_closure_admission_unexpected")
        return None
    custody = Path(contract["custodyRoot"])
    expected_capacity = custody / "capacity-contract.private.json"
    lifecycle_binding = lifecycle.get("admission")
    require(isinstance(report_path, Path) and is_digest(report_sha),
            "disposable_closure_admission_required")
    versioned_custody_authority(
        report_path, custody, "admission", "admission-report.private.json",
        "disposable_closure_admission_path")
    if lifecycle_binding is None:
        require(report_path == custody / "admission/admission-report.private.json" and
                lifecycle.get("state") == "EXPORTED" and
                lifecycle.get("event") == "AUTHORITY_EXPORTED",
                "disposable_closure_admission_lifecycle")
    else:
        require(isinstance(lifecycle_binding, dict) and
                set(lifecycle_binding) == {"reportSha256", "capacityContractSha256"} and
                report_sha == lifecycle_binding.get("reportSha256"),
                "disposable_closure_admission_lifecycle")
    report, report_raw = stable_json(report_path, report_sha,
                                     "disposable_closure_admission")
    require(report.get("schemaVersion") == 1 and
            report.get("result") == "P00_AGGREGATE_ADMISSION_PASS" and
            report.get("generationId") == contract["generationId"] and
            report.get("releaseId") == contract["releaseId"] and
            report.get("targetCommit") == contract["targetCommit"] and
            report.get("builderContract") == {
                "path": str(args.contract), "sha256": digest(contract_raw)},
            "disposable_closure_admission_binding")
    capacity = report.get("capacityContract")
    require(isinstance(capacity, dict) and set(capacity) == {"path", "sha256"} and
            capacity.get("path") == str(expected_capacity) and
            is_digest(capacity.get("sha256")),
            "disposable_closure_admission_capacity")
    capacity_value, capacity_raw = stable_json(
        expected_capacity, capacity["sha256"], "disposable_closure_admission_capacity")
    require(capacity_value.get("schemaVersion") == 1 and
            capacity_value.get("targetCommit") == contract["targetCommit"] and
            capacity_value.get("releaseId") == contract["releaseId"] and
            capacity_value.get("filesystemPath") == contract["disposableRoot"],
            "disposable_closure_admission_capacity_binding")
    binding = {"reportSha256": digest(report_raw),
               "capacityContractSha256": digest(capacity_raw)}
    require(lifecycle_binding == binding or
            (lifecycle_binding is None and lifecycle.get("state") == "EXPORTED" and
             lifecycle.get("event") == "AUTHORITY_EXPORTED"),
            "disposable_closure_admission_lifecycle")
    return {
        "report": file_authority(report_path, digest(report_raw),
                                 "disposable_closure_admission"),
        "capacityContract": file_authority(expected_capacity, digest(capacity_raw),
                                           "disposable_closure_admission_capacity"),
    }


def contract_from_args(args: argparse.Namespace) -> tuple[dict[str, Any], bytes]:
    value, raw = stable_json(args.contract, args.contract_sha256,
                             "disposable_contract")
    validate_contract(value)
    custody = Path(value["custodyRoot"])
    private_directory(custody, "disposable_custody")
    require(args.contract.parent == custody, "disposable_contract_location")
    return value, raw


def lifecycle_path(contract: dict[str, Any]) -> Path:
    return Path(contract["custodyRoot"]) / "disposable-builder.lifecycle.private.json"


def journal_path(contract: dict[str, Any]) -> Path:
    return Path(contract["custodyRoot"]) / "disposable-builder.journal.private.jsonl"


def write_lifecycle(contract: dict[str, Any], contract_sha: str, state: str,
                    event: str, **extra: Any) -> bytes:
    value = {"schemaVersion": 1, "generationId": contract["generationId"],
             "targetCommit": contract["targetCommit"], "contractSha256": contract_sha,
             "state": state, "event": event, **extra}
    return replace_json(lifecycle_path(contract), value)


def read_lifecycle(contract: dict[str, Any], expected: str) -> tuple[dict[str, Any], bytes]:
    value, raw = stable_json(lifecycle_path(contract), expected,
                             "disposable_lifecycle")
    require(value.get("schemaVersion") == 1 and
            value.get("generationId") == contract["generationId"] and
            value.get("targetCommit") == contract["targetCommit"],
            "disposable_lifecycle_binding")
    return value, raw


def ensure_lock_file(path: Path) -> None:
    if not path.exists():
        exclusive_bytes(path, b"", "disposable_lock")
    info = path.lstat()
    require(not path.is_symlink() and stat.S_ISREG(info.st_mode) and
            (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)) ==
            (os.geteuid(), os.getegid(), 0o600), "disposable_lock_identity")


def acquire_locks(contract: dict[str, Any]) -> list[int]:
    descriptors = []
    try:
        for key in ("lifecycle", "writer"):
            path = Path(contract["locks"][key])
            ensure_lock_file(path)
            fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW)
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            descriptors.append(fd)
        return descriptors
    except BaseException:
        for fd in reversed(descriptors):
            os.close(fd)
        deny("disposable_lock_busy")


def close_locks(descriptors: list[int]) -> None:
    for fd in reversed(descriptors):
        os.close(fd)


def git(repository: Path, *arguments: str) -> str:
    result = subprocess.run(["git", "-C", str(repository), *arguments],
                            text=True, capture_output=True, check=False)
    require(result.returncode == 0, "disposable_git_" + arguments[0].replace("-", "_"))
    return result.stdout.strip()


def git_bytes(repository: Path, *arguments: str) -> bytes:
    result = subprocess.run(["git", "-C", str(repository), *arguments],
                            capture_output=True, check=False)
    require(result.returncode == 0, "disposable_git_" + arguments[0].replace("-", "_"))
    return result.stdout


def worktree_registration(repository: Path, worktree: Path) -> dict[str, str] | None:
    raw = git(repository, "worktree", "list", "--porcelain")
    matches = []
    for block in raw.split("\n\n") if raw else []:
        fields = {}
        for line in block.splitlines():
            key, _, value = line.partition(" ")
            fields[key] = value
        if fields.get("worktree") == str(worktree):
            matches.append(fields)
    require(len(matches) <= 1, "disposable_worktree_registration")
    return matches[0] if matches else None


def directory_identity(path: Path) -> dict[str, Any]:
    info = private_directory(path, "disposable_root_identity")
    return {"path": str(path), "device": info.st_dev, "inode": info.st_ino,
            "ownerUid": info.st_uid, "groupGid": info.st_gid,
            "mode": f"0{stat.S_IMODE(info.st_mode):03o}"}


def measure(path: Path) -> dict[str, int]:
    seen: set[tuple[int, int]] = set(); allocated = inodes = 0
    pending = [path]
    while pending:
        current = pending.pop(); info = current.lstat()
        identity = (info.st_dev, info.st_ino)
        if identity in seen:
            continue
        seen.add(identity); allocated += info.st_blocks * 512; inodes += 1
        if stat.S_ISDIR(info.st_mode) and not current.is_symlink():
            with os.scandir(current) as entries:
                pending.extend(Path(item.path) for item in entries)
    return {"allocatedBytes": allocated, "allocatedInodes": inodes}


def open_generation(args: argparse.Namespace) -> dict[str, Any]:
    contract, raw = contract_from_args(args)
    admission = validate_open_admission(args, contract, raw)
    root = Path(contract["disposableRoot"])
    repository = Path(contract["repository"]).resolve(strict=True)
    require(not repository.is_symlink(), "disposable_repository")
    usage = os.statvfs(root.parent)
    budget = contract["budget"]
    require(usage.f_bavail * usage.f_frsize >=
            budget["requiredFreeBytes"] + budget["operationalReserveBytes"],
            "disposable_capacity_bytes")
    require(usage.f_favail >=
            budget["requiredFreeInodes"] + budget["operationalReserveInodes"],
            "disposable_capacity_inodes")
    for protected in contract["protectedPaths"]:
        require(Path(protected) != root, "disposable_protected_overlap")
    lifecycle_file = lifecycle_path(contract)
    root_storage = None
    if not lifecycle_file.exists() and not lifecycle_file.is_symlink():
        # New generations must publish the same canonical bytes later consumed
        # by the privileged observer. Historical exported authorities remain
        # readable and use an explicit continuation instead.
        require(raw == canonical(contract), "disposable_contract_canonical")
        # The producer has a closed physical contract for the isolated npm
        # cache.  Enforce it before creating locks, lifecycle state, or any
        # directory below the disposable root.  Existing generations retain
        # their original contract so that export/retirement can finish.
        require(Path(contract["roots"]["cache"]) == root / "npm-cache",
                "disposable_contract_cache_root")
        root_storage = durable_root_authority(args, root)
    descriptors = acquire_locks(contract)
    try:
        if lifecycle_file.exists() or lifecycle_file.is_symlink():
            require(args.lifecycle_sha256 is not None, "disposable_open_resume_lifecycle")
            lifecycle, lifecycle_raw = read_lifecycle(contract, args.lifecycle_sha256)
            require(lifecycle.get("contractSha256") == digest(raw) and
                    lifecycle.get("admission") == admission and
                    ((lifecycle.get("state") == "OPEN" and
                      lifecycle.get("event") in {"ALLOCATION_STARTED", "ROOT_ALLOCATED"}) or
                     (lifecycle.get("state") == "RETENTION_DEBT" and
                      lifecycle.get("event") == "ROOT_ALLOCATION_INTERRUPTED")),
                    "disposable_open_resume_lifecycle")
            if "rootStorage" in lifecycle:
                root_storage = durable_root_authority(args, root)
                require(root_storage == lifecycle["rootStorage"],
                        "disposable_root_storage_drift")
            if lifecycle.get("event") == "ROOT_ALLOCATED":
                require(directory_identity(root) == lifecycle.get("rootIdentity"),
                        "disposable_root_drift")
                for key in ROOT_KEYS:
                    require(directory_identity(Path(contract["roots"][key])) ==
                            lifecycle["rootIdentities"][key], "disposable_root_drift")
                return {"state": "OPEN", "generationId": contract["generationId"],
                        "rootIdentity": lifecycle["rootIdentity"],
                        "rootStorage": lifecycle.get("rootStorage"),
                        "lifecycleSha256": digest(lifecycle_raw), "replayed": True}
        else:
            require(args.lifecycle_sha256 is None, "disposable_open_resume_lifecycle")
            require(not root.exists() and not root.is_symlink(), "disposable_root_exists")
            # The identity and OPEN lifecycle are durable before the first byte
            # is allocated under the disposable root.
            write_lifecycle(contract, digest(raw), "OPEN", "ALLOCATION_STARTED",
                            plannedRoot=str(root), plannedRoots=contract["roots"],
                            rootStorage=root_storage, admission=admission)
        if root.exists() or root.is_symlink():
            private_directory(root, "disposable_root_identity")
            allowed = {Path(path).name for path in contract["roots"].values()}
            require({item.name for item in root.iterdir()} <= allowed,
                    "disposable_root_allocation_extra")
        else:
            os.mkdir(root, 0o700); fsync_dir(root.parent)
        try:
            for key in ROOT_KEYS:
                path = Path(contract["roots"][key])
                if path.exists() or path.is_symlink():
                    private_directory(path, "disposable_root_identity")
                else:
                    os.mkdir(path, 0o700); fsync_dir(root)
            identities = {key: directory_identity(Path(contract["roots"][key]))
                          for key in ROOT_KEYS}
            root_identity = directory_identity(root)
            extra = ({"rootStorage": root_storage} if root_storage is not None else {})
            lifecycle_raw = write_lifecycle(
                contract, digest(raw), "OPEN", "ROOT_ALLOCATED",
                rootIdentity=root_identity, rootIdentities=identities,
                initialCapacity={"freeBytes": usage.f_bavail * usage.f_frsize,
                                 "freeInodes": usage.f_favail}, admission=admission, **extra)
            return {"state": "OPEN", "generationId": contract["generationId"],
                    "rootIdentity": root_identity, "rootStorage": root_storage,
                    "lifecycleSha256": digest(lifecycle_raw)}
        except BaseException as error:
            write_lifecycle(contract, digest(raw), "RETENTION_DEBT",
                            "ROOT_ALLOCATION_INTERRUPTED", plannedRoot=str(root),
                            plannedRoots=contract["roots"], rootStorage=root_storage,
                            admission=admission, failurePredicate=str(error))
            raise
    finally:
        close_locks(descriptors)


def copy_durable(source: Path, destination: Path, expected: str) -> None:
    source_info = stable_file_hash(source, expected, "disposable_export_source")
    temporary = destination.with_name(f".{destination.name}.{expected}.tmp")
    if destination.exists() or destination.is_symlink():
        stable_file_hash(destination, expected, "disposable_export_destination", mode=0o600)
        if temporary.exists() or temporary.is_symlink():
            stable_file_hash(temporary, expected, "disposable_export_temporary", mode=0o600)
            temporary.unlink(); fsync_dir(destination.parent)
        return
    flags = os.O_WRONLY | os.O_NOFOLLOW
    if temporary.exists() or temporary.is_symlink():
        temporary_info = temporary.lstat()
        require(not temporary.is_symlink() and stat.S_ISREG(temporary_info.st_mode) and
                stat.S_IMODE(temporary_info.st_mode) == 0o600 and
                temporary_info.st_size <= source_info.st_size,
                "disposable_export_temporary")
        target_fd = os.open(temporary, flags | os.O_APPEND)
    else:
        temporary_info = None
        target_fd = os.open(temporary, flags | os.O_CREAT | os.O_EXCL, 0o600)
    source_fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW)
    existing_fd = (os.open(temporary, os.O_RDONLY | os.O_NOFOLLOW)
                   if temporary_info is not None else None)
    calculated = hashlib.sha256(); offset = 0
    try:
        opened_source = os.fstat(source_fd)
        while chunk := os.read(source_fd, 1024 * 1024):
            calculated.update(chunk)
            if existing_fd is not None and offset < temporary_info.st_size:
                expected_prefix = os.read(existing_fd, min(len(chunk), temporary_info.st_size - offset))
                require(len(expected_prefix) == min(len(chunk), temporary_info.st_size - offset) and
                        chunk[:len(expected_prefix)] == expected_prefix,
                        "disposable_export_temporary_prefix")
                remainder = chunk[len(expected_prefix):]
            else:
                remainder = chunk
            view = memoryview(remainder)
            while view:
                written = os.write(target_fd, view)
                require(written > 0, "disposable_export_short_write")
                view = view[written:]
            offset += len(chunk)
        os.fsync(target_fd)
        after_source = os.fstat(source_fd)
    finally:
        if existing_fd is not None:
            os.close(existing_fd)
        os.close(source_fd); os.close(target_fd)
    identity = lambda item: (item.st_dev, item.st_ino, item.st_mode, item.st_size,
                             item.st_mtime_ns, item.st_ctime_ns)
    require(identity(source_info) == identity(opened_source) == identity(after_source) ==
            identity(source.lstat()) and calculated.hexdigest() == expected,
            "disposable_export_source_changed")
    stable_file_hash(temporary, expected, "disposable_export_temporary", mode=0o600)
    try:
        os.link(temporary, destination, follow_symlinks=False)
    except FileExistsError:
        stable_bytes(destination, expected, "disposable_export_destination", mode=0o600)
    fsync_dir(destination.parent)
    temporary.unlink(); fsync_dir(destination.parent)


def validate_export_request(value: dict[str, Any], contract: dict[str, Any]) -> list[dict[str, Any]]:
    require(set(value) == {"schemaVersion", "generationId", "contractSha256",
                           "outcome", "artifacts"} and value.get("schemaVersion") == 1 and
            value.get("generationId") == contract["generationId"] and
            value.get("outcome") in {"SUCCESS", "FAILED"},
            "disposable_export_schema")
    artifacts = value.get("artifacts")
    require(isinstance(artifacts, list) and bool(artifacts), "disposable_export_artifacts")
    names = set(); destinations = set(); result = []
    root = Path(contract["disposableRoot"]); custody = Path(contract["custodyRoot"])
    for item in artifacts:
        require(isinstance(item, dict) and set(item) == {"name", "source", "destination", "sha256"}
                and isinstance(item["name"], str) and item["name"] not in names and
                is_digest(item["sha256"]), "disposable_export_artifact")
        source = Path(str(item["source"])); destination = Path(str(item["destination"]))
        require(source.is_absolute() and destination.is_absolute(), "disposable_export_path")
        strict_child(source, root, "disposable_export_source_scope")
        strict_child(destination, custody, "disposable_export_destination_scope")
        no_symlink_ancestors(source, root, "disposable_export_source_symlink")
        no_symlink_ancestors(destination.parent, custody, "disposable_export_destination_symlink")
        private_directory(destination.parent, "disposable_export_destination_parent")
        require(str(destination) not in destinations, "disposable_export_destination_scope")
        names.add(item["name"]); destinations.add(str(destination)); result.append(item)
    required = EXPORT_NAMES_SUCCESS if value["outcome"] == "SUCCESS" else EXPORT_NAMES_FAILURE
    require(required.issubset(names), "disposable_export_required")
    if value["outcome"] == "SUCCESS":
        by_name = {item["name"]: item for item in result}
        release_root = Path(by_name["manifest"]["source"]).parent
        output = release_root.parent
        require(release_root.name == contract["generationId"] and
                Path(by_name["index"]["source"]) == release_root / "index.sha256" and
                Path(by_name["manifest"]["source"]) == release_root / "manifest.json" and
                Path(by_name["package"]["source"]) ==
                output / f"{contract['generationId']}.tar.xz" and
                Path(by_name["generation-contract"]["source"]) ==
                output / "generation-artifacts.private.json" and
                Path(by_name["generation-lifecycle"]["source"]) ==
                output / "generation-lifecycle.private.json" and
                Path(contract["roots"]["outputs"]) in output.parents,
                "disposable_export_producer_layout")
    if value["outcome"] == "FAILED":
        require(not ({"package", "manifest", "index"} & names),
                "disposable_failed_package_unexpected")
    return result


def export_generation(args: argparse.Namespace) -> dict[str, Any]:
    contract, contract_raw = contract_from_args(args)
    lifecycle, _ = read_lifecycle(contract, args.lifecycle_sha256)
    require(lifecycle.get("state") in {"OPEN", "RETENTION_DEBT"},
            "disposable_export_lifecycle")
    request, request_raw = stable_json(args.export_request, args.export_request_sha256,
                                       "disposable_export_request")
    require(request.get("contractSha256") == digest(contract_raw),
            "disposable_export_contract")
    artifacts = validate_export_request(request, contract)
    descriptors = acquire_locks(contract)
    exported = []
    try:
        root = Path(contract["disposableRoot"])
        require(root.exists() and directory_identity(root) == lifecycle["rootIdentity"],
                "disposable_root_drift")
        for item in artifacts:
            copy_durable(Path(item["source"]), Path(item["destination"]), item["sha256"])
            exported.append({"name": item["name"], "path": item["destination"],
                             "sha256": item["sha256"]})
        receipt = {"schemaVersion": 1, "kind": "DISPOSABLE_BUILDER_EXPORT",
                   "generationId": contract["generationId"], "outcome": request["outcome"],
                   "contractSha256": digest(contract_raw),
                   "requestSha256": digest(request_raw), "artifacts": exported}
        receipt_raw = canonical(receipt)
        receipt_path = Path(contract["custodyRoot"]) / "disposable-builder.export-receipt.private.json"
        if receipt_path.exists():
            stable_bytes(receipt_path, digest(receipt_raw), "disposable_export_receipt", mode=0o600)
        else:
            exclusive_bytes(receipt_path, receipt_raw, "disposable_export_receipt")
        lifecycle_raw = write_lifecycle(
            contract, digest(contract_raw), "EXPORTED", "AUTHORITY_EXPORTED",
            rootIdentity=lifecycle["rootIdentity"], rootIdentities=lifecycle["rootIdentities"],
            rootStorage=lifecycle.get("rootStorage"), outcome=request["outcome"],
            exportReceiptSha256=digest(receipt_raw),
            **({"admission": lifecycle["admission"]}
               if contract.get("schemaVersion") == 2 else {}))
        return {"state": "EXPORTED", "exportReceiptSha256": digest(receipt_raw),
                "lifecycleSha256": digest(lifecycle_raw), "exportedArtifacts": len(exported)}
    except BaseException as error:
        write_lifecycle(contract, digest(contract_raw), "RETENTION_DEBT",
                        "EXPORT_INTERRUPTED", rootIdentity=lifecycle.get("rootIdentity"),
                        rootIdentities=lifecycle.get("rootIdentities"),
                        rootStorage=lifecycle.get("rootStorage"),
                        failurePredicate=str(error))
        raise
    finally:
        close_locks(descriptors)


def inventory(root: Path) -> tuple[list[dict[str, Any]], dict[str, int]]:
    entries = []; seen: set[tuple[int, int]] = set(); allocated = inodes = 0
    paths = sorted(root.rglob("*"), key=lambda item: item.relative_to(root).as_posix())
    for path in paths:
        info = path.lstat(); relative = path.relative_to(root).as_posix()
        identity = (info.st_dev, info.st_ino)
        if identity not in seen:
            seen.add(identity); allocated += info.st_blocks * 512; inodes += 1
        base = {"path": relative, "device": info.st_dev, "inode": info.st_ino,
                "mode": f"0{stat.S_IMODE(info.st_mode):03o}", "size": info.st_size}
        if stat.S_ISDIR(info.st_mode):
            base["type"] = "directory"
        elif stat.S_ISREG(info.st_mode):
            base.update(type="file", sha256=calculate_stable_hash(path, "disposable_inventory"))
        elif stat.S_ISLNK(info.st_mode):
            base.update(type="symlink", target=os.readlink(path))
        else:
            deny("disposable_inventory_type")
        entries.append(base)
    root_info = root.lstat(); root_identity = (root_info.st_dev, root_info.st_ino)
    if root_identity not in seen:
        allocated += root_info.st_blocks * 512; inodes += 1
    return entries, {"allocatedBytes": allocated, "allocatedInodes": inodes}


def process_observation(root: Path) -> dict[str, Any]:
    references = []; writers = []; failures = []
    for process in sorted(Path("/proc").glob("[0-9]*"), key=lambda item: int(item.name)):
        pid = int(process.name)
        if pid == os.getpid():
            continue
        for label in ("cwd", "root", "exe"):
            try:
                target = Path(os.path.normpath(os.readlink(process / label)))
                if target == root or root in target.parents:
                    references.append({"pid": pid, "kind": label, "path": str(target)})
            except FileNotFoundError:
                continue
            except PermissionError:
                failures.append({"pid": pid, "kind": label})
        try:
            for line in (process / "maps").read_text(errors="replace").splitlines():
                fields = line.split(maxsplit=5)
                if len(fields) != 6 or not fields[5].startswith("/"):
                    continue
                target = Path(os.path.normpath(fields[5].removesuffix(" (deleted)")))
                if target == root or root in target.parents:
                    references.append({"pid": pid, "kind": "maps", "path": str(target)})
        except FileNotFoundError:
            continue
        except PermissionError:
            failures.append({"pid": pid, "kind": "maps"})
        fd_root = process / "fd"
        try:
            descriptors = list(fd_root.iterdir())
        except FileNotFoundError:
            continue
        except PermissionError:
            failures.append({"pid": pid, "kind": "fd"}); continue
        for descriptor in descriptors:
            try:
                target = Path(os.path.normpath(os.readlink(descriptor)))
            except FileNotFoundError:
                continue
            except PermissionError:
                failures.append({"pid": pid, "kind": "fd-entry"}); continue
            if target != root and root not in target.parents:
                continue
            item = {"pid": pid, "kind": "fd", "path": str(target)}
            references.append(item)
            try:
                flags_line = next(line for line in (process / "fdinfo" / descriptor.name).read_text().splitlines()
                                  if line.startswith("flags:"))
                flags = int(flags_line.split()[1], 8)
                if flags & os.O_ACCMODE in {os.O_WRONLY, os.O_RDWR}:
                    writers.append(item)
            except (FileNotFoundError, PermissionError, StopIteration, ValueError):
                failures.append({"pid": pid, "kind": "fdinfo"})
    return {"complete": not failures, "references": references,
            "writers": writers, "failures": failures}


def validate_no_processes(root: Path) -> dict[str, Any]:
    observed = process_observation(root)
    require(observed["complete"], "disposable_process_observation_incomplete")
    require(not observed["references"], "disposable_process_reference")
    require(not observed["writers"], "disposable_process_writer")
    return observed


def _process_start_ticks(pid: int) -> int:
    raw = (Path("/proc") / str(pid) / "stat").read_text()
    closing = raw.rfind(") ")
    require(closing >= 0, "disposable_consumer_identity")
    fields = raw[closing + 2:].split()
    require(len(fields) > 19, "disposable_consumer_identity")
    try:
        return int(fields[19])
    except ValueError:
        deny("disposable_consumer_identity")


def _installed_observer(path: Path, expected: str, report_path: Path,
                        report_sha256: str, *, durable: bool) -> dict[str, Any]:
    require(path == PRIVILEGED_OBSERVER_PATH and is_digest(expected),
            "disposable_privileged_observer_identity")
    if durable:
        require(expected == DURABLE_PRIVILEGED_OBSERVER_SHA256,
                "disposable_privileged_observer_identity")
        expected_kind = DURABLE_PRIVILEGED_INSTALLATION_KIND
        expected_installer = DURABLE_PRIVILEGED_INSTALLER_SHA256
    elif expected == PRIVILEGED_OBSERVER_SHA256:
        expected_kind = "A838BD33_BUILDER_OBSERVER_INSTALLATION"
        expected_installer = PRIVILEGED_INSTALLER_SHA256
    else:
        require(expected == DURABLE_PRIVILEGED_OBSERVER_SHA256,
                "disposable_privileged_observer_identity")
        expected_kind = DURABLE_PRIVILEGED_INSTALLATION_KIND
        expected_installer = DURABLE_PRIVILEGED_INSTALLER_SHA256
    report, _ = stable_json(report_path, report_sha256,
                            "disposable_privileged_observer_installation")
    helper = report.get("helper")
    require(set(report) == {"schemaVersion", "kind", "state", "installerSha256", "helper",
                            "createdDirectories", "sudoersChanged"} and
            report.get("schemaVersion") == 1 and
            report.get("kind") == expected_kind and
            report.get("state") in {"INSTALLED", "UPGRADED", "RECOVERED"} and
            report.get("installerSha256") == expected_installer and
            report.get("sudoersChanged") is False and
            isinstance(report.get("createdDirectories"), list) and
            isinstance(helper, dict) and
            set(helper) == {"path", "sha256", "device", "inode", "uid", "gid", "mode"} and
            helper.get("path") == str(path) and helper.get("sha256") == expected and
            helper.get("uid") == 0 and helper.get("gid") == 0 and helper.get("mode") == "0500" and
            type(helper.get("device")) is int and type(helper.get("inode")) is int and
            helper["device"] > 0 and helper["inode"] > 0,
            "disposable_privileged_observer_installation")
    return helper


def _durable_observer_profile(contract: dict[str, Any], lifecycle: dict[str, Any]) -> bool:
    storage = lifecycle.get("rootStorage")
    return bool(isinstance(storage, dict) and
                storage.get("policySha256") == DURABLE_ROOT_POLICY_SHA256 and
                storage.get("rootClass") == DURABLE_ROOT_CLASS and
                storage.get("retention") == DURABLE_ROOT_RETENTION and
                storage.get("parentPath") == str(Path(contract["disposableRoot"]).parent))


def _attested_observer(mechanism: Any, installed: dict[str, Any]) -> None:
    """Bind the helper's runtime identity to the compact installation receipt."""
    require(isinstance(mechanism, dict) and
            set(mechanism) == {"path", "sha256", "identity", "ancestors", "interpreter"},
            "disposable_privileged_attestation")
    identity = mechanism.get("identity")
    require(mechanism.get("path") == installed["path"] and
            mechanism.get("sha256") == installed["sha256"] and
            isinstance(identity, dict) and
            set(identity) == {"device", "inode", "uid", "gid", "mode", "type", "size",
                              "mtimeNs", "ctimeNs"} and
            identity.get("device") == installed["device"] and
            identity.get("inode") == installed["inode"] and
            identity.get("uid") == installed["uid"] and
            identity.get("gid") == installed["gid"] and
            identity.get("mode") == installed["mode"] and
            identity.get("type") == "regular" and
            isinstance(mechanism.get("ancestors"), list) and mechanism["ancestors"] and
            isinstance(mechanism.get("interpreter"), dict),
            "disposable_privileged_attestation")


def _lock_binding(contract: dict[str, Any], descriptors: list[int]) -> list[dict[str, Any]]:
    result = []
    for key, descriptor in zip(("lifecycle", "writer"), descriptors):
        info = os.fstat(descriptor)
        raw = os.pread(descriptor, 4097, 0)
        require(len(raw) <= 4096 and stat.S_ISREG(info.st_mode) and
                stat.S_IMODE(info.st_mode) == 0o600 and info.st_nlink == 1,
                "disposable_lock_identity")
        result.append({"path": contract["locks"][key], "device": info.st_dev,
                       "inode": info.st_ino, "sha256": digest(raw)})
    return result


def privileged_process_observation(args: argparse.Namespace, contract: dict[str, Any],
                                   contract_raw: bytes, lifecycle: dict[str, Any],
                                   lifecycle_raw: bytes, descriptors: list[int],
                                   phase: str,
                                   recovery: dict[str, Any] | None = None) -> dict[str, Any]:
    observer = getattr(args, "process_observer", None)
    observer_sha = getattr(args, "process_observer_sha256", None)
    installation = getattr(args, "process_observer_installation_report", None)
    installation_sha = getattr(args, "process_observer_installation_report_sha256", None)
    durable = _durable_observer_profile(contract, lifecycle)
    legacy_privileged = contract["generationId"] == PRIVILEGED_GENERATION
    if not durable and not legacy_privileged:
        require(observer is None and observer_sha is None and
                installation is None and installation_sha is None,
                "disposable_privileged_observer_scope")
        return validate_no_processes(Path(contract["disposableRoot"]))
    identity_recovery = (isinstance(recovery, dict) and
                         recovery.get("failurePredicate") ==
                         "disposable_privileged_observer_identity")
    if identity_recovery:
        require(observer_sha is None and
                recovery.get("authenticatedProcessObserverSha256") ==
                DURABLE_PRIVILEGED_OBSERVER_SHA256,
                "disposable_identity_recovery_manual_observer_sha")
        observer_sha = DURABLE_PRIVILEGED_OBSERVER_SHA256
    require(observer is not None and observer_sha is not None and
            installation is not None and installation_sha is not None,
            "disposable_privileged_observer_required")
    mechanism = _installed_observer(observer, observer_sha, installation, installation_sha,
                                    durable=durable)
    command_name = (DURABLE_PRIVILEGED_OBSERVER_COMMAND if durable else
                    PRIVILEGED_OBSERVER_COMMAND)
    maximum = 300 if phase == "PREPARE" else 60
    request = {
        "schemaVersion": 1, "kind": "DISPOSABLE_BUILDER_PROC_REQUEST", "phase": phase,
        "generationId": contract["generationId"], "targetCommit": contract["targetCommit"],
        "contractSha256": digest(contract_raw), "lifecycleSha256": digest(lifecycle_raw),
        "contract": contract_raw.decode(), "lifecycle": lifecycle_raw.decode(),
        "nonce": secrets.token_hex(32),
        "consumer": {"pid": os.getpid(), "startTicks": _process_start_ticks(os.getpid())},
        "root": lifecycle["rootIdentity"], "worktree": contract["worktreePath"],
        "locks": _lock_binding(contract, descriptors), "maxAgeSeconds": maximum,
    }
    admission = closure_admission_authority(
        args, contract, contract_raw, lifecycle)
    if admission is not None:
        request["admission"] = admission
    if (lifecycle.get("state") == "RETENTION_DEBT" and
            lifecycle.get("failurePredicate") in {
                "disposable_privileged_observer_execution",
                "disposable_privileged_observer_identity"}):
        require(isinstance(recovery, dict),
                "disposable_retirement_recovery_consumption_required")
        request["retirementRecovery"] = recovery
    continuation = load_authority_continuation(
        args, contract, contract_raw, lifecycle, lifecycle_raw)
    if continuation is not None:
        request["authorityContinuation"] = continuation[1].decode()
        request["authorityContinuationAuthority"] = file_authority(
            args.authority_continuation, digest(continuation[1]),
            "disposable_authority_continuation")
    request_raw = canonical(request)
    command = ["/usr/bin/sudo", "-n", "--", "/usr/bin/python3", "-I", "-B", "-E", "-s",
               str(observer), command_name]
    result = subprocess.run(command, input=request_raw, capture_output=True, check=False)
    if result.returncode != 0:
        try:
            refusal = json.loads(result.stdout)
        except (UnicodeDecodeError, json.JSONDecodeError):
            refusal = None
        if (isinstance(refusal, dict) and canonical(refusal) == result.stdout and
                set(refusal) == {"schemaVersion", "kind", "state", "predicate"} and
                refusal.get("schemaVersion") == 1 and
                refusal.get("kind") == "CAPACITY_PROC_OBSERVATION_ERROR" and
                refusal.get("state") == "DENY" and
                isinstance(refusal.get("predicate"), str) and
                refusal["predicate"].replace("_", "").isalnum()):
            sys.stderr.write("disposable_privileged_observer_denial:" +
                             refusal["predicate"] + "\n")
    require(result.returncode == 0, "disposable_privileged_observer_execution")
    require(len(result.stdout) <= 4 * 1024 * 1024 and not result.stderr,
            "disposable_privileged_observer_output")
    try:
        attestation = json.loads(result.stdout)
    except (UnicodeDecodeError, json.JSONDecodeError):
        deny("disposable_privileged_observer_output")
    require(canonical(attestation) == result.stdout,
            "disposable_privileged_observer_output")
    observation = attestation.get("observation")
    _attested_observer(attestation.get("mechanism"), mechanism)
    now = time.time_ns()
    captured = attestation.get("capturedAtNs")
    finished = attestation.get("finishedAtNs")
    require(attestation.get("schemaVersion") == 1 and
            attestation.get("kind") == "DISPOSABLE_BUILDER_PROC_ATTESTATION" and
            attestation.get("state") == "COMPLETE" and attestation.get("phase") == phase and
            attestation.get("requestSha256") == digest(request_raw) and
            attestation.get("nonce") == request["nonce"] and
            attestation.get("generationId") == contract["generationId"] and
            attestation.get("targetCommit") == contract["targetCommit"] and
            attestation.get("contractSha256") == digest(contract_raw) and
            attestation.get("lifecycleSha256") == digest(lifecycle_raw) and
            attestation.get("candidatePaths") == [contract["disposableRoot"]] and
            attestation.get("consumer") == request["consumer"] and
            attestation.get("administrativeExecution") == {
                "mode": "AUTHENTICATED_SUDO", "uid": contract["ownerUid"],
                "gid": contract["groupGid"], "user": pwd.getpwuid(contract["ownerUid"]).pw_name,
                "commandSha256": digest(("/usr/bin/python3 -I -B -E -s " +
                    str(observer) + " " + command_name).encode())} and
            isinstance(captured, int) and isinstance(finished, int) and
            0 <= captured <= finished <= now and now - captured <= maximum * 1_000_000_000 and
            isinstance(observation, dict) and observation.get("complete") is True and
            observation.get("references") == [] and observation.get("activeWriters") == [] and
            observation.get("failures", []) == [],
            "disposable_privileged_attestation")
    # Bind the exact bytes used for the decision into the intent/receipt.
    return {"kind": "PRIVILEGED", "phase": phase,
            "requestSha256": digest(request_raw), "attestationSha256": digest(result.stdout),
            "helperSha256": mechanism["sha256"], "capturedAtNs": captured,
            "finishedAtNs": finished, "complete": True, "references": [],
            "writers": [], "failures": []}


def validate_export_receipt(contract: dict[str, Any], expected: str) -> dict[str, Any]:
    path = Path(contract["custodyRoot"]) / "disposable-builder.export-receipt.private.json"
    receipt, _ = stable_json(path, expected, "disposable_export_receipt")
    require(receipt.get("schemaVersion") == 1 and
            receipt.get("kind") == "DISPOSABLE_BUILDER_EXPORT" and
            receipt.get("generationId") == contract["generationId"],
            "disposable_export_receipt_schema")
    for item in receipt.get("artifacts", []):
        stable_file_hash(Path(item["path"]), item["sha256"],
                         "disposable_exported_artifact", mode=0o600)
    return receipt


AUTHORITY_CONTINUATION_KIND = "DISPOSABLE_BUILDER_AUTHORITY_CONTINUATION_V1"
CAPACITY_AUTHORITY_CONTINUATION_KIND = (
    "DISPOSABLE_BUILDER_CAPACITY_AUTHORITY_CONTINUATION_V1")
AUTHORITY_CONTINUATION_NAME = "disposable-builder.authority-continuation.private.json"
AUTHORITY_RECORD_KEYS = {"path", "sha256", "device", "inode", "uid", "gid", "mode", "size"}
CLOSURE_SUCCESSION_NAME = "disposable-builder.closure-succession.private.json"
CLOSURE_SUCCESSION_V2_NAME = "disposable-builder.closure-succession-v2.private.json"
V4_PRIVILEGED_OBSERVER_SHA256 = "49c5f6f04bb4bcc6c76b008cbc6b52d93616779b44e0bbf46a18c07cd2ffdd74"
V4_PRIVILEGED_INSTALLER_SHA256 = "e51d7cfb55dc37275cf74898d913aca8f7bb777ab85032d502a0e31d57cb44b4"
V4_PRIVILEGED_INSTALLATION_KIND = "DISPOSABLE_BUILDER_DURABLE_PROC_V4_INSTALLATION"
V4_LIFECYCLE_SHA256 = "969468c89da5fe07889d5a50aa5093d38ce4ef7d52f3404fdd42d52ef5e2f503"


def authority_continuation_path(contract: dict[str, Any]) -> Path:
    return Path(contract["custodyRoot"]) / AUTHORITY_CONTINUATION_NAME


def materialize_authority_continuation(args: argparse.Namespace) -> dict[str, Any]:
    """Seal the applicable historical authority without replacing its bytes."""
    contract, contract_raw = contract_from_args(args)
    lifecycle, lifecycle_raw = read_lifecycle(contract, args.lifecycle_sha256)
    canonical_contract = canonical(contract)
    receipt_path = Path(contract["custodyRoot"]) / "disposable-builder.export-receipt.private.json"
    require(lifecycle.get("contractSha256") == digest(contract_raw) and
            lifecycle.get("state") == "EXPORTED" and
            lifecycle.get("event") == "AUTHORITY_EXPORTED" and
            is_digest(lifecycle.get("exportReceiptSha256")),
            "disposable_authority_continuation_lifecycle")
    receipt = validate_export_receipt(contract, lifecycle["exportReceiptSha256"])
    common = {
        "schemaVersion": 1, "state": "SEALED_FOR_PRIVILEGED_OBSERVER",
        "generationId": contract["generationId"], "targetCommit": contract["targetCommit"],
        "lifecycle": file_authority(
            lifecycle_path(contract), digest(lifecycle_raw), "disposable_authority_lifecycle"),
        "exportReceipt": file_authority(
            receipt_path, lifecycle["exportReceiptSha256"], "disposable_authority_export"),
        "observerCommand": DURABLE_PRIVILEGED_OBSERVER_COMMAND,
        "automaticSubstitution": False,
    }
    if contract_raw != canonical_contract:
        require(lifecycle.get("outcome") == "FAILED" and
                receipt.get("outcome") == "FAILED" and
                receipt.get("contractSha256") == digest(contract_raw),
                "disposable_authority_continuation_export")
        value = {**common, "kind": AUTHORITY_CONTINUATION_KIND,
            "historicalContract": file_authority(
                args.contract, digest(contract_raw), "disposable_authority_contract"),
            "canonicalProjectionSha256": digest(canonical_contract)}
        historical_key = "historicalContractSha256"
        historical_sha = digest(contract_raw)
    else:
        require(contract.get("schemaVersion") == 2 and
                lifecycle.get("outcome") == "SUCCESS" and
                receipt.get("outcome") == "SUCCESS" and
                receipt.get("contractSha256") == digest(contract_raw),
                "disposable_capacity_continuation_lifecycle")
        admission = closure_admission_authority(args, contract, contract_raw, lifecycle)
        require(isinstance(admission, dict), "disposable_capacity_continuation_admission")
        capacity_path = Path(contract["custodyRoot"]) / "capacity-contract.private.json"
        capacity, capacity_raw = stable_json(
            capacity_path, admission["capacityContract"]["sha256"],
            "disposable_capacity_continuation_capacity")
        report_path = Path(admission["report"]["path"])
        report, report_raw = stable_json(
            report_path, admission["report"]["sha256"],
            "disposable_capacity_continuation_admission")
        require(canonical(report) == report_raw and capacity_raw != canonical(capacity),
                "disposable_capacity_continuation_not_required")
        value = {**common, "kind": CAPACITY_AUTHORITY_CONTINUATION_KIND,
            "releaseId": contract["releaseId"],
            "contract": file_authority(
                args.contract, digest(contract_raw), "disposable_capacity_continuation_contract"),
            "admissionReport": file_authority(
                report_path, digest(report_raw), "disposable_capacity_continuation_admission"),
            "historicalCapacity": file_authority(
                capacity_path, digest(capacity_raw), "disposable_capacity_continuation_capacity"),
            "canonicalProjectionSha256": digest(canonical(capacity))}
        historical_key = "historicalCapacitySha256"
        historical_sha = digest(capacity_raw)
    raw = canonical(value); output = authority_continuation_path(contract)
    if output.exists() or output.is_symlink():
        stable_bytes(output, digest(raw), "disposable_authority_continuation", mode=0o600)
    else:
        exclusive_bytes(output, raw, "disposable_authority_continuation")
    return {"state": value["state"], "authorityContinuationSha256": digest(raw),
            historical_key: historical_sha,
            "canonicalProjectionSha256": value["canonicalProjectionSha256"]}


def load_authority_continuation(args: argparse.Namespace, contract: dict[str, Any],
                                contract_raw: bytes, lifecycle: dict[str, Any],
                                lifecycle_raw: bytes) -> tuple[dict[str, Any], bytes] | None:
    path = getattr(args, "authority_continuation", None)
    expected = getattr(args, "authority_continuation_sha256", None)
    canonical_contract = canonical(contract)
    capacity_variant = False
    capacity_raw = b""
    capacity: dict[str, Any] = {}
    if contract_raw == canonical_contract and contract.get("schemaVersion") == 2:
        admission = closure_admission_authority(args, contract, contract_raw, lifecycle)
        require(isinstance(admission, dict), "disposable_capacity_continuation_admission")
        capacity, capacity_raw = stable_json(
            Path(contract["custodyRoot"]) / "capacity-contract.private.json",
            admission["capacityContract"]["sha256"],
            "disposable_capacity_continuation_capacity")
        capacity_variant = capacity_raw != canonical(capacity)
    if contract_raw == canonical_contract and not capacity_variant:
        require(path is None and expected is None,
                "disposable_authority_continuation_unexpected")
        return None
    require(path == authority_continuation_path(contract) and is_digest(expected),
            "disposable_authority_continuation_required")
    value, raw = stable_json(path, expected, "disposable_authority_continuation")
    required = ({"schemaVersion", "kind", "state", "generationId", "targetCommit",
                 "releaseId", "contract", "admissionReport", "historicalCapacity",
                 "canonicalProjectionSha256", "lifecycle", "exportReceipt",
                 "observerCommand", "automaticSubstitution"}
                if capacity_variant else
                {"schemaVersion", "kind", "state", "generationId", "targetCommit",
                 "historicalContract", "canonicalProjectionSha256", "lifecycle",
                 "exportReceipt", "observerCommand", "automaticSubstitution"})
    require(set(value) == required and value.get("schemaVersion") == 1 and
            value.get("kind") == (CAPACITY_AUTHORITY_CONTINUATION_KIND
                                  if capacity_variant else AUTHORITY_CONTINUATION_KIND) and
            value.get("state") == "SEALED_FOR_PRIVILEGED_OBSERVER" and
            value.get("generationId") == contract["generationId"] and
            value.get("targetCommit") == contract["targetCommit"] and
            value.get("canonicalProjectionSha256") == digest(
                canonical(capacity) if capacity_variant else canonical_contract) and
            value.get("observerCommand") == DURABLE_PRIVILEGED_OBSERVER_COMMAND and
            value.get("automaticSubstitution") is False,
            "disposable_authority_continuation_schema")
    bindings = ((
        ("contract", args.contract, digest(contract_raw)),
        ("admissionReport", Path(admission["report"]["path"]),
         lifecycle.get("admission", {}).get("reportSha256")),
        ("historicalCapacity", Path(contract["custodyRoot"]) /
         "capacity-contract.private.json", digest(capacity_raw)),
        ("lifecycle", lifecycle_path(contract), digest(lifecycle_raw)),
        ("exportReceipt", Path(contract["custodyRoot"]) /
         "disposable-builder.export-receipt.private.json", lifecycle.get("exportReceiptSha256")),
    ) if capacity_variant else (
        ("historicalContract", args.contract, digest(contract_raw)),
        ("lifecycle", lifecycle_path(contract), digest(lifecycle_raw)),
        ("exportReceipt", Path(contract["custodyRoot"]) /
         "disposable-builder.export-receipt.private.json", lifecycle.get("exportReceiptSha256")),
    ))
    for key, authority_path, authority_sha in bindings:
        item = value.get(key)
        require(isinstance(item, dict) and set(item) == AUTHORITY_RECORD_KEYS and
                item.get("path") == str(authority_path) and item.get("sha256") == authority_sha,
                "disposable_authority_continuation_binding")
        require(file_authority(authority_path, authority_sha,
                               "disposable_authority_continuation_binding") == item,
                "disposable_authority_continuation_binding")
    require(lifecycle.get("contractSha256") == digest(contract_raw) and
            lifecycle.get("state") == "EXPORTED" and
            lifecycle.get("outcome") == ("SUCCESS" if capacity_variant else "FAILED") and
            (not capacity_variant or value.get("releaseId") == contract.get("releaseId")),
            "disposable_authority_continuation_lifecycle")
    return value, raw


def closure_succession_path(contract: dict[str, Any], *, successor: bool = False) -> Path:
    return Path(contract["custodyRoot"]) / (
        CLOSURE_SUCCESSION_V2_NAME if successor else CLOSURE_SUCCESSION_NAME)


def authenticate_historical_executor_target(path: Path, expected_sha: str,
                                            authority_version: str,
                                            contract: dict[str, Any]) -> None:
    """Bind successor custody bytes to the executor in the admitted target."""
    if authority_version == "nominal":
        return
    repository = Path(contract["repository"]).resolve(strict=True)
    target_executor = git_bytes(
        repository, "show",
        f"{contract['targetCommit']}:scripts/disposable-builder-lifecycle.py")
    require(stable_bytes(
        path, expected_sha, "disposable_closure_succession_historical", mode=0o600
    ) == target_executor,
        "disposable_closure_succession_historical_target_binding")


def _validate_closure_succession_value(
        value: dict[str, Any], raw: bytes, contract: dict[str, Any], contract_raw: bytes,
        lifecycle: dict[str, Any], lifecycle_raw: bytes, admission: dict[str, Any] | None,
        *, helper_sha: str, installer_sha: str, installation_kind: str,
        successor: Path | None = None, successor_sha: str | None = None) -> None:
    required = {"schemaVersion", "kind", "state", "generationId", "releaseId",
                "targetCommit", "contractSha256", "lifecycleSha256",
                "historicalExecutor", "successorExecutor", "admission",
                "helperSha256", "installerSha256", "installationKind",
                "automaticSubstitution"}
    require(set(value) == required and canonical(value) == raw and
            value.get("schemaVersion") == 1 and
            value.get("kind") == "DISPOSABLE_BUILDER_V2_CLOSURE_SUCCESSION_V1" and
            value.get("state") == "SEALED_FOR_V2_PRIVILEGED_CLOSURE" and
            value.get("generationId") == contract["generationId"] and
            value.get("releaseId") == contract.get("releaseId", contract["generationId"]) and
            value.get("targetCommit") == contract["targetCommit"] and
            value.get("contractSha256") == digest(contract_raw) and
            value.get("lifecycleSha256") == digest(lifecycle_raw) and
            value.get("helperSha256") == helper_sha and
            value.get("installerSha256") == installer_sha and
            value.get("installationKind") == installation_kind and
            value.get("automaticSubstitution") is False and
            value.get("admission") == admission,
            "disposable_closure_succession_binding")
    historical_item = value.get("historicalExecutor")
    successor_item = value.get("successorExecutor")
    historical = Path(str(historical_item.get("path", "")))
    custody = Path(contract["custodyRoot"])
    historical_version = versioned_custody_authority(
        historical, custody, "execution-controls", "disposable-builder-lifecycle.py",
        "disposable_closure_succession_historical")
    admission_version = versioned_custody_authority(
        Path(str(admission.get("report", {}).get("path", ""))), custody,
        "admission", "admission-report.private.json",
        "disposable_closure_succession_admission")
    require(historical_version == admission_version,
            "disposable_closure_succession_authority_version")
    authenticate_historical_executor_target(
        historical, historical_item.get("sha256", ""), historical_version, contract)
    successor_path = successor or Path(str(successor_item.get("path", "")))
    require(successor_sha is None or successor_item.get("sha256") == successor_sha,
            "disposable_closure_succession_executor")
    for item, authority_path, mode in (
            (historical_item, historical, 0o600), (successor_item, successor_path, 0o644)):
        require(isinstance(item, dict) and set(item) == AUTHORITY_RECORD_KEYS and
                item.get("path") == str(authority_path) and
                file_authority(authority_path, item.get("sha256", ""),
                               "disposable_closure_succession_executor", mode=mode) == item,
                "disposable_closure_succession_executor")


def load_closure_succession(args: argparse.Namespace, contract: dict[str, Any],
                            contract_raw: bytes, lifecycle: dict[str, Any],
                            lifecycle_raw: bytes) -> tuple[dict[str, Any], bytes] | None:
    path = getattr(args, "closure_succession", None)
    expected = getattr(args, "closure_succession_sha256", None)
    if contract.get("schemaVersion") == 1:
        require(path is None and expected is None,
                "disposable_closure_succession_unexpected")
        return None
    nominal_path = closure_succession_path(contract)
    successor_path = closure_succession_path(contract, successor=True)
    require(path in {nominal_path, successor_path} and is_digest(expected),
            "disposable_closure_succession_required")
    value, raw = stable_json(path, expected, "disposable_closure_succession")
    admission = closure_admission_authority(args, contract, contract_raw, lifecycle)
    if path == nominal_path:
        helper_sha = value.get("helperSha256")
        profile = ((V5_PRIVILEGED_OBSERVER_SHA256, V5_PRIVILEGED_INSTALLER_SHA256,
                    V5_PRIVILEGED_INSTALLATION_KIND)
                   if helper_sha == V5_PRIVILEGED_OBSERVER_SHA256 else
                   (DURABLE_PRIVILEGED_OBSERVER_SHA256,
                    DURABLE_PRIVILEGED_INSTALLER_SHA256,
                    DURABLE_PRIVILEGED_INSTALLATION_KIND))
        _validate_closure_succession_value(
            value, raw, contract, contract_raw, lifecycle, lifecycle_raw, admission,
            helper_sha=profile[0], installer_sha=profile[1],
            installation_kind=profile[2],
            successor=Path(__file__).resolve())
        return value, raw
    required_v2 = {"schemaVersion", "kind", "state", "predecessorSuccession",
                   "successorSuccession", "automaticSubstitution"}
    require(set(value) == required_v2 and canonical(value) == raw and
            value.get("schemaVersion") == 1 and
            value.get("kind") == "DISPOSABLE_BUILDER_V2_CLOSURE_SUCCESSION_V2" and
            value.get("state") == "SEALED_FOR_PRIVILEGED_HELPER_SUCCESSION" and
            value.get("automaticSubstitution") is False,
            "disposable_closure_succession_binding")
    predecessor_raw = stable_bytes(
        nominal_path, value.get("predecessorSuccession", {}).get("sha256", ""),
        "disposable_closure_succession_predecessor", mode=0o600)
    require(value.get("predecessorSuccession") == file_authority(
        nominal_path, digest(predecessor_raw), "disposable_closure_succession_predecessor"),
        "disposable_closure_succession_predecessor")
    predecessor = json.loads(predecessor_raw)
    _validate_closure_succession_value(
        predecessor, predecessor_raw, contract, contract_raw, lifecycle, lifecycle_raw, admission,
        helper_sha=V4_PRIVILEGED_OBSERVER_SHA256,
        installer_sha=V4_PRIVILEGED_INSTALLER_SHA256,
        installation_kind=V4_PRIVILEGED_INSTALLATION_KIND,
        successor_sha=V4_LIFECYCLE_SHA256)
    successor_value = value.get("successorSuccession")
    require(isinstance(successor_value, dict), "disposable_closure_succession_binding")
    successor_raw = canonical(successor_value)
    _validate_closure_succession_value(
        successor_value, successor_raw, contract, contract_raw, lifecycle, lifecycle_raw, admission,
        helper_sha=DURABLE_PRIVILEGED_OBSERVER_SHA256,
        installer_sha=DURABLE_PRIVILEGED_INSTALLER_SHA256,
        installation_kind=DURABLE_PRIVILEGED_INSTALLATION_KIND,
        successor=Path(__file__).resolve())
    return value, raw


def materialize_closure_succession(args: argparse.Namespace) -> dict[str, Any]:
    contract, contract_raw = contract_from_args(args)
    require(contract.get("schemaVersion") == 2, "disposable_closure_succession_v2")
    lifecycle, lifecycle_raw = read_lifecycle(contract, args.lifecycle_sha256)
    require(lifecycle.get("state") == "EXPORTED" and
            lifecycle.get("event") == "AUTHORITY_EXPORTED",
            "disposable_closure_succession_lifecycle")
    custody = Path(contract["custodyRoot"])
    historical = args.historical_executor
    require(isinstance(historical, Path) and is_digest(args.historical_executor_sha256),
            "disposable_closure_succession_historical")
    historical_version = versioned_custody_authority(
        historical, custody, "execution-controls", "disposable-builder-lifecycle.py",
        "disposable_closure_succession_historical")
    admission_version = versioned_custody_authority(
        args.admission_report, custody, "admission", "admission-report.private.json",
        "disposable_closure_succession_admission")
    require(historical_version == admission_version,
            "disposable_closure_succession_authority_version")
    authenticate_historical_executor_target(
        historical, args.historical_executor_sha256, historical_version, contract)
    historical_authority = file_authority(
        historical, args.historical_executor_sha256,
        "disposable_closure_succession_historical")
    successor = Path(__file__).resolve()
    successor_sha = calculate_stable_hash(successor, "disposable_closure_succession_successor")
    admission = closure_admission_authority(args, contract, contract_raw, lifecycle)
    value = {"schemaVersion": 1, "kind": "DISPOSABLE_BUILDER_V2_CLOSURE_SUCCESSION_V1",
             "state": "SEALED_FOR_V2_PRIVILEGED_CLOSURE",
             "generationId": contract["generationId"], "releaseId": contract["releaseId"],
             "targetCommit": contract["targetCommit"],
             "contractSha256": digest(contract_raw),
             "lifecycleSha256": digest(lifecycle_raw),
             "historicalExecutor": historical_authority,
             "successorExecutor": file_authority(
                 successor, successor_sha, "disposable_closure_succession_successor",
                 mode=0o644),
             "admission": admission,
             "helperSha256": DURABLE_PRIVILEGED_OBSERVER_SHA256,
             "installerSha256": DURABLE_PRIVILEGED_INSTALLER_SHA256,
             "installationKind": DURABLE_PRIVILEGED_INSTALLATION_KIND,
             "automaticSubstitution": False}
    raw = canonical(value); nominal = closure_succession_path(contract)
    if not nominal.exists() and not nominal.is_symlink():
        exclusive_bytes(nominal, raw, "disposable_closure_succession")
        output = nominal; output_raw = raw; output_state = value["state"]
    else:
        predecessor_value, predecessor_raw = stable_json(
            nominal, calculate_stable_hash(nominal, "disposable_closure_succession_predecessor"),
            "disposable_closure_succession_predecessor")
        _validate_closure_succession_value(
            predecessor_value, predecessor_raw, contract, contract_raw, lifecycle, lifecycle_raw,
            admission, helper_sha=V4_PRIVILEGED_OBSERVER_SHA256,
            installer_sha=V4_PRIVILEGED_INSTALLER_SHA256,
            installation_kind=V4_PRIVILEGED_INSTALLATION_KIND,
            successor_sha=V4_LIFECYCLE_SHA256)
        successor_value = {"schemaVersion": 1,
            "kind": "DISPOSABLE_BUILDER_V2_CLOSURE_SUCCESSION_V2",
            "state": "SEALED_FOR_PRIVILEGED_HELPER_SUCCESSION",
            "predecessorSuccession": file_authority(
                nominal, digest(predecessor_raw), "disposable_closure_succession_predecessor"),
            "successorSuccession": value, "automaticSubstitution": False}
        output_raw = canonical(successor_value)
        output = closure_succession_path(contract, successor=True)
        if output.exists() or output.is_symlink():
            stable_bytes(output, digest(output_raw), "disposable_closure_succession", mode=0o600)
        else:
            exclusive_bytes(output, output_raw, "disposable_closure_succession")
        output_state = successor_value["state"]
    return {"state": output_state, "closureSuccessionSha256": digest(output_raw),
            "closureSuccessionPath": str(output),
            "successorExecutorSha256": successor_sha}


def identity_recovery_succession_path(contract: dict[str, Any]) -> Path:
    return Path(contract["custodyRoot"]) / IDENTITY_RECOVERY_SUCCESSION_NAME


def _identity_recovery_pre_effect(contract: dict[str, Any], lifecycle: dict[str, Any],
                                  intent: dict[str, Any]) -> None:
    custody = Path(contract["custodyRoot"])
    root = Path(contract["disposableRoot"])
    worktree = Path(contract["worktreePath"])
    require(lifecycle.get("state") == "RETENTION_DEBT" and
            lifecycle.get("event") == "RETIREMENT_INTERRUPTED" and
            lifecycle.get("failurePredicate") ==
            "disposable_privileged_observer_identity" and
            lifecycle.get("terminalReceiptSha256") is None and
            not journal_path(contract).exists() and
            not (custody / "disposable-builder.terminal-receipt.private.json").exists(),
            "disposable_identity_recovery_pre_effect")
    require(directory_identity(root) == intent.get("rootIdentity") ==
            lifecycle.get("rootIdentity"), "disposable_identity_recovery_root")
    registration = worktree_registration(Path(contract["repository"]), worktree)
    require(worktree.is_dir() and not worktree.is_symlink() and
            registration is not None and registration.get("HEAD") ==
            contract["targetCommit"] and
            not git(worktree, "status", "--porcelain=v1", "--untracked-files=all"),
            "disposable_identity_recovery_worktree")
    validate_export_receipt(contract, intent["exportReceiptSha256"])


def _historical_closure_succession(path: Path, expected: str,
                                   contract: dict[str, Any], contract_raw: bytes,
                                   intent: dict[str, Any]) -> tuple[dict[str, Any], bytes]:
    value, raw = stable_json(path, expected, "disposable_identity_recovery_predecessor")
    required = {"schemaVersion", "kind", "state", "generationId", "releaseId",
                "targetCommit", "contractSha256", "lifecycleSha256",
                "historicalExecutor", "successorExecutor", "admission",
                "helperSha256", "installerSha256", "installationKind",
                "automaticSubstitution"}
    require(set(value) == required and canonical(value) == raw and
            value.get("schemaVersion") == 1 and
            value.get("kind") == "DISPOSABLE_BUILDER_V2_CLOSURE_SUCCESSION_V1" and
            value.get("state") == "SEALED_FOR_V2_PRIVILEGED_CLOSURE" and
            value.get("generationId") == contract["generationId"] and
            value.get("releaseId") == contract.get("releaseId", contract["generationId"]) and
            value.get("targetCommit") == contract["targetCommit"] and
            value.get("contractSha256") == digest(contract_raw) and
            is_digest(value.get("lifecycleSha256")) and
            value.get("helperSha256") == V5_PRIVILEGED_OBSERVER_SHA256 and
            value.get("installerSha256") == V5_PRIVILEGED_INSTALLER_SHA256 and
            value.get("installationKind") == V5_PRIVILEGED_INSTALLATION_KIND and
            value.get("automaticSubstitution") is False and
            intent.get("closureSuccessionSha256") == digest(raw),
            "disposable_identity_recovery_predecessor")
    for key, mode in (("historicalExecutor", 0o600), ("successorExecutor", 0o644)):
        item = value.get(key)
        require(isinstance(item, dict) and set(item) == AUTHORITY_RECORD_KEYS and
                file_authority(Path(str(item.get("path", ""))), item.get("sha256", ""),
                               "disposable_identity_recovery_predecessor", mode=mode) == item,
                "disposable_identity_recovery_predecessor")
    return value, raw


def materialize_identity_recovery_succession(args: argparse.Namespace) -> dict[str, Any]:
    contract, contract_raw = contract_from_args(args)
    lifecycle, lifecycle_raw = read_lifecycle(contract, args.lifecycle_sha256)
    intent, intent_raw = stable_json(args.intent, args.intent_sha256, "disposable_intent")
    authorization(args, digest(intent_raw))
    _identity_recovery_pre_effect(contract, lifecycle, intent)
    predecessor, predecessor_raw = _historical_closure_succession(
        args.closure_succession, args.closure_succession_sha256,
        contract, contract_raw, intent)
    require(is_digest(args.failed_process_observer_sha256) and
            args.failed_process_observer_sha256 != predecessor["helperSha256"],
            "disposable_identity_recovery_argument_evidence")
    mechanism = _installed_observer(
        args.process_observer, DURABLE_PRIVILEGED_OBSERVER_SHA256,
        args.process_observer_installation_report,
        args.process_observer_installation_report_sha256, durable=True)
    successor = Path(__file__).resolve()
    successor_sha = calculate_stable_hash(successor, "disposable_identity_recovery_executor")
    value = {
        "schemaVersion": 1,
        "kind": "DISPOSABLE_BUILDER_IDENTITY_RECOVERY_SUCCESSION_V1",
        "state": "SEALED_FOR_EXPLICIT_IDENTITY_RECOVERY_AUTHORIZATION",
        "generationId": contract["generationId"],
        "targetCommit": contract["targetCommit"],
        "contractSha256": digest(contract_raw),
        "historicalLifecycleSha256": predecessor["lifecycleSha256"],
        "currentLifecycle": file_authority(
            lifecycle_path(contract), digest(lifecycle_raw),
            "disposable_identity_recovery_lifecycle", mode=0o600),
        "intentSha256": digest(intent_raw),
        "historicalAuthorizationSha256": args.authorization_sha256,
        "predecessorSuccession": file_authority(
            args.closure_succession, digest(predecessor_raw),
            "disposable_identity_recovery_predecessor", mode=0o600),
        "failureEvidence": {
            "predicate": "disposable_privileged_observer_identity",
            "suppliedProcessObserverSha256": args.failed_process_observer_sha256,
            "authenticatedProcessObserverSha256": predecessor["helperSha256"],
        },
        "successorObserver": mechanism,
        "successorExecutor": file_authority(
            successor, successor_sha, "disposable_identity_recovery_executor", mode=0o644),
        "automaticRetry": False,
    }
    raw = canonical(value)
    output = identity_recovery_succession_path(contract)
    require(not output.exists() and not output.is_symlink(),
            "disposable_identity_recovery_succession_exists")
    exclusive_bytes(output, raw, "disposable_identity_recovery_succession")
    return {"state": value["state"], "identityRecoverySuccessionPath": str(output),
            "identityRecoverySuccessionSha256": digest(raw),
            "successorObserverSha256": DURABLE_PRIVILEGED_OBSERVER_SHA256,
            "successorExecutorSha256": successor_sha}


def load_identity_recovery_succession(
        args: argparse.Namespace, contract: dict[str, Any], contract_raw: bytes,
        lifecycle: dict[str, Any], lifecycle_raw: bytes, intent: dict[str, Any],
        intent_raw: bytes) -> tuple[dict[str, Any], bytes]:
    path = getattr(args, "identity_recovery_succession", None)
    expected = getattr(args, "identity_recovery_succession_sha256", None)
    require(path == identity_recovery_succession_path(contract) and is_digest(expected),
            "disposable_identity_recovery_succession_required")
    value, raw = stable_json(path, expected, "disposable_identity_recovery_succession")
    required = {"schemaVersion", "kind", "state", "generationId", "targetCommit",
                "contractSha256", "historicalLifecycleSha256", "currentLifecycle",
                "intentSha256", "historicalAuthorizationSha256",
                "predecessorSuccession", "failureEvidence", "successorObserver",
                "successorExecutor", "automaticRetry"}
    require(set(value) == required and canonical(value) == raw and
            value.get("schemaVersion") == 1 and
            value.get("kind") == "DISPOSABLE_BUILDER_IDENTITY_RECOVERY_SUCCESSION_V1" and
            value.get("state") == "SEALED_FOR_EXPLICIT_IDENTITY_RECOVERY_AUTHORIZATION" and
            value.get("generationId") == contract["generationId"] and
            value.get("targetCommit") == contract["targetCommit"] and
            value.get("contractSha256") == digest(contract_raw) and
            value.get("currentLifecycle") == file_authority(
                lifecycle_path(contract), digest(lifecycle_raw),
                "disposable_identity_recovery_lifecycle", mode=0o600) and
            value.get("intentSha256") == digest(intent_raw) and
            value.get("historicalAuthorizationSha256") == args.authorization_sha256 and
            value.get("automaticRetry") is False,
            "disposable_identity_recovery_succession_binding")
    predecessor_item = value.get("predecessorSuccession")
    predecessor_path = Path(str(predecessor_item.get("path", "")))
    predecessor, predecessor_raw = _historical_closure_succession(
        predecessor_path, predecessor_item.get("sha256", ""), contract, contract_raw, intent)
    evidence = value.get("failureEvidence")
    require(value.get("historicalLifecycleSha256") == predecessor["lifecycleSha256"] and
            predecessor_item == file_authority(
                predecessor_path, digest(predecessor_raw),
                "disposable_identity_recovery_predecessor", mode=0o600) and
            isinstance(evidence, dict) and set(evidence) == {
                "predicate", "suppliedProcessObserverSha256",
                "authenticatedProcessObserverSha256"} and
            evidence.get("predicate") == lifecycle.get("failurePredicate") and
            is_digest(evidence.get("suppliedProcessObserverSha256")) and
            evidence.get("suppliedProcessObserverSha256") !=
            evidence.get("authenticatedProcessObserverSha256") and
            evidence.get("authenticatedProcessObserverSha256") ==
            predecessor["helperSha256"],
            "disposable_identity_recovery_argument_evidence")
    mechanism = value.get("successorObserver")
    require(isinstance(mechanism, dict) and
            mechanism.get("path") == str(PRIVILEGED_OBSERVER_PATH) and
            mechanism.get("sha256") == DURABLE_PRIVILEGED_OBSERVER_SHA256,
            "disposable_identity_recovery_observer")
    successor = value.get("successorExecutor")
    current = Path(__file__).resolve()
    require(successor == file_authority(
        current, successor.get("sha256", ""), "disposable_identity_recovery_executor",
        mode=0o644),
        "disposable_identity_recovery_executor")
    _identity_recovery_pre_effect(contract, lifecycle, intent)
    return value, raw


def prepare(args: argparse.Namespace) -> dict[str, Any]:
    contract, contract_raw = contract_from_args(args)
    lifecycle, lifecycle_raw = read_lifecycle(contract, args.lifecycle_sha256)
    require(lifecycle.get("state") == "EXPORTED", "disposable_prepare_lifecycle")
    validate_export_receipt(contract, lifecycle["exportReceiptSha256"])
    descriptors = acquire_locks(contract)
    try:
        closure_succession = load_closure_succession(
            args, contract, contract_raw, lifecycle, lifecycle_raw)
        root = Path(contract["disposableRoot"])
        require(directory_identity(root) == lifecycle["rootIdentity"], "disposable_root_drift")
        observation = privileged_process_observation(
            args, contract, contract_raw, lifecycle, lifecycle_raw, descriptors, "PREPARE")
        items, usage = inventory(root)
        require(usage["allocatedBytes"] <= contract["budget"]["requiredFreeBytes"] and
                usage["allocatedInodes"] <= contract["budget"]["requiredFreeInodes"],
                "disposable_realized_budget")
        worktree = Path(contract["worktreePath"]); repository = Path(contract["repository"])
        registration = worktree_registration(repository, worktree)
        commands = []
        if worktree.exists() or registration is not None:
            require(worktree.is_dir() and not worktree.is_symlink() and registration is not None and
                    registration.get("HEAD") == contract["targetCommit"],
                    "disposable_worktree_identity")
            require(not git(worktree, "status", "--porcelain=v1", "--untracked-files=all"),
                    "disposable_worktree_dirty")
            commands.append({"ordinal": 1, "kind": "git-worktree-remove", "path": str(worktree),
                             "argv": ["git", "-C", str(repository), "worktree", "remove", str(worktree)]})
        commands.append({"ordinal": len(commands) + 1, "kind": "dispose-root", "path": str(root),
                         "argv": [str(Path(__file__).resolve()), "internal-dispose-root", str(root)]})
        intent = {"schemaVersion": 1, "state": "SEALED_FOR_EXPLICIT_AUTHORIZATION",
                  "generationId": contract["generationId"], "targetCommit": contract["targetCommit"],
                  "contractSha256": digest(contract_raw), "lifecycleSha256": args.lifecycle_sha256,
                  "exportReceiptSha256": lifecycle["exportReceiptSha256"],
                  "rootIdentity": lifecycle["rootIdentity"],
                  "rootStorage": lifecycle.get("rootStorage"), "inventory": items,
                  "usage": usage, "processObservation": observation,
                  "closureSuccessionSha256": (digest(closure_succession[1])
                                                if closure_succession else None),
                  "commands": commands, "automaticRetry": False}
        raw = canonical(intent); output = Path(contract["custodyRoot"]) / "disposable-builder.intent.private.json"
        if output.exists():
            stable_bytes(output, digest(raw), "disposable_intent", mode=0o600)
        else:
            exclusive_bytes(output, raw, "disposable_intent")
        return {"state": intent["state"], "intentSha256": digest(raw),
                "commands": len(commands), **usage}
    finally:
        close_locks(descriptors)


def append_event(path: Path, value: dict[str, Any]) -> None:
    raw = canonical(value)
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        os.write(fd, raw); os.fsync(fd)
    finally:
        os.close(fd)
    fsync_dir(path.parent)


def read_events(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    info = path.lstat()
    require(not path.is_symlink() and stat.S_ISREG(info.st_mode) and
            stat.S_IMODE(info.st_mode) == 0o600, "disposable_journal")
    return [json.loads(line) for line in path.read_text().splitlines() if line]


def entry_matches(path: Path, item: dict[str, Any]) -> bool:
    if not path.exists() and not path.is_symlink():
        return False
    info = path.lstat()
    if (info.st_dev, info.st_ino, f"0{stat.S_IMODE(info.st_mode):03o}", info.st_size) != (
            item["device"], item["inode"], item["mode"], item["size"]):
        return False
    if item["type"] == "directory":
        return stat.S_ISDIR(info.st_mode)
    if item["type"] == "symlink":
        return stat.S_ISLNK(info.st_mode) and os.readlink(path) == item["target"]
    return (stat.S_ISREG(info.st_mode) and
            calculate_stable_hash(path, "disposable_inventory") == item["sha256"])


def validate_inventory(root: Path, sealed: list[dict[str, Any]], *, allow_missing: bool,
                       ignored_prefix: str | None = None) -> None:
    expected = {item["path"]: item for item in sealed
                if ignored_prefix is None or not (item["path"] == ignored_prefix or
                                                   item["path"].startswith(ignored_prefix + "/"))}
    current = {path.relative_to(root).as_posix(): path for path in root.rglob("*")}
    require(not (set(current) - set(expected)), "disposable_inventory_extra")
    if not allow_missing:
        require(set(current) == set(expected), "disposable_inventory_missing")
    for relative, path in current.items():
        require(entry_matches(path, expected[relative]), "disposable_inventory_drift")


def remove_tree_contents(root: Path) -> None:
    paths = sorted(root.rglob("*"), key=lambda item: len(item.relative_to(root).parts), reverse=True)
    for path in paths:
        if path.is_symlink() or not path.is_dir():
            path.unlink()
        else:
            path.rmdir()
    root.rmdir()
    fsync_dir(root.parent)


def authorization(args: argparse.Namespace, intent_sha: str) -> dict[str, Any]:
    value, _ = stable_json(args.authorization, args.authorization_sha256,
                           "disposable_authorization")
    require(set(value) == {"schemaVersion", "decision", "intentSha256", "approvedPaths", "owner"}
            and value.get("schemaVersion") == 1 and value.get("decision") == "AUTHORIZE_ONCE" and
            value.get("intentSha256") == intent_sha and isinstance(value.get("owner"), str) and
            value["owner"].strip(), "disposable_authorization_schema")
    return value


def executor_succession(args: argparse.Namespace, contract: dict[str, Any],
                         contract_raw: bytes, lifecycle_raw: bytes,
                         intent: dict[str, Any], intent_raw: bytes,
                         identity_recovery: tuple[dict[str, Any], bytes] | None = None
                         ) -> tuple[Path, str | None]:
    commands = intent.get("commands")
    require(isinstance(commands, list) and commands,
            "disposable_executor_succession_commands")
    dispose = next((item for item in commands if isinstance(item, dict) and
                    item.get("kind") == "dispose-root"), None)
    require(isinstance(dispose, dict) and isinstance(dispose.get("argv"), list) and
            len(dispose["argv"]) == 3, "disposable_executor_succession_commands")
    historical = Path(str(dispose["argv"][0]))
    successor = Path(__file__).resolve()
    if identity_recovery is not None:
        value, raw = identity_recovery
        binding = value["successorExecutor"]
        require(binding.get("path") == str(successor) and
                stable_file_hash(successor, binding.get("sha256", ""),
                                 "disposable_identity_recovery_executor"),
                "disposable_identity_recovery_executor")
        historical_item = json.loads(stable_bytes(
            Path(value["predecessorSuccession"]["path"]),
            value["predecessorSuccession"]["sha256"],
            "disposable_identity_recovery_predecessor", mode=0o600))[
                "successorExecutor"]
        require(historical_item.get("path") == str(historical) and
                stable_file_hash(historical, historical_item.get("sha256", ""),
                                 "disposable_historical_executor", mode=0o644),
                "disposable_identity_recovery_historical_executor")
        require(getattr(args, "executor_succession", None) is None and
                getattr(args, "executor_succession_sha256", None) is None,
                "disposable_identity_recovery_executor_succession_unexpected")
        return historical, digest(raw)
    if historical == successor:
        require(getattr(args, "executor_succession", None) is None and
                getattr(args, "executor_succession_sha256", None) is None,
                "disposable_executor_succession_unexpected")
        return successor, None
    path = getattr(args, "executor_succession", None)
    expected_sha = getattr(args, "executor_succession_sha256", None)
    require(path == Path(contract["custodyRoot"]) /
            "disposable-builder.executor-succession.private.json" and
            is_digest(expected_sha), "disposable_executor_succession_required")
    value, raw = stable_json(path, expected_sha, "disposable_executor_succession")
    required = {"schemaVersion", "kind", "state", "generationId", "targetCommit",
                "contractSha256", "lifecycleSha256", "intentSha256",
                "authorizationSha256", "historicalExecutor", "successorExecutor",
                "historicalDisposeCommand", "automaticSubstitution"}
    require(set(value) == required and value.get("schemaVersion") == 1 and
            value.get("kind") == "DISPOSABLE_BUILDER_EXECUTOR_SUCCESSION_V1" and
            value.get("state") == "SEALED_FOR_RETIREMENT_RECOVERY" and
            value.get("generationId") == contract["generationId"] and
            value.get("targetCommit") == contract["targetCommit"] and
            value.get("contractSha256") == digest(contract_raw) and
            value.get("lifecycleSha256") == digest(lifecycle_raw) and
            value.get("intentSha256") == digest(intent_raw) and
            value.get("authorizationSha256") == args.authorization_sha256 and
            value.get("historicalDisposeCommand") == dispose and
            value.get("automaticSubstitution") is False,
            "disposable_executor_succession_binding")
    historical_binding = value.get("historicalExecutor")
    successor_binding = value.get("successorExecutor")
    require(isinstance(historical_binding, dict) and
            set(historical_binding) == {"path", "sha256"} and
            historical_binding.get("path") == str(historical) and
            stable_file_hash(historical, historical_binding.get("sha256", ""),
                             "disposable_historical_executor", mode=0o600) and
            isinstance(successor_binding, dict) and
            set(successor_binding) == {"path", "sha256"} and
            successor_binding.get("path") == str(successor) and
            stable_file_hash(successor, successor_binding.get("sha256", ""),
                             "disposable_successor_executor"),
            "disposable_executor_succession_identity")
    require(canonical(value) == raw, "disposable_executor_succession_canonical")
    return historical, digest(raw)


def retirement_recovery_authorization(args: argparse.Namespace, lifecycle: dict[str, Any],
                                      lifecycle_raw: bytes, intent_raw: bytes,
                                      identity_succession_sha: str | None = None
                                      ) -> tuple[dict[str, Any], bytes]:
    value, raw = stable_json(args.retirement_recovery_authorization,
                             args.retirement_recovery_authorization_sha256,
                             "disposable_retirement_recovery_authorization")
    required = {"schemaVersion", "kind", "decision", "authorizationId", "owner",
                "lifecycleSha256", "intentSha256", "authorizationSha256",
                "automaticRetry"}
    identity = lifecycle.get("failurePredicate") == "disposable_privileged_observer_identity"
    if identity:
        required |= {"failurePredicate", "identityRecoverySuccessionSha256"}
    require(set(value) == required and value.get("schemaVersion") == 1 and
            value.get("kind") == "DISPOSABLE_BUILDER_RETIREMENT_RECOVERY_AUTHORIZE_ONCE" and
            value.get("decision") == "AUTHORIZE_ONCE" and
            isinstance(value.get("authorizationId"), str) and value["authorizationId"].strip() and
            isinstance(value.get("owner"), str) and value["owner"].strip() and
            value.get("lifecycleSha256") == digest(lifecycle_raw) and
            value.get("intentSha256") == digest(intent_raw) and
            value.get("authorizationSha256") == args.authorization_sha256 and
            (not identity or
             (value.get("failurePredicate") == lifecycle.get("failurePredicate") and
              value.get("identityRecoverySuccessionSha256") == identity_succession_sha)) and
            value.get("automaticRetry") is False and canonical(value) == raw,
            "disposable_retirement_recovery_authorization_binding")
    return value, raw


def consume_retirement_recovery(args: argparse.Namespace, contract: dict[str, Any],
                                lifecycle: dict[str, Any], lifecycle_raw: bytes,
                                intent_raw: bytes, executor_succession_sha: str,
                                identity_succession_sha: str | None = None
                                ) -> tuple[dict[str, Any], str]:
    value, raw = retirement_recovery_authorization(
        args, lifecycle, lifecycle_raw, intent_raw, identity_succession_sha)
    auth_sha = digest(raw)
    custody = Path(contract["custodyRoot"])
    path = custody / f"disposable-builder.retirement-recovery-consumption.{auth_sha}.private.json"
    require(not path.exists() and not path.is_symlink(),
            "disposable_retirement_recovery_authorization_consumed")
    require(not journal_path(contract).exists() and
            not (custody / "disposable-builder.terminal-receipt.private.json").exists(),
            "disposable_retirement_recovery_pre_effect")
    consumption = {"schemaVersion": 1,
        "kind": "DISPOSABLE_BUILDER_RETIREMENT_RECOVERY_CONSUMED_V1",
        "generationId": contract["generationId"], "targetCommit": contract["targetCommit"],
        "lifecycleSha256": digest(lifecycle_raw), "intentSha256": digest(intent_raw),
        "authorizationSha256": auth_sha,
        "historicalAuthorizationSha256": args.authorization_sha256,
        "executorSuccessionSha256": executor_succession_sha,
        "authorizationId": value["authorizationId"], "owner": value["owner"],
        "automaticRetry": False}
    if identity_succession_sha is not None:
        consumption["failurePredicate"] = lifecycle["failurePredicate"]
        consumption["identityRecoverySuccessionSha256"] = identity_succession_sha
    consumption_raw = canonical(consumption)
    exclusive_bytes(path, consumption_raw, "disposable_retirement_recovery_consumption")
    return {**value, "consumptionSha256": digest(consumption_raw),
            "executorSuccessionSha256": executor_succession_sha,
            **({"authenticatedProcessObserverSha256": DURABLE_PRIVILEGED_OBSERVER_SHA256}
               if identity_succession_sha is not None else {})}, digest(consumption_raw)


def expected_commands(contract: dict[str, Any], intent: dict[str, Any],
                      executor: Path | None = None) -> list[dict[str, Any]]:
    root = Path(contract["disposableRoot"])
    worktree = Path(contract["worktreePath"])
    repository = Path(contract["repository"])
    relative = worktree.relative_to(root).as_posix()
    sealed = intent.get("inventory")
    require(isinstance(sealed, list), "disposable_intent_inventory")
    had_worktree = any(isinstance(item, dict) and
                       (item.get("path") == relative or
                        str(item.get("path", "")).startswith(relative + "/"))
                       for item in sealed)
    result = []
    if had_worktree:
        result.append({"ordinal": 1, "kind": "git-worktree-remove", "path": str(worktree),
                       "argv": ["git", "-C", str(repository), "worktree", "remove", str(worktree)]})
    result.append({"ordinal": len(result) + 1, "kind": "dispose-root", "path": str(root),
                   "argv": [str(executor or Path(__file__).resolve()),
                            "internal-dispose-root", str(root)]})
    return result


def residue_commands(contract: dict[str, Any]) -> list[dict[str, Any]]:
    worktree = Path(contract["worktreePath"])
    residue = worktree / RESIDUE_FILE
    directory = worktree / RESIDUE_DIRECTORY
    return [
        {"ordinal": 1, "kind": "remove-bytecode", "path": str(residue),
         "argv": ["/usr/bin/rm", "--", str(residue)]},
        {"ordinal": 2, "kind": "remove-bytecode-directory", "path": str(directory),
         "argv": ["/usr/bin/rmdir", "--", str(directory)]},
    ]


def residue_entry(path: Path, expected_type: str, predicate: str) -> dict[str, Any]:
    before = path.lstat()
    require(not path.is_symlink(), predicate)
    if expected_type == "file":
        require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1, predicate)
        sha256 = calculate_stable_hash(path, predicate)
    else:
        require(stat.S_ISDIR(before.st_mode), predicate)
        sha256 = None
    after = path.lstat()
    identity = lambda item: (item.st_dev, item.st_ino, item.st_mode, item.st_size,
                             item.st_mtime_ns, item.st_ctime_ns, item.st_nlink,
                             item.st_uid, item.st_gid)
    require(identity(before) == identity(after), predicate + "_changed")
    return {"path": str(path), "type": expected_type, "device": before.st_dev,
            "inode": before.st_ino, "ownerUid": before.st_uid,
            "groupGid": before.st_gid, "mode": f"0{stat.S_IMODE(before.st_mode):03o}",
            "size": before.st_size, "allocatedBytes": before.st_blocks * 512,
            "nlink": before.st_nlink, "sha256": sha256}


def validate_bytecode_lineage(source: Path, residue: Path, repository: Path,
                              target: str) -> dict[str, Any]:
    source_blob = git_bytes(repository, "show", f"{target}:{RESIDUE_SOURCE}")
    source_raw = stable_bytes(source, digest(source_blob), "disposable_residue_source")
    residue_raw = stable_bytes(residue, calculate_stable_hash(
        residue, "disposable_residue_bytecode"), "disposable_residue_bytecode")
    require(16 <= len(residue_raw) <= 1024 * 1024 and
            residue_raw[:4] == importlib.util.MAGIC_NUMBER,
            "disposable_residue_lineage")
    flags = int.from_bytes(residue_raw[4:8], "little")
    source_info = source.lstat()
    expected_header = ((int(source_info.st_mtime) & 0xffffffff).to_bytes(4, "little") +
                       (len(source_raw) & 0xffffffff).to_bytes(4, "little")
                       if flags == 0 else importlib.util.source_hash(source_raw))
    require(flags in {0, 1, 3} and residue_raw[8:16] == expected_header,
            "disposable_residue_lineage")
    try:
        generated = marshal.loads(residue_raw[16:])
        compiled = compile(source_raw, str(source), "exec", dont_inherit=True, optimize=0)
    except (ValueError, TypeError, EOFError, OverflowError):
        deny("disposable_residue_lineage")
    require(generated == compiled, "disposable_residue_lineage")
    return {"sourceSha256": digest(source_raw), "bytecodeSha256": digest(residue_raw),
            "pythonMagicHex": residue_raw[:4].hex(), "flags": flags}


def residue_git_state(contract: dict[str, Any], *, residue_present: bool) -> dict[str, str]:
    repository = Path(contract["repository"])
    worktree = Path(contract["worktreePath"])
    registration = worktree_registration(repository, worktree)
    require(worktree.is_dir() and not worktree.is_symlink() and registration is not None and
            registration.get("HEAD") == contract["targetCommit"],
            "disposable_residue_worktree")
    head = git(worktree, "rev-parse", "HEAD")
    tree = git(worktree, "rev-parse", "HEAD^{tree}")
    target_tree = git(repository, "rev-parse", f"{contract['targetCommit']}^{{tree}}")
    require(head == contract["targetCommit"] and tree == target_tree,
            "disposable_residue_git_identity")
    status = git_bytes(worktree, "status", "--porcelain=v1", "-z",
                       "--untracked-files=all", "--ignored=matching")
    expected = (f"?? {RESIDUE_FILE}\0".encode() if residue_present else b"")
    require(status == expected, "disposable_residue_git_status")
    return {"head": head, "tree": tree, "statusSha256": digest(status)}


def observe_residue(contract: dict[str, Any], *, residue_present: bool,
                    directory_present: bool, sealed: dict[str, Any] | None = None) -> dict[str, Any]:
    worktree = Path(contract["worktreePath"])
    source = worktree / RESIDUE_SOURCE
    directory = worktree / RESIDUE_DIRECTORY
    residue = worktree / RESIDUE_FILE
    git_state = residue_git_state(contract, residue_present=residue_present)
    require(source.is_file() and not source.is_symlink(), "disposable_residue_source")
    source_entry = residue_entry(source, "file", "disposable_residue_source")
    require((source_entry["ownerUid"], source_entry["groupGid"]) ==
            (contract["ownerUid"], contract["groupGid"]), "disposable_residue_source_owner")
    directory_entry = residue_entry(directory, "directory", "disposable_residue_directory") if directory_present else None
    residue_item = residue_entry(residue, "file", "disposable_residue_file") if residue_present else None
    if directory_present:
        require((directory_entry["ownerUid"], directory_entry["groupGid"]) ==
                (contract["ownerUid"], contract["groupGid"]), "disposable_residue_directory_owner")
        expected_children = [residue] if residue_present else []
        require(list(directory.iterdir()) == expected_children, "disposable_residue_directory_scope")
    else:
        require(not directory.exists() and not directory.is_symlink(),
                "disposable_residue_directory_absence")
    if residue_present:
        require((residue_item["ownerUid"], residue_item["groupGid"]) ==
                (contract["ownerUid"], contract["groupGid"]), "disposable_residue_file_owner")
        lineage = validate_bytecode_lineage(source, residue, Path(contract["repository"]),
                                            contract["targetCommit"])
    else:
        require(not residue.exists() and not residue.is_symlink(), "disposable_residue_file_absence")
        lineage = sealed["lineage"] if sealed is not None else None
    observation = validate_no_processes(worktree)
    result = {"git": git_state, "source": source_entry, "directory": directory_entry,
              "residue": residue_item, "lineage": lineage,
              "processObservation": observation}
    if sealed is not None:
        require(result["git"]["head"] == sealed["git"]["head"] and
                result["git"]["tree"] == sealed["git"]["tree"] and
                (not residue_present or
                 result["git"]["statusSha256"] == sealed["git"]["statusSha256"]),
                "disposable_residue_sealed_drift_git")
        require(result["source"] == sealed["source"],
                "disposable_residue_sealed_drift_source")
        if residue_present:
            for key in ("directory", "residue", "lineage"):
                require(result[key] == sealed[key],
                        "disposable_residue_sealed_drift_" + key)
        elif directory_present:
            stable_directory_keys = ("path", "type", "device", "inode", "ownerUid",
                                     "groupGid", "mode", "nlink", "sha256")
            require(all(result["directory"][key] == sealed["directory"][key]
                        for key in stable_directory_keys),
                    "disposable_residue_sealed_drift_directory")
    return result


def prepare_residue(args: argparse.Namespace) -> dict[str, Any]:
    contract, contract_raw = contract_from_args(args)
    lifecycle, _ = read_lifecycle(contract, args.lifecycle_sha256)
    require(lifecycle.get("state") == "EXPORTED" and lifecycle.get("event") == "AUTHORITY_EXPORTED" and
            lifecycle.get("outcome") == "FAILED" and
            lifecycle.get("contractSha256") == digest(contract_raw),
            "disposable_residue_lifecycle")
    validate_export_receipt(contract, lifecycle["exportReceiptSha256"])
    descriptors = acquire_locks(contract)
    try:
        sealed = observe_residue(contract, residue_present=True, directory_present=True)
        intent = {"schemaVersion": 1, "state": "SEALED_FOR_EXPLICIT_AUTHORIZATION",
                  "kind": "DISPOSABLE_BUILDER_BYTECODE_RESIDUE",
                  "generationId": contract["generationId"],
                  "targetCommit": contract["targetCommit"],
                  "contractSha256": digest(contract_raw),
                  "lifecycleSha256": args.lifecycle_sha256,
                  "exportReceiptSha256": lifecycle["exportReceiptSha256"],
                  "sealedObservation": sealed,
                  "physicalInventory": [sealed[key] for key in ("source", "directory", "residue")],
                  "commands": residue_commands(contract),
                  "automaticRetry": False}
        raw = canonical(intent)
        output = Path(contract["custodyRoot"]) / "disposable-builder.residue-intent.private.json"
        if output.exists() or output.is_symlink():
            stable_bytes(output, digest(raw), "disposable_residue_intent", mode=0o600)
        else:
            exclusive_bytes(output, raw, "disposable_residue_intent")
        return {"state": intent["state"], "intentSha256": digest(raw),
                "commands": len(intent["commands"]),
                "residueSha256": sealed["residue"]["sha256"]}
    finally:
        close_locks(descriptors)


def residue_events(path: Path, commands: list[dict[str, Any]]) -> list[dict[str, Any]]:
    events = read_events(path)
    require(all(isinstance(item, dict) and item.get("ordinal") in {1, 2} and
                item.get("event") in {"ATTEMPT", "RESULT", "VERIFIED"}
                for item in events), "disposable_residue_journal")
    for command in commands:
        ordinal_events = [item for item in events if item["ordinal"] == command["ordinal"]]
        names = [item["event"] for item in ordinal_events]
        require(names in ([], ["ATTEMPT"], ["ATTEMPT", "RESULT"],
                          ["ATTEMPT", "RESULT", "VERIFIED"]),
                "disposable_residue_journal")
        if ordinal_events:
            require(ordinal_events[0] == {"event": "ATTEMPT", "ordinal": command["ordinal"],
                    "kind": command["kind"], "path": command["path"], "argv": command["argv"]},
                    "disposable_residue_journal")
        if len(ordinal_events) >= 2:
            result = ordinal_events[1]
            normal_keys = {"event", "ordinal", "exitCode", "stdoutSha256", "stderrSha256"}
            reconciled_keys = normal_keys | {"resultSource"}
            require(frozenset(result) in {frozenset(normal_keys), frozenset(reconciled_keys)} and
                    result["event"] == "RESULT" and result["ordinal"] == command["ordinal"] and
                    type(result["exitCode"]) is int and
                    is_digest(result["stdoutSha256"]) and is_digest(result["stderrSha256"]),
                    "disposable_residue_journal")
            if "resultSource" in result:
                require(result["resultSource"] == "RECONCILED_ABSENCE" and
                        result["exitCode"] == 0 and
                        result["stdoutSha256"] == digest(b"") and
                        result["stderrSha256"] == digest(b""),
                        "disposable_residue_journal")
        if len(ordinal_events) == 3:
            require(ordinal_events[2] == {"event": "VERIFIED", "ordinal": command["ordinal"],
                                         "absent": True}, "disposable_residue_journal")
    require(events == sorted(events, key=lambda item: (item["ordinal"],
            {"ATTEMPT": 0, "RESULT": 1, "VERIFIED": 2}[item["event"]])),
            "disposable_residue_journal")
    return events


def execute_residue(args: argparse.Namespace) -> dict[str, Any]:
    contract, contract_raw = contract_from_args(args)
    lifecycle, _ = read_lifecycle(contract, args.lifecycle_sha256)
    require(lifecycle.get("state") == "EXPORTED" and lifecycle.get("event") == "AUTHORITY_EXPORTED" and
            lifecycle.get("outcome") == "FAILED" and
            lifecycle.get("contractSha256") == digest(contract_raw),
            "disposable_residue_lifecycle")
    intent, intent_raw = stable_json(args.intent, args.intent_sha256,
                                     "disposable_residue_intent")
    require(intent.get("schemaVersion") == 1 and
            intent.get("state") == "SEALED_FOR_EXPLICIT_AUTHORIZATION" and
            intent.get("kind") == "DISPOSABLE_BUILDER_BYTECODE_RESIDUE" and
            intent.get("generationId") == contract["generationId"] and
            intent.get("targetCommit") == contract["targetCommit"] and
            intent.get("contractSha256") == digest(contract_raw) and
            intent.get("lifecycleSha256") == args.lifecycle_sha256 and
            intent.get("exportReceiptSha256") == lifecycle.get("exportReceiptSha256") and
            intent.get("physicalInventory") == [intent.get("sealedObservation", {}).get(key)
                                                 for key in ("source", "directory", "residue")] and
            intent.get("commands") == residue_commands(contract),
            "disposable_residue_intent_binding")
    auth = authorization(args, digest(intent_raw))
    commands = residue_commands(contract)
    require(auth["approvedPaths"] == [item["path"] for item in commands],
            "disposable_residue_authorization_scope")
    validate_export_receipt(contract, intent["exportReceiptSha256"])
    receipt_path = Path(contract["custodyRoot"]) / "disposable-builder.residue-receipt.private.json"
    journal = Path(contract["custodyRoot"]) / "disposable-builder.residue-journal.private.jsonl"
    descriptors = acquire_locks(contract)
    try:
        if receipt_path.exists() or receipt_path.is_symlink():
            receipt, receipt_raw = stable_json(receipt_path, calculate_stable_hash(
                receipt_path, "disposable_residue_receipt"), "disposable_residue_receipt")
            journal_raw = stable_bytes(journal, receipt.get("journalSha256", ""),
                                       "disposable_residue_journal", mode=0o600)
            events = residue_events(journal, commands)
            reconciled = [item["ordinal"] for item in events
                          if item.get("resultSource") == "RECONCILED_ABSENCE"]
            expected_receipt = {
                "schemaVersion": 1, "kind": "DISPOSABLE_BUILDER_BYTECODE_RESIDUE",
                "state": "COMPLETED", "generationId": contract["generationId"],
                "contractSha256": digest(contract_raw),
                "lifecycleSha256": args.lifecycle_sha256,
                "exportReceiptSha256": intent["exportReceiptSha256"],
                "intentSha256": digest(intent_raw),
                "authorizationSha256": args.authorization_sha256,
                "journalSha256": digest(journal_raw),
                "attemptedCommands": 2, "completedCommands": 2,
                "reconciledOrdinals": reconciled,
                "removedPaths": [item["path"] for item in commands],
                "worktreePreserved": True, "automaticRetry": False,
            }
            require(receipt == expected_receipt and len(events) == 6 and
                    all(not Path(item["path"]).exists() and
                        not Path(item["path"]).is_symlink() for item in commands),
                    "disposable_residue_terminal_replay")
            observe_residue(contract, residue_present=False, directory_present=False,
                            sealed=intent["sealedObservation"])
            return {"state": "COMPLETED", "receiptSha256": digest(receipt_raw),
                    "journalSha256": receipt["journalSha256"], "replayed": True}
        events = residue_events(journal, commands)
        sealed = intent.get("sealedObservation")
        require(isinstance(sealed, dict), "disposable_residue_intent_binding")
        for command in commands:
            ordinal = command["ordinal"]
            current = [item for item in events if item["ordinal"] == ordinal]
            target = Path(command["path"])
            if len(current) == 3:
                require(not target.exists() and not target.is_symlink(),
                        "disposable_residue_verified_drift")
                continue
            if len(current) == 2:
                require(current[1]["exitCode"] == 0 and
                        not target.exists() and not target.is_symlink(),
                        "disposable_residue_result_drift")
                append_event(journal, {"event": "VERIFIED", "ordinal": ordinal, "absent": True})
                events = residue_events(journal, commands)
                continue
            file_present = Path(commands[0]["path"]).exists()
            directory_present = Path(commands[1]["path"]).exists()
            target_absent = not target.exists() and not target.is_symlink()
            if len(current) == 1 and target_absent:
                observe_residue(contract, residue_present=file_present,
                                directory_present=directory_present, sealed=sealed)
                require(not target.exists() and not target.is_symlink(),
                        "disposable_residue_reconciliation_drift")
                append_event(journal, {"event": "RESULT", "ordinal": ordinal,
                                       "exitCode": 0, "stdoutSha256": digest(b""),
                                       "stderrSha256": digest(b""),
                                       "resultSource": "RECONCILED_ABSENCE"})
                append_event(journal, {"event": "VERIFIED", "ordinal": ordinal,
                                       "absent": True})
                events = residue_events(journal, commands)
                continue
            require(target.exists() and not target.is_symlink(),
                    "disposable_residue_attempt_ambiguous")
            observe_residue(contract, residue_present=file_present,
                            directory_present=directory_present, sealed=sealed)
            if not current:
                append_event(journal, {"event": "ATTEMPT", "ordinal": ordinal,
                                       "kind": command["kind"], "path": command["path"],
                                       "argv": command["argv"]})
            result = subprocess.run(command["argv"], capture_output=True)
            append_event(journal, {"event": "RESULT", "ordinal": ordinal,
                                   "exitCode": result.returncode,
                                   "stdoutSha256": digest(result.stdout),
                                   "stderrSha256": digest(result.stderr)})
            require(result.returncode == 0 and not target.exists() and not target.is_symlink(),
                    "disposable_residue_command")
            append_event(journal, {"event": "VERIFIED", "ordinal": ordinal, "absent": True})
            events = residue_events(journal, commands)
        observe_residue(contract, residue_present=False, directory_present=False,
                        sealed=sealed)
        require(len(events) == 6, "disposable_residue_completion")
        reconciled = [item["ordinal"] for item in events
                      if item.get("resultSource") == "RECONCILED_ABSENCE"]
        receipt = {"schemaVersion": 1, "kind": "DISPOSABLE_BUILDER_BYTECODE_RESIDUE",
                   "state": "COMPLETED", "generationId": contract["generationId"],
                   "contractSha256": digest(contract_raw),
                   "lifecycleSha256": args.lifecycle_sha256,
                   "exportReceiptSha256": intent["exportReceiptSha256"],
                   "intentSha256": digest(intent_raw),
                   "authorizationSha256": args.authorization_sha256,
                   "journalSha256": digest(journal.read_bytes()),
                   "attemptedCommands": 2, "completedCommands": 2,
                   "reconciledOrdinals": reconciled,
                   "removedPaths": [item["path"] for item in commands],
                   "worktreePreserved": True, "automaticRetry": False}
        receipt_raw = canonical(receipt)
        exclusive_bytes(receipt_path, receipt_raw, "disposable_residue_receipt")
        return {"state": "COMPLETED", "receiptSha256": digest(receipt_raw),
                "journalSha256": receipt["journalSha256"],
                "attemptedCommands": 2, "completedCommands": 2}
    finally:
        close_locks(descriptors)


def execute(args: argparse.Namespace) -> dict[str, Any]:
    contract, contract_raw = contract_from_args(args)
    lifecycle, lifecycle_raw = read_lifecycle(contract, args.lifecycle_sha256)
    require(lifecycle.get("state") in {"EXPORTED", "RETENTION_DEBT", "SANITIZED"},
            "disposable_execute_lifecycle")
    if lifecycle.get("state") == "SANITIZED":
        require(getattr(args, "identity_recovery_succession", None) is None and
                getattr(args, "retirement_recovery_authorization", None) is None,
                "disposable_retirement_recovery_replay")
    intent, intent_raw = stable_json(args.intent, args.intent_sha256, "disposable_intent")
    require(intent.get("state") == "SEALED_FOR_EXPLICIT_AUTHORIZATION" and
            intent.get("generationId") == contract["generationId"] and
            intent.get("contractSha256") == digest(contract_raw) and
            intent.get("exportReceiptSha256") == lifecycle.get("exportReceiptSha256") and
            intent.get("rootStorage") == lifecycle.get("rootStorage"),
            "disposable_intent_binding")
    identity_recovery_requested = (
        lifecycle.get("state") == "RETENTION_DEBT" and
        lifecycle.get("failurePredicate") == "disposable_privileged_observer_identity")
    identity_recovery = (load_identity_recovery_succession(
        args, contract, contract_raw, lifecycle, lifecycle_raw, intent, intent_raw)
        if identity_recovery_requested else None)
    closure_succession = (load_closure_succession(
        args, contract, contract_raw, lifecycle, lifecycle_raw)
        if lifecycle.get("state") != "SANITIZED" and not identity_recovery_requested else None)
    closure_succession_sha = (
        identity_recovery[0]["predecessorSuccession"]["sha256"]
        if identity_recovery is not None else
        (digest(closure_succession[1]) if closure_succession is not None else None))
    if lifecycle.get("state") != "SANITIZED":
        require(intent.get("closureSuccessionSha256") == closure_succession_sha,
                "disposable_closure_succession_intent")
    auth = authorization(args, digest(intent_raw))
    command_executor, executor_succession_sha = executor_succession(
        args, contract, contract_raw, lifecycle_raw, intent, intent_raw,
        identity_recovery)
    commands = intent.get("commands")
    require(isinstance(commands, list) and
            commands == expected_commands(contract, intent, command_executor) and
            auth["approvedPaths"] == [item["path"] for item in commands],
            "disposable_authorization_scope")
    validate_export_receipt(contract, intent["exportReceiptSha256"])
    if (lifecycle["state"] == "RETENTION_DEBT" and
            lifecycle.get("failurePredicate") in {
                "disposable_privileged_observer_execution",
                "disposable_privileged_observer_identity"}):
        require(lifecycle.get("event") == "RETIREMENT_INTERRUPTED" and
                lifecycle.get("terminalReceiptSha256") is None and
                not journal_path(contract).exists() and
                not (Path(contract["custodyRoot"]) /
                     "disposable-builder.terminal-receipt.private.json").exists(),
                "disposable_retirement_recovery_pre_effect")
    if lifecycle["state"] == "SANITIZED":
        receipt_path = Path(contract["custodyRoot"]) / "disposable-builder.terminal-receipt.private.json"
        receipt_sha = lifecycle.get("terminalReceiptSha256")
        receipt, _ = stable_json(receipt_path, receipt_sha, "disposable_terminal_receipt")
        worktree = Path(contract["worktreePath"]); root = Path(contract["disposableRoot"])
        require(receipt.get("state") == "SANITIZED" and receipt.get("intentSha256") == digest(intent_raw) and
                receipt.get("closureSuccessionSha256") ==
                intent.get("closureSuccessionSha256") and
                not root.exists() and not root.is_symlink() and
                worktree_registration(Path(contract["repository"]), worktree) is None,
                "disposable_terminal_replay")
        return {"state": "SANITIZED", "receiptSha256": receipt_sha,
                "journalSha256": receipt["journalSha256"],
                "lifecycleSha256": args.lifecycle_sha256,
                "attemptedCommands": receipt["attemptedCommands"],
                "completedCommands": receipt["completedCommands"], "replayed": True}
    recovery_requested = (lifecycle.get("state") == "RETENTION_DEBT" and
                          lifecycle.get("failurePredicate") in {
                              "disposable_privileged_observer_execution",
                              "disposable_privileged_observer_identity"})
    descriptors = acquire_locks(contract); root = Path(contract["disposableRoot"])
    journal = journal_path(contract); attempted = completed = 0
    recovery_context = None; recovery_consumption_sha = None; recovery_attempts = []
    try:
        locked_contract, locked_contract_raw = contract_from_args(args)
        locked_lifecycle, locked_lifecycle_raw = read_lifecycle(contract, args.lifecycle_sha256)
        locked_intent, locked_intent_raw = stable_json(
            args.intent, args.intent_sha256, "disposable_intent")
        locked_auth = authorization(args, digest(locked_intent_raw))
        locked_identity_recovery = (load_identity_recovery_succession(
            args, locked_contract, locked_contract_raw, locked_lifecycle,
            locked_lifecycle_raw, locked_intent, locked_intent_raw)
            if identity_recovery_requested else None)
        locked_closure_succession = (load_closure_succession(
            args, locked_contract, locked_contract_raw,
            locked_lifecycle, locked_lifecycle_raw)
            if not identity_recovery_requested else None)
        locked_executor, locked_executor_succession_sha = executor_succession(
            args, locked_contract, locked_contract_raw, locked_lifecycle_raw,
            locked_intent, locked_intent_raw, locked_identity_recovery)
        require(locked_contract_raw == contract_raw and locked_contract == contract and
                locked_lifecycle_raw == lifecycle_raw and locked_lifecycle == lifecycle and
                locked_intent_raw == intent_raw and locked_intent == intent and
                locked_auth == auth and locked_executor == command_executor and
                ((digest(locked_identity_recovery[1])
                  if locked_identity_recovery is not None else None) ==
                 (digest(identity_recovery[1]) if identity_recovery is not None else None)) and
                (identity_recovery_requested or
                 ((digest(locked_closure_succession[1])
                   if locked_closure_succession is not None else None) ==
                  closure_succession_sha)) and
                locked_executor_succession_sha == executor_succession_sha,
                "disposable_retirement_recovery_lifecycle_changed")
        validate_export_receipt(contract, intent["exportReceiptSha256"])
        events = read_events(journal)
        verified = {item["ordinal"] for item in events if item.get("event") == "VERIFIED" and item.get("absent") is True}
        root_attempted = any(item.get("event") == "ATTEMPT" and item.get("kind") == "dispose-root"
                             for item in events)
        worktree = Path(contract["worktreePath"]); repository = Path(contract["repository"])
        worktree_attempted = any(item.get("event") == "ATTEMPT" and
                                 item.get("kind") == "git-worktree-remove" for item in events)
        worktree_absent_after_attempt = (worktree_attempted and not worktree.exists() and
                                         worktree_registration(repository, worktree) is None)
        ignored_prefix = worktree.relative_to(root).as_posix() if any(
            item["kind"] == "git-worktree-remove" and item["ordinal"] in verified
            for item in commands) or worktree_absent_after_attempt else None
        if root.exists():
            require(directory_identity(root) == intent["rootIdentity"], "disposable_root_drift")
            validate_inventory(root, intent["inventory"], allow_missing=root_attempted,
                               ignored_prefix=ignored_prefix)
            if recovery_requested:
                effective_executor_authority_sha = (executor_succession_sha or
                    calculate_stable_hash(Path(__file__).resolve(),
                                          "disposable_successor_executor"))
                executor_succession_sha = effective_executor_authority_sha
                recovery_context, recovery_consumption_sha = consume_retirement_recovery(
                    args, contract, lifecycle, lifecycle_raw, intent_raw,
                    effective_executor_authority_sha,
                    (digest(identity_recovery[1]) if identity_recovery is not None else None))
            execution_observation = privileged_process_observation(
                args, contract, contract_raw, lifecycle, lifecycle_raw, descriptors, "EXECUTE",
                recovery_context)
        else:
            require(root_attempted, "disposable_root_absent_without_attempt")
            execution_observation = {"kind": "TERMINAL_RESUME", "phase": "EXECUTE",
                                     "complete": True, "references": [], "writers": [],
                                     "failures": []}
        for command in commands:
            ordinal = command["ordinal"]
            if ordinal in verified:
                continue
            attempted += 1
            prior_attempt = any(item.get("event") == "ATTEMPT" and item.get("ordinal") == ordinal
                                for item in events)
            if not prior_attempt:
                append_event(journal, {"event": "ATTEMPT", "ordinal": ordinal,
                                       "kind": command["kind"], "path": command["path"],
                                       "argv": command["argv"]})
            if command["kind"] == "git-worktree-remove":
                if worktree.exists() or worktree_registration(repository, worktree) is not None:
                    require(worktree.is_dir() and worktree_registration(repository, worktree) is not None,
                            "disposable_worktree_resume")
                    result = subprocess.run(command["argv"], capture_output=True)
                    append_event(journal, {"event": "RESULT", "ordinal": ordinal,
                                           "exitCode": result.returncode,
                                           "stdoutSha256": digest(result.stdout),
                                           "stderrSha256": digest(result.stderr)})
                    require(result.returncode == 0, "disposable_worktree_remove")
                require(not worktree.exists() and not worktree.is_symlink() and
                        worktree_registration(repository, worktree) is None,
                        "disposable_worktree_remains")
            else:
                if root.exists():
                    validate_inventory(root, intent["inventory"], allow_missing=prior_attempt,
                                       ignored_prefix=worktree.relative_to(root).as_posix())
                    remove_tree_contents(root)
                append_event(journal, {"event": "RESULT", "ordinal": ordinal, "exitCode": 0,
                                       "stdoutSha256": digest(b""), "stderrSha256": digest(b"")})
                require(not root.exists() and not root.is_symlink(), "disposable_root_remains")
            append_event(journal, {"event": "VERIFIED", "ordinal": ordinal, "absent": True})
            completed += 1; events = read_events(journal); verified.add(ordinal)
        require(len(verified) == len(commands) and not root.exists() and
                worktree_registration(repository, worktree) is None,
                "disposable_terminal_absence")
        receipt = {"schemaVersion": 1, "state": "SANITIZED",
                   "generationId": contract["generationId"], "intentSha256": digest(intent_raw),
                   "authorizationSha256": args.authorization_sha256,
                   "journalSha256": digest(journal.read_bytes()),
                   "attemptedCommands": len(commands), "completedCommands": len(commands),
                   "remainingPaths": [], "rootAbsent": True, "worktreeRegistrationAbsent": True,
                   "retiredBytes": intent["usage"]["allocatedBytes"],
                   "retiredInodes": intent["usage"]["allocatedInodes"],
                   "rootStorage": intent.get("rootStorage"),
                   "closureSuccessionSha256": intent.get("closureSuccessionSha256"),
                   "processObservation": execution_observation,
                   **({"retirementRecoveryAuthorizationSha256":
                       args.retirement_recovery_authorization_sha256,
                       "retirementRecoveryConsumptionSha256": recovery_consumption_sha,
                       "executorSuccessionSha256": executor_succession_sha}
                      if recovery_context is not None else {}),
                   "automaticRetry": False}
        receipt_raw = canonical(receipt)
        receipt_path = Path(contract["custodyRoot"]) / "disposable-builder.terminal-receipt.private.json"
        if receipt_path.exists():
            stable_bytes(receipt_path, digest(receipt_raw), "disposable_terminal_receipt", mode=0o600)
        else:
            exclusive_bytes(receipt_path, receipt_raw, "disposable_terminal_receipt")
        lifecycle_raw = write_lifecycle(contract, digest(contract_raw), "SANITIZED",
                                        "CLOSURE_RECORDED", terminalReceiptSha256=digest(receipt_raw),
                                        exportReceiptSha256=intent["exportReceiptSha256"],
                                        rootStorage=intent.get("rootStorage"),
                                        rootAbsent=True, worktreeRegistrationAbsent=True)
        return {"state": "SANITIZED", "receiptSha256": digest(receipt_raw),
                "journalSha256": receipt["journalSha256"],
                "lifecycleSha256": digest(lifecycle_raw),
                "attemptedCommands": len(commands), "completedCommands": len(commands)}
    except BaseException as error:
        if recovery_context is not None:
            recovery_events = read_events(journal)
            recovery_attempts = [item for item in recovery_events
                                 if item.get("event") == "ATTEMPT"]
            attempt = {"schemaVersion": 1,
                "kind": "DISPOSABLE_BUILDER_RETIREMENT_RECOVERY_ATTEMPT_V1",
                "generationId": contract["generationId"],
                "lifecycleSha256": digest(lifecycle_raw),
                "intentSha256": digest(intent_raw),
                "authorizationSha256": args.retirement_recovery_authorization_sha256,
                "consumptionSha256": recovery_consumption_sha,
                "executorSuccessionSha256": executor_succession_sha,
                "outcome": ("DENIED_BEFORE_DISPOSITION" if not recovery_attempts else
                            "INTERRUPTED_AFTER_ATTEMPT"),
                "failurePredicate": str(error),
                "journalAbsent": not journal.exists(),
                "commandsExecuted": len(recovery_attempts),
                "automaticRetry": False}
            attempt_path = (Path(contract["custodyRoot"]) /
                f"disposable-builder.retirement-recovery-attempt."
                f"{args.retirement_recovery_authorization_sha256}.private.json")
            exclusive_bytes(attempt_path, canonical(attempt),
                            "disposable_retirement_recovery_attempt")
        if root.exists() and not (recovery_requested and not recovery_attempts):
            write_lifecycle(contract, digest(contract_raw), "RETENTION_DEBT",
                            "RETIREMENT_INTERRUPTED", rootIdentity=intent.get("rootIdentity"),
                            rootIdentities=lifecycle.get("rootIdentities"),
                            rootStorage=intent.get("rootStorage"),
                            exportReceiptSha256=intent.get("exportReceiptSha256"),
                            failurePredicate=str(error))
        raise
    finally:
        close_locks(descriptors)


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser()
    sub = result.add_subparsers(dest="command", required=True)
    for name in ("open", "export", "materialize-authority-continuation",
                 "materialize-closure-succession",
                 "materialize-identity-recovery-succession", "prepare", "execute",
                 "prepare-residue", "execute-residue"):
        command = sub.add_parser(name)
        command.add_argument("--contract", type=Path, required=True)
        command.add_argument("--contract-sha256", required=True)
        if name == "open":
            command.add_argument("--lifecycle-sha256")
            command.add_argument("--root-policy", type=Path)
            command.add_argument("--root-policy-sha256")
            command.add_argument("--admission-report", type=Path)
            command.add_argument("--admission-report-sha256")
        else:
            command.add_argument("--lifecycle-sha256", required=True)
        if name == "export":
            command.add_argument("--export-request", type=Path, required=True)
            command.add_argument("--export-request-sha256", required=True)
        if name in {"execute", "execute-residue"}:
            command.add_argument("--intent", type=Path, required=True)
            command.add_argument("--intent-sha256", required=True)
            command.add_argument("--authorization", type=Path, required=True)
            command.add_argument("--authorization-sha256", required=True)
        if name in {"prepare", "execute"}:
            command.add_argument("--process-observer", type=Path)
            command.add_argument("--process-observer-sha256")
            command.add_argument("--process-observer-installation-report", type=Path)
            command.add_argument("--process-observer-installation-report-sha256")
            command.add_argument("--authority-continuation", type=Path)
            command.add_argument("--authority-continuation-sha256")
            command.add_argument("--admission-report", type=Path)
            command.add_argument("--admission-report-sha256")
            command.add_argument("--closure-succession", type=Path)
            command.add_argument("--closure-succession-sha256")
        if name == "materialize-closure-succession":
            command.add_argument("--historical-executor", type=Path, required=True)
            command.add_argument("--historical-executor-sha256", required=True)
            command.add_argument("--admission-report", type=Path, required=True)
            command.add_argument("--admission-report-sha256", required=True)
        if name == "materialize-identity-recovery-succession":
            command.add_argument("--intent", type=Path, required=True)
            command.add_argument("--intent-sha256", required=True)
            command.add_argument("--authorization", type=Path, required=True)
            command.add_argument("--authorization-sha256", required=True)
            command.add_argument("--closure-succession", type=Path, required=True)
            command.add_argument("--closure-succession-sha256", required=True)
            command.add_argument("--failed-process-observer-sha256", required=True)
            command.add_argument("--process-observer", type=Path, required=True)
            command.add_argument("--process-observer-installation-report", type=Path,
                                 required=True)
            command.add_argument("--process-observer-installation-report-sha256",
                                 required=True)
        if name == "materialize-authority-continuation":
            command.add_argument("--admission-report", type=Path)
            command.add_argument("--admission-report-sha256")
        if name == "execute":
            command.add_argument("--retirement-recovery-authorization", type=Path)
            command.add_argument("--retirement-recovery-authorization-sha256")
            command.add_argument("--executor-succession", type=Path)
            command.add_argument("--executor-succession-sha256")
            command.add_argument("--identity-recovery-succession", type=Path)
            command.add_argument("--identity-recovery-succession-sha256")
    return result


def main() -> int:
    args = parser().parse_args()
    try:
        value = (open_generation(args) if args.command == "open" else
                 export_generation(args) if args.command == "export" else
                 materialize_authority_continuation(args)
                 if args.command == "materialize-authority-continuation" else
                 materialize_closure_succession(args)
                 if args.command == "materialize-closure-succession" else
                 materialize_identity_recovery_succession(args)
                 if args.command == "materialize-identity-recovery-succession" else
                 prepare(args) if args.command == "prepare" else
                 execute(args) if args.command == "execute" else
                 prepare_residue(args) if args.command == "prepare-residue" else
                 execute_residue(args))
        print(canonical(value).decode(), end="")
        return 0
    except (Denied, OSError, json.JSONDecodeError, subprocess.SubprocessError) as error:
        print(str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
