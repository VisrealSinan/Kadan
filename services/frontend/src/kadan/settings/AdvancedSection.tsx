import Activity from "../../server/Activity";
import ConnectOtherApps from "../../server/ConnectOtherApps";
import MemoryMeters from "../../server/MemoryMeters";
import ThisComputer, { Collapsible, Troubleshooting } from "../../server/ThisComputer";
import type { SettingsSectionProps } from "./types";

/** Troubleshooting that works wherever Kadan runs. */
function Diagnostics() {
  return (
    <>
      <MemoryMeters />
      <Collapsible title="Activity" hint="What the AI models have worked on recently.">
        <Activity />
      </Collapsible>
      <ConnectOtherApps />
    </>
  );
}

/**
 * Advanced: one status line with Restart and the start-up choices; everything else sits
 * behind More options and Troubleshooting. Starting and stopping only work in the Kadan app.
 */
export default function AdvancedSection({ desktopMode, onOpenServerSettings }: SettingsSectionProps) {
  if (desktopMode) return <ThisComputer onOpenServerSettings={onOpenServerSettings} troubleshooting={<Diagnostics />} />;
  return (
    <>
      <section className="page-card settings-card">
        <p className="settings-elsewhere-text">
          To start, stop, or restart Kadan, open the Kadan app on the computer where it runs.
        </p>
      </section>
      <Troubleshooting>
        <Diagnostics />
      </Troubleshooting>
    </>
  );
}
