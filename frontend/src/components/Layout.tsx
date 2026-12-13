import React, { useEffect, useState } from "react";
import {
  Activity,
  DollarSign,
  FileText,
  LayoutDashboard,
  Menu,
  Sparkles,
  X,
} from "lucide-react";
import { apiClient } from "../api/client";
import type { HealthResponse } from "../types/api";
import { StatusBadge } from "./StatusBadge";

export type NavPage =
  | "overview"
  | "playground"
  | "logs"
  | "monitoring"
  | "cost";

interface NavItem {
  id: NavPage;
  label: string;
  icon: React.ReactNode;
}

const NAV_ITEMS: NavItem[] = [
  {
    id: "overview",
    label: "Overview Dashboard",
    icon: <LayoutDashboard className="h-4 w-4" />,
  },
  {
    id: "playground",
    label: "AI Playground",
    icon: <Sparkles className="h-4 w-4" />,
  },
  {
    id: "logs",
    label: "Request Logs",
    icon: <FileText className="h-4 w-4" />,
  },
  {
    id: "monitoring",
    label: "Monitoring",
    icon: <Activity className="h-4 w-4" />,
  },
  {
    id: "cost",
    label: "Cost Analytics",
    icon: <DollarSign className="h-4 w-4" />,
  },
];

interface LayoutProps {
  activePage: NavPage;
  onNavigate: (page: NavPage) => void;
  children: React.ReactNode;
}

export const Layout: React.FC<LayoutProps> = ({
  activePage,
  onNavigate,
  children,
}) => {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState(false);

  useEffect(() => {
    let active = true;
    apiClient
      .getHealth()
      .then((res) => {
        if (active) {
          setHealth(res);
          setHealthError(false);
        }
      })
      .catch(() => {
        if (active) setHealthError(true);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleSelect = (page: NavPage) => {
    onNavigate(page);
    setMobileOpen(false);
  };

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 lg:flex">
      {/* Mobile Header */}
      <header className="flex items-center justify-between border-b border-slate-800 bg-slate-900/80 px-4 py-3 lg:hidden">
        <div className="flex items-center gap-2">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 font-bold text-white">
            L
          </div>
          <span className="font-semibold tracking-tight">LLMOps Platform</span>
        </div>
        <button
          type="button"
          aria-label="Toggle navigation"
          onClick={() => setMobileOpen((prev) => !prev)}
          className="rounded-lg border border-slate-700 p-1.5 text-slate-300"
        >
          {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </header>

      {/* Sidebar */}
      <aside
        className={`${
          mobileOpen ? "block" : "hidden"
        } w-full shrink-0 border-b border-slate-800 bg-slate-900/60 p-4 lg:flex lg:min-h-screen lg:w-64 lg:flex-col lg:justify-between lg:border-b-0 lg:border-r`}
      >
        <div>
          <div className="hidden items-center gap-2.5 px-2 pb-6 pt-1 lg:flex">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-sm font-bold text-white">
              L
            </div>
            <div>
              <div className="text-sm font-semibold text-slate-100">
                LLMOps Platform
              </div>
              <div className="text-xs text-slate-400">
                Gateway & Observability
              </div>
            </div>
          </div>

          <nav aria-label="Primary navigation" className="space-y-1">
            {NAV_ITEMS.map((item) => {
              const isActive = activePage === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => handleSelect(item.id)}
                  className={`flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition ${
                    isActive
                      ? "bg-indigo-600/20 text-indigo-300 ring-1 ring-inset ring-indigo-500/40"
                      : "text-slate-400 hover:bg-slate-800/60 hover:text-slate-100"
                  }`}
                >
                  {item.icon}
                  {item.label}
                </button>
              );
            })}
          </nav>
        </div>

        <div className="mt-6 rounded-xl border border-slate-800 bg-slate-950/70 p-3 text-xs">
          <div className="flex items-center justify-between">
            <span className="text-slate-400">API Status</span>
            {health ? (
              <StatusBadge status={health.status} />
            ) : healthError ? (
              <StatusBadge status="down" />
            ) : (
              <span className="text-slate-500">Checking…</span>
            )}
          </div>
          {health && (
            <div className="mt-2 space-y-0.5 text-slate-500">
              <div>Version: {health.version}</div>
              <div>Env: {health.environment}</div>
            </div>
          )}
        </div>
      </aside>

      {/* Main Content */}
      <main className="min-w-0 flex-1 p-4 sm:p-6 lg:p-8">{children}</main>
    </div>
  );
};
