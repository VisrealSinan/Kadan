import { PlainError } from "./problem.ts";
export interface PendingMessage {
  id: string;
  content: string;
  generate: boolean;
  attachment_ids?: string[];
  /** Names and sizes of the attached files, so Edit can put them back on the draft. */
  attachments?: { id: string; name: string; size: number }[];
}

function validAttachments(value: unknown, ids: unknown): value is { id: string; name: string; size: number }[] {
  return Array.isArray(value) && Array.isArray(ids) && value.length === ids.length &&
    value.every((item, index) => item && typeof item === "object" && item.id === ids[index] &&
      typeof item.name === "string" && Number.isSafeInteger(item.size) && item.size >= 0);
}

export function chatStorageKeys(agentKey: string, conversationId: string) {
  const draft = `kadan.draft.${agentKey}`;
  return { draft, pending: `${draft}.${conversationId}.pending` };
}

export function readPending(raw: string | null): PendingMessage | null {
  try {
    const value = JSON.parse(raw || "null");
    if (
      !value || typeof value.id !== "string" ||
      typeof value.content !== "string" || typeof value.generate !== "boolean"
    ) {
      return null;
    }
    if (
      value.attachment_ids !== undefined &&
      !(Array.isArray(value.attachment_ids) && value.attachment_ids.length <= 100 &&
        value.attachment_ids.every((id: unknown) => typeof id === "string") &&
        new Set(value.attachment_ids).size === value.attachment_ids.length)
    ) {
      return null;
    }
    return {
      id: value.id,
      content: value.content,
      generate: value.generate,
      ...(value.attachment_ids !== undefined && { attachment_ids: value.attachment_ids }),
      ...(validAttachments(value.attachments, value.attachment_ids) && {
        attachments: value.attachments.map(({ id, name, size }: { id: string; name: string; size: number }) => ({ id, name, size })),
      }),
    };
  } catch {
    return null;
  }
}

export function copyPendingToDraft(draft: string, pending: PendingMessage): string {
  const text = draft ? `${draft}\n${pending.content}` : pending.content;
  if (text.length > 16000) {
    throw new PlainError("Shorten your draft to make room for this message.");
  }
  return text;
}

export function discardUnassignedPending(storage: Pick<Storage, "removeItem">, agentKey: string) {
  storage.removeItem(`kadan.draft.${agentKey}.pending`);
}

export function queueSend(pending: PendingMessage | null, next: PendingMessage): PendingMessage {
  if (pending && pending.id !== next.id) {
    throw new PlainError("Try again, edit, or discard your unsent message first.");
  }
  return pending || next;
}

export function confirmSend(
  pending: PendingMessage | null,
  messages: readonly { id: string }[],
): PendingMessage | null {
  return pending && !messages.some((message) => message.id === pending.id) ? pending : null;
}
