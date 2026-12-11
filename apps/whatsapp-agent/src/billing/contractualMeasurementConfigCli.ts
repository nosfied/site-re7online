import crypto from "node:crypto";
import { constants as fsConstants, realpathSync } from "node:fs";
import fs from "node:fs/promises";
import path from "node:path";
import process from "node:process";
import { fileURLToPath } from "node:url";
import { PrismaClient } from "@prisma/client";
import { readAuthenticatedPrivateJsonDocument } from "../config/authenticatedPrivateJsonSource.js";
import { writeDurableExclusive } from "../inbox/readStateDurability.js";
import { buildContractualMeasurementReport } from "./contractualMeasurement.js";
import { canonical } from "./contractualMeasurementAuthority.js";
import {
  consumeContractualMeasurementConfigRequest,
  prepareContractualMeasurementConfigAuthorization,
  prepareContractualMeasurementConfigRequest,
  type ContractualMeasurementConfigAction,
  type ContractualMeasurementConfigAuthorization,
  type ContractualMeasurementConfigRequest,
} from "./contractualMeasurementConfigStore.js";

const INPUT_KIND = "CONVERTA_CONTRACTUAL_MEASUREMENT_OPERATION_INPUT_V1";
const RECEIPT_KIND = "CONVERTA_CONTRACTUAL_MEASUREMENT_OPERATION_RECEIPT_V1";
const SHA256 = /^[a-f0-9]{64}$/;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

type JsonRecord = Record<string, unknown>;
type Command = "prepare" | "consume" | "status";
type Options = {
  command: Command;
  tenantKey?: string;
  authority?: string;
  authoritySha256?: string;
  request?: string;
  requestSha256?: string;
  authorization?: string;
  authorizationSha256?: string;
  requestOutput?: string;
  receiptOutput?: string;
  apiRuntimePid?: number;
  apiRuntimeStartTicks?: string;
  isolatedTestDatabaseCurrentProcess: boolean;
  isolatedTestPublicationDelayMs?: number;
};
type OperationInput = {
  schemaVersion: 1;
  kind: typeof INPUT_KIND;
  action: ContractualMeasurementConfigAction;
  clientKey: string;
  contractualMeasurement: JsonRecord;
  supersededClosureAuthorities: string[];
  closureMonth: string | null;
};

const record = (value: unknown): JsonRecord => value && typeof value === "object" && !Array.isArray(value)
  ? value as JsonRecord : {};
const sha256 = (value: Buffer | string) => crypto.createHash("sha256").update(value).digest("hex");
const canonicalBytes = (value: unknown) => Buffer.from(`${canonical(value)}\n`, "utf8");

function fail(reason: string): never {
  throw new Error(reason);
}

function valueAfter(argv: string[], index: number, flag: string) {
  const value = argv[index + 1];
  if (!value || value.startsWith("--")) fail(`${flag}_requires_value`);
  return value;
}

