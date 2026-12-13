import React from "react";
import { LoadingSkeleton } from "./LoadingSkeleton";

interface ChartCardProps {
  title: string;
  subtitle?: string;
  loading?: boolean;
  isEmpty?: boolean;
  emptyMessage?: string;
  heightClass?: string;
  action?: React.ReactNode;
  children: React.ReactNode;
}

export const ChartCard: React.FC<ChartCardProps> = ({
  title,
  subtitle,
  loading = false,
  isEmpty = false,
  emptyMessage = "No recorded data available yet.",
  heightClass = "h-64",
  action,
  children,
}) => {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
      <div className="mb-4 flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-slate-100">{title}</h3>
          {subtitle && <p className="mt-0.5 text-xs text-slate-400">{subtitle}</p>}
        </div>
        {action}
      </div>

      {loading ? (
        <div className={`flex flex-col justify-center gap-3 ${heightClass}`}>
          <LoadingSkeleton className="h-6 w-3/4" />
          <LoadingSkeleton className="h-40 w-full" />
        </div>
      ) : isEmpty ? (
        <div
          className={`flex items-center justify-center rounded-lg border border-dashed border-slate-800 text-sm text-slate-500 ${heightClass}`}
        >
          {emptyMessage}
        </div>
      ) : (
        <div className={heightClass}>{children}</div>
      )}
    </div>
  );
};
