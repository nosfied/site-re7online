import { createHash } from "node:crypto";
import { ConversationState, FlowContext } from "../conversation/conversation.types.js";

export type ChatbotFlowMetadata = {
  context?: FlowContext;
  tags?: string[];
  departmentId?: string | null;
  queueId?: string | null;
  closedText?: string | null;
};

export type ChatbotMenuOption = Record<string, unknown> & ChatbotFlowMetadata & {
  label: string;
  next: string;
  visibilityCondition?: {
    departmentAvailability?: "OPEN" | "CLOSED" | "NO_SCHEDULE";
  };
};

export type ChatbotInvalidSelectionAction = Record<string, unknown> & ChatbotFlowMetadata & {
  action: "HANDOFF";
  text?: string;
  handoffSummary?: string;
};

export type ChatbotMenuNode = Record<string, unknown> & ChatbotFlowMetadata & {
  type: "menu";
  text: string;
  options: ChatbotMenuOption[];
  showBackCommand?: boolean;
  autoSelectSingleVisibleOption?: boolean;
  invalidSelectionAction?: ChatbotInvalidSelectionAction;
};

export type ChatbotTextNode = Record<string, unknown> & ChatbotFlowMetadata & {
  type: "text";
  text: string;
  next?: string;
  returnTo?: string;
};

export type ChatbotCaptureNode = Record<string, unknown> & ChatbotFlowMetadata & {
  type: "capture";
  text: string;
  field: string;
  validation?: "email" | "phone_br" | "non_empty";
  errorText?: string;
  next: string;
};

export type ChatbotHandoffNode = Record<string, unknown> & ChatbotFlowMetadata & {
  type: "handoff";
  text?: string;
  sendFeedback?: boolean;
  handoffSummary?: string;
};

export type ChatbotConsentNode = Record<string, unknown> & ChatbotFlowMetadata & {
  type: "consent";
  purpose: string;
  textVersion: string;
  message: string;
  acceptOption: string;
  declineOption?: string;
  invalidText?: string;
  onAccepted: string;
  onDeclined?: string;
};

export type ChatbotNode =
  | ChatbotMenuNode
  | ChatbotTextNode
  | ChatbotCaptureNode
  | ChatbotHandoffNode
  | ChatbotConsentNode;

export type ChatbotGlobalCommand = {
  command: string;
  action: "BACK" | "CLOSE_CONVERSATION";
  allowedModes?: Array<"BOT" | "HUMAN">;
};

export type ChatbotInactivityPolicy = {
  timeoutMinutes?: number;
  action?: "RESET_TO_ROOT" | "HANDOFF" | "CLOSE";
  resetAfterMinutes?: number;
};

export type ChatbotFlowDefinition = Record<string, unknown> & {
  start: string;
  nodes: Record<string, ChatbotNode>;
  globalCommands?: ChatbotGlobalCommand[];
  inactivityPolicy?: ChatbotInactivityPolicy;
};

export type ChatbotValidationResult =
  | {
      ok: true;
      definition: ChatbotFlowDefinition;
    }
  | {
      ok: false;
      code: "invalid_chatbot_definition";
      message: string;
    };

export type ChatbotExecutionResult = {
  handled: boolean;
  state: ConversationState;
  replyText?: string;
  pendingHandoff?: ChatbotPendingHandoff;
  events?: ChatbotExecutionEvent[];
  managementInteraction?: {
    inboundKind?: "consent_positive" | "consent_negative" | "consent_invalid";
    outboundKind?: "consent_prompt";
  };
};

export type ChatbotExecutionOptions = {
  departmentAvailabilityById?: Record<string, "OPEN" | "CLOSED" | "NO_SCHEDULE">;
};

export type ChatbotPendingHandoff = {
  feedbackText: string;
  summary: string;
  suggestedReply: string;
  tags: string[];
  nodeId: string;
  departmentId: string | null;
  queueId: string | null;
  closedText: string | null;
};

const CHATBOT_MAX_STEPS_PER_EXECUTION = 12;
const CHATBOT_MAX_AUTO_ADVANCES_PER_EXECUTION = 5;
export const CHATBOT_INVALID_REPLY_REPEAT_LIMIT = 10;
const DEFAULT_HANDOFF_FEEDBACK_TEXT = "Vou te transferir para um atendente humano.";

export type ChatbotExecutionEvent =
  | {
      event: "flow.operational_option.accepted";
      flowId: string;
      nodeId: string;
      optionIdentity: string;
      optionIdentityAuthority?: "explicit_stable_id" | "legacy_definition";
      optionLabel: string;
      selectedAt: string;
    }
  | {
      event: "flow.department_option.accepted";
      flowId: string;
      nodeId: string;
      optionIndex: number;
      optionIdentity: string;
      optionLabel: string;
      departmentId: string;
      queueId: string | null;
      selectedAt: string;
    }
  | {
      event: "flow.node.auto_advanced";
      flowId: string;
      fromNodeId: string;
      toNodeId: string;
    }
  | {
      event: "flow.context.merged";
      flowId: string;
      nodeId: string;
      source: "node" | "option";
      keys: string[];
    }
  | {
      event: "flow.context.tags_added";
      flowId: string;
      nodeId: string;
      source: "node" | "option";
      tags: string[];
    }
  | {
      event: "flow.global_command.applied";
      flowId: string;
      command: string;
      action: "BACK";
      fromNodeId: string;
      toNodeId: string;
    }
  | {
      event: "flow.inactivity_reset.applied";
      flowId: string;
      fromNodeId: string;
      toNodeId: string;
      idleMinutes: number;
      resetAfterMinutes: number;
    }
  | {
      event: "flow.invalid_selection.handoff_applied";
      flowId: string;
      nodeId: string;
    }
  | {
      event: "flow.runtime_coherence.restart_applied";
      flowId: string;
      fromNodeId: string;
      toNodeId: string;
      reason: "legacy_revision_missing" | "node_missing" | "structure_changed";
    }
  | {
      event: "chatbot.invalid_reply_repeat_suppressed";
      flowId: string;
      nodeId: string;
      repeatCount: number;
    };

export function getInitialChatbotAwaitingNodeId(definition: ChatbotFlowDefinition) {
  let nodeId = definition.start;
  const visited = new Set<string>();
  for (let step = 0; step < CHATBOT_MAX_AUTO_ADVANCES_PER_EXECUTION; step += 1) {
    if (visited.has(nodeId)) return nodeId;
    visited.add(nodeId);
    const node = definition.nodes[nodeId];
    if (!node) return nodeId;
    if (node.type !== "text" || !node.next) return nodeId;
    nodeId = node.next;
  }
  return nodeId;
}

