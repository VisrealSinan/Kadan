import type { MetricsResponse } from "../hikari/api/generated/types.gen";
import ProblemMessage from "../kadan/ProblemMessage";
import { Loading } from "../kadan/ui";
import { usePoll } from "./api";

/** Plain names for memory meters; graphics cards are numbered from one for people. */
export function meterLabel(label: string): string {
  const gpu = /GPU (\d+)/i.exec(label);
  if (gpu) return `Graphics card ${Number(gpu[1]) + 1} memory`;
  if (/ram|system/i.test(label)) return "Computer memory";
  return label.replace(/ used$/i, "");
}

function Meter({ label, used, total, unit }: { label: string; used: number; total: number; unit: string }) {
  const share = total > 0 ? Math.min(100, (used / total) * 100) : 0;
  return (
    <div className="advanced-meter">
      <div className="advanced-meter-text">
        <span>{label}</span>
        <span>{used.toFixed(1)} of {total.toFixed(0)} {unit}</span>
      </div>
      <div className="advanced-meter-bar" role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={total} aria-valuenow={used}>
        <span style={{ width: `${share}%` }} />
      </div>
    </div>
  );
}

/** How much memory the computer running Kadan is using right now. */
export default function MemoryMeters() {
  const metrics = usePoll<MetricsResponse>("/hikari/v1/metrics", 5000);
  return (
    <section className="advanced-group" aria-labelledby="advanced-memory">
      <h4 id="advanced-memory">Memory in use</h4>
      <p className="field-hint settings-row-note">Shows total memory use on the computer running Kadan.</p>
      {metrics.data?.resources.length ? (
        metrics.data.resources.map((meter) => (
          <Meter key={meter.label} label={meterLabel(meter.label)} used={meter.used} total={meter.total} unit="GB" />
        ))
      ) : metrics.error ? (
        <ProblemMessage error={metrics.error} onRetry={metrics.reload} />
      ) : (
        <Loading>Checking memory…</Loading>
      )}
    </section>
  );
}
