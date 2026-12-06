import type { HealthState } from "../lib/schemas";
import "./StatusPill.css";

const LABELS: Record<HealthState, string> = {
  up: "Up",
  down: "Down",
  unknown: "Belum dicek",
};

export function StatusPill({ state }: { state: HealthState }) {
  return (
    <span className={`pill pill--${state}`}>
      <span className="pill__dot" aria-hidden="true" />
      {LABELS[state]}
    </span>
  );
}
