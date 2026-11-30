import { useEffect, useState } from "react";
import { Trash2 } from "lucide-react";
import Markdown from "../kadan/Markdown";
import type { ConversationSummary, Resource } from "../kadan/types";
import { formatWhen, getJson, kadanPath, sendJson, storagePath, useAction, type Agent } from "./api";

const PAGE = 50;

export default function AgentHistory({ agent }: { agent: Agent }) {
  const [chat, setChat] = useState<Resource | null | undefined>(undefined);
  const [shown, setShown] = useState(PAGE);
  const [error, setError] = useState("");
  const action = useAction();

  useEffect(() => {
    const controller = new AbortController();
    getJson<ConversationSummary[]>(`${kadanPath(agent.key)}/conversations`, controller.signal)
      .then(async (rows) => {
        const latest = [...rows].sort((a, b) => b.updated_at.localeCompare(a.updated_at))[0];
        setChat(latest ? await getJson<Resource>(`${kadanPath(agent.key)}/resources/${latest.id}`, controller.signal) : null);
      })
      .catch((failure) => !controller.signal.aborted && setError((failure as Error).message));
    return () => controller.abort();
  }, [agent.key]);

  if (error) return <p className="error" role="alert">{error}</p>;
  if (chat === undefined) return <p className="srv-loading">Loading chat history…</p>;
  if (!chat) return <p className="srv-empty">You and {agent.name} haven’t chatted yet.</p>;
  const visible = chat.messages.filter((message) => message.role === "user" || message.role === "assistant");
  if (!visible.length) return <p className="srv-empty">No messages in this chat.</p>;

  const deleteMessage = async (messageId: string) => {
    if (!window.confirm("Delete this message?")) return;
    await action.run(async () => {
      const updated = await sendJson<Resource>(`${storagePath(agent.key)}/resources/${chat.id}`, "PUT", {
        expected_version: chat.version,
        kind: chat.kind,
        title: chat.title,
        markdown: chat.markdown,
        parent_id: chat.parent_id,
        tags: chat.tags,
        sources: chat.sources,
        attachment_ids: chat.attachment_ids,
        messages: chat.messages.filter((message) => message.id !== messageId),
      });
      setChat(updated);
    });
  };

  const messages = visible.slice(-shown);
  const hidden = visible.length - messages.length;
  return (
    <div className="srv-stack">
      <p className="field-hint">
        Your chat with {agent.name}. {visible.length} {visible.length === 1 ? "message" : "messages"}. To keep chatting, open the Kadan app.
      </p>
      {action.error && <p className="error" role="alert">{action.error}</p>}
      {hidden > 0 && <button className="button srv-earlier" onClick={() => setShown((value) => value + PAGE)}>Show {Math.min(PAGE, hidden)} earlier messages</button>}
      <ol className="srv-history">
        {messages.map((message) => (
          <li key={message.id} className={message.role === "user" ? "from-you" : "from-agent"}>
            <header>
              <strong>{message.role === "user" ? "You" : agent.name}</strong>
              <time dateTime={message.created_at}>{formatWhen(message.created_at)}</time>
              <button type="button" className="icon" aria-label="Delete message" title="Delete message"
                disabled={action.busy} onClick={() => void deleteMessage(message.id)}>
                <Trash2 size={14} aria-hidden="true" />
              </button>
            </header>
            <Markdown>{message.content}</Markdown>
          </li>
        ))}
      </ol>
    </div>
  );
}
