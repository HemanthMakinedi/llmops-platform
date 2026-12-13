import type {
  CacheStats,
  CompletionRequest,
  CompletionResponse,
  CostOverviewResponse,
  DailyCostItem,
  HealthResponse,
  ModelBreakdownItem,
  ModelCostItem,
  ModelPricingCreateRequest,
  ModelPricingItem,
  MonitoringFilterParams,
  MonitoringOverviewResponse,
  MonthlyCostItem,
  PaginatedRequestLogsResponse,
  ProviderCatalogItem,
  ProviderCostItem,
  ProviderHealthItem,
  ReadinessResponse,
  RequestLogItem,
  RequestLogsQuery,
  TrendBucketItem,
} from "../types/api";

export class ApiError extends Error {
  status: number;
  errorCode?: string;
  errorType?: string;
  requestId?: string;
  traceId?: string;

  constructor(
    message: string,
    options: {
      status: number;
      errorCode?: string;
      errorType?: string;
      requestId?: string;
      traceId?: string;
    },
  ) {
    super(message);
    this.name = "ApiError";
    this.status = options.status;
    this.errorCode = options.errorCode;
    this.errorType = options.errorType;
    this.requestId = options.requestId;
    this.traceId = options.traceId;
  }
}

const DEFAULT_BASE_URL =
  import.meta.env.VITE_API_BASE_URL?.replace(/\/+$/, "") || "";

function buildQuery(params?: Record<string, string | number | undefined | null>): string {
  if (!params) return "";
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") {
      search.set(key, String(value));
    }
  }
  const encoded = search.toString();
  return encoded ? `?${encoded}` : "";
}

export class ApiClient {
  private readonly baseUrl: string;

  constructor(baseUrl: string = DEFAULT_BASE_URL) {
    this.baseUrl = baseUrl.replace(/\/+$/, "");
  }

  private async request<T>(path: string, init?: RequestInit): Promise<T> {
    const response = await fetch(`${this.baseUrl}${path}`, {
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers ?? {}),
      },
      ...init,
    });

    if (!response.ok) {
      let message = `Request failed (${response.status})`;
      let errorCode: string | undefined;
      let errorType: string | undefined;
      let requestId = response.headers.get("X-Request-ID") ?? undefined;
      let traceId = response.headers.get("X-Trace-ID") ?? undefined;

      try {
        const body = (await response.json()) as Record<string, unknown>;
        if (typeof body.detail === "string") {
          message = body.detail;
        } else if (Array.isArray(body.detail) && body.detail.length > 0) {
          message = body.detail
            .map((d) =>
              typeof d === "object" && d !== null && "msg" in d
                ? String((d as { msg: unknown }).msg)
                : String(d),
            )
            .join("; ");
        }
        if (typeof body.error_code === "string") errorCode = body.error_code;
        if (typeof body.error_type === "string") errorType = body.error_type;
        if (typeof body.request_id === "string") requestId = body.request_id;
        if (typeof body.trace_id === "string") traceId = body.trace_id;
      } catch {
        // Non-JSON error payload
      }

      throw new ApiError(message, {
        status: response.status,
        errorCode,
        errorType,
        requestId,
        traceId,
      });
    }

    return (await response.json()) as T;
  }

  getHealth(): Promise<HealthResponse> {
    return this.request<HealthResponse>("/health");
  }

  getReady(): Promise<ReadinessResponse> {
    return this.request<ReadinessResponse>("/ready");
  }

  listProviders(): Promise<ProviderCatalogItem[]> {
    return this.request<ProviderCatalogItem[]>("/api/v1/providers");
  }

  submitCompletion(payload: CompletionRequest): Promise<CompletionResponse> {
    return this.request<CompletionResponse>("/api/v1/completions", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  listRequestLogs(query: RequestLogsQuery = {}): Promise<PaginatedRequestLogsResponse> {
    const qs = buildQuery({
      search: query.search,
      provider: query.provider,
      model: query.model,
      status: query.status,
      error_code: query.error_code,
      start_date: query.start_date,
      end_date: query.end_date,
      page: query.page,
      page_size: query.page_size,
    });
    return this.request<PaginatedRequestLogsResponse>(`/api/v1/logs${qs}`);
  }

  getRequestLog(requestId: string): Promise<RequestLogItem> {
    return this.request<RequestLogItem>(`/api/v1/logs/${encodeURIComponent(requestId)}`);
  }

  getMonitoringOverview(
    params: MonitoringFilterParams = {},
  ): Promise<MonitoringOverviewResponse> {
    const qs = buildQuery({ ...params });
    return this.request<MonitoringOverviewResponse>(`/api/v1/monitoring/overview${qs}`);
  }

  getProviderHealth(
    params: Pick<MonitoringFilterParams, "start_date" | "end_date"> = {},
  ): Promise<ProviderHealthItem[]> {
    const qs = buildQuery({ ...params });
    return this.request<ProviderHealthItem[]>(`/api/v1/monitoring/providers${qs}`);
  }

  getModelBreakdown(
    params: Omit<MonitoringFilterParams, "model"> = {},
  ): Promise<ModelBreakdownItem[]> {
    const qs = buildQuery({ ...params });
    return this.request<ModelBreakdownItem[]>(`/api/v1/monitoring/models${qs}`);
  }

  getMonitoringTrends(
    params: MonitoringFilterParams & { granularity?: "hourly" | "daily" } = {},
  ): Promise<TrendBucketItem[]> {
    const qs = buildQuery({ ...params });
    return this.request<TrendBucketItem[]>(`/api/v1/monitoring/trends${qs}`);
  }

  getCacheStats(): Promise<CacheStats> {
    return this.request<CacheStats>("/api/v1/monitoring/cache");
  }

  getCostOverview(params: MonitoringFilterParams = {}): Promise<CostOverviewResponse> {
    const qs = buildQuery({ ...params });
    return this.request<CostOverviewResponse>(`/api/v1/cost/overview${qs}`);
  }

  getDailyCosts(params: MonitoringFilterParams = {}): Promise<DailyCostItem[]> {
    const qs = buildQuery({ ...params });
    return this.request<DailyCostItem[]>(`/api/v1/cost/daily${qs}`);
  }

  getMonthlyCosts(params: MonitoringFilterParams = {}): Promise<MonthlyCostItem[]> {
    const qs = buildQuery({ ...params });
    return this.request<MonthlyCostItem[]>(`/api/v1/cost/monthly${qs}`);
  }

  getProviderCosts(
    params: Pick<MonitoringFilterParams, "start_date" | "end_date"> = {},
  ): Promise<ProviderCostItem[]> {
    const qs = buildQuery({ ...params });
    return this.request<ProviderCostItem[]>(`/api/v1/cost/providers${qs}`);
  }

  getModelCosts(
    params: Omit<MonitoringFilterParams, "model"> = {},
  ): Promise<ModelCostItem[]> {
    const qs = buildQuery({ ...params });
    return this.request<ModelCostItem[]>(`/api/v1/cost/models${qs}`);
  }

  listPricing(params: { provider?: string; model?: string } = {}): Promise<ModelPricingItem[]> {
    const qs = buildQuery(params);
    return this.request<ModelPricingItem[]>(`/api/v1/cost/pricing${qs}`);
  }

  createPricing(payload: ModelPricingCreateRequest): Promise<ModelPricingItem> {
    return this.request<ModelPricingItem>("/api/v1/cost/pricing", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }
}

export const apiClient = new ApiClient();
