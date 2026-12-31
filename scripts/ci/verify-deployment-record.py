#!/usr/bin/env python3
"""Validate a sanitized deployment record against repository contracts."""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SHA256 = re.compile(r"^[0-9a-f]{64}$")
FORBIDDEN_KEYS = {"tenantId", "operationUuid", "token", "authorization", "cookie"}


def require(condition: bool, reason: str) -> None:
    if not condition:
        raise SystemExit(f"DEPLOYMENT_RECORD_INVALID: {reason}")


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def walk_keys(value: object) -> set[str]:
    if isinstance(value, dict):
        result = set(value)
        for child in value.values():
            result.update(walk_keys(child))
        return result
    if isinstance(value, list):
        result: set[str] = set()
        for child in value:
            result.update(walk_keys(child))
        return result
    return set()


def positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def verify_socket_owner(observed: dict, component: str) -> None:
    pm2_pid = observed.get("pid")
    owner_pid = observed.get("socketOwnerPid")
    relation = observed.get("socketOwnerRelation")
    chain = observed.get("socketOwnerChain")
    require(positive_int(pm2_pid), f"{component} PM2 PID")
    require(positive_int(owner_pid), f"{component} socket owner PID")
    require(isinstance(chain, list) and chain and
            all(positive_int(pid) for pid in chain),
            f"{component} socket owner chain")
    require(len(chain) == len(set(chain)), f"{component} socket owner chain loop")
    require(chain[0] == owner_pid, f"{component} socket owner chain start")
    require(chain[-1] == pm2_pid, f"{component} socket owner chain end")
    if relation == "DIRECT":
        require(len(chain) == 1 and owner_pid == pm2_pid,
                f"{component} DIRECT socket relation")
    elif relation == "DESCENDANT":
        require(len(chain) >= 2 and owner_pid != pm2_pid,
                f"{component} DESCENDANT socket relation")
    else:
        require(False, f"{component} socket owner relation")


def verify_immutable_release(record_path: Path, record: dict) -> None:
    require(record.get("recordType") == "IMMUTABLE_RELEASE_DEPLOYMENT",
            "immutable record type")
    require(record.get("status") == "DEPLOYED_VERIFIED", "deployment status")
    require(record.get("result") ==
            "DEPLOYED_FIXED_CURRENT_RUNTIME_ESTABLISHED_PRODUCTION_HEALTHY",
            "deployment result")
    require(not (walk_keys(record) & FORBIDDEN_KEYS),
            "sensitive identifier key in sanitized record")
    for field in ("baseCommit", "targetCommit"):
        require(bool(re.fullmatch(r"[0-9a-f]{40}", record.get(field, ""))), field)
    require(bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*",
                              record.get("releaseId", ""))), "releaseId")
    require(record.get("components") == ["api", "frontend"], "components")
    build = record.get("build", {})
    common_build = {
        "platform": "linux", "architecture": "x86_64",
        "nodeVersion": "v20.20.0", "npmVersion": "10.8.2",
    }
    if build.get("location") == "OFF_HOST":
        require(build == {"location": "OFF_HOST", **common_build},
                "off-host build identity")
    else:
        require(build == {
            "location": "PRODUCTION_HOST_ISOLATED_WORKTREE", **common_build,
            "ownerAuthorization": "EXPLICIT_AFTER_RAM_UPGRADE",
            "activeRuntimeStoppedForBuild": False,
            "singleBuild": True,
        }, "authorized isolated production-host build identity")
    artifacts = record.get("artifacts", {})
    for field in ("packageSha256", "manifestSha256", "indexSha256"):
        require(bool(SHA256.fullmatch(artifacts.get(field, ""))), field)
    release_path = Path(artifacts.get("releasePath", ""))
    require(release_path.is_absolute() and
            release_path.parent == Path("/opt/re7online/releases") and
            release_path.name == record.get("releaseId"), "release path")
    api = artifacts.get("api", {})
    frontend = artifacts.get("frontend", {})
    require(Path(api.get("stablePath", "")).is_absolute() and
            bool(SHA256.fullmatch(api.get("entrySha256", ""))), "API artifact")
    require(Path(frontend.get("stablePath", "")).is_absolute() and
            isinstance(frontend.get("buildId"), str) and
            bool(frontend.get("buildId")) and
            frontend.get("execMode") == "fork_mode" and
            frontend.get("instances") == 1 and
            frontend.get("entrypoint") == "node_modules/next/dist/bin/next" and
            frontend.get("args") == ["start", "-p", "3000"],
            "frontend artifact")
    require(artifacts.get("worker") == {"preserved": True}, "worker artifact")
    require(record.get("deploymentOrder") == ["api", "frontend"], "order")
    verification = record.get("verification", {})
    for component, port in (("api", 3001), ("frontend", 3000)):
        observed = verification.get(component, {})
        require(observed.get("samples") == 3 and
                observed.get("socketPort") == port and
                positive_int(observed.get("startTicks")), f"{component} samples")
        verify_socket_owner(observed, component)
    worker = verification.get("worker", {})
    require(worker.get("preserved") is True and
            worker.get("restartCount") == 0 and
            positive_int(worker.get("pid")) and
            positive_int(worker.get("startTicks")),
            "worker verification")
    require(verification.get("smoke") == "GET_ONLY", "GET-only smoke")
    if "controlPlane" in record:
        control_plane = record.get("controlPlane", {})
        require(bool(re.fullmatch(r"[0-9a-f]{40}", control_plane.get("commit", ""))) and
                positive_int(control_plane.get("workflowDispatchRun")) and
                control_plane.get("ciJobs") == 4 and
                control_plane.get("ciResult") == "PASS", "control plane identity")
        readiness = record.get("readiness", {})
        if readiness.get("command") == "scripts/pm2-definition-control.py wait-readiness":
            require(readiness.get("controlPlaneCommit") == control_plane.get("commit") and
                    readiness.get("deadlineSeconds") == 30 and
                    readiness.get("maximumPollingMilliseconds") == 500 and
                    readiness.get("requiredStableSamples") == 3 and
                    readiness.get("healthEvaluatedAfterSocketStability") is True,
                    "versioned readiness contract")
            for component in ("api", "frontend"):
                result = readiness.get(component, {})
                require(result.get("totalSamples") == 3 and
                        result.get("stabilityResets") == 0 and
                        isinstance(result.get("elapsedSeconds"), (int, float)) and
                        result.get("elapsedSeconds") > 0,
                        f"{component} readiness result")
        else:
            require(record.get("activation") == {
                "method": "DIRECTED_EXISTING_PM2_FIXED_CURRENT",
                "selection": "ATOMIC_FIXED_CURRENT_SYMLINK",
                "pm2Operation": "RESTART_EXISTING_RECORD_BY_NAME_WITHOUT_UPDATE_ENV",
                "fullStoredPrivateEnvironmentPreserved": True,
                "driverAttemptsRetainedAsHistoricalEvidence": True,
            }, "directed fixed-current activation")
            require(readiness.get("method") ==
                    "THREE_CONSECUTIVE_STABLE_SAMPLES" and
                    readiness.get("requiredStableSamples") == 3 and
                    readiness.get("healthEvaluatedAfterSocketStability") is True,
                    "directed readiness contract")
            for component in ("api", "frontend"):
                result = readiness.get(component, {})
                require(result == {"totalSamples": 3, "identityStable": True,
                                   "listenerCount": 1},
                        f"{component} directed readiness result")
        migration = record.get("migration", {})
        require(migration == {
            "classification": "NOT_APPLICABLE_NO_SCHEMA_CHANGE",
            "sqlExecuted": False,
            "migrationExecuted": False,
        }, "no-schema-change boundary")
        marker = record.get("marker", {})
        require(marker.get("name") == "DEPLOYED" and
                marker.get("createdAfterDumpValidation") is True and
                bool(SHA256.fullmatch(marker.get("sha256", ""))),
                "authenticated deployed marker")
    pm2 = record.get("pm2", {})
    require(pm2.get("savedExactlyOnce") is True and pm2.get("dumpMode") == "0600",
            "PM2 save and mode")
    if "saveCount" in pm2:
        require(pm2.get("saveCount") == 1 and pm2.get("saveExitCode") == 0 and
                pm2.get("dumpOwner") == "deploy" and
                pm2.get("dumpGroup") == "deploy", "PM2 committed save")
    require(bool(SHA256.fullmatch(pm2.get("dumpSha256", ""))) and
            bool(SHA256.fullmatch(pm2.get("rollbackSha256", ""))), "PM2 hashes")
    require(all(value == 0 for value in record.get("windowMutations", {}).values()),
            "window mutations")
    state = read_json(ROOT / "docs/saas/CURRENT_STATE.json")
    require(state.get("activeDeploymentRecord") ==
            record_path.relative_to(ROOT).as_posix(), "active record")
    production = state.get("production", {})
    require(production.get("releaseId") == record.get("releaseId"), "active release")
    require(production.get("releasePath") == artifacts.get("releasePath"),
            "active release path")
    require(production.get("targetCommit") == record.get("targetCommit"),
            "active target")
    require(production.get("api", {}).get("stablePath") == api.get("stablePath") and
            production.get("api", {}).get("entrySha256") == api.get("entrySha256"),
            "active API")
    require(production.get("frontend", {}).get("stablePath") ==
            frontend.get("stablePath") and
            production.get("frontend", {}).get("buildId") ==
            frontend.get("buildId") and
            production.get("frontend", {}).get("execMode") ==
            frontend.get("execMode") and
            production.get("frontend", {}).get("instances") ==
            frontend.get("instances"), "active frontend")
    state_pm2 = production.get("pm2", {})
    require(state_pm2.get("dumpSha256") == pm2.get("dumpSha256") and
            state_pm2.get("rollbackSha256") == pm2.get("rollbackSha256") and
            state_pm2.get("mode") == pm2.get("dumpMode") and
            state_pm2.get("savedExactlyOnce") == pm2.get("savedExactlyOnce"),
            "active PM2 state")
    print("DEPLOYMENT_RECORD_OK: immutable artifacts, fixed paths and live verification agree")



def verify_current_frontend_layout(record_path: Path, record: dict) -> None:
    require(record.get("recordType") ==
            "FRONTEND_ONLY_IMMUTABLE_RELEASE_DEPLOYMENT",
            "frontend current record type")
    require(record.get("status") == "DEPLOYED_VERIFIED",
            "frontend current deployment status")
    require(record.get("result") ==
            "CAMPAIGN_MEDIA_LAYOUT_ACCEPTED_PRODUCTION_HEALTHY",
            "frontend current deployment result")
    require(not (walk_keys(record) & FORBIDDEN_KEYS),
            "sensitive identifier key in sanitized frontend record")

    functional = record.get("functionalTarget", {})
    control = record.get("controlPlane", {})
    for value, reason in (
        (functional.get("commit"), "functional commit"),
        (functional.get("testedHead"), "functional tested head"),
        (functional.get("treeSha"), "functional tree"),
        (control.get("mergeCommit"), "control merge"),
        (control.get("testedHead"), "control tested head"),
        (control.get("treeSha"), "control tree"),
    ):
        require(bool(re.fullmatch(r"[0-9a-f]{40}", value or "")), reason)
    require(functional.get("treeDifferenceCount") == 0 and
            functional.get("ciResult") == "PASS_4_OF_4" and
            positive_int(functional.get("ciRun")),
            "functional CI identity")
    require(control.get("ciResult") == "PASS_4_OF_4" and
            positive_int(control.get("ciRun")),
            "control CI identity")
    for field in ("executorSha256", "producerSha256", "readinessControlSha256"):
        require(bool(SHA256.fullmatch(control.get(field, ""))),
                f"control {field}")

    release = record.get("release", {})
    release_id = release.get("id", "")
    release_path = Path(release.get("path", ""))
    require(bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", release_id)),
            "frontend current releaseId")
    require(release_path.is_absolute() and
            release_path.parent == Path("/opt/re7online/releases") and
            release_path.name == release_id, "frontend current release path")
    require(release.get("target") == functional.get("commit"),
            "frontend current target")
    for field in ("packageSha256", "manifestSha256", "indexSha256",
                  "tarSha256", "apiEntrypointSha256",
                  "frontendEntrypointSha256"):
        require(bool(SHA256.fullmatch(release.get(field, ""))),
                f"release {field}")
    require(bool(release.get("buildId")) and
            release.get("indexEntries") == 34351 and
            release.get("buildCount") == 1 and
            release.get("packageVerified") is True and
            release.get("extractedTreeVerified") is True and
            release.get("migration") == "NOT_APPLICABLE_NO_SCHEMA_CHANGE",
            "frontend current release contract")

    impact = record.get("impact", {})
    require(impact.get("activatedComponents") == ["frontend"] and
            impact.get("apiPreserved") is True and
            impact.get("workerPreserved") is True and
            impact.get("pm2BindingsRequired") is False and
            impact.get("validatePairExecuted") is False,
            "frontend current impact")

    runtime = record.get("runtime", {})
    frontend = runtime.get("frontend", {})
    require(frontend.get("releaseId") == release_id and
            frontend.get("buildId") == release.get("buildId") and
            frontend.get("execMode") == "fork_mode" and
            frontend.get("instances") == 1 and
            frontend.get("socketPort") == 3000 and
            frontend.get("socketOwnerRelation") == "DIRECT" and
            frontend.get("socketOwnerPid") == frontend.get("pid") and
            positive_int(frontend.get("pid")) and
            positive_int(frontend.get("startTicks")),
            "frontend current runtime")
    require(runtime.get("api", {}).get("preserved") is True and
            runtime.get("worker", {}).get("preserved") is True and
            runtime.get("worker", {}).get("restartCount") == 0,
            "frontend current preserved processes")

    readiness = record.get("readiness", {})
    require(readiness.get("result") == "READINESS_PASS" and
            readiness.get("totalSamples") == 4 and
            readiness.get("stableSamples") == 3 and
            readiness.get("initialListenerAbsent") is True and
            readiness.get("stderrEmpty") is True and
            bool(SHA256.fullmatch(readiness.get("reportSha256", ""))),
            "frontend current readiness")
    require(record.get("acceptance", {}).get("technical") == "PASS" and
            record.get("acceptance", {}).get("visual") == "PASS",
            "frontend current acceptance")

    pm2 = record.get("pm2", {})
    require(pm2.get("version") == "6.0.14" and
            pm2.get("saveCount") == 1 and
            pm2.get("saveAttemptCount") == 1 and
            pm2.get("saveExitCode") == 0 and
            pm2.get("dumpValidation") == "PASS_THREE_RECORDS" and
            pm2.get("secondSaveExecuted") is False and
            bool(SHA256.fullmatch(pm2.get("dumpSha256", ""))) and
            bool(SHA256.fullmatch(pm2.get("dumpValidationSha256", ""))),
            "frontend current PM2 state")
    finalization = record.get("finalization", {})
    for field in ("journalSha256", "markerSha256", "receiptSha256",
                  "saveEvidenceSha256"):
        require(bool(SHA256.fullmatch(finalization.get(field, ""))),
                f"finalization {field}")
    require(finalization.get("markerCreatedAfterDumpValidation") is True,
            "frontend current marker order")
    require(record.get("campaignGuard") == {
        "open": True, "generation": 41, "tasks": 0, "fault": None,
    }, "frontend current campaign guard")
    require(record.get("lock", {}).get("releasedByAuthenticatedToken") is True and
            record.get("lock", {}).get("holderExited") is True and
            record.get("lock", {}).get("filePreserved") is True,
            "frontend current lock")
    require(all(value in (0, False)
                for value in record.get("deploymentEffects", {}).values()),
            "frontend current deployment effects")

    state = read_json(ROOT / "docs/saas/CURRENT_STATE.json")
    require(state.get("activeDeploymentRecord") ==
            record_path.relative_to(ROOT).as_posix(),
            "frontend current active record")
    production = state.get("production", {})
    require(production.get("targetCommit") == release.get("target") and
            production.get("releaseId") == release_id and
            production.get("releasePath") == str(release_path),
            "frontend current production release")
    require(production.get("frontend", {}).get("selectedReleaseId") ==
            release_id and
            production.get("frontend", {}).get("buildId") ==
            release.get("buildId"), "frontend current production identity")
    require(production.get("pm2", {}).get("dumpSha256") ==
            pm2.get("dumpSha256"), "frontend current production dump")
    print("DEPLOYMENT_RECORD_OK: frontend-only f160, split topology and finalization agree")