function parseArgs(argv: string[]): Options {
  const command = argv[0] as Command;
  if (!(["prepare", "consume", "status"] as string[]).includes(command)) fail("command_invalid");
  const options: Options = { command, isolatedTestDatabaseCurrentProcess: false };
  for (let index = 1; index < argv.length; index += 1) {
    const flag = argv[index];
    if (flag === "--isolated-test-database-current-process") {
      options.isolatedTestDatabaseCurrentProcess = true;
      continue;
    }
    const value = valueAfter(argv, index, flag);
    index += 1;
    if (flag === "--tenant-key") options.tenantKey = value;
    else if (flag === "--authority") options.authority = value;
    else if (flag === "--authority-sha256") options.authoritySha256 = value.toLowerCase();
    else if (flag === "--request") options.request = value;
    else if (flag === "--request-sha256") options.requestSha256 = value.toLowerCase();
    else if (flag === "--authorization") options.authorization = value;
    else if (flag === "--authorization-sha256") options.authorizationSha256 = value.toLowerCase();
    else if (flag === "--request-output") options.requestOutput = value;
    else if (flag === "--receipt-output") options.receiptOutput = value;
    else if (flag === "--api-runtime-pid") options.apiRuntimePid = Number(value);
    else if (flag === "--api-runtime-start-ticks") options.apiRuntimeStartTicks = value;
    else if (flag === "--isolated-test-publication-delay-ms") options.isolatedTestPublicationDelayMs = Number(value);
    else fail(`flag_invalid:${flag}`);
  }
  const paths = [options.authority, options.request, options.authorization, options.requestOutput, options.receiptOutput]
    .filter((value): value is string => Boolean(value));
  if (paths.some((value) => !path.isAbsolute(value))) fail("path_must_be_absolute");
  for (const value of [options.authoritySha256, options.requestSha256, options.authorizationSha256].filter(Boolean)) {
    if (!SHA256.test(value!)) fail("sha256_invalid");
  }
  const runtimePair = options.apiRuntimePid !== undefined || options.apiRuntimeStartTicks !== undefined;
  if (runtimePair && (!Number.isSafeInteger(options.apiRuntimePid) || options.apiRuntimePid! <= 1 ||
      !/^\d+$/.test(options.apiRuntimeStartTicks ?? ""))) fail("api_runtime_identity_incomplete");
  if (!runtimePair && !options.isolatedTestDatabaseCurrentProcess) fail("api_runtime_identity_required");
  if (runtimePair && options.isolatedTestDatabaseCurrentProcess) fail("database_environment_source_ambiguous");
  if (options.isolatedTestPublicationDelayMs !== undefined &&
      (!options.isolatedTestDatabaseCurrentProcess || command !== "consume" ||
       !Number.isSafeInteger(options.isolatedTestPublicationDelayMs) || options.isolatedTestPublicationDelayMs < 1 ||
       options.isolatedTestPublicationDelayMs > 5_000)) fail("isolated_test_publication_delay_denied");
  if (command === "prepare" && (!options.tenantKey || !options.authority || !options.authoritySha256 ||
      !options.requestOutput || options.request || options.authorization || options.receiptOutput)) fail("prepare_arguments");
  if ((command === "consume" || command === "status") && (!options.request || !options.requestSha256 ||
      !options.authorization || !options.authorizationSha256 || !options.receiptOutput || options.authority ||
      options.requestOutput || options.tenantKey)) fail(`${command}_arguments`);
  return options;
}

function processStartTicks(raw: string) {
  const close = raw.lastIndexOf(")");
  const fields = raw.slice(close + 2).trim().split(/\s+/);
  if (close < 0 || fields.length < 20 || !/^\d+$/.test(fields[19])) fail("api_runtime_stat_invalid");
  return fields[19];
}

export function apiRuntimeCommandLineMatches(raw: Buffer, runtimeRoot: string, executable: string) {
  const entrypoints = ["dist/index.js", path.join(runtimeRoot, "dist/index.js"),
    path.join("/opt/re7online/current/api", "dist/index.js")];
  const launchers = [path.basename(executable), executable];
  const allowed = new Set([...entrypoints,
    ...entrypoints.flatMap((entrypoint) => launchers.map((launcher) => `${launcher} ${entrypoint}`))]);
  return raw.toString("utf8").split("\0").some((item) => allowed.has(item));
}

