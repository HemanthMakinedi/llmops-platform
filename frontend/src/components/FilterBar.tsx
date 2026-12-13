import React from "react";
import { RotateCcw, Search } from "lucide-react";

export interface FilterSelectOption {
  label: string;
  value: string;
}

export interface FilterSelectConfig {
  key: string;
  label: string;
  value: string;
  options: FilterSelectOption[];
  onChange: (value: string) => void;
}

interface FilterBarProps {
  searchValue?: string;
  searchPlaceholder?: string;
  onSearchChange?: (value: string) => void;
  selects?: FilterSelectConfig[];
  startDate?: string;
  endDate?: string;
  onStartDateChange?: (value: string) => void;
  onEndDateChange?: (value: string) => void;
  onReset?: () => void;
  children?: React.ReactNode;
}

export const FilterBar: React.FC<FilterBarProps> = ({
  searchValue,
  searchPlaceholder = "Search...",
  onSearchChange,
  selects = [],
  startDate,
  endDate,
  onStartDateChange,
  onEndDateChange,
  onReset,
  children,
}) => {
  return (
    <div className="flex flex-wrap items-end gap-3 rounded-xl border border-slate-800 bg-slate-900/70 p-4">
      {onSearchChange && (
        <div className="min-w-[220px] flex-1">
          <label className="mb-1 block text-xs font-medium text-slate-400">
            Search
          </label>
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
            <input
              type="text"
              value={searchValue ?? ""}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder={searchPlaceholder}
              aria-label="Search"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 py-1.5 pl-9 pr-3 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
            />
          </div>
        </div>
      )}

      {selects.map((sel) => (
        <div key={sel.key} className="min-w-[140px]">
          <label
            htmlFor={`filter-${sel.key}`}
            className="mb-1 block text-xs font-medium text-slate-400"
          >
            {sel.label}
          </label>
          <select
            id={`filter-${sel.key}`}
            value={sel.value}
            onChange={(e) => sel.onChange(e.target.value)}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-slate-100 focus:border-indigo-500 focus:outline-none"
          >
            {sel.options.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
      ))}

      {onStartDateChange && (
        <div>
          <label
            htmlFor="filter-start-date"
            className="mb-1 block text-xs font-medium text-slate-400"
          >
            From
          </label>
          <input
            id="filter-start-date"
            type="datetime-local"
            value={startDate ?? ""}
            onChange={(e) => onStartDateChange(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-sm text-slate-100 focus:border-indigo-500 focus:outline-none"
          />
        </div>
      )}

      {onEndDateChange && (
        <div>
          <label
            htmlFor="filter-end-date"
            className="mb-1 block text-xs font-medium text-slate-400"
          >
            To
          </label>
          <input
            id="filter-end-date"
            type="datetime-local"
            value={endDate ?? ""}
            onChange={(e) => onEndDateChange(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-sm text-slate-100 focus:border-indigo-500 focus:outline-none"
          />
        </div>
      )}

      {children}

      {onReset && (
        <button
          type="button"
          onClick={onReset}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-sm font-medium text-slate-200 transition hover:bg-slate-700"
        >
          <RotateCcw className="h-3.5 w-3.5" />
          Reset
        </button>
      )}
    </div>
  );
};
