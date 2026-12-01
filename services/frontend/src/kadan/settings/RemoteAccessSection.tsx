import { useState } from "react";
import { Check, Copy } from "lucide-react";
import RemoteAccessSettings from "../RemoteAccessSettings";
import { useServerAddress } from "../../server/address";
import type { SettingsSectionProps } from "./types";

function CopyAddress({ value }: { value: string }) {
  const [copied, setCopied] = useState(false);
  const [failed, setFailed] = useState(false);
  return (
    <div className="settings-copy">
      <code>{value}</code>
      <button type="button" className="button" aria-label="Copy link" onClick={() => {
        navigator.clipboard.writeText(value).then(() => {
          setCopied(true);
          setFailed(false);
          setTimeout(() => setCopied(false), 1800);
        }, () => setFailed(true));
      }}>
        {copied ? <Check size={14} /> : <Copy size={14} />}
        {copied ? "Copied" : "Copy"}
      </button>
      {failed && <span className="field-hint" role="alert">Can't copy the link. Select it and copy it.</span>}
    </div>
  );
}

export default function RemoteAccessSection({ linked, onBackToGroupChat }: SettingsSectionProps) {
  const address = useServerAddress();
  return (
    <>
      <RemoteAccessSettings
        variant="kadan"
        autoFocusSection={linked}
        onBackToGroupChat={onBackToGroupChat}
      />
      <section className="page-card settings-card" aria-labelledby="connect-kadan-title">
        <header className="settings-section-head">
          <h2 id="connect-kadan-title">Use Kadan on another computer</h2>
        </header>
        <p className="field-hint settings-row-note">
          Copy the link below. On the other computer, open Kadan and go to{" "}
          <strong>Settings → Computers & folders → Change</strong>. Choose <strong>Another computer</strong>{" "}
          and paste the link.
        </p>
        {address && <CopyAddress value={address} />}
      </section>
    </>
  );
}
