import { useNavigate } from "react-router";
import { ChevronRight } from "lucide-react";
import type { MetricsResponse } from "../hikari/api/generated/types.gen";
import PetAvatar from "../kadan/PetAvatar";
import { useAgentPet } from "../kadan/PetContext";
import ProblemMessage from "../kadan/ProblemMessage";
import { formatBytes, storagePath, usePoll, type Agent } from "./api";
import { Meter, PageHeader } from "./common";

interface Stats {
  resources: Record<string, number>;
  storage_bytes: number;
  database_bytes: number;
  trashed_resources: number;
  trashed_assets: number;
}

/** Plain names for memory meters; graphics cards are numbered from one for people. */
export function meterLabel(label: string): string {
  const gpu = /GPU (\d+)/i.exec(label);
  if (gpu) return `Graphics card ${Number(gpu[1]) + 1} memory`;
  if (/ram|system/i.test(label)) return "Computer memory";
  return label.replace(/ used$/i, "");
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
  const metrics = usePoll<MetricsResponse>("/hikari/v1/metrics", 5000);

  return (
    <div className="srv-page">
      <PageHeader title="Home" />

      <div className="srv-two">
        {agent && <AgentCard agent={agent} />}
        <section className="srv-card">
          <header className="srv-card-head">
            <h2>Memory in use</h2>
            <p>Includes everything running on this computer, not only Kadan.</p>
          </header>
          {metrics.data?.resources.length ? (
            metrics.data.resources.map((meter) => (
              <Meter key={meter.label} label={meterLabel(meter.label)} used={meter.used} total={meter.total} unit="GB" />
            ))
          ) : (
            metrics.error
              ? <ProblemMessage error={metrics.error} onRetry={metrics.reload} />
              : <p className="field-hint">Checking memory…</p>
          )}
        </section>
      </div>
    </div>
  );
}
