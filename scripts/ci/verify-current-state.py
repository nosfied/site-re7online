#!/usr/bin/env python3
"""Validate the concise canonical production state and active deployment record."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SHA = re.compile(r"^[0-9a-f]{64}$")
SHA40 = re.compile(r"^[0-9a-f]{40}$")


def require(value, reason):
    if not value:
        raise SystemExit(f"CURRENT_STATE_INVALID: {reason}")


state = json.loads((ROOT / "docs/saas/CURRENT_STATE.json").read_text())
require(state["schemaVersion"] in (6, 7, 8, 9), "schema")
require(state["production"]["status"] in (
            "DEPLOYED_VERIFIED", "DEPLOYED_SANITIZED",
            "DEPLOYED_RETENTION_INCOMPLETE"),
        "production status")
record_path = ROOT / state["activeDeploymentRecord"]
require(record_path.is_file(), "active record")
record = json.loads(record_path.read_text())
require(record["status"] in (
            "DEPLOYED_VERIFIED", "DEPLOYED_SANITIZED",
            "DEPLOYED_RETENTION_INCOMPLETE"), "record status")
require(state["activeOperationalRecord"] == state["activeDeploymentRecord"],
        "single active record")
production = state["production"]

if state["schemaVersion"] in (8, 9):
    transition = state.get("transitionAudit", {})
    expected_transition = {
                "state": "E0_PASS",
                "closureRecord": "docs/saas/releases/CONVERTA_E0_HISTORICAL_AUDIT_PROCESS_TERMINATION_2026-11-12.json",
                "historicalProcessesAbsent": True,
                "signalsSent": 1,
                "productionPreserved": True,
                "e1Started": False,
            }
    if state["schemaVersion"] == 9:
        expected_transition["historicalPm2DumpSha256"] = (
            "67006b026e108d7ab1cb728624e0eb790434227dda5d9117193fcfd835be2171")
    require(transition == expected_transition, "transition audit closure")
    closure = json.loads((ROOT / transition["closureRecord"]).read_text())
    require(closure.get("status") == "TERMINAL_SUCCESS" and
            closure.get("e0Result") == "E0_PASS" and
            closure.get("after", {}).get("historicalPidsAbsent") is True and
            closure.get("after", {}).get("pm2DumpSha256") ==
            (transition.get("historicalPm2DumpSha256") or
             production.get("pm2", {}).get("dumpSha256")) and
            closure.get("after", {}).get("campaignGuard") == {
                "open": True,
                "generation": 47,
                "taskCount": 0,
                "ledgerFault": None,
            }, "transition audit evidence")

if record.get("recordType") == "API_WORKER_FIXED_CURRENT_IMMUTABLE_RELEASE_DEPLOYMENT":
    composition = record["componentComposition"]
    finalization = record["finalization"]
    debt = record["builderRetentionDebt"]
    require(record["schemaVersion"] == 1 and
            record["state"] == "DEPLOYED_RETENTION_INCOMPLETE" and
            record["componentsPromoted"] == ["api", "worker"],
            "API-worker record schema")
    require(production["targetCommit"] == record["targetCommit"] and
            production["releaseId"] == record["releaseId"] and
            production["api"]["selectedReleaseId"] == composition["api"] and
            production["worker"]["selectedReleaseId"] == composition["worker"] and
            production["frontend"]["selectedReleaseId"] == composition["frontend"],
            "API-worker component selection")
    require(production["api"]["entrySha256"] ==
            record["artifacts"]["apiEntrySha256"] and
            production["worker"]["entrySha256"] ==
            record["artifacts"]["workerEntrySha256"],
            "API-worker entries")
    require(production["pm2"]["dumpSha256"] ==
            finalization["pm2DumpSha256"] and
            finalization["pm2SaveCount"] == 1 and
            finalization["lockReleased"] is True,
            "API-worker finalization")
    require(debt["state"] == "PENDING_RETENTION_DEBT" and
            debt["retainedBytes"] > 0 and debt["retainedInodes"] > 0,
            "API-worker retention debt")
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
                all(SHA.fullmatch(closure.get(field, ""))
                    for field in ("terminalReceiptSha256", "lifecycleSha256",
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
                all(SHA.fullmatch(original.get(field, "")) for field in
                    ("failedConsumeReceiptSha256", "resolutionAuthorizationSha256",
                     "resolutionAttemptSha256", "resolutionReceiptSha256",
                     "historicalFailedLifecycleSha256", "terminalLifecycleSha256")) and
                all(SHA.fullmatch(successor.get(field, "")) for field in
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
        cb2_active = state.get("cb2cb40eApiFrontendActiveFinalizeFailed20261211", {})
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
            all(SHA.fullmatch(value or "") for value in (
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
            SHA.fullmatch(d3_control.get("requestSha256", "")) is not None)
        d3_retention_closed_valid = (
            d3_active.get("state") ==
            "DEPLOYED_3_OF_3_OPERATIONALLY_CLOSED_ADMINISTRATIVE_RETENTION_CLOSED_SAVECOUNT_1_LOCK_ABSENT_PRODUCTION_PRESERVED" and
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
            all(SHA.fullmatch(value or "") for value in (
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
            d3_active.get("saveCount") == 1 and d3_active.get("lockAbsent") is True and
            d3_active.get("productionPreserved") is True and
            (d3_retention_pending_valid or d3_retention_closed_valid) and
            all(SHA.fullmatch(value or "") for value in (
                d3_active.get("journalSha256"),
                d3_builder.get("capacityPhysicalSha256"),
                d3_builder.get("capacityCanonicalProjectionSha256"),
                d3_builder.get("admissionReportSha256"),
                d3_builder.get("lifecycleSha256"),
                d3_builder.get("exportReceiptSha256"),
                d3_builder.get("closureSuccessionV4Sha256"),
                d3_control.get("physicalTreeSha256"),
            )))
        cb2_transaction = cb2_active.get("transaction", {})
        cb2_lock = cb2_transaction.get("lock", {})
        cb2_correction = cb2_active.get("correctionCandidate", {})
        cb2_active_valid = (
            state.get("currentSelectionAuthorityKey") ==
            "cb2cb40eApiFrontendActiveFinalizeFailed20261211" and
            state.get("currentProductionSelection") ==
            "CB2CB40E_API_FRONTEND_D3C32FE1_WORKER" and
            cb2_active.get("state") ==
            "API_FRONTEND_ACTIVE_WORKER_PRESERVED_FINALIZE_FAILED_PRE_SAVE_PRODUCTION_PRESERVED" and
            cb2_active.get("productionSelection") ==
            state.get("currentProductionSelection") and
            cb2_active.get("components") == {
                "api": cb2_active.get("releaseId"),
                "frontend": cb2_active.get("releaseId"),
                "worker": d3_active.get("releaseId"),
            } and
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
            cb2_lock == {
                "device": 64769, "inode": 787453,
                "sha256": "acea014a0abe169e6df1b969a9cfb8b1b36c9eee5073a6cdfd9b702b7b2bfaa5",
                "mode": "0600", "state": "BOUND",
            } and
            cb2_correction.get("state") ==
            "DEVELOPED_LOCALLY_INDEPENDENT_REVIEW_PENDING_NOT_INTEGRATED_NOT_EXECUTED" and
            cb2_correction.get("physicalPackageCompositionIsNotOperationalProfile") is True and
            cb2_correction.get("frontendOnlyMarkerProtectionPreserved") is True and
            cb2_correction.get("fixedCurrentPostMarkerProtectionPreserved") is True and
            cb2_correction.get("historicalJournalRewritten") is False and
            cb2_correction.get("productiveRecoveryAuthorityMaterialized") is False and
            cb2_active.get("productionPreserved") is True and
            d3_active.get("historicalSnapshot") is True and
            d3_active.get("supersededBy") ==
            "cb2cb40eApiFrontendActiveFinalizeFailed20261211" and
            last_change.get("state") ==
            "API_FRONTEND_ACTIVE_WORKER_PRESERVED_FINALIZE_FAILED_PRE_SAVE_SAVECOUNT_0_MARKER_ABSENT_RETIREMENT_NOT_STARTED" and
            last_change.get("productionSelection") ==
            cb2_active.get("productionSelection") and
            last_change.get("releaseId") == cb2_active.get("releaseId") and
            last_change.get("targetCommit") == cb2_active.get("targetCommit") and
            last_change.get("journalSha256") == cb2_transaction.get("journalSha256") and
            last_change.get("saveCount") == 0 and
            SHA40.fullmatch(cb2_active.get("targetCommit", "")) is not None and
            SHA40.fullmatch(cb2_active.get("tree", "")) is not None and
            all(SHA.fullmatch(value or "") for value in (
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
            SHA40.fullmatch(cb2_completion.get("mergeCommit", "")) is not None and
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
            SHA40.fullmatch(frontend_3e.get("targetCommit", "")) is not None and
            SHA40.fullmatch(frontend_3e.get("tree", "")) is not None and
            all(SHA.fullmatch(value or "") for value in (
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
            SHA40.fullmatch(frontend_80e.get("targetCommit", "")) is not None and
            SHA40.fullmatch(frontend_80e.get("tree", "")) is not None and
            all(SHA.fullmatch(value or "") for value in (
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
            SHA.fullmatch(integral_4e_lock.get("sha256", "")) is not None)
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
            all(SHA.fullmatch(value or "") for value in (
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
            all(SHA.fullmatch(value or "") for value in (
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
            all(SHA.fullmatch(value or "") for value in (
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
            all(SHA.fullmatch(value or "") for value in (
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
            all(SHA.fullmatch(value or "") for value in (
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
        require(integral_4e_historical_valid,
                "4E historical selection remains authenticated")
        require(partial_b6_active_valid,
                "B6 historical partial selection authority")
        require(api_23df_active_valid,
                "23DF historical API-only selection authority")
        require(api_12a_historical_valid,
                "12A historical API-only selection authority")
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
            all(SHA.fullmatch(value or "") for value in (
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
            all(SHA.fullmatch(value or "") for value in (
                reports_active.get("releaseGraphSha256"), reports_txn.get("journalSha256"),
                reports_txn.get("dumpSha256"), reports_txn.get("markerSha256"),
                last_change.get("retirementReceiptSha256"),
                reports_builder.get("terminalReceiptSha256"), reports_wrapper.get("terminalReceiptSha256"))))
        current_change_valid = (
            last_change.get("state") == "RETENTION_CLOSURE_DOCUMENTED" or
            frontend_active_valid or
            d3_active_valid or
            cb2_active_valid or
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
                current_administrative.get("productiveJournalRewritten") is False and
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
                "API-worker current complementary closure")
elif record.get("recordType") == "API_FRONTEND_WORKER_FIXED_CURRENT_IMMUTABLE_RELEASE_DEPLOYMENT":
    release = record["release"]
    selection = record["selection"]
    require(state["schemaVersion"] == 9 and record["schemaVersion"] == 1 and
            record["status"] == "DEPLOYED_RETENTION_INCOMPLETE",
            "three-component record schema")
    require(selection["components"] == ["api", "frontend", "worker"] and
            all(selection[f"{component}ReleaseId"] == release["id"]
                for component in ("api", "frontend", "worker")),
            "three-component closed selection")
    require(production["targetCommit"] == release["target"] and
            production["releaseId"] == release["id"] and
            production["api"]["selectedReleaseId"] == release["id"] and
            production["api"]["entrySha256"] == release["apiEntrypointSha256"] and
            production["frontend"]["selectedReleaseId"] == release["id"] and
            production["frontend"]["buildId"] == release["buildId"] and
            production["worker"]["selectedReleaseId"] == release["id"] and
            production["worker"]["entrySha256"] == release["workerEntrypointSha256"] and
            production["worker"]["changed"] is True and
            production["worker"]["preserved"] is False,
            "three-component release identity")
    require(production["database"]["lastDeploymentMigration"] ==
            release["migration"] == "NOT_APPLICABLE_NO_SCHEMA_CHANGE",
            "three-component no-schema-change deployment")
    require(production["pm2"]["dumpSha256"] ==
            record["finalization"]["dumpSha256"] and
            record["finalization"]["pm2SaveCount"] == 1 and
            record["finalization"]["lockReleased"] is True,
            "three-component finalization")
    require(record["retirement"] == {
                "state": "PENDING_RETENTION_DEBT",
                "intentSha256": "250a535c4c756a7fcc087b39a722d5237e04a1150b6720c6b8337cb98d7f5496",
                "approvedPaths": [], "commandsAttempted": 0,
                "commandsCompleted": 0, "receiptPresent": False,
                "denialPredicate": "operational_state_immediate_rollbacks",
                "localPhysicalEffectsRemaining": 0,
            }, "three-component zero-command retirement")
    require(record["builder"]["state"] ==
            "ROOT_EXTERNALLY_ABSENT_CAPACITY_UNATTRIBUTED_CUSTODY_PRESERVED" and
            record["builder"]["rootAbsent"] is True and
            record["builder"]["custodyPreserved"] is True and
            record["builder"]["terminalReceiptPresent"] is False and
            record["builder"]["canonicalSanitizedClaimAllowed"] is False,
            "external builder non-canonical absence")
elif record.get("recordType") == "FRONTEND_ONLY_OPERATIONAL_CLOSURE":
    require(record["schemaVersion"] == 1 and record["status"] == "DEPLOYED_SANITIZED",
            "frontend closure schema")
    require(production["targetCommit"] == record["release"]["target"] and
            production["releaseId"] == record["release"]["id"] and
            production["frontend"]["selectedReleaseId"] == record["release"]["id"] and
            production["frontend"]["buildId"] == record["release"]["buildId"],
            "frontend closure identity")
    api_record_path = ROOT / state["activeApiDeploymentRecord"]
    api_record = json.loads(api_record_path.read_text())
    require(production["api"]["selectedReleaseId"] == api_record["release"]["id"] and
            production["api"]["entrySha256"] == api_record["release"]["apiEntrypointSha256"],
            "preserved API identity")
    require(record["topology"]["apiPreserved"] is True and
            record["topology"]["workerPreserved"] is True and
            production["worker"]["preserved"] is True and
            production["worker"]["changed"] is False,
            "frontend closure preservation")
    require(record["finalization"]["saveCount"] == 1, "frontend closure PM2 save")
    # The active API record authenticates the preserved API release. A later
    # frontend-only finalization legitimately writes a newer topology dump, so the
    # current dump authority is the active frontend closure, not the historical
    # API finalization.
    require(production["pm2"]["dumpSha256"] == record["finalization"]["dumpSha256"],
            "current topology PM2 dump")
    require(record["retention"]["attempted"] ==
            record["retention"]["completed"] == 3,
            "frontend closure retirement")
elif record.get("recordType") == "API_ONLY_FIXED_CURRENT_IMMUTABLE_RELEASE_DEPLOYMENT":
    require(record["schemaVersion"] == 1 and
            record["status"] in (
                "DEPLOYED_SANITIZED", "DEPLOYED_RETENTION_INCOMPLETE"),
            "API-only fixed-current record schema")
    require(production["targetCommit"] == record["release"]["target"] and
            production["releaseId"] == record["release"]["id"] and
            production["api"]["selectedReleaseId"] == record["release"]["id"] and
            production["api"]["entrySha256"] ==
            record["release"]["apiEntrypointSha256"],
            "API-only release identity")
    require(record["selection"]["frontendPreserved"] is True and
            production["frontend"]["selectedReleaseId"] ==
            record["selection"]["frontendReleaseId"] and
            record["selection"]["workerPreserved"] is True and
            production["worker"]["preserved"] is True and
            production["worker"]["changed"] is False,
            "API-only preserved topology")
    require(production["database"]["lastDeploymentMigration"] ==
            record["release"]["migration"] ==
            "NOT_APPLICABLE_NO_SCHEMA_CHANGE",
            "API-only no-schema-change deployment")
    require(production["pm2"]["dumpSha256"] ==
            record["finalization"]["dumpSha256"] and
            record["finalization"]["pm2SaveCount"] == 1,
            "API-only PM2 finalization")
    retirement = record["retirement"]
    if record["status"] == "DEPLOYED_SANITIZED":
        require(retirement["state"] == "SANITIZED" and
                retirement["remainingDerivedArtifacts"] == 0 and
                retirement["commandsCompleted"] ==
                retirement["commandsAttempted"] == 3,
                "API-only generation retirement")
    else:
        require(retirement["state"] == "DEPLOYED_RETENTION_INCOMPLETE" and
                retirement["localCommandsCompleted"] ==
                retirement["localCommandsAttempted"] == 0 and
                retirement["remainingLocalDerivedArtifacts"] == 0 and
                retirement["externalBuilderDebt"] is True and
                retirement["nextBuildBlocked"] is True and
                retirement["nextBuildBlockedSemantics"] == {
                    "scope": "COORDINATION_GATE_FOR_CURRENT_EXTERNAL_BUILDER_GENERATION_AND_EQUIVALENT_PREPARATION_SCOPE",
                    "globalMutableFlagImplemented": False,
                    "enforcedBy": [
                        "GENERATION_REVIEW_IN_SELECTED_BUILDER_OUTPUT_PARENT",
                        "EQUIVALENT_PREPARATION_LIFECYCLE_IN_SAME_RESERVATION_ROOT",
                        "HOST_CAPACITY_ADMISSION",
                    ],
                    "independentGenerationPermittedOnlyAfterCanonicalAdmission": True,
                    "manualFlagMutationPermitted": False,
                },
                "API-only external-builder retention debt")
elif record.get("recordType") == "API_FRONTEND_FIXED_CURRENT_IMMUTABLE_RELEASE_DEPLOYMENT":
    require(record["schemaVersion"] == 1, "fixed-current record schema")
    require(record["status"] in ("DEPLOYED_SANITIZED", "DEPLOYED_RETENTION_INCOMPLETE"),
            "fixed-current terminal state")
    require(production["targetCommit"] == record["release"]["target"], "target")
    require(production["releaseId"] == record["release"]["id"], "release")
    require(production["api"]["entrySha256"] ==
            record["release"]["apiEntrypointSha256"], "API identity")
    require(production["api"]["selectedReleaseId"] ==
            record["release"]["id"], "API selected release")
    require(production["frontend"]["selectedReleaseId"] ==
            record["release"]["id"] and
            production["frontend"]["buildId"] ==
            record["release"]["buildId"], "frontend identity")
    require(record["runtime"]["worker"]["preserved"] is True and
            production["worker"]["changed"] is False and
            production["worker"]["preserved"] is True, "worker preservation")
    require(production["database"]["lastDeploymentMigration"] ==
            record["release"]["migration"] ==
            "NOT_APPLICABLE_NO_SCHEMA_CHANGE", "no-schema-change deployment")
    require(production["pm2"]["dumpSha256"] ==
            record["finalization"]["dumpSha256"], "PM2 identity")
    require(record["finalization"]["pm2SaveCount"] == 1 and
            record["finalization"]["lockReleased"] is True,
            "fixed-current finalization")
    if record["status"] == "DEPLOYED_SANITIZED":
        require(record["retirement"]["state"] == "DEPLOYED_SANITIZED" and
                record["retirement"]["remainingDerivedArtifacts"] == 0 and
                record["retirement"]["commandsCompleted"] ==
                record["retirement"]["commandsAttempted"] == 3,
                "generation retirement")
    else:
        retirement = record["retirement"]
        builder = record["builder"]
        require(retirement["state"] == "DEPLOYED_RETENTION_INCOMPLETE" and
                retirement["approvedPaths"] == [] and
                retirement["commandsCompleted"] ==
                retirement["commandsAttempted"] == 0 and
                retirement["remainingLocalDerivedArtifacts"] == 1 and
                retirement["staging"]["classification"] == "EVIDENCE_REQUIRED_RETAIN",
                "fixed-current retained VPS evidence")
        require(builder["state"] == "SANITIZED_CLOSURE_RECORDED" and
                builder["rootAbsent"] is True and
                builder["gitWorktreeRegistrationAbsent"] is True and
                builder["custodyPreserved"] is True and
                builder["commandsCompleted"] == 2 and
                bool(SHA.fullmatch(builder["terminalReceiptSha256"])),
                "fixed-current durable builder closure")
elif record.get("recordType") == "FRONTEND_ONLY_IMMUTABLE_RELEASE_DEPLOYMENT":
    require(record["schemaVersion"] == 1, "frontend record schema")
    require(production["targetCommit"] == record["release"]["target"], "target")
    require(production["releaseId"] == record["release"]["id"], "release")
    require(production["frontend"]["buildId"] ==
            record["release"]["buildId"], "frontend identity")
    require(production["frontend"]["selectedReleaseId"] ==
            record["release"]["id"], "frontend selected release")
    api_record_path = ROOT / state["activeApiDeploymentRecord"]
    require(api_record_path.is_file(), "active API record")
    api_record = json.loads(api_record_path.read_text())
    require(production["api"]["entrySha256"] ==
            api_record["artifacts"]["api"]["entrySha256"], "API identity")
    require(production["api"]["selectedReleaseId"] ==
            api_record["releaseId"], "API selected release")
    require(record["impact"]["apiPreserved"] is True and
            record["impact"]["workerPreserved"] is True and
            production["worker"]["changed"] is False and
            production["worker"]["preserved"] is True,
            "frontend-only preservation")
    require(production["database"]["lastDeploymentMigration"] ==
            "NOT_APPLICABLE_NO_SCHEMA_CHANGE" and
            record["release"]["migration"] ==
            "NOT_APPLICABLE_NO_SCHEMA_CHANGE",
            "no-schema-change deployment")
    require(production["persistentStorage"]["templateMediaRoot"] ==
            api_record["persistentStorage"]["templateMediaRoot"] and
            production["persistentStorage"]["directoryMode"] == "0700",
            "persistent media storage")
    require(production["pm2"]["dumpSha256"] ==
            record["pm2"]["dumpSha256"], "PM2 identity")
else:
    require(record["schemaVersion"] in (4, 5), "record schema")
    require(production["targetCommit"] == record["targetCommit"], "target")
    require(production["releaseId"] == record["releaseId"], "release")
    require(production["api"]["entrySha256"] ==
            record["artifacts"]["api"]["entrySha256"], "API identity")
    require(production["frontend"]["buildId"] ==
            record["artifacts"]["frontend"]["buildId"], "frontend identity")
    if record["artifacts"]["worker"].get("preserved") is True:
        require(production["worker"]["changed"] is False and
                production["worker"]["preserved"] is True,
                "worker preservation")
        require(production["database"]["lastDeploymentMigration"] ==
                "NOT_APPLICABLE_NO_SCHEMA_CHANGE" and
                record["migration"]["classification"] ==
                "NOT_APPLICABLE_NO_SCHEMA_CHANGE",
                "no-schema-change deployment")
    else:
        require(production["worker"]["changed"] is True and
                production["worker"]["preserved"] is False and
                production["worker"]["entrySha256"] ==
                record["artifacts"]["worker"]["entrySha256"], "worker target identity")
        require(production["database"]["migration"] == record["migration"]["name"] and
                production["database"]["appliedExactlyOnce"] is True and
                production["database"]["pendingMigrationCount"] == 0,
                "database migration state")
    require(production["persistentStorage"]["templateMediaRoot"] ==
            record["persistentStorage"]["templateMediaRoot"] and
            production["persistentStorage"]["directoryMode"] == "0700",
            "persistent media storage")
    require(production["pm2"]["dumpSha256"] == record["pm2"]["dumpSha256"],
            "PM2 identity")

require(production["frontend"]["execMode"] == "fork_mode" and
        production["frontend"]["instances"] == 1, "frontend mode")
require(bool(SHA.fullmatch(production["pm2"]["dumpSha256"])), "PM2 dump")
require(production["pm2"]["savedExactlyOnce"] is True, "PM2 save")
contacts = state["contactsListRecovery"]
require(contacts["state"] == "DEPLOYED_VERIFIED", "contacts state")
require((ROOT / contacts["deploymentRecord"]).is_file(), "historical contacts record")
media = state["templateCampaignMedia"]
require(media["state"] == "TECHNICALLY_DEPLOYED", "media state")
if record.get("recordType") in ("FRONTEND_ONLY_IMMUTABLE_RELEASE_DEPLOYMENT",
                                 "FRONTEND_ONLY_OPERATIONAL_CLOSURE"):
    require(media["deploymentRecord"] == state["activeApiDeploymentRecord"] and
            media["frontendPresentationDeploymentRecord"] ==
            state["activeDeploymentRecord"],
            "media split deployment records")
elif record.get("recordType") in (
        "API_ONLY_FIXED_CURRENT_IMMUTABLE_RELEASE_DEPLOYMENT",
        "API_WORKER_FIXED_CURRENT_IMMUTABLE_RELEASE_DEPLOYMENT"):
    require(media["deploymentRecord"] == state["activeDeploymentRecord"] and
            (ROOT / media["frontendPresentationDeploymentRecord"]).is_file(),
            "media API-only deployment and preserved frontend record")
else:
    require(media["deploymentRecord"] == state["activeDeploymentRecord"],
            "media active record")
require(media["components"] in (["api", "frontend", "worker"],
                                ["api", "frontend", "worker_preserved"]) and
        media["migrationApplied"] is True and
        media["persistentStorageReady"] is True, "media deployment boundary")
if media["metaFunctionalAcceptance"] == "PENDING":
    require(media["commercialOperationalRelease"] == "PENDING" and
            media["campaignsExecuted"] is False and
            media["messagesSent"] is False,
            "media pending acceptance")
else:
    require(media["metaFunctionalAcceptance"] == "PASS_IMAGE_VIDEO_CONTROLLED" and
            media["commercialOperationalRelease"] == "GENERAL_OPERATIONS_OPEN" and
            media["campaignsExecuted"] is True and
            media["messagesSent"] is True and
            media["latestCampaignHomologationState"] ==
            "IMAGE_AND_VIDEO_CONTROLLED_SENDS_PASS_GENERAL_OPERATIONS_OPEN",
            "media accepted state")
require(media["craPrRelease"] == "PENDING", "CRA-PR acceptance boundary")
require(media["metaCallsExecuted"] is True and
        media["templatesCreatedOrSubmitted"] is True,
        "media external effects")
require(media["lastHomologationAttempt"] ==
        "FAILED_DETERMINISTIC_PROVIDER_REJECTION", "media homologation result")
homologation_path = ROOT / media["lastHomologationRecord"]
require(homologation_path.is_file(), "media homologation record")
homologation = json.loads(homologation_path.read_text())
require(homologation["status"] == "FAILED_DETERMINISTIC_PROVIDER_REJECTION" and
        homologation["operations"]["metaSubmissionCount"] == 1 and
        homologation["operations"]["retryCount"] == 0 and
        homologation["providerResult"]["stage"] == "binary_upload" and
        homologation["request"]["finalStatus"] == "failed",
        "media homologation result truth")
tenant_app = state["tenantScopedMetaAppId"]
require(tenant_app["configurationState"] == "CONFIGURED_VERIFIED_FOR_CONVERTA_DEMO" and
        tenant_app["configuredTenantKey"] == "demo-converta" and
        tenant_app["currentTokenAppBinding"] == "CONFIRMED_BY_META_DEBUG_TOKEN" and
        tenant_app["historicalOnboardingRecovered"] is False,
        "tenant-scoped Meta App ID state")
require(tenant_app["globalFallbackUsed"] is False and
        tenant_app["metaDiagnosticGetCount"] == 1 and
        tenant_app["metaMutatingCallsExecuted"] is True and
        tenant_app["lastMetaMutationScope"] ==
        "SINGLE_TEMPLATE_MEDIA_SUBMISSION_ATTEMPT",
        "tenant-scoped Meta effects")
require((ROOT / tenant_app["configurationRecord"]).is_file(),
        "tenant-scoped Meta configuration record")
required_obsolete = {"BUILD_IN_ACTIVE_RUNTIME", "LIVE_CHECKOUT_AS_RUNTIME",
                     "scripts/deploy-normal-release.sh",
                     "PR_190_EXPERIMENTAL_PIPELINE",
                     "NEXT_CLUSTER_MODE",
                     "DIRECT_PM2_PID_SOCKET_EQUALITY_GATE"}
require(required_obsolete <= set(state["obsoleteMechanisms"]), "obsolete mechanisms")
print("CURRENT_STATE_OK: immutable release, fixed paths and active record agree")
