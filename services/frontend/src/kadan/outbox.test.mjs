import assert from "node:assert/strict";
import { test } from "node:test";
import { chatStorageKeys, confirmSend, copyPendingToDraft, discardUnassignedPending, queueSend, readPending } from "./outbox.ts";

const first = { id: "a", content: "First", generate: true };
const next = { id: "b", content: "Next draft", generate: false };

test("copying an unassigned submission preserves newer draft text and the pending submission", () => {
  const pending = Object.freeze({ ...first });
  assert.equal(copyPendingToDraft("Newer draft", pending), "Newer draft\nFirst");
  assert.equal(copyPendingToDraft("", pending), "First");
  assert.deepEqual(pending, first);
  assert.throws(() => copyPendingToDraft("x".repeat(16000), pending), /Shorten your draft/);
});

test("discarding an unassigned submission leaves scoped pending messages and drafts intact", () => {
  const keys = chatStorageKeys("agent", "conversation");
  const storage = new Map([
    ["kadan.draft.agent.pending", JSON.stringify(first)],
    [keys.pending, JSON.stringify(next)],
    [keys.draft, "Newer draft"],
    ["kadan.draft.another-agent.pending", JSON.stringify(first)],
  ]);
  const unassigned = readPending(storage.get("kadan.draft.agent.pending"));
  assert.equal(copyPendingToDraft(storage.get(keys.draft), unassigned), "Newer draft\nFirst");
  assert.deepEqual(readPending(storage.get(keys.pending)), next);
  discardUnassignedPending({ removeItem: (key) => storage.delete(key) }, "agent");
  assert.equal(storage.has("kadan.draft.agent.pending"), false);
  assert.deepEqual(readPending(storage.get(keys.pending)), next);
  assert.equal(storage.get(keys.draft), "Newer draft");
  assert.deepEqual(readPending(storage.get("kadan.draft.another-agent.pending")), first);
});

test("changing the active conversation preserves each conversation's unconfirmed send", () => {
  const storage = new Map();
  const original = chatStorageKeys("agent", "original");
  const replacement = chatStorageKeys("agent", "replacement");
  storage.set(original.pending, JSON.stringify(first));
  storage.set(original.draft, "Still writing");

  assert.equal(readPending(storage.get(replacement.pending)), null);
  assert.equal(storage.get(replacement.draft), "Still writing");
  storage.set(replacement.pending, JSON.stringify(next));
  assert.deepEqual(readPending(storage.get(original.pending)), first);

  assert.equal(confirmSend(readPending(storage.get(replacement.pending)), [next]), null);
  storage.delete(replacement.pending);
  assert.deepEqual(readPending(storage.get(original.pending)), first);
  assert.equal(readPending(storage.get(chatStorageKeys("another-agent", "original").pending)), null);
});

test("a failed send cannot be overwritten by the next draft", () => {
  const pending = queueSend(null, first);
  assert.throws(() => queueSend(pending, next), /Try again, edit, or discard your unsent message first/);
  assert.deepEqual(pending, first);
  assert.deepEqual(queueSend(pending, first), first);
});

test("reload preserves the original ID, text and send mode until confirmed", () => {
  const pending = readPending(JSON.stringify(first));
  assert.deepEqual(confirmSend(pending, [{ id: "older" }]), first);
  assert.equal(confirmSend(pending, [{ id: first.id }]), null);
});

test("a confirmed save removes recovery text rather than restoring it as a draft", () => {
  const pending = confirmSend(readPending(JSON.stringify(first)), [first]);
  assert.equal(pending, null);
  assert.deepEqual(queueSend(pending, next), next);
});

test("malformed outbox records do not become sends", () => {
  for (const raw of [null, "broken", "{}", JSON.stringify({ ...first, generate: "yes" })]) {
    assert.equal(readPending(raw), null);
  }
});

test("attachment retries preserve ordered snapshots", () => {
  const pending = { ...first, attachment_ids: ["file-b", "file-a"] };
  const restored = readPending(JSON.stringify(pending));
  assert.deepEqual(restored, pending);
  assert.deepEqual(queueSend(restored, { ...pending, attachment_ids: ["new-file"] }), pending);
  assert.equal(confirmSend(restored, [{ id: pending.id }]), null);
  for (const attachment_ids of [["a", "a"], [1], Array(101).fill("a"), "a"]) {
    assert.equal(readPending(JSON.stringify({ ...pending, attachment_ids })), null);
  }
});

test("legacy pending messages drop retired persona and reference fields while keeping content", () => {
  const legacy = { ...first, persona: "old-persona", references: [{ resource_id: "space", expected_version: 2, title: "Plan" }] };
  const restored = readPending(JSON.stringify(legacy));
  assert.deepEqual(restored, first);
});

test("pending messages keep attachment names only when they match the attached files", () => {
  const attachments = [{ id: "a", name: "a.txt", size: 1 }, { id: "b", name: "b.png", size: 2 }];
  const stored = { id: "m", content: "Look", generate: true, attachment_ids: ["a", "b"], attachments };
  assert.deepEqual(readPending(JSON.stringify(stored)), stored);
  const mismatched = readPending(JSON.stringify({ ...stored, attachments: [attachments[1], attachments[0]] }));
  assert.equal("attachments" in mismatched, false);
  assert.deepEqual(mismatched.attachment_ids, ["a", "b"]);
  const malformed = readPending(JSON.stringify({ ...stored, attachments: [{ id: "a", name: 3, size: 1 }, attachments[1]] }));
  assert.equal("attachments" in malformed, false);
});