def verify_frontend_operational_closure(record_path: Path, record: dict) -> None:
    require(record.get("schemaVersion") == 1 and
            record.get("recordType") == "FRONTEND_ONLY_OPERATIONAL_CLOSURE" and
            record.get("status") == "DEPLOYED_SANITIZED",
            "frontend closure identity")
    require(not (walk_keys(record) & FORBIDDEN_KEYS),
            "frontend closure sensitive keys")
    release = record.get("release", {})
    require(bool(re.fullmatch(r"[0-9a-f]{40}", release.get("target", ""))),
            "frontend closure target")
    closure = release.get("id")
    known = {
        "immutable-b96eb779-vps-20261028T025159Z": {
            "buildId": "jRFzvE9WaHEtDCwGbV-EH",
            "api": "immutable-708f018c-vps-20261027T152109Z",
            "scope": "CAMPAIGN_AUDIENCE_AND_TERMINAL_PRESENTATION_FULLY_ACCEPTED",
        },
        "immutable-aa9527cc-vps-20261029T222733Z": {
            "buildId": "lHKJnVlp6Onz0FpycKR_Z",
            "api": "immutable-754281d3-vps-20261029T174145Z",
            "scope": "CONSENT_PROMPT_POSITIVE_AND_NEGATIVE_VISIBLE_IN_AUTHORIZED_AUTOMATION_WITHOUT_REGRESSION_IN_OTHER_FILTERS",
        },
    }
    require(closure in known and release.get("buildId") == known[closure]["buildId"],
            "frontend closure release")
    topology = record.get("topology", {})
    require(topology.get("frontend") == closure and
            topology.get("api") == known[closure]["api"] and
            topology.get("apiPreserved") is True and
            topology.get("workerPreserved") is True,
            "frontend closure topology")
    acceptance = record.get("acceptance", {})
    require(acceptance.get("technical") == acceptance.get("visual") == "PASS" and
            acceptance.get("scope") == known[closure]["scope"],
            "frontend closure acceptance")
    finalization = record.get("finalization", {})
    require(finalization.get("state") == "DEPLOYED_SANITIZED" and
            finalization.get("saveCount") == 1,
            "frontend closure finalization")
    common_hashes = ("dumpSha256", "saveIntentSha256", "saveExecutionSha256",
                     "dumpValidationSha256", "receiptSha256", "markerSha256")
    for field in common_hashes:
        require(bool(SHA256.fullmatch(finalization.get(field, ""))),
                f"frontend closure {field}")
    journal_field = ("journalSha256" if closure.startswith("immutable-b96")
                     else "transactionStateSha256")
    require(bool(SHA256.fullmatch(finalization.get(journal_field, ""))),
            f"frontend closure {journal_field}")
    retirement = record.get("retention", {})
    require(retirement.get("state") == "SANITIZED" and
            retirement.get("attempted") == retirement.get("completed") == 3 and
            bool(SHA256.fullmatch(retirement.get("receiptSha256", ""))),
            "frontend closure retention")
    if closure.startswith("immutable-b96"):
        require(bool(SHA256.fullmatch(retirement.get("reviewSha256", ""))),
                "frontend closure review")
        capacity = record.get("capacity", {})
        require(capacity == {
            "availableBytes": 12402286592, "availableGiB": 11.55,
            "minimumBuildBytes": 12884901888, "minimumBuildGiB": 12,
            "newBuildAllowed": False,
            "readOnlyAuditsAndNoBuildAcceptanceAllowed": True,
        }, "frontend closure capacity")
    else:
        require(retirement.get("remaining") == 0 and
                bool(SHA256.fullmatch(retirement.get("commandLogSha256", ""))),
                "frontend closure command log")
    effects = record.get("effects", {})
    require(effects.get("metaCalls") == 0 and
            effects.get("additionalRestartsDuringFinalization") == 0 and
            effects.get("guardChanges") == 0,
            "frontend closure effects")
    state = read_json(ROOT / "docs/saas/CURRENT_STATE.json")
    require(state.get("activeDeploymentRecord") ==
            record_path.relative_to(ROOT).as_posix(), "frontend closure active record")
    production = state.get("production", {})
    active_api_record = read_json(ROOT / state.get("activeApiDeploymentRecord", ""))
    require(production.get("releaseId") == closure and
            production.get("targetCommit") == release.get("target") and
            production.get("frontend", {}).get("buildId") == release.get("buildId") and
            production.get("api", {}).get("selectedReleaseId") ==
            active_api_record.get("release", {}).get("id") and
            production.get("pm2", {}).get("dumpSha256") ==
            finalization.get("dumpSha256"),
            "frontend closure current state")
    print(f"DEPLOYMENT_RECORD_OK: {closure} frontend closure, save and retention agree")

def verify_template_media_release(record_path: Path, record: dict) -> None:
    require(record.get("recordType") == "IMMUTABLE_RELEASE_DEPLOYMENT",
            "media immutable record type")
    require(record.get("status") == "DEPLOYED_VERIFIED", "media deployment status")
    require(record.get("result") == "DEPLOYED_PRODUCTION_TECHNICALLY_HEALTHY",
            "media deployment result")
    require(not (walk_keys(record) & FORBIDDEN_KEYS),
            "sensitive identifier key in sanitized media record")
    for field in ("baseCommit", "targetCommit", "reviewedHead"):
        require(bool(re.fullmatch(r"[0-9a-f]{40}", record.get(field, ""))), field)
    release_id = record.get("releaseId", "")
    require(bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", release_id)),
            "media releaseId")
    require(record.get("components") == ["api", "frontend", "worker"],
            "media components")
    require(record.get("deploymentOrder") == ["api", "frontend", "worker"],
            "media deployment order")
    require(record.get("build") == {
        "location": "OFF_HOST", "platform": "linux", "architecture": "x86_64",
        "nodeVersion": "v20.20.0", "npmVersion": "10.8.2",
    }, "media build identity")

    artifacts = record.get("artifacts", {})
    for field in ("packageSha256", "manifestSha256", "indexSha256"):
        require(bool(SHA256.fullmatch(artifacts.get(field, ""))),
                f"media artifact {field}")
    require(positive_int(artifacts.get("indexEntries")), "media artifact index entries")
    release_path = Path(artifacts.get("releasePath", ""))
    require(release_path.is_absolute() and
            release_path.parent == Path("/opt/re7online/releases") and
            release_path.name == release_id, "media release path")
    api = artifacts.get("api", {})
    frontend = artifacts.get("frontend", {})
    worker = artifacts.get("worker", {})
    require(Path(api.get("stablePath", "")).is_absolute() and
            api.get("entrypoint") == "dist/index.js" and
            bool(SHA256.fullmatch(api.get("entrySha256", ""))), "media API artifact")
    require(Path(frontend.get("stablePath", "")).is_absolute() and
            bool(frontend.get("buildId")) and
            frontend.get("execMode") == "fork_mode" and
            frontend.get("instances") == 1 and
            frontend.get("entrypoint") == "node_modules/next/dist/bin/next" and
            frontend.get("args") == ["start", "-p", "3000"],
            "media frontend artifact")
    worker_path = Path(worker.get("releasePath", ""))
    require(worker_path.is_absolute() and worker_path.is_relative_to(release_path) and
            worker.get("entrypoint") == "dist/whatsapp-web-worker/src/index.js" and
            bool(SHA256.fullmatch(worker.get("entrySha256", ""))),
            "media worker artifact")

    migration = record.get("migration", {})
    require(bool(migration.get("name")) and
            migration.get("method") == "PRISMA_MIGRATE_DEPLOY" and
            migration.get("appliedExactlyOnce") is True and
            positive_int(migration.get("appliedMigrationCount")) and
            migration.get("pendingMigrationCount") == 0 and
            migration.get("firstClientTermination") ==
            "SIGABRT_AFTER_MIGRATION_PERSISTED" and
            migration.get("restrictedVerificationExitCode") == 0 and
            migration.get("schemaMutationRepeated") is False,
            "media migration disposition")
    backup = record.get("databaseBackup", {})
    require(bool(SHA256.fullmatch(backup.get("sha256", ""))) and
            backup.get("mode") == "0600" and backup.get("nonEmpty") is True and
            backup.get("restoreList") == "PASS" and
            backup.get("contentVersioned") is False, "media database backup")
    storage = record.get("persistentStorage", {})
    storage_path = Path(storage.get("templateMediaRoot", ""))
    require(storage_path.is_absolute() and
            not storage_path.is_relative_to(release_path) and
            storage.get("owner") == "deploy" and storage.get("group") == "deploy" and
            storage.get("directoryMode") == "0700" and
            storage.get("outsideImmutableRelease") is True and
            storage.get("writeReadProbe") == "PASS", "media persistent storage")

    verification = record.get("verification", {})
    for component, port in (("api", 3001), ("frontend", 3000)):
        observed = verification.get(component, {})
        require(observed.get("samples") == 3 and observed.get("socketPort") == port and
                positive_int(observed.get("startTicks")),
                f"media {component} samples")
        verify_socket_owner(observed, component)
    observed_worker = verification.get("worker", {})
    require(observed_worker.get("targetRelease") is True and
            observed_worker.get("restartCount") == 0 and
            positive_int(observed_worker.get("pid")) and
            positive_int(observed_worker.get("startTicks")),
            "media worker verification")
    require(verification.get("smoke") == "GET_ONLY" and
            verification.get("technicalAcceptance") == "PASS",
            "media technical acceptance")

    readiness = record.get("releaseReadiness", {})
    require(readiness == {
        "technicalDeployment": "DEPLOYED",
        "productionHealth": "HEALTHY",
        "metaFunctionalAcceptance": "PENDING",
        "commercialOperationalRelease": "PENDING",
        "craPrRelease": "PENDING",
    }, "media release readiness boundary")
    mutations = record.get("windowMutations", {})
    require(mutations == {
        "functionalPostRequests": 0, "metaCalls": 0,
        "templateCreatesOrSubmissions": 0, "campaigns": 0, "imports": 0,
        "messagesSent": 0, "authorizedMigrations": 1, "otherMigrations": 0,
    }, "media window mutation boundary")
    backlog = record.get("knownNonBlockingBacklog", {})
    require(backlog.get("id") == "PREEXISTING_BATCH_ELIGIBILITY_N_PLUS_ONE" and
            backlog.get("blocksTechnicalDeployment") is False and
            (ROOT / backlog.get("path", "")).is_file(), "media backlog boundary")

    pm2 = record.get("pm2", {})
    require(pm2.get("savedExactlyOnce") is True and pm2.get("saveExitCode") == 0 and
            pm2.get("dumpMode") == "0600" and pm2.get("dumpOwner") == "deploy" and
            pm2.get("dumpGroup") == "deploy" and
            bool(SHA256.fullmatch(pm2.get("dumpSha256", ""))) and
            bool(SHA256.fullmatch(pm2.get("previousDumpSha256", ""))),
            "media PM2 state")
    require(bool(SHA256.fullmatch(record.get("marker", {}).get("sha256", ""))),
            "media marker")

    state = read_json(ROOT / "docs/saas/CURRENT_STATE.json")
    require(state.get("activeDeploymentRecord") ==
            record_path.relative_to(ROOT).as_posix(), "active media record")
    production = state.get("production", {})
    require(production.get("releaseId") == release_id and
            production.get("releasePath") == str(release_path) and
            production.get("targetCommit") == record.get("targetCommit"),
            "active media release")
    require(production.get("api", {}).get("entrySha256") == api.get("entrySha256") and
            production.get("frontend", {}).get("buildId") == frontend.get("buildId") and
            production.get("worker", {}).get("entrySha256") == worker.get("entrySha256"),
            "active media component identities")
    require(production.get("pm2", {}).get("dumpSha256") == pm2.get("dumpSha256") and
            production.get("pm2", {}).get("rollbackSha256") ==
            pm2.get("previousDumpSha256"), "active media PM2 lineage")
    require(state.get("templateCampaignMedia", {}).get("deploymentRecord") ==
            record_path.relative_to(ROOT).as_posix(), "active media state link")
    print("DEPLOYMENT_RECORD_OK: technical media release, migration, storage and pending provider acceptance agree")


def verify_frontend_only(record_path: Path, record: dict) -> None:
    require(record.get("releaseType") == "FRONTEND_ONLY", "frontend release type")
    require(record.get("deploymentOrder") == ["frontend"], "frontend deployment order")
    require(not (walk_keys(record) & FORBIDDEN_KEYS),
            "sensitive identifier key in sanitized record")

    source_path = (ROOT / record.get("sourceReleaseManifest", "")).resolve()
    require(source_path.is_relative_to(ROOT) and source_path.is_file(), "source manifest")
    source = read_json(source_path)
    require(source.get("statusAtCreation") == "LOCAL_VALIDATED_NOT_DEPLOYED",
            "source creation status")
    require(source.get("deploymentRecord") == record_path.relative_to(ROOT).as_posix(),
            "source deployment record link")
    require(source.get("sourceCommits") == record.get("sourceCommits") and
            len(record.get("sourceCommits", [])) == 2,
            "source commit chain")
    require(source.get("deploymentOrder") == ["frontend"], "source deployment order")
    require(source.get("apiChanged") is False and source.get("workerChanged") is False,
            "API and worker preservation")
    require(source.get("migrationRequired") is False and source.get("sqlRequired") is False,
            "database guards")
    require(source.get("csvPostForbidden") is True and
            source.get("automaticReplayForbidden") is True, "CSV mutation guards")
    runtime_sources = source.get("runtimeSources", [])
    require([x.get("path") for x in runtime_sources] == [
        "src/app/app/crm/page.tsx", "src/lib/crmImportRecovery.ts"
    ], "runtime source allowlist")
    for item in runtime_sources:
        require(bool(SHA256.fullmatch(item.get("sha256", ""))) and
                bool(re.fullmatch(r"[0-9a-f]{40}", item.get("gitBlobSha", ""))) and
                item.get("bytes", 0) > 0, "runtime source identity")

    base = record.get("baseDeploymentRecord", {})
    base_path = (ROOT / base.get("path", "")).resolve()
    require(base_path.is_relative_to(ROOT) and base_path.is_file(), "base deployment record")
    require(sha256(base_path) == base.get("sha256"), "base deployment record hash")

    artifacts = record.get("artifacts", {})
    api = artifacts.get("api", {})
    require(api.get("preserved") is True and
            bool(SHA256.fullmatch(api.get("entrySha256", ""))) and
            bool(api.get("entrypoint")), "preserved API identity")
    require(artifacts.get("worker") == {"preserved": True}, "worker preservation")
    frontend = artifacts.get("frontend", {})
    for field in ("packageSha256", "manifestSha256", "indexSha256",
                  "launcherSha256", "controlledEntrySha256", "controlSha256"):
        require(bool(SHA256.fullmatch(frontend.get(field, ""))),
                f"invalid frontend.{field}")
    require(frontend.get("reproducible") is True and
            frontend.get("independentExtractionEqual") is True and
            frontend.get("testModulesInRuntime") is False and
            frontend.get("indexEntries", 0) > 0 and frontend.get("packageBytes", 0) > 0,
            "frontend package contract")
    require(bool(frontend.get("buildId")), "frontend buildId")

    verification = record.get("frontendVerification", {})
    require(verification.get("result") == "FRONTEND_CANDIDATE_STABLE" and
            verification.get("identityStable") is True and
            verification.get("healthStable") is True and
            verification.get("cwdLauncherControlNonceJournalVerified") is True and
            verification.get("rollbackExecuted") is False,
            "frontend verification")
    samples = verification.get("samples", [])
    require(len(samples) == 3, "frontend sample count")
    for number, sample in enumerate(samples, 1):
        require(sample.get("sample") == number and sample.get("result") == "PASS" and
                sample.get("fromUtc") and sample.get("toUtc"),
                f"frontend sample {number}")
    require(verification.get("journalEvents") == [
        "parent", "application_identity", "application_released"
    ], "launcher journal events")
    require(verification.get("loginInboxCrmHttp200") is True and
            verification.get("publicAssets") == {"checked": 13, "http200": 13, "http404": 0},
            "frontend HTTP verification")

    functional = record.get("functionalVerification", {})
    require(functional.get("method") == "GET_ONLY_REENTRY" and
            functional.get("terminalStateObserved") == "COMPLETED" and
            functional.get("terminalReferenceRemoved") is True and
            functional.get("otherTenantOrUserReferencesModified") is False and
            functional.get("modalOpened") is False and
            functional.get("pageLoaded") == 1 and
            functional.get("activeFiltersPreserved") is True and
            functional.get("awayAndBackReentryObserved") is True and
            functional.get("csvPostRequests") == 0,
            "terminal reentry behavior")
    require(functional.get("operationTotalsPersistedVerified") is False and
            functional.get("operationTotalsEvidence") == "NOT_RECORDED_NO_INFERENCE" and
            functional.get("durablePositiveRecovery") == "LIVE_VERIFIED" and
            functional.get("terminalReferenceProof") ==
            "CONSUMED_AS_EXPECTED_NOT_REPEATABLE" and
            functional.get("proofRepetition") ==
            "NOT_REPEATED_REFERENCE_CORRECTLY_CONSUMED",
            "durable recovery and totals claim boundary")
    for digest in functional.get("privateEvidenceSha256", {}).values():
        require(bool(SHA256.fullmatch(digest)), "private evidence hash")

    require(record.get("windowMutations") == {
        "csvPostRequests": 0, "imports": 0, "sqlStatements": 0,
        "migrations": 0, "apiChanges": 0, "workerChanges": 0,
    }, "window mutation guards")
    pm2 = record.get("pm2", {})
    require(pm2.get("savedExactlyOnce") is True, "PM2 save count")
    for field in ("dumpSha256", "rollbackSha256", "finalizationReportSha256"):
        require(bool(SHA256.fullmatch(pm2.get(field, ""))), f"PM2 {field}")

    observed = record.get("observedProcesses", {})
    require(observed.get("frontendPid") == verification.get("pid") and
            all(isinstance(observed.get(k), int) and observed[k] > 0
                for k in ("apiPid", "frontendPid", "workerPid")),
            "dated process observations")

    state = read_json(ROOT / "docs/saas/CURRENT_STATE.json")
    require(state.get("activeDeploymentRecord") ==
            record_path.relative_to(ROOT).as_posix(), "active record selection")
    require(state.get("production", {}).get("api", {}).get("entrySha256") ==
            api.get("entrySha256"), "current API identity")
    require(state.get("production", {}).get("frontend", {}).get("buildId") ==
            frontend.get("buildId"), "current frontend identity")
    operation_path_value = state.get("activeOperationalRecord")
    if operation_path_value:
        operation_path = (ROOT / operation_path_value).resolve()
        require(operation_path.is_relative_to(ROOT) and operation_path.is_file(),
                "active operational record")
        operation = read_json(operation_path)
        current_pm2 = operation.get("production", {}).get(
            "pm2", operation.get("pm2", {})
        )
    else:
        current_pm2 = pm2
    state_pm2 = state.get("production", {}).get("pm2", {})
    require(state_pm2.get("dumpSha256") == current_pm2.get("dumpSha256"),
            "current PM2 dump")
    expected_previous = (
        current_pm2.get("previousRollbackSha256")
        or current_pm2.get("rollbackSha256")
    )
    require(
        state_pm2.get("previousRollbackSha256", state_pm2.get("rollbackSha256"))
        == expected_previous,
        "current rollback lineage",
    )
    print("DEPLOYMENT_RECORD_OK: frontend-only identities, samples and terminal reentry agree")



