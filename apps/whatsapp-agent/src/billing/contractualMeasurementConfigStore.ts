import crypto from "node:crypto";
import { Prisma, type PrismaClient } from "@prisma/client";
import { withLockedTenantOperationalConfig } from "../config/tenantOperationalConfigStore.js";
import { canonical, readContractualMeasurementConfig } from "./contractualMeasurementAuthority.js";
import { calculateContractualFinancial, type ContractualMeasurementReport } from "./contractualMeasurement.js";

const hash = (value: string) => crypto.createHash("sha256").update(value).digest("hex");
const record = (value: unknown): Record<string, unknown> => value && typeof value === "object" && !Array.isArray(value)
  ? value as Record<string, unknown> : {};

export type ContractualMeasurementConfigAction = "INITIALIZE" | "UPDATE_OPEN" | "CLOSE_COMPETENCE" | "RECTIFY_CLOSED";
type ClosureEvidence = { reportSha256: string; month: string; competenceState: "snapshot";
  contractualEquivalence: "proven"; clientId: string; closureAuthoritySha256: string;
  reportScope: "monthly_unfiltered"; priceAuthoritySha256: string; financialSha256: string };
export type ContractualMeasurementConfigRequest = {
  schemaVersion: 2;
  kind: "CONVERTA_CONTRACTUAL_MEASUREMENT_CONFIG_V2";
  action: ContractualMeasurementConfigAction;
  clientId: string;
  expectedCurrentConfigSha256: string;
  contractualMeasurement: Record<string, unknown>;
  supersededClosureAuthorities: string[];
  closureEvidence: ClosureEvidence | null;
};
export type ContractualMeasurementConfigAuthorization = {
  schemaVersion: 1;
  kind: "CONVERTA_CONTRACTUAL_MEASUREMENT_CONFIG_AUTHORIZE_ONCE_V1";
  decision: "AUTHORIZE_ONCE";
  action: ContractualMeasurementConfigAction;
  clientId: string;
  requestSha256: string;
  authorizationId: string;
  owner: string;
};

function closureAuthorities(value: unknown) {
  const read = readContractualMeasurementConfig(value);
  if (read.state !== "valid") return [];
  return read.config.closedCompetencies.map((item) => item.authoritySha256).sort();
}

function closureReportSha256(report: ContractualMeasurementReport) {
  return hash(`${canonical({ month: report.month, from: report.from, to: report.to, campaignId: report.campaignId,
    authority: { timezone: report.authority.timezone, sessionRule: report.authority.sessionRule,
      competenceState: report.authority.competenceState,
      contractualEquivalence: report.authority.contractualEquivalence },
    receptiveSessions: report.receptiveSessions.quantity,
    utilityMessages: { quantity: report.utilityMessages.quantity, rows: report.utilityMessages.rows },
    financial: report.financial })}\n`);
}

function closureEvidence(candidate: ReturnType<typeof readContractualMeasurementConfig>,
  report: ContractualMeasurementReport | undefined, clientId: string): ClosureEvidence | null {
  if (!report) return null;
  if (candidate.state !== "valid" || report.authority.competenceState !== "snapshot" ||
      report.authority.contractualEquivalence !== "proven" || report.clientId !== clientId ||
      report.campaignId !== null || !report.financial) {
    throw new Error("contractual_measurement_close_report_inadmissible");
  }
  const closure = candidate.config.closedCompetencies.find((item) => item.month === report.month);
  const expectedFinancial = closure
    ? calculateContractualFinancial(closure.prices, closure.receptiveSessions, closure.utilityMessages) : null;
  if (!closure || closure.sessionRule !== report.authority.sessionRule ||
      closure.receptiveSessions !== report.receptiveSessions.quantity ||
      closure.utilityMessages !== report.utilityMessages.quantity ||
      canonical(closure.campaignBreakdown) !== canonical(report.utilityMessages.rows) ||
      canonical(expectedFinancial) !== canonical(report.financial)) {
    throw new Error("contractual_measurement_close_report_mismatch");
  }
  return { reportSha256: closureReportSha256(report), month: report.month, competenceState: "snapshot",
    contractualEquivalence: "proven", clientId, closureAuthoritySha256: closure.authoritySha256,
    reportScope: "monthly_unfiltered", priceAuthoritySha256: closure.prices.authoritySha256,
    financialSha256: hash(`${canonical(report.financial)}\n`) };
}