/** Finds the first department-selection menus on every reachable branch. */
export function getInitialDepartmentMenuNodeIds(definition: ChatbotFlowDefinition) {
  const result = new Set<string>();
  const pending = [definition.start];
  const visited = new Set<string>();
  while (pending.length > 0 && visited.size < Object.keys(definition.nodes).length + 1) {
    const nodeId = pending.shift();
    if (!nodeId || visited.has(nodeId)) continue;
    visited.add(nodeId);
    const node = definition.nodes[nodeId];
    if (!node) continue;
    if (node.type === "menu" && node.options.some((option) => Boolean(option.departmentId))) {
      result.add(nodeId);
      continue;
    }
    if (node.type === "text") {
      if (node.next) pending.push(node.next);
    } else if (node.type === "capture") {
      pending.push(node.next);
    } else if (node.type === "consent") {
      pending.push(node.onAccepted);
      if (node.onDeclined) pending.push(node.onDeclined);
    } else if (node.type === "menu") {
      for (const option of node.options) pending.push(option.next);
    }
  }
  return result;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

function getNonEmptyString(value: unknown) {
  return typeof value === "string" && value.trim() ? value.trim() : null;
}

function normalizeVisibilityCondition(value: unknown): ChatbotMenuOption["visibilityCondition"] | undefined {
  if (!isRecord(value)) return undefined;
  const departmentAvailability = getNonEmptyString(value.departmentAvailability)?.toUpperCase();
  if (
    departmentAvailability !== "OPEN" &&
    departmentAvailability !== "CLOSED" &&
    departmentAvailability !== "NO_SCHEDULE"
  ) {
    return undefined;
  }
  return { departmentAvailability };
}

function normalizeInvalidSelectionAction(value: unknown): ChatbotInvalidSelectionAction | undefined {
  if (!isRecord(value)) return undefined;
  const action = getNonEmptyString(value.action)?.toUpperCase();
  if (action !== "HANDOFF") return undefined;
  const text = getNonEmptyString(value.text) ?? undefined;
  const handoffSummary = getNonEmptyString(value.handoffSummary) ?? undefined;
  return {
    ...preserveUnknownFields(value, [
      "action",
      "text",
      "handoffSummary",
      "context",
      "tags",
      "departmentId",
      "queueId",
      "closedText",
    ]),
    action,
    ...(text ? { text } : {}),
    ...(handoffSummary ? { handoffSummary } : {}),
    ...getNodeMetadata(value),
  };
}

function normalizeJsonValue(value: unknown): FlowContext[string] | undefined {
  if (value === null || ["string", "number", "boolean"].includes(typeof value)) {
    return value as FlowContext[string];
  }
  if (Array.isArray(value)) {
    const normalizedArray = value
      .map((item) => normalizeJsonValue(item))
      .filter((item): item is FlowContext[string] => item !== undefined);
    return normalizedArray;
  }
  if (isRecord(value)) {
    const normalizedObject: FlowContext = {};
    for (const [key, nestedValue] of Object.entries(value)) {
      const normalizedValue = normalizeJsonValue(nestedValue);
      if (normalizedValue !== undefined) {
        normalizedObject[key] = normalizedValue;
      }
    }
    return normalizedObject;
  }
  return undefined;
}

function normalizeContext(value: unknown): FlowContext | undefined {
  if (!isRecord(value)) return undefined;
  const normalized: FlowContext = {};
  for (const [key, contextValue] of Object.entries(value)) {
    const normalizedValue = normalizeJsonValue(contextValue);
    if (normalizedValue !== undefined) {
      normalized[key] = normalizedValue;
    }
  }
  return Object.keys(normalized).length > 0 ? normalized : undefined;
}

function normalizeTags(value: unknown): string[] | undefined {
  if (!Array.isArray(value)) return undefined;
  const tags = Array.from(
    new Set(
      value
        .map((item) => (typeof item === "string" ? item.trim() : ""))
        .filter(Boolean)
    )
  );
  return tags.length > 0 ? tags : undefined;
}

function normalizeGlobalCommands(value: unknown): ChatbotGlobalCommand[] | undefined {
  if (!Array.isArray(value)) return undefined;
  const commands: ChatbotGlobalCommand[] = [];
  const seen = new Set<string>();
  for (const item of value) {
    if (!isRecord(item)) continue;
    const command = getNonEmptyString(item.command);
    const action = getNonEmptyString(item.action)?.toUpperCase();
    if (!command || (action !== "BACK" && action !== "CLOSE_CONVERSATION")) continue;
    const allowedModes = Array.isArray(item.allowedModes)
      ? Array.from(
          new Set(
            item.allowedModes
              .map((mode) => (typeof mode === "string" ? mode.trim().toUpperCase() : ""))
              .filter((mode): mode is "BOT" | "HUMAN" => mode === "BOT" || mode === "HUMAN")
          )
        )
      : undefined;
    const key = command.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    commands.push({
      command,
      action,
      ...(allowedModes && allowedModes.length > 0 ? { allowedModes } : {}),
    });
  }
  return commands.length > 0 ? commands : undefined;
}

function normalizeInactivityPolicy(value: unknown): ChatbotInactivityPolicy | undefined {
  if (!isRecord(value)) return undefined;
  const resetAfterMinutes = value.resetAfterMinutes;
  const timeoutMinutes = value.timeoutMinutes;
  const action = typeof value.action === "string" ? value.action.trim().toUpperCase() : "";
  const normalizedReset =
    typeof resetAfterMinutes === "number" && Number.isFinite(resetAfterMinutes) && resetAfterMinutes > 0
      ? Math.floor(resetAfterMinutes)
      : null;
  const normalizedTimeout =
    typeof timeoutMinutes === "number" && Number.isFinite(timeoutMinutes) && timeoutMinutes > 0
      ? Math.floor(timeoutMinutes)
      : null;
  const normalizedAction =
    action === "HANDOFF" || action === "CLOSE" || action === "RESET_TO_ROOT"
      ? action
      : normalizedReset
        ? "RESET_TO_ROOT"
        : null;
  if (!normalizedReset && !normalizedTimeout) {
    return undefined;
  }
  return {
    ...(normalizedTimeout ? { timeoutMinutes: normalizedTimeout } : {}),
    ...(normalizedAction ? { action: normalizedAction } : {}),
    ...(normalizedReset ? { resetAfterMinutes: normalizedReset } : {}),
  };
}

function getNodeMetadata(rawNode: Record<string, unknown>): ChatbotFlowMetadata {
  const context = normalizeContext(rawNode.context);
  const tags = normalizeTags(rawNode.tags);
  const departmentId = getNonEmptyString(rawNode.departmentId);
  const queueId = getNonEmptyString(rawNode.queueId);
  const closedText = getNonEmptyString(rawNode.closedText);
  return {
    ...(context ? { context } : {}),
    ...(tags ? { tags } : {}),
    ...(departmentId ? { departmentId } : {}),
    ...(queueId ? { queueId } : {}),
    ...(closedText ? { closedText } : {}),
  };
}

function preserveUnknownFields(
  rawNode: Record<string, unknown>,
  knownFields: string[]
): Record<string, unknown> {
  const preserved: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(rawNode)) {
    if (!knownFields.includes(key)) {
      preserved[key] = value;
    }
  }
  return preserved;
}

type ChatbotNodeValidationResult =
  | { ok: true; node: ChatbotNode }
  | {
      ok: false;
      code: "invalid_chatbot_definition";
      message: string;
    };

function normalizeNode(rawNode: unknown, nodeId: string): ChatbotNodeValidationResult {
  if (!isRecord(rawNode)) {
    return {
      ok: false,
      code: "invalid_chatbot_definition",
      message: `Node "${nodeId}" must be an object.`,
    };
  }

  const type = getNonEmptyString(rawNode.type);
  if (!type || !["menu", "text", "capture", "handoff", "consent"].includes(type)) {
    return {
      ok: false,
      code: "invalid_chatbot_definition",
      message: `Node "${nodeId}" has an invalid type.`,
    };
  }

  if (type === "menu") {
    const text = getNonEmptyString(rawNode.text);
    const options = rawNode.options;
    if (!text) {
      return {
        ok: false,
        code: "invalid_chatbot_definition",
        message: `Menu node "${nodeId}" requires text.`,
      };
    }
    if (!Array.isArray(options) || options.length === 0) {
      return {
        ok: false,
        code: "invalid_chatbot_definition",
        message: `Menu node "${nodeId}" requires at least one option.`,
      };
    }
    const normalizedOptions: ChatbotMenuNode["options"] = [];
    const optionKeys = new Set<string>();
    for (let index = 0; index < options.length; index += 1) {
      const rawOption = options[index];
      if (!isRecord(rawOption)) {
        return {
          ok: false,
          code: "invalid_chatbot_definition",
          message: `Menu node "${nodeId}" has an invalid option at index ${index}.`,
        };
      }
      const label = getNonEmptyString(rawOption.label);
      const next = getNonEmptyString(rawOption.next);
      if (!label || !next) {
        return {
          ok: false,
          code: "invalid_chatbot_definition",
          message: `Menu node "${nodeId}" option ${index + 1} requires label and next.`,
        };
      }
      const explicit = parseExplicitMenuOptionNumber(label);
      const optionKey = explicit ? `number:${explicit.number}` : `label:${label.toLowerCase()}`;
      if (optionKeys.has(optionKey)) {
        return {
          ok: false,
          code: "invalid_chatbot_definition",
          message: `Menu node "${nodeId}" has a duplicate option "${label}".`,
        };
      }
      optionKeys.add(optionKey);
      const visibilityCondition = normalizeVisibilityCondition(rawOption.visibilityCondition);
      normalizedOptions.push({
        ...preserveUnknownFields(rawOption, [
          "label",
          "next",
          "context",
          "tags",
          "departmentId",
          "queueId",
          "closedText",
          "visibilityCondition",
        ]),
        label,
        next,
        ...(visibilityCondition ? { visibilityCondition } : {}),
        ...getNodeMetadata(rawOption),
      });
    }
    const invalidSelectionAction = normalizeInvalidSelectionAction(rawNode.invalidSelectionAction);
    const autoSelectSingleVisibleOption = rawNode.autoSelectSingleVisibleOption === true;
    return {
      ok: true,
      node: {
        ...preserveUnknownFields(rawNode, [
          "type",
          "text",
          "options",
          "context",
          "tags",
          "departmentId",
          "queueId",
          "closedText",
          "invalidSelectionAction",
          "autoSelectSingleVisibleOption",
        ]),
        type: "menu",
        text,
        options: normalizedOptions,
        ...(invalidSelectionAction ? { invalidSelectionAction } : {}),
        ...(autoSelectSingleVisibleOption ? { autoSelectSingleVisibleOption } : {}),
        ...getNodeMetadata(rawNode),
      },
    };
  }

  if (type === "text") {
    const text = getNonEmptyString(rawNode.text);
    if (!text) {
      return {
        ok: false,
        code: "invalid_chatbot_definition",
        message: `Text node "${nodeId}" requires text.`,
      };
    }
    const next = getNonEmptyString(rawNode.next);
    const returnTo = getNonEmptyString(rawNode.returnTo);
    if (next && returnTo) {
      return {
        ok: false,
        code: "invalid_chatbot_definition",
        message: `Text node "${nodeId}" cannot define both next and returnTo.`,
      };
    }
    return {
      ok: true,
      node: {
        ...preserveUnknownFields(rawNode, ["type", "text", "next", "returnTo", "context", "tags", "departmentId", "queueId", "closedText"]),
        type: "text",
        text,
        ...(next ? { next } : {}),
        ...(returnTo ? { returnTo } : {}),
        ...getNodeMetadata(rawNode),
      },
    };
  }

  if (type === "capture") {
    const text = getNonEmptyString(rawNode.text);
    const field = getNonEmptyString(rawNode.field);
    const next = getNonEmptyString(rawNode.next);
    const validation = getNonEmptyString(rawNode.validation);
    const errorText = getNonEmptyString(rawNode.errorText);
    if (!text || !field || !next) {
      return {
        ok: false,
        code: "invalid_chatbot_definition",
        message: `Capture node "${nodeId}" requires text, field and next.`,
      };
    }
    if (validation && !["email", "phone_br", "non_empty"].includes(validation)) {
      return {
        ok: false,
        code: "invalid_chatbot_definition",
        message: `Capture node "${nodeId}" has an invalid validation.`,
      };
    }
    return {
      ok: true,
      node: {
        ...preserveUnknownFields(rawNode, [
          "type",
          "text",
          "field",
          "validation",
          "errorText",
          "next",
          "context",
          "tags",
          "departmentId",
          "queueId",
          "closedText",
        ]),
        type: "capture",
        text,
        field,
        next,
        ...(validation === "email" || validation === "phone_br" || validation === "non_empty"
          ? { validation }
          : {}),
        ...(errorText ? { errorText } : {}),
        ...getNodeMetadata(rawNode),
      },
    };
  }

  if (type === "consent") {
    const purpose = getNonEmptyString(rawNode.purpose);
    const textVersion = getNonEmptyString(rawNode.textVersion);
    const message = getNonEmptyString(rawNode.message);
    const acceptOption = getNonEmptyString(rawNode.acceptOption);
    const declineOption = getNonEmptyString(rawNode.declineOption);
    const invalidText = getNonEmptyString(rawNode.invalidText);
    const onAccepted = getNonEmptyString(rawNode.onAccepted);
    const onDeclined = getNonEmptyString(rawNode.onDeclined);
    if (!purpose || !textVersion || !message || !acceptOption || !onAccepted) {
      return {
        ok: false,
        code: "invalid_chatbot_definition",
        message: `Consent node "${nodeId}" requires purpose, textVersion, message, acceptOption and onAccepted.`,
      };
    }
    return {
      ok: true,
      node: {
        ...preserveUnknownFields(rawNode, [
          "type",
          "purpose",
          "textVersion",
          "message",
          "acceptOption",
          "declineOption",
          "invalidText",
          "onAccepted",
          "onDeclined",
          "context",
          "tags",
          "departmentId",
          "queueId",
          "closedText",
        ]),
        type: "consent",
        purpose,
        textVersion,
        message,
        acceptOption,
        ...(declineOption ? { declineOption } : {}),
        ...(invalidText ? { invalidText } : {}),
        onAccepted,
        ...(onDeclined ? { onDeclined } : {}),
        ...getNodeMetadata(rawNode),
      },
    };
  }

  const text = getNonEmptyString(rawNode.text);
  const handoffSummary = getNonEmptyString(rawNode.handoffSummary);
  return {
    ok: true,
    node: {
      ...preserveUnknownFields(rawNode, [
        "type",
        "text",
        "context",
        "tags",
        "departmentId",
        "queueId",
        "closedText",
        "handoffSummary",
        "sendFeedback",
      ]),
      type: "handoff",
      ...(text ? { text } : {}),
      ...(typeof rawNode.sendFeedback === "boolean" ? { sendFeedback: rawNode.sendFeedback } : {}),
      ...(handoffSummary ? { handoffSummary } : {}),
      ...getNodeMetadata(rawNode),
    },
  };
}

