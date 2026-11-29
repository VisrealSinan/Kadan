import { client } from "../hikari/api/generated/client.gen";
import OwnerAuthGate from "../kadan/OwnerAuthGate";
import ServerApp from "./App";
import "../kadan/styles.css";
import "./server.css";

// Hikari's API is served under /hikari; generated paths start at /v1.
client.setConfig({ baseUrl: "/hikari" });

export default function ServerRoot() {
  return (
    <OwnerAuthGate>
      <ServerApp />
    </OwnerAuthGate>
  );
}