def verify_api_only_fixed_current_incomplete(record_path: Path, record: dict) -> None:
    require(record.get("schemaVersion") == 1 and
            record.get("recordType") ==
            "API_ONLY_FIXED_CURRENT_IMMUTABLE_RELEASE_DEPLOYMENT" and
            record.get("status") == "DEPLOYED_RETENTION_INCOMPLETE",
            "API-only incomplete identity")
    require(not (walk_keys(record) & FORBIDDEN_KEYS),
            "API-only incomplete sensitive keys")

    release = record.get("release", {})
    require(bool(re.fullmatch(r"[0-9a-f]{40}", release.get("target", ""))) and
            bool(re.fullmatch(r"[0-9a-f]{40}", release.get("tree", ""))) and
            bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*",
                              release.get("id", ""))) and
            release.get("indexEntries") == 34381 and
            release.get("migration") == "NOT_APPLICABLE_NO_SCHEMA_CHANGE",
            "API-only incomplete release identity")
    for field in ("packageSha256", "manifestSha256", "indexSha256",
                  "artifactContractSha256", "apiEntrypointSha256"):
        require(bool(SHA256.fullmatch(release.get(field, ""))),
                f"API-only incomplete release {field}")

    selection = record.get("selection", {})
    require(selection.get("components") == ["api"] and
            selection.get("apiReleaseId") == release.get("id") and
            selection.get("frontendPreserved") is True and
            selection.get("workerPreserved") is True and
            selection.get("frontendBuildId") == "zguwjBfQne4CTh6dLIlfq",
            "API-only incomplete component selection")
    require(record.get("return") == {
                "apiReleaseId": "immutable-b8d284b6-vps-20261108T132846Z",
                "frontendReleaseId": "immutable-36b94c6d-vps-20261107T165118Z",
            }, "API-only incomplete component returns")

    acceptance = record.get("acceptance", {})
    require(acceptance.get("state") == "PASS" and
            acceptance.get("mode") == "GET_ONLY" and
            bool(SHA256.fullmatch(acceptance.get("acceptanceSha256", ""))) and
            acceptance.get("apiLocalHealthy") is True and
            acceptance.get("apiPublicHealthy") is True and
            acceptance.get("frontendPreserved") is True and
            acceptance.get("workerPreserved") is True,
            "API-only incomplete acceptance")

    finalization = record.get("finalization", {})
    require(finalization.get("state") == "DEPLOYED_RETENTION_INCOMPLETE" and
            finalization.get("pm2SaveCount") == 1 and
            finalization.get("secondSaveExecuted") is False and
            finalization.get("deploymentLockAbsentAfterTerminalClosure") is True,
            "API-only incomplete finalization")
    for field in ("dumpSha256", "markerSha256", "releaseGraphSha256",
                  "operationalStateSha256", "retirementReceiptSha256"):
        require(bool(SHA256.fullmatch(finalization.get(field, ""))),
                f"API-only incomplete finalization {field}")

    runtime = record.get("runtime", {})
    require(runtime.get("api", {}).get("selectedReleaseId") == release.get("id") and
            runtime.get("frontend", {}).get("selectedReleaseId") ==
            selection.get("frontendReleaseId") and
            runtime.get("frontend", {}).get("preserved") is True and
            runtime.get("worker", {}).get("selectedReleaseId") ==
            selection.get("workerReleaseId") and
            runtime.get("worker", {}).get("preserved") is True and
            runtime.get("health") == {
                "local": {"ok": True, "db": "ok"},
                "public": {"ok": True, "db": "ok"},
            }, "API-only incomplete runtime and health")

    retirement = record.get("retirement", {})
    v2 = retirement.get("externalBuilder", {}).get("v2", {})
    v1 = retirement.get("externalBuilder", {}).get("v1", {})
    removed = retirement.get("externalBuilder", {}).get("removedRuntimes", {})
    require(retirement.get("state") == "DEPLOYED_RETENTION_INCOMPLETE" and
            retirement.get("localCommandsAttempted") == 0 and
            retirement.get("localCommandsCompleted") == 0 and
            retirement.get("remainingLocalDerivedArtifacts") == 0 and
            retirement.get("externalBuilderDebt") is True and
            retirement.get("nextBuildBlocked") is True and
            retirement.get("nextBuildBlockedSemantics") == {
                "scope": "COORDINATION_GATE_FOR_CURRENT_EXTERNAL_BUILDER_GENERATION_AND_EQUIVALENT_PREPARATION_SCOPE",
                "globalMutableFlagImplemented": False,
                "enforcedBy": [
                    "GENERATION_REVIEW_IN_SELECTED_BUILDER_OUTPUT_PARENT",
                    "EQUIVALENT_PREPARATION_LIFECYCLE_IN_SAME_RESERVATION_ROOT",
                    "HOST_CAPACITY_ADMISSION",
                ],
                "independentGenerationPermittedOnlyAfterCanonicalAdmission": True,
                "manualFlagMutationPermitted": False,
            } and
            v2.get("state") == "PRESERVED_RETENTION_DEBT" and
            v2.get("worktreeAllocatedBytes") == 1027608576 and
            v2.get("expiresAt") == "2026-12-10T20:59:59-03:00" and
            v1.get("state") == "FAILED" and
            v1.get("worktreeAllocatedBytes") == 671199232 and
            removed.get("state") == "COMPLETED" and
            removed.get("recoveredBytes") == 982900736 and
            bool(SHA256.fullmatch(removed.get("receiptSha256", ""))),
            "API-only incomplete external-builder debt")

    capacity = record.get("capacity", {})
    require(capacity.get("capacityIsCurrent") is False and
            capacity.get("vps", {}).get("freeBytes") == 8168931328 and
            capacity.get("vps", {}).get("freeInodes") == 8778841 and
            capacity.get("builder", {}).get("freeBytes") == 198923218944 and
            capacity.get("builder", {}).get("freeInodes") == 28009941,
            "API-only incomplete capacity observation")
    require(record.get("campaignGuard") == {
                "open": True, "generation": 47, "taskCount": 0, "fault": None,
            } and
            all(value == 0 for value in record.get("forbiddenEffects", {}).values()),
            "API-only incomplete operation guards")

    state = read_json(ROOT / "docs/saas/CURRENT_STATE.json")
    require(state.get("activeDeploymentRecord") ==
            record_path.relative_to(ROOT).as_posix(),
            "API-only incomplete active record")
    production = state.get("production", {})
    require(production.get("status") == "DEPLOYED_RETENTION_INCOMPLETE" and
            production.get("releaseId") == release.get("id") and
            production.get("targetCommit") == release.get("target") and
            production.get("api", {}).get("selectedReleaseId") == release.get("id") and
            production.get("frontend", {}).get("selectedReleaseId") ==
            selection.get("frontendReleaseId") and
            production.get("pm2", {}).get("dumpSha256") ==
            finalization.get("dumpSha256") and
            production.get("currentMarkerSha256") ==
            finalization.get("markerSha256"),
            "API-only incomplete active topology")
    print("DEPLOYMENT_RECORD_OK: API-only release deployed with external retention debt")


def verify_api_only_fixed_current_sanitized(record_path: Path, record: dict) -> None:
    require(record.get("schemaVersion") == 1 and
            record.get("recordType") ==
            "API_ONLY_FIXED_CURRENT_IMMUTABLE_RELEASE_DEPLOYMENT" and
            record.get("status") == "DEPLOYED_SANITIZED",
            "API-only fixed-current identity")
    require(not (walk_keys(record) & FORBIDDEN_KEYS),
            "API-only fixed-current sensitive keys")

    release = record.get("release", {})
    require(bool(re.fullmatch(r"[0-9a-f]{40}", release.get("target", ""))) and
            bool(re.fullmatch(r"[0-9a-f]{40}", release.get("tree", ""))),
            "API-only target and tree")
    require(bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*",
                              release.get("id", ""))) and
            bool(release.get("buildId")) and
            release.get("migration") == "NOT_APPLICABLE_NO_SCHEMA_CHANGE",
            "API-only release identity")
    for field in ("packageSha256", "manifestSha256", "indexSha256",
                  "artifactContractSha256", "apiEntrypointSha256"):
        require(bool(SHA256.fullmatch(release.get(field, ""))),
                f"API-only release {field}")

    selection = record.get("selection", {})
    require(selection.get("components") == ["api"] and
            selection.get("apiReleaseId") == release.get("id") and
            selection.get("frontendPreserved") is True and
            selection.get("workerPreserved") is True,
            "API-only component selection")

    acceptance = record.get("acceptance", {})
    require(acceptance.get("ownerAcceptance") == "PASS" and
            acceptance.get("handoffConfirmationDelivered") is True and
            acceptance.get("humanMode") is True and
            acceptance.get("queueAndInboxVisible") is True and
            acceptance.get("aiReentryObserved") is False and
            acceptance.get("frontendValidation") == "PASS",
            "API-only owner acceptance")

    finalization = record.get("finalization", {})
    require(finalization.get("pm2SaveCount") == 1 and
            finalization.get("secondSaveExecuted") is False,
            "API-only save count")
    for field in ("dumpSha256", "markerSha256", "journalSha256",
                  "retirementReceiptSha256"):
        require(bool(SHA256.fullmatch(finalization.get(field, ""))),
                f"API-only finalization {field}")

    runtime = record.get("runtime", {})
    require(positive_int(runtime.get("api", {}).get("pid")) and
            runtime.get("api", {}).get("restartCount") == 12 and
            runtime.get("frontend", {}).get("preserved") is True and
            runtime.get("worker", {}).get("preserved") is True and
            runtime.get("health") == {
                "local": {"ok": True, "db": "ok"},
                "public": {"ok": True, "db": "ok"},
            }, "API-only runtime and health")

    retirement = record.get("retirement", {})
    require(retirement.get("state") == "SANITIZED" and
            retirement.get("commandsAttempted") ==
            retirement.get("commandsCompleted") == 3 and
            retirement.get("remainingDerivedArtifacts") == 0 and
            retirement.get("debt") is False,
            "API-only retirement")
    require(record.get("locks", {}).get("deploymentCanonicalRemoved") is True and
            record.get("capacity", {}).get("freeBytesAfterFinalization", 0) > 0 and
            record.get("capacity", {}).get("capacityIsCurrent") is False and
            all(value == 0 for value in record.get("forbiddenEffects", {}).values()),
            "API-only closure guards")

    state = read_json(ROOT / "docs/saas/CURRENT_STATE.json")
    require(state.get("activeDeploymentRecord") ==
            record_path.relative_to(ROOT).as_posix(), "API-only active record")
    production = state.get("production", {})
    require(production.get("status") == "DEPLOYED_SANITIZED" and
            production.get("releaseId") == release.get("id") and
            production.get("targetCommit") == release.get("target") and
            production.get("api", {}).get("selectedReleaseId") ==
            release.get("id") and
            production.get("frontend", {}).get("selectedReleaseId") ==
            selection.get("frontendReleaseId"),
            "API-only active topology")
    require(production.get("pm2", {}).get("dumpSha256") ==
            finalization.get("dumpSha256") and
            production.get("currentMarkerSha256") ==
            finalization.get("markerSha256"),
            "API-only active evidence")
    print("DEPLOYMENT_RECORD_OK: API-only Tendencia release deployed and sanitized")


def verify_fixed_current_retention_incomplete(record_path: Path,
                                              record: dict) -> None:
    require(record.get("schemaVersion") == 1, "fixed-current incomplete schema")
    require(record.get("recordType") ==
            "API_FRONTEND_FIXED_CURRENT_IMMUTABLE_RELEASE_DEPLOYMENT",
            "fixed-current incomplete record type")
    require(record.get("status") == "DEPLOYED_RETENTION_INCOMPLETE",
            "fixed-current incomplete status")
    require(not (walk_keys(record) & FORBIDDEN_KEYS),
            "sensitive identifier key in fixed-current incomplete record")

    release = record.get("release", {})
    release_id = release.get("id", "")
    require(bool(re.fullmatch(r"[0-9a-f]{40}", release.get("target", ""))) and
            bool(re.fullmatch(r"[0-9a-f]{40}", release.get("tree", ""))),
            "fixed-current incomplete Git identity")
    require(bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", release_id)),
            "fixed-current incomplete release")
    for field in ("packageSha256", "manifestSha256", "indexSha256",
                  "apiEntrypointSha256", "transferReceiptSha256",
                  "installationReceiptSha256"):
        require(bool(SHA256.fullmatch(release.get(field, ""))),
                f"fixed-current incomplete {field}")
    require(positive_int(release.get("indexEntries")) and
            release.get("buildCount") == 1 and
            release.get("uploadCount") == 1 and
            release.get("installCount") == 1 and
            release.get("migration") == "NOT_APPLICABLE_NO_SCHEMA_CHANGE" and
            bool(release.get("buildId")),
            "fixed-current incomplete release contract")

    selection = record.get("selection", {})
    require(selection.get("components") == ["api", "frontend"] and
            selection.get("apiReleaseId") == release_id and
            selection.get("frontendReleaseId") == release_id and
            selection.get("workerPreserved") is True and
            selection.get("workerReleaseId") != release_id and
            set(selection.get("immediateRollbackReleases", {})) ==
            {"api", "frontend", "worker"},
            "fixed-current incomplete selection and rollback")
    worker = record.get("runtime", {}).get("worker", {})
    require(worker.get("releaseId") == selection.get("workerReleaseId") and
            worker.get("preserved") is True and worker.get("changed") is False and
            bool(SHA256.fullmatch(worker.get("entrySha256", ""))),
            "fixed-current incomplete worker preservation")

    acceptance = record.get("acceptance", {})
    require(acceptance.get("technical") == "PASS" and
            acceptance.get("human") == "PASS_5_OF_5" and
            bool(SHA256.fullmatch(acceptance.get("sha256", ""))),
            "fixed-current incomplete acceptance")
    finalization = record.get("finalization", {})
    require(finalization.get("state") == "DEPLOYED_RETENTION_INCOMPLETE" and
            finalization.get("pm2SaveCount") == 1 and
            finalization.get("lockReleased") is True and
            all(bool(SHA256.fullmatch(finalization.get(field, "")))
                for field in ("journalSha256", "dumpSha256", "markerSha256")) and
            all(bool(re.fullmatch(r"[0-9a-f]{40}",
                                  finalization.get(field, "")))
                for field in ("controlPlaneOriginal", "controlPlaneSuccessor")),
            "fixed-current incomplete finalization")

    retirement = record.get("retirement", {})
    staging = retirement.get("staging", {})
    require(retirement.get("state") == "DEPLOYED_RETENTION_INCOMPLETE" and
            bool(SHA256.fullmatch(retirement.get("receiptSha256", ""))) and
            retirement.get("approvedPaths") == [] and
            retirement.get("commandsAttempted") == 0 and
            retirement.get("commandsCompleted") == 0 and
            retirement.get("remainingLocalDerivedArtifacts") == 1 and
            Path(staging.get("path", "")).is_absolute() and
            staging.get("classification") == "EVIDENCE_REQUIRED_RETAIN" and
            positive_int(staging.get("bytes")) and positive_int(staging.get("inodes")),
            "fixed-current incomplete VPS retention")

    builder = record.get("builder", {})
    require(builder.get("state") == "SANITIZED_CLOSURE_RECORDED" and
            builder.get("rootAbsent") is True and
            builder.get("gitWorktreeRegistrationAbsent") is True and
            builder.get("custodyPreserved") is True and
            builder.get("commandsCompleted") == 2 and
            all(bool(SHA256.fullmatch(builder.get(field, "")))
                for field in ("exportReceiptSha256", "terminalReceiptSha256",
                              "journalSha256", "lifecycleSha256")) and
            positive_int(builder.get("retiredRootBytes")) and
            positive_int(builder.get("retiredRootInodes")) and
            positive_int(builder.get("attributedRecoverySealedBytes")) and
            positive_int(builder.get("globalFreeBytesDeltaObserved")),
            "fixed-current incomplete builder terminal closure")

    state = read_json(ROOT / "docs/saas/CURRENT_STATE.json")
    require(state.get("activeDeploymentRecord") ==
            record_path.relative_to(ROOT).as_posix(),
            "active fixed-current incomplete record")
    production = state.get("production", {})
    require(production.get("status") == "DEPLOYED_RETENTION_INCOMPLETE" and
            production.get("releaseId") == release_id and
            production.get("targetCommit") == release.get("target") and
            production.get("api", {}).get("selectedReleaseId") == release_id and
            production.get("frontend", {}).get("selectedReleaseId") == release_id and
            production.get("frontend", {}).get("buildId") == release.get("buildId") and
            production.get("worker", {}).get("selectedReleaseId") ==
            selection.get("workerReleaseId") and
            production.get("worker", {}).get("preserved") is True and
            production.get("pm2", {}).get("dumpSha256") ==
            finalization.get("dumpSha256") and
            production.get("currentMarkerSha256") ==
            finalization.get("markerSha256"),
            "active fixed-current incomplete topology")
    print("DEPLOYMENT_RECORD_OK: fixed-current release is deployed, builder is terminal, and VPS retention remains explicit")


