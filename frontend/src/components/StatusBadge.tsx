import React from "react";

interface StatusBadgeProps {
  status: string;
}

const STYLE_MAP: Record<string, string> = {
  success: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  healthy: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  available: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  up: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  ok: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  ready: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  degraded: "border-amber-500/30 bg-amber-500/10 text-amber-300",
  timeout: "border-amber-500/30 bg-amber-500/10 text-amber-300",
  unpriced: "border-amber-500/30 bg-amber-500/10 text-amber-300",
  error: "border-rose-500/30 bg-rose-500/10 text-rose-300",
  unhealthy: "border-rose-500/30 bg-rose-500/10 text-rose-300",
  down: "border-rose-500/30 bg-rose-500/10 text-rose-300",
  not_ready: "border-rose-500/30 bg-rose-500/10 text-rose-300",
  unavailable: "border-slate-600/50 bg-slate-800/70 text-slate-300",
  no_data: "border-slate-600/50 bg-slate-800/70 text-slate-400",
  disabled: "border-slate-600/50 bg-slate-800/70 text-slate-400",
};

export const StatusBadge: React.FC<StatusBadgeProps> = ({ status }) => {
  const normalized = status.toLowerCase();
  const styles =
    STYLE_MAP[normalized] ?? "border-slate-600/50 bg-slate-800/70 text-slate-200";
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize ${styles}`}
    >
      {status.replace(/_/g, " ")}
    </span>
  );
};
