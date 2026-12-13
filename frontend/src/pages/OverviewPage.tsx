import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  CheckCircle2,
  Clock,
  Coins,
  Cpu,
  RefreshCw,
} from "lucide-react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { apiClient } from "../api/client";
import { ChartCard } from "../components/ChartCard";
import { ErrorBanner } from "../components/ErrorBanner";
import { KpiCard } from "../components/KpiCard";
import type {
  CostOverviewResponse,
  DailyCostItem,
  MonitoringOverviewResponse,
  TrendBucketItem,
} from "../types/api";
import {
  formatCurrency,
  formatLatency,
  formatNumber,
  formatPercent,
  formatShortBucket,
  toNumber,
} from "../utils/format";

export const OverviewPage: React.FC = () => {
  const [overview, setOverview] = useState<MonitoringOverviewResponse | null>(null);
  const [costOverview, setCostOverview] = useState<CostOverviewResponse | null>(null);
  const [trends, setTrends] = useState<TrendBucketItem[]>([]);
  const [dailyCosts, setDailyCosts] = useState<DailyCostItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [monRes, costRes, trendRes, dailyRes] = await Promise.all([
        apiClient.getMonitoringOverview(),
        apiClient.getCostOverview(),
        apiClient.getMonitoringTrends({ granularity: "hourly" }),
        apiClient.getDailyCosts(),
      ]);
      setOverview(monRes);
      setCostOverview(costRes);
      setTrends(trendRes);
      setDailyCosts(dailyRes);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const trendChartData = trends.map((b) => ({
    time: formatShortBucket(b.bucket_start, "hourly"),
    total: b.total_requests,
    success: b.success_count,
    failed: b.failure_count,
    inputTokens: b.input_tokens,
    outputTokens: b.output_tokens,
    errorRate: b.error_rate_percent,
  }));

  const costChartData = dailyCosts.map((d) => ({
    date: d.date,
    estimatedCost: toNumber(d.estimated_cost),
    inputCost: toNumber(d.input_cost),
    outputCost: toNumber(d.output_cost),
  }));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-50">
            Overview Dashboard
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            Real-time gateway telemetry computed directly from persisted request records.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadData()}
          disabled={loading}
          className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-900 px-3.5 py-2 text-sm font-medium text-slate-200 transition hover:bg-slate-800 disabled:opacity-50"
        >
          <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      <ErrorBanner error={error} onRetry={() => void loadData()} />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-5">
        <KpiCard
          title="Total Requests"
          value={overview ? formatNumber(overview.total_requests) : "—"}
          subtitle={
            overview
              ? `${formatNumber(overview.successful_requests)} ok / ${formatNumber(overview.failed_requests)} failed`
              : undefined
          }
          icon={<Activity className="h-4 w-4" />}
          loading={loading}
        />
        <KpiCard
          title="Total Tokens"
          value={overview ? formatNumber(overview.total_tokens) : "—"}
          subtitle={
            overview
              ? `${formatNumber(overview.input_tokens)} in / ${formatNumber(overview.output_tokens)} out`
              : undefined
          }
          icon={<Cpu className="h-4 w-4" />}
          loading={loading}
          accent="indigo"
        />
        <KpiCard
          title="Total Estimated Cost"
          value={
            costOverview
              ? formatCurrency(costOverview.total_estimated_cost, costOverview.currency)
              : "—"
          }
          badge={costOverview?.label ?? "Estimated Cost"}
          subtitle={
            costOverview
              ? `${costOverview.priced_requests} priced requests`
              : undefined
          }
          icon={<Coins className="h-4 w-4" />}
          loading={loading}
          accent="emerald"
        />
        <KpiCard
          title="Success Rate"
          value={overview ? formatPercent(overview.success_rate_percent) : "—"}
          subtitle={
            overview
              ? `Failure rate ${formatPercent(overview.failure_rate_percent)}`
              : undefined
          }
          icon={<CheckCircle2 className="h-4 w-4" />}
          loading={loading}
          accent="emerald"
        />
        <KpiCard
          title="Average Latency"
          value={overview ? formatLatency(overview.avg_latency_ms) : "—"}
          subtitle={
            overview ? `P95: ${formatLatency(overview.p95_latency_ms)}` : undefined
          }
          icon={<Clock className="h-4 w-4" />}
          loading={loading}
          accent="amber"
        />
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <ChartCard
          title="Request Volume"
          subtitle="Hourly successful vs failed requests"
          loading={loading}
          isEmpty={trendChartData.length === 0}
        >
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={trendChartData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="time" stroke="#94a3b8" fontSize={12} />
              <YAxis stroke="#94a3b8" fontSize={12} allowDecimals={false} />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0f172a",
                  borderColor: "#334155",
                  color: "#f8fafc",
                }}
              />
              <Legend />
              <Area
                type="monotone"
                dataKey="success"
                name="Successful"
                stroke="#10b981"
                fill="#10b981"
                fillOpacity={0.2}
              />
              <Area
                type="monotone"
                dataKey="failed"
                name="Failed"
                stroke="#f43f5e"
                fill="#f43f5e"
                fillOpacity={0.2}
              />
            </AreaChart>
          </ResponsiveContainer>
        </ChartCard>

        <ChartCard
          title="Cost Trends"
          subtitle="Daily Estimated Cost breakdown"
          loading={loading}
          isEmpty={costChartData.length === 0}
        >
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={costChartData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="date" stroke="#94a3b8" fontSize={12} />
              <YAxis stroke="#94a3b8" fontSize={12} />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0f172a",
                  borderColor: "#334155",
                  color: "#f8fafc",
                }}
              />
              <Legend />
              <Area
                type="monotone"
                dataKey="estimatedCost"
                name="Estimated Cost"
                stroke="#6366f1"
                fill="#6366f1"
                fillOpacity={0.25}
              />
            </AreaChart>
          </ResponsiveContainer>
        </ChartCard>

        <ChartCard
          title="Token Trends"
          subtitle="Hourly input vs output token volume"
          loading={loading}
          isEmpty={trendChartData.length === 0}
        >
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={trendChartData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="time" stroke="#94a3b8" fontSize={12} />
              <YAxis stroke="#94a3b8" fontSize={12} />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0f172a",
                  borderColor: "#334155",
                  color: "#f8fafc",
                }}
              />
              <Legend />
              <Bar dataKey="inputTokens" name="Input Tokens" fill="#38bdf8" radius={[4, 4, 0, 0]} />
              <Bar dataKey="outputTokens" name="Output Tokens" fill="#a855f7" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>

        <ChartCard
          title="Error Trends"
          subtitle="Hourly error rate percentage"
          loading={loading}
          isEmpty={trendChartData.length === 0}
        >
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={trendChartData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="time" stroke="#94a3b8" fontSize={12} />
              <YAxis stroke="#94a3b8" fontSize={12} domain={[0, 100]} />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0f172a",
                  borderColor: "#334155",
                  color: "#f8fafc",
                }}
              />
              <Legend />
              <Line
                type="monotone"
                dataKey="errorRate"
                name="Error Rate (%)"
                stroke="#f43f5e"
                strokeWidth={2}
                dot={{ r: 3 }}
              />
            </LineChart>
          </ResponsiveContainer>
        </ChartCard>
      </div>
    </div>
  );
};
