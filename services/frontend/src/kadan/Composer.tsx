import { useState, type ReactNode } from "react";
import type { ChatAttachments } from "./attachments";
import AttachmentPicker from "./AttachmentPicker";
import ChatComposer, { type DiscardedMessage, type UnsentMessage } from "./ChatComposer";
import ProblemMessage from "./ProblemMessage";
import type { Status } from "./types";

export function readiness(status: Status | null) {
  const storage = status?.tsuchi.state === "ready";
  return { storage, chat: storage && status?.hikari.state === "ready" };
}

function attention(status: Status | null) {
  if (!status) return null;
  if (status.tsuchi.state !== "ready")
    return { label: "Storage offline · check Kadan Server", detail: status.tsuchi.message };
  const hikari = status.hikari;
  if (hikari.state === "ready") return null;
  return {
    label:
      hikari.state === "model_required"
        ? hikari.download_state === "downloading"
          ? "Downloading model in Kadan Server · notes only"
          : "Download a model in Kadan Server · notes only"
        : "Server inference offline · notes only",
    detail: hikari.message,
  };
}

interface Props {
  agentName: string;
  attachments: ChatAttachments;
  value: string;
  onChange: (value: string) => void;
  onSend: (generate: boolean) => void;
  onStop?: () => void;
  sending: boolean;
  stopping?: boolean;
  blocked: boolean;
  status: Status | null;
  pet: ReactNode;
  autoFocus?: boolean;
  onDictating: (active: boolean) => void;
  /** The chat's problem, shown first above the composer. */
  problem?: ReactNode;
  unsent?: UnsentMessage | null;
  discarded?: DiscardedMessage | null;
}

/** Agent chat's composer: the shared ChatComposer with notes, attachments and voice. */
export default function Composer({
  agentName,
  attachments,
  value,
  onChange,
  onSend,
  onStop,
  sending,
  stopping,
  blocked,
  status,
  pet,
  autoFocus,
  onDictating,
  problem,
  unsent,
  discarded,
}: Props) {
  const [attachmentError, setAttachmentError] = useState<unknown>("");
  const ready = readiness(status);
  const issue = attention(status);
  const empty = !value.trim();
  const sendLocked = sending || blocked || !attachments.ready;
  return (
    <ChatComposer
      id="message"
      label={ready.chat ? `Message ${agentName}` : "Write a note"}
      placeholder={ready.chat ? `Message ${agentName}` : "Write a note"}
      value={value}
      onChange={onChange}
      onSubmit={() => onSend(ready.chat)}
      canSend={!sendLocked && !empty && ready.storage}
      sendLabel={ready.chat ? "Send" : "Save note"}
      sending={sending}
      autoFocus={autoFocus}
      // Keep typing while the agent replies, as in a text conversation.
      disabled={blocked || !ready.storage}
      onStop={onStop}
      stopping={stopping}
      stopHint="Stops current and queued replies in this chat. Background tasks keep running."
      attach={{
        label: "Attach files",
        title: "Attach files · up to 10 files, 100 MiB total",
        disabled: blocked || !ready.storage,
        onFiles: (files) => {
          try { attachments.add(files); setAttachmentError(""); }
          catch (error) { setAttachmentError(error); }
        },
      }}
      voice={ready.chat}
      onDictating={onDictating}
      more={ready.chat ? [{
        label: "Save as note",
        title: "Save without a reply",
        disabled: sendLocked || empty,
        onSelect: () => onSend(false),
      }] : undefined}
      perch={pet}
      problem={<>
        {problem}
        <ProblemMessage error={attachmentError} onDismiss={() => setAttachmentError("")} />
      </>}
      unsent={unsent}
      discarded={discarded}
      status={issue && (
        <p className="attention" role="status" title={issue.detail}>
          <span className="dot warn" />
          {issue.label}
        </p>
      )}
      context={<AttachmentPicker attachments={attachments} disabled={blocked} />}
    />
  );
}
