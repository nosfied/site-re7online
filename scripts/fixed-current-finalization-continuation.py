#!/usr/bin/env python3
"""Canonical continuation wrapper for an already accepted fixed-current finalize.

The wrapper owns the existing deployment lock, passes its authenticated open-file
description as fd 9, and gives the child already-open exclusive stdout/stderr
files.  It never invokes preflight, activate, rollback, readiness, or restart.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from typing import Any, Callable

LOCK_FD = 9
LOCK_ENV = "RE7_DEPLOYMENT_LOCK_HELD"
RUNTIME_CACHE_RELEASE = "immutable-36b94c6d-vps-20261107T165118Z"
RUNTIME_CACHE_TARGET = "36b94c6da7a1f3e07d4a123d0629b35bea48b014"
RUNTIME_CACHE_TRANSACTION = Path(
    "/opt/re7online/backups/converta-persistent/deploy-transactions/"
    "immutable-36b94c6d-vps-20261107T165118Z-api-frontend-6fd93b08-v4-once"
)
RUNTIME_CACHE_INTENT_SHA256 = "6064a4a98ede89bb085b09e4e474048d976aa9cf31a4c0cd03207be18a0c4f7c"
FA10_RUNTIME_CACHE_RELEASE = "immutable-fa10f4f5-external-20261112T233820Z"
FA10_RUNTIME_CACHE_TARGET = "fa10f4f59c9a05328e536dd25a1668c3ba25939e"
FA10_RUNTIME_CACHE_TRANSACTION = Path(
    "/opt/re7online/backups/converta-persistent/deploy-transactions/"
    "immutable-fa10f4f5-external-20261112T233820Z-api-frontend-88a5e8b7-v1-once"
)
FA10_RUNTIME_CACHE_INTENT_SHA256 = "cf22eb0f466b448092e1bebd9bf83279c076cf654b6b00b4e57e725ade3b9bc2"
ED74_RUNTIME_CACHE_RELEASE = "immutable-ed74c483-external-20261115T162015Z"
ED74_RUNTIME_CACHE_TARGET = "ed74c483b35c6cfebbdaa1a0a16e233101c46dd4"
ED74_RUNTIME_CACHE_TRANSACTION = Path(
    "/opt/re7online/backups/converta-persistent/preparations/"
    "immutable-ed74c483-external-20261115T162015Z-api-frontend-worker-"
    "preflight-4e55c9d9-v2/transaction"
)
ED74_RUNTIME_CACHE_INTENT_SHA256 = "250a535c4c756a7fcc087b39a722d5237e04a1150b6720c6b8337cb98d7f5496"
META_DBFIRST_RUNTIME_CACHE_RELEASE = "immutable-41d70b53-external-20261118T214122Z"
META_DBFIRST_RUNTIME_CACHE_TARGET = "41d70b5368bc413ea34ee517b79351d7b8cd526b"
META_DBFIRST_RUNTIME_CACHE_TRANSACTION = Path(
    "/opt/re7online/backups/converta-persistent/deploy-transactions/"
    "immutable-41d70b53-external-20261118T214122Z-api-frontend-41d70b53-v2-once"
)
META_DBFIRST_RUNTIME_CACHE_INTENT_SHA256 = (
    "5fb229f2390fd3fcdcfdd0efe7cb0c69b87df8721bec39568e9ffe46249ea287"
)
RUNTIME_CACHE_RECONCILIATION_KIND = "FIXED_CURRENT_RUNTIME_CACHE_FINALIZE_RECONCILIATION_V1"
RUNTIME_CACHE_RECONCILIATION_KIND_V2 = (
    "FIXED_CURRENT_RUNTIME_CACHE_FINALIZE_RECONCILIATION_V2"
)
RUNTIME_CACHE_RECONCILIATION_KIND_V3 = (
    "FIXED_CURRENT_FAILED_RUNTIME_CACHE_FINALIZE_RECONCILIATION_V3"
)
RUNTIME_CACHE_POLICY_V2 = "NEXT_IMAGE_CACHE_V1"
RELEASES_ROOT = Path("/opt/re7online/releases")
PRIVATE_DATA_OVERLAY = {
    "path": "api-runtime/.data",
    "classification": "PRIVATE_DATA_NEVER_RETIRE",
    "state": "ACTIVE_DEPENDENCY",
    "retirableOn": "NEVER_AUTOMATIC",
}


class Denied(RuntimeError):
    pass


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def stable_regular(path: Path, *, modes: set[int]) -> bytes:
    try:
        before = path.lstat()
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError as error:
        raise Denied(f"input_open:{path.name}") from error
    try:
        opened = os.fstat(fd)
        if (stat.S_ISLNK(before.st_mode) or not stat.S_ISREG(opened.st_mode) or
                (before.st_dev, before.st_ino) != (opened.st_dev, opened.st_ino) or
                (opened.st_uid, opened.st_gid) != (os.geteuid(), os.getegid()) or
                stat.S_IMODE(opened.st_mode) not in modes):
            raise Denied(f"input_identity:{path.name}")
        chunks: list[bytes] = []
        while block := os.read(fd, 1024 * 1024):
            chunks.append(block)
        after = os.fstat(fd)
        identity = lambda value: (value.st_dev, value.st_ino, value.st_size,
                                  value.st_mtime_ns, value.st_ctime_ns)
        if identity(opened) != identity(after):
            raise Denied(f"input_changed:{path.name}")
        return b"".join(chunks)
    finally:
        os.close(fd)


def _sha256_value(value: Any) -> bool:
    return (isinstance(value, str) and len(value) == 64 and
            all(character in "0123456789abcdef" for character in value))


def _argv_value(argv: list[str], flag: str) -> str:
    if argv.count(flag) != 1:
        raise Denied(f"request_finalize_argv:{flag}")
    index = argv.index(flag)
    if index + 1 >= len(argv):
        raise Denied(f"request_finalize_argv:{flag}")
    return argv[index + 1]


def _bound_regular(path: Path, expected_sha256: str) -> bytes:
    if not path.is_absolute() or not _sha256_value(expected_sha256):
        raise Denied("request_recovery_binding")
    raw = stable_regular(path, modes={0o600})
    if sha256(raw) != expected_sha256:
        raise Denied("request_recovery_sha256")
    return raw


def _runtime_cache_arguments(argv: list[str]) -> tuple[str, str] | None:
    path_flag = "--runtime-cache-reconciliation"
    sha_flag = "--runtime-cache-reconciliation-sha256"
    if argv.count(path_flag) != argv.count(sha_flag):
        raise Denied("request_runtime_cache_binding")
    if argv.count(path_flag) == 0:
        return None
    if argv.count(path_flag) != 1:
        raise Denied("request_runtime_cache_binding")
    return _argv_value(argv, path_flag), _argv_value(argv, sha_flag)


def _without_runtime_cache_arguments(argv: list[str]) -> list[str]:
    binding = _runtime_cache_arguments(argv)
    if binding is None:
        return list(argv)
    result = list(argv)
    for flag in ("--runtime-cache-reconciliation-sha256",
                 "--runtime-cache-reconciliation"):
        index = result.index(flag)
        del result[index:index + 2]
    return result


def _runtime_cache_successor(value: dict[str, Any], argv: list[str]) -> tuple[str, str] | None:
    binding = _runtime_cache_arguments(argv)
    if binding is None:
        return None
    path_value, expected_sha256 = binding
    path = Path(path_value)
    raw = _bound_regular(path, expected_sha256)
    try:
        manifest = json.loads(raw)
    except json.JSONDecodeError as error:
        raise Denied("request_runtime_cache_json") from error
    if (isinstance(manifest, dict) and
            manifest.get("kind") == RUNTIME_CACHE_RECONCILIATION_KIND_V2):
        return _runtime_cache_v2_successor(value, argv, manifest)
    if (isinstance(manifest, dict) and
            manifest.get("kind") == RUNTIME_CACHE_RECONCILIATION_KIND_V3):
        return _runtime_cache_v3_successor(value, argv, manifest)
    common = {
        "schemaVersion", "kind", "releaseId", "targetCommit", "transactionRoot",
        "indexSha256", "manifestSha256", "retirementIntentSha256",
        "originalControlPlane", "continuationControlPlane",
        "continuationDriverSha256", "acceptanceSha256",
        "lockSha256", "cacheEntries",
    }
    profiles = {
        FA10_RUNTIME_CACHE_RELEASE: {
            "target": FA10_RUNTIME_CACHE_TARGET,
            "transaction": FA10_RUNTIME_CACHE_TRANSACTION,
            "intentSha256": FA10_RUNTIME_CACHE_INTENT_SHA256,
            "journalAuthority": "negativeJournal",
        },
        ED74_RUNTIME_CACHE_RELEASE: {
            "target": ED74_RUNTIME_CACHE_TARGET,
            "transaction": ED74_RUNTIME_CACHE_TRANSACTION,
            "intentSha256": ED74_RUNTIME_CACHE_INTENT_SHA256,
            "journalAuthority": "acceptanceJournal",
        },
        META_DBFIRST_RUNTIME_CACHE_RELEASE: {
            "target": META_DBFIRST_RUNTIME_CACHE_TARGET,
            "transaction": META_DBFIRST_RUNTIME_CACHE_TRANSACTION,
            "intentSha256": META_DBFIRST_RUNTIME_CACHE_INTENT_SHA256,
            "journalAuthority": "negativeJournal",
        },
    }
    profile = profiles.get(manifest.get("releaseId")) if isinstance(manifest, dict) else None
    required = common | ({profile["journalAuthority"]} if profile is not None else set())
    original = _argv_value(argv, "--control-plane")
    if (not isinstance(manifest, dict) or set(manifest) != required or
            manifest.get("schemaVersion") != 1 or
            manifest.get("kind") != RUNTIME_CACHE_RECONCILIATION_KIND or
            profile is None or
            manifest.get("targetCommit") != profile["target"] or
            manifest.get("transactionRoot") != str(profile["transaction"]) or
            manifest.get("retirementIntentSha256") != profile["intentSha256"] or
            manifest.get("originalControlPlane") != original or
            _argv_value(argv, "--release") != manifest.get("releaseId") or
            _argv_value(argv, "--target") != profile["target"] or
            _argv_value(argv, "--transaction-root") != str(profile["transaction"]) or
            _argv_value(argv, "--generation-retirement-intent-sha256") !=
            profile["intentSha256"] or
            not _sha256_value(manifest.get("continuationDriverSha256")) or
            not isinstance(manifest.get("continuationControlPlane"), str) or
            len(manifest["continuationControlPlane"]) != 40 or
            any(character not in "0123456789abcdef"
                for character in manifest["continuationControlPlane"])):
        raise Denied("request_runtime_cache_scope")
    if manifest["continuationDriverSha256"] != value.get("driverSha256"):
        raise Denied("request_runtime_cache_driver")
    return manifest["continuationControlPlane"], manifest["continuationDriverSha256"]


def _runtime_cache_v2_successor(
        value: dict[str, Any], argv: list[str], manifest: dict[str, Any]
) -> tuple[str, str]:
    required = {
        "schemaVersion", "kind", "cachePolicy", "releaseId", "targetCommit",
        "transactionRoot", "indexSha256", "manifestSha256",
        "runtimeManifestSha256",
        "retirementIntentSha256", "originalControlPlane",
        "continuationControlPlane", "continuationDriverSha256",
        "acceptanceJournal", "acceptanceSha256", "lockSha256", "cacheEntries",
    }
    recovery = value.get("recovery")
    if (isinstance(recovery, dict) and
            isinstance(recovery.get("externalRetirementProfile"), dict)):
        required.add("retirementToolSuccession")
    release = _argv_value(argv, "--release")
    target = _argv_value(argv, "--target")
    transaction = Path(_argv_value(argv, "--transaction-root"))
    original = _argv_value(argv, "--control-plane")
    if (set(manifest) != required or manifest.get("schemaVersion") != 1 or
            manifest.get("cachePolicy") != RUNTIME_CACHE_POLICY_V2 or
            manifest.get("releaseId") != release or
            manifest.get("targetCommit") != target or
            manifest.get("transactionRoot") != str(transaction) or
            manifest.get("originalControlPlane") != original or
            _argv_value(argv, "--runtime-manifest-sha256") !=
            manifest.get("runtimeManifestSha256") or
            _argv_value(argv, "--components") not in {
                "api,frontend", "api,frontend,worker"} or
            _argv_value(argv, "--generation-retirement-intent-sha256") !=
            manifest.get("retirementIntentSha256") or
            manifest.get("continuationDriverSha256") != value.get("driverSha256") or
            not _sha256_value(manifest.get("indexSha256")) or
            not _sha256_value(manifest.get("manifestSha256")) or
            not _sha256_value(manifest.get("acceptanceSha256")) or
            not _sha256_value(manifest.get("lockSha256")) or
            not isinstance(manifest.get("continuationControlPlane"), str) or
            len(manifest["continuationControlPlane"]) != 40 or
            any(character not in "0123456789abcdef"
                for character in manifest["continuationControlPlane"])):
        raise Denied("request_runtime_cache_scope")
    authority = manifest.get("acceptanceJournal")
    if not isinstance(authority, dict) or set(authority) != {"path", "sha256"}:
        raise Denied("request_runtime_cache_journal")
    authority_path = Path(str(authority.get("path", "")))
    authority_raw = _bound_regular(authority_path, str(authority.get("sha256", "")))
    try:
        journal = json.loads(authority_raw)
    except json.JSONDecodeError as error:
        raise Denied("request_runtime_cache_journal") from error
    binding = journal.get("binding") if isinstance(journal, dict) else None
    if (not isinstance(binding, dict) or journal.get("state") != "AWAITING_ACCEPTANCE" or
            journal.get("saveCount") != 0 or
            journal.get("deployedMarkerCreated") is not False or
            journal.get("recoveryAction") is not None or
            journal.get("lockDigest") != manifest["lockSha256"] or
            binding.get("release") != release or binding.get("target") != target or
            binding.get("controlPlane") != original or
            binding.get("components") not in (
                ["api", "frontend"], ["api", "frontend", "worker"]) or
            binding.get("transactionRoot") != str(transaction) or
            binding.get("runtimeManifestSha256") != manifest["runtimeManifestSha256"] or
            binding.get("runtimeManifest") != _argv_value(argv, "--runtime-manifest")):
        raise Denied("request_runtime_cache_journal")
    runtime_manifest = Path(_argv_value(argv, "--runtime-manifest"))
    retirement_intent = Path(_argv_value(argv, "--generation-retirement-intent"))
    if (sha256(stable_regular(runtime_manifest, modes={0o600})) !=
            manifest["runtimeManifestSha256"] or
            sha256(stable_regular(retirement_intent, modes={0o600})) !=
            manifest["retirementIntentSha256"]):
        raise Denied("request_runtime_cache_authority")
    release_root = RELEASES_ROOT / release
    for name, expected in (("index.sha256", manifest["indexSha256"]),
                           ("manifest.json", manifest["manifestSha256"])):
        raw = stable_regular(release_root / name, modes={0o644})
        if sha256(raw) != expected:
            raise Denied("request_runtime_cache_release")
    acceptance = transaction / "acceptance.private.txt"
    lock = Path(value["lockPath"])
    if (sha256(stable_regular(acceptance, modes={0o600})) !=
            manifest["acceptanceSha256"] or
            sha256(stable_regular(lock, modes={0o600})) != manifest["lockSha256"]):
        raise Denied("request_runtime_cache_authority")
    observed = _runtime_cache_v2_inventory(release_root)
    if observed != manifest.get("cacheEntries"):
        raise Denied("request_runtime_cache_inventory")
    return manifest["continuationControlPlane"], manifest["continuationDriverSha256"]


def _runtime_cache_v3_successor(
        value: dict[str, Any], argv: list[str], manifest: dict[str, Any]
) -> tuple[str, str]:
    required = {
        "schemaVersion", "kind", "cachePolicy", "releaseId", "targetCommit",
        "transactionRoot", "indexSha256", "manifestSha256",
        "runtimeManifestSha256", "retirementIntentSha256",
        "originalControlPlane", "controlPlaneTree",
        "consumedControlPlaneExecutionSha256", "originalDriverSha256",
        "continuationControlPlane", "continuationDriverSha256",
        "negativeJournal", "priorRequest", "priorEvidence",
        "acceptanceSha256", "lockSha256", "cacheEntries",
    }
    release = _argv_value(argv, "--release")
    target = _argv_value(argv, "--target")
    transaction = Path(_argv_value(argv, "--transaction-root"))
    original = _argv_value(argv, "--control-plane")
    components = _argv_value(argv, "--components")
    consumed_sha = _argv_value(argv, "--consumed-control-plane-execution-sha256")
    if (set(manifest) != required or manifest.get("schemaVersion") != 1 or
            manifest.get("kind") != RUNTIME_CACHE_RECONCILIATION_KIND_V3 or
            manifest.get("cachePolicy") != RUNTIME_CACHE_POLICY_V2 or
            manifest.get("releaseId") != release or
            manifest.get("targetCommit") != target or
            manifest.get("transactionRoot") != str(transaction) or
            manifest.get("originalControlPlane") != original or
            components not in {"api,frontend", "api,frontend,worker"} or
            manifest.get("controlPlaneTree") !=
            _argv_value(argv, "--control-plane-tree") or
            manifest.get("consumedControlPlaneExecutionSha256") != consumed_sha or
            manifest.get("runtimeManifestSha256") !=
            _argv_value(argv, "--runtime-manifest-sha256") or
            manifest.get("retirementIntentSha256") !=
            _argv_value(argv, "--generation-retirement-intent-sha256") or
            manifest.get("continuationDriverSha256") != value.get("driverSha256") or
            not all(_sha256_value(manifest.get(name)) for name in (
                "indexSha256", "manifestSha256", "acceptanceSha256",
                "lockSha256", "originalDriverSha256")) or
            not isinstance(manifest.get("continuationControlPlane"), str) or
            len(manifest["continuationControlPlane"]) != 40 or
            any(character not in "0123456789abcdef"
                for character in manifest["continuationControlPlane"])):
        raise Denied("request_runtime_cache_failed_scope")

    recovery = value.get("recovery")
    if not isinstance(recovery, dict) or set(recovery) != {
            "priorRequest", "priorRequestSha256", "negativeJournal",
            "negativeJournalSha256", "priorEvidence"}:
        raise Denied("request_runtime_cache_failed_recovery")
    expected_bindings = {
        "priorRequest": {
            "path": recovery["priorRequest"],
            "sha256": recovery["priorRequestSha256"],
        },
        "priorEvidence": recovery["priorEvidence"],
    }
    if any(manifest.get(name) != binding
           for name, binding in expected_bindings.items()):
        raise Denied("request_runtime_cache_failed_recovery")

    negative = manifest["negativeJournal"]
    if (not isinstance(negative, dict) or
            negative.get("sha256") != recovery["negativeJournalSha256"] or
            negative.get("path") == recovery["negativeJournal"]):
        raise Denied("request_runtime_cache_failed_recovery")
    negative_raw = _bound_regular(Path(negative["path"]), negative["sha256"])
    try:
        journal = json.loads(negative_raw)
    except json.JSONDecodeError as error:
        raise Denied("request_runtime_cache_failed_journal") from error
    binding = journal.get("binding") if isinstance(journal, dict) else None
    expected_components = components.split(",")
    if (not isinstance(binding, dict) or journal.get("state") != "FAILED" or
            journal.get("recoveryAction") != "finalize" or
            journal.get("saveCount") != 0 or
            journal.get("deployedMarkerCreated") is not False or
            journal.get("lockDigest") != manifest["lockSha256"] or
            binding.get("release") != release or binding.get("target") != target or
            binding.get("controlPlane") != original or
            binding.get("controlPlaneTree") != manifest["controlPlaneTree"] or
            binding.get("components") != expected_components or
            binding.get("transactionRoot") != str(transaction) or
            binding.get("runtimeManifestSha256") !=
            manifest["runtimeManifestSha256"] or
            binding.get("consumedControlPlaneExecution", {}).get("authoritySha256") !=
            consumed_sha):
        raise Denied("request_runtime_cache_failed_journal")

    prior_binding = manifest["priorRequest"]
    prior_raw = _bound_regular(Path(prior_binding["path"]), prior_binding["sha256"])
    try:
        prior = json.loads(prior_raw)
    except json.JSONDecodeError as error:
        raise Denied("request_runtime_cache_failed_prior") from error
    prior_argv = _without_runtime_cache_arguments(argv)
    if isinstance(prior, dict) and isinstance(prior.get("driver"), str):
        prior_argv[2] = prior["driver"]
    if (not isinstance(prior, dict) or prior.get("action") != "finalize" or
            prior.get("driverSha256") != manifest["originalDriverSha256"] or
            prior.get("transactionRoot") != str(transaction) or
            prior.get("lockPath") != value.get("lockPath") or
            prior.get("finalizeArgv") != prior_argv):
        raise Denied("request_runtime_cache_failed_prior")
    evidence = manifest["priorEvidence"]
    if not isinstance(evidence, dict) or set(evidence) != {"stdout", "stderr", "exit"}:
        raise Denied("request_runtime_cache_failed_evidence")
    evidence_raw: dict[str, bytes] = {}
    for name, authority in evidence.items():
        if not isinstance(authority, dict) or set(authority) != {"path", "sha256"}:
            raise Denied("request_runtime_cache_failed_evidence")
        evidence_raw[name] = _bound_regular(
            Path(str(authority.get("path", ""))), str(authority.get("sha256", "")))
    if (evidence_raw["stderr"] !=
            b"DEPLOY_DENY:runtime_cache_reconciliation_binding\n" or
            evidence_raw["exit"] != b"2\n"):
        raise Denied("request_runtime_cache_failed_evidence")

    runtime_manifest = Path(_argv_value(argv, "--runtime-manifest"))
    retirement_intent = Path(_argv_value(argv, "--generation-retirement-intent"))
    if (sha256(stable_regular(runtime_manifest, modes={0o600})) !=
            manifest["runtimeManifestSha256"] or
            sha256(stable_regular(retirement_intent, modes={0o600})) !=
            manifest["retirementIntentSha256"]):
        raise Denied("request_runtime_cache_failed_authority")
    release_root = RELEASES_ROOT / release
    for name, expected in (("index.sha256", manifest["indexSha256"]),
                           ("manifest.json", manifest["manifestSha256"])):
        if sha256(stable_regular(release_root / name, modes={0o644})) != expected:
            raise Denied("request_runtime_cache_failed_release")
    acceptance = transaction / "acceptance.private.txt"
    lock = Path(value["lockPath"])
    if (sha256(stable_regular(acceptance, modes={0o600})) !=
            manifest["acceptanceSha256"] or
            sha256(stable_regular(lock, modes={0o600})) != manifest["lockSha256"]):
        raise Denied("request_runtime_cache_failed_authority")
    if _runtime_cache_v2_inventory(release_root) != manifest.get("cacheEntries"):
        raise Denied("request_runtime_cache_failed_inventory")
    return manifest["continuationControlPlane"], manifest["continuationDriverSha256"]


def _runtime_cache_v2_inventory(release_root: Path) -> list[dict[str, Any]]:
    cache = release_root / "frontend-runtime/.next/cache"
    try:
        paths = [cache, *sorted(cache.rglob("*"),
                                key=lambda item: item.relative_to(release_root).as_posix())]
    except OSError as error:
        raise Denied("request_runtime_cache_inventory") from error
    if not 2 <= len(paths) <= 256:
        raise Denied("request_runtime_cache_inventory")
    entries: list[dict[str, Any]] = []
    for path in paths:
        try:
            info = path.lstat()
        except OSError as error:
            raise Denied("request_runtime_cache_inventory") from error
        relative = path.relative_to(release_root).as_posix()
        parts = relative.split("/")
        if stat.S_ISLNK(info.st_mode):
            raise Denied("request_runtime_cache_inventory")
        if stat.S_ISDIR(info.st_mode):
            if (stat.S_IMODE(info.st_mode) != 0o755 or relative not in {
                    "frontend-runtime/.next/cache", "frontend-runtime/.next/cache/images"} and
                    (len(parts) != 5 or parts[:4] !=
                     ["frontend-runtime", ".next", "cache", "images"] or
                     not re.fullmatch(r"[A-Za-z0-9_-]{20,96}", parts[4]))):
                raise Denied("request_runtime_cache_inventory")
            entries.append({"path": relative, "type": "directory", "mode": 0o755})
        elif stat.S_ISREG(info.st_mode):
            if (stat.S_IMODE(info.st_mode) != 0o644 or info.st_nlink != 1 or
                    len(parts) != 6 or parts[:4] !=
                    ["frontend-runtime", ".next", "cache", "images"] or
                    not re.fullmatch(r"[A-Za-z0-9_-]{20,96}", parts[4]) or
                    not re.fullmatch(
                        r"[A-Za-z0-9._-]{20,240}\.(?:webp|png|jpeg)", parts[5])):
                raise Denied("request_runtime_cache_inventory")
            raw = stable_regular(path, modes={0o644})
            if len(raw) > 10 * 1024 * 1024:
                raise Denied("request_runtime_cache_inventory")
            entries.append({"path": relative, "type": "file", "mode": 0o644,
                            "size": len(raw), "sha256": sha256(raw)})
        else:
            raise Denied("request_runtime_cache_inventory")
    return entries


def _validate_checkout_driver(value: dict[str, Any], argv: list[str]) -> None:
    driver = Path(value["driver"])
    if driver.name != "converta-deploy.py" or driver.parent.name != "scripts":
        raise Denied("request_driver_checkout")
    if sha256(stable_regular(driver, modes={0o500, 0o600})) != value["driverSha256"]:
        raise Denied("request_driver_sha256")
    repo = driver.parent.parent
    control_plane = _argv_value(argv, "--control-plane")
    successor = _runtime_cache_successor(value, argv)
    expected_head, expected_driver_sha256 = (
        successor if successor is not None else (control_plane, value["driverSha256"])
    )
    commands = {
        "head": ["git", "-C", str(repo), "rev-parse", "HEAD"],
        "tracked": ["git", "-C", str(repo), "ls-files", "--error-unmatch", "--",
                    "scripts/converta-deploy.py"],
        "blob": ["git", "-C", str(repo), "show", f"{expected_head}:scripts/converta-deploy.py"],
        "status": ["git", "-C", str(repo), "status", "--porcelain=v1",
                   "--untracked-files=all"],
    }
    results = {
        name: subprocess.run(command, check=False, capture_output=True)
        for name, command in commands.items()
    }
    if (any(result.returncode for result in results.values()) or
            results["head"].stdout.decode().strip() != expected_head or
            results["tracked"].stdout.decode().strip() != "scripts/converta-deploy.py" or
            results["status"].stdout or
            sha256(results["blob"].stdout) != expected_driver_sha256):
        raise Denied("request_driver_checkout")


def _validate_wrapper_checkout(value: dict[str, Any]) -> None:
    wrapper = Path(value["wrapper"])
    if (wrapper.resolve() != Path(__file__).resolve() or
            wrapper.name != "fixed-current-finalization-continuation.py" or
            wrapper.parent.name != "scripts" or
            sha256(stable_regular(wrapper, modes={0o500, 0o600})) !=
            value["wrapperSha256"]):
        raise Denied("request_wrapper_checkout")
    repo = wrapper.parent.parent
    commands = {
        "head": ["git", "-C", str(repo), "rev-parse", "HEAD"],
        "tracked": ["git", "-C", str(repo), "ls-files", "--error-unmatch", "--",
                    "scripts/fixed-current-finalization-continuation.py"],
        "status": ["git", "-C", str(repo), "status", "--porcelain=v1",
                   "--untracked-files=all"],
    }
    results = {name: subprocess.run(command, check=False, capture_output=True)
               for name, command in commands.items()}
    if (any(result.returncode for result in results.values()) or
            results["tracked"].stdout.decode().strip() !=
            "scripts/fixed-current-finalization-continuation.py" or
            results["status"].stdout):
        raise Denied("request_wrapper_checkout")
    head = results["head"].stdout.decode().strip()
    if head != value["wrapperControlPlane"]:
        raise Denied("request_wrapper_checkout")
    blob = subprocess.run(
        ["git", "-C", str(repo), "show",
         f"{head}:scripts/fixed-current-finalization-continuation.py"],
        check=False, capture_output=True)
    if blob.returncode or sha256(blob.stdout) != value["wrapperSha256"]:
        raise Denied("request_wrapper_checkout")


def _private_data_external_profile(
        value: dict[str, Any], argv: list[str], profile: dict[str, Any]
) -> dict[str, Any]:
    required = {
        "kind", "diagnostic", "originalRetirementTool",
        "successorRetirementTool", "artifactContract",
    }
    allowed = (required, required | {"workerTemporalSuccession"})
    if (set(profile) not in allowed or profile.get("kind") !=
            "PRIVATE_DATA_OVERLAY_CONTRACT_PROPAGATION_V1"):
        raise Denied("request_external_retirement_recovery")
    bindings: dict[str, dict[str, str]] = {}
    binding_names = required - {"kind"}
    if "workerTemporalSuccession" in profile:
        binding_names.add("workerTemporalSuccession")
    for name in binding_names:
        binding = profile.get(name)
        if (not isinstance(binding, dict) or set(binding) != {"path", "sha256"} or
                not isinstance(binding.get("path"), str) or
                not Path(binding["path"]).is_absolute() or
                not _sha256_value(binding.get("sha256"))):
            raise Denied("request_external_retirement_recovery")
        _bound_regular(Path(binding["path"]), binding["sha256"])
        bindings[name] = binding
    recovery = value["recovery"]
    prior_raw = _bound_regular(
        Path(recovery["priorRequest"]), recovery["priorRequestSha256"])
    try:
        prior = json.loads(prior_raw)
        diagnostic = json.loads(_bound_regular(
            Path(bindings["diagnostic"]["path"]),
            bindings["diagnostic"]["sha256"]))
        contract = json.loads(_bound_regular(
            Path(bindings["artifactContract"]["path"]),
            bindings["artifactContract"]["sha256"]))
        worker_temporal = (json.loads(_bound_regular(
            Path(bindings["workerTemporalSuccession"]["path"]),
            bindings["workerTemporalSuccession"]["sha256"]))
            if "workerTemporalSuccession" in bindings else None)
    except json.JSONDecodeError as error:
        raise Denied("request_external_retirement_recovery") from error
    if (not isinstance(prior, dict) or not isinstance(diagnostic, dict) or
            not isinstance(contract, dict) or
            contract.get("privateDataOverlay") != PRIVATE_DATA_OVERLAY or
            diagnostic.get("kind") !=
            "FIXED_CURRENT_PRIVATE_DATA_RETIREMENT_PRE_SAVE_DENIAL_V1" or
            diagnostic.get("outerPredicate") != "external_retirement_verification" or
            diagnostic.get("internalPredicate") !=
            "external_handoff_installation_verification:RELEASE_DENY:"
            "forbidden_release_entry:api-runtime/.data" or
            diagnostic.get("privateDataOverlay") != PRIVATE_DATA_OVERLAY or
            diagnostic.get("zeroSave") is not True):
        raise Denied("request_external_retirement_recovery")
    if (worker_temporal is not None and (
            not isinstance(worker_temporal, dict) or
            worker_temporal.get("schemaVersion") != 1 or
            worker_temporal.get("kind") !=
            "FIXED_CURRENT_AUTHORIZED_P0_WORKER_RESTART_FINALIZE_CONTINUATION_V1" or
            worker_temporal.get("transactionRoot") != value["transactionRoot"] or
            worker_temporal.get("components") != ["api", "worker"] or
            worker_temporal.get("negativeJournal") != {
                "path": value["recovery"]["negativeJournal"],
                "sha256": value["recovery"]["negativeJournalSha256"],
            } or worker_temporal.get("lock") != {
                "path": value["lockPath"], "sha256": sha256(_bound_regular(
                    Path(value["lockPath"]), worker_temporal.get("lock", {}).get(
                        "sha256", ""))),
            })):
        raise Denied("request_external_retirement_recovery")
    original = prior.get("finalizeArgv")
    if not isinstance(original, list):
        raise Denied("request_external_retirement_recovery")
    original_tool = bindings["originalRetirementTool"]
    successor_tool = bindings["successorRetirementTool"]
    if (original_tool != {
            "path": _argv_value(original, "--generation-retirement-tool"),
            "sha256": _argv_value(
                original, "--generation-retirement-tool-sha256")} or
            original_tool != {
                "path": _argv_value(argv, "--generation-retirement-tool"),
                "sha256": _argv_value(
                    argv, "--generation-retirement-tool-sha256")} or
            original_tool == successor_tool):
        raise Denied("request_external_retirement_tool")
    tool = Path(successor_tool["path"])
    if tool.parent != Path(value["wrapper"]).parent:
        raise Denied("request_external_retirement_tool")
    blob = subprocess.run([
        "git", "-C", str(tool.parent.parent), "show",
        f"{value['wrapperControlPlane']}:scripts/generation-retirement.py",
    ], check=False, capture_output=True)
    if blob.returncode or sha256(blob.stdout) != successor_tool["sha256"]:
        raise Denied("request_external_retirement_tool")
    driver = Path(value["driver"])
    driver_blob = subprocess.run([
        "git", "-C", str(driver.parent.parent), "show",
        f"{value['wrapperControlPlane']}:scripts/converta-deploy.py",
    ], check=False, capture_output=True)
    if (driver.parent != Path(value["wrapper"]).parent or
            driver_blob.returncode or sha256(driver_blob.stdout) !=
            value["driverSha256"] or diagnostic.get("successorDriver") != {
                "path": str(driver), "sha256": value["driverSha256"]} or
            diagnostic.get("successorRetirementTool") != successor_tool or
            diagnostic.get("originalRetirementTool") != original_tool or
            diagnostic.get("artifactContract") != bindings["artifactContract"] or
            diagnostic.get("transactionRoot") != value["transactionRoot"] or
            diagnostic.get("components") != ["api", "worker"] or
            diagnostic.get("priorRequestSha256") !=
            value["recovery"]["priorRequestSha256"] or
            diagnostic.get("negativeJournalSha256") !=
            value["recovery"]["negativeJournalSha256"]):
        raise Denied("request_external_retirement_recovery")
    return diagnostic


def _validate_consumed_driver(value: dict[str, Any], argv: list[str]) -> None:
    cache_binding = _runtime_cache_arguments(argv)
    authority_path = Path(_argv_value(argv, "--consumed-control-plane-execution"))
    authority_sha = _argv_value(argv, "--consumed-control-plane-execution-sha256")
    raw = _bound_regular(authority_path, authority_sha)
    try:
        execution = json.loads(raw)
    except json.JSONDecodeError as error:
        raise Denied("request_consumed_driver_json") from error
    required = {"schemaVersion", "kind", "controlCommit", "controlTree", "driver",
                "controlPlaneSuccession", "runtimeManifest", "transactionRoot"}
    if (not isinstance(execution, dict) or set(execution) != required or
            execution.get("schemaVersion") != 1 or
            execution.get("kind") != "CONVERTA_CONSUMED_CONTROL_PLANE_EXECUTION_V1" or
            execution.get("controlCommit") != _argv_value(argv, "--control-plane") or
            execution.get("controlTree") != _argv_value(argv, "--control-plane-tree") or
            execution.get("transactionRoot") != value["transactionRoot"] or
            execution.get("runtimeManifest") != {
                "path": _argv_value(argv, "--runtime-manifest"),
                "sha256": _argv_value(argv, "--runtime-manifest-sha256"),
            }):
        raise Denied("request_consumed_driver_authority")
    for name in ("driver", "controlPlaneSuccession"):
        binding = execution.get(name)
        if (not isinstance(binding, dict) or set(binding) != {"path", "sha256"} or
                not isinstance(binding.get("path"), str) or
                not Path(binding["path"]).is_absolute() or
                not _sha256_value(binding.get("sha256"))):
            raise Denied("request_consumed_driver_authority")
        _bound_regular(Path(binding["path"]), binding["sha256"])
    recovery = value.get("recovery")
    external = (recovery.get("externalRetirementProfile")
                if isinstance(recovery, dict) else None)
    if cache_binding is None:
        if external is not None:
            if not isinstance(external, dict):
                raise Denied("request_external_retirement_recovery")
            diagnostic = _private_data_external_profile(value, argv, external)
            if execution["driver"] != diagnostic.get("originalDriver"):
                raise Denied("request_consumed_driver_binding")
        elif execution["driver"] != {
                "path": value["driver"], "sha256": value["driverSha256"]}:
            raise Denied("request_consumed_driver_binding")
        return
    cache_raw = _bound_regular(Path(cache_binding[0]), cache_binding[1])
    try:
        cache = json.loads(cache_raw)
    except json.JSONDecodeError as error:
        raise Denied("request_consumed_driver_cache") from error
    if external is None:
        if (not isinstance(cache, dict) or
                cache.get("kind") != RUNTIME_CACHE_RECONCILIATION_KIND_V3 or
                execution["driver"].get("sha256") != cache.get("originalDriverSha256") or
                cache.get("continuationDriverSha256") != value["driverSha256"]):
            raise Denied("request_consumed_driver_cache")
        return
    if external.get("kind") == "PRIVATE_DATA_OVERLAY_CONTRACT_PROPAGATION_V1":
        raise Denied("request_external_retirement_recovery")
    prior_raw = _bound_regular(
        Path(recovery["priorRequest"]), recovery["priorRequestSha256"])
    try:
        prior = json.loads(prior_raw)
    except json.JSONDecodeError as error:
        raise Denied("request_external_retirement_recovery") from error
    if not isinstance(external, dict):
        raise Denied("request_external_retirement_recovery")
    prior_cache_authority = external.get("priorCacheAuthority")
    if (not isinstance(prior_cache_authority, dict) or
            set(prior_cache_authority) != {"path", "sha256"}):
        raise Denied("request_external_retirement_recovery")
    prior_cache_raw = _bound_regular(
        Path(prior_cache_authority["path"]), prior_cache_authority["sha256"])
    try:
        prior_cache = json.loads(prior_cache_raw)
    except json.JSONDecodeError as error:
        raise Denied("request_external_retirement_recovery") from error
    if not isinstance(prior, dict):
        raise Denied("request_external_retirement_recovery")
    prior_driver = Path(str(prior.get("driver", "")))
    original_wrapper = external.get("originalWrapper")
    if (not isinstance(original_wrapper, dict) or
            set(original_wrapper) != {"path", "sha256"}):
        raise Denied("request_external_retirement_recovery")
    original_wrapper_raw = _bound_regular(
        Path(original_wrapper["path"]), original_wrapper["sha256"])
    prior_control_plane = (prior_cache.get("continuationControlPlane")
                           if isinstance(prior_cache, dict) else None)
    prior_blob = subprocess.run(
        ["git", "-C", str(prior_driver.parent.parent), "show",
         f"{prior_control_plane}:scripts/converta-deploy.py"],
        check=False, capture_output=True)
    prior_wrapper_blob = subprocess.run(
        ["git", "-C", str(prior_driver.parent.parent), "show",
         f"{prior_control_plane}:scripts/fixed-current-finalization-continuation.py"],
        check=False, capture_output=True)
    if (not isinstance(prior_cache, dict) or
            prior_cache.get("kind") != RUNTIME_CACHE_RECONCILIATION_KIND_V2 or
            prior_cache.get("continuationDriverSha256") !=
            prior.get("driverSha256") or
            prior_blob.returncode or sha256(prior_blob.stdout) !=
            prior.get("driverSha256") or
            prior_wrapper_blob.returncode or
            prior_wrapper_blob.stdout != original_wrapper_raw or
            cache.get("kind") != RUNTIME_CACHE_RECONCILIATION_KIND_V2 or
            cache.get("continuationDriverSha256") != value["driverSha256"] or
            _runtime_cache_successor(value, argv) is None):
        raise Denied("request_consumed_driver_cache")
    successor_tool = external["successorRetirementTool"]
    tool = Path(successor_tool["path"])
    tool_succession = cache.get("retirementToolSuccession")
    if (tool.parent != Path(value["driver"]).parent or
            not isinstance(tool_succession, dict) or
            tool_succession.get("successor") != successor_tool or
            tool_succession.get("original") !=
            external["originalRetirementTool"] or
            tool_succession.get("diagnostic") != external["diagnostic"]):
        raise Denied("request_external_retirement_tool")
    head = value["wrapperControlPlane"]
    blob = subprocess.run(
        ["git", "-C", str(tool.parent.parent), "show",
         f"{head}:scripts/generation-retirement.py"],
        check=False, capture_output=True)
    if blob.returncode or sha256(blob.stdout) != successor_tool["sha256"]:
        raise Denied("request_external_retirement_tool")


def _validate_cache_successor_refresh(
    prior: dict[str, Any], current: dict[str, Any], *, external_retirement: bool = False,
) -> None:
    """Authenticate a new driver against a closed cache authority.

    Only the external-retirement pre-save recovery may recapture cacheEntries.
    The successor checkout and script digest may change; the release, original
    binding and historical journal authority remain sealed.  The normal V2/V3
    validators still authenticate the recaptured inventory against live bytes.
    """
    previous = _runtime_cache_arguments(prior["finalizeArgv"])
    following = _runtime_cache_arguments(current["finalizeArgv"])
    if previous is None or following is None or previous == following:
        raise Denied("request_recovery_prior_binding")
    old_raw = _bound_regular(Path(previous[0]), previous[1])
    new_raw = _bound_regular(Path(following[0]), following[1])
    try:
        old = json.loads(old_raw)
        new = json.loads(new_raw)
    except json.JSONDecodeError as error:
        raise Denied("request_recovery_cache_manifest") from error
    release = old.get("releaseId") if isinstance(old, dict) else None
    if old.get("kind") == RUNTIME_CACHE_RECONCILIATION_KIND_V2:
        journal_authority = "acceptanceJournal"
    else:
        journal_authority = {
        ED74_RUNTIME_CACHE_RELEASE: "acceptanceJournal",
        META_DBFIRST_RUNTIME_CACHE_RELEASE: "negativeJournal",
        }.get(release)
    expected = {
        "schemaVersion", "kind", "releaseId", "targetCommit",
        "transactionRoot", "indexSha256", "manifestSha256",
        "retirementIntentSha256", "originalControlPlane",
        "continuationControlPlane", "continuationDriverSha256",
        "acceptanceSha256", "lockSha256", "cacheEntries",
    }
    if journal_authority is not None:
        expected.add(journal_authority)
    if old.get("kind") == RUNTIME_CACHE_RECONCILIATION_KIND_V2:
        expected |= {"cachePolicy", "runtimeManifestSha256"}
    new_expected = (expected | {"retirementToolSuccession"}
                    if external_retirement else expected)
    if (not isinstance(old, dict) or not isinstance(new, dict) or
            journal_authority is None or new.get("releaseId") != release or
            set(old) != expected or set(new) != new_expected):
        raise Denied("request_recovery_cache_scope")
    refreshable = {"continuationControlPlane", "continuationDriverSha256"}
    if external_retirement:
        refreshable.add("cacheEntries")
    stable = set(old) - refreshable
    if (any(old[key] != new[key] for key in stable) or
            old["continuationDriverSha256"] != prior["driverSha256"] or
            new["continuationDriverSha256"] != current["driverSha256"] or
            old["continuationControlPlane"] == new["continuationControlPlane"] or
            _runtime_cache_successor(current, current["finalizeArgv"]) is None):
        raise Denied("request_recovery_cache_successor")
    # Require the prior committed driver to match the previously authenticated
    # cache successor, rather than trusting the prior request's self-declaration.
    # The current authenticated checkout carries the immutable Git history;
    # the prior checkout may already have completed its own custody lifecycle.
    current_repo = Path(current["driver"]).parent.parent
    committed = subprocess.run(
        ["git", "-C", str(current_repo), "show",
         f"{old['continuationControlPlane']}:scripts/converta-deploy.py"],
        check=False, capture_output=True,
    )
    if (committed.returncode or sha256(committed.stdout) !=
            old["continuationDriverSha256"]):
        raise Denied("request_recovery_historical_driver")


def _validate_finalize_continuation(value: dict[str, Any], argv: list[str]) -> None:
    attempt = value.get("attemptOrdinal")
    if not isinstance(attempt, int) or isinstance(attempt, bool) or not 2 <= attempt <= 99:
        raise Denied("request_attempt_ordinal")
    transaction = Path(value["transactionRoot"])
    outputs = value.get("evidenceOutputs")
    if not isinstance(outputs, dict) or set(outputs) != {"stdout", "stderr", "exit"}:
        raise Denied("request_evidence_outputs")
    output_paths: list[Path] = []
    for name in ("stdout", "stderr", "exit"):
        output = Path(outputs.get(name, ""))
        expected = f"fixed-current-finalize-continuation-attempt-{attempt:02d}.{name}.private.txt"
        if not output.is_absolute() or output.parent != transaction or output.name != expected:
            raise Denied("request_evidence_outputs")
        output_paths.append(output)
    if len(set(output_paths)) != 3:
        raise Denied("request_evidence_outputs")

    recovery = value.get("recovery")
    base_recovery = {
        "priorRequest", "priorRequestSha256", "negativeJournal",
        "negativeJournalSha256", "priorEvidence",
    }
    if (not isinstance(recovery, dict) or
            frozenset(recovery) not in {frozenset(base_recovery),
                                        frozenset(base_recovery | {"externalRetirementProfile"})}):
        raise Denied("request_recovery_schema")
    external_profile = recovery.get("externalRetirementProfile")
    prior_request_path = Path(recovery.get("priorRequest", ""))
    prior_raw = _bound_regular(prior_request_path, recovery.get("priorRequestSha256", ""))
    try:
        prior = json.loads(prior_raw)
    except json.JSONDecodeError as error:
        raise Denied("request_recovery_prior_json") from error
    if not isinstance(prior, dict):
        raise Denied("request_recovery_prior_binding")
    prior_action = prior.get("action")
    prior_required = {"schemaVersion", "action", "lockPath", "transactionRoot",
                      "driver", "driverSha256", "finalizeArgv"}
    if prior_action == "finalize_continuation":
        prior_required |= {"attemptOrdinal", "evidenceOutputs", "recovery"}
    if any(name in prior for name in ("wrapper", "wrapperSha256", "wrapperControlPlane")):
        prior_required |= {"wrapper", "wrapperSha256", "wrapperControlPlane"}
    if (set(prior) != prior_required or prior.get("schemaVersion") != 1 or
            prior_action not in {"finalize", "finalize_continuation"} or
            prior.get("lockPath") != value["lockPath"] or
            prior.get("transactionRoot") != value["transactionRoot"] or
            not isinstance(prior.get("finalizeArgv"), list) or
            prior["finalizeArgv"][:2] != ["/usr/bin/python3", "-B"] or
            prior["finalizeArgv"][3:4] != ["finalize"]):
        raise Denied("request_recovery_prior_binding")
    prior_cache = _runtime_cache_arguments(prior["finalizeArgv"])
    current_cache = _runtime_cache_arguments(argv)
    if current_cache is None:
        current_tail = list(argv)
        if (isinstance(external_profile, dict) and
                external_profile.get("kind") ==
                "PRIVATE_DATA_OVERLAY_CONTRACT_PROPAGATION_V1"):
            if not isinstance(external_profile.get("originalRetirementTool"), dict):
                raise Denied("request_external_retirement_recovery")
        private_recovery = (isinstance(external_profile, dict) and
                            external_profile.get("kind") ==
                            "PRIVATE_DATA_OVERLAY_CONTRACT_PROPAGATION_V1")
        if prior_cache is not None or prior["finalizeArgv"][4:] != current_tail[4:] or \
                (not private_recovery and
                 prior.get("driverSha256") != value["driverSha256"]):
            raise Denied("request_recovery_prior_binding")
    elif prior_cache is None:
        if (_without_runtime_cache_arguments(argv)[4:] != prior["finalizeArgv"][4:] or
                _runtime_cache_successor(value, argv) is None):
            raise Denied("request_recovery_prior_binding")
    elif (prior_cache != current_cache or prior["finalizeArgv"][4:] != argv[4:] or
          prior.get("driverSha256") != value["driverSha256"]):
        prior_tail = _without_runtime_cache_arguments(prior["finalizeArgv"])
        current_tail = _without_runtime_cache_arguments(argv)
        if external_profile is None:
            if prior_tail[4:] != current_tail[4:]:
                raise Denied("request_recovery_prior_binding")
        else:
            if (not isinstance(external_profile, dict) or set(external_profile) != {
                    "diagnostic", "originalRetirementTool", "originalWrapper",
                    "successorRetirementTool", "priorCacheAuthority"}):
                raise Denied("request_external_retirement_recovery")
            original_tool = external_profile.get("originalRetirementTool")
            original_wrapper = external_profile.get("originalWrapper")
            successor_tool = external_profile.get("successorRetirementTool")
            diagnostic = external_profile.get("diagnostic")
            prior_cache_authority = external_profile.get("priorCacheAuthority")
            for binding in (original_tool, original_wrapper, successor_tool, diagnostic,
                            prior_cache_authority):
                if (not isinstance(binding, dict) or set(binding) != {"path", "sha256"}):
                    raise Denied("request_external_retirement_recovery")
                _bound_regular(Path(str(binding.get("path", ""))),
                               str(binding.get("sha256", "")))
            if (original_tool != {
                    "path": _argv_value(prior_tail, "--generation-retirement-tool"),
                    "sha256": _argv_value(
                        prior_tail, "--generation-retirement-tool-sha256")} or
                    original_tool != {
                        "path": _argv_value(current_tail, "--generation-retirement-tool"),
                        "sha256": _argv_value(
                            current_tail, "--generation-retirement-tool-sha256")} or
                    prior_cache_authority != {
                        "path": prior_cache[0], "sha256": prior_cache[1]}):
                raise Denied("request_external_retirement_recovery")
            normalized = list(current_tail)
            normalized[normalized.index("--generation-retirement-tool") + 1] = \
                original_tool["path"]
            normalized[normalized.index("--generation-retirement-tool-sha256") + 1] = \
                original_tool["sha256"]
            if prior_tail[4:] != normalized[4:]:
                raise Denied("request_recovery_prior_binding")
            diagnostic_value = json.loads(_bound_regular(
                Path(diagnostic["path"]), diagnostic["sha256"]))
            if (diagnostic_value.get("kind") !=
                    "FIXED_CURRENT_EXTERNAL_RETIREMENT_PRE_SAVE_DENIAL_V1" or
                    diagnostic_value.get("predicate") !=
                    "external_handoff_runtime_cache_marker" or
                    diagnostic_value.get("zeroSave") is not True):
                raise Denied("request_external_retirement_recovery")
        _validate_cache_successor_refresh(
            prior, value, external_retirement=external_profile is not None)
    if prior_action == "finalize_continuation" and (
            prior.get("attemptOrdinal") != attempt - 1 or
            not isinstance(prior.get("evidenceOutputs"), dict) or
            set(prior["evidenceOutputs"]) != {"stdout", "stderr", "exit"}):
        raise Denied("request_recovery_prior_binding")

    journal_path = Path(recovery.get("negativeJournal", ""))
    if journal_path != transaction / "transaction.v1.private.json":
        raise Denied("request_recovery_journal_path")
    journal_raw = _bound_regular(journal_path, recovery.get("negativeJournalSha256", ""))
    try:
        journal = json.loads(journal_raw)
    except json.JSONDecodeError as error:
        raise Denied("request_recovery_journal_json") from error
    if (not isinstance(journal, dict) or journal.get("state") != "FAILED" or
            journal.get("recoveryAction") != "finalize" or
            journal.get("saveCount") not in {0, 1}):
        raise Denied("request_recovery_journal_state")
    if (isinstance(external_profile, dict) and
            external_profile.get("kind") ==
            "PRIVATE_DATA_OVERLAY_CONTRACT_PROPAGATION_V1"):
        binding = journal.get("binding")
        if (journal.get("saveCount") != 0 or
                journal.get("deployedMarkerCreated") is not False or
                journal.get("lockDigest") != sha256(_bound_regular(
                    Path(value["lockPath"]), journal.get("lockDigest", ""))) or
                not isinstance(binding, dict) or
                binding.get("components") != ["api", "worker"] or
                binding.get("transactionRoot") != value["transactionRoot"]):
            raise Denied("request_external_retirement_recovery")

    prior_evidence = recovery.get("priorEvidence")
    if not isinstance(prior_evidence, dict) or set(prior_evidence) != {"stdout", "stderr", "exit"}:
        raise Denied("request_recovery_evidence")
    expected_names = ({
        name: Path(prior["evidenceOutputs"][name])
        for name in ("stdout", "stderr", "exit")
    } if prior_action == "finalize_continuation" else {
        name: transaction / f"fixed-current-finalize-continuation.{name}.private.txt"
        for name in ("stdout", "stderr", "exit")
    })
    if prior_action == "finalize_continuation":
        expected_prior_names = {
            name: transaction /
            f"fixed-current-finalize-continuation-attempt-{attempt - 1:02d}.{name}.private.txt"
            for name in ("stdout", "stderr", "exit")
        }
        if expected_names != expected_prior_names:
            raise Denied("request_recovery_evidence")
    for name, expected_path in expected_names.items():
        binding = prior_evidence.get(name)
        if not isinstance(binding, dict) or set(binding) != {"path", "sha256"}:
            raise Denied("request_recovery_evidence")
        path = Path(binding.get("path", ""))
        if path != expected_path:
            raise Denied("request_recovery_evidence")
        _bound_regular(path, binding.get("sha256", ""))
    try:
        exit_code = int(expected_names["exit"].read_text().strip())
    except (OSError, ValueError) as error:
        raise Denied("request_recovery_exit") from error
    if exit_code == 0:
        raise Denied("request_recovery_exit")
    if "wrapper" in value:
        _validate_wrapper_checkout(value)
        _validate_consumed_driver(value, argv)
    else:
        _validate_checkout_driver(value, argv)


def load_request(path: Path, expected_sha256: str) -> dict[str, Any]:
    raw = stable_regular(path, modes={0o600})
    if sha256(raw) != expected_sha256:
        raise Denied("request_sha256")
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as error:
        raise Denied("request_json") from error
    common = {"schemaVersion", "action", "lockPath", "transactionRoot"}
    if value.get("schemaVersion") != 1 or not common.issubset(value):
        raise Denied("request_schema")
    action = value.get("action")
    if action in {"finalize", "finalize_continuation", "finalize_runtime_cache_continuation"}:
        required = common | {"driver", "driverSha256", "finalizeArgv"}
        if action == "finalize" and any(
                name in value for name in
                ("wrapper", "wrapperSha256", "wrapperControlPlane")):
            required |= {"wrapper", "wrapperSha256", "wrapperControlPlane"}
        if action == "finalize_continuation":
            required |= {"attemptOrdinal", "evidenceOutputs", "recovery"}
            if "wrapper" in value or "wrapperSha256" in value:
                required |= {"wrapper", "wrapperSha256", "wrapperControlPlane"}
        if action == "finalize_runtime_cache_continuation":
            required |= {"attemptOrdinal", "evidenceOutputs"}
        if set(value) != required:
            raise Denied("request_schema")
        for name in ("lockPath", "transactionRoot", "driver"):
            item = value.get(name)
            if not isinstance(item, str) or not Path(item).is_absolute():
                raise Denied(f"request_path:{name}")
        if "wrapper" in value:
            if (not isinstance(value.get("wrapper"), str) or
                    not Path(value["wrapper"]).is_absolute() or
                    not _sha256_value(value.get("wrapperSha256")) or
                    not isinstance(value.get("wrapperControlPlane"), str) or
                    not re.fullmatch(r"[0-9a-f]{40}", value["wrapperControlPlane"])):
                raise Denied("request_wrapper_binding")
        if not _sha256_value(value.get("driverSha256")):
            raise Denied("request_driver_sha256")
        argv = value.get("finalizeArgv")
        if (not isinstance(argv, list) or not argv or
                not all(isinstance(item, str) and item for item in argv) or
                argv[:4] != ["/usr/bin/python3", "-B", value["driver"], "finalize"] or
                any(item in {"preflight", "activate", "rollback", "restart"}
                    for item in argv[4:])):
            raise Denied("request_finalize_argv")
        if action == "finalize_runtime_cache_continuation":
            attempt = value.get("attemptOrdinal")
            if not isinstance(attempt, int) or isinstance(attempt, bool) or not 1 <= attempt <= 99:
                raise Denied("request_attempt_ordinal")
            outputs = value.get("evidenceOutputs")
            if not isinstance(outputs, dict) or set(outputs) != {"stdout", "stderr", "exit"}:
                raise Denied("request_evidence_outputs")
            transaction = Path(value["transactionRoot"])
            if (transaction != RUNTIME_CACHE_TRANSACTION or
                    _argv_value(argv, "--release") != RUNTIME_CACHE_RELEASE or
                    _argv_value(argv, "--target") != RUNTIME_CACHE_TARGET or
                    _argv_value(argv, "--transaction-root") != str(RUNTIME_CACHE_TRANSACTION) or
                    _argv_value(argv, "--generation-retirement-intent-sha256") !=
                    RUNTIME_CACHE_INTENT_SHA256 or
                    not Path(_argv_value(argv, "--runtime-cache-reconciliation")).is_absolute() or
                    not _sha256_value(_argv_value(argv, "--runtime-cache-reconciliation-sha256"))):
                raise Denied("request_runtime_cache_scope")
            paths: list[Path] = []
            for name in ("stdout", "stderr", "exit"):
                item = outputs.get(name)
                if not isinstance(item, str) or not Path(item).is_absolute():
                    raise Denied(f"request_path:evidenceOutputs.{name}")
                output = Path(item)
                expected_name = f"runtime-cache-finalize-v1-attempt-{attempt:02d}.{name}.private.txt"
                if (output.parent != transaction or
                        output.name != expected_name):
                    raise Denied("request_evidence_outputs")
                paths.append(output)
            if len(set(paths)) != 3:
                raise Denied("request_evidence_outputs")
        elif action == "finalize_continuation":
            _validate_finalize_continuation(value, argv)
        elif _runtime_cache_arguments(argv) is not None:
            _validate_checkout_driver(value, argv)
        elif "wrapper" in value:
            _validate_wrapper_checkout(value)
            _validate_consumed_driver(value, argv)
        elif "--consumed-control-plane-execution" in argv:
            raise Denied("request_consumed_driver_wrapper")
    elif action == "release_terminal_lock":
        required = common | {
            "transactionJournalSha256", "lockSha256", "receiptOutput",
        }
        if set(value) != required:
            raise Denied("request_schema")
        for name in ("lockPath", "transactionRoot", "receiptOutput"):
            item = value.get(name)
            if not isinstance(item, str) or not Path(item).is_absolute():
                raise Denied(f"request_path:{name}")
        for name in ("transactionJournalSha256", "lockSha256"):
            if not _sha256_value(value.get(name)):
                raise Denied(f"request_sha256:{name}")
    else:
        raise Denied("request_action")
    return value


def acquire_lock(path: Path) -> int:
    try:
        before = path.lstat()
        fd = os.open(path, os.O_RDWR | getattr(os, "O_NOFOLLOW", 0))
    except OSError as error:
        raise Denied("lock_open") from error
    try:
        opened = os.fstat(fd)
        if (stat.S_ISLNK(before.st_mode) or not stat.S_ISREG(opened.st_mode) or
                (before.st_dev, before.st_ino) != (opened.st_dev, opened.st_ino) or
                (opened.st_uid, opened.st_gid, stat.S_IMODE(opened.st_mode)) !=
                (os.geteuid(), os.getegid(), 0o600)):
            raise Denied("lock_identity")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise Denied("lock_busy") from error
        if fd != LOCK_FD:
            os.dup2(fd, LOCK_FD, inheritable=True)
            os.close(fd)
            fd = LOCK_FD
        else:
            os.set_inheritable(fd, True)
        validate_lock(path, fd)
        return fd
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        raise


def validate_lock(path: Path, fd: int = LOCK_FD) -> None:
    try:
        current = path.lstat()
        opened = os.fstat(fd)
    except OSError as error:
        raise Denied("external_lock_fd") from error
    if (path.is_symlink() or not stat.S_ISREG(opened.st_mode) or
            (current.st_dev, current.st_ino) != (opened.st_dev, opened.st_ino) or
            (opened.st_uid, opened.st_gid, stat.S_IMODE(opened.st_mode)) !=
            (os.geteuid(), os.getegid(), 0o600) or not os.get_inheritable(fd)):
        raise Denied("external_lock_identity")
    try:
        fdinfo = Path(f"/proc/self/fdinfo/{fd}").read_text()
    except OSError as error:
        raise Denied("external_lock_fdinfo") from error
    expected = (os.major(opened.st_dev), os.minor(opened.st_dev), opened.st_ino)
    owned = False
    for line in fdinfo.splitlines():
        fields = line.split()
        if len(fields) < 7 or fields[0] != "lock:" or fields[2:5] != ["FLOCK", "ADVISORY", "WRITE"]:
            continue
        try:
            major, minor, inode = fields[6].split(":")
            observed = (int(major, 16), int(minor, 16), int(inode))
        except (ValueError, IndexError):
            continue
        if observed == expected:
            owned = True
            break
    if not owned:
        raise Denied("external_lock_not_held")
    probe = os.open(path, os.O_RDWR | getattr(os, "O_NOFOLLOW", 0))
    try:
        try:
            fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        fcntl.flock(probe, fcntl.LOCK_UN)
        raise Denied("external_lock_not_held")
    finally:
        os.close(probe)


def _open_exclusive(path: Path) -> int:
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                     getattr(os, "O_NOFOLLOW", 0), 0o600)
    except OSError as error:
        raise Denied(f"evidence_open:{path.name}") from error
    opened = os.fstat(fd)
    if (not stat.S_ISREG(opened.st_mode) or
            (opened.st_uid, opened.st_gid, stat.S_IMODE(opened.st_mode)) !=
            (os.geteuid(), os.getegid(), 0o600)):
        os.close(fd)
        raise Denied(f"evidence_identity:{path.name}")
    return fd


def open_evidence(transaction: Path, outputs: dict[str, str] | None = None
                  ) -> tuple[dict[str, Path], tuple[int, int, int]]:
    info = transaction.lstat()
    if (transaction.is_symlink() or not transaction.is_dir() or
            (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)) !=
            (os.geteuid(), os.getegid(), 0o700)):
        raise Denied("transaction_root")
    paths = ({name: Path(value) for name, value in outputs.items()} if outputs is not None else {
        "stdout": transaction / "fixed-current-finalize-continuation.stdout.private.txt",
        "stderr": transaction / "fixed-current-finalize-continuation.stderr.private.txt",
        "exit": transaction / "fixed-current-finalize-continuation.exit.private.txt",
    })
    if set(paths) != {"stdout", "stderr", "exit"} or any(
            path.parent != transaction for path in paths.values()):
        raise Denied("evidence_paths")
    if any(path.exists() or path.is_symlink() for path in paths.values()):
        raise Denied("evidence_exists")
    opened: list[int] = []
    try:
        for name in ("stdout", "stderr", "exit"):
            opened.append(_open_exclusive(paths[name]))
    except Exception:
        for fd in opened:
            os.close(fd)
        raise
    return paths, (opened[0], opened[1], opened[2])


def _write_all(fd: int, raw: bytes) -> None:
    view = memoryview(raw)
    while view:
        written = os.write(fd, view)
        if written <= 0:
            raise OSError("short_write")
        view = view[written:]


def _fsync_directory(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | getattr(os, "O_NOFOLLOW", 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _lock_bytes(lock_fd: int) -> bytes:
    os.lseek(lock_fd, 0, os.SEEK_SET)
    chunks: list[bytes] = []
    while block := os.read(lock_fd, 1024 * 1024):
        chunks.append(block)
    return b"".join(chunks)


def release_terminal_lock(request: dict[str, Any], lock_fd: int) -> dict[str, Any]:
    lock_path = Path(request["lockPath"])
    validate_lock(lock_path, lock_fd)
    transaction = Path(request["transactionRoot"])
    info = transaction.lstat()
    if (transaction.is_symlink() or not transaction.is_dir() or
            (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)) !=
            (os.geteuid(), os.getegid(), 0o700)):
        raise Denied("transaction_root")
    journal_path = transaction / "transaction.v1.private.json"
    journal_raw = stable_regular(journal_path, modes={0o600})
    journal_sha256 = sha256(journal_raw)
    expected_journal = request.get("transactionJournalSha256")
    if expected_journal is not None and journal_sha256 != expected_journal:
        raise Denied("terminal_journal_sha256")
    try:
        journal = json.loads(journal_raw)
    except json.JSONDecodeError as error:
        raise Denied("terminal_journal_json") from error
    terminal = {"DEPLOYED_SANITIZED", "DEPLOYED_RETENTION_INCOMPLETE"}
    finalize = journal.get("finalize")
    if (not isinstance(journal, dict) or journal.get("state") not in terminal or
            journal.get("saveCount") != 1 or journal.get("deployedMarkerCreated") is not True or
            journal.get("generationRetirementState") != journal.get("state") or
            not isinstance(finalize, dict) or finalize.get("lockReleaseStarted") is not True):
        raise Denied("terminal_journal_state")
    lock_raw = _lock_bytes(lock_fd)
    lock_sha256 = sha256(lock_raw)
    if journal.get("lockDigest") != lock_sha256:
        raise Denied("terminal_lock_digest")
    expected_lock = request.get("lockSha256")
    if expected_lock is not None and lock_sha256 != expected_lock:
        raise Denied("terminal_lock_sha256")
    opened = os.fstat(lock_fd)
    before = lock_path.lstat()
    if (before.st_dev, before.st_ino) != (opened.st_dev, opened.st_ino):
        raise Denied("terminal_lock_identity")
    receipt = {
        "schemaVersion": 1,
        "action": "RELEASE_TERMINAL_DEPLOYMENT_LOCK",
        "state": journal["state"],
        "transactionRoot": str(transaction),
        "transactionJournalSha256": journal_sha256,
        "lockPath": str(lock_path),
        "lockSha256": lock_sha256,
        "lockDevice": opened.st_dev,
        "lockInode": opened.st_ino,
        "released": True,
    }
    receipt_path = Path(request["receiptOutput"]) if request.get("receiptOutput") else None
    receipt_fd = -1
    if receipt_path is not None:
        parent = receipt_path.parent
        parent_info = parent.lstat()
        if (parent.is_symlink() or not parent.is_dir() or
                (parent_info.st_uid, parent_info.st_gid, stat.S_IMODE(parent_info.st_mode)) !=
                (os.geteuid(), os.getegid(), 0o700)):
            raise Denied("receipt_parent")
        receipt_fd = _open_exclusive(receipt_path)
    try:
        lock_path.unlink()
        _fsync_directory(lock_path.parent)
        if receipt_fd >= 0:
            raw = (json.dumps(receipt, sort_keys=True, separators=(",", ":")) + "\n").encode()
            _write_all(receipt_fd, raw)
            os.fsync(receipt_fd)
            _fsync_directory(receipt_path.parent)
    finally:
        if receipt_fd >= 0:
            os.close(receipt_fd)
    if lock_path.exists() or lock_path.is_symlink():
        raise Denied("terminal_lock_remains")
    return receipt


def run(request: dict[str, Any], lock_fd: int, *,
        runner: Callable[..., subprocess.CompletedProcess[Any]] = subprocess.run) -> int:
    lock_path = Path(request["lockPath"])
    validate_lock(lock_path, lock_fd)
    if request["action"] == "finalize_continuation":
        _validate_finalize_continuation(request, request["finalizeArgv"])
    driver = Path(request["driver"])
    if sha256(stable_regular(driver, modes={0o500, 0o600})) != request["driverSha256"]:
        raise Denied("driver_sha256")
    transaction = Path(request["transactionRoot"])
    _, descriptors = open_evidence(transaction, request.get("evidenceOutputs"))
    stdout_fd, stderr_fd, exit_fd = descriptors
    environment = dict(os.environ)
    environment.pop("RE7_P0_WORKER_RESTART_RECOVERY_AUTHORITY", None)
    environment.pop("RE7_P0_WORKER_RESTART_RECOVERY_AUTHORITY_SHA256", None)
    environment[LOCK_ENV] = "1"
    recovery = request.get("recovery")
    profile = (recovery.get("externalRetirementProfile")
               if isinstance(recovery, dict) else None)
    if (isinstance(profile, dict) and profile.get("kind") ==
            "PRIVATE_DATA_OVERLAY_CONTRACT_PROPAGATION_V1"):
        diagnostic = profile["diagnostic"]
        environment["RE7_PRIVATE_DATA_RETIREMENT_RECOVERY_AUTHORITY"] = \
            diagnostic["path"]
        environment["RE7_PRIVATE_DATA_RETIREMENT_RECOVERY_AUTHORITY_SHA256"] = \
            diagnostic["sha256"]
        if "workerTemporalSuccession" in profile:
            worker_temporal = profile["workerTemporalSuccession"]
            environment["RE7_P0_WORKER_RESTART_RECOVERY_AUTHORITY"] = \
                worker_temporal["path"]
            environment["RE7_P0_WORKER_RESTART_RECOVERY_AUTHORITY_SHA256"] = \
                worker_temporal["sha256"]
    completed: subprocess.CompletedProcess[Any] | None = None
    failure: BaseException | None = None
    try:
        completed = runner(
            request["finalizeArgv"], check=False, stdout=stdout_fd, stderr=stderr_fd,
            env=environment, pass_fds=(lock_fd,), close_fds=True)
        _write_all(exit_fd, (str(completed.returncode) + "\n").encode())
    except BaseException as error:
        failure = error
    finally:
        for fd in descriptors:
            try:
                os.fsync(fd)
            except OSError:
                pass
            finally:
                try:
                    os.close(fd)
                except OSError:
                    pass
    directory = os.open(transaction, os.O_RDONLY | os.O_DIRECTORY |
                        getattr(os, "O_NOFOLLOW", 0))
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    validate_lock(lock_path, lock_fd)
    if failure is not None:
        raise failure
    assert completed is not None
    return completed.returncode


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--request-sha256", required=True)
    args = parser.parse_args()
    lock_fd = -1
    try:
        request = load_request(args.request, args.request_sha256)
        lock_fd = acquire_lock(Path(request["lockPath"]))
        if request["action"] == "release_terminal_lock":
            receipt = release_terminal_lock(request, lock_fd)
            print(json.dumps(receipt, sort_keys=True, separators=(",", ":")))
            return 0
        returncode = run(request, lock_fd)
        if returncode != 0:
            print(f"FIXED_CURRENT_FINALIZATION_CONTINUATION_DENY:finalize_exit:{returncode}",
                  file=sys.stderr)
            return returncode
        release_terminal_lock(request, lock_fd)
        return 0
    except (Denied, OSError, ValueError) as error:
        print(f"FIXED_CURRENT_FINALIZATION_CONTINUATION_DENY:{error}", file=sys.stderr)
        return 2
    finally:
        if lock_fd >= 0:
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
            finally:
                os.close(lock_fd)


if __name__ == "__main__":
    raise SystemExit(main())