def verify_fixed_current_sanitized(record_path: Path, record: dict) -> None:
    require(record.get("schemaVersion") == 1, "fixed-current schema")
    require(record.get("recordType") ==
            "API_FRONTEND_FIXED_CURRENT_IMMUTABLE_RELEASE_DEPLOYMENT",
            "fixed-current record type")
    require(record.get("status") == "DEPLOYED_SANITIZED",
            "fixed-current terminal state")
    require(not (walk_keys(record) & FORBIDDEN_KEYS),
            "sensitive identifier key in sanitized fixed-current record")

    release = record.get("release", {})
    require(bool(re.fullmatch(r"[0-9a-f]{40}", release.get("target", ""))),
            "fixed-current target")
    require(bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*",
                              release.get("id", ""))), "fixed-current release")
    for field in ("packageSha256", "manifestSha256", "indexSha256",
                  "apiEntrypointSha256"):
        require(bool(SHA256.fullmatch(release.get(field, ""))),
                f"fixed-current {field}")
    index_entry_types = release.get("indexEntryTypes", {})
    owner_relayed_b8 = release.get("target") == "b8d284b6b2e269e6d284dfaaadda0e79a4685572"
    expected_indexes = {
        "785bde80cb8bacbbf6375337dd169247738ab0f9": {
            "total": 34372,
            "types": {"files": 30945, "directories": 3386, "symlinks": 41},
        },
        "17cc77a8f1200ed970097c9c83444e4cad874a1a": {
            "total": 34374,
            "types": {"files": 30947, "directories": 3386, "symlinks": 41},
        },
        "36b94c6da7a1f3e07d4a123d0629b35bea48b014": {
            "total": 34381,
            "types": {"files": 30953, "directories": 3387, "symlinks": 41},
        },
    }
    expected_index = expected_indexes.get(release.get("target"))
    if owner_relayed_b8:
        provenance = record.get("evidenceProvenance", {})
        require(provenance.get("source") == "OWNER_RELAYED_LOCAL_CODEX_REPORT" and
                provenance.get("independentVpsInspectionByDocumentationEditor") is False and
                release.get("tree") == "8760b4f1f18026eb761c8d4964545cac44087b95" and
                release.get("indexEntries") == 34381,
                "b8 owner-relayed index evidence")
    else:
        require(expected_index is not None and
                release.get("indexEntries") == expected_index["total"] and
                index_entry_types == expected_index["types"] and
                sum(index_entry_types.values()) == release.get("indexEntries"),
                "fixed-current index contract")
    require(release.get("buildCount") == 1 and
            release.get("migration") == "NOT_APPLICABLE_NO_SCHEMA_CHANGE" and
            bool(release.get("buildId")), "fixed-current release contract")

    runtime = record.get("runtime", {})
    for component, port in (("api", 3001), ("frontend", 3000)):
        observed = runtime.get(component, {})
        require(positive_int(observed.get("pid")) and
                (owner_relayed_b8 or positive_int(observed.get("startTicks"))) and
                observed.get("listener") == port,
                f"fixed-current {component} runtime")
    require(runtime.get("worker", {}).get("preserved") is True and
            runtime.get("worker", {}).get("restartCount") == 0,
            "fixed-current worker preservation")

    finalization = record.get("finalization", {})
    require(finalization.get("pm2SaveCount") == 1 and
            finalization.get("secondSaveExecuted") is False,
            "fixed-current save count")
    finalization_fields = ("dumpSha256", "markerSha256", "journalSha256")
    if owner_relayed_b8:
        finalization_fields += ("retirementReceiptSha256", "acceptanceSha256")
    else:
        finalization_fields += ("dumpValidationSha256", "receiptSha256")
    for field in finalization_fields:
        require(bool(SHA256.fullmatch(finalization.get(field, ""))),
                f"fixed-current finalization {field}")

    retirement = record.get("retirement", {})
    require(retirement.get("state") == "DEPLOYED_SANITIZED" and
            (owner_relayed_b8 or retirement.get("ordinals") == [8, 9, 10]) and
            retirement.get("commandsAttempted") ==
            retirement.get("commandsCompleted") == 3 and
            retirement.get("failures") == 0 and
            retirement.get("automaticRetry") is False and
            retirement.get("remainingDerivedArtifacts") == 0 and
            retirement.get("installedReleasePreserved") is True,
            "fixed-current retirement")
    for field in ("receiptSha256", "journalSha256", "reviewSha256"):
        require(bool(SHA256.fullmatch(retirement.get(field, ""))),
                f"fixed-current retirement {field}")

    state = read_json(ROOT / "docs/saas/CURRENT_STATE.json")
    require(state.get("activeDeploymentRecord") ==
            record_path.relative_to(ROOT).as_posix(), "active record")
    production = state.get("production", {})
    require(production.get("status") == "DEPLOYED_SANITIZED" and
            production.get("releaseId") == release.get("id") and
            production.get("targetCommit") == release.get("target"),
            "active fixed-current release")
    require(production.get("api", {}).get("selectedReleaseId") ==
            release.get("id") and
            production.get("frontend", {}).get("selectedReleaseId") ==
            release.get("id") and
            production.get("frontend", {}).get("buildId") ==
            release.get("buildId"), "active fixed-current components")
    require(production.get("pm2", {}).get("dumpSha256") ==
            finalization.get("dumpSha256") and
            production.get("currentMarkerSha256") ==
            finalization.get("markerSha256"), "active fixed-current evidence")

    if owner_relayed_b8:
        release_id = release["id"]
        output = f"/opt/re7online/build-output/{release_id}-producer/{release_id}"
        require(retirement.get("removedPaths") == [
                    f"/opt/re7online/build-worktrees/{release_id}-source",
                    f"{output}/api-runtime", f"{output}/frontend-runtime",
                ] and retirement.get("allRemovedPathsVerifiedAbsent") is True and
                retirement.get("terminalReviewState") == "SANITIZED" and
                retirement.get("packagePreserved") is True and
                finalization.get("retirementReceiptSha256") == retirement.get("receiptSha256") and
                finalization.get("deploymentLockAbsentAfterTerminalClosure") is True,
                "b8 terminal scope and evidence")
        capacity = record.get("capacity", {})
        require(all(positive_int(capacity.get(key)) for key in (
                    "availableBytesBeforeFinalization", "availableBytesAtTerminalClosure",
                    "availableBytesDeltaObserved", "intentAllocatedBytesForRemovedArtifacts",
                )) and
                capacity["availableBytesAtTerminalClosure"] -
                capacity["availableBytesBeforeFinalization"] == capacity["availableBytesDeltaObserved"],
                "b8 terminal capacity checkpoints")
    if release.get("target") == "36b94c6da7a1f3e07d4a123d0629b35bea48b014":
        custody = record.get("controlCustody", {})
        capacity = record.get("capacity", {})
        allocated_by_path = capacity.get("intentAllocatedBytesByPath", {})
        require(capacity.get("terminalReceiptIncludesByteMeasurement") is False and
                len(allocated_by_path) == 3 and
                sum(allocated_by_path.values()) ==
                capacity.get("intentAllocatedBytesForRemovedArtifacts") and
                capacity.get("availableBytesAtTerminalClosure") -
                capacity.get("availableBytesBeforeTerminalContinuation") ==
                capacity.get("availableBytesDeltaObserved"),
                "36b byte totals retain their distinct evidence sources")
        require(custody.get("state") == "SANITIZED" and
                custody.get("sanitized") is True and
                custody.get("terminalDisposition") == "SANITIZE_AFTER_USE" and
                custody.get("canonicalConsumer") ==
                "scripts/deploy-control-worktree-materialize.py consume" and
                custody.get("consumerMerge") ==
                "def461d550ff7d43115ed87ba2cd8153470e603e" and
                custody.get("derivedWorktreePresent") is False and
                custody.get("worktreeRegistrationPresent") is False and
                custody.get("untrackedPrivateControlCopiesPresent") is False and
                custody.get("repeatPermitted") is False and
                custody.get("blocker") is None and
                custody.get("originalLifecycleSha256") ==
                "557bea22007d9427f94fe383862327201c9b09dce59e9c607571895b2c0a5300" and
                custody.get("lifecycleSha256") ==
                "4cc1bdbd9fb68d8610d5cc1800e7b7e7da0f5dd295f7aadaef9769f27e94304b" and
                custody.get("materializationReceiptSha256") ==
                "3ec9ce42615b0b05692073c179b285eb9b96e7766ca33b4e5209b247725d9082" and
                custody.get("consumeRequestSha256") ==
                "400fd0752cd84dd02967476639c168caa2f00531adef372cd87982806614fdd0" and
                custody.get("operationReceiptSha256") ==
                "0a0966bac48bddc501aff3e287eadb9b280e4ced08c220e12ed638172c9d38aa" and
                custody.get("terminalReceiptSha256") ==
                "6a247a4292a6f1996926d3fed2c47ba2033b8f2e822341e905376bf374312b94" and
                custody.get("derivedCopyReceiptSha256") == [
                    "79059ea73100b03fa80f11b3a8b80aa8a288337d2fe4f9d63a1f248e9d99f1b3",
                    "b4b48ced119ab50dbac84c1ece51446949173a0d2df3d1d8f52ec35cf59a8a01",
                ] and
                bool(SHA256.fullmatch(custody.get("contractSha256", ""))) and
                custody.get("observedAvailableBytesDelta") == 78004224 and
                custody.get("observedAvailableInodesDelta") == 3661,
                "36b deploy-control custody has terminal authenticated closure")
        copies = custody.get("discardablePrivateControlCopies", [])
        require(len(copies) == 2 and
                all(item.get("byteEquivalentToAuthority") is True and
                    item.get("disposition") ==
                    "SANITIZED_BY_EXPLICIT_RECEIPT" and
                    item.get("absent") is True and
                    bool(SHA256.fullmatch(item.get("sha256", ""))) and
                    bool(SHA256.fullmatch(item.get("receiptSha256", "")))
                    for item in copies),
                "36b private control copies have terminal authenticated disposition")
        require(retirement.get("allRemovedPathsVerifiedAbsent") is True and
                len(retirement.get("removedPaths", [])) == 3,
                "36b sanitized scope is limited to three absent derivatives")
    print("DEPLOYMENT_RECORD_OK: fixed-current release deployed and generation sanitized")

