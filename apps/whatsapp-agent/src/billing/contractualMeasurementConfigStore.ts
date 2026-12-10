import crypto from "node:crypto";
import { Prisma, type PrismaClient } from "@prisma/client";
import { withLockedTenantOperationalConfig } from "../config/tenantOperationalConfigStore.js";
import { canonical, readContractualMeasurementConfig } from "./contractualMeasurementAuthority.js";

const hash = (value: string) => crypto.createHash("sha256").update(value).digest("hex");

export type ContractualMeasurementConfigRequest = {
  schemaVersion: 1;
  kind: "CONVERTA_CONTRACTUAL_MEASUREMENT_CONFIG_V1";
  clientId: string;
  authorizationId: string;
  expectedCurrentConfigSha256: string;
  contractualMeasurement: Record<string, unknown>;
};

/**
 * Internal producer only. No tenant-facing route consumes this request. It seals
 * the exact tenant, current JSON and replacement authority while leaving every
 * unrelated TenantOperationalConfig property untouched.
 */
export function prepareContractualMeasurementConfigRequest(input: {
  clientId: string;
  authorizationId: string;
  currentConfig: unknown;
  contractualMeasurement: Record<string, unknown>;
}) {
  const candidate = { contractualMeasurement: input.contractualMeasurement };
  const parsed = readContractualMeasurementConfig(candidate);
  if (parsed.state !== "valid") throw new Error("contractual_measurement_config_request_invalid");
  if (!input.clientId || !input.authorizationId) throw new Error("contractual_measurement_config_request_identity");
  const request: ContractualMeasurementConfigRequest = { schemaVersion: 1,
    kind: "CONVERTA_CONTRACTUAL_MEASUREMENT_CONFIG_V1", clientId: input.clientId,
    authorizationId: input.authorizationId,
    expectedCurrentConfigSha256: hash(canonical(input.currentConfig ?? {})),
    contractualMeasurement: input.contractualMeasurement };
  const bytes = `${canonical(request)}\n`;
  return { request, bytes, sha256: hash(bytes) };
}

export async function consumeContractualMeasurementConfigRequest(input: {
  prisma: PrismaClient;
  request: ContractualMeasurementConfigRequest;
  requestSha256: string;
}) {
  const bytes = `${canonical(input.request)}\n`;
  if (hash(bytes) !== input.requestSha256) throw new Error("contractual_measurement_config_request_sha256");
  return withLockedTenantOperationalConfig(input.prisma, input.request.clientId, async (tx) => {
    const current = await tx.tenantOperationalConfig.findUniqueOrThrow({ where: { clientId: input.request.clientId },
      select: { config: true } });
    if (hash(canonical(current.config)) !== input.request.expectedCurrentConfigSha256) {
      throw new Error("contractual_measurement_config_request_stale");
    }
    const currentObject = current.config && typeof current.config === "object" && !Array.isArray(current.config)
      ? current.config as Record<string, unknown> : {};
    const next = { ...currentObject, contractualMeasurement: input.request.contractualMeasurement };
    const validation = readContractualMeasurementConfig(next);
    if (validation.state !== "valid") throw new Error("contractual_measurement_config_request_invalid");
    await tx.tenantOperationalConfig.update({ where: { clientId: input.request.clientId },
      data: { config: next as Prisma.InputJsonValue } });
    return { ok: true as const, requestSha256: input.requestSha256,
      resultingConfigSha256: hash(canonical(next)), preservedKeys: Object.keys(currentObject)
        .filter((key) => key !== "contractualMeasurement").sort() };
  }, { createIfMissing: false, onMissing: () => { throw new Error("contractual_measurement_config_target_missing"); } });
}
