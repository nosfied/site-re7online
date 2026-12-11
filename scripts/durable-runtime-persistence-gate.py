#!/usr/bin/env python3
"""Fail-closed gate for persistent operational data used across immutable releases."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
from pathlib import Path
from typing import Any

SHA256 = re.compile(r"^[a-f0-9]{64}$")
KIND = "CONVERTA_DURABLE_RUNTIME_PERSISTENCE_GATE_V1"
KIND_V2 = "CONVERTA_DURABLE_RUNTIME_PERSISTENCE_GATE_V2"
KIND_V3 = "CONVERTA_DURABLE_RUNTIME_PERSISTENCE_GATE_V3"
KIND_V4 = "CONVERTA_DURABLE_RUNTIME_PERSISTENCE_GATE_V4"
KIND_V5 = "CONVERTA_DURABLE_RUNTIME_PERSISTENCE_GATE_V5"
COMPILED_AUTHORITY_KIND = "CONVERTA_DURABLE_READ_STATE_COMPILED_AUTHORITY_V1"
PENDING_COMPILED_STATE = "PENDING_BUILD_VERIFY"
COMPILED_RELATIVE_PATHS = {
    "runner": "api-runtime/dist/inbox/readStateReconciliationBatch.js",
    "candidateStorage": "api-runtime/dist/inbox/readStateStore.js",
}
REQUIRED_PHASES = ("qualification", "admission", "preflight", "activation", "acceptance",
                   "finalize", "retirement")
# Rollback is deliberately implicit in the immutable V2-V5 requests.  It is a
# recovery phase of the transaction, not a permission to rewrite the authority
# that admitted the release.  The driver may invoke it only with the bound
# transaction journal present.
PHASES = (*REQUIRED_PHASES, "rollback")
ENFORCEMENT_STATE = "CANONICALLY_ENFORCED"
AUTHORIZATION_RELOCATION_KIND = "CONVERTA_CUTOVER_AUTHORIZATION_RELOCATION_V1"
AUTHORIZATION_RELOCATION_FIELD = "reconciliation.authorization"
AUTHORIZATION_RELOCATION_CONSUMERS = [
    "durable-runtime-persistence-gate.py",
    "converta-deploy.py::_validate_temporal_persistence_authority",
    "converta-deploy.py::_read_state_snapshot_authorization",
    "converta-deploy.py::_seal_read_state_snapshot",
]
ADMINISTRATIVE_SUCCESSION_KIND = (
    "CONVERTA_DURABLE_READ_STATE_ADMINISTRATIVE_SUCCESSION_V1"
)
ADMINISTRATIVE_SUCCESSION_REQUEST_KIND = (
    "CONVERTA_DURABLE_READ_STATE_ADMINISTRATIVE_SUCCESSION_REQUEST_V1"
)


class Denied(RuntimeError):
    pass


def deny(predicate: str) -> None:
    raise Denied(predicate)


def canonical(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def _stable_live_read_state(path: Path, root_value: dict[str, Any]) -> dict[str, Any]:
    """Read one atomically-replaced runtime file without pinning its inode."""
    raw = b""
    for _ in range(8):
        try:
            before = path.lstat()
            fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        except OSError:
            deny("reconciliation_live_destination_absent")
        try:
            opened = os.fstat(fd)
            if stat.S_ISLNK(before.st_mode) or not stat.S_ISREG(opened.st_mode):
                deny("reconciliation_live_destination_identity")
            if (before.st_dev, before.st_ino) != (opened.st_dev, opened.st_ino):
                # The canonical writer publishes with rename(2).  Retry when
                # that replacement wins the lstat/open race; never bless the
                # old inode as the current path.
                continue
            if (
                    (opened.st_uid, opened.st_gid) !=
                    (root_value["ownerUid"], root_value["groupGid"]) or
                    stat.S_IMODE(opened.st_mode) != 0o600 or opened.st_nlink != 1):
                deny("reconciliation_live_destination_identity")
            chunks: list[bytes] = []
            while block := os.read(fd, 1024 * 1024):
                chunks.append(block)
            after = os.fstat(fd)
        finally:
            os.close(fd)
        identity = lambda value: (value.st_dev, value.st_ino, value.st_mode,
                                  value.st_uid, value.st_gid, value.st_size,
                                  value.st_mtime_ns, value.st_ctime_ns, value.st_nlink)
        try:
            current = path.lstat()
        except OSError:
            continue
        if identity(opened) == identity(after) == identity(current):
            raw = b"".join(chunks)
            if len(raw) != opened.st_size:
                deny("reconciliation_live_destination_changed")
            break
    else:
        deny("reconciliation_live_destination_changed")
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        deny("reconciliation_live_destination_json")
    keys = {"lastReadAtByConversationKey", "manuallyUnreadByConversationKey"}
    if not isinstance(value, dict) or set(value) != keys:
        deny("reconciliation_live_destination_schema")
    last_read = value["lastReadAtByConversationKey"]
    manually_unread = value["manuallyUnreadByConversationKey"]
    if (not isinstance(last_read, dict) or not isinstance(manually_unread, dict) or
            any(not isinstance(key, str) or not key or not isinstance(item, str)
                for key, item in last_read.items()) or
            any(not isinstance(key, str) or not key or type(item) is not bool
                for key, item in manually_unread.items())):
        deny("reconciliation_live_destination_schema")
    return value


def _sanitize_read_state_part(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]", "_", value)


def _authenticate_live_destination(
    entry: dict[str, Any], manifest_entry: dict[str, Any], individual: dict[str, Any],
    root_value: dict[str, Any],
) -> None:
    root = Path(root_value["path"])
    request = private_json(Path(str(manifest_entry.get("requestPath", ""))),
                           str(entry.get("requestSha256", "")))
    request_keys = {"schemaVersion", "kind", "operationId", "tenantId", "scope",
                    "persistentRoot", "custodyRoot", "sourceRoots", "sources",
                    "destination", "anonymizationAuthority", "journalPath", "receiptPath"}
    tenant = request.get("tenantId")
    scope = request.get("scope")
    destination_binding = request.get("destination")
    anonymization_binding = request.get("anonymizationAuthority")
    request_root = request.get("persistentRoot")
    try:
        root_info = root.lstat()
    except OSError:
        deny("reconciliation_live_root")
    expected_request_root = {
        "path": str(root), "device": root_info.st_dev, "inode": root_info.st_ino,
        "ownerUid": root_value["ownerUid"], "groupGid": root_value["groupGid"],
        "mode": "0700",
    }
    if (set(request) != request_keys or request.get("schemaVersion") != 2 or
            request.get("kind") != "CONVERTA_INBOX_READ_STATE_RECONCILIATION_V2" or
            request_root != expected_request_root or
            request.get("operationId") != individual.get("operationId") or
            not isinstance(tenant, str) or not tenant or
            not isinstance(scope, dict) or
            not isinstance(destination_binding, dict) or
            set(destination_binding) != {"path", "expectedExistingSha256"} or
            not isinstance(anonymization_binding, dict) or
            set(anonymization_binding) != {"path", "sha256"} or
            request.get("receiptPath") != entry.get("receiptPath") or
            tenant != entry.get("tenantId") or canonical(scope) != canonical(entry.get("scope")) or
            destination_binding.get("path") != entry.get("destinationPath") or
            anonymization_binding.get("sha256") !=
            entry.get("anonymizationAuthoritySha256")):
        deny("reconciliation_live_request_semantics")
    tenant_part = _sanitize_read_state_part(tenant)
    if tenant_part in {".", ".."}:
        deny("reconciliation_live_destination_boundary")
    if scope.get("type") == "shared" and set(scope) == {"type"}:
        expected = root / tenant_part / "shared.json"
    elif (scope.get("type") == "assigned" and
          set(scope) == {"type", "assignedUserId"} and
          isinstance(scope.get("assignedUserId"), str) and scope["assignedUserId"]):
        assigned_part = _sanitize_read_state_part(scope["assignedUserId"])
        if assigned_part in {".", ".."}:
            deny("reconciliation_live_destination_boundary")
        expected = root / tenant_part / "assigned" / f"{assigned_part}.json"
    else:
        deny("reconciliation_live_scope")
    destination = Path(str(entry.get("destinationPath", "")))
    if destination != expected:
        deny("reconciliation_live_destination_boundary")
    for directory in [destination.parent, *destination.parent.parents]:
        if directory == root.parent:
            break
        try:
            info = directory.lstat()
        except OSError:
            deny("reconciliation_live_destination_parent")
        if (directory.is_symlink() or not stat.S_ISDIR(info.st_mode) or
                (info.st_uid, info.st_gid) !=
                (root_value["ownerUid"], root_value["groupGid"]) or
                stat.S_IMODE(info.st_mode) != 0o700):
            deny("reconciliation_live_destination_parent")
    value = _stable_live_read_state(destination, root_value)
    anonymization = private_json(Path(str(anonymization_binding.get("path", ""))),
                                 str(anonymization_binding.get("sha256", "")))
    if (set(anonymization) != {"schemaVersion", "kind", "tenantId", "conversationKeys"} or
            anonymization.get("schemaVersion") != 1 or
            anonymization.get("kind") !=
            "CONVERTA_PRIVACY_ANONYMIZED_CONVERSATION_KEYS" or
            anonymization.get("tenantId") != tenant or
            not isinstance(anonymization.get("conversationKeys"), list) or
            any(not isinstance(key, str) or not key
                for key in anonymization["conversationKeys"]) or
            len(set(anonymization["conversationKeys"])) !=
            len(anonymization["conversationKeys"])):
        deny("reconciliation_live_anonymization_authority")
    observed = (set(value["lastReadAtByConversationKey"]) |
                set(value["manuallyUnreadByConversationKey"]))
    if observed.intersection(anonymization["conversationKeys"]):
        deny("reconciliation_live_anonymized_key")


def private_json(path: Path, expected_sha256: str) -> dict[str, Any]:
    if not path.is_absolute() or not SHA256.fullmatch(expected_sha256):
        deny("request_binding")
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600:
        deny("request_identity")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        deny("request_sha256")
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        deny("request_json")
    if not isinstance(value, dict) or raw != canonical(value):
        deny("request_canonical")
    return value


def resolve_cutover_authorization(
    request: dict[str, Any], *, admission: dict[str, Any] | None = None,
    candidate_identity: dict[str, str] | None = None,
    transaction_root: Path | None = None,
) -> tuple[Path, str, dict[str, Any] | None]:
    """Resolve the sole portable cutover field without weakening private readback."""
    reconciliation = request.get("reconciliation")
    if not isinstance(reconciliation, dict):
        deny("authorization_relocation_reconciliation")
    source_path = Path(str(reconciliation.get("authorization", "")))
    source_sha = str(reconciliation.get("authorizationSha256", ""))
    binding = request.get("authorizationRelocation")
    if binding is None:
        return source_path, source_sha, None
    if not isinstance(binding, dict) or set(binding) != {"path", "sha256"}:
        deny("authorization_relocation_binding")
    relocation = private_json(Path(str(binding.get("path", ""))),
                              str(binding.get("sha256", "")))
    keys = {"schemaVersion", "kind", "operationId", "field", "candidateIdentity",
            "transactionRoot", "source", "destination", "transferReceipt",
            "admissionGate", "consumers", "phases"}
    if (set(relocation) != keys or relocation.get("schemaVersion") != 1 or
            relocation.get("kind") != AUTHORIZATION_RELOCATION_KIND or
            relocation.get("operationId") != reconciliation.get("operationId") or
            relocation.get("field") != AUTHORIZATION_RELOCATION_FIELD or
            relocation.get("consumers") != AUTHORIZATION_RELOCATION_CONSUMERS or
            relocation.get("phases") != list(REQUIRED_PHASES)):
        deny("authorization_relocation_semantics")
    identity = relocation.get("candidateIdentity")
    if (not isinstance(identity, dict) or
            set(identity) != {"generationId", "targetCommit"} or
            not isinstance(identity.get("generationId"), str) or
            not re.fullmatch(r"[0-9a-f]{40}", str(identity.get("targetCommit", ""))) or
            (candidate_identity is not None and identity != candidate_identity)):
        deny("authorization_relocation_candidate")
    declared_transaction = Path(str(relocation.get("transactionRoot", "")))
    if (not declared_transaction.is_absolute() or
            (transaction_root is not None and declared_transaction != transaction_root)):
        deny("authorization_relocation_transaction")
    source = relocation.get("source")
    if (not isinstance(source, dict) or set(source) != {"path", "sha256"} or
            source.get("path") != str(source_path) or source.get("sha256") != source_sha or
            not source_path.is_absolute() or not SHA256.fullmatch(source_sha)):
        deny("authorization_relocation_source")
    destination = relocation.get("destination")
    destination_keys = {"path", "sha256", "device", "inode", "ownerUid", "groupGid",
                        "mode", "nlink"}
    if (not isinstance(destination, dict) or set(destination) != destination_keys or
            destination.get("sha256") != source_sha or destination.get("mode") != "0600" or
            destination.get("nlink") != 1 or
            any(not isinstance(destination.get(key), int)
                for key in ("device", "inode", "ownerUid", "groupGid", "nlink"))):
        deny("authorization_relocation_destination")
    destination_path = Path(str(destination.get("path", "")))
    descriptor = -1
    try:
        descriptor = os.open(destination_path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        before = os.fstat(descriptor)
        chunks: list[bytes] = []
        while chunk := os.read(descriptor, 1024 * 1024):
            chunks.append(chunk)
        after = os.fstat(descriptor)
        raw = b"".join(chunks)
    except OSError:
        deny("authorization_relocation_destination_readback")
    finally:
        if descriptor >= 0:
            os.close(descriptor)
    if (not destination_path.is_absolute() or
            (before.st_dev, before.st_ino, before.st_uid, before.st_gid, before.st_mode,
             before.st_size, before.st_mtime_ns, before.st_ctime_ns) !=
            (after.st_dev, after.st_ino, after.st_uid, after.st_gid, after.st_mode,
             after.st_size, after.st_mtime_ns, after.st_ctime_ns) or
            not stat.S_ISREG(before.st_mode) or stat.S_IMODE(before.st_mode) != 0o600 or
            before.st_nlink != 1 or hashlib.sha256(raw).hexdigest() != source_sha or
            (before.st_dev, before.st_ino, before.st_uid, before.st_gid) !=
            (destination["device"], destination["inode"],
             destination["ownerUid"], destination["groupGid"])):
        deny("authorization_relocation_destination_readback")
    try:
        authorization = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        deny("authorization_relocation_destination_json")
    if not isinstance(authorization, dict) or raw != canonical(authorization):
        deny("authorization_relocation_destination_canonical")
    gate_binding = relocation.get("admissionGate")
    if not isinstance(gate_binding, dict) or set(gate_binding) != {"path", "sha256"}:
        deny("authorization_relocation_admission_binding")
    gate = private_json(Path(str(gate_binding.get("path", ""))),
                        str(gate_binding.get("sha256", "")))
    if (gate.get("schemaVersion") != 5 or gate.get("kind") != KIND_V5 or
            gate.get("candidateIdentity") != identity or
            gate.get("reconciliation", {}).get("authorization") != source["path"] or
            gate.get("reconciliation", {}).get("authorizationSha256") != source_sha or
            (admission is not None and gate != admission)):
        deny("authorization_relocation_admission")
    receipt_binding = relocation.get("transferReceipt")
    if not isinstance(receipt_binding, dict) or set(receipt_binding) != {"path", "sha256"}:
        deny("authorization_relocation_receipt_binding")
    receipt = private_json(Path(str(receipt_binding.get("path", ""))),
                           str(receipt_binding.get("sha256", "")))
    receipt_keys = {"automaticRetry", "bytes", "capturedAtUtc", "destination", "kind",
                    "schemaVersion", "source", "state"}
    if (set(receipt) != receipt_keys or receipt.get("schemaVersion") != 1 or
            receipt.get("kind") != "CONVERTA_PRIVATE_AUTHORITY_TRANSFER_READBACK_V1" or
            receipt.get("state") != "VERIFIED" or receipt.get("automaticRetry") is not False or
            receipt.get("source") != {"path": str(destination_path), "sha256": source_sha} or
            receipt.get("destination") != source or receipt.get("bytes") != len(raw)):
        deny("authorization_relocation_receipt")
    return destination_path, source_sha, relocation


def _entry_identity(entry: dict[str, Any]) -> tuple[str, str, str]:
    scope = entry.get("scope")
    if not isinstance(scope, dict) or scope.get("type") not in {"shared", "assigned"}:
        deny("administrative_succession_entry_scope")
    expected_scope = ({"type"} if scope.get("type") == "shared"
                      else {"type", "assignedUserId"})
    if set(scope) != expected_scope:
        deny("administrative_succession_entry_scope")
    return (str(entry.get("tenantId", "")),
            json.dumps(scope, sort_keys=True, separators=(",", ":")),
            str(entry.get("destinationPath", "")))


def _authorization_entries(value: dict[str, Any], predicate: str) -> dict[tuple[str, str, str], dict[str, Any]]:
    entries = value.get("entries")
    if not isinstance(entries, list) or not entries:
        deny(predicate)
    indexed: dict[tuple[str, str, str], dict[str, Any]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            deny(predicate)
        identity = _entry_identity(entry)
        if not identity[0] or not identity[2] or identity in indexed:
            deny(predicate)
        indexed[identity] = entry
    return indexed


def _source_identity(source: dict[str, Any]) -> tuple[str, str, str]:
    root = source.get("root")
    if (not isinstance(root, dict) or not isinstance(root.get("path"), str) or
            not isinstance(source.get("releaseId"), str) or
            not isinstance(source.get("path"), str)):
        deny("administrative_succession_source")
    return source["releaseId"], source["path"], root["path"]


def validate_administrative_succession_authority(
    authority: dict[str, Any], *, request: dict[str, Any] | None = None,
    require_fresh_snapshot: bool = False,
    successor_transaction_root: Path | None = None,
) -> dict[str, Any]:
    """Authenticate a reduced administrative retry after a terminal rollback.

    The immutable candidate and its compiled Gate V5 remain the authority for
    executable bytes.  This authority may only replace the administrative
    reconciliation attempt with a new, owner-bound strict source reduction.
    """
    keys = {"schemaVersion", "kind", "candidateIdentity", "persistentRoot",
            "priorAttempt", "successor"}
    if (set(authority) != keys or authority.get("schemaVersion") != 1 or
            authority.get("kind") != ADMINISTRATIVE_SUCCESSION_KIND):
        deny("administrative_succession_schema")
    candidate = authority.get("candidateIdentity")
    if (not isinstance(candidate, dict) or
            set(candidate) != {"generationId", "targetCommit"} or
            not isinstance(candidate.get("generationId"), str) or
            not re.fullmatch(r"[0-9a-f]{40}", str(candidate.get("targetCommit", "")))):
        deny("administrative_succession_candidate")
    root = authority.get("persistentRoot")
    if not isinstance(root, str) or not Path(root).is_absolute():
        deny("administrative_succession_root")
    prior = authority.get("priorAttempt")
    successor = authority.get("successor")
    prior_keys = {"transactionRoot", "journal", "runtimeManifest", "gate",
                  "operationId", "aggregateReceiptPath"}
    successor_keys = {"transactionRoot", "plan", "authorization", "operationId",
                      "policy"}
    binding_keys = {"path", "sha256"}
    if (not isinstance(prior, dict) or set(prior) != prior_keys or
            not isinstance(successor, dict) or set(successor) != successor_keys or
            any(not isinstance(prior.get(name), dict) or
                set(prior[name]) != binding_keys
                for name in ("journal", "runtimeManifest", "gate")) or
            any(not isinstance(successor.get(name), dict) or
                set(successor[name]) != binding_keys
                for name in ("plan", "authorization"))):
        deny("administrative_succession_binding")
    prior_root = Path(str(prior.get("transactionRoot", "")))
    successor_root = Path(str(successor.get("transactionRoot", "")))
    if (not prior_root.is_absolute() or not successor_root.is_absolute() or
            prior_root == successor_root or successor.get("policy") != "CB_ONLY"):
        deny("administrative_succession_transaction")
    if (successor_transaction_root is not None and
            successor_root != successor_transaction_root):
        deny("administrative_succession_successor_transaction")

    journal = private_json(Path(prior["journal"]["path"]), prior["journal"]["sha256"])
    binding = journal.get("binding")
    transition = journal.get("readStateCutover")
    previous_releases = journal.get("previous", {}).get("releases")
    if (journal.get("state") != "ROLLED_BACK" or not isinstance(binding, dict) or
            binding.get("release") != candidate["generationId"] or
            binding.get("target") != candidate["targetCommit"] or
            binding.get("transactionRoot") != str(prior_root) or
            not isinstance(transition, dict) or transition.get("state") != "RECOVERED" or
            transition.get("operationId") != prior.get("operationId") or
            journal.get("rollback", {}).get("releaseRole") != "predecessor" or
            not isinstance(previous_releases, dict) or
            set(previous_releases) != {"api", "frontend"} or
            len(set(previous_releases.values())) != 1):
        deny("administrative_succession_terminal_journal")
    predecessor = previous_releases["api"]

    prior_runtime = private_json(Path(prior["runtimeManifest"]["path"]),
                                 prior["runtimeManifest"]["sha256"])
    if binding.get("runtimeManifest") != prior["runtimeManifest"]["path"]:
        deny("administrative_succession_prior_runtime_path")
    if (binding.get("runtimeManifestSha256") != prior["runtimeManifest"]["sha256"] or
            journal.get("preflight", {}).get("runtimeManifestSha256") !=
            prior["runtimeManifest"]["sha256"]):
        deny("administrative_succession_prior_runtime_sha256")
    if prior_runtime.get("durablePersistence") != {
            "request": prior["gate"]["path"],
            "requestSha256": prior["gate"]["sha256"],
    }:
        deny("administrative_succession_prior_gate_binding")
    admission_binding = prior_runtime.get("durablePersistenceAdmission")
    if (not isinstance(admission_binding, dict) or
            set(admission_binding) != {"request", "requestSha256"}):
        deny("administrative_succession_admission")
    admission = private_json(Path(admission_binding["request"]),
                             admission_binding["requestSha256"])
    if (admission.get("schemaVersion") != 5 or admission.get("kind") != KIND_V5 or
            admission.get("candidateIdentity") != candidate):
        deny("administrative_succession_admission")
    prior_gate = private_json(Path(prior["gate"]["path"]), prior["gate"]["sha256"])
    if (prior_gate.get("schemaVersion") != 3 or prior_gate.get("kind") != KIND_V3 or
            prior_gate.get("persistentRoot", {}).get("path") != root or
            prior_gate.get("reconciliation", {}).get("operationId") !=
            prior.get("operationId") or
            prior_gate.get("reconciliation", {}).get("receipt") !=
            prior.get("aggregateReceiptPath")):
        deny("administrative_succession_prior_gate")
    prior_aggregate = Path(str(prior.get("aggregateReceiptPath", "")))
    if (not prior_aggregate.is_absolute() or prior_aggregate.exists() or
            prior_aggregate.is_symlink()):
        deny("administrative_succession_prior_aggregate")
    prior_authorization_path, prior_authorization_sha, _ = resolve_cutover_authorization(
        prior_gate, admission=admission, candidate_identity=candidate,
        transaction_root=prior_root)
    prior_authorization = private_json(prior_authorization_path,
                                       prior_authorization_sha)

    plan = private_json(Path(successor["plan"]["path"]), successor["plan"]["sha256"])
    authorization = private_json(Path(successor["authorization"]["path"]),
                                 successor["authorization"]["sha256"])
    operation = successor.get("operationId")
    if (not isinstance(operation, str) or not operation or
            operation == prior.get("operationId") or
            plan.get("schemaVersion") != 2 or plan.get("kind") !=
            "CONVERTA_READ_STATE_CUTOVER_ADMIN_PLAN_V2" or
            plan.get("operationId") != operation or
            plan.get("persistentRoot", {}).get("path") != root or
            authorization.get("schemaVersion") != 3 or authorization.get("kind") !=
            "CONVERTA_INBOX_READ_STATE_CUTOVER_AUTHORIZATION_V3" or
            authorization.get("operationId") != operation or
            authorization.get("persistentRoot", {}).get("path") != root):
        deny("administrative_succession_successor_authority")
    owner_binding = authorization.get("administrativeAuthority")
    if not isinstance(owner_binding, dict) or set(owner_binding) != binding_keys:
        deny("administrative_succession_owner_binding")
    owner = private_json(Path(owner_binding["path"]), owner_binding["sha256"])
    tenants = sorted({entry.get("tenantId") for entry in plan.get("entries", [])
                      if isinstance(entry, dict)})
    if (owner.get("schemaVersion") != 1 or owner.get("kind") !=
            "CONVERTA_READ_STATE_CUTOVER_AUTHORIZE_ONCE_V1" or
            owner.get("decision") != "AUTHORIZE_ONCE" or
            owner.get("planSha256") != successor["plan"]["sha256"] or
            owner.get("approvedPersistentRoot") != root or
            owner.get("approvedTenants") != tenants or
            not isinstance(owner.get("owner"), str) or not owner["owner"].strip()):
        deny("administrative_succession_owner_authorization")

    prior_entries = _authorization_entries(
        prior_authorization, "administrative_succession_prior_entries")
    successor_entries = _authorization_entries(
        authorization, "administrative_succession_successor_entries")
    plan_entries = _authorization_entries(plan, "administrative_succession_plan_entries")
    if set(successor_entries) != set(prior_entries) or set(plan_entries) != set(prior_entries):
        deny("administrative_succession_scope_expansion")
    prior_releases = set(prior_authorization.get("authorizedSourceReleases", []))
    successor_releases = set(authorization.get("authorizedSourceReleases", []))
    if (not prior_releases or successor_releases != {predecessor} or
            not successor_releases < prior_releases or
            plan.get("authorizedSourceReleases") != sorted(successor_releases) or
            authorization.get("authorizedSourceReleases") != sorted(successor_releases)):
        deny("administrative_succession_source_reduction")
    for identity in sorted(prior_entries):
        old = prior_entries[identity]
        current = successor_entries[identity]
        planned = plan_entries[identity]
        old_sources = {_source_identity(item) for item in old.get("sources", [])}
        current_sources = {_source_identity(item) for item in current.get("sources", [])}
        planned_sources = {
            (str(item.get("releaseId", "")), str(item.get("path", "")),
             str(item.get("rootPath", "")))
            for item in planned.get("sources", []) if isinstance(item, dict)
        }
        if (not current_sources or not current_sources <= old_sources or
                current_sources != planned_sources):
            deny("administrative_succession_entry_reduction")
        if {source[0] for source in current_sources} != successor_releases:
            deny("administrative_succession_entry_source_release")
        if (current.get("anonymizationAuthority", {}).get("sha256") !=
                old.get("anonymizationAuthority", {}).get("sha256") or
                planned.get("anonymizationAuthority", {}).get("sha256") !=
                current.get("anonymizationAuthority", {}).get("sha256")):
            deny("administrative_succession_entry_reduction")
    if (authorization.get("manifestPath") == prior_authorization.get("manifestPath") or
            authorization.get("sealReceiptPath") == prior_authorization.get("sealReceiptPath") or
            authorization.get("aggregateReceiptPath") ==
            prior_authorization.get("aggregateReceiptPath")):
        deny("administrative_succession_fresh_snapshot")
    if (require_fresh_snapshot and any(
                Path(str(authorization.get(name, ""))).exists() or
                Path(str(authorization.get(name, ""))).is_symlink()
                for name in ("manifestPath", "sealReceiptPath", "aggregateReceiptPath"))):
        deny("administrative_succession_fresh_snapshot")
    if request is not None:
        request_reconciliation = request.get("reconciliation", {})
        if (request.get("persistentRoot", {}).get("path") != root or
                request_reconciliation.get("operationId") != operation or
                request_reconciliation.get("authorization") !=
                successor["authorization"]["path"] or
                request_reconciliation.get("authorizationSha256") !=
                successor["authorization"]["sha256"] or
                request_reconciliation.get("manifest") !=
                authorization.get("manifestPath") or
                request_reconciliation.get("receipt") !=
                authorization.get("aggregateReceiptPath") or
                request_reconciliation.get("sealReceipt") !=
                authorization.get("sealReceiptPath") or
                request_reconciliation.get("destinationCount") != len(successor_entries) or
                request.get("unreconciledReleaseDependencies") !=
                sorted(successor_releases)):
            deny("administrative_succession_runtime_binding")
    return {"predecessorReleaseId": predecessor,
            "successorTransactionRoot": str(successor_root),
            "destinationCount": len(successor_entries),
            "authorizedSourceReleases": sorted(successor_releases),
            "priorOperationId": prior["operationId"],
            "successorOperationId": operation}


def resolve_administrative_succession(
    request: dict[str, Any], *, require_fresh_snapshot: bool = False,
    transaction_root: Path | None = None,
) -> dict[str, Any] | None:
    binding = request.get("administrativeSuccession")
    if binding is None:
        return None
    if not isinstance(binding, dict) or set(binding) != {"path", "sha256"}:
        deny("administrative_succession_binding")
    authority = private_json(Path(str(binding.get("path", ""))),
                             str(binding.get("sha256", "")))
    return validate_administrative_succession_authority(
        authority, request=request, require_fresh_snapshot=require_fresh_snapshot,
        successor_transaction_root=transaction_root)


def _authenticated_live_transaction(
    request: dict[str, Any], transaction_root: Path | None,
    reconciliation: dict[str, Any], aggregate_sha256: str,
) -> dict[str, Any]:
    """Bind mutable runtime readback to the transaction that committed it."""
    identity: dict[str, Any] | None = None
    declared_root: Path | None = transaction_root
    succession_binding = request.get("administrativeSuccession")
    relocation_binding = request.get("authorizationRelocation")
    if succession_binding is not None:
        if not isinstance(succession_binding, dict) or set(succession_binding) != {"path", "sha256"}:
            deny("reconciliation_live_transaction_authority")
        authority = private_json(Path(str(succession_binding.get("path", ""))),
                                 str(succession_binding.get("sha256", "")))
        successor = authority.get("successor")
        identity = authority.get("candidateIdentity")
        if not isinstance(successor, dict):
            deny("reconciliation_live_transaction_authority")
        authority_root = Path(str(successor.get("transactionRoot", "")))
        if declared_root is None:
            declared_root = authority_root
        elif declared_root != authority_root:
            deny("reconciliation_live_transaction_root")
    elif relocation_binding is not None:
        if not isinstance(relocation_binding, dict) or set(relocation_binding) != {"path", "sha256"}:
            deny("reconciliation_live_transaction_authority")
        relocation = private_json(Path(str(relocation_binding.get("path", ""))),
                                  str(relocation_binding.get("sha256", "")))
        identity = relocation.get("candidateIdentity")
        authority_root = Path(str(relocation.get("transactionRoot", "")))
        if declared_root is None:
            declared_root = authority_root
        elif declared_root != authority_root:
            deny("reconciliation_live_transaction_root")
    if declared_root is None or not declared_root.is_absolute():
        deny("reconciliation_live_transaction_authority")
    try:
        root_info = declared_root.lstat()
    except OSError:
        deny("reconciliation_live_transaction_root")
    if (declared_root.is_symlink() or not stat.S_ISDIR(root_info.st_mode) or
            stat.S_IMODE(root_info.st_mode) != 0o700):
        deny("reconciliation_live_transaction_root")
    journal_path = declared_root / "transaction.v1.private.json"
    try:
        journal_sha = hashlib.sha256(journal_path.read_bytes()).hexdigest()
    except OSError:
        deny("reconciliation_live_transaction_journal")
    journal = private_json(journal_path, journal_sha)
    binding = journal.get("binding")
    transition = journal.get("readStateCutover")
    durable_commit = transition.get("durableCommit") if isinstance(transition, dict) else None
    persistence = binding.get("durablePersistence") if isinstance(binding, dict) else None
    continuation_failed = (
        journal.get("state") == "FAILED" and
        journal.get("recoveryAction") == "finalize" and
        journal.get("saveCount") == 0 and
        journal.get("deployedMarkerCreated") is False
    )
    if (journal.get("schemaVersion") != 1 or
            (journal.get("state") not in {"AWAITING_ACCEPTANCE", "FINALIZING",
                                          "DEPLOYED_SANITIZED",
                                          "DEPLOYED_RETENTION_INCOMPLETE"} and
             not continuation_failed) or
            not isinstance(binding, dict) or
            binding.get("transactionRoot") != str(declared_root) or
            not isinstance(persistence, dict) or
            set(persistence) != {"request", "requestSha256"} or
            private_json(Path(str(persistence.get("request", ""))),
                         str(persistence.get("requestSha256", ""))) != request or
            not isinstance(transition, dict) or
            transition.get("state") != "AGGREGATE_VERIFIED" or
            transition.get("operationId") != reconciliation.get("operationId") or
            transition.get("aggregateReceiptSha256") != aggregate_sha256 or
            not isinstance(durable_commit, dict) or
            durable_commit.get("state") != "COMMITTED" or
            durable_commit.get("boundary") != "CANDIDATE_API_HEALTHY" or
            durable_commit.get("releaseId") != binding.get("release") or
            (identity is not None and
             (not isinstance(identity, dict) or
              identity.get("generationId") != binding.get("release") or
              identity.get("targetCommit") != binding.get("target")))):
        deny("reconciliation_live_transaction_commit")
    return {"transactionRoot": str(declared_root),
            "journalSha256": journal_sha,
            "boundary": "CANDIDATE_API_HEALTHY"}


def _authenticated_rollback_transaction(
    request: dict[str, Any], transaction_root: Path | None,
    reconciliation: dict[str, Any],
) -> dict[str, Any]:
    """Authenticate the recovery boundary before any rollback effect."""
    if transaction_root is None or not transaction_root.is_absolute():
        deny("rollback_transaction_root")
    try:
        root_info = transaction_root.lstat()
    except OSError:
        deny("rollback_transaction_root")
    if (transaction_root.is_symlink() or not stat.S_ISDIR(root_info.st_mode) or
            stat.S_IMODE(root_info.st_mode) != 0o700):
        deny("rollback_transaction_root")
    journal_path = transaction_root / "transaction.v1.private.json"
    try:
        journal_sha = hashlib.sha256(journal_path.read_bytes()).hexdigest()
    except OSError:
        deny("rollback_transaction_journal")
    journal = private_json(journal_path, journal_sha)
    binding = journal.get("binding")
    persistence = binding.get("durablePersistence") if isinstance(binding, dict) else None
    if (journal.get("schemaVersion") != 1 or
            journal.get("state") not in {"ACTIVATING", "AWAITING_ACCEPTANCE",
                                         "ROLLING_BACK", "FAILED"} or
            not isinstance(binding, dict) or
            binding.get("transactionRoot") != str(transaction_root) or
            not isinstance(persistence, dict) or
            set(persistence) != {"request", "requestSha256"} or
            private_json(Path(str(persistence.get("request", ""))),
                         str(persistence.get("requestSha256", ""))) != request or
            journal.get("saveCount") != 0):
        deny("rollback_transaction_binding")
    transition = journal.get("readStateCutover")
    if transition is None:
        boundary = "PRE_AGGREGATE_PREDECESSOR"
    elif not isinstance(transition, dict):
        deny("rollback_transaction_transition")
    elif transition.get("state") != "AGGREGATE_VERIFIED":
        if transition.get("state") not in {
                "PENDING", "QUIESCE_ATTEMPT", "QUIESCED", "SNAPSHOT_SEALING",
                "SNAPSHOT_SEALED", "RECONCILING", "RECOVERED"}:
            deny("rollback_transaction_transition")
        boundary = "PRE_AGGREGATE_PREDECESSOR"
    else:
        if (transition.get("operationId") != reconciliation.get("operationId") or
                not SHA256.fullmatch(str(transition.get("aggregateReceiptSha256", "")))):
            deny("rollback_transaction_aggregate")
        receipt = Path(str(reconciliation.get("receipt", "")))
        seal = Path(str(reconciliation.get("sealReceipt", "")))
        snapshot_seal = transition.get("snapshotSeal")
        if (not isinstance(snapshot_seal, dict) or
                not SHA256.fullmatch(str(snapshot_seal.get("sealReceiptSha256", "")))):
            deny("rollback_transaction_snapshot_seal")
        aggregate_evidence = "AUTHENTICATED"
        seal_evidence = "AUTHENTICATED"
        try:
            receipt_sha = hashlib.sha256(receipt.read_bytes()).hexdigest()
        except OSError:
            aggregate_evidence = "UNAVAILABLE_OR_DIVERGENT"
        else:
            if receipt_sha != transition["aggregateReceiptSha256"]:
                aggregate_evidence = "UNAVAILABLE_OR_DIVERGENT"
        try:
            seal_sha = hashlib.sha256(seal.read_bytes()).hexdigest()
        except OSError:
            seal_evidence = "UNAVAILABLE_OR_DIVERGENT"
        else:
            if seal_sha != snapshot_seal["sealReceiptSha256"]:
                seal_evidence = "UNAVAILABLE_OR_DIVERGENT"
        durable_commit = transition.get("durableCommit")
        if durable_commit is None:
            boundary = "POST_AGGREGATE_DURABLE_ROLLBACK"
        elif (not isinstance(durable_commit, dict) or
              durable_commit.get("state") != "COMMITTED" or
              durable_commit.get("boundary") != "CANDIDATE_API_HEALTHY" or
              durable_commit.get("releaseId") != binding.get("release")):
            deny("rollback_transaction_commit")
        else:
            boundary = "POST_COMMIT_DURABLE_ROLLBACK"
    progress = journal.get("rollback")
    if isinstance(progress, dict) and progress.get("releaseRole") is not None:
        expected_role = ("predecessor" if boundary == "PRE_AGGREGATE_PREDECESSOR"
                         else "durableRollback")
        if progress.get("releaseRole") != expected_role:
            deny("rollback_transaction_role")
    result = {"transactionRoot": str(transaction_root),
              "journalSha256": journal_sha, "boundary": boundary}
    if transition is not None and transition.get("state") == "AGGREGATE_VERIFIED":
        result["aggregateEvidence"] = aggregate_evidence
        result["sealEvidence"] = seal_evidence
        result["materializationEvidence"] = "AUTHENTICATED"
    return result


def confined_outside(root: Path, release_roots: list[Path]) -> None:
    if not root.is_absolute() or root == Path("/"):
        deny("persistent_root_absolute")
    for release_root in release_roots:
        if not release_root.is_absolute():
            deny("release_root_absolute")
        if root == release_root or release_root in root.parents or root in release_root.parents:
            deny("persistent_root_release_overlap")


def validate_external_admission_authority(binding: Any, root_value: dict[str, Any]) -> dict[str, Any]:
    keys = {"path", "sha256", "operationId", "provisionReceiptSha256",
            "ownerAuthorizationSha256", "materializationRequestSha256",
            "materializerSha256"}
    if (not isinstance(binding, dict) or set(binding) != keys or
            not isinstance(binding.get("operationId"), str) or not binding["operationId"] or
            not SHA256.fullmatch(str(binding.get("provisionReceiptSha256", ""))) or
            not SHA256.fullmatch(str(binding.get("ownerAuthorizationSha256", ""))) or
            not SHA256.fullmatch(str(binding.get("materializationRequestSha256", ""))) or
            not SHA256.fullmatch(str(binding.get("materializerSha256", "")))):
        deny("external_admission_authority_binding")
    authority = private_json(Path(str(binding.get("path", ""))),
                             str(binding.get("sha256", "")))
    authority_keys = {"schemaVersion", "kind", "state", "operationId",
                      "sourceCustody", "persistentRoot", "createdDirectories",
                      "provisioningAuthority", "materializer", "automaticExecution"}
    if (set(authority) != authority_keys or authority.get("schemaVersion") != 1 or
            authority.get("kind") !=
            "CONVERTA_DURABLE_READ_STATE_EXTERNAL_ADMISSION_AUTHORITY_V1" or
            authority.get("state") != "ROOT_PROVISIONED_VERIFIED" or
            authority.get("operationId") != binding["operationId"] or
            authority.get("automaticExecution") is not False):
        deny("external_admission_authority_semantics")
    materializer = authority.get("materializer")
    if (not isinstance(materializer, dict) or
            set(materializer) != {"kind", "sha256"} or
            materializer.get("kind") != "READ_STATE_CUTOVER_AUTHORITY_V1" or
            materializer.get("sha256") != binding["materializerSha256"]):
        deny("external_admission_authority_materializer")
    provisioning = authority.get("provisioningAuthority")
    provisioning_keys = {"planSha256", "provisionIntentSha256",
                         "ownerAuthorizationSha256", "journalSha256",
                         "provisionReceiptSha256", "materializationRequestSha256"}
    if (not isinstance(provisioning, dict) or set(provisioning) != provisioning_keys or
            any(not SHA256.fullmatch(str(provisioning.get(key, "")))
                for key in provisioning_keys) or
            provisioning.get("provisionReceiptSha256") !=
            binding["provisionReceiptSha256"] or
            provisioning.get("ownerAuthorizationSha256") !=
            binding["ownerAuthorizationSha256"] or
            provisioning.get("materializationRequestSha256") !=
            binding["materializationRequestSha256"]):
        deny("external_admission_authority_provenance")
    source_custody = authority.get("sourceCustody")
    physical_keys = {"path", "device", "inode", "ownerUid", "groupGid", "mode"}
    if (not isinstance(source_custody, dict) or set(source_custody) != physical_keys or
            not Path(str(source_custody.get("path", ""))).is_absolute() or
            source_custody.get("mode") != "0700"):
        deny("external_admission_authority_custody")
    physical = authority.get("persistentRoot")
    if (not isinstance(physical, dict) or set(physical) != physical_keys or
            physical.get("path") != root_value["path"] or
            physical.get("ownerUid") != root_value["ownerUid"] or
            physical.get("groupGid") != root_value["groupGid"] or
            physical.get("mode") != root_value["mode"] or
            not isinstance(physical.get("device"), int) or
            not isinstance(physical.get("inode"), int)):
        deny("external_admission_authority_root")
    created = authority.get("createdDirectories")
    if (not isinstance(created, list) or not created or created[-1] != physical or
            any(not isinstance(item, dict) or set(item) != physical_keys for item in created)):
        deny("external_admission_authority_created_directories")
    return authority


def validate_aggregate_materialization(reconciliation: dict[str, Any], manifest_sha: str,
                                       receipt_value: dict[str, Any] | None,
                                       cutover: bool, *, live_evolution: bool = False,
                                       root_value: dict[str, Any] | None = None) -> None:
    manifest = private_json(Path(str(reconciliation.get("manifest", ""))), manifest_sha)
    if (manifest.get("schemaVersion") != 1 or manifest.get("kind") != "CONVERTA_INBOX_READ_STATE_RECONCILIATION_MANIFEST_V1"
            or manifest.get("operationId") != reconciliation["operationId"] or not isinstance(manifest.get("entries"), list)
            or len(manifest["entries"]) != reconciliation.get("destinationCount")):
        deny("reconciliation_manifest_semantics")
    inventory_authority = manifest.get("inventoryAuthority")
    if not isinstance(inventory_authority, dict) or set(inventory_authority) != {"path", "sha256"}:
        deny("reconciliation_inventory_binding")
    inventory = private_json(Path(str(inventory_authority.get("path", ""))), str(inventory_authority.get("sha256", "")))
    if (inventory.get("schemaVersion") != 1 or inventory.get("kind") != "CONVERTA_INBOX_READ_STATE_AUTHORIZED_DESTINATION_INVENTORY_V1"
            or not isinstance(inventory.get("destinations"), list)):
        deny("reconciliation_inventory_semantics")
    if receipt_value is not None and (receipt_value.get("schemaVersion") != 1 or receipt_value.get("kind") != "CONVERTA_INBOX_READ_STATE_RECONCILIATION_AGGREGATE_RECEIPT_V1"
            or receipt_value.get("state") != "VERIFIED" or receipt_value.get("operationId") != reconciliation["operationId"]
            or receipt_value.get("manifestSha256") != manifest_sha or not isinstance(receipt_value.get("entries"), list)
            or receipt_value.get("inventorySha256") != inventory_authority["sha256"]
            or len(receipt_value["entries"]) != len(manifest["entries"])):
        deny("reconciliation_receipt_semantics")
    inventory_entries = {(entry.get("tenantId"), canonical(entry.get("scope")), entry.get("destinationPath"), canonical(entry.get("sourceAuthorities")), entry.get("anonymizationAuthoritySha256")) for entry in inventory["destinations"] if isinstance(entry, dict)}
    manifest_inventory_entries = {(entry.get("tenantId"), canonical(entry.get("scope")), entry.get("destinationPath"), canonical(entry.get("sourceAuthorities")), entry.get("anonymizationAuthoritySha256")) for entry in manifest["entries"] if isinstance(entry, dict)}
    if len(inventory_entries) != len(inventory["destinations"]) or inventory_entries != manifest_inventory_entries:
        deny("reconciliation_inventory_completeness")
    manifest_entries = {(entry.get("tenantId"), canonical(entry.get("scope")), entry.get("destinationPath"), entry.get("requestSha256"), entry.get("receiptPath"), canonical(entry.get("sourceAuthorities")), entry.get("anonymizationAuthoritySha256")) for entry in manifest["entries"] if isinstance(entry, dict)}
    if receipt_value is not None:
        receipt_entries = {(entry.get("tenantId"), canonical(entry.get("scope")), entry.get("destinationPath"), entry.get("requestSha256"), entry.get("receiptPath"), canonical(entry.get("sourceAuthorities")), entry.get("anonymizationAuthoritySha256")) for entry in receipt_value["entries"] if isinstance(entry, dict)}
        if len(manifest_entries) != len(manifest["entries"]) or manifest_entries != receipt_entries:
            deny("reconciliation_receipt_completeness")
        manifest_by_identity = {
            (entry.get("tenantId"), canonical(entry.get("scope")),
             entry.get("destinationPath"), entry.get("requestSha256")): entry
            for entry in manifest["entries"] if isinstance(entry, dict)
        }
        for entry in receipt_value["entries"]:
            individual = private_json(Path(str(entry.get("receiptPath", ""))), str(entry.get("receiptSha256", "")))
            if (individual.get("schemaVersion") != 2 or individual.get("kind") != "CONVERTA_INBOX_READ_STATE_RECONCILIATION_RECEIPT_V2"
                    or individual.get("state") != "VERIFIED" or individual.get("tenantId") != entry.get("tenantId")
                    or individual.get("scope") != entry.get("scope") or individual.get("destinationPath") != entry.get("destinationPath")
                    or individual.get("requestSha256") != entry.get("requestSha256")):
                deny("reconciliation_individual_receipt_semantics")
            if cutover and live_evolution:
                if root_value is None:
                    deny("reconciliation_live_root")
                manifest_entry = manifest_by_identity.get(
                    (entry.get("tenantId"), canonical(entry.get("scope")),
                     entry.get("destinationPath"), entry.get("requestSha256")))
                if not isinstance(manifest_entry, dict):
                    deny("reconciliation_live_manifest_entry")
                _authenticate_live_destination(entry, manifest_entry, individual,
                                               root_value)
            elif cutover:
                destination = Path(str(entry.get("destinationPath", "")))
                try:
                    destination_raw = destination.read_bytes()
                except OSError:
                    deny("reconciliation_destination_readback")
                if hashlib.sha256(destination_raw).hexdigest() != individual.get("destinationSha256"):
                    deny("reconciliation_destination_readback")


def _candidate_root(request: dict[str, Any]) -> Path:
    return Path(next(item["path"] for item in request["releaseRoots"]
                     if item["role"] == "candidate"))


def validate_pending_compiled_bindings(request: dict[str, Any]) -> None:
    identity = request.get("candidateIdentity")
    candidate = _candidate_root(request)
    if (not isinstance(identity, dict) or set(identity) != {"generationId", "targetCommit"} or
            not isinstance(identity.get("generationId"), str) or
            candidate.name != identity.get("generationId") or
            not re.fullmatch(r"[0-9a-f]{40}", str(identity.get("targetCommit", "")))):
        deny("cutover_candidate_identity")
    cutover = request["cutover"]
    for label, relative in COMPILED_RELATIVE_PATHS.items():
        binding = cutover.get(label)
        expected_path = candidate / relative
        if (not isinstance(binding, dict) or
                set(binding) != {"path", "relativePath", "state"} or
                binding.get("state") != PENDING_COMPILED_STATE or
                binding.get("relativePath") != relative or
                Path(str(binding.get("path", ""))) != expected_path):
            deny(f"cutover_{label}_pending_binding")


def validate(request: dict[str, Any], invoked_phase: str | None = None, *,
             transaction_root: Path | None = None) -> dict[str, Any]:
    common = {"schemaVersion", "kind", "surface", "persistentRoot", "releaseRoots",
              "reconciliation", "unreconciledReleaseDependencies"}
    legacy = request.get("schemaVersion") == 1
    external = request.get("schemaVersion") in {4, 5}
    cutover = (request.get("schemaVersion") == 3 or
               (external and "cutover" in request))
    pending_compiled = request.get("schemaVersion") == 5
    relocation = request.get("authorizationRelocation") is not None
    succession = request.get("administrativeSuccession") is not None
    required = common | ({"phase"} if legacy else {"requiredPhases"}) | ({"cutover"} if cutover else set()) | ({"externalAdmissionAuthority"} if external else set()) | ({"candidateIdentity"} if pending_compiled else set()) | ({"authorizationRelocation"} if relocation else set()) | ({"administrativeSuccession"} if succession else set())
    if (set(request) != required or (relocation and request.get("schemaVersion") != 3) or
            (succession and request.get("schemaVersion") != 3) or
            (legacy and request.get("kind") != KIND) or
            (not legacy and not cutover and not external and
             (request.get("schemaVersion") != 2 or request.get("kind") != KIND_V2)) or
            (request.get("schemaVersion") == 3 and request.get("kind") != KIND_V3) or
            (request.get("schemaVersion") == 4 and request.get("kind") != KIND_V4) or
            (pending_compiled and request.get("kind") != KIND_V5)):
        deny("request_schema")
    if legacy:
        declared_phases = (request.get("phase"),)
    else:
        phases = request.get("requiredPhases")
        if phases != list(REQUIRED_PHASES):
            deny("request_phases")
        declared_phases = tuple(phases)
    phase = invoked_phase or declared_phases[0]
    if phase not in PHASES or (phase not in declared_phases and phase != "rollback"):
        deny("request_phase")
    succession_report = (resolve_administrative_succession(
        request, require_fresh_snapshot=phase in {"qualification", "admission", "preflight"})
        if succession else None)
    if request.get("surface") != "INBOX_READ_STATE_V1":
        deny("request_surface")
    root_value = request.get("persistentRoot")
    if not isinstance(root_value, dict) or set(root_value) != {"path", "ownerUid", "groupGid", "mode"}:
        deny("persistent_root_schema")
    root = Path(str(root_value.get("path", "")))
    release_values = request.get("releaseRoots")
    if (not isinstance(release_values, list) or {item.get("role") for item in release_values if isinstance(item, dict)} != {"candidate", "rollback"}
            or not all(isinstance(item, dict) and set(item) == {"role", "path"} and item["role"] in {"candidate", "rollback"} for item in release_values)):
        deny("release_roots_schema")
    release_roots = [Path(item["path"]) for item in release_values]
    confined_outside(root, release_roots)
    if root_value.get("mode") != "0700" or not isinstance(root_value.get("ownerUid"), int) or not isinstance(root_value.get("groupGid"), int):
        deny("persistent_root_policy")
    external_authority = (validate_external_admission_authority(
        request.get("externalAdmissionAuthority"), root_value) if external else None)

    reconciliation = request.get("reconciliation")
    individual_keys = {"required", "state", "receipt", "receiptSha256", "operationId", "tenantId", "scope", "destinationPath"}
    aggregate_keys = {"required", "state", "receipt", "receiptSha256", "operationId",
                      "manifest", "manifestSha256", "destinationCount"}
    cutover_aggregate_keys = {"required", "state", "receipt", "operationId", "manifest",
                              "authorization", "authorizationSha256", "sealReceipt",
                              "destinationCount"}
    allowed_reconciliation_keys = (individual_keys, cutover_aggregate_keys) if cutover else (individual_keys, aggregate_keys)
    if not isinstance(reconciliation, dict) or set(reconciliation) not in allowed_reconciliation_keys:
        deny("reconciliation_schema")
    required_reconciliation = reconciliation.get("required") is True
    expected_state = ("PENDING" if cutover and required_reconciliation else
                      "VERIFIED" if required_reconciliation else "NOT_REQUIRED")
    if reconciliation.get("state") != expected_state:
        deny("reconciliation_state")
    receipt_value: dict[str, Any] | None = None
    if required_reconciliation:
        receipt = Path(str(reconciliation.get("receipt", "")))
        receipt_sha = str(reconciliation.get("receiptSha256", ""))
        if cutover and set(reconciliation) != cutover_aggregate_keys:
            deny("reconciliation_cutover_requires_aggregate")
        rollback_transaction = (_authenticated_rollback_transaction(
            request, transaction_root, reconciliation)
            if cutover and phase == "rollback" else None)
        final_phase = (phase in {"activation", "acceptance", "finalize", "retirement"} or
                       (rollback_transaction is not None and
                        rollback_transaction["boundary"] != "PRE_AGGREGATE_PREDECESSOR"))
        rollback_without_historical_evidence = bool(
            rollback_transaction is not None and
            (rollback_transaction.get("aggregateEvidence") != "AUTHENTICATED" or
             rollback_transaction.get("sealEvidence") != "AUTHENTICATED"))
        if ((not cutover or final_phase or receipt.exists() or receipt.is_symlink()) and
                not rollback_without_historical_evidence):
            if cutover:
                receipt_sha = hashlib.sha256(receipt.read_bytes()).hexdigest()
            receipt_value = private_json(receipt, receipt_sha)
        if set(reconciliation) == individual_keys:
            expected = {"schemaVersion": 2, "kind": "CONVERTA_INBOX_READ_STATE_RECONCILIATION_RECEIPT_V2", "state": "VERIFIED", "operationId": reconciliation["operationId"], "tenantId": reconciliation["tenantId"], "scope": reconciliation["scope"], "destinationPath": reconciliation["destinationPath"]}
            if receipt_value is None or any(receipt_value.get(key) != value for key, value in expected.items()):
                deny("reconciliation_receipt_semantics")
        else:
            manifest_sha = str(reconciliation.get("manifestSha256", ""))
            if cutover:
                authorization_path, authorization_sha, relocation_value = \
                    resolve_cutover_authorization(request)
                if (relocation_value is not None and
                        relocation_value["candidateIdentity"]["generationId"] !=
                        _candidate_root(request).name):
                    deny("authorization_relocation_candidate")
                authorization = private_json(authorization_path, authorization_sha)
                authorization_version = (authorization.get("schemaVersion"), authorization.get("kind"))
                if (authorization_version not in {
                        (1, "CONVERTA_INBOX_READ_STATE_CUTOVER_AUTHORIZATION_V1"),
                        (2, "CONVERTA_INBOX_READ_STATE_CUTOVER_AUTHORIZATION_V2"),
                        (3, "CONVERTA_INBOX_READ_STATE_CUTOVER_AUTHORIZATION_V3")} or
                        authorization.get("operationId") != reconciliation["operationId"] or
                        len(authorization.get("entries", [])) != reconciliation.get("destinationCount") or
                        authorization.get("manifestPath") != reconciliation.get("manifest") or
                        authorization.get("aggregateReceiptPath") != reconciliation.get("receipt") or
                        authorization.get("sealReceiptPath") != reconciliation.get("sealReceipt")):
                    deny("reconciliation_snapshot_authorization_semantics")
                if authorization_version[0] in {2, 3}:
                    for entry in authorization["entries"]:
                        sources = entry.get("sources") if isinstance(entry, dict) else None
                        if (not isinstance(sources, list) or not sources or any(
                                not isinstance(source, dict) or
                                set(source) != {"releaseId", "path", "root", "admission", "privateCopyPath"} or
                                source.get("admission") != "LEGACY_RELEASE_LOCAL_COPY_V1" or
                                not isinstance(source.get("root"), dict) or
                                source["root"].get("mode") != "0755"
                                for source in sources)):
                            deny("reconciliation_snapshot_legacy_authorization")
                seal_path = Path(str(reconciliation.get("sealReceipt", "")))
                if ((final_phase or seal_path.exists() or seal_path.is_symlink()) and
                        not rollback_without_historical_evidence):
                    seal_sha = hashlib.sha256(seal_path.read_bytes()).hexdigest()
                    seal = private_json(seal_path, seal_sha)
                    if (seal.get("schemaVersion") != 1 or seal.get("kind") !=
                            "CONVERTA_INBOX_READ_STATE_FINAL_SNAPSHOT_SEAL_V1" or
                            seal.get("state") != "SEALED" or
                            seal.get("operationId") != reconciliation["operationId"] or
                            seal.get("authorizationSha256") != reconciliation["authorizationSha256"] or
                            seal.get("manifestPath") != reconciliation["manifest"] or
                            seal.get("aggregateReceiptPath") != reconciliation["receipt"] or
                            len(seal.get("entries", [])) != reconciliation.get("destinationCount") or
                            not SHA256.fullmatch(str(seal.get("manifestSha256", "")))):
                        deny("reconciliation_snapshot_seal_semantics")
                    manifest_sha = seal["manifestSha256"]
                elif final_phase and not rollback_without_historical_evidence:
                    deny("reconciliation_snapshot_seal_absent")
            if manifest_sha and not rollback_without_historical_evidence:
                live_transaction = None
                if (cutover and receipt_value is not None and
                        phase in {"acceptance", "finalize", "retirement"}):
                    receipt_sha = hashlib.sha256(receipt.read_bytes()).hexdigest()
                    live_transaction = _authenticated_live_transaction(
                        request, transaction_root, reconciliation, receipt_sha)
                rollback_live_evolution = bool(
                    rollback_transaction is not None and
                    rollback_transaction["boundary"] ==
                    "POST_COMMIT_DURABLE_ROLLBACK")
                try:
                    validate_aggregate_materialization(
                        reconciliation, manifest_sha, receipt_value, cutover,
                        live_evolution=(live_transaction is not None or
                                        rollback_live_evolution),
                        root_value=root_value)
                except Denied as error:
                    recoverable = {
                        "reconciliation_receipt_semantics",
                        "reconciliation_receipt_completeness",
                        "reconciliation_individual_receipt_semantics",
                        "reconciliation_destination_readback",
                    }
                    if (rollback_transaction is None or str(error) not in recoverable or
                            rollback_transaction["boundary"] ==
                            "PRE_AGGREGATE_PREDECESSOR"):
                        raise
                    rollback_transaction["materializationEvidence"] = \
                        "UNAVAILABLE_OR_DIVERGENT"
    elif any(reconciliation.get(key) is not None for key in set(reconciliation) - {"required", "state"}):
        deny("reconciliation_unnecessary")

    dependencies = request.get("unreconciledReleaseDependencies")
    if not isinstance(dependencies, list) or not all(isinstance(item, str) and item for item in dependencies):
        deny("release_dependencies_schema")
    if phase == "retirement" and dependencies and receipt_value is None:
        deny("release_persistent_dependency")

    observation = None
    if phase not in {"qualification", "admission"} or not external:
        try:
            info = root.lstat()
            resolved = root.resolve(strict=True)
        except OSError:
            deny("persistent_root_absent")
        if (not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode) or resolved != root or
                info.st_uid != root_value["ownerUid"] or info.st_gid != root_value["groupGid"] or
                stat.S_IMODE(info.st_mode) != 0o700):
            deny("persistent_root_identity")
        for parent in [root, *root.parents]:
            if parent == Path("/"):
                break
            parent_info = parent.lstat()
            writable = stat.S_IMODE(parent_info.st_mode) & 0o022
            if stat.S_ISLNK(parent_info.st_mode) or (writable and not parent_info.st_mode & stat.S_ISVTX):
                deny("persistent_root_ancestor")
        observation = {"device": info.st_dev, "inode": info.st_ino, "mode": "0700",
                       "ownerUid": info.st_uid, "groupGid": info.st_gid}
        if external and observation != {key: external_authority["persistentRoot"][key]
                                        for key in ("device", "inode", "mode", "ownerUid", "groupGid")}:
            deny("persistent_root_remote_authority_divergence")
    elif phase == "admission":
        observation = dict(external_authority["persistentRoot"])
    if cutover:
        cutover_value = request.get("cutover")
        cutover_keys = {"mode", "runner", "candidateStorage", "pm2",
                        "rollbackCompatibility"}
        if (not isinstance(cutover_value, dict) or set(cutover_value) != cutover_keys or
                cutover_value.get("mode") != "FIRST_RELEASE_LOCAL_TO_DURABLE_V1"):
            deny("cutover_schema")
        labels = (("rollbackCompatibility",) if pending_compiled else
                  ("runner", "candidateStorage", "rollbackCompatibility"))
        for label in labels:
            binding = cutover_value.get(label)
            if (not isinstance(binding, dict) or set(binding) != {"path", "sha256"} or
                    not Path(str(binding.get("path", ""))).is_absolute() or
                    not SHA256.fullmatch(str(binding.get("sha256", "")))):
                deny(f"cutover_{label}_binding")
        if pending_compiled:
            validate_pending_compiled_bindings(request)
            if phase not in {"qualification", "admission"}:
                deny("compiled_authority_pending")
        pm2 = cutover_value.get("pm2")
        if not isinstance(pm2, dict) or set(pm2) != {"candidate", "rollback"}:
            deny("cutover_pm2_binding")
    enforcement = (ENFORCEMENT_STATE if not legacy and invoked_phase is not None
                   else "LEGACY_VALIDATED_NOT_ENFORCED")
    report = {"schemaVersion": 1,
              "kind": "CONVERTA_DURABLE_RUNTIME_PERSISTENCE_GATE_REPORT",
              "result": "PASS", "phase": phase, "surface": request["surface"],
              "persistentRoot": str(root), "observation": observation,
              "reconciliation": ("VERIFIED" if receipt_value is not None else
                                 reconciliation["state"]),
              "unreconciledReleaseDependencies": (
                  [] if receipt_value is not None else dependencies),
              "cutoverMode": request.get("cutover", {}).get("mode"),
              "enforcementState": enforcement}
    if pending_compiled:
        report["candidateIdentity"] = request["candidateIdentity"]
        report["compiledArtifactState"] = PENDING_COMPILED_STATE
    if relocation:
        report["authorizationRelocation"] = "VERIFIED"
    if succession_report is not None:
        report["administrativeSuccession"] = {
            "state": "VERIFIED", **succession_report,
        }
    if 'live_transaction' in locals() and live_transaction is not None:
        report["liveReadStateAuthority"] = live_transaction
    if 'rollback_transaction' in locals() and rollback_transaction is not None:
        report["rollbackAuthority"] = rollback_transaction
    if external:
        report["observationSource"] = (
            "AUTHENTICATED_REMOTE_PROVISION_RECEIPT" if phase == "admission" else
            "LOCAL_PHYSICAL_READBACK" if observation is not None else None)
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("validate",))
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--request-sha256", required=True)
    parser.add_argument("--phase", choices=PHASES)
    args = parser.parse_args()
    try:
        request = private_json(args.request, args.request_sha256)
        print(json.dumps(validate(request, args.phase), sort_keys=True, separators=(",", ":")))
        return 0
    except (Denied, OSError) as error:
        print(f"PERSISTENCE_GATE_DENY:{error}", file=os.sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
