#!/usr/bin/env python3
"""Materialize a canonical fixed-current finalize request from sealed authorities.

This producer never executes the request.  In particular, it does not accept a
caller-provided argv: the complete finalize command is derived from the bound
transaction journal and its authenticated artifacts.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any


SHA256 = re.compile(r"^[0-9a-f]{64}$")
SHA40 = re.compile(r"^[0-9a-f]{40}$")
ACCEPTANCE = "ACEITE TÉCNICO PASS\n".encode("utf-8")
PROFILES = (["api"], ["api", "frontend"], ["worker"], ["api", "worker"],
            ["api", "frontend", "worker"])
RUNTIME_CACHE_KIND = "FIXED_CURRENT_RUNTIME_CACHE_FINALIZE_RECONCILIATION_V1"
RUNTIME_CACHE_KIND_V2 = "FIXED_CURRENT_RUNTIME_CACHE_FINALIZE_RECONCILIATION_V2"
RUNTIME_CACHE_KIND_V3 = "FIXED_CURRENT_FAILED_RUNTIME_CACHE_FINALIZE_RECONCILIATION_V3"
RUNTIME_CACHE_POLICY_V2 = "NEXT_IMAGE_CACHE_V1"
RELEASES_ROOT = Path("/opt/re7online/releases")
META_DBFIRST_RELEASE = "immutable-41d70b53-external-20261118T214122Z"
META_DBFIRST_TARGET = "41d70b5368bc413ea34ee517b79351d7b8cd526b"
META_DBFIRST_ORIGINAL_CONTROL_PLANE = "41d70b5368bc413ea34ee517b79351d7b8cd526b"
META_DBFIRST_TRANSACTION = Path(
    "/opt/re7online/backups/converta-persistent/deploy-transactions/"
    "immutable-41d70b53-external-20261118T214122Z-api-frontend-41d70b53-v2-once"
)
META_DBFIRST_INDEX_SHA256 = "f99c00bf7724dd581e34a4fccae4b4fd47ae32c596af20b2fad187b390eaf14c"
META_DBFIRST_MANIFEST_SHA256 = "3d0a9c69de53e39d3ee9d8df389d1640615988a80354f421a5dfe7732932b5cc"
META_DBFIRST_INTENT_SHA256 = "5fb229f2390fd3fcdcfdd0efe7cb0c69b87df8721bec39568e9ffe46249ea287"
META_DBFIRST_NEGATIVE_JOURNAL_SHA256 = (
    "263114a6abed7b66e6ee298fc773f81825f1eb682515a20c0721d62275d9ed8e"
)
META_DBFIRST_ACCEPTANCE_SHA256 = "1427ff7dd23e5a1059295fa400bc9f5d9def1c7d8395ff54a2cb3c47d238de7a"
META_DBFIRST_LOCK_SHA256 = "235780dd913299a349c61ba55cb0006818de9743cd47418246dde0f643fa5368"


class Denied(RuntimeError):
    pass


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def validate_acceptance_authority(
    path: Path, raw: bytes, binding: dict[str, Any], transaction_root: Path,
    runtime_manifest: dict[str, Any],
) -> None:
    requires_v2 = (binding.get("durablePersistence") is not None or
                   runtime_manifest.get("schemaVersion") == 6)
    if not requires_v2:
        if raw != ACCEPTANCE:
            raise Denied("acceptance_payload")
        return
    helper_path = Path(__file__).resolve().with_name(
        "fixed-current-acceptance-materialize.py")
    spec = importlib.util.spec_from_file_location(
        "fixed_current_acceptance_materialize", helper_path)
    if spec is None or spec.loader is None:
        raise Denied("acceptance_v2_helper")
    helper = importlib.util.module_from_spec(spec); spec.loader.exec_module(helper)
    try:
        helper.validate_acceptance_output(
            path, binding=binding, transaction_root=transaction_root)
    except Exception as error:
        raise Denied("acceptance_v2_authority") from error


def stable_regular(path: Path, *, modes: set[int]) -> tuple[bytes, os.stat_result]:
    try:
        before = path.lstat()
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError as error:
        raise Denied(f"file_open:{path.name}") from error
    try:
        opened = os.fstat(fd)
        if (stat.S_ISLNK(before.st_mode) or not stat.S_ISREG(opened.st_mode) or
                (before.st_dev, before.st_ino) != (opened.st_dev, opened.st_ino) or
                (opened.st_uid, opened.st_gid) != (os.geteuid(), os.getegid()) or
                stat.S_IMODE(opened.st_mode) not in modes):
            raise Denied(f"file_identity:{path.name}")
        blocks: list[bytes] = []
        while block := os.read(fd, 1024 * 1024):
            blocks.append(block)
        after = os.fstat(fd)
    finally:
        os.close(fd)
    identity = lambda value: (value.st_dev, value.st_ino, value.st_mode, value.st_uid,
                              value.st_gid, value.st_size, value.st_mtime_ns,
                              value.st_ctime_ns)
    raw = b"".join(blocks)
    if identity(opened) != identity(after) or len(raw) != opened.st_size:
        raise Denied(f"file_changed:{path.name}")
    return raw, after


def bound_regular(path: Path, expected: str, *, modes: set[int]) -> bytes:
    if not path.is_absolute() or not SHA256.fullmatch(expected):
        raise Denied(f"binding:{path.name}")
    raw, _ = stable_regular(path, modes=modes)
    if sha256(raw) != expected:
        raise Denied(f"sha256:{path.name}")
    return raw


def json_object(raw: bytes, name: str) -> dict[str, Any]:
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise Denied(f"json:{name}") from error
    if not isinstance(value, dict):
        raise Denied(f"json_object:{name}")
    return value


def absolute(value: Any, predicate: str) -> Path:
    if not isinstance(value, str) or not Path(value).is_absolute():
        raise Denied(predicate)
    return Path(value)


def load_request(path: Path, expected: str) -> dict[str, Any]:
    raw = bound_regular(path, expected, modes={0o600})
    value = json_object(raw, path.name)
    if value.get("action") == "materialize_fixed_current_post_terminal_retirement":
        if set(value) != {"schemaVersion", "action", "authority", "finalizeRequestOutput"} or \
                value["schemaVersion"] != 1 or not isinstance(value["authority"], dict):
            raise Denied("fixed_current_post_terminal_materialization")
        absolute(value["finalizeRequestOutput"], "fixed_current_post_terminal_output")
        return value
    if value.get("action") == \
            "materialize_private_data_external_retirement_finalize_continuation":
        required = {
            "schemaVersion", "action", "transactionRoot", "transactionJournal",
            "transactionJournalSha256", "priorRequest", "priorRequestSha256",
            "acceptance", "acceptanceSha256", "lockPath", "lockSha256",
            "driver", "driverSha256", "wrapper", "wrapperSha256",
            "wrapperControlPlane",
            "retirementTool", "retirementToolSha256", "negativeJournalOutput",
            "diagnosticOutput", "finalizeRequestOutput",
        }
        restart = {
            "workerRestartEvidence", "workerRestartEvidenceSha256",
            "workerTemporalAuthorityOutput",
        }
        present = set(value) & restart
        if present not in (set(), restart):
            raise Denied("private_data_retirement_continuation_restart_binding")
        required |= present
        if set(value) != required or value.get("schemaVersion") != 1:
            raise Denied("private_data_retirement_continuation_request_schema")
        for name in (
                "transactionRoot", "transactionJournal", "priorRequest", "acceptance",
                "lockPath", "driver", "wrapper", "retirementTool", "negativeJournalOutput",
                "diagnosticOutput", "finalizeRequestOutput",
                *(("workerRestartEvidence", "workerTemporalAuthorityOutput")
                  if present else ())):
            absolute(value.get(name), f"private_data_retirement_continuation_path:{name}")
        for name in (
                "transactionJournalSha256", "priorRequestSha256", "acceptanceSha256",
                "lockSha256", "driverSha256", "wrapperSha256",
                "retirementToolSha256",
                *(("workerRestartEvidenceSha256",) if present else ())):
            if not SHA256.fullmatch(str(value.get(name, ""))):
                raise Denied(f"private_data_retirement_continuation_sha256:{name}")
        if not SHA40.fullmatch(str(value.get("wrapperControlPlane", ""))):
            raise Denied("private_data_retirement_continuation_control_plane")
        return value
    if value.get("action") == "materialize_external_retirement_finalize_continuation":
        required = {
            "schemaVersion", "action", "transactionRoot", "transactionJournal",
            "transactionJournalSha256", "priorRequest", "priorRequestSha256",
            "acceptance", "acceptanceSha256", "lockPath", "lockSha256",
            "priorWrapper", "priorWrapperSha256",
            "driver", "driverSha256", "wrapper", "wrapperSha256",
            "retirementTool", "retirementToolSha256", "negativeJournalOutput",
            "diagnosticOutput", "cacheManifestOutput", "finalizeRequestOutput",
        }
        if set(value) != required or value.get("schemaVersion") != 1:
            raise Denied("external_retirement_continuation_request_schema")
        for name in (
                "transactionRoot", "transactionJournal", "priorRequest", "acceptance",
                "lockPath", "priorWrapper", "driver", "wrapper", "retirementTool",
                "negativeJournalOutput", "diagnosticOutput", "cacheManifestOutput",
                "finalizeRequestOutput"):
            absolute(value.get(name), f"external_retirement_continuation_path:{name}")
        for name in (
                "transactionJournalSha256", "priorRequestSha256", "acceptanceSha256",
                "lockSha256", "priorWrapperSha256", "driverSha256", "wrapperSha256",
                "retirementToolSha256"):
            if not SHA256.fullmatch(str(value.get(name, ""))):
                raise Denied(f"external_retirement_continuation_sha256:{name}")
        return value
    if value.get("action") == "materialize_consumed_control_plane_cache_finalize_continuation":
        required = {
            "schemaVersion", "action", "transactionRoot", "transactionJournal",
            "transactionJournalSha256", "priorRequest", "priorRequestSha256",
            "acceptance", "acceptanceSha256", "lockPath", "lockSha256",
            "driver", "driverSha256", "wrapper", "wrapperSha256",
            "cacheManifestOutput", "negativeJournalOutput", "finalizeRequestOutput",
        }
        if set(value) != required or value.get("schemaVersion") != 1:
            raise Denied("consumed_cache_continuation_request_schema")
        for name in ("transactionRoot", "transactionJournal", "priorRequest",
                     "acceptance", "lockPath", "driver", "wrapper",
                     "cacheManifestOutput", "negativeJournalOutput",
                     "finalizeRequestOutput"):
            absolute(value.get(name), f"consumed_cache_continuation_request_path:{name}")
        for name in ("transactionJournalSha256", "priorRequestSha256",
                     "acceptanceSha256", "lockSha256", "driverSha256",
                     "wrapperSha256"):
            if not SHA256.fullmatch(str(value.get(name, ""))):
                raise Denied(f"consumed_cache_continuation_request_sha256:{name}")
        return value
    if value.get("action") == "materialize_consumed_control_plane_finalize_continuation":
        required = {
            "schemaVersion", "action", "transactionRoot", "transactionJournal",
            "transactionJournalSha256", "priorRequest", "priorRequestSha256",
            "lockPath", "lockSha256", "wrapper", "wrapperSha256",
            "wrapperControlPlane",
            "finalizeRequestOutput",
        }
        if set(value) != required or value.get("schemaVersion") != 1:
            raise Denied("consumed_continuation_request_schema")
        for name in ("transactionRoot", "transactionJournal", "priorRequest",
                     "lockPath", "wrapper", "finalizeRequestOutput"):
            absolute(value.get(name), f"consumed_continuation_request_path:{name}")
        for name in ("transactionJournalSha256", "priorRequestSha256",
                     "lockSha256", "wrapperSha256"):
            if not SHA256.fullmatch(str(value.get(name, ""))):
                raise Denied(f"consumed_continuation_request_sha256:{name}")
        if not SHA40.fullmatch(str(value.get("wrapperControlPlane", ""))):
            raise Denied("consumed_continuation_request_control_plane")
        return value
    if value.get("action") == "materialize_fixed_current_finalize_continuation":
        required_continuation = {
            "schemaVersion", "action", "transactionRoot", "transactionJournal",
            "transactionJournalSha256", "priorRequest", "priorRequestSha256",
            "lockPath", "lockSha256", "driver", "driverSha256",
            "wrapper", "wrapperSha256", "cacheManifestOutput",
            "finalizeRequestOutput",
        }
        allowed_continuation = (
            required_continuation,
            required_continuation | {"negativeJournalOutput"},
        )
        if set(value) not in allowed_continuation or value.get("schemaVersion") != 1:
            raise Denied("continuation_request_schema")
        for name in ("transactionRoot", "transactionJournal", "priorRequest",
                     "lockPath", "driver", "wrapper", "cacheManifestOutput",
                     "finalizeRequestOutput"):
            absolute(value.get(name), f"continuation_request_path:{name}")
        if "negativeJournalOutput" in value:
            absolute(value.get("negativeJournalOutput"),
                     "continuation_request_path:negativeJournalOutput")
        for name in ("transactionJournalSha256", "priorRequestSha256", "lockSha256",
                     "driverSha256", "wrapperSha256"):
            if not SHA256.fullmatch(str(value.get(name, ""))):
                raise Denied(f"continuation_request_sha256:{name}")
        return value
    required = {
        "schemaVersion", "action", "transactionRoot", "transactionJournal",
        "transactionJournalSha256", "acceptance", "acceptanceSha256",
        "lockPath", "lockSha256", "driver", "driverSha256", "wrapper",
        "wrapperSha256", "finalizeRequestOutput", "optionalAuthorities",
    }
    consumed = (required - {"driver", "driverSha256"}) | {"wrapperControlPlane"}
    initial_cache = required | {"cacheManifestOutput", "acceptanceJournalOutput"}
    if (set(value) not in (required, consumed, initial_cache) or
            value.get("schemaVersion") != 1 or
            value.get("action") != "materialize_fixed_current_finalize_request"):
        raise Denied("request_schema")
    for name in ("transactionRoot", "transactionJournal", "acceptance", "lockPath",
                 "wrapper", "finalizeRequestOutput"):
        absolute(value.get(name), f"request_path:{name}")
    if "driver" in value:
        absolute(value.get("driver"), "request_path:driver")
    for name in ("cacheManifestOutput", "acceptanceJournalOutput"):
        if name in value:
            absolute(value.get(name), f"request_path:{name}")
    for name in ("transactionJournalSha256", "acceptanceSha256", "lockSha256",
                 "wrapperSha256"):
        if not SHA256.fullmatch(str(value.get(name, ""))):
            raise Denied(f"request_sha256:{name}")
    if "driverSha256" in value and not SHA256.fullmatch(str(value["driverSha256"])):
        raise Denied("request_sha256:driverSha256")
    if ("wrapperControlPlane" in value and
            not SHA40.fullmatch(str(value["wrapperControlPlane"]))):
        raise Denied("request_wrapper_control_plane")
    optional = value.get("optionalAuthorities")
    if not isinstance(optional, dict) or not set(optional).issubset({
            "runtimeCacheReconciliation", "privateDataReconciliation"}):
        raise Denied("request_optional_authorities")
    for name, binding in optional.items():
        if (not isinstance(binding, dict) or set(binding) != {"path", "sha256"} or
                not isinstance(binding.get("path"), str) or
                not Path(binding["path"]).is_absolute() or
                not SHA256.fullmatch(str(binding.get("sha256", "")))):
            raise Denied(f"request_optional_authority:{name}")
    if "cacheManifestOutput" in value and optional:
        raise Denied("request_initial_cache_authorities")
    return value


def authenticate_root(root: Path) -> None:
    try:
        info = root.lstat()
    except OSError as error:
        raise Denied("transaction_root") from error
    if (root.is_symlink() or not root.is_dir() or
            (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)) !=
            (os.geteuid(), os.getegid(), 0o700)):
        raise Denied("transaction_root_identity")


def authenticate_checkout(driver: Path, driver_sha: str, wrapper: Path,
                          wrapper_sha: str, expected_head: str) -> None:
    if (driver.name != "converta-deploy.py" or
            wrapper.name != "fixed-current-finalization-continuation.py" or
            driver.parent.name != "scripts" or wrapper.parent != driver.parent or
            not SHA40.fullmatch(expected_head)):
        raise Denied("checkout_layout")
    repo = driver.parent.parent
    commands = {
        "head": ["git", "-C", str(repo), "rev-parse", "HEAD"],
        "driverTracked": ["git", "-C", str(repo), "ls-files", "--error-unmatch", "--",
                          "scripts/converta-deploy.py"],
        "wrapperTracked": ["git", "-C", str(repo), "ls-files", "--error-unmatch", "--",
                           "scripts/fixed-current-finalization-continuation.py"],
        "driverBlob": ["git", "-C", str(repo), "show",
                       f"{expected_head}:scripts/converta-deploy.py"],
        "wrapperBlob": ["git", "-C", str(repo), "show",
                        f"{expected_head}:scripts/fixed-current-finalization-continuation.py"],
        "status": ["git", "-C", str(repo), "status", "--porcelain=v1",
                   "--untracked-files=all"],
    }
    results = {name: subprocess.run(command, check=False, capture_output=True)
               for name, command in commands.items()}
    if (any(result.returncode for result in results.values()) or
            results["head"].stdout.decode().strip() != expected_head or
            results["driverTracked"].stdout.decode().strip() !=
            "scripts/converta-deploy.py" or
            results["wrapperTracked"].stdout.decode().strip() !=
            "scripts/fixed-current-finalization-continuation.py" or
            results["status"].stdout or sha256(results["driverBlob"].stdout) != driver_sha or
            sha256(results["wrapperBlob"].stdout) != wrapper_sha):
        raise Denied("checkout_identity")


def authenticate_wrapper_checkout(wrapper: Path, wrapper_sha: str,
                                  expected_head: str) -> None:
    """Authenticate the successor wrapper without treating it as the driver."""
    if (wrapper.name != "fixed-current-finalization-continuation.py" or
            wrapper.parent.name != "scripts" or not SHA40.fullmatch(expected_head)):
        raise Denied("wrapper_checkout_layout")
    repo = wrapper.parent.parent
    commands = {
        "head": ["git", "-C", str(repo), "rev-parse", "HEAD"],
        "tracked": ["git", "-C", str(repo), "ls-files", "--error-unmatch", "--",
                    "scripts/fixed-current-finalization-continuation.py"],
        "blob": ["git", "-C", str(repo), "show",
                 f"{expected_head}:scripts/fixed-current-finalization-continuation.py"],
        "status": ["git", "-C", str(repo), "status", "--porcelain=v1",
                   "--untracked-files=all"],
    }
    results = {name: subprocess.run(command, check=False, capture_output=True)
               for name, command in commands.items()}
    if (any(result.returncode for result in results.values()) or
            results["head"].stdout.decode().strip() != expected_head or
            results["tracked"].stdout.decode().strip() !=
            "scripts/fixed-current-finalization-continuation.py" or
            results["status"].stdout or sha256(results["blob"].stdout) != wrapper_sha):
        raise Denied("wrapper_checkout_identity")


def authenticate_retirement(binding: Any, lock: Path) -> list[str]:
    required = {
        "tool", "toolSha256", "intent", "intentSha256", "authorization",
        "authorizationSha256", "operationalState", "operationalStateSha256",
        "rootPolicy", "rootPolicySha256", "receiptRoot", "reviewOutput",
        "deploymentLock",
    }
    if not isinstance(binding, dict) or set(binding) != required:
        raise Denied("retirement_binding")
    pairs = (
        ("tool", "toolSha256", {0o500, 0o600}),
        ("intent", "intentSha256", {0o600}),
        ("authorization", "authorizationSha256", {0o600}),
        ("operationalState", "operationalStateSha256", {0o600}),
        ("rootPolicy", "rootPolicySha256", {0o444, 0o600, 0o644}),
    )
    for path_name, sha_name, modes in pairs:
        bound_regular(absolute(binding.get(path_name), f"retirement_path:{path_name}"),
                      str(binding.get(sha_name, "")), modes=modes)
    receipt = absolute(binding.get("receiptRoot"), "retirement_path:receiptRoot")
    review = absolute(binding.get("reviewOutput"), "retirement_path:reviewOutput")
    deployment_lock = absolute(binding.get("deploymentLock"),
                               "retirement_path:deploymentLock")
    if deployment_lock != lock:
        raise Denied("retirement_lock")
    return [
        "--generation-retirement-tool", binding["tool"],
        "--generation-retirement-tool-sha256", binding["toolSha256"],
        "--generation-retirement-intent", binding["intent"],
        "--generation-retirement-intent-sha256", binding["intentSha256"],
        "--generation-retirement-authorization", binding["authorization"],
        "--generation-retirement-authorization-sha256", binding["authorizationSha256"],
        "--generation-retirement-operational-state", binding["operationalState"],
        "--generation-retirement-operational-state-sha256",
        binding["operationalStateSha256"],
        "--generation-retirement-root-policy", binding["rootPolicy"],
        "--generation-retirement-root-policy-sha256", binding["rootPolicySha256"],
        "--generation-retirement-receipt-root", str(receipt),
        "--generation-retirement-review-output", str(review),
        "--generation-retirement-deployment-lock", str(deployment_lock),
    ]


def consumed_control_plane_execution(
        binding: Any, control_tree: Any, *, control_plane: str,
        runtime_manifest: Path, runtime_manifest_sha256: str,
        transaction_root: Path) -> tuple[Path, dict[str, Any]]:
    if (not SHA40.fullmatch(str(control_tree or "")) or
            not isinstance(binding, dict) or
            set(binding) != {"authority", "authoritySha256"} or
            not SHA256.fullmatch(str(binding.get("authoritySha256", "")))):
        raise Denied("consumed_control_plane_binding")
    path = absolute(binding.get("authority"), "consumed_control_plane_path")
    raw = bound_regular(path, binding["authoritySha256"], modes={0o600})
    execution = json_object(raw, path.name)
    required = {
        "schemaVersion", "kind", "controlCommit", "controlTree", "driver",
        "controlPlaneSuccession", "runtimeManifest", "transactionRoot",
    }
    if (set(execution) != required or execution.get("schemaVersion") != 1 or
            execution.get("kind") != "CONVERTA_CONSUMED_CONTROL_PLANE_EXECUTION_V1" or
            execution.get("controlCommit") != control_plane or
            execution.get("controlTree") != control_tree or
            execution.get("transactionRoot") != str(transaction_root) or
            execution.get("runtimeManifest") != {
                "path": str(runtime_manifest), "sha256": runtime_manifest_sha256}):
        raise Denied("consumed_control_plane_execution")
    for name in ("driver", "controlPlaneSuccession"):
        item = execution.get(name)
        if (not isinstance(item, dict) or set(item) != {"path", "sha256"} or
                not SHA256.fullmatch(str(item.get("sha256", "")))):
            raise Denied(f"consumed_control_plane_execution:{name}")
        bound_regular(absolute(item.get("path"),
                               f"consumed_control_plane_execution:{name}"),
                      item["sha256"], modes={0o600})
    return path, execution


def authenticate_consumed_control_plane(
        binding: Any, control_tree: Any, *, control_plane: str,
        runtime_manifest: Path, runtime_manifest_sha256: str,
        transaction_root: Path) -> list[str]:
    path, _ = consumed_control_plane_execution(
        binding, control_tree, control_plane=control_plane,
        runtime_manifest=runtime_manifest,
        runtime_manifest_sha256=runtime_manifest_sha256,
        transaction_root=transaction_root)
    return [
        "--control-plane-tree", str(control_tree),
        "--consumed-control-plane-execution", str(path),
        "--consumed-control-plane-execution-sha256", binding["authoritySha256"],
    ]


def optional_argument(request: dict[str, Any], name: str, flag: str) -> list[str]:
    binding = request["optionalAuthorities"].get(name)
    if binding is None:
        return []
    path = Path(binding["path"])
    bound_regular(path, binding["sha256"], modes={0o600})
    return [flag, str(path), f"{flag}-sha256", binding["sha256"]]


def runtime_cache_head(request: dict[str, Any], journal: dict[str, Any],
                       acceptance_sha: str, lock_sha: str) -> str | None:
    binding = request["optionalAuthorities"].get("runtimeCacheReconciliation")
    if binding is None:
        return None
    path = Path(binding["path"])
    manifest = json_object(bound_regular(path, binding["sha256"], modes={0o600}), path.name)
    common = {
        "schemaVersion", "kind", "releaseId", "targetCommit", "transactionRoot",
        "indexSha256", "manifestSha256", "retirementIntentSha256",
        "originalControlPlane", "continuationControlPlane",
        "continuationDriverSha256", "acceptanceSha256", "lockSha256", "cacheEntries",
    }
    authority_names = set(manifest) - common
    kind = manifest.get("kind")
    if kind == RUNTIME_CACHE_KIND_V2:
        common |= {"cachePolicy", "runtimeManifestSha256"}
        authority_names = set(manifest) - common
    if (manifest.get("schemaVersion") != 1 or
            kind not in {RUNTIME_CACHE_KIND, RUNTIME_CACHE_KIND_V2} or
            authority_names not in ({"acceptanceJournal"}, {"negativeJournal"}) or
            (kind == RUNTIME_CACHE_KIND_V2 and
             manifest.get("cachePolicy") != RUNTIME_CACHE_POLICY_V2)):
        raise Denied("runtime_cache_schema")
    bound = journal["binding"]
    retirement = bound["generationRetirement"]
    if (manifest.get("releaseId") != bound["release"] or
            manifest.get("targetCommit") != bound["target"] or
            manifest.get("transactionRoot") != bound["transactionRoot"] or
            manifest.get("originalControlPlane") != bound["controlPlane"] or
            manifest.get("retirementIntentSha256") != retirement["intentSha256"] or
            (kind == RUNTIME_CACHE_KIND_V2 and
             manifest.get("runtimeManifestSha256") != bound.get("runtimeManifestSha256")) or
            manifest.get("acceptanceSha256") != acceptance_sha or
            manifest.get("lockSha256") != lock_sha or
            manifest.get("continuationDriverSha256") != request["driverSha256"] or
            not SHA40.fullmatch(str(manifest.get("continuationControlPlane", ""))) or
            not isinstance(manifest.get("cacheEntries"), list)):
        raise Denied("runtime_cache_scope")
    authority = manifest[next(iter(authority_names))]
    if (not isinstance(authority, dict) or set(authority) != {"path", "sha256"} or
            not isinstance(authority.get("path"), str) or
            not Path(authority["path"]).is_absolute() or
            not SHA256.fullmatch(str(authority.get("sha256", "")))):
        raise Denied("runtime_cache_journal_authority")
    authority_raw = bound_regular(Path(authority["path"]), authority["sha256"], modes={0o600})
    if json_object(authority_raw, Path(authority["path"]).name) != journal:
        raise Denied("runtime_cache_journal_authority")
    if (kind == RUNTIME_CACHE_KIND_V2 and
            manifest.get("cacheEntries") != next_image_cache_inventory(
                bound["release"], manifest["indexSha256"],
                manifest["manifestSha256"])):
        raise Denied("runtime_cache_inventory")
    return str(manifest["continuationControlPlane"])


def derive(request: dict[str, Any]) -> dict[str, Any]:
    root = Path(request["transactionRoot"])
    authenticate_root(root)
    journal_path = Path(request["transactionJournal"])
    acceptance = Path(request["acceptance"])
    lock = Path(request["lockPath"])
    if (journal_path != root / "transaction.v1.private.json" or
            acceptance != root / "acceptance.private.txt"):
        raise Denied("transaction_paths")
    journal_raw = bound_regular(journal_path, request["transactionJournalSha256"],
                                modes={0o600})
    journal = json_object(journal_raw, journal_path.name)
    acceptance_raw = bound_regular(acceptance, request["acceptanceSha256"], modes={0o600})
    lock_raw = bound_regular(lock, request["lockSha256"], modes={0o600})
    binding = journal.get("binding")
    required_binding = {"release", "target", "controlPlane", "components",
                        "runtimeManifest", "transactionRoot", "runtimeManifestSha256",
                        "generationRetirement"}
    optional_binding = {"retirementSentinelClosure", "controlPlaneSuccession",
                        "durablePersistence", "controlPlaneTree",
                        "consumedControlPlaneExecution"}
    if (not isinstance(binding, dict) or not required_binding.issubset(binding) or
            not set(binding).issubset(required_binding | optional_binding) or
            binding.get("components") not in PROFILES or
            not all(isinstance(binding.get(name), str) for name in
                    ("release", "target", "controlPlane", "runtimeManifest",
                     "transactionRoot", "runtimeManifestSha256")) or
            not SHA40.fullmatch(binding["target"]) or
            not SHA40.fullmatch(binding["controlPlane"]) or
            (("controlPlaneTree" in binding) !=
             ("consumedControlPlaneExecution" in binding)) or
            binding["transactionRoot"] != str(root)):
        raise Denied("journal_binding")
    if (journal.get("schemaVersion") != 1 or journal.get("state") != "AWAITING_ACCEPTANCE" or
            journal.get("saveCount") != 0 or journal.get("deployedMarkerCreated") is not False or
            journal.get("activationProgress") != binding["components"] or
            journal.get("lockDigest") != request["lockSha256"]):
        raise Denied("journal_state")
    runtime_manifest = absolute(binding["runtimeManifest"], "runtime_manifest_path")
    runtime_raw = bound_regular(runtime_manifest, binding["runtimeManifestSha256"],
                                modes={0o600})
    runtime = json_object(runtime_raw, runtime_manifest.name)
    if (runtime.get("controlPlaneSha") != binding["controlPlane"] or
            not isinstance(runtime.get("rollbackReleases"), dict) or
            any(component not in runtime["rollbackReleases"]
                for component in binding["components"])):
        raise Denied("runtime_manifest_binding")
    validate_acceptance_authority(acceptance, acceptance_raw, binding, root, runtime)
    persistence = binding.get("durablePersistence")
    if persistence is not None:
        if runtime.get("durablePersistence") != persistence:
            raise Denied("durable_persistence_binding")
        helper_path = Path(__file__).resolve().with_name("durable_persistence_enforcement.py")
        spec = importlib.util.spec_from_file_location("durable_persistence_enforcement", helper_path)
        if spec is None or spec.loader is None:
            raise Denied("durable_persistence_helper")
        helper = importlib.util.module_from_spec(spec); spec.loader.exec_module(helper)
        helper.enforce(persistence, "finalize",
                       lambda predicate: (_ for _ in ()).throw(Denied(predicate)),
                       base=helper_path.parent, transaction_root=root)
    wrapper = Path(request["wrapper"])
    bound_regular(wrapper, request["wrapperSha256"], modes={0o500, 0o600})
    successor = runtime_cache_head(request, journal, request["acceptanceSha256"],
                                   request["lockSha256"])
    consumed_binding = binding.get("consumedControlPlaneExecution")
    consumed_execution: tuple[Path, dict[str, Any]] | None = None
    if consumed_binding is not None and successor is None:
        if set(request).intersection({"driver", "driverSha256"}):
            raise Denied("consumed_normal_request_binding")
        authenticate_wrapper_checkout(
            wrapper, request["wrapperSha256"], request["wrapperControlPlane"])
        consumed_execution = consumed_control_plane_execution(
            consumed_binding, binding["controlPlaneTree"],
            control_plane=binding["controlPlane"], runtime_manifest=runtime_manifest,
            runtime_manifest_sha256=binding["runtimeManifestSha256"],
            transaction_root=root)
        consumed_driver = consumed_execution[1]["driver"]
        driver = Path(consumed_driver["path"])
        driver_sha256 = consumed_driver["sha256"]
    else:
        if "driver" not in request or "driverSha256" not in request or \
                "wrapperControlPlane" in request:
            raise Denied("checkout_driver_request_binding")
        driver = Path(request["driver"])
        driver_sha256 = request["driverSha256"]
        bound_regular(driver, driver_sha256, modes={0o500, 0o600})
        authenticate_checkout(driver, driver_sha256, wrapper,
                              request["wrapperSha256"],
                              successor or binding["controlPlane"])
    argv = [
        "/usr/bin/python3", "-B", str(driver), "finalize",
        "--release", binding["release"], "--target", binding["target"],
        "--control-plane", binding["controlPlane"],
        "--components", ",".join(binding["components"]),
        "--runtime-manifest", str(runtime_manifest),
        "--runtime-manifest-sha256", binding["runtimeManifestSha256"],
        "--transaction-root", str(root),
    ]
    argv.extend(authenticate_retirement(binding["generationRetirement"], lock))
    if consumed_binding is not None:
        consumed_path = (consumed_execution[0] if consumed_execution is not None else
                         consumed_control_plane_execution(
                             consumed_binding, binding["controlPlaneTree"],
                             control_plane=binding["controlPlane"],
                             runtime_manifest=runtime_manifest,
                             runtime_manifest_sha256=binding["runtimeManifestSha256"],
                             transaction_root=root)[0])
        argv.extend([
            "--control-plane-tree", binding["controlPlaneTree"],
            "--consumed-control-plane-execution", str(consumed_path),
            "--consumed-control-plane-execution-sha256",
            consumed_binding["authoritySha256"],
        ])
    for name, flag in (("privateDataReconciliation", "--private-data-reconciliation"),
                       ("runtimeCacheReconciliation", "--runtime-cache-reconciliation")):
        argv.extend(optional_argument(request, name, flag))
    for name, flag in (("retirementSentinelClosure", "--retirement-sentinel-closure"),
                       ("controlPlaneSuccession", "--control-plane-succession")):
        item = binding.get(name)
        if item is not None:
            if (not isinstance(item, dict) or set(item) != {"manifest", "manifestSha256"} or
                    not SHA256.fullmatch(str(item.get("manifestSha256", "")))):
                raise Denied(f"journal_binding:{name}")
            path = absolute(item.get("manifest"), f"journal_binding:{name}")
            bound_regular(path, item["manifestSha256"], modes={0o600})
            argv.extend([flag, str(path), f"{flag}-sha256", item["manifestSha256"]])
    result = {
        "schemaVersion": 1, "action": "finalize", "lockPath": str(lock),
        "transactionRoot": str(root), "driver": str(driver),
        "driverSha256": driver_sha256, "finalizeArgv": argv,
    }
    if consumed_execution is not None:
        result.update({
            "wrapper": str(wrapper), "wrapperSha256": request["wrapperSha256"],
            "wrapperControlPlane": request["wrapperControlPlane"],
        })
    return result


def publish(request: dict[str, Any], value: dict[str, Any]) -> dict[str, Any]:
    output = Path(request["finalizeRequestOutput"])
    parent = output.parent
    try:
        parent_info = parent.lstat()
    except OSError as error:
        raise Denied("output_parent") from error
    if (parent.is_symlink() or not parent.is_dir() or
            (parent_info.st_uid, parent_info.st_gid, stat.S_IMODE(parent_info.st_mode)) !=
            (os.geteuid(), os.getegid(), 0o700)):
        raise Denied("output_parent_identity")
    raw = (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()
    try:
        fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                     getattr(os, "O_NOFOLLOW", 0), 0o600)
    except OSError as error:
        raise Denied("finalize_request_output") from error
    try:
        opened = os.fstat(fd)
        if (not stat.S_ISREG(opened.st_mode) or
                (opened.st_uid, opened.st_gid, stat.S_IMODE(opened.st_mode)) !=
                (os.geteuid(), os.getegid(), 0o600)):
            raise Denied("finalize_request_output_identity")
        written = 0
        while written < len(raw):
            written += os.write(fd, raw[written:])
        os.fsync(fd)
    finally:
        os.close(fd)
    directory = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | getattr(os, "O_NOFOLLOW", 0))
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    readback, info = stable_regular(output, modes={0o600})
    if readback != raw:
        raise Denied("finalize_request_readback")
    return {
        "result": "FIXED_CURRENT_FINALIZE_REQUEST_MATERIALIZED", "path": str(output),
        "sha256": sha256(readback), "size": len(readback), "device": info.st_dev,
        "inode": info.st_ino, "mode": "0600",
    }


def publish_raw(output: Path, raw: bytes) -> dict[str, Any]:
    parent = output.parent
    try:
        parent_info = parent.lstat()
    except OSError as error:
        raise Denied("output_parent") from error
    if (parent.is_symlink() or not parent.is_dir() or
            (parent_info.st_uid, parent_info.st_gid, stat.S_IMODE(parent_info.st_mode)) !=
            (os.geteuid(), os.getegid(), 0o700)):
        raise Denied("output_parent_identity")
    try:
        fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                     getattr(os, "O_NOFOLLOW", 0), 0o600)
    except OSError as error:
        raise Denied("negative_journal_output") from error
    try:
        opened = os.fstat(fd)
        if (not stat.S_ISREG(opened.st_mode) or
                (opened.st_uid, opened.st_gid, stat.S_IMODE(opened.st_mode)) !=
                (os.geteuid(), os.getegid(), 0o600)):
            raise Denied("negative_journal_output_identity")
        written = 0
        while written < len(raw):
            written += os.write(fd, raw[written:])
        os.fsync(fd)
    finally:
        os.close(fd)
    directory = os.open(parent, os.O_RDONLY | os.O_DIRECTORY |
                        getattr(os, "O_NOFOLLOW", 0))
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    readback, info = stable_regular(output, modes={0o600})
    if readback != raw:
        raise Denied("negative_journal_readback")
    return {
        "path": str(output), "sha256": sha256(readback), "size": len(readback),
        "device": info.st_dev, "inode": info.st_ino, "mode": "0600",
    }



def continuation_argument(argv: list[str], flag: str) -> str:
    if argv.count(flag) != 1:
        raise Denied(f"continuation_prior_argv:{flag}")
    index = argv.index(flag)
    if index + 1 >= len(argv):
        raise Denied(f"continuation_prior_argv:{flag}")
    return argv[index + 1]


def meta_dbfirst_cache_inventory() -> list[dict[str, Any]]:
    return next_image_cache_inventory(
        META_DBFIRST_RELEASE, META_DBFIRST_INDEX_SHA256,
        META_DBFIRST_MANIFEST_SHA256)


def next_image_cache_inventory(
        release: str, index_sha256: str, manifest_sha256: str
) -> list[dict[str, Any]]:
    release_root = RELEASES_ROOT / release
    cache_root = release_root / "frontend-runtime/.next/cache"
    images_root = cache_root / "images"
    try:
        release_info = release_root.lstat()
        cache_info = cache_root.lstat()
        images_info = images_root.lstat()
    except OSError as error:
        raise Denied("continuation_cache_root") from error
    if (release_root.is_symlink() or cache_root.is_symlink() or images_root.is_symlink() or
            not release_root.is_dir() or not cache_root.is_dir() or not images_root.is_dir() or
            (release_info.st_uid, release_info.st_gid) != (os.geteuid(), os.getegid()) or
            any((info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)) !=
                (os.geteuid(), os.getegid(), 0o755)
                for info in (cache_info, images_info))):
        raise Denied("continuation_cache_root_identity")
    bound_regular(release_root / "index.sha256", index_sha256,
                  modes={0o644})
    bound_regular(release_root / "manifest.json", manifest_sha256,
                  modes={0o644})
    paths = [cache_root, *sorted(cache_root.rglob("*"),
                                 key=lambda item: item.relative_to(release_root).as_posix())]
    if not 2 <= len(paths) <= 256:
        raise Denied("continuation_cache_inventory")
    entries: list[dict[str, Any]] = []
    directory_identities: dict[Path, tuple[int, int, int, int, int]] = {}
    for path in paths:
        relative = path.relative_to(release_root).as_posix()
        try:
            info = path.lstat()
        except OSError as error:
            raise Denied("continuation_cache_entry") from error
        if stat.S_ISLNK(info.st_mode):
            raise Denied("continuation_cache_symlink")
        item: dict[str, Any] = {"path": relative, "mode": stat.S_IMODE(info.st_mode)}
        parts = relative.split("/")
        if stat.S_ISDIR(info.st_mode):
            if (item["mode"] != 0o755 or relative not in {
                    "frontend-runtime/.next/cache", "frontend-runtime/.next/cache/images"} and
                    (len(parts) != 5 or parts[:4] !=
                     ["frontend-runtime", ".next", "cache", "images"] or
                     not re.fullmatch(r"[A-Za-z0-9_-]{20,96}", parts[4]))):
                raise Denied("continuation_cache_directory")
            item["type"] = "directory"
            directory_identities[path] = (
                info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
        elif stat.S_ISREG(info.st_mode):
            if (item["mode"] != 0o644 or len(parts) != 6 or parts[:4] !=
                    ["frontend-runtime", ".next", "cache", "images"] or
                    not re.fullmatch(r"[A-Za-z0-9_-]{20,96}", parts[4]) or
                    not re.fullmatch(
                        r"[A-Za-z0-9._-]{20,240}\.(?:webp|png|jpeg)", parts[5]) or
                    info.st_nlink != 1):
                raise Denied("continuation_cache_file")
            raw, stable = stable_regular(path, modes={0o644})
            if stable.st_size > 10 * 1024 * 1024:
                raise Denied("continuation_cache_file_size")
            item.update(type="file", size=stable.st_size, sha256=sha256(raw))
        else:
            raise Denied("continuation_cache_entry_type")
        entries.append(item)
    for path, identity in directory_identities.items():
        current = path.lstat()
        observed = (current.st_dev, current.st_ino, current.st_size,
                    current.st_mtime_ns, current.st_ctime_ns)
        if observed != identity:
            raise Denied("continuation_cache_changed")
    return entries


def derive_initial_cache_manifest(
        request: dict[str, Any]
) -> tuple[bytes, dict[str, Any]]:
    root = Path(request["transactionRoot"])
    authenticate_root(root)
    journal_path = Path(request["transactionJournal"])
    acceptance = Path(request["acceptance"])
    lock = Path(request["lockPath"])
    if (journal_path != root / "transaction.v1.private.json" or
            acceptance != root / "acceptance.private.txt"):
        raise Denied("transaction_paths")
    journal_raw = bound_regular(
        journal_path, request["transactionJournalSha256"], modes={0o600})
    journal = json_object(journal_raw, journal_path.name)
    acceptance_raw = bound_regular(
        acceptance, request["acceptanceSha256"], modes={0o600})
    bound_regular(lock, request["lockSha256"], modes={0o600})
    binding = journal.get("binding")
    if (not isinstance(binding, dict) or
            binding.get("components") not in (
                ["api", "frontend"], ["api", "frontend", "worker"]) or
            journal.get("state") != "AWAITING_ACCEPTANCE" or
            journal.get("saveCount") != 0 or
            journal.get("deployedMarkerCreated") is not False or
            journal.get("recoveryAction") is not None or
            journal.get("lockDigest") != request["lockSha256"] or
            binding.get("transactionRoot") != str(root) or
            not SHA40.fullmatch(str(binding.get("target", ""))) or
            not SHA40.fullmatch(str(binding.get("controlPlane", "")))):
        raise Denied("initial_cache_scope")
    runtime_path = absolute(str(binding.get("runtimeManifest", "")),
                            "runtime_manifest_path")
    runtime_sha = str(binding.get("runtimeManifestSha256", ""))
    runtime = json_object(
        bound_regular(runtime_path, runtime_sha, modes={0o600}), runtime_path.name)
    validate_acceptance_authority(acceptance, acceptance_raw, binding, root, runtime)
    retirement = binding.get("generationRetirement")
    if (not isinstance(retirement, dict) or
            not SHA256.fullmatch(str(retirement.get("intentSha256", "")))):
        raise Denied("initial_cache_retirement")
    release = binding.get("release")
    if not isinstance(release, str) or not release:
        raise Denied("initial_cache_release")
    release_root = RELEASES_ROOT / release
    index = release_root / "index.sha256"
    manifest = release_root / "manifest.json"
    index_raw, _ = stable_regular(index, modes={0o644})
    manifest_raw, _ = stable_regular(manifest, modes={0o644})
    driver = Path(request["driver"])
    wrapper = Path(request["wrapper"])
    bound_regular(driver, request["driverSha256"], modes={0o500, 0o600})
    bound_regular(wrapper, request["wrapperSha256"], modes={0o500, 0o600})
    head_result = subprocess.run(
        ["git", "-C", str(driver.parent.parent), "rev-parse", "HEAD"],
        capture_output=True, text=True, check=False)
    head = head_result.stdout.strip()
    if (head_result.returncode or not SHA40.fullmatch(head) or
            head == binding["controlPlane"]):
        raise Denied("initial_cache_successor")
    authenticate_checkout(
        driver, request["driverSha256"], wrapper, request["wrapperSha256"], head)
    authority_output = Path(request["acceptanceJournalOutput"])
    cache_output = Path(request["cacheManifestOutput"])
    finalize_output = Path(request["finalizeRequestOutput"])
    if (len({authority_output, cache_output, finalize_output}) != 3 or
            authority_output.parent != cache_output.parent or
            cache_output.parent != finalize_output.parent):
        raise Denied("initial_cache_output_scope")
    cache = {
        "schemaVersion": 1,
        "kind": RUNTIME_CACHE_KIND_V2,
        "cachePolicy": RUNTIME_CACHE_POLICY_V2,
        "releaseId": release,
        "targetCommit": binding["target"],
        "transactionRoot": str(root),
        "indexSha256": sha256(index_raw),
        "manifestSha256": sha256(manifest_raw),
        "runtimeManifestSha256": binding["runtimeManifestSha256"],
        "retirementIntentSha256": retirement["intentSha256"],
        "originalControlPlane": binding["controlPlane"],
        "continuationControlPlane": head,
        "continuationDriverSha256": request["driverSha256"],
        "acceptanceJournal": {
            "path": str(authority_output),
            "sha256": request["transactionJournalSha256"],
        },
        "acceptanceSha256": request["acceptanceSha256"],
        "lockSha256": request["lockSha256"],
        "cacheEntries": next_image_cache_inventory(
            release, sha256(index_raw), sha256(manifest_raw)),
    }
    return journal_raw, cache


def publish_initial_cache_finalize(request: dict[str, Any]) -> dict[str, Any]:
    journal_raw, cache = derive_initial_cache_manifest(request)
    journal_receipt = publish_raw(Path(request["acceptanceJournalOutput"]), journal_raw)
    cache_receipt = publish(
        {"finalizeRequestOutput": request["cacheManifestOutput"]}, cache)
    bound_request = dict(request)
    bound_request.pop("cacheManifestOutput")
    bound_request.pop("acceptanceJournalOutput")
    bound_request["optionalAuthorities"] = {
        "runtimeCacheReconciliation": {
            "path": cache_receipt["path"], "sha256": cache_receipt["sha256"],
        }
    }
    output = publish(bound_request, derive(bound_request))
    return {
        "result": "FIXED_CURRENT_FINALIZE_REQUEST_MATERIALIZED",
        "request": output,
        "cacheReconciliation": cache_receipt,
        "acceptanceJournalAuthority": journal_receipt,
    }


def meta_dbfirst_cache_manifest(
    request: dict[str, Any], journal: dict[str, Any], binding: dict[str, Any],
    original: list[str], successor_head: str,
) -> dict[str, Any]:
    if (binding.get("release") != META_DBFIRST_RELEASE or
            binding.get("target") != META_DBFIRST_TARGET or
            binding.get("controlPlane") != META_DBFIRST_ORIGINAL_CONTROL_PLANE or
            Path(request["transactionRoot"]) != META_DBFIRST_TRANSACTION or
            request["transactionJournalSha256"] != META_DBFIRST_NEGATIVE_JOURNAL_SHA256 or
            request["lockSha256"] != META_DBFIRST_LOCK_SHA256 or
            continuation_argument(original, "--generation-retirement-intent-sha256") !=
            META_DBFIRST_INTENT_SHA256 or
            any(flag in original for flag in (
                "--runtime-cache-reconciliation",
                "--runtime-cache-reconciliation-sha256"))):
        raise Denied("continuation_meta_dbfirst_scope")
    negative_journal_output = absolute(
        request.get("negativeJournalOutput"), "continuation_negative_journal_output")
    acceptance = META_DBFIRST_TRANSACTION / "acceptance.private.txt"
    bound_regular(acceptance, META_DBFIRST_ACCEPTANCE_SHA256, modes={0o600})
    return {
        "schemaVersion": 1,
        "kind": RUNTIME_CACHE_KIND,
        "releaseId": META_DBFIRST_RELEASE,
        "targetCommit": META_DBFIRST_TARGET,
        "transactionRoot": str(META_DBFIRST_TRANSACTION),
        "indexSha256": META_DBFIRST_INDEX_SHA256,
        "manifestSha256": META_DBFIRST_MANIFEST_SHA256,
        "retirementIntentSha256": META_DBFIRST_INTENT_SHA256,
        "originalControlPlane": binding["controlPlane"],
        "continuationControlPlane": successor_head,
        "continuationDriverSha256": request["driverSha256"],
        "negativeJournal": {
            "path": str(negative_journal_output),
            "sha256": request["transactionJournalSha256"],
        },
        "acceptanceSha256": META_DBFIRST_ACCEPTANCE_SHA256,
        "lockSha256": META_DBFIRST_LOCK_SHA256,
        "cacheEntries": meta_dbfirst_cache_inventory(),
    }


def derive_failed_finalize_continuation(
    request: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Produce a new authenticated cache authority and recovery request.

    The existing first-finalize argv is the sole argument source; only the
    authenticated driver and cache binding can change.
    """
    root = Path(request["transactionRoot"])
    authenticate_root(root)
    journal_path = Path(request["transactionJournal"])
    lock_path = Path(request["lockPath"])
    if journal_path != root / "transaction.v1.private.json":
        raise Denied("continuation_journal_path")
    journal = json_object(bound_regular(
        journal_path, request["transactionJournalSha256"], modes={0o600}),
        journal_path.name)
    if (journal.get("state") != "FAILED" or
            journal.get("recoveryAction") != "finalize" or
            journal.get("saveCount") not in (0, 1) or
            journal.get("deployedMarkerCreated") is not False or
            journal.get("lockDigest") != request["lockSha256"]):
        raise Denied("continuation_journal_state")
    bound_regular(lock_path, request["lockSha256"], modes={0o600})
    prior_path = Path(request["priorRequest"])
    prior = json_object(bound_regular(
        prior_path, request["priorRequestSha256"], modes={0o600}), prior_path.name)
    prior_action = prior.get("action")
    base_keys = {
        "schemaVersion", "action", "lockPath", "transactionRoot",
        "driver", "driverSha256", "finalizeArgv",
    }
    binding = journal.get("binding")
    if not isinstance(binding, dict):
        raise Denied("continuation_journal_binding")
    meta_dbfirst_profile = binding.get("release") == META_DBFIRST_RELEASE
    initial_meta_dbfirst_cache = (
        prior_action == "finalize" and
        meta_dbfirst_profile and
        "--runtime-cache-reconciliation" not in prior.get("finalizeArgv", []) and
        "--runtime-cache-reconciliation-sha256" not in prior.get("finalizeArgv", [])
    )
    if prior_action == "finalize":
        expected_keys = base_keys
        ordinal, required_save = 2, 0
        evidence_predicate = (b"runtime_cache_reconciliation_binding"
                              if initial_meta_dbfirst_cache else
                              b"control_plane_succession_script:deploy")
    elif prior_action == "finalize_continuation":
        expected_keys = base_keys | {"attemptOrdinal", "evidenceOutputs", "recovery"}
        # A post-save continuation is the direct ordinal-02 successor.  ED74
        # retains its exact historical predicate; 41D admits only the closed
        # final-dump identity family emitted after the durable save checkpoint.
        if prior.get("attemptOrdinal") != 2:
            raise Denied("continuation_prior_ordinal")
        ordinal, required_save = 3, 1
        evidence_predicate = b"final_dump_field:worker:logs"
        recovery = prior.get("recovery")
        if (not isinstance(recovery, dict) or
                set(recovery) != {
                    "priorRequest", "priorRequestSha256", "negativeJournal",
                    "negativeJournalSha256", "priorEvidence",
                } or
                recovery.get("negativeJournal") != str(journal_path)):
            raise Denied("continuation_prior_chain")
    else:
        raise Denied("continuation_prior_request")
    if (set(prior) != expected_keys or prior.get("schemaVersion") != 1 or
            prior.get("transactionRoot") != str(root) or
            prior.get("lockPath") != str(lock_path) or
            journal.get("saveCount") != required_save):
        raise Denied("continuation_prior_request")
    original = prior["finalizeArgv"]
    if (not isinstance(original, list) or len(original) < 5 or
            original[:4] != ["/usr/bin/python3", "-B", prior["driver"], "finalize"]):
        raise Denied("continuation_prior_argv")
    expected = {
        "--release": binding.get("release"),
        "--target": binding.get("target"),
        "--control-plane": binding.get("controlPlane"),
        "--components": ",".join(binding.get("components", [])),
        "--transaction-root": str(root),
    }
    if any(continuation_argument(original, flag) != value
           for flag, value in expected.items()):
        raise Denied("continuation_prior_scope")
    evidence: dict[str, dict[str, str]] = {}
    for name in ("stdout", "stderr", "exit"):
        path = (root / f"fixed-current-finalize-continuation.{name}.private.txt"
                if ordinal == 2 else root /
                f"fixed-current-finalize-continuation-attempt-02.{name}.private.txt")
        if ordinal == 3:
            prior_output = prior.get("evidenceOutputs")
            if not isinstance(prior_output, dict) or (
                    set(prior_output) != {"stdout", "stderr", "exit"} or
                    prior_output.get(name) != str(path)):
                raise Denied("continuation_prior_evidence_scope")
        raw, _ = stable_regular(path, modes={0o600})
        evidence[name] = {"path": str(path), "sha256": sha256(raw)}
    stderr, _ = stable_regular(Path(evidence["stderr"]["path"]), modes={0o600})
    exit_bytes, _ = stable_regular(Path(evidence["exit"]["path"]), modes={0o600})
    if meta_dbfirst_profile and ordinal == 3:
        evidence_matches = stderr in {
            b"DEPLOY_DENY:final_dump_field:api:logs\n",
            b"DEPLOY_DENY:final_dump_field:frontend:logs\n",
            b"DEPLOY_DENY:final_dump_field:worker:logs\n",
        }
    else:
        evidence_matches = evidence_predicate in stderr
    if exit_bytes != b"2\n" or not evidence_matches:
        raise Denied("continuation_prior_failure_evidence")

    driver = Path(request["driver"])
    wrapper = Path(request["wrapper"])
    bound_regular(driver, request["driverSha256"], modes={0o500, 0o600})
    bound_regular(wrapper, request["wrapperSha256"], modes={0o500, 0o600})
    repo = driver.parent.parent
    result = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        capture_output=True, text=True, check=False,
    )
    if result.returncode or not SHA40.fullmatch(result.stdout.strip()):
        raise Denied("continuation_successor_head")
    head = result.stdout.strip()
    authenticate_checkout(
        driver, request["driverSha256"], wrapper, request["wrapperSha256"], head)
    if initial_meta_dbfirst_cache:
        if (head == binding.get("controlPlane") or
                request["driverSha256"] == prior["driverSha256"]):
            raise Denied("continuation_successor_not_changed")
        historic_driver = subprocess.run(
            ["git", "-C", str(repo), "show",
             f"{binding['controlPlane']}:scripts/converta-deploy.py"],
            capture_output=True, check=False,
        )
        if (historic_driver.returncode or
                sha256(historic_driver.stdout) != prior["driverSha256"]):
            raise Denied("continuation_original_driver")
        new_cache = meta_dbfirst_cache_manifest(request, journal, binding, original, head)
        old_cache_path = None
    else:
        old_cache_path = Path(continuation_argument(
            original, "--runtime-cache-reconciliation"))
        old_cache_sha = continuation_argument(
            original, "--runtime-cache-reconciliation-sha256")
        historic = json_object(bound_regular(
            old_cache_path, old_cache_sha, modes={0o600}), old_cache_path.name)
        if (historic.get("kind") != RUNTIME_CACHE_KIND or
                historic.get("releaseId") != binding.get("release") or
                historic.get("targetCommit") != binding.get("target") or
                historic.get("transactionRoot") != str(root) or
                historic.get("originalControlPlane") != binding.get("controlPlane") or
                historic.get("continuationDriverSha256") != prior.get("driverSha256")):
            raise Denied("continuation_original_cache_scope")
        if (head == historic.get("continuationControlPlane") or
                request["driverSha256"] == prior["driverSha256"]):
            raise Denied("continuation_successor_not_changed")
        new_cache = dict(historic)
        new_cache["continuationControlPlane"] = head
        new_cache["continuationDriverSha256"] = request["driverSha256"]
    cache_output = Path(request["cacheManifestOutput"])
    request_output = Path(request["finalizeRequestOutput"])
    negative_output = (Path(request["negativeJournalOutput"])
                       if initial_meta_dbfirst_cache else None)
    if (cache_output == request_output or
            (old_cache_path is not None and cache_output == old_cache_path) or
            (negative_output is not None and
             (negative_output in {cache_output, request_output} or
              negative_output.parent != request_output.parent)) or
            cache_output.parent != request_output.parent):
        raise Denied("continuation_output_scope")
    cache_raw = (
        json.dumps(new_cache, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode()
    argv = list(original)
    argv[2] = str(driver)
    if initial_meta_dbfirst_cache:
        argv.extend([
            "--runtime-cache-reconciliation", str(cache_output),
            "--runtime-cache-reconciliation-sha256", sha256(cache_raw),
        ])
    else:
        cache_index = argv.index("--runtime-cache-reconciliation")
        cache_sha_index = argv.index("--runtime-cache-reconciliation-sha256")
        argv[cache_index + 1] = str(cache_output)
        argv[cache_sha_index + 1] = sha256(cache_raw)
    outputs = {
        name: str(root / f"fixed-current-finalize-continuation-attempt-{ordinal:02d}.{name}.private.txt")
        for name in ("stdout", "stderr", "exit")
    }
    next_request = {
        "schemaVersion": 1, "action": "finalize_continuation",
        "attemptOrdinal": ordinal, "lockPath": str(lock_path),
        "transactionRoot": str(root), "driver": str(driver),
        "driverSha256": request["driverSha256"],
        "finalizeArgv": argv, "evidenceOutputs": outputs,
        "recovery": {
            "priorRequest": str(prior_path),
            "priorRequestSha256": request["priorRequestSha256"],
            "negativeJournal": str(journal_path),
            "negativeJournalSha256": request["transactionJournalSha256"],
            "priorEvidence": evidence,
        },
    }
    return new_cache, next_request


def derive_consumed_driver_finalize_continuation(
    request: dict[str, Any]
) -> dict[str, Any]:
    """Continue finalize with the driver sealed by the consumed authority.

    The successor checkout supplies only this administrative wrapper.  The
    executable driver is derived from the original consumed execution binding;
    callers cannot nominate or replace it and no cache authority is created.
    """
    root = Path(request["transactionRoot"])
    authenticate_root(root)
    journal_path = Path(request["transactionJournal"])
    lock_path = Path(request["lockPath"])
    if journal_path != root / "transaction.v1.private.json":
        raise Denied("consumed_continuation_journal_path")
    journal = json_object(bound_regular(
        journal_path, request["transactionJournalSha256"], modes={0o600}),
        journal_path.name)
    if (journal.get("state") != "FAILED" or
            journal.get("recoveryAction") != "finalize" or
            journal.get("saveCount") not in (0, 1) or
            journal.get("deployedMarkerCreated") is not False or
            journal.get("lockDigest") != request["lockSha256"]):
        raise Denied("consumed_continuation_journal_state")
    bound_regular(lock_path, request["lockSha256"], modes={0o600})
    binding = journal.get("binding")
    if (not isinstance(binding, dict) or
            "consumedControlPlaneExecution" not in binding or
            "controlPlaneTree" not in binding):
        raise Denied("consumed_continuation_journal_binding")

    prior_path = Path(request["priorRequest"])
    prior = json_object(bound_regular(
        prior_path, request["priorRequestSha256"], modes={0o600}), prior_path.name)
    prior_action = prior.get("action")
    base_keys = {"schemaVersion", "action", "lockPath", "transactionRoot",
                 "driver", "driverSha256", "finalizeArgv"}
    if prior_action == "finalize":
        expected_keys = base_keys
        ordinal, required_save = 2, 0
        evidence_paths = {
            name: root / f"fixed-current-finalize-continuation.{name}.private.txt"
            for name in ("stdout", "stderr", "exit")
        }
        allowed_stderr = {b"DEPLOY_DENY:consumed_control_plane_driver\n"}
    elif prior_action == "finalize_continuation":
        expected_keys = base_keys | {
            "attemptOrdinal", "evidenceOutputs", "recovery", "wrapper", "wrapperSha256",
            "wrapperControlPlane"}
        if prior.get("attemptOrdinal") != 2:
            raise Denied("consumed_continuation_prior_ordinal")
        ordinal, required_save = 3, 1
        evidence_paths = {
            name: root /
            f"fixed-current-finalize-continuation-attempt-02.{name}.private.txt"
            for name in ("stdout", "stderr", "exit")
        }
        if prior.get("evidenceOutputs") != {
                name: str(path) for name, path in evidence_paths.items()}:
            raise Denied("consumed_continuation_prior_evidence_scope")
        allowed_stderr = {
            b"DEPLOY_DENY:final_dump_field:api:logs\n",
            b"DEPLOY_DENY:final_dump_field:frontend:logs\n",
            b"DEPLOY_DENY:final_dump_field:worker:logs\n",
        }
    else:
        raise Denied("consumed_continuation_prior_request")
    if (set(prior) != expected_keys or prior.get("schemaVersion") != 1 or
            prior.get("transactionRoot") != str(root) or
            prior.get("lockPath") != str(lock_path) or
            journal.get("saveCount") != required_save):
        raise Denied("consumed_continuation_prior_request")
    original = prior.get("finalizeArgv")
    if (not isinstance(original, list) or len(original) < 5 or
            original[:4] != ["/usr/bin/python3", "-B", prior["driver"], "finalize"] or
            "--runtime-cache-reconciliation" in original or
            "--runtime-cache-reconciliation-sha256" in original):
        raise Denied("consumed_continuation_prior_argv")
    expected_scope = {
        "--release": binding.get("release"),
        "--target": binding.get("target"),
        "--control-plane": binding.get("controlPlane"),
        "--components": ",".join(binding.get("components", [])),
        "--transaction-root": str(root),
    }
    if any(continuation_argument(original, flag) != value
           for flag, value in expected_scope.items()):
        raise Denied("consumed_continuation_prior_scope")

    runtime_manifest = absolute(binding.get("runtimeManifest"),
                                "consumed_continuation_runtime_manifest")
    consumed_path, consumed = consumed_control_plane_execution(
        binding["consumedControlPlaneExecution"], binding["controlPlaneTree"],
        control_plane=binding["controlPlane"], runtime_manifest=runtime_manifest,
        runtime_manifest_sha256=binding["runtimeManifestSha256"],
        transaction_root=root)
    consumed_driver = consumed["driver"]
    driver = Path(consumed_driver["path"])
    driver_sha = consumed_driver["sha256"]
    if (driver_sha != prior.get("driverSha256") or
            continuation_argument(original, "--control-plane-tree") !=
            binding["controlPlaneTree"] or
            continuation_argument(original, "--consumed-control-plane-execution") !=
            str(consumed_path) or
            continuation_argument(original,
                                  "--consumed-control-plane-execution-sha256") !=
            binding["consumedControlPlaneExecution"]["authoritySha256"]):
        raise Denied("consumed_continuation_driver_binding")

    evidence: dict[str, dict[str, str]] = {}
    for name, path in evidence_paths.items():
        raw, _ = stable_regular(path, modes={0o600})
        evidence[name] = {"path": str(path), "sha256": sha256(raw)}
    stderr, _ = stable_regular(evidence_paths["stderr"], modes={0o600})
    exit_bytes, _ = stable_regular(evidence_paths["exit"], modes={0o600})
    if stderr not in allowed_stderr or exit_bytes != b"2\n":
        raise Denied("consumed_continuation_prior_failure_evidence")

    wrapper = Path(request["wrapper"])
    bound_regular(wrapper, request["wrapperSha256"], modes={0o500, 0o600})
    authenticate_wrapper_checkout(
        wrapper, request["wrapperSha256"], request["wrapperControlPlane"])

    output = Path(request["finalizeRequestOutput"])
    if output.parent != prior_path.parent or output == prior_path:
        raise Denied("consumed_continuation_output_scope")
    argv = list(original)
    argv[2] = str(driver)
    outputs = {
        name: str(root /
                  f"fixed-current-finalize-continuation-attempt-{ordinal:02d}.{name}.private.txt")
        for name in ("stdout", "stderr", "exit")
    }
    return {
        "schemaVersion": 1, "action": "finalize_continuation",
        "attemptOrdinal": ordinal, "lockPath": str(lock_path),
        "transactionRoot": str(root), "driver": str(driver),
        "driverSha256": driver_sha, "wrapper": str(wrapper),
        "wrapperSha256": request["wrapperSha256"],
        "wrapperControlPlane": request["wrapperControlPlane"], "finalizeArgv": argv,
        "evidenceOutputs": outputs,
        "recovery": {
            "priorRequest": str(prior_path),
            "priorRequestSha256": request["priorRequestSha256"],
            "negativeJournal": str(journal_path),
            "negativeJournalSha256": request["transactionJournalSha256"],
            "priorEvidence": evidence,
        },
    }


def derive_consumed_cache_finalize_continuation(
        request: dict[str, Any]
) -> tuple[bytes, dict[str, Any], dict[str, Any]]:
    """Bind a pre-save cache denial to the consumed original and successor.

    This is deliberately separate from the historical V1 recovery profiles and
    from the normal V2 route.  The original consumed execution remains immutable;
    only an authenticated successor driver may add the sealed cache authority.
    """
    root = Path(request["transactionRoot"])
    authenticate_root(root)
    journal_path = Path(request["transactionJournal"])
    acceptance_path = Path(request["acceptance"])
    lock_path = Path(request["lockPath"])
    if (journal_path != root / "transaction.v1.private.json" or
            acceptance_path != root / "acceptance.private.txt"):
        raise Denied("consumed_cache_transaction_paths")
    journal_raw = bound_regular(
        journal_path, request["transactionJournalSha256"], modes={0o600})
    journal = json_object(journal_raw, journal_path.name)
    binding = journal.get("binding")
    if (not isinstance(binding, dict) or
            binding.get("components") not in (
                ["api", "frontend"], ["api", "frontend", "worker"]) or
            journal.get("state") != "FAILED" or
            journal.get("recoveryAction") != "finalize" or
            journal.get("saveCount") != 0 or
            journal.get("deployedMarkerCreated") is not False or
            journal.get("lockDigest") != request["lockSha256"] or
            binding.get("transactionRoot") != str(root) or
            "consumedControlPlaneExecution" not in binding or
            not SHA40.fullmatch(str(binding.get("controlPlaneTree", "")))):
        raise Denied("consumed_cache_journal_state")
    bound_regular(lock_path, request["lockSha256"], modes={0o600})
    acceptance_raw = bound_regular(
        acceptance_path, request["acceptanceSha256"], modes={0o600})
    runtime_path = absolute(binding.get("runtimeManifest"),
                            "consumed_cache_runtime_manifest")
    runtime_sha = str(binding.get("runtimeManifestSha256", ""))
    runtime = json_object(
        bound_regular(runtime_path, runtime_sha, modes={0o600}), runtime_path.name)
    validate_acceptance_authority(
        acceptance_path, acceptance_raw, binding, root, runtime)

    prior_path = Path(request["priorRequest"])
    prior = json_object(bound_regular(
        prior_path, request["priorRequestSha256"], modes={0o600}), prior_path.name)
    expected_prior = {
        "schemaVersion", "action", "lockPath", "transactionRoot", "driver",
        "driverSha256", "wrapper", "wrapperSha256", "wrapperControlPlane",
        "finalizeArgv",
    }
    original = prior.get("finalizeArgv")
    if (set(prior) != expected_prior or prior.get("schemaVersion") != 1 or
            prior.get("action") != "finalize" or
            prior.get("transactionRoot") != str(root) or
            prior.get("lockPath") != str(lock_path) or
            not isinstance(original, list) or len(original) < 5 or
            original[:4] != ["/usr/bin/python3", "-B", prior["driver"], "finalize"] or
            "--runtime-cache-reconciliation" in original or
            "--runtime-cache-reconciliation-sha256" in original):
        raise Denied("consumed_cache_prior_request")
    expected_scope = {
        "--release": binding.get("release"),
        "--target": binding.get("target"),
        "--control-plane": binding.get("controlPlane"),
        "--control-plane-tree": binding.get("controlPlaneTree"),
        "--components": ",".join(binding.get("components", [])),
        "--runtime-manifest": str(runtime_path),
        "--runtime-manifest-sha256": runtime_sha,
        "--transaction-root": str(root),
    }
    if any(continuation_argument(original, flag) != value
           for flag, value in expected_scope.items()):
        raise Denied("consumed_cache_prior_scope")
    consumed_path, consumed = consumed_control_plane_execution(
        binding["consumedControlPlaneExecution"], binding["controlPlaneTree"],
        control_plane=binding["controlPlane"], runtime_manifest=runtime_path,
        runtime_manifest_sha256=runtime_sha, transaction_root=root)
    original_driver = consumed["driver"]
    if (prior.get("driver") != original_driver.get("path") or
            prior.get("driverSha256") != original_driver.get("sha256") or
            continuation_argument(original, "--consumed-control-plane-execution") !=
            str(consumed_path) or
            continuation_argument(original,
                                  "--consumed-control-plane-execution-sha256") !=
            binding["consumedControlPlaneExecution"]["authoritySha256"]):
        raise Denied("consumed_cache_original_driver")

    evidence: dict[str, dict[str, str]] = {}
    for name in ("stdout", "stderr", "exit"):
        path = root / f"fixed-current-finalize-continuation.{name}.private.txt"
        raw, _ = stable_regular(path, modes={0o600})
        evidence[name] = {"path": str(path), "sha256": sha256(raw)}
    stderr = bound_regular(Path(evidence["stderr"]["path"]),
                           evidence["stderr"]["sha256"], modes={0o600})
    exit_raw = bound_regular(Path(evidence["exit"]["path"]),
                            evidence["exit"]["sha256"], modes={0o600})
    if (stderr != b"DEPLOY_DENY:runtime_cache_reconciliation_binding\n" or
            exit_raw != b"2\n"):
        raise Denied("consumed_cache_failure_evidence")

    driver = Path(request["driver"])
    wrapper = Path(request["wrapper"])
    bound_regular(driver, request["driverSha256"], modes={0o500, 0o600})
    bound_regular(wrapper, request["wrapperSha256"], modes={0o500, 0o600})
    head_result = subprocess.run(
        ["git", "-C", str(driver.parent.parent), "rev-parse", "HEAD"],
        capture_output=True, text=True, check=False)
    successor = head_result.stdout.strip()
    if (head_result.returncode or not SHA40.fullmatch(successor) or
            successor == binding["controlPlane"] or
            request["driverSha256"] == original_driver["sha256"]):
        raise Denied("consumed_cache_successor")
    authenticate_checkout(driver, request["driverSha256"], wrapper,
                          request["wrapperSha256"], successor)

    release = str(binding.get("release", ""))
    release_root = RELEASES_ROOT / release
    index_raw, _ = stable_regular(release_root / "index.sha256", modes={0o644})
    manifest_raw, _ = stable_regular(release_root / "manifest.json", modes={0o644})
    retirement = binding.get("generationRetirement")
    if (not isinstance(retirement, dict) or
            not SHA256.fullmatch(str(retirement.get("intentSha256", "")))):
        raise Denied("consumed_cache_retirement")
    negative_output = Path(request["negativeJournalOutput"])
    cache_output = Path(request["cacheManifestOutput"])
    request_output = Path(request["finalizeRequestOutput"])
    if (len({negative_output, cache_output, request_output}) != 3 or
            len({negative_output.parent, cache_output.parent,
                 request_output.parent}) != 1):
        raise Denied("consumed_cache_output_scope")
    cache = {
        "schemaVersion": 1,
        "kind": RUNTIME_CACHE_KIND_V3,
        "cachePolicy": RUNTIME_CACHE_POLICY_V2,
        "releaseId": release,
        "targetCommit": binding["target"],
        "transactionRoot": str(root),
        "indexSha256": sha256(index_raw),
        "manifestSha256": sha256(manifest_raw),
        "runtimeManifestSha256": runtime_sha,
        "retirementIntentSha256": retirement["intentSha256"],
        "originalControlPlane": binding["controlPlane"],
        "controlPlaneTree": binding["controlPlaneTree"],
        "consumedControlPlaneExecutionSha256":
            binding["consumedControlPlaneExecution"]["authoritySha256"],
        "originalDriverSha256": original_driver["sha256"],
        "continuationControlPlane": successor,
        "continuationDriverSha256": request["driverSha256"],
        "negativeJournal": {
            "path": str(negative_output),
            "sha256": request["transactionJournalSha256"],
        },
        "priorRequest": {
            "path": str(prior_path), "sha256": request["priorRequestSha256"],
        },
        "priorEvidence": evidence,
        "acceptanceSha256": request["acceptanceSha256"],
        "lockSha256": request["lockSha256"],
        "cacheEntries": next_image_cache_inventory(
            release, sha256(index_raw), sha256(manifest_raw)),
    }
    cache_raw = (json.dumps(cache, sort_keys=True, separators=(",", ":")) + "\n").encode()
    argv = list(original)
    argv[2] = str(driver)
    argv.extend([
        "--runtime-cache-reconciliation", str(cache_output),
        "--runtime-cache-reconciliation-sha256", sha256(cache_raw),
    ])
    outputs = {
        name: str(root /
                  f"fixed-current-finalize-continuation-attempt-02.{name}.private.txt")
        for name in ("stdout", "stderr", "exit")
    }
    next_request = {
        "schemaVersion": 1, "action": "finalize_continuation",
        "attemptOrdinal": 2, "lockPath": str(lock_path),
        "transactionRoot": str(root), "driver": str(driver),
        "driverSha256": request["driverSha256"], "wrapper": str(wrapper),
        "wrapperSha256": request["wrapperSha256"],
        "wrapperControlPlane": successor, "finalizeArgv": argv,
        "evidenceOutputs": outputs,
        "recovery": {
            "priorRequest": str(prior_path),
            "priorRequestSha256": request["priorRequestSha256"],
            "negativeJournal": str(journal_path),
            "negativeJournalSha256": request["transactionJournalSha256"],
            "priorEvidence": evidence,
        },
    }
    return journal_raw, cache, next_request


def publish_consumed_cache_finalize_continuation(
        request: dict[str, Any]
) -> dict[str, Any]:
    journal_raw, cache, next_request = derive_consumed_cache_finalize_continuation(request)
    journal_receipt = publish_raw(Path(request["negativeJournalOutput"]), journal_raw)
    cache_receipt = publish(
        {"finalizeRequestOutput": request["cacheManifestOutput"]}, cache)
    request_receipt = publish(request, next_request)
    return {
        "result": "CONSUMED_CONTROL_PLANE_CACHE_FINALIZE_CONTINUATION_MATERIALIZED",
        "request": request_receipt,
        "cacheReconciliation": cache_receipt,
        "negativeJournalAuthority": journal_receipt,
    }


def _replace_argument(argv: list[str], flag: str, value: str) -> None:
    current = continuation_argument(argv, flag)
    argv[argv.index(flag) + 1] = value
    if current == value:
        raise Denied(f"external_retirement_successor_unchanged:{flag}")


PRIVATE_DATA_OVERLAY = {
    "path": "api-runtime/.data",
    "classification": "PRIVATE_DATA_NEVER_RETIRE",
    "state": "ACTIVE_DEPENDENCY",
    "retirableOn": "NEVER_AUTOMATIC",
}
P0_WORKER_RESTART_EVIDENCE_KIND = "P0_INCIDENT_SERVICE_RECOVERY_WORKER_RESTART_V1"
P0_WORKER_RESTART_RECOVERY_KIND = (
    "FIXED_CURRENT_AUTHORIZED_P0_WORKER_RESTART_FINALIZE_CONTINUATION_V1"
)


def _process_configuration(snapshot: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value for key, value in snapshot.items()
        if key not in {"pid", "startTicks", "restartCount"}
    }


def _same_restart_configuration(
        previous: dict[str, Any], authorized: dict[str, Any]) -> bool:
    before = _process_configuration(previous)
    after = _process_configuration(authorized)
    if before == after:
        return True
    before_logs = before.get("logs")
    after_logs = after.get("logs")
    if (not isinstance(before_logs, dict) or
            not isinstance(after_logs, dict) or
            before_logs.get("merge") is not None or
            after_logs.get("merge") is not True):
        return False
    normalized = dict(before)
    normalized["logs"] = {**before_logs, "merge": True}
    return normalized == after


def _derive_p0_worker_restart_authority(
        request: dict[str, Any], journal: dict[str, Any], journal_path: Path,
        lock_path: Path,
) -> bytes:
    evidence_path = Path(request["workerRestartEvidence"])
    evidence_raw = bound_regular(
        evidence_path, request["workerRestartEvidenceSha256"], modes={0o600})
    evidence = json_object(evidence_raw, evidence_path.name)
    required = {
        "schemaVersion", "kind", "reason", "transactionRoot", "releaseId",
        "targetCommit", "components", "journalSha256", "lockSha256",
        "processName", "before", "after", "command", "updateEnv", "pm2Save",
        "apiRestarted", "frontendRestarted",
    }
    binding = journal.get("binding", {})
    if (set(evidence) != required or evidence.get("schemaVersion") != 1 or
            evidence.get("kind") != P0_WORKER_RESTART_EVIDENCE_KIND or
            evidence.get("reason") != "P0_INCIDENT_SERVICE_RECOVERY" or
            evidence.get("transactionRoot") != str(request["transactionRoot"]) or
            evidence.get("releaseId") != binding.get("release") or
            evidence.get("targetCommit") != binding.get("target") or
            evidence.get("components") != ["api", "worker"] or
            evidence.get("journalSha256") != request["transactionJournalSha256"] or
            evidence.get("lockSha256") != request["lockSha256"] or
            evidence.get("processName") != "re7-whatsapp-web-worker" or
            evidence.get("command") != ["restart", "re7-whatsapp-web-worker"] or
            evidence.get("updateEnv") is not False or
            evidence.get("pm2Save") is not False or
            evidence.get("apiRestarted") is not False or
            evidence.get("frontendRestarted") is not False):
        raise Denied("p0_worker_restart_evidence")
    before = evidence.get("before")
    after = evidence.get("after")
    historical = journal.get("candidate", {}).get("processes", {}).get("worker")
    if (not isinstance(before, dict) or not isinstance(after, dict) or
            before != historical or not _same_restart_configuration(before, after) or
            not all(isinstance(snapshot.get(name), int) for snapshot in
                    (before, after) for name in ("pid", "startTicks", "restartCount")) or
            after["restartCount"] != before["restartCount"] + 1 or
            after["pid"] == before["pid"] or
            after["startTicks"] == before["startTicks"]):
        raise Denied("p0_worker_restart_transition")
    return canonical({
        "schemaVersion": 1,
        "kind": P0_WORKER_RESTART_RECOVERY_KIND,
        "transactionRoot": str(request["transactionRoot"]),
        "releaseId": binding["release"],
        "targetCommit": binding["target"],
        "components": ["api", "worker"],
        "negativeJournal": {
            "path": str(journal_path),
            "sha256": request["transactionJournalSha256"],
        },
        "lock": {"path": str(lock_path), "sha256": request["lockSha256"]},
        "restartEvidence": {
            "path": str(evidence_path),
            "sha256": request["workerRestartEvidenceSha256"],
        },
        "previousWorker": before,
        "authorizedWorker": after,
        "reason": "P0_INCIDENT_SERVICE_RECOVERY",
        "singleRestart": True,
        "updateEnv": False,
        "pm2Save": False,
    })


def _external_handoff_private_data_contract(
        argv: list[str]
) -> tuple[Path, str]:
    """Recover the already-sealed modern contract from the external handoff."""
    if "--generation-retirement-handoff" in argv:
        handoff_path = Path(continuation_argument(
            argv, "--generation-retirement-handoff"))
        handoff_sha = continuation_argument(
            argv, "--generation-retirement-handoff-sha256")
    else:
        intent_path = Path(continuation_argument(
            argv, "--generation-retirement-intent"))
        intent_sha = continuation_argument(
            argv, "--generation-retirement-intent-sha256")
        intent = json_object(bound_regular(
            intent_path, intent_sha, modes={0o600}), intent_path.name)
        handoff_binding = intent.get("externalHandoff")
        if (not isinstance(handoff_binding, dict) or
                set(handoff_binding) != {"path", "sha256"}):
            raise Denied("private_data_retirement_handoff")
        handoff_path = absolute(
            handoff_binding.get("path"), "private_data_retirement_handoff")
        handoff_sha = str(handoff_binding.get("sha256", ""))
    handoff = json_object(
        bound_regular(handoff_path, handoff_sha, modes={0o600}), handoff_path.name)
    if handoff.get("schemaVersion") == 4:
        predecessor = handoff.get("predecessorHandoff")
        if (not isinstance(predecessor, dict) or
                set(predecessor) != {"path", "sha256"}):
            raise Denied("private_data_retirement_handoff")
        handoff_path = absolute(
            predecessor.get("path"), "private_data_retirement_handoff")
        handoff = json_object(bound_regular(
            handoff_path, str(predecessor.get("sha256", "")), modes={0o600}),
            handoff_path.name)
    contract_binding = handoff.get("contract")
    if (handoff.get("schemaVersion") not in {1, 2, 3} or
            not isinstance(contract_binding, dict) or
            set(contract_binding) != {"path", "sha256"}):
        raise Denied("private_data_retirement_handoff")
    contract_path = absolute(
        contract_binding.get("path"), "private_data_retirement_contract")
    contract_sha = str(contract_binding.get("sha256", ""))
    contract = json_object(bound_regular(
        contract_path, contract_sha, modes={0o600}), contract_path.name)
    if contract.get("privateDataOverlay") != PRIVATE_DATA_OVERLAY:
        raise Denied("private_data_retirement_contract")
    return contract_path, contract_sha


def derive_private_data_external_retirement_finalize_continuation(
        request: dict[str, Any]
) -> tuple[bytes, bytes, bytes | None, dict[str, Any]]:
    """Resume only the authenticated CA636-class pre-save overlay denial."""
    root = Path(request["transactionRoot"])
    authenticate_root(root)
    journal_path = Path(request["transactionJournal"])
    acceptance_path = Path(request["acceptance"])
    lock_path = Path(request["lockPath"])
    if (journal_path != root / "transaction.v1.private.json" or
            acceptance_path != root / "acceptance.private.txt"):
        raise Denied("private_data_retirement_transaction_paths")
    journal_raw = bound_regular(
        journal_path, request["transactionJournalSha256"], modes={0o600})
    journal = json_object(journal_raw, journal_path.name)
    binding = journal.get("binding")
    if (not isinstance(binding, dict) or journal.get("state") != "FAILED" or
            journal.get("recoveryAction") != "finalize" or
            journal.get("saveCount") != 0 or
            journal.get("deployedMarkerCreated") is not False or
            journal.get("lockDigest") != request["lockSha256"] or
            binding.get("components") != ["api", "worker"] or
            binding.get("transactionRoot") != str(root)):
        raise Denied("private_data_retirement_journal_state")
    lock_raw = bound_regular(lock_path, request["lockSha256"], modes={0o600})
    if sha256(lock_raw) != journal.get("lockDigest"):
        raise Denied("private_data_retirement_lock")
    worker_temporal_raw = (_derive_p0_worker_restart_authority(
        request, journal, journal_path, lock_path)
        if "workerRestartEvidence" in request else None)

    runtime_path = absolute(
        binding.get("runtimeManifest"), "private_data_retirement_runtime_manifest")
    runtime_sha = str(binding.get("runtimeManifestSha256", ""))
    runtime = json_object(bound_regular(
        runtime_path, runtime_sha, modes={0o600}), runtime_path.name)
    acceptance_raw = bound_regular(
        acceptance_path, request["acceptanceSha256"], modes={0o600})
    validate_acceptance_authority(
        acceptance_path, acceptance_raw, binding, root, runtime)
    release = str(binding.get("release", ""))
    if not release or (RELEASES_ROOT / release / "DEPLOYED").exists() or \
            (RELEASES_ROOT / release / "DEPLOYED").is_symlink():
        raise Denied("private_data_retirement_marker")

    prior_path = Path(request["priorRequest"])
    prior = json_object(bound_regular(
        prior_path, request["priorRequestSha256"], modes={0o600}), prior_path.name)
    original = prior.get("finalizeArgv")
    if (prior.get("schemaVersion") != 1 or prior.get("action") != "finalize" or
            prior.get("transactionRoot") != str(root) or
            prior.get("lockPath") != str(lock_path) or not isinstance(original, list) or
            original[:4] != ["/usr/bin/python3", "-B", prior.get("driver"), "finalize"] or
            "--runtime-cache-reconciliation" in original or
            "--runtime-cache-reconciliation-sha256" in original):
        raise Denied("private_data_retirement_prior_request")
    expected_scope = {
        "--release": binding.get("release"), "--target": binding.get("target"),
        "--control-plane": binding.get("controlPlane"),
        "--components": "api,worker", "--runtime-manifest": str(runtime_path),
        "--runtime-manifest-sha256": runtime_sha,
        "--transaction-root": str(root),
    }
    if any(continuation_argument(original, flag) != value
           for flag, value in expected_scope.items()):
        raise Denied("private_data_retirement_prior_scope")
    consumed_path, consumed = consumed_control_plane_execution(
        binding.get("consumedControlPlaneExecution"), binding.get("controlPlaneTree"),
        control_plane=binding["controlPlane"], runtime_manifest=runtime_path,
        runtime_manifest_sha256=runtime_sha, transaction_root=root)
    consumed_driver = consumed["driver"]
    if (prior.get("driver") != consumed_driver.get("path") or
            prior.get("driverSha256") != consumed_driver.get("sha256") or
            continuation_argument(original, "--consumed-control-plane-execution") !=
            str(consumed_path) or
            continuation_argument(
                original, "--consumed-control-plane-execution-sha256") !=
            binding["consumedControlPlaneExecution"]["authoritySha256"]):
        raise Denied("private_data_retirement_original_driver")

    evidence: dict[str, dict[str, str]] = {}
    evidence_raw: dict[str, bytes] = {}
    for name in ("stdout", "stderr", "exit"):
        path = root / f"fixed-current-finalize-continuation.{name}.private.txt"
        raw, _ = stable_regular(path, modes={0o600})
        evidence[name] = {"path": str(path), "sha256": sha256(raw)}
        evidence_raw[name] = raw
    if (evidence_raw["stdout"] != b"" or
            evidence_raw["stderr"] !=
            b"DEPLOY_DENY:external_retirement_verification\n" or
            evidence_raw["exit"] != b"2\n"):
        raise Denied("private_data_retirement_failure_evidence")

    original_tool = Path(continuation_argument(
        original, "--generation-retirement-tool"))
    original_tool_sha = continuation_argument(
        original, "--generation-retirement-tool-sha256")
    bound_regular(original_tool, original_tool_sha, modes={0o500, 0o600})
    diagnostic_command = [
        sys.executable, "-B", str(original_tool), "check-external-retirement",
        "--intent", continuation_argument(original, "--generation-retirement-intent"),
        "--intent-sha256", continuation_argument(
            original, "--generation-retirement-intent-sha256"),
        "--authorization", continuation_argument(
            original, "--generation-retirement-authorization"),
        "--authorization-sha256", continuation_argument(
            original, "--generation-retirement-authorization-sha256"),
        "--deployment-lock", str(lock_path),
        "--root-policy", continuation_argument(
            original, "--generation-retirement-root-policy"),
        "--root-policy-sha256", continuation_argument(
            original, "--generation-retirement-root-policy-sha256"),
    ]
    diagnostic = subprocess.run(diagnostic_command, check=False, capture_output=True)
    expected_internal = (
        b"GENERATION_RETIREMENT_DENY:external_handoff_installation_verification:"
        b"RELEASE_DENY:forbidden_release_entry:api-runtime/.data\n")
    if (diagnostic.returncode != 2 or diagnostic.stdout != b"" or
            diagnostic.stderr != expected_internal):
        raise Denied("private_data_retirement_causal_predicate")
    contract_path, contract_sha = _external_handoff_private_data_contract(original)
    successor_driver = Path(request["driver"])
    wrapper = Path(request["wrapper"])
    successor_tool = Path(request["retirementTool"])
    bound_regular(successor_driver, request["driverSha256"], modes={0o500, 0o600})
    bound_regular(wrapper, request["wrapperSha256"], modes={0o500, 0o600})
    bound_regular(successor_tool, request["retirementToolSha256"], modes={0o500, 0o600})
    successor = request["wrapperControlPlane"]
    authenticate_wrapper_checkout(wrapper, request["wrapperSha256"], successor)
    blob = subprocess.run([
        "git", "-C", str(wrapper.parent.parent), "show",
        f"{successor}:scripts/generation-retirement.py",
    ], capture_output=True, check=False)
    if (successor_tool.parent != wrapper.parent or
            successor_tool.name != "generation-retirement.py" or
            request["retirementToolSha256"] == original_tool_sha or
            blob.returncode or sha256(blob.stdout) != request["retirementToolSha256"]):
        raise Denied("private_data_retirement_successor_tool")
    driver_blob = subprocess.run([
        "git", "-C", str(wrapper.parent.parent), "show",
        f"{successor}:scripts/converta-deploy.py",
    ], capture_output=True, check=False)
    if (successor_driver.parent != wrapper.parent or
            successor_driver.name != "converta-deploy.py" or
            driver_blob.returncode or
            sha256(driver_blob.stdout) != request["driverSha256"]):
        raise Denied("private_data_retirement_successor_driver")

    diagnostic_raw = canonical({
        "schemaVersion": 1,
        "kind": "FIXED_CURRENT_PRIVATE_DATA_RETIREMENT_PRE_SAVE_DENIAL_V1",
        "transactionRoot": str(root),
        "releaseId": binding["release"],
        "targetCommit": binding["target"],
        "components": ["api", "worker"],
        "priorRequestSha256": request["priorRequestSha256"],
        "negativeJournalSha256": request["transactionJournalSha256"],
        "lockSha256": request["lockSha256"],
        "consumedExecution": binding["consumedControlPlaneExecution"],
        "originalDriver": consumed_driver,
        "successorDriver": {"path": str(successor_driver),
                            "sha256": request["driverSha256"]},
        "originalRetirementTool": {"path": str(original_tool),
                                   "sha256": original_tool_sha},
        "successorRetirementTool": {"path": str(successor_tool),
                                    "sha256": request["retirementToolSha256"]},
        "artifactContract": {"path": str(contract_path), "sha256": contract_sha},
        "stdoutSha256": sha256(diagnostic.stdout),
        "stderrSha256": sha256(diagnostic.stderr),
        "exitCode": diagnostic.returncode,
        "outerPredicate": "external_retirement_verification",
        "internalPredicate": (
            "external_handoff_installation_verification:RELEASE_DENY:"
            "forbidden_release_entry:api-runtime/.data"),
        "privateDataOverlay": PRIVATE_DATA_OVERLAY,
        "zeroSave": True,
    })

    argv = list(original)
    argv[2] = str(successor_driver)
    outputs = {
        name: str(root /
                  f"fixed-current-finalize-continuation-attempt-02.{name}.private.txt")
        for name in ("stdout", "stderr", "exit")
    }
    next_request = {
        "schemaVersion": 1, "action": "finalize_continuation",
        "attemptOrdinal": 2, "lockPath": str(lock_path),
        "transactionRoot": str(root), "driver": str(successor_driver),
        "driverSha256": request["driverSha256"], "wrapper": str(wrapper),
        "wrapperSha256": request["wrapperSha256"],
        "wrapperControlPlane": successor, "finalizeArgv": argv,
        "evidenceOutputs": outputs,
        "recovery": {
            "priorRequest": str(prior_path),
            "priorRequestSha256": request["priorRequestSha256"],
            "negativeJournal": str(journal_path),
            "negativeJournalSha256": request["transactionJournalSha256"],
            "priorEvidence": evidence,
            "externalRetirementProfile": {
                "kind": "PRIVATE_DATA_OVERLAY_CONTRACT_PROPAGATION_V1",
                "diagnostic": {"path": request["diagnosticOutput"],
                               "sha256": sha256(diagnostic_raw)},
                "originalRetirementTool": {"path": str(original_tool),
                                           "sha256": original_tool_sha},
                "successorRetirementTool": {"path": str(successor_tool),
                                            "sha256": request["retirementToolSha256"]},
                "artifactContract": {"path": str(contract_path),
                                     "sha256": contract_sha},
            },
        },
    }
    if worker_temporal_raw is not None:
        next_request["recovery"]["externalRetirementProfile"][
            "workerTemporalSuccession"] = {
                "path": request["workerTemporalAuthorityOutput"],
                "sha256": sha256(worker_temporal_raw),
            }
    return journal_raw, diagnostic_raw, worker_temporal_raw, next_request


def publish_private_data_external_retirement_finalize_continuation(
        request: dict[str, Any]
) -> dict[str, Any]:
    journal_raw, diagnostic_raw, worker_temporal_raw, next_request = \
        derive_private_data_external_retirement_finalize_continuation(request)
    journal_receipt = publish_raw(Path(request["negativeJournalOutput"]), journal_raw)
    diagnostic_receipt = publish_raw(Path(request["diagnosticOutput"]), diagnostic_raw)
    worker_receipt = (publish_raw(
        Path(request["workerTemporalAuthorityOutput"]), worker_temporal_raw)
        if worker_temporal_raw is not None else None)
    request_receipt = publish(request, next_request)
    return {
        "result": "PRIVATE_DATA_EXTERNAL_RETIREMENT_FINALIZE_CONTINUATION_MATERIALIZED",
        "request": request_receipt, "negativeJournalAuthority": journal_receipt,
        "causalDiagnostic": diagnostic_receipt,
        **({"workerTemporalSuccession": worker_receipt}
           if worker_receipt is not None else {}),
    }


def derive_external_retirement_finalize_continuation(
        request: dict[str, Any]
) -> tuple[bytes, bytes, bytes, dict[str, Any]]:
    """Recover only the proven pre-save external retirement profile denial."""
    root = Path(request["transactionRoot"])
    authenticate_root(root)
    journal_path = Path(request["transactionJournal"])
    acceptance = Path(request["acceptance"])
    lock = Path(request["lockPath"])
    if (journal_path != root / "transaction.v1.private.json" or
            acceptance != root / "acceptance.private.txt"):
        raise Denied("external_retirement_transaction_paths")
    journal_raw = bound_regular(
        journal_path, request["transactionJournalSha256"], modes={0o600})
    journal = json_object(journal_raw, journal_path.name)
    binding = journal.get("binding")
    if (not isinstance(binding, dict) or journal.get("state") != "FAILED" or
            journal.get("recoveryAction") != "finalize" or
            journal.get("saveCount") != 0 or
            journal.get("deployedMarkerCreated") is not False or
            binding.get("components") != ["api", "frontend"] or
            binding.get("transactionRoot") != str(root) or
            journal.get("lockDigest") != request["lockSha256"]):
        raise Denied("external_retirement_journal_state")
    bound_regular(acceptance, request["acceptanceSha256"], modes={0o600})
    bound_regular(lock, request["lockSha256"], modes={0o600})

    prior_path = Path(request["priorRequest"])
    prior = json_object(bound_regular(
        prior_path, request["priorRequestSha256"], modes={0o600}), prior_path.name)
    original = prior.get("finalizeArgv")
    if (prior.get("schemaVersion") != 1 or prior.get("action") != "finalize" or
            prior.get("transactionRoot") != str(root) or
            prior.get("lockPath") != str(lock) or not isinstance(original, list) or
            original[:4] != ["/usr/bin/python3", "-B", prior.get("driver"), "finalize"]):
        raise Denied("external_retirement_prior_request")
    expected_scope = {
        "--release": binding.get("release"), "--target": binding.get("target"),
        "--control-plane": binding.get("controlPlane"),
        "--components": "api,frontend",
        "--runtime-manifest": binding.get("runtimeManifest"),
        "--runtime-manifest-sha256": binding.get("runtimeManifestSha256"),
        "--transaction-root": str(root),
    }
    if any(continuation_argument(original, flag) != value
           for flag, value in expected_scope.items()):
        raise Denied("external_retirement_prior_scope")
    consumed_path, consumed = consumed_control_plane_execution(
        binding.get("consumedControlPlaneExecution"), binding.get("controlPlaneTree"),
        control_plane=binding["controlPlane"],
        runtime_manifest=Path(binding["runtimeManifest"]),
        runtime_manifest_sha256=binding["runtimeManifestSha256"],
        transaction_root=root)
    if (continuation_argument(original, "--consumed-control-plane-execution") !=
            str(consumed_path) or
            continuation_argument(
                original, "--consumed-control-plane-execution-sha256") !=
            binding["consumedControlPlaneExecution"]["authoritySha256"]):
        raise Denied("external_retirement_original_driver")

    evidence: dict[str, dict[str, str]] = {}
    evidence_raw: dict[str, bytes] = {}
    for name in ("stdout", "stderr", "exit"):
        path = root / f"fixed-current-finalize-continuation.{name}.private.txt"
        raw, _ = stable_regular(path, modes={0o600})
        evidence[name] = {"path": str(path), "sha256": sha256(raw)}
        evidence_raw[name] = raw
    if (evidence_raw["stdout"] != b"" or
            evidence_raw["stderr"] != b"DEPLOY_DENY:external_retirement_verification\n" or
            evidence_raw["exit"] != b"2\n"):
        raise Denied("external_retirement_failure_evidence")

    original_tool = Path(continuation_argument(original, "--generation-retirement-tool"))
    original_tool_sha = continuation_argument(
        original, "--generation-retirement-tool-sha256")
    bound_regular(original_tool, original_tool_sha, modes={0o500, 0o600})
    diagnostic_command = [
        sys.executable, "-B", str(original_tool), "check-external-retirement",
        "--intent", continuation_argument(original, "--generation-retirement-intent"),
        "--intent-sha256", continuation_argument(
            original, "--generation-retirement-intent-sha256"),
        "--authorization", continuation_argument(
            original, "--generation-retirement-authorization"),
        "--authorization-sha256", continuation_argument(
            original, "--generation-retirement-authorization-sha256"),
        "--deployment-lock", str(lock),
        "--root-policy", continuation_argument(
            original, "--generation-retirement-root-policy"),
        "--root-policy-sha256", continuation_argument(
            original, "--generation-retirement-root-policy-sha256"),
    ]
    diagnostic = subprocess.run(diagnostic_command, check=False, capture_output=True)
    if (diagnostic.returncode != 2 or diagnostic.stdout != b"" or
            diagnostic.stderr !=
            b"GENERATION_RETIREMENT_DENY:external_handoff_runtime_cache_marker\n"):
        raise Denied("external_retirement_causal_predicate")
    diagnostic_raw = canonical({
        "schemaVersion": 1,
        "kind": "FIXED_CURRENT_EXTERNAL_RETIREMENT_PRE_SAVE_DENIAL_V1",
        "priorRequestSha256": request["priorRequestSha256"],
        "negativeJournalSha256": request["transactionJournalSha256"],
        "originalRetirementToolSha256": original_tool_sha,
        "stdoutSha256": sha256(diagnostic.stdout),
        "stderrSha256": sha256(diagnostic.stderr),
        "exitCode": diagnostic.returncode,
        "predicate": "external_handoff_runtime_cache_marker",
        "zeroSave": True,
    })

    driver = Path(request["driver"])
    wrapper = Path(request["wrapper"])
    retirement_tool = Path(request["retirementTool"])
    bound_regular(driver, request["driverSha256"], modes={0o500, 0o600})
    bound_regular(wrapper, request["wrapperSha256"], modes={0o500, 0o600})
    bound_regular(retirement_tool, request["retirementToolSha256"], modes={0o500, 0o600})
    if (retirement_tool.parent != driver.parent or
            retirement_tool.name != "generation-retirement.py" or
            request["retirementToolSha256"] == original_tool_sha):
        raise Denied("external_retirement_successor_tool")
    head_result = subprocess.run(
        ["git", "-C", str(driver.parent.parent), "rev-parse", "HEAD"],
        capture_output=True, text=True, check=False)
    successor = head_result.stdout.strip()
    if (head_result.returncode or not SHA40.fullmatch(successor) or
            successor == binding["controlPlane"] or
            request["driverSha256"] == consumed["driver"]["sha256"]):
        raise Denied("external_retirement_successor")
    authenticate_checkout(driver, request["driverSha256"], wrapper,
                          request["wrapperSha256"], successor)
    blob = subprocess.run(
        ["git", "-C", str(driver.parent.parent), "show",
         f"{successor}:scripts/generation-retirement.py"],
        capture_output=True, check=False)
    if blob.returncode or sha256(blob.stdout) != request["retirementToolSha256"]:
        raise Denied("external_retirement_successor_tool")

    cache_path_value = continuation_argument(original, "--runtime-cache-reconciliation")
    cache_sha_value = continuation_argument(
        original, "--runtime-cache-reconciliation-sha256")
    old_cache = json_object(bound_regular(
        Path(cache_path_value), cache_sha_value, modes={0o600}),
        Path(cache_path_value).name)
    prior_driver = Path(prior["driver"])
    prior_wrapper = Path(request["priorWrapper"])
    prior_control_plane = old_cache.get("continuationControlPlane")
    if (old_cache.get("kind") != RUNTIME_CACHE_KIND_V2 or
            old_cache.get("originalControlPlane") != binding["controlPlane"] or
            old_cache.get("releaseId") != binding["release"] or
            old_cache.get("targetCommit") != binding["target"] or
            old_cache.get("transactionRoot") != str(root) or
            old_cache.get("runtimeManifestSha256") !=
            binding["runtimeManifestSha256"] or
            old_cache.get("retirementIntentSha256") !=
            binding["generationRetirement"]["intentSha256"] or
            old_cache.get("acceptanceSha256") != request["acceptanceSha256"] or
            old_cache.get("lockSha256") != request["lockSha256"] or
            old_cache.get("continuationDriverSha256") != prior["driverSha256"] or
            not SHA40.fullmatch(str(prior_control_plane or "")) or
            prior_control_plane == successor):
        raise Denied("external_retirement_cache_authority")
    authenticate_checkout(
        prior_driver, prior["driverSha256"], prior_wrapper,
        request["priorWrapperSha256"], prior_control_plane)
    # The predecessor cache authority is historical evidence, not a promise
    # that the live, confined Next image cache remains byte-identical while a
    # pre-save retirement-profile denial is being recovered.  Reopen the
    # original release authorities and recapture through the same canonical
    # inventory used by initial materialization.  No other recovery route is
    # permitted to refresh this field.
    refreshed_cache_entries = next_image_cache_inventory(
        binding["release"], old_cache["indexSha256"],
        old_cache["manifestSha256"])
    refreshed_cache = dict(old_cache)
    refreshed_cache["continuationControlPlane"] = successor
    refreshed_cache["continuationDriverSha256"] = request["driverSha256"]
    refreshed_cache["cacheEntries"] = refreshed_cache_entries
    refreshed_cache["retirementToolSuccession"] = {
        "diagnostic": {"path": request["diagnosticOutput"],
                       "sha256": sha256(diagnostic_raw)},
        "original": {"path": str(original_tool), "sha256": original_tool_sha},
        "successor": {"path": str(retirement_tool),
                      "sha256": request["retirementToolSha256"]},
    }
    refreshed_cache_raw = canonical(refreshed_cache)

    argv = list(original)
    argv[2] = str(driver)
    _replace_argument(argv, "--runtime-cache-reconciliation",
                      request["cacheManifestOutput"])
    _replace_argument(argv, "--runtime-cache-reconciliation-sha256",
                      sha256(refreshed_cache_raw))
    outputs = {
        name: str(root /
                  f"fixed-current-finalize-continuation-attempt-02.{name}.private.txt")
        for name in ("stdout", "stderr", "exit")
    }
    next_request = {
        "schemaVersion": 1, "action": "finalize_continuation",
        "attemptOrdinal": 2, "lockPath": str(lock),
        "transactionRoot": str(root), "driver": str(driver),
        "driverSha256": request["driverSha256"], "wrapper": str(wrapper),
        "wrapperSha256": request["wrapperSha256"],
        "wrapperControlPlane": successor, "finalizeArgv": argv,
        "evidenceOutputs": outputs,
        "recovery": {
            "priorRequest": str(prior_path),
            "priorRequestSha256": request["priorRequestSha256"],
            "negativeJournal": str(journal_path),
            "negativeJournalSha256": request["transactionJournalSha256"],
            "priorEvidence": evidence,
            "externalRetirementProfile": {
                "diagnostic": {"path": request["diagnosticOutput"],
                               "sha256": sha256(diagnostic_raw)},
                "originalRetirementTool": {"path": str(original_tool),
                                           "sha256": original_tool_sha},
                "originalWrapper": {"path": str(prior_wrapper),
                                    "sha256": request["priorWrapperSha256"]},
                "successorRetirementTool": {"path": str(retirement_tool),
                                            "sha256": request["retirementToolSha256"]},
                "priorCacheAuthority": {"path": cache_path_value,
                                        "sha256": cache_sha_value},
            },
        },
    }
    return journal_raw, diagnostic_raw, refreshed_cache_raw, next_request


def publish_external_retirement_finalize_continuation(
        request: dict[str, Any]
) -> dict[str, Any]:
    journal_raw, diagnostic_raw, cache_raw, next_request = \
        derive_external_retirement_finalize_continuation(request)
    journal_receipt = publish_raw(Path(request["negativeJournalOutput"]), journal_raw)
    diagnostic_receipt = publish_raw(Path(request["diagnosticOutput"]), diagnostic_raw)
    cache_receipt = publish_raw(Path(request["cacheManifestOutput"]), cache_raw)
    request_receipt = publish(request, next_request)
    return {
        "result": "EXTERNAL_RETIREMENT_FINALIZE_CONTINUATION_MATERIALIZED",
        "request": request_receipt, "negativeJournalAuthority": journal_receipt,
        "causalDiagnostic": diagnostic_receipt, "cacheReconciliation": cache_receipt,
    }


def publish_failed_finalize_continuation(request: dict[str, Any]) -> dict[str, Any]:
    cache, next_request = derive_failed_finalize_continuation(request)
    journal_receipt = None
    if "negativeJournalOutput" in request:
        raw = bound_regular(
            Path(request["transactionJournal"]), request["transactionJournalSha256"],
            modes={0o600})
        journal_receipt = publish_raw(Path(request["negativeJournalOutput"]), raw)
    # Writes are exclusive and immutable. If a later publication fails, preserve
    # every earlier artifact as forensic evidence, never overwrite or retry.
    cache_receipt = publish(
        {"finalizeRequestOutput": request["cacheManifestOutput"]}, cache)
    output = publish(request, next_request)
    result = {
        "result": "FIXED_CURRENT_FINALIZE_CONTINUATION_REQUEST_MATERIALIZED",
        "request": output, "cacheReconciliation": cache_receipt,
    }
    if journal_receipt is not None:
        result["negativeJournalAuthority"] = journal_receipt
    return result

def publish_fixed_current_post_terminal_retirement(request: dict[str, Any]) -> dict[str, Any]:
    authority = request["authority"]
    tool = authority.get("retirementTool", {})
    path = absolute(tool.get("path"), "fixed_current_post_terminal_tool")
    if path != Path(__file__).resolve().with_name("generation-retirement.py"):
        raise Denied("fixed_current_post_terminal_tool")
    raw = bound_regular(path, str(tool.get("sha256", "")), modes={0o600})
    helper = path.with_name("operational_state_contract.py")
    contract_bytes = bound_regular(helper, "b2d0c78000861af97eee7e0173344e03706dd9ed6abb5af09407e10f2958897c", modes={0o600, 0o644})
    namespace = {"__name__": "_retirement_contract"}
    exec(compile(contract_bytes, str(helper), "exec"), namespace)
    def deny(predicate):
        raise Denied(predicate)
    namespace["authenticate_retirement_successor"](
        path, raw, authority,
        lambda journal, digest: bound_regular(journal, digest, modes={0o600}), deny)
    spec = importlib.util.spec_from_file_location("bound_fixed_current_retirement", path)
    module = importlib.util.module_from_spec(spec)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    try:
        derived = module.fixed_current_post_terminal_request(authority)
    except (ValueError, RuntimeError) as error:
        raise Denied(str(error)) from error
    if (Path(derived["lockPath"]).exists() or Path(derived["lockPath"]).is_symlink() or
            any(os.path.lexists(derived[field]) for field in
                ("receiptRoot", "attemptOutput", "executionOutput", "resolutionReceiptOutput"))):
        raise Denied("fixed_current_post_terminal_pre_effect_state")
    return publish(request, derived)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--request-sha256", required=True)
    args = parser.parse_args()
    try:
        request = load_request(args.request, args.request_sha256)
        receipt = (publish_fixed_current_post_terminal_retirement(request)
                   if request["action"] == "materialize_fixed_current_post_terminal_retirement"
                   else publish_private_data_external_retirement_finalize_continuation(request)
                   if request["action"] ==
                   "materialize_private_data_external_retirement_finalize_continuation"
                   else publish_external_retirement_finalize_continuation(request)
                   if request["action"] ==
                   "materialize_external_retirement_finalize_continuation"
                   else publish_consumed_cache_finalize_continuation(request)
                   if request["action"] ==
                   "materialize_consumed_control_plane_cache_finalize_continuation"
                   else publish(
                       request, derive_consumed_driver_finalize_continuation(request))
                   if request["action"] ==
                   "materialize_consumed_control_plane_finalize_continuation"
                   else publish_failed_finalize_continuation(request)
                   if request["action"] == "materialize_fixed_current_finalize_continuation"
                   else publish_initial_cache_finalize(request)
                   if "cacheManifestOutput" in request
                   else publish(request, derive(request)))
        print(json.dumps(receipt, sort_keys=True, separators=(",", ":")))
        return 0
    except (Denied, OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"FIXED_CURRENT_FINALIZE_REQUEST_DENY:{error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
