import { ArrowUpRight } from "lucide-react";
import {
  SHARING_CHOICES,
  signinStepView,
  type RemoteAccessStatus,
  type SharingChoice,
  type TailscaleActivation,
  type TailscaleSharingMode,
} from "./remoteAccess";
import { ProblemDetails } from "./ProblemMessage";
import { Button, Notice } from "./ui";

interface Props {
  /** The Tailscale step being shown. Earlier steps are already done. */
  step: "install" | "signin" | "sharing";
  status: RemoteAccessStatus;
  /** The Tailscale action that is running, if any. */
  busy: "login" | TailscaleSharingMode | null;
  checking: boolean;
  waitingForSignIn: boolean;
  authUrl: string | null;
  activation: TailscaleActivation | null;
  sharingChoice: SharingChoice;
  onSharingChoice: (choice: SharingChoice) => void;
  onSignIn: () => void;
  onTurnOn: (mode: TailscaleSharingMode) => void;
  onCheckNow: () => void;
}

function OpenLink({ href, primary, children }: { href: string; primary?: boolean; children: string }) {
  return (
    <a className={primary ? "button primary" : "button"} href={href} target="_blank" rel="noreferrer">
      {children}
      <ArrowUpRight size={14} aria-hidden="true" />
    </a>
  );
}

/** The body of the current Tailscale step: one hint and one main action. */
export default function TailscaleSetupSection({
  step,
  status,
  busy,
  checking,
  waitingForSignIn,
  authUrl,
  activation,
  sharingChoice,
  onSharingChoice,
  onSignIn,
  onTurnOn,
  onCheckNow,
}: Props) {
  const ts = status.tailscale;
  const anyBusy = busy !== null;

  const checkNow = (
    <p className="field-hint remote-access-autocheck">
      Kadan checks on its own.
      <Button className="remote-access-check" disabled={checking || anyBusy} onClick={onCheckNow}>
        Check now
      </Button>
    </p>
  );

  if (step === "install") {
    return (
      <>
        <p className="field-hint">
          Tailscale is a free app that lets your devices reach this computer safely.
        </p>
        <div className="remote-access-actions">
          <OpenLink href={ts.download_url} primary>Download Tailscale</OpenLink>
        </div>
        {checkNow}
      </>
    );
  }

  if (step === "signin") {
    const view = signinStepView(ts, waitingForSignIn);
    const signInLink = waitingForSignIn ? authUrl : null;
    return (
      <>
        <p className="field-hint">{view.hint}</p>
        <ProblemDetails detail={view.detail} />
        {view.action !== "none" && (
          <div className="remote-access-actions">
            {view.action === "approve" && ts.activation_url && (
              <OpenLink href={ts.activation_url} primary>Open Tailscale</OpenLink>
            )}
            {view.action === "resume" && (
              <Button variant="primary" busy={busy === "login"} disabled={anyBusy} onClick={onSignIn}>
                Turn on Tailscale
              </Button>
            )}
            {view.action === "signin" && signInLink && (
              <>
                <OpenLink href={signInLink} primary>Open sign-in page</OpenLink>
                <Button busy={busy === "login"} busyLabel="Opening Tailscale…" disabled={anyBusy} onClick={onSignIn}>
                  Get a new sign-in link
                </Button>
              </>
            )}
            {view.action === "signin" && !signInLink && (
              <Button variant="primary" busy={busy === "login"} busyLabel="Opening Tailscale…" disabled={anyBusy} onClick={onSignIn}>
                Sign in to Tailscale
              </Button>
            )}
          </div>
        )}
        {checkNow}
      </>
    );
  }

  if (activation) {
    return (
      <>
        <p className="field-hint">Follow the instructions in your Tailscale settings, then select Try again.</p>
        <ProblemDetails detail={activation.message} />
        <div className="remote-access-actions">
          <OpenLink href={activation.url} primary>Open Tailscale settings</OpenLink>
          <Button
            disabled={anyBusy || checking}
            busy={activation.retryMode !== null && busy === activation.retryMode}
            busyLabel="Trying again…"
            onClick={() => (activation.retryMode ? onTurnOn(activation.retryMode) : onCheckNow())}
          >
            Try again
          </Button>
        </div>
      </>
    );
  }

  return (
    <>
      <fieldset className="remote-access-choices" disabled={anyBusy}>
        <legend className="sr-only">Who can reach Kadan</legend>
        {SHARING_CHOICES.map((choice) => (
          <label
            key={choice.value}
            className={`remote-access-choice${sharingChoice === choice.value ? " is-selected" : ""}`}
          >
            <input
              type="radio"
              name="remote-access-sharing"
              value={choice.value}
              checked={sharingChoice === choice.value}
              onChange={() => onSharingChoice(choice.value)}
            />
            <span>
              <strong>{choice.label}</strong>
              <span className="field-hint">{choice.hint}</span>
            </span>
          </label>
        ))}
      </fieldset>
      {ts.conflict_target && (
        <Notice tone="warning">
          Another app is using this computer's Tailscale address. If you turn on access, Kadan will take over that address.
        </Notice>
      )}
      <div className="remote-access-actions">
        <Button
          variant="primary"
          busy={busy === sharingChoice}
          disabled={anyBusy}
          onClick={() => onTurnOn(sharingChoice)}
        >
          Turn on
        </Button>
      </div>
    </>
  );
}
