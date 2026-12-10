import crypto from "node:crypto";

type JsonRecord = Record<string, unknown>;

export type ContractualPrices = {
  authorityId: string;
  authoritySha256: string;
  effectiveFrom: string;
  effectiveTo: string | null;
  currency: string;
  monthlyLicense: string;
  receptiveSessionUnitPrice: string;
  utilityMessageUnitPrice: string;
};

export type ClosedContractualCompetence = {
  month: string;
  closedAt: string;
  authorityId: string;
  authoritySha256: string;
  sessionRule: "historical_fixed_anchor" | "rolling_24h";
  receptiveSessions: number;
  utilityMessages: number;
  campaignBreakdown: Array<{
    campaignId: string; campaignName: string; template: string; category: string | null;
    processed: number; sent: number; delivered: number; read: number; failed: number;
    rejected: number; blocked: number; optOut: number; billableDelivered: number;
  }>;
  prices: ContractualPrices;
};

export type ContractualMeasurementConfig = {
  schemaVersion: 2;
  timezone: string;
  rollingEffectiveMonth: string;
  coverage: {
    inboundCompleteFrom: string;
    sessionBoundaryProvenAt: string;
    deliveryEventsCompleteFrom: string;
  };
  pricePeriods: ContractualPrices[];
  closedCompetencies: ClosedContractualCompetence[];
};

export type ContractualConfigRead =
  | { state: "absent" }
  | { state: "invalid"; reasons: string[] }
  | { state: "valid"; config: ContractualMeasurementConfig; compatibility: "schema_2" | "schema_1" };

const record = (value: unknown): JsonRecord => value && typeof value === "object" && !Array.isArray(value)
  ? value as JsonRecord : {};
const text = (value: unknown) => typeof value === "string" ? value.trim() : "";
const month = (value: unknown): value is string => typeof value === "string" && /^\d{4}-(0[1-9]|1[0-2])$/.test(value);
const decimal = (value: unknown) => typeof value === "string" && /^\d{1,12}(?:\.\d{1,7})?$/.test(value);
const sha = (value: unknown) => crypto.createHash("sha256").update(canonical(value)).digest("hex");

