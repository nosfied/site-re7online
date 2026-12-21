#!/usr/bin/env python3
"""Reject contradictions on the active documentation surface."""

import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
state = json.loads((ROOT / "docs/saas/CURRENT_STATE.json").read_text())


def require(value, reason):
    if not value:
        raise SystemExit(f"DOCUMENTATION_FRESHNESS_INVALID: {reason}")


def selection_errors(candidate):
    errors = []
    current_key = candidate.get("currentSelectionAuthorityKey")
    authority = candidate.get(current_key) if isinstance(current_key, str) else None
    selection = candidate.get("currentProductionSelection")
    if not isinstance(current_key, str) or not current_key:
        errors.append("current selection authority key")
    if not isinstance(authority, dict) or authority.get("historicalSnapshot") is True:
        errors.append("current selection authority record")
        return errors
    if not isinstance(selection, str) or not selection:
        errors.append("current production selection")
    if authority.get("productionSelection") != selection:
        errors.append("selection does not match selected authority")
    components = authority.get("components")
    if not (isinstance(components, dict) and
            set(components) == {"api", "frontend", "worker"} and
            all(isinstance(value, str) and value for value in components.values())):
        errors.append("selected component composition")
    release_id = authority.get("releaseId")
    if not (isinstance(release_id, str) and release_id and
            isinstance(components, dict) and release_id in components.values()):
        errors.append("selected release identity")
    target_commit = authority.get("targetCommit")
    if not (isinstance(target_commit, str) and len(target_commit) == 40 and
            all(char in "0123456789abcdef" for char in target_commit)):
        errors.append("selected target commit")
    if authority.get("productionPreserved") is not True:
        errors.append("selected authority production preservation")
    last_change = candidate.get("lastOperationalChange", {})
    next_front = last_change.get("nextFront")
    if not isinstance(next_front, str) or not next_front:
        errors.append("current next front")
    if last_change.get("productionSelection") != selection:
        errors.append("last operational selection")
    if (last_change.get("releaseId") != release_id or
            last_change.get("targetCommit") != target_commit):
        errors.append("last operational release identity")
    for key, value in candidate.items():
        if not (isinstance(value, dict) and
                value.get("historicalSnapshot") is True and
                "supersededBy" in value):
            continue
        superseded_by = value.get("supersededBy")
        if not (isinstance(superseded_by, str) and
                isinstance(candidate.get(superseded_by), dict)):
            errors.append(f"historical supersession reference {key}")
    return errors


current_key = state.get("currentSelectionAuthorityKey")
require(not selection_errors(state),
        "selection coherence: " + ", ".join(selection_errors(state)))

fixture = copy.deepcopy(state)
historical_key = "reportingOutputSimplificationCandidate20261206"
historical_supersession = fixture[historical_key]["supersededBy"]
future_key = "futureCoherentSelectionFixture"
future_selection = "FRONTEND_FUTURE_API_WORKER_SUCCESSOR"
future_release = "immutable-future-frontend"
future_target = "0123456789abcdef0123456789abcdef01234567"
future_priority = "FUTURE_LEGITIMATE_PRIORITY"
fixture[future_key] = copy.deepcopy(fixture[current_key])
fixture[future_key].update({
    "state": "FUTURE_DEPLOYED_PRODUCTION_PRESERVED",
    "productionSelection": future_selection,
    "releaseId": future_release,
    "targetCommit": future_target,
    "components": {
        "api": "immutable-future-api",
        "frontend": future_release,
        "worker": "immutable-future-worker",
    },
})
fixture["currentSelectionAuthorityKey"] = future_key
fixture["currentProductionSelection"] = future_selection
fixture["lastOperationalChange"]["productionSelection"] = future_selection
fixture["lastOperationalChange"]["releaseId"] = future_release
fixture["lastOperationalChange"]["targetCommit"] = future_target
fixture["lastOperationalChange"]["nextFront"] = future_priority
require(not selection_errors(fixture), "coherent future selection fixture")
require(fixture[historical_key]["supersededBy"] == historical_supersession,
        "historical supersession remains stable across future selection")
require(fixture["institutionalContinuity20261210"]["nextFront"] ==
        state["institutionalContinuity20261210"]["nextFront"] and
        fixture["lastOperationalChange"]["nextFront"] == future_priority,
        "historical assumption proof remains stable across future priority")