export function validateChatbotFlowDefinition(definition: unknown): ChatbotValidationResult {
  if (!isRecord(definition)) {
    return {
      ok: false,
      code: "invalid_chatbot_definition",
      message: "Definition must be a JSON object.",
    };
  }

  const start = getNonEmptyString(definition.start);
  const rawNodes = definition.nodes;
  const globalCommands = normalizeGlobalCommands(definition.globalCommands);
  const inactivityPolicy = normalizeInactivityPolicy(definition.inactivityPolicy);
  if (!start) {
    return {
      ok: false,
      code: "invalid_chatbot_definition",
      message: "Definition.start is required.",
    };
  }
  if (!isRecord(rawNodes) || Object.keys(rawNodes).length === 0) {
    return {
      ok: false,
      code: "invalid_chatbot_definition",
      message: "Definition.nodes must be a non-empty object.",
    };
  }

  const nodes: Record<string, ChatbotNode> = {};
  for (const [nodeId, rawNode] of Object.entries(rawNodes)) {
    const normalized = normalizeNode(rawNode, nodeId);
    if (!normalized.ok) return normalized;
    nodes[nodeId] = normalized.node;
  }

  if (!nodes[start]) {
    return {
      ok: false,
      code: "invalid_chatbot_definition",
      message: "Definition.start must point to a valid node.",
    };
  }

  for (const [nodeId, node] of Object.entries(nodes)) {
    if (node.type === "menu") {
      for (const option of node.options) {
        if (!nodes[option.next]) {
          return {
            ok: false,
            code: "invalid_chatbot_definition",
            message: `Menu node "${nodeId}" points to an unknown node "${option.next}".`,
          };
        }
      }
    }
    if (node.type === "text" && node.returnTo) {
      const target = nodes[node.returnTo];
      if (!target || target.type !== "menu") {
        return {
          ok: false,
          code: "invalid_chatbot_definition",
          message: `Text node "${nodeId}" has an invalid returnTo menu.`,
        };
      }
    }
    if (node.type === "text" && node.next && !nodes[node.next]) {
      return {
        ok: false,
        code: "invalid_chatbot_definition",
        message: `Text node "${nodeId}" points to an unknown node "${node.next}".`,
      };
    }
    if (node.type === "capture" && !nodes[node.next]) {
      return {
        ok: false,
        code: "invalid_chatbot_definition",
        message: `Capture node "${nodeId}" points to an unknown node "${node.next}".`,
      };
    }
    if (node.type === "consent") {
      if (!nodes[node.onAccepted]) {
        return {
          ok: false,
          code: "invalid_chatbot_definition",
          message: `Consent node "${nodeId}" points to an unknown accepted node "${node.onAccepted}".`,
        };
      }
      if (node.onDeclined && !nodes[node.onDeclined]) {
        return {
          ok: false,
          code: "invalid_chatbot_definition",
          message: `Consent node "${nodeId}" points to an unknown declined node "${node.onDeclined}".`,
        };
      }
    }
  }

  return {
    ok: true,
    definition: {
      ...preserveUnknownFields(definition, ["start", "nodes", "globalCommands", "inactivityPolicy"]),
      start,
      nodes,
      ...(globalCommands ? { globalCommands } : {}),
      ...(inactivityPolicy ? { inactivityPolicy } : {}),
    },
  };
}

export function extractChatbotFlowId(flow: string | null | undefined) {
  if (!flow || !flow.startsWith("chatbot:")) return null;
  const flowId = flow.slice("chatbot:".length).trim();
  return flowId || null;
}

function stableStringify(value: unknown): string {
  if (value === null || ["string", "number", "boolean"].includes(typeof value)) {
    return JSON.stringify(value);
  }
  if (Array.isArray(value)) {
    return `[${value.map((item) => stableStringify(item)).join(",")}]`;
  }
  if (isRecord(value)) {
    return `{${Object.keys(value)
      .sort()
      .map((key) => `${JSON.stringify(key)}:${stableStringify(value[key])}`)
      .join(",")}}`;
  }
  return "null";
}

function getChatbotFlowStructure(definition: ChatbotFlowDefinition) {
  const nodes = Object.fromEntries(
    Object.entries(definition.nodes)
      .sort(([left], [right]) => left.localeCompare(right))
      .map(([nodeId, node]) => {
        if (node.type === "menu") {
          return [nodeId, {
            type: node.type,
            options: node.options.map((option) => ({
              label: option.label,
              next: option.next,
              departmentId: option.departmentId ?? null,
              queueId: option.queueId ?? null,
              visibilityCondition: option.visibilityCondition ?? null,
            })),
            autoSelectSingleVisibleOption: node.autoSelectSingleVisibleOption === true,
            invalidSelectionAction: node.invalidSelectionAction
              ? {
                  action: node.invalidSelectionAction.action,
                  departmentId: node.invalidSelectionAction.departmentId ?? null,
                  queueId: node.invalidSelectionAction.queueId ?? null,
                }
              : null,
          }];
        }
        if (node.type === "text") {
          return [nodeId, {
            type: node.type,
            next: node.next ?? null,
            returnTo: node.returnTo ?? null,
            departmentId: node.departmentId ?? null,
            queueId: node.queueId ?? null,
          }];
        }
        if (node.type === "capture") {
          return [nodeId, {
            type: node.type,
            field: node.field,
            validation: node.validation ?? null,
            next: node.next,
            departmentId: node.departmentId ?? null,
            queueId: node.queueId ?? null,
          }];
        }
        if (node.type === "consent") {
          return [nodeId, {
            type: node.type,
            purpose: node.purpose,
            textVersion: node.textVersion,
            acceptOption: node.acceptOption,
            declineOption: node.declineOption ?? null,
            onAccepted: node.onAccepted,
            onDeclined: node.onDeclined ?? null,
          }];
        }
        return [nodeId, {
          type: node.type,
          departmentId: node.departmentId ?? null,
          queueId: node.queueId ?? null,
        }];
      })
  );
  return {
    start: definition.start,
    globalCommands: definition.globalCommands ?? [],
    inactivityPolicy: definition.inactivityPolicy ?? null,
    nodes,
  };
}