async function configureDatabaseEnvironment(options: Options) {
  if (options.isolatedTestDatabaseCurrentProcess) {
    const url = new URL(process.env.DATABASE_URL ?? "invalid:");
    const database = url.pathname.replace(/^\//, "");
    if (process.env.NODE_ENV !== "test" || !["127.0.0.1", "localhost"].includes(url.hostname) ||
        !/^re7_(?:config_persistence_ci|contractual_config_[a-z0-9_]+)$/.test(database)) {
      fail("isolated_test_database_environment_denied");
    }
    return;
  }
  const pid = options.apiRuntimePid!;
  const proc = `/proc/${pid}`;
  const info = await fs.lstat(proc);
  if (!info.isDirectory() || info.uid !== process.getuid?.()) fail("api_runtime_owner");
  const startTicks = processStartTicks(await fs.readFile(`${proc}/stat`, "utf8"));
  if (startTicks !== options.apiRuntimeStartTicks) fail("api_runtime_start_ticks");
  const modulePath = fileURLToPath(import.meta.url);
  const applicationRoot = path.resolve(path.dirname(modulePath), "../..");
  const [expectedRoot, runtimeRoot, executable, ownExecutable, commandLine] = await Promise.all([
    fs.realpath(applicationRoot), fs.realpath(`${proc}/cwd`), fs.realpath(`${proc}/exe`), fs.realpath(process.execPath),
    fs.readFile(`${proc}/cmdline`),
  ]);
  if (runtimeRoot !== expectedRoot || executable !== ownExecutable ||
      !apiRuntimeCommandLineMatches(commandLine, runtimeRoot, executable)) {
    fail("api_runtime_identity");
  }
  const handle = await fs.open(`${proc}/environ`, fsConstants.O_RDONLY | fsConstants.O_NOFOLLOW);
  try {
    const values = (await handle.readFile()).toString("utf8").split("\0");
    const databaseEntries = values.filter((item) => item.startsWith("DATABASE_URL="));
    if (databaseEntries.length !== 1 || !databaseEntries[0].slice("DATABASE_URL=".length)) fail("api_runtime_database_environment");
    process.env.DATABASE_URL = databaseEntries[0].slice("DATABASE_URL=".length);
  } finally {
    await handle.close();
  }
}

async function privateParent(output: string) {
  const parent = path.dirname(output);
  const info = await fs.lstat(parent);
  if (!info.isDirectory() || info.isSymbolicLink() || info.uid !== process.getuid?.() ||
      info.gid !== process.getgid?.() || (info.mode & 0o777) !== 0o700 || info.nlink < 2) fail("output_parent_identity");
}

async function authenticateExclusiveOutputDestination(output: string) {
  await privateParent(output);
  let exists = false;
  try {
    await fs.lstat(output);
    exists = true;
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== "ENOENT") throw error;
  }
  if (exists) fail("receipt_output_not_exclusive");
}

async function readCanonicalPrivate<T>(source: string, expectedSha256: string): Promise<T> {
  const document = await readAuthenticatedPrivateJsonDocument<T>({ source, expectedSha256 });
  if (document.gid !== process.getgid?.() || document.mode !== 0o600 ||
      !document.bytes.equals(canonicalBytes(document.value))) fail("source_not_canonical");
  return document.value;
}

async function publishExclusive(output: string, value: unknown) {
  await privateParent(output);
  const bytes = canonicalBytes(value);
  await writeDurableExclusive(output, bytes.toString("utf8"));
  const result = await readAuthenticatedPrivateJsonDocument<unknown>({ source: output, expectedSha256: sha256(bytes) });
  if (result.gid !== process.getgid?.() || result.mode !== 0o600 || !result.bytes.equals(bytes)) fail("output_readback");
  return sha256(bytes);
}

async function publishOrAuthenticate(output: string, value: unknown) {
  const bytes = canonicalBytes(value);
  try {
    return await publishExclusive(output, value);
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== "EEXIST") throw error;
    const current = await readAuthenticatedPrivateJsonDocument<unknown>({ source: output, expectedSha256: sha256(bytes) });
    if (current.gid !== process.getgid?.() || current.mode !== 0o600 || !current.bytes.equals(bytes)) {
      fail("receipt_output_conflict");
    }
    return sha256(bytes);
  }
}

function validateOperationInput(value: unknown): OperationInput {
  const input = record(value);
  const required = ["schemaVersion", "kind", "action", "clientKey", "contractualMeasurement",
    "supersededClosureAuthorities", "closureMonth"].sort();
  if (canonical(Object.keys(input).sort()) !== canonical(required) || input.schemaVersion !== 1 || input.kind !== INPUT_KIND ||
      !["INITIALIZE", "UPDATE_OPEN", "CLOSE_COMPETENCE", "RECTIFY_CLOSED"].includes(String(input.action)) ||
      typeof input.clientKey !== "string" || !/^[a-z0-9][a-z0-9-]{1,79}$/.test(input.clientKey) ||
      !input.contractualMeasurement || typeof input.contractualMeasurement !== "object" ||
      Array.isArray(input.contractualMeasurement) || !Array.isArray(input.supersededClosureAuthorities) ||
      !input.supersededClosureAuthorities.every((item) => typeof item === "string" && SHA256.test(item)) ||
      !(input.closureMonth === null || (typeof input.closureMonth === "string" && /^\d{4}-(0[1-9]|1[0-2])$/.test(input.closureMonth)))) {
    fail("operation_input_contract");
  }
  if ((input.action === "CLOSE_COMPETENCE") !== (input.closureMonth !== null)) fail("operation_input_closure_month");
  if (input.action !== "RECTIFY_CLOSED" && input.supersededClosureAuthorities.length) fail("operation_input_supersession");
  return input as OperationInput;
}

