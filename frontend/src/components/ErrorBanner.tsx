import React from "react";
import { AlertTriangle, RefreshCw } from "lucide-react";
import { ApiError } from "../api/client";

interface ErrorBannerProps {
  error: unknown;
  onRetry?: () => void;
  title?: string;
}

export const ErrorBanner: React.FC<ErrorBannerProps> = ({
  error,
  onRetry,
  title = "Unable to load data",
}) => {
  if (!error) return null;

  const isApiErr = error instanceof ApiError;
  const message =
    error instanceof Error ? error.message : "An unexpected error occurred.";

  return (
    <div
      role="alert"
      className="flex flex-col gap-3 rounded-xl border border-rose-500/40 bg-rose-950/30 p-4 text-rose-200 sm:flex-row sm:items-center sm:justify-between"
    >
      <div className="flex items-start gap-3">
        <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-rose-400" />
        <div className="space-y-1 text-sm">
          <p className="font-semibold text-rose-100">{title}</p>
          <p className="text-rose-200/90">{message}</p>
          {isApiErr && (error.errorCode || error.requestId || error.traceId) && (
            <div className="flex flex-wrap gap-3 pt-1 font-mono text-xs text-rose-300/80">
              {error.errorCode && <span>Code: {error.errorCode}</span>}
              {error.requestId && <span>Request ID: {error.requestId}</span>}
              {error.traceId && <span>Trace ID: {error.traceId}</span>}
            </div>
          )}
        </div>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex items-center gap-1.5 self-start rounded-lg border border-rose-400/40 bg-rose-900/40 px-3 py-1.5 text-xs font-medium text-rose-100 transition hover:bg-rose-900/70 sm:self-center"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Retry
        </button>
      )}
    </div>
  );
};