export function getChatbotFlowStructureHash(definition: ChatbotFlowDefinition) {
  return createHash("sha256")
    .update(stableStringify(getChatbotFlowStructure(definition)))
    .digest("hex");
}

function getRuntimeFlowStructureHash(state: ConversationState) {
  const runtime = isRecord(state.answers?.chatbotRuntime) ? state.answers?.chatbotRuntime : null;
  const value = runtime?.flowStructureHash;
  return typeof value === "string" && value.trim() ? value.trim() : null;
}

function withChatbotFlowStructureHash(
  state: ConversationState,
  definition: ChatbotFlowDefinition
): ConversationState {
  if (!state.chatbotActive && !state.chatbotNodeId && !extractChatbotFlowId(state.flow)) return state;
  return {
    ...state,
    answers: {
      ...(state.answers ?? {}),
      chatbotRuntime: {
        ...(isRecord(state.answers?.chatbotRuntime) ? state.answers?.chatbotRuntime : {}),
        flowStructureHash: getChatbotFlowStructureHash(definition),
        flowStartNodeId: definition.start,
      },
    },
  };
}

function applyChatbotFlowStructureHash(
  result: ChatbotExecutionResult,
  definition: ChatbotFlowDefinition
): ChatbotExecutionResult {
  return {
    ...result,
    state: withChatbotFlowStructureHash(result.state, definition),
  };
}

function resolveRuntimeCoherenceRestart(params: {
  flowId: string;
  definition: ChatbotFlowDefinition;
  state: ConversationState;
}) {
  if (!params.state.chatbotActive || !params.state.chatbotNodeId) return null;
  const runtimeFlowId = extractChatbotFlowId(params.state.flow);
  if (runtimeFlowId !== params.flowId) return null;
  if (!params.definition.nodes[params.state.chatbotNodeId]) {
    return {
      reason: "node_missing" as const,
      fromNodeId: params.state.chatbotNodeId,
      toNodeId: params.definition.start,
    };
  }
  const runtimeHash = getRuntimeFlowStructureHash(params.state);
  if (!runtimeHash) {
    return {
      reason: "legacy_revision_missing" as const,
      fromNodeId: params.state.chatbotNodeId,
      toNodeId: params.definition.start,
    };
  }
  if (runtimeHash !== getChatbotFlowStructureHash(params.definition)) {
    return {
      reason: "structure_changed" as const,
      fromNodeId: params.state.chatbotNodeId,
      toNodeId: params.definition.start,
    };
  }
  return null;
}

function withChatbotRuntime(
  state: ConversationState,
  flowId: string | null,
  nodeId: string | null,
  active: boolean
): ConversationState {
  return {
    ...state,
    flow: flowId ? (`chatbot:${flowId}` as ConversationState["flow"]) : undefined,
    chatbotNodeId: nodeId ?? undefined,
    chatbotActive: active,
  };
}

function withChatbotLastInteractionAt(state: ConversationState, nowIso: string): ConversationState {
  return {
    ...state,
    answers: {
      ...(state.answers ?? {}),
      chatbotRuntime: {
        ...(isRecord(state.answers?.chatbotRuntime) ? state.answers?.chatbotRuntime : {}),
        lastInteractionAt: nowIso,
      },
    },
  };
}

function getChatbotRuntimeObject(state: ConversationState) {
  return isRecord(state.answers?.chatbotRuntime) ? state.answers?.chatbotRuntime : {};
}

function getInvalidReplyRepeatRuntime(state: ConversationState) {
  const runtime = getChatbotRuntimeObject(state);
  const repeat = isRecord(runtime.invalidReplyRepeat) ? runtime.invalidReplyRepeat : null;
  if (!repeat) return null;
  const flowId = getNonEmptyString(repeat.flowId);
  const nodeId = getNonEmptyString(repeat.nodeId);
  const outputFingerprint = getNonEmptyString(repeat.outputFingerprint);
  const repeatCount = typeof repeat.repeatCount === "number" && Number.isFinite(repeat.repeatCount)
    ? Math.max(0, Math.floor(repeat.repeatCount))
    : 0;
  if (!flowId || !nodeId || !outputFingerprint) return null;
  return { flowId, nodeId, outputFingerprint, repeatCount };
}

function withInvalidReplyRepeatRuntime(params: {
  state: ConversationState;
  flowId: string;
  nodeId: string;
  outputFingerprint: string;
  repeatCount: number;
}): ConversationState {
  const runtime = getChatbotRuntimeObject(params.state);
  return {
    ...params.state,
    answers: {
      ...(params.state.answers ?? {}),
      chatbotRuntime: {
        ...runtime,
        invalidReplyRepeat: {
          flowId: params.flowId,
          nodeId: params.nodeId,
          outputFingerprint: params.outputFingerprint,
          repeatCount: params.repeatCount,
        },
      },
    },
  };
}

export function clearChatbotInvalidReplyRepeat(state: ConversationState): ConversationState {
  const runtime = getChatbotRuntimeObject(state);
  if (!isRecord(runtime.invalidReplyRepeat)) return state;
  const nextRuntime = { ...runtime };
  delete nextRuntime.invalidReplyRepeat;
  return {
    ...state,
    answers: {
      ...(state.answers ?? {}),
      chatbotRuntime: nextRuntime,
    },
  };
}

export function applyChatbotInvalidReplyRepeatGuard(params: {
  result: ChatbotExecutionResult;
  flowId: string;
  nodeId: string;
  outputFingerprint: string;
}): ChatbotExecutionResult {
  if (!params.result.replyText?.trim()) return params.result;
  const previous = getInvalidReplyRepeatRuntime(params.result.state);
  const isSameRepeat =
    previous?.flowId === params.flowId &&
    previous.nodeId === params.nodeId &&
    previous.outputFingerprint === params.outputFingerprint;
  const repeatCount = isSameRepeat ? previous.repeatCount + 1 : 1;
  const state = withInvalidReplyRepeatRuntime({
    state: params.result.state,
    flowId: params.flowId,
    nodeId: params.nodeId,
    outputFingerprint: params.outputFingerprint,
    repeatCount,
  });
  if (repeatCount <= CHATBOT_INVALID_REPLY_REPEAT_LIMIT) {
    return { ...params.result, state };
  }
  return {
    ...params.result,
    state,
    replyText: undefined,
    events: [
      ...(params.result.events ?? []),
      {
        event: "chatbot.invalid_reply_repeat_suppressed",
        flowId: params.flowId,
        nodeId: params.nodeId,
        repeatCount,
      },
    ],
  };
}

function getChatbotLastInteractionAt(state: ConversationState) {
  const value = isRecord(state.answers?.chatbotRuntime)
    ? state.answers?.chatbotRuntime.lastInteractionAt
    : null;
  return typeof value === "string" && value.trim() ? value.trim() : null;
}

function markChatbotResultInteraction(result: ChatbotExecutionResult, nowIso: string): ChatbotExecutionResult {
  return {
    ...result,
    state: withChatbotLastInteractionAt(result.state, nowIso),
  };
}

export function clearChatbotRuntime(state: ConversationState): ConversationState {
  if (!state.chatbotActive && !state.chatbotNodeId && !extractChatbotFlowId(state.flow)) {
    return state;
  }
  return withChatbotRuntime(state, null, null, false);
}

function getVisibleMenuOptions(
  node: ChatbotMenuNode,
  state: ConversationState,
  options?: ChatbotExecutionOptions
) {
  return node.options.filter((option) => {
    const condition = option.visibilityCondition;
    if (!condition?.departmentAvailability) return true;
    const departmentId = option.departmentId ?? node.departmentId ?? state.departmentId ?? null;
    if (!departmentId) return false;
    const availability = options?.departmentAvailabilityById?.[departmentId] ?? null;
    if (!availability) return false;
    return availability === condition.departmentAvailability;
  });
}

function getMenuBackCommand(definition: ChatbotFlowDefinition) {
  return definition.globalCommands?.find((command) => {
    if (command.action !== "BACK") return false;
    const allowedModes = command.allowedModes ?? ["BOT"];
    return allowedModes.includes("BOT");
  })?.command.trim();
}

function renderMenu(
  definition: ChatbotFlowDefinition,
  node: ChatbotMenuNode,
  state: ConversationState,
  options?: ChatbotExecutionOptions
) {
  const optionLines = getVisibleMenuOptions(node, state, options).map((option, index) => {
    const explicit = parseExplicitMenuOptionNumber(option.label);
    return explicit ? `*${explicit.number}* - ${explicit.text}` : `*${index + 1}* - ${option.label}`;
  });
  const backCommand = getMenuBackCommand(definition);
  const commandLines = backCommand && node.showBackCommand !== false
    ? [`${backCommand} - Voltar às opções anteriores.`]
    : [];
  return [renderChatbotTemplateText(node.text, state), ...optionLines, ...commandLines]
    .map((line) => line.trim())
    .filter(Boolean)
    .join("\n\n");
}

