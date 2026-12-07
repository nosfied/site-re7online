#!/usr/bin/env python3
"""Materialize the fixed-current technical-acceptance bytes from a sealed request."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import stat
import sys
from pathlib import Path
from typing import Any


SHA256 = re.compile(r"^[0-9a-f]{64}$")
ACCEPTANCE = "ACEITE TÉCNICO PASS\n".encode("utf-8")
CONTINUITY_PROFILE_KIND = "CONVERTA_INBOX_OPERATIONAL_CONTINUITY_PROFILE_V1"
CONTINUITY_EVIDENCE_KIND = "CONVERTA_INBOX_OPERATIONAL_CONTINUITY_EVIDENCE_V1"
ACCEPTANCE_V2_KIND = "CONVERTA_FIXED_CURRENT_ACCEPTANCE_V2"
CONTINUITY_PROFILE_SHA256 = (
    "0dc6c91a8aac45900c3d5b0e713cfa0f8ee3e7d3527309a7f14f9dc936328569")
CONTINUITY_RESULT_AUTHORITY_KIND = "CONVERTA_INBOX_CONTINUITY_TEST_RESULTS_V2"
CONTINUITY_HUMAN_AUTHORITY_KIND = "CONVERTA_INBOX_CONTINUITY_HUMAN_ACCEPTANCE_V1"
CONTINUITY_REQUIREMENTS = (
    "read_remains_read", "unread_remains_unread", "visual_dot_no_reappearance",
    "manually_unread_preserved", "shared_and_assigned_scopes",
    "new_message_activity", "legitimate_writer_concurrency", "reload_and_restart",
    "compatible_release_switch", "compatible_rollback", "tenant_isolation",
    "anonymization_preserved", "assignment_and_destination",
    "deploy_does_not_mutate_conversation_state",
)
EVIDENCE_CLASSES = {"AUTOMATED", "INTEGRATION", "OPERATIONAL_READ_ONLY", "HUMAN"}


class Denied(RuntimeError):
    pass


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def stable_regular(path: Path, *, modes: set[int]) -> tuple[bytes, os.stat_result]:
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError as error:
        raise Denied(f"file_open:{path.name}") from error
    try:
        before = os.fstat(fd)
        if (not stat.S_ISREG(before.st_mode) or stat.S_IMODE(before.st_mode) not in modes or
                (before.st_uid, before.st_gid) != (os.geteuid(), os.getegid())):
            raise Denied(f"file_identity:{path.name}")
        blocks: list[bytes] = []
        while True:
            block = os.read(fd, 1024 * 1024)
            if not block:
                break
            blocks.append(block)
        after = os.fstat(fd)
    finally:
        os.close(fd)
    identity = lambda value: (value.st_dev, value.st_ino, value.st_mode, value.st_uid,
                              value.st_gid, value.st_size, value.st_mtime_ns, value.st_ctime_ns)
    raw = b"".join(blocks)
    if identity(before) != identity(after) or len(raw) != before.st_size:
        raise Denied(f"file_changed:{path.name}")
    return raw, after


def load_json(path: Path, *, modes: set[int]) -> tuple[dict[str, Any], bytes]:
    raw, _ = stable_regular(path, modes=modes)
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise Denied(f"json:{path.name}") from error
    if not isinstance(value, dict):
        raise Denied(f"json_object:{path.name}")
    return value, raw


def load_request(path: Path, expected_sha256: str) -> dict[str, Any]:
    if not SHA256.fullmatch(expected_sha256):
        raise Denied("request_sha256_format")
    value, raw = load_json(path, modes={0o600})
    if sha256(raw) != expected_sha256:
        raise Denied("request_sha256")
    base_required = {
        "schemaVersion", "action", "transactionRoot", "transactionJournal",
        "acceptanceOutput", "acceptancePayload", "acceptancePayloadSha256",
        "driver", "driverSha256", "binding",
    }
    version = value.get("schemaVersion")
    required = (base_required if version == 1 else base_required | {
        "continuityProfile", "continuityProfileSha256",
        "continuityEvidence", "continuityEvidenceSha256",
    })
    expected_action = ("materialize_frontend_only_acceptance" if version == 3
                       else "materialize_fixed_current_acceptance")
    if (set(value) != required or version not in {1, 2, 3} or
            value.get("action") != expected_action):
        raise Denied("request_schema")
    for name in ("transactionRoot", "transactionJournal", "acceptanceOutput",
                 "acceptancePayload", "driver"):
        candidate = value.get(name)
        if not isinstance(candidate, str) or not Path(candidate).is_absolute():
            raise Denied(f"request_path:{name}")
    for name in ("acceptancePayloadSha256", "driverSha256"):
        if not SHA256.fullmatch(str(value.get(name, ""))):
            raise Denied(f"request_sha256:{name}")
    if version in {2, 3}:
        for name in ("continuityProfile", "continuityEvidence"):
            candidate = value.get(name)
            if not isinstance(candidate, str) or not Path(candidate).is_absolute():
                raise Denied(f"request_path:{name}")
        for name in ("continuityProfileSha256", "continuityEvidenceSha256"):
            if not SHA256.fullmatch(str(value.get(name, ""))):
                raise Denied(f"request_sha256:{name}")
    binding = value.get("binding")
    base_binding = {"release", "target", "controlPlane", "components"}
    if (not isinstance(binding, dict) or not base_binding.issubset(binding) or
            not set(binding).issubset(base_binding | {"durablePersistence"}) or
            not all(isinstance(binding.get(name), str)
                    for name in ("release", "target", "controlPlane")) or
            binding.get("components") not in (
                ["api"], ["api", "frontend"], ["worker"],
                ["api", "worker"],
                ["api", "frontend", "worker"],
                *([ ["frontend"] ] if version == 3 else [])
            )):
        raise Denied("request_binding")
    root = Path(value["transactionRoot"])
    expected_journal = (root / "window-state.private.json" if version == 3
                        else root / "transaction.v1.private.json")
    if (Path(value["transactionJournal"]) != expected_journal or
            Path(value["acceptanceOutput"]) != root / "acceptance.private.txt"):
        raise Denied("request_transaction_paths")
    return value


def canonical(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":")) + "\n").encode()


def _bound_json(path: Path, expected_sha256: str, *, modes: set[int]) -> dict[str, Any]:
    value, raw = load_json(path, modes=modes)
    if sha256(raw) != expected_sha256 or raw != canonical(value):
        raise Denied(f"bound_json:{path.name}")
    return value


def validate_continuity_evidence(
    profile_path: Path, profile_sha256: str, evidence_path: Path, evidence_sha256: str,
    *, release: str, target: str, transaction_root: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if profile_sha256 != CONTINUITY_PROFILE_SHA256:
        raise Denied("continuity_profile_authority")
    profile = _bound_json(profile_path, profile_sha256, modes={0o600, 0o644})
    requirements = profile.get("requirements")
    if (set(profile) != {"schemaVersion", "kind", "requirements"} or
            profile.get("schemaVersion") != 1 or
            profile.get("kind") != CONTINUITY_PROFILE_KIND or
            not isinstance(requirements, list) or
            [item.get("id") for item in requirements if isinstance(item, dict)] !=
            list(CONTINUITY_REQUIREMENTS) or
            any(set(item) != {"id", "allowedEvidenceClasses"} or
                not isinstance(item.get("allowedEvidenceClasses"), list) or
                not item["allowedEvidenceClasses"] or
                not set(item["allowedEvidenceClasses"]).issubset(EVIDENCE_CLASSES)
                for item in requirements if isinstance(item, dict))):
        raise Denied("continuity_profile")
    evidence = _bound_json(evidence_path, evidence_sha256, modes={0o600})
    results = evidence.get("requirements")
    if (set(evidence) != {"schemaVersion", "kind", "release", "target",
                         "transactionRoot", "profileSha256", "requirements"} or
            evidence.get("schemaVersion") != 1 or
            evidence.get("kind") != CONTINUITY_EVIDENCE_KIND or
            evidence.get("release") != release or evidence.get("target") != target or
            evidence.get("transactionRoot") != transaction_root or
            evidence.get("profileSha256") != profile_sha256 or
            not isinstance(results, list) or len(results) != len(CONTINUITY_REQUIREMENTS) or
            [item.get("id") for item in results if isinstance(item, dict)] !=
            list(CONTINUITY_REQUIREMENTS)):
        raise Denied("continuity_evidence")
    allowed_by_id = {item["id"]: set(item["allowedEvidenceClasses"])
                     for item in requirements}
    for item in results:
        if (not isinstance(item, dict) or
                set(item) != {"id", "status", "evidenceClass", "authority"} or
                item.get("status") != "PASS" or
                item.get("evidenceClass") not in allowed_by_id[item.get("id")] or
                item.get("evidenceClass") not in EVIDENCE_CLASSES):
            raise Denied("continuity_requirement")
        authority = item.get("authority")
        if (not isinstance(authority, dict) or set(authority) != {"path", "sha256"} or
                not Path(str(authority.get("path", ""))).is_absolute() or
                not SHA256.fullmatch(str(authority.get("sha256", "")))):
            raise Denied("continuity_evidence_authority")
        raw, _ = stable_regular(Path(authority["path"]), modes={0o600, 0o644})
        if sha256(raw) != authority["sha256"]:
            raise Denied("continuity_evidence_authority")
        try:
            authority_value = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise Denied("continuity_evidence_authority_semantics") from error
        if not isinstance(authority_value, dict) or raw != canonical(authority_value):
            raise Denied("continuity_evidence_authority_semantics")
        if item["evidenceClass"] == "HUMAN":
            if (set(authority_value) != {
                    "schemaVersion", "kind", "acceptanceId", "owner", "decision",
                    "release", "target", "transactionRoot", "requirements"} or
                    authority_value.get("schemaVersion") != 1 or
                    authority_value.get("kind") != CONTINUITY_HUMAN_AUTHORITY_KIND or
                    not isinstance(authority_value.get("acceptanceId"), str) or
                    not authority_value["acceptanceId"] or
                    not isinstance(authority_value.get("owner"), str) or
                    not authority_value["owner"] or
                    authority_value.get("decision") != "ACCEPT" or
                    authority_value.get("release") != release or
                    authority_value.get("target") != target or
                    authority_value.get("transactionRoot") != transaction_root or
                    not isinstance(authority_value.get("requirements"), list) or
                    item["id"] not in authority_value["requirements"]):
                raise Denied("continuity_human_evidence")
            continue
        if (set(authority_value) != {
                "schemaVersion", "kind", "executionId", "release", "target", "tree",
                "transactionRoot", "scope", "sourceReports", "results"} or
                authority_value.get("schemaVersion") != 2 or
                authority_value.get("kind") != CONTINUITY_RESULT_AUTHORITY_KIND or
                not isinstance(authority_value.get("executionId"), str) or
                not authority_value["executionId"] or
                authority_value.get("release") != release or
                authority_value.get("target") != target or
                not re.fullmatch(r"[0-9a-f]{40}", str(authority_value.get("tree", ""))) or
                authority_value.get("transactionRoot") not in {None, transaction_root} or
                not isinstance(authority_value.get("scope"), str) or
                not authority_value["scope"] or
                not isinstance(authority_value.get("sourceReports"), list) or
                not authority_value["sourceReports"] or
                not isinstance(authority_value.get("results"), list)):
            raise Denied("continuity_evidence_authority_semantics")
        source_reports: dict[str, bytes] = {}
        for source in authority_value["sourceReports"]:
            if (not isinstance(source, dict) or set(source) != {
                    "path", "sha256", "producer", "producerSha256", "argv", "exitCode",
                    "target", "tree"} or
                    not Path(str(source.get("path", ""))).is_absolute() or
                    not Path(str(source.get("producer", ""))).is_absolute() or
                    not SHA256.fullmatch(str(source.get("sha256", ""))) or
                    not SHA256.fullmatch(str(source.get("producerSha256", ""))) or
                    source.get("exitCode") != 0 or
                    not isinstance(source.get("argv"), list) or not source["argv"] or
                    not all(isinstance(arg, str) and arg for arg in source["argv"]) or
                    source.get("target") != target or
                    source.get("tree") != authority_value["tree"]):
                raise Denied("continuity_execution_report")
            report_raw, _ = stable_regular(Path(source["path"]), modes={0o600, 0o644})
            producer_raw, _ = stable_regular(
                Path(source["producer"]), modes={0o500, 0o600, 0o644, 0o755})
            if (sha256(report_raw) != source["sha256"] or
                    sha256(producer_raw) != source["producerSha256"] or
                    source["sha256"] in source_reports):
                raise Denied("continuity_execution_report")
            source_reports[source["sha256"]] = report_raw
        matching = [result for result in authority_value["results"]
                    if isinstance(result, dict) and
                    result.get("requirement") == item["id"]]
        if (len(matching) != 1 or
                set(matching[0]) != {
                    "requirement", "evidenceClass", "status", "scenario",
                    "sourceReportSha256", "evidenceMarker"} or
                matching[0].get("evidenceClass") != item["evidenceClass"] or
                matching[0].get("status") != "PASS" or
                not isinstance(matching[0].get("scenario"), str) or
                not matching[0]["scenario"] or
                matching[0].get("sourceReportSha256") not in source_reports or
                not isinstance(matching[0].get("evidenceMarker"), str) or
                not matching[0]["evidenceMarker"] or
                matching[0]["evidenceMarker"].encode() not in
                source_reports[matching[0]["sourceReportSha256"]]):
            raise Denied("continuity_evidence_result")
    return profile, evidence


def validate_acceptance_output(
    path: Path, *, binding: dict[str, Any], transaction_root: Path,
) -> dict[str, Any]:
    value, raw = load_json(path, modes={0o600})
    if raw != canonical(value):
        raise Denied("acceptance_output_canonical")
    expected = {"schemaVersion", "kind", "decision", "release", "target",
                "transactionRoot", "profile", "evidence", "requirements"}
    if (set(value) != expected or value.get("schemaVersion") != 2 or
            value.get("kind") != ACCEPTANCE_V2_KIND or
            value.get("decision") != "ACEITE TÉCNICO PASS" or
            value.get("release") != binding.get("release") or
            value.get("target") != binding.get("target") or
            value.get("transactionRoot") != str(transaction_root) or
            value.get("requirements") != list(CONTINUITY_REQUIREMENTS)):
        raise Denied("technical_acceptance_v2")
    profile = value.get("profile"); evidence = value.get("evidence")
    if (not isinstance(profile, dict) or set(profile) != {"path", "sha256"} or
            not isinstance(evidence, dict) or set(evidence) != {"path", "sha256"}):
        raise Denied("technical_acceptance_v2_binding")
    validate_continuity_evidence(
        Path(str(profile["path"])), str(profile["sha256"]),
        Path(str(evidence["path"])), str(evidence["sha256"]),
        release=str(binding.get("release")), target=str(binding.get("target")),
        transaction_root=str(transaction_root))
    return value


def authenticate_transaction(request: dict[str, Any]) -> None:
    root = Path(request["transactionRoot"])
    try:
        root_info = root.lstat()
    except OSError as error:
        raise Denied("transaction_root") from error
    if (root.is_symlink() or not root.is_dir() or
            (root_info.st_uid, root_info.st_gid, stat.S_IMODE(root_info.st_mode)) !=
            (os.geteuid(), os.getegid(), 0o700)):
        raise Denied("transaction_root_identity")
    binding = request["binding"]
    journal, _ = load_json(Path(request["transactionJournal"]), modes={0o600})
    if request["schemaVersion"] == 3:
        if (journal.get("state") != "AWAITING_ACCEPTANCE" or
                journal.get("saveCount") != 0 or
                journal.get("acceptance") is not False or
                journal.get("deployedMarker") is not False or
                journal.get("release") != binding["release"] or
                journal.get("target") != binding["target"] or
                journal.get("api", {}).get("preserved") is not True or
                journal.get("worker", {}).get("preserved") is not True):
            raise Denied("frontend_transaction_not_awaiting_bound_acceptance")
        return
    observed = journal.get("binding")
    if (journal.get("schemaVersion") != 1 or journal.get("state") != "AWAITING_ACCEPTANCE" or
            journal.get("saveCount") != 0 or journal.get("deployedMarkerCreated") is not False or
            not isinstance(observed, dict) or
            any(observed.get(name) != binding[name]
                for name in ("release", "target", "controlPlane", "components")) or
            journal.get("activationProgress") != binding["components"]):
        raise Denied("transaction_not_awaiting_bound_acceptance")
    persistence = observed.get("durablePersistence")
    if persistence is not None:
        if binding.get("durablePersistence") != persistence:
            raise Denied("durable_persistence_binding")
        helper_path = Path(__file__).resolve().with_name("durable_persistence_enforcement.py")
        spec = importlib.util.spec_from_file_location("durable_persistence_enforcement", helper_path)
        if spec is None or spec.loader is None:
            raise Denied("durable_persistence_helper")
        helper = importlib.util.module_from_spec(spec); spec.loader.exec_module(helper)
        helper.enforce(persistence, "acceptance",
                       lambda predicate: (_ for _ in ()).throw(Denied(predicate)),
                       base=helper_path.parent, transaction_root=root)


def materialize(request: dict[str, Any]) -> dict[str, Any]:
    payload, _ = stable_regular(Path(request["acceptancePayload"]), modes={0o600})
    if payload != ACCEPTANCE or sha256(payload) != request["acceptancePayloadSha256"]:
        raise Denied("acceptance_payload")
    driver, _ = stable_regular(Path(request["driver"]), modes={0o500, 0o600})
    if sha256(driver) != request["driverSha256"]:
        raise Denied("driver_sha256")
    authenticate_transaction(request)
    output = Path(request["acceptanceOutput"])
    output_bytes = payload
    if request["schemaVersion"] in {2, 3}:
        validate_continuity_evidence(
            Path(request["continuityProfile"]), request["continuityProfileSha256"],
            Path(request["continuityEvidence"]), request["continuityEvidenceSha256"],
            release=request["binding"]["release"], target=request["binding"]["target"],
            transaction_root=request["transactionRoot"])
        output_bytes = canonical({
            "schemaVersion": 2, "kind": ACCEPTANCE_V2_KIND,
            "decision": "ACEITE TÉCNICO PASS",
            "release": request["binding"]["release"],
            "target": request["binding"]["target"],
            "transactionRoot": request["transactionRoot"],
            "profile": {"path": request["continuityProfile"],
                        "sha256": request["continuityProfileSha256"]},
            "evidence": {"path": request["continuityEvidence"],
                         "sha256": request["continuityEvidenceSha256"]},
            "requirements": list(CONTINUITY_REQUIREMENTS),
        })
    try:
        fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                     getattr(os, "O_NOFOLLOW", 0), 0o600)
    except OSError as error:
        raise Denied("acceptance_output") from error
    try:
        opened = os.fstat(fd)
        if ((opened.st_uid, opened.st_gid, stat.S_IMODE(opened.st_mode)) !=
                (os.geteuid(), os.getegid(), 0o600) or not stat.S_ISREG(opened.st_mode)):
            raise Denied("acceptance_output_identity")
        written = 0
        while written < len(output_bytes):
            written += os.write(fd, output_bytes[written:])
        os.fsync(fd)
    finally:
        os.close(fd)
    parent = os.open(output.parent, os.O_RDONLY | os.O_DIRECTORY |
                     getattr(os, "O_NOFOLLOW", 0))
    try:
        os.fsync(parent)
    finally:
        os.close(parent)
    readback, info = stable_regular(output, modes={0o600})
    if readback != output_bytes:
        raise Denied("acceptance_readback")
    return {
        "result": "FIXED_CURRENT_ACCEPTANCE_MATERIALIZED",
        "path": str(output), "sha256": sha256(readback), "size": len(readback),
        "device": info.st_dev, "inode": info.st_ino, "mode": "0600",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--request-sha256", required=True)
    args = parser.parse_args()
    try:
        result = materialize(load_request(args.request, args.request_sha256))
        print(json.dumps(result, sort_keys=True, separators=(",", ":")))
        return 0
    except (Denied, OSError, ValueError) as error:
        print(f"FIXED_CURRENT_ACCEPTANCE_DENY:{error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
