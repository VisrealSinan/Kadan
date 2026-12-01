import { Route, Routes, useLocation, useNavigate } from "react-router";
import { Download } from "lucide-react";
import PersonaEditor from "../kadan/PersonaEditor";
import PetAvatar from "../kadan/PetAvatar";
import { useAgentPet } from "../kadan/PetContext";
import { storagePath, type Agent } from "./api";
import AgentHistory from "./AgentHistory";
import AgentMemories from "./AgentMemories";
import AgentTrash from "./AgentTrash";

const TABS = [
  ["", "Memories"],
  ["persona", "Personality"],
  ["history", "Chat history"],
  ["trash", "Trash"],
  ["backup", "Backup"],
] as const;

/** Download a copy of everything the agent has saved. Used here and in Settings › Your agent. */
export function AgentBackup({ agent }: { agent: Agent }) {
  return (
    <a className="button" href={`${storagePath(agent.key)}/export`} download>
      <Download size={15} />
      Download backup
    </a>
  );
}

function Backup({ agent }: { agent: Agent }) {
  return (
    <section className="page-card">
      <header>
        <h2>Backup</h2>
        <p>A copy of everything {agent.name} has saved. Downloading it doesn’t change anything.</p>
      </header>
      <div className="agent-editor-actions">
        <AgentBackup agent={agent} />
      </div>
    </section>
  );
}

export default function AgentPage({ agent }: { agent: Agent }) {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const current = pathname.replace(/^\/server\/agent\/?/, "").split("/")[0];
  return (
    <div className="srv-page">
      <header className="agent-page-head">
        <PetAvatar sheet={useAgentPet(agent.key)} seed={agent.key} size={64} state="waving" />
        <div>
          <h1>{agent.name}</h1>
          <p>Everything {agent.name} remembers and has saved.</p>
        </div>
      </header>
      <nav className="choice" aria-label={`${agent.name}’s data`}>
        {TABS.map(([path, label]) => (
          <button key={path} className={current === path ? "selected" : ""} aria-current={current === path ? "page" : undefined}
            onClick={() => navigate(path ? `/server/agent/${path}` : "/server/agent")}>
            {label}
          </button>
        ))}
      </nav>
      <Routes>
        <Route index element={<AgentMemories agent={agent} />} />
        <Route path="persona" element={<PersonaEditor agentKey={agent.key} agentName={agent.name} />} />
        <Route path="history" element={<AgentHistory agent={agent} />} />
        <Route path="trash" element={<AgentTrash agent={agent} />} />
        <Route path="backup" element={<Backup agent={agent} />} />
      </Routes>
    </div>
  );
}
