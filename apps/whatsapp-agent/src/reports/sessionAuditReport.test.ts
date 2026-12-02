import assert from "node:assert/strict";
import test from "node:test";
import { buildSessionAuditReport, SessionAuditExportLimitError } from "./sessionAuditReport.js";

test("session CSV authority can read every row while list pagination remains explicit", async () => {
  const createdAt = new Date("2032-01-01T10:00:00.000Z");
  const rows = Array.from({ length: 137 }, (_, index) => ({
    id: `session-${index}`,
    userId: `user-${index}`,
    createdAt,
    expiresAt: new Date("2032-01-02T10:00:00.000Z"),
    lastSeenAt: createdAt,
    revokedAt: new Date("2032-01-01T11:00:00.000Z"),
    revokeReason: "logout",
    user: { id: `user-${index}`, name: `User ${index}`, role: "AGENT" },
  }));
  let findManyArgs: Record<string, unknown> | null = null;
  const prisma = {
    appAuthSession: {
      count: async () => rows.length,
      findMany: async (args: Record<string, unknown>) => {
        findManyArgs = args;
        return rows;
      },
    },
  };
  const report = await buildSessionAuditReport(prisma as never, {
    clientId: "tenant-a",
    from: new Date("2032-01-01T00:00:00.000Z"),
    to: new Date("2032-01-02T00:00:00.000Z"),
    exportAll: true,
  });
  assert.equal(report.total, 137);
  assert.equal(report.items.length, 137);
  assert.equal(report.totalPages, 1);
  assert.equal((findManyArgs as Record<string, unknown> | null)?.take, 5_001);
});

test("session CSV denies a recorte over the safe limit instead of returning a partial file", async () => {
  const createdAt = new Date("2032-01-01T10:00:00.000Z");
  const rows = Array.from({ length: 5_001 }, (_, index) => ({
    id: `session-${index}`, userId: `user-${index}`, createdAt,
    expiresAt: createdAt, lastSeenAt: createdAt, revokedAt: null, revokeReason: null,
    user: { id: `user-${index}`, name: `User ${index}`, role: "AGENT" },
  }));
  const prisma = { appAuthSession: { count: async () => rows.length, findMany: async () => rows } };
  await assert.rejects(
    buildSessionAuditReport(prisma as never, {
      clientId: "tenant-a", from: createdAt, to: createdAt, exportAll: true,
    }),
    SessionAuditExportLimitError
  );
});
