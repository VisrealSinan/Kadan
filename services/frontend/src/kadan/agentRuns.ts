import type { AgentRun, Asset, ImageJob, Message, Resource, Status } from "./types.ts";

export type MessageReceipt = "Sending…" | "Delivered" | "Read";

export const activeRun = (run: AgentRun) => run.status === "queued" || run.status === "running";
export const cancellableImage = (job: ImageJob) => job.status === "queued" || job.status === "running";

export function isModelReadyForRead(hikari: Status["hikari"] | undefined): boolean {
  if (hikari?.state !== "ready") return false;
  // Subscriptions route through Hikari with model_id === null and no local residency state.
  return hikari.model_id === null || hikari.model_state === "ready";
}

export function currentResponseOutcome(conversation: Resource, runs: AgentRun[]): AgentRun | undefined {
  const latest = runs.filter(run => run.conversation_id === conversation.id).at(-1);
  if (!latest || latest.status !== "cancelled") return;
  const lastUser = conversation.messages.filter(message => message.role === "user").at(-1);
  if (lastUser && latest.trigger_message_id !== lastUser.id && lastUser.created_at > latest.created_at) return;
  return latest;
}

export function messageReceipt(
  conversationId: string,
  visible: Message[],
  lastUserIndex: number,
  outgoing: Message | null,
  runs: AgentRun[],
  hikari: Status["hikari"] | undefined,
  runsLoaded = true,
): MessageReceipt | null {
  if (lastUserIndex < 0) return null;
  const lastUser = visible[lastUserIndex];
  if (!lastUser) return null;
  if (lastUser === outgoing) return "Sending…";
  if (!runsLoaded) return null;

  const modelReady = isModelReadyForRead(hikari);
  const readByRun = runs.some((run) => {
    if (run.conversation_id !== conversationId) return false;
    if (run.trigger_message_id !== lastUser.id) return false;
    if (run.status === "completed") return !run.error;
    if (run.status === "running") return Boolean(run.read_at) && modelReady;
    return false;
  });

  return readByRun ? "Read" : "Delivered";
}

export function responseProgress(runs: AgentRun[], hikari: Status["hikari"] | undefined): string | null {
  if (!runs.some(activeRun)) return null;
  if (hikari?.state === "model_required" && hikari.download_state === "downloading")
    return "Kadan Server is downloading the chat model…";
  if (!runs.some((run) => run.status === "running")) return "Response queued…";
  if (hikari?.state === "ready" && hikari.model_state === "loading")
    return "Getting the chat model ready…";
  if (hikari?.state === "ready" && hikari.model_state === "ready" && hikari.inference_stage === "reading")
    return "Reading…";
  return "Waiting for response…";
}

export function imageStatus(job: ImageJob): string | null {
  switch (job.status) {
    case "queued": return "Image queued";
    case "running": return "Generating image…";
    case "cancelling": return "Stopping image…";
    case "cancelled": return "Image cancelled";
    case "failed": return `Image failed: ${job.error || "Generation failed."}`;
    case "completed": return job.delivered_message_id ? null : "Image ready · awaiting delivery";
  }
}

function isAfter(a: string | undefined, b: string | undefined): boolean {
  if (!a || !b) return false;
  const ta = Date.parse(a);
  const tb = Date.parse(b);
  if (Number.isFinite(ta) && Number.isFinite(tb)) return ta > tb;
  return a > b;
}

export function visibleImageJobs(conversation: Resource, images: ImageJob[]): ImageJob[] {
  const scoped = images.filter((job) => job.conversation_id === conversation.id);
  const lastUser = conversation.messages.filter((message) => message.role === "user").at(-1);
  return scoped.filter((job, index) => {
    if (!imageStatus(job)) return false;
    if (job.status !== "failed" && job.status !== "cancelled") return true;
    const supersededByJob = scoped.some(
      (other, otherIndex) =>
        other.id !== job.id &&
        (isAfter(other.created_at, job.created_at) ||
          (other.created_at === job.created_at && otherIndex > index)),
    );
    if (supersededByJob) return false;
    const settledAt = job.updated_at || job.created_at;
    if (lastUser && isAfter(lastUser.created_at, settledAt)) return false;
    return true;
  });
}

export function isImageAsset(asset: Asset): boolean {
  return asset.is_image && asset.media_type.startsWith("image/");
}

/** A poll can finish after a newer send; never replace confirmed messages with an older snapshot. */
export function latestConversation(current: Resource, incoming: Resource): Resource {
  return current.id === incoming.id && incoming.version > current.version ? incoming : current;
}
