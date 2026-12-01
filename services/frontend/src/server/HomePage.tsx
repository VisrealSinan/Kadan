import { useNavigate } from "react-router";
import { ChevronRight } from "lucide-react";
import PetAvatar from "../kadan/PetAvatar";
import { useAgentPet } from "../kadan/PetContext";
import { formatBytes, storagePath, usePoll, type Agent } from "./api";
import { PageHeader } from "./common";

interface Stats {
  resources: Record<string, number>;
  storage_bytes: number;
  database_bytes: number;
  trashed_resources: number;
  trashed_assets: number;
}

function AgentCard({ agent }: { agent: Agent }) {
  const navigate = useNavigate();
  const stats = usePoll<Stats>(`${storagePath(agent.key)}/stats`, 30000);
  const memories = stats.data?.resources.memory ?? 0;
  return (
    <button className="srv-card srv-agent-card" onClick={() => navigate("/server/agent")}>
      <PetAvatar sheet={useAgentPet(agent.key)} seed={agent.key} size={56} state="waving" />
      <span className="srv-agent-card-text">
        <strong>{agent.name}</strong>
        <span>
          {stats.data
            ? `${memories} ${memories === 1 ? "memory" : "memories"} · ${formatBytes(stats.data.storage_bytes + stats.data.database_bytes)} saved`
            : "Your agent’s memories, persona and history"}
        </span>
      </span>
      <ChevronRight size={18} aria-hidden="true" />
    </button>
  );
}

export default function HomePage({ agent }: { agent: Agent | null }) {
  return (
    <div className="srv-page">
      <PageHeader title="Home" />
      <div className="srv-two">
        {agent && <AgentCard agent={agent} />}
      </div>
    </div>
  );
}