async function resolveTenant(prisma: PrismaClient, clientKey: string) {
  const client = await prisma.client.findUnique({ where: { clientKey }, select: { id: true } });
  if (!client) fail("tenant_not_found");
  const row = await prisma.tenantOperationalConfig.findUnique({ where: { clientId: client.id }, select: { config: true } });
  if (!row) fail("contractual_measurement_config_target_missing");
  return { clientId: client.id, currentConfig: row.config };
}

function validateRequestIdentity(request: ContractualMeasurementConfigRequest) {
  const required = ["schemaVersion", "kind", "action", "clientId", "expectedCurrentConfigSha256",
    "contractualMeasurement", "supersededClosureAuthorities", "closureEvidence"].sort();
  if (canonical(Object.keys(record(request)).sort()) !== canonical(required) || request.schemaVersion !== 2 ||
      request.kind !== "CONVERTA_CONTRACTUAL_MEASUREMENT_CONFIG_V2" ||
      !["INITIALIZE", "UPDATE_OPEN", "CLOSE_COMPETENCE", "RECTIFY_CLOSED"].includes(request.action) ||
      !UUID.test(request.clientId) || !SHA256.test(request.expectedCurrentConfigSha256) ||
      !request.contractualMeasurement || typeof request.contractualMeasurement !== "object" ||
      Array.isArray(request.contractualMeasurement) || !Array.isArray(request.supersededClosureAuthorities) ||
      !request.supersededClosureAuthorities.every((item) => SHA256.test(item)) ||
      !(request.closureEvidence === null || (typeof request.closureEvidence === "object" && request.closureEvidence))) {
    fail("request_contract");
  }
}

async function authenticatedRequest(options: Options) {
  const request = await readCanonicalPrivate<ContractualMeasurementConfigRequest>(options.request!, options.requestSha256!);
  validateRequestIdentity(request);
  return request;
}

async function authenticatedAuthorization(options: Options, request: ContractualMeasurementConfigRequest) {
  const authorization = await readCanonicalPrivate<ContractualMeasurementConfigAuthorization>(
    options.authorization!, options.authorizationSha256!);
  const reproduced = prepareContractualMeasurementConfigAuthorization({ request, requestSha256: options.requestSha256!,
    authorizationId: authorization.authorizationId, owner: authorization.owner });
  if (reproduced.sha256 !== options.authorizationSha256 || canonical(reproduced.authorization) !== canonical(authorization)) {
    fail("authorization_not_canonical_or_bound");
  }
  return authorization;
}

function persistedReceipt(config: unknown, requestSha256: string) {
  const rows = record(config).contractualMeasurementConfigReceipts;
  const matches = Array.isArray(rows) ? rows.filter((item) => record(item).requestSha256 === requestSha256) : [];
  if (matches.length > 1) fail("persisted_receipt_ambiguous");
  return matches[0] ? record(matches[0]) : null;
}

function externalReceipt(receipt: JsonRecord, request: ContractualMeasurementConfigRequest) {
  return { schemaVersion: 1, kind: RECEIPT_KIND, state: "CONSUMED", requestSha256: receipt.requestSha256,
    authorizationSha256: receipt.authorizationSha256, authorizationId: receipt.authorizationId,
    action: receipt.action, clientId: request.clientId, persistedReceipt: receipt,
    persistedReceiptSha256: sha256(canonicalBytes(receipt)) };
}

async function readPersistedReceipt(prisma: PrismaClient, request: ContractualMeasurementConfigRequest) {
  const row = await prisma.tenantOperationalConfig.findUniqueOrThrow({ where: { clientId: request.clientId },
    select: { config: true } });
  return { config: row.config, receipt: persistedReceipt(row.config, sha256(canonicalBytes(request))) };
}