contradictory = copy.deepcopy(fixture)
contradictory["currentProductionSelection"] = "CONTRADICTORY_SELECTION"
require(bool(selection_errors(contradictory)),
        "contradictory future selection fixture must be rejected")
contradictory_priority = copy.deepcopy(fixture)
contradictory_priority["lastOperationalChange"]["nextFront"] = ""
require(bool(selection_errors(contradictory_priority)),
        "missing current priority authority must be rejected")

stale_4e_reintroduction = copy.deepcopy(state)
stale_4e_reintroduction["currentSelectionAuthorityKey"] = \
    "integral4e565c5bActive20261215"
stale_4e_reintroduction["currentProductionSelection"] = "4E565C5B_3_OF_3"
stale_4e_reintroduction["lastOperationalChange"]["productionSelection"] = \
    "4E565C5B_3_OF_3"
stale_4e_reintroduction["lastOperationalChange"]["releaseId"] = \
    stale_4e_reintroduction["integral4e565c5bActive20261215"]["releaseId"]
stale_4e_reintroduction["lastOperationalChange"]["targetCommit"] = \
    stale_4e_reintroduction["integral4e565c5bActive20261215"]["targetCommit"]
require(bool(selection_errors(stale_4e_reintroduction)),
        "historical 4E integral selection cannot replace the current 23DF/4E/B6 authority")

frontend_714 = state.get("frontendOnly71432fddActive20261208", {})
require(frontend_714.get("acceptance", {}).get("human") ==
        {"pass": 7, "fail": 0, "notTested": 0} and
        frontend_714.get("acceptance", {}).get("permanentRequirements") ==
        {"pass": 14, "total": 14} and
        frontend_714.get("builder", {}).get("state") ==
        "SANITIZED_CLOSURE_RECORDED" and
        frontend_714.get("retirementResolution", {}).get("lockAbsent") is True,
        "71432FDD historical acceptance and closure")

refinement = state.get("reportingOutputSimplificationCandidate20261206", {})
require(refinement.get("historicalSnapshot") is True and
        isinstance(state.get(refinement.get("supersededBy")), dict) and
        refinement.get("merged") is True and
        refinement.get("deployed") is True and
        refinement.get("humanAcceptance") ==
        "OWNER_7_PASS_0_FAIL_0_NOT_TESTED",
        "reporting output refinement terminal disposition")
incremental = state.get("reportingIncrementalCandidate20261205", {})
require(incremental.get("historicalSnapshot") is True and
        isinstance(state.get(incremental.get("supersededBy")), dict) and
        incremental.get("nextRefinement") ==
        "DEPLOYED_IN_71432FDD_OWNER_HOMOLOGATED_7_OF_7_OPERATIONALLY_CLOSED_NOT_BACKLOG",
        "reporting incremental refinement disposition")
require(state.get("lastOperationalChange", {}).get("nextFront") !=
        "DOCUMENTATION_REVIEW_AND_INTEGRATION_ONLY",
        "completed PR493 documentation cannot remain next front")
continuity = state.get("institutionalContinuity20261210", {})
proof = continuity.get("independentAssumptionProof", {})
require(continuity.get("methodology") ==
        ["REUSE_FIRST", "CONSUMER_VERIFIED", "PHYSICAL_READY", "EXECUTE_ONCE"] and
        isinstance(continuity.get("nextFront"), str) and
        bool(continuity.get("nextFront")) and
        continuity.get("genericImmutableAuthorityTransformation") ==
        "FORBIDDEN_USE_REAL_PRODUCER_AND_CONSUMER_CANONICALIZATION" and
        continuity.get("d3RepeatPermitted") is False and
        continuity.get("productionMutationAuthorized") is False and
        proof.get("passed") == proof.get("total") == 14 and
        proof.get("inheritedConversationContext") is False and
        proof.get("readOnly") is True and
        proof.get("productionAccessed") is False and
        proof.get("physicalStateInferred") is False,
        "institutional continuity and independent assumption proof")


record_value = state["activeDeploymentRecord"]
require(state["activeOperationalRecord"] == record_value,
        "active operational record")
record_path = ROOT / record_value
require(record_path.is_file(), "active deployment record exists")
record = json.loads(record_path.read_text())
require(record.get("status") in (
            "DEPLOYED_VERIFIED", "DEPLOYED_SANITIZED",
            "DEPLOYED_RETENTION_INCOMPLETE"),
        "active record deployed")
