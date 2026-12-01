import { api } from "./api";

export type TailscalePlatform = "windows" | "linux" | "macos" | "other";

export type TailscaleConnectionState =
  | "not_installed"
  | "service_stopped"
  | "needs_login"
  | "needs_approval"
  | "stopped"
  | "starting"
  | "connected"
  | "error";

export type TailscaleSharingMode = "off" | "tailnet" | "funnel";
export type TailscaleActivationKind = "funnel" | "https" | "approval";

export interface TailscaleStatus {
  installed: boolean;
  platform: TailscalePlatform;
  state: TailscaleConnectionState;
  backend_state: string | null;
  online: boolean;
  dns_name: string | null;
  https_url: string | null;
  tailnet_name: string | null;
  account_name: string | null;
  auth_url: string | null;
  https_capable: boolean;
  funnel_capable: boolean;
  serve_enabled: boolean;
  funnel_enabled: boolean;
  sharing_mode: TailscaleSharingMode;
  target_port: number;
  conflict_target: string | null;
  activation_url: string | null;
  activation_kind: TailscaleActivationKind | null;
  download_url: string;
  permission_denied: boolean;
  message: string;
  error_code: string | null;
}

export interface SavedRemoteAccessInfo {
  public_url: string | null;
  tailnet_url: string | null;
  provider: "tailscale" | "manual" | null;
  tailscale_serve_enabled: boolean;
  tailscale_funnel_enabled: boolean;
  updated_at: string | null;
}

export interface RemoteAccessStatus {
  can_manage: boolean;
  owner_password_configured: boolean;
  tailscale: TailscaleStatus;
  saved: SavedRemoteAccessInfo;
}

export interface RemoteAccessActionResult {
  ok: boolean;
  message: string;
  error_code: string | null;
  auth_url: string | null;
  activation_url: string | null;
  activation_kind: TailscaleActivationKind | null;
  status: RemoteAccessStatus;
}

export type SetupStepId = "password" | "install" | "signin" | "sharing";
export type SetupStepState = "done" | "current" | "upcoming" | "warning";

export interface SetupStepSummary {
  id: SetupStepId;
  title: string;
  state: SetupStepState;
  detail: string;
  /** The service's own text, shown only under Details. */
  problemDetail?: string;
}

export function getRemoteAccessStatus(): Promise<RemoteAccessStatus> {
  return api<RemoteAccessStatus>("/remote-access/status");
}

export function startTailscaleLogin(): Promise<RemoteAccessActionResult> {
  return api<RemoteAccessActionResult>("/remote-access/tailscale/login", {}, "POST");
}

export function setTailscaleSharing(
  mode: TailscaleSharingMode,
): Promise<RemoteAccessActionResult> {
  return api<RemoteAccessActionResult>(
    "/remote-access/tailscale/sharing",
    { mode },
    "POST",
  );
}

export function remoteAccessOverallBadge(status: RemoteAccessStatus): {
  label: string;
  tone: "ok" | "warn" | "";
} {
  if (!status.owner_password_configured) {
    return { label: "Password needed", tone: "warn" };
  }
  if (status.tailscale.state === "connected") {
    if (status.tailscale.funnel_enabled) {
      return { label: "Public link on", tone: "ok" };
    }
    if (status.tailscale.serve_enabled) {
      return { label: "Private access on", tone: "ok" };
    }
    return { label: "Ready to turn on", tone: "warn" };
  }
  if (!status.tailscale.installed) {
    return { label: "Install Tailscale", tone: "" };
  }
  return { label: "Finish setup", tone: "warn" };
}

export function deriveTailscaleSetupSteps(
  status: RemoteAccessStatus,
): SetupStepSummary[] {
  const passwordDone = status.owner_password_configured;
  const installed = status.tailscale.installed;
  const connected = status.tailscale.state === "connected";
  const sharingOn =
    connected &&
    (status.tailscale.serve_enabled || status.tailscale.funnel_enabled);

  const passwordStep: SetupStepSummary = {
    id: "password",
    title: "Set your Kadan password",
    state: passwordDone ? "done" : "current",
    detail: passwordDone
      ? "Your Kadan password is set."
      : "Create an owner password above before turning on remote access.",
  };

  const installStep: SetupStepSummary = {
    id: "install",
    title: "Install Tailscale",
    state: installed ? "done" : passwordDone ? "current" : "upcoming",
    detail: installed
      ? "Tailscale is installed on this computer."
      : "Install the free Tailscale app on this computer, then click Check again.",
  };

  let signinDetail = "Sign in to Tailscale to connect this computer.";
  let signinState: SetupStepState = "upcoming";
  let signinProblem: string | undefined;
  if (connected) {
    signinState = "done";
    signinDetail = status.tailscale.account_name
      ? `Connected as ${status.tailscale.account_name}.`
      : status.tailscale.tailnet_name
        ? `Connected to ${status.tailscale.tailnet_name}.`
        : "Connected to Tailscale.";
  } else if (installed) {
    signinState = passwordDone ? "current" : "upcoming";
    if (status.tailscale.state === "service_stopped") {
      signinDetail =
        "Tailscale is installed, but it isn't running yet. Open the Tailscale app on this computer and click Check again.";
    } else if (status.tailscale.state === "needs_approval") {
      signinDetail =
        "This computer is waiting for approval in your Tailscale account.";
    } else if (status.tailscale.state === "stopped") {
      signinDetail = "Tailscale is paused on this computer. Turn it back on to connect.";
    } else if (status.tailscale.state === "starting") {
      signinDetail = "Tailscale is connecting…";
    } else if (status.tailscale.state === "error") {
      signinDetail = "Something went wrong with Tailscale. Click Check again.";
      signinProblem = status.tailscale.message || undefined;
    }
  }

  const signinStep: SetupStepSummary = {
    id: "signin",
    title: "Sign in to Tailscale",
    state: signinState,
    detail: signinDetail,
    ...(signinProblem ? { problemDetail: signinProblem } : {}),
  };

  let sharingState: SetupStepState = "upcoming";
  let sharingDetail =
    "Choose private access for your own devices, or also turn on a public link for external apps like ChatGPT.";
  if (sharingOn && !passwordDone) {
    sharingState = "warning";
    sharingDetail =
      "Tailscale sharing is on, but remote access is blocked until you set a Kadan password above.";
  } else if (sharingOn) {
    sharingState = "done";
    sharingDetail = status.tailscale.funnel_enabled
      ? "Private access and the public link for external apps are active."
      : "Private access for your own Tailscale devices is active.";
  } else if (connected && passwordDone) {
    sharingState = "current";
    if (status.tailscale.conflict_target) {
      sharingDetail =
        "Another app on this computer is currently using Tailscale's main address. Turning on Kadan remote access will switch it to Kadan.";
    }
  }

  const sharingStep: SetupStepSummary = {
    id: "sharing",
    title: "Turn on remote access",
    state: sharingState,
    detail: sharingDetail,
  };

  return [passwordStep, installStep, signinStep, sharingStep];
}

export function activeRemoteAddress(status: RemoteAccessStatus): string | null {
  if (
    status.tailscale.state === "connected" &&
    (status.tailscale.serve_enabled || status.tailscale.funnel_enabled) &&
    status.tailscale.https_url
  ) {
    return status.tailscale.https_url;
  }
  return status.saved.public_url || status.saved.tailnet_url || null;
}