async function prepare(prisma: PrismaClient, options: Options) {
  const source = validateOperationInput(await readCanonicalPrivate<unknown>(options.authority!, options.authoritySha256!));
  if (source.clientKey !== options.tenantKey) fail("operation_input_tenant_binding");
  const tenant = await resolveTenant(prisma, options.tenantKey!);
  const closureReport = source.action === "CLOSE_COMPETENCE"
    ? await buildContractualMeasurementReport({ prisma, clientId: tenant.clientId, tenantKey: source.clientKey,
      month: source.closureMonth! }) : undefined;
  const prepared = prepareContractualMeasurementConfigRequest({ clientId: tenant.clientId, action: source.action,
    currentConfig: tenant.currentConfig, contractualMeasurement: source.contractualMeasurement,
    supersededClosureAuthorities: source.supersededClosureAuthorities, closureReport });
  const publishedSha256 = await publishExclusive(options.requestOutput!, prepared.request);
  if (publishedSha256 !== prepared.sha256) fail("request_output_sha256");
  return { state: "REQUEST_PREPARED", action: source.action, requestSha256: prepared.sha256 };
}

async function consume(prisma: PrismaClient, options: Options) {
  const request = await authenticatedRequest(options);
  const authorization = await authenticatedAuthorization(options, request);
  await authenticateExclusiveOutputDestination(options.receiptOutput!);
  const before = await readPersistedReceipt(prisma, request);
  if (before.receipt) fail("operation_already_consumed_use_status");
  const consumed = await consumeContractualMeasurementConfigRequest({ prisma, request,
    requestSha256: options.requestSha256!, authorization, authorizationSha256: options.authorizationSha256! });
  const after = await readPersistedReceipt(prisma, request);
  if (!after.receipt || sha256(canonicalBytes(after.receipt)) !== consumed.receiptSha256) fail("persisted_receipt_readback");
  if (options.isolatedTestPublicationDelayMs !== undefined) {
    if (process.env.NODE_ENV !== "test") fail("isolated_test_publication_delay_denied");
    await new Promise((resolve) => setTimeout(resolve, options.isolatedTestPublicationDelayMs));
  }
  const receiptOutputSha256 = await publishExclusive(options.receiptOutput!, externalReceipt(after.receipt, request));
  return { state: "CONSUMED", action: request.action, requestSha256: options.requestSha256!,
    authorizationSha256: options.authorizationSha256!, receiptOutputSha256 };
}

async function status(prisma: PrismaClient, options: Options) {
  const request = await authenticatedRequest(options);
  const authorization = await authenticatedAuthorization(options, request);
  const current = await readPersistedReceipt(prisma, request);
  if (!current.receipt) return { state: "NOT_CONSUMED", action: request.action, requestSha256: options.requestSha256! };
  if (current.receipt.authorizationSha256 !== options.authorizationSha256 ||
      current.receipt.authorizationId !== authorization.authorizationId || current.receipt.action !== request.action) {
    fail("persisted_receipt_authorization_binding");
  }
  const receiptOutputSha256 = await publishOrAuthenticate(options.receiptOutput!, externalReceipt(current.receipt, request));
  return { state: "CONSUMED", action: request.action, requestSha256: options.requestSha256!,
    authorizationSha256: options.authorizationSha256!, receiptOutputSha256 };
}

export async function main(argv = process.argv.slice(2)) {
  const options = parseArgs(argv);
  await configureDatabaseEnvironment(options);
  const prisma = new PrismaClient({ log: ["warn"] });
  try {
    const result = options.command === "prepare" ? await prepare(prisma, options)
      : options.command === "consume" ? await consume(prisma, options) : await status(prisma, options);
    process.stdout.write(`${JSON.stringify(result)}\n`);
  } finally {
    await prisma.$disconnect();
  }
}

let invoked = false;
try { invoked = Boolean(process.argv[1]) && realpathSync(path.resolve(process.argv[1]!)) === realpathSync(fileURLToPath(import.meta.url)); }
catch { invoked = false; }
function publicFailureReason(error: unknown) {
  const code = typeof error === "object" && error && "code" in error ? String((error as { code?: unknown }).code ?? "") : "";
  if (/^[A-Z][A-Z0-9_]+$/.test(code)) return `filesystem_${code}`;
  const message = error instanceof Error ? error.message : "";
  return /^[a-z0-9_:-]+$/.test(message) ? message : "operation_denied";
}
if (invoked) main().catch((error) => {
  process.stderr.write(`${JSON.stringify({ state: "DENIED", reason: publicFailureReason(error) })}\n`);
  process.exitCode = 1;
});