/** Produces the immutable intent. Owner authorization is a distinct document bound to its SHA. */
export function prepareContractualMeasurementConfigRequest(input: {
  clientId: string;
  action: ContractualMeasurementConfigAction;
  currentConfig: unknown;
  contractualMeasurement: Record<string, unknown>;
  supersededClosureAuthorities?: string[];
  closureReport?: ContractualMeasurementReport;
}) {
  const parsed = readContractualMeasurementConfig({ contractualMeasurement: input.contractualMeasurement });
  if (parsed.state !== "valid") throw new Error("contractual_measurement_config_request_invalid");
  if (!input.clientId) throw new Error("contractual_measurement_config_request_identity");
  const request: ContractualMeasurementConfigRequest = { schemaVersion: 2,
    kind: "CONVERTA_CONTRACTUAL_MEASUREMENT_CONFIG_V2", action: input.action, clientId: input.clientId,
    expectedCurrentConfigSha256: hash(canonical(input.currentConfig ?? {})),
    contractualMeasurement: input.contractualMeasurement,
    supersededClosureAuthorities: [...(input.supersededClosureAuthorities ?? [])].sort(),
    closureEvidence: closureEvidence(parsed, input.closureReport, input.clientId) };
  if (input.action === "CLOSE_COMPETENCE" && !request.closureEvidence) throw new Error("contractual_measurement_close_report_required");
  if (input.action !== "CLOSE_COMPETENCE" && request.closureEvidence) throw new Error("contractual_measurement_close_report_unexpected");
  const bytes = `${canonical(request)}\n`;
  return { request, bytes, sha256: hash(bytes) };
}

export function prepareContractualMeasurementConfigAuthorization(input: {
  request: ContractualMeasurementConfigRequest;
  requestSha256: string;
  authorizationId: string;
  owner: string;
}) {
  if (!input.authorizationId.trim() || !input.owner.trim()) throw new Error("contractual_measurement_config_authorization_identity");
  const requestBytes = `${canonical(input.request)}\n`;
  if (hash(requestBytes) !== input.requestSha256) throw new Error("contractual_measurement_config_request_sha256");
  const authorization: ContractualMeasurementConfigAuthorization = { schemaVersion: 1,
    kind: "CONVERTA_CONTRACTUAL_MEASUREMENT_CONFIG_AUTHORIZE_ONCE_V1", decision: "AUTHORIZE_ONCE",
    action: input.request.action, clientId: input.request.clientId, requestSha256: input.requestSha256,
    authorizationId: input.authorizationId.trim(), owner: input.owner.trim() };
  const bytes = `${canonical(authorization)}\n`;
  return { authorization, bytes, sha256: hash(bytes) };
}

