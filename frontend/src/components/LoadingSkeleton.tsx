import React from "react";

interface LoadingSkeletonProps {
  className?: string;
}

export const LoadingSkeleton: React.FC<LoadingSkeletonProps> = ({
  className = "h-4 w-full",
}) => {
  return (
    <div
      role="status"
      aria-label="Loading"
      className={`animate-pulse rounded bg-slate-800/80 ${className}`}
    />
  );
};
