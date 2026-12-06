import type { ReactNode } from "react";

interface MetricCardProps {
  label: string;
  value: ReactNode;
  hint?: string;
  inverted?: boolean;
  loading?: boolean;
}

export function MetricCard({
  label,
  value,
  hint,
  inverted = false,
  loading = false,
}: MetricCardProps) {
  const className = inverted ? "metric metric--inverted" : "metric";

  return (
    <div className={className}>
      <span className="metric__label">{label}</span>
      <span className="metric__value">{loading ? "—" : value}</span>
      {hint ? <span className="metric__hint">{hint}</span> : null}
    </div>
  );
}