require(state["contactsListRecovery"]["state"] == "DEPLOYED_VERIFIED",
        "contacts deployed")
require((ROOT / state["contactsListRecovery"]["deploymentRecord"]).is_file(),
        "historical contacts deployment record")
require(state["templateCampaignMedia"]["state"] == "TECHNICALLY_DEPLOYED",
        "media technically deployed")
media = state["templateCampaignMedia"]
require(media["deploymentRecord"] == state["activeApiDeploymentRecord"],
        "media API deployment record")
if record.get("recordType") in (
        "API_ONLY_FIXED_CURRENT_IMMUTABLE_RELEASE_DEPLOYMENT",
        "API_WORKER_FIXED_CURRENT_IMMUTABLE_RELEASE_DEPLOYMENT"):
    require((ROOT / media["frontendPresentationDeploymentRecord"]).is_file(),
            "preserved frontend presentation deployment record")
else:
    require(media["frontendPresentationDeploymentRecord"] == record_value,
            "media frontend presentation deployment record")
require(media["metaFunctionalAcceptance"] == "PASS_IMAGE_VIDEO_CONTROLLED" and
        media["commercialOperationalRelease"] == "GENERAL_OPERATIONS_OPEN",
        "media functional acceptance and general operations")
require(media["frontendPresentationState"] == "DEPLOYED_VISUAL_ACCEPTANCE_PASS",
        "media frontend presentation acceptance")
require(media["latestCampaignHomologationState"] ==
        "IMAGE_AND_VIDEO_CONTROLLED_SENDS_PASS_GENERAL_OPERATIONS_OPEN" and
        (ROOT / media["latestCampaignHomologationRecord"]).is_file(),
        "current media campaign acceptance")
require(media["lastHomologationAttempt"] ==
        "FAILED_DETERMINISTIC_PROVIDER_REJECTION" and
        (ROOT / media["lastHomologationRecord"]).is_file(),
        "historical media homologation attempt")
tenant_app = state["tenantScopedMetaAppId"]
require(tenant_app["configurationState"] == "CONFIGURED_VERIFIED_FOR_CONVERTA_DEMO" and
        tenant_app["currentTokenAppBinding"] == "CONFIRMED_BY_META_DEBUG_TOKEN" and
        tenant_app["historicalOnboardingRecovered"] is False,
        "tenant-scoped Meta configuration")
require((ROOT / tenant_app["configurationRecord"]).is_file(),
        "tenant-scoped Meta configuration record")

active_paths = (
    "docs/saas/CURRENT_STATE.md",
    "docs/saas/DOCUMENTATION_INDEX.md",
    "docs/saas/DEPLOYMENT_OPERATING_MODEL.md",
    "docs/saas/META_TEMPLATE_MEDIA_SUPPORT.md",
    "docs/DEPLOY_TOPOLOGY_RE7.md",
)
active_by_path = {p: (ROOT / p).read_text() for p in active_paths}
active = "\n".join(active_by_path.values())

agents = (ROOT / "AGENTS.md").read_text()
lifecycle = (ROOT / "docs/saas/DEPLOY_ARTIFACT_LIFECYCLE.md").read_text()
runbook = (ROOT / "docs/saas/DEPLOY_RUNBOOK.md").read_text()
operating_model = (ROOT / "docs/saas/DEPLOYMENT_OPERATING_MODEL.md").read_text()
assumption = (ROOT / "docs/saas/PROJECT_ASSUMPTION_CONTINUITY_2026-11-30.md").read_text()
require("PR #486 integrado, ainda não implantado" not in agents,
        "stale PR486 deployment claim")
for marker in ("REUSE_FIRST", "CONSUMER_VERIFIED", "PHYSICAL_READY",
               "EXECUTE_ONCE", "CODE_REVIEW_PASS", "COMPOSITION_QUALIFIED",
               "PHYSICAL_INPUTS_READY", "EXECUTION_AUTHORIZED"):
    require(marker in agents and marker in lifecycle,
            f"methodology marker {marker}")
require("Matriz obrigatória produtor → consumidor → fase → host" in lifecycle and
        "atualize somente o delta da geração" in runbook,
        "single P00-D matrix reuse")