export async function consumeContractualMeasurementConfigRequest(input: {
  prisma: PrismaClient;
  request: ContractualMeasurementConfigRequest;
  requestSha256: string;
  authorization: ContractualMeasurementConfigAuthorization;
  authorizationSha256: string;
}) {
  if (input.request.schemaVersion !== 2 || input.request.kind !== "CONVERTA_CONTRACTUAL_MEASUREMENT_CONFIG_V2" ||
      !["INITIALIZE", "UPDATE_OPEN", "CLOSE_COMPETENCE", "RECTIFY_CLOSED"].includes(input.request.action) || !input.request.clientId) {
    throw new Error("contractual_measurement_config_request_contract");
  }
  if (input.authorization.schemaVersion !== 1 ||
      input.authorization.kind !== "CONVERTA_CONTRACTUAL_MEASUREMENT_CONFIG_AUTHORIZE_ONCE_V1" ||
      !input.authorization.authorizationId.trim() || !input.authorization.owner.trim()) {
    throw new Error("contractual_measurement_config_authorization_contract");
  }
  const requestBytes = `${canonical(input.request)}\n`;
  if (hash(requestBytes) !== input.requestSha256) throw new Error("contractual_measurement_config_request_sha256");
  const authorizationBytes = `${canonical(input.authorization)}\n`;
  if (hash(authorizationBytes) !== input.authorizationSha256) throw new Error("contractual_measurement_config_authorization_sha256");
  if (input.authorization.decision !== "AUTHORIZE_ONCE" || input.authorization.requestSha256 !== input.requestSha256 ||
      input.authorization.clientId !== input.request.clientId || input.authorization.action !== input.request.action) {
    throw new Error("contractual_measurement_config_authorization_binding");
  }
  return withLockedTenantOperationalConfig(input.prisma, input.request.clientId, async (tx) => {
    const current = await tx.tenantOperationalConfig.findUniqueOrThrow({ where: { clientId: input.request.clientId },
      select: { config: true } });
    if (hash(canonical(current.config)) !== input.request.expectedCurrentConfigSha256) {
      throw new Error("contractual_measurement_config_request_stale");
    }
    const currentObject = record(current.config);
    const receipts = Array.isArray(currentObject.contractualMeasurementConfigReceipts)
      ? currentObject.contractualMeasurementConfigReceipts as Array<Record<string, unknown>> : [];
    if (receipts.some((item) => item.requestSha256 === input.requestSha256 ||
      item.authorizationId === input.authorization.authorizationId)) throw new Error("contractual_measurement_config_authorization_consumed");
    const currentRead = readContractualMeasurementConfig(currentObject);
    const next = { ...currentObject, contractualMeasurement: input.request.contractualMeasurement };
    const nextRead = readContractualMeasurementConfig(next);
    if (nextRead.state !== "valid") throw new Error("contractual_measurement_config_request_invalid");
    const before = closureAuthorities(currentObject), after = closureAuthorities(next);
    if (input.request.action === "INITIALIZE" && currentRead.state !== "absent") {
      throw new Error("contractual_measurement_config_initialize_existing");
    }
    if (input.request.action === "UPDATE_OPEN" && (currentRead.state !== "valid" || canonical(before) !== canonical(after))) {
      throw new Error("contractual_measurement_config_closed_competence_immutable");
    }
    if (input.request.action === "UPDATE_OPEN" && currentRead.state === "valid" && currentRead.config.closedCompetencies.length &&
      currentRead.config.timezone !== nextRead.config.timezone) throw new Error("contractual_measurement_config_closed_timezone_immutable");
    if (input.request.action === "CLOSE_COMPETENCE") {
      const evidence = input.request.closureEvidence;
      const prior = currentRead.state === "valid" ? currentRead.config.closedCompetencies : [];
      const added = nextRead.config.closedCompetencies.filter((item) => !before.includes(item.authoritySha256));
      const preserved = prior.every((item) => nextRead.config.closedCompetencies.some((nextItem) =>
        nextItem.authoritySha256 === item.authoritySha256 && canonical(nextItem) === canonical(item)));
      const currentOpenAuthority = currentRead.state === "valid" ? { ...currentRead.config, closedCompetencies: [] } : null;
      const nextOpenAuthority = { ...nextRead.config, closedCompetencies: [] };
      if (currentRead.state !== "valid" || !evidence || !preserved || added.length !== 1 ||
          after.length !== before.length + 1 || added[0].month !== evidence.month ||
          added[0].authoritySha256 !== evidence.closureAuthoritySha256 ||
          evidence.clientId !== input.request.clientId ||
          evidence.reportScope !== "monthly_unfiltered" ||
          added[0].prices.authoritySha256 !== evidence.priceAuthoritySha256 ||
          hash(`${canonical(calculateContractualFinancial(added[0].prices, added[0].receptiveSessions,
            added[0].utilityMessages))}\n`) !== evidence.financialSha256 ||
          canonical(currentOpenAuthority) !== canonical(nextOpenAuthority) ||
          !/^[a-f0-9]{64}$/.test(evidence.reportSha256)) {
        throw new Error("contractual_measurement_config_close_competence_authority");
      }
    }
    if (input.request.action === "RECTIFY_CLOSED") {
      const removed = before.filter((sha) => !after.includes(sha));
      if (currentRead.state !== "valid" || canonical(before) === canonical(after) ||
          canonical(input.request.supersededClosureAuthorities) !== canonical(removed)) {
        throw new Error("contractual_measurement_config_rectification_authority");
      }
    } else if (input.request.supersededClosureAuthorities.length) {
      throw new Error("contractual_measurement_config_unexpected_supersession");
    }
    const receipt = { schemaVersion: 1, kind: "CONVERTA_CONTRACTUAL_MEASUREMENT_CONFIG_CONSUMED_V1",
      requestSha256: input.requestSha256, authorizationSha256: input.authorizationSha256,
      authorizationId: input.authorization.authorizationId, action: input.request.action,
      previousClosureAuthorities: before, resultingClosureAuthorities: after,
      closureReportSha256: input.request.closureEvidence?.reportSha256 ?? null,
      supersededClosures: input.request.action === "RECTIFY_CLOSED" && currentRead.state === "valid"
        ? currentRead.config.closedCompetencies.filter((item) => input.request.supersededClosureAuthorities
          .includes(item.authoritySha256)) : [] };
    const finalConfig = { ...next, contractualMeasurementConfigReceipts: [...receipts, receipt] };
    await tx.tenantOperationalConfig.update({ where: { clientId: input.request.clientId },
      data: { config: finalConfig as Prisma.InputJsonValue } });
    const readback = await tx.tenantOperationalConfig.findUniqueOrThrow({ where: { clientId: input.request.clientId },
      select: { config: true } });
    if (hash(canonical(readback.config)) !== hash(canonical(finalConfig))) throw new Error("contractual_measurement_config_readback");
    return { ok: true as const, requestSha256: input.requestSha256, authorizationSha256: input.authorizationSha256,
      resultingConfigSha256: hash(canonical(finalConfig)), receiptSha256: hash(`${canonical(receipt)}\n`),
      preservedKeys: Object.keys(currentObject).filter((key) => !["contractualMeasurement", "contractualMeasurementConfigReceipts"].includes(key)).sort() };
  }, { createIfMissing: false, onMissing: () => { throw new Error("contractual_measurement_config_target_missing"); } });
}
