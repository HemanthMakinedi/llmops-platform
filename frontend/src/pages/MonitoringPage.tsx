import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertOctagon,
  Database,
  Gauge,
  RefreshCw,
  Timer,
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
import { DataTable, type TableColumn } from "../components/DataTable";
import { ErrorBanner } from "../components/ErrorBanner";
import { KpiCard } from "../components/KpiCard";
import { StatusBadge } from "../components/StatusBadge";
import type {
  CacheStats,
  MonitoringOverviewResponse,
  ProviderHealthItem,
  TrendBucketItem,
} from "../types/api";
import {
  formatLatency,
  formatNumber,
  formatPercent,
  formatShortBucket,
} from "../utils/format";

export const MonitoringPage: React.FC = () => {
  const [overview, setOverview] = useState<MonitoringOverviewResponse | null>(null);
  const [providerHealth, setProviderHealth] = useState<ProviderHealthItem[]>([]);
  const [trends, setTrends] = useState<TrendBucketItem[]>([]);
  const [cacheStats, setCacheStats] = useState<CacheStats | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);

  const loadMonitoring = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ov, prov, tr, cache] = await Promise.all([
        apiClient.getMonitoringOverview(),
        apiClient.getProviderHealth(),
        apiClient.getMonitoringTrends({ granularity: "hourly" }),
        apiClient.getCacheStats(),
      ]);
      setOverview(ov);
      setProviderHealth(prov);
      setTrends(tr);
      setCacheStats(cache);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadMonitoring();
  }, [loadMonitoring]);

  const trendData = trends.map((b) => ({
    time: formatShortBucket(b.bucket_start, "hourly"),
    totalRequests: b.total_requests,
    avgLatency: b.avg_latency_ms,
    errorRate: b.error_rate_percent,
  }));

  const percentileData = overview
    ? [
        { metric: "Min", ms: overview.min_latency_ms },
        { metric: "Avg", ms: overview.avg_latency_ms },
        { metric: "P50", ms: overview.p50_latency_ms },
        { metric: "P95", ms: overview.p95_latency_ms },
        { metric: "P99", ms: overview.p99_latency_ms },
        { metric: "Max", ms: overview.max_latency_ms },
      ]
    : [];

  const providerColumns: TableColumn<ProviderHealthItem>[] = [
    {
      key: "provider",
      header: "Provider",
      render: (row) => <span className="font-semibold">{row.provider}</span>,
    },
    {
      key: "status",
      header: "Health",
      render: (row) => <StatusBadge status={row.status} />,
    },
    {
      key: "availability",
      header: "Availability",
      align: "right",
      render: (row) => <span>{formatPercent(row.availability_percent)}</span>,
    },
    {
      key: "error_rate",
      header: "Error Rate",
      align: "right",
      render: (row) => <span>{formatPercent(row.error_rate_percent)}</span>,
    },
    {
      key: "requests",
      header: "Requests (OK / Fail)",
      align: "right",
      render: (row) => (
        <span>
          {formatNumber(row.total_requests)} ({row.successful_requests}/{row.failed_requests})
        </span>
      ),
    },
    {
      key: "latency",
      header: "Avg Latency",
      align: "right",
      render: (row) => <span>{formatLatency(row.avg_latency_ms)}</span>,
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-50">
            Monitoring
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            Latency percentiles (P50/P95/P99), real-outcome provider availability, error rates, and cache telemetry.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadMonitoring()}
          disabled={loading}
          className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-900 px-3.5 py-2 text-sm font-medium text-slate-200 transition hover:bg-slate-800 disabled:opacity-50"
        >
          <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      <ErrorBanner error={error} onRetry={() => void loadMonitoring()} />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
        <KpiCard
          title="P50 Latency"
          value={overview ? formatLatency(overview.p50_latency_ms) : "—"}
          icon={<Gauge className="h-4 w-4" />}
          loading={loading}
        />
        <KpiCard
          title="P95 Latency"
          value={overview ? formatLatency(overview.p95_latency_ms) : "—"}
          icon={<Gauge className="h-4 w-4" />}
          loading={loading}
          accent="amber"
        />
        <KpiCard
          title="P99 Latency"
          value={overview ? formatLatency(overview.p99_latency_ms) : "—"}
          icon={<Gauge className="h-4 w-4" />}
          loading={loading}
          accent="rose"
        />
        <KpiCard
          title="Error Rate"
          value={overview ? formatPercent(overview.error_frequency_percent) : "—"}
          subtitle={overview ? `${overview.error_count} errors` : undefined}
          icon={<AlertOctagon className="h-4 w-4" />}
          loading={loading}
          accent="rose"
        />
        <KpiCard
          title="Retry / Timeout"
          value={
            overview
              ? `${formatPercent(overview.retry_frequency_percent)} / ${formatPercent(overview.timeout_frequency_percent)}`
              : "—"
          }
          subtitle={
            overview
              ? `${overview.total_retries} retries, ${overview.timeout_count} timeouts`
              : undefined
          }
          icon={<Timer className="h-4 w-4" />}
          loading={loading}
        />
        <KpiCard
          title="Cache Hit Ratio"
          value={cacheStats ? formatPercent(cacheStats.cache_hit_ratio * 100) : "—"}
          badge={cacheStats?.backend ?? "disabled"}
          subtitle={
            cacheStats
              ? `${cacheStats.cache_hits} hits / ${cacheStats.cache_misses} misses`
              : undefined
          }
          icon={<Database className="h-4 w-4" />}
          loading={loading}
          accent="indigo"
        />
      </div>

      <div>
        <h2 className="mb-3 flex items-center gap-2 text-base font-semibold text-slate-100">
          <Activity className="h-4 w-4 text-indigo-400" />
          Provider Health (Calculated from Real Request Outcomes)
        </h2>
        <DataTable
          columns={providerColumns}
          data={providerHealth}
          rowKey={(row) => row.provider}
          loading={loading}
          emptyMessage="No providers registered."
        />
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <ChartCard
          title="Request Volume"
          subtitle="Hourly request throughput"
          loading={loading}
          isEmpty={trendData.length === 0}
        >
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={trendData}>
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
              <Area
                type="monotone"
                dataKey="totalRequests"
                name="Total Requests"
                stroke="#6366f1"
                fill="#6366f1"
                fillOpacity={0.25}
              />
            </AreaChart>
          </ResponsiveContainer>
        </ChartCard>

        <ChartCard
          title="Latency Distribution & Percentiles"
          subtitle="Min, Avg, P50, P95, P99, and Max latency (ms)"
          loading={loading}
          isEmpty={!overview || overview.total_requests === 0}
        >
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={percentileData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="metric" stroke="#94a3b8" fontSize={12} />
              <YAxis stroke="#94a3b8" fontSize={12} />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0f172a",
                  borderColor: "#334155",
                  color: "#f8fafc",
                }}
              />
              <Bar dataKey="ms" name="Latency (ms)" fill="#38bdf8" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>

        <ChartCard
          title="Latency Trends"
          subtitle="Hourly average latency (ms)"
          loading={loading}
          isEmpty={trendData.length === 0}
        >
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={trendData}>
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
              <Line
                type="monotone"
                dataKey="avgLatency"
                name="Avg Latency (ms)"
                stroke="#f59e0b"
                strokeWidth={2}
              />
            </LineChart>
          </ResponsiveContainer>
        </ChartCard>

        <ChartCard
          title="Error Rates Over Time"
          subtitle="Hourly failure rate (%)"
          loading={loading}
          isEmpty={trendData.length === 0}
        >
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={trendData}>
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
              />
            </LineChart>
          </ResponsiveContainer>
        </ChartCard>
      </div>
    </div>
  );
};
