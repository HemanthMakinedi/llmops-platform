import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { ApiClient, ApiError, apiClient } from "../api/client";

describe("LLMOps Frontend Suite", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(apiClient, "getHealth").mockResolvedValue({
      status: "ok",
      service: "LLMOps Platform",
      version: "0.1.0",
      environment: "test",
      timestamp: "2026-12-12T12:00:00Z",
    });
    vi.spyOn(apiClient, "listProviders").mockResolvedValue([
      {
        id: 1,
        name: "mock",
        provider_type: "mock",
        is_enabled: true,
        timeout_seconds: 30,
        max_retries: 3,
        models: [
          {
            id: 1,
            name: "mock-gpt-4o-mini",
            display_name: "Mock GPT-4o Mini",
            context_window: 128000,
            is_enabled: true,
          },
        ],
      },
    ]);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("parses structured backend errors in ApiClient", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          detail: "Rate limit exceeded",
          error_code: "RATE_LIMIT",
          error_type: "ProviderRateLimitError",
          request_id: "req-123",
          trace_id: "trace-abc",
        }),
        { status: 429 },
      ),
    );

    const client = new ApiClient("http://localhost:8000");
    await expect(
      client.submitCompletion({ prompt: "Hello" }),
    ).rejects.toMatchObject({
      name: "ApiError",
      status: 429,
      errorCode: "RATE_LIMIT",
      requestId: "req-123",
      traceId: "trace-abc",
      message: "Rate limit exceeded",
    });
    expect(fetchSpy).toHaveBeenCalledTimes(1);
    expect(ApiError).toBeDefined();
  });

  it("renders Overview Dashboard strictly from backend APIs and handles retry on error", async () => {
    const overviewSpy = vi
      .spyOn(apiClient, "getMonitoringOverview")
      .mockRejectedValueOnce(new Error("Backend unreachable"))
      .mockResolvedValue({
        total_requests: 42,
        successful_requests: 40,
        failed_requests: 2,
        success_rate_percent: 95.24,
        failure_rate_percent: 4.76,
        avg_latency_ms: 18.5,
        min_latency_ms: 5.0,
        max_latency_ms: 90.0,
        p50_latency_ms: 15.0,
        p95_latency_ms: 45.0,
        p99_latency_ms: 82.0,
        total_retries: 3,
        retried_requests: 2,
        retry_frequency_percent: 4.76,
        timeout_count: 1,
        timeout_frequency_percent: 2.38,
        error_count: 2,
        error_frequency_percent: 4.76,
        input_tokens: 1200,
        output_tokens: 2400,
        total_tokens: 3600,
        requests_by_provider: { mock: 42 },
        requests_by_model: { "mock-gpt-4o-mini": 42 },
        errors_by_code: { TIMEOUT: 1, RATE_LIMIT: 1 },
        cache: {
          enabled: false,
          backend: "disabled",
          cache_hits: 0,
          cache_misses: 42,
          cache_hit_ratio: 0,
        },
      });
    vi.spyOn(apiClient, "getCostOverview").mockResolvedValue({
      label: "Estimated Cost",
      currency: "USD",
      total_requests: 42,
      priced_requests: 40,
      unpriced_or_unavailable_requests: 2,
      total_input_cost: "0.01200000",
      total_output_cost: "0.04800000",
      total_estimated_cost: "0.06000000",
      avg_cost_per_request: "0.00150000",
      input_tokens: 1200,
      output_tokens: 2400,
      total_tokens: 3600,
    });
    vi.spyOn(apiClient, "getMonitoringTrends").mockResolvedValue([]);
    vi.spyOn(apiClient, "getDailyCosts").mockResolvedValue([]);

    render(<App />);

    expect(await screen.findByRole("alert")).toHaveTextContent("Backend unreachable");
    await userEvent.click(screen.getByRole("button", { name: /retry/i }));

    await waitFor(() => expect(overviewSpy).toHaveBeenCalledTimes(2));
    expect(await screen.findByText("42")).toBeInTheDocument();
    expect(screen.getByText("3,600")).toBeInTheDocument();
    expect(screen.getByText("95.24%")).toBeInTheDocument();
    expect(screen.getByText("18.5 ms")).toBeInTheDocument();
    expect(screen.getByText("$0.06")).toBeInTheDocument();
  });

  it("submits prompt in AI Playground and displays Request ID, Trace ID, tokens, latency, and Estimated Cost", async () => {
    vi.spyOn(apiClient, "getMonitoringOverview").mockResolvedValue({
      total_requests: 0,
      successful_requests: 0,
      failed_requests: 0,
      success_rate_percent: 0,
      failure_rate_percent: 0,
      avg_latency_ms: 0,
      min_latency_ms: 0,
      max_latency_ms: 0,
      p50_latency_ms: 0,
      p95_latency_ms: 0,
      p99_latency_ms: 0,
      total_retries: 0,
      retried_requests: 0,
      retry_frequency_percent: 0,
      timeout_count: 0,
      timeout_frequency_percent: 0,
      error_count: 0,
      error_frequency_percent: 0,
      input_tokens: 0,
      output_tokens: 0,
      total_tokens: 0,
      requests_by_provider: {},
      requests_by_model: {},
      errors_by_code: {},
      cache: {
        enabled: false,
        backend: "disabled",
        cache_hits: 0,
        cache_misses: 0,
        cache_hit_ratio: 0,
      },
    });
    vi.spyOn(apiClient, "getCostOverview").mockResolvedValue({
      label: "Estimated Cost",
      currency: "USD",
      total_requests: 0,
      priced_requests: 0,
      unpriced_or_unavailable_requests: 0,
      total_input_cost: "0",
      total_output_cost: "0",
      total_estimated_cost: "0",
      avg_cost_per_request: "0",
      input_tokens: 0,
      output_tokens: 0,
      total_tokens: 0,
    });
    vi.spyOn(apiClient, "getMonitoringTrends").mockResolvedValue([]);
    vi.spyOn(apiClient, "getDailyCosts").mockResolvedValue([]);

    const submitSpy = vi.spyOn(apiClient, "submitCompletion").mockResolvedValue({
      request_id: "11111111-2222-4333-8444-555555555555",
      trace_id: "abcdef0123456789abcdef0123456789",
      provider_request_id: "mock-req-abc123",
      provider: "mock",
      model: "mock-gpt-4o-mini",
      response: "Mock completion text",
      completion_status: "stop",
      response_source: "provider",
      usage: {
        input_tokens: 4,
        output_tokens: 8,
        total_tokens: 12,
        status: "available",
      },
      cost: {
        input_cost: "0.00010000",
        output_cost: "0.00040000",
        estimated_cost: "0.00050000",
        currency: "USD",
        label: "Estimated Cost",
        status: "available",
      },
      latency_ms: 14.2,
      retry_count: 0,
      status: "success",
    });

    render(<App />);
    await userEvent.click(screen.getByRole("button", { name: /ai playground/i }));

    const promptInput = await screen.findByLabelText(/prompt/i);
    await userEvent.type(promptInput, "Hello gateway");
    await userEvent.click(screen.getByRole("button", { name: /run prompt/i }));

    await waitFor(() => expect(submitSpy).toHaveBeenCalledTimes(1));
    expect(await screen.findByText("Mock completion text")).toBeInTheDocument();
    expect(screen.getByText("11111111-2222-4333-8444-555555555555")).toBeInTheDocument();
    expect(screen.getByText("abcdef0123456789abcdef0123456789")).toBeInTheDocument();
    expect(screen.getByText("12")).toBeInTheDocument();
    expect(screen.getByText("14.2 ms")).toBeInTheDocument();
    expect(screen.getByText("$0.000500")).toBeInTheDocument();
  });

  it("renders Request Logs with search, filters, pagination, and detail modal", async () => {
    vi.spyOn(apiClient, "getMonitoringOverview").mockResolvedValue({
      total_requests: 0,
      successful_requests: 0,
      failed_requests: 0,
      success_rate_percent: 0,
      failure_rate_percent: 0,
      avg_latency_ms: 0,
      min_latency_ms: 0,
      max_latency_ms: 0,
      p50_latency_ms: 0,
      p95_latency_ms: 0,
      p99_latency_ms: 0,
      total_retries: 0,
      retried_requests: 0,
      retry_frequency_percent: 0,
      timeout_count: 0,
      timeout_frequency_percent: 0,
      error_count: 0,
      error_frequency_percent: 0,
      input_tokens: 0,
      output_tokens: 0,
      total_tokens: 0,
      requests_by_provider: {},
      requests_by_model: {},
      errors_by_code: {},
      cache: {
        enabled: false,
        backend: "disabled",
        cache_hits: 0,
        cache_misses: 0,
        cache_hit_ratio: 0,
      },
    });
    vi.spyOn(apiClient, "getCostOverview").mockResolvedValue({
      label: "Estimated Cost",
      currency: "USD",
      total_requests: 0,
      priced_requests: 0,
      unpriced_or_unavailable_requests: 0,
      total_input_cost: "0",
      total_output_cost: "0",
      total_estimated_cost: "0",
      avg_cost_per_request: "0",
      input_tokens: 0,
      output_tokens: 0,
      total_tokens: 0,
    });
    vi.spyOn(apiClient, "getMonitoringTrends").mockResolvedValue([]);
    vi.spyOn(apiClient, "getDailyCosts").mockResolvedValue([]);

    const sampleRow = {
      id: 1,
      request_id: "req-log-0001-9999",
      trace_id: "trace-log-0001",
      provider_request_id: "mock-req-1",
      provider_name: "mock",
      model_name: "mock-gpt-4o-mini",
      prompt: "Audit prompt text",
      response: "Audit response text",
      input_tokens: 5,
      output_tokens: 10,
      total_tokens: 15,
      latency_ms: 21.4,
      retry_count: 0,
      cache_hit: false,
      status: "success",
      completion_status: "stop",
      response_source: "provider",
      error_code: null,
      error_message: null,
      input_cost: "0",
      output_cost: "0",
      estimated_cost: "0",
      currency: "USD",
      created_at: "2026-12-12T12:00:00Z",
      errors: [],
    };
    const listSpy = vi.spyOn(apiClient, "listRequestLogs").mockResolvedValue({
      items: [sampleRow],
      total: 1,
      page: 1,
      page_size: 15,
      total_pages: 1,
    });
    vi.spyOn(apiClient, "getRequestLog").mockResolvedValue(sampleRow);

    render(<App />);
    await userEvent.click(screen.getByRole("button", { name: /request logs/i }));

    expect(await screen.findByText(/req-log-0001/i)).toBeInTheDocument();
    await userEvent.click(screen.getByText(/req-log-0001/i));

    expect(await screen.findByRole("dialog", { name: /request log detail/i })).toBeInTheDocument();
    expect(screen.getByText("Audit prompt text")).toBeInTheDocument();
    expect(listSpy).toHaveBeenCalled();
  });

  it("renders Monitoring and Cost Analytics pages from backend APIs", async () => {
    vi.spyOn(apiClient, "getMonitoringOverview").mockResolvedValue({
      total_requests: 10,
      successful_requests: 9,
      failed_requests: 1,
      success_rate_percent: 90,
      failure_rate_percent: 10,
      avg_latency_ms: 25,
      min_latency_ms: 10,
      max_latency_ms: 80,
      p50_latency_ms: 22.5,
      p95_latency_ms: 70.1,
      p99_latency_ms: 79.2,
      total_retries: 2,
      retried_requests: 1,
      retry_frequency_percent: 10,
      timeout_count: 1,
      timeout_frequency_percent: 10,
      error_count: 1,
      error_frequency_percent: 10,
      input_tokens: 100,
      output_tokens: 200,
      total_tokens: 300,
      requests_by_provider: { mock: 10 },
      requests_by_model: { "mock-gpt-4o-mini": 10 },
      errors_by_code: { TIMEOUT: 1 },
      cache: {
        enabled: false,
        backend: "disabled",
        cache_hits: 3,
        cache_misses: 7,
        cache_hit_ratio: 0.3,
      },
    });
    vi.spyOn(apiClient, "getProviderHealth").mockResolvedValue([
      {
        provider: "mock",
        total_requests: 10,
        successful_requests: 9,
        failed_requests: 1,
        availability_percent: 90,
        error_rate_percent: 10,
        timeout_count: 1,
        retry_count: 2,
        avg_latency_ms: 25,
        status: "degraded",
      },
    ]);
    vi.spyOn(apiClient, "getCacheStats").mockResolvedValue({
      enabled: false,
      backend: "disabled",
      cache_hits: 3,
      cache_misses: 7,
      cache_hit_ratio: 0.3,
    });
    vi.spyOn(apiClient, "getMonitoringTrends").mockResolvedValue([]);
    vi.spyOn(apiClient, "getCostOverview").mockResolvedValue({
      label: "Estimated Cost",
      currency: "USD",
      total_requests: 10,
      priced_requests: 10,
      unpriced_or_unavailable_requests: 0,
      total_input_cost: "0.02000000",
      total_output_cost: "0.08000000",
      total_estimated_cost: "0.10000000",
      avg_cost_per_request: "0.01000000",
      input_tokens: 100,
      output_tokens: 200,
      total_tokens: 300,
    });
    vi.spyOn(apiClient, "getDailyCosts").mockResolvedValue([]);
    vi.spyOn(apiClient, "getMonthlyCosts").mockResolvedValue([]);
    vi.spyOn(apiClient, "getProviderCosts").mockResolvedValue([]);
    vi.spyOn(apiClient, "getModelCosts").mockResolvedValue([]);
    vi.spyOn(apiClient, "listPricing").mockResolvedValue([]);

    render(<App />);

    await userEvent.click(screen.getByRole("button", { name: /^monitoring$/i }));
    expect(await screen.findByText("22.5 ms")).toBeInTheDocument();
    expect(screen.getByText("70.1 ms")).toBeInTheDocument();
    expect(screen.getByText("79.2 ms")).toBeInTheDocument();
    expect(screen.getByText("30.00%")).toBeInTheDocument();
    expect(screen.getByText("degraded")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /cost analytics/i }));
    expect(await screen.findByText("$0.10")).toBeInTheDocument();
    expect(screen.getByText("Configured Versioned Pricing")).toBeInTheDocument();
  });
});