export function getChatbotConsentKey(node: Pick<ChatbotConsentNode, "purpose" | "textVersion">) {
  return `${node.purpose}:${node.textVersion}`;
}

function getAcceptedConsentKeys(state: ConversationState) {
  const runtime = isRecord(state.answers?.chatbotRuntime) ? state.answers?.chatbotRuntime : null;
  const accepted = runtime && isRecord(runtime.acceptedConsents) ? runtime.acceptedConsents : {};
  return new Set(
    Object.entries(accepted)
      .filter(([, value]) => value === true)
      .map(([key]) => key)
  );
}

function parseMenuSelection(text: string | null | undefined) {
  if (!text) return null;
  const normalized = text.trim();
  if (!/^\d+$/.test(normalized)) return null;
  const parsed = Number.parseInt(normalized, 10);
  return Number.isFinite(parsed) && parsed >= 0 ? parsed : null;
}

function parseExplicitMenuOptionNumber(label: string) {
  const match = label.match(/^(\d+)\s*([.)-])\s*(.+)$/);
  if (!match) return null;
  const number = Number.parseInt(match[1] ?? "", 10);
  const separator = match[2] ?? ".";
  const text = (match[3] ?? "").trim();
  if (!Number.isFinite(number) || !text) return null;
  return {
    number,
    text,
    displayLine: separator === "-" ? `${number} - ${text}` : `${number}${separator} ${text}`,
  };
}

function formatChatbotContactPhone(waId: string | null | undefined) {
  const digits = String(waId ?? "").replace(/\D/g, "");
  if (!digits) return "";
  if (digits.startsWith("55") && digits.length >= 12) {
    const area = digits.slice(2, 4);
    const local = digits.slice(4);
    if (local.length === 8) return `55 (${area}) ${local.slice(0, 4)}-${local.slice(4)}`;
    if (local.length === 9) return `55 (${area}) ${local.slice(0, 5)}-${local.slice(5)}`;
  }
  return digits;
}

export function renderChatbotTemplateText(text: string, state: Pick<ConversationState, "waId">) {
  return text.replace(/\{\{\s*contactPhone\s*\}\}/gi, formatChatbotContactPhone(state.waId));
}

function findParentMenuNodeId(definition: ChatbotFlowDefinition, targetNodeId: string) {
  for (const [nodeId, node] of Object.entries(definition.nodes)) {
    if (node.type !== "menu") continue;
    if (node.options.some((option) => option.next === targetNodeId)) return nodeId;
  }
  return null;
}

function findGlobalBackCommand(
  definition: ChatbotFlowDefinition,
  inboundText: string | null | undefined,
  state: ConversationState
) {
  const text = String(inboundText ?? "").trim();
  if (!text || state.handoff.status !== "none" || state.assignedUserId) return null;
  const mode = state.mode === "HUMAN" ? "HUMAN" : "BOT";
  for (const command of definition.globalCommands ?? []) {
    if (command.action !== "BACK") continue;
    const allowedModes = command.allowedModes ?? ["BOT"];
    if (!allowedModes.includes(mode)) continue;
    if (command.command.trim().toLowerCase() === text.toLowerCase()) return command;
  }
  return null;
}

function shouldResetChatbotByInactivity(params: {
  definition: ChatbotFlowDefinition;
  state: ConversationState;
  nowIso: string;
}) {
  if (!params.state.chatbotActive || !params.state.chatbotNodeId) return null;
  if (params.state.mode === "HUMAN" || params.state.handoff.status !== "none" || params.state.assignedUserId) {
    return null;
  }
  const resetAfterMinutes = params.definition.inactivityPolicy?.resetAfterMinutes;
  if (!resetAfterMinutes) return null;
  const lastInteractionAt = getChatbotLastInteractionAt(params.state);
  if (!lastInteractionAt) return null;
  const previous = new Date(lastInteractionAt).getTime();
  const current = new Date(params.nowIso).getTime();
  if (!Number.isFinite(previous) || !Number.isFinite(current) || current <= previous) return null;
  const idleMinutes = (current - previous) / 60000;
  if (idleMinutes < resetAfterMinutes) return null;
  return {
    fromNodeId: params.state.chatbotNodeId,
    toNodeId: params.definition.start,
    idleMinutes,
    resetAfterMinutes,
  };
}

function normalizeCapturedInput(text: string | null | undefined) {
  return String(text ?? "").trim().replace(/\s+/g, " ");
}

function validateCapturedInput(node: ChatbotCaptureNode, text: string | null | undefined) {
  const normalized = normalizeCapturedInput(text);
  if (!normalized) return { ok: false, value: normalized };
  if (node.validation === "email") {
    return {
      ok: /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/i.test(normalized),
      value: normalized.toLowerCase(),
    };
  }
  if (node.validation === "phone_br") {
    const digits = normalized.replace(/\D/g, "");
    const withoutCountry = digits.startsWith("55") && digits.length > 11 ? digits.slice(2) : digits;
    return {
      ok: withoutCountry.length >= 10 && withoutCountry.length <= 11,
      value: normalized,
    };
  }
  return { ok: true, value: normalized };
}

function mergeFlowMetadata(
  params: {
    state: ConversationState;
    metadata: ChatbotFlowMetadata;
    flowId: string;
    nodeId: string;
    source: "node" | "option";
    events: ChatbotExecutionEvent[];
  }
): ConversationState {
  let nextState = params.state;
  const context = params.metadata.context;
  if (context && Object.keys(context).length > 0) {
    const currentContext = isRecord(nextState.answers?.flowContext)
      ? nextState.answers?.flowContext
      : {};
    nextState = {
      ...nextState,
      answers: {
        ...(nextState.answers ?? {}),
        flowContext: {
          ...currentContext,
          ...context,
        },
      },
    };
    params.events.push({
      event: "flow.context.merged",
      flowId: params.flowId,
      nodeId: params.nodeId,
      source: params.source,
      keys: Object.keys(context),
    });
  }

  const tags = params.metadata.tags;
  if (tags && tags.length > 0) {
    const currentTags = Array.isArray(nextState.answers?.flowTags)
      ? nextState.answers?.flowTags ?? []
      : [];
    const mergedTags = Array.from(new Set([...currentTags, ...tags]));
    const addedTags = tags.filter((tag) => !currentTags.includes(tag));
    if (addedTags.length > 0) {
      nextState = {
        ...nextState,
        answers: {
          ...(nextState.answers ?? {}),
          flowTags: mergedTags,
        },
      };
      params.events.push({
        event: "flow.context.tags_added",
        flowId: params.flowId,
        nodeId: params.nodeId,
        source: params.source,
        tags: addedTags,
      });
    }
  }

  if (params.metadata.departmentId || params.metadata.queueId) {
    const nextDepartmentId = params.metadata.departmentId ?? nextState.departmentId ?? null;
    nextState = {
      ...nextState,
      departmentId: nextDepartmentId,
      queueId:
        params.metadata.queueId ??
        (nextDepartmentId === (nextState.departmentId ?? null) ? nextState.queueId ?? null : null),
    };
  }

  return nextState;
}

const HANDOFF_CONTEXT_LABELS: Record<string, string> = {
  area: "Área",
  assunto: "Assunto",
  benefit: "Benefício",
  beneficio: "Benefício",
  caseType: "Caso",
  caso: "Caso",
  department: "Setor",
  etapa: "Etapa",
  fase: "Fase",
  handoff_reason: "Motivo do encaminhamento",
  interest: "Interesse",
  interesse: "Interesse",
  lead_temp: "Temperatura do lead",
  motivo: "Motivo",
  origem: "Origem",
  perfil: "Perfil",
  priority: "Prioridade",
  prioridade: "Prioridade",
  profile: "Perfil",
  reason: "Motivo",
  segment: "Segmento",
  segmento: "Segmento",
  service: "Serviço",
  servico: "Serviço",
  servicoPretendido: "Serviço",
  situacao: "Situação",
  status: "Status",
  step: "Etapa",
};

const HANDOFF_CONTEXT_ORDER = [
  "area",
  "servico",
  "service",
  "servicoPretendido",
  "perfil",
  "profile",
  "situacao",
  "fase",
  "priority",
  "prioridade",
  "lead_temp",
  "handoff_reason",
  "motivo",
  "reason",
  "origem",
  "assunto",
  "status",
];

const HANDOFF_CONTEXT_VALUES: Record<string, string> = {
  alta: "Alta",
  analise_bpc_loas: "Análise BPC/LOAS",
  aposentadoria: "Aposentadoria",
  bpc_loas: "BPC/LOAS",
  diagnostico_bpc: "Diagnóstico BPC",
  pedido_negado: "Pedido negado",
  pessoa_com_deficiencia: "Pessoa com deficiência",
  previdenciario: "Previdenciário",
  quente: "Quente",
  revisao: "Revisão",
};

