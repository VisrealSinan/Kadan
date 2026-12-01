import { useEffect, useRef, useState } from "react";
import { Search } from "lucide-react";
import ConfirmDialog from "../kadan/ConfirmDialog";
import { busyLabel } from "../kadan/confirmLabels";
import ProblemMessage from "../kadan/ProblemMessage";
import { retryable } from "../kadan/problem";
import { EmptyState, Loading, Notice } from "../kadan/ui";
import type { Resource } from "../kadan/types";
import { formatWhen, getJson, kadanPath, sendJson, storagePath, useAction, type Agent } from "./api";

function MemoryEditor({ agent, memory, onSaved, onForgotten, onClose }: {
  agent: Agent;
  memory: Resource;
  onSaved: (memory: Resource) => void;
  onForgotten: () => void;
  onClose: () => void;
}) {
  const [title, setTitle] = useState(memory.title);
  const [markdown, setMarkdown] = useState(memory.markdown);
  const [base, setBase] = useState(memory);
  const [confirmForget, setConfirmForget] = useState(false);
  const action = useAction();
  const changed = title.trim() !== base.title || markdown !== base.markdown;

  // **Try again** saves what is typed now on top of the version loaded now.
  const latest = useRef({ title, markdown, version: base.version });
  useEffect(() => { latest.current = { title, markdown, version: base.version }; });

  async function save() {
    const { title, markdown, version } = latest.current;
    await action.run(async () => {
      try {
        const saved = await sendJson<Resource>(`${kadanPath(agent.key)}/memories/${memory.id}`, "PUT", {
          title: title.trim(), markdown, expected_version: version,
        });
        setBase(saved);
        onSaved(saved);
      } catch (error) {
        // Load the version saved elsewhere quietly, so **Try again** saves on top of it.
        const fresh = await getJson<Resource>(`${kadanPath(agent.key)}/memories/${memory.id}`).catch(() => null);
        if (fresh) setBase(fresh);
        throw retryable(error, () => void save());
      }
    });
  }

  return (
    <section className="page-card agent-editor" aria-label={`Memory: ${memory.title}`}>
      <label>
        Title
        <input value={title} maxLength={500} disabled={action.busy} onChange={(event) => setTitle(event.target.value)} />
      </label>
      <label>
        What {agent.name} remembers
        <textarea rows={10} value={markdown} disabled={action.busy} onChange={(event) => setMarkdown(event.target.value)} />
      </label>
      <p className="field-hint">Changes take effect on {agent.name}’s next reply. Last saved {formatWhen(base.updated_at)}.</p>
      <ProblemMessage error={action.error} about={{ item: "memory" }} retrying={action.busy}
        onDismiss={() => action.setError("")} />
      <div className="agent-editor-actions">
        <button className="button danger" disabled={action.busy} onClick={() => setConfirmForget(true)}>Move to Trash</button>
        <span className="agent-spacer" />
        <button disabled={action.busy} onClick={onClose}>Close</button>
        <button className="primary" disabled={action.busy || !changed || !title.trim()} onClick={() => void save()}>
          {action.busy ? busyLabel("Save") : "Save"}
        </button>
      </div>
      {confirmForget && (
        <ConfirmDialog
          title={`Move "${base.title}" to Trash?`}
          message={`${agent.name} forgets it until you restore it from Trash.`}
          confirm="Move to Trash"
          onConfirm={() => action.run(async () => {
            await sendJson(`${storagePath(agent.key)}/resources/${memory.id}?expected_version=${base.version}`, "DELETE");
            onForgotten();
          })}
          onClose={() => setConfirmForget(false)}
        />
      )}
    </section>
  );
}

export default function AgentMemories({ agent }: { agent: Agent }) {
  const [query, setQuery] = useState("");
  const [memories, setMemories] = useState<Resource[] | null>(null);
  const [error, setError] = useState<unknown>("");
  const [open, setOpen] = useState<Resource | null>(null);
  const [notice, setNotice] = useState("");
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const timer = setTimeout(() => {
      getJson<Resource[]>(`${kadanPath(agent.key)}/memories?limit=200&q=${encodeURIComponent(query.trim())}`, controller.signal)
        .then((rows) => { setMemories(rows); setError(""); })
        .catch((failure) => !controller.signal.aborted && setError(failure));
    }, 200);
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [agent.key, query, refresh]);

  return (
    <div className="agent-data">
      <p className="field-hint">
        {agent.name} decides what to remember while you chat. Here you can read those memories, fix anything that’s wrong
        or have {agent.name} forget something.
      </p>
      <label className="agent-search">
        <Search size={15} aria-hidden="true" />
        <input type="search" placeholder="Search memories" aria-label="Search memories" value={query}
          onChange={(event) => setQuery(event.target.value)} />
      </label>
      {notice && <Notice tone="success" onDismiss={() => setNotice("")}>{notice}</Notice>}
      <ProblemMessage error={error} onRetry={() => setRefresh((value) => value + 1)} />
      {open && (
        <MemoryEditor key={open.id} agent={agent} memory={open}
          onSaved={(saved) => {
            setNotice(`Saved “${saved.title}”.`);
            setMemories((rows) => rows?.map((row) => (row.id === saved.id ? saved : row)) ?? rows);
          }}
          onForgotten={() => {
            setNotice(`${agent.name} forgot “${open.title}”. It’s in Trash if you change your mind.`);
            setOpen(null);
            setRefresh((value) => value + 1);
          }}
          onClose={() => setOpen(null)} />
      )}
      {!memories && !error && <Loading>Loading memories…</Loading>}
      {memories && memories.length === 0 && (
        <EmptyState>{query ? "No memories match that search." : `${agent.name} hasn’t saved any memories yet.`}</EmptyState>
      )}
      {memories && memories.length > 0 && (
        <ul className="agent-list">
          {memories.map((memory) => (
            <li key={memory.id}>
              <button className={open?.id === memory.id ? "selected" : ""} onClick={() => setOpen(memory)}>
                <strong>{memory.title}</strong>
                <span>{memory.markdown.replace(/\s+/g, " ").slice(0, 160)}</span>
                <small>{formatWhen(memory.updated_at)}</small>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
