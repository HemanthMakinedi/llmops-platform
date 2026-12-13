import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Play, Sparkles } from "lucide-react";
import { apiClient } from "../api/client";
import { ErrorBanner } from "../components/ErrorBanner";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import { StatusBadge } from "../components/StatusBadge";
import type {
  CompletionResponse,
  FaultSimulationType,
  ProviderCatalogItem,
} from "../types/api";
import { formatCurrency, formatLatency, formatNumber } from "../utils/format";

export const PlaygroundPage: React.FC = () => {
  const [providers, setProviders] = useState<ProviderCatalogItem[]>([]);
  const [catalogLoading, setCatalogLoading] = useState(true);
  const [catalogError, setCatalogError] = useState<unknown>(null);

  const [selectedProvider, setSelectedProvider] = useState("");
  const [selectedModel, setSelectedModel] = useState("");
  const [prompt, setPrompt] = useState("");
  const [temperature, setTemperature] = useState("0.7");
  const [maxTokens, setMaxTokens] = useState("");
  const [simulateFault, setSimulateFault] = useState<string>("");

  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<unknown>(null);
  const [result, setResult] = useState<CompletionResponse | null>(null);

  const loadProviders = useCallback(async () => {
    setCatalogLoading(true);
    setCatalogError(null);
    try {
      const list = await apiClient.listProviders();
      setProviders(list);
      const preferred = list.find((p) => p.is_enabled) ?? list[0];
      if (preferred) {
        setSelectedProvider(preferred.name);
        const preferredModel =
          preferred.models.find((m) => m.is_enabled) ?? preferred.models[0];
        setSelectedModel(preferredModel ? preferredModel.name : "");
      }
    } catch (err) {
      setCatalogError(err);
    } finally {
      setCatalogLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadProviders();
  }, [loadProviders]);

  const activeProviderObj = useMemo(
    () => providers.find((p) => p.name === selectedProvider) ?? null,
    [providers, selectedProvider],
  );

  const availableModels = useMemo(
    () => activeProviderObj?.models ?? [],
    [activeProviderObj],
  );

  const handleProviderChange = (providerName: string) => {
    setSelectedProvider(providerName);
    const found = providers.find((p) => p.name === providerName);
    const firstModel = found?.models.find((m) => m.is_enabled) ?? found?.models[0];
    setSelectedModel(firstModel ? firstModel.name : "");
    if (found?.provider_type !== "mock") {
      setSimulateFault("");
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!prompt.trim()) return;
    setSubmitting(true);
    setSubmitError(null);
    setResult(null);

    try {
      const parsedTemp = Number(temperature);
      const parsedMax = maxTokens.trim() ? Number(maxTokens) : undefined;
      const response = await apiClient.submitCompletion({
        prompt: prompt.trim(),
        provider: selectedProvider || undefined,
        model: selectedModel || undefined,
        temperature: Number.isFinite(parsedTemp) ? parsedTemp : 0.7,
        max_tokens:
          parsedMax !== undefined && Number.isFinite(parsedMax) ? parsedMax : undefined,
        simulate_fault: simulateFault
          ? (simulateFault as FaultSimulationType)
          : undefined,
      });
      setResult(response);
    } catch (err) {
      setSubmitError(err);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-50">
          AI Playground
        </h1>
        <p className="mt-1 text-sm text-slate-400">
          Submit prompts through the LLM Gateway and inspect Request ID, Trace ID, token usage, latency, and Estimated Cost.
        </p>
      </div>

      <ErrorBanner
        error={catalogError}
        onRetry={() => void loadProviders()}
        title="Failed to load provider catalog"
      />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <form
          onSubmit={handleSubmit}
          className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/70 p-5 lg:col-span-5"
        >
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label
                htmlFor="pg-provider"
                className="mb-1 block text-xs font-medium text-slate-400"
              >
                Provider
              </label>
              {catalogLoading ? (
                <LoadingSkeleton className="h-9 w-full" />
              ) : (
                <select
                  id="pg-provider"
                  value={selectedProvider}
                  onChange={(e) => handleProviderChange(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-indigo-500 focus:outline-none"
                >
                  {providers.map((p) => (
                    <option key={p.id} value={p.name}>
                      {p.name} {!p.is_enabled ? "(disabled)" : ""}
                    </option>
                  ))}
                </select>
              )}
            </div>

            <div>
              <label
                htmlFor="pg-model"
                className="mb-1 block text-xs font-medium text-slate-400"
              >
                Model
              </label>
              {catalogLoading ? (
                <LoadingSkeleton className="h-9 w-full" />
              ) : (
                <select
                  id="pg-model"
                  value={selectedModel}
                  onChange={(e) => setSelectedModel(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-indigo-500 focus:outline-none"
                >
                  {availableModels.map((m) => (
                    <option key={m.id} value={m.name}>
                      {m.display_name || m.name}
                    </option>
                  ))}
                </select>
              )}
            </div>
          </div>

          <div className="grid grid-cols-2 gap-4">
            <div>
              <label
                htmlFor="pg-temperature"
                className="mb-1 block text-xs font-medium text-slate-400"
              >
                Temperature
              </label>
              <input
                id="pg-temperature"
                type="number"
                step="0.1"
                min="0"
                max="2"
                value={temperature}
                onChange={(e) => setTemperature(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-indigo-500 focus:outline-none"
              />
            </div>

            <div>
              <label
                htmlFor="pg-max-tokens"
                className="mb-1 block text-xs font-medium text-slate-400"
              >
                Max Tokens (optional)
              </label>
              <input
                id="pg-max-tokens"
                type="number"
                min="1"
                max="32768"
                placeholder="Auto"
                value={maxTokens}
                onChange={(e) => setMaxTokens(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
              />
            </div>
          </div>

          {activeProviderObj?.provider_type === "mock" && (
            <div>
              <label
                htmlFor="pg-fault"
                className="mb-1 block text-xs font-medium text-slate-400"
              >
                Fault Simulation (MockProvider only)
              </label>
              <select
                id="pg-fault"
                value={simulateFault}
                onChange={(e) => setSimulateFault(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-indigo-500 focus:outline-none"
              >
                <option value="">None (Success)</option>
                <option value="rate_limit">Rate Limit (429)</option>
                <option value="timeout">Timeout (504)</option>
                <option value="network_error">Network Error (502)</option>
                <option value="provider_error">Provider Error (502)</option>
              </select>
            </div>
          )}

          <div>
            <label
              htmlFor="pg-prompt"
              className="mb-1 block text-xs font-medium text-slate-400"
            >
              Prompt
            </label>
            <textarea
              id="pg-prompt"
              rows={6}
              required
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              placeholder="Enter a prompt to send through the LLM Gateway..."
              className="w-full rounded-lg border border-slate-700 bg-slate-950 p-3 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <button
            type="submit"
            disabled={submitting || !prompt.trim()}
            className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-indigo-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Play className="h-4 w-4" />
            {submitting ? "Sending to Gateway..." : "Run Prompt"}
          </button>
        </form>

        <div className="space-y-4 lg:col-span-7">
          <ErrorBanner error={submitError} title="Gateway Request Failed" />

          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
            <div className="mb-3 flex items-center justify-between">
              <div className="flex items-center gap-2 text-sm font-semibold text-slate-100">
                <Sparkles className="h-4 w-4 text-indigo-400" />
                Response & Telemetry
              </div>
              {result && <StatusBadge status={result.status} />}
            </div>

            {submitting ? (
              <div className="space-y-3">
                <LoadingSkeleton className="h-24 w-full" />
                <LoadingSkeleton className="h-16 w-full" />
              </div>
            ) : result ? (
              <div className="space-y-5">
                <div className="rounded-lg border border-slate-800 bg-slate-950 p-4 text-sm leading-relaxed text-slate-100 whitespace-pre-wrap">
                  {result.response}
                </div>

                <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                  <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3">
                    <div className="text-xs text-slate-400">Request ID</div>
                    <div className="mt-1 break-all font-mono text-xs text-slate-100">
                      {result.request_id}
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3">
                    <div className="text-xs text-slate-400">Trace ID</div>
                    <div className="mt-1 break-all font-mono text-xs text-slate-100">
                      {result.trace_id}
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3">
                    <div className="text-xs text-slate-400">Provider Request ID</div>
                    <div className="mt-1 break-all font-mono text-xs text-slate-100">
                      {result.provider_request_id ?? "—"}
                    </div>
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3">
                    <div className="text-xs text-slate-400">Latency</div>
                    <div className="mt-1 text-base font-semibold text-slate-100">
                      {formatLatency(result.latency_ms)}
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3">
                    <div className="text-xs text-slate-400">Token Usage</div>
                    <div className="mt-1 text-base font-semibold text-slate-100">
                      {result.usage.status === "available"
                        ? formatNumber(result.usage.total_tokens)
                        : "Unavailable"}
                    </div>
                    {result.usage.status === "available" && (
                      <div className="text-xs text-slate-500">
                        {result.usage.input_tokens ?? 0} in / {result.usage.output_tokens ?? 0} out
                      </div>
                    )}
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3">
                    <div className="text-xs text-slate-400">
                      {result.cost.label}
                    </div>
                    <div className="mt-1 text-base font-semibold text-emerald-300">
                      {result.cost.status === "available"
                        ? formatCurrency(result.cost.estimated_cost, result.cost.currency)
                        : result.cost.status === "unpriced"
                          ? "Unpriced"
                          : "Unavailable"}
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3">
                    <div className="text-xs text-slate-400">Source / Retries</div>
                    <div className="mt-1 text-base font-semibold capitalize text-slate-100">
                      {result.response_source} ({result.retry_count})
                    </div>
                  </div>
                </div>
              </div>
            ) : (
              <div className="flex h-48 items-center justify-center rounded-lg border border-dashed border-slate-800 text-sm text-slate-500">
                Submit a prompt to inspect the response, IDs, tokens, latency, and Estimated Cost.
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
