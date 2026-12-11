import assert from "node:assert/strict";
import crypto from "node:crypto";
import { execFile } from "node:child_process";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test, { after } from "node:test";
import { promisify } from "node:util";
import { PrismaClient, type Prisma } from "@prisma/client";
import { canonical, contractualClosureAuthoritySha256, contractualPriceAuthoritySha256 }
  from "./contractualMeasurementAuthority.js";
import { buildContractualMeasurementReport } from "./contractualMeasurement.js";
import { apiRuntimeCommandLineMatches } from "./contractualMeasurementConfigCli.js";
import { prepareContractualMeasurementConfigAuthorization,
  type ContractualMeasurementConfigAction, type ContractualMeasurementConfigRequest }
  from "./contractualMeasurementConfigStore.js";

const runFile = promisify(execFile);
const prisma = new PrismaClient();
after(() => prisma.$disconnect());
const cli = path.resolve("dist/billing/contractualMeasurementConfigCli.js");
const hash = (bytes: Buffer | string) => crypto.createHash("sha256").update(bytes).digest("hex");
const bytes = (value: unknown) => Buffer.from(`${canonical(value)}\n`, "utf8");

test("nominal API runtime identity accepts exact PM2 argv forms and rejects unrelated entrypoints", () => {
  const root = "/opt/re7online/releases/immutable-synthetic/api-runtime";
  assert.equal(apiRuntimeCommandLineMatches(Buffer.from("/usr/bin/node\0dist/index.js\0"), root, "/usr/bin/node"), true);
  assert.equal(apiRuntimeCommandLineMatches(
    Buffer.from("node /opt/re7online/current/api/dist/index.js\0"), root, "/usr/bin/node"), true);
  assert.equal(apiRuntimeCommandLineMatches(Buffer.from("node /tmp/untrusted/dist/index.js\0"), root, "/usr/bin/node"), false);
});

function price(authorityId: string, effectiveFrom: string, effectiveTo: string | null = null) {
  const value = { authorityId, effectiveFrom, effectiveTo, currency: "BRL", monthlyLicense: "10",
    receptiveSessionUnitPrice: "0.01", utilityMessageUnitPrice: "0.02" };
  return { ...value, authoritySha256: contractualPriceAuthoritySha256(value) };
}

function closedCompetence(authorityId: string) {
  const value = { month: "2026-09", closedAt: "2026-10-01T03:00:00.000Z", authorityId,
    sessionRule: "historical_fixed_anchor" as const, receptiveSessions: 0, utilityMessages: 0,
    campaignBreakdown: [], prices: price("test-price-2026-09", "2026-09", "2026-09") };
  return { ...value, authoritySha256: contractualClosureAuthoritySha256(value) };
}

function authority(action: ContractualMeasurementConfigAction, clientKey: string,
  contractualMeasurement: Record<string, unknown>, supersededClosureAuthorities: string[] = []) {
  return { schemaVersion: 1, kind: "CONVERTA_CONTRACTUAL_MEASUREMENT_OPERATION_INPUT_V1", action, clientKey,
    contractualMeasurement, supersededClosureAuthorities, closureMonth: action === "CLOSE_COMPETENCE" ? "2026-09" : null };
}

async function writePrivate(target: string, value: unknown) {
  const content = bytes(value);
  const handle = await fs.open(target, "wx", 0o600);
  try { await handle.writeFile(content); await handle.sync(); } finally { await handle.close(); }
  return hash(content);
}

async function runCli(args: string[], expectedFailure?: RegExp) {
  try {
    const result = await runFile(process.execPath, [cli, ...args, "--isolated-test-database-current-process"], {
      env: { ...process.env, NODE_ENV: "test" }, maxBuffer: 1024 * 1024,
    });
    if (expectedFailure) assert.fail(`expected CLI failure ${expectedFailure}, got ${result.stdout}`);
    return JSON.parse(result.stdout) as Record<string, unknown>;
  } catch (error) {
    if (!expectedFailure) throw error;
    const stderr = String((error as { stderr?: string }).stderr ?? "");
    assert.match(stderr, expectedFailure);
    return null;
  }
}

