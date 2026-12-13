export type FaultSimulationType =
  | "timeout"
  | "provider_error"
  | "network_error"
  | "rate_limit";

export interface HealthResponse {
  status: "ok";
  service: string;
  version: string;
  environment: string;
  timestamp: string;
}

export interface DependencyCheck {
  status: "up" | "down" | "disabled" | "degraded";
  detail: string | null;
}

export interface ReadinessResponse {
  status: "ready" | "not_ready";
  checks: Record<string, DependencyCheck>;
  timestamp: string;
}

export interface ProviderModelCatalogItem {
  id: number;
  name: string;
  display_name: string;
  context_window: number | null;
  is_enabled: boolean;
}

export interface ProviderCatalogItem {
  id: number;
  name: string;
  provider_type: string;
  is_enabled: boolean;
  timeout_seconds: number;
  max_retries: number;
  models: ProviderModelCatalogItem[];
}

export interface CompletionRequest {
  prompt: string;
  provider?: string;
  model?: string;
  temperature?: number;
  max_tokens?: number | null;
  timeout_seconds?: number | null;
  use_cache?: boolean;
  simulate_fault?: FaultSimulationType | null;
  simulate_fail_attempts?: number;
  simulate_no_usage?: boolean;
}

export interface TokenUsageResponse {
  input_tokens: number | null;
  output_tokens: number | null;
  total_tokens: number | null;
  status: "available" | "unavailable";
}

export interface EstimatedCostResponse {
  input_cost: string | number | null;
  output_cost: string | number | null;
  estimated_cost: string | number | null;
  currency: string | null;
  label: string;
  status: "available" | "unavailable" | "unpriced";
}

export interface CompletionResponse {
  request_id: string;
  trace_id: string;
  provider_request_id: string | null;
  provider: string;
  model: string;
  response: string;
  completion_status: string | null;
  response_source: string;
  usage: TokenUsageResponse;
  cost: EstimatedCostResponse;
  latency_ms: number;
  retry_count: number;
  status: "success";
}

export interface ApplicationErrorItem {
  id: number;
  request_id: string | null;
  trace_id: string | null;
  provider_request_id: string | null;
  layer: string;
  error_code: string;
  error_type: string;
  error_message: string;
  is_retryable: boolean;
  created_at: string;
}

export interface RequestLogItem {
  id: number;
  request_id: string;
  trace_id: string;
  provider_request_id: string | null;
  provider_name: string;
  model_name: string;
  prompt: string;
  response: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  total_tokens: number | null;
  latency_ms: number;
  retry_count: number;
  cache_hit: boolean;
  status: string;
  completion_status: string | null;
  response_source: string;
  error_code: string | null;
  error_message: string | null;
  input_cost: string | number | null;
  output_cost: string | number | null;
  estimated_cost: string | number | null;
  currency: string | null;
  created_at: string;
  errors: ApplicationErrorItem[];
}

export interface PaginatedRequestLogsResponse {
  items: RequestLogItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface RequestLogsQuery {
  search?: string;
  provider?: string;
  model?: string;
  status?: string;
  error_code?: string;
  start_date?: string;
  end_date?: string;
  page?: number;
  page_size?: number;
}

export interface CacheStats {
  enabled: boolean;
  backend: string;
  cache_hits: number;
  cache_misses: number;
  cache_hit_ratio: number;
}

export interface MonitoringOverviewResponse {
  total_requests: number;
  successful_requests: number;
  failed_requests: number;
  success_rate_percent: number;
  failure_rate_percent: number;
  avg_latency_ms: number;
  min_latency_ms: number;
  max_latency_ms: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  p99_latency_ms: number;
  total_retries: number;
  retried_requests: number;
  retry_frequency_percent: number;
  timeout_count: number;
  timeout_frequency_percent: number;
  error_count: number;
  error_frequency_percent: number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  requests_by_provider: Record<string, number>;
  requests_by_model: Record<string, number>;
  errors_by_code: Record<string, number>;
  cache: CacheStats;
}

export interface ProviderHealthItem {
  provider: string;
  total_requests: number;
  successful_requests: number;
  failed_requests: number;
  availability_percent: number | null;
  error_rate_percent: number | null;
  timeout_count: number;
  retry_count: number;
  avg_latency_ms: number;
  status: "healthy" | "degraded" | "unhealthy" | "no_data";
}

export interface ModelBreakdownItem {
  provider: string;
  model: string;
  total_requests: number;
  successful_requests: number;
  failed_requests: number;
  success_rate_percent: number;
  avg_latency_ms: number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
}

export interface TrendBucketItem {
  bucket_start: string;
  granularity: "hourly" | "daily";
  total_requests: number;
  success_count: number;
  failure_count: number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  total_estimated_cost: string | number;
  avg_latency_ms: number;
  error_rate_percent: number;
}

export interface CostOverviewResponse {
  label: string;
  currency: string;
  total_requests: number;
  priced_requests: number;
  unpriced_or_unavailable_requests: number;
  total_input_cost: string | number;
  total_output_cost: string | number;
  total_estimated_cost: string | number;
  avg_cost_per_request: string | number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
}

export interface DailyCostItem {
  date: string;
  label: string;
  request_count: number;
  priced_requests: number;
  input_cost: string | number;
  output_cost: string | number;
  estimated_cost: string | number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  currency: string;
}

export interface MonthlyCostItem {
  month: string;
  label: string;
  request_count: number;
  priced_requests: number;
  input_cost: string | number;
  output_cost: string | number;
  estimated_cost: string | number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  currency: string;
}

export interface ProviderCostItem {
  provider: string;
  label: string;
  request_count: number;
  priced_requests: number;
  input_cost: string | number;
  output_cost: string | number;
  estimated_cost: string | number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  currency: string;
}

export interface ModelCostItem {
  provider: string;
  model: string;
  label: string;
  request_count: number;
  priced_requests: number;
  input_cost: string | number;
  output_cost: string | number;
  estimated_cost: string | number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  currency: string;
}

export interface ModelPricingItem {
  id: number;
  provider: string;
  model: string;
  input_price_per_million: string | number;
  output_price_per_million: string | number;
  currency: string;
  effective_date: string;
  created_at: string;
}

export interface ModelPricingCreateRequest {
  provider: string;
  model: string;
  input_price_per_million: string | number;
  output_price_per_million: string | number;
  currency?: string;
  actor?: string;
}

export interface MonitoringFilterParams {
  start_date?: string;
  end_date?: string;
  provider?: string;
  model?: string;
}
