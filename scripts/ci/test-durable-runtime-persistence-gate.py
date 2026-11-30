#!/usr/bin/env python3
import hashlib
import importlib.util
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("gate", ROOT / "scripts/durable-runtime-persistence-gate.py")
assert SPEC and SPEC.loader
GATE = importlib.util.module_from_spec(SPEC); SPEC.loader.exec_module(GATE)
RETIREMENT_SPEC = importlib.util.spec_from_file_location(
    "generation_retirement_persistence_test", ROOT / "scripts/generation-retirement.py")
assert RETIREMENT_SPEC and RETIREMENT_SPEC.loader
RETIREMENT = importlib.util.module_from_spec(RETIREMENT_SPEC); RETIREMENT_SPEC.loader.exec_module(RETIREMENT)


def put(path: Path, value: dict) -> str:
    path.write_bytes(GATE.canonical(value)); path.chmod(0o600)
    return hashlib.sha256(path.read_bytes()).hexdigest()


class PersistenceGateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / "persistent/read-state"; self.root.mkdir(parents=True, mode=0o700)
        self.root.chmod(0o700); self.root.parent.chmod(0o700)
        self.release = self.base / "releases/candidate"; self.release.mkdir(parents=True)

    def request(self, phase="preflight", dependencies=None, reconciliation=None):
        info = self.root.stat()
        return {"schemaVersion": 1, "kind": GATE.KIND, "phase": phase, "surface": "INBOX_READ_STATE_V1",
                "persistentRoot": {"path": str(self.root), "ownerUid": info.st_uid, "groupGid": info.st_gid, "mode": "0700"},
                "releaseRoots": [{"role": "candidate", "path": str(self.release)}, {"role": "rollback", "path": str(self.base / "releases/rollback")}],
                "reconciliation": reconciliation or {"required": False, "state": "NOT_REQUIRED", "receipt": None, "receiptSha256": None, "operationId": None, "tenantId": None, "scope": None, "destinationPath": None},
                "unreconciledReleaseDependencies": dependencies or []}

    def test_preflight_accepts_private_external_root(self):
        report = GATE.validate(self.request())
        self.assertEqual(report["result"], "PASS")
        self.assertEqual(report["enforcementState"], "LEGACY_VALIDATED_NOT_ENFORCED")

    def test_release_local_or_symlink_root_is_denied(self):
        request = self.request(); request["persistentRoot"]["path"] = str(self.release / ".data")
        with self.assertRaisesRegex(GATE.Denied, "persistent_root_release_overlap"): GATE.validate(request)
        link = self.base / "linked"; link.symlink_to(self.root, target_is_directory=True)
        request = self.request(); request["persistentRoot"]["path"] = str(link)
        with self.assertRaisesRegex(GATE.Denied, "persistent_root_identity"): GATE.validate(request)

    def test_retirement_denies_unreconciled_dependency(self):
        with self.assertRaisesRegex(GATE.Denied, "release_persistent_dependency"):
            GATE.validate(self.request("retirement", [str(self.release / ".data/app-read-state")]))

    def test_required_reconciliation_authenticates_private_receipt(self):
        receipt = self.base / "receipt.json"
        receipt_value = {"schemaVersion": 2, "kind": "CONVERTA_INBOX_READ_STATE_RECONCILIATION_RECEIPT_V2", "state": "VERIFIED", "operationId": "op", "tenantId": "tenant-a", "scope": {"type": "shared"}, "destinationPath": str(self.root / "tenant-a/shared.json")}
        sha = put(receipt, receipt_value)
        request = self.request(reconciliation={"required": True, "state": "VERIFIED", "receipt": str(receipt), "receiptSha256": sha, "operationId": "op", "tenantId": "tenant-a", "scope": {"type": "shared"}, "destinationPath": str(self.root / "tenant-a/shared.json")})
        self.assertEqual(GATE.validate(request)["reconciliation"], "VERIFIED")
        request["reconciliation"]["receiptSha256"] = "0" * 64
        with self.assertRaisesRegex(GATE.Denied, "request_sha256"): GATE.validate(request)

    def test_verified_reconciliation_resolves_dependency_for_retirement(self):
        receipt = self.base / "retirement-receipt.json"
        destination = str(self.root / "tenant-a/shared.json")
        receipt_value = {
            "schemaVersion": 2,
            "kind": "CONVERTA_INBOX_READ_STATE_RECONCILIATION_RECEIPT_V2",
            "state": "VERIFIED", "operationId": "retirement-op",
            "tenantId": "tenant-a", "scope": {"type": "shared"},
            "destinationPath": destination,
        }
        receipt_sha = put(receipt, receipt_value)
        request = self.request(
            "retirement", ["immutable-cb/.data/app-read-state"],
            {"required": True, "state": "VERIFIED", "receipt": str(receipt),
             "receiptSha256": receipt_sha, "operationId": "retirement-op",
             "tenantId": "tenant-a", "scope": {"type": "shared"},
             "destinationPath": destination})
        report = GATE.validate(request)
        self.assertEqual("VERIFIED", report["reconciliation"])
        self.assertEqual([], report["unreconciledReleaseDependencies"])

    def test_aggregate_reconciliation_requires_complete_individual_receipts(self):
        individual_path = self.base / "individual.json"
        destination = str(self.root / "tenant-a/shared.json")
        individual = {"schemaVersion": 2, "kind": "CONVERTA_INBOX_READ_STATE_RECONCILIATION_RECEIPT_V2", "state": "VERIFIED", "operationId": "tenant-op", "requestSha256": "1" * 64, "tenantId": "tenant-a", "scope": {"type": "shared"}, "destinationPath": destination}
        individual_sha = put(individual_path, individual)
        destination_authority = {"tenantId": "tenant-a", "scope": {"type": "shared"}, "destinationPath": destination, "sourceAuthorities": [{"releaseId": "immutable-41d", "sha256": "2" * 64}], "anonymizationAuthoritySha256": "3" * 64}
        inventory_path = self.base / "inventory.json"
        inventory_sha = put(inventory_path, {"schemaVersion": 1, "kind": "CONVERTA_INBOX_READ_STATE_AUTHORIZED_DESTINATION_INVENTORY_V1", "inventoryId": "41d-cb", "authorizedSourceReleases": ["immutable-41d"], "destinations": [destination_authority]})
        manifest_path = self.base / "manifest.json"
        manifest_entry = {"requestPath": str(self.base / "request.json"), "requestSha256": "1" * 64, "receiptPath": str(individual_path), **destination_authority}
        manifest = {"schemaVersion": 1, "kind": "CONVERTA_INBOX_READ_STATE_RECONCILIATION_MANIFEST_V1", "operationId": "aggregate-op", "custodyRoot": {}, "inventoryAuthority": {"path": str(inventory_path), "sha256": inventory_sha}, "entries": [manifest_entry], "aggregateReceiptPath": str(self.base / "aggregate.json")}
        manifest_sha = put(manifest_path, manifest)
        aggregate_path = self.base / "aggregate.json"
        aggregate = {"schemaVersion": 1, "kind": "CONVERTA_INBOX_READ_STATE_RECONCILIATION_AGGREGATE_RECEIPT_V1", "operationId": "aggregate-op", "manifestSha256": manifest_sha, "inventorySha256": inventory_sha, "state": "VERIFIED", "entries": [{"requestSha256": "1" * 64, "receiptPath": str(individual_path), "receiptSha256": individual_sha, **destination_authority}]}
        aggregate_sha = put(aggregate_path, aggregate)
        reconciliation = {"required": True, "state": "VERIFIED", "receipt": str(aggregate_path), "receiptSha256": aggregate_sha, "operationId": "aggregate-op", "manifest": str(manifest_path), "manifestSha256": manifest_sha, "destinationCount": 1}
        self.assertEqual(GATE.validate(self.request(reconciliation=reconciliation))["reconciliation"], "VERIFIED")
        aggregate["entries"] = []
        reconciliation["receiptSha256"] = put(aggregate_path, aggregate)
        with self.assertRaisesRegex(GATE.Denied, "reconciliation_receipt_semantics"):
            GATE.validate(self.request(reconciliation=reconciliation))

    def test_live_destination_denies_reintroduced_anonymized_key(self):
        tenant = "tenant-a"
        tenant_root = self.root / tenant
        tenant_root.mkdir(mode=0o700)
        destination = tenant_root / "shared.json"
        destination.write_bytes(GATE.canonical({
            "lastReadAtByConversationKey": {"anonymized-key": "2026-11-29T12:00:00.000Z"},
            "manuallyUnreadByConversationKey": {},
        }))
        destination.chmod(0o600)
        privacy_path = self.base / "privacy.private.json"
        privacy_sha = put(privacy_path, {
            "schemaVersion": 1,
            "kind": "CONVERTA_PRIVACY_ANONYMIZED_CONVERSATION_KEYS",
            "tenantId": tenant,
            "conversationKeys": ["anonymized-key"],
        })
        receipt_path = self.base / "receipt.private.json"
        request_path = self.base / "reconciliation-request.private.json"
        root_info = self.root.lstat()
        request_sha = put(request_path, {
            "schemaVersion": 2,
            "kind": "CONVERTA_INBOX_READ_STATE_RECONCILIATION_V2",
            "operationId": "live-read-state",
            "tenantId": tenant,
            "scope": {"type": "shared"},
            "persistentRoot": {
                "path": str(self.root), "device": root_info.st_dev,
                "inode": root_info.st_ino, "ownerUid": root_info.st_uid,
                "groupGid": root_info.st_gid, "mode": "0700",
            },
            "custodyRoot": str(self.base),
            "sourceRoots": [],
            "sources": [],
            "destination": {"path": str(destination), "expectedExistingSha256": None},
            "anonymizationAuthority": {"path": str(privacy_path), "sha256": privacy_sha},
            "journalPath": str(self.base / "journal.private.json"),
            "receiptPath": str(receipt_path),
        })
        entry = {
            "tenantId": tenant,
            "scope": {"type": "shared"},
            "destinationPath": str(destination),
            "requestSha256": request_sha,
            "receiptPath": str(receipt_path),
            "anonymizationAuthoritySha256": privacy_sha,
        }
        manifest_entry = {**entry, "requestPath": str(request_path)}
        individual = {"operationId": "live-read-state"}
        with self.assertRaisesRegex(GATE.Denied, "reconciliation_live_anonymized_key"):
            GATE._authenticate_live_destination(
                entry, manifest_entry, individual, self.request()["persistentRoot"])

    def test_ambiguous_or_absent_source_is_fail_closed_by_contract(self):
        request = self.request(reconciliation={"required": True, "state": "PENDING", "receipt": None, "receiptSha256": None, "operationId": "op", "tenantId": "tenant-a", "scope": {"type": "shared"}, "destinationPath": str(self.root / "tenant-a/shared.json")})
        with self.assertRaisesRegex(GATE.Denied, "reconciliation_state"): GATE.validate(request)

    def test_arbitrary_private_json_is_not_a_reconciliation_receipt(self):
        receipt = self.base / "receipt.json"
        sha = put(receipt, {"schemaVersion": 2, "kind": "ARBITRARY", "state": "VERIFIED"})
        reconciliation = {"required": True, "state": "VERIFIED", "receipt": str(receipt), "receiptSha256": sha, "operationId": "op", "tenantId": "tenant-a", "scope": {"type": "shared"}, "destinationPath": str(self.root / "tenant-a/shared.json")}
        with self.assertRaisesRegex(GATE.Denied, "reconciliation_receipt_semantics"): GATE.validate(self.request(reconciliation=reconciliation))

    def test_v2_authority_is_bound_to_every_canonical_phase(self):
        request = self.request()
        request.pop("phase")
        request.update(schemaVersion=2, kind=GATE.KIND_V2,
                       requiredPhases=list(GATE.REQUIRED_PHASES))
        for phase in GATE.PHASES:
            self.assertEqual(GATE.validate(request, phase)["enforcementState"],
                             "CANONICALLY_ENFORCED")
        request["requiredPhases"] = list(GATE.REQUIRED_PHASES[:-1])
        with self.assertRaisesRegex(GATE.Denied, "request_phases"):
            GATE.validate(request, "preflight")

    def test_v2_missing_root_invalid_receipt_and_dependency_fail_closed(self):
        request = self.request(); request.pop("phase")
        request.update(schemaVersion=2, kind=GATE.KIND_V2,
                       requiredPhases=list(GATE.REQUIRED_PHASES))
        request["persistentRoot"]["path"] = str(self.base / "absent")
        with self.assertRaisesRegex(GATE.Denied, "persistent_root_absent"):
            GATE.validate(request, "preflight")
        request = self.request(reconciliation={"required": True, "state": "VERIFIED", "receipt": str(self.base / "absent.json"), "receiptSha256": "0" * 64, "operationId": "op", "tenantId": "tenant-a", "scope": {"type": "shared"}, "destinationPath": str(self.root / "tenant-a/shared.json")})
        request.pop("phase"); request.update(
            schemaVersion=2, kind=GATE.KIND_V2,
            requiredPhases=list(GATE.REQUIRED_PHASES))
        with self.assertRaises((GATE.Denied, FileNotFoundError)):
            GATE.validate(request, "acceptance")
        request = self.request(dependencies=["release-local/.data"]); request.pop("phase")
        request.update(schemaVersion=2, kind=GATE.KIND_V2,
                       requiredPhases=list(GATE.REQUIRED_PHASES))
        with self.assertRaisesRegex(GATE.Denied, "release_persistent_dependency"):
            GATE.validate(request, "retirement")

    def test_v3_cutover_is_pending_before_activation_and_requires_physical_receipt(self):
        destination = str(self.root / "tenant-a/shared.json")
        authority = {"tenantId": "tenant-a", "scope": {"type": "shared"},
                     "destinationPath": destination,
                     "sourceAuthorities": [{"releaseId": "immutable-cb", "sha256": "2" * 64}],
                     "anonymizationAuthoritySha256": "3" * 64}
        inventory_path = self.base / "cutover-inventory.json"
        inventory_sha = put(inventory_path, {
            "schemaVersion": 1,
            "kind": "CONVERTA_INBOX_READ_STATE_AUTHORIZED_DESTINATION_INVENTORY_V1",
            "inventoryId": "cutover", "authorizedSourceReleases": ["immutable-cb"],
            "destinations": [authority],
        })
        manifest_path = self.base / "cutover-manifest.json"
        manifest_sha = put(manifest_path, {
            "schemaVersion": 1,
            "kind": "CONVERTA_INBOX_READ_STATE_RECONCILIATION_MANIFEST_V1",
            "operationId": "cutover-op", "custodyRoot": {},
            "inventoryAuthority": {"path": str(inventory_path), "sha256": inventory_sha},
            "entries": [{"requestPath": str(self.base / "request.json"),
                         "requestSha256": "1" * 64,
                         "receiptPath": str(self.base / "individual.json"), **authority}],
            "aggregateReceiptPath": str(self.base / "aggregate.json"),
        })
        seal_path = self.base / "cutover-seal.json"
        authorization_path = self.base / "cutover-authorization.json"
        authorization_sha = put(authorization_path, {
            "schemaVersion": 2,
            "kind": "CONVERTA_INBOX_READ_STATE_CUTOVER_AUTHORIZATION_V2",
            "operationId": "cutover-op", "entries": [{"sources": [{
                "releaseId": "immutable-cb", "path": "/legacy/shared.json",
                "root": {"path": "/legacy", "mode": "0755"},
                "admission": "LEGACY_RELEASE_LOCAL_COPY_V1",
                "privateCopyPath": "/custody/legacy/shared.json",
            }]}],
            "manifestPath": str(manifest_path),
            "aggregateReceiptPath": str(self.base / "aggregate.json"),
            "sealReceiptPath": str(seal_path),
        })
        request = self.request()
        request.pop("phase")
        request.update(
            schemaVersion=3, kind=GATE.KIND_V3,
            requiredPhases=list(GATE.REQUIRED_PHASES),
            reconciliation={"required": True, "state": "PENDING",
                            "receipt": str(self.base / "aggregate.json"),
                            "operationId": "cutover-op", "manifest": str(manifest_path),
                            "authorization": str(authorization_path),
                            "authorizationSha256": authorization_sha,
                            "sealReceipt": str(seal_path),
                            "destinationCount": 1},
            cutover={"mode": "FIRST_RELEASE_LOCAL_TO_DURABLE_V1",
                     "runner": {"path": str(self.base / "runner.js"), "sha256": "5" * 64},
                     "candidateStorage": {"path": str(self.base / "store.js"),
                                          "sha256": "6" * 64},
                     "pm2": {"candidate": {}, "rollback": {}},
                     "rollbackCompatibility": {"path": str(self.base / "rollback.json"),
                                               "sha256": "7" * 64}},
        )
        for phase in ("qualification", "admission", "preflight"):
            self.assertEqual("PENDING", GATE.validate(request, phase)["reconciliation"])
        divergent_authorization = json.loads(authorization_path.read_text())
        divergent_authorization["entries"][0]["sources"][0]["admission"] = "UNAUTHORIZED_COPY"
        divergent_path = self.base / "cutover-authorization-divergent.json"
        divergent_sha = put(divergent_path, divergent_authorization)
        divergent_request = json.loads(json.dumps(request))
        divergent_request["reconciliation"]["authorization"] = str(divergent_path)
        divergent_request["reconciliation"]["authorizationSha256"] = divergent_sha
        with self.assertRaisesRegex(GATE.Denied, "reconciliation_snapshot_legacy_authorization"):
            GATE.validate(divergent_request, "preflight")
        with self.assertRaises(FileNotFoundError):
            GATE.validate(request, "activation")

    def test_cross_host_authorization_relocation_is_closed_and_physical(self):
        operation = "first-cutover"
        generation = "immutable-ab"
        target = "a" * 40
        source = self.base / "thinkpad/cutover-authorization-v3.private.json"
        destination = self.base / "vps/cutover-authorization-v3.private.json"
        authorization = {"schemaVersion": 3,
                         "kind": "CONVERTA_INBOX_READ_STATE_CUTOVER_AUTHORIZATION_V3",
                         "operationId": operation, "entries": []}
        source.parent.mkdir(); source_sha = put(source, authorization)
        destination.parent.mkdir(); shutil.copyfile(source, destination); destination.chmod(0o600)
        source.unlink()
        request = {"reconciliation": {"operationId": operation,
                                      "authorization": str(source),
                                      "authorizationSha256": source_sha}}
        admission = {"schemaVersion": 5, "kind": GATE.KIND_V5,
                     "candidateIdentity": {"generationId": generation,
                                           "targetCommit": target},
                     "reconciliation": request["reconciliation"]}
        admission_path = self.base / "gate-v5.private.json"
        admission_sha = put(admission_path, admission)
        receipt = {"schemaVersion": 1,
                   "kind": "CONVERTA_PRIVATE_AUTHORITY_TRANSFER_READBACK_V1",
                   "state": "VERIFIED", "automaticRetry": False,
                   "bytes": destination.stat().st_size,
                   "capturedAtUtc": "2026-11-25T21:16:34Z",
                   "source": {"path": str(destination), "sha256": source_sha},
                   "destination": {"path": str(source), "sha256": source_sha}}
        receipt_path = self.base / "transfer-receipt.private.json"
        receipt_sha = put(receipt_path, receipt)
        info = destination.stat()
        relocation = {
            "schemaVersion": 1, "kind": GATE.AUTHORIZATION_RELOCATION_KIND,
            "operationId": operation, "field": GATE.AUTHORIZATION_RELOCATION_FIELD,
            "candidateIdentity": admission["candidateIdentity"],
            "transactionRoot": str(self.base / "transaction-a"),
            "source": {"path": str(source), "sha256": source_sha},
            "destination": {"path": str(destination), "sha256": source_sha,
                            "device": info.st_dev, "inode": info.st_ino,
                            "ownerUid": info.st_uid, "groupGid": info.st_gid,
                            "mode": "0600", "nlink": 1},
            "transferReceipt": {"path": str(receipt_path), "sha256": receipt_sha},
            "admissionGate": {"path": str(admission_path), "sha256": admission_sha},
            "consumers": GATE.AUTHORIZATION_RELOCATION_CONSUMERS,
            "phases": list(GATE.REQUIRED_PHASES),
        }
        relocation_path = self.base / "relocation.private.json"

        def publish(value):
            request["authorizationRelocation"] = {
                "path": str(relocation_path), "sha256": put(relocation_path, value)}

        publish(relocation)
        resolved, resolved_sha, _ = GATE.resolve_cutover_authorization(
            request, admission=admission, candidate_identity=admission["candidateIdentity"],
            transaction_root=self.base / "transaction-a")
        self.assertEqual((resolved, resolved_sha), (destination, source_sha))
        self.assertFalse(source.exists())

        cases = (
            ("operationId", "other", "authorization_relocation_semantics"),
            ("field", "reconciliation.manifest", "authorization_relocation_semantics"),
            ("transactionRoot", str(self.base / "transaction-b"),
             "authorization_relocation_transaction"),
        )
        for key, value, predicate in cases:
            changed = json.loads(json.dumps(relocation)); changed[key] = value; publish(changed)
            with self.assertRaisesRegex(GATE.Denied, predicate):
                GATE.resolve_cutover_authorization(
                    request, admission=admission,
                    candidate_identity=admission["candidateIdentity"],
                    transaction_root=self.base / "transaction-a")

        changed = json.loads(json.dumps(relocation))
        changed["source"]["path"] = str(self.base / "other-host/authority.json")
        publish(changed)
        with self.assertRaisesRegex(GATE.Denied, "authorization_relocation_source"):
            GATE.resolve_cutover_authorization(request)

        changed = json.loads(json.dumps(relocation))
        changed["candidateIdentity"]["generationId"] = "immutable-other"
        publish(changed)
        with self.assertRaisesRegex(GATE.Denied, "authorization_relocation_candidate"):
            GATE.resolve_cutover_authorization(
                request, candidate_identity=admission["candidateIdentity"])

        changed = json.loads(json.dumps(relocation))
        changed["destination"]["path"] = str(self.base / "absent/authority.json")
        publish(changed)
        with self.assertRaisesRegex(GATE.Denied,
                                    "authorization_relocation_destination_readback"):
            GATE.resolve_cutover_authorization(request)

        for key in ("sha256", "inode", "ownerUid", "mode"):
            changed = json.loads(json.dumps(relocation))
            changed["destination"][key] = ("0" * 64 if key == "sha256" else
                                             "0640" if key == "mode" else
                                             changed["destination"][key] + 1)
            publish(changed)
            with self.assertRaisesRegex(GATE.Denied, "authorization_relocation_destination"):
                GATE.resolve_cutover_authorization(request)

        changed = json.loads(json.dumps(relocation))
        changed["transferReceipt"]["sha256"] = "0" * 64; publish(changed)
        with self.assertRaisesRegex(GATE.Denied, "request_sha256"):
            GATE.resolve_cutover_authorization(request)

        destination.write_bytes(GATE.canonical({"tampered": True})); destination.chmod(0o600)
        publish(relocation)
        with self.assertRaisesRegex(GATE.Denied,
                                    "authorization_relocation_destination_readback"):
            GATE.resolve_cutover_authorization(request)
        destination.write_bytes(GATE.canonical(authorization)); destination.chmod(0o600)

        bad_receipt = json.loads(json.dumps(receipt)); bad_receipt["automaticRetry"] = True
        changed = json.loads(json.dumps(relocation))
        changed["transferReceipt"]["sha256"] = put(receipt_path, bad_receipt)
        publish(changed)
        with self.assertRaisesRegex(GATE.Denied, "authorization_relocation_receipt"):
            GATE.resolve_cutover_authorization(request)
        receipt_sha = put(receipt_path, receipt)
        relocation["transferReceipt"]["sha256"] = receipt_sha

        # The historical authority was materialized on the VPS and copied to
        # the ThinkPad for admission/build.  Reversing that physical transfer
        # is not equivalent evidence for reopening the original VPS bytes.
        inverted_receipt = json.loads(json.dumps(receipt))
        inverted_receipt["source"], inverted_receipt["destination"] = (
            inverted_receipt["destination"], inverted_receipt["source"])
        changed = json.loads(json.dumps(relocation))
        changed["transferReceipt"]["sha256"] = put(receipt_path, inverted_receipt)
        publish(changed)
        with self.assertRaisesRegex(GATE.Denied, "authorization_relocation_receipt"):
            GATE.resolve_cutover_authorization(request)
        receipt_sha = put(receipt_path, receipt)
        relocation["transferReceipt"]["sha256"] = receipt_sha

        other = self.base / "other.private.json"; shutil.copyfile(destination, other)
        destination.unlink(); destination.symlink_to(other)
        publish(relocation)
        with self.assertRaisesRegex(GATE.Denied,
                                    "authorization_relocation_destination_readback"):
            GATE.resolve_cutover_authorization(request)

    def test_real_retirement_consumer_invokes_gate_before_disposition(self):
        request = self.request(dependencies=["candidate/.data/app-read-state"])
        request.pop("phase"); request.update(schemaVersion=2, kind=GATE.KIND_V2,
                                              requiredPhases=list(GATE.REQUIRED_PHASES))
        authority = self.base / "retirement-persistence.private.json"
        authority_sha = put(authority, request)
        contract = {"durablePersistence": {"request": str(authority),
                                             "requestSha256": authority_sha}}
        with self.assertRaisesRegex(RETIREMENT.Denied, "release_persistent_dependency"):
            RETIREMENT.enforce_durable_persistence(contract)


if __name__ == "__main__": unittest.main()