async function prepareAndConsume(input: ReturnType<typeof authority>, root: string, sequence: number, options?: {
  onPrepared?: () => Promise<void>; simulateExternalReceiptFailure?: boolean;
}) {
  const authorityPath = path.join(root, `${sequence}-authority.private.json`);
  const requestPath = path.join(root, `${sequence}-request.private.json`);
  const authorizationPath = path.join(root, `${sequence}-authorization.private.json`);
  const receiptPath = path.join(root, `${sequence}-receipt.private.json`);
  const authoritySha256 = await writePrivate(authorityPath, input);
  const prepared = await runCli(["prepare", "--tenant-key", input.clientKey, "--authority", authorityPath,
    "--authority-sha256", authoritySha256, "--request-output", requestPath]);
  assert.equal(prepared?.state, "REQUEST_PREPARED");
  const requestBytes = await fs.readFile(requestPath);
  const request = JSON.parse(requestBytes.toString("utf8")) as ContractualMeasurementConfigRequest;
  const requestSha256 = hash(requestBytes);
  assert.equal(requestSha256, prepared?.requestSha256);
  await options?.onPrepared?.();
  const authorization = prepareContractualMeasurementConfigAuthorization({ request, requestSha256,
    authorizationId: `synthetic-owner-${sequence}`, owner: "Synthetic CI Owner" });
  const authorizationSha256 = await writePrivate(authorizationPath, authorization.authorization);
  assert.equal(authorizationSha256, authorization.sha256);
  let consumed: Record<string, unknown> | null;
  if (options?.simulateExternalReceiptFailure) {
    const execution = runFile(process.execPath, [cli, "consume", "--request", requestPath,
      "--request-sha256", requestSha256, "--authorization", authorizationPath,
      "--authorization-sha256", authorizationSha256, "--receipt-output", receiptPath,
      "--isolated-test-publication-delay-ms", "1000", "--isolated-test-database-current-process"], {
      env: { ...process.env, NODE_ENV: "test" }, maxBuffer: 1024 * 1024,
    }).then((result) => ({ result, error: null }), (error: unknown) => ({ result: null, error }));
    const deadline = Date.now() + 5_000;
    let receiptPersisted = false;
    while (Date.now() < deadline) {
      const persisted = await prisma.tenantOperationalConfig.findUniqueOrThrow({ where: { clientId: request.clientId },
        select: { config: true } });
      const receipts = (persisted.config as Record<string, unknown>).contractualMeasurementConfigReceipts;
      if (Array.isArray(receipts) && receipts.some((item) =>
        (item as Record<string, unknown>).requestSha256 === requestSha256)) {
        receiptPersisted = true;
        break;
      }
      await new Promise((resolve) => setTimeout(resolve, 25));
    }
    assert.equal(receiptPersisted, true);
    await fs.chmod(root, 0o750);
    const outcome = await execution;
    await fs.chmod(root, 0o700);
    assert.equal(outcome.result, null);
    assert.match(String((outcome.error as { stderr?: string } | null)?.stderr ?? ""), /output_parent_identity/);
    await assert.rejects(fs.stat(receiptPath), /ENOENT/);
    consumed = await runCli(["status", "--request", requestPath, "--request-sha256", requestSha256,
      "--authorization", authorizationPath, "--authorization-sha256", authorizationSha256,
      "--receipt-output", receiptPath]);
  } else {
    consumed = await runCli(["consume", "--request", requestPath, "--request-sha256", requestSha256,
      "--authorization", authorizationPath, "--authorization-sha256", authorizationSha256,
      "--receipt-output", receiptPath]);
  }
  assert.equal(consumed?.state, "CONSUMED");
  return { requestPath, requestSha256, authorizationPath, authorizationSha256, receiptPath, consumed };
}