def main() -> None:
    require(len(sys.argv) in (1, 2),
            "usage: verify-deployment-record.py [RECORD]")
    if len(sys.argv) == 2:
        record_value = sys.argv[1]
    else:
        state = read_json(ROOT / "docs/saas/CURRENT_STATE.json")
        record_value = state.get("activeDeploymentRecord", "")
    record_path = (ROOT / record_value).resolve()
    require(record_path.is_relative_to(ROOT) and record_path.is_file(),
            "record outside repository or missing")
    record = read_json(record_path)

    if (record.get("schemaVersion") == 1 and
            record.get("recordType") ==
            "API_WORKER_FIXED_CURRENT_IMMUTABLE_RELEASE_DEPLOYMENT"):
        require(not (walk_keys(record) & FORBIDDEN_KEYS),
                "sensitive identifier key in API-worker record")
        require(record.get("status") == "DEPLOYED_VERIFIED" and
                record.get("state") == "DEPLOYED_RETENTION_INCOMPLETE" and
                record.get("componentsPromoted") == ["api", "worker"],
                "API-worker state and scope")
        require(bool(re.fullmatch(r"[0-9a-f]{40}", record.get("targetCommit", ""))) and
                bool(re.fullmatch(r"[0-9a-f]{40}", record.get("targetTree", ""))),
                "API-worker Git identity")
        artifacts = record.get("artifacts", {})
        for field in ("packageSha256", "manifestSha256", "indexSha256",
                      "apiEntrySha256", "workerEntrySha256"):
            require(bool(SHA256.fullmatch(artifacts.get(field, ""))),
                    f"API-worker {field}")
        finalization = record.get("finalization", {})
        require(finalization.get("pm2SaveCount") == 1 and
                finalization.get("lockReleased") is True and
                finalization.get("retirementCommandsAttempted") == 0 and
                finalization.get("retirementCommandsCompleted") == 0 and
                all(bool(SHA256.fullmatch(finalization.get(field, "")))
                    for field in ("journalSha256", "markerSha256", "pm2DumpSha256",
                                  "retirementZeroActionReceiptSha256")),
                "API-worker finalization")
        debt = record.get("builderRetentionDebt", {})
        require(debt.get("state") == "PENDING_RETENTION_DEBT" and
                positive_int(debt.get("retainedBytes")) and
                positive_int(debt.get("retainedInodes")) and
                debt.get("exportedCustodyMustBePreserved") is True and
                debt.get("automaticRetry") is False,
                "API-worker builder retention debt")
        state = read_json(ROOT / "docs/saas/CURRENT_STATE.json")
        production = state.get("production", {})
        closure = record.get("builderRetentionClosure")
        administrative = record.get("administrativeClosure")
        if closure is not None or administrative is not None:
            require(isinstance(closure, dict) and isinstance(administrative, dict),
                    "API-worker complementary closure pair")
            require(debt.get("supersededBy") == "builderRetentionClosure" and
                    closure.get("state") == "SANITIZED" and
                    closure.get("event") == "CLOSURE_RECORDED" and
                    closure.get("rootAbsent") is True and
                    closure.get("worktreeAbsent") is True and
                    closure.get("worktreeRegistrationAbsent") is True and
                    closure.get("exportedCustodyPreserved") is True and
                    closure.get("recoveredBytes") == 3393208320 and
                    closure.get("recoveredInodes") == 92160 and
                    all(bool(SHA256.fullmatch(closure.get(field, ""))) for field in
                        ("terminalReceiptSha256", "lifecycleSha256",
                         "journalSha256", "exportReceiptSha256")),
                    "API-worker builder complementary closure")
            original = administrative.get("originalFinalizerControlPlane", {})
            successor = administrative.get("successorWrapperControlPlane", {})
            git_residues = administrative.get("gitResidues", {})
            require(administrative.get("productiveJournalRewritten") is False and
                    administrative.get("productiveJournalStatePreserved") ==
                    "DEPLOYED_RETENTION_INCOMPLETE" and
                    original.get("worktreeAbsent") is True and
                    successor.get("worktreeAbsent") is True and
                    all(bool(SHA256.fullmatch(original.get(field, ""))) for field in
                        ("failedConsumeReceiptSha256", "resolutionAuthorizationSha256",
                         "resolutionAttemptSha256", "resolutionReceiptSha256",
                         "historicalFailedLifecycleSha256", "terminalLifecycleSha256")) and
                    all(bool(SHA256.fullmatch(successor.get(field, ""))) for field in
                        ("consumeRequestSha256", "operationReceiptSha256",
                         "terminalReceiptSha256", "terminalLifecycleSha256")) and
                    all(git_residues.get(field) is True for field in
                        ("releaseAdmissionWorktreeAbsent",
                         "finalizeContinuationWorktreeAbsent",
                         "finalizeContinuationLocalRefAbsent",
                         "finalizeContinuationRemoteRefAbsent")) and
                    administrative.get("privateCustodiesPreserved") is True,
                    "API-worker administrative complementary closure")
            current = state.get("webSessionResilienceDeployment20261201", {})
            current_closure = current.get("builderRetentionClosure", {})
            current_administrative = current.get("administrativeClosure", {})
            frontend_rollback = state.get("frontendOnly71432fddRollback20261207", {})
            frontend_active = state.get("frontendOnly71432fddActive20261208", {})
            d3_active = state.get("integralD3c32fe1Active20261210", {})
            d3_builder = d3_active.get("builderRetention", {})
            d3_control = d3_active.get("controlPlaneConsume", {})
            last_change = state.get("lastOperationalChange", {})
            frontend_active_valid = (
                last_change.get("state") ==
                "FRONTEND_DEPLOYED_ADMINISTRATIVE_RETENTION_CLOSED_LOCK_ABSENT_SAVECOUNT_1" and
                last_change.get("productionSelection") ==
                "FRONTEND_71432FDD_API_WORKER_9B1B" and
                last_change.get("saveCount") == 1 and
                frontend_active.get("state") ==
                "FRONTEND_DEPLOYED_API_WORKER_9B1B_PRESERVED_SAVECOUNT_1_ADMINISTRATIVE_RETENTION_CLOSED_LOCK_ABSENT_PRODUCTION_PRESERVED" and
                frontend_active.get("saveCount") == 1 and
                frontend_active.get("productionPreserved") is True and
                frontend_active.get("retirementResolution", {}).get("lockAbsent") is True and
                frontend_active.get("retirementResolution", {}).get("attemptedCommands") == 0 and
                frontend_active.get("retirementResolution", {}).get("completedCommands") == 0 and
                frontend_active.get("retirementResolution", {}).get("removedPaths") == [] and
                frontend_active.get("builder", {}).get("state") ==
                "SANITIZED_CLOSURE_RECORDED" and
                frontend_active.get("builder", {}).get(
                    "rootWorktreeAndRegistrationAbsent") is True and
                frontend_active.get("originalControlPlane", {}).get("state") ==
                "SANITIZED_CLOSURE_RECORDED" and
                frontend_active.get("originalControlPlane", {}).get(
                    "worktreeAndRegistrationAbsent") is True and
                frontend_active.get("successorControlPlanesRepeated") is False and
                all(bool(SHA256.fullmatch(value or "")) for value in (
                    frontend_active.get("journalSha256"),
                    frontend_active.get("finalizeReceiptSha256"),
                    frontend_active.get("pm2DumpSha256"),
                    frontend_active.get("deployedMarkerSha256"),
                    frontend_active.get("retirementResolution", {}).get("receiptSha256"),
                    frontend_active.get("retirementResolution", {}).get(
                        "complementaryReceiptSha256"),
                    frontend_active.get("builder", {}).get("terminalLifecycleSha256"),
                    frontend_active.get("builder", {}).get("terminalReceiptSha256"),
                    frontend_active.get("builder", {}).get("journalSha256"),
                    frontend_active.get("originalControlPlane", {}).get(
                        "operationReceiptSha256"),
                    frontend_active.get("originalControlPlane", {}).get(
                        "terminalReceiptSha256"),
                )))
            d3_retention_pending_valid = (
                d3_builder.get("state") ==
                "PENDING_HISTORICAL_CAPACITY_AUTHORITY_CONTINUATION" and
                d3_builder.get("intentPublished") is False and
                d3_builder.get("effectAttempted") is False and
                d3_control.get("state") == "READY_INDEPENDENT_OF_BUILDER_CLOSURE" and
                SHA256.fullmatch(d3_control.get("requestSha256", "")) is not None)
            d3_retention_closed_valid = (
                d3_active.get("state") ==
                "DEPLOYED_3_OF_3_OPERATIONALLY_CLOSED_ADMINISTRATIVE_RETENTION_CLOSED_SAVECOUNT_1_LOCK_ABSENT_PRODUCTION_PRESERVED" and
                last_change.get("state") ==
                "DEPLOYED_3_OF_3_OPERATIONALLY_CLOSED_ADMINISTRATIVE_RETENTION_CLOSED_LOCK_ABSENT_SAVECOUNT_1" and
                d3_builder.get("state") == "SANITIZED_CLOSURE_RECORDED" and
                d3_builder.get("intentPublished") is True and
                d3_builder.get("authorizationConsumed") is True and
                d3_builder.get("effectAttempted") is True and
                d3_builder.get("completedCommands") == 2 and
                d3_builder.get("retiredBytes") == 3394949120 and
                d3_builder.get("retiredInodes") == 92208 and
                d3_builder.get("rootAbsent") is True and
                d3_builder.get("worktreeRegistrationAbsent") is True and
                d3_builder.get("locksFree") is True and
                d3_control.get("state") == "SANITIZED_CLOSURE_RECORDED" and
                d3_control.get("consumeRepeated") is False and
                all(bool(SHA256.fullmatch(value or "")) for value in (
                    d3_builder.get("intentSha256"),
                    d3_builder.get("authorizationSha256"),
                    d3_builder.get("lifecycleTerminalSha256"),
                    d3_builder.get("journalTerminalSha256"),
                    d3_builder.get("terminalReceiptSha256"),
                    d3_builder.get("authorityContinuationSha256"),
                    d3_builder.get("closureSuccessionV5Sha256"),
                    d3_builder.get("helperV5Sha256"),
                    d3_control.get("historicalPreparedRequestSha256"),
                    d3_control.get("lifecycleTerminalSha256"),
                    d3_control.get("operationReceiptSha256"),
                    d3_control.get("terminalReceiptSha256"),
                )))
            d3_active_valid = (
                state.get("currentSelectionAuthorityKey") ==
                "integralD3c32fe1Active20261210" and
                state.get("currentProductionSelection") == "D3C32FE1_3_OF_3" and
                last_change.get("productionSelection") == "D3C32FE1_3_OF_3" and
                last_change.get("releaseId") == d3_active.get("releaseId") and
                last_change.get("targetCommit") == d3_active.get("targetCommit") and
                last_change.get("journalSha256") == d3_active.get("journalSha256") and
                last_change.get("saveCount") == 1 and
                d3_active.get("saveCount") == 1 and
                d3_active.get("lockAbsent") is True and
                d3_active.get("productionPreserved") is True and
                (d3_retention_pending_valid or d3_retention_closed_valid) and
                all(bool(SHA256.fullmatch(value or "")) for value in (
                    d3_active.get("journalSha256"),
                    d3_builder.get("capacityPhysicalSha256"),
                    d3_builder.get("capacityCanonicalProjectionSha256"),
                    d3_builder.get("admissionReportSha256"),
                    d3_builder.get("lifecycleSha256"),
                    d3_builder.get("exportReceiptSha256"),
                    d3_builder.get("closureSuccessionV4Sha256"),
                    d3_control.get("physicalTreeSha256"),
                )))
            cb2_active = state.get(
                "cb2cb40eApiFrontendActiveFinalizeFailed20261211", {})
            cb2_transaction = cb2_active.get("transaction", {})
            cb2_components = cb2_active.get("components", {})
            cb2_failed_pre_save_valid = (
                state.get("currentSelectionAuthorityKey") ==
                "cb2cb40eApiFrontendActiveFinalizeFailed20261211" and
                state.get("currentProductionSelection") ==
                "CB2CB40E_API_FRONTEND_D3C32FE1_WORKER" and
                cb2_active.get("state") ==
                "API_FRONTEND_ACTIVE_WORKER_PRESERVED_FINALIZE_FAILED_PRE_SAVE_PRODUCTION_PRESERVED" and
                cb2_active.get("productionSelection") ==
                "CB2CB40E_API_FRONTEND_D3C32FE1_WORKER" and
                cb2_components.get("api") == cb2_active.get("releaseId") and
                cb2_components.get("frontend") == cb2_active.get("releaseId") and
                cb2_components.get("worker") ==
                d3_active.get("releaseId") and
                cb2_transaction.get("journalState") == "FAILED" and
                cb2_transaction.get("recoveryAction") == "finalize" and
                cb2_transaction.get("saveCount") == 0 and
                cb2_transaction.get("deployedMarkerCreated") is False and
                cb2_transaction.get("retirementReceiptPresent") is False and
                cb2_transaction.get("retirementCommandsExecuted") == 0 and
                cb2_transaction.get("retirementPathsRemoved") == 0 and
                cb2_transaction.get("failurePredicate") ==
                "external_handoff_runtime_cache_marker" and
                cb2_transaction.get("outerFailurePredicate") ==
                "external_retirement_verification" and
                cb2_transaction.get("lock", {}).get("state") == "BOUND" and
                cb2_active.get("productionPreserved") is True and
                last_change.get("state") ==
                "API_FRONTEND_ACTIVE_WORKER_PRESERVED_FINALIZE_FAILED_PRE_SAVE_SAVECOUNT_0_MARKER_ABSENT_RETIREMENT_NOT_STARTED" and
                last_change.get("productionSelection") ==
                cb2_active.get("productionSelection") and
                last_change.get("releaseId") == cb2_active.get("releaseId") and
                last_change.get("targetCommit") == cb2_active.get("targetCommit") and
                last_change.get("journalSha256") ==
                cb2_transaction.get("journalSha256") and
                last_change.get("saveCount") == 0 and
                all(bool(SHA256.fullmatch(value or "")) for value in (
                    cb2_transaction.get("journalSha256"),
                    cb2_transaction.get("priorRequestSha256"),
                    cb2_transaction.get("acceptanceSha256"),
                    cb2_transaction.get("consumedControlPlaneExecutionSha256"),
                    cb2_transaction.get("runtimeCacheAuthoritySha256"),
                    cb2_transaction.get("originalDriverSha256"),
                    cb2_transaction.get("originalRetirementToolSha256"),
                    cb2_transaction.get("retirementIntentSha256"),
                    cb2_transaction.get("retirementAuthorizationSha256"),
                    cb2_transaction.get("previousDumpSha256"),
                    cb2_transaction.get("lock", {}).get("sha256"),
                )))
            frontend_3e = state.get("frontendOnly3e1e46f9Active20261212", {})
            frontend_3e_transaction = frontend_3e.get("transaction", {})
            frontend_3e_builder = frontend_3e.get("builderRetention", {})
            frontend_3e_control = frontend_3e.get("controlPlaneClosure", {})
            frontend_3e_acceptance = frontend_3e.get("technicalAcceptance", {})
            cb2_completion = cb2_active.get("operationalCompletion", {})
            cb2_administrative = cb2_completion.get("administrativeRetirement", {})
            cb2_builder = cb2_active.get("builderRetention", {})
            cb2_controls = cb2_active.get("controlPlanes", {})
            frontend_3e_active_valid = (
                state.get("currentSelectionAuthorityKey") ==
                "frontendOnly3e1e46f9Active20261212" and
                state.get("currentProductionSelection") ==
                "FRONTEND_3E1E46F9_API_CB2CB40E_WORKER_D3C32FE1" and
                state.get("legacyActiveRecordPointerCompatibility") ==
                "PRESERVED_FOR_SCHEMA9_CONSUMERS_NOT_CURRENT_SELECTION_AUTHORITY" and
                frontend_3e.get("state") ==
                "FRONTEND_ACTIVE_OPERATIONALLY_CLOSED_BUILDER_AND_CONTROL_PLANE_CLOSED_PRODUCTION_PRESERVED" and
                frontend_3e.get("productionSelection") ==
                state.get("currentProductionSelection") and
                frontend_3e.get("components") == {
                    "api": cb2_active.get("releaseId"),
                    "frontend": frontend_3e.get("releaseId"),
                    "worker": d3_active.get("releaseId"),
                } and
                frontend_3e.get("packageSha256") ==
                "bcd8668f581e76b987ec88dbbbb28d818d396f390cfec13964537d8e861f60d1" and
                frontend_3e.get("frontendBuildId") == "8iVOTGZVpheJIbRzQCMl3" and
                frontend_3e.get("immediateReturns") == {
                    "api": d3_active.get("releaseId"),
                    "frontend": cb2_active.get("releaseId"),
                    "worker": "immutable-9b1b0fa7-external-20261205T213545Z",
                } and
                frontend_3e.get("durableRollbackAuthority") == "#444" and
                frontend_3e_acceptance.get("ownerAccepted") is True and
                frontend_3e_acceptance.get("craPrAuthenticatedSessionUsed") is False and
                frontend_3e_acceptance.get("craPrContractualAcceptance") is False and
                frontend_3e_transaction.get("journalState") ==
                "DEPLOYED_RETENTION_INCOMPLETE_HISTORICAL_LITERAL" and
                frontend_3e_transaction.get("saveCount") == 1 and
                frontend_3e_transaction.get("dumpAuthenticated") is True and
                frontend_3e_transaction.get("markerAuthenticated") is True and
                frontend_3e_transaction.get("lockAbsent") is True and
                frontend_3e_builder.get("state") == "SANITIZED_CLOSURE_RECORDED" and
                frontend_3e_builder.get("retiredBytes") == 2515587072 and
                frontend_3e_builder.get("retiredInodes") == 75849 and
                frontend_3e_control.get("state") == "SANITIZED_CLOSURE_RECORDED" and
                frontend_3e_control.get("controls") == 19 and
                frontend_3e_control.get("controlAbsent") is True and
                frontend_3e_control.get("worktreeRegistrationAbsent") is True and
                frontend_3e_control.get("controlsCustodied") is True and
                frontend_3e_control.get("cb2ControlPlanePreserved") ==
                "/opt/re7online/deploy-control/4aeeaf665823" and
                frontend_3e.get("cb2HistoricalAdministrativeRetirementDebtOpen") is True and
                cb2_completion.get("pullRequest") == 502 and
                bool(re.fullmatch(r"[0-9a-f]{40}", cb2_completion.get("mergeCommit", ""))) and
                cb2_completion.get("successorRequestOrdinal") == 2 and
                cb2_completion.get("journalState") ==
                "DEPLOYED_RETENTION_INCOMPLETE_HISTORICAL_LITERAL" and
                cb2_completion.get("saveCount") == 1 and
                cb2_completion.get("lockReleasedByFinalization") is True and
                cb2_administrative.get("state") == "PENDING_AFTER_PRE_EFFECT_DENIAL" and
                cb2_administrative.get("receiptPresent") is False and
                cb2_administrative.get("commandsExecuted") == 0 and
                cb2_administrative.get("pathsRemoved") == 0 and
                cb2_administrative.get("privateDataOverlayPreserved") is True and
                cb2_builder.get("state") == "SANITIZED_CLOSURE_RECORDED" and
                cb2_builder.get("retiredBytes") == 2515623936 and
                cb2_builder.get("retiredInodes") == 75852 and
                cb2_controls.get("protectedHistorical") ==
                "/opt/re7online/deploy-control/4aeeaf665823" and
                cb2_controls.get("successor3e1e46f9d9be") ==
                "SANITIZED_CLOSURE_RECORDED_DEPENDENCIES_CUSTODIED" and
                frontend_3e.get("productionPreserved") is True and
                cb2_active.get("historicalSnapshot") is True and
                cb2_active.get("supersededBy") ==
                "frontendOnly3e1e46f9Active20261212" and
                last_change.get("state") ==
                "FRONTEND_ACTIVE_OPERATIONALLY_CLOSED_BUILDER_AND_CONTROL_PLANE_CLOSED" and
                last_change.get("productionSelection") ==
                frontend_3e.get("productionSelection") and
                last_change.get("releaseId") == frontend_3e.get("releaseId") and
                last_change.get("targetCommit") == frontend_3e.get("targetCommit") and
                last_change.get("journalSha256") ==
                frontend_3e_transaction.get("journalSha256") and
                last_change.get("saveCount") == 1 and
                bool(re.fullmatch(r"[0-9a-f]{40}", frontend_3e.get("targetCommit", ""))) and
                bool(re.fullmatch(r"[0-9a-f]{40}", frontend_3e.get("tree", ""))) and
                all(bool(SHA256.fullmatch(value or "")) for value in (
                    frontend_3e_transaction.get("journalSha256"),
                    frontend_3e_transaction.get("finalizeReceiptSha256"),
                    frontend_3e_transaction.get("retirementReceiptSha256"),
                    frontend_3e_transaction.get("dumpSha256"),
                    frontend_3e_transaction.get("markerSha256"),
                    frontend_3e_acceptance.get("technicalAcceptanceSha256"),
                    frontend_3e_acceptance.get("permanentAcceptanceV2Sha256"),
                    frontend_3e_acceptance.get("permanentEvidence14Of14Sha256"),
                    frontend_3e_builder.get("terminalReceiptSha256"),
                    frontend_3e_builder.get("journalTerminalSha256"),
                    frontend_3e_builder.get("lifecycleTerminalSha256"),
                    frontend_3e_control.get("requestSha256"),
                    frontend_3e_control.get("physicalTreeSha256"),
                    frontend_3e_control.get("operationReceiptSha256"),
                    frontend_3e_control.get("terminalReceiptSha256"),
                    frontend_3e_control.get("lifecycleTerminalSha256"),
                    frontend_3e_control.get("driverAuthoritySha256"),
                    cb2_completion.get("successorRequestSha256"),
                    cb2_completion.get("journalSha256"),
                    cb2_completion.get("dumpSha256"),
                    cb2_completion.get("markerSha256"),
                    cb2_builder.get("terminalReceiptSha256"),
                    cb2_builder.get("journalTerminalSha256"),
                    cb2_builder.get("lifecycleTerminalSha256"),
                )))
            frontend_80e = state.get("frontendOnly80e058beActive20261213", {})
            frontend_80e_transaction = frontend_80e.get("transaction", {})
            frontend_80e_acceptance = frontend_80e.get("technicalAcceptance", {})
            frontend_80e_closures = frontend_80e.get("administrativeClosures", {})
            frontend_80e_historical_valid = (
                frontend_80e.get("historicalSnapshot") is True and
                frontend_80e.get("supersededBy") ==
                "integral4e565c5bActive20261215" and
                frontend_80e.get("productionSelection") ==
                "FRONTEND_80E058BE_API_CB2CB40E_WORKER_D3C32FE1" and
                frontend_80e.get("components") == {
                    "api": cb2_active.get("releaseId"),
                    "frontend": frontend_80e.get("releaseId"),
                    "worker": d3_active.get("releaseId"),
                } and
                frontend_80e.get("packageSha256") ==
                "8aeb9bc4d38259fd2bfef0df716b983355ec9df7a98a0e616384d5bb97655e4e" and
                frontend_80e.get("frontendBuildId") == "YoSfhvPQVS47mhhsLoOX3" and
                frontend_80e.get("immediateReturns", {}).get("frontend") ==
                frontend_3e.get("releaseId") and
                frontend_3e.get("historicalSnapshot") is True and
                frontend_3e.get("supersededBy") ==
                "frontendOnly80e058beActive20261213" and
                frontend_80e_acceptance.get("ownerAccepted") is True and
                frontend_80e_acceptance.get("requirementsPassed") == "17/17" and
                frontend_80e_acceptance.get("inboxPermanentRequirementsPassed") == "14/14" and
                frontend_80e_acceptance.get("craPrContractualAcceptance") is False and
                frontend_80e_transaction.get("journalState") ==
                "DEPLOYED_RETENTION_INCOMPLETE_HISTORICAL_LITERAL" and
                frontend_80e_transaction.get("saveCount") == 1 and
                frontend_80e_transaction.get("restartCountDuringFinalize") == 0 and
                frontend_80e_transaction.get("retirementCommandsAttempted") == 0 and
                frontend_80e_transaction.get("retirementCommandsCompleted") == 0 and
                frontend_80e_transaction.get("retirementPathsRemoved") == 0 and
                frontend_80e_transaction.get("lockAbsent") is True and
                frontend_80e_closures.get("successfulBuilder", {}).get("state") ==
                "SANITIZED_CLOSURE_RECORDED" and
                frontend_80e_closures.get("successfulBuilder", {}).get("completedCommands") == 2 and
                frontend_80e_closures.get("successfulBuilder", {}).get("rootAbsent") is True and
                frontend_80e_closures.get("failedPredecessorBuilder", {}).get("state") ==
                "OPEN_RETENTION_DEBT_MISSING_FAILURE_EVIDENCE_SOURCE" and
                frontend_80e_closures.get("failedPredecessorBuilder", {}).get("failureEvidencePresent") is False and
                frontend_80e_closures.get("functionalControlPlane", {}).get("state") ==
                "SANITIZED_CLOSURE_RECORDED" and
                frontend_80e_closures.get("functionalControlPlane", {}).get("custodiedControls") == 19 and
                frontend_80e_closures.get("closuresExecutedByThisRecord") is True and
                frontend_80e.get("productionPreserved") is True and
                bool(re.fullmatch(r"[0-9a-f]{40}", frontend_80e.get("targetCommit", ""))) and
                bool(re.fullmatch(r"[0-9a-f]{40}", frontend_80e.get("tree", ""))) and
                all(bool(SHA256.fullmatch(value or "")) for value in (
                    frontend_80e_transaction.get("journalSha256"),
                    frontend_80e_transaction.get("finalizeReceiptSha256"),
                    frontend_80e_transaction.get("retirementReceiptSha256"),
                    frontend_80e_transaction.get("dumpSha256"),
                    frontend_80e_transaction.get("markerSha256"),
                    frontend_80e_acceptance.get("technicalAcceptanceSha256"),
                    frontend_80e_acceptance.get("permanentAcceptanceSha256"),
                    frontend_80e_closures.get("successfulBuilder", {}).get("terminalReceiptSha256"),
                    frontend_80e_closures.get("successfulBuilder", {}).get("journalSha256"),
                    frontend_80e_closures.get("successfulBuilder", {}).get("lifecycleSha256"),
                    frontend_80e_closures.get("failedPredecessorBuilder", {}).get("administrativeLifecycleSha256"),
                    frontend_80e_closures.get("functionalControlPlane", {}).get("operationReceiptSha256"),
                    frontend_80e_closures.get("functionalControlPlane", {}).get("terminalReceiptSha256"),
                    frontend_80e_closures.get("functionalControlPlane", {}).get("lifecycleSha256"),
                )))
            integral_4e = state.get("integral4e565c5bActive20261215", {})
            integral_4e_acceptance = integral_4e.get("acceptance", {})
            integral_4e_transaction = integral_4e.get("transaction", {})
            integral_4e_lock = integral_4e_transaction.get("lock", {})
            integral_4e_runtime = integral_4e.get("observedRuntime", {})
            integral_4e_succession = integral_4e.get("finalizeV2Succession", {})
            integral_4e_closures = integral_4e.get("administrativeClosures", {})
            integral_4e_builder = integral_4e_closures.get("builder", {})
            integral_4e_successor = integral_4e_closures.get("successorControlPlane", {})
            integral_4e_pending_valid = (
                integral_4e_transaction.get("journalState") == "AWAITING_ACCEPTANCE" and
                integral_4e_transaction.get("saveCount") == 0 and
                integral_4e_transaction.get("markerPresent") is False and
                integral_4e_transaction.get("finalizeExecuted") is False and
                integral_4e_lock.get("state") == "BOUND" and
                integral_4e_lock.get("mode") == "0600" and
                integral_4e_succession.get("cacheAuthorityPublished") is False and
                integral_4e_succession.get("continuationControlPlaneMaterialized") is False and
                integral_4e_succession.get("continuationControlPlaneSha256") is None and
                last_change.get("state") ==
                "ACTIVE_ACCEPTED_FINALIZE_V2_PENDING_LOCK_BOUND_SAVECOUNT_0_MARKER_ABSENT" and
                last_change.get("saveCount") == 0 and
                last_change.get("markerPresent") is False and
                last_change.get("lockState") == "BOUND" and
                bool(SHA256.fullmatch(integral_4e_lock.get("sha256", ""))))
            integral_4e_terminal_valid = (
                integral_4e_transaction.get("journalState") ==
                "DEPLOYED_RETENTION_INCOMPLETE" and
                integral_4e_transaction.get("saveCount") == 1 and
                integral_4e_transaction.get("markerPresent") is True and
                integral_4e_transaction.get("finalizeExecuted") is True and
                integral_4e_transaction.get("retirement") == {
                    "state": "ZERO_ACTION_COMPLETE",
                    "receiptSha256":
                    "3c668e4b6c03a95383d9fb4a697aea27803c9c7183b0917435196c308b53fc03",
                    "commandsAttempted": 0,
                    "commandsCompleted": 0,
                    "pathsRemoved": 0,
                } and
                integral_4e_lock == {"state": "ABSENT"} and
                integral_4e_succession.get("state") ==
                "FINALIZE_V2_COMPLETE_SUCCESSOR_SANITIZED_CLOSURE_RECORDED" and
                integral_4e_succession.get("cacheAuthorityPublished") is True and
                integral_4e_succession.get("continuationControlPlaneMaterialized") is True and
                integral_4e_succession.get("continuationControlPlaneSha256") ==
                "cb51092d5bb3c6e6d908af73c2563ac8b01b1e28" and
                integral_4e_succession.get("saveMarkerRetirementAndClosureCompleted") is True and
                integral_4e_builder.get("state") == "SANITIZED_CLOSURE_RECORDED" and
                integral_4e_builder.get("completedCommands") == 2 and
                integral_4e_builder.get("rootAbsent") is True and
                integral_4e_builder.get("worktreeRegistrationAbsent") is True and
                integral_4e_builder.get("exportedCustodyPreserved") is True and
                integral_4e_successor.get("state") == "SANITIZED_CLOSURE_RECORDED" and
                integral_4e_successor.get("custodiedControls") == 5 and
                integral_4e_successor.get("checkoutAbsent") is True and
                integral_4e_successor.get("worktreeRegistrationAbsent") is True and
                all(bool(SHA256.fullmatch(value or "")) for value in (
                    integral_4e_transaction.get("journalSha256"),
                    integral_4e_transaction.get("dumpSha256"),
                    integral_4e_transaction.get("markerSha256"),
                    integral_4e_transaction.get("retirement", {}).get("receiptSha256"),
                    integral_4e_succession.get("cacheAuthoritySha256"),
                    integral_4e_succession.get("finalizeRequestV2Sha256"),
                    integral_4e_builder.get("terminalReceiptSha256"),
                    integral_4e_builder.get("journalSha256"),
                    integral_4e_builder.get("lifecycleSha256"),
                    integral_4e_successor.get("consumeRequestSha256"),
                    integral_4e_successor.get("operationReceiptSha256"),
                    integral_4e_successor.get("terminalReceiptSha256"),
                    integral_4e_successor.get("lifecycleSha256"),
                )))
            integral_4e_historical_valid = (
                frontend_80e_historical_valid and
                integral_4e.get("historicalSnapshot") is True and
                integral_4e.get("supersededBy") ==
                "partialB6b1935eActive20261217" and
                integral_4e.get("productionSelection") == "4E565C5B_3_OF_3" and
                integral_4e.get("releaseId") ==
                "immutable-4e565c5b-external-20261215T112500Z" and
                integral_4e.get("targetCommit") ==
                "4e565c5b68eb0ffa917bdd9bee6261e6fcfa683b" and
                integral_4e.get("tree") ==
                "5ed01d35754cf9ffba72dd1d314f7635f8f92829" and
                set(integral_4e.get("components", {}).values()) ==
                {integral_4e.get("releaseId")} and
                integral_4e.get("immediateReturns") == {
                    "api": cb2_active.get("releaseId"),
                    "frontend": frontend_80e.get("releaseId"),
                    "worker": d3_active.get("releaseId"),
                } and
                integral_4e_acceptance.get("schemaVersion") == 2 and
                integral_4e_acceptance.get("state") == "PASS" and
                integral_4e_acceptance.get("inboxPermanentRequirementsPassed") == "14/14" and
                integral_4e_runtime.get("health") == "PASS" and
                integral_4e_runtime.get("database") == "ok" and
                integral_4e_runtime.get("readiness") == "3/3" and
                integral_4e_runtime.get("webSessionsLastObservation", {}).get("demo") == {
                    "desiredState": "DISCONNECTED",
                    "observedState": "DISCONNECTED",
                } and
                integral_4e_succession.get("nextImageCacheV1Eligible") is True and
                (integral_4e_pending_valid or integral_4e_terminal_valid) and
                integral_4e.get("productionPreserved") is True and
                all(bool(SHA256.fullmatch(value or "")) for value in (
                    integral_4e_acceptance.get("authoritySha256"),
                    integral_4e_transaction.get("journalSha256"),
                    integral_4e_succession.get("originalConsumedControlPlaneExecutionSha256"),
                    integral_4e_succession.get("originalConsumedDriverSha256"),
                    integral_4e_succession.get("wrapperSha256"),
                    integral_4e_succession.get("requestMaterializerSha256"),
                )))
            partial_b6 = state.get("partialB6b1935eActive20261217", {})
            partial_b6_acceptance = partial_b6.get("acceptance", {})
            partial_b6_transaction = partial_b6.get("transaction", {})
            partial_b6_retirement = partial_b6_transaction.get("retirement", {})
            partial_b6_closures = partial_b6.get("administrativeClosures", {})
            partial_b6_active_valid = (
                integral_4e_historical_valid and
                partial_b6.get("historicalSnapshot") is True and
                partial_b6.get("supersededBy") ==
                "apiOnly23df6798Active20261221" and
                partial_b6.get("productionSelection") ==
                "API_B6B1935E_FRONTEND_4E565C5B_WORKER_B6B1935E" and
                partial_b6.get("releaseId") ==
                "immutable-b6b1935e-external-20261217T134417Z" and
                partial_b6.get("targetCommit") ==
                "b6b1935ec01be86ebc6f3834317821641478f4ae" and
                partial_b6.get("tree") ==
                "557568c5c170f6e34ff46769f69340ad994a2a86" and
                partial_b6.get("promotionComponents") == ["api", "worker"] and
                partial_b6.get("physicalPackageComponents") ==
                ["api", "frontend", "worker"] and
                partial_b6.get("components") == {
                    "api": partial_b6.get("releaseId"),
                    "frontend": integral_4e.get("releaseId"),
                    "worker": partial_b6.get("releaseId"),
                } and
                partial_b6.get("predecessorReleases") == {
                    "api": "immutable-ca636cc1-external-20261216T010236Z",
                    "frontend": integral_4e.get("releaseId"),
                    "worker": "immutable-ca636cc1-external-20261216T010236Z",
                } and
                partial_b6.get("immediateRollbackReleases") == {
                    "api": "immutable-ca636cc1-external-20261216T010236Z",
                    "frontend": frontend_80e.get("releaseId"),
                    "worker": "immutable-ca636cc1-external-20261216T010236Z",
                } and
                partial_b6_acceptance.get("schemaVersion") == 2 and
                partial_b6_acceptance.get("state") == "PASS" and
                partial_b6_acceptance.get("inboxPermanentRequirementsPassed") == "14/14" and
                partial_b6_transaction.get("journalStateLiteral") ==
                "DEPLOYED_RETENTION_INCOMPLETE" and
                partial_b6_transaction.get("saveCount") == 1 and
                partial_b6_transaction.get("lock") == {"state": "ABSENT"} and
                partial_b6_retirement.get("state") == "ZERO_ACTION_COMPLETE" and
                partial_b6_retirement.get("pathsRemoved") == 0 and
                partial_b6_closures.get("builder", {}).get("state") ==
                "SANITIZED_CLOSURE_RECORDED" and
                partial_b6_closures.get("originalControlPlane", {}).get("state") ==
                "SANITIZED_CLOSURE_RECORDED" and
                partial_b6_closures.get("wrapperControlPlane", {}).get("state") ==
                "SANITIZED_CLOSURE_RECORDED" and
                partial_b6.get("productionPreserved") is True and
                all(bool(SHA256.fullmatch(value or "")) for value in (
                    partial_b6.get("releaseGraphSha256"),
                    partial_b6.get("runtimeManifestSchema6Sha256"),
                    partial_b6_acceptance.get("authoritySha256"),
                    partial_b6_transaction.get("journalSha256"),
                    partial_b6_transaction.get("dumpSha256"),
                    partial_b6_transaction.get("markerSha256"),
                    partial_b6_retirement.get("receiptSha256"),
                    partial_b6_closures.get("builder", {}).get("terminalReceiptSha256"),
                    partial_b6_closures.get("originalControlPlane", {}).get("terminalReceiptSha256"),
                    partial_b6_closures.get("wrapperControlPlane", {}).get("terminalReceiptSha256"),
                )))
            api_23df = state.get("apiOnly23df6798Active20261221", {})
            api_23df_acceptance = api_23df.get("acceptance", {})
            api_23df_transaction = api_23df.get("transaction", {})
            api_23df_retirement = api_23df_transaction.get("retirement", {})
            api_23df_closures = api_23df.get("administrativeClosures", {})
            api_23df_active_valid = (
                partial_b6_active_valid and
                api_23df.get("historicalSnapshot") is True and
                api_23df.get("supersededBy") ==
                "apiOnly12a12fa1Active20261223" and
                api_23df.get("productionSelection") ==
                "API_23DF6798_FRONTEND_4E565C5B_WORKER_B6B1935E" and
                api_23df.get("releaseId") ==
                "immutable-23df6798-external-20261220T113341Z" and
                api_23df.get("targetCommit") ==
                "23df67987e6ee2e71439e5b1294b9737c52abee5" and
                api_23df.get("tree") ==
                "c20acf19698e41052cf433c18a161d8ed7c87ecd" and
                api_23df.get("promotionComponents") == ["api"] and
                api_23df.get("physicalPackageComponents") == ["api", "frontend"] and
                api_23df.get("components") == {
                    "api": api_23df.get("releaseId"),
                    "frontend": integral_4e.get("releaseId"),
                    "worker": partial_b6.get("releaseId"),
                } and
                set(api_23df.get("activeReleases", [])) == {
                    api_23df.get("releaseId"),
                    integral_4e.get("releaseId"),
                    partial_b6.get("releaseId"),
                } and
                api_23df.get("immediateRollbackReleases") == {
                    "api": partial_b6.get("releaseId"),
                    "frontend": frontend_80e.get("releaseId"),
                } and
                api_23df.get("promotionImmediateRollbackProjection") == {
                    "api": partial_b6.get("releaseId"),
                } and
                api_23df.get("preservedComponentReturnAuthorities") == {
                    "frontend": {
                        "source": "TERMINAL_RELEASE_GRAPH_LITERAL",
                        "releaseId": frontend_80e.get("releaseId"),
                    },
                    "worker": {
                        "source": "partialB6b1935eActive20261217.immediateRollbackReleases.worker",
                        "releaseId": partial_b6.get("immediateRollbackReleases", {}).get("worker"),
                    },
                } and
                api_23df_acceptance.get("schemaVersion") == 2 and
                api_23df_acceptance.get("state") == "PASS" and
                api_23df_acceptance.get("inboxPermanentRequirementsPassed") == "14/14" and
                api_23df_transaction.get("journalStateLiteral") ==
                "DEPLOYED_RETENTION_INCOMPLETE" and
                api_23df_transaction.get("journalRewrittenByAdministrativeClosure") is False and
                api_23df_transaction.get("saveCount") == 1 and
                api_23df_transaction.get("lock") == {"state": "ABSENT"} and
                api_23df_retirement.get("state") == "ZERO_ACTION_COMPLETE" and
                api_23df_retirement.get("pathsRemoved") == 0 and
                api_23df_closures.get("builder", {}).get("state") ==
                "SANITIZED_CLOSURE_RECORDED" and
                api_23df_closures.get("wrapperControlPlane", {}).get("state") ==
                "SANITIZED_CLOSURE_RECORDED_TERMINAL_SUCCESS" and
                api_23df.get("humanValidation", {}).get("adminAllAndClosedVisibility") ==
                "PASS" and
                api_23df.get("humanValidation", {}).get("fullHistoryOpen") ==
                "NOT_REPORTED" and
                api_23df.get("productionPreserved") is True and
                all(bool(SHA256.fullmatch(value or "")) for value in (
                    api_23df.get("packageSha256"),
                    api_23df.get("releaseGraphSha256"),
                    api_23df_acceptance.get("authoritySha256"),
                    api_23df_transaction.get("journalSha256"),
                    api_23df_transaction.get("dumpSha256"),
                    api_23df_transaction.get("markerSha256"),
                    api_23df_retirement.get("receiptSha256"),
                    api_23df_closures.get("builder", {}).get("terminalReceiptSha256"),
                    api_23df_closures.get("wrapperControlPlane", {}).get("terminalReceiptSha256"),
                )))
            api_12a = state.get("apiOnly12a12fa1Active20261223", {})
            api_12a_acceptance = api_12a.get("acceptance", {})
            api_12a_transaction = api_12a.get("transaction", {})
            api_12a_retirement = api_12a_transaction.get("retirement", {})
            api_12a_closures = api_12a.get("administrativeClosures", {})
            reports_key = "apiFrontend55554cccActive20261231"
            reports_selected = state.get("currentSelectionAuthorityKey") == reports_key
            last_441_change = (last_change.get("previousOperationalStatePreserved", {})
                               if reports_selected else last_change)
            last_12a_change = last_441_change.get("previousOperationalStatePreserved", {})
            api_12a_historical_valid = (
                api_23df_active_valid and
                api_12a.get("historicalSnapshot") is True and
                api_12a.get("supersededBy") == "integral44144d3eActive20261227" and
                api_12a.get("productionSelection") ==
                "API_12A12FA1_FRONTEND_4E565C5B_WORKER_B6B1935E" and
                api_12a.get("releaseId") ==
                "immutable-12a12fa1-external-20261222T211747Z" and
                api_12a.get("targetCommit") ==
                "12a12fa1b004934d8117b95bde41287faf1e028e" and
                api_12a.get("tree") == "cbcaa8be83de317adc99f0c4b155344ba2179da8" and
                api_12a.get("promotionComponents") == ["api"] and
                api_12a.get("physicalPackageComponents") == ["api", "frontend"] and
                api_12a.get("components") == {
                    "api": api_12a.get("releaseId"),
                    "frontend": integral_4e.get("releaseId"),
                    "worker": partial_b6.get("releaseId"),
                } and
                set(api_12a.get("activeReleases", [])) == {
                    api_12a.get("releaseId"), integral_4e.get("releaseId"),
                    partial_b6.get("releaseId"),
                } and
                api_12a.get("immediateRollbackReleases") == {
                    "api": api_23df.get("releaseId"),
                    "frontend": frontend_80e.get("releaseId"),
                } and
                api_12a.get("promotionImmediateRollbackProjection") == {
                    "api": api_23df.get("releaseId"),
                } and
                api_12a.get("preservedComponentReturnAuthorities") == {
                    "frontend": {
                        "source": "TERMINAL_RELEASE_GRAPH_LITERAL",
                        "releaseId": frontend_80e.get("releaseId"),
                    },
                    "worker": {
                        "source": "partialB6b1935eActive20261217.immediateRollbackReleases.worker",
                        "releaseId": partial_b6.get("immediateRollbackReleases", {}).get("worker"),
                    },
                } and
                api_12a_acceptance.get("schemaVersion") == 2 and
                api_12a_acceptance.get("state") == "PASS" and
                api_12a_acceptance.get("inboxPermanentRequirementsPassed") == "14/14" and
                api_12a_transaction.get("journalStateLiteral") ==
                "DEPLOYED_RETENTION_INCOMPLETE" and
                api_12a_transaction.get("journalRewrittenByAdministrativeClosure") is False and
                api_12a_transaction.get("saveCount") == 1 and
                api_12a_transaction.get("lock") == {"state": "ABSENT"} and
                api_12a_retirement.get("state") == "ZERO_ACTION_COMPLETE" and
                api_12a_retirement.get("pathsRemoved") == 0 and
                api_12a_closures.get("builder", {}).get("state") ==
                "SANITIZED_CLOSURE_RECORDED" and
                api_12a_closures.get("builder", {}).get("commands") == "2/2" and
                api_12a_closures.get("builder", {}).get("rootAbsent") is True and
                api_12a_closures.get("wrapperControlPlane", {}).get("state") ==
                "SANITIZED_CLOSURE_RECORDED_TERMINAL_SUCCESS" and
                api_12a_closures.get("wrapperControlPlane", {}).get("custodiedControls") == 5 and
                api_12a.get("functionalValidation", {}).get("technicalEvidence") == "PASS" and
                api_12a.get("functionalValidation", {}).get(
                    "naturalProspectiveProductionObservation") == "NOT_OBSERVED" and
                api_12a.get("productionPreserved") is True and
                last_12a_change.get("state") ==
                "ACTIVE_ACCEPTED_FINALIZED_RETIREMENT_ZERO_ACTION_ADMINISTRATIVE_CLOSURES_RECORDED" and
                last_12a_change.get("productionSelection") == api_12a.get("productionSelection") and
                last_12a_change.get("releaseId") == api_12a.get("releaseId") and
                last_12a_change.get("targetCommit") == api_12a.get("targetCommit") and
                last_12a_change.get("journalSha256") == api_12a_transaction.get("journalSha256") and
                last_12a_change.get("saveCount") == 1 and
                last_12a_change.get("markerPresent") is True and
                last_12a_change.get("lockState") == "ABSENT" and
                all(bool(SHA256.fullmatch(value or "")) for value in (
                    api_12a.get("packageSha256"), api_12a.get("releaseGraphSha256"),
                    api_12a_acceptance.get("authoritySha256"),
                    api_12a_transaction.get("journalSha256"),
                    api_12a_transaction.get("dumpSha256"),
                    api_12a_transaction.get("markerSha256"),
                    api_12a_retirement.get("receiptSha256"),
                    api_12a_closures.get("builder", {}).get("terminalReceiptSha256"),
                    api_12a_closures.get("builder", {}).get("v5RecoveredReceiptSha256"),
                    api_12a_closures.get("wrapperControlPlane", {}).get("terminalReceiptSha256"),
                )))
            integral_441 = state.get("integral44144d3eActive20261227", {})
            txn_441 = integral_441.get("transaction", {})
            acceptance_441 = integral_441.get("acceptance", {})
            prefinalize_441 = integral_441.get("preFinalizeSnapshot", {}).get("transaction", {})
            retirement_441 = txn_441.get("retirement", {})
            closure_441 = integral_441.get("administrativeClosures", {})
            builder_441 = closure_441.get("builder", {})
            successors_441 = closure_441.get("successorControlPlanes", {})
            integral_441_terminal_valid = (
                api_12a_historical_valid and
                (state.get("currentSelectionAuthorityKey") == "integral44144d3eActive20261227" or
                 (reports_selected and integral_441.get("historicalSnapshot") is True and
                  integral_441.get("supersededBy") == reports_key)) and
                (reports_selected or state.get("currentProductionSelection") == "44144D3E_3_OF_3") and
                integral_441.get("productionSelection") == last_441_change.get("productionSelection") ==
                "44144D3E_3_OF_3" and
                integral_441.get("releaseId") == last_441_change.get("releaseId") ==
                "immutable-44144d3e-external-20261227T213105Z" and
                integral_441.get("targetCommit") == last_441_change.get("targetCommit") ==
                "44144d3ee7da3b2997df72ceb3de2d76df0e4249" and
                integral_441.get("controlPlane") == "66beab7f994e3546c0da4a340f1e022deba0cb7b" and
                integral_441.get("components") == dict.fromkeys(
                    ("api", "frontend", "worker"), integral_441["releaseId"]) and
                integral_441.get("transactionPredecessors") == api_12a.get("components") and
                integral_441.get("productionPreserved") is True and
                last_441_change.get("state") == integral_441.get("state") ==
                "ACTIVE_ACCEPTED_FINALIZED_RETIREMENT_ZERO_ACTION_ADMINISTRATIVE_CLOSURES_RECORDED" and
                prefinalize_441.get("journalStateLiteral") == "AWAITING_ACCEPTANCE" and
                prefinalize_441.get("journalSha256") ==
                "f69d442f0e12d37c3ece967bdd17cc2e37b57eb8d1470c8c75149b0404db9ce1" and
                prefinalize_441.get("saveCount") == 0 and
                txn_441.get("journalStateLiteral") == "DEPLOYED_RETENTION_INCOMPLETE" and
                txn_441.get("journalSha256") == last_441_change.get("journalSha256") ==
                "2283309b68b5857a2408eb63d3fa7409593074cb14022469a0c7153536a83f37" and
                txn_441.get("productiveJournalRewritten") is False and
                txn_441.get("saveCount") == last_441_change.get("saveCount") == 1 and
                txn_441.get("markerPresent") is last_441_change.get("markerPresent") is True and
                txn_441.get("markerSha256") == last_441_change.get("markerSha256") and
                txn_441.get("dumpSha256") == last_441_change.get("dumpSha256") and
                txn_441.get("finalizeExecuted") is True and
                txn_441.get("lock", {}).get("state") == last_441_change.get("lockState") == "ABSENT" and
                integral_441.get("immediateRollbackReleases") == api_12a.get("components") and
                retirement_441.get("state") == "POST_TERMINAL_RETIREMENT_RESOLVED" and
                retirement_441.get("receiptStateLiteral") == "DEPLOYED_RETENTION_INCOMPLETE" and
                retirement_441.get("executed") is True and
                retirement_441.get("commands") == retirement_441.get("removedPaths") == [] and
                retirement_441.get("attemptedCommands") == retirement_441.get("completedCommands") == 0 and
                retirement_441.get("complementaryResolutionLockReleased") is True and
                retirement_441.get("resolutionReceiptSha256") ==
                last_441_change.get("retirementResolutionReceiptSha256") and
                closure_441.get("originalControlPlane") == "SANITIZED_CLOSURE_RECORDED" and
                closure_441.get("normalizedControls") == 3 and
                closure_441.get("privateCustodiesPreserved") is True and
                builder_441.get("state") == "SANITIZED_CLOSURE_RECORDED" and
                builder_441.get("completedCommands") == 2 and
                all(builder_441.get(key) is True for key in (
                    "rootAndWorktreeRegistrationAbsent", "locksFree", "exportedCustodyPreserved")) and
                set(successors_441) == {"finalizeSuccessor", "retirementSuccessor"} and
                all(successors_441.get(key, {}).get("state") == "SANITIZED_CLOSURE_RECORDED" and
                    successors_441[key].get("worktreeAndRegistrationAbsent") is True and
                    successors_441[key].get("custodiedControls") == count
                    for key, count in (("finalizeSuccessor", 5), ("retirementSuccessor", 8))) and
                all(SHA256.fullmatch(value or "") for value in (
                    txn_441.get("markerSha256"), txn_441.get("dumpSha256"),
                    integral_441.get("releaseGraphSha256"), retirement_441.get("receiptSha256"),
                    retirement_441.get("resolutionReceiptSha256"),
                    closure_441.get("successorControlPlaneManifestSha256"),
                    builder_441.get("terminalReceiptSha256"), builder_441.get("lifecycleSha256"),
                    *(item.get(field) for item in successors_441.values() for field in (
                        "requestSha256", "operationReceiptSha256", "terminalReceiptSha256", "lifecycleSha256")),
                )) and
                acceptance_441.get("schemaVersion") == 2 and acceptance_441.get("state") == "PASS" and
                acceptance_441.get("inboxPermanentRequirementsPassed") == "14/14" and
                acceptance_441.get("humanAcceptance") == "NOT_PERFORMED" and
                integral_441.get("finalizeV2Succession", {}).get("finalizeRequestPublished") is True)
            reports_active = state.get(reports_key, {})
            reports_txn = reports_active.get("transaction", {})
            reports_closures = reports_active.get("administrativeClosures", {})
            reports_builder = reports_closures.get("builder", {})
            reports_wrapper = reports_closures.get("wrapperControlPlane", {})
            reports_components = reports_active.get("components", {})
            reports_terminal_valid = (
                reports_selected and integral_441_terminal_valid and
                state.get("currentProductionSelection") == reports_active.get("productionSelection") ==
                last_change.get("productionSelection") == "API_FRONTEND_55554CCC_WORKER_44144D3E" and
                reports_active.get("state") == last_change.get("state") ==
                "ACTIVE_ACCEPTED_FINALIZED_RETIREMENT_ZERO_ACTION_ADMINISTRATIVE_CLOSURES_RECORDED" and
                reports_active.get("releaseId") == last_change.get("releaseId") ==
                reports_components.get("api") == reports_components.get("frontend") ==
                "immutable-55554ccc-external-20261231T133212Z" and
                reports_components.get("worker") == integral_441.get("releaseId") and
                reports_active.get("targetCommit") == last_change.get("targetCommit") ==
                reports_active.get("controlPlane") == "55554cccc69739aecbd8f523b8cadb11761297b7" and
                reports_active.get("promotion") == ["api", "frontend"] and
                reports_active.get("migration") is False and
                reports_active.get("productionPreserved") is True and
                reports_active.get("immediateRollbackReleases") ==
                dict.fromkeys(("api", "frontend"), reports_components["worker"]) and
                reports_txn.get("journalStateLiteral") == "DEPLOYED_RETENTION_INCOMPLETE" and
                reports_txn.get("productiveJournalRewritten") is False and
                reports_txn.get("journalSha256") == last_change.get("journalSha256") and
                reports_txn.get("dumpSha256") == last_change.get("dumpSha256") and
                reports_txn.get("markerSha256") == last_change.get("markerSha256") and
                reports_txn.get("saveCount") == last_change.get("saveCount") == 1 and
                reports_txn.get("markerPresent") is last_change.get("markerPresent") is True and
                reports_txn.get("lockState") == last_change.get("lockState") == "ABSENT" and
                reports_txn.get("retirement", {}).get("commands") ==
                reports_txn.get("retirement", {}).get("removedPaths") == [] and
                reports_txn.get("retirement", {}).get("receiptSha256") ==
                last_change.get("retirementReceiptSha256") and
                reports_closures.get("privateCustodiesPreserved") is True and
                reports_builder.get("state") == "SANITIZED_CLOSURE_RECORDED" and
                reports_builder.get("commandsAttempted") == reports_builder.get("commandsCompleted") == 2 and
                reports_builder.get("rootAndWorktreeRegistrationAbsent") is True and
                reports_builder.get("exportedCustodyPreserved") is True and
                reports_wrapper.get("state") == "SANITIZED_CLOSURE_RECORDED_TERMINAL_SUCCESS" and
                reports_wrapper.get("worktreeAndRegistrationAbsent") is True and
                reports_wrapper.get("custodiedControls") == 5 and
                reports_active.get("acceptance", {}).get("schemaVersion") == 2 and
                reports_active.get("acceptance", {}).get("inboxPermanentRequirementsPassed") == "14/14" and
                all(SHA256.fullmatch(value or "") for value in (
                    reports_active.get("releaseGraphSha256"), reports_txn.get("journalSha256"),
                    reports_txn.get("dumpSha256"), reports_txn.get("markerSha256"),
                    last_change.get("retirementReceiptSha256"),
                    reports_builder.get("terminalReceiptSha256"), reports_wrapper.get("terminalReceiptSha256"))))
            current_change_valid = (
                last_change.get("state") == "RETENTION_CLOSURE_DOCUMENTED" or
                frontend_active_valid or
                d3_active_valid or
                cb2_failed_pre_save_valid or
                frontend_3e_active_valid or
                ((not reports_selected and integral_441_terminal_valid) or reports_terminal_valid) or
                (last_change.get("state") ==
                 "ROLLED_BACK_PRODUCTION_RESTORED_LOCK_DISPOSITION_PENDING_AUTHORIZATION" and
                 last_change.get("transactionStateSha256") ==
                 frontend_rollback.get("transactionStateSha256") and
                 last_change.get("productionSelection") == "9B1B_3_OF_3" and
                 last_change.get("saveCount") == 0 and
                 frontend_rollback.get("state") ==
                 "ROLLED_BACK_SAVECOUNT_0_PRODUCTION_9B1B_RESTORED_RELEASE_INSTALLED_INACTIVE_LOCK_DISPOSITION_PENDING_AUTHORIZATION" and
                 frontend_rollback.get("productionPreserved") is True and
                 frontend_rollback.get("correction", {}).get("endpointMode") ==
                 "AUTHENTICATED_TRANSACTION_ROOT_RELATIVE" and
                 frontend_rollback.get("correction", {}).get(
                     "terminalRollbackStateRewritten") is False))
            require(current.get("state") == "DEPLOYED_RETENTION_CLOSED" and
                    current_closure.get("terminalReceiptSha256") ==
                    closure.get("terminalReceiptSha256") and
                    current_closure.get("lifecycleSha256") == closure.get("lifecycleSha256") and
                    current_closure.get("journalSha256") == closure.get("journalSha256") and
                    current_closure.get("recoveredBytes") == closure.get("recoveredBytes") and
                    current_closure.get("recoveredInodes") == closure.get("recoveredInodes") and
                    current_closure.get("rootAbsent") is True and
                    current_closure.get("worktreeAbsent") is True and
                    current_closure.get("exportedCustodyPreserved") is True and
                    current_administrative.get("originalFinalizer", {}).get(
                        "resolutionReceiptSha256") == original.get("resolutionReceiptSha256") and
                    current_administrative.get("originalFinalizer", {}).get(
                        "terminalLifecycleSha256") == original.get("terminalLifecycleSha256") and
                    current_administrative.get("successorWrapper", {}).get(
                        "operationReceiptSha256") == successor.get("operationReceiptSha256") and
                    current_administrative.get("successorWrapper", {}).get(
                        "terminalReceiptSha256") == successor.get("terminalReceiptSha256") and
                    current_administrative.get("successorWrapper", {}).get(
                        "terminalLifecycleSha256") == successor.get("terminalLifecycleSha256") and
                    current_administrative.get("privateCustodiesPreserved") is True and
                    production.get("lastFinalization", {}).get("externalBuilderDebt") is False and
                    production.get("lastFinalization", {}).get("vpsRetentionIncomplete") is False and
                    current_change_valid,
                    "active API-worker complementary closure")
        require(state.get("activeDeploymentRecord") ==
                record_path.relative_to(ROOT).as_posix() and
                production.get("releaseId") == record.get("releaseId") and
                production.get("targetCommit") == record.get("targetCommit") and
                production.get("pm2", {}).get("dumpSha256") ==
                finalization.get("pm2DumpSha256"),
                "active API-worker state")
        print("DEPLOYMENT_RECORD_OK: API-worker partial promotion, historical debt and complementary closure agree")
        return

    if (record.get("schemaVersion") == 1 and
            record.get("recordType") ==
            "API_FRONTEND_WORKER_FIXED_CURRENT_IMMUTABLE_RELEASE_DEPLOYMENT"):
        require(not (walk_keys(record) & FORBIDDEN_KEYS),
                "sensitive identifier key in three-component record")
        release = record.get("release", {})
        selection = record.get("selection", {})
        finalization = record.get("finalization", {})
        retirement = record.get("retirement", {})
        builder = record.get("builder", {})
        require(record.get("status") == "DEPLOYED_RETENTION_INCOMPLETE",
                "three-component status")
        require(bool(re.fullmatch(r"[0-9a-f]{40}", release.get("target", ""))) and
                bool(re.fullmatch(r"[0-9a-f]{40}", release.get("tree", ""))),
                "three-component Git identity")
        for field in ("packageSha256", "manifestSha256", "indexSha256",
                      "apiEntrypointSha256", "workerEntrypointSha256"):
            require(bool(SHA256.fullmatch(release.get(field, ""))),
                    f"three-component {field}")
        require(selection.get("components") == ["api", "frontend", "worker"] and
                all(selection.get(f"{component}ReleaseId") == release.get("id")
                    for component in ("api", "frontend", "worker")),
                "three-component selection")
        require(set(selection.get("immediateRollbackReleases", {})) ==
                {"api", "frontend", "worker"}, "three-component rollback map")
        require(finalization.get("state") == "DEPLOYED_RETENTION_INCOMPLETE" and
                finalization.get("pm2SaveCount") == 1 and
                finalization.get("lockReleased") is True and
                all(bool(SHA256.fullmatch(finalization.get(field, "")))
                    for field in ("journalSha256", "dumpSha256", "markerSha256")),
                "three-component finalization")
        require(retirement.get("approvedPaths") == [] and
                retirement.get("commandsAttempted") == 0 and
                retirement.get("commandsCompleted") == 0 and
                retirement.get("receiptPresent") is False and
                retirement.get("localPhysicalEffectsRemaining") == 0,
                "three-component zero-command retirement")
        require(builder.get("state") ==
                "ROOT_EXTERNALLY_ABSENT_CAPACITY_UNATTRIBUTED_CUSTODY_PRESERVED" and
                builder.get("rootAbsent") is True and
                builder.get("gitWorktreeRegistrationAbsent") is True and
                builder.get("custodyPreserved") is True and
                builder.get("terminalReceiptPresent") is False and
                builder.get("canonicalSanitizedClaimAllowed") is False,
                "three-component builder disposition")
        state = read_json(ROOT / "docs/saas/CURRENT_STATE.json")
        require(state.get("activeDeploymentRecord") ==
                record_path.relative_to(ROOT).as_posix(), "active three-component record")
        production = state.get("production", {})
        require(production.get("releaseId") == release.get("id") and
                production.get("targetCommit") == release.get("target") and
                production.get("pm2", {}).get("dumpSha256") ==
                finalization.get("dumpSha256"), "active three-component state")
        print("DEPLOYMENT_RECORD_OK: ED74 three-component state and non-canonical builder absence agree")
        return

    if (record.get("schemaVersion") == 1 and
            record.get("recordType") ==
            "API_ONLY_FIXED_CURRENT_IMMUTABLE_RELEASE_DEPLOYMENT"):
        if record.get("status") == "DEPLOYED_RETENTION_INCOMPLETE":
            verify_api_only_fixed_current_incomplete(record_path, record)
        else:
            verify_api_only_fixed_current_sanitized(record_path, record)
        return

    if (record.get("schemaVersion") == 1 and
            record.get("recordType") ==
            "API_FRONTEND_FIXED_CURRENT_IMMUTABLE_RELEASE_DEPLOYMENT"):
        if record.get("status") == "DEPLOYED_RETENTION_INCOMPLETE":
            verify_fixed_current_retention_incomplete(record_path, record)
        else:
            verify_fixed_current_sanitized(record_path, record)
        return

    if (record.get("schemaVersion") == 1 and
            record.get("recordType") ==
            "FRONTEND_ONLY_IMMUTABLE_RELEASE_DEPLOYMENT"):
        verify_current_frontend_layout(record_path, record)
        return

    if (record.get("schemaVersion") == 1 and
            record.get("recordType") == "FRONTEND_ONLY_OPERATIONAL_CLOSURE"):
        verify_frontend_operational_closure(record_path, record)
        return

    if record.get("schemaVersion") == 5:
        verify_template_media_release(record_path, record)
        return

    if record.get("schemaVersion") == 4:
        verify_immutable_release(record_path, record)
        return

    if record.get("schemaVersion") == 3:
        verify_frontend_only(record_path, record)
        return

    require(record.get("schemaVersion") == 2, "schemaVersion")
    require(record.get("status") == "DEPLOYED_VERIFIED", "deployment status")
    require(record.get("deploymentOrder") == ["api", "frontend"], "deployment order")
    require(not (walk_keys(record) & FORBIDDEN_KEYS),
            "sensitive identifier key in sanitized record")

    source_path = (ROOT / record.get("sourceReleaseManifest", "")).resolve()
    require(source_path.is_relative_to(ROOT) and source_path.is_file(), "source manifest")
    source = read_json(source_path)
    require(source.get("status") is None and bool(source.get("statusAtCreation")),
            "source status must be historical")
    require(source.get("deploymentRecord") == record_path.relative_to(ROOT).as_posix(),
            "source deployment record link")
    require(record.get("candidateCommit") == source.get("candidateCommit"),
            "candidate commit drift")
    require(record.get("deploymentOrder") == source.get("deploymentOrder"),
            "source deployment order drift")
    require(source.get("migrationRequired") is False, "migration guard")
    require(source.get("workerChanged") is False, "worker guard")
    require(source.get("automaticReplayForbidden") is True, "replay guard")

    artifacts = record.get("artifacts", {})
    for component, field in (
        ("api", "packageSha256"), ("api", "manifestSha256"),
        ("api", "entrySha256"), ("frontend", "packageSha256"),
        ("frontend", "manifestSha256"), ("frontend", "launcherSha256"),
        ("frontend", "controlledEntrySha256"), ("frontend", "controlSha256"),
    ):
        require(bool(SHA256.fullmatch(artifacts.get(component, {}).get(field, ""))),
                f"invalid {component}.{field}")
    require(bool(artifacts.get("api", {}).get("entrypoint")), "API entrypoint")
    require(bool(artifacts.get("frontend", {}).get("buildId")), "frontend buildId")
    require(artifacts.get("worker") == {"preserved": True}, "worker preservation")

    api = record.get("apiVerification", {})
    require(api.get("result") == "API_CANDIDATE_STABLE", "API verification")
    require(api.get("rollbackExecuted") is False, "unexpected API rollback")
    require(len(api.get("samples", [])) == 3, "API sample count")
    for number, sample in enumerate(api["samples"], 1):
        require(sample.get("sample") == number and sample.get("result") == "PASS",
                f"API sample {number}")
        require(sample.get("candidateOwnsListeningSocket") is True and
                sample.get("listeningPort") == 3001, f"API socket sample {number}")
        require(sample.get("localHealthHttp") == 200 and
                sample.get("publicHealthHttp") == 200, f"API health sample {number}")
        require(sample.get("pid") == api.get("pid") and
                sample.get("startTicks") == api.get("startTicks"),
                f"API identity sample {number}")
    socket = api.get("socketBinding", {})
    require(socket.get("pid") == api.get("pid") and socket.get("port") == 3001 and
            socket.get("samples") == 3 and socket.get("result") == "PASS",
            "PID/socket/port binding")

    frontend = record.get("frontendVerification", {})
    require(frontend.get("result") == "FRONTEND_CANDIDATE_STABLE",
            "frontend verification")
    require(frontend.get("samples") == 3 and frontend.get("identityStable") is True and
            frontend.get("healthStable") is True, "frontend samples")
    require(frontend.get("rollbackExecuted") is False, "unexpected frontend rollback")

    get_validation = record.get("getValidation", {})
    require(get_validation.get("method") == "GET_ONLY", "GET validation method")
    nonexistent = get_validation.get("nonexistentOperation", {})
    require(nonexistent == {
        "httpStatus": 200,
        "state": "UNKNOWN",
        "progress": None,
        "summary": None,
        "total": None,
        "crossTenantMetadataPresent": False,
        "result": "PASS",
    }, "nonexistent GET contract")
    cross = get_validation.get("crossTenant", {})
    require(cross.get("evidenceMode") == "REUSED_LIVE_PROOF" and
            cross.get("executedInThisWindow") is False, "reused cross-tenant proof")
    prior_path = (ROOT / cross.get("sourceRecord", "")).resolve()
    require(prior_path.is_relative_to(ROOT) and prior_path.is_file(),
            "cross-tenant source record")
    require(sha256(prior_path) == cross.get("sourceRecordSha256"),
            "cross-tenant source record hash")
    require(cross.get("result") == "HTTP_200_UNKNOWN_NO_CROSS_TENANT_DATA",
            "cross-tenant result")

    posts = record.get("httpPostObservations", {})
    require(posts.get("csvPostRequests") == 0, "CSV POST count")
    automatic = posts.get("automaticNonCsvPostRequests", [])
    require(len(automatic) == 1 and
            automatic[0].get("classification") == "AUTOMATIC_NON_CSV_POST" and
            automatic[0].get("component") == "Inbox" and
            automatic[0].get("path") == "/agent-api/app/inbox/events" and
            automatic[0].get("httpStatus") == 200,
            "automatic non-CSV POST classification")
    require(bool(SHA256.fullmatch(posts.get("privateNetworkEvidenceSha256", ""))),
            "private network evidence hash")

    require(record.get("windowMutations") == {
        "csvPostRequests": 0, "imports": 0, "sqlStatements": 0, "migrations": 0,
    }, "window data mutations")
    require(record.get("durablePositiveRecovery") ==
            "LIVE_DEFERRED_UNTIL_FIRST_LEGITIMATE_IMPORT_GET_ONLY",
            "positive recovery disposition")
    require(record.get("historical993") == "LEGACY_UNCORRELATED_NOT_CLAIMED",
            "historical 993 disposition")

    pm2 = record.get("pm2", {})
    require(pm2.get("savedExactlyOnce") is True, "PM2 save count")
    for field in ("dumpSha256", "rollbackSha256", "finalizationReportSha256"):
        require(bool(SHA256.fullmatch(pm2.get(field, ""))), f"PM2 {field}")

    observed = record.get("observedProcesses", {})
    require(observed.get("apiPid") == api.get("pid"), "observed API PID")
    require(observed.get("frontendPid") == frontend.get("pid"), "observed frontend PID")
    require(isinstance(observed.get("workerPid"), int) and observed["workerPid"] > 0,
            "observed worker PID")

    require(record.get("credentialInspectionIncident") == {
        "status": "RECORDED_PRIVATELY",
        "values": "NOT_VERSIONED",
        "rotationAssessment": "PENDING",
    }, "credential incident disposition")
    require(record.get("nextActions") == [
        "SANITIZED_CREDENTIAL_EXPOSURE_ASSESSMENT",
        "DEMO_TENANT_MANUAL_PREVIEW_WITHOUT_IMPORT_CONFIRMATION",
    ], "next actions")

    state = read_json(ROOT / "docs/saas/CURRENT_STATE.json")
    require(state.get("activeDeploymentRecord") ==
            record_path.relative_to(ROOT).as_posix(), "active record selection")
    require(state.get("production", {}).get("status") == record.get("status"),
            "current state status")
    require(state.get("production", {}).get("api", {}).get("entrySha256") ==
            artifacts["api"]["entrySha256"], "current API identity")
    require(state.get("production", {}).get("frontend", {}).get("buildId") ==
            artifacts["frontend"]["buildId"], "current frontend identity")
    require(state.get("production", {}).get("pm2", {}).get("dumpSha256") ==
            pm2["dumpSha256"], "current PM2 dump")
    require(state.get("production", {}).get("pm2", {}).get("rollbackSha256") ==
            pm2["rollbackSha256"], "current rollback")

    print("DEPLOYMENT_RECORD_OK: active identities, samples, GET proofs and POST classes agree")


if __name__ == "__main__":
    main()
