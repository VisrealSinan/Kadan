import RemoteAccessSettings from "../RemoteAccessSettings";
import { useServerAddress } from "../../server/address";
import type { SettingsSectionProps } from "./types";

export default function RemoteAccessSection({ linked, onBackToGroupChat }: SettingsSectionProps) {
  const address = useServerAddress();
  return (
    <RemoteAccessSettings
      autoFocusSection={linked}
      onBackToGroupChat={onBackToGroupChat}
      serverAddress={address}
    />
  );
}