test("compiled operational entrypoint performs the four authorized actions durably in isolated PostgreSQL", async () => {
  const suffix = crypto.randomUUID().replace(/-/g, "").slice(0, 12);
  const clientKey = `contractual-cli-${suffix}`;
  const otherKey = `contractual-cli-other-${suffix}`;
  const root = await fs.mkdtemp(path.join(os.tmpdir(), "contractual-config-cli-"));
  await fs.chmod(root, 0o700);
  const baseMeasurement = { schemaVersion: 2, timezone: "America/Fortaleza", rollingEffectiveMonth: "2026-10",
    coverage: { inboundCompleteFrom: "2026-01-01T03:00:00.000Z",
      sessionBoundaryProvenAt: "2026-01-01T03:00:00.000Z", deliveryEventsCompleteFrom: "2026-01-01T03:00:00.000Z" },
    pricePeriods: [price("test-price-2026-09", "2026-09", "2026-09"),
      price("test-price-open", "2026-10")],
    closedCompetencies: [] as Array<ReturnType<typeof closedCompetence>> };
  const clients = await Promise.all([clientKey, otherKey].map((key) => prisma.client.create({
    data: { clientKey: key, name: `Synthetic ${key}` }, select: { id: true },
  })));
  await prisma.tenantOperationalConfig.createMany({ data: [
    { clientId: clients[0].id, config: { unrelatedAuthority: "preserve-me" } },
    { clientId: clients[1].id, config: { unrelatedAuthority: "other-tenant" } },
  ] as Prisma.TenantOperationalConfigCreateManyInput[] });
  try {
    const initialBefore = await prisma.tenantOperationalConfig.findUniqueOrThrow({ where: { clientId: clients[0].id } });
    const first = await prepareAndConsume(authority("INITIALIZE", clientKey, baseMeasurement), root, 1, {
      onPrepared: async () => {
        const afterPrepare = await prisma.tenantOperationalConfig.findUniqueOrThrow({ where: { clientId: clients[0].id } });
        assert.deepEqual(afterPrepare.config, initialBefore.config);
      },
    });
    assert.equal((await fs.stat(first.receiptPath)).mode & 0o777, 0o600);
    const initialized = await prisma.tenantOperationalConfig.findUniqueOrThrow({ where: { clientId: clients[0].id } });
    assert.equal((initialized.config as Record<string, unknown>).unrelatedAuthority, "preserve-me");
    assert.notDeepEqual(initialized.config, initialBefore.config);

    const updatedMeasurement = structuredClone(baseMeasurement);
    updatedMeasurement.rollingEffectiveMonth = "2026-11";
    updatedMeasurement.pricePeriods.push(price("test-price-next", "2026-11"));
    const second = await prepareAndConsume(authority("UPDATE_OPEN", clientKey, updatedMeasurement), root, 2,
      { simulateExternalReceiptFailure: true });

    const closure = closedCompetence("test-closure-original");
    const closedMeasurement = structuredClone(updatedMeasurement);
    closedMeasurement.closedCompetencies = [closure];
    await prepareAndConsume(authority("CLOSE_COMPETENCE", clientKey, closedMeasurement), root, 3);

    const replacement = closedCompetence("test-closure-rectified");
    const rectifiedMeasurement = structuredClone(updatedMeasurement);
    rectifiedMeasurement.closedCompetencies = [replacement];
    const fourth = await prepareAndConsume(authority("RECTIFY_CLOSED", clientKey, rectifiedMeasurement,
      [closure.authoritySha256]), root, 4);

    const statusOutput = path.join(root, "4-status-receipt.private.json");
    const status = await runCli(["status", "--request", fourth.requestPath, "--request-sha256", fourth.requestSha256,
      "--authorization", fourth.authorizationPath, "--authorization-sha256", fourth.authorizationSha256,
      "--receipt-output", statusOutput]);
    assert.equal(status?.state, "CONSUMED");
    assert.equal(status?.receiptOutputSha256, fourth.consumed?.receiptOutputSha256);
    const recalculated = await buildContractualMeasurementReport({ prisma, clientId: clients[0].id,
      tenantKey: clientKey, month: "2026-09" });
    assert.equal(recalculated.authority.competenceState, "closed");
    assert.equal(recalculated.authority.contractualEquivalence, "proven");
    const replayOutput = path.join(root, "2-replay.private.json");
    await runCli(["consume", "--request", second.requestPath, "--request-sha256", second.requestSha256,
      "--authorization", second.authorizationPath, "--authorization-sha256", second.authorizationSha256,
      "--receipt-output", replayOutput], /operation_already_consumed_use_status/);
    await assert.rejects(fs.stat(replayOutput), /ENOENT/);

    const current = await prisma.tenantOperationalConfig.findUniqueOrThrow({ where: { clientId: clients[0].id } });
    const currentObject = current.config as Record<string, unknown>;
    assert.equal(currentObject.unrelatedAuthority, "preserve-me");
    assert.equal((currentObject.contractualMeasurementConfigReceipts as unknown[]).length, 4);
    const other = await prisma.tenantOperationalConfig.findUniqueOrThrow({ where: { clientId: clients[1].id } });
    assert.deepEqual(other.config, { unrelatedAuthority: "other-tenant" });
  } finally {
    await prisma.client.deleteMany({ where: { id: { in: clients.map((item) => item.id) } } });
    await fs.rm(root, { recursive: true, force: true });
  }
});

