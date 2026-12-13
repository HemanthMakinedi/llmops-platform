import React, { useCallback, useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, X } from "lucide-react";
import { apiClient } from "../api/client";
import { DataTable, type TableColumn } from "../components/DataTable";
import { ErrorBanner } from "../components/ErrorBanner";
import { FilterBar } from "../components/FilterBar";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import { StatusBadge } from "../components/StatusBadge";
import type {
  PaginatedRequestLogsResponse,
  ProviderCatalogItem,
  RequestLogItem,
} from "../types/api";
import {
  formatCurrency,
  formatLatency,
  formatNumber,
  formatTimestamp,
} from "../utils/format";

export const RequestLogsPage: React.FC = () => {
  const [logsPage, setLogsPage] = useState<PaginatedRequestLogsResponse | null>(null);
  const [providers, setProviders] = useState<ProviderCatalogItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);

  const [search, setSearch] = useState("");
  const [providerFilter, setProviderFilter] = useState("");
  const [modelFilter, setModelFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [page, setPage] = useState(1);
  const pageSize = 15;

  const [selectedDetail, setSelectedDetail] = useState<RequestLogItem | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<unknown>(null);

  useEffect(() => {
    apiClient
      .listProviders()
      .then(setProviders)
      .catch(() => {
        // Provider filter options fall back to empty list if unavailable
      });
  }, []);

  const loadLogs = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.listRequestLogs({
        search: search.trim() || undefined,
        provider: providerFilter || undefined,
        model: modelFilter || undefined,
        status: statusFilter || undefined,
        start_date: startDate ? new Date(startDate).toISOString() : undefined,
        end_date: endDate ? new Date(endDate).toISOString() : undefined,
        page,
        page_size: pageSize,
      });
      setLogsPage(res);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [search, providerFilter, modelFilter, statusFilter, startDate, endDate, page]);

  useEffect(() => {
    void loadLogs();
  }, [loadLogs]);

  const openDetail = async (row: RequestLogItem) => {
    setSelectedDetail(row);
    setDetailLoading(true);
    setDetailError(null);
    try {
      const fresh = await apiClient.getRequestLog(row.request_id);
      setSelectedDetail(fresh);
    } catch (err) {
      setDetailError(err);
    } finally {
      setDetailLoading(false);
    }
  };

  const resetFilters = () => {
    setSearch("");
    setProviderFilter("");
    setModelFilter("");
    setStatusFilter("");
    setStartDate("");
    setEndDate("");
    setPage(1);
  };

  const allModels = Array.from(
    new Set(
      providers
        .filter((p) => !providerFilter || p.name === providerFilter)
        .flatMap((p) => p.models.map((m) => m.name)),
    ),
  );

  const columns: TableColumn<RequestLogItem>[] = [
    {
      key: "request_id",
      header: "Request ID",
      render: (row) => (
        <span className="font-mono text-xs text-indigo-300">
          {row.request_id.slice(0, 12)}…
        </span>
      ),
    },
    {
      key: "created_at",
      header: "Timestamp",
      render: (row) => (
        <span className="text-xs text-slate-400">
          {formatTimestamp(row.created_at)}
        </span>
      ),
    },
    {
      key: "provider",
      header: "Provider",
      render: (row) => <span className="font-medium">{row.provider_name}</span>,
    },
    {
      key: "model",
      header: "Model",
      render: (row) => <span className="text-slate-300">{row.model_name}</span>,
    },
    {
      key: "tokens",
      header: "Tokens",
      align: "right",
      render: (row) => (
        <span>
          {row.total_tokens !== null ? formatNumber(row.total_tokens) : "Unavailable"}
        </span>
      ),
    },
    {
      key: "cost",
      header: "Estimated Cost",
      align: "right",
      render: (row) => (
        <span>
          {row.estimated_cost !== null
            ? formatCurrency(row.estimated_cost, row.currency)
            : "Unavailable"}
        </span>
      ),
    },
    {
      key: "latency",
      header: "Latency",
      align: "right",
      render: (row) => <span>{formatLatency(row.latency_ms)}</span>,
    },
    {
      key: "status",
      header: "Status",
      render: (row) => <StatusBadge status={row.status} />,
    },
  ];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-50">
          Request Logs
        </h1>
        <p className="mt-1 text-sm text-slate-400">
          Search, filter, and audit every request by Request ID, Trace ID, provider, model, status, or date range.
        </p>
      </div>

      <FilterBar
        searchValue={search}
        searchPlaceholder="Search Request ID, Trace ID, prompt, or response..."
        onSearchChange={(val) => {
          setSearch(val);
          setPage(1);
        }}
        selects={[
          {
            key: "provider",
            label: "Provider",
            value: providerFilter,
            options: [
              { label: "All providers", value: "" },
              ...providers.map((p) => ({ label: p.name, value: p.name })),
            ],
            onChange: (val) => {
              setProviderFilter(val);
              setModelFilter("");
              setPage(1);
            },
          },
          {
            key: "model",
            label: "Model",
            value: modelFilter,
            options: [
              { label: "All models", value: "" },
              ...allModels.map((m) => ({ label: m, value: m })),
            ],
            onChange: (val) => {
              setModelFilter(val);
              setPage(1);
            },
          },
          {
            key: "status",
            label: "Status",
            value: statusFilter,
            options: [
              { label: "All statuses", value: "" },
              { label: "Success", value: "success" },
              { label: "Error", value: "error" },
              { label: "Timeout", value: "timeout" },
            ],
            onChange: (val) => {
              setStatusFilter(val);
              setPage(1);
            },
          },
        ]}
        startDate={startDate}
        endDate={endDate}
        onStartDateChange={(val) => {
          setStartDate(val);
          setPage(1);
        }}
        onEndDateChange={(val) => {
          setEndDate(val);
          setPage(1);
        }}
        onReset={resetFilters}
      />

      <ErrorBanner error={error} onRetry={() => void loadLogs()} />

      <DataTable
        columns={columns}
        data={logsPage?.items ?? []}
        rowKey={(row) => row.request_id}
        loading={loading}
        emptyMessage="No request logs match the current filters."
        onRowClick={(row) => void openDetail(row)}
      />

      {logsPage && (
        <div className="flex flex-wrap items-center justify-between gap-3 text-sm text-slate-400">
          <div>
            Showing page <span className="font-semibold text-slate-200">{logsPage.page}</span> of{" "}
            <span className="font-semibold text-slate-200">{Math.max(1, logsPage.total_pages)}</span>{" "}
            ({formatNumber(logsPage.total)} total records)
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={page <= 1 || loading}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:bg-slate-800 disabled:opacity-40"
            >
              <ChevronLeft className="h-4 w-4" />
              Previous
            </button>
            <button
              type="button"
              disabled={
                loading || logsPage.total_pages === 0 || page >= logsPage.total_pages
              }
              onClick={() => setPage((p) => p + 1)}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:bg-slate-800 disabled:opacity-40"
            >
              Next
              <ChevronRight className="h-4 w-4" />
            </button>
          </div>
        </div>
      )}

      {/* Detail Modal / Drawer */}
      {selectedDetail && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Request Log Detail"
          className="fixed inset-0 z-50 flex justify-end bg-slate-950/80 backdrop-blur-sm"
        >
          <div className="h-full w-full max-w-2xl overflow-y-auto border-l border-slate-800 bg-slate-900 p-6 shadow-2xl">
            <div className="flex items-start justify-between gap-4 border-b border-slate-800 pb-4">
              <div>
                <h2 className="text-lg font-semibold text-slate-50">
                  Request Detail
                </h2>
                <p className="mt-1 font-mono text-xs text-indigo-300">
                  {selectedDetail.request_id}
                </p>
              </div>
              <button
                type="button"
                aria-label="Close detail"
                onClick={() => setSelectedDetail(null)}
                className="rounded-lg border border-slate-700 p-1.5 text-slate-300 hover:bg-slate-800"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="mt-4 space-y-4">
              <ErrorBanner error={detailError} title="Could not refresh request detail" />

              {detailLoading ? (
                <LoadingSkeleton className="h-32 w-full" />
              ) : (
                <>
                  <div className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-3">
                    <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
                      <div className="text-slate-400">Status</div>
                      <div className="mt-1">
                        <StatusBadge status={selectedDetail.status} />
                      </div>
                    </div>
                    <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
                      <div className="text-slate-400">Provider / Model</div>
                      <div className="mt-1 font-medium text-slate-100">
                        {selectedDetail.provider_name} / {selectedDetail.model_name}
                      </div>
                    </div>
                    <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
                      <div className="text-slate-400">Latency / Retries</div>
                      <div className="mt-1 font-medium text-slate-100">
                        {formatLatency(selectedDetail.latency_ms)} ({selectedDetail.retry_count} retries)
                      </div>
                    </div>
                    <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
                      <div className="text-slate-400">Trace ID</div>
                      <div className="mt-1 break-all font-mono text-slate-200">
                        {selectedDetail.trace_id}
                      </div>
                    </div>
                    <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
                      <div className="text-slate-400">Provider Request ID</div>
                      <div className="mt-1 break-all font-mono text-slate-200">
                        {selectedDetail.provider_request_id ?? "—"}
                      </div>
                    </div>
                    <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
                      <div className="text-slate-400">Source</div>
                      <div className="mt-1 capitalize text-slate-100">
                        {selectedDetail.response_source}
                      </div>
                    </div>
                  </div>

                  <div className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-2">
                    <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
                      <div className="text-slate-400">Tokens (Input / Output / Total)</div>
                      <div className="mt-1 font-medium text-slate-100">
                        {selectedDetail.total_tokens !== null
                          ? `${selectedDetail.input_tokens ?? 0} / ${selectedDetail.output_tokens ?? 0} / ${selectedDetail.total_tokens}`
                          : "Unavailable"}
                      </div>
                    </div>
                    <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
                      <div className="text-slate-400">Estimated Cost</div>
                      <div className="mt-1 font-medium text-emerald-300">
                        {selectedDetail.estimated_cost !== null
                          ? formatCurrency(selectedDetail.estimated_cost, selectedDetail.currency)
                          : "Unavailable"}
                      </div>
                    </div>
                  </div>

                  <div>
                    <div className="mb-1 text-xs font-medium text-slate-400">Prompt</div>
                    <pre className="max-h-48 overflow-auto whitespace-pre-wrap rounded-lg border border-slate-800 bg-slate-950 p-3 text-xs text-slate-200">
                      {selectedDetail.prompt}
                    </pre>
                  </div>

                  <div>
                    <div className="mb-1 text-xs font-medium text-slate-400">Response</div>
                    <pre className="max-h-60 overflow-auto whitespace-pre-wrap rounded-lg border border-slate-800 bg-slate-950 p-3 text-xs text-slate-200">
                      {selectedDetail.response ?? "—"}
                    </pre>
                  </div>

                  {selectedDetail.error_message && (
                    <div className="rounded-lg border border-rose-500/40 bg-rose-950/30 p-3 text-xs text-rose-200">
                      <div className="font-semibold">
                        Error ({selectedDetail.error_code ?? "UNKNOWN"})
                      </div>
                      <div className="mt-1">{selectedDetail.error_message}</div>
                    </div>
                  )}

                  {selectedDetail.errors.length > 0 && (
                    <div>
                      <div className="mb-1 text-xs font-medium text-slate-400">
                        Application Errors ({selectedDetail.errors.length})
                      </div>
                      <div className="space-y-2">
                        {selectedDetail.errors.map((err) => (
                          <div
                            key={err.id}
                            className="rounded-lg border border-slate-800 bg-slate-950 p-3 text-xs"
                          >
                            <div className="flex items-center justify-between">
                              <span className="font-semibold text-rose-300">
                                {err.error_code} — {err.error_type}
                              </span>
                              <span className="text-slate-500">{err.layer}</span>
                            </div>
                            <p className="mt-1 text-slate-300">{err.error_message}</p>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
