import React from "react";
import { LoadingSkeleton } from "./LoadingSkeleton";

interface KpiCardProps {
  title: string;
  value: string;
  subtitle?: string;
  badge?: string;
  icon?: React.ReactNode;
  loading?: boolean;
  accent?: "default" | "emerald" | "amber" | "rose" | "indigo";
}

const ACCENT_RING: Record<NonNullable<KpiCardProps["accent"]>, string> = {
  default: "border-slate-800",
  emerald: "border-emerald-500/25",
  amber: "border-amber-500/25",
  rose: "border-rose-500/25",
  indigo: "border-indigo-500/25",
};

export const KpiCard: React.FC<KpiCardProps> = ({
  title,
  value,
  subtitle,
  badge,
  icon,
  loading = false,
  accent = "default",
}) => {
  return (
    <div
      className={`rounded-xl border bg-slate-900/70 p-4 shadow-sm transition hover:border-slate-700 ${ACCENT_RING[accent]}`}
    >
      <div className="flex items-start justify-between gap-2">
        <span className="text-xs font-medium uppercase tracking-wider text-slate-400">
          {title}
        </span>
        {icon && <span className="text-slate-400">{icon}</span>}
      </div>

      <div className="mt-2">
        {loading ? (
          <LoadingSkeleton className="h-8 w-28" />
        ) : (
          <div className="text-2xl font-semibold tracking-tight text-slate-50">
            {value}
          </div>
        )}
      </div>

      {(subtitle || badge) && !loading && (
        <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-slate-400">
          {badge && (
            <span className="rounded bg-slate-800 px-1.5 py-0.5 font-medium text-slate-300">
              {badge}
            </span>
          )}
          {subtitle && <span>{subtitle}</span>}
        </div>
      )}
    </div>
  );
};
