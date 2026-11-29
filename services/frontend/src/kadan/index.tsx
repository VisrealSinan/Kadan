import App from "./App";
import OwnerAuthGate from "./OwnerAuthGate";
import "./styles.css";

export default function KadanRoot() {
  return (
    <OwnerAuthGate>
      <App />
    </OwnerAuthGate>
  );
}