for route in ("integral 3/3 V2", "parcial `api,worker`", "frontend-only",
              "closure de builder", "closure de control plane"):
    require(route in operating_model, f"route index {route}")
require("PENDING_INDEPENDENT_EXECUTION" not in assumption and
        "INDEPENDENT_PRACTICAL_ASSUMPTION_PASS / 8_OF_8" in assumption and
        "EXACT_CONSUMER_INTERFACE_ASSUMPTION_PROVED" in assumption and
        "INDEPENDENT_ASSUMPTION_PASS / 14_OF_14" in assumption and
        "GENERIC_AUTHORITY_TRANSFORMATION_REJECTED" in assumption and
        "NO_CHAT_MEMORY_DEPENDENCY" in assumption and
        "PHYSICAL_STATE_NOT_INFERRED" in assumption,
        "independent practical assumption proof")
require("`d3c32fe1`: precedente integral 3/3 terminal de 10/12/2026" in agents and
        "canonicalização do consumidor real" in agents and
        "Recuperação excepcional preserva a negativa" in agents,
        "D3 precedent and effective reuse methodology")
for stale in (
    "Fotografia vigente em 04/12/2026",
    "hoje API/worker continuam 9B1B",
    "a 9B1B está ativa",
    "frontend 71432FDD ativo; API/worker 9B1B",
    "| closure de builder | helper V4 + lifecycle/export receipt |",
):
    require(stale not in active, f"stale historical selection claim {stale}")

production = state["production"]
recovery = state.get("capacityRecoveryControlPlane", {})
if recovery.get("state") == "COMPLETED_REPORTED":
    completed = recovery.get("lastCompleted", {})
    count = completed.get("commandsCompleted")
    require(completed.get("state") == "COMPLETED" and isinstance(count, int) and
            count > 0 and completed.get("pathsVerifiedAbsent") == count and
            completed.get("repeatPermitted") is False,
            "reported capacity recovery has a terminal non-repeatable receipt")
    for key in ("planSha256", "receiptSha256", "journalSha256"):
        value = completed.get(key)
        require(isinstance(value, str) and len(value) == 64 and
                all(char in "0123456789abcdef" for char in value),
                f"reported capacity recovery binding {key}")
pending = state.get("pendingOperationalChange")
if isinstance(pending, dict) and pending.get("active") is False:
    active_releases = {production.get("releaseId")}
    active_releases.update(production.get(component, {}).get("selectedReleaseId")
                           for component in ("api", "frontend", "worker"))
    worker_path = production.get("worker", {}).get("releasePath")
    if worker_path:
        active_releases.add(Path(worker_path).parent.name)
    require(pending.get("releaseId") not in active_releases,
            "inert pending release must not be documented as active")
markers = (
    production["targetCommit"],
    production["releaseId"],
    production["api"]["stablePath"],
    production["frontend"]["stablePath"],
    production["frontend"]["buildId"],
    production["frontend"]["execMode"],
    production["pm2"]["dumpSha256"],
    state["templateCampaignMedia"]["knownNonBlockingBacklog"],
    Path(tenant_app["configurationRecord"]).name,
)
for marker in markers:
    require(marker in active, f"active marker {marker}")
for path in (
    "docs/saas/CURRENT_STATE.md",
    "docs/saas/DOCUMENTATION_INDEX.md",
    "docs/saas/DEPLOYMENT_OPERATING_MODEL.md",
):
    require(Path(record_value).name in active_by_path[path],
            f"active record link in {path}")
for stale in (
    "a correção de contatos está staged, não implantada",
    "correção da listagem de contatos continua pronta, mas ainda não implantada",
    "Release pendente",
    "LOCAL VALIDATED / NOT DEPLOYED",
    "DEPLOYMENT PENDING",
    "Status produtivo: **NOT DEPLOYED**",
    "MIGRATION LOCAL ONLY",
    "PRODUCTION NOT AUTHORIZED",
):
    require(stale not in active, f"stale active claim {stale}")
require("scripts/deploy-normal-release.sh" in active and "obsoleto" in active,
        "obsolete executor classification")
require("PR #190" in active and "cluster_mode" in active,
        "obsolete pipeline and frontend mode")
print("DOCUMENTATION_FRESHNESS_OK: active surfaces derive from CURRENT_STATE and the active deployment record; current/future/contradictory/historical selection fixtures pass")