export function canonical(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(canonical).join(",")}]`;
  if (value && typeof value === "object") {
    const source = value as JsonRecord;
    return `{${Object.keys(source).sort().map((key) => `${JSON.stringify(key)}:${canonical(source[key])}`).join(",")}}`;
  }
  return JSON.stringify(value);
}

function validTimezone(value: string) {
  try { new Intl.DateTimeFormat("en-CA", { timeZone: value }).format(new Date()); return true; } catch { return false; }
}

function pricePayload(value: Omit<ContractualPrices, "authoritySha256">) {
  return { authorityId: value.authorityId, effectiveFrom: value.effectiveFrom, effectiveTo: value.effectiveTo,
    currency: value.currency, monthlyLicense: value.monthlyLicense,
    receptiveSessionUnitPrice: value.receptiveSessionUnitPrice, utilityMessageUnitPrice: value.utilityMessageUnitPrice };
}

export function contractualPriceAuthoritySha256(value: Omit<ContractualPrices, "authoritySha256">) {
  return sha(pricePayload(value));
}

function closurePayload(value: Omit<ClosedContractualCompetence, "authoritySha256">) {
  return { month: value.month, closedAt: value.closedAt, authorityId: value.authorityId,
    sessionRule: value.sessionRule, receptiveSessions: value.receptiveSessions,
    utilityMessages: value.utilityMessages, campaignBreakdown: value.campaignBreakdown, prices: value.prices };
}

export function contractualClosureAuthoritySha256(value: Omit<ClosedContractualCompetence, "authoritySha256">) {
  return sha(closurePayload(value));
}

function readPrice(value: unknown, reasons: string[], path: string): ContractualPrices | null {
  const source = record(value);
  const effectiveTo = source.effectiveTo === null ? null : text(source.effectiveTo);
  const candidate: ContractualPrices = {
    authorityId: text(source.authorityId), authoritySha256: text(source.authoritySha256),
    effectiveFrom: text(source.effectiveFrom), effectiveTo,
    currency: text(source.currency).toUpperCase(), monthlyLicense: text(source.monthlyLicense),
    receptiveSessionUnitPrice: text(source.receptiveSessionUnitPrice),
    utilityMessageUnitPrice: text(source.utilityMessageUnitPrice),
  };
  if (!candidate.authorityId || !month(candidate.effectiveFrom) || (effectiveTo !== null && !month(effectiveTo)) ||
      (effectiveTo !== null && effectiveTo < candidate.effectiveFrom) || !candidate.currency ||
      !decimal(candidate.monthlyLicense) || !decimal(candidate.receptiveSessionUnitPrice) ||
      !decimal(candidate.utilityMessageUnitPrice)) {
    reasons.push(`${path}:schema`); return null;
  }
  const { authoritySha256: _authoritySha256, ...payload } = candidate;
  const expected = contractualPriceAuthoritySha256(payload);
  if (candidate.authoritySha256 !== expected) { reasons.push(`${path}:sha256`); return null; }
  return candidate;
}

function normalizeIso(value: unknown) {
  const parsed = Date.parse(text(value));
  return Number.isFinite(parsed) ? new Date(parsed).toISOString() : null;
}

export function readContractualMeasurementConfig(value: unknown): ContractualConfigRead {
  const root = record(value);
  if (!("contractualMeasurement" in root)) return { state: "absent" };
  const source = record(root.contractualMeasurement);
  const reasons: string[] = [];
  if (source.schemaVersion === 1) {
    const timezone = text(source.timezone);
    const effective = source.rollingEffectiveMonth;
    const evidence = normalizeIso(source.evidenceCompleteFrom);
    if (!validTimezone(timezone) || !month(effective) || !evidence || !text(source.currency) ||
        !decimal(source.monthlyLicense) || !decimal(source.receptiveSessionUnitPrice) ||
        !decimal(source.utilityMessageUnitPrice)) return { state: "invalid", reasons: ["schema_1:invalid"] };
    const payload = { authorityId: "legacy-schema-1", effectiveFrom: effective, effectiveTo: null,
      currency: text(source.currency).toUpperCase(), monthlyLicense: text(source.monthlyLicense),
      receptiveSessionUnitPrice: text(source.receptiveSessionUnitPrice), utilityMessageUnitPrice: text(source.utilityMessageUnitPrice) };
    const prices: ContractualPrices = { ...payload, authoritySha256: contractualPriceAuthoritySha256(payload) };
    return { state: "valid", compatibility: "schema_1", config: { schemaVersion: 2, timezone,
      rollingEffectiveMonth: effective, coverage: { inboundCompleteFrom: evidence,
        sessionBoundaryProvenAt: evidence, deliveryEventsCompleteFrom: evidence },
      pricePeriods: [prices], closedCompetencies: [] } };
  }
  if (source.schemaVersion !== 2) return { state: "invalid", reasons: ["schemaVersion"] };
  const timezone = text(source.timezone);
  const rollingEffectiveMonth = source.rollingEffectiveMonth;
  const coverageSource = record(source.coverage);
  const inboundCompleteFrom = normalizeIso(coverageSource.inboundCompleteFrom);
  const sessionBoundaryProvenAt = normalizeIso(coverageSource.sessionBoundaryProvenAt);
  const deliveryEventsCompleteFrom = normalizeIso(coverageSource.deliveryEventsCompleteFrom);
  if (!validTimezone(timezone)) reasons.push("timezone");
  if (!month(rollingEffectiveMonth)) reasons.push("rollingEffectiveMonth");
  if (!inboundCompleteFrom || !sessionBoundaryProvenAt || !deliveryEventsCompleteFrom ||
      (inboundCompleteFrom && sessionBoundaryProvenAt && sessionBoundaryProvenAt < inboundCompleteFrom)) reasons.push("coverage");
  const prices = Array.isArray(source.pricePeriods)
    ? source.pricePeriods.map((item, index) => readPrice(item, reasons, `pricePeriods[${index}]`)).filter(Boolean) as ContractualPrices[] : [];
  if (!prices.length) reasons.push("pricePeriods");
  const closedCompetencies: ClosedContractualCompetence[] = [];
  if (!Array.isArray(source.closedCompetencies)) reasons.push("closedCompetencies");
  else source.closedCompetencies.forEach((item, index) => {
    const row = record(item);
    const pricesValue = readPrice(row.prices, reasons, `closedCompetencies[${index}].prices`);
    const closedAt = normalizeIso(row.closedAt);
    const campaignBreakdown = Array.isArray(row.campaignBreakdown) ? row.campaignBreakdown.map((item) => {
      const value = record(item);
      return { campaignId: text(value.campaignId), campaignName: text(value.campaignName), template: text(value.template),
        category: value.category === null ? null : text(value.category), processed: value.processed as number,
        sent: value.sent as number, delivered: value.delivered as number, read: value.read as number,
        failed: value.failed as number, rejected: value.rejected as number, blocked: value.blocked as number,
        optOut: value.optOut as number, billableDelivered: value.billableDelivered as number };
    }) : [];
    const validBreakdown = campaignBreakdown.every((entry) => entry.campaignId && entry.campaignName && entry.template &&
      [entry.processed, entry.sent, entry.delivered, entry.read, entry.failed, entry.rejected, entry.blocked,
        entry.optOut, entry.billableDelivered].every((number) => Number.isSafeInteger(number) && number >= 0));
    const candidate = pricesValue ? { month: text(row.month), closedAt: closedAt ?? "", authorityId: text(row.authorityId),
      authoritySha256: text(row.authoritySha256), sessionRule: row.sessionRule as ClosedContractualCompetence["sessionRule"],
      receptiveSessions: row.receptiveSessions as number, utilityMessages: row.utilityMessages as number,
      campaignBreakdown, prices: pricesValue } : null;
    if (!candidate || !month(candidate.month) || !candidate.closedAt || !candidate.authorityId ||
        !["historical_fixed_anchor", "rolling_24h"].includes(candidate.sessionRule) ||
        !Number.isSafeInteger(candidate.receptiveSessions) || candidate.receptiveSessions < 0 ||
        !Number.isSafeInteger(candidate.utilityMessages) || candidate.utilityMessages < 0 || !validBreakdown ||
        new Set(candidate.campaignBreakdown.map((entry) => entry.campaignId)).size !== candidate.campaignBreakdown.length ||
        candidate.campaignBreakdown.reduce((sum, entry) => sum + entry.billableDelivered, 0) !== candidate.utilityMessages) {
      reasons.push(`closedCompetencies[${index}]:schema`); return;
    }
    const { authoritySha256: _authoritySha256, ...payload } = candidate;
    const expected = contractualClosureAuthoritySha256(payload);
    if (candidate.authoritySha256 !== expected) { reasons.push(`closedCompetencies[${index}]:sha256`); return; }
    closedCompetencies.push(candidate);
  });
  if (new Set(closedCompetencies.map((item) => item.month)).size !== closedCompetencies.length) reasons.push("closedCompetencies:duplicate_month");
  if (reasons.length || !inboundCompleteFrom || !sessionBoundaryProvenAt || !deliveryEventsCompleteFrom || !month(rollingEffectiveMonth)) {
    return { state: "invalid", reasons: Array.from(new Set(reasons)) };
  }
  return { state: "valid", compatibility: "schema_2", config: { schemaVersion: 2, timezone, rollingEffectiveMonth,
    coverage: { inboundCompleteFrom, sessionBoundaryProvenAt, deliveryEventsCompleteFrom }, pricePeriods: prices, closedCompetencies } };
}

export function selectContractualPrices(config: ContractualMeasurementConfig, competence: string) {
  const matches = config.pricePeriods.filter((price) => price.effectiveFrom <= competence &&
    (price.effectiveTo === null || competence <= price.effectiveTo));
  return matches.length === 1 ? matches[0] : null;
}
