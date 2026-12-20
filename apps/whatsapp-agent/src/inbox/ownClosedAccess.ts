import type { PrismaClient } from "@prisma/client";
import { getActiveServiceCycle, getLastClosedServiceCycle } from "../conversation/serviceCycle.js";
import { resolveAllowAgentOwnClosedConversations } from "../config/tenantOperationalConfig.js";

import { getUserDepartmentMemberships } from "../users/departmentMemberships.js";

type ClosedState = { status?: string | null; closedAt?: string | Date | null; answers?: unknown };
export type ClosedAccessCandidate = { id: string; state: ClosedState | null | undefined };

export type AuthenticatedClosedConversationAuthority = {
  conversationId: string;
  cycleId: string;
  protocol: string;
  closedAt: Date;
  assignedUserId: string | null;
  departmentId: string | null;
  queueId: string | null;
};

/**
 * A completed-service snapshot is historical evidence, not live operational state.
 * Authenticate it against the current terminal cycle before any caller uses it for
 * projection or authorization. The tenant predicate and bounded cycle batch prevent
 * cross-tenant reuse and N+1 reads.
 */
export async function loadAuthenticatedClosedConversationAuthorities(
  prisma: PrismaClient,
  params: {
    clientId: string;
    candidates: ClosedAccessCandidate[];
  }
): Promise<Map<string, AuthenticatedClosedConversationAuthority>> {
  const authenticated = new Map<string, AuthenticatedClosedConversationAuthority>();
  const terminalCandidates = params.candidates.flatMap(({ id, state }) => {
    if (!id || state?.status !== "CLOSED" || getActiveServiceCycle(state)) return [];
    const cycle = getLastClosedServiceCycle(state);
    if (!cycle || !state.closedAt || Date.parse(cycle.closedAt) !== new Date(state.closedAt).getTime()) return [];
    return [{ id, cycle }];
  });
  if (!terminalCandidates.length) return authenticated;

  const snapshots = await prisma.completedServiceSnapshot.findMany({
    where: {
      clientId: params.clientId,
      cycleId: { in: terminalCandidates.map(({ cycle }) => cycle.cycleId) },
    },
    select: {
      conversationId: true,
      cycleId: true,
      protocol: true,
      closedAt: true,
      assignedUserId: true,
      departmentId: true,
      queueId: true,
    },
  });
  const snapshotByCycle = new Map(snapshots.map((snapshot) => [snapshot.cycleId, snapshot]));
  for (const { id, cycle } of terminalCandidates) {
    const snapshot = snapshotByCycle.get(cycle.cycleId);
    if (
      !snapshot ||
      snapshot.conversationId !== id ||
      snapshot.protocol !== cycle.protocol ||
      snapshot.closedAt.getTime() !== Date.parse(cycle.closedAt)
    ) {
      continue;
    }
    authenticated.set(id, {
      conversationId: id,
      cycleId: snapshot.cycleId,
      protocol: snapshot.protocol,
      closedAt: snapshot.closedAt,
      assignedUserId: snapshot.assignedUserId,
      departmentId: snapshot.departmentId,
      queueId: snapshot.queueId,
    });
  }
  return authenticated;
}

/** Snapshot proves ownership of this closure only. It never grants access to a new cycle. */
export async function loadOwnClosedConversationIds(prisma: PrismaClient, params: {
  clientId: string;
  userId: string;
  candidates: ClosedAccessCandidate[];
  enabled?: boolean;
  authenticatedAuthorities?: ReadonlyMap<string, AuthenticatedClosedConversationAuthority>;
}): Promise<Set<string>> {
  const allowed = new Set<string>();
  const enabled = params.enabled ?? await resolveAllowAgentOwnClosedConversations({ prisma, clientId: params.clientId });
  if (!enabled) return allowed;
  const authorities = params.authenticatedAuthorities ?? await loadAuthenticatedClosedConversationAuthorities(prisma, params);
  if (!authorities.size) return allowed;
  // Historical responsibility does not inherit the current assignee's department exemption.
  // Use the canonical membership/legacy fallback and the existing active-department contract.
  const memberships = await getUserDepartmentMemberships(prisma, { clientId: params.clientId, userId: params.userId });
  const departmentIds = new Set(memberships
    .filter(membership => membership.isActive && membership.departmentIsActive !== false)
    .map(membership => membership.departmentId));
  if (!departmentIds.size) return allowed;
  for (const authority of authorities.values()) {
    if (
      authority.assignedUserId === params.userId &&
      authority.departmentId &&
      departmentIds.has(authority.departmentId)
    ) {
      allowed.add(authority.conversationId);
    }
  }
  return allowed;
}
