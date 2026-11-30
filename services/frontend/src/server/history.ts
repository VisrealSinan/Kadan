import type { Resource } from "../kadan/types";

export interface DeleteMessagePayload {
  expected_version: number;
  kind: Resource["kind"];
  title: string;
  markdown: string;
  parent_id: string | null;
  tags: string[];
  sources: { label: string; url: string }[];
  attachment_ids: string[];
  messages: Resource["messages"];
  compacted_summary?: string | null;
  compacted_through_message_id?: string | null;
  compacted_at?: string | null;
  memory_extracted_through_message_id?: string | null;
}

/**
 * Build the versioned Tsuchi conversation update that removes one message
 * while keeping compaction and memory-extraction cursors anchored to remaining
 * messages (or clearing them when the first message is removed).
 */
export function buildDeleteMessagePayload(
  chat: Resource,
  messageId: string,
): DeleteMessagePayload | null {
  const deletedIndex = chat.messages.findIndex((message) => message.id === messageId);
  if (deletedIndex === -1) return null;

  const previousMessageId = deletedIndex > 0 ? chat.messages[deletedIndex - 1].id : null;
  const payload: DeleteMessagePayload = {
    expected_version: chat.version,
    kind: chat.kind,
    title: chat.title,
    markdown: chat.markdown,
    parent_id: chat.parent_id,
    tags: chat.tags,
    sources: chat.sources,
    attachment_ids: chat.attachment_ids,
    messages: chat.messages.filter((message) => message.id !== messageId),
  };

  if (chat.compacted_through_message_id === messageId) {
    if (previousMessageId && chat.compacted_summary?.trim()) {
      payload.compacted_summary = chat.compacted_summary;
      payload.compacted_through_message_id = previousMessageId;
      if (chat.compacted_at != null) payload.compacted_at = chat.compacted_at;
    } else {
      payload.compacted_summary = null;
      payload.compacted_through_message_id = null;
      payload.compacted_at = null;
    }
  }

  if (chat.memory_extracted_through_message_id === messageId) {
    payload.memory_extracted_through_message_id = previousMessageId;
  }

  return payload;
}