const SENSITIVE_CONTEXT_KEY_PATTERN =
  /(cpf|cnpj|rg|email|mail|phone|telefone|celular|whatsapp|waid|nome|name|address|endereco|document|documento)/i;
const SENSITIVE_CONTEXT_VALUE_PATTERN =
  /([A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,})|(\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b)|(\b\d{10,13}\b)/i;

function formatContextLabel(key: string) {
  const knownLabel = HANDOFF_CONTEXT_LABELS[key];
  if (knownLabel) return knownLabel;
  return key
    .replace(/[_-]+/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function formatContextValue(text: string) {
  const knownValue = HANDOFF_CONTEXT_VALUES[text];
  if (knownValue) return knownValue;
  if (/^[a-z0-9_-]+$/.test(text) && /[_-]/.test(text)) {
    return text
      .replace(/[_-]+/g, " ")
      .replace(/\s+/g, " ")
      .trim()
      .replace(/\b\w/g, (letter) => letter.toUpperCase());
  }
  return text;
}

function formatSafeContextValue(value: unknown): string | null {
  if (value === null || value === undefined) return null;
  if (!["string", "number", "boolean"].includes(typeof value)) return null;
  const text = String(value).trim().replace(/\s+/g, " ");
  if (!text || SENSITIVE_CONTEXT_VALUE_PATTERN.test(text)) return null;
  return formatContextValue(text).slice(0, 160);
}

function sortContextEntries(entries: Array<[string, FlowContext[string]]>) {
  return entries.sort(([leftKey], [rightKey]) => {
    const leftIndex = HANDOFF_CONTEXT_ORDER.indexOf(leftKey);
    const rightIndex = HANDOFF_CONTEXT_ORDER.indexOf(rightKey);
    if (leftIndex !== -1 || rightIndex !== -1) {
      return (leftIndex === -1 ? Number.MAX_SAFE_INTEGER : leftIndex) -
        (rightIndex === -1 ? Number.MAX_SAFE_INTEGER : rightIndex);
    }
    return leftKey.localeCompare(rightKey);
  });
}

export function buildHandoffSummary(
  flowContext: FlowContext | null | undefined,
  node?: Pick<ChatbotHandoffNode, "handoffSummary">
): string {
  const contextLines: string[] = [];
  const customSummary = getNonEmptyString(node?.handoffSummary);

  if (flowContext && isRecord(flowContext)) {
    for (const [key, value] of sortContextEntries(Object.entries(flowContext))) {
      if (SENSITIVE_CONTEXT_KEY_PATTERN.test(key)) continue;
      const label = formatContextLabel(key);
      const formattedValue = formatSafeContextValue(value);
      if (!formattedValue) continue;
      contextLines.push(`${label}: ${formattedValue}`);
    }
  }

  if (contextLines.length === 0 && (!customSummary || SENSITIVE_CONTEXT_VALUE_PATTERN.test(customSummary))) {
    return "Atendimento encaminhado pela automação. Sem contexto adicional registrado.";
  }

  return [
    "Resumo do atendimento",
    "---------------------",
    ...contextLines,
    ...(customSummary && !SENSITIVE_CONTEXT_VALUE_PATTERN.test(customSummary)
      ? ["", "Observação", "----------", customSummary.slice(0, 500)]
      : []),
  ].join("\n");
}

function getSafeContextText(
  flowContext: FlowContext | null | undefined,
  keys: string[]
) {
  if (!flowContext || !isRecord(flowContext)) return null;
  for (const key of keys) {
    if (SENSITIVE_CONTEXT_KEY_PATTERN.test(key)) continue;
    const value = formatSafeContextValue(flowContext[key]);
    if (value) return value;
  }
  return null;
}

function getNormalizedContextValue(
  flowContext: FlowContext | null | undefined,
  keys: string[]
) {
  if (!flowContext || !isRecord(flowContext)) return null;
  for (const key of keys) {
    if (SENSITIVE_CONTEXT_KEY_PATTERN.test(key)) continue;
    const rawValue = flowContext[key];
    if (typeof rawValue !== "string") continue;
    const value = rawValue.trim().toLowerCase();
    if (value && !SENSITIVE_CONTEXT_VALUE_PATTERN.test(value)) return value;
  }
  return null;
}

export function buildSuggestedReply(
  flowContext: FlowContext | null | undefined,
  tags?: string[] | null
): string {
  const intent = getNormalizedContextValue(flowContext, ["intent", "servico", "service"]);
  const service = getSafeContextText(flowContext, ["servico", "service", "servicoPretendido", "intent"]);
  const situation = getSafeContextText(flowContext, ["situacao", "fase", "status"]);
  const normalizedTags = new Set((tags ?? []).map((tag) => tag.trim().toLowerCase()).filter(Boolean));
  const hasTag = (tag: string) => normalizedTags.has(tag);

  if (intent === "beneficio_negado" || intent === "pedido_negado" || hasTag("beneficio_negado")) {
    return [
      "Olá, tudo bem? Vi que seu atendimento chegou sobre benefício negado pelo INSS.",
      "Vou analisar as informações iniciais e te orientar sobre recurso, novo pedido ou medida judicial, conforme o caso.",
    ].join("\n");
  }

  if (intent === "bpc_loas" || intent === "bpc" || hasTag("bpc_loas")) {
    return [
      "Olá, tudo bem? Vi que seu atendimento chegou sobre BPC/LOAS.",
      "Vou verificar os pontos principais do caso, como renda familiar, idade ou deficiência, e te orientar sobre os próximos passos.",
    ].join("\n");
  }

  if (
    intent === "beneficio_cortado_suspenso" ||
    intent === "beneficio_cortado" ||
    intent === "beneficio_suspenso" ||
    hasTag("beneficio_cortado_suspenso")
  ) {
    return [
      "Olá, tudo bem? Vi que seu atendimento chegou sobre benefício cortado ou suspenso.",
      "Vou analisar o que ocorreu e te orientar sobre os próximos passos para tentar regularizar a situação.",
    ].join("\n");
  }

  if (intent === "revisao_beneficio" || intent === "revisao" || hasTag("revisao_beneficio")) {
    return [
      "Olá, tudo bem? Vi que seu atendimento chegou sobre revisão de benefício.",
      "Vou conferir as informações iniciais para avaliar se há possibilidade de correção de valor ou atrasados.",
    ].join("\n");
  }

  if (intent === "pensao_por_morte" || hasTag("pensao_por_morte")) {
    return [
      "Olá, tudo bem? Vi que seu atendimento chegou sobre pensão por morte.",
      "Vou analisar as informações iniciais para entender vínculo, dependência e documentação necessária.",
    ].join("\n");
  }

  if (intent === "aposentadoria" || hasTag("aposentadoria")) {
    return [
      "Olá, tudo bem? Vi que seu atendimento chegou sobre aposentadoria.",
      "Vou analisar idade, contribuições e histórico no INSS para entender qual caminho pode ser mais adequado.",
    ].join("\n");
  }

  if (service || situation) {
    return [
      "Olá, tudo bem? Recebi seu atendimento pela automação.",
      `Vi que o tema inicial é ${service ?? situation}. Vou analisar as informações registradas e te orientar pelos próximos passos.`,
    ].join("\n");
  }

  return [
    "Olá, tudo bem? Recebi seu atendimento pela automação.",
    "Vou analisar as informações iniciais e te orientar pelos próximos passos.",
  ].join("\n");
}

function executeNodeChain(params: {
  definition: ChatbotFlowDefinition;
  state: ConversationState;
  flowId: string;
  nodeId: string;
  nowIso: string;
  options?: ChatbotExecutionOptions;
}): ChatbotExecutionResult {
  const messages: string[] = [];
  const events: ChatbotExecutionEvent[] = [];
  let currentState = params.state;
  let currentNodeId: string | null = params.nodeId;
  const visited = new Set<string>();
  let stepCount = 0;
  let autoAdvanceCount = 0;

  while (currentNodeId) {
    stepCount += 1;
    if (stepCount > CHATBOT_MAX_STEPS_PER_EXECUTION) {
      return {
        handled: false,
        state: clearChatbotRuntime(currentState),
      };
    }
    if (visited.has(currentNodeId)) {
      return {
        handled: false,
        state: clearChatbotRuntime(currentState),
      };
    }
    visited.add(currentNodeId);
    const node: ChatbotNode | undefined = params.definition.nodes[currentNodeId];
    if (!node) {
      return {
        handled: false,
        state: clearChatbotRuntime(currentState),
      };
    }

    currentState = mergeFlowMetadata({
      state: currentState,
      metadata: node,
      flowId: params.flowId,
      nodeId: currentNodeId,
      source: "node",
      events,
    });

    if (node.type === "menu") {
      if (node.autoSelectSingleVisibleOption === true) {
        const visibleOptions = getVisibleMenuOptions(node, currentState, params.options);
        if (visibleOptions.length === 1) {
          autoAdvanceCount += 1;
          if (autoAdvanceCount > CHATBOT_MAX_AUTO_ADVANCES_PER_EXECUTION) {
            return {
              handled: false,
              state: clearChatbotRuntime(currentState),
              events,
            };
          }
          const selectedOption = visibleOptions[0]!;
          currentState = mergeFlowMetadata({
            state: currentState,
            metadata: selectedOption,
            flowId: params.flowId,
            nodeId: currentNodeId,
            source: "option",
            events,
          });
          events.push({
            event: "flow.node.auto_advanced",
            flowId: params.flowId,
            fromNodeId: currentNodeId,
            toNodeId: selectedOption.next,
          });
          currentNodeId = selectedOption.next;
          continue;
        }
      }
      currentState = withChatbotRuntime(currentState, params.flowId, currentNodeId, true);
      messages.push(renderMenu(params.definition, node, currentState, params.options));
      return {
        handled: true,
        state: currentState,
        replyText: messages.join("\n\n"),
        events,
      };
    }

    if (node.type === "text") {
      messages.push(renderChatbotTemplateText(node.text, currentState));
      if (node.returnTo && params.definition.nodes[node.returnTo]?.type === "menu") {
        return {
          handled: true,
          state: withChatbotRuntime(currentState, params.flowId, node.returnTo, true),
          replyText: messages.join("\n\n"),
          events,
        };
      }
      if (node.next) {
        autoAdvanceCount += 1;
        if (autoAdvanceCount > CHATBOT_MAX_AUTO_ADVANCES_PER_EXECUTION) {
          return {
            handled: false,
            state: clearChatbotRuntime(currentState),
            events,
          };
        }
        events.push({
          event: "flow.node.auto_advanced",
          flowId: params.flowId,
          fromNodeId: currentNodeId,
          toNodeId: node.next,
        });
        currentNodeId = node.next;
        continue;
      }
      return {
        handled: true,
        state: clearChatbotRuntime(currentState),
        replyText: messages.join("\n\n"),
        events,
      };
    }

    if (node.type === "capture") {
      currentState = withChatbotRuntime(currentState, params.flowId, currentNodeId, true);
      messages.push(renderChatbotTemplateText(node.text, currentState));
      return {
        handled: true,
        state: currentState,
        replyText: messages.join("\n\n"),
        events,
      };
    }

    if (node.type === "consent") {
      const consentKey = getChatbotConsentKey(node);
      if (getAcceptedConsentKeys(currentState).has(consentKey)) {
        autoAdvanceCount += 1;
        if (autoAdvanceCount > CHATBOT_MAX_AUTO_ADVANCES_PER_EXECUTION) {
          return {
            handled: false,
            state: clearChatbotRuntime(currentState),
            events,
          };
        }
        events.push({
          event: "flow.node.auto_advanced",
          flowId: params.flowId,
          fromNodeId: currentNodeId,
          toNodeId: node.onAccepted,
        });
        currentNodeId = node.onAccepted;
        continue;
      }
      currentState = withChatbotRuntime(currentState, params.flowId, currentNodeId, true);
      messages.push(renderChatbotTemplateText(node.message, currentState));
      return {
        handled: true,
        state: currentState,
        replyText: messages.join("\n\n"),
        events,
        managementInteraction: { outboundKind: "consent_prompt" },
      };
    }

    const sendFeedback = node.sendFeedback !== false;
    const feedbackText = sendFeedback
      ? node.text
        ? renderChatbotTemplateText(node.text, currentState)
        : DEFAULT_HANDOFF_FEEDBACK_TEXT
      : "";
    const summary = buildHandoffSummary(currentState.answers?.flowContext, node);
    const suggestedReply = buildSuggestedReply(
      currentState.answers?.flowContext,
      currentState.answers?.flowTags
    );
    if (feedbackText) messages.push(feedbackText);
    return {
      handled: true,
      state: clearChatbotRuntime(currentState),
      replyText: messages.join("\n\n"),
      pendingHandoff: {
        feedbackText,
        summary,
        suggestedReply,
        tags: currentState.answers?.flowTags ?? [],
        nodeId: currentNodeId,
        departmentId: currentState.departmentId ?? null,
        queueId: currentState.queueId ?? null,
        closedText: node.closedText ?? null,
      },
      events,
    };
  }

  return {
    handled: false,
    state: clearChatbotRuntime(currentState),
    events,
  };
}

export function executeChatbotFlow(params: {
  flowId: string;
  definition: ChatbotFlowDefinition;
  state: ConversationState;
  inboundText: string | null | undefined;
  nowIso: string;
  startNodeId?: string;
  options?: ChatbotExecutionOptions;
}): ChatbotExecutionResult {
  if (params.startNodeId && params.definition.nodes[params.startNodeId]) {
    return markChatbotResultInteraction(applyChatbotFlowStructureHash(executeNodeChain({
      definition: params.definition,
      state: clearChatbotInvalidReplyRepeat(params.state),
      flowId: params.flowId,
      nodeId: params.startNodeId,
      nowIso: params.nowIso,
      options: params.options,
    }), params.definition), params.nowIso);
  }

  if (!params.state.chatbotActive || !params.state.chatbotNodeId) {
    return markChatbotResultInteraction(applyChatbotFlowStructureHash(executeNodeChain({
      definition: params.definition,
      state: clearChatbotInvalidReplyRepeat(params.state),
      flowId: params.flowId,
      nodeId: params.definition.start,
      nowIso: params.nowIso,
      options: params.options,
    }), params.definition), params.nowIso);
  }

  const coherenceRestart = resolveRuntimeCoherenceRestart({
    flowId: params.flowId,
    definition: params.definition,
    state: params.state,
  });
  if (coherenceRestart) {
    const result = executeNodeChain({
      definition: params.definition,
      state: withChatbotRuntime(clearChatbotInvalidReplyRepeat(params.state), params.flowId, null, false),
      flowId: params.flowId,
      nodeId: params.definition.start,
      nowIso: params.nowIso,
      options: params.options,
    });
    return markChatbotResultInteraction(applyChatbotFlowStructureHash({
      ...result,
      events: [
        {
          event: "flow.runtime_coherence.restart_applied",
          flowId: params.flowId,
          fromNodeId: coherenceRestart.fromNodeId,
          toNodeId: coherenceRestart.toNodeId,
          reason: coherenceRestart.reason,
        },
        ...(result.events ?? []),
      ],
    }, params.definition), params.nowIso);
  }

  const inactivityReset = shouldResetChatbotByInactivity({
    definition: params.definition,
    state: params.state,
    nowIso: params.nowIso,
  });
  if (inactivityReset) {
    const result = executeNodeChain({
      definition: params.definition,
      state: withChatbotRuntime(clearChatbotInvalidReplyRepeat(params.state), params.flowId, null, false),
      flowId: params.flowId,
      nodeId: params.definition.start,
      nowIso: params.nowIso,
      options: params.options,
    });
    return markChatbotResultInteraction(applyChatbotFlowStructureHash({
      ...result,
      events: [
        {
          event: "flow.inactivity_reset.applied",
          flowId: params.flowId,
          fromNodeId: inactivityReset.fromNodeId,
          toNodeId: inactivityReset.toNodeId,
          idleMinutes: Math.floor(inactivityReset.idleMinutes),
          resetAfterMinutes: inactivityReset.resetAfterMinutes,
        },
        ...(result.events ?? []),
      ],
    }, params.definition), params.nowIso);
  }

  const currentNode = params.definition.nodes[params.state.chatbotNodeId];
  if (!currentNode) {
    return markChatbotResultInteraction({
      handled: false,
      state: clearChatbotRuntime(params.state),
    }, params.nowIso);
  }

  const globalBackCommand = findGlobalBackCommand(params.definition, params.inboundText, params.state);
  if (globalBackCommand) {
    const parentNodeId = findParentMenuNodeId(params.definition, params.state.chatbotNodeId);
    const currentMenuNode = params.definition.nodes[params.state.chatbotNodeId];
    if (!parentNodeId && currentMenuNode?.type === "menu") {
      return markChatbotResultInteraction(applyChatbotInvalidReplyRepeatGuard({
        result: {
          handled: true,
          state: withChatbotRuntime(params.state, params.flowId, params.state.chatbotNodeId, true),
          replyText: `${currentMenuNode.fallbackText ?? "Opção inválida."}\n\n${renderMenu(params.definition, currentMenuNode, params.state, params.options)}`,
          events: [],
        },
        flowId: params.flowId,
        nodeId: params.state.chatbotNodeId,
        outputFingerprint: `menu:${params.flowId}:${params.state.chatbotNodeId}:root_back_invalid`,
      }), params.nowIso);
    }
    const initialNodeId = getInitialChatbotAwaitingNodeId(params.definition);
    const targetNodeId = parentNodeId ?? initialNodeId;
    const result = executeNodeChain({
      definition: params.definition,
      state: clearChatbotInvalidReplyRepeat(params.state),
      flowId: params.flowId,
      nodeId: targetNodeId,
      nowIso: params.nowIso,
      options: params.options,
    });
    return markChatbotResultInteraction({
      ...result,
      events: [
        {
          event: "flow.global_command.applied",
          flowId: params.flowId,
          command: globalBackCommand.command,
          action: "BACK",
          fromNodeId: params.state.chatbotNodeId,
          toNodeId: targetNodeId,
        },
        ...(result.events ?? []),
      ],
    }, params.nowIso);
  }

  if (currentNode.type !== "menu") {
    if (currentNode.type === "capture") {
      const captured = validateCapturedInput(currentNode, params.inboundText);
      if (!captured.ok) {
        return markChatbotResultInteraction(applyChatbotInvalidReplyRepeatGuard({
          result: {
            handled: true,
            state: withChatbotRuntime(params.state, params.flowId, params.state.chatbotNodeId, true),
            replyText: renderChatbotTemplateText(currentNode.errorText ?? currentNode.text, params.state),
          },
          flowId: params.flowId,
          nodeId: params.state.chatbotNodeId,
          outputFingerprint: `capture:${params.flowId}:${params.state.chatbotNodeId}:${currentNode.field}:${currentNode.validation ?? "none"}`,
        }), params.nowIso);
      }
      const stateWithCapturedValue = mergeFlowMetadata({
        state: {
          ...clearChatbotInvalidReplyRepeat(params.state),
          answers: {
            ...(params.state.answers ?? {}),
            flowContext: {
              ...(isRecord(params.state.answers?.flowContext)
                ? params.state.answers?.flowContext
                : {}),
              [currentNode.field]: captured.value,
            },
          },
        },
        metadata: currentNode,
        flowId: params.flowId,
        nodeId: params.state.chatbotNodeId,
        source: "node",
        events: [],
      });
      return markChatbotResultInteraction(executeNodeChain({
        definition: params.definition,
        state: stateWithCapturedValue,
        flowId: params.flowId,
        nodeId: currentNode.next,
        nowIso: params.nowIso,
        options: params.options,
      }), params.nowIso);
    }
    if (currentNode.type === "consent") {
      return markChatbotResultInteraction(executeNodeChain({
        definition: params.definition,
        state: params.state,
        flowId: params.flowId,
        nodeId: params.state.chatbotNodeId,
        nowIso: params.nowIso,
        options: params.options,
      }), params.nowIso);
    }
    return markChatbotResultInteraction(executeNodeChain({
      definition: params.definition,
      state: clearChatbotInvalidReplyRepeat(params.state),
      flowId: params.flowId,
      nodeId: params.state.chatbotNodeId,
      nowIso: params.nowIso,
      options: params.options,
    }), params.nowIso);
  }

  const visibleOptions = getVisibleMenuOptions(currentNode, params.state, params.options);
  if (currentNode.autoSelectSingleVisibleOption === true && visibleOptions.length === 1) {
    const selectedOption = visibleOptions[0]!;
    const events: ChatbotExecutionEvent[] = [];
    const stateWithOptionContext = mergeFlowMetadata({
      state: clearChatbotInvalidReplyRepeat(params.state),
      metadata: selectedOption,
      flowId: params.flowId,
      nodeId: params.state.chatbotNodeId,
      source: "option",
      events,
    });
    const result = executeNodeChain({
      definition: params.definition,
      state: stateWithOptionContext,
      flowId: params.flowId,
      nodeId: selectedOption.next,
      nowIso: params.nowIso,
      options: params.options,
    });
    return markChatbotResultInteraction({
      ...result,
      events: [
        {
          event: "flow.node.auto_advanced",
          flowId: params.flowId,
          fromNodeId: params.state.chatbotNodeId,
          toNodeId: selectedOption.next,
        },
        ...events,
        ...(result.events ?? []),
      ],
    }, params.nowIso);
  }
  const choice = parseMenuSelection(params.inboundText);
  const menuUsesExplicitNumbers = visibleOptions.some((option) => parseExplicitMenuOptionNumber(option.label));
  const explicitOptionIndex =
    choice === null
      ? -1
      : visibleOptions.findIndex(
          (option) => parseExplicitMenuOptionNumber(option.label)?.number === choice
        );
  const selectedOptionIndex = explicitOptionIndex >= 0
    ? explicitOptionIndex
    : menuUsesExplicitNumbers
      ? -1
      : (choice ?? 0) - 1;
  if (choice === null || selectedOptionIndex < 0 || selectedOptionIndex >= visibleOptions.length) {
    const invalidSelectionAction = currentNode.invalidSelectionAction;
    if (invalidSelectionAction?.action === "HANDOFF") {
      const events: ChatbotExecutionEvent[] = [
        {
          event: "flow.invalid_selection.handoff_applied",
          flowId: params.flowId,
          nodeId: params.state.chatbotNodeId,
        },
      ];
      const stateWithInvalidContext = mergeFlowMetadata({
        state: params.state,
        metadata: invalidSelectionAction,
        flowId: params.flowId,
        nodeId: params.state.chatbotNodeId,
        source: "node",
        events,
      });
      const feedbackText = invalidSelectionAction.text
        ? renderChatbotTemplateText(invalidSelectionAction.text, stateWithInvalidContext)
        : DEFAULT_HANDOFF_FEEDBACK_TEXT;
      return markChatbotResultInteraction({
        handled: true,
        state: clearChatbotRuntime(stateWithInvalidContext),
        replyText: feedbackText,
        pendingHandoff: {
          feedbackText,
          summary: buildHandoffSummary(stateWithInvalidContext.answers?.flowContext, invalidSelectionAction),
          suggestedReply: buildSuggestedReply(
            stateWithInvalidContext.answers?.flowContext,
            stateWithInvalidContext.answers?.flowTags
          ),
          tags: stateWithInvalidContext.answers?.flowTags ?? [],
          nodeId: params.state.chatbotNodeId,
          departmentId: stateWithInvalidContext.departmentId ?? null,
          queueId: stateWithInvalidContext.queueId ?? null,
          closedText: invalidSelectionAction.closedText ?? null,
        },
        events,
      }, params.nowIso);
    }
    const fallbackText = currentNode.fallbackText
      ? renderChatbotTemplateText(String(currentNode.fallbackText), params.state)
      : null;
    return markChatbotResultInteraction(applyChatbotInvalidReplyRepeatGuard({
      result: {
        handled: true,
        state: withChatbotRuntime(params.state, params.flowId, params.state.chatbotNodeId, true),
        replyText: fallbackText
          ? `${fallbackText}\n\n${renderMenu(params.definition, currentNode, params.state, params.options)}`
          : renderMenu(params.definition, currentNode, params.state, params.options),
      },
      flowId: params.flowId,
      nodeId: params.state.chatbotNodeId,
      outputFingerprint: `menu:${params.flowId}:${params.state.chatbotNodeId}:invalid_selection`,
    }), params.nowIso);
  }

  const selectedOption = visibleOptions[selectedOptionIndex]!;
  const events: ChatbotExecutionEvent[] = [];
  const explicitOptionId =
    typeof selectedOption.optionId === "string" && selectedOption.optionId.trim()
      ? selectedOption.optionId.trim()
      : typeof selectedOption.id === "string" && selectedOption.id.trim()
        ? selectedOption.id.trim()
        : null;
  events.push({
    event: "flow.operational_option.accepted",
    flowId: params.flowId,
    nodeId: params.state.chatbotNodeId,
    optionIdentity: createHash("sha256")
      .update(JSON.stringify({
        schemaVersion: 1,
        flowId: params.flowId,
        nodeId: params.state.chatbotNodeId,
        ...(explicitOptionId
          ? { explicitOptionId }
          : {
              label: selectedOption.label.trim(),
              next: selectedOption.next,
              departmentId: selectedOption.departmentId ?? null,
              queueId: selectedOption.queueId ?? null,
            }),
      }))
      .digest("hex"),
    optionIdentityAuthority: explicitOptionId ? "explicit_stable_id" : "legacy_definition",
    optionLabel: selectedOption.label,
    selectedAt: params.nowIso,
  });
  const initialDepartmentMenuNodeIds = getInitialDepartmentMenuNodeIds(params.definition);
  if (initialDepartmentMenuNodeIds.has(params.state.chatbotNodeId) && selectedOption.departmentId) {
    events.push({
      event: "flow.department_option.accepted",
      flowId: params.flowId,
      nodeId: params.state.chatbotNodeId,
      optionIndex: selectedOptionIndex + 1,
      optionIdentity: createHash("sha256")
        .update(JSON.stringify({
          flowId: params.flowId,
          nodeId: params.state.chatbotNodeId,
          optionIndex: selectedOptionIndex + 1,
          label: selectedOption.label,
          departmentId: selectedOption.departmentId,
          queueId: selectedOption.queueId ?? null,
        }))
        .digest("hex"),
      optionLabel: selectedOption.label,
      departmentId: selectedOption.departmentId,
      queueId: selectedOption.queueId ?? null,
      selectedAt: params.nowIso,
    });
  }
  const stateWithOptionContext = mergeFlowMetadata({
    state: clearChatbotInvalidReplyRepeat(params.state),
    metadata: selectedOption,
    flowId: params.flowId,
    nodeId: params.state.chatbotNodeId,
    source: "option",
    events,
  });
  const result = executeNodeChain({
    definition: params.definition,
    state: stateWithOptionContext,
    flowId: params.flowId,
    nodeId: selectedOption.next,
    nowIso: params.nowIso,
    options: params.options,
  });
  return markChatbotResultInteraction({
    ...result,
    events: [...events, ...(result.events ?? [])],
  }, params.nowIso);
}
