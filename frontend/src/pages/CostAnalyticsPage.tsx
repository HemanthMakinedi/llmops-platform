import React, { useCallback, useEffect, useRef, useState } from "react";
import { Coins, Plus, RefreshCw, TrendingUp } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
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
import type {
  CostOverviewResponse,
  DailyCostItem,
  ModelCostItem,
  ModelPricingItem,
  MonthlyCostItem,
  ProviderCatalogItem,
  ProviderCostItem,
  TrendBucketItem,
} from "../types/api";
import {
  formatCurrency,
  formatNumber,
  formatShortBucket,
  formatTimestamp,
  toNumber,
} from "../utils/format";

export const CostAnalyticsPage: React.FC = () => {
  const [overview, setOverview] = useState<CostOverviewResponse | null>(null);
  const [daily, setDaily] = useState<DailyCostItem[]>([]);
  const [monthly, setMonthly] = useState<MonthlyCostItem[]>([]);
  const [byProvider, setByProvider] = useState<ProviderCostItem[]>([]);
  const [byModel, setByModel] = useState<ModelCostItem[]>([]);
  const [tokenTrends, setTokenTrends] = useState<TrendBucketItem[]>([]);
  const [pricingList, setPricingList] = useState<ModelPricingItem[]>([]);
  const [providers, setProviders] = useState<ProviderCatalogItem[]>([]);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);

  const [formProvider, setFormProvider] = useState("");
  const [formModel, setFormModel] = useState("");
  const [formInputPrice, setFormInputPrice] = useState("0");
  const [formOutputPrice, setFormOutputPrice] = useState("0");
  const [savingPricing, setSavingPricing] = useState(false);
  const [pricingError, setPricingError] = useState<unknown>(null);
  const initializedFormRef = useRef(false);

  const loadCostData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ov, d, m, prov, mod, tr, pr, cat] = await Promise.all([
        apiClient.getCostOverview(),
        apiClient.getDailyCosts(),
        apiClient.getMonthlyCosts(),
        apiClient.getProviderCosts(),
        apiClient.getModelCosts(),
        apiClient.getMonitoringTrends({ granularity: "daily" }),
        apiClient.listPricing(),
        apiClient.listProviders(),
      ]);
      setOverview(ov);
      setDaily(d);
      setMonthly(m);
      setByProvider(prov);
      setByModel(mod);
      setTokenTrends(tr);
      setPricingList(pr);
      setProviders(cat);

      if (!initializedFormRef.current && cat.length > 0) {
        initializedFormRef.current = true;
        setFormProvider(cat[0].name);
        setFormModel(cat[0].models[0]?.name ?? "");
      }
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadCostData();
  }, [loadCostData]);

  const handleSavePricing = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!formProvider || !formModel) return;
    setSavingPricing(true);
    setPricingError(null);
    try {
      await apiClient.createPricing({
        provider: formProvider,
        model: formModel,
        input_price_per_million: formInputPrice,
        output_price_per_million: formOutputPrice,
        currency: "USD",
      });
      await loadCostData();
    } catch (err) {
      setPricingError(err);
    } finally {
      setSavingPricing(false);
    }
  };

  const dailyData = daily.map((d) => ({
    date: d.date,
    inputCost: toNumber(d.input_cost),
    outputCost: toNumber(d.output_cost),
    estimatedCost: toNumber(d.estimated_cost),
  }));

  const monthlyData = monthly.map((m) => ({
    month: m.month,
    estimatedCost: toNumber(m.estimated_cost),
  }));

  const providerChartData = byProvider.map((p) => ({
    provider: p.provider,
    estimatedCost: toNumber(p.estimated_cost),
  }));

  const modelChartData = byModel.map((m) => ({
    model: m.model,
    inputCost: toNumber(m.input_cost),
    outputCost: toNumber(m.output_cost),
  }));

  const tokenChartData = tokenTrends.map((t) => ({
    date: formatShortBucket(t.bucket_start, "daily"),
    inputTokens: t.input_tokens,
    outputTokens: t.output_tokens,
  }));

  const pricingColumns: TableColumn<ModelPricingItem>[] = [
    { key: "provider", header: "Provider", render: (r) => r.provider },
    { key: "model", header: "Model", render: (r) => r.model },
    {
      key: "input",
      header: "Input / 1M",
      align: "right",
      render: (r) => `${r.input_price_per_million} ${r.currency}`,
    },
    {
      key: "output",
      header: "Output / 1M",
      align: "right",
      render: (r) => `${r.output_price_per_million} ${r.currency}`,
    },
    {
      key: "effective",
      header: "Effective Date",
      render: (r) => formatTimestamp(r.effective_date),
    },
  ];

  const selectedCatalogModels =
    providers.find((p) => p.name === formProvider)?.models ?? [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-50">
            Cost Analytics
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            Daily & monthly spend, provider/model cost breakdowns, token trends, and versioned DB pricing.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadCostData()}
          disabled={loading}
          className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-900 px-3.5 py-2 text-sm font-medium text-slate-200 transition hover:bg-slate-800 disabled:opacity-50"
        >
          <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      <ErrorBanner error={error} onRetry={() => void loadCostData()} />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          title="Total Spend"
          value={
            overview
              ? formatCurrency(overview.total_estimated_cost, overview.currency)
              : "—"
          }
          badge={overview?.label ?? "Estimated Cost"}
          subtitle={
            overview
              ? `${overview.priced_requests} priced / ${overview.total_requests} total`
              : undefined
          }
          icon={<Coins className="h-4 w-4" />}
          loading={loading}
          accent="emerald"
        />
        <KpiCard
          title="Input Token Cost"
          value={
            overview
              ? formatCurrency(overview.total_input_cost, overview.currency)
              : "—"
          }
          badge="Estimated Cost"
          subtitle={
            overview ? `${formatNumber(overview.input_tokens)} input tokens` : undefined
          }
          loading={loading}
        />
        <KpiCard
          title="Output Token Cost"
          value={
            overview
              ? formatCurrency(overview.total_output_cost, overview.currency)
              : "—"
          }
          badge="Estimated Cost"
          subtitle={
            overview ? `${formatNumber(overview.output_tokens)} output tokens` : undefined
          }
          loading={loading}
        />
        <KpiCard
          title="Avg Cost / Request"
          value={
            overview
              ? formatCurrency(overview.avg_cost_per_request, overview.currency)
              : "—"
          }
          badge="Estimated Cost"
          icon={<TrendingUp className="h-4 w-4" />}
          loading={loading}
          accent="indigo"
        />
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <ChartCard
          title="Daily Costs"
          subtitle="Estimated Cost by UTC day (Input vs Output)"
          loading={loading}
          isEmpty={dailyData.length === 0}
        >
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={dailyData}>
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
              <Bar dataKey="inputCost" name="Input Estimated Cost" stackId="cost" fill="#38bdf8" />
              <Bar dataKey="outputCost" name="Output Estimated Cost" stackId="cost" fill="#10b981" />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>

        <ChartCard
          title="Monthly Costs"
          subtitle="Estimated Cost by UTC month"
          loading={loading}
          isEmpty={monthlyData.length === 0}
        >
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={monthlyData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="month" stroke="#94a3b8" fontSize={12} />
              <YAxis stroke="#94a3b8" fontSize={12} />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0f172a",
                  borderColor: "#334155",
                  color: "#f8fafc",
                }}
              />
              <Bar dataKey="estimatedCost" name="Estimated Cost" fill="#6366f1" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>

        <ChartCard
          title="Cost by Provider"
          subtitle="Estimated Cost grouped by provider"
          loading={loading}
          isEmpty={providerChartData.length === 0}
        >
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={providerChartData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="provider" stroke="#94a3b8" fontSize={12} />
              <YAxis stroke="#94a3b8" fontSize={12} />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0f172a",
                  borderColor: "#334155",
                  color: "#f8fafc",
                }}
              />
              <Bar dataKey="estimatedCost" name="Estimated Cost" fill="#10b981" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>

        <ChartCard
          title="Cost by Model (Input vs Output)"
          subtitle="Estimated Cost grouped by model"
          loading={loading}
          isEmpty={modelChartData.length === 0}
        >
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={modelChartData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="model" stroke="#94a3b8" fontSize={12} />
              <YAxis stroke="#94a3b8" fontSize={12} />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0f172a",
                  borderColor: "#334155",
                  color: "#f8fafc",
                }}
              />
              <Legend />
              <Bar dataKey="inputCost" name="Input Cost" stackId="m" fill="#38bdf8" />
              <Bar dataKey="outputCost" name="Output Cost" stackId="m" fill="#a855f7" />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>
      </div>

      <ChartCard
        title="Token Trends"
        subtitle="Daily input and output token consumption"
        loading={loading}
        isEmpty={tokenChartData.length === 0}
      >
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={tokenChartData}>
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
            <Bar dataKey="inputTokens" name="Input Tokens" fill="#38bdf8" radius={[4, 4, 0, 0]} />
            <Bar dataKey="outputTokens" name="Output Tokens" fill="#a855f7" radius={[4, 4, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </ChartCard>

      {/* Versioned Database Pricing Configuration */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <form
          onSubmit={handleSavePricing}
          className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/70 p-5 lg:col-span-4"
        >
          <h2 className="text-base font-semibold text-slate-100">
            Configure Model Pricing
          </h2>
          <p className="text-xs text-slate-400">
            Adds a new versioned pricing rule (historical request costs stay unchanged and an audit log is recorded).
          </p>
          <ErrorBanner error={pricingError} title="Failed to save pricing" />

          <div>
            <label
              htmlFor="price-provider"
              className="mb-1 block text-xs font-medium text-slate-400"
            >
              Provider
            </label>
            <select
              id="price-provider"
              value={formProvider}
              onChange={(e) => {
                const nextProv = e.target.value;
                setFormProvider(nextProv);
                const firstM =
                  providers.find((p) => p.name === nextProv)?.models[0]?.name ?? "";
                setFormModel(firstM);
              }}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
            >
              {providers.map((p) => (
                <option key={p.id} value={p.name}>
                  {p.name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label
              htmlFor="price-model"
              className="mb-1 block text-xs font-medium text-slate-400"
            >
              Model
            </label>
            <select
              id="price-model"
              value={formModel}
              onChange={(e) => setFormModel(e.target.value)}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
            >
              {selectedCatalogModels.map((m) => (
                <option key={m.id} value={m.name}>
                  {m.name}
                </option>
              ))}
            </select>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label
                htmlFor="price-input"
                className="mb-1 block text-xs font-medium text-slate-400"
              >
                Input ($ / 1M)
              </label>
              <input
                id="price-input"
                type="number"
                step="0.000001"
                min="0"
                required
                value={formInputPrice}
                onChange={(e) => setFormInputPrice(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
              />
            </div>
            <div>
              <label
                htmlFor="price-output"
                className="mb-1 block text-xs font-medium text-slate-400"
              >
                Output ($ / 1M)
              </label>
              <input
                id="price-output"
                type="number"
                step="0.000001"
                min="0"
                required
                value={formOutputPrice}
                onChange={(e) => setFormOutputPrice(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={savingPricing || !formProvider || !formModel}
            className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-indigo-500 disabled:opacity-50"
          >
            <Plus className="h-4 w-4" />
            {savingPricing ? "Saving..." : "Add Pricing Version"}
          </button>
        </form>

        <div className="lg:col-span-8">
          <h2 className="mb-3 text-base font-semibold text-slate-100">
            Configured Versioned Pricing
          </h2>
          <DataTable
            columns={pricingColumns}
            data={pricingList}
            rowKey={(r) => r.id}
            loading={loading}
            emptyMessage="No pricing rules configured yet."
          />
        </div>
      </div>
    </div>
  );
};