test("compiled entrypoint denies noncanonical input, tenant mismatch and stale CAS without mutation", async () => {
  const suffix = crypto.randomUUID().replace(/-/g, "").slice(0, 12);
  const clientKey = `contractual-cli-negative-${suffix}`;
  const root = await fs.mkdtemp(path.join(os.tmpdir(), "contractual-config-cli-negative-"));
  await fs.chmod(root, 0o700);
  const client = await prisma.client.create({ data: { clientKey, name: `Synthetic ${clientKey}` }, select: { id: true } });
  await prisma.tenantOperationalConfig.create({ data: { clientId: client.id, config: { guard: "unchanged" } } });
  const measurement = { schemaVersion: 2, timezone: "America/Fortaleza", rollingEffectiveMonth: "2026-10",
    coverage: { inboundCompleteFrom: "2026-01-01T03:00:00.000Z",
      sessionBoundaryProvenAt: "2026-01-01T03:00:00.000Z", deliveryEventsCompleteFrom: "2026-01-01T03:00:00.000Z" },
    pricePeriods: [price("negative-price", "2026-10")], closedCompetencies: [] };
  try {
    const runtimeAlias = path.join(root, "contractual-measurement-cli.js");
    await fs.symlink(cli, runtimeAlias);
    await assert.rejects(runFile(process.execPath, [runtimeAlias, "invalid-command"], {
      env: { ...process.env, NODE_ENV: "test" },
    }), (error: unknown) => /command_invalid/.test(String((error as { stderr?: string }).stderr ?? "")));
    const badPath = path.join(root, "noncanonical.private.json");
    const badBytes = Buffer.from(JSON.stringify(authority("INITIALIZE", clientKey, measurement), null, 2));
    await fs.writeFile(badPath, badBytes, { mode: 0o600, flag: "wx" });
    await runCli(["prepare", "--tenant-key", clientKey, "--authority", badPath,
      "--authority-sha256", hash(badBytes), "--request-output", path.join(root, "bad-request.json")],
    /source_not_canonical/);

    const mismatchPath = path.join(root, "mismatch.private.json");
    const mismatchSha = await writePrivate(mismatchPath, authority("INITIALIZE", `${clientKey}-other`, measurement));
    await runCli(["prepare", "--tenant-key", clientKey, "--authority", mismatchPath,
      "--authority-sha256", mismatchSha, "--request-output", path.join(root, "mismatch-request.json")],
    /operation_input_tenant_binding/);

    const authorityPath = path.join(root, "stale-authority.private.json");
    const requestPath = path.join(root, "stale-request.private.json");
    const authoritySha = await writePrivate(authorityPath, authority("INITIALIZE", clientKey, measurement));
    await runCli(["prepare", "--tenant-key", clientKey, "--authority", authorityPath,
      "--authority-sha256", "0".repeat(64), "--request-output", path.join(root, "wrong-sha-request.json")],
    /source_sha256_mismatch/);
    await runCli(["prepare", "--tenant-key", clientKey, "--authority", authorityPath,
      "--authority-sha256", authoritySha, "--request-output", requestPath]);
    const requestBytes = await fs.readFile(requestPath);
    const request = JSON.parse(requestBytes.toString("utf8")) as ContractualMeasurementConfigRequest;
    const requestSha = hash(requestBytes);
    const auth = prepareContractualMeasurementConfigAuthorization({ request, requestSha256: requestSha,
      authorizationId: "synthetic-stale-owner", owner: "Synthetic CI Owner" });
    const authPath = path.join(root, "stale-authorization.private.json");
    const authSha = await writePrivate(authPath, auth.authorization);
    const beforeInvalidDestinations = await prisma.tenantOperationalConfig.findUniqueOrThrow({
      where: { clientId: client.id }, select: { config: true },
    });
    await runCli(["consume", "--request", requestPath, "--request-sha256", requestSha,
      "--authorization", authPath, "--authorization-sha256", authSha,
      "--receipt-output", path.join(root, "missing-parent", "receipt.private.json")], /filesystem_ENOENT/);
    const weakParent = path.join(root, "weak-parent");
    await fs.mkdir(weakParent, { mode: 0o755 });
    await runCli(["consume", "--request", requestPath, "--request-sha256", requestSha,
      "--authorization", authPath, "--authorization-sha256", authSha,
      "--receipt-output", path.join(weakParent, "receipt.private.json")], /output_parent_identity/);
    const occupiedReceipt = path.join(root, "occupied-receipt.private.json");
    await writePrivate(occupiedReceipt, { occupied: true });
    await runCli(["consume", "--request", requestPath, "--request-sha256", requestSha,
      "--authorization", authPath, "--authorization-sha256", authSha,
      "--receipt-output", occupiedReceipt], /receipt_output_not_exclusive/);
    const afterInvalidDestinations = await prisma.tenantOperationalConfig.findUniqueOrThrow({
      where: { clientId: client.id }, select: { config: true },
    });
    assert.deepEqual(afterInvalidDestinations.config, beforeInvalidDestinations.config);
    const divergent = { ...auth.authorization, clientId: crypto.randomUUID() };
    const divergentPath = path.join(root, "divergent-authorization.private.json");
    const divergentSha = await writePrivate(divergentPath, divergent);
    await runCli(["consume", "--request", requestPath, "--request-sha256", requestSha,
      "--authorization", divergentPath, "--authorization-sha256", divergentSha,
      "--receipt-output", path.join(root, "divergent-receipt.private.json")], /authorization_not_canonical_or_bound/);
    await prisma.tenantOperationalConfig.update({ where: { clientId: client.id },
      data: { config: { guard: "changed-after-prepare" } } });
    await runCli(["consume", "--request", requestPath, "--request-sha256", requestSha,
      "--authorization", authPath, "--authorization-sha256", auth.sha256,
      "--receipt-output", path.join(root, "stale-receipt.private.json")], /contractual_measurement_config_request_stale/);
    const current = await prisma.tenantOperationalConfig.findUniqueOrThrow({ where: { clientId: client.id } });
    assert.deepEqual(current.config, { guard: "changed-after-prepare" });
  } finally {
    await prisma.client.delete({ where: { id: client.id } });
    await fs.rm(root, { recursive: true, force: true });
  }
});
